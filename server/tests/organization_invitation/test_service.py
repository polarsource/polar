from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from polar.kit.crypto import generate_token_hash_pair
from polar.kit.utils import utc_now
from polar.models import Organization, OrganizationInvitation, User
from polar.models.organization import OrganizationStatus
from polar.models.user_organization import OrganizationRole, UserOrganization
from polar.organization_invitation.service import (
    InvitationLimitReached,
    InvitationNotFound,
)
from polar.organization_invitation.service import (
    organization_invitation as organization_invitation_service,
)
from polar.postgres import AsyncSession
from polar.user_organization.service import (
    user_organization as user_organization_service,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_user


async def _create_invitation(
    save_fixture: SaveFixture,
    organization: Organization,
    email: str,
    *,
    role: OrganizationRole = OrganizationRole.member,
    expires_at_delta: timedelta = timedelta(days=7),
    accepted: bool = False,
    revoked: bool = False,
    created_at: datetime | None = None,
) -> str:
    token, token_hash = generate_token_hash_pair()
    invitation = OrganizationInvitation(
        organization=organization,
        email=email.lower(),
        role=role,
        inviter=await create_user(save_fixture),
        token_hash=token_hash,
        created_at=created_at or utc_now(),
        expires_at=utc_now() + expires_at_delta,
        accepted_at=utc_now() if accepted else None,
        deleted_at=utc_now() if revoked else None,
    )
    await save_fixture(invitation)
    return token


@pytest.mark.anyio
class TestInvite:
    @pytest.fixture(autouse=True)
    def enqueue_email_mock(self, mocker: MockerFixture) -> MagicMock:
        mocker.patch("polar.organization_invitation.service.INVITATION_LIMIT", 3)
        return mocker.patch(
            "polar.organization_invitation.service.enqueue_email_template"
        )

    async def test_limit_reached(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
        enqueue_email_mock: MagicMock,
    ) -> None:
        await _create_invitation(save_fixture, organization, "pending@example.com")
        await _create_invitation(
            save_fixture, organization, "accepted@example.com", accepted=True
        )
        await _create_invitation(
            save_fixture, organization, "revoked@example.com", revoked=True
        )

        for email in ("new@example.com", "pending@example.com"):
            with pytest.raises(InvitationLimitReached):
                await organization_invitation_service.invite(
                    session, organization, email, OrganizationRole.member, user
                )

        enqueue_email_mock.assert_not_called()

    async def test_lower_limit_for_created_organization(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
        enqueue_email_mock: MagicMock,
    ) -> None:
        organization.status = OrganizationStatus.CREATED
        await save_fixture(organization)

        for email in ("first@example.com", "second@example.com"):
            await organization_invitation_service.invite(
                session, organization, email, OrganizationRole.member, user
            )
        with pytest.raises(InvitationLimitReached):
            await organization_invitation_service.invite(
                session,
                organization,
                "third@example.com",
                OrganizationRole.member,
                user,
            )

        assert enqueue_email_mock.call_count == 2

    async def test_limit_ignores_older_and_other_organizations(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        user: User,
        enqueue_email_mock: MagicMock,
    ) -> None:
        for i in range(2):
            await _create_invitation(
                save_fixture, organization, f"recent{i}@example.com", revoked=True
            )
        await _create_invitation(
            save_fixture,
            organization,
            "older@example.com",
            created_at=utc_now() - timedelta(hours=25),
        )
        await _create_invitation(save_fixture, organization_second, "other@example.com")

        await organization_invitation_service.invite(
            session, organization, "new@example.com", OrganizationRole.member, user
        )

        enqueue_email_mock.assert_called_once()


@pytest.mark.anyio
class TestGetPending:
    async def test_valid(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        token = await _create_invitation(
            save_fixture,
            organization,
            "invitee@example.com",
            role=OrganizationRole.finance,
        )

        invitation = await organization_invitation_service.get_pending(session, token)

        assert invitation.email == "invitee@example.com"
        assert invitation.role == OrganizationRole.finance

    async def test_not_pending(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        token = await _create_invitation(
            save_fixture, organization, "invitee@example.com", revoked=True
        )

        with pytest.raises(InvitationNotFound):
            await organization_invitation_service.get_pending(session, token)


@pytest.mark.anyio
class TestAccept:
    @pytest.mark.parametrize(
        "role",
        [OrganizationRole.member, OrganizationRole.finance, OrganizationRole.admin],
    )
    async def test_valid(
        self,
        role: OrganizationRole,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
    ) -> None:
        token = await _create_invitation(
            save_fixture, organization, user.email, role=role
        )

        invitation = await organization_invitation_service.accept(session, token, user)

        assert invitation.accepted_at is not None
        membership = await user_organization_service.get_by_user_and_org(
            session, user.id, organization.id
        )
        assert membership is not None
        assert membership.role == role

    async def test_existing_member_keeps_role(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
    ) -> None:
        await save_fixture(
            UserOrganization(
                user=user, organization=organization, role=OrganizationRole.admin
            )
        )
        token = await _create_invitation(save_fixture, organization, user.email)

        invitation = await organization_invitation_service.accept(session, token, user)

        assert invitation.accepted_at is not None
        membership = await user_organization_service.get_by_user_and_org(
            session, user.id, organization.id
        )
        assert membership is not None
        assert membership.role == OrganizationRole.admin

    async def test_email_case_insensitive(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
    ) -> None:
        user.email = user.email.upper()
        await save_fixture(user)
        token = await _create_invitation(save_fixture, organization, user.email)

        await organization_invitation_service.accept(session, token, user)

        assert (
            await user_organization_service.get_by_user_and_org(
                session, user.id, organization.id
            )
            is not None
        )

    async def test_email_mismatch(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
        user_second: User,
    ) -> None:
        token = await _create_invitation(save_fixture, organization, user.email)

        with pytest.raises(InvitationNotFound):
            await organization_invitation_service.accept(session, token, user_second)

        assert (
            await user_organization_service.get_by_user_and_org(
                session, user_second.id, organization.id
            )
            is None
        )

    @pytest.mark.parametrize(
        ("expires_at_delta", "accepted", "revoked"),
        [
            pytest.param(timedelta(seconds=-1), False, False, id="expired"),
            pytest.param(timedelta(days=7), True, False, id="accepted"),
            pytest.param(timedelta(days=7), False, True, id="revoked"),
        ],
    )
    async def test_not_pending(
        self,
        expires_at_delta: timedelta,
        accepted: bool,
        revoked: bool,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
    ) -> None:
        token = await _create_invitation(
            save_fixture,
            organization,
            user.email,
            expires_at_delta=expires_at_delta,
            accepted=accepted,
            revoked=revoked,
        )

        with pytest.raises(InvitationNotFound):
            await organization_invitation_service.accept(session, token, user)

    async def test_unknown_token(self, session: AsyncSession, user: User) -> None:
        with pytest.raises(InvitationNotFound):
            await organization_invitation_service.accept(
                session, "polar_oi_unknown", user
            )


@pytest.mark.anyio
class TestListPending:
    async def test_excludes_non_pending(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await _create_invitation(save_fixture, organization, "pending@example.com")
        await _create_invitation(
            save_fixture,
            organization,
            "expired@example.com",
            expires_at_delta=timedelta(seconds=-1),
        )
        await _create_invitation(
            save_fixture, organization, "accepted@example.com", accepted=True
        )
        await _create_invitation(
            save_fixture, organization, "revoked@example.com", revoked=True
        )

        invitations = await organization_invitation_service.list_pending(
            session, organization
        )

        assert [invitation.email for invitation in invitations] == [
            "pending@example.com"
        ]
