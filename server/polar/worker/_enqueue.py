import contextlib
import contextvars
import datetime
import itertools
import time
import uuid
from collections import defaultdict
from collections.abc import AsyncIterator, Callable, Iterable, Iterator, Mapping
from typing import Any, Self, cast

import dramatiq
import structlog
from dramatiq.common import dq_name
from pydantic_core import to_jsonable_python
from redis.exceptions import RedisError
from redis.typing import EncodableT, FieldT

from polar.config import settings
from polar.kit.utils import utc_now
from polar.logging import CorrelationID, Logger
from polar.models.task import TaskDict
from polar.postgres import AsyncSession
from polar.redis import Redis
from polar.tasks_outbox.repository import TaskRepository

from . import _sqs
from ._debounce import get_debounce_key, release_debounce_keys, set_debounce_key

log: Logger = structlog.get_logger()


type JSONSerializable = (
    Mapping[str, "JSONSerializable"]
    | Iterable["JSONSerializable"]
    | str
    | int
    | float
    | bool
    | uuid.UUID
    | None
)


_job_queue_manager: contextvars.ContextVar["JobQueueManager | None"] = (
    contextvars.ContextVar("polar.job_queue_manager")
)

FLUSH_BATCH_SIZE = 50

UUID_JSON_BYTES = 40
EVENT_INGESTED_CHUNK_SIZE = _sqs.MAX_JOB_PAYLOAD_BYTES // UUID_JSON_BYTES


SQS_ACTORS_WILDCARD = "*"


def resolve_sqs_actors() -> set[str]:
    """Expand the allowlist, resolving the wildcard to every declared actor."""
    if settings.WORKER_SQS_ACTORS == {SQS_ACTORS_WILDCARD}:
        return dramatiq.get_broker().get_declared_actors()
    return settings.WORKER_SQS_ACTORS


def should_route_to_sqs(actor_name: str) -> bool:
    if not settings.WORKER_SQS_ENABLED:
        return False
    actors = settings.WORKER_SQS_ACTORS
    return actors == {SQS_ACTORS_WILDCARD} or actor_name in actors


class JobQueueManager:
    __slots__ = ("_appended", "_enqueued_jobs", "_ingested_events")

    def __init__(self) -> None:
        self._enqueued_jobs: list[
            tuple[
                str,
                tuple[JSONSerializable, ...],
                dict[str, JSONSerializable],
                int | None,
            ]
        ] = []
        self._ingested_events: list[uuid.UUID] = []
        self._appended: list[tuple[str, dict[str, str], int]] = []

    def enqueue_job(
        self,
        actor: str,
        *args: JSONSerializable,
        delay: int | None = None,
        **kwargs: JSONSerializable,
    ) -> None:
        self._enqueued_jobs.append((actor, args, kwargs, delay))
        log.debug("polar.worker.job_enqueued", actor=actor, delay=delay)

    def enqueue_events(self, *event_ids: uuid.UUID) -> None:
        self._ingested_events.extend(event_ids)

    def append(
        self, stream: str, fields: dict[str, str], *, retention: datetime.timedelta
    ) -> None:
        """Append the entry to the Redis stream once flushed, after the commit, trimming
        the entries older than `retention`."""
        self._appended.append((stream, fields, int(retention.total_seconds() * 1000)))

    async def flush(
        self, broker: dramatiq.Broker, redis: Redis, session: AsyncSession | None
    ) -> None:
        try:
            await self._flush_jobs(broker, redis, session)
        finally:
            await self._publish(redis)
        self.reset()

    async def flush_to_database(
        self, broker: dramatiq.Broker, session: AsyncSession
    ) -> None:
        """
        Add tasks to the database tasks table.

        It's currently a separate operation since we want to keep the actual path
        where tasks are flushed _after_ the database transaction is committed.

        When everything is in place, this will be the only operation we do here, and
        will become the actual flush() method.
        """
        if not settings.TASKS_OUTBOX_ENABLED:
            return

        self._flush_events()

        if not self._enqueued_jobs:
            return

        tasks: list[TaskDict] = []
        for job in self._enqueued_jobs:
            actor, args, kwargs, delay_milliseconds = job
            fn: dramatiq.Actor[Any, Any] = broker.get_actor(actor)
            payload = {
                "args": args,
                "kwargs": kwargs,
            }
            debounce_key = get_debounce_key(fn, args, kwargs)
            created_at = utc_now()
            eta = created_at + datetime.timedelta(milliseconds=delay_milliseconds or 0)
            debounce_deadline = None
            if debounce_key is not None:
                min_seconds = fn.options.get(
                    "debounce_min_threshold",
                    settings.WORKER_DEFAULT_DEBOUNCE_MIN_THRESHOLD.total_seconds(),
                )
                max_seconds = fn.options.get(
                    "debounce_max_threshold",
                    settings.WORKER_DEFAULT_DEBOUNCE_MAX_THRESHOLD.total_seconds(),
                )
                debounce_deadline = created_at + datetime.timedelta(seconds=max_seconds)
                eta = min(
                    max(eta, created_at + datetime.timedelta(seconds=min_seconds)),
                    debounce_deadline,
                )
            tasks.append(
                TaskDict(
                    created_at=created_at,
                    actor=actor,
                    payload=to_jsonable_python(payload),
                    queue_name=fn.queue_name,
                    eta=eta,
                    debounce_key=debounce_key,
                    debounce_deadline=debounce_deadline,
                )
            )

        repository = TaskRepository.from_session(session)
        await repository.insert(tasks)

    async def _flush_jobs(
        self, broker: dramatiq.Broker, redis: Redis, session: AsyncSession | None
    ) -> None:
        self._flush_events()

        if not self._enqueued_jobs:
            return

        sqs_jobs = [job for job in self._enqueued_jobs if should_route_to_sqs(job[0])]
        redis_jobs = [
            job for job in self._enqueued_jobs if not should_route_to_sqs(job[0])
        ]

        queue_messages = defaultdict[str, list[tuple[str, Any]]](list)
        all_messages: list[tuple[str, str]] = []

        redis_messages: list[tuple[str, dramatiq.Message[Any], bool]] = []
        debounce_pipeline = redis.pipeline(transaction=True)
        for actor_name, args, kwargs, delay in redis_jobs:
            fn: dramatiq.Actor[Any, Any] = broker.get_actor(actor_name)
            redis_message_id = str(uuid.uuid4())

            correlation_id = CorrelationID.get()

            # Build base message without delay
            message = fn.message_with_options(
                args=args,
                kwargs=kwargs,
                redis_message_id=redis_message_id,
                source_correlation_id=correlation_id,
            )

            # Set debounce key if any
            debounce = set_debounce_key(
                debounce_pipeline, fn, message.message_id, args, kwargs, delay
            )
            if debounce is not None:
                key, delay = debounce
                message = message.copy(options={**message.options, "debounce_key": key})

            # Handle delay: convert to eta and use delayed queue
            # See https://github.com/Bogdanp/dramatiq/blob/aa91cdfcfa6d8ad957ca0afe900266617f2661f8/dramatiq/brokers/stub.py#L107-L116
            if delay is not None and delay > 0:
                current_millis = int(time.time() * 1000)
                eta = current_millis + delay
                message = message.copy(
                    queue_name=dq_name(message.queue_name),
                    options={**message.options, "eta": eta},
                )

            redis_messages.append((redis_message_id, message, debounce is not None))
        debounce_results = iter(await debounce_pipeline.execute())

        debounce_owners: list[tuple[str, str]] = []
        for redis_message_id, message, debounced in redis_messages:
            if debounced:
                if not next(debounce_results):
                    continue
                debounce_owners.append(
                    (message.options["debounce_key"], message.message_id)
                )
            queue_messages[message.queue_name].append(
                (redis_message_id, message.encode())
            )
            all_messages.append((message.actor_name, message.message_id))

        try:
            for queue_name, messages in queue_messages.items():
                for batch in itertools.batched(messages, FLUSH_BATCH_SIZE):
                    await self._batch_hset_messages(redis, queue_name, batch)
                    await self._batch_rpush_queue(
                        redis, queue_name, (message_id for message_id, _ in batch)
                    )
        except Exception:
            await release_debounce_keys(redis, debounce_owners)
            raise

        for actor_name, message_id in all_messages:
            log.debug(
                "polar.worker.job_flushed", actor=actor_name, message_id=message_id
            )

        # Send SQS last so an SQS failure can't drop the Redis jobs above.
        if sqs_jobs:
            correlation_id = CorrelationID.get()
            prepared_sqs_jobs: list[_sqs.Job] = []
            debounce_pipeline = redis.pipeline(transaction=True)
            for actor_name, args, kwargs, delay in sqs_jobs:
                fn = broker.get_actor(actor_name)
                message_id = str(uuid.uuid4())
                debounce_key: str | None = None

                debounce = set_debounce_key(
                    debounce_pipeline, fn, message_id, args, kwargs, delay
                )
                if debounce is not None:
                    debounce_key, delay = debounce

                prepared_sqs_jobs.append(
                    _sqs.Job(
                        actor_name,
                        args,
                        kwargs,
                        delay,
                        correlation_id,
                        message_id,
                        debounce_key,
                    )
                )
            debounce_results = iter(await debounce_pipeline.execute())
            sqs_jobs_to_send = [
                job
                for job in prepared_sqs_jobs
                if job.debounce_key is None or next(debounce_results)
            ]
            try:
                await _sqs.send_jobs(sqs_jobs_to_send)
            except Exception:
                await release_debounce_keys(
                    redis,
                    (
                        (job.debounce_key, job.message_id)
                        for job in sqs_jobs_to_send
                        if job.debounce_key is not None and job.message_id is not None
                    ),
                )
                raise

    def _flush_events(self) -> None:
        for chunk in itertools.batched(
            self._ingested_events, EVENT_INGESTED_CHUNK_SIZE
        ):
            self.enqueue_job("event.ingested", list(chunk))
        self._ingested_events.clear()

    async def _publish(self, redis: Redis) -> None:
        """Publish last and never raise: a lost entry must not drop or replay the
        jobs of a committed transaction. Published even when the jobs failed: the
        transaction committed all the same."""
        if not self._appended:
            return
        now = int(time.time() * 1000)
        try:
            async with redis.pipeline(transaction=False) as pipeline:
                for stream, fields, retention in self._appended:
                    pipeline.xadd(
                        stream,
                        cast(dict[FieldT, EncodableT], fields),
                        minid=now - retention,
                    )
                    # Trimming only runs on an append: a stream nothing appends to
                    # any more goes with its last entries.
                    pipeline.pexpire(stream, retention)
                await pipeline.execute()
        except RedisError:
            log.warning(
                "polar.worker.publish_failed",
                count=len(self._appended),
            )

    async def _batch_hset_messages(
        self,
        redis: Redis,
        queue_name: str,
        message_batch: Iterable[tuple[str, Any]],
    ) -> None:
        """Batch hset operations for message storage."""
        hash_key = f"dramatiq:{queue_name}.msgs"
        await redis.hset(
            hash_key,
            mapping={
                message_id: encoded_message
                for message_id, encoded_message in message_batch
            },
        )

    async def _batch_rpush_queue(
        self, redis: Redis, queue_name: str, message_ids: Iterable[str]
    ) -> None:
        """Batch rpush operations for queue entries."""
        queue_key = f"dramatiq:{queue_name}"
        await redis.rpush(queue_key, *message_ids)

    def reset(self) -> None:
        self._enqueued_jobs = []
        self._ingested_events = []
        self._appended = []

    @contextlib.contextmanager
    def discard_on_error(self) -> Iterator[None]:
        """Forget what the block enqueued if it raises.

        Pair it with a SAVEPOINT: the rows those jobs point at are rolled back
        with it, while jobs enqueued before the block are kept.
        """
        jobs, events = len(self._enqueued_jobs), len(self._ingested_events)
        appended = len(self._appended)
        try:
            yield
        except BaseException:
            del self._enqueued_jobs[jobs:]
            del self._ingested_events[events:]
            del self._appended[appended:]
            raise

    @classmethod
    def set(cls) -> "Self":
        job_queue_manager = cls()
        _job_queue_manager.set(job_queue_manager)
        return job_queue_manager

    @classmethod
    def close(cls) -> None:
        job_queue_manager = cls.get()
        job_queue_manager.reset()
        _job_queue_manager.set(None)

    @classmethod
    @contextlib.asynccontextmanager
    async def open(
        cls, broker: dramatiq.Broker, redis: Redis, session: AsyncSession | None
    ) -> AsyncIterator["Self"]:
        job_queue_manager = cls.set()
        try:
            yield job_queue_manager
            await job_queue_manager.flush(broker, redis, session)
        finally:
            cls.close()

    @classmethod
    def get(cls) -> "JobQueueManager":
        job_queue_manager = _job_queue_manager.get()
        if job_queue_manager is None:
            raise RuntimeError("JobQueueManager not initialized")
        return job_queue_manager


def enqueue_job(
    actor: str,
    *args: JSONSerializable,
    delay: int | None = None,
    **kwargs: JSONSerializable,
) -> None:
    """Enqueue a job by actor name.

    Args:
        actor: The name of the actor to enqueue.
        *args: Positional arguments to pass to the actor.
        delay: Optional delay in milliseconds before the job is processed.
        **kwargs: Keyword arguments to pass to the actor.
    """
    job_queue_manager = JobQueueManager.get()
    job_queue_manager.enqueue_job(actor, *args, delay=delay, **kwargs)


def enqueue_events(*event_ids: uuid.UUID) -> None:
    """Enqueue events to be ingested."""
    job_queue_manager = JobQueueManager.get()
    job_queue_manager.enqueue_events(*event_ids)


type BulkJobDelayCalculator = Callable[[int], int | None]


def make_bulk_job_delay_calculator(
    total_count: int,
    *,
    target_delay_ms: int = 200,
    min_delay_ms: int = 50,
    max_spread_ms: int = 300_000,
    allow_spill: bool = True,
) -> BulkJobDelayCalculator:
    """Create a delay calculator for bulk job spreading.

    When enqueueing many jobs at once (e.g., granting benefits to all customers
    of a product), this function returns a calculator that computes the appropriate
    delay for each job to spread them out over time and prevent queue saturation.

    The delay logic:
    1. If count * target_delay <= max_spread: use target_delay (200ms)
    2. If calculated delay >= min_delay: compress to fit in max_spread
    3. If calculated delay < min_delay:
       - allow_spill=True: use min_delay, accepting that total time exceeds max_spread
       - allow_spill=False: batch items together to stay within max_spread

    Args:
        total_count: The total number of items in the batch.
        target_delay_ms: Target delay between jobs in milliseconds (default: 200).
        min_delay_ms: Minimum delay floor in milliseconds (default: 50).
        max_spread_ms: Maximum total spread time in milliseconds (default: 300,000 = 5 minutes).
        allow_spill: If True, respects min_delay even if total time exceeds max_spread.
            If False, batches items together to stay within max_spread (default: True).

    Returns:
        A function that takes an index and returns the delay in milliseconds,
        or None if no delay is needed (first item).
    """

    def linear_calculator(delay_per_item: int) -> BulkJobDelayCalculator:
        def calculate_delay(index: int) -> int | None:
            delay = index * delay_per_item
            return delay or None

        return calculate_delay

    if total_count * target_delay_ms <= max_spread_ms:
        return linear_calculator(target_delay_ms)

    compressed_delay = max_spread_ms // total_count

    if compressed_delay >= min_delay_ms:
        return linear_calculator(compressed_delay)

    if allow_spill:
        return linear_calculator(min_delay_ms)

    # Batch items to stay within max_spread, using all available slots
    # Extra items go to earlier batches: 17 items / 5 slots = 4-4-3-3-3
    num_slots = (max_spread_ms // min_delay_ms) + 1  # +1 for the zero-delay slot
    base_slot_size = total_count // num_slots
    spill_slot_size = base_slot_size + 1

    num_spill_slots = total_count % num_slots
    spill_slot_switch_index = num_spill_slots * spill_slot_size

    def calculate_delay_batched(index: int) -> int | None:
        if index < spill_slot_switch_index:
            slot = index // spill_slot_size
        else:
            slot = num_spill_slots + (index - spill_slot_switch_index) // base_slot_size
        delay = slot * min_delay_ms
        return delay or None

    return calculate_delay_batched
