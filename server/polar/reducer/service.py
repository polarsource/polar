from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import assert_never
from uuid import UUID
from zoneinfo import ZoneInfo

import logfire
import structlog
from redis.exceptions import RedisError

from polar.customer.repository import CustomerRepository
from polar.event.repository import EventRepository
from polar.event.schemas import TIMESTAMP_AHEAD_TOLERANCE
from polar.event.system import SystemEvent
from polar.kit.db.postgres import AsyncReadSession
from polar.kit.time_queries import TimeInterval
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.meter.aggregation import (
    Aggregation,
    AggregationFunction,
    PropertyAggregation,
    SQLAggregationFunction,
)
from polar.meter.filter import Filter, FilterClause, FilterConjunction, FilterOperator
from polar.models import (
    Customer,
    Event,
    Meter,
    MeterReducer,
    Organization,
    Reducer,
)
from polar.models.event import EventSource
from polar.models.reducer import ReducerKind
from polar.outpost.stream import enqueue as enqueue_outpost_event
from polar.postgres import AsyncSession
from polar.redis import Redis
from polar.worker import enqueue_job

from . import buckets, cache, redis_store
from .bucket_repository import (
    ReducerBucketRepository,
    ReducerIdentity,
)
from .buckets import (
    REDUCER_BUCKET_SIZE,
    get_reducer_bucket_start,
    merge_summaries,
)
from .credit_service import credit_reducer
from .helpers import finalize_quantity, get_customer_identities
from .repository import ReducerRepository
from .types import (
    EMPTY_SUMMARY,
    Contributions,
    CustomerIdentity,
    CustomerMeterTotals,
    HotBucket,
    MeterUsage,
    UsageSummary,
    UsageWindow,
    WindowUsage,
)

log: Logger = structlog.get_logger()

# Buckets are in Postgres after 10 minutes, and billing waits 15: sealing
# normally runs in between.
SEAL_DELAY = timedelta(minutes=11)
# Until a seal splits the slot of a reset, its usage after the reset is read from
# its events, for no longer than this.
POST_RESET_EVENTS_READ_LIMIT = timedelta(minutes=15)
SYNC_CATCHUP_LOOKBACK = timedelta(hours=1)

CREDIT_AGGREGATION = PropertyAggregation(func=AggregationFunction.sum, property="units")


def _get_credit_filter(meter: Meter) -> Filter:
    """Matches the meter's `meter.credited` events."""
    return Filter(
        conjunction=FilterConjunction.and_,
        clauses=[
            FilterClause(
                property="source", operator=FilterOperator.eq, value=EventSource.system
            ),
            FilterClause(
                property="name",
                operator=FilterOperator.eq,
                value=SystemEvent.meter_credited,
            ),
            FilterClause(
                property="meter_id", operator=FilterOperator.eq, value=str(meter.id)
            ),
        ],
    )


__all__ = [
    "POST_RESET_EVENTS_READ_LIMIT",
    "REDUCER_BUCKET_SIZE",
    "SEAL_DELAY",
    "Contributions",
    "ReducerService",
    "get_reducer_bucket_start",
    "merge_summaries",
    "reducer",
]


class ReducerService:
    async def handle_system_event(self, session: AsyncSession, event: Event) -> None:
        """Routes a system event to its direct-ingested reducers and reset
        sealing handlers."""
        if event.is_meter_credit:
            await credit_reducer.add_event(session, event)
        elif (
            event.source == EventSource.system and event.name == SystemEvent.meter_reset
        ):
            assert event.customer_id is not None
            customer = await CustomerRepository.from_session(session).get_by_id(
                event.customer_id
            )
            if customer is not None:
                meter_id = UUID(event.user_metadata["meter_id"])
                await credit_reducer.seal_at(
                    session, customer, meter_id, at=event.timestamp
                )
                self.enqueue_seal(customer.id, meter_id, at=event.timestamp)
                await self.enqueue_usage_change(session, customer, meter_id)

    def enqueue_seal(self, customer_id: UUID, meter_id: UUID, *, at: datetime) -> None:
        """Seals the customer's usage before `at` once it has all reached Postgres,
        before billing gets to it."""
        delay = at + SEAL_DELAY - utc_now()
        enqueue_job(
            "reducer.seal",
            customer_id,
            meter_id,
            at.isoformat(),
            delay=max(int(delay.total_seconds() * 1000), 0),
        )

    async def seal(
        self,
        session: AsyncSession,
        customer: Customer,
        meter_id: UUID,
        *,
        at: datetime,
        boundaries: Sequence[datetime],
    ) -> None:
        """Makes `at` and `boundaries` bucket boundaries and seals the customer's
        buckets of every reducer of the meter before `at`."""
        try:
            async with session.begin_nested():
                reducers = [
                    reducer
                    for kind in ReducerKind
                    for reducer in (
                        await self._get_reducers(session, [meter_id], kind)
                    ).values()
                ]
                await self._seal_buckets(
                    session, reducers, customer, until=at, boundaries=boundaries
                )
        except Exception:
            log.exception(
                "Failed to seal reducer buckets",
                customer_id=customer.id,
                meter_id=meter_id,
                at=at.isoformat(),
            )

    async def enqueue_usage_change(
        self, session: AsyncReadSession, customer: Customer, meter_id: UUID
    ) -> None:
        """Logs a change of the customer's usage on the meter for Outpost: a reset
        moves the start of the usage its snapshots count."""
        reducers = await self._get_reducers(session, [meter_id], ReducerKind.usage)
        for reducer in reducers.values():
            for customer_id, external_customer_id in get_customer_identities(customer):
                buckets.enqueue_bucket_outpost_event(
                    reducer, customer_id, external_customer_id
                )

    async def has_usage(self, session: AsyncReadSession, meter: Meter) -> bool:
        """Whether the meter's usage reducer aggregated events into buckets."""
        reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter.id, ReducerKind.usage
        )
        if reducer is None:
            return False
        return await ReducerBucketRepository.from_session(session).has_usage(reducer)

    async def seal_usage(
        self,
        session: AsyncSession,
        customer: Customer,
        meter_ids: Iterable[UUID],
        *,
        windows: Sequence[UsageWindow],
        cutoff: datetime,
    ) -> tuple[dict[UUID, MeterUsage], dict[UUID, list[UUID]]]:
        """Seals the customer's usage in `windows` and its credits since the latest
        reset, and returns the usage and the ids of its buckets, per meter, without
        marking them as billed: for an order that doesn't exist yet.
        `mark_as_billed` then bills exactly those buckets, so usage arriving in
        between is left to the next order."""
        meter_ids = sorted(meter_ids)
        reducers = await self._get_reducers(session, meter_ids, ReducerKind.usage)
        observed = await self._seal_windows(
            session,
            customer,
            reducers,
            [window for window in windows if window.meter_id in reducers],
        )
        if observed is None:
            log.warning(
                "Incomplete reducer usage",
                customer_id=customer.id,
                reason="boundary_unavailable",
            )
            return {}, {}
        observed_usage, bucket_ids = observed
        credits, credit_bucket_ids_by_meter = await credit_reducer.settle(
            session,
            customer,
            meter_ids,
            cutoff=cutoff,
        )
        for meter_id, credit_bucket_ids in credit_bucket_ids_by_meter.items():
            bucket_ids[meter_id].extend(credit_bucket_ids)
        usage = {
            meter_id: MeterUsage(
                function=reducer.aggregation.func,
                windows=tuple(
                    usage
                    for usage in observed_usage
                    if usage.window.meter_id == meter_id
                ),
                credits=max(credits.get(meter_id, Decimal(0)), Decimal(0)),
            )
            for meter_id, reducer in reducers.items()
        }
        return usage, bucket_ids

    async def mark_as_billed(
        self, session: AsyncSession, bucket_ids: Sequence[UUID], *, order_id: UUID
    ) -> int:
        """Marks the buckets `seal_usage` returned as billed by the order, and
        returns how many weren't billed yet."""
        return await ReducerBucketRepository.from_session(session).mark_ids_as_billed(
            bucket_ids, order_id, billed_at=utc_now()
        )

    async def get_pending_usage(
        self,
        session: AsyncReadSession,
        redis: Redis,
        customer: Customer,
        meter_ids: Iterable[UUID],
        *,
        windows: Sequence[UsageWindow],
    ) -> dict[UUID, MeterUsage]:
        """What `seal_usage` would return now, without sealing
        anything: a preview, exact to the slot rather than the second.
        - A slot a window's start or end falls in counts in the window the slot
          starts in, until a seal splits it.
        - The last two slots are read from Redis, which still holds usage an
          order just billed.
        - Credits are those since the latest reset, so until the order following
          a reset bills the previous period's usage, it shows against the new
          period's credits.
        Billing splits and seals first, so an order charges the exact usage."""
        identities = get_customer_identities(customer)
        current_bucket_start = get_reducer_bucket_start(utc_now())
        previous_bucket_start = current_bucket_start - REDUCER_BUCKET_SIZE
        repository = ReducerBucketRepository.from_session(session)
        meter_ids = sorted(meter_ids)
        reducers = await self._get_reducers(session, meter_ids, ReducerKind.usage)
        credit_reducers = await self._get_reducers(
            session, meter_ids, ReducerKind.credit
        )
        usage: dict[UUID, MeterUsage] = {}
        for meter_id, reducer in reducers.items():
            function = reducer.aggregation.func
            window_usage: list[WindowUsage] = []
            for window in windows:
                if window.meter_id != meter_id:
                    continue
                cold = await repository.get_pending_totals(
                    reducer,
                    identities,
                    start=window.start,
                    end=min(window.end, previous_bucket_start),
                )
                hot_bucket_starts = [
                    bucket_start
                    for bucket_start in (previous_bucket_start, current_bucket_start)
                    if window.start <= bucket_start < window.end
                ]
                hot = (
                    await redis_store.get_bucket_totals(
                        redis, reducer.id, function, hot_bucket_starts, identities
                    )
                    if hot_bucket_starts
                    else []
                )
                summary = merge_summaries([cold, *hot])
                window_usage.append(WindowUsage(window, summary))
            credit = credit_reducers.get(meter_id)
            credits = Decimal(0)
            if credit is not None:
                key = (credit.id, customer.id)
                totals = await credit_reducer.get_totals(
                    session, credit.organization_id, [key]
                )
                credits = max(totals[key].total, Decimal(0))
            usage[meter_id] = MeterUsage(function, tuple(window_usage), credits)
        return usage

    async def _seal_windows(
        self,
        session: AsyncSession,
        customer: Customer,
        reducers: Mapping[UUID, Reducer],
        windows: Sequence[UsageWindow],
    ) -> tuple[list[WindowUsage], defaultdict[UUID, list[UUID]]] | None:
        """Seals the customer's usage in each window and returns it with the ids of
        its buckets per meter, or None if a window's start or end is inside a
        sealed bucket.
        The windows' starts and ends become bucket boundaries first.
        `reducers` are the usage reducers by meter id, one for each window's meter."""
        repository = ReducerBucketRepository.from_session(session)
        identities = get_customer_identities(customer)
        boundaries_by_meter: dict[UUID, set[datetime]] = defaultdict(set)
        for window in windows:
            boundaries_by_meter[window.meter_id].update((window.start, window.end))
        await buckets.lock_buckets(
            repository,
            [
                (reducers[meter_id], get_reducer_bucket_start(at), *identity)
                for meter_id, boundaries in boundaries_by_meter.items()
                for at in boundaries
                for identity in identities
            ],
        )
        for meter_id, boundaries in sorted(boundaries_by_meter.items()):
            for identity in identities:
                if not await buckets.split_at_boundaries(
                    repository,
                    reducers[meter_id],
                    customer,
                    identity,
                    sorted(boundaries),
                ):
                    return None

        usage: list[WindowUsage] = []
        bucket_ids: defaultdict[UUID, list[UUID]] = defaultdict(list)
        for window in windows:
            reducer = reducers[window.meter_id]
            with logfire.span(
                "Bill reducer buckets",
                organization_id=str(customer.organization_id),
                reducer_id=str(reducer.id),
                customer_id=str(customer.id),
                meter_id=str(window.meter_id),
                subscription_id=str(window.source_subscription_id),
                interval_id=str(window.interval_id),
                since=window.start,
                until=window.end,
            ) as span:
                await self._seal_buckets(
                    session, [reducer], customer, since=window.start, until=window.end
                )
                unbilled_ids, summary = await repository.get_unbilled_totals(
                    reducer, identities, since=window.start, until=window.end
                )
                span.set_attribute("billed_buckets", len(unbilled_ids))
                span.set_attribute(
                    "quantity",
                    str(finalize_quantity(summary, reducer.aggregation.func)),
                )
            usage.append(WindowUsage(window, summary))
            bucket_ids[window.meter_id].extend(unbilled_ids)
        return usage, bucket_ids

    async def sync_meter(self, session: AsyncSession, meter: Meter) -> Reducer:
        """Creates the meter's reducer of each kind and updates its usage reducer,
        which it returns."""
        repository = ReducerRepository.from_session(session)
        meter = await repository.get_meter_for_update(meter.id)
        usage: Reducer | None = None
        for kind in ReducerKind:
            reducer = await repository.get_by_meter_and_kind(meter.id, kind)
            match kind:
                case ReducerKind.usage:
                    if reducer is None:
                        usage = await self._create_reducer(
                            session, meter, kind, meter.filter, meter.aggregation
                        )
                    else:
                        usage = await repository.update(
                            reducer,
                            update_dict={
                                "filter": meter.filter,
                                "aggregation": meter.aggregation,
                            },
                        )
                case ReducerKind.credit:
                    if reducer is None:
                        await self._create_reducer(
                            session,
                            meter,
                            kind,
                            _get_credit_filter(meter),
                            CREDIT_AGGREGATION,
                        )
                case _:
                    assert_never(kind)
        assert usage is not None
        enqueue_outpost_event(meter.organization_id, {"type": "configuration"})
        return usage

    async def rollup(
        self,
        session: AsyncSession,
        redis: Redis,
        organization_id: UUID,
        events: Sequence[Event],
    ) -> int:
        """Returns the number of reducer buckets the events contributed to."""
        reducers = await cache.get_active_reducers(session, redis, organization_id)
        if not reducers:
            return 0

        now = utc_now()
        current_bucket_start = get_reducer_bucket_start(now)
        oldest_active_bucket_start = current_bucket_start - REDUCER_BUCKET_SIZE
        contributions = buckets.reduce_events_to_bucket_contributions(reducers, events)

        active = {
            bucket_id: values
            for bucket_id, values in contributions.items()
            if bucket_id[1] >= oldest_active_bucket_start
        }
        if active:
            # Roll up active events into buckets in Redis
            try:
                await redis_store.add_to_buckets(redis, active)
            except RedisError:
                log.exception(
                    "Failed to update active reducer buckets in Redis",
                    organization_id=organization_id,
                    bucket_count=len(active),
                    event_count=len(events),
                )

        closed = {
            bucket_id: values
            for bucket_id, values in contributions.items()
            if bucket_id[1] < current_bucket_start
        }
        if closed:
            await buckets.add_to_closed_buckets(session, closed, events=events)

        # Current buckets are only in Redis: `enqueue_bucket_syncs` persists them
        # once they close.
        return len(contributions)

    async def enqueue_bucket_syncs(
        self, session: AsyncSession, *, at: datetime
    ) -> None:
        """Enqueues a sync of every bucket with usage events in the two latest windows
        closed at `at`: each window is synced by two calls, so the second catches
        events committed after its window closed and covers for a missed call."""
        current_bucket_start = get_reducer_bucket_start(at)
        reducer_repository = ReducerRepository.from_session(session)
        bucket_repository = ReducerBucketRepository.from_session(session)
        for bucket_start in (
            current_bucket_start - 2 * REDUCER_BUCKET_SIZE,
            current_bucket_start - REDUCER_BUCKET_SIZE,
        ):
            bucket_end = bucket_start + REDUCER_BUCKET_SIZE
            for reducer in await reducer_repository.get_all_active_with_events(
                (ReducerKind.usage,), bucket_start, bucket_end
            ):
                for (
                    customer_id,
                    external_customer_id,
                ) in await bucket_repository.get_identities_with_events(
                    reducer, bucket_start, bucket_end
                ):
                    enqueue_job(
                        "reducer_bucket.sync",
                        reducer.id,
                        bucket_start.isoformat(),
                        customer_id,
                        external_customer_id,
                    )

    async def sync_bucket(
        self,
        session: AsyncSession,
        reducer_id: UUID,
        bucket_start: datetime,
        customer_id: UUID | None,
        external_customer_id: str | None,
    ) -> None:
        reducer = await ReducerRepository.from_session(
            session
        ).get_active_by_id_and_kinds(reducer_id, (ReducerKind.usage,))
        if reducer is None:
            return
        repository = ReducerBucketRepository.from_session(session)
        since = bucket_start - SYNC_CATCHUP_LOOKBACK
        synced_ends = await repository.get_last_synced_ends(
            reducer.organization_id,
            [(reducer.id, (customer_id, external_customer_id))],
            since=since,
        )
        last_synced = synced_ends.get((reducer.id, (customer_id, external_customer_id)))
        earlier_starts: list[datetime] = []
        if last_synced is None or last_synced < bucket_start:
            catchup_since = since if last_synced is None else max(since, last_synced)
            earlier_starts = await repository.get_bucket_starts_with_events(
                reducer,
                catchup_since,
                bucket_start,
                customer_id,
                external_customer_id,
                bucket_size=REDUCER_BUCKET_SIZE,
            )
        bucket_starts = [*earlier_starts, bucket_start]
        await buckets.lock_buckets(
            repository,
            [
                (reducer, start, customer_id, external_customer_id)
                for start in bucket_starts
            ],
        )
        changed = False
        for start in bucket_starts:
            # Each window is synced twice: the second sync mostly finds nothing new.
            if await buckets.sync_bucket_intervals(
                repository, reducer, start, customer_id, external_customer_id
            ):
                changed = True
        if changed:
            buckets.enqueue_bucket_outpost_event(
                reducer, customer_id, external_customer_id
            )

    async def get_cold_usage(
        self,
        session: AsyncReadSession,
        organization_id: UUID,
        identities: Sequence[ReducerIdentity],
        *,
        since: datetime,
        customers: Mapping[ReducerIdentity, UUID],
        aggregations: Mapping[UUID, Aggregation] | None = None,
    ) -> dict[ReducerIdentity, tuple[datetime, UsageSummary]]:
        """For each customer identity on its reducer, the end of its last fully
        synced slot starting from `since`, or `since`, with the summary of its
        usage not billed yet before it, since the latest meter reset of its
        customer in `customers`. Clients count whole slots: a slot a seal split,
        with only its first part synced, stays theirs."""
        repository = ReducerBucketRepository.from_session(session)
        synced_ends = await repository.get_last_synced_ends(
            organization_id, identities, since=since
        )
        cold_until = {
            identity: get_reducer_bucket_start(synced_ends[identity])
            if identity in synced_ends
            else since
            for identity in identities
        }
        resets = await EventRepository.from_session(
            session
        ).get_latest_meter_reset_timestamps(
            organization_id,
            set(customers.values()),
            {reducer_id for reducer_id, _ in customers},
        )
        totals = await repository.get_unsealed_totals_by_identity(
            organization_id,
            cold_until,
            # The seal of the usage before a reset runs minutes after it. Until it
            # splits the slot of the reset, the bucket of that slot starts before it.
            since={
                (reducer_id, identity): get_reducer_bucket_start(
                    resets[(reducer_id, customer_id)]
                )
                for (reducer_id, identity), customer_id in customers.items()
                if (reducer_id, customer_id) in resets
            },
            aggregations=aggregations,
        )
        return {
            identity: (cold_until[identity], totals[identity])
            for identity in identities
        }

    async def resend_billed_versions(
        self, session: AsyncReadSession, customer: Customer, organization: Organization
    ) -> None:
        """Sends Outpost the customer's snapshots of versioned meters again: the
        version the customer is billed on may have changed."""
        reducers = await ReducerRepository.from_session(
            session
        ).get_all_active_versioned_by_organization(organization.id)
        for reducer in reducers:
            for customer_id, external_customer_id in get_customer_identities(customer):
                buckets.enqueue_bucket_outpost_event(
                    reducer, customer_id, external_customer_id
                )

    async def get_stored_external_ids(
        self,
        session: AsyncReadSession,
        reducer: Reducer,
        customer_id: UUID | None,
        external_customer_id: str | None,
        *,
        bucket_start: datetime,
        external_ids: Sequence[str],
    ) -> set[str]:
        """The given external ids of the customer identity's stored events that the
        bucket starting at `bucket_start` counts. Its synced part counts them: a
        seal can split a bucket, and sync then recomputes each part on its own. So
        does any part for an event ingested after the bucket closed: ingest adds it
        to the bucket in the transaction that stores it."""
        bucket_end = bucket_start + REDUCER_BUCKET_SIZE
        synced_end = await ReducerBucketRepository.from_session(
            session
        ).get_synced_end_within(
            reducer.organization_id,
            reducer.id,
            customer_id,
            external_customer_id,
            bucket_start,
            bucket_end,
        )
        return await EventRepository.from_session(session).get_stored_external_ids(
            reducer.organization_id,
            external_ids,
            bucket_start=bucket_start,
            bucket_end=bucket_end,
            synced_end=synced_end,
        )

    async def get_database_now(self, session: AsyncReadSession) -> datetime:
        return await ReducerBucketRepository.from_session(session).get_database_now()

    async def get_active_meter_ids_for_customer(
        self,
        session: AsyncReadSession,
        redis: Redis,
        customer: Customer,
    ) -> set[UUID]:
        """Active meter IDs in `customer`'s organization where the customer has
        at least one persisted reducer bucket or hot Redis bucket."""
        meter_reducers = await ReducerRepository.from_session(
            session
        ).get_active_meter_reducers_by_organization(
            customer.organization_id, tuple(ReducerKind)
        )
        if not meter_reducers:
            return set()

        reducers_by_id: dict[UUID, Reducer] = {}
        meter_ids_by_reducer: dict[UUID, list[UUID]] = defaultdict(list)
        for meter_id, reducer in meter_reducers:
            reducers_by_id[reducer.id] = reducer
            meter_ids_by_reducer[reducer.id].append(meter_id)

        identities = get_customer_identities(customer)
        bucket_repository = ReducerBucketRepository.from_session(session)
        matched_reducer_ids = await bucket_repository.get_reducer_ids_with_buckets(
            customer.organization_id,
            list(reducers_by_id),
            identities,
        )

        unchecked_usage = [
            reducer
            for reducer in reducers_by_id.values()
            if reducer.kind == ReducerKind.usage
            and reducer.id not in matched_reducer_ids
        ]
        if unchecked_usage:
            now = utc_now()
            current_bucket_start = get_reducer_bucket_start(now)
            previous_bucket_start = current_bucket_start - REDUCER_BUCKET_SIZE
            next_bucket_start = current_bucket_start + REDUCER_BUCKET_SIZE
            hot_slots: tuple[datetime, ...] = (
                previous_bucket_start,
                current_bucket_start,
            )
            if now + TIMESTAMP_AHEAD_TOLERANCE >= next_bucket_start:
                hot_slots = (*hot_slots, next_bucket_start)
            try:
                hot_results = await redis_store.get_many_bucket_totals(
                    redis,
                    [
                        (r.id, r.aggregation.func, hot_slots, identities)
                        for r in unchecked_usage
                    ],
                )
                for reducer, summaries in zip(
                    unchecked_usage, hot_results, strict=True
                ):
                    if any(summary != EMPTY_SUMMARY for summary in summaries):
                        matched_reducer_ids.add(reducer.id)
            except RedisError:
                logfire.warn(
                    "Could not read hot reducer buckets for active meters",
                    customer_id=str(customer.id),
                )
                end = max(next_bucket_start, now + TIMESTAMP_AHEAD_TOLERANCE)
                slices = [
                    (index, r, previous_bucket_start, end, identities)
                    for index, r in enumerate(unchecked_usage)
                ]
                for index, summaries in (
                    await self._get_event_slice_summaries(bucket_repository, slices)
                ).items():
                    if any(summary != EMPTY_SUMMARY for summary in summaries):
                        matched_reducer_ids.add(unchecked_usage[index].id)

        return {
            meter_id
            for reducer_id in matched_reducer_ids
            for meter_id in meter_ids_by_reducer[reducer_id]
        }

    async def get_customer_meter_units(
        self,
        session: AsyncReadSession,
        redis: Redis | None,
        customer_meters: Sequence[tuple[Customer, UUID]],
        *,
        cutoff: datetime | None = None,
    ) -> list[tuple[Decimal | None, Decimal | None]]:
        """Each customer's consumed and credited units since the meter's latest
        reset before `cutoff`, in the order of `customer_meters`.

        When `redis` is `None` or `cutoff` is given, trailing usage after the
        cold buckets is aggregated directly from events. Credited units are
        `None` when `cutoff` is given."""
        return [
            (
                None if usage is None else finalize_quantity(usage[1], usage[0]),
                credited_units,
            )
            for usage, credited_units in await self._get_customer_meter_usage(
                session, redis, customer_meters, cutoff=cutoff
            )
        ]

    async def _get_customer_meter_usage(
        self,
        session: AsyncReadSession,
        redis: Redis | None,
        customer_meters: Sequence[tuple[Customer, UUID]],
        *,
        cutoff: datetime | None = None,
    ) -> list[tuple[tuple[AggregationFunction, UsageSummary] | None, Decimal | None]]:
        """The aggregation function and summary of each customer's usage since the
        meter's latest reset before `cutoff`, and its credited units."""
        if not customer_meters:
            return []
        now = utc_now()
        current_bucket_start = get_reducer_bucket_start(now)
        previous_bucket_start = current_bucket_start - REDUCER_BUCKET_SIZE
        cold_before = (
            previous_bucket_start
            if cutoff is None
            else min(previous_bucket_start, get_reducer_bucket_start(cutoff))
        )
        repository = ReducerBucketRepository.from_session(session)
        totals_by_item = await repository.get_customer_meter_totals(
            customer_meters, usage_closed_before=cold_before, cutoff=cutoff
        )

        event_slices: list[
            tuple[int, Reducer, datetime, datetime, Sequence[CustomerIdentity]]
        ] = []
        hot_by_item: dict[int, Sequence[UsageSummary]] | None = None
        if redis is not None and cutoff is None:
            try:
                hot_by_item = await self._get_hot_bucket_summaries(
                    redis,
                    customer_meters,
                    totals_by_item,
                    hot_slots=(previous_bucket_start, current_bucket_start),
                )
            except RedisError:
                logfire.warn(
                    "Could not read hot reducer buckets from Redis, falling back to Postgres",
                    customer_meters=[
                        f"{customer.id}:{meter_id}"
                        for customer, meter_id in customer_meters
                    ],
                )
        if hot_by_item is not None:
            post_reset_before: datetime | None = None
        else:
            hot_by_item = {}
            end = (
                cutoff
                if cutoff is not None
                else max(
                    current_bucket_start + REDUCER_BUCKET_SIZE,
                    now + TIMESTAMP_AHEAD_TOLERANCE,
                )
            )
            for index, ((customer, _), item) in enumerate(
                zip(customer_meters, totals_by_item, strict=True)
            ):
                if item.usage_reducer is None:
                    continue
                tail_start = (
                    max(item.since, cold_before)
                    if item.since is not None
                    else cold_before
                )
                if tail_start < end:
                    event_slices.append(
                        (
                            index,
                            item.usage_reducer,
                            tail_start,
                            end,
                            get_customer_identities(customer),
                        )
                    )
            post_reset_before = cold_before

        # The buckets of the slot a reset falls within start before it until a
        # seal splits the slot, so the usage after the reset is read from its
        # events.
        for index, item in enumerate(totals_by_item):
            if (
                item.usage_reducer is not None
                and item.since is not None
                and item.since != get_reducer_bucket_start(item.since)
                and item.unsplit_identities
                and now < item.since + POST_RESET_EVENTS_READ_LIMIT
                and (post_reset_before is None or item.since < post_reset_before)
            ):
                slot_end = get_reducer_bucket_start(item.since) + REDUCER_BUCKET_SIZE
                event_slices.append(
                    (
                        index,
                        item.usage_reducer,
                        item.since,
                        slot_end,
                        item.unsplit_identities,
                    )
                )

        events_by_item = await self._get_event_slice_summaries(repository, event_slices)

        return [
            (None, item.credited_units)
            if item.usage_reducer is None
            else (
                (
                    item.usage_reducer.aggregation.func,
                    merge_summaries(
                        [
                            item.cold_summary,
                            *hot_by_item.get(index, ()),
                            *events_by_item.get(index, ()),
                        ]
                    ),
                ),
                item.credited_units,
            )
            for index, item in enumerate(totals_by_item)
        ]

    async def _get_hot_bucket_summaries(
        self,
        redis: Redis,
        customer_meters: Sequence[tuple[Customer, UUID]],
        totals_by_item: Sequence[CustomerMeterTotals],
        *,
        hot_slots: tuple[datetime, ...],
    ) -> dict[int, Sequence[UsageSummary]]:
        indices: list[int] = []
        requests: list[
            tuple[
                UUID,
                AggregationFunction,
                list[datetime],
                list[CustomerIdentity],
            ]
        ] = []
        for index, ((customer, _), item) in enumerate(
            zip(customer_meters, totals_by_item, strict=True)
        ):
            if item.usage_reducer is None:
                continue
            indices.append(index)
            requests.append(
                (
                    item.usage_reducer.id,
                    item.usage_reducer.aggregation.func,
                    [
                        slot
                        for slot in hot_slots
                        if item.since is None or slot >= item.since
                    ],
                    get_customer_identities(customer),
                )
            )
        if not requests:
            return {}
        return dict(
            zip(
                indices,
                await redis_store.get_many_bucket_totals(redis, requests),
                strict=True,
            )
        )

    async def _get_event_slice_summaries(
        self,
        repository: ReducerBucketRepository,
        slices: Sequence[
            tuple[int, Reducer, datetime, datetime, Sequence[CustomerIdentity]]
        ],
    ) -> dict[int, list[UsageSummary]]:
        if not slices:
            return {}
        owners: list[int] = []
        requests: list[tuple[Reducer, datetime, datetime, UUID | None, str | None]] = []
        for index, reducer, start, end, identities in slices:
            for customer_id, external_customer_id in identities:
                owners.append(index)
                requests.append(
                    (reducer, start, end, customer_id, external_customer_id)
                )
        summaries_by_item: dict[int, list[UsageSummary]] = defaultdict(list)
        for request_index, summary in (
            await repository.aggregate_events_batch(requests, include_sealed=True)
        ).items():
            summaries_by_item[owners[request_index]].append(summary)
        return summaries_by_item

    async def get_meter_quantities(
        self,
        session: AsyncReadSession,
        redis: Redis,
        meter_id: UUID,
        *,
        start_timestamp: datetime,
        end_timestamp: datetime,
        interval: TimeInterval,
        timezone: ZoneInfo,
        identities: Sequence[CustomerIdentity] | None = None,
        customer_aggregation_function: SQLAggregationFunction | None = None,
    ) -> tuple[list[tuple[datetime, Decimal]], Decimal]:
        """Time-bucketed quantities and overall total for the meter.

        Both filtered (`identities` provided) and unfiltered (`identities=None`)
        queries merge cold Postgres buckets with the two trailing Redis hot
        slots; an empty `identities` sequence returns zero quantities.
        """
        if identities is not None:
            identities = list(dict.fromkeys(identities))
        reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter_id, ReducerKind.usage
        )
        repository = ReducerBucketRepository.from_session(session)
        hot_buckets: list[HotBucket] = []
        cold_before: datetime | None = None

        if reducer is not None and (identities is None or identities):
            current_start = get_reducer_bucket_start(utc_now())
            previous_start = current_start - REDUCER_BUCKET_SIZE
            hot_slots = (previous_start, current_start)
            if identities is not None:
                cold_before = previous_start
                hot_buckets = await self._get_meter_hot_buckets(
                    repository, redis, reducer, hot_slots, identities
                )
            else:
                hot_buckets, cold_before = await self._get_unfiltered_meter_hot_buckets(
                    redis, reducer, hot_slots
                )

        return await repository.get_meter_quantities(
            reducer,
            start_timestamp=start_timestamp,
            end_timestamp=end_timestamp,
            interval=interval,
            timezone=timezone,
            identities=identities,
            hot_buckets=hot_buckets,
            cold_before=cold_before,
            customer_aggregation_function=customer_aggregation_function,
        )

    async def _get_unfiltered_meter_hot_buckets(
        self,
        redis: Redis,
        reducer: Reducer,
        hot_slots: Sequence[datetime],
    ) -> tuple[list[HotBucket], datetime | None]:
        try:
            return await redis_store.get_all_existing_bucket_totals(
                redis, reducer.id, reducer.aggregation.func, hot_slots
            )
        except RedisError:
            log.warning(
                "Could not read unfiltered meter quantities hot buckets from Redis",
                reducer_id=str(reducer.id),
            )
            return [], None

    async def _get_meter_hot_buckets(
        self,
        repository: ReducerBucketRepository,
        redis: Redis,
        reducer: Reducer,
        hot_slots: Sequence[datetime],
        identities: Sequence[CustomerIdentity],
    ) -> list[HotBucket]:
        try:
            return await redis_store.get_existing_bucket_totals(
                redis, reducer.id, reducer.aggregation.func, hot_slots, identities
            )
        except RedisError:
            log.warning(
                "Could not read meter quantities hot buckets from Redis",
                reducer_id=str(reducer.id),
            )

        requests = [
            (reducer, slot, slot + REDUCER_BUCKET_SIZE, customer_id, external_id)
            for slot in hot_slots
            for customer_id, external_id in identities
        ]
        summaries = await repository.aggregate_events_batch(
            requests, include_sealed=True
        )
        return [
            (slot, customer_id, external_id, summaries[index])
            for index, (_, slot, _, customer_id, external_id) in enumerate(requests)
            if index in summaries
        ]

    async def _create_reducer(
        self,
        session: AsyncSession,
        meter: Meter,
        kind: ReducerKind,
        filter: Filter,
        aggregation: Aggregation,
    ) -> Reducer:
        reducer = await ReducerRepository.from_session(session).create(
            Reducer(
                organization=meter.organization,
                kind=kind,
                filter=filter,
                aggregation=aggregation,
            )
        )
        session.add(MeterReducer(meter=meter, reducer=reducer))
        return reducer

    async def _get_reducers(
        self,
        session: AsyncReadSession,
        meter_ids: Iterable[UUID],
        kind: ReducerKind,
    ) -> dict[UUID, Reducer]:
        """The meters' reducers of the kind with buckets, by meter id."""
        repository = ReducerRepository.from_session(session)
        reducers: dict[UUID, Reducer] = {}
        for meter_id in meter_ids:
            reducer = await repository.get_by_meter_and_kind(meter_id, kind)
            if reducer is not None:
                reducers[meter_id] = reducer
        return reducers

    async def _seal_buckets(
        self,
        session: AsyncSession,
        reducers: Sequence[Reducer],
        customer: Customer,
        *,
        until: datetime,
        since: datetime | None = None,
        boundaries: Sequence[datetime] = (),
    ) -> None:
        await buckets.seal_buckets(
            session,
            reducers,
            customer,
            until=until,
            since=since,
            boundaries=boundaries,
        )


reducer = ReducerService()
