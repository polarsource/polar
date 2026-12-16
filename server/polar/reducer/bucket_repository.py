from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import (
    ARRAY,
    CTE,
    TIMESTAMP,
    BigInteger,
    ColumnElement,
    ColumnExpressionArgument,
    Numeric,
    Row,
    Select,
    String,
    Uuid,
    and_,
    any_,
    bindparam,
    case,
    cast,
    column,
    distinct,
    false,
    func,
    literal,
    literal_column,
    null,
    or_,
    select,
    text,
    true,
    union,
    union_all,
    update,
    values,
)
from sqlalchemy.dialects.postgresql import aggregate_order_by, insert
from sqlalchemy.orm import InstrumentedAttribute, aliased

from polar.event.repository import EventRepository
from polar.event.schemas import TIMESTAMP_AHEAD_TOLERANCE
from polar.kit.db.locking import pg_advisory_xact_locks
from polar.kit.repository import RepositoryBase
from polar.kit.time_queries import TimeInterval, get_timestamp_series_cte
from polar.kit.utils import utc_now
from polar.meter.aggregation import (
    AggregationFunction,
    PropertyAggregation,
    UniqueAggregation,
)
from polar.models import (
    Customer,
    Event,
    MeterReducer,
    Reducer,
    ReducerBucket,
    StagedEvent,
)
from polar.models.event import EventSource
from polar.models.reducer import ReducerKind

from .redis_store import BucketId, get_reducer_bucket_key
from .types import BucketTotals, UsageSummary

INGESTED_BEFORE_TIMESTAMP_MARGIN = TIMESTAMP_AHEAD_TOLERANCE

# count, sum, min and max.
type Totals = tuple[Any, Any, Any, Any]
# count, sum, min, max and (for unique reducers) sorted distinct hashes.
type UnsealedTotals = tuple[Any, Any, Any, Any, list[UUID] | None]
# bucket ids, count, sum, min, max and (for unique reducers) distinct hashes.
type BilledTotals = tuple[list[UUID], Any, Any, Any, Any, list[UUID] | None]
type CustomerIdentity = tuple[UUID | None, str | None]
# A customer identity's buckets on one reducer.
type ReducerIdentity = tuple[UUID, CustomerIdentity]


def _is_customer(
    model: type[Event | StagedEvent | ReducerBucket],
    customer_id: UUID | None,
    external_customer_id: str | None,
) -> ColumnElement[bool]:
    return and_(
        model.customer_id == customer_id,
        model.external_customer_id == external_customer_id,
    )


def _is_any_customer(
    identities: Sequence[tuple[UUID | None, str | None]],
) -> ColumnElement[bool]:
    return or_(
        *(
            _is_customer(ReducerBucket, customer_id, external_customer_id)
            for customer_id, external_customer_id in identities
        )
    )


def _is_among_customers(
    identities: Iterable[tuple[UUID | None, str | None]],
) -> ColumnElement[bool]:
    """One IN list per identity shape (customer id, external id or both), which the
    identity index can use, where one condition per identity would be checked on
    every bucket. A bucket pairing one identity's customer id with another's
    external id matches too, so the caller keeps only the identities it asked for."""
    shapes: dict[tuple[bool, bool], list[tuple[UUID | None, str | None]]] = {}
    for customer_id, external_customer_id in identities:
        shape = (customer_id is not None, external_customer_id is not None)
        shapes.setdefault(shape, []).append((customer_id, external_customer_id))
    return or_(
        *(
            and_(
                ReducerBucket.customer_id.in_(
                    {customer_id for customer_id, _ in shaped}
                )
                if by_customer_id
                else ReducerBucket.customer_id.is_(None),
                ReducerBucket.external_customer_id.in_(
                    {external_customer_id for _, external_customer_id in shaped}
                )
                if by_external_id
                else ReducerBucket.external_customer_id.is_(None),
            )
            for (by_customer_id, by_external_id), shaped in shapes.items()
        )
    )


def _event_clauses(
    model: type[Event | StagedEvent],
    reducer: Reducer,
    bucket_start: datetime | InstrumentedAttribute[datetime],
    bucket_end: datetime | InstrumentedAttribute[datetime],
) -> tuple[ColumnExpressionArgument[bool], ...]:
    """The reducer's events in the range: system events for a credit reducer, user
    events otherwise."""
    aggregation_clause = (
        reducer.aggregation.get_unique_sql_clause(model)
        if isinstance(reducer.aggregation, UniqueAggregation)
        else reducer.aggregation.get_sql_clause(model)
    )
    return (
        model.organization_id == reducer.organization_id,
        model.source
        == (
            EventSource.system
            if reducer.kind == ReducerKind.credit
            else EventSource.user
        ),
        model.timestamp >= bucket_start,
        model.timestamp < bucket_end,
        # Events are never ingested before their timestamp, beyond clock skew:
        # this bound lets the identity indexes skip the customer's history.
        model.ingested_at >= bucket_start - INGESTED_BEFORE_TIMESTAMP_MARGIN,
        reducer.filter.get_sql_clause(model),
        aggregation_clause,
    )


def _statistics(model: type[Event | StagedEvent], reducer: Reducer) -> Totals:
    aggregation = reducer.aggregation
    statistics: tuple[Any, Any, Any]
    if isinstance(aggregation, PropertyAggregation):
        value = aggregation.get_sql_value(model)
        statistics = (
            func.coalesce(func.sum(value), 0),
            func.min(value),
            func.max(value),
        )
    else:
        statistics = (
            literal(0).cast(Numeric),
            null().cast(Numeric),
            null().cast(Numeric),
        )
    return (
        func.count().label("count"),
        statistics[0].label("sum"),
        statistics[1].label("min"),
        statistics[2].label("max"),
    )


def _starts_within(
    reducer: Reducer,
    start: datetime,
    end: datetime,
    customer_id: UUID | None,
    external_customer_id: str | None,
) -> ColumnElement[bool]:
    return and_(
        ReducerBucket.organization_id == reducer.organization_id,
        ReducerBucket.reducer_id == reducer.id,
        ReducerBucket.bucket_start >= start,
        ReducerBucket.bucket_start < end,
        _is_customer(ReducerBucket, customer_id, external_customer_id),
    )


def _distinct_hashes(
    *clauses: ColumnElement[bool], ordered: bool = False
) -> ColumnElement[Any]:
    """The distinct hashes of the buckets matching the clauses, sorted if
    `ordered`. `SELECT DISTINCT` can hash them, where `array_agg(DISTINCT ...)`
    sorts every stored copy."""
    unnested = (
        func.unnest(ReducerBucket.hashes)
        .table_valued(column("hash", Uuid))
        .render_derived("u")
        .lateral()
    )
    distinct_hashes = (
        select(unnested.c.hash)
        .select_from(ReducerBucket)
        .join(unnested, true())
        .where(*clauses, unnested.c.hash.is_not(None))
        .distinct()
        .correlate_except(ReducerBucket)
    )
    if ordered:
        # Materialized, or Postgres sorts every stored copy to serve the ORDER BY too
        hashes = distinct_hashes.cte("distinct_hashes", nesting=True).prefix_with(
            "MATERIALIZED", dialect="postgresql"
        )
        distinct_hashes = select(hashes.c.hash).order_by(hashes.c.hash)
    return func.array(distinct_hashes.scalar_subquery(), type_=ARRAY(Uuid))


def _with_distinct_hashes(
    statement: Select[Any], *, ordered: bool = False
) -> Select[Any]:
    """The grouped statement with its trailing `bucket_ids` column replaced by
    the distinct hashes of those buckets, sorted if `ordered`."""
    grouped = statement.subquery()
    *columns, bucket_ids = grouped.c
    return select(
        *columns,
        _distinct_hashes(ReducerBucket.id == any_(bucket_ids), ordered=ordered).label(
            "hashes"
        ),
    )


def get_customer_identities(
    customer: Customer,
) -> list[tuple[UUID | None, str | None]]:
    """The (customer_id, external_customer_id) pairs the customer's buckets use."""
    identities: list[tuple[UUID | None, str | None]] = [(customer.id, None)]
    if customer.external_id is not None:
        identities.append((None, customer.external_id))
        identities.append((customer.id, customer.external_id))
    return identities


class ReducerBucketRepository(RepositoryBase[ReducerBucket]):
    model = ReducerBucket

    async def lock_buckets(self, bucket_ids: Sequence[BucketId]) -> None:
        """Locks the buckets of each bucket id exclusively until the transaction
        ends, in one round trip and in the order of `bucket_ids`."""
        await pg_advisory_xact_locks(
            self.session,
            "reducer_bucket.buckets",
            [
                get_reducer_bucket_key(
                    reducer.id, bucket_start, customer_id, external_customer_id
                )
                for reducer, bucket_start, customer_id, external_customer_id in (
                    bucket_ids
                )
            ],
        )

    async def aggregate_events(
        self,
        reducer: Reducer,
        bucket_start: datetime,
        bucket_end: datetime,
        customer_id: UUID | None,
        external_customer_id: str | None,
    ) -> Row[Any, Any, Any, Any, Any]:
        """count, sum, min, max and unique hashes of the customer identity's events
        for the reducer in the range, ingested after its latest sealed bucket:
        system events for a credit reducer, user events otherwise."""
        # Events still waiting in `staged_events` count too: the mover takes each one
        # out of `staged_events` and into `events` in a single transaction, so this
        # one statement sees every event exactly once.
        if isinstance(reducer.aggregation, UniqueAggregation):
            sealed_at = self._latest_sealed_at_subquery(
                reducer, bucket_start, customer_id, external_customer_id
            )
            matched = union_all(
                *(
                    select(reducer.aggregation.get_sql_hash(model).label("hash")).where(
                        *_event_clauses(model, reducer, bucket_start, bucket_end),
                        _is_customer(model, customer_id, external_customer_id),
                        or_(sealed_at.is_(None), model.ingested_at > sealed_at),
                    )
                    for model in (Event, StagedEvent)
                )
            ).subquery("unique_events")
            statement = select(
                func.count().label("count"),
                literal(0).cast(Numeric).label("sum"),
                null().cast(Numeric).label("min"),
                null().cast(Numeric).label("max"),
                func.coalesce(
                    func.array_agg(
                        aggregate_order_by(distinct(matched.c.hash), matched.c.hash)
                    ),
                    literal_column("'{}'::uuid[]"),
                ).label("hashes"),
            ).select_from(matched)
            result = await self.session.execute(statement)
            return result.one()

        events = self._aggregate_statement(
            Event, reducer, bucket_start, bucket_end, customer_id, external_customer_id
        ).subquery("events_statistics")
        staged_events = self._aggregate_statement(
            StagedEvent,
            reducer,
            bucket_start,
            bucket_end,
            customer_id,
            external_customer_id,
        ).subquery("staged_events_statistics")
        statement = select(
            (events.c.count + staged_events.c.count).label("count"),
            (events.c.sum + staged_events.c.sum).label("sum"),
            func.least(events.c.min, staged_events.c.min).label("min"),
            func.greatest(events.c.max, staged_events.c.max).label("max"),
            null().cast(ARRAY(Uuid)).label("hashes"),
        ).select_from(events.join(staged_events, true()))
        result = await self.session.execute(statement)
        return result.one()

    async def aggregate_events_batch(
        self,
        requests: Sequence[tuple[Reducer, datetime, datetime, UUID | None, str | None]],
    ) -> list[tuple[int, UsageSummary]]:
        """count, sum, min, max and unique hashes of each request's stored and
        staged events in one statement, tagged with the request index."""
        if not requests:
            return []
        statement = union_all(
            *(
                self._aggregate_statement(
                    model,
                    reducer,
                    bucket_start,
                    bucket_end,
                    customer_id,
                    external_customer_id,
                ).add_columns(literal(index).label("index"))
                for index, (
                    reducer,
                    bucket_start,
                    bucket_end,
                    customer_id,
                    external_customer_id,
                ) in enumerate(requests)
                for model in (Event, StagedEvent)
            )
        )
        return [
            (
                index,
                UsageSummary(
                    count=count,
                    total=Decimal(total),
                    minimum=None if minimum is None else Decimal(minimum),
                    maximum=None if maximum is None else Decimal(maximum),
                    unique_hashes=frozenset(hashes or ()),
                ),
            )
            for count, total, minimum, maximum, hashes, index in (
                await self.session.execute(statement)
            )
        ]

    async def get_identities_with_events(
        self, reducer: Reducer, bucket_start: datetime, bucket_end: datetime
    ) -> Sequence[tuple[UUID | None, str | None]]:
        """The customer identities with events for the reducer in the range, like
        `aggregate_events` counts them, including those still in `staged_events`."""
        statement = union(
            *(
                select(model.customer_id, model.external_customer_id).where(
                    *_event_clauses(model, reducer, bucket_start, bucket_end)
                )
                for model in (Event, StagedEvent)
            )
        )
        result = await self.session.execute(statement)
        return [
            (customer_id, external_customer_id)
            for customer_id, external_customer_id in result.all()
        ]

    def _latest_sealed_at_subquery(
        self,
        reducer: Reducer,
        bucket_start: datetime,
        customer_id: UUID | None,
        external_customer_id: str | None,
    ) -> Any:
        return (
            select(func.max(ReducerBucket.sealed_at))
            .where(
                ReducerBucket.organization_id == reducer.organization_id,
                ReducerBucket.reducer_id == reducer.id,
                ReducerBucket.bucket_start == bucket_start,
                _is_customer(ReducerBucket, customer_id, external_customer_id),
            )
            .scalar_subquery()
        )

    def _aggregate_statement(
        self,
        model: type[Event | StagedEvent],
        reducer: Reducer,
        bucket_start: datetime,
        bucket_end: datetime,
        customer_id: UUID | None,
        external_customer_id: str | None,
    ) -> Select[*tuple[Any, ...]]:
        sealed_at = self._latest_sealed_at_subquery(
            reducer, bucket_start, customer_id, external_customer_id
        )
        hashes_column = (
            func.coalesce(
                func.array_agg(distinct(reducer.aggregation.get_sql_hash(model))),
                literal_column("'{}'::uuid[]"),
            ).label("hashes")
            if isinstance(reducer.aggregation, UniqueAggregation)
            else null().cast(ARRAY(Uuid)).label("hashes")
        )
        return select(*_statistics(model, reducer), hashes_column).where(
            *_event_clauses(model, reducer, bucket_start, bucket_end),
            _is_customer(model, customer_id, external_customer_id),
            or_(sealed_at.is_(None), model.ingested_at > sealed_at),
        )

    async def get_all_starting_within(
        self,
        reducer: Reducer,
        start: datetime,
        end: datetime,
        customer_id: UUID | None,
        external_customer_id: str | None,
    ) -> Sequence[ReducerBucket]:
        statement = self.get_base_statement().where(
            _starts_within(reducer, start, end, customer_id, external_customer_id)
        )
        return await self.get_all(statement)

    async def get_all_by_identities_starting_within(
        self,
        reducer: Reducer,
        identities: Sequence[CustomerIdentity],
        start: datetime,
        end: datetime | None,
    ) -> Sequence[ReducerBucket]:
        statement = self.get_base_statement().where(
            ReducerBucket.organization_id == reducer.organization_id,
            ReducerBucket.reducer_id == reducer.id,
            ReducerBucket.bucket_start >= start,
            _is_any_customer(identities),
        )
        if end is not None:
            statement = statement.where(ReducerBucket.bucket_start < end)
        return await self.get_all(statement)

    async def get_window_totals(
        self,
        reducer: Reducer,
        identities: Sequence[CustomerIdentity],
        windows: Sequence[tuple[datetime, datetime]],
    ) -> dict[tuple[int, UUID | None, bool, int, UUID | None], BucketTotals]:
        root = aliased(ReducerBucket)
        window = case(
            *(
                (
                    and_(
                        ReducerBucket.bucket_start >= start,
                        ReducerBucket.bucket_start < end,
                    ),
                    index,
                )
                for index, (start, end) in enumerate(windows)
            ),
        ).label("window")
        root_join = and_(
            root.organization_id == ReducerBucket.organization_id,
            root.reducer_id == ReducerBucket.reducer_id,
            root.customer_id.is_not_distinct_from(ReducerBucket.customer_id),
            root.external_customer_id.is_not_distinct_from(
                ReducerBucket.external_customer_id
            ),
            root.bucket_start == ReducerBucket.bucket_start,
            root.generation == 1,
        )
        where_clauses = (
            ReducerBucket.organization_id == reducer.organization_id,
            ReducerBucket.reducer_id == reducer.id,
            ReducerBucket.bucket_start >= min(start for start, _ in windows),
            ReducerBucket.bucket_start < max(end for _, end in windows),
            ReducerBucket.count > 0,
            _is_any_customer(identities),
        )
        is_unique = isinstance(reducer.aggregation, UniqueAggregation)
        if is_unique:
            sum_col: Any = literal(0).cast(Numeric).label("sum")
            min_col: Any = null().cast(Numeric).label("min")
            max_col: Any = null().cast(Numeric).label("max")
        else:
            sum_col = func.sum(ReducerBucket.sum)
            min_col = func.min(ReducerBucket.min)
            max_col = func.max(ReducerBucket.max)

        keys = (
            window,
            root.order_id.label("root_order_id"),
            root.sealed_at.is_(None).label("root_open"),
            ReducerBucket.generation,
            ReducerBucket.order_id,
        )
        statement = (
            select(
                *keys,
                func.sum(ReducerBucket.count),
                sum_col,
                min_col,
                max_col,
                func.min(ReducerBucket.bucket_start),
                func.max(ReducerBucket.bucket_end),
                func.bool_or(ReducerBucket.sealed_at.is_(None)),
                func.bool_or(ReducerBucket.billed_at.is_(None)),
                func.array_agg(ReducerBucket.id).label("bucket_ids")
                if is_unique
                else null().cast(ARRAY(Uuid)),
            )
            .select_from(ReducerBucket)
            .outerjoin(root, root_join)
            .where(*where_clauses)
            .group_by(*keys)
        )
        if is_unique:
            statement = _with_distinct_hashes(statement)
        result = await self.session.execute(statement)
        return {
            (index, root_order_id, root_open, generation, order_id): BucketTotals(
                UsageSummary(
                    int(count),
                    total,
                    minimum,
                    maximum,
                    unique_hashes=frozenset(hashes or ()),
                ),
                start,
                end,
                has_open,
                has_unbilled,
            )
            for (
                index,
                root_order_id,
                root_open,
                generation,
                order_id,
                count,
                total,
                minimum,
                maximum,
                start,
                end,
                has_open,
                has_unbilled,
                hashes,
            ) in result.tuples().all()
            if index is not None
        }

    async def get_totals_by_order(
        self,
        reducer: Reducer,
        identities: Sequence[CustomerIdentity],
        order_ids: Sequence[UUID],
    ) -> dict[UUID, UsageSummary]:
        statement = (
            select(
                ReducerBucket.order_id,
                func.sum(ReducerBucket.count),
                func.sum(ReducerBucket.sum),
                func.min(ReducerBucket.min),
                func.max(ReducerBucket.max),
            )
            .where(
                ReducerBucket.organization_id == reducer.organization_id,
                ReducerBucket.reducer_id == reducer.id,
                ReducerBucket.order_id.in_(order_ids),
                _is_any_customer(identities),
            )
            .group_by(ReducerBucket.order_id)
        )
        result = await self.session.execute(statement)
        return {
            order_id: UsageSummary(int(count), total, minimum, maximum)
            for order_id, count, total, minimum, maximum in result.tuples().all()
            if order_id is not None
        }

    async def get_all_starting_within_for_update(
        self,
        slots: Sequence[tuple[Reducer, datetime, datetime, UUID | None, str | None]],
    ) -> Sequence[ReducerBucket]:
        """The buckets of each (reducer, start, end, customer identity) slot, like
        `get_all_starting_within`, locked."""
        statement = (
            self.get_base_statement()
            .where(or_(*(_starts_within(*slot) for slot in slots)))
            .with_for_update()
        )
        return await self.get_all(statement)

    async def get_latest_for_update(
        self,
        reducer: Reducer,
        bucket_start: datetime,
        customer_id: UUID | None,
        external_customer_id: str | None,
    ) -> ReducerBucket | None:
        """The customer identity's bucket of the highest generation."""
        statement = (
            self.get_base_statement()
            .where(
                ReducerBucket.organization_id == reducer.organization_id,
                ReducerBucket.reducer_id == reducer.id,
                ReducerBucket.bucket_start == bucket_start,
                _is_customer(ReducerBucket, customer_id, external_customer_id),
            )
            .order_by(ReducerBucket.generation.desc())
            .limit(1)
            .with_for_update()
        )
        return await self.get_one_or_none(statement)

    async def get_unsealed_totals_by_identity(
        self,
        organization_id: UUID,
        before: Mapping[ReducerIdentity, datetime | None],
        *,
        since: Mapping[ReducerIdentity, datetime] | None = None,
        unique_reducer_ids: Iterable[UUID] = (),
    ) -> dict[ReducerIdentity, UnsealedTotals]:
        """count, sum, min, max and (for unique reducers) sorted distinct hashes of
        each identity's unsealed buckets on its reducer, starting before the
        identity's datetime in `before` if given, and from its datetime in `since`
        if it has one."""
        if not before:
            return {}
        since = since or {}
        unique_ids = set(unique_reducer_ids)
        # Pairs that share an identity, bounds and aggregation kind share one
        # condition: a cold customer's reducers mostly do, so conditions don't grow.
        reducers_by_bound: dict[
            tuple[CustomerIdentity, datetime | None, datetime | None, bool], set[UUID]
        ] = {}
        for (reducer_id, identity), end in before.items():
            start = since.get((reducer_id, identity))
            reducers_by_bound.setdefault(
                (identity, start, end, reducer_id in unique_ids), set()
            ).add(reducer_id)
        # Identities that share their reducers and bounds share one condition too.
        identities_by_bound: dict[
            tuple[datetime | None, datetime | None, bool, frozenset[UUID]],
            list[CustomerIdentity],
        ] = {}
        for (identity, start, end, is_unique), reducer_ids in reducers_by_bound.items():
            identities_by_bound.setdefault(
                (start, end, is_unique, frozenset(reducer_ids)), []
            ).append(identity)
        # One statement per group, which carries its index: a group may also match a
        # bucket pairing two of its identities, counted only by the group that asked
        # for that pair, within its own bounds.
        groups = list(identities_by_bound.items())
        group_of = {
            (reducer_id, identity): index
            for index, ((_, _, _, reducer_ids), identities) in enumerate(groups)
            for identity in identities
            for reducer_id in reducer_ids
        }
        statements = []
        for index, (
            (start, end, is_unique, group_reducer_ids),
            identities,
        ) in enumerate(groups):
            clauses = (
                ReducerBucket.organization_id == organization_id,
                ReducerBucket.reducer_id.in_(group_reducer_ids),
                ReducerBucket.sealed_at.is_(None),
                _is_among_customers(identities),
                ReducerBucket.bucket_start >= start if start is not None else true(),
                ReducerBucket.bucket_start < end if end is not None else true(),
            )
            if is_unique:
                statement = select(
                    literal(index).label("group_index"),
                    ReducerBucket.reducer_id,
                    ReducerBucket.customer_id,
                    ReducerBucket.external_customer_id,
                    func.coalesce(func.sum(ReducerBucket.count), 0).label("count"),
                    literal(0).cast(Numeric).label("sum"),
                    null().cast(Numeric).label("min"),
                    null().cast(Numeric).label("max"),
                    func.array_agg(ReducerBucket.id).label("bucket_ids"),
                )
            else:
                statement = select(
                    literal(index).label("group_index"),
                    ReducerBucket.reducer_id,
                    ReducerBucket.customer_id,
                    ReducerBucket.external_customer_id,
                    func.coalesce(func.sum(ReducerBucket.count), 0).label("count"),
                    func.coalesce(func.sum(ReducerBucket.sum), 0).label("sum"),
                    func.min(ReducerBucket.min).label("min"),
                    func.max(ReducerBucket.max).label("max"),
                    null().cast(ARRAY(Uuid)).label("hashes"),
                )
            statement = statement.where(*clauses).group_by(
                ReducerBucket.reducer_id,
                ReducerBucket.customer_id,
                ReducerBucket.external_customer_id,
            )
            statements.append(
                _with_distinct_hashes(statement, ordered=True)
                if is_unique
                else statement
            )
        result = await self.session.execute(
            statements[0] if len(statements) == 1 else union_all(*statements)
        )
        totals: dict[ReducerIdentity, UnsealedTotals] = {
            key: (
                count,
                total,
                minimum,
                maximum,
                list(hashes) if hashes is not None else None,
            )
            for (
                index,
                reducer_id,
                customer_id,
                external_customer_id,
                count,
                total,
                minimum,
                maximum,
                hashes,
            ) in result
            for key in ((reducer_id, (customer_id, external_customer_id)),)
            if group_of.get(key) == index
        }
        return {
            identity: totals.get(
                identity,
                (0, 0, None, None, [] if identity[0] in unique_ids else None),
            )
            for identity in before
        }

    async def get_customer_meter_totals(
        self,
        customer_meters: Sequence[tuple[Customer, UUID]],
        *,
        usage_closed_before: datetime,
    ) -> list[list[tuple[Any, ...]]]:
        """For each customer and meter id: the id, kind and aggregation of each of
        the meter's reducers, the customer's latest meter reset, the identity of the
        buckets, whether one of them starts at the reset, and their count, sum, min
        and max of every generation starting from it: one row per identity of the
        customer's usage buckets before `usage_closed_before`, and one of its credit
        buckets."""
        latest_resets = await EventRepository.from_session(
            self.session
        ).get_latest_meter_reset_timestamps_by_customer_meter(customer_meters)
        customer_meter = (
            func.unnest(
                bindparam(
                    "customer_ids",
                    [customer.id for customer, _ in customer_meters],
                    type_=ARRAY(Uuid),
                ),
                bindparam(
                    "external_customer_ids",
                    [customer.external_id for customer, _ in customer_meters],
                    type_=ARRAY(String),
                ),
                bindparam(
                    "meter_ids",
                    [meter_id for _, meter_id in customer_meters],
                    type_=ARRAY(Uuid),
                ),
                bindparam(
                    "since",
                    [
                        latest_resets.get((customer.id, str(meter_id)))
                        for customer, meter_id in customer_meters
                    ],
                    type_=ARRAY(TIMESTAMP(timezone=True)),
                ),
            )
            .table_valued(
                column("customer_id", Uuid),
                column("external_customer_id", String),
                column("meter_id", Uuid),
                column("since", TIMESTAMP(timezone=True)),
                with_ordinality="ordinality",
            )
            .render_derived("customer_meter")
        )
        targets = (
            select(
                (customer_meter.c.ordinality - 1).label("index"),
                customer_meter.c.customer_id,
                customer_meter.c.external_customer_id,
                customer_meter.c.since,
                Reducer.id.label("reducer_id"),
                Reducer.organization_id.label("reducer_organization_id"),
                Reducer.kind,
                Reducer.aggregation,
            )
            .select_from(customer_meter)
            .join(MeterReducer, MeterReducer.meter_id == customer_meter.c.meter_id)
            .join(Reducer, Reducer.id == MeterReducer.reducer_id)
            .cte("targets")
        )
        # One statement per kind and identity shape: Postgres won't serve an OR of
        # identities from the identity index here.
        statement = union_all(
            *(
                self._get_meter_reducer_totals_statement(
                    targets,
                    ReducerKind.usage,
                    by_customer_id,
                    by_external_id,
                    ReducerBucket.bucket_start < usage_closed_before,
                    unique=unique,
                )
                for unique in (False, True)
                for by_customer_id, by_external_id in (
                    (True, False),
                    (False, True),
                    (True, True),
                )
            ),
            self._get_meter_reducer_totals_statement(
                targets, ReducerKind.credit, True, False
            ),
        )
        rows: list[list[tuple[Any, ...]]] = [[] for _ in customer_meters]
        for index, *row in await self.session.execute(statement):
            rows[index].append(tuple(row))
        return rows

    def _get_meter_reducer_totals_statement(
        self,
        targets: CTE,
        kind: ReducerKind,
        by_customer_id: bool,
        by_external_id: bool,
        *clauses: ColumnElement[bool],
        unique: bool = False,
    ) -> Select[*tuple[Any, ...]]:
        bucket_clauses = (
            ReducerBucket.organization_id == targets.c.reducer_organization_id,
            ReducerBucket.reducer_id == targets.c.reducer_id,
            ReducerBucket.bucket_start
            >= func.coalesce(
                targets.c.since, literal_column("'-infinity'::timestamptz")
            ),
            ReducerBucket.customer_id == targets.c.customer_id
            if by_customer_id
            else ReducerBucket.customer_id.is_(None),
            ReducerBucket.external_customer_id == targets.c.external_customer_id
            if by_external_id
            else ReducerBucket.external_customer_id.is_(None),
            *clauses,
        )
        # Lateral, the target's values bound the bucket index scan, `since` included.
        if unique:
            totals = (
                select(
                    func.coalesce(
                        func.bool_or(ReducerBucket.bucket_start == targets.c.since),
                        False,
                    ).label("split_at_reset"),
                    func.coalesce(func.sum(ReducerBucket.count), 0).label("count"),
                    literal(0).cast(Numeric).label("sum"),
                    null().cast(Numeric).label("min"),
                    null().cast(Numeric).label("max"),
                    _distinct_hashes(*bucket_clauses).label("hashes"),
                )
                .where(*bucket_clauses)
                .lateral()
            )
        else:
            totals = (
                select(
                    func.coalesce(
                        func.bool_or(ReducerBucket.bucket_start == targets.c.since),
                        False,
                    ).label("split_at_reset"),
                    func.coalesce(func.sum(ReducerBucket.count), 0).label("count"),
                    func.coalesce(func.sum(ReducerBucket.sum), 0).label("sum"),
                    func.min(ReducerBucket.min).label("min"),
                    func.max(ReducerBucket.max).label("max"),
                )
                .where(*bucket_clauses)
                .lateral()
            )
        return (
            select(
                targets.c.index,
                targets.c.reducer_id,
                targets.c.kind,
                targets.c.aggregation,
                targets.c.since,
                targets.c.customer_id if by_customer_id else null().cast(Uuid),
                targets.c.external_customer_id
                if by_external_id
                else null().cast(String),
                totals.c.split_at_reset,
                totals.c.count,
                totals.c.sum,
                totals.c.min,
                totals.c.max,
                totals.c.hashes if unique else null().cast(ARRAY(Uuid)).label("hashes"),
            )
            .select_from(targets.join(totals, true()))
            .where(
                targets.c.kind == kind,
                true()
                if kind == ReducerKind.credit
                else (
                    targets.c.aggregation["func"].astext
                    == AggregationFunction.unique.value
                    if unique
                    else targets.c.aggregation["func"].astext
                    != AggregationFunction.unique.value
                ),
                targets.c.external_customer_id.is_not(None)
                if by_external_id
                else true(),
            )
        )

    async def get_last_synced_ends(
        self,
        organization_id: UUID,
        identities: Sequence[ReducerIdentity],
        *,
        since: datetime,
    ) -> dict[ReducerIdentity, datetime]:
        """End of each customer identity's latest bucket recomputed by sync on its
        reducer, among those starting from `since`. Identities without one are left
        out."""
        if not identities:
            return {}
        statement = (
            select(
                ReducerBucket.reducer_id,
                ReducerBucket.customer_id,
                ReducerBucket.external_customer_id,
                func.max(ReducerBucket.bucket_end),
            )
            .where(
                ReducerBucket.organization_id == organization_id,
                ReducerBucket.reducer_id.in_(
                    {reducer_id for reducer_id, _ in identities}
                ),
                _is_among_customers({identity for _, identity in identities}),
                ReducerBucket.bucket_start >= since,
                ReducerBucket.synced_at.is_not(None),
            )
            .group_by(
                ReducerBucket.reducer_id,
                ReducerBucket.customer_id,
                ReducerBucket.external_customer_id,
            )
        )
        result = await self.session.execute(statement)
        requested = set(identities)
        return {
            key: synced_end
            for reducer_id, customer_id, external_customer_id, synced_end in result
            for key in ((reducer_id, (customer_id, external_customer_id)),)
            if key in requested
        }

    async def get_synced_end_within(
        self,
        organization_id: UUID,
        reducer_id: UUID,
        customer_id: UUID | None,
        external_customer_id: str | None,
        bucket_start: datetime,
        bucket_end: datetime,
    ) -> datetime | None:
        """End of the customer identity's latest bucket recomputed by sync, among
        those starting within the slot."""
        statement = select(func.max(ReducerBucket.bucket_end)).where(
            ReducerBucket.organization_id == organization_id,
            ReducerBucket.reducer_id == reducer_id,
            _is_customer(ReducerBucket, customer_id, external_customer_id),
            ReducerBucket.bucket_start >= bucket_start,
            ReducerBucket.bucket_start < bucket_end,
            ReducerBucket.synced_at.is_not(None),
        )
        result = await self.session.execute(statement)
        return result.scalar_one()

    async def get_database_now(self) -> datetime:
        """The start of the current transaction, on the database clock."""
        result = await self.session.execute(select(func.now()))
        return result.scalar_one()

    async def add_contributions(
        self,
        contributions: Sequence[
            tuple[UUID, int, Decimal, Decimal | None, Decimal | None]
        ],
    ) -> None:
        """Adds each (bucket id, count, total, minimum, maximum) to its bucket, in
        one statement."""
        if not contributions:
            return
        added = values(
            column("id", Uuid),
            column("count", BigInteger),
            column("sum", Numeric),
            column("min", Numeric),
            column("max", Numeric),
            name="added",
        ).data(list(contributions))
        await self.session.execute(
            update(ReducerBucket)
            .where(ReducerBucket.id == added.c.id)
            .values(
                count=ReducerBucket.count + added.c.count,
                sum=ReducerBucket.sum + added.c.sum,
                # A column of NULLs only (count reducers) would be typed as text.
                min=func.least(ReducerBucket.min, cast(added.c.min, Numeric)),
                max=func.greatest(ReducerBucket.max, cast(added.c.max, Numeric)),
                modified_at=utc_now(),
            )
            .execution_options(synchronize_session=False)
        )

    async def add_unique_contributions(
        self,
        contributions: Sequence[tuple[UUID, int, list[UUID]]],
    ) -> None:
        """Adds each `(bucket id, count, hashes)` to its unique bucket, in one
        statement, preserving the existing TOAST value when no new hashes arrive."""
        if not contributions:
            return
        added = values(
            column("id", Uuid),
            column("count", BigInteger),
            column("hashes", ARRAY(Uuid)),
            name="added",
        ).data(list(contributions))
        unnested = (
            func.unnest(
                func.coalesce(ReducerBucket.hashes, literal_column("'{}'::uuid[]")).op(
                    "||"
                )(added.c.hashes)
            )
            .table_valued(column("hash", Uuid))
            .render_derived("h")
        )
        merged_hashes = case(
            (
                and_(
                    ReducerBucket.hashes.is_not(None),
                    ReducerBucket.hashes.op("@>")(added.c.hashes),
                ),
                ReducerBucket.hashes,
            ),
            else_=select(
                func.coalesce(
                    func.array_agg(
                        aggregate_order_by(distinct(unnested.c.hash), unnested.c.hash)
                    ),
                    literal_column("'{}'::uuid[]"),
                )
            )
            .select_from(unnested)
            .scalar_subquery(),
        )
        await self.session.execute(
            update(ReducerBucket)
            .where(ReducerBucket.id == added.c.id)
            .values(
                count=ReducerBucket.count + added.c.count,
                hashes=merged_hashes,
                modified_at=utc_now(),
            )
            .execution_options(synchronize_session=False)
        )

    async def insert_all(self, buckets: Sequence[dict[str, Any]]) -> None:
        if not buckets:
            return
        await self.session.execute(insert(ReducerBucket), buckets)

    def _get_open_ids_for_update_statement(
        self,
        reducer: Reducer,
        identities: Sequence[tuple[UUID | None, str | None]],
        *,
        until: datetime,
        since: datetime | None,
    ) -> Select[UUID]:
        clauses = [ReducerBucket.bucket_end <= until]
        if since is not None:
            clauses.append(ReducerBucket.bucket_end > since)
        return (
            select(ReducerBucket.id)
            .where(
                ReducerBucket.organization_id == reducer.organization_id,
                ReducerBucket.reducer_id == reducer.id,
                _is_any_customer(identities),
                ReducerBucket.sealed_at.is_(None),
                *clauses,
            )
            .order_by(ReducerBucket.bucket_start)
            .with_for_update()
        )

    async def mark_as_sealed(
        self,
        reducer: Reducer,
        identities: Sequence[tuple[UUID | None, str | None]],
        *,
        until: datetime,
        since: datetime | None = None,
        sealed_at: datetime,
    ) -> int:
        """Seals the identities' unsealed buckets ending by `until`, after `since`
        if given, and returns how many."""
        open_ids = self._get_open_ids_for_update_statement(
            reducer, identities, until=until, since=since
        )
        result = await self.session.execute(
            update(ReducerBucket)
            .where(ReducerBucket.id.in_(open_ids))
            .values(sealed_at=sealed_at, modified_at=sealed_at)
            .returning(ReducerBucket.id)
        )
        return len(result.all())

    async def get_unsynced_for_seal(
        self,
        reducer: Reducer,
        identities: Sequence[tuple[UUID | None, str | None]],
        *,
        until: datetime,
        since: datetime | None = None,
    ) -> Sequence[ReducerBucket]:
        """Locks the buckets `mark_as_sealed` would seal, in the same order, and
        returns those sync never recomputed, of the first generation: no earlier
        seal bounds their events."""
        open_ids = self._get_open_ids_for_update_statement(
            reducer, identities, until=until, since=since
        )
        return await self.get_all(
            self.get_base_statement()
            .where(
                ReducerBucket.id.in_(open_ids),
                ReducerBucket.synced_at.is_(None),
                ReducerBucket.generation == 1,
            )
            .order_by(ReducerBucket.bucket_start)
        )

    async def aggregate_unsynced_for_seal(
        self,
        reducer: Reducer,
        identities: Sequence[tuple[UUID | None, str | None]],
        *,
        until: datetime,
        since: datetime | None = None,
    ) -> list[tuple[UUID, UsageSummary]]:
        """count, sum, min and max of the stored and staged events of the buckets
        `get_unsynced_for_seal` returns, by bucket id. A bucket without events has
        no row; one with both stored and staged events has two."""
        open_ids = self._get_open_ids_for_update_statement(
            reducer, identities, until=until, since=since
        )
        if isinstance(reducer.aggregation, UniqueAggregation):
            unique_statement = union_all(
                *(
                    select(
                        ReducerBucket.id,
                        func.count().label("count"),
                        func.coalesce(
                            func.array_agg(
                                distinct(reducer.aggregation.get_sql_hash(model))
                            ),
                            literal_column("'{}'::uuid[]"),
                        ).label("hashes"),
                    )
                    .join(
                        model,
                        and_(
                            *_event_clauses(
                                model,
                                reducer,
                                ReducerBucket.bucket_start,
                                ReducerBucket.bucket_end,
                            ),
                            _is_customer(model, customer_id, external_customer_id),
                        ),
                    )
                    .where(
                        ReducerBucket.id.in_(open_ids),
                        ReducerBucket.synced_at.is_(None),
                        ReducerBucket.generation == 1,
                        _is_customer(ReducerBucket, customer_id, external_customer_id),
                    )
                    .group_by(ReducerBucket.id)
                    for customer_id, external_customer_id in identities
                    for model in (Event, StagedEvent)
                )
            )
            return [
                (
                    bucket_id,
                    UsageSummary(
                        count=count,
                        total=Decimal(0),
                        minimum=None,
                        maximum=None,
                        unique_hashes=frozenset(hashes),
                    ),
                )
                for bucket_id, count, hashes in await self.session.execute(
                    unique_statement
                )
            ]

        statement = union_all(
            *(
                select(ReducerBucket.id, *_statistics(model, reducer))
                .join(
                    model,
                    and_(
                        *_event_clauses(
                            model,
                            reducer,
                            ReducerBucket.bucket_start,
                            ReducerBucket.bucket_end,
                        ),
                        _is_customer(model, customer_id, external_customer_id),
                    ),
                )
                .where(
                    ReducerBucket.id.in_(open_ids),
                    ReducerBucket.synced_at.is_(None),
                    ReducerBucket.generation == 1,
                    _is_customer(ReducerBucket, customer_id, external_customer_id),
                )
                .group_by(ReducerBucket.id)
                for customer_id, external_customer_id in identities
                for model in (Event, StagedEvent)
            )
        )
        return [
            (
                bucket_id,
                UsageSummary(
                    count=count,
                    total=Decimal(total),
                    minimum=None if minimum is None else Decimal(minimum),
                    maximum=None if maximum is None else Decimal(maximum),
                ),
            )
            for bucket_id, count, total, minimum, maximum in await self.session.execute(
                statement
            )
        ]

    async def get_unbilled_totals(
        self,
        reducer: Reducer,
        identities: Sequence[tuple[UUID | None, str | None]],
        *,
        since: datetime | None,
        until: datetime,
        for_update: bool = False,
    ) -> BilledTotals:
        """ids, count, sum, min, max and (for a unique reducer) distinct hashes of
        the identities' sealed, unbilled buckets within [since, until), locked
        until the transaction ends if `for_update`."""
        clauses = self._get_unbilled_clauses(reducer, identities, since, until)
        if for_update:
            clauses.append(
                ReducerBucket.id.in_(
                    select(ReducerBucket.id)
                    .where(*clauses)
                    .order_by(ReducerBucket.bucket_start)
                    .with_for_update()
                    .correlate(None)
                )
            )
        hashes = (
            _distinct_hashes(*clauses)
            if isinstance(reducer.aggregation, UniqueAggregation)
            else null().cast(ARRAY(Uuid))
        )
        result = await self.session.execute(
            select(
                func.coalesce(
                    func.array_agg(ReducerBucket.id), literal_column("'{}'::uuid[]")
                ),
                func.coalesce(func.sum(ReducerBucket.count), 0),
                func.coalesce(func.sum(ReducerBucket.sum), 0),
                func.min(ReducerBucket.min),
                func.max(ReducerBucket.max),
                hashes,
            ).where(*clauses)
        )
        return result.tuples().one()

    async def get_pending_totals(
        self,
        reducer: Reducer,
        identities: Sequence[tuple[UUID | None, str | None]],
        *,
        start: datetime,
        end: datetime,
    ) -> tuple[Any, Any, Any, Any, list[UUID] | None]:
        """count, sum, min, max and unique hashes of the identities' buckets not
        billed yet, sealed or not, starting within [start, end)."""
        clauses = (
            ReducerBucket.organization_id == reducer.organization_id,
            ReducerBucket.reducer_id == reducer.id,
            _is_any_customer(identities),
            ReducerBucket.billed_at.is_(None),
            ReducerBucket.bucket_start >= start,
            ReducerBucket.bucket_start < end,
        )
        if isinstance(reducer.aggregation, UniqueAggregation):
            sum_col: Any = literal(0).cast(Numeric).label("sum")
            min_col: Any = null().cast(Numeric).label("min")
            max_col: Any = null().cast(Numeric).label("max")
            hashes_col: Any = _distinct_hashes(*clauses)
        else:
            sum_col = func.coalesce(func.sum(ReducerBucket.sum), 0)
            min_col = func.min(ReducerBucket.min)
            max_col = func.max(ReducerBucket.max)
            hashes_col = null().cast(ARRAY(Uuid))

        statement = select(
            func.coalesce(func.sum(ReducerBucket.count), 0),
            sum_col,
            min_col,
            max_col,
            hashes_col,
        ).where(*clauses)
        result = await self.session.execute(statement)
        return result.tuples().one()

    async def mark_ids_as_billed(
        self, bucket_ids: Sequence[UUID], order_id: UUID, *, billed_at: datetime
    ) -> int:
        """Marks the buckets not billed yet as billed by the order, and returns
        how many it marked."""
        bucket_ids_parameter = bindparam("bucket_ids", bucket_ids, type_=ARRAY(Uuid()))
        result = await self.session.execute(
            update(ReducerBucket)
            .where(
                ReducerBucket.id == any_(bucket_ids_parameter),
                ReducerBucket.billed_at.is_(None),
            )
            .values(billed_at=billed_at, order_id=order_id, modified_at=billed_at)
            .returning(ReducerBucket.id)
        )
        return len(result.all())

    def _get_unbilled_clauses(
        self,
        reducer: Reducer,
        identities: Sequence[tuple[UUID | None, str | None]],
        since: datetime | None,
        until: datetime,
    ) -> list[ColumnElement[bool]]:
        clauses = [
            ReducerBucket.organization_id == reducer.organization_id,
            ReducerBucket.reducer_id == reducer.id,
            _is_any_customer(identities),
            ReducerBucket.sealed_at.is_not(None),
            ReducerBucket.billed_at.is_(None),
            ReducerBucket.bucket_end <= until,
        ]
        if since is not None:
            clauses.append(ReducerBucket.bucket_start >= since)
        return clauses

    def get_event_billed_by_other_order_clause(
        self,
        reducer: Reducer,
        order_id: UUID | None,
        identities: Sequence[tuple[UUID | None, str | None]],
        *,
        bucket_size: timedelta,
    ) -> ColumnElement[bool]:
        """Whether the reducer billed the event, of one of `identities`, in an order
        other than `order_id`: the first generation still open at its ingestion
        holds it. `order_id` is None for an order that doesn't exist yet."""
        billed_by_other_order: ColumnElement[bool] = ReducerBucket.billed_at.is_not(
            None
        )
        if order_id is not None:
            billed_by_other_order = and_(
                billed_by_other_order,
                ReducerBucket.order_id.is_distinct_from(order_id),
            )
        # One subquery per identity, bounded by the bucket size: Postgres won't
        # serve a correlated identity or an open-ended start from the identity index.
        return or_(
            false(),
            *(
                and_(
                    _is_customer(Event, customer_id, external_customer_id),
                    select(billed_by_other_order)
                    .where(
                        ReducerBucket.organization_id == reducer.organization_id,
                        ReducerBucket.reducer_id == reducer.id,
                        _is_customer(ReducerBucket, customer_id, external_customer_id),
                        ReducerBucket.bucket_start <= Event.timestamp,
                        ReducerBucket.bucket_start > Event.timestamp - bucket_size,
                        ReducerBucket.bucket_end > Event.timestamp,
                        or_(
                            ReducerBucket.sealed_at.is_(None),
                            ReducerBucket.sealed_at >= Event.ingested_at,
                        ),
                    )
                    .order_by(ReducerBucket.generation)
                    .limit(1)
                    .scalar_subquery()
                    .is_(True),
                )
                for customer_id, external_customer_id in identities
            ),
        )

    async def is_credit_billed(
        self,
        reducer: Reducer,
        customer: Customer,
        credit: Event,
        *,
        bucket_size: timedelta,
    ) -> bool:
        """Whether the credit reducer billed the credit event: the first
        generation still open at its ingestion holds it."""
        statement = (
            select(ReducerBucket.billed_at.is_not(None))
            .where(
                ReducerBucket.organization_id == reducer.organization_id,
                ReducerBucket.reducer_id == reducer.id,
                _is_customer(ReducerBucket, customer.id, None),
                ReducerBucket.bucket_start <= credit.timestamp,
                ReducerBucket.bucket_start > credit.timestamp - bucket_size,
                ReducerBucket.bucket_end > credit.timestamp,
                or_(
                    ReducerBucket.sealed_at.is_(None),
                    ReducerBucket.sealed_at >= credit.ingested_at,
                ),
            )
            .order_by(ReducerBucket.generation)
            .limit(1)
        )
        return bool((await self.session.execute(statement)).scalar_one_or_none())

    async def has_usage(self, reducer: Reducer) -> bool:
        statement = select(
            select(ReducerBucket.id)
            .where(
                ReducerBucket.organization_id == reducer.organization_id,
                ReducerBucket.reducer_id == reducer.id,
                ReducerBucket.count > 0,
            )
            .exists()
        )
        return bool(await self.session.scalar(statement))

    async def get_meter_quantities(
        self,
        reducer: Reducer | None,
        *,
        start_timestamp: datetime,
        end_timestamp: datetime,
        interval: TimeInterval,
        timezone: ZoneInfo,
        identities: Sequence[CustomerIdentity] | None = None,
        hot_buckets: Sequence[
            tuple[datetime, UUID | None, str | None, UsageSummary]
        ] = (),
        cold_before: datetime | None = None,
        customer_aggregation_function: AggregationFunction | None = None,
    ) -> tuple[list[tuple[datetime, Decimal]], Decimal]:
        await self.session.execute(text(f"SET LOCAL TIME ZONE '{timezone.key}'"))
        timestamp_series = get_timestamp_series_cte(
            start_timestamp, end_timestamp, interval
        )
        ts = timestamp_series.c.timestamp

        if reducer is None or (identities is not None and not identities):
            rows = (await self.session.execute(select(ts).order_by(ts.asc()))).all()
            return [(row[0], Decimal(0)) for row in rows], Decimal(0)

        next_ts = (
            ts + interval.sql_interval()
            if interval == TimeInterval.hour
            else interval.sql_date_trunc(ts + interval.sql_interval())
        )
        range_start = select(func.min(ts)).scalar_subquery()
        range_end = select(func.max(next_ts)).scalar_subquery()

        buckets = self._build_quantities_buckets_cte(
            reducer,
            range_start=range_start,
            range_end=range_end,
            identities=identities,
            hot_buckets=hot_buckets,
            cold_before=cold_before,
        )
        period_metrics, total_subquery = self._build_period_and_total_metrics(
            reducer,
            buckets,
            interval=interval,
            customer_aggregation_function=customer_aggregation_function,
        )

        statement = (
            select(
                ts.label("timestamp"),
                func.coalesce(period_metrics.c.quantity, 0).label("quantity"),
                total_subquery.label("total"),
            )
            .select_from(
                timestamp_series.outerjoin(
                    period_metrics, period_metrics.c.period == ts
                )
            )
            .order_by(ts.asc())
        )
        rows = (await self.session.execute(statement)).all()
        if not rows:
            return [], Decimal(0)
        return [(row[0], Decimal(row[1])) for row in rows], Decimal(rows[0][2])

    def _build_quantities_buckets_cte(
        self,
        reducer: Reducer,
        *,
        range_start: Any,
        range_end: Any,
        identities: Sequence[CustomerIdentity] | None,
        hot_buckets: Sequence[tuple[datetime, UUID | None, str | None, UsageSummary]],
        cold_before: datetime | None,
    ) -> CTE:
        is_unique = isinstance(reducer.aggregation, UniqueAggregation)
        cold_end = (
            func.least(range_end, cold_before) if cold_before is not None else range_end
        )
        cold_clauses: list[ColumnElement[bool]] = [
            ReducerBucket.organization_id == reducer.organization_id,
            ReducerBucket.reducer_id == reducer.id,
            ReducerBucket.bucket_start >= range_start,
            ReducerBucket.bucket_start < cold_end,
            ReducerBucket.count > 0,
        ]
        if identities is not None:
            cold_clauses.append(_is_any_customer(identities))

        cold_select = select(
            ReducerBucket.bucket_start.label("bucket_start"),
            ReducerBucket.customer_id.label("customer_id"),
            ReducerBucket.external_customer_id.label("external_customer_id"),
            ReducerBucket.count.label("count"),
            ReducerBucket.sum.label("sum"),
            ReducerBucket.min.label("min"),
            ReducerBucket.max.label("max"),
            (ReducerBucket.hashes if is_unique else null().cast(ARRAY(Uuid))).label(
                "hashes"
            ),
        ).where(*cold_clauses)

        if not hot_buckets:
            return cold_select.cte("buckets")

        hot_values = values(
            column("bucket_start", TIMESTAMP(timezone=True)),
            column("customer_id", Uuid),
            column("external_customer_id", String),
            column("count", BigInteger),
            column("sum", Numeric),
            column("min", Numeric),
            column("max", Numeric),
            column("hashes", ARRAY(Uuid)),
            name="hot_buckets",
        ).data(
            [
                (
                    bucket_start,
                    cid,
                    ext_id,
                    summary.count,
                    summary.total,
                    summary.minimum,
                    summary.maximum,
                    list(summary.unique_hashes) if is_unique else None,
                )
                for bucket_start, cid, ext_id, summary in hot_buckets
            ]
        )
        hot_select = select(
            cast(hot_values.c.bucket_start, TIMESTAMP(timezone=True)).label(
                "bucket_start"
            ),
            cast(hot_values.c.customer_id, Uuid).label("customer_id"),
            cast(hot_values.c.external_customer_id, String).label(
                "external_customer_id"
            ),
            cast(hot_values.c.count, BigInteger).label("count"),
            cast(hot_values.c.sum, Numeric).label("sum"),
            cast(hot_values.c.min, Numeric).label("min"),
            cast(hot_values.c.max, Numeric).label("max"),
            cast(hot_values.c.hashes, ARRAY(Uuid)).label("hashes"),
        ).where(
            hot_values.c.bucket_start >= range_start,
            hot_values.c.bucket_start < range_end,
        )
        return union_all(cold_select, hot_select).cte("buckets")

    def _build_period_and_total_metrics(
        self,
        reducer: Reducer,
        buckets: CTE,
        *,
        interval: TimeInterval,
        customer_aggregation_function: AggregationFunction | None,
    ) -> tuple[CTE, Any]:
        is_unique = isinstance(reducer.aggregation, UniqueAggregation)
        unnested = (
            func.unnest(buckets.c.hashes)
            .table_valued(column("hash", Uuid))
            .render_derived("u")
            .lateral()
            if is_unique
            else None
        )
        quantity_expr = _bucket_quantity_column(
            reducer.aggregation.func, buckets, unnested
        )
        period_col = interval.sql_date_trunc(buckets.c.bucket_start).label("period")

        if customer_aggregation_function is None:
            period_stmt = select(
                period_col, quantity_expr.label("quantity")
            ).select_from(buckets)
            total_stmt = select(func.coalesce(quantity_expr, 0)).select_from(buckets)
            if unnested is not None:
                period_stmt = period_stmt.join(unnested, true()).where(
                    unnested.c.hash.is_not(None)
                )
                total_stmt = total_stmt.join(unnested, true()).where(
                    unnested.c.hash.is_not(None)
                )
            return period_stmt.group_by(period_col).cte("period_metrics"), (
                total_stmt.scalar_subquery()
            )

        customer_join = and_(
            buckets.c.customer_id.is_(None),
            Customer.organization_id == reducer.organization_id,
            Customer.external_id == buckets.c.external_customer_id,
        )
        resolved_customer = func.coalesce(
            cast(func.coalesce(buckets.c.customer_id, Customer.id), String),
            buckets.c.external_customer_id,
        ).label("customer")

        def _per_customer_cte(*group_cols: Any, name: str) -> CTE:
            stmt = (
                select(*group_cols, resolved_customer, quantity_expr.label("quantity"))
                .select_from(buckets)
                .outerjoin(Customer, customer_join)
            )
            if unnested is not None:
                stmt = stmt.join(unnested, true()).where(unnested.c.hash.is_not(None))
            return stmt.group_by(*group_cols, resolved_customer).cte(name)

        per_period = _per_customer_cte(period_col, name="per_period_customer")
        period_metrics = (
            select(
                per_period.c.period,
                customer_aggregation_function.get_sql_function(
                    per_period.c.quantity
                ).label("quantity"),
            )
            .group_by(per_period.c.period)
            .cte("period_metrics")
        )
        per_customer = _per_customer_cte(name="per_customer")
        total_subquery = select(
            func.coalesce(
                customer_aggregation_function.get_sql_function(per_customer.c.quantity),
                0,
            )
        ).scalar_subquery()
        return period_metrics, total_subquery


def _bucket_quantity_column(
    function: AggregationFunction, buckets: CTE, unnested: Any
) -> Any:
    match function:
        case AggregationFunction.cnt:
            return func.sum(buckets.c.count)
        case AggregationFunction.sum:
            return func.sum(buckets.c.sum)
        case AggregationFunction.min:
            return func.min(buckets.c.min)
        case AggregationFunction.max:
            return func.max(buckets.c.max)
        case AggregationFunction.avg:
            return func.sum(buckets.c.sum) / func.nullif(func.sum(buckets.c.count), 0)
        case AggregationFunction.unique:
            assert unnested is not None
            return func.count(distinct(unnested.c.hash))
