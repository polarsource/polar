from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import logfire
import structlog

from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.meter.aggregation import PropertyAggregation, UniqueAggregation
from polar.models import Customer, Event, Reducer, ReducerBucket
from polar.outpost.stream import enqueue as enqueue_outpost_event
from polar.postgres import AsyncSession

from . import redis_store
from .bucket_repository import BilledTotals, ReducerBucketRepository
from .spec import RollupMode, get_reducer_spec
from .types import UsageSummary

log: Logger = structlog.get_logger()

REDUCER_BUCKET_SIZE = timedelta(minutes=5)
# What an event adds to a count reducer.
ONE = Decimal(1)

type Contributions = dict[redis_store.BucketId, list[tuple[datetime, Decimal]]]
type UniqueContributions = dict[redis_store.BucketId, list[tuple[datetime, UUID]]]


def get_reducer_bucket_start(timestamp: datetime) -> datetime:
    size = int(REDUCER_BUCKET_SIZE.total_seconds())
    epoch = int(timestamp.timestamp())
    return datetime.fromtimestamp(epoch - epoch % size, tz=UTC)


def enqueue_bucket_outpost_event(
    reducer: Reducer,
    customer_id: UUID | None,
    external_customer_id: str | None,
) -> None:
    enqueue_outpost_event(
        reducer.organization_id,
        {
            "type": "reducer_bucket",
            "reducer_id": reducer.id,
            "customer_id": customer_id,
            "external_customer_id": external_customer_id,
        },
    )


def get_bucket_key(bucket_id: redis_store.BucketId) -> str:
    reducer, bucket_start, customer_id, external_customer_id = bucket_id
    return redis_store.get_reducer_bucket_key(
        reducer.id, bucket_start, customer_id, external_customer_id
    )


def get_slot_intervals(
    buckets: Iterable[ReducerBucket], bucket_start: datetime
) -> list[tuple[datetime, datetime]]:
    return sorted({(bucket.bucket_start, bucket.bucket_end) for bucket in buckets}) or [
        (bucket_start, bucket_start + REDUCER_BUCKET_SIZE)
    ]


def to_usage_summary(
    count: int,
    total: Decimal,
    minimum: Decimal | None,
    maximum: Decimal | None,
    hashes: Sequence[UUID] | None = None,
) -> UsageSummary:
    return UsageSummary(
        count=int(count),
        total=Decimal(total),
        minimum=minimum,
        maximum=maximum,
        unique_hashes=frozenset(hashes) if hashes else frozenset(),
    )


def merge_summaries(summaries: Sequence[UsageSummary]) -> UsageSummary:
    minimums = [summary.minimum for summary in summaries if summary.minimum is not None]
    maximums = [summary.maximum for summary in summaries if summary.maximum is not None]
    return UsageSummary(
        count=sum(summary.count for summary in summaries),
        total=sum((summary.total for summary in summaries), Decimal(0)),
        minimum=min(minimums, default=None),
        maximum=max(maximums, default=None),
        unique_hashes=frozenset[UUID]().union(
            *(summary.unique_hashes for summary in summaries)
        ),
    )


def reduce_events_to_bucket_contributions(
    reducers: Sequence[Reducer], events: Sequence[Event]
) -> Contributions:
    """The timestamped values each event adds to the buckets of the reducers it
    matches."""
    prepared = [
        (
            reducer,
            reducer.filter,
            reducer.aggregation
            if isinstance(reducer.aggregation, PropertyAggregation)
            else None,
        )
        for reducer in reducers
    ]
    if not prepared:
        return {}
    contributions: Contributions = defaultdict(list)
    for event in events:
        timestamp = event.timestamp
        bucket_start = get_reducer_bucket_start(timestamp)
        for reducer, filter, aggregation in prepared:
            if not filter.matches(event):
                continue
            value = ONE
            if aggregation is not None:
                property_value = aggregation.get_value(event)
                if property_value is None:
                    continue
                value = Decimal(str(property_value))
            bucket_id = (
                reducer,
                bucket_start,
                event.customer_id,
                event.external_customer_id,
            )
            contributions[bucket_id].append((timestamp, value))
    return contributions


def reduce_events_to_unique_contributions(
    reducers: Sequence[Reducer], events: Sequence[Event]
) -> UniqueContributions:
    """The timestamped unique value hashes each event adds to the buckets of the
    unique reducers it matches."""
    prepared = [
        (reducer, reducer.filter, reducer.aggregation)
        for reducer in reducers
        if isinstance(reducer.aggregation, UniqueAggregation)
    ]
    if not prepared:
        return {}
    contributions: UniqueContributions = defaultdict(list)
    for event in events:
        timestamp = event.timestamp
        bucket_start = get_reducer_bucket_start(timestamp)
        for reducer, filter, aggregation in prepared:
            if not filter.matches(event):
                continue
            value_hash = aggregation.get_value(event)
            if value_hash is None:
                continue
            bucket_id = (
                reducer,
                bucket_start,
                event.customer_id,
                event.external_customer_id,
            )
            contributions[bucket_id].append((timestamp, value_hash))
    return contributions


async def lock_buckets(
    repository: ReducerBucketRepository,
    bucket_ids: Iterable[redis_store.BucketId],
) -> None:
    """Locks the buckets in one global order, so transactions locking several
    can't deadlock each other."""
    await repository.lock_buckets(sorted(bucket_ids, key=get_bucket_key))


async def get_intervals(
    repository: ReducerBucketRepository,
    reducer: Reducer,
    bucket_start: datetime,
    customer_id: UUID | None,
    external_customer_id: str | None,
) -> list[tuple[datetime, datetime]]:
    """The [start, end) intervals the slot's rows divide it into, or the whole
    slot if it has none."""
    buckets = await repository.get_all_starting_within(
        reducer,
        bucket_start,
        bucket_start + REDUCER_BUCKET_SIZE,
        customer_id,
        external_customer_id,
    )
    return get_slot_intervals(buckets, bucket_start)


async def get_interval_containing(
    repository: ReducerBucketRepository,
    reducer: Reducer,
    customer_id: UUID | None,
    external_customer_id: str | None,
    at: datetime,
) -> tuple[datetime, datetime]:
    intervals = await get_intervals(
        repository,
        reducer,
        get_reducer_bucket_start(at),
        customer_id,
        external_customer_id,
    )
    return next((start, end) for start, end in intervals if start <= at < end)


async def split_interval(
    repository: ReducerBucketRepository,
    reducer: Reducer,
    customer_id: UUID | None,
    external_customer_id: str | None,
    interval: tuple[datetime, datetime],
    *,
    split_at: datetime,
) -> bool:
    """Makes `split_at` a bucket boundary, so a seal can include the usage on
    one side of it only: `interval`, which contains it, becomes
    [interval_start, split_at) and [split_at, interval_end), created empty
    if the bucket doesn't exist yet."""
    interval_start, interval_end = interval
    bucket = await repository.get_latest_for_update(
        reducer, interval_start, customer_id, external_customer_id
    )
    # An earlier seal went past `split_at`. Sealed rows can't change.
    if bucket is not None and bucket.sealed_at is not None:
        log.warning(
            "Skipping split of a sealed reducer bucket",
            reducer_id=reducer.id,
            bucket_start=interval_start.isoformat(),
            split_at=split_at.isoformat(),
        )
        return False
    # Same, but late events arrived after that seal and opened a new generation.
    # Splitting it would leave its generations covering different intervals.
    if bucket is not None and bucket.generation > 1:
        log.warning(
            "Skipping split of a reducer bucket with a sealed generation",
            reducer_id=reducer.id,
            bucket_start=interval_start.isoformat(),
            split_at=split_at.isoformat(),
            generation=bucket.generation,
        )
        return False

    before = (
        await repository.aggregate_events(
            reducer, interval_start, split_at, customer_id, external_customer_id
        )
    )._asdict()
    after = (
        await repository.aggregate_events(
            reducer, split_at, interval_end, customer_id, external_customer_id
        )
    )._asdict()
    synced_at = (
        utc_now()
        if bucket is None and get_reducer_spec(reducer.kind).rollup == RollupMode.direct
        else (None if bucket is None else bucket.synced_at)
    )
    if bucket is None:
        await repository.create(
            ReducerBucket(
                organization_id=reducer.organization_id,
                reducer=reducer,
                customer_id=customer_id,
                external_customer_id=external_customer_id,
                bucket_start=interval_start,
                bucket_end=split_at,
                **before,
                synced_at=synced_at,
            ),
            flush=True,
        )
    else:
        await repository.update(bucket, update_dict={"bucket_end": split_at, **before})
    await repository.create(
        ReducerBucket(
            organization_id=reducer.organization_id,
            reducer=reducer,
            customer_id=customer_id,
            external_customer_id=external_customer_id,
            bucket_start=split_at,
            bucket_end=interval_end,
            **after,
            synced_at=synced_at,
        ),
        flush=True,
    )
    return True


async def split_at_boundaries(
    repository: ReducerBucketRepository,
    reducer: Reducer,
    customer: Customer,
    identity: tuple[UUID | None, str | None],
    boundaries: Sequence[datetime],
) -> bool:
    """Makes each boundary a bucket boundary of the customer identity, and
    returns whether they all are: one inside a sealed bucket can't be."""
    customer_id, external_customer_id = identity
    all_split = True
    for at in boundaries:
        with logfire.span(
            "Split reducer buckets",
            organization_id=str(customer.organization_id),
            reducer_id=str(reducer.id),
            customer_id=str(customer.id),
            bucket_customer_id=customer_id is not None,
            bucket_external_customer_id=external_customer_id is not None,
            at=at,
        ) as span:
            start, end = await get_interval_containing(
                repository, reducer, customer_id, external_customer_id, at
            )
            split = False
            if start != at:
                split = await split_interval(
                    repository,
                    reducer,
                    customer_id,
                    external_customer_id,
                    (start, end),
                    split_at=at,
                )
                all_split = all_split and split
            span.set_attribute("interval", [start.isoformat(), end.isoformat()])
            span.set_attribute("split", split)
    return all_split


async def add_to_closed_buckets(
    session: AsyncSession,
    contributions: Contributions,
    unique_contributions: UniqueContributions | None = None,
    *,
    now: datetime | None = None,
) -> None:
    """Adds the contributions in a fixed number of statements, whatever the
    number of buckets."""
    unique_contributions = unique_contributions or {}
    repository = ReducerBucketRepository.from_session(session)
    # Locks are all taken before writing any row, and rows are written in
    # chronological order like seal locks them, so a seal can't deadlock with us.
    bucket_ids = sorted([*contributions, *unique_contributions], key=get_bucket_key)
    await lock_buckets(repository, bucket_ids)
    buckets_by_slot: dict[
        tuple[UUID, datetime, UUID | None, str | None], list[ReducerBucket]
    ] = defaultdict(list)
    for bucket in await repository.get_all_starting_within_for_update(
        [
            (
                reducer,
                bucket_start,
                bucket_start + REDUCER_BUCKET_SIZE,
                customer_id,
                external_customer_id,
            )
            for reducer, bucket_start, customer_id, external_customer_id in bucket_ids
        ]
    ):
        buckets_by_slot[
            (
                bucket.reducer_id,
                get_reducer_bucket_start(bucket.bucket_start),
                bucket.customer_id,
                bucket.external_customer_id,
            )
        ].append(bucket)

    current_time = utc_now() if now is None else now
    additions: list[
        tuple[UUID, int, Decimal, Decimal | None, Decimal | None, datetime | None]
    ] = []
    unique_additions: list[tuple[UUID, int, list[UUID]]] = []
    new_buckets: list[dict[str, Any]] = []
    for bucket_id in bucket_ids:
        reducer, bucket_start, customer_id, external_customer_id = bucket_id
        slot_buckets = buckets_by_slot[
            (reducer.id, bucket_start, customer_id, external_customer_id)
        ]
        if isinstance(reducer.aggregation, UniqueAggregation):
            for start, end in get_slot_intervals(slot_buckets, bucket_start):
                event_hashes = [
                    value
                    for timestamp, value in unique_contributions[bucket_id]
                    if start <= timestamp < end
                ]
                if not event_hashes:
                    continue
                count = len(event_hashes)
                sorted_hashes = sorted(set(event_hashes))
                latest = max(
                    (bucket for bucket in slot_buckets if bucket.bucket_start == start),
                    key=lambda bucket: bucket.generation,
                    default=None,
                )
                if latest is not None and latest.sealed_at is None:
                    unique_additions.append((latest.id, count, sorted_hashes))
                    continue
                new_buckets.append(
                    {
                        "organization_id": reducer.organization_id,
                        "reducer_id": reducer.id,
                        "customer_id": customer_id,
                        "external_customer_id": external_customer_id,
                        "bucket_start": start,
                        "bucket_end": end,
                        "count": count,
                        "sum": Decimal(0),
                        "min": None,
                        "max": None,
                        "hashes": sorted_hashes,
                        "synced_at": None,
                        "generation": 1 if latest is None else latest.generation + 1,
                    }
                )
        else:
            synced_at = (
                current_time
                if get_reducer_spec(reducer.kind).rollup == RollupMode.direct
                else None
            )
            for start, end in get_slot_intervals(slot_buckets, bucket_start):
                values = [
                    value
                    for timestamp, value in contributions[bucket_id]
                    if start <= timestamp < end
                ]
                if not values:
                    continue
                count = len(values)
                total = Decimal(0)
                minimum: Decimal | None = None
                maximum: Decimal | None = None
                if isinstance(reducer.aggregation, PropertyAggregation):
                    total, minimum, maximum = (
                        sum(values, Decimal(0)),
                        min(values),
                        max(values),
                    )
                latest = max(
                    (bucket for bucket in slot_buckets if bucket.bucket_start == start),
                    key=lambda bucket: bucket.generation,
                    default=None,
                )
                if latest is not None and latest.sealed_at is None:
                    additions.append(
                        (latest.id, count, total, minimum, maximum, synced_at)
                    )
                    continue
                new_buckets.append(
                    {
                        "organization_id": reducer.organization_id,
                        "reducer_id": reducer.id,
                        "customer_id": customer_id,
                        "external_customer_id": external_customer_id,
                        "bucket_start": start,
                        "bucket_end": end,
                        "count": count,
                        "sum": total,
                        "min": minimum,
                        "max": maximum,
                        "hashes": None,
                        "synced_at": synced_at,
                        "generation": 1 if latest is None else latest.generation + 1,
                    }
                )
        enqueue_bucket_outpost_event(reducer, customer_id, external_customer_id)
    await repository.add_contributions(additions)
    await repository.add_unique_contributions(unique_additions)
    await repository.insert_all(new_buckets)


async def seal_buckets(
    session: AsyncSession,
    reducers: Sequence[Reducer],
    customer: Customer,
    *,
    until: datetime,
    since: datetime | None = None,
    boundaries: Sequence[datetime] = (),
    now: datetime | None = None,
) -> None:
    """Seals the customer's unsealed buckets until `until`, from `since` if
    given. `until`, `since` and, for delayed-seal reducers, `boundaries` all
    become bucket boundaries."""
    repository = ReducerBucketRepository.from_session(session)
    identities_by_reducer = {
        reducer.id: get_reducer_spec(reducer.kind).get_identities(customer)
        for reducer in reducers
    }
    edges = {until} if since is None else {since, until}
    split_at = {
        reducer.id: sorted(
            {*edges, *boundaries}
            if get_reducer_spec(reducer.kind).splits_at_boundaries
            else edges
        )
        for reducer in reducers
    }
    await lock_buckets(
        repository,
        [
            (
                reducer,
                get_reducer_bucket_start(at),
                customer_id,
                external_customer_id,
            )
            for reducer in reducers
            for at in split_at[reducer.id]
            for customer_id, external_customer_id in identities_by_reducer[reducer.id]
        ],
    )

    for reducer in sorted(reducers, key=lambda reducer: str(reducer.id)):
        spec = get_reducer_spec(reducer.kind)
        identities = identities_by_reducer[reducer.id]
        for customer_id, external_customer_id in identities:
            await split_at_boundaries(
                repository,
                reducer,
                customer,
                (customer_id, external_customer_id),
                split_at[reducer.id],
            )
        with logfire.span(
            "Seal reducer buckets",
            organization_id=str(customer.organization_id),
            reducer_id=str(reducer.id),
            customer_id=str(customer.id),
            until=until,
        ) as span:
            # A bucket created by a late event only counts the late events until
            # sync recomputes it. Recompute the ones sync never reached before
            # sealing them.
            if spec.rollup == RollupMode.buffered and (
                buckets := await repository.get_unsynced_for_seal(
                    reducer, identities, since=since, until=until
                )
            ):
                summaries: dict[UUID, list[UsageSummary]] = defaultdict(list)
                for (
                    bucket_id,
                    summary,
                ) in await repository.aggregate_unsynced_for_seal(
                    reducer, identities, since=since, until=until
                ):
                    summaries[bucket_id].append(summary)
                for bucket in buckets:
                    if bucket.id in summaries:
                        summary = merge_summaries(summaries[bucket.id])
                        update_dict: dict[str, Any] = {
                            "count": summary.count,
                            "sum": summary.total,
                            "min": summary.minimum,
                            "max": summary.maximum,
                            "synced_at": utc_now() if now is None else now,
                        }
                        if isinstance(reducer.aggregation, UniqueAggregation):
                            update_dict["hashes"] = sorted(summary.unique_hashes)
                        await repository.update(
                            bucket,
                            update_dict=update_dict,
                        )
            sealed = await repository.mark_as_sealed(
                reducer,
                identities,
                since=since,
                until=until,
                sealed_at=utc_now() if now is None else now,
            )
            span.set_attribute("sealed_buckets", sealed)
        if sealed:
            for customer_id, external_customer_id in identities:
                enqueue_bucket_outpost_event(reducer, customer_id, external_customer_id)


async def get_unbilled(
    repository: ReducerBucketRepository,
    reducer: Reducer,
    identities: Sequence[tuple[UUID | None, str | None]],
    order_id: UUID | None,
    *,
    since: datetime | None,
    until: datetime,
    now: datetime | None = None,
) -> BilledTotals:
    """ids, count, sum, min, max and (for a unique reducer) distinct hashes of
    the identities' sealed, unbilled buckets within [since, until), marked as
    billed by the order if there is one."""
    totals = await repository.get_unbilled_totals(
        reducer,
        identities,
        since=since,
        until=until,
        for_update=order_id is not None,
    )
    if order_id is not None:
        await repository.mark_ids_as_billed(
            totals[0], order_id, billed_at=utc_now() if now is None else now
        )
    return totals


async def bill_buckets(
    session: AsyncSession,
    reducers: Sequence[Reducer],
    customer: Customer,
    *,
    order_id: UUID | None,
    since: datetime | None,
    until: datetime,
    now: datetime | None = None,
) -> tuple[dict[UUID, Decimal], list[UUID]]:
    """Marks the customer's sealed, unbilled buckets within [since, until) as
    billed by the order, if any, and returns its quantity per reducer and the
    ids of its buckets."""
    repository = ReducerBucketRepository.from_session(session)
    quantities: dict[UUID, Decimal] = {}
    bucket_ids: list[UUID] = []
    for reducer in sorted(reducers, key=lambda reducer: str(reducer.id)):
        spec = get_reducer_spec(reducer.kind)
        identities = spec.get_identities(customer)
        with logfire.span(
            "Bill reducer buckets",
            organization_id=str(customer.organization_id),
            reducer_id=str(reducer.id),
            customer_id=str(customer.id),
            order_id=str(order_id),
            since=since,
            until=until,
        ) as span:
            billed_ids, *totals = await get_unbilled(
                repository,
                reducer,
                identities,
                order_id,
                since=since,
                until=until,
                now=now,
            )
            quantity = spec.finalize(
                to_usage_summary(*totals), reducer.aggregation.func
            )
            span.set_attribute("billed_buckets", len(billed_ids))
            span.set_attribute("quantity", str(quantity))
        quantities[reducer.id] = quantity
        bucket_ids.extend(billed_ids)
    return quantities, bucket_ids


async def sync_bucket_intervals(
    repository: ReducerBucketRepository,
    reducer: Reducer,
    bucket_start: datetime,
    customer_id: UUID | None,
    external_customer_id: str | None,
    *,
    now: datetime | None = None,
) -> bool:
    """Whether a bucket was synced for the first time or its statistics changed."""
    changed = False
    for start, end in await get_intervals(
        repository, reducer, bucket_start, customer_id, external_customer_id
    ):
        previous = await repository.get_latest_for_update(
            reducer, start, customer_id, external_customer_id
        )
        count, total, minimum, maximum, hashes = await repository.aggregate_events(
            reducer, start, end, customer_id, external_customer_id
        )
        if count == 0:
            continue
        if (
            hashes is not None
            and len(hashes) >= redis_store.UNIQUE_BUCKET_MAX_HOT_HASHES
        ):
            log.warning(
                "High-cardinality unique reducer bucket",
                organization_id=str(reducer.organization_id),
                reducer_id=str(reducer.id),
                unique_hash_count=len(hashes),
            )
        statistics = {
            "count": count,
            "sum": total,
            "min": minimum,
            "max": maximum,
            "hashes": hashes,
        }
        # Sealed buckets were billed: events since go to a new generation.
        if previous is not None and previous.sealed_at is None:
            changed = (
                changed
                or previous.synced_at is None
                or (
                    previous.count,
                    previous.sum,
                    previous.min,
                    previous.max,
                    previous.hashes,
                )
                != (count, total, minimum, maximum, hashes)
            )
            await repository.update(
                previous,
                update_dict={
                    **statistics,
                    "synced_at": utc_now() if now is None else now,
                },
            )
            continue
        changed = True
        await repository.create(
            ReducerBucket(
                organization_id=reducer.organization_id,
                reducer=reducer,
                customer_id=customer_id,
                external_customer_id=external_customer_id,
                bucket_start=start,
                bucket_end=end,
                **statistics,
                generation=1 if previous is None else previous.generation + 1,
                synced_at=utc_now() if now is None else now,
            ),
            flush=True,
        )
    return changed
