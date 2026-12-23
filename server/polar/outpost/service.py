import uuid
from collections.abc import Mapping, Sequence
from datetime import timedelta

import logfire
import structlog
from google.protobuf.message import DecodeError
from logfire._internal.forwarding import ForwardExportRequestResponse
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import (
    ExportMetricsServiceRequest,
)
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)
from opentelemetry.proto.common.v1.common_pb2 import AnyValue, KeyValue
from opentelemetry.proto.resource.v1.resource_pb2 import Resource
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.orm import joinedload, selectinload

from polar.benefit.grant.repository import BenefitGrantRepository
from polar.benefit.repository import BenefitRepository
from polar.config import settings
from polar.customer.repository import CustomerRepository
from polar.exceptions import BadRequest, ResourceNotFound
from polar.kit.db.postgres import AsyncReadSession
from polar.logging import Logger
from polar.meter.aggregation import UniqueAggregation
from polar.meter.repository import MeterRepository
from polar.models import BenefitGrant, Customer, MeterReducer, Organization, Reducer
from polar.models.reducer import ReducerKind
from polar.redis import Redis
from polar.reducer.credit_service import credit_reducer as credit_reducer_service
from polar.reducer.helpers import get_customer_identities
from polar.reducer.repository import ReducerRepository
from polar.reducer.service import get_reducer_bucket_start
from polar.reducer.service import reducer as reducer_service
from polar.reducer.types import EMPTY_SUMMARY, UsageSummary

from . import stream
from .schemas import (
    AnyConfirmRequest,
    BenefitGrantsIdentity,
    BucketsConfirmation,
    Changes,
    Configuration,
    Confirmation,
    ConfirmBucket,
    CustomerBenefitGrantsIdentity,
    CustomerBucketsConfirmRequest,
    CustomerConfirmRequest,
    CustomerMeterUsageIdentity,
    ExternalCustomerBucketsConfirmRequest,
    GrantedBenefit,
    GrantsSnapshot,
    MeterUsageIdentity,
    Snapshot,
    encode_unique_hashes,
)
from .stream import MAX_SEQUENCE, Cursor, ReducerBucketOutpostEvent

log: Logger = structlog.get_logger()

type Identity = tuple[uuid.UUID | None, str | None]

# Buckets that started earlier than this have been synced.
SYNCED_LOOKBACK = timedelta(hours=1)

# A cursor older than this may have missed trimmed changes. Half the retention leaves
# room for the clocks of the API and Redis to disagree.
CURSOR_MAX_AGE = stream.CHANGES_RETENTION / 2

# Soft-cap total snapshot payload size per /changes response by processing
# entries in bounded batches when unique meters are enabled.
CHANGES_MAX_PAYLOAD_BYTES = 4 * 1024 * 1024
SNAPSHOT_BASE_ESTIMATE_BYTES = 256
CHANGES_BATCH_SIZE = 32
UNIQUE_SNAPSHOT_WARN_HASHES = 10_000


def _estimate_snapshot_bytes(snapshot: Snapshot) -> int:
    return SNAPSHOT_BASE_ESTIMATE_BYTES + (
        len(snapshot.unique_hashes) if snapshot.unique_hashes is not None else 0
    )


def _get_identity(
    payload: MeterUsageIdentity | AnyConfirmRequest | BenefitGrantsIdentity,
) -> Identity:
    if isinstance(
        payload,
        CustomerMeterUsageIdentity
        | CustomerConfirmRequest
        | CustomerBucketsConfirmRequest
        | CustomerBenefitGrantsIdentity,
    ):
        return (payload.customer_id, None)
    return (None, payload.external_customer_id)


class OutpostService:
    async def get_changes(
        self,
        session: AsyncReadSession,
        redis: Redis,
        organization: Organization,
        after: Cursor | None,
        limit: int,
    ) -> Changes:
        """The snapshots of the identities that changed after the cursor, computed
        once each from the current database."""
        # One more than the limit tells whether more follow.
        entries, now = await stream.read_changes(
            redis, organization.id, after, limit + 1
        )
        has_more = len(entries) > limit
        entries = entries[:limit]
        # Later entries get an id from this millisecond on.
        seen = Cursor(now - 1, MAX_SEQUENCE)
        next_poll_in = int(settings.OUTPOST_PULL_INTERVAL.total_seconds())
        oldest = now - CURSOR_MAX_AGE / timedelta(milliseconds=1)
        # The changes behind the new cursor are not served, a configuration change
        # included: the client starts over from the current configuration.
        if after is None or not oldest <= after.milliseconds <= now:
            return Changes(
                changes=[],
                grants=[],
                cursor=str(seen),
                has_more=False,
                reset=True,
                configuration_changed=True,
                next_poll_in=next_poll_in,
            )

        with logfire.span(
            "outpost.changes",
            organization_id=str(organization.id),
            entries=len(entries),
        ) as span:
            batch_size = (
                CHANGES_BATCH_SIZE
                if organization.is_reducer_unique_meters_enabled
                else max(len(entries), 1)
            )
            changes: list[Snapshot] = []
            seen_events: set[tuple[uuid.UUID, Identity]] = set()
            seen_snapshots: set[tuple[uuid.UUID, Identity]] = set()
            reducers: Mapping[uuid.UUID, Reducer] | None = None
            grant_identities: dict[Identity, None] = {}
            payload_bytes = 0
            configuration_changed = False
            last = after
            for offset in range(0, len(entries), batch_size):
                chunk = entries[offset : offset + batch_size]
                events: dict[tuple[uuid.UUID, Identity], ReducerBucketOutpostEvent] = {}
                for _, event in chunk:
                    match event["type"]:
                        case "reducer_bucket":
                            key = (
                                event["reducer_id"],
                                (event["customer_id"], event["external_customer_id"]),
                            )
                            if key not in seen_events:
                                events[key] = event
                        case "configuration":
                            configuration_changed = True
                        case "benefit_grants":
                            grant_identities[
                                (event["customer_id"], event["external_customer_id"])
                            ] = None
                seen_events.update(events)
                if events and reducers is None:
                    reducers = await self._get_reducers(session, organization)
                for snapshot in await self._get_reducer_bucket_usage(
                    session, organization, list(events.values()), reducers=reducers
                ):
                    snapshot_key = (
                        snapshot.reducer_id,
                        (snapshot.customer_id, snapshot.external_customer_id),
                    )
                    if snapshot_key in seen_snapshots:
                        continue
                    seen_snapshots.add(snapshot_key)
                    changes.append(snapshot)
                    payload_bytes += _estimate_snapshot_bytes(snapshot)
                last = chunk[-1][0]
                if (
                    offset + batch_size < len(entries)
                    and payload_bytes >= CHANGES_MAX_PAYLOAD_BYTES
                ):
                    has_more = True
                    break
            grants = await self._get_benefit_grants(
                session,
                await self._get_customers(session, organization, list(grant_identities))
                if grant_identities
                else {},
            )
            span.set_attribute("changes", len(changes))
            span.set_attribute("grants", len(grants))
            span.set_attribute("payload_bytes", payload_bytes)

        return Changes(
            changes=changes,
            grants=grants,
            cursor=str(last if has_more else max(last, seen)),
            has_more=has_more,
            reset=False,
            configuration_changed=configuration_changed,
            next_poll_in=next_poll_in,
        )

    def relay_telemetry(
        self, organization: Organization, body: bytes
    ) -> ForwardExportRequestResponse:
        request = ExportTraceServiceRequest()
        try:
            request.ParseFromString(body)
        except DecodeError as e:
            raise BadRequest("Invalid OTLP trace export request.") from e
        for resource_spans in request.resource_spans:
            self._override_resource(resource_spans.resource, organization)
        return logfire.forward_export_request(
            path="/v1/traces",
            headers={"Content-Type": "application/x-protobuf"},
            body=request.SerializeToString(),
        )

    def relay_metrics(
        self, organization: Organization, body: bytes
    ) -> ForwardExportRequestResponse:
        request = ExportMetricsServiceRequest()
        try:
            request.ParseFromString(body)
        except DecodeError as e:
            raise BadRequest("Invalid OTLP metrics export request.") from e
        for resource_metrics in request.resource_metrics:
            self._override_resource(resource_metrics.resource, organization)
        return logfire.forward_export_request(
            path="/v1/metrics",
            headers={"Content-Type": "application/x-protobuf"},
            body=request.SerializeToString(),
        )

    def _override_resource(
        self, resource: Resource, organization: Organization
    ) -> None:
        overrides = {
            "polar.organization_id": str(organization.id),
            "service.name": "outpost",
            "deployment.environment.name": settings.ENV,
        }
        attributes = resource.attributes
        kept = [attribute for attribute in attributes if attribute.key not in overrides]
        del attributes[:]
        attributes.extend(kept)
        attributes.extend(
            KeyValue(key=key, value=AnyValue(string_value=value))
            for key, value in overrides.items()
        )

    async def get_configuration(
        self, session: AsyncReadSession, organization: Organization
    ) -> Configuration:
        reducer_repository = ReducerRepository.from_session(session)
        reducers = await reducer_repository.get_all_active_by_organization_and_kinds(
            organization.id,
            tuple(ReducerKind),
            options=(
                selectinload(Reducer.meter_reducers).joinedload(MeterReducer.meter),
            ),
        )
        return Configuration.model_validate(
            {
                "organization_id": organization.id,
                "reducers": [
                    reducer
                    for reducer in reducers
                    if not isinstance(reducer.aggregation, UniqueAggregation)
                    or organization.is_reducer_unique_meters_enabled
                ],
                "benefits": await BenefitRepository.from_session(
                    session
                ).list_by_organization(organization.id),
            }
        )

    async def get_requested_meter_usage(
        self,
        session: AsyncReadSession,
        organization: Organization,
        payloads: Sequence[MeterUsageIdentity],
    ) -> list[Snapshot]:
        """The snapshots of every identity of the requested customers, reading the
        customers once for all reducers."""
        with logfire.span(
            "outpost.meter_usage",
            organization_id=str(organization.id),
            requested=len(payloads),
        ) as span:
            reducers = await self._get_reducers(session, organization)
            requested: dict[uuid.UUID, list[Identity]] = {}
            for payload in payloads:
                if payload.reducer_id not in reducers:
                    continue
                requested.setdefault(payload.reducer_id, []).append(
                    _get_identity(payload)
                )
            customers = await self._get_customers(
                session,
                organization,
                [
                    identity
                    for identities in requested.values()
                    for identity in identities
                ],
            )
            snapshots = await self._get_meter_usage(
                session,
                organization,
                {
                    reducers[reducer_id]: {
                        known: customer
                        for identity in identities
                        for customer in (customers[identity],)
                        for known in (
                            get_customer_identities(customer)
                            if customer
                            else [identity]
                        )
                    }
                    for reducer_id, identities in requested.items()
                },
            )
            span.set_attribute("snapshots", len(snapshots))
            return snapshots

    async def get_requested_benefit_grants(
        self,
        session: AsyncReadSession,
        organization: Organization,
        payloads: Sequence[BenefitGrantsIdentity],
    ) -> list[GrantsSnapshot]:
        """The granted benefits under every identity of the requested customers."""
        with logfire.span(
            "outpost.benefit_grants",
            organization_id=str(organization.id),
            requested=len(payloads),
        ) as span:
            customers = await self._get_customers(
                session, organization, [_get_identity(p) for p in payloads]
            )
            snapshots = await self._get_benefit_grants(
                session,
                {
                    known: customer
                    for identity, customer in customers.items()
                    for known in (
                        get_customer_identities(customer) if customer else [identity]
                    )
                },
            )
            span.set_attribute("snapshots", len(snapshots))
            return snapshots

    async def _get_benefit_grants(
        self,
        session: AsyncReadSession,
        customers: Mapping[Identity, Customer | None],
    ) -> list[GrantsSnapshot]:
        """The granted benefits of each identity, all customers read at once."""
        if not customers:
            return []
        version = await reducer_service.get_database_now(session)
        grants = await BenefitGrantRepository.from_session(
            session
        ).list_granted_and_unsuppressed_by_customers(
            list({customer.id for customer in customers.values() if customer}),
            options=(
                joinedload(BenefitGrant.benefit),
                joinedload(BenefitGrant.member),
            ),
        )
        # A benefit granted to a member by several orders shows once.
        benefits: dict[
            uuid.UUID, dict[tuple[uuid.UUID, uuid.UUID | None], GrantedBenefit]
        ] = {}
        for grant in grants:
            benefits.setdefault(grant.customer_id, {})[
                (grant.benefit_id, grant.member_id)
            ] = GrantedBenefit(
                id=grant.benefit_id,
                external_id=grant.benefit.external_id,
                member_id=grant.member_id,
                external_member_id=grant.member.external_id if grant.member else None,
            )
        return [
            GrantsSnapshot(
                customer_id=customer_id,
                external_customer_id=external_customer_id,
                customer_exists=customer is not None,
                version=version,
                benefits=list(benefits.get(customer.id, {}).values())
                if customer
                else [],
            )
            for (customer_id, external_customer_id), customer in customers.items()
        ]

    async def confirm(
        self,
        session: AsyncReadSession,
        organization: Organization,
        payload: AnyConfirmRequest,
    ) -> Confirmation | BucketsConfirmation:
        """The requested ids stored so far, with the meter's snapshot read from the same
        database snapshot: it counts exactly those."""
        requested_count = (
            sum(len(bucket.ids) for bucket in payload.buckets)
            if isinstance(
                payload,
                CustomerBucketsConfirmRequest | ExternalCustomerBucketsConfirmRequest,
            )
            else len(payload.ids)
        )
        with logfire.span(
            "outpost.confirm",
            organization_id=str(organization.id),
            requested=requested_count,
        ) as span:
            # The ids and the totals must come from one database snapshot, or an
            # ingestion between the two reads makes them disagree.
            # REPEATABLE READ serves the same snapshot for all queries in the session.
            if isinstance(session.bind, AsyncEngine):
                await session.connection(
                    execution_options={"isolation_level": "REPEATABLE READ"}
                )
            reducer = await ReducerRepository.from_session(
                session
            ).get_active_by_id_and_kinds(
                payload.reducer_id,
                (ReducerKind.usage,),
                options=(
                    joinedload(Reducer.meter_reducers).joinedload(MeterReducer.meter),
                ),
            )
            if reducer is None or reducer.organization_id != organization.id:
                raise ResourceNotFound()
            identity = _get_identity(payload)
            if isinstance(
                payload,
                CustomerBucketsConfirmRequest | ExternalCustomerBucketsConfirmRequest,
            ):
                confirmed_buckets: list[ConfirmBucket] = []
                total_stored = 0
                for bucket in payload.buckets:
                    stored = await reducer_service.get_stored_external_ids(
                        session,
                        reducer,
                        *identity,
                        bucket_start=bucket.bucket_start,
                        external_ids=bucket.ids,
                    )
                    total_stored += len(stored)
                    confirmed_buckets.append(
                        ConfirmBucket(
                            bucket_start=bucket.bucket_start,
                            ids=[
                                external_id
                                for external_id in bucket.ids
                                if external_id in stored
                            ],
                        )
                    )
                span.set_attribute("stored", total_stored)
                snapshots = await self._get_meter_usage(
                    session,
                    organization,
                    {
                        reducer: await self._get_customers(
                            session, organization, [identity]
                        )
                    },
                )
                if not snapshots:
                    raise ResourceNotFound()
                return BucketsConfirmation(
                    reducer_id=payload.reducer_id,
                    customer_id=identity[0],
                    external_customer_id=identity[1],
                    buckets=confirmed_buckets,
                    snapshot=snapshots[0],
                )
            stored = await reducer_service.get_stored_external_ids(
                session,
                reducer,
                *identity,
                bucket_start=payload.bucket_start,
                external_ids=payload.ids,
            )
            span.set_attribute("stored", len(stored))
            snapshots = await self._get_meter_usage(
                session,
                organization,
                {reducer: await self._get_customers(session, organization, [identity])},
            )
            if not snapshots:
                raise ResourceNotFound()
            return Confirmation(
                reducer_id=payload.reducer_id,
                customer_id=identity[0],
                external_customer_id=identity[1],
                bucket_start=payload.bucket_start,
                ids=[
                    external_id for external_id in payload.ids if external_id in stored
                ],
                snapshot=snapshots[0],
            )

    async def _get_reducers(
        self, session: AsyncReadSession, organization: Organization
    ) -> dict[uuid.UUID, Reducer]:
        return {
            reducer.id: reducer
            for reducer in await ReducerRepository.from_session(
                session
            ).get_all_active_by_organization_and_kinds(
                organization.id,
                tuple(ReducerKind),
                options=(
                    joinedload(Reducer.meter_reducers).joinedload(MeterReducer.meter),
                ),
            )
        }

    async def _get_reducer_bucket_usage(
        self,
        session: AsyncReadSession,
        organization: Organization,
        events: Sequence[ReducerBucketOutpostEvent],
        *,
        reducers: Mapping[uuid.UUID, Reducer] | None = None,
    ) -> list[Snapshot]:
        if not events:
            return []
        if reducers is None:
            reducers = await self._get_reducers(session, organization)
        customers = await self._get_customers(
            session,
            organization,
            [(event["customer_id"], event["external_customer_id"]) for event in events],
        )
        identities: dict[uuid.UUID, dict[Identity, Customer | None]] = {}
        for event in events:
            reducer = reducers.get(event["reducer_id"])
            if reducer is None:
                continue
            identity = (event["customer_id"], event["external_customer_id"])
            customer = customers[identity]
            identities.setdefault(reducer.id, {}).update(
                dict.fromkeys(
                    # Credits are the customer's, whatever identity it reads them with.
                    get_customer_identities(customer)
                    if reducer.kind == ReducerKind.credit and customer is not None
                    else [identity],
                    customer,
                )
            )
        return await self._get_meter_usage(
            session,
            organization,
            {
                reducers[reducer_id]: reducer_identities
                for reducer_id, reducer_identities in identities.items()
            },
        )

    async def _get_customers(
        self,
        session: AsyncReadSession,
        organization: Organization,
        identities: Sequence[Identity],
    ) -> dict[Identity, Customer | None]:
        customers = await CustomerRepository.from_session(
            session
        ).get_all_by_organization_and_ids_or_external_ids(
            organization.id,
            {customer_id for customer_id, _ in identities if customer_id is not None},
            {
                external_customer_id
                for customer_id, external_customer_id in identities
                if customer_id is None and external_customer_id is not None
            },
        )
        by_id = {customer.id: customer for customer in customers}
        by_external_id: dict[str | None, Customer] = {
            customer.external_id: customer for customer in customers
        }
        return {
            (customer_id, external_customer_id): by_id.get(customer_id)
            if customer_id is not None
            else by_external_id.get(external_customer_id)
            for customer_id, external_customer_id in identities
        }

    async def _get_meter_usage(
        self,
        session: AsyncReadSession,
        organization: Organization,
        requested: Mapping[Reducer, Mapping[Identity, Customer | None]],
    ) -> list[Snapshot]:
        """Each reducer's snapshots of its customers, every reducer read at once."""
        requested = {
            reducer: customers
            for reducer, customers in requested.items()
            if not isinstance(reducer.aggregation, UniqueAggregation)
            or organization.is_reducer_unique_meters_enabled
        }
        if not requested:
            return []

        version = await reducer_service.get_database_now(session)
        since = get_reducer_bucket_start(version - SYNCED_LOOKBACK)
        organization_id = next(iter(requested)).organization_id
        # Credits are the customer's and all in Polar: Outpost never counts any.
        credits = await credit_reducer_service.get_totals(
            session,
            organization_id,
            [
                (reducer.id, customer.id)
                for reducer, customers in requested.items()
                if reducer.kind == ReducerKind.credit
                for customer in customers.values()
                if customer is not None
            ],
        )
        usage_customers = {
            (reducer.id, identity): customer
            for reducer, customers in requested.items()
            if reducer.kind != ReducerKind.credit
            for identity, customer in customers.items()
        }
        aggregations = {
            reducer.id: reducer.aggregation
            for reducer in requested
            if reducer.kind != ReducerKind.credit
        }
        cold_usage = await reducer_service.get_cold_usage(
            session,
            organization_id,
            list(usage_customers),
            since=since,
            customers={
                identity: customer.id
                for identity, customer in usage_customers.items()
                if customer is not None
            },
            aggregations=aggregations,
        )
        # Only the meters whose versions share an external ID can differ in billing.
        billed_versions = await MeterRepository.from_session(
            session
        ).get_billed_versions(
            organization_id,
            {
                customer.id
                for customers in requested.values()
                for customer in customers.values()
                if customer is not None
            },
            {
                meter.external_id
                for reducer in requested
                for meter in reducer.meters
                if meter.external_id is not None
            },
        )
        payloads = []
        for reducer, customers in requested.items():
            for identity, customer in customers.items():
                unique_hashes: str | None = None
                if reducer.kind == ReducerKind.credit:
                    # Outpost only reads the sum of credits, and the state webhook
                    # only sends the sum. Sending the same here lets Outpost skip
                    # the Redis write when the sum has not changed.
                    cold_until = version
                    summary = (
                        UsageSummary(total=credits[(reducer.id, customer.id)].total)
                        if customer is not None
                        else EMPTY_SUMMARY
                    )
                else:
                    cold_until, summary = cold_usage[(reducer.id, identity)]
                    if isinstance(reducer.aggregation, UniqueAggregation):
                        hashes = sorted(summary.unique_hashes)
                        if len(hashes) >= UNIQUE_SNAPSHOT_WARN_HASHES:
                            log.warning(
                                "High-cardinality unique outpost snapshot",
                                organization_id=str(organization_id),
                                reducer_id=str(reducer.id),
                                unique_hash_count=len(hashes),
                            )
                        unique_hashes = encode_unique_hashes(hashes)
                customer_id, external_customer_id = identity
                payloads.append(
                    Snapshot(
                        reducer_id=reducer.id,
                        customer_id=customer_id,
                        external_customer_id=external_customer_id,
                        customer_exists=customer is not None,
                        is_billed=customer is not None
                        and any(
                            meter.id in billed_versions.get(customer.id, ())
                            for meter in reducer.meters
                        ),
                        version=version,
                        cold_until=cold_until,
                        count=summary.count,
                        sum=float(summary.total),
                        min=None if summary.minimum is None else float(summary.minimum),
                        max=None if summary.maximum is None else float(summary.maximum),
                        unique_hashes=unique_hashes,
                        last=None if summary.last is None else float(summary.last),
                        last_at=summary.last_at,
                    )
                )
        return payloads


outpost = OutpostService()
