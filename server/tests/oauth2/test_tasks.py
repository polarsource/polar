import contextlib
import time
from collections.abc import AsyncIterator
from datetime import timedelta
from uuid import uuid4

import pytest
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.kit.utils import utc_now
from polar.models import OAuth2Client, OAuth2Token, Organization, User
from polar.oauth2.repository import OAuth2ClientRepository, OAuth2TokenRepository
from polar.oauth2.tasks import oauth2_client_delete_stale, oauth2_token_delete_expired
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture, save_fixture_factory
from tests.fixtures.random_objects import create_federation_policy

from .conftest import create_oauth2_token


@pytest.fixture
def save_fixture(session: AsyncSession) -> SaveFixture:
    return save_fixture_factory(session)


@pytest.fixture(autouse=True)
def task_session(mocker: MockerFixture, session: AsyncSession) -> None:
    @contextlib.asynccontextmanager
    async def session_maker() -> AsyncIterator[AsyncSession]:
        yield session

    mocker.patch(
        "polar.worker._sqlalchemy.SQLAlchemyMiddleware.transaction",
        side_effect=session_maker,
    )


@pytest.fixture
async def oauth2_client(save_fixture: SaveFixture, user: User) -> OAuth2Client:
    oauth2_client = OAuth2Client(client_id="polar_ci_123", user=user)
    await save_fixture(oauth2_client)
    return oauth2_client


@pytest.mark.anyio
class TestOAuth2ClientDeleteStale:
    async def test_deletes_stale_clients(
        self, session: AsyncSession, save_fixture: SaveFixture
    ) -> None:
        stale = OAuth2Client(
            client_id="stale", created_at=utc_now() - timedelta(days=8)
        )
        recent = OAuth2Client(client_id="recent", created_at=utc_now())
        await save_fixture(stale)
        await save_fixture(recent)

        await oauth2_client_delete_stale()

        assert set(await session.scalars(select(OAuth2Client.id))) == {recent.id}

    async def test_keeps_federation_policy_clients(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        federation_policy = await create_federation_policy(
            save_fixture, organization=organization
        )
        oauth2_client = federation_policy.oauth2_client
        oauth2_client.created_at = utc_now() - timedelta(days=8)
        await save_fixture(oauth2_client)

        await oauth2_client_delete_stale()

        assert set(await session.scalars(select(OAuth2Client.id))) == {oauth2_client.id}

    async def test_keeps_batching_until_nothing_is_stale(
        self, mocker: MockerFixture
    ) -> None:
        delete_stale_mock = mocker.patch.object(
            OAuth2ClientRepository, "delete_stale", side_effect=[1000, 1000, 42, 0]
        )

        await oauth2_client_delete_stale()

        assert delete_stale_mock.await_count == 4


@pytest.mark.anyio
class TestOAuth2TokenDeleteExpired:
    async def test_deletes_expired_tokens(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        oauth2_client: OAuth2Client,
        user: User,
    ) -> None:
        expired = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_expired",
            refresh_token=None,
            scopes=["openid"],
            user=user,
            issued_at=int(time.time()) - 7200,
            expires_in=3600,
        )
        valid = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_valid",
            refresh_token=None,
            scopes=["openid"],
            user=user,
            issued_at=int(time.time()),
            expires_in=3600,
        )

        await oauth2_token_delete_expired()

        assert set(await session.scalars(select(OAuth2Token.id))) == {valid.id}
        assert expired.id not in set(await session.scalars(select(OAuth2Token.id)))

    async def test_advances_past_a_protected_batch_with_equal_expirations(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        oauth2_client: OAuth2Client,
        user: User,
    ) -> None:
        issued_at = int(time.time()) - 7200
        candidates = [
            await create_oauth2_token(
                save_fixture,
                client=oauth2_client,
                access_token=f"polar_at_u_expired_{i}",
                refresh_token=f"polar_rt_u_expired_{i}",
                refresh_token_revoked_at=issued_at + 1,
                scopes=["openid"],
                user=user,
                issued_at=issued_at,
                expires_in=3600,
            )
            for i in range(4)
        ]
        candidates.sort(key=lambda token: token.id)
        live = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_live",
            refresh_token="polar_rt_u_live",
            scopes=["openid"],
            user=user,
        )
        for token in [*candidates[:2], live]:
            token.refresh_token_family_id = candidates[0].id
            await save_fixture(token)

        repository = OAuth2TokenRepository.from_session(session)
        cutoff = utc_now()
        cursor = await repository.delete_expired(cutoff, limit=2)
        assert cursor == (issued_at + 3600, candidates[1].id)
        assert set(await session.scalars(select(OAuth2Token.id))) == {
            token.id for token in [*candidates, live]
        }

        cursor = await repository.delete_expired(cutoff, after=cursor, limit=2)
        assert cursor == (issued_at + 3600, candidates[3].id)
        assert set(await session.scalars(select(OAuth2Token.id))) == {
            candidates[0].id,
            candidates[1].id,
            live.id,
        }
        assert await repository.delete_expired(cutoff, after=cursor, limit=2) is None

    async def test_reuses_cutoff_and_advances_cursor(
        self, mocker: MockerFixture
    ) -> None:
        cursor = (int(time.time()), uuid4())
        delete_expired_mock = mocker.patch.object(
            OAuth2TokenRepository, "delete_expired", side_effect=[cursor, None]
        )

        await oauth2_token_delete_expired()

        first, second = delete_expired_mock.await_args_list
        assert first.kwargs["after"] is None
        assert second.kwargs["after"] == cursor
        assert first.args[0] == second.args[0]
