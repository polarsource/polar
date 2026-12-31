import asyncio
import contextlib
from collections.abc import AsyncIterator, Sequence
from uuid import UUID

import pytest
from sqlalchemy import delete, event, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.util import await_only

from polar.auth.models import AuthSubject
from polar.config import settings
from polar.kit.db.postgres import (
    AsyncSessionMaker,
    create_async_engine,
    create_async_sessionmaker,
)
from polar.models import User
from polar.models.notification_recipient import NotificationRecipient
from polar.notification_recipient.schemas import (
    NotificationRecipientCreate,
    NotificationRecipientPlatform,
)
from polar.notification_recipient.service import (
    notification_recipient as notification_recipient_service,
)
from polar.postgres import AsyncSession
from tests.fixtures.database import (
    SaveFixture,
    get_database_url,
    save_fixture_factory,
)
from tests.fixtures.random_objects import create_notification_recipient, create_user

TOKEN = "ExponentPushToken[acme]"
CREATE = NotificationRecipientCreate(
    platform=NotificationRecipientPlatform.ios, expo_push_token=TOKEN
)


async def _get_live_recipients(
    session: AsyncSession,
) -> Sequence[NotificationRecipient]:
    result = await session.scalars(
        select(NotificationRecipient).where(
            NotificationRecipient.expo_push_token == TOKEN,
            NotificationRecipient.deleted_at.is_(None),
        )
    )
    return result.all()


async def _wait_for_blocked_transaction(sessionmaker: AsyncSessionMaker) -> None:
    async with sessionmaker() as session:
        for _ in range(500):
            blocked = await session.scalar(
                text(
                    "SELECT count(*) FROM pg_locks "
                    "JOIN pg_stat_activity USING (pid) "
                    "WHERE NOT granted AND datname = current_database()"
                )
            )
            if blocked:
                return
            await asyncio.sleep(0.01)
    raise AssertionError("The second registration never waited for the first one")


@pytest.fixture
async def sessionmaker(
    worker_id: str, initialize_test_database: None
) -> AsyncIterator[AsyncSessionMaker]:
    engine = create_async_engine(
        dsn=get_database_url(worker_id),
        application_name=f"test_{worker_id}_notification_recipient_concurrency",
        pool_size=3,
        pool_recycle=settings.DATABASE_POOL_RECYCLE_SECONDS,
    )
    yield create_async_sessionmaker(engine)
    await engine.dispose()


@contextlib.asynccontextmanager
async def _committed_user(sessionmaker: AsyncSessionMaker) -> AsyncIterator[UUID]:
    async with sessionmaker() as session:
        user = await create_user(save_fixture_factory(session))
        await session.commit()

    yield user.id

    async with sessionmaker() as session:
        await session.execute(delete(User).where(User.id == user.id))
        await session.commit()


@pytest.fixture
async def committed_user_id(sessionmaker: AsyncSessionMaker) -> AsyncIterator[UUID]:
    async with _committed_user(sessionmaker) as user_id:
        yield user_id


@pytest.fixture
async def committed_other_user_id(
    sessionmaker: AsyncSessionMaker,
) -> AsyncIterator[UUID]:
    async with _committed_user(sessionmaker) as user_id:
        yield user_id


async def _register(session: AsyncSession, user_id: UUID) -> NotificationRecipient:
    user = await session.get_one(User, user_id)
    return await notification_recipient_service.create(
        session, CREATE, AuthSubject(user, set(), None)
    )


@pytest.mark.anyio
class TestCreate:
    @pytest.mark.auth
    async def test_same_token_twice(
        self, session: AsyncSession, auth_subject: AuthSubject[User]
    ) -> None:
        first = await notification_recipient_service.create(
            session, CREATE, auth_subject
        )
        second = await notification_recipient_service.create(
            session, CREATE, auth_subject
        )

        assert second.id == first.id
        assert [r.id for r in await _get_live_recipients(session)] == [first.id]

    @pytest.mark.auth
    async def test_token_registered_by_other_users(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        user_second: User,
    ) -> None:
        others = [
            await create_notification_recipient(
                save_fixture, user=other, expo_push_token=TOKEN
            )
            for other in (user_second, await create_user(save_fixture))
        ]

        recipient = await notification_recipient_service.create(
            session, CREATE, auth_subject
        )

        assert recipient.user_id == auth_subject.subject.id
        assert [r.id for r in await _get_live_recipients(session)] == [recipient.id]
        for other in others:
            await session.refresh(other)
            assert other.deleted_at is not None

    async def test_concurrent_registrations(
        self, sessionmaker: AsyncSessionMaker, committed_user_id: UUID
    ) -> None:
        async def register(session: AsyncSession) -> UUID:
            user = await session.get_one(User, committed_user_id)
            recipient = await notification_recipient_service.create(
                session, CREATE, AuthSubject(user, set(), None)
            )
            return recipient.id

        async def register_and_commit() -> UUID:
            async with sessionmaker() as session:
                recipient_id = await register(session)
                await session.commit()
                return recipient_id

        async with sessionmaker() as session:
            first_id = await register(session)
            second = asyncio.create_task(register_and_commit())
            await _wait_for_blocked_transaction(sessionmaker)
            await session.commit()

        assert await asyncio.wait_for(second, timeout=30) == first_id
        async with sessionmaker() as session:
            assert [r.id for r in await _get_live_recipients(session)] == [first_id]

    async def test_concurrent_registrations_by_two_users(
        self,
        sessionmaker: AsyncSessionMaker,
        committed_user_id: UUID,
        committed_other_user_id: UUID,
    ) -> None:
        async def register_other_and_commit() -> UUID:
            async with sessionmaker() as session:
                recipient = await _register(session, committed_other_user_id)
                await session.commit()
                return recipient.id

        async with sessionmaker() as session:
            await _register(session, committed_user_id)
            second = asyncio.create_task(register_other_and_commit())
            await _wait_for_blocked_transaction(sessionmaker)
            await session.commit()

        second_id = await asyncio.wait_for(second, timeout=30)
        async with sessionmaker() as session:
            assert [r.id for r in await _get_live_recipients(session)] == [second_id]

    async def test_deleted_while_registering_again(
        self, sessionmaker: AsyncSessionMaker, committed_user_id: UUID
    ) -> None:
        async with sessionmaker() as session:
            registered = await _register(session, committed_user_id)
            await session.commit()

        async def delete_registered() -> None:
            async with sessionmaker() as session:
                await session.execute(text("SET LOCAL lock_timeout = '200ms'"))
                user = await session.get_one(User, committed_user_id)
                # Once the registration holds the row, the deletion has to wait.
                with contextlib.suppress(DBAPIError):
                    await notification_recipient_service.delete(
                        session, AuthSubject(user, set(), None), registered.id
                    )
                    await session.commit()

        engine = sessionmaker.kw["bind"].sync_engine
        deleted = False

        def delete_after_insert(*args: object) -> None:
            nonlocal deleted
            statement = args[2]
            if not deleted and str(statement).startswith("INSERT"):
                deleted = True
                await_only(delete_registered())

        event.listen(engine, "after_cursor_execute", delete_after_insert)
        try:
            async with sessionmaker() as session:
                recipient = await _register(session, committed_user_id)
                await session.commit()
        finally:
            event.remove(engine, "after_cursor_execute", delete_after_insert)

        assert deleted
        async with sessionmaker() as session:
            assert [r.id for r in await _get_live_recipients(session)] == [recipient.id]
