import math
import uuid
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import logfire
import structlog
from opentelemetry import trace
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert

from polar.auth.models import (
    AuthSubject,
    is_agent,
    is_organization,
    is_platform,
    is_user,
)
from polar.auth.permission import OrganizationPermission
from polar.authz.repository import select_accessible_org_ids
from polar.authz.service import get_accessible_org_ids
from polar.authz.types import AccessibleOrganizationID
from polar.customer.repository import CustomerRepository
from polar.customer_meter.repository import CustomerMeterRepository
from polar.event.tinybird_repository import TinybirdEventRepository
from polar.event_type.repository import EventTypeRepository
from polar.event_type.schemas import EventTypeWithStats
from polar.event_type.service import event_type_service
from polar.exceptions import (
    PolarError,
    PolarRequestValidationError,
    ValidationError,
)
from polar.integrations.tinybird.service import (
    TinybirdTimeseriesStats,
    chunk_tinybird_events,
    events_to_tinybird,
)
from polar.kit.metadata import MetadataQuery
from polar.kit.pagination import PaginationParams
from polar.kit.sorting import Sorting
from polar.kit.time_queries import TimeInterval
from polar.kit.utils import generate_uuid
from polar.logging import Logger
from polar.meter.aggregation import PropertyAggregation
from polar.meter.filter import Filter
from polar.meter.repository import MeterRepository
from polar.models import (
    Agent,
    Customer,
    Event,
    Member,
    Meter,
    MeterEvent,
    Organization,
    Platform,
    User,
)
from polar.models.event import EventSource
from polar.organization.repository import OrganizationRepository
from polar.postgres import AsyncReadSession, AsyncSession
from polar.redis import Redis
from polar.reducer.service import reducer as reducer_service
from polar.worker import enqueue_events, enqueue_job

from .repository import EventRepository
from .schemas import (
    CustomerStat,
    EventCreate,
    EventCreateCustomer,
    EventHistogram,
    EventHistogramBucket,
    EventName,
    EventsIngest,
    EventsIngestResponse,
    EventStatistics,
    ListCustomerStats,
    ListPropertyGroupStats,
    ListStatisticsTimeseries,
    ListVarianceEvents,
    PropertyGroupStat,
    StatisticsPeriod,
    VarianceEvent,
)
from .sorting import EventNamesSortProperty, EventSortProperty
from .system import SYSTEM_EVENT_LABELS, SystemEvent

log: Logger = structlog.get_logger()

HISTOGRAM_MAX_BUCKETS = 150
HISTOGRAM_STEPS_SECONDS = (
    60,
    2 * 60,
    5 * 60,
    10 * 60,
    15 * 60,
    30 * 60,
    3600,
    2 * 3600,
    3 * 3600,
    6 * 3600,
    12 * 3600,
    86400,
    2 * 86400,
    7 * 86400,
    14 * 86400,
    30 * 86400,
    90 * 86400,
)


class EventError(PolarError): ...


class EventIngestValidationError(EventError):
    def __init__(self, errors: list[ValidationError]) -> None:
        self.errors = errors
        super().__init__("Event ingest validation failed.")


class EventService:
    def __init__(self) -> None:
        self._event_type_ids: dict[tuple[uuid.UUID, str], uuid.UUID] = {}

    async def list(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        filter: Filter | None = None,
        start_timestamp: datetime | None = None,
        end_timestamp: datetime | None = None,
        organization_id: Sequence[uuid.UUID] | None = None,
        customer_id: Sequence[uuid.UUID] | None = None,
        external_customer_id: Sequence[str] | None = None,
        meter_id: uuid.UUID | None = None,
        name: Sequence[str] | None = None,
        source: Sequence[EventSource] | None = None,
        event_type_id: uuid.UUID | None = None,
        metadata: MetadataQuery | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[EventSortProperty]] = (
            (EventSortProperty.timestamp, True),
        ),
        query: str | None = None,
        parent_id: uuid.UUID | None = None,
        depth: int | None = None,
        aggregate_fields: Sequence[str] = (),
        cursor_pagination: bool = False,
    ) -> tuple[Sequence[Event], int]:
        organization_ids = await self._get_organization_ids_for_subject(
            session, auth_subject, organization_id
        )
        if not organization_ids:
            return [], 0

        (
            query_filters,
            numeric_metadata_property,
        ) = await self._resolve_tinybird_filters(
            session,
            auth_subject,
            organization_ids,
            filter=filter,
            meter_id=meter_id,
        )

        customer_repository = CustomerRepository.from_session(session)
        all_customer_ids: list[uuid.UUID] = list(customer_id or [])
        all_external_ids: list[str] = list(external_customer_id or [])
        if customer_id is not None:
            all_external_ids.extend(
                await customer_repository.get_readable_external_ids_by_ids(
                    organization_ids, customer_id
                )
            )
        if external_customer_id is not None:
            all_customer_ids.extend(
                await customer_repository.get_readable_ids_by_external_ids(
                    organization_ids, external_customer_id
                )
            )

        tinybird_repository = TinybirdEventRepository()
        descending = sorting[0][1] if sorting else True
        offset = (pagination.page - 1) * pagination.limit

        tb_ids, tb_count = await tinybird_repository.get_event_ids_and_count(
            organization_id=list(organization_ids),
            limit=pagination.limit,
            offset=offset,
            descending=descending,
            start_timestamp=start_timestamp,
            end_timestamp=end_timestamp,
            customer_id=all_customer_ids,
            external_customer_id=all_external_ids,
            name=name,
            source=source,
            event_type_id=event_type_id,
            filters=query_filters,
            metadata=metadata,
            query=query,
            numeric_metadata_property=numeric_metadata_property,
            depth=depth,
            parent_id=parent_id,
        )

        if not tb_ids:
            return [], 0

        event_uuids = [uuid.UUID(id_str) for id_str in tb_ids]
        repository = EventRepository.from_session(session)
        events = await repository.get_by_ids_with_eager(
            event_uuids, list(organization_ids)
        )

        all_aggregates = await tinybird_repository.get_batch_descendant_aggregates(
            list(organization_ids), [e.id for e in events], aggregate_fields
        )
        empty_sums = {f.replace(".", "_"): 0.0 for f in aggregate_fields}

        for event in events:
            child_count, sums = all_aggregates.get(str(event.id), (0, empty_sums))
            event.child_count = child_count  # type: ignore[attr-defined]
            if aggregate_fields:
                event_metadata = event.user_metadata or {}
                for field_path in aggregate_fields:
                    key = field_path.replace(".", "_")
                    descendant_value = sums.get(key, 0.0)
                    parts = field_path.split(".")
                    own_target = event_metadata
                    for part in parts[:-1]:
                        own_target = (
                            own_target.get(part, {})
                            if isinstance(own_target, dict)
                            else {}
                        )
                    own_value = (
                        own_target.get(parts[-1], 0)
                        if isinstance(own_target, dict)
                        else 0
                    )
                    try:
                        own_value = float(own_value)
                    except TypeError, ValueError:
                        own_value = 0.0
                    total_value = descendant_value + own_value
                    target = event_metadata
                    for part in parts[:-1]:
                        if part not in target or not isinstance(target[part], dict):
                            target[part] = {}
                        target = target[part]
                    target[parts[-1]] = round(total_value, 12)
                event.user_metadata = event_metadata
                if "_cost" in event.user_metadata:
                    cost_obj = event.user_metadata.get("_cost")
                    if cost_obj is None or cost_obj.get("amount") is None:
                        del event.user_metadata["_cost"]
                    elif "currency" not in cost_obj:
                        cost_obj["currency"] = "usd"
            session.expunge(event)

        if cursor_pagination:
            has_next_page = 1 if (offset + len(events)) < tb_count else 0
            return events, has_next_page

        return events, tb_count

    async def get(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        id: uuid.UUID,
        aggregate_fields: Sequence[str] = (),
    ) -> Event | None:
        organization_ids = await self._get_organization_ids_for_subject(
            session, auth_subject, organization_id=None
        )
        if not organization_ids:
            return None

        tinybird_repository = TinybirdEventRepository()
        if not await tinybird_repository.event_exists(list(organization_ids), id):
            return None

        repository = EventRepository.from_session(session)
        event = await repository.get_by_id_with_eager(id)
        if event is None:
            return None

        if aggregate_fields:
            child_count, sums = await tinybird_repository.get_descendant_aggregates(
                list(organization_ids), id, aggregate_fields
            )
            event.child_count = child_count  # type: ignore[attr-defined]
            metadata = event.user_metadata or {}
            for field_path in aggregate_fields:
                key = field_path.replace(".", "_")
                value = sums.get(key, 0.0)
                parts = field_path.split(".")
                target = metadata
                for part in parts[:-1]:
                    if part not in target or not isinstance(target[part], dict):
                        target[part] = {}
                    target = target[part]
                target[parts[-1]] = round(value, 12)
            event.user_metadata = metadata

            if "_cost" in event.user_metadata:
                cost_obj = event.user_metadata.get("_cost")
                if cost_obj is None or cost_obj.get("amount") is None:
                    del event.user_metadata["_cost"]
                elif "currency" not in cost_obj:
                    cost_obj["currency"] = "usd"
        else:
            event.child_count = 0  # type: ignore[attr-defined]

        session.expunge(event)
        return event

    async def list_statistics_timeseries(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        start_date: date,
        end_date: date,
        timezone: ZoneInfo,
        interval: TimeInterval,
        filter: Filter | None = None,
        organization_id: Sequence[uuid.UUID] | None = None,
        customer_id: Sequence[uuid.UUID] | None = None,
        external_customer_id: Sequence[str] | None = None,
        meter_id: uuid.UUID | None = None,
        name: Sequence[str] | None = None,
        source: Sequence[EventSource] | None = None,
        event_type_id: uuid.UUID | None = None,
        metadata: MetadataQuery | None = None,
        sorting: Sequence[Sorting[EventSortProperty]] = (
            (EventSortProperty.timestamp, True),
        ),
        query: str | None = None,
        aggregate_fields: Sequence[str] = ("_cost.amount",),
        hierarchy_stats_sorting: Sequence[tuple[str, bool]] = (("total", True),),
    ) -> ListStatisticsTimeseries:
        start_timestamp = datetime(
            start_date.year, start_date.month, start_date.day, 0, 0, 0, 0, timezone
        )
        end_timestamp = datetime(
            end_date.year, end_date.month, end_date.day, 23, 59, 59, 999999, timezone
        )

        organization_ids = await self._get_organization_ids_for_subject(
            session, auth_subject, organization_id
        )
        if not organization_ids:
            return ListStatisticsTimeseries(periods=[], totals=[])

        (
            query_filters,
            numeric_metadata_property,
        ) = await self._resolve_tinybird_filters(
            session,
            auth_subject,
            organization_ids,
            filter=filter,
            meter_id=meter_id,
        )

        customer_repository = CustomerRepository.from_session(session)
        all_customer_ids: list[uuid.UUID] = list(customer_id or [])
        all_external_ids: list[str] = list(external_customer_id or [])
        if customer_id is not None:
            all_external_ids.extend(
                await customer_repository.get_readable_external_ids_by_ids(
                    organization_ids, customer_id
                )
            )
        if external_customer_id is not None:
            all_customer_ids.extend(
                await customer_repository.get_readable_ids_by_external_ids(
                    organization_ids, external_customer_id
                )
            )

        tb_query_kwargs: dict[str, Any] = {
            "organization_id": list(organization_ids),
            "start_timestamp": start_timestamp,
            "end_timestamp": end_timestamp,
            "aggregate_fields": tuple(aggregate_fields),
            "customer_id": all_customer_ids,
            "external_customer_id": all_external_ids,
            "name": name,
            "source": source,
            "event_type_id": event_type_id,
            "filters": query_filters,
            "metadata": metadata,
            "query": query,
            "numeric_metadata_property": numeric_metadata_property,
        }

        tinybird_repository = TinybirdEventRepository()
        tb_buckets = await tinybird_repository.get_filtered_timeseries(
            interval=interval.value,
            timezone=str(timezone),
            **tb_query_kwargs,
        )
        tb_totals = await tinybird_repository.get_filtered_totals(**tb_query_kwargs)

        all_names = list({b.name for b in tb_buckets} | {b.name for b in tb_totals})
        event_type_repository = EventTypeRepository.from_session(session)
        event_types_by_name = await event_type_repository.get_by_names_and_organization(
            all_names, list(organization_ids)
        )

        def _to_decimal_dict(d: dict[str, float]) -> dict[str, Decimal]:
            return {k: Decimal(str(round(v, 12))) for k, v in d.items()}

        def _to_uuid(value: str | uuid.UUID) -> uuid.UUID:
            return value if isinstance(value, uuid.UUID) else uuid.UUID(value)

        def _row_to_stats(row: TinybirdTimeseriesStats) -> EventStatistics:
            org_id = _to_uuid(row.organization_id)
            et = event_types_by_name.get((org_id, row.name))
            return EventStatistics(
                name=row.name,
                label=et.label if et else row.name,
                event_type_id=et.id if et else uuid.UUID(int=0),
                occurrences=row.occurrences,
                customers=row.customers,
                totals=_to_decimal_dict(row.totals),
                averages=_to_decimal_dict(row.averages),
                p10=_to_decimal_dict(row.p10),
                p90=_to_decimal_dict(row.p90),
                p99=_to_decimal_dict(row.p99),
            )

        zero_values: dict[str, Decimal] = {
            f.replace(".", "_"): Decimal(0) for f in aggregate_fields
        }

        def _sort_stats(stats: list[EventStatistics]) -> list[EventStatistics]:
            for criterion, is_desc in reversed(hierarchy_stats_sorting):
                sort_key = self._get_stats_sort_key(criterion, aggregate_fields)
                stats.sort(key=sort_key, reverse=is_desc)
            return stats

        repository = EventRepository.from_session(session)
        timestamps = await repository.get_timestamp_series(
            start_timestamp, end_timestamp, interval, timezone
        )

        type _EventKey = tuple[str, str]  # (organization_id, name)

        buckets_by_ts: dict[datetime, list[TinybirdTimeseriesStats]] = {}
        all_event_keys: set[_EventKey] = set()
        for bucket in tb_buckets:
            buckets_by_ts.setdefault(bucket.bucket, []).append(bucket)
            all_event_keys.add((bucket.organization_id, bucket.name))

        periods = []
        for i, period_start in enumerate(timestamps):
            period_end = timestamps[i + 1] if i + 1 < len(timestamps) else end_timestamp

            period_buckets = buckets_by_ts.get(period_start, [])
            stats_by_key: dict[_EventKey, EventStatistics] = {
                (b.organization_id, b.name): _row_to_stats(b) for b in period_buckets
            }

            complete_stats: list[EventStatistics] = []
            for event_key in all_event_keys:
                if event_key in stats_by_key:
                    complete_stats.append(stats_by_key[event_key])
                else:
                    org_id = _to_uuid(event_key[0])
                    event_name = event_key[1]
                    et = event_types_by_name.get((org_id, event_name))
                    complete_stats.append(
                        EventStatistics(
                            name=event_name,
                            label=et.label if et else event_name,
                            event_type_id=et.id if et else uuid.UUID(int=0),
                            occurrences=0,
                            customers=0,
                            totals=zero_values,
                            averages=zero_values,
                            p10=zero_values,
                            p90=zero_values,
                            p99=zero_values,
                        )
                    )

            periods.append(
                StatisticsPeriod(
                    timestamp=period_start,
                    period_start=period_start,
                    period_end=period_end,
                    stats=_sort_stats(complete_stats),
                )
            )

        totals = _sort_stats([_row_to_stats(b) for b in tb_totals])

        return ListStatisticsTimeseries(periods=periods, totals=totals)

    async def list_event_type_stats(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        filter: Filter | None = None,
        start_timestamp: datetime | None = None,
        end_timestamp: datetime | None = None,
        organization_id: Sequence[uuid.UUID] | None = None,
        customer_id: Sequence[uuid.UUID] | None = None,
        external_customer_id: Sequence[str] | None = None,
        source: Sequence[EventSource] | None = None,
        metadata: MetadataQuery | None = None,
        query: str | None = None,
    ) -> Sequence[EventTypeWithStats]:
        organization_ids = await self._get_organization_ids_for_subject(
            session, auth_subject, organization_id
        )
        if not organization_ids:
            return []

        (
            query_filters,
            _,
        ) = await self._resolve_tinybird_filters(
            session, auth_subject, organization_ids, filter=filter
        )

        all_customer_ids, all_external_ids = await self._expand_customer_ids(
            session, organization_ids, customer_id, external_customer_id
        )

        stats = await TinybirdEventRepository().get_filtered_event_type_stats(
            organization_id=list(organization_ids),
            start_timestamp=start_timestamp,
            end_timestamp=end_timestamp,
            customer_id=all_customer_ids,
            external_customer_id=all_external_ids,
            source=source,
            filters=query_filters,
            metadata=metadata,
            query=query,
        )
        return await event_type_service.build_with_stats(session, stats)

    async def get_histogram(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        start_timestamp: datetime,
        end_timestamp: datetime,
        filter: Filter | None = None,
        organization_id: Sequence[uuid.UUID] | None = None,
        customer_id: Sequence[uuid.UUID] | None = None,
        external_customer_id: Sequence[str] | None = None,
        name: Sequence[str] | None = None,
        source: Sequence[EventSource] | None = None,
        metadata: MetadataQuery | None = None,
        query: str | None = None,
        meter_id: uuid.UUID | None = None,
    ) -> EventHistogram:
        span = (end_timestamp - start_timestamp).total_seconds()
        step = next(
            (
                step
                for step in HISTOGRAM_STEPS_SECONDS
                if math.ceil(span / step) <= HISTOGRAM_MAX_BUCKETS
            ),
            HISTOGRAM_STEPS_SECONDS[-1],
        )

        counts: dict[int, int] = {}
        organization_ids = await self._get_organization_ids_for_subject(
            session, auth_subject, organization_id
        )
        if organization_ids:
            (
                query_filters,
                _,
            ) = await self._resolve_tinybird_filters(
                session,
                auth_subject,
                organization_ids,
                filter=filter,
                meter_id=meter_id,
            )
            all_customer_ids, all_external_ids = await self._expand_customer_ids(
                session, organization_ids, customer_id, external_customer_id
            )
            counts = await TinybirdEventRepository().get_filtered_bucket_counts(
                organization_id=list(organization_ids),
                start_timestamp=start_timestamp,
                end_timestamp=end_timestamp,
                step_seconds=step,
                customer_id=all_customer_ids,
                external_customer_id=all_external_ids,
                name=name,
                source=source,
                filters=query_filters,
                metadata=metadata,
                query=query,
            )

        buckets: list[EventHistogramBucket] = []
        for index in range(max(1, math.ceil(span / step))):
            bucket_start = start_timestamp + timedelta(seconds=index * step)
            buckets.append(
                EventHistogramBucket(
                    start=bucket_start,
                    end=min(end_timestamp, bucket_start + timedelta(seconds=step)),
                    count=counts.get(index, 0),
                )
            )
        return EventHistogram(interval_seconds=step, buckets=buckets)

    async def _expand_customer_ids(
        self,
        session: AsyncReadSession,
        organization_ids: set[AccessibleOrganizationID],
        customer_id: Sequence[uuid.UUID] | None,
        external_customer_id: Sequence[str] | None,
    ) -> tuple[Sequence[uuid.UUID], Sequence[str]]:
        customer_repository = CustomerRepository.from_session(session)
        customer_ids: list[uuid.UUID] = [*(customer_id or [])]
        external_ids: list[str] = [*(external_customer_id or [])]
        if customer_id is not None:
            external_ids.extend(
                await customer_repository.get_readable_external_ids_by_ids(
                    organization_ids, customer_id
                )
            )
        if external_customer_id is not None:
            customer_ids.extend(
                await customer_repository.get_readable_ids_by_external_ids(
                    organization_ids, external_customer_id
                )
            )
        return customer_ids, external_ids

    async def list_property_group_stats(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        property: str,
        start_date: date,
        end_date: date,
        timezone: ZoneInfo,
        organization_id: Sequence[uuid.UUID] | None = None,
        customer_id: Sequence[uuid.UUID] | None = None,
        external_customer_id: Sequence[str] | None = None,
        aggregate_fields: Sequence[str] = ("_cost.amount",),
        limit: int = 200,
    ) -> ListPropertyGroupStats:
        start_timestamp = datetime(
            start_date.year, start_date.month, start_date.day, 0, 0, 0, 0, timezone
        )
        end_timestamp = datetime(
            end_date.year, end_date.month, end_date.day, 23, 59, 59, 999999, timezone
        )

        organization_ids = await self._get_organization_ids_for_subject(
            session, auth_subject, organization_id
        )
        if not organization_ids:
            return ListPropertyGroupStats(items=[])
        customer_repository = CustomerRepository.from_session(session)
        all_customer_ids: list[uuid.UUID] = list(customer_id or [])
        all_external_ids: list[str] = list(external_customer_id or [])
        if customer_id is not None:
            all_external_ids.extend(
                await customer_repository.get_readable_external_ids_by_ids(
                    organization_ids, customer_id
                )
            )
        if external_customer_id is not None:
            all_customer_ids.extend(
                await customer_repository.get_readable_ids_by_external_ids(
                    organization_ids, external_customer_id
                )
            )

        tinybird_event_repository = TinybirdEventRepository()
        rows = await tinybird_event_repository.get_property_group_stats(
            organization_id=list(organization_ids),
            property=property,
            aggregate_fields=tuple(aggregate_fields),
            start_timestamp=start_timestamp,
            end_timestamp=end_timestamp,
            customer_id=all_customer_ids,
            external_customer_id=all_external_ids,
            limit=limit,
        )

        items = [
            PropertyGroupStat(
                value=row.value,
                occurrences=row.occurrences,
                customers=row.customers,
                totals={k: Decimal(str(v)) for k, v in row.totals.items()},
            )
            for row in rows
        ]
        return ListPropertyGroupStats(items=items)

    async def list_customer_stats(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        start_date: date,
        end_date: date,
        timezone: ZoneInfo,
        organization_id: Sequence[uuid.UUID] | None = None,
        customer_id: Sequence[uuid.UUID] | None = None,
        external_customer_id: Sequence[str] | None = None,
        aggregate_fields: Sequence[str] = ("_cost.amount",),
        limit: int = 200,
    ) -> ListCustomerStats:
        start_timestamp = datetime(
            start_date.year, start_date.month, start_date.day, 0, 0, 0, 0, timezone
        )
        end_timestamp = datetime(
            end_date.year, end_date.month, end_date.day, 23, 59, 59, 999999, timezone
        )

        organization_ids = await self._get_organization_ids_for_subject(
            session, auth_subject, organization_id
        )
        if not organization_ids:
            return ListCustomerStats(items=[])
        customer_repository = CustomerRepository.from_session(session)
        all_customer_ids: list[uuid.UUID] = list(customer_id or [])
        all_external_ids: list[str] = list(external_customer_id or [])
        if customer_id is not None:
            all_external_ids.extend(
                await customer_repository.get_readable_external_ids_by_ids(
                    organization_ids, customer_id
                )
            )
        if external_customer_id is not None:
            all_customer_ids.extend(
                await customer_repository.get_readable_ids_by_external_ids(
                    organization_ids, external_customer_id
                )
            )

        tinybird_event_repository = TinybirdEventRepository()
        rows = await tinybird_event_repository.get_customer_stats(
            organization_id=list(organization_ids),
            aggregate_fields=tuple(aggregate_fields),
            start_timestamp=start_timestamp,
            end_timestamp=end_timestamp,
            customer_id=all_customer_ids,
            external_customer_id=all_external_ids,
            limit=limit,
        )

        # Fetch customer details for all rows that have a Polar customer_id,
        # or an external_customer_id that maps to a readable Polar customer.
        row_customer_ids = [
            uuid.UUID(row.customer_id) for row in rows if row.customer_id
        ]
        row_external_customer_ids = [
            row.external_customer_id
            for row in rows
            if row.external_customer_id and not row.customer_id
        ]
        customers_by_id: dict[uuid.UUID, Customer] = {}
        customers_by_external_id: dict[str, Customer] = {}
        if row_customer_ids or row_external_customer_ids:
            conditions = []
            if row_customer_ids:
                conditions.append(Customer.id.in_(row_customer_ids))
            if row_external_customer_ids:
                conditions.append(
                    Customer.external_id.in_(row_external_customer_ids),
                )
            customer_stmt = customer_repository.get_statement_by_org_ids(
                organization_ids
            ).where(or_(*conditions))
            found = await customer_repository.get_all(customer_stmt)
            customers_by_id = {c.id: c for c in found}
            customers_by_external_id = {
                c.external_id: c for c in found if c.external_id is not None
            }

        items = []
        for row in rows:
            customer: Customer | None = None
            if row.customer_id:
                customer = customers_by_id.get(uuid.UUID(row.customer_id))
            elif row.external_customer_id:
                customer = customers_by_external_id.get(row.external_customer_id)
            items.append(
                CustomerStat(
                    customer_id=customer.id
                    if customer
                    else (uuid.UUID(row.customer_id) if row.customer_id else None),
                    external_customer_id=row.external_customer_id,
                    name=customer.name if customer else None,
                    email=customer.email if customer else None,
                    occurrences=row.occurrences,
                    totals={
                        k: Decimal(str(round(v, 12))) for k, v in row.totals.items()
                    },
                    share=Decimal(str(round(row.share, 6))),
                )
            )
        return ListCustomerStats(items=items)

    async def list_variance_events(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        start_date: date,
        end_date: date,
        timezone: ZoneInfo,
        organization_id: Sequence[uuid.UUID] | None = None,
        customer_id: Sequence[uuid.UUID] | None = None,
        external_customer_id: Sequence[str] | None = None,
        name: Sequence[str] | None = None,
        aggregate_fields: Sequence[str] = ("_cost.amount",),
        limit: int = 100,
    ) -> ListVarianceEvents:
        start_timestamp = datetime(
            start_date.year, start_date.month, start_date.day, 0, 0, 0, 0, timezone
        )
        end_timestamp = datetime(
            end_date.year, end_date.month, end_date.day, 23, 59, 59, 999999, timezone
        )

        organization_ids = await self._get_organization_ids_for_subject(
            session, auth_subject, organization_id
        )
        if not organization_ids:
            return ListVarianceEvents(items=[])
        customer_repository = CustomerRepository.from_session(session)
        all_customer_ids: list[uuid.UUID] = list(customer_id or [])
        all_external_ids: list[str] = list(external_customer_id or [])
        if customer_id is not None:
            all_external_ids.extend(
                await customer_repository.get_readable_external_ids_by_ids(
                    organization_ids, customer_id
                )
            )
        if external_customer_id is not None:
            all_customer_ids.extend(
                await customer_repository.get_readable_ids_by_external_ids(
                    organization_ids, external_customer_id
                )
            )

        tinybird_event_repository = TinybirdEventRepository()
        rows = await tinybird_event_repository.get_variance_events(
            organization_id=list(organization_ids),
            aggregate_fields=tuple(aggregate_fields),
            start_timestamp=start_timestamp,
            end_timestamp=end_timestamp,
            customer_id=all_customer_ids,
            external_customer_id=all_external_ids,
            name=name,
            limit=limit,
        )

        items = [
            VarianceEvent(
                event_id=uuid.UUID(row.event_id),
                name=row.name,
                customer_id=uuid.UUID(row.customer_id) if row.customer_id else None,
                external_customer_id=row.external_customer_id,
                timestamp=row.timestamp,
                values={k: Decimal(str(round(v, 12))) for k, v in row.values.items()},
                averages={
                    k: Decimal(str(round(v, 12))) for k, v in row.averages.items()
                },
                p99={k: Decimal(str(round(v, 12))) for k, v in row.p99.items()},
            )
            for row in rows
        ]
        return ListVarianceEvents(items=items)

    async def list_names(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        *,
        organization_id: Sequence[uuid.UUID] | None = None,
        customer_id: Sequence[uuid.UUID] | None = None,
        external_customer_id: Sequence[str] | None = None,
        source: Sequence[EventSource] | None = None,
        query: str | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[EventNamesSortProperty]] = (
            (EventNamesSortProperty.last_seen, True),
        ),
    ) -> tuple[Sequence[EventName], int]:
        organization_ids = await self._get_organization_ids_for_subject(
            session, auth_subject, organization_id
        )
        if not organization_ids:
            return [], 0
        customer_repository = CustomerRepository.from_session(session)
        all_customer_ids: list[uuid.UUID] = list(customer_id or [])
        all_external_ids: list[str] = list(external_customer_id or [])
        if customer_id is not None:
            all_external_ids.extend(
                await customer_repository.get_readable_external_ids_by_ids(
                    organization_ids, customer_id
                )
            )
        if external_customer_id is not None:
            all_customer_ids.extend(
                await customer_repository.get_readable_ids_by_external_ids(
                    organization_ids, external_customer_id
                )
            )

        tinybird_repository = TinybirdEventRepository()

        tinybird_sorting: list[tuple[str, bool]] = []
        for criterion, is_desc in sorting:
            if criterion == EventNamesSortProperty.event_name:
                tinybird_sorting.append(("name", is_desc))
            elif criterion == EventNamesSortProperty.first_seen:
                tinybird_sorting.append(("first_seen", is_desc))
            elif criterion == EventNamesSortProperty.last_seen:
                tinybird_sorting.append(("last_seen", is_desc))
            elif criterion == EventNamesSortProperty.occurrences:
                tinybird_sorting.append(("occurrences", is_desc))

        tinybird_stats = await tinybird_repository.get_name_stats(
            organization_id=list(organization_ids),
            customer_id=all_customer_ids,
            external_customer_id=all_external_ids,
            source=source,
            query=query,
            sorting=tinybird_sorting,
        )

        total_count = len(tinybird_stats)
        start = (pagination.page - 1) * pagination.limit
        end = start + pagination.limit
        paginated_stats = tinybird_stats[start:end]

        event_type_repository = EventTypeRepository.from_session(session)
        event_types_by_name = await event_type_repository.get_by_names_and_organization(
            [name for name, *_ in paginated_stats], list(organization_ids)
        )
        labels_by_name: dict[str, set[str]] = {}
        for (_, name), event_type in event_types_by_name.items():
            labels_by_name.setdefault(name, set()).add(event_type.label)
        # Fall back to the event name when accessible orgs disagree on the label
        event_type_labels = {
            name: next(iter(labels))
            for name, labels in labels_by_name.items()
            if len(labels) == 1
        }

        def _resolve_label(name: str, event_source: EventSource) -> str:
            fallback = event_type_labels.get(name, name)
            if event_source == EventSource.system:
                return SYSTEM_EVENT_LABELS.get(name, fallback)
            return fallback

        event_names = [
            EventName(
                name=name,
                label=_resolve_label(name, event_source),
                source=event_source,
                occurrences=occurrences,
                first_seen=first_seen,
                last_seen=last_seen,
            )
            for name, event_source, occurrences, first_seen, last_seen in paginated_stats
        ]

        return event_names, total_count

    @staticmethod
    def _get_stats_sort_key(
        criterion: str, aggregate_fields: Sequence[str]
    ) -> Callable[[EventStatistics], Any]:
        if criterion == "name":
            return lambda s: s.name
        if criterion == "occurrences":
            return lambda s: s.occurrences
        agg_label = aggregate_fields[0].replace(".", "_") if aggregate_fields else ""
        field_map: dict[str, Callable[[EventStatistics], Any]] = {
            "total": lambda s: s.totals.get(agg_label, Decimal(0)),
            "average": lambda s: s.averages.get(agg_label, Decimal(0)),
            "p10": lambda s: s.p10.get(agg_label, Decimal(0)),
            "p90": lambda s: s.p90.get(agg_label, Decimal(0)),
            "p95": lambda s: s.p90.get(agg_label, Decimal(0)),
            "p99": lambda s: s.p99.get(agg_label, Decimal(0)),
        }
        return field_map.get(criterion, lambda s: 0)

    async def _resolve_tinybird_filters(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        organization_ids: set[AccessibleOrganizationID],
        *,
        filter: Filter | None = None,
        meter_id: uuid.UUID | None = None,
    ) -> tuple[Sequence[Filter], str | None]:
        query_filters: list[Filter] = []
        if filter is not None:
            query_filters.append(filter)

        numeric_metadata_property: str | None = None
        if meter_id is not None:
            meter_repository = MeterRepository.from_session(session)
            meter = await meter_repository.get_readable_by_id(
                meter_id, organization_ids
            )
            if meter is None:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "meter_id",
                            "msg": "Meter not found.",
                            "loc": ("query", "meter_id"),
                            "input": meter_id,
                        }
                    ]
                )
            query_filters.append(meter.filter)
            if isinstance(meter.aggregation, PropertyAggregation):
                prop = meter.aggregation.property
                if prop not in Event._filterable_fields:
                    numeric_metadata_property = prop

        return query_filters, numeric_metadata_property

    async def ingest(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        ingest: EventsIngest,
        *,
        redis: Redis | None = None,
    ) -> EventsIngestResponse:
        validate_organization_id = await self._get_organization_validation_function(
            session, auth_subject
        )
        customer_ids_in_batch = {
            e.customer_id for e in ingest.events if isinstance(e, EventCreateCustomer)
        }
        validate_customer_id = await self._get_customer_validation_function(
            session, auth_subject, customer_ids_in_batch
        )
        member_ids_in_batch = {
            e.member_id
            for e in ingest.events
            if isinstance(e, EventCreateCustomer) and e.member_id is not None
        }
        validate_member_id = await self._get_member_validation_function(
            session, auth_subject, member_ids_in_batch
        )

        valid_events: list[tuple[EventCreate, uuid.UUID]] = []
        errors: list[ValidationError] = []
        for index, event_create in enumerate(ingest.events):
            try:
                organization_id = validate_organization_id(
                    index, event_create.organization_id
                )
                if isinstance(event_create, EventCreateCustomer):
                    validate_customer_id(
                        index, event_create.customer_id, organization_id
                    )
                    if event_create.member_id is not None:
                        validate_member_id(
                            index, event_create.member_id, organization_id
                        )
            except EventIngestValidationError as e:
                errors.extend(e.errors)
                continue
            valid_events.append((event_create, organization_id))

        event_type_repository = EventTypeRepository.from_session(session)
        event_type_keys = {
            (organization_id, event_create.name)
            for event_create, organization_id in valid_events
        }
        event_type_ids = {
            key: self._event_type_ids[key]
            for key in event_type_keys & self._event_type_ids.keys()
        }
        uncached_keys = event_type_keys - event_type_ids.keys()
        event_types = await event_type_repository.get_by_names_and_organization(
            list({name for _, name in uncached_keys}),
            list({organization_id for organization_id, _ in uncached_keys}),
        )
        for key, event_type in event_types.items():
            self._event_type_ids[key] = event_type_ids[key] = event_type.id
        for organization_id, name in event_type_keys - event_type_ids.keys():
            event_type = await event_type_repository.get_or_create(
                name, organization_id
            )
            event_type_ids[(organization_id, name)] = event_type.id

        events: list[dict[str, Any]] = []
        for event_create, organization_id in valid_events:
            event_dict = event_create.model_dump(
                exclude={"organization_id", "parent_id"}, by_alias=True
            )
            event_dict["source"] = EventSource.user
            event_dict["organization_id"] = organization_id
            event_dict["event_type_id"] = event_type_ids[
                (organization_id, event_create.name)
            ]

            if event_create.parent_id is not None:
                event_dict["pending_parent_external_id"] = event_create.parent_id

            events.append(event_dict)

        if len(errors) > 0:
            raise PolarRequestValidationError(errors)

        if is_organization(auth_subject):
            await self._route_by_metadata_key(session, auth_subject.subject, events)

        repository = EventRepository.from_session(session)
        organization_ids = {event["organization_id"] for event in events}
        org_ids_with_reducer_billing = await self._get_org_ids_with_feature(
            session, organization_ids, "reducer_billing_enabled", auth_subject
        )
        staged_events = [
            e for e in events if e["organization_id"] in org_ids_with_reducer_billing
        ]
        direct_events = [
            e
            for e in events
            if e["organization_id"] not in org_ids_with_reducer_billing
        ]

        event_ids: list[uuid.UUID] = []
        duplicates_count = 0
        if staged_events:
            (
                staged_event_ids,
                staged_duplicates_count,
            ) = await repository.insert_staged_batch(staged_events)
            event_ids.extend(staged_event_ids)
            duplicates_count += staged_duplicates_count
        if direct_events:
            direct_event_ids, direct_duplicates_count = await repository.insert_batch(
                direct_events, render_nulls=True
            )
            event_ids.extend(direct_event_ids)
            duplicates_count += direct_duplicates_count

            # Temporarily: fetch inserted events and create meter_events
            if direct_event_ids:
                with logfire.span(
                    "create_meter_events", event_count=len(direct_event_ids)
                ):
                    inserted_events = await repository.get_all(
                        repository.get_base_statement().where(
                            Event.id.in_(direct_event_ids)
                        )
                    )
                    await self._create_meter_events(session, inserted_events)

            # Parent resolution and root_id propagation run out-of-band in the
            # `event.ingested` task — they're not needed on the request path and
            # can be slow under contention.
            enqueue_events(*direct_event_ids)

        trace.get_current_span().set_attributes(
            {"inserted_events": len(event_ids), "skipped_duplicates": duplicates_count}
        )

        # Rollup reducer buckets in redis
        if redis is not None and event_ids:
            inserted_ids = set(event_ids)
            events_by_organization: dict[uuid.UUID, list[Event]] = defaultdict(list)
            for event in events:
                if event["id"] in inserted_ids:
                    events_by_organization[event["organization_id"]].append(
                        Event(**event)
                    )
            with logfire.span(
                "rollup_reducer_buckets",
                organization_count=len(events_by_organization),
                event_count=len(inserted_ids),
            ) as span:
                bucket_count = 0
                for (
                    organization_id,
                    organization_events,
                ) in events_by_organization.items():
                    bucket_count += await reducer_service.rollup(
                        session, redis, organization_id, organization_events
                    )
                span.set_attribute("rolled_up_buckets", bucket_count)

        return EventsIngestResponse(
            inserted=len(event_ids), duplicates=duplicates_count
        )

    async def move_staged_events(self, session: AsyncSession, limit: int) -> int:
        """Move up to `limit` ingested events from `staged_events` to `events` and
        return how many were moved."""
        repository = EventRepository.from_session(session)
        moved_count, event_ids = await repository.move_staged_events(limit)
        trace.get_current_span().set_attributes(
            {"moved_events": moved_count, "inserted_events": len(event_ids)}
        )
        if event_ids:
            # Temporarily: create meter_events for the moved events
            with logfire.span("create_meter_events", event_count=len(event_ids)):
                inserted_events = await repository.get_all(
                    repository.get_base_statement().where(Event.id.in_(event_ids))
                )
                org_ids_with_reducer_billing = await self._get_org_ids_with_feature(
                    session,
                    {event.organization_id for event in inserted_events},
                    "reducer_billing_enabled",
                )
                meter_events = [
                    event
                    for event in inserted_events
                    if event.organization_id not in org_ids_with_reducer_billing
                ]
                if meter_events:
                    await self._create_meter_events(session, meter_events)

            # Parent resolution and root_id propagation run out-of-band in the
            # `event.ingested` task.
            enqueue_events(*event_ids)
        return moved_count

    async def create_event(self, session: AsyncSession, event: Event) -> Event:
        repository = EventRepository.from_session(session)
        if (
            event.source == EventSource.system
            and event.parent_id is None
            and event.root_id is None
        ):
            if event.id is None:
                event.id = generate_uuid()
            event.root_id = event.id
        event = await repository.create(event, flush=True)
        # Temporarily
        if not await self._get_org_ids_with_feature(
            session, {event.organization_id}, "reducer_billing_enabled"
        ):
            await self._create_meter_events(session, [event])
        if event.is_meter_credit:
            await reducer_service.add_credit(session, event)
        elif (
            event.source == EventSource.system and event.name == SystemEvent.meter_reset
        ):
            assert event.customer_id is not None
            customer = await CustomerRepository.from_session(session).get_by_id(
                event.customer_id
            )
            if customer is not None:
                meter_id = uuid.UUID(event.user_metadata["meter_id"])
                await reducer_service.seal_credits(
                    session, customer, meter_id, at=event.timestamp
                )
                reducer_service.enqueue_seal(customer.id, meter_id, at=event.timestamp)
                await reducer_service.enqueue_usage_change(session, customer, meter_id)

        enqueue_events(event.id)

        log.debug(
            "Event created",
            id=event.id,
            organization_id=event.organization_id,
            event_type_id=event.event_type_id,
        )
        return event

    async def _build_ancestors_batch(
        self, session: AsyncSession, event_ids: Sequence[uuid.UUID]
    ) -> Mapping[uuid.UUID, Sequence[str]]:
        repository = EventRepository.from_session(session)
        return await repository.get_ancestors_batch(event_ids)

    async def ingested(
        self, session: AsyncSession, event_ids: Sequence[uuid.UUID]
    ) -> None:
        repository = EventRepository.from_session(session)

        # Resolve parent links and propagate root_id here so it's off the
        # ingestion hot path. `resolved_ids` includes pre-existing orphan
        # events whose root_id was just set because an ancestor arrived in
        # this batch — they also need downstream processing.
        resolved_ids = await repository.resolve_pending_parents(event_ids)
        candidate_ids = {*event_ids, *resolved_ids}
        if not candidate_ids:
            return

        # Only process events whose chain is complete (root_id set). Events
        # still pending a parent stay out of Tinybird/meters until a future
        # batch resolves their root.
        statement = (
            repository.get_base_statement()
            .where(Event.id.in_(candidate_ids), Event.root_id.is_not(None))
            .options(*repository.get_eager_options())
        )
        with logfire.span("load_events", event_count=len(candidate_ids)):
            events = await repository.get_all(statement)
        if not events:
            return

        complete_ids = [event.id for event in events]
        with logfire.span("build_ancestors"):
            ancestors_by_event = await self._build_ancestors_batch(
                session, complete_ids
            )

        customers: set[Customer] = set()
        organization_ids: set[uuid.UUID] = set()
        customers_with_user_events: set[uuid.UUID] = set()
        for event in events:
            organization_ids.add(event.organization_id)
            if event.customer and not event.customer.is_deleted:
                customers.add(event.customer)
                first_user_event_at = event.customer.first_user_event_at
                if event.source == EventSource.user and (
                    first_user_event_at is None or event.timestamp < first_user_event_at
                ):
                    customers_with_user_events.add(event.customer.id)

        span = trace.get_current_span()
        span.set_attribute(
            "organization_ids", [str(org_id) for org_id in organization_ids]
        )

        # Temporarily do this sync on ingestion instead
        # await self._create_meter_events(session, events)

        with logfire.span("activate_customer_meters", customer_count=len(customers)):
            await self._activate_matching_customer_meters(
                session, repository, complete_ids, customers
            )

        for customer in customers:
            enqueue_job("customer_meter.update_customer", customer.id)

        with logfire.span("build_tinybird_events"):
            tinybird_events = events_to_tinybird(events, ancestors_by_event)
        for chunk in chunk_tinybird_events(tinybird_events):
            enqueue_job("tinybird.ingest", chunk)

        for customer_id in customers_with_user_events:
            enqueue_job("customer.resolve_first_user_event_at", customer_id)

    async def _create_meter_events(
        self, session: AsyncSession, events: Sequence[Event]
    ) -> None:
        if not events:
            return

        with logfire.span("group_events_by_org"):
            events_by_org: dict[uuid.UUID, list[Event]] = {}
            for event in events:
                events_by_org.setdefault(event.organization_id, []).append(event)

        meter_repository = MeterRepository.from_session(session)
        meter_event_rows: list[dict[str, Any]] = []

        for org_id, org_events in events_by_org.items():
            meters = await meter_repository.get_all(
                meter_repository.get_active_statement().where(
                    Meter.organization_id == org_id
                )
            )

            with logfire.span(
                "match_meters",
                org_id=str(org_id),
                event_count=len(org_events),
                meter_count=len(meters),
            ):
                for event in org_events:
                    for meter in meters:
                        if self._event_matches_meter(event, meter):
                            meter_event_rows.append(
                                {
                                    "meter_id": meter.id,
                                    "event_id": event.id,
                                    "customer_id": event.customer_id,
                                    "external_customer_id": event.external_customer_id,
                                    "organization_id": event.organization_id,
                                    "ingested_at": event.ingested_at,
                                    "timestamp": event.timestamp,
                                }
                            )

        if meter_event_rows:
            await session.execute(
                insert(MeterEvent).on_conflict_do_nothing(), meter_event_rows
            )

    def _event_matches_meter(self, event: Event, meter: Meter) -> bool:
        if (
            event.source == EventSource.system
            and event.name in (SystemEvent.meter_credited, SystemEvent.meter_reset)
            and event.user_metadata.get("meter_id") == str(meter.id)
        ):
            return True

        return meter.filter.matches(event) and meter.aggregation.matches(event)

    async def _activate_matching_customer_meters(
        self,
        session: AsyncSession,
        event_repository: EventRepository,
        event_ids: Sequence[uuid.UUID],
        customers: set[Customer],
    ) -> None:
        if not customers:
            return

        customer_meter_repository = CustomerMeterRepository.from_session(session)
        customer_ids = {c.id for c in customers}
        customer_ids_by_external_id = {
            (c.organization_id, c.external_id): c.id
            for c in customers
            if c.external_id is not None
        }
        external_ids = {external_id for _, external_id in customer_ids_by_external_id}

        meters = await customer_meter_repository.get_unactivated_meters(customer_ids)
        if not meters:
            return

        matches = await event_repository.get_meters_matching_customers(
            event_ids, meters, customer_ids, external_ids
        )
        for meter in meters:
            matched_customer_ids, matched_external_ids = matches[meter.id]
            matched = matched_customer_ids | {
                customer_ids_by_external_id[(meter.organization_id, external_id)]
                for external_id in matched_external_ids
            }
            if matched:
                await customer_meter_repository.activate(meter.id, matched)

    async def _route_by_metadata_key(
        self,
        session: AsyncSession,
        organization: Organization,
        events: Sequence[dict[str, Any]],
    ) -> None:
        key = organization.usage_routing_metadata_key
        if key is None:
            return
        targets = {
            target
            for event in events
            if isinstance(target := event["user_metadata"].get(key), str)
        }
        if not targets:
            return
        customer_repository = CustomerRepository.from_session(session)
        customers = (
            await customer_repository.get_all_by_organization_and_ids_or_external_ids(
                organization.id, [], targets
            )
        )
        routed = {customer.external_id for customer in customers}
        for event in events:
            target = event["user_metadata"].get(key)
            if target in routed:
                event["customer_id"] = None
                event["external_customer_id"] = target

    async def _get_org_ids_with_feature(
        self,
        session: AsyncSession,
        organization_ids: set[uuid.UUID],
        feature: str,
        auth_subject: AuthSubject[Platform | User | Organization | Agent] | None = None,
    ) -> set[uuid.UUID]:
        if auth_subject is not None and is_organization(auth_subject):
            organization = auth_subject.subject
            return (
                {organization.id}
                if organization.feature_settings.get(feature, False)
                else set()
            )
        if not organization_ids:
            return set()
        repository = OrganizationRepository.from_session(session)
        return await repository.get_ids_with_feature(organization_ids, feature)

    async def _get_organization_validation_function(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
    ) -> Callable[[int, uuid.UUID | None], uuid.UUID]:
        if is_organization(auth_subject):

            def _validate_organization_id_by_organization(
                index: int, organization_id: uuid.UUID | None
            ) -> uuid.UUID:
                if organization_id is not None:
                    raise EventIngestValidationError(
                        [
                            {
                                "type": "organization_token",
                                "msg": (
                                    "Setting organization_id is disallowed "
                                    "when using an organization token."
                                ),
                                "loc": ("body", "events", index, "organization_id"),
                                "input": organization_id,
                            }
                        ]
                    )
                return auth_subject.subject.id

            return _validate_organization_id_by_organization

        allowed_organizations = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.events_ingest
        )
        default_organization_id = None
        if is_agent(auth_subject):
            default_organization_id = auth_subject.subject.organization_id
        elif is_platform(auth_subject):
            default_organization_id = auth_subject.scoped_organization_id

        def _validate_organization_id_by_user(
            index: int, organization_id: uuid.UUID | None
        ) -> uuid.UUID:
            if organization_id is None:
                organization_id = default_organization_id
            if organization_id is None:
                raise EventIngestValidationError(
                    [
                        {
                            "type": "missing",
                            "msg": "organization_id is required.",
                            "loc": ("body", "events", index, "organization_id"),
                            "input": None,
                        }
                    ]
                )
            if organization_id not in allowed_organizations:
                raise EventIngestValidationError(
                    [
                        {
                            "type": "organization_id",
                            "msg": "Organization not found.",
                            "loc": ("body", "events", index, "organization_id"),
                            "input": organization_id,
                        }
                    ]
                )

            return organization_id

        return _validate_organization_id_by_user

    async def _get_customer_validation_function(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        customer_ids: set[uuid.UUID],
    ) -> Callable[[int, uuid.UUID, uuid.UUID], uuid.UUID]:
        if not customer_ids:
            allowed_customers: dict[uuid.UUID, uuid.UUID] = {}
        else:
            statement = select(Customer.id, Customer.organization_id).where(
                ~Customer.is_deleted,
                Customer.id.in_(customer_ids),
            )
            if (
                is_platform(auth_subject)
                or is_user(auth_subject)
                or is_agent(auth_subject)
            ):
                statement = statement.where(
                    Customer.organization_id.in_(
                        select_accessible_org_ids(auth_subject)
                    )
                )
            else:
                statement = statement.where(
                    Customer.organization_id == auth_subject.subject.id
                )
            result = await session.execute(statement)
            allowed_customers = {
                customer_id: organization_id
                for customer_id, organization_id in result.tuples().all()
            }

        def _validate_customer_id(
            index: int, customer_id: uuid.UUID, organization_id: uuid.UUID
        ) -> uuid.UUID:
            if allowed_customers.get(customer_id) != organization_id:
                raise EventIngestValidationError(
                    [
                        {
                            "type": "customer_id",
                            "msg": "Customer not found.",
                            "loc": ("body", "events", index, "customer_id"),
                            "input": customer_id,
                        }
                    ]
                )

            return customer_id

        return _validate_customer_id

    async def _get_member_validation_function(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        member_ids: set[uuid.UUID],
    ) -> Callable[[int, uuid.UUID, uuid.UUID], uuid.UUID]:
        if not member_ids:
            allowed_members: dict[uuid.UUID, uuid.UUID] = {}
        else:
            statement = select(Member.id, Member.organization_id).where(
                ~Member.is_deleted,
                Member.id.in_(member_ids),
            )
            if (
                is_platform(auth_subject)
                or is_user(auth_subject)
                or is_agent(auth_subject)
            ):
                statement = statement.where(
                    Member.organization_id.in_(select_accessible_org_ids(auth_subject))
                )
            else:
                statement = statement.where(
                    Member.organization_id == auth_subject.subject.id
                )
            result = await session.execute(statement)
            allowed_members = {
                member_id: organization_id
                for member_id, organization_id in result.tuples().all()
            }

        def _validate_member_id(
            index: int, member_id: uuid.UUID, organization_id: uuid.UUID
        ) -> uuid.UUID:
            if allowed_members.get(member_id) != organization_id:
                raise EventIngestValidationError(
                    [
                        {
                            "type": "member_id",
                            "msg": "Member not found.",
                            "loc": ("body", "events", index, "member_id"),
                            "input": member_id,
                        }
                    ]
                )

            return member_id

        return _validate_member_id

    async def _get_organization_ids_for_subject(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        organization_id: Sequence[uuid.UUID] | None,
    ) -> set[AccessibleOrganizationID]:
        """Get accessible org IDs, optionally filtered to a subset."""
        organization_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.analytics_read
        )
        if organization_id is not None:
            return {
                AccessibleOrganizationID(oid)
                for oid in organization_id
                if oid in organization_ids
            }
        return set(organization_ids)


event = EventService()
