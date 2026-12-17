from collections.abc import Collection, Sequence
from datetime import datetime
from typing import NamedTuple, cast
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    ColumnExpressionArgument,
    Select,
    and_,
    any_,
    exists,
    func,
    or_,
    select,
    update,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased, contains_eager

from polar.authz.types import AccessibleOrganizationID
from polar.kit.repository import (
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
    RepositorySortingMixin,
    SortingClause,
)
from polar.kit.repository.base import Options
from polar.kit.utils import utc_now
from polar.meter.repository import MeterRepository
from polar.models import CatalogMigration, Customer, CustomerMeter, Meter
from polar.subscription.repository import SubscriptionRepository

from .sorting import CustomerMeterSortProperty


class RetiredMeterCustomerCount(NamedTuple):
    live_meter_id: UUID
    external_id: str
    name: str
    customers: int


class CustomerMeterRepository(
    RepositorySortingMixin[CustomerMeter, CustomerMeterSortProperty],
    RepositorySoftDeletionIDMixin[CustomerMeter, UUID],
    RepositorySoftDeletionMixin[CustomerMeter],
    RepositoryBase[CustomerMeter],
):
    model = CustomerMeter

    async def get_all_by_customer(
        self, customer_id: UUID, *, options: Options = ()
    ) -> Sequence[CustomerMeter]:
        statement = (
            self.get_base_statement()
            .where(CustomerMeter.customer_id == customer_id)
            .options(*options)
            .order_by(
                CustomerMeter.created_at.asc(),
            )
        )
        return await self.get_all(statement)

    async def has_previous_meter_versions(
        self,
        customer_id: UUID | None = None,
        *,
        email: str | None = None,
        organization_id: UUID | None = None,
    ) -> bool:
        """Whether the customer, by ID or by email in the organization, has a
        customer meter on a meter that isn't current."""
        clause = exists().where(
            CustomerMeter.meter_id == Meter.id,
            ~CustomerMeter.is_deleted,
            Meter.is_current.is_(False),
            Meter.external_id.is_not(None),
        )
        if customer_id is not None:
            clause = clause.where(CustomerMeter.customer_id == customer_id)
        else:
            assert email is not None
            assert organization_id is not None
            clause = clause.where(
                CustomerMeter.customer_id == Customer.id,
                func.lower(Customer.email) == email.lower(),
                Customer.organization_id == organization_id,
                ~Customer.is_deleted,
            )
        return bool(await self.session.scalar(select(clause)))

    async def get_meter_versions(
        self, customer_id: UUID, external_ids: Collection[str]
    ) -> dict[str, set[UUID]]:
        """The meters the customer has a customer meter on, by `external_id`."""
        statement = (
            select(Meter.external_id, Meter.id)
            .join(CustomerMeter, CustomerMeter.meter_id == Meter.id)
            .where(
                CustomerMeter.customer_id == customer_id,
                ~CustomerMeter.is_deleted,
                Meter.external_id.in_(external_ids),
            )
        )
        versions: dict[str, set[UUID]] = {}
        for external_id, meter_id in await self.session.execute(statement):
            versions.setdefault(cast(str, external_id), set()).add(meter_id)
        return versions

    async def get_by_customer_and_meter(
        self,
        customer_id: UUID,
        meter_id: UUID,
        *,
        options: Options = (),
    ) -> CustomerMeter | None:
        statement = (
            self.get_base_statement()
            .where(
                CustomerMeter.customer_id == customer_id,
                CustomerMeter.meter_id == meter_id,
            )
            .options(*options)
        )
        return await self.get_one_or_none(statement)

    async def get_by_customer_and_meter_for_update(
        self,
        customer_id: UUID,
        meter_id: UUID,
        *,
        nowait: bool = True,
        options: Options = (),
    ) -> CustomerMeter | None:
        """
        Get CustomerMeter with FOR UPDATE lock.

        This serializes concurrent meter updates and ensures that when the lock
        is acquired, the transaction sees all previously committed changes.

        Args:
            nowait: If True (default), raise error instead of waiting for lock.
                    Worker tasks should use True and retry on lock failure.
        """
        statement = (
            self.get_base_statement()
            .where(
                CustomerMeter.customer_id == customer_id,
                CustomerMeter.meter_id == meter_id,
            )
            .options(*options)
            .with_for_update(nowait=nowait, of=CustomerMeter)
        )
        return await self.get_one_or_none(statement)

    async def get_or_create(
        self,
        customer: Customer,
        meter: Meter,
        *,
        activated_at: datetime | None = None,
    ) -> CustomerMeter:
        customer_meter = await self.get_by_customer_and_meter_for_update(
            customer.id, meter.id
        )
        if customer_meter is not None:
            return customer_meter

        customer_meter = CustomerMeter(
            customer=customer, meter=meter, activated_at=activated_at
        )
        try:
            async with self.session.begin_nested():
                self.session.add(customer_meter)
                await self.session.flush()
        except IntegrityError:
            customer_meter = await self.get_by_customer_and_meter_for_update(
                customer.id, meter.id
            )
            if customer_meter is not None:
                return customer_meter
            raise
        return customer_meter

    async def get_unactivated_meters(
        self, customer_ids: Collection[UUID]
    ) -> Sequence[Meter]:
        unactivated_meter_ids = (
            self.get_base_statement()
            .with_only_columns(CustomerMeter.meter_id)
            .where(
                CustomerMeter.customer_id.in_(customer_ids),
                CustomerMeter.activated_at.is_(None),
            )
        )
        result = await self.session.execute(
            select(Meter).where(
                Meter.id.in_(unactivated_meter_ids),
                MeterRepository.get_active_clause(),
            )
        )
        return result.scalars().all()

    async def activate(self, meter_id: UUID, customer_ids: Collection[UUID]) -> None:
        await self.session.execute(
            update(CustomerMeter)
            .where(
                CustomerMeter.meter_id == meter_id,
                CustomerMeter.customer_id.in_(customer_ids),
                CustomerMeter.activated_at.is_(None),
                CustomerMeter.deleted_at.is_(None),
            )
            .values(activated_at=utc_now())
        )

    def get_statement_by_org_ids(
        self, org_ids: set[AccessibleOrganizationID]
    ) -> Select[CustomerMeter]:
        return (
            self.get_base_statement()
            .join(CustomerMeter.customer)
            .options(
                contains_eager(CustomerMeter.customer).joinedload(
                    Customer.organization
                ),
            )
            .where(Customer.organization_id.in_(org_ids))
        )

    def get_sorting_clause(self, property: CustomerMeterSortProperty) -> SortingClause:
        match property:
            case CustomerMeterSortProperty.created_at:
                return self.model.created_at
            case CustomerMeterSortProperty.modified_at:
                return self.model.modified_at
            case CustomerMeterSortProperty.customer_id:
                return self.model.customer_id
            case CustomerMeterSortProperty.customer_name:
                return Customer.name
            case CustomerMeterSortProperty.meter_id:
                return self.model.meter_id
            case CustomerMeterSortProperty.meter_name:
                return Meter.name
            case CustomerMeterSortProperty.consumed_units:
                return self.model.consumed_units
            case CustomerMeterSortProperty.credited_units:
                return self.model.credited_units
            case CustomerMeterSortProperty.balance:
                return self.model.balance

    async def get_retired_meter_customer_ids(
        self,
        organization_id: UUID,
        *,
        limit: int,
        customer_ids: Sequence[UUID] | None = None,
        after_id: UUID | None = None,
    ) -> Sequence[UUID]:
        """Ids of the customers with a meter on an archived version whose
        `external_id` has a live version and that none of their subscriptions
        uses, in id order. Customers with a subscription the migration switches
        are left to its renewal."""
        statement = self._get_retired_meter_customers_statement(
            organization_id, customer_ids=customer_ids
        ).order_by(CustomerMeter.customer_id)
        if after_id is not None:
            statement = statement.where(CustomerMeter.customer_id > after_id)
        result = await self.session.execute(statement.limit(limit))
        return result.scalars().all()

    async def count_retired_meter_customers(
        self, organization_id: UUID, *, customer_ids: Sequence[UUID] | None = None
    ) -> int:
        """Like `get_retired_meter_customer_ids`, counting only the meters with
        a positive balance."""
        statement = self._get_retired_meter_customers_statement(
            organization_id, customer_ids=customer_ids
        ).where(CustomerMeter.balance > 0, ~self._recounted_by_migration_clause())
        count = await self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        return count or 0

    async def count_retired_meter_customers_by_meter(
        self, organization_id: UUID, *, customer_ids: Sequence[UUID] | None = None
    ) -> Sequence[RetiredMeterCustomerCount]:
        """Like `count_retired_meter_customers`, per live meter, by meter name."""
        live_meter = aliased(Meter)
        statement = (
            self._get_retired_meter_customers_statement(
                organization_id, customer_ids=customer_ids
            )
            .where(CustomerMeter.balance > 0, ~self._recounted_by_migration_clause())
            .join(live_meter, and_(*self._live_meter_clauses(live_meter)))
            .with_only_columns(
                live_meter.id,
                live_meter.external_id,
                live_meter.name,
                func.count(CustomerMeter.customer_id.distinct()),
            )
            .group_by(live_meter.id)
            .order_by(live_meter.name, live_meter.id)
        )
        result = await self.session.execute(statement)
        return [RetiredMeterCustomerCount._make(row) for row in result.all()]

    def _get_retired_meter_customers_statement(
        self, organization_id: UUID, *, customer_ids: Sequence[UUID] | None
    ) -> Select[UUID]:
        statement = (
            select(CustomerMeter.customer_id)
            .join(Customer, Customer.id == CustomerMeter.customer_id)
            .join(Meter, Meter.id == CustomerMeter.meter_id)
            .where(
                Customer.organization_id == organization_id,
                Customer.deleted_at.is_(None),
                CustomerMeter.deleted_at.is_(None),
                self._retired_meter_clause(),
                ~self._meter_used_by_customer_clause(),
                ~SubscriptionRepository.from_session(
                    self.session
                ).get_customer_switching_subscription_clause(CustomerMeter.customer_id),
            )
            .distinct()
        )
        if customer_ids is not None:
            statement = statement.where(CustomerMeter.customer_id.in_(customer_ids))
        return statement

    async def get_retired_meters_with_live_versions(
        self, customer_id: UUID
    ) -> Sequence[tuple[Meter, Meter]]:
        live_meter = aliased(Meter)
        statement = (
            select(Meter, live_meter)
            .join(CustomerMeter, CustomerMeter.meter_id == Meter.id)
            .join(live_meter, and_(*self._live_meter_clauses(live_meter)))
            .where(
                CustomerMeter.customer_id == customer_id,
                CustomerMeter.deleted_at.is_(None),
                ~Meter.is_current,
                Meter.deleted_at.is_(None),
                ~self._meter_used_by_customer_clause(),
            )
            .order_by(Meter.id)
        )
        result = await self.session.execute(statement)
        return [(meter, live) for meter, live in result.tuples()]

    def _meter_used_by_customer_clause(self) -> ColumnElement[bool]:
        return SubscriptionRepository.from_session(
            self.session
        ).get_meter_used_by_customer_clause(
            CustomerMeter.customer_id, CustomerMeter.meter_id
        )

    @staticmethod
    def _recounted_by_migration_clause() -> ColumnElement[bool]:
        """A finished migration that covers the customer started after the
        meter's balance last changed. Its run recounted the balance from the
        events, which can disagree with the saved one, and moved what it could."""
        return exists().where(
            CatalogMigration.organization_id == Customer.organization_id,
            CatalogMigration.deleted_at.is_(None),
            CatalogMigration.completed_at.is_not(None),
            CatalogMigration.created_at
            > func.coalesce(CustomerMeter.modified_at, CustomerMeter.created_at),
            or_(
                CatalogMigration.customer_ids.is_(None),
                CustomerMeter.customer_id == any_(CatalogMigration.customer_ids),
            ),
        )

    @staticmethod
    def _retired_meter_clause() -> ColumnElement[bool]:
        live_meter = aliased(Meter)
        return and_(
            ~Meter.is_current,
            Meter.deleted_at.is_(None),
            Meter.external_id.is_not(None),
            exists().where(*CustomerMeterRepository._live_meter_clauses(live_meter)),
        )

    @staticmethod
    def _live_meter_clauses(
        live_meter: type[Meter],
    ) -> tuple[ColumnExpressionArgument[bool], ...]:
        """`live_meter` is the live version of the joined `Meter`."""
        return (
            live_meter.organization_id == Meter.organization_id,
            live_meter.external_id == Meter.external_id,
            live_meter.is_current,
            live_meter.deleted_at.is_(None),
            live_meter.archived_at.is_(None),
        )
