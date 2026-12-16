import builtins
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import MISSING
from sqlalchemy import (
    ColumnElement,
    ColumnExpressionArgument,
    Select,
    UnaryExpression,
    and_,
    asc,
    cte,
    desc,
    func,
    or_,
    select,
    text,
    tuple_,
)
from sqlalchemy.exc import MultipleResultsFound
from sqlalchemy.orm import aliased, joinedload, with_polymorphic
from sqlalchemy.sql.elements import OrderByList

from polar.auth.models import Agent, AuthSubject, Organization, User
from polar.auth.permission import OrganizationPermission
from polar.authz.service import (
    assert_organization_permission,
    assert_resource_permission,
    get_accessible_org_ids,
)
from polar.billing_entry.repository import BillingEntryRepository
from polar.config import settings
from polar.customer.repository import CustomerRepository
from polar.declarative_config.guard import (
    DeclarativeConfigManaged,
    assert_catalog_editable,
)
from polar.event.repository import EventRepository
from polar.event.tinybird_repository import TinybirdEventRepository
from polar.exceptions import PolarError, PolarRequestValidationError, ValidationError
from polar.kit.concurrency import create_task_group
from polar.kit.metadata import MetadataQuery, apply_metadata_clause, get_metadata_clause
from polar.kit.pagination import PaginationParams
from polar.kit.sorting import Sorting
from polar.kit.time_queries import TimeInterval, get_timestamp_series_cte
from polar.kit.utils import utc_now
from polar.meter.aggregation import AggregationFunction, UniqueAggregation
from polar.models import (
    Benefit,
    BillingEntry,
    Customer,
    Event,
    Meter,
    MeterEvent,
    Platform,
    Product,
    ProductPrice,
    ProductPriceMeteredTiers,
    ProductPriceMeteredUnit,
    Reducer,
    SubscriptionProductPrice,
)
from polar.models.catalog import CatalogStatus
from polar.models.reducer import ReducerKind
from polar.organization.repository import OrganizationRepository
from polar.organization.resolver import get_payload_organization
from polar.postgres import AsyncReadSession, AsyncSession
from polar.redis import Redis
from polar.reducer import redis_store
from polar.reducer.bucket_repository import (
    CustomerIdentity,
    ReducerBucketRepository,
)
from polar.reducer.repository import ReducerRepository
from polar.reducer.service import (
    REDUCER_BUCKET_SIZE,
    get_reducer_bucket_start,
)
from polar.reducer.service import reducer as reducer_service
from polar.reducer.types import UsageSummary
from polar.subscription.repository import SubscriptionProductPriceRepository
from polar.worker import enqueue_job, make_bulk_job_delay_calculator

from .repository import MeterRepository
from .schemas import (
    MeterActivity,
    MeterCreate,
    MeterCreateBase,
    MeterQuantities,
    MeterQuantity,
    MeterUpdate,
)
from .sorting import MeterSortProperty

# Maximum number of events processed by one billing task invocation.
_BILLING_ENTRY_BATCH_SIZE = 500

METER_LOCKED_FIELDS = ("filter", "aggregation")
METER_LOCKED_FIELD_MESSAGE = (
    "This field can't be updated because the meter is already aggregating events."
)
UNIQUE_AGGREGATION_UNSUPPORTED_MESSAGE = "Unique aggregations aren't supported."


class UniqueAggregationUnsupported(PolarError):
    def __init__(self) -> None:
        super().__init__(UNIQUE_AGGREGATION_UNSUPPORTED_MESSAGE)


class AmbiguousExternalMeterID(PolarError):
    def __init__(self, external_id: str) -> None:
        self.external_id = external_id
        super().__init__(
            "Several meters across your organizations share this external ID. "
            "Use an organization-scoped token, the Polar meter ID, "
            "or a unique external ID to disambiguate.",
            409,
        )


class MeterService:
    async def list(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        *,
        organization_id: Sequence[uuid.UUID] | None = None,
        external_id: Sequence[str] | None = None,
        catalog_id: Sequence[uuid.UUID] | None = None,
        catalog_status: Sequence[CatalogStatus] | None = None,
        metadata: MetadataQuery | None = None,
        query: str | None = None,
        is_archived: bool | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[MeterSortProperty]] = (
            (MeterSortProperty.meter_name, False),
        ),
    ) -> tuple[Sequence[Meter], int]:
        repository = MeterRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        statement = repository.get_statement_by_org_ids(org_ids)
        if catalog_id is not None or catalog_status is not None:
            statement = repository.apply_catalog_filter(
                statement, org_ids, catalog_id, catalog_status
            )

        if organization_id is not None:
            statement = statement.where(Meter.organization_id.in_(organization_id))

        if external_id is not None:
            statement = statement.where(
                Meter.external_id.in_(external_id), Meter.deleted_at.is_(None)
            )

        if query is not None:
            statement = statement.where(Meter.name.ilike(f"%{query}%"))

        if is_archived is not None:
            if is_archived:
                statement = statement.where(Meter.archived_at.is_not(None))
            else:
                statement = statement.where(Meter.archived_at.is_(None))

        if metadata is not None:
            statement = apply_metadata_clause(Meter, statement, metadata)

        order_by_clauses: list[OrderByList | UnaryExpression[Any]] = []
        for criterion, is_desc in sorting:
            clause_function = desc if is_desc else asc
            if criterion == MeterSortProperty.created_at:
                order_by_clauses.append(clause_function(Meter.created_at))
            elif criterion == MeterSortProperty.meter_name:
                order_by_clauses.append(clause_function(Meter.name))
        statement = statement.order_by(*order_by_clauses)

        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def get(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        id: uuid.UUID,
    ) -> Meter | None:
        repository = MeterRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        statement = (
            repository.get_statement_by_org_ids(org_ids)
            .where(Meter.id == id)
            .options(joinedload(Meter.last_billed_event))
        )
        return await repository.get_one_or_none(statement)

    async def get_activity(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        id: Sequence[uuid.UUID],
    ) -> builtins.list[MeterActivity]:
        repository = MeterRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        meters = await repository.get_all_readable_by_ids(id, org_ids)
        tinybird_repository = TinybirdEventRepository()
        async with create_task_group() as tg:
            last_events = [
                (meter, tg.create_task(tinybird_repository.get_meter_last_event(meter)))
                for meter in meters
            ]
        activity: builtins.list[MeterActivity] = []
        for meter, task in last_events:
            event_id, at = task.return_value or (None, None)
            activity.append(
                MeterActivity(
                    meter_id=meter.id, last_event_id=event_id, last_event_at=at
                )
            )
        return activity

    async def get_external(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        external_id: str,
    ) -> Meter | None:
        repository = MeterRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        statement = (
            repository.get_statement_by_org_ids(org_ids)
            .where(Meter.external_id == external_id, Meter.is_current)
            .options(joinedload(Meter.last_billed_event))
        )
        try:
            return await repository.get_one_or_none(statement)
        except MultipleResultsFound as e:
            raise AmbiguousExternalMeterID(external_id) from e

    async def create(
        self,
        session: AsyncSession,
        meter_create: MeterCreate,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
    ) -> Meter:
        organization = await get_payload_organization(
            session, auth_subject, meter_create
        )
        await assert_organization_permission(
            session,
            auth_subject,
            organization.id,
            OrganizationPermission.products_manage,
        )
        if organization.is_config_as_code_enabled:
            raise DeclarativeConfigManaged()

        repository = MeterRepository.from_session(session)
        if (
            meter_create.external_id is not MISSING
            and await repository.get_by_external_id_and_organization(
                meter_create.external_id, organization.id
            )
        ):
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "external_id"),
                        "msg": "A meter with this external ID already exists.",
                        "input": meter_create.external_id,
                    }
                ]
            )

        return await self.create_for_organization(session, organization, meter_create)

    async def create_for_organization(
        self,
        session: AsyncSession,
        organization: Organization,
        meter_create: MeterCreateBase,
        *,
        draft: bool = False,
    ) -> Meter:
        """Create a meter. A draft's meter isn't current and matches no events
        until `activate` runs when the draft is published."""
        if (
            not organization.supports_unique_meters
            and meter_create.aggregation.func == AggregationFunction.unique
        ):
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "aggregation"),
                        "msg": UNIQUE_AGGREGATION_UNSUPPORTED_MESSAGE,
                        "input": meter_create.aggregation,
                    }
                ]
            )

        repository = MeterRepository.from_session(session)
        meter = await repository.create(
            Meter(
                **meter_create.model_dump(
                    by_alias=True, exclude={"filter", "aggregation"}
                ),
                filter=meter_create.filter,
                aggregation=meter_create.aggregation,
                organization=organization,
                is_current=not draft,
            ),
            flush=True,
        )
        if not draft:
            await self.activate(session, meter)
        return meter

    async def activate(self, session: AsyncSession, meter: Meter) -> None:
        """Start billing the meter from its latest matching event onwards."""
        await self._assert_aggregation_supported(session, meter)
        repository = MeterRepository.from_session(session)
        event_repository = EventRepository.from_session(session)
        statement = (
            event_repository.get_meter_statement(meter)
            .order_by(Event.ingested_at.desc(), Event.id.desc())
            .limit(1)
        )
        last_billed_event = await event_repository.get_one_or_none(statement)
        await repository.update(
            meter, update_dict={"last_billed_event": last_billed_event}
        )

        await reducer_service.sync_meter(session, meter)

        enqueue_job("reducer.invalidate_cache", meter.organization_id)
        enqueue_job("meter.backfill_events", meter.id)

    async def update(
        self,
        session: AsyncSession,
        meter: Meter,
        meter_update: MeterUpdate,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        *,
        declarative_config: bool = False,
    ) -> Meter:
        await assert_resource_permission(
            session, auth_subject, meter, OrganizationPermission.products_manage
        )
        if not declarative_config:
            await assert_catalog_editable(session, meter.organization_id)
        repository = MeterRepository.from_session(session)

        errors: list[ValidationError] = []
        if meter.last_billed_event is not None or await reducer_service.has_usage(
            session, meter
        ):
            for sensitive_field in METER_LOCKED_FIELDS:
                value = getattr(meter_update, sensitive_field)
                if value is not MISSING:
                    errors.append(
                        {
                            "type": "forbidden",
                            "loc": ("body", sensitive_field),
                            "msg": METER_LOCKED_FIELD_MESSAGE,
                            "input": value,
                        }
                    )

        if (
            isinstance(meter_update.external_id, str)
            and meter_update.external_id != meter.external_id
            and await repository.get_by_external_id_and_organization(
                meter_update.external_id, meter.organization_id
            )
        ):
            errors.append(
                {
                    "type": "value_error",
                    "loc": ("body", "external_id"),
                    "msg": "A meter with this external ID already exists.",
                    "input": meter_update.external_id,
                }
            )

        if (
            meter_update.aggregation is not MISSING
            and meter_update.aggregation.func == AggregationFunction.unique
            and not await self._supports_unique_meters(session, meter.organization_id)
        ):
            errors.append(
                {
                    "type": "value_error",
                    "loc": ("body", "aggregation"),
                    "msg": UNIQUE_AGGREGATION_UNSUPPORTED_MESSAGE,
                    "input": meter_update.aggregation,
                }
            )

        if errors:
            raise PolarRequestValidationError(errors)

        update_dict = meter_update.model_dump(
            by_alias=True,
            exclude_unset=True,
            exclude={"filter", "aggregation", "is_archived"},
        )
        if meter_update.filter is not MISSING:
            update_dict["filter"] = meter_update.filter
        if meter_update.aggregation is not MISSING:
            update_dict["aggregation"] = meter_update.aggregation

        # Handle archiving/unarchiving
        if meter_update.is_archived is not MISSING:
            if meter_update.is_archived:
                meter = await self.archive(session, meter)
            else:
                try:
                    meter = await self.unarchive(session, meter)
                except UniqueAggregationUnsupported as e:
                    raise PolarRequestValidationError(
                        [
                            {
                                "type": "value_error",
                                "loc": ("body", "is_archived"),
                                "msg": e.message,
                                "input": False,
                            }
                        ]
                    ) from e

        meter = await repository.update(meter, update_dict=update_dict)
        await reducer_service.sync_meter(session, meter)
        enqueue_job("reducer.invalidate_cache", meter.organization_id)
        return meter

    async def archive(self, session: AsyncSession, meter: Meter) -> Meter:
        price = with_polymorphic(
            ProductPrice, [ProductPriceMeteredUnit, ProductPriceMeteredTiers]
        )
        # Check if meter is attached to any active metered price
        active_prices = await session.scalar(
            select(func.count(price.id))
            .join(Product)
            .where(
                ~Product.is_archived,
                price.is_metered,
                price.ProductPriceMeteredUnit.meter_id == meter.id,
                ~price.is_archived,
                ~price.is_deleted,
            )
        )

        if active_prices and active_prices > 0:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "is_archived"),
                        "msg": "Cannot archive meter that is still attached to active products",
                        "input": True,
                    }
                ]
            )

        repository = MeterRepository.from_session(session)
        if await repository.has_billable_subscriptions(meter.id):
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "is_archived"),
                        "msg": "Cannot archive meter that is still used by active subscriptions",
                        "input": True,
                    }
                ]
            )

        # Check if meter is referenced by any active Benefits with meter_credit type
        active_benefits = await session.scalar(
            select(func.count(Benefit.id)).where(
                Benefit.type == "meter_credit",
                Benefit.properties["meter_id"].as_string() == str(meter.id),
                ~Benefit.is_deleted,
            )
        )

        if active_benefits and active_benefits > 0:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "is_archived"),
                        "msg": "Cannot archive meter that is still referenced by active benefits",
                        "input": True,
                    }
                ]
            )

        return await repository.update(
            meter, update_dict={"archived_at": datetime.now(UTC)}
        )

    async def _supports_unique_meters(
        self, session: AsyncSession, organization_id: uuid.UUID
    ) -> bool:
        organization = await OrganizationRepository.from_session(session).get_by_id(
            organization_id,
            include_blocked=True,
            include_deleted=True,
        )
        return organization is not None and organization.supports_unique_meters

    async def _assert_aggregation_supported(
        self, session: AsyncSession, meter: Meter
    ) -> None:
        if (
            meter.aggregation.func == AggregationFunction.unique
            and not await self._supports_unique_meters(session, meter.organization_id)
        ):
            raise UniqueAggregationUnsupported()

    async def unarchive(self, session: AsyncSession, meter: Meter) -> Meter:
        if meter.archived_at is not None:
            await self._assert_aggregation_supported(session, meter)

        repository = MeterRepository.from_session(session)
        meter = await repository.update(meter, update_dict={"archived_at": None})

        tinybird_repository = TinybirdEventRepository()
        customer_repository = CustomerRepository.from_session(session)

        (
            customer_ids,
            external_customer_ids,
        ) = await tinybird_repository.get_meter_customer_ids(meter)

        # Get all affected customers and touch their meters
        clauses = []
        if customer_ids:
            clauses.append(Customer.id.in_(customer_ids))
        if external_customer_ids:
            clauses.append(Customer.external_id.in_(external_customer_ids))

        if clauses:
            statement = customer_repository.get_base_statement().where(
                ~Customer.is_deleted, or_(*clauses)
            )
            async for customer in customer_repository.stream(statement):
                enqueue_job("customer_meter.update_customer", customer.id)

        return meter

    async def get_quantities(
        self,
        session: AsyncReadSession,
        meter: Meter,
        *,
        start_timestamp: datetime,
        end_timestamp: datetime,
        interval: TimeInterval,
        timezone: ZoneInfo,
        customer_id: Sequence[uuid.UUID] | None = None,
        external_customer_id: Sequence[str] | None = None,
        metadata: MetadataQuery | None = None,
        customer_aggregation_function: AggregationFunction | None = None,
    ) -> MeterQuantities:
        await session.execute(text(f"SET LOCAL TIME ZONE '{timezone.key}'"))
        timestamp_series = get_timestamp_series_cte(
            start_timestamp, end_timestamp, interval
        )
        timestamp_column: ColumnElement[datetime] = timestamp_series.c.timestamp

        event_clauses: list[ColumnExpressionArgument[bool]] = [
            Event.organization_id == meter.organization_id,
        ]
        event_repository = EventRepository.from_session(session)
        customer_repository = CustomerRepository.from_session(session)
        if customer_id is not None or external_customer_id is not None:
            resolved_customer_identifiers = (
                await customer_repository.resolve_customer_identifiers(
                    meter.organization_id,
                    customer_id or (),
                    external_customer_id or (),
                )
            )
            resolved_customer_ids = {
                customer_id
                for customer_id, _ in resolved_customer_identifiers
                if customer_id is not None
            }
            resolved_external_customer_ids = {
                external_customer_id
                for _, external_customer_id in resolved_customer_identifiers
                if external_customer_id is not None
            }
            event_clauses.append(
                event_repository.get_customer_filter_clause(
                    meter.organization_id,
                    resolved_customer_ids,
                    resolved_external_customer_ids,
                )
            )
        if metadata is not None:
            event_clauses.append(get_metadata_clause(Event, metadata))
        event_clauses.append(event_repository.get_meter_clause(meter))

        day_column = interval.sql_date_trunc(Event.timestamp)
        truncated_timestamp = interval.sql_date_trunc(timestamp_column)

        # Determine if we can use the optimized CTE path for the total calculation.
        # - Summable aggregations (count, sum): sum of daily values = correct total
        # - Max/Min: max/min of daily values = correct total
        # - Avg/Unique: cannot be computed from daily aggregates, need direct query
        use_optimized_total = (
            meter.aggregation.is_summable()
            or meter.aggregation.func
            in (
                AggregationFunction.max,
                AggregationFunction.min,
            )
        )

        if use_optimized_total:
            if meter.aggregation.is_summable():
                total_agg_func = AggregationFunction.sum.get_sql_function
            else:
                total_agg_func = meter.aggregation.func.get_sql_function

        if customer_aggregation_function is not None:
            daily_metrics = cte(
                select(
                    day_column.label("day"),
                    Event.resolved_customer_id.label("customer"),
                    meter.aggregation.get_sql_column(Event).label("quantity"),
                )
                .where(and_(*event_clauses))
                .group_by(day_column, Event.resolved_customer_id)
            )
            daily_aggregated = cte(
                select(
                    daily_metrics.c.day.label("day"),
                    customer_aggregation_function.get_sql_function(
                        daily_metrics.c.quantity
                    ).label("quantity"),
                ).group_by(daily_metrics.c.day)
            )

            if use_optimized_total:
                total_column = func.coalesce(
                    total_agg_func(daily_aggregated.c.quantity).over(
                        order_by=timestamp_column
                    ),
                    0,
                )
            else:
                # For avg/unique: compute total directly over all events via subquery
                # This is slower but necessary for correctness
                total_subquery = (
                    select(meter.aggregation.get_sql_column(Event))
                    .where(
                        and_(
                            *event_clauses,
                            Event.timestamp >= start_timestamp,
                            Event.timestamp <= end_timestamp,
                        )
                    )
                    .scalar_subquery()
                )
                total_column = func.coalesce(total_subquery, 0)

            statement = (
                select(
                    timestamp_column.label("timestamp"),
                    func.coalesce(daily_aggregated.c.quantity, 0).label("quantity"),
                    total_column.label("total"),
                )
                .select_from(
                    timestamp_series.join(
                        daily_aggregated,
                        onclause=daily_aggregated.c.day == truncated_timestamp,
                        isouter=True,
                    )
                )
                .order_by(timestamp_column.asc())
            )
        else:
            daily_metrics = cte(
                select(
                    day_column.label("day"),
                    meter.aggregation.get_sql_column(Event).label("quantity"),
                )
                .where(and_(*event_clauses))
                .group_by(day_column)
            )

            if use_optimized_total:
                total_column = func.coalesce(
                    total_agg_func(daily_metrics.c.quantity).over(
                        order_by=timestamp_column
                    ),
                    0,
                )
            else:
                # For avg/unique: compute total directly over all events via subquery
                # This is slower but necessary for correctness
                total_subquery = (
                    select(meter.aggregation.get_sql_column(Event))
                    .where(
                        and_(
                            *event_clauses,
                            Event.timestamp >= start_timestamp,
                            Event.timestamp <= end_timestamp,
                        )
                    )
                    .scalar_subquery()
                )
                total_column = func.coalesce(total_subquery, 0)

            statement = (
                select(
                    timestamp_column.label("timestamp"),
                    func.coalesce(daily_metrics.c.quantity, 0).label("quantity"),
                    total_column.label("total"),
                )
                .select_from(
                    timestamp_series.join(
                        daily_metrics,
                        onclause=daily_metrics.c.day == truncated_timestamp,
                        isouter=True,
                    )
                )
                .order_by(timestamp_column.asc())
            )

        total = 0.0
        quantities: list[MeterQuantity] = []
        result = await session.stream(
            statement,
            execution_options={"yield_per": settings.DATABASE_STREAM_YIELD_PER},
        )
        async for row in result:
            quantities.append(MeterQuantity.model_validate(row))
            total = row.total

        return MeterQuantities(quantities=quantities, total=total)

    async def get_quantities_from_buckets(
        self,
        session: AsyncReadSession,
        redis: Redis,
        meter: Meter,
        *,
        start_timestamp: datetime,
        end_timestamp: datetime,
        interval: TimeInterval,
        timezone: ZoneInfo,
        customer_id: Sequence[uuid.UUID] | None = None,
        external_customer_id: Sequence[str] | None = None,
        customer_aggregation_function: AggregationFunction | None = None,
    ) -> MeterQuantities:
        reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter.id, ReducerKind.usage
        )
        identities: list[CustomerIdentity] | None = None
        hot_buckets: list[
            tuple[datetime, uuid.UUID | None, str | None, UsageSummary]
        ] = []
        cold_before: datetime | None = None

        if customer_id is not None or external_customer_id is not None:
            resolved = await CustomerRepository.from_session(
                session
            ).resolve_customer_identifiers(
                meter.organization_id, customer_id or (), external_customer_id or ()
            )
            identities = [
                identity
                for cid, ext_id in resolved
                for identity in (
                    [(cid, None), (None, ext_id), (cid, ext_id)]
                    if cid is not None and ext_id is not None
                    else [(cid, ext_id)]
                )
            ]
            if reducer is not None and identities:
                current_start = get_reducer_bucket_start(utc_now())
                previous_start = current_start - REDUCER_BUCKET_SIZE
                cold_before = previous_start
                hot_buckets = await _get_hot_buckets(
                    redis, reducer, (previous_start, current_start), identities
                )

        rows, total = await ReducerBucketRepository.from_session(
            session
        ).get_meter_quantities(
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
        return MeterQuantities(
            quantities=[
                MeterQuantity(timestamp=ts, quantity=float(q)) for ts, q in rows
            ],
            total=float(total),
        )

    async def enqueue_billing(self, session: AsyncSession) -> None:
        repository = MeterRepository.from_session(session)

        last_billed_event = aliased(Event)
        has_events = (
            select(MeterEvent.event_id).where(MeterEvent.meter_id == Meter.id).exists()
        )
        has_events_after_last_billed = (
            select(MeterEvent.event_id)
            .where(
                MeterEvent.meter_id == Meter.id,
                tuple_(MeterEvent.ingested_at, MeterEvent.event_id)
                > tuple_(last_billed_event.ingested_at, last_billed_event.id),
            )
            .exists()
        )
        has_unbilled_events = or_(
            and_(last_billed_event.id.is_(None), has_events),
            has_events_after_last_billed,
        )
        base_statement = (
            repository.get_active_statement()
            .outerjoin(
                last_billed_event, last_billed_event.id == Meter.last_billed_event_id
            )
            .where(has_unbilled_events)
        )
        count_result = await session.execute(
            base_statement.with_only_columns(func.count())
        )

        total_count = count_result.scalar_one()
        calculate_delay = make_bulk_job_delay_calculator(
            total_count, max_spread_ms=180_000, allow_spill=False
        )

        statement = base_statement.order_by(Meter.created_at.asc())

        index = 0
        async for meter in repository.stream(statement):
            enqueue_job("meter.billing_entries", meter.id, delay=calculate_delay(index))
            index += 1

    async def _create_subscription_holder_billing_entry(
        self,
        session: AsyncSession,
        event: Event,
        customer: "Customer",
        subscription_product_price: SubscriptionProductPrice,
    ) -> BillingEntry:
        billing_entry_repository = BillingEntryRepository.from_session(session)
        return await billing_entry_repository.create(
            BillingEntry.from_metered_event(customer, subscription_product_price, event)
        )

    async def create_billing_entries(
        self, session: AsyncSession, meter: Meter
    ) -> Sequence[BillingEntry]:
        event_repository = EventRepository.from_session(session)
        last_billed_event = meter.last_billed_event
        page = await event_repository.get_meter_billing_page(
            meter.id,
            after_ingested_at=(
                last_billed_event.ingested_at if last_billed_event is not None else None
            ),
            after_event_id=(
                last_billed_event.id if last_billed_event is not None else None
            ),
            limit=_BILLING_ENTRY_BATCH_SIZE,
        )

        subscription_product_price_repository = (
            SubscriptionProductPriceRepository.from_session(session)
        )

        entries: list[BillingEntry] = []
        updated_subscriptions: set[uuid.UUID] = set()
        if page:
            customer_ids = {customer.id for _, customer in page if customer is not None}
            customer_price_map = (
                await subscription_product_price_repository.get_by_customers_and_meter(
                    list(customer_ids), meter.id
                )
            )

            for event, customer in page:
                if customer is None:
                    continue

                try:
                    customer_price = customer_price_map[customer.id]
                except KeyError:
                    concurrent_customer_prices = await subscription_product_price_repository.get_by_customers_and_meter(
                        [customer.id], meter.id
                    )
                    customer_price = concurrent_customer_prices[customer.id]
                    customer_price_map[customer.id] = customer_price

                if customer_price is None:
                    continue

                subscription = customer_price.subscription_product_price.subscription
                if (
                    subscription.trial_start is not None
                    and subscription.trial_end is not None
                    and subscription.trial_start
                    <= event.timestamp
                    < subscription.trial_end
                ):
                    continue

                entry = await self._create_subscription_holder_billing_entry(
                    session,
                    event,
                    subscription.customer,
                    customer_price.subscription_product_price,
                )
                entries.append(entry)
                if entry.subscription is not None:
                    updated_subscriptions.add(entry.subscription.id)

            meter.last_billed_event = page[-1][0]
            session.add(meter)

        for subscription_id in updated_subscriptions:
            enqueue_job("subscription.update_meters", subscription_id)

        if len(page) == _BILLING_ENTRY_BATCH_SIZE:
            enqueue_job("meter.billing_entries", meter.id)

        return entries

    async def get_quantity(
        self,
        session: AsyncSession,
        meter: Meter,
        events_statement: Select[Event],
    ) -> float:
        statement = (
            events_statement.where(meter.aggregation.get_sql_clause(Event))
            .with_only_columns(
                func.coalesce(meter.aggregation.get_sql_column(Event), 0)
            )
            .order_by(None)
        )
        return float(await session.scalar(statement) or 0)


_EMPTY_USAGE_SUMMARY = UsageSummary(0, Decimal(0), None, None)


async def _get_hot_buckets(
    redis: Redis,
    reducer: Reducer,
    bucket_starts: Sequence[datetime],
    identities: Sequence[CustomerIdentity],
) -> list[tuple[datetime, uuid.UUID | None, str | None, UsageSummary]]:
    if isinstance(reducer.aggregation, UniqueAggregation):
        hot_hashes = await redis_store.get_unique_bucket_hashes(
            redis, reducer.id, bucket_starts, identities
        )
        summaries = [
            UsageSummary(0, Decimal(0), None, None, frozenset(hashes))
            for hashes in hot_hashes
        ]
    else:
        hot_totals = await redis_store.get_bucket_totals(
            redis, reducer.id, reducer.aggregation.func, bucket_starts, identities
        )
        summaries = [UsageSummary(*totals) for totals in hot_totals]

    results: list[tuple[datetime, uuid.UUID | None, str | None, UsageSummary]] = []
    summaries_iter = iter(summaries)
    for bucket_start in bucket_starts:
        for customer_id, external_customer_id in identities:
            summary = next(summaries_iter)
            if summary != _EMPTY_USAGE_SUMMARY:
                results.append(
                    (bucket_start, customer_id, external_customer_id, summary)
                )
    return results


meter = MeterService()
