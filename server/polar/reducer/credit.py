from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from uuid import UUID

import structlog

from polar.event.repository import EventRepository
from polar.kit.db.postgres import AsyncReadSession
from polar.logging import Logger
from polar.models import Customer, Event
from polar.models.reducer import ReducerKind
from polar.organization.repository import OrganizationRepository
from polar.postgres import AsyncSession

from . import buckets
from .bucket_repository import ReducerBucketRepository, Totals
from .repository import ReducerRepository
from .types import CreditBalance

log: Logger = structlog.get_logger()


class CreditReducerService:
    async def add_event(self, session: AsyncSession, event: Event) -> None:
        """Adds a `meter.credited` event to its meter's credit reducer. Failures
        are logged, not raised, unless the organization bills from the reducers:
        its orders charge above the credits found there."""
        meter_id = UUID(event.user_metadata["meter_id"])
        try:
            async with session.begin_nested():
                reducer = await ReducerRepository.from_session(
                    session
                ).get_by_meter_and_kind(meter_id, ReducerKind.credit)
                if reducer is None:
                    return
                await buckets.add_to_closed_buckets(
                    session,
                    buckets.reduce_events_to_bucket_contributions([reducer], [event]),
                )
        except Exception:
            if await OrganizationRepository.from_session(session).get_ids_with_feature(
                {event.organization_id}, "reducer_billing_enabled"
            ):
                raise
            log.exception(
                "Failed to add credit to reducer buckets",
                event_id=event.id,
                meter_id=meter_id,
            )

    async def seal_at(
        self,
        session: AsyncSession,
        customer: Customer,
        meter_id: UUID,
        *,
        at: datetime,
    ) -> None:
        """Seals the customer's credits before `at` right away: unlike usage, they
        are all in Postgres already. Raises on failure when the organization bills
        from the reducers so `sealed_at IS NULL` stays authoritative."""
        try:
            async with session.begin_nested():
                reducer = await ReducerRepository.from_session(
                    session
                ).get_by_meter_and_kind(meter_id, ReducerKind.credit)
                if reducer is None:
                    return
                await buckets.seal_buckets(session, [reducer], customer, until=at)
        except Exception:
            if await OrganizationRepository.from_session(session).get_ids_with_feature(
                {customer.organization_id}, "reducer_billing_enabled"
            ):
                raise
            log.exception(
                "Failed to seal credit reducer buckets",
                customer_id=customer.id,
                meter_id=meter_id,
                at=at.isoformat(),
            )

    async def sync(
        self, session: AsyncSession, customer: Customer, meter_id: UUID
    ) -> None:
        """Rebuilds the customer's credit buckets from its credit events: seals
        the credits before the latest reset and recomputes the slots after it."""
        reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter_id, ReducerKind.credit
        )
        if reducer is None:
            return
        event_repository = EventRepository.from_session(session)
        reset = await event_repository.get_latest_meter_reset(customer, meter_id)
        if reset is not None:
            await self.seal_at(session, customer, meter_id, at=reset.timestamp)
        timestamps = await event_repository.get_meter_credit_timestamps(
            customer, meter_id, since=reset.timestamp if reset is not None else None
        )
        bucket_ids = {
            (reducer, buckets.get_reducer_bucket_start(timestamp), customer.id, None)
            for timestamp in timestamps
        }
        repository = ReducerBucketRepository.from_session(session)
        await buckets.lock_buckets(repository, bucket_ids)
        for _, bucket_start, customer_id, external_customer_id in bucket_ids:
            await buckets.sync_bucket_intervals(
                repository, reducer, bucket_start, customer_id, external_customer_id
            )

    async def get_totals(
        self,
        session: AsyncReadSession,
        organization_id: UUID,
        customers: Sequence[tuple[UUID, UUID]],
    ) -> dict[tuple[UUID, UUID], Totals]:
        """count, sum, min and max of each customer's credits on its credit
        reducer since the meter's latest reset: the reducer's unsealed buckets."""
        totals = await ReducerBucketRepository.from_session(
            session
        ).get_unsealed_totals_by_identity(
            organization_id,
            {
                (reducer_id, (customer_id, None)): None
                for reducer_id, customer_id in customers
            },
        )
        return {
            (reducer_id, customer_id): totals[(reducer_id, (customer_id, None))][:4]
            for reducer_id, customer_id in customers
        }

    async def get_balance(
        self,
        session: AsyncReadSession,
        customer: Customer,
        meter_id: UUID,
        *,
        cutoff: datetime | None = None,
    ) -> CreditBalance:
        """Current-period (or up-to-cutoff) `(non_rollover, rollover)` credits."""
        event_repository = EventRepository.from_session(session)
        reset = await event_repository.get_latest_meter_reset(
            customer, meter_id, cutoff=cutoff
        )
        (
            non_rollover,
            rollover,
        ) = await event_repository.get_meter_credit_totals_by_rollover(
            customer,
            meter_id,
            since=None if reset is None else reset.timestamp,
            cutoff=cutoff,
        )
        return CreditBalance(non_rollover=non_rollover, rollover=rollover)

    async def settle(
        self,
        session: AsyncSession,
        customer: Customer,
        meter_ids: Sequence[UUID],
        *,
        order_id: UUID | None,
        cutoff: datetime,
    ) -> tuple[dict[UUID, Decimal], dict[UUID, list[UUID]]]:
        """Seals and optionally marks as billed credits in `[latest_reset(< cutoff),
        cutoff)` for each meter's credit reducer."""
        reducer_repository = ReducerRepository.from_session(session)
        event_repository = EventRepository.from_session(session)
        credits: dict[UUID, Decimal] = {}
        bucket_ids: dict[UUID, list[UUID]] = defaultdict(list)
        for meter_id in meter_ids:
            credit_reducer = await reducer_repository.get_by_meter_and_kind(
                meter_id, ReducerKind.credit
            )
            if credit_reducer is None:
                continue
            reset = await event_repository.get_latest_meter_reset(
                customer, meter_id, cutoff=cutoff
            )
            since = None if reset is None else reset.timestamp
            await buckets.seal_buckets(
                session,
                [credit_reducer],
                customer,
                since=since,
                until=cutoff,
            )
            billed, credit_bucket_ids = await buckets.bill_buckets(
                session,
                [credit_reducer],
                customer,
                order_id=order_id,
                since=since,
                until=cutoff,
            )
            credits[meter_id] = billed[credit_reducer.id]
            bucket_ids[meter_id].extend(credit_bucket_ids)
        return credits, bucket_ids

    async def is_billed(
        self,
        session: AsyncReadSession,
        customer: Customer,
        meter_id: UUID,
        credit: Event,
    ) -> bool:
        reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter_id, ReducerKind.credit
        )
        if reducer is None:
            return False
        return await ReducerBucketRepository.from_session(session).is_credit_billed(
            reducer, customer, credit, bucket_size=buckets.REDUCER_BUCKET_SIZE
        )


credit_reducer = CreditReducerService()
