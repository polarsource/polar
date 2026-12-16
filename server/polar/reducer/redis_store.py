import hashlib
import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import structlog

from polar.logging import Logger
from polar.meter.aggregation import AggregationFunction
from polar.models import Reducer
from polar.redis import Redis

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

type BucketId = tuple[Reducer, datetime, uuid.UUID | None, str | None]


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
    redis: Redis, contributions: Mapping[BucketId, Sequence[Decimal]]
) -> None:
    """Adds the values to their buckets, skipping unique aggregations."""
    ttl = int(REDUCER_BUCKET_TTL.total_seconds())
    async with redis.pipeline(transaction=False) as pipe:
        for bucket_id, values in contributions.items():
            reducer, bucket_start, customer_id, external_customer_id = bucket_id
            key = get_reducer_bucket_key(
                reducer.id, bucket_start, customer_id, external_customer_id
            )
            match reducer.aggregation.func:
                case AggregationFunction.cnt:
                    await pipe.incrby(key, len(values))
                case AggregationFunction.sum:
                    await pipe.incrbyfloat(key, float(sum(values)))
                case AggregationFunction.avg:
                    await pipe.hincrby(key, "count", len(values))
                    await pipe.hincrbyfloat(key, "sum", float(sum(values)))
                case AggregationFunction.min:
                    await pipe.zadd(key, {"min": float(min(values))}, lt=True)
                case AggregationFunction.max:
                    await pipe.zadd(key, {"max": float(max(values))}, gt=True)
                case AggregationFunction.unique:
                    log.info(
                        "Ignoring reducer bucket of unique aggregation",
                        reducer_id=reducer.id,
                        bucket_start=bucket_start.isoformat(),
                        event_count=len(values),
                    )
                    continue
            await pipe.expire(key, ttl, nx=True)
        await pipe.execute()


_EMPTY_TOTAL: tuple[int, Decimal, Decimal | None, Decimal | None] = (
    0,
    Decimal(0),
    None,
    None,
)


def _parse_bucket_total(
    func: AggregationFunction, result: Any
) -> tuple[int, Decimal, Decimal | None, Decimal | None] | None:
    match func:
        case AggregationFunction.cnt:
            return None if result is None else (int(result), Decimal(0), None, None)
        case AggregationFunction.sum:
            return (
                None
                if result is None
                else (0, _to_decimal(result) or Decimal(0), None, None)
            )
        case AggregationFunction.avg:
            count, total = result
            if count is None:
                return None
            return (int(count), _to_decimal(total) or Decimal(0), None, None)
        case AggregationFunction.min:
            return (
                None if result is None else (0, Decimal(0), _to_decimal(result), None)
            )
        case AggregationFunction.max:
            return (
                None if result is None else (0, Decimal(0), None, _to_decimal(result))
            )
    return None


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
) -> list[list[tuple[int, Decimal, Decimal | None, Decimal | None] | None]]:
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
) -> list[tuple[int, Decimal, Decimal | None, Decimal | None]]:
    """count, sum, min and max of each of the identities' buckets."""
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
) -> list[
    tuple[
        datetime,
        uuid.UUID | None,
        str | None,
        tuple[int, Decimal, Decimal | None, Decimal | None],
    ]
]:
    """Present `(bucket_start, customer_id, external_customer_id, totals)` entries,
    omitting absent Redis keys while preserving stored zero values."""
    [raw_totals] = await _fetch_many_bucket_totals(
        redis, [(reducer_id, func, bucket_starts, identities)]
    )
    totals_iter = iter(raw_totals)
    return [
        (bucket_start, customer_id, external_customer_id, totals)
        for bucket_start in bucket_starts
        for customer_id, external_customer_id in identities
        if (totals := next(totals_iter)) is not None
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
) -> list[list[tuple[int, Decimal, Decimal | None, Decimal | None]]]:
    """`get_bucket_totals` of each reducer, function, bucket starts and identities,
    in one round trip."""
    raw = await _fetch_many_bucket_totals(redis, requests)
    return [[total or _EMPTY_TOTAL for total in group] for group in raw]


async def add_to_unique_buckets(
    redis: Redis,
    contributions: Mapping[BucketId, Sequence[uuid.UUID]],
    *,
    max_hashes: int = UNIQUE_BUCKET_MAX_HOT_HASHES,
) -> None:
    """Adds unique value hashes to their 5-minute hot bucket sets, stopping
    once a bucket reaches `max_hashes`. Live reads undercount past `max_hashes`
    until `sync_bucket` recomputes the exact set from Postgres; billing is
    unaffected."""
    ttl = int(UNIQUE_REDUCER_BUCKET_TTL.total_seconds())
    dispatched: list[tuple[Reducer, bool]] = []
    async with redis.pipeline(transaction=False) as pipe:
        for bucket_id, hashes in contributions.items():
            deduped = list(dict.fromkeys(h.hex for h in hashes))
            if not deduped:
                continue
            truncated = len(deduped) > max_hashes
            unique_hex = deduped[:max_hashes]
            reducer, bucket_start, customer_id, external_customer_id = bucket_id
            key = get_reducer_bucket_key(
                reducer.id, bucket_start, customer_id, external_customer_id
            )
            dispatched.append((reducer, truncated))
            await pipe.eval(
                _ADD_UNIQUE_BUCKET_SCRIPT,
                1,
                key,
                str(ttl),
                str(max_hashes),
                *unique_hex,
            )
        results = await pipe.execute()

    for (reducer, truncated), result in zip(dispatched, results, strict=True):
        if truncated or result == -1:
            log.warning(
                "Unique reducer hot bucket cap reached",
                organization_id=str(reducer.organization_id),
                reducer_id=str(reducer.id),
                max_hashes=max_hashes,
            )


async def get_unique_bucket_hashes(
    redis: Redis,
    reducer_id: uuid.UUID,
    bucket_starts: Sequence[datetime],
    identities: Sequence[tuple[uuid.UUID | None, str | None]],
) -> list[set[uuid.UUID]]:
    [hashes] = await get_many_unique_bucket_hashes(
        redis, [(reducer_id, bucket_starts, identities)]
    )
    return hashes


async def get_many_unique_bucket_hashes(
    redis: Redis,
    requests: Sequence[
        tuple[
            uuid.UUID,
            Sequence[datetime],
            Sequence[tuple[uuid.UUID | None, str | None]],
        ]
    ],
) -> list[list[set[uuid.UUID]]]:
    """The hashes of each requested unique bucket, in one round trip."""
    async with redis.pipeline(transaction=False) as pipe:
        for reducer_id, bucket_starts, identities in requests:
            for bucket_start in bucket_starts:
                for customer_id, external_customer_id in identities:
                    key = get_reducer_bucket_key(
                        reducer_id, bucket_start, customer_id, external_customer_id
                    )
                    await pipe.smembers(key)
        results = iter(await pipe.execute())

    all_hashes: list[list[set[uuid.UUID]]] = []
    for _, bucket_starts, identities in requests:
        bucket_hashes: list[set[uuid.UUID]] = []
        for _ in range(len(bucket_starts) * len(identities)):
            members = next(results)
            bucket_hashes.append(
                {
                    uuid.UUID(
                        hex=member.decode() if isinstance(member, bytes) else member
                    )
                    for member in members
                }
            )
        all_hashes.append(bucket_hashes)
    return all_hashes


def _to_decimal(value: str | bytes | float | None) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode()
    return Decimal(str(value))
