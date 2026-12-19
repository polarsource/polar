import uuid
from unittest.mock import MagicMock

import pytest
from fakeredis import FakeAsyncRedis, FakeRedis
from pytest_mock import MockerFixture
from redis import ConnectionPool
from redis.exceptions import RedisError

from polar.worker._debounce import (
    DebounceContext,
    DebounceMiddleware,
    check_debounce,
    finalize_debounce,
    now_timestamp,
    release_debounce_keys,
    set_debounce_key,
)

KEY = "debounce:test:key"


def make_actor(**options: object) -> MagicMock:
    actor = MagicMock()
    actor.options = options
    actor.queue_name = "low_priority"
    actor.actor_name = "dummy"
    return actor


@pytest.fixture
def fake_redis() -> FakeAsyncRedis:
    return FakeAsyncRedis(decode_responses=True)


class TestSetDebounceKey:
    def test_no_debounce_key_factory(self) -> None:
        """Actor without debounce_key option returns None immediately."""
        actor = make_actor()
        pipeline = MagicMock()

        result = set_debounce_key(pipeline, actor, "msg-1", (), {})

        assert result is None
        pipeline.hset.assert_not_called()

    def test_factory_returns_none_skips_debounce(self) -> None:
        """When the debounce_key factory returns None, skip debouncing entirely."""

        def selective_key(kind: str, item_id: uuid.UUID) -> str | None:
            if kind != "debounce_me":
                return None
            return f"test:{kind}:{item_id}"

        actor = make_actor(debounce_key=selective_key)
        item_id = uuid.uuid4()
        pipeline = MagicMock()

        result = set_debounce_key(pipeline, actor, "msg-1", ("other_kind", item_id), {})

        assert result is None
        pipeline.hset.assert_not_called()

    @pytest.mark.anyio
    async def test_factory_returns_key_sets_debounce(
        self, fake_redis: FakeAsyncRedis
    ) -> None:
        """When the factory returns a key, Redis state is set and delay is returned."""

        def selective_key(kind: str, item_id: uuid.UUID) -> str | None:
            if kind != "debounce_me":
                return None
            return f"test:{kind}:{item_id}"

        actor = make_actor(debounce_key=selective_key, debounce_min_threshold=2)
        item_id = uuid.uuid4()

        async with fake_redis.pipeline() as pipeline:
            result = set_debounce_key(
                pipeline, actor, "msg-1", ("debounce_me", item_id), {}
            )
            assert await pipeline.execute() == [1]

        assert result is not None
        key, delay = result
        assert key == f"debounce:test:debounce_me:{item_id}"
        assert delay == 2000  # 2 seconds * 1000ms
        assert await fake_redis.hget(key, "message_id") == "msg-1"

    @pytest.mark.anyio
    async def test_delay_longer_than_debounce_is_kept(
        self, fake_redis: FakeAsyncRedis
    ) -> None:
        actor = make_actor(debounce_key=lambda: "test:key", debounce_min_threshold=2)

        async with fake_redis.pipeline() as pipeline:
            result = set_debounce_key(pipeline, actor, "msg-1", (), {}, 5000)

        assert result == ("debounce:test:key", 5000)


@pytest.mark.anyio
class TestSetDebounceKeyPendingOwner:
    async def enqueue(
        self,
        redis: FakeAsyncRedis,
        message_id: str,
        *args: str,
        debounce_min_threshold: int = 15,
    ) -> int:
        actor = make_actor(
            debounce_key=lambda *args: "test:key",
            debounce_min_threshold=debounce_min_threshold,
        )
        async with redis.pipeline() as pipeline:
            set_debounce_key(pipeline, actor, message_id, args, {})
            [sent] = await pipeline.execute()
        return sent

    async def test_skips_while_owner_has_not_started(
        self, fake_redis: FakeAsyncRedis
    ) -> None:
        assert await self.enqueue(fake_redis, "owner") == 1
        enqueue_timestamp = await fake_redis.hget(KEY, "enqueue_timestamp")

        assert await self.enqueue(fake_redis, "second") == 0

        assert await fake_redis.hget(KEY, "message_id") == "owner"
        assert await fake_redis.hget(KEY, "enqueue_timestamp") == enqueue_timestamp
        assert await check_debounce(fake_redis, make_actor(), "owner", KEY) is not None

    async def test_skips_in_the_same_flush(self, fake_redis: FakeAsyncRedis) -> None:
        actor = make_actor(debounce_key=lambda: "test:key")
        async with fake_redis.pipeline() as pipeline:
            set_debounce_key(pipeline, actor, "owner", (), {})
            set_debounce_key(pipeline, actor, "second", (), {})
            assert await pipeline.execute() == [1, 0]

    async def test_sends_when_owner_may_have_started(
        self, fake_redis: FakeAsyncRedis
    ) -> None:
        await self.enqueue(fake_redis, "owner")
        await fake_redis.hset(KEY, "pending_until", 0)

        assert await self.enqueue(fake_redis, "second") == 1

        assert await fake_redis.hget(KEY, "message_id") == "second"
        assert await self.enqueue(fake_redis, "third") == 0

    async def test_sends_when_owner_executed(self, fake_redis: FakeAsyncRedis) -> None:
        await self.enqueue(fake_redis, "owner")
        await fake_redis.hset(KEY, "executed", 1)

        assert await self.enqueue(fake_redis, "second") == 1

    async def test_sends_when_key_expired(self, fake_redis: FakeAsyncRedis) -> None:
        await self.enqueue(fake_redis, "owner")
        await fake_redis.delete(KEY)

        assert await self.enqueue(fake_redis, "second") == 1

    async def test_sends_when_payload_differs(self, fake_redis: FakeAsyncRedis) -> None:
        await self.enqueue(fake_redis, "owner", "a")

        assert await self.enqueue(fake_redis, "second", "b") == 1

        assert await fake_redis.hget(KEY, "message_id") == "second"

    async def test_sends_when_owner_set_without_pending_state(
        self, fake_redis: FakeAsyncRedis
    ) -> None:
        await self.enqueue(fake_redis, "owner")
        await fake_redis.hset(KEY, "message_id", "previous_version")

        assert await self.enqueue(fake_redis, "second") == 1

    async def test_sends_when_delay_is_within_margin(
        self, fake_redis: FakeAsyncRedis
    ) -> None:
        await self.enqueue(fake_redis, "owner", debounce_min_threshold=1)

        assert await self.enqueue(fake_redis, "second", debounce_min_threshold=1) == 1


@pytest.mark.anyio
class TestReleaseDebounceKeys:
    async def test_releases_owner(self, fake_redis: FakeAsyncRedis) -> None:
        actor = make_actor(debounce_key=lambda: "test:key")
        async with fake_redis.pipeline() as pipeline:
            set_debounce_key(pipeline, actor, "owner", (), {})
            await pipeline.execute()

        await release_debounce_keys(fake_redis, [(KEY, "owner")])

        async with fake_redis.pipeline() as pipeline:
            set_debounce_key(pipeline, actor, "second", (), {})
            assert await pipeline.execute() == [1]

    async def test_redis_error_is_logged_not_raised(
        self, fake_redis: FakeAsyncRedis, mocker: MockerFixture
    ) -> None:
        mocker.patch.object(fake_redis, "pipeline", side_effect=RedisError)
        log_warning = mocker.patch("polar.worker._debounce.log.warning")

        await release_debounce_keys(fake_redis, [(KEY, "owner")])

        log_warning.assert_called_once_with(
            "polar.worker.debounce_release_failed", debounce_keys=[KEY], error=""
        )

    async def test_keeps_newer_owner(self, fake_redis: FakeAsyncRedis) -> None:
        actor = make_actor(debounce_key=lambda: "test:key")
        async with fake_redis.pipeline() as pipeline:
            set_debounce_key(pipeline, actor, "owner", (), {})
            await pipeline.execute()

        await release_debounce_keys(fake_redis, [(KEY, "previous")])

        async with fake_redis.pipeline() as pipeline:
            set_debounce_key(pipeline, actor, "second", (), {})
            assert await pipeline.execute() == [0]


@pytest.mark.anyio
class TestCheckDebounce:
    async def test_missing_hash_runs(self, fake_redis: FakeAsyncRedis) -> None:
        actor = make_actor()

        context = await check_debounce(fake_redis, actor, "msg-1", "debounce:test:key")

        assert context == DebounceContext(
            debounce_key="debounce:test:key", message_id="msg-1", enqueue_timestamp=None
        )

    async def test_executed_skips(self, fake_redis: FakeAsyncRedis) -> None:
        actor = make_actor(debounce_key=lambda: "test:key")
        async with fake_redis.pipeline() as pipeline:
            debounce = set_debounce_key(pipeline, actor, "owner", (), {})
            await pipeline.execute()
        assert debounce is not None
        key, _ = debounce
        await fake_redis.hset(key, "executed", 1)

        assert await check_debounce(fake_redis, actor, "owner", key) is None

    async def test_owner_runs(self, fake_redis: FakeAsyncRedis) -> None:
        actor = make_actor(debounce_key=lambda: "test:key")
        async with fake_redis.pipeline() as pipeline:
            debounce = set_debounce_key(pipeline, actor, "owner", (), {})
            await pipeline.execute()
        assert debounce is not None
        key, _ = debounce

        context = await check_debounce(fake_redis, actor, "owner", key)

        assert context is not None
        assert context.enqueue_timestamp is not None
        assert not context.max_threshold_execution

    async def test_non_owner_skips(self, fake_redis: FakeAsyncRedis) -> None:
        actor = make_actor(debounce_key=lambda: "test:key")
        async with fake_redis.pipeline() as pipeline:
            debounce = set_debounce_key(pipeline, actor, "owner", (), {})
            await pipeline.execute()
        assert debounce is not None
        key, _ = debounce

        assert await check_debounce(fake_redis, actor, "other", key) is None

    async def test_non_owner_past_max_threshold_runs(
        self, fake_redis: FakeAsyncRedis
    ) -> None:
        actor = make_actor(debounce_key=lambda: "test:key", debounce_max_threshold=5)
        async with fake_redis.pipeline() as pipeline:
            debounce = set_debounce_key(pipeline, actor, "owner", (), {})
            await pipeline.execute()
        assert debounce is not None
        key, _ = debounce
        await fake_redis.hset(key, "enqueue_timestamp", now_timestamp() - 10)

        context = await check_debounce(fake_redis, actor, "other", key)

        assert context is not None
        assert context.max_threshold_execution


@pytest.mark.anyio
class TestFinalizeDebounce:
    async def test_success_marks_executed(self, fake_redis: FakeAsyncRedis) -> None:
        actor = make_actor(debounce_key=lambda: "test:key")
        async with fake_redis.pipeline() as pipeline:
            debounce = set_debounce_key(pipeline, actor, "owner", (), {})
            await pipeline.execute()
        assert debounce is not None
        key, _ = debounce
        context = await check_debounce(fake_redis, actor, "owner", key)
        assert context is not None

        await finalize_debounce(fake_redis, actor, context, None)

        assert await fake_redis.hget(key, "executed") == "1"
        assert not await fake_redis.hexists(key, "enqueue_timestamp")
        assert await fake_redis.ttl(key) > 0

    async def test_exception_does_not_mark_executed(
        self, fake_redis: FakeAsyncRedis
    ) -> None:
        actor = make_actor(debounce_key=lambda: "test:key")
        async with fake_redis.pipeline() as pipeline:
            debounce = set_debounce_key(pipeline, actor, "owner", (), {})
            await pipeline.execute()
        assert debounce is not None
        key, _ = debounce
        context = await check_debounce(fake_redis, actor, "owner", key)
        assert context is not None

        await finalize_debounce(fake_redis, actor, context, ValueError("boom"))

        assert await fake_redis.hget(key, "executed") == "0"
        assert await fake_redis.hexists(key, "enqueue_timestamp")

    async def test_max_threshold_execution_bumps_window_even_on_failure(
        self, fake_redis: FakeAsyncRedis
    ) -> None:
        actor = make_actor(debounce_key=lambda: "test:key", debounce_max_threshold=5)
        async with fake_redis.pipeline() as pipeline:
            debounce = set_debounce_key(pipeline, actor, "owner", (), {})
            await pipeline.execute()
        assert debounce is not None
        key, _ = debounce
        old_timestamp = now_timestamp() - 10
        await fake_redis.hset(key, "enqueue_timestamp", old_timestamp)
        context = await check_debounce(fake_redis, actor, "other", key)
        assert context is not None

        await finalize_debounce(fake_redis, actor, context, ValueError("boom"))

        bumped_timestamp = await fake_redis.hget(key, "enqueue_timestamp")
        assert bumped_timestamp is not None
        assert int(bumped_timestamp) > old_timestamp
        assert await fake_redis.hget(key, "executed") == "0"
        assert await fake_redis.ttl(key) > 0

    async def test_newer_enqueue_during_run_still_executes(
        self, fake_redis: FakeAsyncRedis
    ) -> None:
        actor = make_actor(debounce_key=lambda: "test:key")
        async with fake_redis.pipeline() as pipeline:
            debounce = set_debounce_key(pipeline, actor, "first", (), {})
            await pipeline.execute()
        assert debounce is not None
        key, _ = debounce
        await fake_redis.hset(key, "pending_until", 0)
        context = await check_debounce(fake_redis, actor, "first", key)
        assert context is not None

        async with fake_redis.pipeline() as pipeline:
            set_debounce_key(pipeline, actor, "second", (), {})
            await pipeline.execute()
        await finalize_debounce(fake_redis, actor, context, None)

        assert await check_debounce(fake_redis, actor, "second", key) is not None

    async def test_expired_hash_leaves_no_key(self, fake_redis: FakeAsyncRedis) -> None:
        actor = make_actor()
        context = DebounceContext(
            debounce_key="debounce:test:key", message_id="owner", enqueue_timestamp=None
        )

        await finalize_debounce(fake_redis, actor, context, None)

        assert await fake_redis.exists("debounce:test:key") == 0


class TestDebounceMiddlewareAfterProcessMessage:
    def test_newer_enqueue_during_run_still_executes(
        self, mocker: MockerFixture
    ) -> None:
        sync_redis = FakeRedis()
        middleware = DebounceMiddleware(ConnectionPool())
        mocker.patch.object(middleware, "_redis", sync_redis)
        key = "debounce:test:key"
        sync_redis.hset(
            key,
            mapping={
                "message_id": "second",
                "executed": 0,
                "enqueue_timestamp": now_timestamp(),
            },
        )
        message = MagicMock(
            message_id="first",
            options={"debounce_key": key, "debounce_enqueue_timestamp": None},
        )

        middleware.after_process_message(MagicMock(), message, exception=None)

        assert sync_redis.hget(key, "executed") == b"0"
