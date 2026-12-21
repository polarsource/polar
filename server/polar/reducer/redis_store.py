import hashlib
import json
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, assert_never

import structlog

from polar.logging import Logger
from polar.meter.aggregation import AggregationFunction
from polar.models import Reducer
from polar.redis import Redis

from .types import EMPTY_SUMMARY, BucketId, HotBucket, UsageSummary

log: Logger = structlog.get_logger()

REDUCER_BUCKET_TTL = timedelta(days=1)
UNIQUE_REDUCER_BUCKET_TTL = timedelta(hours=1)
# Cap per-slot hot sets to protect `noeviction` Valkey from high-cardinality bursts.
# Known trade-off: live reads (`get_customer_meter_units`, `get_pending_usage`)
# undercount a 5-minute hot slot past this cap until `sync_bucket` recomputes the
# exact set from Postgres. Billing reads Postgres only and is unaffected.
UNIQUE_BUCKET_MAX_HOT_HASHES = 10_000

_ADD_UNIQUE_BUCKET_SCRIPT = """
local key = KEYS[1]
local ttl = tonumber(ARGV[1])
local cap = tonumber(ARGV[2])
local current = redis.call('SCARD', key)
if current >= cap then
    return -1
end
local capped = 0
for i = 3, #ARGV do
    if redis.call('SADD', key, ARGV[i]) == 1 then
        current = current + 1
        if current >= cap then
            if i < #ARGV then
                capped = 1
            end
            break
        end
    end
end
redis.call('EXPIRE', key, ttl, 'NX')
return capped == 1 and -1 or 0
"""


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

_SET_LAST_BUCKET_SCRIPT = """
local key = KEYS[1]
local ttl = tonumber(ARGV[1])
local incoming_at = tonumber(ARGV[2])
local current_at = redis.call('HGET', key, 'last_at')
if not current_at
    or incoming_at > tonumber(current_at)
    or (incoming_at == tonumber(current_at)
        and tonumber(ARGV[3]) > tonumber(redis.call('HGET', key, 'last'))) then
    redis.call('HSET', key, 'last_at', ARGV[2], 'last', ARGV[3])
end
redis.call('HINCRBY', key, 'count', tonumber(ARGV[4]))
redis.call('EXPIRE', key, ttl, 'NX')
return 0
"""


def _to_epoch_microseconds(ts: datetime) -> int:
    delta = ts.astimezone(UTC) - _EPOCH
    return (delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds


def _from_epoch_microseconds(value: str | bytes | int) -> datetime:
    return _EPOCH + timedelta(microseconds=int(value))


def get_reducer_bucket_key(
    reducer_id: uuid.UUID,
    bucket_start: datetime,
    customer_id: uuid.UUID | None,
    external_customer_id: str | None,
) -> str:
    key = (
        f"reducer_bucket:{reducer_id}:{int(bucket_start.timestamp())}"
        f":{customer_id or '-'}"
    )
    if external_customer_id is not None:
        key += f":{hashlib.sha256(external_customer_id.encode()).hexdigest()}"
    return key


async def add_to_buckets(
    redis: Redis,
    contributions: Mapping[BucketId, Sequence[tuple[datetime, Any]]],
    *,
    max_unique_hashes: int = UNIQUE_BUCKET_MAX_HOT_HASHES,
) -> None:
    """Adds timestamped contributions to their hot buckets in one round trip."""
    ttl = int(REDUCER_BUCKET_TTL.total_seconds())
    unique_ttl = int(UNIQUE_REDUCER_BUCKET_TTL.total_seconds())
    dispatched_unique: list[tuple[int, Reducer, bool]] = []
    async with redis.pipeline(transaction=False) as pipe:
        for bucket_id, entries in contributions.items():
            if not entries:
                continue
            reducer, bucket_start, customer_id, external_customer_id = bucket_id
            key = get_reducer_bucket_key(
                reducer.id, bucket_start, customer_id, external_customer_id
            )
            func = reducer.aggregation.func
            match func:
                case AggregationFunction.cnt:
                    await pipe.incrby(key, len(entries))
                    await pipe.expire(key, ttl, nx=True)
                case AggregationFunction.sum:
                    await pipe.incrbyfloat(key, float(sum(v for _, v in entries)))
                    await pipe.expire(key, ttl, nx=True)
                case AggregationFunction.avg:
                    await pipe.hincrby(key, "count", len(entries))
                    await pipe.hincrbyfloat(
                        key, "sum", float(sum(v for _, v in entries))
                    )
                    await pipe.expire(key, ttl, nx=True)
                case AggregationFunction.min:
                    await pipe.zadd(
                        key, {"min": float(min(v for _, v in entries))}, lt=True
                    )
                    await pipe.expire(key, ttl, nx=True)
                case AggregationFunction.max:
                    await pipe.zadd(
                        key, {"max": float(max(v for _, v in entries))}, gt=True
                    )
                    await pipe.expire(key, ttl, nx=True)
                case AggregationFunction.unique:
                    deduped = list(dict.fromkeys(h.hex for _, h in entries))
                    truncated = len(deduped) > max_unique_hashes
                    dispatched_unique.append((len(pipe), reducer, truncated))
                    await pipe.eval(
                        _ADD_UNIQUE_BUCKET_SCRIPT,
                        1,
                        key,
                        str(unique_ttl),
                        str(max_unique_hashes),
                        *deduped[:max_unique_hashes],
                    )
                case AggregationFunction.last:
                    latest_at, latest_value = max(entries)
                    await pipe.eval(
                        _SET_LAST_BUCKET_SCRIPT,
                        1,
                        f"{key}:last",
                        str(ttl),
                        str(_to_epoch_microseconds(latest_at)),
                        json.dumps(latest_value, separators=(",", ":")),
                        str(len(entries)),
                    )
                case _:
                    assert_never(func)
        results = await pipe.execute()

    for idx, reducer, truncated in dispatched_unique:
        if truncated or results[idx] == -1:
            log.warning(
                "Unique reducer hot bucket cap reached",
                organization_id=str(reducer.organization_id),
                reducer_id=str(reducer.id),
                max_hashes=max_unique_hashes,
            )


async def _fetch_many_bucket_totals(
    redis: Redis,
    requests: Sequence[
        tuple[
            uuid.UUID,
            AggregationFunction,
            Sequence[datetime],
            Sequence[tuple[uuid.UUID | None, str | None]],
        ]
    ],
) -> list[list[UsageSummary | None]]:
    async with redis.pipeline(transaction=False) as pipe:
        for reducer_id, func, bucket_starts, identities in requests:
            for bucket_start in bucket_starts:
                for customer_id, external_customer_id in identities:
                    key = get_reducer_bucket_key(
                        reducer_id, bucket_start, customer_id, external_customer_id
                    )
                    match func:
                        case AggregationFunction.cnt | AggregationFunction.sum:
                            await pipe.get(key)
                        case AggregationFunction.avg:
                            await pipe.hmget(key, ["count", "sum"])
                        case AggregationFunction.min:
                            await pipe.zscore(key, "min")
                        case AggregationFunction.max:
                            await pipe.zscore(key, "max")
                        case AggregationFunction.unique:
                            await pipe.smembers(key)
                        case AggregationFunction.last:
                            await pipe.hmget(
                                f"{key}:last", ["count", "last", "last_at"]
                            )
                        case _:
                            assert_never(func)
        results = iter(await pipe.execute())

    return [
        [
            _parse_bucket_total(func, next(results))
            for _ in range(len(bucket_starts) * len(identities))
        ]
        for _, func, bucket_starts, identities in requests
    ]


async def get_bucket_totals(
    redis: Redis,
    reducer_id: uuid.UUID,
    func: AggregationFunction,
    bucket_starts: Sequence[datetime],
    identities: Sequence[tuple[uuid.UUID | None, str | None]],
) -> list[UsageSummary]:
    """Usage summary of each of the identities' buckets."""
    [totals] = await get_many_bucket_totals(
        redis, [(reducer_id, func, bucket_starts, identities)]
    )
    return totals


async def get_existing_bucket_totals(
    redis: Redis,
    reducer_id: uuid.UUID,
    func: AggregationFunction,
    bucket_starts: Sequence[datetime],
    identities: Sequence[tuple[uuid.UUID | None, str | None]],
) -> list[HotBucket]:
    """Present `(bucket_start, customer_id, external_customer_id, summary)` entries,
    omitting absent Redis keys while preserving stored zero values."""
    [raw_totals] = await _fetch_many_bucket_totals(
        redis, [(reducer_id, func, bucket_starts, identities)]
    )
    totals_iter = iter(raw_totals)
    return [
        (bucket_start, customer_id, external_customer_id, summary)
        for bucket_start in bucket_starts
        for customer_id, external_customer_id in identities
        if (summary := next(totals_iter)) is not None
    ]


async def get_many_bucket_totals(
    redis: Redis,
    requests: Sequence[
        tuple[
            uuid.UUID,
            AggregationFunction,
            Sequence[datetime],
            Sequence[tuple[uuid.UUID | None, str | None]],
        ]
    ],
) -> list[list[UsageSummary]]:
    """`get_bucket_totals` of each reducer, function, bucket starts and identities,
    in one round trip."""
    raw = await _fetch_many_bucket_totals(redis, requests)
    return [[summary or EMPTY_SUMMARY for summary in group] for group in raw]


def _parse_bucket_total(func: AggregationFunction, raw: Any) -> UsageSummary | None:
    match func:
        case AggregationFunction.cnt:
            return None if raw is None else UsageSummary(count=int(raw))
        case AggregationFunction.sum:
            return (
                None
                if raw is None
                else UsageSummary(total=_to_decimal(raw) or Decimal(0))
            )
        case AggregationFunction.avg:
            count, total = raw
            if count is None:
                return None
            return UsageSummary(
                count=int(count), total=_to_decimal(total) or Decimal(0)
            )
        case AggregationFunction.min:
            return None if raw is None else UsageSummary(minimum=_to_decimal(raw))
        case AggregationFunction.max:
            return None if raw is None else UsageSummary(maximum=_to_decimal(raw))
        case AggregationFunction.unique:
            if not raw:
                return None
            return UsageSummary(
                unique_hashes=frozenset(
                    uuid.UUID(
                        hex=member.decode() if isinstance(member, bytes) else member
                    )
                    for member in raw
                )
            )
        case AggregationFunction.last:
            raw_count, raw_last, raw_last_at = raw
            if raw_last_at is None:
                return None
            return UsageSummary(
                count=int(raw_count) if raw_count is not None else 0,
                last=json.loads(raw_last) if raw_last is not None else None,
                last_at=_from_epoch_microseconds(raw_last_at),
            )
        case _:
            assert_never(func)


def _to_decimal(value: str | bytes | float | None) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode()
    return Decimal(str(value))
