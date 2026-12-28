from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal, assert_never
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import (
    ARRAY,
    CTE,
    TIMESTAMP,
    BigInteger,
    Boolean,
    ColumnElement,
    ColumnExpressionArgument,
    Integer,
    Interval,
    Numeric,
    RowMapping,
    Select,
    String,
    Subquery,
    Uuid,
    and_,
    any_,
    bindparam,
    case,
    cast,
    column,
    distinct,
    exists,
    false,
    func,
    literal,
    literal_column,
    or_,
    select,
    text,
    true,
    union,
    union_all,
    update,
    values,
)
from sqlalchemy.dialects.postgresql import JSONB, distinct_on, insert
from sqlalchemy.orm import InstrumentedAttribute, aliased
from sqlalchemy.orm.attributes import set_committed_value

from polar.event.repository import EventRepository
from polar.event.schemas import TIMESTAMP_AHEAD_TOLERANCE
from polar.kit.db.locking import pg_advisory_xact_locks
from polar.kit.repository import RepositoryBase
from polar.kit.time_queries import TimeInterval, get_timestamp_series_cte
from polar.kit.utils import utc_now
from polar.meter.aggregation import (
    Aggregation,
    AggregationFunction,
    CountAggregation,
    LastAggregation,
    PropertyAggregation,
    SQLAggregationFunction,
    UniqueAggregation,
    get_sql_function,
)
from polar.models import (
    Customer,
    Event,
    Reducer,
    ReducerBucket,
    StagedEvent,
)
from polar.models.event import EventSource
from polar.models.reducer import ReducerKind

from .redis_store import get_reducer_bucket_key
from .repository import ReducerRepository
from .strategies import LAST_STRATEGY, AggregationMode, get_strategy
from .types import (
    EMPTY_SUMMARY,
    BucketId,
    BucketTotals,
    CustomerIdentity,
    CustomerMeterTotals,
    HotBucket,
    UsageSummary,
)

INGESTED_BEFORE_TIMESTAMP_MARGIN = TIMESTAMP_AHEAD_TOLERANCE
# 10 bind parameters per row; keep well under asyncpg's 32,767 parameter limit.
_UPDATE_BATCH_SIZE = 3_000

# A customer identity's buckets on one reducer.
type ReducerIdentity = tuple[UUID, CustomerIdentity]
type _EventBatchRequest = tuple[Reducer, datetime, datetime, UUID | None, str | None]
type _CustomerMeterTarget = tuple[
    int, UUID, str | None, datetime | None, datetime | None, Reducer
]


def _summary_from_row(row: RowMapping) -> UsageSummary:
    return UsageSummary(
        count=int(row["count"]),
        total=Decimal(row.get("sum") or 0),
        minimum=row.get("min"),
        maximum=row.get("max"),
        unique_hashes=frozenset(row.get("hashes") or ()),
        last=row.get("last"),
        last_at=row.get("last_at"),
    )


@dataclass(frozen=True, slots=True)
class BucketUpdate:
    bucket: ReducerBucket
    count: int
    sum: Decimal
    min: Decimal | None
    max: Decimal | None
    hashes: list[UUID] | None
    hashes_changed: bool
    last: Any
    last_at: datetime | None
    last_changed: bool

    @classmethod
    def from_merge(
        cls, bucket: ReducerBucket, merged: Mapping[str, Any]
    ) -> "BucketUpdate":
        hashes_changed = "hashes" in merged
        last_changed = "last" in merged
        return cls(
            bucket=bucket,
            count=merged.get("count", bucket.count),
            sum=merged.get("sum", bucket.sum),
            min=merged.get("min", bucket.min),
            max=merged.get("max", bucket.max),
            hashes=merged["hashes"] if hashes_changed else None,
            hashes_changed=hashes_changed,
            last=merged["last"] if last_changed else None,
            last_at=merged.get("last_at", bucket.last_at),
            last_changed=last_changed,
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
    bucket_start: datetime | ColumnElement[Any] | InstrumentedAttribute[datetime],
    bucket_end: datetime | ColumnElement[Any] | InstrumentedAttribute[datetime],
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


def _event_columns(
    model: type[Event | StagedEvent], aggregation: Aggregation
) -> tuple[ColumnElement[Any], ...]:
    match aggregation:
        case CountAggregation():
            return ()
        case PropertyAggregation():
            return (aggregation.get_sql_value(model).label("value"),)
        case UniqueAggregation():
            return (aggregation.get_sql_hash(model).label("hash"),)
        case LastAggregation():
            return (
                aggregation.get_sql_jsonb_value(model).label("last"),
                model.timestamp.label("timestamp"),
            )
        case _:
            assert_never(aggregation)


def _aggregate_matched_events(
    aggregation: Aggregation,
    matched: Subquery,
    group_col: ColumnElement[Any],
) -> Select[Any]:
    match aggregation:
        case CountAggregation():
            columns: tuple[Any, ...] = (func.count().label("count"),)
        case PropertyAggregation():
            columns = (
                func.count().label("count"),
                func.coalesce(func.sum(matched.c.value), 0).label("sum"),
                func.min(matched.c.value).label("min"),
                func.max(matched.c.value).label("max"),
            )
        case UniqueAggregation():
            columns = (
                func.count().label("count"),
                func.array_agg(distinct(matched.c.hash)).label("hashes"),
            )
        case LastAggregation():
            return (
                select(
                    group_col,
                    func.count().over(partition_by=group_col).label("count"),
                    matched.c.last.label("last"),
                    matched.c.timestamp.label("last_at"),
                )
                .select_from(matched)
                .ext(distinct_on(group_col))
                .order_by(
                    group_col,
                    matched.c.timestamp.desc(),
                    matched.c.last.desc(),
                )
            )
        case _:
            assert_never(aggregation)
    return select(group_col, *columns).select_from(matched).group_by(group_col)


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


def _latest_last_lateral(
    *clauses: ColumnElement[bool], single_identity: bool = False
) -> Any:
    order_by: tuple[Any, ...] = (
        (
            ReducerBucket.bucket_start.desc(),
            ReducerBucket.last_at.desc(),
            ReducerBucket.last.desc(),
        )
        if single_identity
        else (
            ReducerBucket.last_at.desc(),
            ReducerBucket.last.desc(),
        )
    )
    return (
        select(
            ReducerBucket.last.label("last"),
            ReducerBucket.last_at.label("last_at"),
        )
        .where(*clauses, ReducerBucket.last_at.is_not(None))
        .order_by(*order_by)
        .limit(1)
        .correlate_except(ReducerBucket)
        .lateral("latest_last")
    )


def _bucket_summary_select(
    mode: AggregationMode,
    clauses: Sequence[ColumnElement[bool]],
    *extra_columns: Any,
    single_identity: bool = False,
) -> Select[Any]:
    """Ungrouped summary query over `ReducerBucket` matching `clauses`."""
    count_col = func.coalesce(func.sum(ReducerBucket.count), 0).label("count")
    match mode:
        case AggregationMode.numeric:
            return select(
                *extra_columns,
                count_col,
                func.coalesce(func.sum(ReducerBucket.sum), 0).label("sum"),
                func.min(ReducerBucket.min).label("min"),
                func.max(ReducerBucket.max).label("max"),
            ).where(*clauses)
        case AggregationMode.unique:
            return select(
                *extra_columns,
                count_col,
                _distinct_hashes(*clauses).label("hashes"),
            ).where(*clauses)
        case AggregationMode.last:
            agg = (
                select(*extra_columns, count_col)
                .select_from(ReducerBucket)
                .where(*clauses)
                .correlate_except(ReducerBucket)
                .lateral("agg")
            )
            latest = _latest_last_lateral(*clauses, single_identity=single_identity)
            return select(*agg.c, latest.c.last, latest.c.last_at).select_from(
                agg.outerjoin(latest, true())
            )
        case _:
            assert_never(mode)


def _grouped_summary_columns(
    mode: Literal[AggregationMode.numeric, AggregationMode.unique],
) -> tuple[Any, ...]:
    count_col = func.coalesce(func.sum(ReducerBucket.count), 0).label("count")
    match mode:
        case AggregationMode.numeric:
            return (
                count_col,
                func.coalesce(func.sum(ReducerBucket.sum), 0).label("sum"),
                func.min(ReducerBucket.min).label("min"),
                func.max(ReducerBucket.max).label("max"),
            )
        case AggregationMode.unique:
            return (
                count_col,
                func.array_agg(ReducerBucket.id).label("bucket_ids"),
            )
        case _:
            assert_never(mode)


def _unsealed_group_statement(
    mode: AggregationMode,
    index: int,
    clauses: Sequence[ColumnElement[bool]],
) -> Select[Any]:
    identity_cols = (
        ReducerBucket.reducer_id,
        ReducerBucket.customer_id,
        ReducerBucket.external_customer_id,
    )
    match mode:
        case AggregationMode.numeric | AggregationMode.unique:
            statement = (
                select(
                    literal(index).label("group_index"),
                    *identity_cols,
                    *_grouped_summary_columns(mode),
                )
                .where(*clauses)
                .group_by(*identity_cols)
            )
            return (
                _with_distinct_hashes(statement)
                if mode == AggregationMode.unique
                else statement
            )
        case AggregationMode.last:
            last_subq = (
                select(
                    literal(index).label("group_index"),
                    *identity_cols,
                    func.coalesce(
                        func.sum(ReducerBucket.count).over(partition_by=identity_cols),
                        0,
                    ).label("count"),
                    ReducerBucket.last.label("last"),
                    ReducerBucket.last_at.label("last_at"),
                )
                .where(*clauses)
                .ext(distinct_on(*identity_cols))
                .order_by(
                    *identity_cols,
                    ReducerBucket.last_at.is_(None),
                    ReducerBucket.bucket_start.desc(),
                    ReducerBucket.last_at.desc(),
                    ReducerBucket.last.desc(),
                )
                .subquery()
            )
            return select(*last_subq.c)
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
        range, ingested after its latest sealed bucket: system events for a credit
        reducer, user events otherwise."""
        summaries = await self.aggregate_events_batch(
            [(reducer, bucket_start, bucket_end, customer_id, external_customer_id)]
        )
        return summaries.get(0, EMPTY_SUMMARY)

    async def aggregate_events_batch(
        self,
        requests: Sequence[_EventBatchRequest],
        *,
        include_sealed: bool = False,
    ) -> dict[int, UsageSummary]:
        """Usage summary of each request's stored and staged events, keyed by
        request index. Requests with no matching events are omitted."""
        if not requests:
            return {}
        by_type: dict[type[Any], list[tuple[int, _EventBatchRequest]]] = defaultdict(
            list
        )
        for index, request in enumerate(requests):
            by_type[type(request[0].aggregation)].append((index, request))

        summaries: dict[int, UsageSummary] = {}
        for group in by_type.values():
            sample_aggregation = group[0][1][0].aggregation
            branches = []
            for index, (
                reducer,
                bucket_start,
                bucket_end,
                customer_id,
                external_customer_id,
            ) in group:
                sealed_at = (
                    None
                    if include_sealed
                    else self._latest_sealed_at_subquery(
                        reducer, bucket_start, customer_id, external_customer_id
                    )
                )
                for model in (Event, StagedEvent):
                    clauses: list[ColumnExpressionArgument[bool]] = [
                        *_event_clauses(model, reducer, bucket_start, bucket_end),
                        _is_customer(model, customer_id, external_customer_id),
                    ]
                    if sealed_at is not None:
                        clauses.append(
                            or_(sealed_at.is_(None), model.ingested_at > sealed_at)
                        )
                    branches.append(
                        select(
                            literal(index).label("group_key"),
                            *_event_columns(model, reducer.aggregation),
                        ).where(*clauses)
                    )
            matched = union_all(*branches).subquery("matched_events")
            statement = _aggregate_matched_events(
                sample_aggregation, matched, matched.c.group_key
            )
            for row in (await self.session.execute(statement)).mappings():
                summaries[row["group_key"]] = _summary_from_row(row)
        return summaries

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

    async def get_bucket_starts_with_events(
        self,
        reducer: Reducer,
        start: datetime,
        end: datetime,
        customer_id: UUID | None,
        external_customer_id: str | None,
        *,
        bucket_size: timedelta,
    ) -> list[datetime]:
        if start >= end:
            return []
        epoch = literal(
            datetime(1970, 1, 1, tzinfo=UTC), type_=TIMESTAMP(timezone=True)
        )
        interval = literal(bucket_size, type_=Interval)
        statement = union(
            *(
                select(
                    func.date_bin(interval, model.timestamp, epoch).label(
                        "bucket_start"
                    )
                ).where(
                    *_event_clauses(model, reducer, start, end),
                    _is_customer(model, customer_id, external_customer_id),
                )
                for model in (Event, StagedEvent)
            )
        )
        result = await self.session.execute(statement)
        return sorted(row[0] for row in result.all())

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
        keys = (
            window,
            root.order_id.label("root_order_id"),
            root.sealed_at.is_(None).label("root_open"),
            ReducerBucket.generation,
            ReducerBucket.order_id,
        )
        mode = get_strategy(reducer.aggregation).mode
        match mode:
            case AggregationMode.numeric | AggregationMode.unique:
                statement = (
                    select(
                        *keys,
                        *_grouped_summary_columns(mode),
                        func.min(ReducerBucket.bucket_start).label("bucket_start"),
                        func.max(ReducerBucket.bucket_end).label("bucket_end"),
                        func.bool_or(ReducerBucket.sealed_at.is_(None)).label(
                            "has_open"
                        ),
                        func.bool_or(ReducerBucket.billed_at.is_(None)).label(
                            "has_unbilled"
                        ),
                    )
                    .select_from(ReducerBucket)
                    .outerjoin(root, root_join)
                    .where(*where_clauses)
                    .group_by(*keys)
                )
                if mode == AggregationMode.unique:
                    statement = _with_distinct_hashes(statement)
            case AggregationMode.last:
                base = (
                    select(
                        *keys,
                        ReducerBucket.count.label("count"),
                        ReducerBucket.last.label("last"),
                        ReducerBucket.last_at.label("last_at"),
                        ReducerBucket.bucket_start.label("bucket_start"),
                        ReducerBucket.bucket_end.label("bucket_end"),
                        ReducerBucket.sealed_at.label("sealed_at"),
                        ReducerBucket.billed_at.label("billed_at"),
                    )
                    .select_from(ReducerBucket)
                    .outerjoin(root, root_join)
                    .where(*where_clauses)
                    .subquery("window_buckets")
                )
                partition = (
                    base.c.window,
                    base.c.root_order_id,
                    base.c.root_open,
                    base.c.generation,
                    base.c.order_id,
                )
                statement = (
                    select(
                        *partition,
                        func.sum(base.c.count)
                        .over(partition_by=partition)
                        .label("count"),
                        base.c.last.label("last"),
                        base.c.last_at.label("last_at"),
                        func.min(base.c.bucket_start)
                        .over(partition_by=partition)
                        .label("bucket_start"),
                        func.max(base.c.bucket_end)
                        .over(partition_by=partition)
                        .label("bucket_end"),
                        func.bool_or(base.c.sealed_at.is_(None))
                        .over(partition_by=partition)
                        .label("has_open"),
                        func.bool_or(base.c.billed_at.is_(None))
                        .over(partition_by=partition)
                        .label("has_unbilled"),
                    )
                    .select_from(base)
                    .ext(distinct_on(*partition))
                    .order_by(
                        *partition,
                        base.c.last_at.is_(None),
                        base.c.last_at.desc(),
                        base.c.last.desc(),
                    )
                )
            case _:
                assert_never(mode)
        return {
            (
                row["window"],
                row["root_order_id"],
                row["root_open"],
                row["generation"],
                row["order_id"],
            ): BucketTotals(
                _summary_from_row(row),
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
                func.sum(ReducerBucket.count).label("count"),
                func.sum(ReducerBucket.sum).label("sum"),
                func.min(ReducerBucket.min).label("min"),
                func.max(ReducerBucket.max).label("max"),
            )
            .where(
                ReducerBucket.organization_id == reducer.organization_id,
                ReducerBucket.reducer_id == reducer.id,
                ReducerBucket.order_id.in_(order_ids),
                _is_any_customer(identities),
            )
            .group_by(ReducerBucket.order_id)
        )
        return {
            row["order_id"]: _summary_from_row(row)
            for row in (await self.session.execute(statement)).mappings()
            if row["order_id"] is not None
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
        # Pairs that share an identity, bounds and aggregation mode share one
        # condition: a cold customer's reducers mostly do, so conditions don't grow.
        reducers_by_bound: dict[
            tuple[CustomerIdentity, datetime | None, datetime | None, AggregationMode],
            set[UUID],
        ] = {}
        for (reducer_id, identity), end in before.items():
            start = since.get((reducer_id, identity))
            mode = (
                get_strategy(aggregations[reducer_id]).mode
                if reducer_id in aggregations
                else AggregationMode.numeric
            )
            reducers_by_bound.setdefault((identity, start, end, mode), set()).add(
                reducer_id
            )
        # Identities that share their reducers and bounds share one condition too.
        groups_by_mode: dict[
            AggregationMode,
            dict[
                tuple[datetime | None, datetime | None, frozenset[UUID]],
                list[CustomerIdentity],
            ],
        ] = defaultdict(dict)
        for (identity, start, end, mode), reducer_ids in reducers_by_bound.items():
            groups_by_mode[mode].setdefault(
                (start, end, frozenset(reducer_ids)), []
            ).append(identity)

        totals: dict[ReducerIdentity, UsageSummary] = {}
        for mode, mode_groups in groups_by_mode.items():
            groups = list(mode_groups.items())
            group_of = {
                (reducer_id, identity): index
                for index, ((_, _, reducer_ids), identities) in enumerate(groups)
                for identity in identities
                for reducer_id in reducer_ids
            }
            statements = []
            for index, ((start, end, group_reducer_ids), identities) in enumerate(
                groups
            ):
                clauses = (
                    ReducerBucket.organization_id == organization_id,
                    ReducerBucket.reducer_id.in_(group_reducer_ids),
                    ReducerBucket.sealed_at.is_(None),
                    _is_among_customers(identities),
                    ReducerBucket.bucket_start >= start
                    if start is not None
                    else true(),
                    ReducerBucket.bucket_start < end if end is not None else true(),
                )
                statements.append(_unsealed_group_statement(mode, index, clauses))
            result = await self.session.execute(
                statements[0] if len(statements) == 1 else union_all(*statements)
            )
            for row in result.mappings():
                key = (
                    row["reducer_id"],
                    (row["customer_id"], row["external_customer_id"]),
                )
                if group_of.get(key) == row["group_index"]:
                    totals[key] = _summary_from_row(row)

        return {identity: totals.get(identity, EMPTY_SUMMARY) for identity in before}

    async def get_customer_meter_totals(
        self,
        customer_meters: Sequence[tuple[Customer, UUID]],
        *,
        usage_closed_before: datetime,
        cutoff: datetime | None = None,
    ) -> list[CustomerMeterTotals]:
        """For each customer and meter id: the cold usage summary across all
        identities before `usage_closed_before` since the latest reset before
        `cutoff`, any unsplit identities in the reset slot, and credited units
        (omitted when `cutoff` is set)."""
        if not customer_meters:
            return []

        meter_reducers = await ReducerRepository.from_session(
            self.session
        ).get_by_meter_ids({meter_id for _, meter_id in customer_meters})
        if not meter_reducers:
            return [CustomerMeterTotals() for _ in customer_meters]

        reducers_by_meter: dict[UUID, list[Reducer]] = defaultdict(list)
        for meter_id, reducer in meter_reducers:
            reducers_by_meter[meter_id].append(reducer)

        latest_resets = await EventRepository.from_session(
            self.session
        ).get_latest_meter_reset_timestamps_by_customer_meter(
            customer_meters, cutoff=cutoff
        )

        targets_by_mode: dict[AggregationMode, list[_CustomerMeterTarget]] = (
            defaultdict(list)
        )
        usage_reducer_by_index: dict[int, Reducer] = {}
        since_by_index: dict[int, datetime | None] = {}
        credit_reducer_ids: set[UUID] = set()

        for index, (customer, meter_id) in enumerate(customer_meters):
            since = latest_resets.get((customer.id, str(meter_id)))
            since_by_index[index] = since
            for reducer in reducers_by_meter.get(meter_id, ()):
                match reducer.kind:
                    case ReducerKind.usage:
                        usage_reducer_by_index[index] = reducer
                        mode = get_strategy(reducer.aggregation).mode
                        targets_by_mode[mode].append(
                            (
                                index,
                                customer.id,
                                customer.external_id,
                                since,
                                usage_closed_before,
                                reducer,
                            )
                        )
                    case ReducerKind.credit if cutoff is None:
                        credit_reducer_ids.add(reducer.id)
                        targets_by_mode[AggregationMode.numeric].append(
                            (index, customer.id, None, since, None, reducer)
                        )

        cold_by_index: dict[int, list[UsageSummary]] = defaultdict(list)
        unsplit_by_index: dict[int, list[CustomerIdentity]] = defaultdict(list)
        credits_by_index: dict[int, Decimal] = {}
        for mode, targets in targets_by_mode.items():
            for row in await self._query_customer_meter_targets(mode, targets):
                index = row["index"]
                summary = _summary_from_row(row)
                if row["reducer_id"] in credit_reducer_ids:
                    credits_by_index[index] = summary.total
                else:
                    cold_by_index[index].append(summary)
                    if not row["split_at_reset"]:
                        unsplit_by_index[index].append(
                            (row["customer_id"], row["external_customer_id"])
                        )

        return [
            CustomerMeterTotals(
                usage_reducer=usage_reducer_by_index.get(index),
                since=since_by_index.get(index),
                cold_summary=(
                    UsageSummary.merge(cold_by_index[index])
                    if index in cold_by_index
                    else EMPTY_SUMMARY
                ),
                unsplit_identities=tuple(unsplit_by_index[index]),
                credited_units=credits_by_index.get(index),
            )
            for index in range(len(customer_meters))
        ]

    async def _query_customer_meter_targets(
        self,
        mode: AggregationMode,
        items: Sequence[_CustomerMeterTarget],
    ) -> Sequence[RowMapping]:
        unnested = (
            func.unnest(
                bindparam("indices", [i for i, *_ in items], type_=ARRAY(Integer)),
                bindparam(
                    "customer_ids", [cid for _, cid, *_ in items], type_=ARRAY(Uuid)
                ),
                bindparam(
                    "external_customer_ids",
                    [ext for _, _, ext, *_ in items],
                    type_=ARRAY(String),
                ),
                bindparam(
                    "since",
                    [since for _, _, _, since, *_ in items],
                    type_=ARRAY(TIMESTAMP(timezone=True)),
                ),
                bindparam(
                    "before",
                    [before for _, _, _, _, before, _ in items],
                    type_=ARRAY(TIMESTAMP(timezone=True)),
                ),
                bindparam("reducer_ids", [r.id for *_, r in items], type_=ARRAY(Uuid)),
                bindparam(
                    "organization_ids",
                    [r.organization_id for *_, r in items],
                    type_=ARRAY(Uuid),
                ),
            )
            .table_valued(
                column("index", Integer),
                column("customer_id", Uuid),
                column("external_customer_id", String),
                column("since", TIMESTAMP(timezone=True)),
                column("before", TIMESTAMP(timezone=True)),
                column("reducer_id", Uuid),
                column("organization_id", Uuid),
            )
            .render_derived("t")
        )
        targets = select(*unnested.c).cte("targets")
        has_external = any(ext is not None for _, _, ext, *_ in items)
        shapes = (
            ((True, False), (False, True), (True, True))
            if has_external
            else ((True, False),)
        )
        # One statement per identity shape: Postgres won't serve an OR of
        # identities from the identity index here.
        branches = [
            self._identity_shape_statement(
                targets, mode, by_customer_id, by_external_id
            )
            for by_customer_id, by_external_id in shapes
        ]
        statement = branches[0] if len(branches) == 1 else union_all(*branches)
        return (await self.session.execute(statement)).mappings().all()

    def _identity_shape_statement(
        self,
        targets: CTE,
        mode: AggregationMode,
        by_customer_id: bool,
        by_external_id: bool,
    ) -> Select[Any]:
        bucket_clauses = (
            ReducerBucket.organization_id == targets.c.organization_id,
            ReducerBucket.reducer_id == targets.c.reducer_id,
            ReducerBucket.bucket_start
            >= func.coalesce(
                targets.c.since, literal_column("'-infinity'::timestamptz")
            ),
            ReducerBucket.bucket_start
            < func.coalesce(
                targets.c.before, literal_column("'infinity'::timestamptz")
            ),
            ReducerBucket.customer_id == targets.c.customer_id
            if by_customer_id
            else ReducerBucket.customer_id.is_(None),
            ReducerBucket.external_customer_id == targets.c.external_customer_id
            if by_external_id
            else ReducerBucket.external_customer_id.is_(None),
        )
        split_at_reset = func.coalesce(
            func.bool_or(ReducerBucket.bucket_start == targets.c.since),
            False,
        ).label("split_at_reset")
        # Lateral, the target's values bound the bucket index scan, `since` included.
        totals = _bucket_summary_select(
            mode, bucket_clauses, split_at_reset, single_identity=True
        ).lateral()
        statement = select(
            targets.c.index,
            targets.c.reducer_id,
            (
                targets.c.customer_id
                if by_customer_id
                else literal(None, type_=Uuid).label("customer_id")
            ),
            (
                targets.c.external_customer_id
                if by_external_id
                else literal(None, type_=String).label("external_customer_id")
            ),
            *totals.c,
        ).select_from(targets.join(totals, true()))
        if by_external_id:
            statement = statement.where(targets.c.external_customer_id.is_not(None))
        return statement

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

    async def insert_all(self, buckets: Sequence[dict[str, Any]]) -> None:
        if not buckets:
            return
        await self.session.execute(insert(ReducerBucket), buckets)

    async def update_all(self, updates: Sequence[BucketUpdate]) -> None:
        """Updates each bucket's statistics in batched single-statement updates,
        preserving unchanged `hashes` and `last` TOAST values."""
        if not updates:
            return
        now = utc_now()
        for offset in range(0, len(updates), _UPDATE_BATCH_SIZE):
            batch = updates[offset : offset + _UPDATE_BATCH_SIZE]
            updated = values(
                column("id", Uuid),
                column("count", BigInteger),
                column("sum", Numeric),
                column("min", Numeric),
                column("max", Numeric),
                column("hashes", ARRAY(Uuid)),
                column("hashes_changed", Boolean),
                column("last", JSONB(none_as_null=True)),
                column("last_at", TIMESTAMP(timezone=True)),
                column("last_changed", Boolean),
                name="updated",
            ).data(
                [
                    (
                        u.bucket.id,
                        u.count,
                        u.sum,
                        u.min,
                        u.max,
                        u.hashes,
                        u.hashes_changed,
                        u.last,
                        u.last_at,
                        u.last_changed,
                    )
                    for u in batch
                ]
            )
            await self.session.execute(
                update(ReducerBucket)
                .where(ReducerBucket.id == updated.c.id)
                .values(
                    count=updated.c.count,
                    sum=updated.c.sum,
                    min=cast(updated.c.min, Numeric),
                    max=cast(updated.c.max, Numeric),
                    hashes=case(
                        (updated.c.hashes_changed, cast(updated.c.hashes, ARRAY(Uuid))),
                        else_=ReducerBucket.hashes,
                    ),
                    last=case(
                        (updated.c.last_changed, cast(updated.c.last, JSONB)),
                        else_=ReducerBucket.last,
                    ),
                    last_at=cast(updated.c.last_at, TIMESTAMP(timezone=True)),
                    modified_at=now,
                )
                .execution_options(synchronize_session=False)
            )
        for u in updates:
            set_committed_value(u.bucket, "count", u.count)
            set_committed_value(u.bucket, "sum", u.sum)
            set_committed_value(u.bucket, "min", u.min)
            set_committed_value(u.bucket, "max", u.max)
            if u.hashes_changed:
                set_committed_value(u.bucket, "hashes", u.hashes)
            if u.last_changed:
                set_committed_value(u.bucket, "last", u.last)
            set_committed_value(u.bucket, "last_at", u.last_at)
            set_committed_value(u.bucket, "modified_at", now)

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
        if given, and returns how many. `sealed_at` is advanced past any event
        already stored for the identities with a later `ingested_at` so no
        included event is recounted."""
        open_ids = self._get_open_ids_for_update_statement(
            reducer, identities, until=until, since=since
        )
        future_ingested = [
            select(func.max(model.ingested_at))
            .where(
                model.organization_id == reducer.organization_id,
                _is_customer(model, customer_id, external_customer_id),
                model.ingested_at > sealed_at,
                model.timestamp < until,
            )
            .scalar_subquery()
            for customer_id, external_customer_id in identities
            for model in (Event, StagedEvent)
        ]
        effective_sealed_at = func.greatest(
            sealed_at,
            *(func.coalesce(branch, sealed_at) for branch in future_ingested),
        )
        result = await self.session.execute(
            update(ReducerBucket)
            .where(ReducerBucket.id.in_(open_ids))
            .values(sealed_at=effective_sealed_at, modified_at=sealed_at)
            .returning(ReducerBucket.id)
        )
        return len(result.all())

    async def advance_events_ingested_at(
        self, min_sealed_at_by_event_id: Mapping[UUID, datetime]
    ) -> None:
        """Advances `ingested_at` of newly ingested closed-slot events past the
        latest `sealed_at` of their interval in batched single-statement updates."""
        if not min_sealed_at_by_event_id:
            return
        rows = [
            (event_id, sealed_at, sealed_at + timedelta(microseconds=1))
            for event_id, sealed_at in min_sealed_at_by_event_id.items()
        ]
        for offset in range(0, len(rows), _UPDATE_BATCH_SIZE):
            batch = rows[offset : offset + _UPDATE_BATCH_SIZE]
            bumped = values(
                column("id", Uuid),
                column("sealed_at", TIMESTAMP(timezone=True)),
                column("bumped", TIMESTAMP(timezone=True)),
                name="bumped",
            ).data(batch)
            for model in (StagedEvent, Event):
                await self.session.execute(
                    update(model)
                    .where(
                        model.id == bumped.c.id,
                        model.ingested_at <= bumped.c.sealed_at,
                    )
                    .values(ingested_at=bumped.c.bumped)
                    .execution_options(synchronize_session=False)
                )

    async def get_unsynced_for_seal(
        self,
        reducer: Reducer,
        identities: Sequence[tuple[UUID | None, str | None]],
        *,
        until: datetime,
        since: datetime | None = None,
    ) -> Sequence[ReducerBucket]:
        """Locks the buckets `mark_as_sealed` would seal, in the same order, and
        returns those sync never recomputed."""
        open_ids = self._get_open_ids_for_update_statement(
            reducer, identities, until=until, since=since
        )
        return await self.get_all(
            self.get_base_statement()
            .where(
                ReducerBucket.id.in_(open_ids),
                ReducerBucket.synced_at.is_(None),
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
    ) -> dict[UUID, UsageSummary]:
        """Usage summary of the stored and staged events of the first-generation
        buckets `get_unsynced_for_seal` returns, keyed by bucket id."""
        open_ids = self._get_open_ids_for_update_statement(
            reducer, identities, until=until, since=since
        )
        matched = union_all(
            *(
                select(
                    ReducerBucket.id.label("group_key"),
                    *_event_columns(model, reducer.aggregation),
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
                for customer_id, external_customer_id in identities
                for model in (Event, StagedEvent)
            )
        ).subquery("unsynced_events")
        statement = _aggregate_matched_events(
            reducer.aggregation, matched, matched.c.group_key
        )
        return {
            row["group_key"]: _summary_from_row(row)
            for row in (await self.session.execute(statement)).mappings()
        }

    async def aggregate_unsynced_later_generations_for_seal(
        self,
        reducer: Reducer,
        identities: Sequence[tuple[UUID | None, str | None]],
        bucket_ids: Sequence[UUID],
    ) -> dict[UUID, UsageSummary]:
        """Usage summary of the stored and staged events of unsynced
        `generation > 1` buckets being sealed, bounded by the latest sealed
        generation of each bucket start."""
        if not bucket_ids:
            return {}
        sealed_bucket = aliased(ReducerBucket)
        bucket_ids_param = bindparam("bucket_ids", bucket_ids, type_=ARRAY(Uuid()))
        watermarks = union_all(
            *(
                select(
                    ReducerBucket.id.label("bucket_id"),
                    ReducerBucket.bucket_start.label("bucket_start"),
                    ReducerBucket.bucket_end.label("bucket_end"),
                    ReducerBucket.customer_id.label("customer_id"),
                    ReducerBucket.external_customer_id.label("external_customer_id"),
                    func.max(sealed_bucket.sealed_at).label("latest_sealed_at"),
                )
                .outerjoin(
                    sealed_bucket,
                    and_(
                        sealed_bucket.organization_id == reducer.organization_id,
                        sealed_bucket.reducer_id == reducer.id,
                        sealed_bucket.bucket_start == ReducerBucket.bucket_start,
                        _is_customer(sealed_bucket, customer_id, external_customer_id),
                        sealed_bucket.sealed_at.is_not(None),
                    ),
                )
                .where(
                    ReducerBucket.id == any_(bucket_ids_param),
                    _is_customer(ReducerBucket, customer_id, external_customer_id),
                )
                .group_by(ReducerBucket.id)
                for customer_id, external_customer_id in identities
            )
        ).cte("sealed_watermarks")
        matched = union_all(
            *(
                select(
                    watermarks.c.bucket_id.label("group_key"),
                    *_event_columns(model, reducer.aggregation),
                )
                .join(
                    model,
                    and_(
                        *_event_clauses(
                            model,
                            reducer,
                            watermarks.c.bucket_start,
                            watermarks.c.bucket_end,
                        ),
                        or_(
                            watermarks.c.latest_sealed_at.is_(None),
                            model.ingested_at > watermarks.c.latest_sealed_at,
                        ),
                        _is_customer(model, customer_id, external_customer_id),
                    ),
                )
                .where(
                    watermarks.c.customer_id == customer_id,
                    watermarks.c.external_customer_id == external_customer_id,
                )
                for customer_id, external_customer_id in identities
                for model in (Event, StagedEvent)
            )
        ).subquery("unsynced_later_events")
        statement = _aggregate_matched_events(
            reducer.aggregation, matched, matched.c.group_key
        )
        return {
            row["group_key"]: _summary_from_row(row)
            for row in (await self.session.execute(statement)).mappings()
        }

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
        mode = get_strategy(reducer.aggregation).mode
        statement = _bucket_summary_select(
            mode,
            clauses,
            func.coalesce(
                func.array_agg(ReducerBucket.id), literal_column("'{}'::uuid[]")
            ).label("bucket_ids"),
        )
        row = (await self.session.execute(statement)).mappings().one()
        return list(row["bucket_ids"]), _summary_from_row(row)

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
        mode = get_strategy(reducer.aggregation).mode
        statement = _bucket_summary_select(mode, clauses)
        row = (await self.session.execute(statement)).mappings().one()
        return _summary_from_row(row)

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

    async def get_reducer_ids_with_buckets(
        self,
        organization_id: UUID,
        reducer_ids: Sequence[UUID],
        identities: Sequence[CustomerIdentity],
    ) -> set[UUID]:
        """The subset of `reducer_ids` that have at least one bucket for any of
        `identities`."""
        if not reducer_ids or not identities:
            return set()
        reducer_ids_param = bindparam(
            "reducer_ids", list(reducer_ids), type_=ARRAY(Uuid)
        )
        r = (
            func.unnest(reducer_ids_param)
            .table_valued(column("reducer_id", Uuid))
            .render_derived("r")
        )
        branches = [
            select(r.c.reducer_id)
            .select_from(r)
            .where(
                exists()
                .where(
                    ReducerBucket.organization_id == organization_id,
                    ReducerBucket.reducer_id == r.c.reducer_id,
                    _is_customer(ReducerBucket, customer_id, external_customer_id),
                )
                .correlate(r)
            )
            for customer_id, external_customer_id in identities
        ]
        statement = branches[0] if len(branches) == 1 else union(*branches)
        return set((await self.session.scalars(statement)).all())

    async def get_meter_quantities(
        self,
        reducer: Reducer | None,
        *,
        start_timestamp: datetime,
        end_timestamp: datetime,
        interval: TimeInterval,
        timezone: ZoneInfo,
        identities: Sequence[CustomerIdentity] | None = None,
        hot_buckets: Sequence[HotBucket] = (),
        cold_before: datetime | None = None,
        customer_aggregation_function: SQLAggregationFunction | None = None,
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
        period_metrics, total_expr = self._build_period_and_total_metrics(
            reducer,
            buckets,
            interval=interval,
            customer_aggregation_function=customer_aggregation_function,
        )

        statement = (
            select(
                ts.label("timestamp"),
                func.coalesce(period_metrics.c.quantity, 0).label("quantity"),
                total_expr.label("total"),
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
        hot_buckets: Sequence[HotBucket],
        cold_before: datetime | None,
    ) -> CTE:
        mode = get_strategy(reducer.aggregation).mode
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

        base_cold_cols = (
            ReducerBucket.bucket_start,
            ReducerBucket.customer_id,
            ReducerBucket.external_customer_id,
        )

        match mode:
            case AggregationMode.numeric:
                cold_cols: tuple[Any, ...] = (
                    *base_cold_cols,
                    ReducerBucket.count,
                    ReducerBucket.sum,
                    ReducerBucket.min,
                    ReducerBucket.max,
                )
                hot_records: list[dict[str, Any]] = [
                    {
                        "bucket_start": bucket_start.isoformat(),
                        "customer_id": str(cid) if cid is not None else None,
                        "external_customer_id": ext_id,
                        "count": summary.count,
                        "sum": str(summary.total),
                        "min": (
                            str(summary.minimum)
                            if summary.minimum is not None
                            else None
                        ),
                        "max": (
                            str(summary.maximum)
                            if summary.maximum is not None
                            else None
                        ),
                    }
                    for bucket_start, cid, ext_id, summary in hot_buckets
                ]
            case AggregationMode.unique:
                cold_cols = (
                    *base_cold_cols,
                    ReducerBucket.hashes,
                )
                hot_records = [
                    {
                        "bucket_start": bucket_start.isoformat(),
                        "customer_id": str(cid) if cid is not None else None,
                        "external_customer_id": ext_id,
                        "hashes": [str(h) for h in summary.unique_hashes],
                    }
                    for bucket_start, cid, ext_id, summary in hot_buckets
                ]
            case AggregationMode.last:
                cold_clauses.append(ReducerBucket.last_at.is_not(None))
                last_value = case(
                    (
                        func.jsonb_typeof(ReducerBucket.last) == "number",
                        cast(ReducerBucket.last, Numeric),
                    ),
                    else_=None,
                ).label("last")
                cold_cols = (
                    *base_cold_cols,
                    last_value,
                    ReducerBucket.last_at,
                )
                hot_records = [
                    {
                        "bucket_start": bucket_start.isoformat(),
                        "customer_id": str(cid) if cid is not None else None,
                        "external_customer_id": ext_id,
                        "last": str(LAST_STRATEGY.finalize(summary)),
                        "last_at": summary.last_at.isoformat(),
                    }
                    for bucket_start, cid, ext_id, summary in hot_buckets
                    if summary.last_at is not None
                ]
            case _:
                assert_never(mode)

        cold_select = select(*cold_cols).where(*cold_clauses)
        if not hot_records:
            return cold_select.cte("buckets")

        hot_table = (
            func.jsonb_to_recordset(bindparam("hot_buckets", hot_records, type_=JSONB))
            .table_valued(*(column(col.name, col.type) for col in cold_cols))
            .render_derived("hot_buckets", with_types=True)
        )
        hot_select = select(*hot_table.c).where(
            hot_table.c.bucket_start >= range_start,
            hot_table.c.bucket_start < range_end,
        )
        return union_all(cold_select, hot_select).cte("buckets")

    def _build_period_and_total_metrics(
        self,
        reducer: Reducer,
        buckets: CTE,
        *,
        interval: TimeInterval,
        customer_aggregation_function: SQLAggregationFunction | None,
    ) -> tuple[CTE, ColumnElement[Any]]:
        period_expr = interval.sql_date_trunc(buckets.c.bucket_start)
        customer_join = and_(
            buckets.c.customer_id.is_(None),
            Customer.organization_id == reducer.organization_id,
            Customer.external_id == buckets.c.external_customer_id,
        )
        resolved_customer_expr = func.coalesce(
            cast(func.coalesce(buckets.c.customer_id, Customer.id), String),
            buckets.c.external_customer_id,
        )

        def _aggregate_buckets(
            *, by_period: bool = False, by_customer: bool = False
        ) -> Select[Any]:
            source: Any = (
                buckets.outerjoin(Customer, customer_join) if by_customer else buckets
            )
            groups: list[tuple[ColumnElement[Any], str]] = []
            if by_period:
                groups.append((period_expr, "period"))
            if by_customer:
                groups.append((resolved_customer_expr, "customer"))
            select_groups = [expr.label(name) for expr, name in groups]
            group_exprs = [expr for expr, _ in groups]
            aggregation = reducer.aggregation
            match aggregation:
                case CountAggregation() | PropertyAggregation():
                    stmt = select(
                        *select_groups,
                        _numeric_quantity_column(aggregation, buckets).label(
                            "quantity"
                        ),
                    ).select_from(source)
                    return stmt.group_by(*group_exprs) if group_exprs else stmt
                case UniqueAggregation():
                    unnested = (
                        func.unnest(buckets.c.hashes)
                        .table_valued(column("hash", Uuid))
                        .render_derived("u")
                        .lateral()
                    )
                    stmt = (
                        select(
                            *select_groups,
                            func.count(distinct(unnested.c.hash)).label("quantity"),
                        )
                        .select_from(source.join(unnested, true()))
                        .where(unnested.c.hash.is_not(None))
                    )
                    return stmt.group_by(*group_exprs) if group_exprs else stmt
                case LastAggregation():
                    latest_order = (
                        buckets.c.last_at.desc(),
                        buckets.c.last.desc().nulls_last(),
                    )
                    quantity_col = func.coalesce(buckets.c.last, 0).label("quantity")
                    if group_exprs:
                        return (
                            select(*select_groups, quantity_col)
                            .select_from(source)
                            .ext(distinct_on(*group_exprs))
                            .order_by(*group_exprs, *latest_order)
                        )
                    return (
                        select(quantity_col)
                        .select_from(source)
                        .order_by(*latest_order)
                        .limit(1)
                    )
                case _:
                    assert_never(aggregation)

        if customer_aggregation_function is None:
            period_metrics = _aggregate_buckets(by_period=True).cte("period_metrics")
            total_expr = func.coalesce(_aggregate_buckets().scalar_subquery(), 0)
            return period_metrics, total_expr

        per_period = _aggregate_buckets(by_period=True, by_customer=True).cte(
            "per_period_customer"
        )
        period_metrics = (
            select(
                per_period.c.period,
                get_sql_function(
                    customer_aggregation_function, per_period.c.quantity
                ).label("quantity"),
            )
            .group_by(per_period.c.period)
            .cte("period_metrics")
        )
        per_customer = _aggregate_buckets(by_customer=True).cte("per_customer")
        total_expr = func.coalesce(
            select(
                get_sql_function(customer_aggregation_function, per_customer.c.quantity)
            ).scalar_subquery(),
            0,
        )
        return period_metrics, total_expr


def _numeric_quantity_column(
    aggregation: CountAggregation | PropertyAggregation, buckets: CTE
) -> ColumnElement[Any]:
    match aggregation.func:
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
        case _:
            assert_never(aggregation.func)
