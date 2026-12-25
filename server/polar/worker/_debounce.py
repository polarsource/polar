import dataclasses
import hashlib
import json
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Never, cast

import dramatiq
import redis
import redis.asyncio
import redis.exceptions as redis_exceptions
import structlog
from pydantic_core import to_jsonable_python

from polar.config import settings
from polar.logging import Logger
from polar.observability import TASK_DEBOUNCE_DELAY, TASK_DEBOUNCED
from polar.redis import SyncFailoverRedis

from ._sqs import MAX_DELAY_SECONDS

if TYPE_CHECKING:
    from ._enqueue import JSONSerializable

RedisAsyncIO = redis.asyncio.Redis
RedisAsyncIOPipeline = redis.asyncio.client.Pipeline

log: Logger = structlog.get_logger()

DEBOUNCE_KEY_TTL = timedelta(hours=1)

# A newer enqueue takes ownership of the key; it must still run.
MARK_EXECUTED_IF_OWNER_SCRIPT = """
if redis.call("HGET", KEYS[1], "message_id") == ARGV[1] then
    redis.call("HSET", KEYS[1], "executed", 1)
    redis.call("HDEL", KEYS[1], "enqueue_timestamp")
end
"""
"""
The TTL for debounce keys, a fail-safe to avoid keys being stuck in Redis.
"""

DEBOUNCE_KEY_PREFIX = "debounce:"
"""
Implicitly added prefix to avoid collisions in Redis.
"""

PENDING_DELIVERY_MARGIN_MS = 1000
"""
Kept off the owner's delay before considering it may have started, to absorb
clock skew and the SQS rounding of delays to the second.
"""

# KEYS[1]: debounce key
# ARGV: message_id, payload digest, now (ms), pending until (ms),
# enqueue timestamp (s), TTL (s)
SET_DEBOUNCE_KEY_SCRIPT = """
local owner = redis.call("HGET", KEYS[1], "message_id")
if owner
    and redis.call("HGET", KEYS[1], "executed") == "0"
    and redis.call("HGET", KEYS[1], "pending") == owner .. ":" .. ARGV[2]
    and tonumber(redis.call("HGET", KEYS[1], "pending_until")) > tonumber(ARGV[3])
then
    return 0
end
redis.call("HSETNX", KEYS[1], "enqueue_timestamp", ARGV[5])
redis.call(
    "HSET", KEYS[1],
    "message_id", ARGV[1],
    "executed", 0,
    "pending", ARGV[1] .. ":" .. ARGV[2],
    "pending_until", ARGV[4]
)
redis.call("EXPIRE", KEYS[1], ARGV[6])
return 1
"""

RELEASE_PENDING_IF_OWNER_SCRIPT = """
if redis.call("HGET", KEYS[1], "message_id") == ARGV[1] then
    redis.call("HDEL", KEYS[1], "pending")
end
"""


def now_timestamp() -> int:
    return int(datetime.now(UTC).timestamp())


def get_debounce_key(
    actor: dramatiq.Actor[Any, Any],
    args: tuple["JSONSerializable", ...],
    kwargs: dict[str, "JSONSerializable"],
) -> str | None:
    debounce_key_factory: Callable[..., str | None] | None = actor.options.get(
        "debounce_key"
    )
    if debounce_key_factory is None:
        return None

    debounce_key = debounce_key_factory(*args, **kwargs)
    if debounce_key is None:
        return None

    return f"{DEBOUNCE_KEY_PREFIX}{debounce_key}"


def get_payload_digest(
    args: tuple["JSONSerializable", ...], kwargs: dict[str, "JSONSerializable"]
) -> str:
    payload = json.dumps(
        to_jsonable_python({"args": args, "kwargs": kwargs}), sort_keys=True
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def set_debounce_key(
    pipeline: RedisAsyncIOPipeline,
    actor: dramatiq.Actor[Any, Any],
    message_id: str,
    args: tuple["JSONSerializable", ...],
    kwargs: dict[str, "JSONSerializable"],
    delay: int | None = None,
) -> tuple[str, int] | None:
    """
    Queue the debounce update of the job in the pipeline.

    Its result is 0 when the key's owner is a job with the same payload that is
    not due yet: that owner will see the latest state, so the job doesn't need
    to be sent. Otherwise, the job becomes the owner and the result is 1.
    """
    key = get_debounce_key(actor, args, kwargs)
    if key is None:
        return None

    debounce_delay: int = (
        actor.options.get(
            "debounce_min_threshold",
            int(settings.WORKER_DEFAULT_DEBOUNCE_MIN_THRESHOLD.total_seconds()),
        )
        * 1000
    )
    delay = max(delay or 0, debounce_delay)

    now_ms = int(datetime.now(UTC).timestamp() * 1000)
    pending_window = min(delay, MAX_DELAY_SECONDS * 1000) - PENDING_DELIVERY_MARGIN_MS
    pipeline.eval(
        SET_DEBOUNCE_KEY_SCRIPT,
        1,
        key,
        message_id,
        get_payload_digest(args, kwargs),
        now_ms,
        now_ms + pending_window,
        now_timestamp(),
        int(DEBOUNCE_KEY_TTL.total_seconds()),
    )

    log.debug("Set debounce key", key=key, delay=delay)

    return key, delay


async def release_debounce_keys(
    redis: RedisAsyncIO, owners: Iterable[tuple[str, str]]
) -> None:
    """Let the next enqueues be sent when their pending owners failed to be."""
    owners = list(owners)
    try:
        async with redis.pipeline(transaction=False) as pipeline:
            for debounce_key, message_id in owners:
                pipeline.eval(
                    RELEASE_PENDING_IF_OWNER_SCRIPT, 1, debounce_key, message_id
                )
            await pipeline.execute()
    except redis_exceptions.RedisError as e:
        log.warning(
            "polar.worker.debounce_release_failed",
            debounce_keys=[debounce_key for debounce_key, _ in owners],
            error=str(e),
        )


@dataclasses.dataclass
class DebounceContext:
    debounce_key: str
    message_id: str
    enqueue_timestamp: int | None
    max_threshold_execution: bool = False


async def check_debounce(
    redis: RedisAsyncIO,
    actor: dramatiq.Actor[Any, Any],
    message_id: str,
    debounce_key: str,
) -> DebounceContext | None:
    log.debug("Checking debounce key", debounce_key=debounce_key)

    debounce_data = await redis.hgetall(debounce_key)
    if not debounce_data:
        return DebounceContext(
            debounce_key=debounce_key, message_id=message_id, enqueue_timestamp=None
        )

    if int(debounce_data.get("executed", 0)):
        log.debug("Debounce key already executed, skipping", debounce_key=debounce_key)
        TASK_DEBOUNCED.labels(queue=actor.queue_name, task_name=actor.actor_name).inc()
        return None

    message_owner = debounce_data["message_id"]
    enqueue_timestamp = int(debounce_data["enqueue_timestamp"])

    if message_owner == message_id:
        return DebounceContext(
            debounce_key=debounce_key,
            message_id=message_id,
            enqueue_timestamp=enqueue_timestamp,
        )

    max_threshold: int = actor.options.get(
        "debounce_max_threshold",
        int(settings.WORKER_DEFAULT_DEBOUNCE_MAX_THRESHOLD.total_seconds()),
    )
    if enqueue_timestamp + max_threshold < now_timestamp():
        log.info(
            "Max debounce threshold reached, executing",
            debounce_key=debounce_key,
            owner_message_id=message_owner,
        )
        return DebounceContext(
            debounce_key=debounce_key,
            message_id=message_id,
            enqueue_timestamp=enqueue_timestamp,
            max_threshold_execution=True,
        )

    log.info(
        "Debounce owned by another message, skipping",
        debounce_key=debounce_key,
        owner_message_id=message_owner,
    )
    TASK_DEBOUNCED.labels(queue=actor.queue_name, task_name=actor.actor_name).inc()
    return None


async def finalize_debounce(
    redis: RedisAsyncIO,
    actor: dramatiq.Actor[Any, Any],
    context: DebounceContext,
    exception: BaseException | None,
) -> None:
    debounce_key = context.debounce_key
    if context.enqueue_timestamp is not None:
        delay = now_timestamp() - context.enqueue_timestamp
        TASK_DEBOUNCE_DELAY.labels(
            queue=actor.queue_name, task_name=actor.actor_name
        ).observe(delay)

    if context.max_threshold_execution:
        log.debug(
            "Bumping debounce key enqueue timestamp after max threshold execution",
            debounce_key=debounce_key,
        )
        async with redis.pipeline(transaction=True) as pipe:
            await pipe.hset(debounce_key, "enqueue_timestamp", now_timestamp())
            await pipe.expire(debounce_key, DEBOUNCE_KEY_TTL)
            await pipe.execute()
    elif exception is None and context.enqueue_timestamp is not None:
        log.debug("Marking debounce key as executed", debounce_key=debounce_key)
        await redis.eval(
            MARK_EXECUTED_IF_OWNER_SCRIPT, 1, debounce_key, context.message_id
        )


class DebounceMiddleware(dramatiq.Middleware):
    """
    Middleware allowing to debounce tasks.
    """

    def __init__(self, redis_pool: redis.ConnectionPool) -> None:
        self._redis = SyncFailoverRedis(
            connection_pool=redis_pool, decode_responses=False
        )

    @property
    def actor_options(self) -> set[str]:
        return {"debounce_key", "debounce_min_threshold", "debounce_max_threshold"}

    @property
    def ephemeral_options(self) -> set[str]:
        return {"debounce_enqueue_timestamp"}

    def before_process_message(
        self, broker: dramatiq.Broker, message: dramatiq.MessageProxy
    ) -> None:
        debounce_key = message.options.get("debounce_key")
        if debounce_key is None:
            return

        log.debug("Checking debounce key", debounce_key=debounce_key)

        debounce_data = self._redis.hgetall(debounce_key)
        if not debounce_data:
            return

        # Already executed in this debounce window
        if int(debounce_data.get(b"executed", 0)):
            log.debug(
                "Debounce key already executed, skipping", debounce_key=debounce_key
            )
            self._skip_debounced(message)

        message_owner = cast(bytes, debounce_data[b"message_id"]).decode("utf-8")
        enqueue_timestamp = int(debounce_data[b"enqueue_timestamp"])
        message.options["debounce_enqueue_timestamp"] = enqueue_timestamp

        # Owner always executes
        if message_owner == message.message_id:
            return

        # Not owner: check max threshold
        max_threshold = self._get_debounce_max_threshold(broker, message)
        if enqueue_timestamp + max_threshold < now_timestamp():
            log.info(
                "Max debounce threshold reached, executing",
                debounce_key=debounce_key,
                owner_message_id=message_owner,
            )
            message.options["debounce_max_threshold_execution"] = True
            return

        # Not owner, max threshold not reached: skip
        log.info(
            "Debounce owned by another message, skipping",
            debounce_key=debounce_key,
            owner_message_id=message_owner,
        )
        self._skip_debounced(message)

    def after_skip_message(
        self, broker: dramatiq.Broker, message: dramatiq.MessageProxy
    ) -> None:
        message.options.pop("debounce_enqueue_timestamp", None)
        message.options.pop("debounce_max_threshold_execution", None)

    def after_process_message(
        self,
        broker: dramatiq.Broker,
        message: dramatiq.MessageProxy,
        *,
        result: Any = None,
        exception: BaseException | None = None,
    ) -> None:
        debounce_key = message.options.get("debounce_key")
        if debounce_key is None:
            return

        enqueue_timestamp: int | None = message.options.pop(
            "debounce_enqueue_timestamp"
        )
        if enqueue_timestamp is not None:
            delay = now_timestamp() - enqueue_timestamp
            queue_name = message.queue_name or "default"
            TASK_DEBOUNCE_DELAY.labels(
                queue=queue_name, task_name=message.actor_name
            ).observe(delay)

        if message.options.pop("debounce_max_threshold_execution", False):
            log.debug(
                "Bumping debounce key enqueue timestamp after max threshold execution",
                debounce_key=debounce_key,
            )
            with self._redis.pipeline(transaction=True) as pipe:
                pipe.hset(debounce_key, "enqueue_timestamp", now_timestamp())
                pipe.expire(debounce_key, DEBOUNCE_KEY_TTL)
                pipe.execute()
        elif exception is None:
            log.debug("Marking debounce key as executed", debounce_key=debounce_key)
            self._redis.eval(
                MARK_EXECUTED_IF_OWNER_SCRIPT, 1, debounce_key, message.message_id
            )

    def _get_debounce_max_threshold(
        self, broker: dramatiq.Broker, message: dramatiq.MessageProxy
    ) -> int:
        actor = broker.get_actor(message.actor_name)
        return message.options.get(
            "debounce_max_threshold",
            actor.options.get(
                "debounce_max_threshold",
                int(settings.WORKER_DEFAULT_DEBOUNCE_MAX_THRESHOLD.total_seconds()),
            ),
        )

    def _skip_debounced(self, message: dramatiq.MessageProxy) -> Never:
        queue_name = message.queue_name or "default"
        TASK_DEBOUNCED.labels(queue=queue_name, task_name=message.actor_name).inc()
        raise dramatiq.middleware.SkipMessage()


__all__ = [
    "DebounceContext",
    "DebounceMiddleware",
    "check_debounce",
    "finalize_debounce",
    "release_debounce_keys",
    "set_debounce_key",
]
