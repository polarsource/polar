import time
from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.enums import TokenType
from polar.models import (
    Agent,
    Notification,
    NotificationEvent,
    OAuth2Client,
    OAuth2Token,
    Organization,
    Platform,
    User,
    UserOrganization,
)
from polar.models.user_organization import OrganizationRole
from polar.oauth2.service.oauth2_token import oauth2_token as oauth2_token_service
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.notifications import DeliverEmails, assert_default_sender_emails

from ..conftest import create_oauth2_token


@pytest.fixture
def enqueue_email_mock(mocker: MockerFixture) -> MagicMock:
    return mocker.patch(
        "polar.oauth2.service.oauth2_token.enqueue_email_template", autospec=True
    )


@pytest.mark.anyio
class TestRevokeLeaked:
    @pytest.mark.parametrize(
        ("token", "token_type"),
        [
            ("polar_at_u_123", TokenType.access_token),
            ("polar_rt_u_123", TokenType.refresh_token),
            ("polar_at_o_123", TokenType.access_token),
            ("polar_rt_o_123", TokenType.refresh_token),
        ],
    )
    async def test_false_positive(
        self,
        token: str,
        token_type: TokenType,
        session: AsyncSession,
        enqueue_email_mock: MagicMock,
    ) -> None:
        result = await oauth2_token_service.revoke_leaked(
            session, token, token_type, notifier="github", url="https://github.com"
        )
        assert result is False

        enqueue_email_mock.assert_not_called()

    @pytest.mark.parametrize(
        ("token", "token_type"),
        [
            ("polar_at_u_123", TokenType.access_token),
            ("polar_rt_u_123", TokenType.refresh_token),
        ],
    )
    async def test_true_positive_user(
        self,
        token: str,
        token_type: TokenType,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
        deliver_emails: DeliverEmails,
    ) -> None:
        oauth2_token = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_123",
            refresh_token="polar_rt_u_123",
            scopes=["openid"],
            user=user,
        )

        result = await oauth2_token_service.revoke_leaked(
            session, token, token_type, notifier="github", url="https://github.com"
        )
        assert result is True

        assert oauth2_token.access_token_revoked_at
        assert oauth2_token.refresh_token_revoked_at

        assert_default_sender_emails(
            await deliver_emails(),
            [user],
            template="oauth2_leaked_token",
            subject="Security Notice - Your Polar Access Token has been leaked",
            props={
                "client_name": "Test Client",
                "notifier": "github",
                "url": "https://github.com",
            },
        )
        assert (await session.scalars(select(NotificationEvent))).all() == []

    @pytest.mark.parametrize(
        ("token", "token_type"),
        [
            ("polar_at_o_123", TokenType.access_token),
            ("polar_rt_o_123", TokenType.refresh_token),
        ],
    )
    async def test_true_positive_organization(
        self,
        token: str,
        token_type: TokenType,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        organization: Organization,
        member_by_role_settings_off: dict[OrganizationRole, User],
        deliver_emails: DeliverEmails,
    ) -> None:
        oauth2_token = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_o_123",
            refresh_token="polar_rt_o_123",
            scopes=["openid"],
            organization=organization,
        )

        result = await oauth2_token_service.revoke_leaked(
            session, token, token_type, notifier="github", url="https://github.com"
        )
        assert result is True

        assert oauth2_token.access_token_revoked_at
        assert oauth2_token.refresh_token_revoked_at

        assert_default_sender_emails(
            await deliver_emails(),
            member_by_role_settings_off.values(),
            template="oauth2_leaked_token",
            subject="Security Notice - Your Polar Access Token has been leaked",
            props={
                "client_name": "Test Client",
                "notifier": "github",
                "url": "https://github.com",
            },
        )

    async def test_access_then_refresh_token_of_the_same_grant_notify_twice(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        organization: Organization,
        user_organization: UserOrganization,
        deliver_emails: DeliverEmails,
    ) -> None:
        parent = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_o_parent",
            refresh_token="polar_rt_o_parent",
            scopes=["openid"],
            organization=organization,
            refresh_token_revoked_at=1,
        )
        successor = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_o_successor",
            refresh_token="polar_rt_o_successor",
            scopes=["openid"],
            organization=organization,
        )
        parent.refresh_token_family_id = successor.refresh_token_family_id = parent.id
        await save_fixture(parent)
        await save_fixture(successor)

        sent = []
        for token, token_type in (
            ("polar_at_o_successor", TokenType.access_token),
            ("polar_at_o_successor", TokenType.access_token),
            ("polar_rt_o_successor", TokenType.refresh_token),
            ("polar_rt_o_successor", TokenType.refresh_token),
        ):
            await oauth2_token_service.revoke_leaked(
                session, token, token_type, notifier="github"
            )
            sent.append(len(await deliver_emails()))

        assert sent == [1, 0, 1, 0]
        events = (await session.scalars(select(NotificationEvent))).all()
        assert {(event.type, event.dedup_key) for event in events} == {
            ("oauth2_leaked_token", f"{successor.id}:polar_access_token"),
            ("oauth2_leaked_token", f"{successor.id}:polar_refresh_token"),
        }
        assert {event.organization_id for event in events} == {organization.id}
        inbox = (await session.scalars(select(Notification.user_id))).all()
        assert inbox == [user_organization.user_id] * 2
        revoked = await session.get(OAuth2Token, parent.id, populate_existing=True)
        assert revoked is not None
        assert revoked.access_token_revoked_at

    async def test_true_positive_agent(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        agent: Agent,
        enqueue_email_mock: MagicMock,
    ) -> None:
        oauth2_token = await create_oauth2_token(
            save_fixture,
            client=agent.oauth2_client,
            access_token="polar_at_a_123",
            refresh_token=None,
            scopes=["products:write"],
            agent=agent,
        )

        result = await oauth2_token_service.revoke_leaked(
            session,
            "polar_at_a_123",
            TokenType.access_token,
            notifier="github",
            url="https://github.com",
        )
        assert result is True

        assert oauth2_token.access_token_revoked_at is not None

        enqueue_email_mock.assert_not_called()

    async def test_rotated_refresh_token_revokes_only_its_family(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
        enqueue_email_mock: MagicMock,
    ) -> None:
        parent = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_parent",
            refresh_token="polar_rt_u_parent",
            scopes=["openid"],
            user=user,
            refresh_token_revoked_at=1,
        )
        successor = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_successor",
            refresh_token="polar_rt_u_successor",
            scopes=["openid"],
            user=user,
        )
        parent.refresh_token_family_id = successor.refresh_token_family_id = parent.id
        await save_fixture(parent)
        await save_fixture(successor)
        independent = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_independent",
            refresh_token="polar_rt_u_independent",
            scopes=["openid"],
            user=user,
        )

        for _ in range(2):
            result = await oauth2_token_service.revoke_leaked(
                session, "polar_rt_u_parent", TokenType.refresh_token, notifier="github"
            )
            assert result is True

        await session.refresh(successor)
        assert successor.access_token_revoked_at
        assert successor.refresh_token_revoked_at
        await session.refresh(independent)
        assert not independent.is_revoked()
        enqueue_email_mock.assert_called_once()
        assert enqueue_email_mock.call_args.kwargs["to_email_addr"] == user.email

    async def test_already_revoked(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
        enqueue_email_mock: MagicMock,
    ) -> None:
        await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_123",
            refresh_token="polar_rt_u_123",
            scopes=["openid"],
            user=user,
            access_token_revoked_at=1,
            refresh_token_revoked_at=1,
        )

        result = await oauth2_token_service.revoke_leaked(
            session, "polar_at_u_123", TokenType.access_token, notifier="github"
        )
        assert result is True

        enqueue_email_mock.assert_not_called()


@pytest.mark.anyio
class TestGetByAccessToken:
    async def test_unknown_token(self, session: AsyncSession) -> None:
        result = await oauth2_token_service.get_by_access_token(
            session, "polar_at_u_unknown"
        )
        assert result is None

    async def test_valid_token(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
    ) -> None:
        await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_123",
            refresh_token="polar_rt_u_123",
            scopes=["openid"],
            user=user,
            issued_at=int(time.time()),
            expires_in=3600,
        )

        result = await oauth2_token_service.get_by_access_token(
            session, "polar_at_u_123"
        )
        assert result is not None
        assert result.client_id == oauth2_client.client_id

    async def test_deleted_client(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
    ) -> None:
        await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_123",
            refresh_token="polar_rt_u_123",
            scopes=["openid"],
            user=user,
            issued_at=int(time.time()),
            expires_in=3600,
        )
        oauth2_client.set_deleted_at()
        await save_fixture(oauth2_client)

        result = await oauth2_token_service.get_by_access_token(
            session, "polar_at_u_123"
        )

        assert result is None

    async def test_deleted_platform(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        platform: Platform,
    ) -> None:
        await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_p_123",
            refresh_token=None,
            scopes=["openid"],
            platform=platform,
            issued_at=int(time.time()),
            expires_in=3600,
        )
        platform.set_deleted_at()
        await save_fixture(platform)

        result = await oauth2_token_service.get_by_access_token(
            session, "polar_at_p_123"
        )

        assert result is None

    async def test_revoked_token(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
    ) -> None:
        await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_123",
            refresh_token="polar_rt_u_123",
            scopes=["openid"],
            user=user,
            access_token_revoked_at=int(time.time()),
            refresh_token_revoked_at=int(time.time()),
            issued_at=int(time.time()),
            expires_in=3600,
        )

        result = await oauth2_token_service.get_by_access_token(
            session, "polar_at_u_123"
        )
        assert result is None

    async def test_expired_token(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
    ) -> None:
        await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_123",
            refresh_token="polar_rt_u_123",
            scopes=["openid"],
            user=user,
            issued_at=int(time.time()) - 7200,
            expires_in=3600,
        )

        result = await oauth2_token_service.get_by_access_token(
            session, "polar_at_u_123"
        )
        assert result is None


@pytest.mark.anyio
class TestDeleteExpired:
    async def test_deletes_expired_without_refresh_token(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
    ) -> None:
        expired = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_expired",
            refresh_token="polar_rt_u_expired",
            scopes=["openid"],
            user=user,
            issued_at=int(time.time()) - 7200,
            expires_in=3600,
        )
        # Simulate a token without a refresh token (e.g. MCP web grant).
        expired.refresh_token = None  # pyright: ignore
        await save_fixture(expired)

        await oauth2_token_service.delete_expired(session)

        deleted = await session.get(OAuth2Token, expired.id)
        assert deleted is None

    async def test_retains_exchanged_token_until_subject_token_expired(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
    ) -> None:
        expired = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_exchanged",
            refresh_token=None,
            scopes=["openid"],
            user=user,
            issued_at=int(time.time()) - 7200,
            expires_in=3600,
        )
        expired.nonce = "subject-token-jti"
        expired.subject_token_expires_at = int(time.time()) + 3600
        await save_fixture(expired)

        await oauth2_token_service.delete_expired(session)
        assert await session.get(OAuth2Token, expired.id) is not None

        expired.subject_token_expires_at = int(time.time()) - 60
        await save_fixture(expired)

        await oauth2_token_service.delete_expired(session)

        deleted = await session.get(OAuth2Token, expired.id)
        assert deleted is None

    async def test_retains_rotated_token_until_family_revoked(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
    ) -> None:
        expired = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_revoked",
            refresh_token="polar_rt_u_revoked",
            scopes=["openid"],
            user=user,
            issued_at=int(time.time()) - 7200,
            expires_in=3600,
            refresh_token_revoked_at=int(time.time()) - 7200,
        )
        active = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_active",
            refresh_token="polar_rt_u_active",
            scopes=["openid"],
            user=user,
        )
        expired.refresh_token_family_id = active.refresh_token_family_id = expired.id
        await save_fixture(expired)
        await save_fixture(active)

        await oauth2_token_service.delete_expired(session)
        assert await session.get(OAuth2Token, expired.id) is not None

        active.refresh_token_revoked_at = int(time.time())  # pyright: ignore
        await save_fixture(active)

        await oauth2_token_service.delete_expired(session)

        deleted = await session.get(OAuth2Token, expired.id)
        assert deleted is None

    async def test_preserves_active_refresh_token(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
    ) -> None:
        expired = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_refreshable",
            refresh_token="polar_rt_u_refreshable",
            scopes=["openid"],
            user=user,
            issued_at=int(time.time()) - 7200,
            expires_in=3600,
        )

        await oauth2_token_service.delete_expired(session)

        preserved = await session.get(OAuth2Token, expired.id)
        assert preserved is not None

    async def test_preserves_valid_token(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
    ) -> None:
        valid = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_valid",
            refresh_token="polar_rt_u_valid",
            scopes=["openid"],
            user=user,
            issued_at=int(time.time()),
            expires_in=3600,
        )
        valid.refresh_token = None  # pyright: ignore
        await save_fixture(valid)

        await oauth2_token_service.delete_expired(session)

        preserved = await session.get(OAuth2Token, valid.id)
        assert preserved is not None


@pytest.mark.anyio
class TestRevokeForSSOEnforcement:
    async def test_revokes_token_scoped_to_org(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
        organization: Organization,
    ) -> None:
        token = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_sso1",
            refresh_token="polar_rt_u_sso1",
            scopes=["openid"],
            user=user,
            organizations=[organization],
        )

        await oauth2_token_service.revoke_for_sso_enforcement(session, organization.id)

        await session.refresh(token)
        assert token.access_token_revoked_at
        assert token.refresh_token_revoked_at

    async def test_revokes_token_scoped_to_multiple_orgs(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        # Revoked even though it also covers a non-enforced org.
        token = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_sso2",
            refresh_token="polar_rt_u_sso2",
            scopes=["openid"],
            user=user,
            organizations=[organization, organization_second],
        )

        await oauth2_token_service.revoke_for_sso_enforcement(session, organization.id)

        await session.refresh(token)
        assert token.access_token_revoked_at

    async def test_ignores_token_scoped_to_other_org(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        token = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_sso4",
            refresh_token="polar_rt_u_sso4",
            scopes=["openid"],
            user=user,
            organizations=[organization_second],
        )

        await oauth2_token_service.revoke_for_sso_enforcement(session, organization.id)

        await session.refresh(token)
        assert not token.access_token_revoked_at

    async def test_ignores_unrestricted_token(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
        organization: Organization,
    ) -> None:
        # No org rows == unrestricted; handled at request time, not revoked here.
        token = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_sso5",
            refresh_token="polar_rt_u_sso5",
            scopes=["openid"],
            user=user,
        )

        await oauth2_token_service.revoke_for_sso_enforcement(session, organization.id)

        await session.refresh(token)
        assert not token.access_token_revoked_at

    async def test_leaves_fully_revoked_token_untouched(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        oauth2_client: OAuth2Client,
        user: User,
        organization: Organization,
    ) -> None:
        token = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_sso6",
            refresh_token="polar_rt_u_sso6",
            scopes=["openid"],
            user=user,
            organizations=[organization],
            access_token_revoked_at=1,
            refresh_token_revoked_at=1,
        )

        await oauth2_token_service.revoke_for_sso_enforcement(session, organization.id)

        await session.refresh(token)
        assert token.access_token_revoked_at == 1
        assert token.refresh_token_revoked_at == 1
