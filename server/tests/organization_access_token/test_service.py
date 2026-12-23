from datetime import timedelta
from unittest.mock import MagicMock

import pytest

from polar.auth.models import AuthSubject
from polar.auth.scope import Scope
from polar.enums import TokenType
from polar.exceptions import PolarRequestValidationError
from polar.kit.crypto import get_token_hash
from polar.kit.utils import utc_now
from polar.models import (
    Organization,
    OrganizationAccessToken,
    PersonalAccessToken,
    User,
    UserOrganization,
)
from polar.models.user_organization import OrganizationRole
from polar.organization_access_token.schemas import (
    AvailableScope,
    OrganizationAccessTokenCreate,
)
from polar.organization_access_token.service import (
    organization_access_token as organization_access_token_service,
)
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.notifications import DeliverEmails, assert_default_sender_emails


async def _create_token(
    save_fixture: SaveFixture, organization: Organization
) -> OrganizationAccessToken:
    organization_access_token = OrganizationAccessToken(
        comment="Production",
        token=get_token_hash("polar_oat_123"),
        organization=organization,
        expires_at=utc_now() + timedelta(days=1),
        scope="openid",
    )
    await save_fixture(organization_access_token)
    return organization_access_token


@pytest.mark.anyio
class TestRevokeLeaked:
    async def test_false_positive(
        self, session: AsyncSession, deliver_emails: DeliverEmails
    ) -> None:
        result = await organization_access_token_service.revoke_leaked(
            session,
            "polar_pat_123",
            TokenType.organization_access_token,
            notifier="github",
            url="https://github.com",
        )
        assert result is False

        assert await deliver_emails() == []

    async def test_true_positive(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        deliver_emails: DeliverEmails,
        organization: Organization,
        member_by_role_settings_off: dict[OrganizationRole, User],
    ) -> None:
        organization_access_token = await _create_token(save_fixture, organization)

        result = await organization_access_token_service.revoke_leaked(
            session,
            "polar_oat_123",
            TokenType.organization_access_token,
            notifier="github",
            url="https://github.com",
        )
        assert result is True

        updated_organization_access_token = await session.get(
            OrganizationAccessToken, organization_access_token.id
        )
        assert updated_organization_access_token is not None
        assert updated_organization_access_token.deleted_at is not None

        assert_default_sender_emails(
            await deliver_emails(),
            member_by_role_settings_off.values(),
            template="organization_access_token_leaked",
            subject="Security Notice - Your Polar Organization Access Token has been leaked",
            props={
                "organization_access_token": "Production",
                "notifier": "github",
                "url": "https://github.com",
            },
        )


@pytest.mark.anyio
class TestCreateScopeValidation:
    async def test_pat_caller_cannot_mint_broader_scope(
        self,
        session: AsyncSession,
        user: User,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        pat_session = MagicMock(spec=PersonalAccessToken)
        auth_subject: AuthSubject[User] = AuthSubject(
            user, {Scope.organization_access_tokens_write}, pat_session
        )

        with pytest.raises(PolarRequestValidationError):
            await organization_access_token_service.create(
                session,
                auth_subject,
                OrganizationAccessTokenCreate(
                    organization_id=organization.id,
                    comment="elevated",
                    scopes=[AvailableScope("orders:write")],
                ),
            )
