from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any, assert_never
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    CTE,
    TIMESTAMP,
    BigInteger,
    ColumnElement,
    ColumnExpressionArgument,
    Numeric,
    RowMapping,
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
    true,
    union,
    union_all,
    update,
    values,
)
from sqlalchemy.dialects.postgresql import (
    JSONB,
    aggregate_order_by,
    distinct_on,
    insert,
)
from sqlalchemy.orm import InstrumentedAttribute, aliased

from polar.event.repository import EventRepository
from polar.event.schemas import TIMESTAMP_AHEAD_TOLERANCE
from polar.kit.db.locking import pg_advisory_xact_locks
from polar.kit.repository import RepositoryBase
from polar.kit.utils import utc_now
from polar.meter.aggregation import (
    Aggregation,
    AggregationFunction,
    CountAggregation,
    LastAggregation,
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

from .redis_store import get_reducer_bucket_key
from .types import (
    BucketId,
    BucketTotals,
    CustomerIdentity,
    CustomerMeterTotal,
    UsageSummary,
)

INGESTED_BEFORE_TIMESTAMP_MARGIN = TIMESTAMP_AHEAD_TOLERANCE

# A customer identity's buckets on one reducer.
type ReducerIdentity = tuple[UUID, CustomerIdentity]


class _AggregationMode(StrEnum):
    numeric = "numeric"
    unique = "unique"
    last = "last"


_NUMERIC_AGGREGATION_FUNCS = (
    AggregationFunction.cnt.value,
    AggregationFunction.sum.value,
    AggregationFunction.min.value,
    AggregationFunction.max.value,
    AggregationFunction.avg.value,
)


def _aggregation_mode(aggregation: Aggregation) -> _AggregationMode:
    match aggregation:
        case CountAggregation() | PropertyAggregation():
            return _AggregationMode.numeric
        case UniqueAggregation():
            return _AggregationMode.unique
        case LastAggregation():
            return _AggregationMode.last
        case _:
            assert_never(aggregation)


def _mode_func_filter(targets: CTE, mode: _AggregationMode) -> ColumnElement[bool]:
    match mode:
        case _AggregationMode.numeric:
            return targets.c.aggregation["func"].astext.in_(_NUMERIC_AGGREGATION_FUNCS)
        case _AggregationMode.unique:
            return (
                targets.c.aggregation["func"].astext == AggregationFunction.unique.value
            )
        case _AggregationMode.last:
            return (
                targets.c.aggregation["func"].astext == AggregationFunction.last.value
            )
        case _:
            assert_never(mode)


def _summary_from_mapping(row: RowMapping) -> UsageSummary:
    last_ingested_at = row.get("last_ingested_at")
    last_event_id = row.get("last_event_id")
    return UsageSummary(
        count=int(row["count"]),
        total=Decimal(row["sum"]),
        minimum=row["min"],
        maximum=row["max"],
        unique_hashes=frozenset(row["hashes"] or ()),
        last=row["last"],
        last_at=row["last_at"],
        last_tiebreaker=(
            (last_ingested_at, last_event_id)
            if last_ingested_at is not None and last_event_id is not None
            else None
        ),
    )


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


def _event_summary_columns(
    model: type[Event | StagedEvent], reducer: Reducer
) -> tuple[ColumnElement[Any], ...]:
    aggregation = reducer.aggregation
    if isinstance(aggregation, PropertyAggregation):
        value = aggregation.get_sql_value(model)
        sum_col: Any = func.coalesce(func.sum(value), 0)
        min_col: Any = func.min(value)
        max_col: Any = func.max(value)
    else:
        sum_col = literal(0).cast(Numeric)
        min_col = null().cast(Numeric)
        max_col = null().cast(Numeric)
    hashes_col = (
        func.coalesce(
            func.array_agg(distinct(aggregation.get_sql_hash(model))),
            literal_column("'{}'::uuid[]"),
        )
        if isinstance(aggregation, UniqueAggregation)
        else null().cast(ARRAY(Uuid))
    )
    return (
        func.count().label("count"),
        sum_col.label("sum"),
        min_col.label("min"),
        max_col.label("max"),
        hashes_col.label("hashes"),
        null().cast(JSONB(none_as_null=True)).label("last"),
        null().cast(TIMESTAMP(timezone=True)).label("last_at"),
        null().cast(TIMESTAMP(timezone=True)).label("last_ingested_at"),
        null().cast(Uuid).label("last_event_id"),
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


def _distinct_hashes(*clauses: ColumnElement[bool]) -> ColumnElement[Any]:
    """The distinct hashes of the buckets matching the clauses. `SELECT DISTINCT`
    can hash them, where `array_agg(DISTINCT ...)` sorts every stored copy."""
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
    return func.array(distinct_hashes.scalar_subquery(), type_=ARRAY(Uuid))


def _with_distinct_hashes(statement: Select[Any]) -> Select[Any]:
    """The grouped statement with its `bucket_ids` column replaced in-place by
    the distinct hashes of those buckets."""
    grouped = statement.subquery()
    return select(
        *(
            _distinct_hashes(ReducerBucket.id == any_(grouped.c.bucket_ids)).label(
                "hashes"
            )
            if col.name == "bucket_ids"
            else col
            for col in grouped.c
        )
    )


def _latest_last_lateral(*clauses: ColumnElement[bool]) -> Any:
    return (
        select(
            ReducerBucket.last.label("last"),
            ReducerBucket.last_at.label("last_at"),
        )
        .where(*clauses, ReducerBucket.last_at.is_not(None))
        .order_by(
            ReducerBucket.last_at.desc(),
            ReducerBucket.generation.desc(),
            ReducerBucket.id.desc(),
        )
        .limit(1)
        .correlate_except(ReducerBucket)
        .lateral("latest_last")
    )


def _with_latest_last(statement: Select[Any]) -> Select[Any]:
    """The grouped statement with its `bucket_ids` column replaced in-place by
    the latest `(last, last_at)` among those buckets."""
    grouped = statement.subquery()
    latest = _latest_last_lateral(ReducerBucket.id == any_(grouped.c.bucket_ids))
    columns: list[Any] = []
    for col in grouped.c:
        if col.name == "bucket_ids":
            columns.extend((latest.c.last, latest.c.last_at))
        else:
            columns.append(col)
    return select(*columns).select_from(grouped.outerjoin(latest, true()))


def _summary_rollup_columns(mode: _AggregationMode) -> tuple[Any, ...]:
    """Summary aggregate columns (`sum`, `min`, `max`, plus mode-specific
    rollup columns) for a grouped `ReducerBucket` query."""
    match mode:
        case _AggregationMode.numeric:
            return (
                func.coalesce(func.sum(ReducerBucket.sum), 0).label("sum"),
                func.min(ReducerBucket.min).label("min"),
                func.max(ReducerBucket.max).label("max"),
                null().cast(ARRAY(Uuid)).label("hashes"),
                null().cast(JSONB(none_as_null=True)).label("last"),
                null().cast(TIMESTAMP(timezone=True)).label("last_at"),
            )
        case _AggregationMode.unique:
            return (
                literal(0).cast(Numeric).label("sum"),
                null().cast(Numeric).label("min"),
                null().cast(Numeric).label("max"),
                func.array_agg(ReducerBucket.id).label("bucket_ids"),
                null().cast(JSONB(none_as_null=True)).label("last"),
                null().cast(TIMESTAMP(timezone=True)).label("last_at"),
            )
        case _AggregationMode.last:
            return (
                literal(0).cast(Numeric).label("sum"),
                null().cast(Numeric).label("min"),
                null().cast(Numeric).label("max"),
                null().cast(ARRAY(Uuid)).label("hashes"),
                func.array_agg(ReducerBucket.id).label("bucket_ids"),
            )
        case _:
            assert_never(mode)


def _apply_summary_rollup(
    statement: Select[Any], mode: _AggregationMode
) -> Select[Any]:
    match mode:
        case _AggregationMode.numeric:
            return statement
        case _AggregationMode.unique:
            return _with_distinct_hashes(statement)
        case _AggregationMode.last:
            return _with_latest_last(statement)
        case _:
            assert_never(mode)


def _bucket_summary_select(
    mode: _AggregationMode,
    clauses: Sequence[ColumnElement[bool]],
    *extra_columns: Any,
) -> Select[Any]:
    """Ungrouped summary query over `ReducerBucket` matching `clauses`."""
    count_col = func.coalesce(func.sum(ReducerBucket.count), 0).label("count")
    match mode:
        case _AggregationMode.numeric:
            return select(
                *extra_columns,
                count_col,
                func.coalesce(func.sum(ReducerBucket.sum), 0).label("sum"),
                func.min(ReducerBucket.min).label("min"),
                func.max(ReducerBucket.max).label("max"),
                null().cast(ARRAY(Uuid)).label("hashes"),
                null().cast(JSONB(none_as_null=True)).label("last"),
                null().cast(TIMESTAMP(timezone=True)).label("last_at"),
            ).where(*clauses)
        case _AggregationMode.unique:
            return select(
                *extra_columns,
                count_col,
                literal(0).cast(Numeric).label("sum"),
                null().cast(Numeric).label("min"),
                null().cast(Numeric).label("max"),
                _distinct_hashes(*clauses).label("hashes"),
                null().cast(JSONB(none_as_null=True)).label("last"),
                null().cast(TIMESTAMP(timezone=True)).label("last_at"),
            ).where(*clauses)
        case _AggregationMode.last:
            agg = (
                select(
                    *extra_columns,
                    count_col,
                    literal(0).cast(Numeric).label("sum"),
                    null().cast(Numeric).label("min"),
                    null().cast(Numeric).label("max"),
                    null().cast(ARRAY(Uuid)).label("hashes"),
                )
                .select_from(ReducerBucket)
                .where(*clauses)
                .correlate_except(ReducerBucket)
                .lateral("agg")
            )
            latest = _latest_last_lateral(*clauses)
            return select(*agg.c, latest.c.last, latest.c.last_at).select_from(
                agg.outerjoin(latest, true())
            )
        case _:
            assert_never(mode)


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
    ) -> UsageSummary:
        """Usage summary of the customer identity's events for the reducer in the
        range, ingested after its latest sealed bucket: system events for a
        credit reducer, user events otherwise."""
        # Events still waiting in `staged_events` count too: the mover takes each one
        # out of `staged_events` and into `events` in a single transaction, so this
        # one statement sees every event exactly once.
        match reducer.aggregation:
            case UniqueAggregation() as aggregation:
                return await self._aggregate_events_unique(
                    reducer,
                    aggregation,
                    bucket_start,
                    bucket_end,
                    customer_id,
                    external_customer_id,
                )
            case LastAggregation() as aggregation:
                return await self._aggregate_events_last(
                    reducer,
                    aggregation,
                    bucket_start,
                    bucket_end,
                    customer_id,
                    external_customer_id,
                )
            case CountAggregation() | PropertyAggregation():
                return await self._aggregate_events_numeric(
                    reducer,
                    bucket_start,
                    bucket_end,
                    customer_id,
                    external_customer_id,
                )
            case _:
                assert_never(reducer.aggregation)

    async def _aggregate_events_last(
        self,
        reducer: Reducer,
        aggregation: LastAggregation,
        bucket_start: datetime,
        bucket_end: datetime,
        customer_id: UUID | None,
        external_customer_id: str | None,
    ) -> UsageSummary:
        sealed_at = self._latest_sealed_at_subquery(
            reducer, bucket_start, customer_id, external_customer_id
        )
        matched = union_all(
            *(
                select(
                    aggregation.get_sql_jsonb_value(model).label("last"),
                    model.timestamp.label("timestamp"),
                    model.ingested_at.label("ingested_at"),
                    model.id.label("id"),
                ).where(
                    *_event_clauses(model, reducer, bucket_start, bucket_end),
                    _is_customer(model, customer_id, external_customer_id),
                    or_(sealed_at.is_(None), model.ingested_at > sealed_at),
                )
                for model in (Event, StagedEvent)
            )
        ).cte("last_events")
        count_subq = select(func.count().label("count")).select_from(matched).subquery()
        latest = (
            select(
                matched.c.last.label("last"),
                matched.c.timestamp.label("last_at"),
            )
            .order_by(
                matched.c.timestamp.desc(),
                matched.c.ingested_at.desc(),
                matched.c.id.desc(),
            )
            .limit(1)
            .subquery()
        )
        statement = select(
            count_subq.c.count,
            latest.c.last,
            latest.c.last_at,
        ).select_from(count_subq.outerjoin(latest, true()))
        row = (await self.session.execute(statement)).mappings().one()
        return UsageSummary(
            count=int(row["count"]),
            total=Decimal(0),
            minimum=None,
            maximum=None,
            last=row["last"],
            last_at=row["last_at"],
        )

    async def _aggregate_events_unique(
        self,
        reducer: Reducer,
        aggregation: UniqueAggregation,
        bucket_start: datetime,
        bucket_end: datetime,
        customer_id: UUID | None,
        external_customer_id: str | None,
    ) -> UsageSummary:
        sealed_at = self._latest_sealed_at_subquery(
            reducer, bucket_start, customer_id, external_customer_id
        )
        matched = union_all(
            *(
                select(aggregation.get_sql_hash(model).label("hash")).where(
                    *_event_clauses(model, reducer, bucket_start, bucket_end),
                    _is_customer(model, customer_id, external_customer_id),
                    or_(sealed_at.is_(None), model.ingested_at > sealed_at),
                )
                for model in (Event, StagedEvent)
            )
        ).subquery("unique_events")
        statement = select(
            func.count().label("count"),
            func.array_agg(distinct(matched.c.hash)).label("hashes"),
        ).select_from(matched)
        row = (await self.session.execute(statement)).mappings().one()
        return UsageSummary(
            count=int(row["count"]),
            total=Decimal(0),
            minimum=None,
            maximum=None,
            unique_hashes=frozenset(row["hashes"] or ()),
        )

    async def _aggregate_events_numeric(
        self,
        reducer: Reducer,
        bucket_start: datetime,
        bucket_end: datetime,
        customer_id: UUID | None,
        external_customer_id: str | None,
    ) -> UsageSummary:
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
        ).select_from(events.join(staged_events, true()))
        row = (await self.session.execute(statement)).mappings().one()
        return UsageSummary(
            count=int(row["count"]),
            total=Decimal(row["sum"]),
            minimum=row["min"],
            maximum=row["max"],
        )

    async def aggregate_events_batch(
        self,
        requests: Sequence[tuple[Reducer, datetime, datetime, UUID | None, str | None]],
    ) -> list[tuple[int, UsageSummary]]:
        """Usage summary of each request's stored and staged events in one
        statement, tagged with the request index."""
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
            (row["index"], _summary_from_mapping(row))
            for row in (await self.session.execute(statement)).mappings()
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
        clauses = (
            *_event_clauses(model, reducer, bucket_start, bucket_end),
            _is_customer(model, customer_id, external_customer_id),
            or_(sealed_at.is_(None), model.ingested_at > sealed_at),
        )
        if isinstance(reducer.aggregation, LastAggregation):
            count_subq = select(func.count().label("count")).where(*clauses).subquery()
            latest = (
                select(
                    reducer.aggregation.get_sql_jsonb_value(model).label("last"),
                    model.timestamp.label("last_at"),
                    model.ingested_at.label("last_ingested_at"),
                    model.id.label("last_event_id"),
                )
                .where(*clauses)
                .order_by(
                    model.timestamp.desc(),
                    model.ingested_at.desc(),
                    model.id.desc(),
                )
                .limit(1)
                .subquery()
            )
            return select(
                count_subq.c.count.label("count"),
                literal(0).cast(Numeric).label("sum"),
                null().cast(Numeric).label("min"),
                null().cast(Numeric).label("max"),
                null().cast(ARRAY(Uuid)).label("hashes"),
                latest.c.last.label("last"),
                latest.c.last_at.label("last_at"),
                latest.c.last_ingested_at.label("last_ingested_at"),
                latest.c.last_event_id.label("last_event_id"),
            ).select_from(count_subq.outerjoin(latest, true()))
        return select(*_event_summary_columns(model, reducer)).where(*clauses)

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
        mode = _aggregation_mode(reducer.aggregation)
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
                func.sum(ReducerBucket.count).label("count"),
                *_summary_rollup_columns(mode),
                func.min(ReducerBucket.bucket_start).label("bucket_start"),
                func.max(ReducerBucket.bucket_end).label("bucket_end"),
                func.bool_or(ReducerBucket.sealed_at.is_(None)).label("has_open"),
                func.bool_or(ReducerBucket.billed_at.is_(None)).label("has_unbilled"),
            )
            .select_from(ReducerBucket)
            .outerjoin(root, root_join)
            .where(*where_clauses)
            .group_by(*keys)
        )
        statement = _apply_summary_rollup(statement, mode)
        return {
            (
                row["window"],
                row["root_order_id"],
                row["root_open"],
                row["generation"],
                row["order_id"],
            ): BucketTotals(
                _summary_from_mapping(row),
                row["bucket_start"],
                row["bucket_end"],
                row["has_open"],
                row["has_unbilled"],
            )
            for row in (await self.session.execute(statement)).mappings()
            if row["window"] is not None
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
        aggregations: Mapping[UUID, Aggregation] | None = None,
    ) -> dict[ReducerIdentity, UsageSummary]:
        """Usage summary of each identity's unsealed buckets on its reducer,
        starting before the identity's datetime in `before` if given, and from
        its datetime in `since` if it has one."""
        if not before:
            return {}
        since = since or {}
        aggregations = aggregations or {}
        # Pairs that share an identity, bounds and aggregation kind share one
        # condition: a cold customer's reducers mostly do, so conditions don't grow.
        reducers_by_bound: dict[
            tuple[CustomerIdentity, datetime | None, datetime | None, _AggregationMode],
            set[UUID],
        ] = {}
        for (reducer_id, identity), end in before.items():
            start = since.get((reducer_id, identity))
            mode = (
                _aggregation_mode(aggregations[reducer_id])
                if reducer_id in aggregations
                else _AggregationMode.numeric
            )
            reducers_by_bound.setdefault((identity, start, end, mode), set()).add(
                reducer_id
            )
        # Identities that share their reducers and bounds share one condition too.
        identities_by_bound: dict[
            tuple[datetime | None, datetime | None, _AggregationMode, frozenset[UUID]],
            list[CustomerIdentity],
        ] = {}
        for (identity, start, end, mode), reducer_ids in reducers_by_bound.items():
            identities_by_bound.setdefault(
                (start, end, mode, frozenset(reducer_ids)), []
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
            (start, end, mode, group_reducer_ids),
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
            statement = (
                select(
                    literal(index).label("group_index"),
                    ReducerBucket.reducer_id,
                    ReducerBucket.customer_id,
                    ReducerBucket.external_customer_id,
                    func.coalesce(func.sum(ReducerBucket.count), 0).label("count"),
                    *_summary_rollup_columns(mode),
                )
                .where(*clauses)
                .group_by(
                    ReducerBucket.reducer_id,
                    ReducerBucket.customer_id,
                    ReducerBucket.external_customer_id,
                )
            )
            statements.append(_apply_summary_rollup(statement, mode))
        result = await self.session.execute(
            statements[0] if len(statements) == 1 else union_all(*statements)
        )
        totals: dict[ReducerIdentity, UsageSummary] = {
            key: _summary_from_mapping(row)
            for row in result.mappings()
            for key in (
                (row["reducer_id"], (row["customer_id"], row["external_customer_id"])),
            )
            if group_of.get(key) == row["group_index"]
        }
        empty = UsageSummary(0, Decimal(0), None, None)
        return {identity: totals.get(identity, empty) for identity in before}

    async def get_customer_meter_totals(
        self,
        customer_meters: Sequence[tuple[Customer, UUID]],
        *,
        usage_closed_before: datetime,
    ) -> list[list[CustomerMeterTotal]]:
        """For each customer and meter id: the id, kind and aggregation of each of
        the meter's reducers, the customer's latest meter reset, the identity of the
        buckets, whether one of them starts at the reset, and their summary across
        every generation starting from it: one row per identity of the customer's
        usage buckets before `usage_closed_before`, and one of its credit buckets."""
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
                    mode=mode,
                )
                for mode in _AggregationMode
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
        rows: list[list[CustomerMeterTotal]] = [[] for _ in customer_meters]
        for row in (await self.session.execute(statement)).mappings():
            rows[row["index"]].append(
                CustomerMeterTotal(
                    reducer_id=row["reducer_id"],
                    kind=row["kind"],
                    aggregation=row["aggregation"],
                    since=row["since"],
                    customer_id=row["customer_id"],
                    external_customer_id=row["external_customer_id"],
                    split_at_reset=row["split_at_reset"],
                    summary=_summary_from_mapping(row),
                )
            )
        return rows

    def _get_meter_reducer_totals_statement(
        self,
        targets: CTE,
        kind: ReducerKind,
        by_customer_id: bool,
        by_external_id: bool,
        *clauses: ColumnElement[bool],
        mode: _AggregationMode = _AggregationMode.numeric,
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
        split_at_reset = func.coalesce(
            func.bool_or(ReducerBucket.bucket_start == targets.c.since),
            False,
        ).label("split_at_reset")
        totals = _bucket_summary_select(mode, bucket_clauses, split_at_reset).lateral()
        return (
            select(
                targets.c.index,
                targets.c.reducer_id,
                targets.c.kind,
                targets.c.aggregation,
                targets.c.since,
                targets.c.customer_id
                if by_customer_id
                else null().cast(Uuid).label("customer_id"),
                targets.c.external_customer_id
                if by_external_id
                else null().cast(String).label("external_customer_id"),
                totals.c.split_at_reset,
                totals.c.count,
                totals.c.sum,
                totals.c.min,
                totals.c.max,
                totals.c.hashes,
                totals.c.last,
                totals.c.last_at,
            )
            .select_from(targets.join(totals, true()))
            .where(
                targets.c.kind == kind,
                true()
                if kind == ReducerKind.credit
                else _mode_func_filter(targets, mode),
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

    async def add_last_contributions(
        self,
        contributions: Sequence[tuple[UUID, int, Any, datetime]],
    ) -> None:
        """Adds each `(bucket id, count, last, last_at)` to its last bucket,
        incrementing `count` and updating `last` when `last_at` is at least as
        recent as the stored one."""
        if not contributions:
            return
        added = values(
            column("id", Uuid),
            column("count", BigInteger),
            column("last", JSONB(none_as_null=True)),
            column("last_at", TIMESTAMP(timezone=True)),
            name="added",
        ).data(list(contributions))
        incoming_last = cast(added.c.last, JSONB(none_as_null=True))
        incoming_last_at = cast(added.c.last_at, TIMESTAMP(timezone=True))
        is_newer = or_(
            ReducerBucket.last_at.is_(None),
            incoming_last_at >= ReducerBucket.last_at,
        )
        await self.session.execute(
            update(ReducerBucket)
            .where(ReducerBucket.id == added.c.id)
            .values(
                count=ReducerBucket.count + added.c.count,
                last=case((is_newer, incoming_last), else_=ReducerBucket.last),
                last_at=case((is_newer, incoming_last_at), else_=ReducerBucket.last_at),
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

    def _unsynced_events_select(
        self,
        model: type[Event | StagedEvent],
        reducer: Reducer,
        open_ids: Select[UUID],
        customer_id: UUID | None,
        external_customer_id: str | None,
        *columns: Any,
    ) -> Select[*tuple[Any, ...]]:
        return (
            select(*columns)
            .select_from(ReducerBucket)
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
        )

    async def aggregate_unsynced_for_seal(
        self,
        reducer: Reducer,
        identities: Sequence[tuple[UUID | None, str | None]],
        *,
        until: datetime,
        since: datetime | None = None,
    ) -> list[tuple[UUID, UsageSummary]]:
        """Usage summary of the stored and staged events of the buckets
        `get_unsynced_for_seal` returns, by bucket id. A bucket without events has
        no row; one with both stored and staged events may have two."""
        open_ids = self._get_open_ids_for_update_statement(
            reducer, identities, until=until, since=since
        )
        if isinstance(reducer.aggregation, LastAggregation):
            return await self._aggregate_unsynced_for_seal_last(
                reducer, reducer.aggregation, identities, open_ids
            )
        statement = union_all(
            *(
                self._unsynced_events_select(
                    model,
                    reducer,
                    open_ids,
                    customer_id,
                    external_customer_id,
                    ReducerBucket.id.label("bucket_id"),
                    *_event_summary_columns(model, reducer),
                ).group_by(ReducerBucket.id)
                for customer_id, external_customer_id in identities
                for model in (Event, StagedEvent)
            )
        )
        return [
            (row["bucket_id"], _summary_from_mapping(row))
            for row in (await self.session.execute(statement)).mappings()
        ]

    async def _aggregate_unsynced_for_seal_last(
        self,
        reducer: Reducer,
        aggregation: LastAggregation,
        identities: Sequence[tuple[UUID | None, str | None]],
        open_ids: Select[UUID],
    ) -> list[tuple[UUID, UsageSummary]]:
        matched = union_all(
            *(
                self._unsynced_events_select(
                    model,
                    reducer,
                    open_ids,
                    customer_id,
                    external_customer_id,
                    ReducerBucket.id.label("bucket_id"),
                    aggregation.get_sql_jsonb_value(model).label("last"),
                    model.timestamp.label("timestamp"),
                    model.ingested_at.label("ingested_at"),
                    model.id.label("id"),
                )
                for customer_id, external_customer_id in identities
                for model in (Event, StagedEvent)
            )
        ).cte("unsynced_last_events")
        counts = (
            select(
                matched.c.bucket_id,
                func.count().label("count"),
            )
            .group_by(matched.c.bucket_id)
            .subquery("counts")
        )
        latest = (
            select(
                matched.c.bucket_id,
                matched.c.last,
                matched.c.timestamp.label("last_at"),
            )
            .ext(distinct_on(matched.c.bucket_id))
            .order_by(
                matched.c.bucket_id,
                matched.c.timestamp.desc(),
                matched.c.ingested_at.desc(),
                matched.c.id.desc(),
            )
            .subquery("latest")
        )
        statement = select(
            counts.c.bucket_id,
            counts.c.count,
            latest.c.last,
            latest.c.last_at,
        ).select_from(counts.join(latest, counts.c.bucket_id == latest.c.bucket_id))
        return [
            (
                row["bucket_id"],
                UsageSummary(
                    count=int(row["count"]),
                    total=Decimal(0),
                    minimum=None,
                    maximum=None,
                    last=row["last"],
                    last_at=row["last_at"],
                ),
            )
            for row in (await self.session.execute(statement)).mappings()
        ]

    async def get_unbilled_totals(
        self,
        reducer: Reducer,
        identities: Sequence[tuple[UUID | None, str | None]],
        *,
        since: datetime | None,
        until: datetime,
    ) -> tuple[list[UUID], UsageSummary]:
        """Bucket ids and usage summary of the identities' sealed, unbilled
        buckets within [since, until)."""
        clauses = self._get_unbilled_clauses(reducer, identities, since, until)
        statement = _bucket_summary_select(
            _aggregation_mode(reducer.aggregation),
            clauses,
            func.coalesce(
                func.array_agg(ReducerBucket.id), literal_column("'{}'::uuid[]")
            ).label("bucket_ids"),
        )
        row = (await self.session.execute(statement)).mappings().one()
        return list(row["bucket_ids"]), _summary_from_mapping(row)

    async def get_pending_totals(
        self,
        reducer: Reducer,
        identities: Sequence[tuple[UUID | None, str | None]],
        *,
        start: datetime,
        end: datetime,
    ) -> UsageSummary:
        """Usage summary of the identities' buckets not billed yet, sealed or
        not, starting within [start, end)."""
        clauses = (
            ReducerBucket.organization_id == reducer.organization_id,
            ReducerBucket.reducer_id == reducer.id,
            _is_any_customer(identities),
            ReducerBucket.billed_at.is_(None),
            ReducerBucket.bucket_start >= start,
            ReducerBucket.bucket_start < end,
        )
        statement = _bucket_summary_select(
            _aggregation_mode(reducer.aggregation), clauses
        )
        row = (await self.session.execute(statement)).mappings().one()
        return _summary_from_mapping(row)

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

    def get_event_billed_clause(
        self,
        reducer: Reducer,
        identities: Sequence[tuple[UUID | None, str | None]],
        *,
        bucket_size: timedelta,
    ) -> ColumnElement[bool]:
        """Whether the reducer billed the event, of one of `identities`, in an
        order: the first generation still open at its ingestion holds it."""
        # One subquery per identity, bounded by the bucket size: Postgres won't
        # serve a correlated identity or an open-ended start from the identity index.
        return or_(
            false(),
            *(
                and_(
                    _is_customer(Event, customer_id, external_customer_id),
                    select(ReducerBucket.billed_at.is_not(None))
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
