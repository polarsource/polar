import datetime
import functools
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from typing import Any, ParamSpec

import dramatiq
from apscheduler.triggers.cron import CronTrigger
from dramatiq import actor as _actor
from dramatiq import middleware

from polar.config import settings

# Import metrics FIRST to set PROMETHEUS_MULTIPROC_DIR before prometheus_client is imported
from polar.observability import metrics as _prometheus_metrics
from polar.observability.task_logging import register_task_logging

from ._broker import get_broker
from ._encoder import JSONEncoder
from ._enqueue import (
    BulkJobDelayCalculator,
    JobQueueManager,
    enqueue_events,
    enqueue_job,
    make_bulk_job_delay_calculator,
)
from ._httpx import HTTPXMiddleware
from ._queues import TaskPriority, TaskQueue
from ._redis import RedisMiddleware
from ._sqlalchemy import AsyncReadSessionMaker, SQLAlchemyMiddleware
from ._sqs import MAX_JOB_PAYLOAD_BYTES

_ = _prometheus_metrics  # for mypy and ruff: ensure import is used


class MaxRetriesMiddleware(dramatiq.Middleware):
    """Middleware to set the max_retries option for a message."""

    def before_process_message(
        self, broker: dramatiq.Broker, message: dramatiq.MessageProxy
    ) -> None:
        actor = broker.get_actor(message.actor_name)
        max_retries = message.options.get(
            "max_retries", actor.options.get("max_retries", settings.WORKER_MAX_RETRIES)
        )
        message.options["max_retries"] = max_retries


def get_retries() -> int:
    message = middleware.CurrentMessage.get_current_message()
    assert message is not None
    return message.options.get("retries", 0)


def can_retry() -> bool:
    message = middleware.CurrentMessage.get_current_message()
    assert message is not None
    return get_retries() < message.options["max_retries"]


def get_message_timestamp() -> datetime.datetime:
    message = middleware.CurrentMessage.get_current_message()
    assert message is not None
    timestamp = message.message_timestamp
    return datetime.datetime.fromtimestamp(timestamp / 1000.0, tz=datetime.UTC)


broker = get_broker()
dramatiq.set_broker(broker)
dramatiq.set_encoder(JSONEncoder(broker))


P = ParamSpec("P")


def actor[**P, R](
    actor_class: Callable[..., dramatiq.Actor[Any, Any]] = dramatiq.Actor,
    actor_name: str | None = None,
    queue_name: TaskQueue | None = None,
    priority: TaskPriority = TaskPriority.LOW,
    broker: dramatiq.Broker | None = None,
    **options: Any,
) -> Callable[[Callable[P, Awaitable[R]]], Callable[P, Awaitable[R]]]:
    if queue_name is None:
        match priority:
            case TaskPriority.LOW:
                queue_name = TaskQueue.LOW_PRIORITY
            case TaskPriority.MEDIUM:
                queue_name = TaskQueue.MEDIUM_PRIORITY
            case TaskPriority.HIGH:
                queue_name = TaskQueue.HIGH_PRIORITY

    def decorator(
        fn: Callable[P, Awaitable[R]],
    ) -> Callable[P, Awaitable[R]]:
        actor_broker = broker if broker is not None else dramatiq.get_broker()
        uses_database = any(
            isinstance(m, SQLAlchemyMiddleware) for m in actor_broker.middleware
        )

        @functools.wraps(fn)
        async def _wrapped_fn(*args: P.args, **kwargs: P.kwargs) -> R:

            async with SQLAlchemyMiddleware.open() if uses_database else nullcontext():
                session = SQLAlchemyMiddleware.get() if uses_database else None
                broker = dramatiq.get_broker()
                async with JobQueueManager.open(
                    broker, RedisMiddleware.get(), session
                ) as manager:
                    try:
                        r = await fn(*args, **kwargs)
                        if uses_database:
                            assert session is not None
                            await manager.flush_to_database(broker, session)
                            await session.commit()
                        return r
                    except BaseException:
                        if uses_database:
                            assert session is not None
                            await session.rollback()
                        manager.reset()
                        raise

        declared_actor = _actor(
            _wrapped_fn,  # type: ignore
            actor_class=actor_class,
            actor_name=actor_name,
            queue_name=queue_name,
            priority=priority,
            broker=actor_broker,
            **options,
        )
        register_task_logging(declared_actor)

        return _wrapped_fn

    return decorator


__all__ = [
    "MAX_JOB_PAYLOAD_BYTES",
    "AsyncReadSessionMaker",
    "BulkJobDelayCalculator",
    "CronTrigger",
    "HTTPXMiddleware",
    "JobQueueManager",
    "RedisMiddleware",
    "SQLAlchemyMiddleware",
    "TaskPriority",
    "TaskQueue",
    "actor",
    "can_retry",
    "enqueue_events",
    "enqueue_job",
    "get_message_timestamp",
    "get_retries",
    "make_bulk_job_delay_calculator",
]
