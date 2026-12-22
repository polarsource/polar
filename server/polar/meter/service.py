import builtins
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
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
)
from sqlalchemy.exc import MultipleResultsFound
from sqlalchemy.orm import joinedload, with_polymorphic
from sqlalchemy.sql.elements import OrderByList

from polar.auth.models import Agent, AuthSubject, Organization, User
from polar.auth.permission import OrganizationPermission
from polar.authz.service import (
    assert_organization_permission,
    assert_resource_permission,
    get_accessible_org_ids,
)
from polar.catalog.copy import omitted_columns
from polar.catalog.repository import CatalogRepository
from polar.catalog.service import catalog as catalog_service
from polar.config import settings
from polar.customer.repository import CustomerRepository
from polar.declarative_config.guard import (
    DeclarativeConfigManaged,
    assert_catalog_editable,
)
from polar.event.repository import EventRepository
from polar.event.tinybird_repository import TinybirdEventRepository
from polar.exceptions import (
    BadRequest,
    PolarError,
    PolarRequestValidationError,
    ValidationError,
)
from polar.kit.concurrency import create_task_group
from polar.kit.external_id import require_external_id
from polar.kit.metadata import MetadataQuery, apply_metadata_clause, get_metadata_clause
from polar.kit.pagination import PaginationParams
from polar.kit.sorting import Sorting
from polar.kit.time_queries import TimeInterval, get_timestamp_series_cte
from polar.meter.aggregation import (
    AggregationFunction,
    LastAggregation,
    SQLAggregation,
    SQLAggregationFunction,
    get_sql_function,
)
from polar.models import (
    Benefit,
    Customer,
    Event,
    Meter,
    Platform,
    Product,
    ProductPrice,
    ProductPriceMeteredTiers,
    ProductPriceMeteredUnit,
)
from polar.models.catalog import CatalogStatus
from polar.organization.repository import OrganizationRepository
from polar.organization.resolver import get_payload_organization
from polar.postgres import AsyncReadSession, AsyncSession
from polar.reducer.service import reducer as reducer_service
from polar.worker import enqueue_job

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


def _assert_draft_update(meter: Meter, meter_update: MeterUpdate) -> None:
    """Reject what an update can't do to a meter in a versioned catalog."""
    if meter_update.is_archived is True and meter_update.model_dump(
        exclude_unset=True, exclude={"is_archived"}
    ):
        raise PolarRequestValidationError(
            [
                {
                    "type": "value_error",
                    "loc": ("body", "is_archived"),
                    "msg": "A meter can't be changed and archived in the same "
                    "request when catalog versioning is enabled.",
                    "input": True,
                }
            ]
        )
    if (
        meter_update.external_id is not MISSING
        and meter_update.external_id != meter.external_id
    ):
        raise PolarRequestValidationError(
            [
                {
                    "type": "value_error",
                    "loc": ("body", "external_id"),
                    "msg": "The external ID of a meter can't be changed when "
                    "catalog versioning is enabled.",
                    "input": meter_update.external_id,
                }
            ]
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
        in_draft = organization.is_catalog_versioning_enabled
        if in_draft:
            require_external_id(meter_create.external_id)
            await CatalogRepository.from_session(session).lock(organization.id)

        live: Meter | None = None
        if meter_create.external_id is not MISSING:
            if in_draft:
                await catalog_service.assert_no_draft_version(
                    session, organization, Meter, meter_create.external_id
                )
            repository = MeterRepository.from_session(session)
            live = await repository.get_by_external_id_and_organization(
                meter_create.external_id, organization.id
            )
        if live is not None and not in_draft:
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

        meter = await self.create_for_organization(
            session, organization, meter_create, live=live, draft=in_draft
        )
        if in_draft:
            await catalog_service.add_to_draft(session, organization, meter)
        return meter

    async def create_for_organization(
        self,
        session: AsyncSession,
        organization: Organization,
        meter_create: MeterCreateBase,
        *,
        live: Meter | None = None,
        draft: bool = False,
    ) -> Meter:
        """Create a meter, or the next version of `live`, which keeps its values
        for the fields `meter_create` leaves out. A draft's meter isn't current
        and matches no events until `activate` runs when the draft is
        published."""
        if (
            not organization.is_reducer_unique_meters_enabled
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

        inherited: dict[str, Any] = {}
        if live is not None:
            # The custom label and multiplier only describe the unit they were set for.
            same_unit = (
                "unit" not in meter_create.model_fields_set
                or meter_create.unit == live.unit
            )
            inherited = omitted_columns(
                live,
                meter_create,
                exclude={
                    "organization_id",
                    *(() if same_unit else ("custom_label", "custom_multiplier")),
                },
            )

        repository = MeterRepository.from_session(session)
        meter = await repository.create(
            Meter(
                **{
                    **meter_create.model_dump(
                        by_alias=True, exclude={"filter", "aggregation"}
                    ),
                    **inherited,
                },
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
            organization = await assert_catalog_editable(session, meter.organization_id)
            if organization is not None and organization.is_catalog_versioning_enabled:
                _assert_draft_update(meter, meter_update)
                if meter_update.is_archived is True:
                    await catalog_service.remove_from_draft(
                        session, organization, meter
                    )
                    return meter
                await catalog_service.assert_draft_version(session, organization, meter)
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
        return (
            organization is not None and organization.is_reducer_unique_meters_enabled
        )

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
        customer_aggregation_function: SQLAggregationFunction | None = None,
    ) -> MeterQuantities:
        aggregation = meter.aggregation
        if isinstance(aggregation, LastAggregation):
            raise BadRequest(
                "Meters with last aggregation require API version 2027-01 or later."
            )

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
        total_agg_func: SQLAggregationFunction | None
        if aggregation.is_summable():
            total_agg_func = AggregationFunction.sum
        elif aggregation.func in (AggregationFunction.max, AggregationFunction.min):
            total_agg_func = aggregation.func
        else:
            total_agg_func = None

        if customer_aggregation_function is not None:
            daily_metrics = cte(
                select(
                    day_column.label("day"),
                    Event.resolved_customer_id.label("customer"),
                    aggregation.get_sql_column(Event).label("quantity"),
                )
                .where(and_(*event_clauses))
                .group_by(day_column, Event.resolved_customer_id)
            )
            daily_aggregated = cte(
                select(
                    daily_metrics.c.day.label("day"),
                    get_sql_function(
                        customer_aggregation_function, daily_metrics.c.quantity
                    ).label("quantity"),
                ).group_by(daily_metrics.c.day)
            )

            if total_agg_func is not None:
                total_column = func.coalesce(
                    get_sql_function(total_agg_func, daily_aggregated.c.quantity).over(
                        order_by=timestamp_column
                    ),
                    0,
                )
            else:
                # For avg/unique: compute total directly over all events via subquery
                # This is slower but necessary for correctness
                total_subquery = (
                    select(aggregation.get_sql_column(Event))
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
                    aggregation.get_sql_column(Event).label("quantity"),
                )
                .where(and_(*event_clauses))
                .group_by(day_column)
            )

            if total_agg_func is not None:
                total_column = func.coalesce(
                    get_sql_function(total_agg_func, daily_metrics.c.quantity).over(
                        order_by=timestamp_column
                    ),
                    0,
                )
            else:
                # For avg/unique: compute total directly over all events via subquery
                # This is slower but necessary for correctness
                total_subquery = (
                    select(aggregation.get_sql_column(Event))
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

    async def get_quantity(
        self,
        session: AsyncSession,
        aggregation: SQLAggregation,
        events_statement: Select[Event],
    ) -> float:
        statement = (
            events_statement.where(aggregation.get_sql_clause(Event))
            .with_only_columns(func.coalesce(aggregation.get_sql_column(Event), 0))
            .order_by(None)
        )
        return float(await session.scalar(statement) or 0)


meter = MeterService()
