import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy.exc import IntegrityError, MultipleResultsFound
from sqlalchemy.orm import joinedload
from sqlalchemy.orm.attributes import set_committed_value
from sqlalchemy.orm.strategy_options import contains_eager

from polar.auth.models import AuthSubject, Organization, User
from polar.auth.permission import OrganizationPermission
from polar.authz.service import assert_organization_permission, get_accessible_org_ids
from polar.customer.repository import CustomerRepository
from polar.customer_session.service import AmbiguousExternalCustomerID
from polar.event.repository import EventRepository
from polar.event.service import event as event_service
from polar.event.system import (
    MeterCreditedMetadata,
    SystemEvent,
    build_system_event,
)
from polar.exceptions import PolarError, PolarRequestValidationError, ResourceNotFound
from polar.kit.db.locking import pg_advisory_xact_lock
from polar.kit.pagination import PaginationParams
from polar.kit.sorting import Sorting
from polar.kit.utils import utc_now
from polar.meter.repository import MeterRepository
from polar.models import Customer, CustomerMeter, Event, Meter, Platform
from polar.postgres import AsyncReadSession, AsyncSession
from polar.redis import Redis
from polar.reducer.credit_service import credit_reducer as credit_reducer_service
from polar.reducer.service import reducer as reducer_service
from polar.subscription.repository import SubscriptionRepository
from polar.worker import enqueue_job

from .repository import CustomerMeterRepository
from .schemas import CustomerMeterCreditsCreate, CustomerMeterCreditsIDCreate
from .sorting import CustomerMeterSortProperty

_MAX_REVERSIBLE_DAYS = 7


class CustomerMeterCreditExternalIDConflict(PolarError):
    def __init__(self) -> None:
        super().__init__("This external_id is already used by a different event.", 409)


class CustomerMeterCreditNotReversible(PolarError):
    def __init__(self, message: str) -> None:
        super().__init__(message, 409)


@dataclass(frozen=True)
class CreditBalance:
    """A customer meter's credits since the latest reset, split into three pools.

    `non_rollover` credits expire at reset and are spent first. `rollover`
    credits carry whatever is left into the next window, so usage only touches
    them once `non_rollover` runs out. `overdraft` is a negative balance
    carried from the previous window when a renewal resets a meter no price
    bills: it eats into the new window's credits before usage does, and isn't
    floored at 0 since it lands at reset before the next grant.

    Old unclamped revokes can leave `non_rollover` or `rollover` negative, so
    `total` floors their sum at 0 before adding `overdraft`.
    """

    non_rollover: Decimal
    rollover: Decimal
    overdraft: Decimal = Decimal(0)

    @property
    def total(self) -> Decimal:
        return max(self.non_rollover + self.rollover, Decimal(0)) + self.overdraft

    def balance_after(self, consumed: Decimal) -> Decimal:
        return self.total - max(consumed, Decimal(0))

    def unused_after(self, consumed: Decimal) -> tuple[Decimal, Decimal]:
        """Remaining `(rollover, non_rollover)` units; usage draws non-rollover first."""
        remaining = max(self.balance_after(consumed), Decimal(0))
        unused_rollover = min(max(self.rollover, Decimal(0)), remaining)
        unused_non_rollover = max(remaining - unused_rollover, Decimal(0))
        return unused_rollover, unused_non_rollover

    def overdraft_after(self, consumed: Decimal) -> Decimal:
        """Units owed beyond the credits, including carried overdraft."""
        return max(Decimal(0), -self.balance_after(consumed))

    def available_for_debit(self, *, rollover: bool) -> Decimal:
        pool = self.rollover if rollover else self.non_rollover
        non_overdraft_total = max(self.non_rollover + self.rollover, Decimal(0))
        return min(max(pool, Decimal(0)), non_overdraft_total)


class CustomerMeterService:
    async def list(
        self,
        session: AsyncReadSession,
        redis: Redis,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        organization_id: Sequence[uuid.UUID] | None = None,
        customer_id: Sequence[uuid.UUID] | None = None,
        external_customer_id: Sequence[str] | None = None,
        meter_id: Sequence[uuid.UUID] | None = None,
        external_meter_id: Sequence[str] | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[CustomerMeterSortProperty]] = (
            (CustomerMeterSortProperty.modified_at, True),
        ),
    ) -> tuple[Sequence[CustomerMeter], int]:
        repository = CustomerMeterRepository.from_session(session)
        org_ids = await get_accessible_org_ids(session, auth_subject)
        statement = (
            repository.get_statement_by_org_ids(org_ids)
            .join(CustomerMeter.meter)
            .options(contains_eager(CustomerMeter.meter))
        )

        if organization_id is not None:
            statement = statement.where(Customer.organization_id.in_(organization_id))

        if customer_id is not None:
            statement = statement.where(Customer.id.in_(customer_id))

        if external_customer_id is not None:
            statement = statement.where(Customer.external_id.in_(external_customer_id))

        if meter_id is not None:
            statement = statement.where(Meter.id.in_(meter_id))

        if external_meter_id is not None:
            statement = statement.where(Meter.external_id.in_(external_meter_id))

        if meter_id is None and external_meter_id is None:
            # Only filter archived meters when not querying for specific meters
            statement = statement.where(Meter.archived_at.is_(None))

        statement = repository.apply_sorting(statement, sorting)

        results, count = await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )
        await self.apply_reducer_units(session, redis, results)
        return results, count

    async def get(
        self,
        session: AsyncReadSession,
        redis: Redis,
        auth_subject: AuthSubject[Platform | User | Organization],
        id: uuid.UUID,
    ) -> CustomerMeter | None:
        repository = CustomerMeterRepository.from_session(session)
        org_ids = await get_accessible_org_ids(session, auth_subject)
        statement = (
            repository.get_statement_by_org_ids(org_ids)
            .where(CustomerMeter.id == id)
            .options(joinedload(CustomerMeter.meter))
        )
        customer_meter = await repository.get_one_or_none(statement)
        if customer_meter is not None:
            await self.apply_reducer_units(session, redis, [customer_meter])
        return customer_meter

    async def apply_reducer_units(
        self,
        session: AsyncReadSession,
        redis: Redis,
        customer_meters: Sequence[CustomerMeter],
    ) -> None:
        """Read the units live from the reducer, falling back to Postgres when
        Redis is unavailable. The override isn't persisted."""
        if not customer_meters:
            return
        pairs = [
            (customer_meter.customer, customer_meter.meter_id)
            for customer_meter in customer_meters
        ]
        units = await reducer_service.get_customer_meter_units(session, redis, pairs)
        for customer_meter, (consumed_units, credited_units) in zip(
            customer_meters, units, strict=True
        ):
            consumed = Decimal(0) if consumed_units is None else consumed_units
            credited = Decimal(0) if credited_units is None else credited_units
            set_committed_value(customer_meter, "consumed_units", consumed)
            set_committed_value(customer_meter, "credited_units", credited)
            set_committed_value(customer_meter, "balance", credited - consumed)

    async def lock_credit(
        self, session: AsyncSession, customer_id: uuid.UUID, meter_id: uuid.UUID
    ) -> None:
        await pg_advisory_xact_lock(
            session, "customer_meter.credit", f"{customer_id}:{meter_id}"
        )

    async def update_customer(
        self, session: AsyncSession, redis: Redis, customer: Customer
    ) -> None:
        active_meter_ids = await reducer_service.get_active_meter_ids_for_customer(
            session, redis, customer
        )
        if not active_meter_ids:
            return

        repository = CustomerMeterRepository.from_session(session)
        await repository.ensure_exists(customer.id, *active_meter_ids)
        enqueue_job("customer.state_changed", customer.id)
        await self.refresh_subscription_meters(session, customer)

    async def refresh_subscription_meters(
        self, session: AsyncSession, customer: Customer
    ) -> None:
        for subscription_id in await SubscriptionRepository.from_session(
            session
        ).get_metered_ids_by_customer(customer.id):
            enqueue_job("subscription.update_meters", subscription_id)

    async def credit(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Platform | User | Organization],
        credit_create: CustomerMeterCreditsCreate,
    ) -> Event:
        org_ids = await get_accessible_org_ids(session, auth_subject)

        customer_repository = CustomerRepository.from_session(session)
        options = (joinedload(Customer.organization),)
        if isinstance(credit_create, CustomerMeterCreditsIDCreate):
            customer_field = "customer_id"
            customer_value: uuid.UUID | str = credit_create.customer_id
            customer = await customer_repository.get_readable_by_id(
                org_ids, credit_create.customer_id, options=options
            )
        else:
            customer_field = "external_customer_id"
            customer_value = credit_create.external_customer_id
            try:
                customer = await customer_repository.get_readable_by_external_id(
                    org_ids, credit_create.external_customer_id, options=options
                )
            except MultipleResultsFound as e:
                raise AmbiguousExternalCustomerID(
                    credit_create.external_customer_id
                ) from e
        if customer is None:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", customer_field),
                        "msg": "Customer not found",
                        "input": customer_value,
                    }
                ]
            )

        meter_repository = MeterRepository.from_session(session)
        meter: Meter | None
        if isinstance(credit_create, CustomerMeterCreditsIDCreate):
            meter_field = "meter_id"
            meter_value: uuid.UUID | str = credit_create.meter_id
            meter = await meter_repository.get_readable_by_id(
                credit_create.meter_id, org_ids
            )
        else:
            meter_field = "external_meter_id"
            meter_value = credit_create.external_meter_id
            meter = await self._get_customer_meter_version(
                session, customer, credit_create.external_meter_id
            )

        if (
            meter is None
            or meter.archived_at is not None
            or meter.organization_id != customer.organization_id
        ):
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", meter_field),
                        "msg": "Meter not found",
                        "input": meter_value,
                    }
                ]
            )

        await assert_organization_permission(
            session,
            auth_subject,
            customer.organization_id,
            OrganizationPermission.customers_manage,
        )

        if (
            isinstance(credit_create, CustomerMeterCreditsIDCreate)
            and meter.external_id is not None
        ):
            customer_version = await self._get_customer_meter_version(
                session, customer, meter.external_id
            )
            if customer_version is not None and customer_version.id != meter.id:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "meter_id"),
                            "msg": (
                                "The customer is on another version of this "
                                f"meter: credit meter {customer_version.id} instead."
                            ),
                            "input": meter.id,
                        }
                    ]
                )

        metadata: MeterCreditedMetadata = {
            "meter_id": str(meter.id),
            "units": credit_create.units,
            "rollover": credit_create.rollover,
            "reason": "manual",
        }
        event = build_system_event(
            SystemEvent.meter_credited,
            customer=customer,
            organization=customer.organization,
            metadata=metadata,
        )
        event.external_id = credit_create.external_id
        event_repository = EventRepository.from_session(session)
        try:
            async with session.begin_nested():
                await event_service.create_event(session, event)
        except IntegrityError:
            if credit_create.external_id is None:
                raise
            existing_event = await event_repository.get_meter_credit_by_external_id(
                customer.organization_id,
                credit_create.external_id,
                customer_id=customer.id,
                metadata=metadata,
            )
            if existing_event is None:
                raise CustomerMeterCreditExternalIDConflict()
            event = existing_event
        else:
            await CustomerMeterRepository.from_session(session).ensure_exists(
                customer.id, meter.id
            )
            enqueue_job("customer.state_changed", customer.id)
            await self.refresh_subscription_meters(session, customer)

        loaded = await event_repository.get_by_id_with_eager(event.id)
        assert loaded is not None
        return loaded

    async def _get_customer_meter_version(
        self, session: AsyncReadSession, customer: Customer, external_id: str
    ) -> Meter | None:
        """The version of the meter the customer's credits belong on.

        The one a subscription of theirs uses. Otherwise the older version they
        got credits on, until those are moved to the live one. Otherwise the
        live one.
        """
        meter = await MeterRepository.from_session(session).get_billed_by_external_id(
            customer.organization_id, external_id, customer.id
        )
        if meter is None or not meter.is_current:
            return meter
        previous_versions = await CustomerMeterRepository.from_session(
            session
        ).get_previous_meter_versions(customer.id, external_id)
        if not previous_versions:
            return meter

        subscription_repository = SubscriptionRepository.from_session(session)
        for version in (meter, *previous_versions):
            if await subscription_repository.is_meter_used_by_customer(
                customer.id, version.id
            ):
                return version

        event_repository = EventRepository.from_session(session)
        for previous in previous_versions:
            reset = await event_repository.get_latest_meter_reset(customer, previous.id)
            if reset is not None and "to_meter_id" in reset.user_metadata:
                # Moved off this version, so anything older is behind them too.
                break
            if await event_repository.get_meter_credit_timestamps(
                customer, previous.id, since=None
            ):
                return previous
        return meter

    async def reverse_credit(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Platform | User | Organization],
        id: uuid.UUID,
    ) -> Event:
        org_ids = await get_accessible_org_ids(session, auth_subject)
        event_repository = EventRepository.from_session(session)
        credit = await event_repository.get_reversible_meter_credit(id, org_ids)
        if credit is None or credit.customer is None:
            raise ResourceNotFound()

        await assert_organization_permission(
            session,
            auth_subject,
            credit.organization_id,
            OrganizationPermission.customers_manage,
        )

        if credit.timestamp < utc_now() - timedelta(days=_MAX_REVERSIBLE_DAYS):
            raise CustomerMeterCreditNotReversible(
                f"Credits can only be reversed within {_MAX_REVERSIBLE_DAYS} days."
            )

        customer = credit.customer
        meter = await MeterRepository.from_session(session).get_by_id(
            uuid.UUID(credit.user_metadata["meter_id"])
        )
        if meter is None:
            raise ResourceNotFound()

        await self.lock_credit(session, customer.id, meter.id)

        meter_reset = await event_repository.get_latest_meter_reset(customer, meter.id)
        invoiced = await credit_reducer_service.is_billed(
            session, customer, meter.id, credit
        )
        if invoiced or (
            meter_reset is not None and credit.ingested_at < meter_reset.timestamp
        ):
            raise CustomerMeterCreditNotReversible(
                "Credits from a previous billing period can't be reversed."
            )

        if await event_repository.get_meter_credit_reversal(credit) is not None:
            raise CustomerMeterCreditNotReversible(
                "These credits have already been reversed."
            )

        # customer_meter.balance can be stale, it only refreshes when a recent event arrives.
        credit_balance = await self._get_credit_balance(session, customer, meter)
        usage_units = await self._get_usage_units(session, customer, meter, redis=redis)
        unused_rollover, unused_non_rollover = credit_balance.unused_after(usage_units)
        unused = (
            unused_rollover if credit.user_metadata["rollover"] else unused_non_rollover
        )
        units = min(Decimal(str(credit.user_metadata["units"])), unused)
        if units == 0:
            raise CustomerMeterCreditNotReversible(
                "These credits have already been used."
            )

        event = build_system_event(
            SystemEvent.meter_credited,
            customer=customer,
            organization=customer.organization,
            metadata={
                "meter_id": str(meter.id),
                "units": -float(units),
                "rollover": credit.user_metadata["rollover"],
                "reason": "manual",
            },
        )
        event.parent_id = credit.id
        event.root_id = credit.root_id
        await event_service.create_event(session, event)

        await CustomerMeterRepository.from_session(session).ensure_exists(
            customer.id, meter.id
        )
        enqueue_job("customer.state_changed", customer.id)
        await self.refresh_subscription_meters(session, customer)

        loaded = await event_repository.get_by_id_with_eager(event.id)
        assert loaded is not None
        return loaded

    async def get_rollover_units(
        self,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        *,
        cutoff: datetime | None = None,
    ) -> Decimal:
        rollover_units, _ = await self.get_unused_units(
            session, customer, meter, cutoff=cutoff
        )
        return rollover_units

    async def get_unused_units(
        self,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        *,
        cutoff: datetime | None = None,
    ) -> tuple[Decimal, Decimal]:
        """Credits left in the current meter window, as `(rollover, non_rollover)`.

        Usage draws from non-rollover credits first.
        """
        credit_balance, usage_units = await self._get_window_balance(
            session, customer, meter, cutoff=cutoff
        )
        return credit_balance.unused_after(usage_units)

    async def get_overdraft_units(
        self,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        *,
        cutoff: datetime | None = None,
    ) -> Decimal:
        """Units used beyond the credits in the current meter window."""
        credit_balance, usage_units = await self._get_window_balance(
            session, customer, meter, cutoff=cutoff
        )
        return credit_balance.overdraft_after(usage_units)

    async def _get_window_balance(
        self,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        *,
        cutoff: datetime | None,
    ) -> tuple[CreditBalance, Decimal]:
        """Credits and consumed usage of the current meter window."""
        usage_units = await self._get_usage_units(
            session, customer, meter, cutoff=cutoff
        )
        credit_balance = await self._get_credit_balance(
            session, customer, meter, cutoff=cutoff
        )
        return credit_balance, usage_units

    async def clamp_credit_debit(
        self,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        requested_units: int,
        *,
        rollover: bool,
    ) -> int:
        if requested_units <= 0:
            return 0
        credit_balance = await self._get_credit_balance(session, customer, meter)
        return min(
            requested_units,
            int(credit_balance.available_for_debit(rollover=rollover)),
        )

    async def _get_usage_units(
        self,
        session: AsyncReadSession,
        customer: Customer,
        meter: Meter,
        *,
        redis: Redis | None = None,
        cutoff: datetime | None = None,
    ) -> Decimal:
        """The customer's usage since the meter's latest reset before `cutoff`."""
        [(consumed_units, _)] = await reducer_service.get_customer_meter_units(
            session, redis, [(customer, meter.id)], cutoff=cutoff
        )
        return Decimal(0) if consumed_units is None else consumed_units

    async def _get_credit_balance(
        self,
        session: AsyncReadSession,
        customer: Customer,
        meter: Meter,
        *,
        cutoff: datetime | None = None,
    ) -> CreditBalance:
        event_repository = EventRepository.from_session(session)
        reset = await event_repository.get_latest_meter_reset(
            customer, meter.id, cutoff=cutoff
        )
        (
            non_rollover,
            rollover,
            overdraft,
        ) = await event_repository.get_meter_credit_totals_by_pool(
            customer,
            meter.id,
            since=None if reset is None else reset.timestamp,
            cutoff=cutoff,
        )
        return CreditBalance(
            non_rollover=non_rollover, rollover=rollover, overdraft=overdraft
        )


customer_meter = CustomerMeterService()
