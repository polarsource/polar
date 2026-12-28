from contextlib import nullcontext

import pytest
from fakeredis import FakeAsyncRedis
from pytest_mock import MockerFixture

from polar.dummy.tasks import dummy_task
from polar.worker import JobQueueManager, RedisMiddleware, SQLAlchemyMiddleware, actor
from polar.worker._broker import get_broker


@pytest.mark.anyio
@pytest.mark.parametrize("fails", [False, True])
async def test_dummy_task_uses_database_and_redis(
    redis: FakeAsyncRedis, mocker: MockerFixture, fails: bool
) -> None:
    session = mocker.AsyncMock()
    if fails:
        session.execute.side_effect = RuntimeError("query failed")

    mocker.patch.object(
        SQLAlchemyMiddleware, "get_async_session", return_value=nullcontext(session)
    )
    mocker.patch.object(RedisMiddleware, "get", return_value=redis)

    async def flush(*args: object) -> None:
        session.commit.assert_awaited_once()

    flush_mock = mocker.patch.object(JobQueueManager, "flush", side_effect=flush)

    async def flush_to_database(*args: object) -> None:
        session.commit.assert_not_awaited()

    outbox_flush = mocker.patch.object(
        JobQueueManager, "flush_to_database", side_effect=flush_to_database
    )

    if fails:
        with pytest.raises(RuntimeError, match="query failed"):
            await dummy_task(redis_key="dummy:test")
        session.rollback.assert_awaited_once()
        session.commit.assert_not_awaited()
        outbox_flush.assert_not_awaited()
        flush_mock.assert_not_awaited()
        assert await redis.get("dummy:test") is None
    else:
        await dummy_task(redis_key="dummy:test")
        session.commit.assert_awaited_once()
        outbox_flush.assert_awaited_once()
        flush_mock.assert_awaited_once()
        session.rollback.assert_not_awaited()
        assert await redis.get("dummy:test") in ("1", b"1")

    session.execute.assert_awaited_once()
    with pytest.raises(LookupError):
        SQLAlchemyMiddleware.get()


@pytest.mark.anyio
async def test_actor_on_database_free_worker(
    redis: FakeAsyncRedis, mocker: MockerFixture
) -> None:
    mocker.patch.object(RedisMiddleware, "get", return_value=redis)
    get_async_session = mocker.patch.object(SQLAlchemyMiddleware, "get_async_session")

    @actor(broker=get_broker(database=False))
    async def database_free_task() -> str:
        return "ran"

    assert await database_free_task() == "ran"
    get_async_session.assert_not_called()
