import collections.abc
import contextlib
import dataclasses
import datetime
import functools
import hashlib
import itertools
import json
import math
import time
import types
import typing
import uuid

import anyio
import httpx2
from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.metrics import Counter, Histogram, _Gauge
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import Span, StatusCode
from opentelemetry.util.types import AttributeValue
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.client import NEVER_DECODE
from redis.commands.core import AsyncScript
from redis.exceptions import (
    AuthenticationError,
    AuthorizationError,
    NoScriptError,
    RedisError,
)
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import ResponseError as RedisResponseError
from redis.exceptions import TimeoutError as RedisTimeoutError

from {{ module_name }}._redis import (
    DEFAULT_TIMEOUT,
    RedisReconnectBackoff,
    back_off,
    connect_redis,
    extend_lock,
    is_read_only,
    release_lock,
    take_lock,
)
from {{ module_name }}.auth import AsyncExchange
from {{ module_name }}.base import PolarAsyncBase, PolarError
from {{ module_name }}.logging import get_logger
from {{ module_name }}.metering.errors import (
    DropReason,
    UnknownMeterError,
    retry_after_response,
    validate_timeout,
)
from {{ module_name }}.benefit import GrantedBenefit
from {{ module_name }}.metering.events import EventInput
from {{ module_name }}.metering.meter import CustomerMeter
from {{ module_name }}.outpost.errors import (
    NotReadyError,
    PolarOutpostError,
    UnavailableRedisError,
)
from {{ module_name }}.outpost.event import Event
from {{ module_name }}.outpost.reducer import (
    BUCKET_SIZE,
    EPOCH,
    BucketStatistics,
    Reducer,
    ReducerMatcher,
    ReducerMeter,
    get_bucket_start,
    is_reducible,
    match_event,
    last_entry,
    unique_values,
    with_matchers,
)
from {{ module_name }}.outpost.state import (
    ReducerState,
    _decode,
    _is_ready,
    _statistic,
    _statistics_of,
    consumed_units,
    decode_state,
)
from {{ module_name }}.outpost.telemetry import (
    SAMPLE_RATE_ATTRIBUTE,
    TelemetryBuffer,
    create_meter_provider,
    create_tracer_provider,
    is_telemetry_enabled,
)

# The reset count of a state whose snapshot Polar did not confirm.
UNCONFIRMED = -1
MAX_CONFIRM_ATTEMPTS = 5


def _last_of(snapshot: "Snapshot") -> tuple[int, int | float] | None:
    last, last_at = snapshot.get("last"), snapshot.get("last_at")
    return None if last is None or last_at is None else (last_at, last)


def _report_local_value(
    span: Span,
    snapshot: "Snapshot",
    replaced: collections.abc.Sequence[str | bytes],
    # The state before the transaction settled confirmed events out of the pending part.
    before: collections.abc.Mapping[str | bytes, str | bytes] | None = None,
) -> None:
    decoded = [_decode(value) for value in replaced]
    fields = dict(zip(decoded[::2], decoded[1::2], strict=True))
    if "cold_until" not in fields:
        return
    previous = int(fields["cold_until"])
    local = BucketStatistics()
    buckets: dict[str, BucketStatistics] = {}
    pending: dict[str, BucketStatistics] = {}
    source = (
        fields
        if before is None
        else {_decode(field): _decode(value) for field, value in before.items()}
    )
    for field, value in source.items():
        if field.startswith("cold:"):
            setattr(local, field.removeprefix("cold:"), _statistic(value))
            continue
        kind, _, rest = field.partition(":")
        if kind not in ("bucket", "pending"):
            continue
        start, _, statistic = rest.partition(":")
        if int(start) >= snapshot["cold_until"]:
            continue
        group = buckets if kind == "bucket" else pending
        setattr(group.setdefault(start, BucketStatistics()), statistic, _statistic(value))
    # A bucket already cold before this snapshot was read by its pending part only.
    for start, bucket in buckets.items():
        local.add(
            pending.get(start, BucketStatistics()) if int(start) < previous else bucket
        )
    span.set_attributes(
        {
            "outpost.local.cold_until": previous,
            "outpost.local.count": local.count,
            "outpost.local.sum": local.sum,
            "outpost.snapshot.count": snapshot["count"],
            "outpost.snapshot.sum": snapshot["sum"],
            "outpost.snapshot.delta": local.count != snapshot["count"]
            or not math.isclose(local.sum, snapshot["sum"])
            or local.min != snapshot["min"]
            or local.max != snapshot["max"]
            or local.last != _last_of(snapshot),
        }
    )
    for statistic in ("min", "max"):
        if (value := getattr(local, statistic)) is not None:
            span.set_attribute(f"outpost.local.{statistic}", value)
        if (value := snapshot[statistic]) is not None:
            span.set_attribute(f"outpost.snapshot.{statistic}", value)


async def _call_script(
    redis: Redis, sha: str, script: str, keys: int, *arguments: typing.Any
) -> typing.Any:
    try:
        return await redis.evalsha(sha, keys, *arguments)
    except NoScriptError:
        # Redis caches the script with the first EVAL, so this happens once per server.
        return await redis.eval(script, keys, *arguments)


_P = typing.ParamSpec("_P")
_R = typing.TypeVar("_R")


def _raise_redis_unavailable(
    method: collections.abc.Callable[
        typing.Concatenate["Outpost", _P],
        "types.CoroutineType[typing.Any, typing.Any, _R]",
    ],
) -> collections.abc.Callable[
    typing.Concatenate["Outpost", _P], "types.CoroutineType[typing.Any, typing.Any, _R]"
]:
    @functools.wraps(method)
    async def wrapper(self: "Outpost", /, *args: _P.args, **kwargs: _P.kwargs) -> _R:
        try:
            return await method(self, *args, **kwargs)
        except RedisError as error:
            lost = isinstance(error, (RedisConnectionError, RedisTimeoutError))
            if not lost and not is_read_only(error):
                raise
            self._lose_redis(error)
            raise UnavailableRedisError() from error

    return wrapper


@dataclasses.dataclass
class _Read:
    outcome: str = "not_ready"


def _is_transient_error(error: BaseException) -> bool:
    if isinstance(error, BaseExceptionGroup):
        return all(_is_transient_error(inner) for inner in error.exceptions)
    if isinstance(error, (AuthenticationError, AuthorizationError)):
        return False
    return isinstance(
        error,
        (
            httpx2.HTTPError,
            OSError,
            RedisConnectionError,
            RedisTimeoutError,
        ),
    ) or is_read_only(error)


# Shared by every Outpost SDK: sdk/generator/redis/constants.toml says what each one
# means. Durations are in seconds here.
KEY_VERSION = "{{ redis_constants.outpost_key_version }}"
TIMEOUT = DEFAULT_TIMEOUT
SNAPSHOT_TIMEOUT = {{ redis_constants.outpost_snapshot_timeout / 1000 }}
CONFIRM_TIMEOUT = {{ redis_constants.outpost_confirm_timeout / 1000 }}
CONFIRM_BATCH = {{ redis_constants.outpost_confirm_batch }}
REPORT_INTERVAL = {{ redis_constants.outpost_report_interval / 1000 }}
SPAN_SAMPLE_RATE = {{ redis_constants.outpost_span_sample_rate }}
TELEMETRY_CAP = {{ redis_constants.outpost_telemetry_cap }}
RELAY_LOCK_TTL = {{ redis_constants.outpost_relay_lock_ttl / 1000 }}
POLL_INTERVAL = {{ redis_constants.outpost_poll_interval / 1000 }}
PULL_INTERVAL = {{ redis_constants.outpost_pull_interval / 1000 }}
PULL_LOCK_TTL = {{ redis_constants.outpost_pull_lock_ttl / 1000 }}
PULL_RETRY_DELAY = {{ redis_constants.outpost_pull_retry_delay / 1000 }}
MAX_PULL_RETRY_DELAY = {{ redis_constants.outpost_max_pull_retry_delay / 1000 }}
PULL_LIMIT = {{ redis_constants.outpost_pull_limit }}
PULL_CONCURRENCY = {{ redis_constants.outpost_pull_concurrency }}
SNAPSHOT_BATCH = {{ redis_constants.outpost_snapshot_batch }}
FETCH_BATCH_WINDOW = {{ redis_constants.outpost_fetch_batch_window / 1000 }}
FETCH_CONCURRENCY = {{ redis_constants.outpost_fetch_concurrency }}
FETCH_RETRY_DELAY = {{ redis_constants.outpost_fetch_retry_delay / 1000 }}
PULL_CHECK_INTERVAL = {{ redis_constants.outpost_pull_check_interval / 1000 }}

READ_STATES_SCRIPT = """
{{ redis_scripts.outpost.read_states }}"""

READ_STATES_SHA = hashlib.sha1(READ_STATES_SCRIPT.encode()).hexdigest()

PREPARE_SNAPSHOT_SCRIPT = """
{{ redis_scripts.outpost.prepare_snapshot }}"""

PREPARE_SNAPSHOT_SHA = hashlib.sha1(PREPARE_SNAPSHOT_SCRIPT.encode()).hexdigest()

PUSH_TELEMETRY_SCRIPT = """
{{ redis_scripts.outpost.push_telemetry }}"""

PUSH_TELEMETRY_SHA = hashlib.sha1(PUSH_TELEMETRY_SCRIPT.encode()).hexdigest()

WRITE_BUCKET_SCRIPT = """
{{ redis_scripts.outpost.write_bucket }}"""

WRITE_BUCKET_SHA = hashlib.sha1(WRITE_BUCKET_SCRIPT.encode()).hexdigest()

CONFIRM_SCRIPT = """
{{ redis_scripts.outpost.confirm }}"""

APPLY_SNAPSHOT_SCRIPT = """
{{ redis_scripts.outpost.apply_snapshot }}"""

COMMIT_PULL_SCRIPT = """
{{ redis_scripts.outpost.commit_pull }}"""

APPLY_GRANTS_SCRIPT = """
{{ redis_scripts.outpost.apply_grants }}"""
APPLY_GRANTS_SHA = hashlib.sha1(APPLY_GRANTS_SCRIPT.encode()).hexdigest()

READ_GRANTS_SCRIPT = """
{{ redis_scripts.outpost.read_grants }}"""
READ_GRANTS_SHA = hashlib.sha1(READ_GRANTS_SCRIPT.encode()).hexdigest()


def _throttled(
    extend: collections.abc.Callable[[], collections.abc.Awaitable[None]], ttl: float
) -> collections.abc.Callable[[], collections.abc.Awaitable[None]]:
    """Extends a lock at most once per quarter of its time to live: it stays held, and a
    page of snapshots does not cost a command each."""
    extended = time.perf_counter()

    async def renew() -> None:
        nonlocal extended
        if time.perf_counter() - extended < ttl / 4:
            return
        extended = time.perf_counter()
        await extend()

    return renew


def _confirm_arguments(
    prefix: str,
    mode: str,
    groups: collections.abc.Mapping[tuple[str, int], list[str]],
) -> tuple[list[str], list[str | int]]:
    keys: list[str] = []
    args: list[str | int] = [mode]
    for (identity, bucket_start), ids in groups.items():
        keys += [
            f"{prefix}:state:{identity}",
            f"{prefix}:pending:{identity}:{bucket_start}",
        ]
        if mode:
            keys.append(f"{prefix}:settled:{identity}:{bucket_start}")
        args += [bucket_start, len(ids), *ids]
    return keys, args


log = get_logger(__name__)

class ConfigurationBenefit(typing.TypedDict):
    id: str
    external_id: str | None
    metadata: dict[str, str | int | float | bool]


class Configuration(typing.TypedDict):
    organization_id: str
    reducers: list[Reducer]
    # Every version: a customer can hold an older one.
    benefits: typing.NotRequired[list[ConfigurationBenefit]]


class Snapshot(typing.TypedDict):
    reducer_id: str
    customer_id: str | None
    external_customer_id: str | None
    customer_exists: bool
    # The customer is billed on the reducer's meter version.
    is_billed: typing.NotRequired[bool]
    version: int
    cold_until: int
    count: int
    sum: int | float
    min: int | float | None
    max: int | float | None
    # A unique reducer's values: their 16-byte hashes in base64.
    unique_hashes: typing.NotRequired[str | None]
    # A last reducer's latest value, and its event's timestamp in microseconds.
    last: typing.NotRequired[int | float | None]
    last_at: typing.NotRequired[int | None]


class ConfirmBucket(typing.TypedDict):
    bucket_start: int
    ids: list[str]


class Confirmed(typing.TypedDict):
    buckets: list[ConfirmBucket]
    # Read with the ids: it counts exactly those.
    snapshot: Snapshot


class SnapshotBenefit(typing.TypedDict):
    id: str
    external_id: str | None
    # Both None for a grant to the customer, which counts for each of its members.
    member_id: str | None
    external_member_id: str | None


class GrantsSnapshot(typing.TypedDict):
    customer_id: str | None
    external_customer_id: str | None
    customer_exists: bool
    version: int
    benefits: list[SnapshotBenefit]


def grants_snapshots(event: typing.Any) -> list[GrantsSnapshot]:
    """The grants snapshots of a customer's state webhook: one for each of its IDs."""
    customer = event.data
    if not all(hasattr(grant, "member_id") for grant in customer.granted_benefits):
        raise ValueError(
            "customer.state_changed lists each grant's member from API version 2027-01"
        )
    benefits: list[SnapshotBenefit] = [
        {
            "id": grant.benefit_id,
            "external_id": grant.external_benefit_id,
            "member_id": grant.member_id,
            "external_member_id": grant.external_member_id,
        }
        for grant in customer.granted_benefits
    ]
    # The webhook's timestamp, on Polar's database clock like a pulled snapshot's version.
    timestamp: datetime.datetime = datetime.datetime.fromisoformat(event.timestamp)
    version = (timestamp - EPOCH) // datetime.timedelta(microseconds=1)
    identities: list[tuple[str | None, str | None]] = [(customer.id, None)]
    if customer.external_id is not None:
        identities.append((None, customer.external_id))
    return [
        {
            "customer_id": customer_id,
            "external_customer_id": external_customer_id,
            "customer_exists": customer.deleted_at is None,
            "version": version,
            "benefits": benefits,
        }
        for customer_id, external_customer_id in identities
    ]


class Changes(typing.TypedDict):
    changes: list[Snapshot]
    grants: typing.NotRequired[list[GrantsSnapshot]]
    cursor: str
    has_more: bool
    # Changes were missed: every snapshot may be stale.
    reset: bool
    configuration_changed: bool
    # Seconds.
    next_poll_in: float


# What Polar said of the pending events a snapshot seals.
@dataclasses.dataclass
class _Confirmation:
    snapshot: Snapshot
    started: float
    age: float
    messages: int = 0
    asked: int = 0
    asked_ids: dict[int, list[str]] = dataclasses.field(default_factory=dict)
    confirmed: dict[int, list[str]] = dataclasses.field(default_factory=dict)


def is_sampled(trace_id: int) -> bool:
    return (trace_id & 0xFFFFFFFF) % SPAN_SAMPLE_RATE == 0


class Outpost:
    """Reduce events locally using a Redis URL or a caller-owned Redis client."""

    def __init__(
        self,
        redis: str | Redis,
        *,
        client: httpx2.AsyncClient,
        snapshot_timeout: float = SNAPSHOT_TIMEOUT,
        confirm_timeout: float = CONFIRM_TIMEOUT,
    ) -> None:
        self._redis_source = redis
        self._client = client
        self._telemetry = is_telemetry_enabled()
        self._tracer_provider: TracerProvider | None = None
        self._tracer: trace.Tracer = trace.NoOpTracer()
        self._meter_provider: MeterProvider | None = None
        self._ingest_duration: Histogram | None = None
        self._ingest_buckets: Counter | None = None
        self._read_duration: Histogram | None = None
        self._redis_memory: _Gauge | None = None
        self._redis_keys: _Gauge | None = None
        self._stack = contextlib.AsyncExitStack()
        self._redis: Redis | None = None
        self._connection_id: str | None = None
        self._failure: PolarOutpostError | None = None
        self._failed_at = 0.0
        self._tasks: anyio.abc.TaskGroup | None = None
        self._reducers: list[Reducer] = []
        self._matchers: list[ReducerMatcher] = []
        # Every version of the organization's benefits, by ID.
        self._benefits: dict[str, ConfigurationBenefit] = {}
        # The fetches in flight, by identity: each event is set once its fetch ends.
        self._requesting: dict[str, anyio.Event] = {}
        self._telemetry_buffer = TelemetryBuffer()
        self._queued: list[str] = []
        self._fetched_poll: anyio.Event | None = None
        self._fetched_count: bytes | str | None = None
        self._configured = anyio.Event()
        self._apply_snapshot: AsyncScript | None = None
        self._confirm_script: AsyncScript | None = None
        self._commit_pull: AsyncScript | None = None
        validate_timeout(snapshot_timeout)
        self._snapshot_timeout = snapshot_timeout
        self._confirm_timeout = confirm_timeout
        # Snapshots and what they trigger run one at a time, in order.
        self._applying = anyio.Lock()
        self._pulled_at = 0.0
        self._pull_interval = PULL_INTERVAL
        self._pulling: anyio.Event | None = None
        self._relaying: anyio.Event | None = None
        self._flushing: dict[anyio.CancelScope, float] = {}
        self._pull_retry_at = 0.0
        self._redis_available = False
        self._prefix = KEY_VERSION
        # The configuration's revision in the pull hash, as of the configuration this
        # instance runs.
        self._configuration_revision: int | None = None
        # How many times Polar's changes went past their retention, as of the last read
        # of the pull hash.
        self._resets: int | None = None

    @property
    def redis_url(self) -> str | None:
        return self._redis_source if isinstance(self._redis_source, str) else None

    @classmethod
    def create(
        cls,
        polar: PolarAsyncBase,
        redis: str | Redis,
        *,
        snapshot_timeout: float = SNAPSHOT_TIMEOUT,
    ) -> typing.Self:
        return cls(
            redis=redis,
            client=polar._client._client,
            snapshot_timeout=snapshot_timeout,
        )

    @_raise_redis_unavailable
    async def __aenter__(self) -> typing.Self:
        if self._redis is not None:
            raise RuntimeError("Outpost is already connected")
        self._configured = anyio.Event()
        self._pull_retry_at = 0.0
        self._configuration_revision = None
        self._resets = None
        self._failure = None
        if self._telemetry:
            self._tracer_provider = create_tracer_provider(self._telemetry_buffer)
            self._tracer = self._tracer_provider.get_tracer("polar.outpost")
            self._meter_provider = create_meter_provider(self._telemetry_buffer)
            meter = self._meter_provider.get_meter("polar.outpost")
            self._ingest_duration = meter.create_histogram(
                "outpost.ingest.duration", unit="s"
            )
            self._ingest_buckets = meter.create_counter("outpost.ingest.buckets")
            self._read_duration = meter.create_histogram(
                "outpost.read.duration", unit="s"
            )
            self._redis_memory = meter.create_gauge("outpost.redis.memory", unit="By")
            self._redis_keys = meter.create_gauge("outpost.redis.keys")
        try:
            if isinstance(self._redis_source, str):
                with self._span("outpost.redis.connect"):
                    self._redis = await self._stack.enter_async_context(
                        connect_redis(self._redis_source, timeout=TIMEOUT)
                    )
            else:
                self._redis = self._redis_source
            self._redis_available = True
            # Keys carry the organization: organizations can share a Redis.
            await self._configure()
            self._apply_snapshot = self._redis.register_script(APPLY_SNAPSHOT_SCRIPT)
            self._confirm_script = self._redis.register_script(CONFIRM_SCRIPT)
            self._commit_pull = self._redis.register_script(COMMIT_PULL_SCRIPT)
            self._tasks = await self._stack.enter_async_context(
                anyio.create_task_group()
            )
            self._connection_id = str(uuid.uuid4())
            await self._load_pull()
            self._tasks.start_soon(self._pull_on_time)
            self._tasks.start_soon(self._report_on_time)
        except BaseException:
            try:
                if self._tasks is not None:
                    self._tasks.cancel_scope.cancel()
                await self._stack.aclose()
            finally:
                self._redis = None
                self._redis_available = False
                self._connection_id = None
                self._tasks = None
                self._reducers = []
                self._matchers = []
                self._benefits = {}
                self._apply_snapshot = None
                self._confirm_script = None
                self._commit_pull = None
                await self._shutdown_telemetry()
            raise
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None = None,
        exc_val: BaseException | None = None,
        exc_tb: types.TracebackType | None = None,
    ) -> None:
        with self._span("outpost.redis.disconnect"):
            pass
        try:
            try:
                await self._in_flight()
                # Their last exports land in the buffer, which the shared Redis takes
                # before it closes.
                await self._shutdown_telemetry()
                await self._push_telemetry()
            finally:
                if self._tasks is not None:
                    self._tasks.cancel_scope.cancel()
                await self._stack.__aexit__(exc_type, exc_val, exc_tb)
        finally:
            self._redis = None
            self._redis_available = False
            self._connection_id = None
            self._tasks = None
            self._reducers = []
            self._matchers = []
            self._benefits = {}
            self._requesting.clear()
            self._pulling = None
            self._apply_snapshot = None
            self._confirm_script = None
            self._commit_pull = None
            await self._shutdown_telemetry()

    @property
    def connection_id(self) -> str | None:
        return self._connection_id

    @property
    def connected(self) -> bool:
        return (
            self._failure is None
            and self._redis_available
            and self._configured.is_set()
        )

    def validate(self, event: EventInput) -> None:
        """Reject an event Outpost cannot reconcile with Polar.

        Raises:
            ValueError: The event has no external_id.
        """
        if not event.get("external_id"):
            raise ValueError("Outpost needs an external_id on every event")

    @_raise_redis_unavailable
    async def track(self, event: EventInput) -> None:
        self._require_running()
        started = time.perf_counter()
        outcome = "ok"
        try:
            self.validate(event)
            parsed = self._parse_event(event)
            bucket_start = get_bucket_start(parsed.timestamp)
            matches = match_event(self._matchers, parsed)
            if self._ingest_buckets is not None:
                self._ingest_buckets.add(len(matches))
            assert self._redis is not None
            if not matches:
                return
            writes: list[list[str | int | float]] = []
            for reducer_id, value in matches:
                identity = f"{parsed.external_customer_id}:{reducer_id}"
                arguments: list[str | int | float] = [
                    f"{self._prefix}:state:{identity}",
                    f"{self._prefix}:pending:{identity}:{bucket_start}",
                    f"{self._prefix}:settled:{identity}:{bucket_start}",
                    bucket_start,
                    value if value is not None else "",
                    typing.cast(str, event["external_id"]),
                ]
                writes.append(arguments)
            # Most events match one reducer: one EVALSHA writes its bucket. A pipeline only
            # pays off for several writes, and closing it costs two extra event-loop turns.
            if len(writes) == 1:
                try:
                    results = [
                        await self._redis.evalsha(WRITE_BUCKET_SHA, 3, *writes[0])
                    ]
                except NoScriptError as error:
                    results = [error]
            else:
                async with self._redis.pipeline(transaction=False) as pipeline:
                    for arguments in writes:
                        pipeline.evalsha(WRITE_BUCKET_SHA, 3, *arguments)
                    results = await pipeline.execute(raise_on_error=False)
            first_error: Exception | None = None
            for index, (arguments, result) in enumerate(
                zip(writes, results, strict=True)
            ):
                # Redis caches the script with the first EVAL, so this happens once per server.
                if isinstance(result, NoScriptError):
                    try:
                        result = results[index] = await self._redis.eval(
                            WRITE_BUCKET_SCRIPT, 3, *arguments
                        )
                    except RedisError as error:
                        result = error
                if isinstance(result, Exception) and first_error is None:
                    first_error = result
            if first_error is not None:
                raise first_error
        except BaseException:
            outcome = "error"
            raise
        finally:
            attributes = {"outpost.outcome": outcome}
            if self._ingest_duration is not None:
                self._ingest_duration.record(time.perf_counter() - started, attributes)

    @_raise_redis_unavailable
    async def meter(
        self,
        *,
        meter_id: str | None = None,
        external_meter_id: str | None = None,
        customer_id: str | None = None,
        external_customer_id: str | None = None,
    ) -> CustomerMeter | None:
        with self._measure_read("meter") as read:
            customer = self._customer_key(customer_id, external_customer_id)
            if (meter_id is None) == (external_meter_id is None):
                raise ValueError("Provide exactly one meter_id or external_meter_id")
            self._require_running()
            await self._refresh()
            versions = self._find_versions(meter_id, external_meter_id)
            if not versions:
                read.outcome = "unknown_meter"
                raise UnknownMeterError(
                    f"Outpost reduces no meter {meter_id or external_meter_id}"
                )
            reducers = [
                reducer
                for _, usage, credit in versions
                for reducer in ((usage,) if credit is None else (usage, credit))
            ]
            states = await self._read(
                customer, reducers, [_statistics_of(reducer) for reducer in reducers]
            )
            if any(state is None for state in states):
                read.outcome = "unknown_customer"
                return None
            by_reducer = {
                reducer["id"]: state
                for reducer, state in zip(reducers, states, strict=True)
                if state is not None
            }
            # A balance without its credits would read as overdrawn.
            if any(state.cold_until is None for state in by_reducer.values()):
                raise NotReadyError("Customer snapshot is not ready")
            read.outcome = "ready"
            billed = [
                version for version in versions if by_reducer[version[1]["id"]].is_billed
            ]
            # A customer moving to another version can be billed on both until Polar's
            # snapshots of the move all arrive: the current version wins. Billed on none:
            # the current one too.
            candidates = billed or versions
            meter, usage, credit = next(
                (version for version in candidates if version[0]["is_current"]),
                candidates[0],
            )
            consumed = consumed_units(
                by_reducer[usage["id"]], usage["aggregation"]["func"]
            )
            credited: int | float = 0
            if credit is not None:
                credited = consumed_units(
                    by_reducer[credit["id"]], credit["aggregation"]["func"]
                )
            return CustomerMeter(
                meter_id=meter["id"],
                customer_id=customer_id,
                external_customer_id=external_customer_id,
                consumed_units=consumed,
                credited_units=credited,
                balance=credited - consumed,
            )

    @_raise_redis_unavailable
    async def actor(
        self,
        *,
        customer_id: str | None = None,
        external_customer_id: str | None = None,
    ) -> None:
        with self._measure_read("actor") as read:
            customer = self._customer_key(customer_id, external_customer_id)
            self._require_running()
            await self._refresh()
            # Readiness alone: no statistic of any state.
            states = await self._read(
                customer, self._reducers, ["" for _ in self._reducers]
            )
            if not all(map(_is_ready, states)):
                read.outcome = "not_ready"
            elif None in states:
                read.outcome = "unknown_customer"
            else:
                read.outcome = "ready"

    @_raise_redis_unavailable
    async def benefit(
        self,
        *,
        customer_id: str | None = None,
        external_customer_id: str | None = None,
        member_id: str | None = None,
        external_member_id: str | None = None,
        benefit_id: str | None = None,
        external_benefit_id: str | None = None,
    ) -> GrantedBenefit | None:
        """The benefit the customer holds, with its metadata, or None. With a member, a
        grant to that member or to the customer counts."""
        with self._measure_read("benefit") as read:
            customer = self._customer_key(customer_id, external_customer_id)
            if (benefit_id is None) == (external_benefit_id is None):
                raise ValueError("Provide exactly one benefit_id or external_benefit_id")
            if member_id is not None and external_member_id is not None:
                raise ValueError("Provide at most one member_id or external_member_id")
            self._require_running()
            await self._refresh()
            base = (
                f"id:{benefit_id}"
                if benefit_id is not None
                else f"external:{external_benefit_id}"
            )
            if member_id is not None:
                fields = [f"{base}:", f"{base}:m:{member_id}"]
            elif external_member_id is not None:
                fields = [f"{base}:", f"{base}:x:{external_member_id}"]
            else:
                fields = [base]
            held = await self._read_grants(customer, fields)
            read.outcome = "unknown_customer" if held is None else "ready"
            if not held:
                return None
            # A benefit created since the configuration was read: its metadata comes
            # with the next one.
            benefit = self._benefits.get(
                held, {"id": held, "external_id": external_benefit_id, "metadata": {}}
            )
            return GrantedBenefit(
                id=benefit["id"],
                external_id=benefit["external_id"],
                metadata=benefit["metadata"],
            )

    @_raise_redis_unavailable
    async def _apply(self, event: typing.Any) -> None:
        """Applies a webhook event Polar sent, already checked with `validate_webhook`. A
        `customer.state_changed` replaces the grants and credits of a customer Outpost
        holds, so `benefit()` and `meter()` answer them before the next pull. Any other
        event is ignored."""
        if event.type != "customer.state_changed":
            return
        snapshots = grants_snapshots(event)
        self._require_running()
        credits = [
            (reducer["id"], meter.credited_units)
            for meter in event.data.active_meters
            if (reducer := self._find_reducer("credit", meter.meter_id)) is not None
        ]
        for snapshot in snapshots:
            await self._receive_grants(snapshot, pulled=True, resets=None)
            # Polar counts every credit, so their sum alone replaces the credit
            # reducer's state.
            for reducer_id, credited_units in credits:
                await self._receive_snapshot(
                    {
                        "reducer_id": reducer_id,
                        "customer_id": snapshot["customer_id"],
                        "external_customer_id": snapshot["external_customer_id"],
                        "customer_exists": snapshot["customer_exists"],
                        "version": snapshot["version"],
                        "cold_until": snapshot["version"],
                        "count": 0,
                        "sum": credited_units,
                        "min": None,
                        "max": None,
                    },
                    pulled=True,
                    resets=None,
                )

    async def flush(self, *, timeout: float = 30.0) -> None:
        """Wait for in-flight snapshot and customer fetch work."""
        deadline = anyio.current_time() + timeout
        for older, until in self._flushing.items():
            if until <= deadline:
                older.cancel()
        with anyio.CancelScope() as scope:
            self._flushing[scope] = deadline
            try:
                await self._in_flight(max(0.0, deadline - anyio.current_time()))
            finally:
                del self._flushing[scope]

    async def on_ack(self, events: list[EventInput]) -> None:
        assert self._confirm_script is not None
        if not (groups := self._settlements(events)):
            return
        waiting = await self._confirm_script(
            *_confirm_arguments(self._prefix, "ack", groups)
        )
        # Polar holds these events, but no snapshot counts them yet: ask for one now
        # rather than at the customer's next change, which may never come.
        identities = [identity for identity, _ in groups]
        for position in waiting:
            self._fetch(identities[position - 1])

    async def on_rejected(self, events: list[EventInput], reason: DropReason) -> None:
        if reason != "permanent_error":
            return
        assert self._confirm_script is not None
        if groups := self._settlements(events):
            await self._confirm_script(*_confirm_arguments(self._prefix, "reject", groups))

    async def flush_telemetry(self) -> bool:
        """Hands this instance's telemetry to the shared Redis, where the next pull
        sends it to Polar."""
        tracer_provider = self._tracer_provider
        meter_provider = self._meter_provider
        if tracer_provider is None or meter_provider is None:
            return True
        flushed = await anyio.to_thread.run_sync(tracer_provider.force_flush)
        flushed = await anyio.to_thread.run_sync(meter_provider.force_flush) and flushed
        await self._push_telemetry()
        return flushed

    def _require_redis(self) -> Redis:
        if self._redis is None:
            raise RuntimeError("Use Outpost inside an async with block")
        # Fail fast during an outage: the reconnect says when Redis answers again.
        if not self._redis_available:
            raise RedisConnectionError("Redis is unavailable")
        return self._redis

    def _require_running(self) -> Redis:
        """What the merchant calls fails while the instance is stopped. The pull goes
        on behind it, at its backoff: one that succeeds ends the failure."""
        if self._failure is not None:
            if self._tasks is not None:
                self._tasks.start_soon(self._refresh_quietly)
            raise self._failure
        return self._require_redis()

    def _pulled(self, at: float) -> None:
        """A pull that succeeded since the failure, on this instance or another, ends
        it."""
        self._pulled_at = at
        if self._failure is not None and at > self._failed_at:
            self._failure = None

    def _fail_unless_transient(self, error: Exception) -> None:
        if not _is_transient_error(error):
            self._fail(error)
        elif is_read_only(error):
            self._lose_redis(error)

    def _fail(self, error: Exception) -> None:
        if not isinstance(error, PolarOutpostError):
            failure = PolarOutpostError("Outpost stopped")
            failure.__cause__ = error
            error = failure
        self._failure = error
        self._failed_at = time.time()

    def _lose_redis(self, error: Exception) -> None:
        """Reads and writes fail fast until Redis answers again."""
        if not self._redis_available or self._tasks is None:
            return
        self._redis_available = False
        with self._span("outpost.redis.disconnect") as span:
            span.record_exception(error)
            span.set_status(StatusCode.ERROR)
        self._tasks.start_soon(self._reconnect)

    async def _reconnect(self) -> None:
        redis = self._redis
        assert redis is not None

        async def ignore(error: Exception) -> None:
            pass

        await redis.connection_pool.disconnect(inuse_connections=False)
        await Retry(RedisReconnectBackoff(), -1).call_with_retry(redis.ping, ignore)
        self._redis_available = True

    @property
    def _pull_key(self) -> str:
        return f"{self._prefix}:pull"

    @property
    def _pull_lock_key(self) -> str:
        return f"{self._prefix}:pull:lock"

    @property
    def _cold_key(self) -> str:
        return f"{self._prefix}:cold"

    @property
    def _cold_lock_key(self) -> str:
        return f"{self._prefix}:cold:lock"

    @property
    def _configuration_key(self) -> str:
        """Share configuration across instances using the same token or WIF resource."""
        headers = self._client.headers
        auth = self._client.auth
        sent = [
            str(self._client.base_url.join("/v1/outpost/configuration")),
            auth.resource if isinstance(auth, AsyncExchange) else headers.get("authorization"),
            headers.get("polar-organization"),
        ]
        # Compact, as JSON.stringify writes it: both SDKs share the key.
        identity = hashlib.sha256(
            json.dumps(sent, separators=(",", ":")).encode()
        ).hexdigest()
        return f"{KEY_VERSION}:configuration:{identity}"

    def _telemetry_key(self, kind: str) -> str:
        return f"{self._prefix}:telemetry:{kind}"

    def _missing_key(self, identity: str) -> str:
        return f"{self._prefix}:missing:{identity}"

    def _fetch_key(self, identity: str) -> str:
        return f"{self._prefix}:fetch:{identity}"

    async def _request(self, method: str, path: str, **kwargs: typing.Any) -> typing.Any:
        response = await self._client.request(method, path, **kwargs)
        if response.status_code in (401, 403):
            raise PolarOutpostError("Polar refused Outpost")
        response.raise_for_status()
        return response.json()

    async def _configure(
        self, source: typing.Literal["redis", "polar", "either"] = "either"
    ) -> bool:
        """From "redis", the organization's copy: each token reloads it once the pull
        hash says the configuration changed. False when Redis holds none."""
        redis = self._require_redis()
        key = (
            f"{self._prefix}:configuration"
            if source == "redis"
            else self._configuration_key
        )
        stored = None if source == "polar" else await redis.get(key)
        if not stored and source == "redis":
            return False
        configuration: Configuration = (
            json.loads(stored)
            if stored
            else await self._request("GET", "/v1/outpost/configuration")
        )
        prefix = f"{KEY_VERSION}:{configuration['organization_id']}"
        if not stored:
            dumped = json.dumps(configuration)
            await redis.set(self._configuration_key, dumped)
            # Only the pull writes the organization's copy: a fetch at start may be
            # older than it.
            if source == "polar":
                await redis.set(f"{prefix}:configuration", dumped)
        self._prefix = prefix
        self._reducers = [
            reducer for reducer in configuration["reducers"] if is_reducible(reducer)
        ]
        self._matchers = with_matchers(self._reducers)
        self._benefits = {
            benefit["id"]: benefit for benefit in configuration.get("benefits", [])
        }
        self._configured.set()
        return True

    def _find_reducer(
        self, kind: typing.Literal["usage", "credit"], meter_id: str
    ) -> Reducer | None:
        return next(
            (
                reducer
                for reducer in self._reducers
                if reducer["kind"] == kind
                and any(meter["id"] == meter_id for meter in reducer.get("meters", []))
            ),
            None,
        )

    def _find_versions(
        self, meter_id: str | None, external_meter_id: str | None
    ) -> list[tuple[ReducerMeter, Reducer, Reducer | None]]:
        """The meter its ID names, or every version sharing its external ID, with its
        usage and credit reducers."""
        return [
            (meter, usage, self._find_reducer("credit", meter["id"]))
            for usage in self._reducers
            if usage["kind"] == "usage"
            for meter in usage.get("meters", [])
            if (
                meter["id"] == meter_id
                if meter_id is not None
                else meter["external_id"] == external_meter_id
            )
        ]

    def _parse_event(self, event: EventInput) -> Event:
        customer = self._customer_key(
            event.get("customer_id"), event.get("external_customer_id")
        )
        raw_timestamp = event.get("timestamp")
        if raw_timestamp is not None:
            timestamp = datetime.datetime.fromisoformat(raw_timestamp)
        else:
            timestamp = datetime.datetime.now(datetime.UTC)
        return Event(
            name=event["name"],
            external_customer_id=customer,
            timestamp=timestamp,
            metadata=event.get("metadata", {}),
        )

    def _customer_key(
        self, customer_id: str | None, external_customer_id: str | None
    ) -> str:
        if (customer_id is None) == (external_customer_id is None):
            raise ValueError("Provide exactly one customer_id or external_customer_id")
        if customer_id is not None:
            return f"customer:{customer_id}"
        return f"external:{external_customer_id}"

    def _customer_arguments(self, customer: str) -> dict[str, str]:
        kind, identifier = customer.split(":", 1)
        return {
            "customer_id" if kind == "customer" else "external_customer_id": identifier
        }

    async def _read(
        self, customer: str, reducers: list[Reducer], statistics: list[str]
    ) -> list[ReducerState | None]:
        """Reads the customer's states from Redis. One Polar has no snapshot of yet is
        asked for once, then read again each time the fleet ends a fetch."""
        deadline = anyio.current_time() + self._snapshot_timeout
        states, fetched = await self._load(customer, reducers, statistics)
        # Polar sends no snapshot without a connection.
        if not self.connected:
            return states
        # A state confirmed before the last reset serves the read while Polar confirms
        # it again.
        for reducer, state in zip(reducers, states, strict=True):
            if not _is_ready(state) or self._is_stale(state):
                self._fetch(f"{customer}:{reducer['id']}")
        while not all(map(_is_ready, states)) and anyio.current_time() < deadline:
            count = fetched
            while count == fetched and anyio.current_time() < deadline:
                count = await self._next_fetched_count()
            states, fetched = await self._load(customer, reducers, statistics)
        return states

    async def _next_fetched_count(self) -> bytes | str | None:
        """The fleet counts the batches of cold customers it fetched. One look every
        POLL_INTERVAL, whatever the number of reads waiting on this instance."""
        if self._fetched_poll is not None:
            await self._fetched_poll.wait()
            return self._fetched_count
        self._fetched_poll = polled = anyio.Event()
        try:
            await anyio.sleep(POLL_INTERVAL)
            self._fetched_count = await self._require_running().hget(
                self._pull_key, "fetched"
            )
        finally:
            self._fetched_poll = None
            polled.set()
        return self._fetched_count

    async def _load(
        self, customer: str, reducers: list[Reducer], statistics: list[str]
    ) -> tuple[list[ReducerState | None], bytes | str | None]:
        """One command: each reducer's state, with only the statistics the read adds
        up, unless Polar does not know the customer, and the fleet's fetch count."""
        redis = self._require_running()
        keys = [self._pull_key]
        for reducer in reducers:
            identity = f"{customer}:{reducer['id']}"
            keys[-1:-1] = [
                f"{self._prefix}:state:{identity}",
                self._missing_key(identity),
            ]
        # Inline: a call through _call_script costs a read a coroutine.
        try:
            results = await redis.evalsha(READ_STATES_SHA, len(keys), *keys, *statistics)
        except NoScriptError:
            results = await redis.eval(READ_STATES_SCRIPT, len(keys), *keys, *statistics)
        fetched = results.pop()
        resets = results.pop()
        self._resets = None if resets is None else int(resets)
        now = time.time() * 1000
        states = [
            None if retry_at and float(retry_at) > now else decode_state(state)
            for retry_at, state in results
        ]
        return states, fetched

    async def _read_grants(
        self, customer: str, fields: list[str]
    ) -> str | typing.Literal[False] | None:
        """Reads the customer's grants like its states: asked for once, then read again
        each time the fleet ends a fetch. The granted benefit's ID, False when none is
        held, None when Polar does not know the customer."""
        deadline = anyio.current_time() + self._snapshot_timeout
        identity = f"{customer}:grants"
        keys = [
            f"{self._prefix}:grants:{customer}",
            self._missing_key(identity),
            self._pull_key,
        ]
        asked = False
        while True:
            retry_at, version, reset, held, resets, fetched = await _call_script(
                self._require_running(),
                READ_GRANTS_SHA,
                READ_GRANTS_SCRIPT,
                len(keys),
                *keys,
                *fields,
            )
            self._resets = None if resets is None else int(resets)
            if retry_at and float(retry_at) > time.time() * 1000:
                return None
            ready = version is not None
            # Grants confirmed before the last reset serve the check while Polar
            # confirms them again.
            stale = (None if reset is None else int(reset)) != self._resets
            if not asked and self.connected and (not ready or stale):
                asked = True
                self._fetch(f"{customer}:grants")
            if ready:
                return False if held is None else _decode(held)
            if not self.connected or anyio.current_time() >= deadline:
                raise NotReadyError("Customer snapshot is not ready")
            count = fetched
            while count == fetched and anyio.current_time() < deadline:
                count = await self._next_fetched_count()

    def _is_stale(self, state: ReducerState | None) -> bool:
        return state is not None and state.confirmed_after_resets != self._resets

    @contextlib.contextmanager
    def _measure_read(self, operation: str) -> collections.abc.Generator[_Read]:
        read = _Read()
        started = time.perf_counter()
        try:
            yield read
        except (UnavailableRedisError, RedisConnectionError, RedisTimeoutError):
            read.outcome = "redis_unavailable"
            raise
        except (TimeoutError, NotReadyError, UnknownMeterError):
            raise
        except Exception:
            read.outcome = "error"
            raise
        finally:
            if self._read_duration is not None:
                self._read_duration.record(
                    time.perf_counter() - started,
                    {
                        "outpost.read.operation": operation,
                        "outpost.read.outcome": read.outcome,
                    },
                )

    def _fetch(self, identity: str) -> anyio.Event:
        """Queues the identity once. The instance holding the cold lock asks Polar for
        the fleet's cold customers together and applies their states and grants."""
        fetching = self._requesting.get(identity)
        if fetching is None:
            fetching = self._requesting[identity] = anyio.Event()
            self._queued.append(identity)
            if len(self._queued) == 1:
                assert self._tasks is not None
                self._tasks.start_soon(self._fetch_queued)
        return fetching

    async def _fetch_queued(self) -> None:
        await anyio.lowlevel.checkpoint()
        queued, self._queued = self._queued, []
        try:
            redis = self._require_redis()
            # A customer already queued or asked for stays out of the queue until Polar
            # answers.
            async with redis.pipeline(transaction=False) as pipeline:
                for identity in queued:
                    pipeline.set(
                        self._fetch_key(identity),
                        1,
                        px=int(TIMEOUT * 1000),
                        nx=True,
                    )
                marked = await pipeline.execute()
            identities = [
                identity for identity, ok in zip(queued, marked, strict=True) if ok
            ]
            if identities:
                await redis.sadd(self._cold_key, *identities)
            await self._drain_cold()
        except Exception as error:  # noqa: BLE001
            self._fail_unless_transient(error)
        finally:
            for identity in queued:
                done = self._requesting.pop(identity, None)
                if done is not None:
                    done.set()

    async def _drain_cold(self) -> None:
        """Once it lets go of the lock, the instance looks again: a customer queued while
        it held the lock is not left behind."""
        redis = self._require_redis()
        while True:
            token = await take_lock(redis, self._cold_lock_key, TIMEOUT)
            if token is None:
                return
            try:
                await anyio.sleep(FETCH_BATCH_WINDOW)

                async def renew(token: str = token) -> None:
                    await extend_lock(redis, self._cold_lock_key, token, TIMEOUT)

                while True:
                    batches: list[list[str]] = []
                    while len(batches) < FETCH_CONCURRENCY:
                        popped = typing.cast(
                            list[bytes],
                            await redis.spop(self._cold_key, SNAPSHOT_BATCH),
                        )
                        identities = [_decode(item) for item in popped]
                        if not identities:
                            break
                        batches.append(identities)
                    if not batches:
                        break
                    await renew()
                    # A few batches at once: the cold start lasts as long as the
                    # slowest, not their sum.
                    async with anyio.create_task_group() as group:
                        for identities in batches:
                            group.start_soon(self._fetch_batch, identities, renew)
            finally:
                await release_lock(redis, self._cold_lock_key, token)
            if not await redis.scard(self._cold_key):
                return

    async def _fetch_batch(
        self,
        identities: list[str],
        renew: collections.abc.Callable[[], collections.abc.Awaitable[None]],
    ) -> None:
        redis = self._require_redis()
        # Its clock starts with the batch: a slow fetch does not push back the first extension.
        renewed = _throttled(renew, TIMEOUT)
        try:
            requested: list[dict[str, str]] = []
            grants: list[dict[str, str]] = []
            for identity in identities:
                customer, of = identity.rsplit(":", 1)
                if of == "grants":
                    grants.append(self._customer_arguments(customer))
                else:
                    requested.append(
                        {**self._customer_arguments(customer), "reducer_id": of}
                    )
            resets = self._resets
            deadline = anyio.current_time() + self._snapshot_timeout

            async def ask(path: str, identities: list[dict[str, str]]) -> typing.Any:
                """Its reads still wait: a failure that may pass is asked for again until
                they give up."""
                if not identities:
                    return []
                delay = FETCH_RETRY_DELAY
                while True:
                    try:
                        return await self._request(
                            "POST", path, json={"identities": identities}
                        )
                    except (httpx2.HTTPStatusError, httpx2.TransportError) as error:
                        response = getattr(error, "response", None)
                        if response is not None and (
                            response.is_client_error and response.status_code != 429
                        ):
                            raise
                        wait = retry_after_response(response) or delay
                        if anyio.current_time() + wait >= deadline:
                            raise
                        await anyio.sleep(wait)
                        await renew()
                        delay *= 2

            snapshots: list[Snapshot] = []
            granted: list[GrantsSnapshot] = []

            async def ask_states() -> None:
                snapshots.extend(await ask("/v1/outpost/meter-usage", requested))

            async def ask_grants() -> None:
                granted.extend(await ask("/v1/outpost/benefit-grants", grants))

            async with anyio.create_task_group() as group:
                group.start_soon(ask_states)
                group.start_soon(ask_grants)
            # Side by side, as a pulled page: one instance applies the snapshots of the
            # fleet.
            limiter = anyio.CapacityLimiter(PULL_CONCURRENCY)

            async def apply(snapshot: Snapshot) -> None:
                async with limiter:
                    if await self._receive_snapshot(
                        snapshot, pulled=False, resets=resets, renew=renew
                    ):
                        await renewed()

            async def apply_grants(snapshot: GrantsSnapshot) -> None:
                async with limiter:
                    if await self._receive_grants(
                        snapshot, pulled=False, resets=resets
                    ):
                        await renewed()

            async with self._applying, anyio.create_task_group() as group:
                for snapshot in snapshots:
                    group.start_soon(apply, snapshot)
                for grants_snapshot in granted:
                    group.start_soon(apply_grants, grants_snapshot)
        finally:
            with contextlib.suppress(RedisError):
                async with redis.pipeline(transaction=False) as pipeline:
                    pipeline.delete(*(self._fetch_key(identity) for identity in identities))
                    pipeline.hincrby(self._pull_key, "fetched", 1)
                    await pipeline.execute()

    async def _in_flight(self, timeout: float = 30.0) -> None:
        with anyio.fail_after(timeout):
            if self._pulling is not None:
                await self._pulling.wait()
            if self._relaying is not None:
                await self._relaying.wait()
            for fetching in list(self._requesting.values()):
                await fetching.wait()
            async with self._applying:
                pass

    def _settlements(
        self, events: collections.abc.Sequence[EventInput]
    ) -> dict[tuple[str, int], list[str]]:
        """The events' ids, by the (identity, bucket) whose pending usage they settle.
        An event another SDK queued in a form this one cannot parse settles nothing
        here: it stays pending until the snapshot that counts it."""
        groups: dict[tuple[str, int], list[str]] = {}
        for event in events:
            try:
                self.validate(event)
                parsed = self._parse_event(event)
            except (AttributeError, KeyError, PolarError, TypeError, ValueError):
                continue
            bucket_start = get_bucket_start(parsed.timestamp)
            for reducer_id, _ in match_event(self._matchers, parsed):
                identity = f"{parsed.external_customer_id}:{reducer_id}"
                groups.setdefault((identity, bucket_start), []).append(
                    typing.cast(str, event["external_id"])
                )
        return groups

    async def _refresh(self) -> None:
        """Starts the pull once due and no other instance pulled since. Waits for it, at
        most snapshot_timeout, once Redis may be stale, unless the last pull failed."""
        if not self._pull_due():
            return
        await self._load_pull()
        if not self._pull_due():
            return
        stale = (
            time.time() - self._pulled_at >= 2 * self._pull_interval
            and not self._pull_retry_at
        )
        pulling = self._start_pull(wait=stale)
        if stale:
            with anyio.move_on_after(self._snapshot_timeout):
                await pulling.wait()

    async def _refresh_quietly(self) -> None:
        with contextlib.suppress(RedisError):
            await self._refresh()

    def _pull_due(self) -> bool:
        now = time.time()
        return now - self._pulled_at >= self._pull_interval and now >= self._pull_retry_at

    async def _load_pull(self) -> None:
        (
            pulled_at,
            next_poll_in,
            retry_at,
            revision,
            resets,
        ) = await self._require_redis().hmget(
            self._pull_key,
            "pulled_at",
            "next_poll_in",
            "retry_at",
            "configuration",
            "reset",
        )
        # Another instance pulled a new configuration, maybe while this one started.
        # Redis holds it; once Redis lost it, the next read tries again.
        configured = None if revision is None else int(revision)
        if configured != self._configuration_revision and await self._configure("redis"):
            self._configuration_revision = configured
        self._pulled(float(pulled_at) / 1000 if pulled_at else 0.0)
        self._pull_interval = (
            float(next_poll_in) / 1000 if next_poll_in else PULL_INTERVAL
        )
        self._pull_retry_at = float(retry_at) / 1000 if retry_at else 0.0
        self._resets = None if resets is None else int(resets)

    async def _wait_for_pull(self) -> None:
        """Another instance holds the pull: it has ended, pulled or failed, once its lock
        is gone."""
        redis = self._require_redis()
        with anyio.move_on_after(TIMEOUT):
            while await redis.exists(self._pull_lock_key):
                await anyio.sleep(POLL_INTERVAL)
        await self._load_pull()

    async def _pull(self) -> None:
        self._require_redis()
        await self._start_pull().wait()

    def _start_pull(self, *, wait: bool = True) -> anyio.Event:
        """`wait`: a read needs the pull's snapshots, and waits for another instance's
        pull to end."""
        if self._pulling is None:
            assert self._tasks is not None
            self._pulling = anyio.Event()
            self._tasks.start_soon(self._run_pull, self._pulling, wait)
        return self._pulling

    async def _pull_on_time(self) -> None:
        """A long-running process pulls on time, reads or not."""
        while True:
            await anyio.sleep(PULL_CHECK_INTERVAL)
            await self._refresh_quietly()

    async def _run_pull(self, done: anyio.Event, wait: bool) -> None:
        try:
            with self._span("outpost.pull") as span:
                await self._pull_changes(span, wait)
        except Exception as error:  # noqa: BLE001
            # Polar or Redis failed: the next pull starts again from the same cursor, later.
            self._pull_retry_at = await self._back_off(self._pull_key)
            self._fail_unless_transient(error)
        finally:
            self._pulling = None
            done.set()

    async def _back_off(
        self,
        key: str,
        *forget: int,
        first: float = PULL_RETRY_DELAY,
        maximum: float = MAX_PULL_RETRY_DELAY,
    ) -> float:
        return await back_off(self._redis, key, *forget, first=first, maximum=maximum)

    async def _pull_changes(self, span: Span, wait: bool) -> None:
        """One instance of the fleet pulls at a time: the others learn the result through
        Redis."""
        redis = self._require_redis()
        assert self._commit_pull is not None
        # A pull another instance failed still holds the fleet back.
        retry_at = await redis.hget(self._pull_key, "retry_at")
        if retry_at and float(retry_at) > time.time() * 1000:
            self._pull_retry_at = float(retry_at) / 1000
            return
        lock = await take_lock(redis, self._pull_lock_key, PULL_LOCK_TTL)
        if lock is None:
            span.set_attribute("outpost.pull.locked", True)
            # Unless a read needs it, this instance does not wait for the other one's pull:
            # it checks the pull again once a pull check has passed.
            if wait:
                await self._wait_for_pull()
            else:
                self._pulled_at = time.time() - self._pull_interval + PULL_CHECK_INTERVAL
            return

        async def extend() -> bool:
            return await extend_lock(redis, self._pull_lock_key, lock, PULL_LOCK_TTL)

        async def renew() -> None:
            # The page's snapshots and their confirms would outlast the lock otherwise.
            await extend()

        renewed = _throttled(renew, PULL_LOCK_TTL)
        pages = 0
        applied = 0
        released = False
        try:
            while True:
                cursor = await redis.hget(self._pull_key, "cursor")
                params: dict[str, str | int] = {"limit": PULL_LIMIT}
                if cursor is not None:
                    params["cursor"] = _decode(cursor)
                try:
                    changes: Changes = await self._request(
                        "GET", "/v1/outpost/changes", params=params
                    )
                except httpx2.HTTPStatusError as error:
                    # Only a rate limit clears on its own: any other 4xx would repeat forever.
                    if error.response.is_client_error and error.response.status_code != 429:
                        raise PolarOutpostError("Polar rejected the pull") from error
                    raise
                pages += 1
                if changes["configuration_changed"]:
                    await self._configure("polar")
                # Past its lock, another instance may pull the same page: only one counts
                # its reset and its configuration change.
                if (
                    changes["reset"] or changes["configuration_changed"]
                ) and not await extend():
                    break
                if changes["reset"]:
                    self._resets = await redis.hincrby(self._pull_key, "reset", 1)
                if changes["configuration_changed"]:
                    self._configuration_revision = await redis.hincrby(
                        self._pull_key, "configuration", 1
                    )
                # Each customer's snapshots apply in order; customers apply side by side.
                customers: dict[tuple[str, str | None, str | None], list[Snapshot]] = {}
                for snapshot in changes["changes"]:
                    customers.setdefault(
                        (
                            snapshot["reducer_id"],
                            snapshot["customer_id"],
                            snapshot["external_customer_id"],
                        ),
                        [],
                    ).append(snapshot)
                limiter = anyio.CapacityLimiter(PULL_CONCURRENCY)

                async def apply(
                    snapshots: list[Snapshot],
                    limiter: anyio.CapacityLimiter,
                    resets: int | None,
                ) -> None:
                    nonlocal applied
                    async with limiter:
                        for snapshot in snapshots:
                            # A confirm waits on Polar: the lock is extended before
                            # each one.
                            if await self._receive_snapshot(
                                snapshot, pulled=True, resets=resets, renew=renew
                            ):
                                applied += 1
                                await renewed()

                async def apply_grants(
                    snapshot: GrantsSnapshot,
                    limiter: anyio.CapacityLimiter,
                    resets: int | None,
                ) -> None:
                    nonlocal applied
                    async with limiter:
                        if await self._receive_grants(
                            snapshot, pulled=True, resets=resets
                        ):
                            applied += 1

                async with self._applying, anyio.create_task_group() as group:
                    for snapshots in customers.values():
                        group.start_soon(apply, snapshots, limiter, self._resets)
                    for grants_snapshot in changes.get("grants", []):
                        group.start_soon(
                            apply_grants, grants_snapshot, limiter, self._resets
                        )
                now = int(time.time() * 1000)
                next_poll_in = changes["next_poll_in"]
                committed = await self._commit_pull(
                    keys=[self._pull_key, self._pull_lock_key],
                    args=[
                        lock,
                        changes["cursor"],
                        now,
                        round(next_poll_in * 1000),
                        "" if changes["has_more"] else "1",
                    ],
                )
                if committed:
                    self._pulled(now / 1000)
                    self._pull_interval = next_poll_in
                    self._pull_retry_at = 0.0
                released = not committed or not changes["has_more"]
                if released:
                    break
        finally:
            span.set_attributes(
                {"outpost.pull.pages": pages, "outpost.pull.applied": applied}
            )
            if not released:
                await release_lock(redis, self._pull_lock_key, lock)
        # In the background: a read that waits for the pull does not wait for telemetry.
        if self._relaying is None and self._tasks is not None:
            self._relaying = anyio.Event()
            self._tasks.start_soon(self._relay_in_background, self._relaying)

    async def _receive_grants(
        self, snapshot: GrantsSnapshot, *, pulled: bool, resets: int | None
    ) -> bool:
        """Replaces the customer's grants with Polar's, unless pulled for a customer
        nobody here checks."""
        if (
            snapshot["customer_id"] is not None
            and snapshot["external_customer_id"] is not None
        ):
            return False
        customer = self._customer_key(
            snapshot["customer_id"], snapshot["external_customer_id"]
        )
        key = f"{self._prefix}:grants:{customer}"
        missing_key = self._missing_key(f"{customer}:grants")
        redis = self._require_redis()
        if not snapshot["customer_exists"]:
            if pulled and not await redis.exists(key):
                return False
            await self._back_off(missing_key, int(2 * MAX_PULL_RETRY_DELAY * 1000))
            await redis.delete(key)
            return False
        # Each field holds the benefit it grants.
        fields: dict[str, str] = {}
        for benefit in snapshot["benefits"]:
            bases = [f"id:{benefit['id']}"]
            if benefit["external_id"] is not None:
                bases.append(f"external:{benefit['external_id']}")
            for base in bases:
                fields[base] = benefit["id"]
                if benefit["member_id"] is None and benefit["external_member_id"] is None:
                    fields[f"{base}:"] = benefit["id"]
                if benefit["member_id"] is not None:
                    fields[f"{base}:m:{benefit['member_id']}"] = benefit["id"]
                if benefit["external_member_id"] is not None:
                    fields[f"{base}:x:{benefit['external_member_id']}"] = benefit["id"]
        applied = await _call_script(
            redis,
            APPLY_GRANTS_SHA,
            APPLY_GRANTS_SCRIPT,
            2,
            key,
            missing_key,
            "1" if pulled else "",
            int(snapshot["version"]),
            "" if resets is None else resets,
            *itertools.chain.from_iterable(fields.items()),
        )
        return applied == 1

    async def _receive_snapshot(
        self,
        snapshot: Snapshot,
        *,
        pulled: bool,
        resets: int | None,
        renew: collections.abc.Callable[[], collections.abc.Awaitable[None]] | None = None,
    ) -> bool:
        """Applies Polar's snapshot, unless pulled for a customer nobody here reads.
        `resets` is the reset count when asked: after another reset, reads ask again."""
        if not any(reducer["id"] == snapshot["reducer_id"] for reducer in self._reducers):
            return False
        if (
            snapshot["customer_id"] is not None
            and snapshot["external_customer_id"] is not None
        ):
            return False
        customer = self._customer_key(
            snapshot["customer_id"], snapshot["external_customer_id"]
        )
        identity = f"{customer}:{snapshot['reducer_id']}"
        key = f"{self._prefix}:state:{identity}"
        redis = self._require_redis()
        if not snapshot["customer_exists"]:
            # A pulled snapshot of a customer nobody here reads or writes has no state in
            # Redis.
            if pulled and not await redis.exists(key):
                return False
            # The fleet asks again later, longer after each miss, and forgets the misses past
            # the longest wait.
            await self._back_off(
                self._missing_key(identity), int(2 * MAX_PULL_RETRY_DELAY * 1000)
            )
            return False
        statistics = [
            snapshot["count"],
            snapshot["sum"],
            snapshot["min"],
            snapshot["max"],
            snapshot.get("last"),
        ]
        if any(
            isinstance(value, float) and not math.isfinite(value) for value in statistics
        ):
            raise ValueError("Snapshot values must be finite")
        current = snapshot
        for _ in range(MAX_CONFIRM_ATTEMPTS):
            arguments = (
                key,
                self._missing_key(identity),
                "1" if pulled else "",
                current["cold_until"],
            )
            sealed = await _call_script(
                redis, PREPARE_SNAPSHOT_SHA, PREPARE_SNAPSHOT_SCRIPT, 2, *arguments
            )
            if sealed is None:
                return False
            confirmation, answered, needs_retry = await self._ask_confirmation(
                identity, customer, current, [int(start) for start in sealed], renew
            )
            if needs_retry and confirmation is not None:
                current = confirmation.snapshot
                continue
            target = confirmation.snapshot if confirmation is not None else current
            applied = await self._apply_snapshot_now(
                identity,
                customer,
                target,
                confirmation,
                answered=answered,
                # Polar did not say which pending events the snapshot counts: no reset
                # count matches, so the state asks again at its next read.
                resets=(
                    UNCONFIRMED
                    if confirmation is not None and not answered
                    else resets
                ),
            )
            if applied:
                return True
            current = target
        if await redis.exists(key):
            await redis.hset(key, "reset", str(UNCONFIRMED))
        return False

    async def _ask_confirmation(
        self,
        identity: str,
        customer: str,
        snapshot: Snapshot,
        sealed: list[int],
        renew: collections.abc.Callable[[], collections.abc.Awaitable[None]] | None = None,
    ) -> tuple[_Confirmation | None, bool, bool]:
        """Asks Polar which of the pending events in the `sealed` buckets, those the
        snapshot seals that hold pending events, it counts. A request that fails leaves its
        events pending until a later snapshot."""
        started = time.perf_counter()
        if not sealed:
            return None, False, False
        sorted_sealed = sorted(sealed)
        confirmation = _Confirmation(
            snapshot,
            started=started,
            # Seconds since the oldest bucket asked ended.
            age=(time.time_ns() / 1_000 - sorted_sealed[0] - BUCKET_SIZE) / 1_000_000,
        )
        assert self._redis is not None
        batches: list[list[ConfirmBucket]] = []
        batch: list[ConfirmBucket] = []
        batch_size = 0
        for bucket_start in sorted_sealed:
            ids = [
                _decode(external_id)
                for external_id in await self._redis.hkeys(
                    f"{self._prefix}:pending:{identity}:{bucket_start}"
                )
            ]
            confirmation.asked_ids[bucket_start] = ids
            if not ids:
                continue
            offset = 0
            while offset < len(ids):
                remaining = CONFIRM_BATCH - batch_size
                if remaining == 0:
                    batches.append(batch)
                    batch = []
                    batch_size = 0
                    remaining = CONFIRM_BATCH
                chunk = ids[offset : offset + remaining]
                batch.append({"bucket_start": bucket_start, "ids": chunk})
                batch_size += len(chunk)
                offset += len(chunk)
        if batch:
            batches.append(batch)
        first_version: int | None = None
        had_unconfirmed = False
        for request_buckets in batches:
            asked_by_bucket = {
                item["bucket_start"]: len(item["ids"]) for item in request_buckets
            }
            confirmation.messages += 1
            confirmation.asked += sum(asked_by_bucket.values())
            if renew is not None:
                await renew()
            try:
                with anyio.fail_after(self._confirm_timeout):
                    answer: Confirmed = await self._request(
                        "POST",
                        "/v1/outpost/confirm",
                        json={
                            "reducer_id": snapshot["reducer_id"],
                            **self._customer_arguments(customer),
                            "buckets": request_buckets,
                        },
                    )
            except (httpx2.HTTPError, TimeoutError):
                return confirmation, False, False
            answer_version = answer["snapshot"]["version"]
            if (
                first_version is not None
                and had_unconfirmed
                and answer_version > first_version
            ):
                confirmation.snapshot = answer["snapshot"]
                return confirmation, True, True
            if first_version is None:
                first_version = answer_version
            for answered_bucket in answer["buckets"]:
                bucket_start = answered_bucket["bucket_start"]
                confirmed_ids = answered_bucket["ids"]
                confirmation.confirmed.setdefault(bucket_start, []).extend(
                    confirmed_ids
                )
                if len(confirmed_ids) < asked_by_bucket.get(bucket_start, 0):
                    had_unconfirmed = True
            if answer_version >= confirmation.snapshot["version"]:
                confirmation.snapshot = answer["snapshot"]
        return confirmation, True, False

    async def _apply_snapshot_now(
        self,
        identity: str,
        customer: str,
        snapshot: Snapshot,
        confirmation: _Confirmation | None = None,
        *,
        answered: bool = False,
        resets: int | None,
    ) -> bool:
        """Settles the confirmed events and applies the snapshot in one script: a
        read sees the bucket either fully local or as Polar's total plus what is still
        pending. Returns False if a concurrent pending write aborted the apply."""
        applying = time.perf_counter()
        assert self._redis is not None
        assert self._apply_snapshot is not None
        key = f"{self._prefix}:state:{identity}"
        guarded = confirmation is None or answered
        keys = [key]
        snapshot_arguments: list[str | int | float] = [
            snapshot["cold_until"],
            snapshot["version"],
            snapshot["count"],
            snapshot["sum"],
            snapshot["min"] if snapshot["min"] is not None else "",
            snapshot["max"] if snapshot["max"] is not None else "",
            resets if resets is not None else "",
            "1" if snapshot.get("is_billed") else "",
        ]
        # A unique reducer's snapshot, even with no value, carries its hashes, as "" at least.
        unique_hashes = snapshot.get("unique_hashes")
        if guarded:
            if unique_hashes is not None:
                hashes = unique_values(unique_hashes)
                snapshot_arguments += ["gu", len(hashes), *hashes]
            elif (last := _last_of(snapshot)) is not None:
                snapshot_arguments += ["gl", last_entry(*last)]
            else:
                snapshot_arguments.append("g")
            asked_ids = confirmation.asked_ids if confirmation is not None else {}
            confirmed_map = confirmation.confirmed if confirmation is not None else {}
            for bucket_start, ids in asked_ids.items():
                keys += [
                    f"{self._prefix}:pending:{identity}:{bucket_start}",
                    f"{self._prefix}:settled:{identity}:{bucket_start}",
                ]
                confirmed_ids = confirmed_map.get(bucket_start, [])
                snapshot_arguments += [
                    bucket_start,
                    len(ids),
                    *ids,
                    len(confirmed_ids),
                    *confirmed_ids,
                ]
        elif unique_hashes is not None:
            snapshot_arguments += ["u", *unique_values(unique_hashes)]
        elif (last := _last_of(snapshot)) is not None:
            snapshot_arguments.append(last_entry(*last))
        confirmed_count = (
            sum(len(ids) for ids in confirmation.confirmed.values())
            if confirmation is not None
            else 0
        )
        with self._span(
            "outpost.snapshot.received",
            **{
                "outpost.customer": customer,
                "outpost.reducer_id": snapshot["reducer_id"],
                "outpost.snapshot_version": snapshot["version"],
            },
        ) as span:
            reducer_kind = next(
                (
                    reducer["kind"]
                    for reducer in self._reducers
                    if reducer["id"] == snapshot["reducer_id"]
                ),
                None,
            )
            if reducer_kind is not None:
                span.set_attribute("outpost.reducer_kind", reducer_kind)
            replaced = await self._apply_snapshot(keys=keys, args=snapshot_arguments)
            if replaced is None:
                return False
            _report_local_value(span, snapshot, replaced)
            if confirmation is not None and confirmation.messages > 0:
                span.set_attributes(
                    {
                        "outpost.pending.asked": confirmation.asked,
                        "outpost.pending.confirmed": confirmed_count,
                        "outpost.pending.answered": answered,
                        "outpost.pending.messages": confirmation.messages,
                        "outpost.pending.age": confirmation.age,
                        "outpost.confirm.duration": applying - confirmation.started,
                    }
                )
        return True

    async def _push_telemetry(self) -> None:
        spans, metrics = self._telemetry_buffer.take()
        if self._redis is None or not (spans or metrics):
            return
        # A fleet that stops pulling keeps its newest exports only.
        arguments = [
            self._telemetry_key("spans"),
            self._telemetry_key("metrics"),
            TELEMETRY_CAP,
            len(spans),
            *spans,
            *metrics,
        ]
        try:
            await _call_script(
                self._redis, PUSH_TELEMETRY_SHA, PUSH_TELEMETRY_SCRIPT, 2, *arguments
            )
        except RedisError:
            self._telemetry_buffer.put_back(spans, metrics, TELEMETRY_CAP)

    async def _relay_telemetry(self) -> None:
        """The pulling instance relays the fleet's telemetry, one request of each kind:
        protobuf messages concatenate into one whose repeated fields add up."""
        if self._tracer_provider is None:
            return
        redis = self._require_redis()
        lock = f"{self._prefix}:telemetry:lock"
        token = await take_lock(redis, lock, RELAY_LOCK_TTL)
        if token is None:
            return
        try:
            for kind, path in (
                ("spans", "/v1/outpost/telemetry"),
                ("metrics", "/v1/outpost/telemetry/metrics"),
            ):
                key = self._telemetry_key(kind)
                batch = f"{key}:relaying"
                # A batch Polar failed goes first; otherwise the list moves aside, and
                # exports written meanwhile start a new one.
                if not await redis.exists(batch):
                    with contextlib.suppress(RedisResponseError):
                        await redis.rename(key, batch)
                exports = typing.cast(
                    list[bytes],
                    await redis.execute_command("LRANGE", batch, 0, -1, **{NEVER_DECODE: True}),
                )
                if not exports:
                    continue
                response = await self._client.post(
                    path,
                    content=b"".join(exports),
                    headers={"Content-Type": "application/x-protobuf"},
                )
                # One Polar refused would be refused again.
                if response.status_code < 500 and response.status_code != 429:
                    await redis.delete(batch)
        finally:
            await release_lock(redis, lock, token)

    async def _relay_in_background(self, done: anyio.Event) -> None:
        try:
            # Telemetry is best effort: no failure of it stops Outpost. The instance that
            # pulled measures the shared Redis for the fleet.
            with contextlib.suppress(Exception):
                await self._report_redis_size()
                await self._relay_telemetry()
        finally:
            self._relaying = None
            done.set()

    async def _report_redis_size(self) -> None:
        """Includes whatever else the merchant keeps in that Redis."""
        redis, memory_gauge, keys_gauge = (
            self._redis,
            self._redis_memory,
            self._redis_keys,
        )
        if redis is None or memory_gauge is None or keys_gauge is None:
            return
        try:
            memory = await redis.info("memory")
            keys = await redis.dbsize()
        except RedisError:
            # A Redis that refuses INFO or DBSIZE reports nothing.
            return
        memory_gauge.set(memory["used_memory"])
        keys_gauge.set(keys)

    async def _report_on_time(self) -> None:
        while True:
            await anyio.sleep(REPORT_INTERVAL)
            await self.flush_telemetry()

    @contextlib.contextmanager
    def _span(
        self, name: str, **attributes: AttributeValue
    ) -> collections.abc.Generator[Span]:
        if self._connection_id is not None:
            attributes["outpost.connection_id"] = self._connection_id
        span = self._tracer.start_span(
            name, context=otel_context.Context(), attributes=attributes
        )
        if is_sampled(span.get_span_context().trace_id):
            span.set_attribute(SAMPLE_RATE_ATTRIBUTE, SPAN_SAMPLE_RATE)
        try:
            yield span
        except Exception as e:
            span.record_exception(e)
            span.set_status(StatusCode.ERROR)
            raise
        finally:
            span.end()

    async def _shutdown_telemetry(self) -> None:
        tracer_provider = self._tracer_provider
        meter_provider = self._meter_provider
        self._tracer_provider = None
        self._tracer = trace.NoOpTracer()
        self._meter_provider = None
        self._ingest_duration = None
        self._ingest_buckets = None
        self._read_duration = None
        self._redis_memory = None
        self._redis_keys = None
        with anyio.CancelScope(shield=True):
            if tracer_provider is not None:
                await anyio.to_thread.run_sync(tracer_provider.shutdown)
            if meter_provider is not None:
                await anyio.to_thread.run_sync(meter_provider.shutdown)
