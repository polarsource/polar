from collections.abc import AsyncGenerator
from types import SimpleNamespace

import httpx2
import pytest
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.backoffice.app import app as backoffice_app
from polar.backoffice.dependencies import get_admin
from polar.kit.utils import utc_now
from polar.models import (
    Organization,
    OrganizationSSOConnection,
    User,
    UserOrganization,
)
from polar.models.backoffice_user_session import BackofficeUserSession
from polar.models.organization_sso_connection import (
    OIDCAuthMethod,
    OrganizationSSOConnectionType,
)
from polar.models.user import IdentityVerificationStatus, OAuthPlatform
from polar.postgres import AsyncSession, get_db_session
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_oauth_account


@pytest.fixture
async def backoffice_client(
    session: AsyncSession, backoffice_user_session: BackofficeUserSession
) -> AsyncGenerator[httpx2.AsyncClient]:
    backoffice_app.dependency_overrides[get_db_session] = lambda: session
    backoffice_app.dependency_overrides[get_admin] = lambda: backoffice_user_session
    try:
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=backoffice_app),
            base_url="http://test",
        ) as client:
            yield client
    finally:
        backoffice_app.dependency_overrides.pop(get_db_session, None)
        backoffice_app.dependency_overrides.pop(get_admin, None)


@pytest.mark.anyio
class TestGet:
    async def test_shows_organizations_accounts_and_identity_comparison(
        self,
        mocker: MockerFixture,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        user: User,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        user.first_name = "Ada"
        user.identity_verification_id = "vs_backoffice_get"
        await save_fixture(user)
        await create_oauth_account(save_fixture, user, OAuthPlatform.github)
        await create_oauth_account(
            save_fixture, user, OAuthPlatform.github_repository_benefit
        )
        await save_fixture(
            OrganizationSSOConnection(
                organization=organization,
                type=OrganizationSSOConnectionType.oidc,
                configuration={
                    "issuer": "https://idp.example.com",
                    "client_id": "client",
                    "auth_method": OIDCAuthMethod.client_secret,
                    "authorization_parameters": {},
                },
            )
        )
        mocker.patch(
            "polar.backoffice.users.endpoints.stripe_service.get_verification_session",
            new_callable=mocker.AsyncMock,
            return_value=SimpleNamespace(
                verified_outputs=SimpleNamespace(
                    first_name="Ada", last_name="Lovelace", address=None, dob=None
                )
            ),
        )

        response = await backoffice_client.get(f"/users/{user.id}")

        assert response.status_code == 200
        assert str(organization.id) in response.text
        assert "100% match with Stripe" in response.text
        assert "Owner" in response.text
        assert "Lovelace" in response.text
        assert "Email code, Github, Organization SSO" in response.text
        assert "foo@bar.com" in response.text


@pytest.mark.anyio
class TestBlockUser:
    async def test_confirmation_does_not_block(
        self, backoffice_client: httpx2.AsyncClient, user: User
    ) -> None:
        response = await backoffice_client.get(f"/users/{user.id}/block")

        assert response.status_code == 200
        assert f"Block User {user.email}" in response.text
        assert user.blocked_at is None

    async def test_blocks_user(
        self, backoffice_client: httpx2.AsyncClient, user: User
    ) -> None:
        page = await backoffice_client.get(f"/users/{user.id}")
        assert f"/users/{user.id}/block" in page.text

        response = await backoffice_client.post(
            f"/users/{user.id}/block", headers={"HX-Request": "true"}
        )

        assert response.status_code == 200
        assert response.headers["HX-Redirect"].endswith(f"/users/{user.id}")
        assert user.blocked_at is not None
        assert user.can_authenticate is False

        page = await backoffice_client.get(f"/users/{user.id}")
        assert "Blocked since" in page.text
        assert f"/users/{user.id}/block" not in page.text
        assert f"/users/{user.id}/unblock" in page.text

    async def test_already_blocked_keeps_original_date(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        user: User,
    ) -> None:
        blocked_at = utc_now()
        user.blocked_at = blocked_at
        await save_fixture(user)

        response = await backoffice_client.post(f"/users/{user.id}/block")

        assert response.status_code == 303
        assert user.blocked_at == blocked_at


@pytest.mark.anyio
class TestUnblockUser:
    async def test_confirmation_does_not_unblock(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        user: User,
    ) -> None:
        user.blocked_at = utc_now()
        await save_fixture(user)

        response = await backoffice_client.get(f"/users/{user.id}/unblock")

        assert response.status_code == 200
        assert f"Unblock User {user.email}" in response.text
        assert user.blocked_at is not None

    async def test_unblocks_user(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        user: User,
    ) -> None:
        user.blocked_at = utc_now()
        await save_fixture(user)

        response = await backoffice_client.post(
            f"/users/{user.id}/unblock", headers={"HX-Request": "true"}
        )

        assert response.status_code == 200
        assert response.headers["HX-Redirect"].endswith(f"/users/{user.id}")
        assert user.blocked_at is None
        assert user.can_authenticate is True


@pytest.mark.anyio
class TestDeleteUser:
    async def test_delete_user_redacts_identity_verification(
        self,
        mocker: MockerFixture,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        session: AsyncSession,
        user_second: User,
    ) -> None:
        """The backoffice delete endpoint redacts an in-flight Stripe Identity
        session because it reuses soft_delete_user.
        """
        user_second.identity_verification_id = "vs_backoffice_delete"
        user_second.identity_verification_status = IdentityVerificationStatus.pending
        await save_fixture(user_second)

        redact_mock = mocker.patch(
            "polar.user.service.stripe_service.redact_verification_session",
            new_callable=mocker.AsyncMock,
        )

        response = await backoffice_client.post(
            f"/users/{user_second.id}/delete",
            data={"confirm": "true"},
        )

        # The users delete endpoint bare-returns (200) after add_toast; assert
        # the side effects.
        assert response.status_code == 200
        redact_mock.assert_awaited_once_with("vs_backoffice_delete")

        refreshed = (
            (await session.execute(select(User).where(User.id == user_second.id)))
            .unique()
            .scalar_one()
        )
        assert refreshed.identity_verification_id is None
        assert (
            refreshed.identity_verification_status
            == IdentityVerificationStatus.unverified
        )
        assert refreshed.deleted_at is not None
