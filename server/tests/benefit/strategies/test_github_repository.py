from unittest.mock import AsyncMock, MagicMock

import pytest
from githubkit.exception import RequestFailed
from pytest_mock import MockerFixture

from polar.auth.models import AuthSubject
from polar.benefit.strategies import (
    BenefitActionRequiredError,
    BenefitPropertiesValidationError,
)
from polar.benefit.strategies.github_repository.properties import (
    BenefitGrantGitHubRepositoryProperties,
)
from polar.benefit.strategies.github_repository.service import (
    BenefitGitHubRepositoryService,
)
from polar.integrations.github import client as github
from polar.integrations.github_repository_benefit.service import (
    GitHubRepositoryInstallationError,
    github_repository_benefit_user_service,
)
from polar.models import Benefit, Customer, Member, Organization, User
from polar.models.benefit import BenefitType
from polar.models.customer import CustomerOAuthAccount, CustomerOAuthPlatform
from polar.models.member import MemberRole
from polar.postgres import AsyncSession
from polar.redis import Redis
from tests.fixtures.database import SaveFixture


def _make_benefit(organization: Organization) -> Benefit:
    return Benefit(
        organization=organization,
        type=BenefitType.github_repository,
        description="GitHub repo benefit",
        is_tax_applicable=False,
        properties={
            "repository_owner": "test-owner",
            "repository_name": "test-repo",
            "permission": "pull",
        },
    )


async def _make_member(organization: Organization, customer: Customer) -> Member:
    member = Member(
        customer_id=customer.id,
        organization_id=organization.id,
        email="member@example.com",
        name="Test Member",
        role=MemberRole.member,
    )
    member._oauth_accounts = {}
    # The member connected their own GitHub account (distinct from the
    # customer's). granted_account_id at grant time stored this ID.
    await member.set_oauth_account(
        CustomerOAuthAccount(
            access_token="member-token",
            account_id="11111",
            account_username="member-github-user",
        ),
        CustomerOAuthPlatform.github,
    )
    return member


async def _make_customer(organization: Organization) -> Customer:
    customer = Customer(
        organization=organization,
        email="customer@example.com",
    )
    customer._oauth_accounts = {}
    # The customer connected a DIFFERENT GitHub account than the member.
    await customer.set_oauth_account(
        CustomerOAuthAccount(
            access_token="customer-token",
            account_id="99999",
            account_username="customer-github-user",
        ),
        CustomerOAuthPlatform.github,
    )
    return customer


class _EmptyAsyncPaginator:
    """Stand-in for ``client.paginate(...)`` yielding no items.

    ``githubkit``'s ``paginate`` returns an async iterable; the strategy uses
    ``async for ... in client.paginate(...)``. A plain ``MagicMock``'s
    ``__aiter__`` returns a sync iterator which ``async for`` rejects, so we
    implement a proper async iterator here.
    """

    def __aiter__(self) -> "_EmptyAsyncPaginator":
        return self

    async def __anext__(self) -> None:
        raise StopAsyncIteration


def _mock_github_client() -> tuple[MagicMock, AsyncMock]:
    mock_client = MagicMock()
    mock_client.paginate.return_value = _EmptyAsyncPaginator()
    remove_collaborator_mock = AsyncMock()
    mock_client.rest.repos.async_remove_collaborator = remove_collaborator_mock
    return mock_client, remove_collaborator_mock


class _DummyCtx:
    async def __aenter__(self) -> MagicMock:
        return _DummyCtx._client

    async def __aexit__(self, *args: object) -> None:
        return None

    _client: MagicMock = MagicMock()


def _patch_client(
    service: BenefitGitHubRepositoryService, mock_client: MagicMock
) -> None:
    _DummyCtx._client = mock_client
    service._get_github_app_client = lambda owner, name: _DummyCtx()  # type: ignore[assignment,method-assign,return-value]


@pytest.mark.anyio
class TestValidateProperties:
    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("admin", "status_code"),
        [(False, 200), (True, 200), (False, 403), (False, 404)],
        ids=["read-only", "admin", "forbidden", "not-found"],
    )
    async def test_requires_repository_admin(
        self,
        admin: bool,
        status_code: int,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[User],
        organization: Organization,
    ) -> None:
        integration = github_repository_benefit_user_service
        installation = MagicMock(id=1)
        mocker.patch.object(integration, "get_oauth_account", return_value=AsyncMock())
        mocker.patch.object(
            integration, "get_repository_installation", return_value=installation
        )
        mocker.patch.object(
            integration, "list_user_installations", return_value=[installation]
        )
        mocker.patch.object(
            integration, "get_billing_plan", return_value=MagicMock(is_personal=False)
        )
        client = mocker.patch.object(github, "get_client").return_value
        get_repository = client.rest.repos.async_get = AsyncMock()
        if status_code == 200:
            get_repository.return_value.parsed_data.permissions.admin = admin
        else:
            get_repository.side_effect = RequestFailed(
                MagicMock(status_code=status_code)
            )

        service = BenefitGitHubRepositoryService(session, redis)
        properties = dict(_make_benefit(organization).properties)
        validation = service.validate_properties(auth_subject, organization, properties)
        if admin:
            assert await validation == properties
        else:
            with pytest.raises(BenefitPropertiesValidationError):
                await validation


@pytest.mark.anyio
class TestGitHubRepositoryRevoke:
    async def test_revoke_uses_soft_deleted_member_oauth_account(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """The GitHub repository strategy resolves the OAuth account from the
        (soft-deleted) member when one is passed, rather than falling back to
        the customer's different account.

        This is the core of the bug: ``delete_benefit_grant`` previously
        resolved a soft-deleted member to ``None``, so the strategy fell back
        to ``customer.get_oauth_account(member_github_id)`` — which returns
        ``None`` because the customer's GitHub account ID differs — and raised
        ``BenefitActionRequiredError`` (swallowed), leaving repo access in
        place. With the fix, the soft-deleted member is passed through and its
        OAuth account is used to call ``remove_collaborator``.
        """
        from polar.kit.utils import utc_now

        service = BenefitGitHubRepositoryService(session, redis)

        customer = await _make_customer(organization)
        await save_fixture(customer)
        member = await _make_member(organization, customer)
        await save_fixture(member)

        # Soft-delete the member (mirrors MemberService.delete)
        member.deleted_at = utc_now()
        await save_fixture(member)

        benefit = _make_benefit(organization)
        await save_fixture(benefit)

        # grant_properties as they would be after a successful grant:
        # granted_account_id is the member's GitHub account ID.
        grant_properties: BenefitGrantGitHubRepositoryProperties = {
            "account_id": "11111",
            "repository_owner": "test-owner",
            "repository_name": "test-repo",
            "permission": "pull",
            "granted_account_id": "11111",
        }

        mock_client, remove_collaborator_mock = _mock_github_client()
        _patch_client(service, mock_client)

        result = await service.revoke(
            benefit,
            customer,
            grant_properties,
            member=member,
        )

        # remove_collaborator called with the MEMBER's username, not customer's
        remove_collaborator_mock.assert_awaited_once()
        call_args = remove_collaborator_mock.call_args
        assert call_args.args[2] == "member-github-user"
        assert result == {"account_id": "11111"}

    async def test_revoke_raises_action_required_when_member_none(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """When the member is NOT passed (the pre-fix behavior for
        soft-deleted members), the strategy cannot find an OAuth account for
        the member's GitHub ID on the customer, and raises
        ``BenefitActionRequiredError`` — the silently-swallowed error that
        left GitHub access in place.

        This test documents the failure mode the fix prevents: with the fix,
        ``delete_benefit_grant`` passes the soft-deleted member so this branch
        is not taken.
        """
        service = BenefitGitHubRepositoryService(session, redis)

        customer = await _make_customer(organization)
        await save_fixture(customer)
        member = await _make_member(organization, customer)
        await save_fixture(member)

        benefit = _make_benefit(organization)
        await save_fixture(benefit)

        # granted_account_id is the member's GitHub ID; customer's is different
        grant_properties: BenefitGrantGitHubRepositoryProperties = {
            "account_id": "11111",
            "repository_owner": "test-owner",
            "repository_name": "test-repo",
            "permission": "pull",
            "granted_account_id": "11111",
        }

        mock_client, _ = _mock_github_client()
        _patch_client(service, mock_client)

        # member=None simulates the pre-fix behavior where delete_benefit_grant
        # resolved a soft-deleted member to None.
        with pytest.raises(BenefitActionRequiredError):
            await service.revoke(
                benefit,
                customer,
                grant_properties,
                member=None,
            )


@pytest.mark.anyio
class TestGitHubRepositoryGrantUpdate:
    async def test_account_reset_revokes_member_oauth_account(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        service = BenefitGitHubRepositoryService(session, redis)

        customer = await _make_customer(organization)
        await save_fixture(customer)
        member = await _make_member(organization, customer)
        await save_fixture(member)

        benefit = _make_benefit(organization)
        await save_fixture(benefit)

        grant_properties: BenefitGrantGitHubRepositoryProperties = {
            "account_id": None,
            "repository_owner": "test-owner",
            "repository_name": "test-repo",
            "permission": "pull",
            "granted_account_id": "11111",
        }

        mock_client, remove_collaborator_mock = _mock_github_client()
        _patch_client(service, mock_client)

        with pytest.raises(BenefitActionRequiredError):
            await service.grant(
                benefit,
                customer,
                grant_properties,
                update=True,
                member=member,
            )

        remove_collaborator_mock.assert_awaited_once()
        assert remove_collaborator_mock.call_args.args[2] == "member-github-user"

    async def _update_repository(
        self,
        service: BenefitGitHubRepositoryService,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> BenefitGrantGitHubRepositoryProperties:
        customer = await _make_customer(organization)
        await save_fixture(customer)
        benefit = _make_benefit(organization)
        await save_fixture(benefit)

        return await service.grant(
            benefit,
            customer,
            {
                "account_id": "99999",
                "repository_owner": "old-owner",
                "repository_name": "old-repo",
                "permission": "pull",
                "granted_account_id": "99999",
            },
            update=True,
        )

    async def test_repository_change_revokes_previous_repository(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        installation_ids = {"old-owner": 1, "test-owner": 2}
        clients = {1: _mock_github_client()[0], 2: _mock_github_client()[0]}
        for client in clients.values():
            client.__aenter__.return_value = client
            client.rest.repos.async_add_collaborator = AsyncMock()
        mocker.patch.object(
            github_repository_benefit_user_service,
            "get_repository_installation",
            side_effect=lambda owner, name: MagicMock(id=installation_ids[owner]),
        )
        mocker.patch.object(
            github, "get_app_installation_client", side_effect=clients.__getitem__
        )

        result = await self._update_repository(
            BenefitGitHubRepositoryService(session, redis), save_fixture, organization
        )

        clients[1].rest.repos.async_remove_collaborator.assert_awaited_once_with(
            "old-owner", "old-repo", "customer-github-user"
        )
        clients[1].rest.repos.async_add_collaborator.assert_not_awaited()
        clients[2].rest.repos.async_remove_collaborator.assert_not_awaited()
        clients[2].rest.repos.async_add_collaborator.assert_awaited_once_with(
            owner="test-owner",
            repo="test-repo",
            username="customer-github-user",
            data={"permission": "pull"},
        )
        assert result["repository_owner"] == "test-owner"
        assert result["repository_name"] == "test-repo"

    @pytest.mark.parametrize(("status_code", "granted"), [(404, True), (500, False)])
    async def test_repository_change_previous_installation_error(
        self,
        status_code: int,
        granted: bool,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        def get_installation(owner: str, name: str) -> MagicMock:
            if owner == "old-owner":
                raise GitHubRepositoryInstallationError() from RequestFailed(
                    MagicMock(status_code=status_code)
                )
            return MagicMock(id=2)

        mock_client, _ = _mock_github_client()
        mock_client.__aenter__.return_value = mock_client
        add_collaborator_mock = AsyncMock()
        mock_client.rest.repos.async_add_collaborator = add_collaborator_mock
        mocker.patch.object(
            github_repository_benefit_user_service,
            "get_repository_installation",
            side_effect=get_installation,
        )
        mocker.patch.object(
            github, "get_app_installation_client", return_value=mock_client
        )

        update = self._update_repository(
            BenefitGitHubRepositoryService(session, redis), save_fixture, organization
        )
        if granted:
            result = await update
            assert result["repository_name"] == "test-repo"
            add_collaborator_mock.assert_awaited_once()
        else:
            with pytest.raises(BenefitActionRequiredError):
                await update
            add_collaborator_mock.assert_not_awaited()

    @pytest.mark.parametrize(
        ("failing_call", "status_code", "granted"),
        [("list", 404, True), ("list", 403, False), ("remove", 404, False)],
    )
    async def test_repository_change_previous_repository_request_error(
        self,
        failing_call: str,
        status_code: int,
        granted: bool,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        error = RequestFailed(MagicMock(status_code=status_code, is_client_error=True))
        old_client, remove_collaborator_mock = _mock_github_client()
        if failing_call == "list":
            old_client.paginate.side_effect = error
        else:
            remove_collaborator_mock.side_effect = error
        new_client, _ = _mock_github_client()
        add_collaborator_mock = AsyncMock()
        new_client.rest.repos.async_add_collaborator = add_collaborator_mock
        clients = {"old-owner": old_client, "test-owner": new_client}
        for client in clients.values():
            client.__aenter__.return_value = client
            client.__aexit__.return_value = None
        mocker.patch.object(
            github_repository_benefit_user_service,
            "get_repository_installation",
            side_effect=lambda owner, name: MagicMock(id=owner),
        )
        mocker.patch.object(
            github, "get_app_installation_client", side_effect=clients.__getitem__
        )

        update = self._update_repository(
            BenefitGitHubRepositoryService(session, redis), save_fixture, organization
        )
        if granted:
            result = await update
            assert result["repository_name"] == "test-repo"
            add_collaborator_mock.assert_awaited_once()
        else:
            with pytest.raises(RequestFailed):
                await update
            add_collaborator_mock.assert_not_awaited()


class _AsyncPaginator:
    def __init__(self, items: list[MagicMock]) -> None:
        self._items = iter(items)

    def __aiter__(self) -> "_AsyncPaginator":
        return self

    async def __anext__(self) -> MagicMock:
        try:
            return next(self._items)
        except StopIteration:
            raise StopAsyncIteration


def _make_invitation(invitee_id: int, *, expired: bool) -> MagicMock:
    invitation = MagicMock()
    invitation.id = 42
    invitation.invitee.id = invitee_id
    invitation.expired = expired
    return invitation


@pytest.mark.anyio
class TestGitHubRepositoryGrantExpiredInvitation:
    @pytest.mark.parametrize(
        ("expired", "update", "should_delete"),
        [
            (True, True, True),
            (False, True, False),
            (True, False, False),
        ],
    )
    async def test_expired_invitation(
        self,
        expired: bool,
        update: bool,
        should_delete: bool,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        service = BenefitGitHubRepositoryService(session, redis)

        customer = await _make_customer(organization)
        await save_fixture(customer)

        benefit = _make_benefit(organization)
        await save_fixture(benefit)

        grant_properties: BenefitGrantGitHubRepositoryProperties = {
            "account_id": "99999",
            "repository_owner": "test-owner",
            "repository_name": "test-repo",
            "permission": "pull",
            "granted_account_id": "99999",
        }

        mock_client = MagicMock()
        mock_client.paginate.return_value = _AsyncPaginator(
            [_make_invitation(99999, expired=expired)]
        )
        delete_invitation_mock = AsyncMock()
        mock_client.rest.repos.async_delete_invitation = delete_invitation_mock
        add_collaborator_mock = AsyncMock()
        mock_client.rest.repos.async_add_collaborator = add_collaborator_mock
        _patch_client(service, mock_client)

        await service.grant(benefit, customer, grant_properties, update=update)

        if should_delete:
            delete_invitation_mock.assert_awaited_once_with(
                "test-owner", "test-repo", 42
            )
        else:
            delete_invitation_mock.assert_not_awaited()
        add_collaborator_mock.assert_awaited_once()
