from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, NamedTuple
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import (
    ColumnElement,
    ColumnExpressionArgument,
    Select,
    String,
    and_,
    case,
    cast,
    func,
    or_,
    select,
)
from sqlalchemy.orm import aliased, contains_eager, undefer, with_polymorphic
from sqlalchemy.orm.attributes import set_committed_value
from sqlalchemy.orm.strategy_options import joinedload, raiseload, selectinload

from polar.auth.models import (
    AuthSubject,
    Member,
    Organization,
    User,
    is_customer,
    is_member,
    is_organization,
    is_user,
)
from polar.auth.models import (
    Customer as AuthCustomer,
)
from polar.auth.permission import OrganizationPermission
from polar.authz.repository import select_accessible_org_ids
from polar.email.deduplication import (
    subscription_renewal_reminder_key_sql,
    subscription_trial_conversion_reminder_key_sql,
)
from polar.enums import SubscriptionRecurringInterval
from polar.kit.repository import (
    Options,
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
    RepositorySortingMixin,
    SortingClause,
)
from polar.models import (
    Benefit,
    BenefitGrant,
    Customer,
    CustomerSeat,
    Discount,
    Product,
    ProductPrice,
    ProductPriceMeteredTiers,
    ProductPriceMeteredUnit,
    Subscription,
    SubscriptionBulkUpdate,
    SubscriptionMeter,
    SubscriptionProductPrice,
    SubscriptionUpdate,
)
from polar.models.benefit import BenefitType
from polar.models.customer_seat import SeatStatus
from polar.models.email_log import EmailLog
from polar.models.subscription import SubscriptionStatus
from polar.product.guard import is_metered_price

from .sorting import SubscriptionSortProperty

if TYPE_CHECKING:
    from sqlalchemy.orm.strategy_options import _AbstractLoad


@dataclass
class CustomerSubscriptionProductPrice:
    """
    Result of looking up a customer's subscription product price for a meter.

    Contains the paying customer ID (which may be different from the queried customer
    if they are a seat holder) and the associated subscription product price.

    The full customer object can be accessed via subscription_product_price.subscription.customer.
    """

    customer_id: UUID
    subscription_product_price: SubscriptionProductPrice


class CatalogMigrationProductCounts(NamedTuple):
    live_product_id: UUID
    external_id: str
    name: str
    movable: int
    canceling: int
    switching: int
    changing: int


class SubscriptionRepository(
    RepositorySortingMixin[Subscription, SubscriptionSortProperty],
    RepositorySoftDeletionIDMixin[Subscription, UUID],
    RepositorySoftDeletionMixin[Subscription],
    RepositoryBase[Subscription],
):
    model = Subscription

    def _get_movable_clauses(self) -> tuple[ColumnExpressionArgument[bool], ...]:
        """Active, not canceling, and without a pending change."""
        return (
            Subscription.active,
            ~Subscription.cancel_at_period_end,
            ~sa.exists().where(
                SubscriptionUpdate.subscription_id == Subscription.id,
                SubscriptionUpdate.applied_at.is_(None),
                SubscriptionUpdate.deleted_at.is_(None),
            ),
        )

    def get_bulk_update_statement(
        self,
        organization_id: UUID,
        product_external_id: str,
        *,
        exclude_product_id: UUID,
        after_id: UUID | None = None,
    ) -> Select[Subscription]:
        """Active subscriptions of any version of a product that a bulk update can
        move: not canceling, and without a pending change."""
        statement = (
            self.get_base_statement()
            .join(Product, Product.id == Subscription.product_id)
            .where(
                Product.organization_id == organization_id,
                Product.external_id == product_external_id,
                Subscription.product_id != exclude_product_id,
                *self._get_movable_clauses(),
            )
        )
        if after_id is not None:
            statement = statement.where(Subscription.id > after_id)
        return statement

    def get_catalog_migration_statement(
        self,
        organization_id: UUID,
        *,
        customer_ids: Sequence[UUID] | None = None,
        after_id: UUID | None = None,
    ) -> Select[Subscription]:
        """Active subscriptions on an archived product version whose `external_id`
        has a live version: not canceling, and without a pending change."""
        statement = self._get_catalog_migration_base_statement(
            organization_id, customer_ids=customer_ids
        ).where(*self._get_movable_clauses())
        if after_id is not None:
            statement = statement.where(Subscription.id > after_id)
        return statement

    async def count_catalog_migration_by_product(
        self,
        organization_id: UUID,
        *,
        customer_ids: Sequence[UUID] | None = None,
    ) -> Sequence[CatalogMigrationProductCounts]:
        """Per live product, count the subscriptions a catalog migration moves,
        and split the ones it leaves alone into canceling, already switching to
        the live version, and with another change pending. By product name."""
        live_product = aliased(Product)
        switching = sa.exists().where(
            SubscriptionUpdate.subscription_id == Subscription.id,
            SubscriptionUpdate.applied_at.is_(None),
            SubscriptionUpdate.deleted_at.is_(None),
            SubscriptionUpdate.product_id == live_product.id,
        )
        movable = sa.and_(*self._get_movable_clauses())
        canceling = Subscription.cancel_at_period_end
        statement = (
            self._get_catalog_migration_base_statement(
                organization_id, customer_ids=customer_ids
            )
            .join(live_product, sa.and_(*self._get_live_version_clauses(live_product)))
            .with_only_columns(
                live_product.id,
                live_product.external_id,
                live_product.name,
                sa.func.count().filter(movable),
                sa.func.count().filter(~movable, canceling),
                sa.func.count().filter(~movable, ~canceling, switching),
                sa.func.count().filter(~movable, ~canceling, ~switching),
            )
            .group_by(live_product.id)
            .order_by(live_product.name, live_product.id)
        )
        result = await self.session.execute(statement)
        return [CatalogMigrationProductCounts._make(row) for row in result.all()]

    def _get_catalog_migration_base_statement(
        self, organization_id: UUID, *, customer_ids: Sequence[UUID] | None
    ) -> Select[Subscription]:
        """Active subscriptions on an archived product version whose `external_id`
        has a live version."""
        live_product = aliased(Product)
        statement = (
            self.get_base_statement()
            .join(Product, Product.id == Subscription.product_id)
            .where(
                Product.organization_id == organization_id,
                Product.external_id.is_not(None),
                ~Product.is_current,
                sa.exists().where(*self._get_live_version_clauses(live_product)),
                Subscription.active,
            )
        )
        if customer_ids is not None:
            statement = statement.where(Subscription.customer_id.in_(customer_ids))
        return statement

    def _get_live_version_clauses(
        self, live_product: type[Product]
    ) -> tuple[ColumnExpressionArgument[bool], ...]:
        """`live_product` is the live version of the joined `Product`."""
        return (
            live_product.organization_id == Product.organization_id,
            live_product.external_id == Product.external_id,
            live_product.is_current,
            ~live_product.is_archived,
            live_product.deleted_at.is_(None),
        )

    async def release_scheduler_lock(self, subscription: Subscription) -> Subscription:
        statement = (
            sa.update(Subscription)
            .where(Subscription.id == subscription.id)
            .values(scheduler_locked_at=None)
        )
        await self.session.execute(statement)
        return subscription

    async def list_active_by_customer(
        self, customer_id: UUID, *, options: Options = ()
    ) -> Sequence[Subscription]:
        statement = (
            self.get_base_statement()
            .where(
                Subscription.customer_id == customer_id,
                Subscription.active,
            )
            .options(*options)
        )
        return await self.get_all(statement)

    async def list_billable_by_customer(
        self, customer_id: UUID, *, options: Options = ()
    ) -> Sequence[Subscription]:
        statement = (
            self.get_base_statement()
            .where(
                Subscription.customer_id == customer_id,
                Subscription.status.in_(SubscriptionStatus.billable_statuses()),
                Subscription.ended_at.is_(None),
            )
            .options(*options)
        )
        return await self.get_all(statement)

    async def list_cancelable_by_customer(
        self, customer_id: UUID, *, options: Options = ()
    ) -> Sequence[Subscription]:
        statement = (
            self.get_base_statement()
            .where(
                Subscription.customer_id == customer_id,
                Subscription.status.in_(SubscriptionStatus.cancelable_statuses()),
                Subscription.ended_at.is_(None),
            )
            .options(*options)
        )
        return await self.get_all(statement)

    async def is_meter_owned_by_other_subscription(
        self,
        subscription: Subscription,
        customer_id: UUID,
        meter_id: UUID,
        *,
        bills_meter: bool,
    ) -> bool:
        """Whether another billable subscription owns the customer's meter: the
        earliest that bills it, or the earliest that credits it when none bills
        it. A paused subscription doesn't renew, so it can't reset the meter."""
        other_bills_meter, other_credits_meter = self._meter_use_clauses(
            customer_id, meter_id
        )
        started_earlier = or_(
            Subscription.started_at < subscription.started_at,
            and_(
                Subscription.started_at == subscription.started_at,
                Subscription.id < subscription.id,
            ),
        )
        owns_meter = (
            and_(other_bills_meter, started_earlier)
            if bills_meter
            else or_(other_bills_meter, and_(other_credits_meter, started_earlier))
        )
        return await self._exists_other_billable(subscription, customer_id, owns_meter)

    async def is_meter_used_by_other_subscription(
        self, subscription: Subscription, customer_id: UUID, meter_id: UUID
    ) -> bool:
        """Whether another billable subscription of the customer bills or credits
        the meter."""
        bills_meter, credits_meter = self._meter_use_clauses(customer_id, meter_id)
        return await self._exists_other_billable(
            subscription, customer_id, or_(bills_meter, credits_meter)
        )

    async def is_meter_used_by_customer(
        self, customer_id: UUID, meter_id: UUID
    ) -> bool:
        """Whether a billable subscription of the customer bills or credits the
        meter."""
        statement = select(
            self.get_meter_used_by_customer_clause(customer_id, meter_id)
        )
        return bool(await self.session.scalar(statement))

    def get_meter_used_by_customer_clause(
        self,
        customer_id: UUID | ColumnExpressionArgument[UUID],
        meter_id: UUID | ColumnExpressionArgument[UUID],
    ) -> ColumnElement[bool]:
        """`is_meter_used_by_customer` as a clause, which can correlate to
        columns such as `CustomerMeter.customer_id`."""
        bills_meter, credits_meter = self._meter_use_clauses(customer_id, meter_id)
        return (
            self.get_base_statement()
            .where(
                self._customer_subscription_clause(customer_id),
                Subscription.billable,
                Subscription.ended_at.is_(None),
                or_(bills_meter, credits_meter),
            )
            .exists()
        )

    def _meter_use_clauses(
        self,
        customer_id: UUID | ColumnExpressionArgument[UUID],
        meter_id: UUID | ColumnExpressionArgument[UUID],
    ) -> tuple[ColumnElement[bool], ColumnElement[bool]]:
        """Correlated clauses: the subscription bills the customer's meter, and it
        credits it through a granted meter-credit benefit."""
        price = with_polymorphic(
            ProductPrice, [ProductPriceMeteredUnit, ProductPriceMeteredTiers]
        )
        bills_meter = (
            select(SubscriptionProductPrice.id)
            .join(
                price,
                price.id == SubscriptionProductPrice.product_price_id,
            )
            .where(
                SubscriptionProductPrice.subscription_id == Subscription.id,
                ~SubscriptionProductPrice.is_deleted,
                Subscription.customer_id == customer_id,
                price.is_metered,
                price.ProductPriceMeteredUnit.meter_id == meter_id,
            )
            .correlate_except(SubscriptionProductPrice, price)
            .exists()
        )
        credits_meter = (
            select(BenefitGrant.id)
            .join(Benefit, Benefit.id == BenefitGrant.benefit_id)
            .where(
                BenefitGrant.subscription_id == Subscription.id,
                BenefitGrant.customer_id == customer_id,
                BenefitGrant.is_granted,
                ~BenefitGrant.is_deleted,
                Benefit.type == BenefitType.meter_credit,
                Benefit.properties["meter_id"].as_string()
                == (
                    str(meter_id)
                    if isinstance(meter_id, UUID)
                    else cast(meter_id, String)
                ),
            )
            .correlate_except(BenefitGrant, Benefit)
            .exists()
        )
        return bills_meter, credits_meter

    def _customer_subscription_clause(
        self, customer_id: UUID | ColumnExpressionArgument[UUID]
    ) -> ColumnElement[bool]:
        """Subscriptions the customer pays for or holds a grant on, such as a
        seat. Narrows the scan before the correlated meter clauses."""
        return or_(
            Subscription.customer_id == customer_id,
            Subscription.id.in_(
                select(BenefitGrant.subscription_id)
                .where(BenefitGrant.customer_id == customer_id)
                .correlate_except(BenefitGrant)
            ),
        )

    async def _exists_other_billable(
        self,
        subscription: Subscription,
        customer_id: UUID,
        clause: ColumnElement[bool],
    ) -> bool:
        statement = select(
            self.get_base_statement()
            .where(
                self._customer_subscription_clause(customer_id),
                Subscription.id != subscription.id,
                Subscription.billable,
                Subscription.ended_at.is_(None),
                clause,
            )
            .exists()
        )
        return bool(await self.session.scalar(statement))

    async def get_metered_ids_by_customer(self, customer_id: UUID) -> Sequence[UUID]:
        """Ids of the customer's subscriptions that haven't ended and have meters."""
        statement = (
            self.get_base_statement()
            .with_only_columns(Subscription.id)
            .join(
                SubscriptionMeter, SubscriptionMeter.subscription_id == Subscription.id
            )
            .where(
                Subscription.customer_id == customer_id,
                Subscription.ended_at.is_(None),
            )
            .distinct()
        )
        result = await self.session.execute(statement)
        return result.scalars().all()

    async def list_payable_by_customer(
        self, customer_id: UUID, *, options: Options = ()
    ) -> Sequence[Subscription]:
        statement = (
            self.get_base_statement()
            .where(
                Subscription.customer_id == customer_id,
                Subscription.requires_payment_method,
                Subscription.ended_at.is_(None),
            )
            .options(*options)
        )
        return await self.get_all(statement)

    async def list_requiring_payment_method(
        self, payment_method_id: UUID, *, options: Options = ()
    ) -> Sequence[Subscription]:
        statement = (
            self.get_base_statement()
            .where(
                Subscription.payment_method_id == payment_method_id,
                Subscription.requires_payment_method,
                Subscription.ended_at.is_(None),
            )
            .options(*options)
        )
        return await self.get_all(statement)

    async def list_ids_requiring_payment_method(
        self, payment_method_id: UUID
    ) -> Sequence[UUID]:
        statement = (
            self.get_base_statement()
            .with_only_columns(Subscription.id)
            .where(
                Subscription.payment_method_id == payment_method_id,
                Subscription.requires_payment_method,
                Subscription.ended_at.is_(None),
            )
        )
        result = await self.session.execute(statement)
        return result.scalars().all()

    def get_cancelable_by_organization_statement(
        self, organization_id: UUID, *, options: Options = ()
    ) -> Select[Subscription]:
        return (
            self.get_base_statement()
            .where(
                Subscription.organization_id == organization_id,
                Subscription.status.in_(SubscriptionStatus.cancelable_statuses()),
                Subscription.ended_at.is_(None),
            )
            .options(*options)
        )

    async def get_all_by_customer(
        self, customer_id: UUID, *, options: Options = ()
    ) -> Sequence[Subscription]:
        statement = (
            self.get_base_statement(include_deleted=True)
            .where(Subscription.customer_id == customer_id)
            .options(*options)
        )
        return await self.get_all(statement)

    async def get_ids_by_product(self, product_id: UUID) -> Sequence[UUID]:
        statement = select(Subscription.id).where(
            Subscription.product_id == product_id,
            ~Subscription.is_deleted,
        )
        result = await self.session.execute(statement)
        return result.scalars().all()

    async def exists_live_by_customer_and_product(
        self, customer_id: UUID, product_id: UUID
    ) -> bool:
        # "Live" = could still bill: not canceled/unpaid/incomplete, not ended.
        dead_statuses = (
            SubscriptionStatus.revoked_statuses()
            | SubscriptionStatus.incomplete_statuses()
        )
        statement = (
            select(Subscription.id)
            .where(
                Subscription.customer_id == customer_id,
                Subscription.product_id == product_id,
                Subscription.status.not_in(dead_statuses),
                Subscription.ended_at.is_(None),
                ~Subscription.is_deleted,
            )
            .limit(1)
        )
        result = await self.session.execute(statement)
        return result.first() is not None

    async def get_churn_breakdown(
        self,
        organization_id: UUID,
        *,
        since: datetime,
    ) -> tuple[int, int]:
        """(voluntary, involuntary) counts of subscriptions ended since the
        cutoff.

        Involuntary means the subscription ended while past due on payment
        (`past_due_at` is set on entering dunning and cleared on recovery, so
        it survives on subscriptions revoked for payment failure). Everything
        else counts as voluntary, including immediate cancellations without a
        stated reason.
        """
        involuntary = case(
            (Subscription.past_due_at.is_not(None), 1),
            else_=0,
        )
        statement = (
            select(
                func.coalesce(func.sum(involuntary), 0),
                func.count(Subscription.id),
            )
            .join(Product, Product.id == Subscription.product_id)
            .where(
                Product.organization_id == organization_id,
                Subscription.ended_at.is_not(None),
                Subscription.ended_at >= since,
                ~Subscription.is_deleted,
            )
        )
        result = await self.session.execute(statement)
        row = result.one()
        involuntary_count, total = int(row[0]), int(row[1])
        return total - involuntary_count, involuntary_count

    async def list_recently_ended(
        self,
        organization_id: UUID,
        *,
        since: datetime,
        until: datetime | None = None,
        limit: int,
    ) -> tuple[Sequence[Subscription], int]:
        """Subscriptions that ended in [since, until), most recent first, with
        customer and product loaded. Second element is the window's total, so
        callers can say "showing N of M" when the limit truncates."""
        window: tuple[ColumnElement[bool], ...] = (
            Subscription.organization_id == organization_id,
            Subscription.ended_at.is_not(None),
            Subscription.ended_at >= since,
        )
        if until is not None:
            window = (*window, Subscription.ended_at < until)
        statement = (
            self.get_base_statement()
            .where(*window)
            .options(
                joinedload(Subscription.customer),
                joinedload(Subscription.product),
            )
            .order_by(Subscription.ended_at.desc())
            .limit(limit)
        )
        count = await self.count(self.get_base_statement().where(*window))
        return await self.get_all(statement), count

    async def get_active_customer_ids_by_product(
        self, product_id: UUID, *, limit: int | None = None
    ) -> Sequence[UUID]:
        statement = (
            select(Subscription.customer_id)
            .where(
                Subscription.product_id == product_id,
                Subscription.active,
                ~Subscription.is_deleted,
            )
            .distinct()
        )
        if limit is not None:
            statement = statement.limit(limit)
        result = await self.session.execute(statement)
        return result.scalars().all()

    async def count_customers_by_meters(
        self, organization_id: UUID, meter_ids: Sequence[UUID]
    ) -> dict[UUID, int]:
        if not meter_ids:
            return {}
        subscribed = (
            select(
                SubscriptionMeter.meter_id.label("meter_id"),
                Subscription.customer_id.label("customer_id"),
            )
            .join(
                SubscriptionMeter, SubscriptionMeter.subscription_id == Subscription.id
            )
            .where(
                Subscription.organization_id == organization_id,
                SubscriptionMeter.meter_id.in_(meter_ids),
                Subscription.status.in_(SubscriptionStatus.billable_statuses()),
                ~Subscription.is_deleted,
            )
        )
        granted = (
            select(
                sa.cast(Benefit.properties["meter_id"].as_string(), sa.Uuid).label(
                    "meter_id"
                ),
                BenefitGrant.customer_id.label("customer_id"),
            )
            .join(Benefit, BenefitGrant.benefit_id == Benefit.id)
            .where(
                Benefit.organization_id == organization_id,
                Benefit.type == BenefitType.meter_credit,
                Benefit.properties["meter_id"]
                .as_string()
                .in_([str(meter_id) for meter_id in meter_ids]),
                BenefitGrant.is_granted,
                ~BenefitGrant.is_deleted,
            )
        )
        # The union keeps each (meter, customer) pair once, so a customer with both counts once
        customers = sa.union(subscribed, granted).subquery()
        statement = select(customers.c.meter_id, func.count()).group_by(
            customers.c.meter_id
        )
        result = await self.session.execute(statement)
        return {meter_id: count for meter_id, count in result.tuples()}

    async def get_by_id_and_organization(
        self,
        id: UUID,
        organization_id: UUID,
        *,
        options: Options = (),
    ) -> Subscription | None:
        statement = (
            self.get_base_statement()
            .where(
                Subscription.id == id,
                Subscription.organization_id == organization_id,
            )
            .options(joinedload(Subscription.product), *options)
        )
        return await self.get_one_or_none(statement)

    async def get_by_checkout_id(
        self, checkout_id: UUID, *, options: Options = ()
    ) -> Subscription | None:
        statement = (
            self.get_base_statement()
            .where(Subscription.checkout_id == checkout_id)
            .options(*options)
        )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def get_readable_by_id(
        self,
        auth_subject: AuthSubject[User | Organization | Customer | Member],
        id: UUID,
        *,
        options: Options = (),
        for_update: bool = False,
    ) -> Subscription | None:
        statement = (
            self.get_readable_statement(auth_subject)
            .where(Subscription.id == id)
            .options(*options)
        )
        if for_update:
            statement = statement.with_for_update(of=Subscription)
        return await self.get_one_or_none(statement)

    async def get_readable_by_checkout_id(
        self,
        auth_subject: AuthSubject[User | Organization | Customer | Member],
        checkout_id: UUID,
        *,
        options: Options = (),
    ) -> Subscription | None:
        statement = (
            self.get_readable_statement(auth_subject)
            .where(Subscription.checkout_id == checkout_id)
            .options(*options)
        )
        return await self.get_one_or_none(statement)

    def get_eager_options(
        self, *, product_load: "_AbstractLoad | None" = None
    ) -> Options:
        if product_load is None:
            product_load = joinedload(Subscription.product)
        return (
            joinedload(Subscription.customer).joinedload(Customer.organization),
            joinedload(Subscription.organization),
            product_load.options(
                undefer(Product.is_deletable),
                joinedload(Product.organization),
                selectinload(Product.product_medias),
                selectinload(Product.attached_custom_fields),
            ),
            selectinload(Subscription.meters).joinedload(SubscriptionMeter.meter),
            joinedload(Subscription.pending_update),
        )

    def get_readable_statement(
        self, auth_subject: AuthSubject[User | Organization | Customer | Member]
    ) -> Select[Subscription]:
        statement = self.get_base_statement()

        if is_user(auth_subject):
            statement = statement.where(
                Subscription.organization_id.in_(
                    select_accessible_org_ids(
                        auth_subject, permission=OrganizationPermission.sales_read
                    )
                )
            )
        elif is_organization(auth_subject):
            statement = statement.where(
                Subscription.organization_id == auth_subject.subject.id,
            )
        elif is_customer(auth_subject):
            customer = auth_subject.subject
            statement = statement.where(
                Subscription.customer_id == customer.id,
                ~Subscription.is_deleted,
            )
        elif is_member(auth_subject):
            member = auth_subject.subject
            statement = statement.where(
                Subscription.customer_id == member.customer_id,
                ~Subscription.is_deleted,
            )

        return statement

    def get_claimed_subscriptions_statement(
        self, auth_subject: AuthSubject[AuthCustomer | Member]
    ) -> Select[Subscription]:
        """Get subscriptions where the customer has a claimed seat."""
        statement = self.get_base_statement().join(
            CustomerSeat, CustomerSeat.subscription_id == Subscription.id
        )

        if is_member(auth_subject):
            statement = statement.where(
                CustomerSeat.member_id == auth_subject.subject.id,
                CustomerSeat.status == SeatStatus.claimed,
            )
        else:
            statement = statement.where(
                CustomerSeat.customer_id == auth_subject.subject.id,
                CustomerSeat.status == SeatStatus.claimed,
            )

        return statement

    async def get_subscriptions_needing_renewal_reminder(
        self,
        now: datetime,
        reminder_window_end: datetime,
        *,
        options: Options = (),
    ) -> Sequence[Subscription]:
        """
        Find active subscriptions with long billing cycles (> 180 days)
        whose current_period_end is within the next 30 days,
        and where no matching EmailLog row exists for dedup.
        """
        # Long billing cycle conditions:
        # - year (any count)
        # - month with count >= 6
        # - week with count >= 25
        # - day with count >= 180
        long_cycle_condition = or_(
            Subscription.recurring_interval == SubscriptionRecurringInterval.year,
            and_(
                Subscription.recurring_interval == SubscriptionRecurringInterval.month,
                Subscription.recurring_interval_count >= 6,
            ),
            and_(
                Subscription.recurring_interval == SubscriptionRecurringInterval.week,
                Subscription.recurring_interval_count >= 25,
            ),
            and_(
                Subscription.recurring_interval == SubscriptionRecurringInterval.day,
                Subscription.recurring_interval_count >= 180,
            ),
        )

        # Dedup: NOT EXISTS in email_logs for this subscription + template
        dedup_subquery = (
            select(EmailLog.id)
            .where(
                EmailLog.email_template == "subscription_renewal_reminder",
                EmailLog.deduplication_key
                == subscription_renewal_reminder_key_sql(
                    Subscription.id, Subscription.current_period_end
                ),
            )
            .correlate(Subscription)
            .exists()
        )

        statement = (
            self.get_base_statement()
            .where(
                Subscription.status == SubscriptionStatus.active,
                ~Subscription.cancel_at_period_end,
                ~Subscription.pause_at_period_end,
                Subscription.current_period_end.isnot(None),
                Subscription.current_period_end > now,
                Subscription.current_period_end <= reminder_window_end,
                long_cycle_condition,
                ~dedup_subquery,
            )
            .options(*options)
        )
        return await self.get_all(statement)

    async def get_subscriptions_needing_trial_conversion_reminder(
        self,
        now: datetime,
        *,
        options: Options = (),
    ) -> Sequence[Subscription]:
        """
        Find trialing subscriptions whose trial ends within the appropriate
        window, and where no matching EmailLog row exists for dedup.

        - Trials >= 3 days: send reminder 3 days before trial ends
        - Trials >= 1 day but < 3 days: send reminder 1 day before trial ends
        - Trials < 1 day: skip entirely
        """
        one_day_from_now = now + timedelta(days=1)
        three_days_from_now = now + timedelta(days=3)

        # Dedup: NOT EXISTS in email_logs for this subscription + trial end. The
        # payment-method-required email shares this key, so either one counts.
        dedup_subquery = (
            select(EmailLog.id)
            .where(
                EmailLog.email_template.in_(
                    (
                        "subscription_trial_conversion_reminder",
                        "subscription_trial_payment_method_required",
                    )
                ),
                EmailLog.deduplication_key
                == subscription_trial_conversion_reminder_key_sql(
                    Subscription.id, Subscription.trial_end
                ),
            )
            .correlate(Subscription)
            .exists()
        )

        # Trial duration condition:
        # If trial >= 3 days: trial_end within next 3 days
        # If trial >= 1 day but < 3 days: trial_end within next 1 day
        trial_duration = sa.func.extract(
            "epoch", Subscription.trial_end - Subscription.trial_start
        )
        three_days_seconds = 3 * 24 * 60 * 60
        one_day_seconds = 1 * 24 * 60 * 60

        trial_window_condition = or_(
            # Long trials (>= 3 days): remind 3 days before
            and_(
                trial_duration >= three_days_seconds,
                Subscription.trial_end > now,
                Subscription.trial_end <= three_days_from_now,
            ),
            # Short trials (>= 1 day, < 3 days): remind 1 day before
            and_(
                trial_duration >= one_day_seconds,
                trial_duration < three_days_seconds,
                Subscription.trial_end > now,
                Subscription.trial_end <= one_day_from_now,
            ),
        )

        statement = (
            self.get_base_statement()
            .where(
                Subscription.status == SubscriptionStatus.trialing,
                ~Subscription.cancel_at_period_end,
                Subscription.trial_start.isnot(None),
                Subscription.trial_end.isnot(None),
                trial_window_condition,
                ~dedup_subquery,
            )
            .options(*options)
        )
        return await self.get_all(statement)

    async def get_grace_expired_past_due_ids(self, now: datetime) -> Sequence[UUID]:
        grace_period_days = Organization.subscription_settings[
            "benefit_revocation_grace_period"
        ].as_integer()

        active_grant_exists = (
            select(BenefitGrant.id)
            .where(
                BenefitGrant.subscription_id == Subscription.id,
                BenefitGrant.granted_at.is_not(None),
                BenefitGrant.revoked_at.is_(None),
                BenefitGrant.deleted_at.is_(None),
            )
            .correlate(Subscription)
            .exists()
        )

        statement = (
            select(Subscription.id)
            .join(Organization, Organization.id == Subscription.organization_id)
            .where(
                Subscription.status.in_(
                    [SubscriptionStatus.past_due, SubscriptionStatus.unpaid]
                ),
                Subscription.past_due_at.is_not(None),
                grace_period_days > 0,
                Subscription.past_due_at + grace_period_days * timedelta(days=1)
                <= sa.literal(now, sa.TIMESTAMP(timezone=True)),
                active_grant_exists,
                ~Subscription.is_deleted,
            )
        )
        result = await self.session.execute(statement)
        return result.scalars().all()

    def get_sorting_clause(self, property: SubscriptionSortProperty) -> SortingClause:
        match property:
            case SubscriptionSortProperty.customer:
                return Customer.email
            case SubscriptionSortProperty.status:
                return case(
                    (Subscription.status == SubscriptionStatus.incomplete, 1),
                    (
                        Subscription.status == SubscriptionStatus.incomplete_expired,
                        2,
                    ),
                    (Subscription.status == SubscriptionStatus.trialing, 3),
                    (
                        Subscription.status == SubscriptionStatus.active,
                        case(
                            (~Subscription.cancel_at_period_end, 4),
                            (Subscription.cancel_at_period_end, 5),
                        ),
                    ),
                    (Subscription.status == SubscriptionStatus.paused, 6),
                    (Subscription.status == SubscriptionStatus.past_due, 7),
                    (Subscription.status == SubscriptionStatus.trial_ended, 8),
                    (Subscription.status == SubscriptionStatus.canceled, 9),
                    (Subscription.status == SubscriptionStatus.unpaid, 10),
                )
            case SubscriptionSortProperty.started_at:
                return Subscription.started_at
            case SubscriptionSortProperty.ended_at:
                return Subscription.ended_at
            case SubscriptionSortProperty.ends_at:
                return Subscription.ends_at
            case SubscriptionSortProperty.current_period_end:
                return Subscription.current_period_end
            case SubscriptionSortProperty.amount:
                return case(
                    (
                        Subscription.recurring_interval
                        == SubscriptionRecurringInterval.year,
                        Subscription.amount / 12,
                    ),
                    (
                        Subscription.recurring_interval
                        == SubscriptionRecurringInterval.month,
                        Subscription.amount,
                    ),
                    (
                        Subscription.recurring_interval
                        == SubscriptionRecurringInterval.week,
                        Subscription.amount * 4,
                    ),
                    (
                        Subscription.recurring_interval
                        == SubscriptionRecurringInterval.day,
                        Subscription.amount * 30,
                    ),
                )
            case SubscriptionSortProperty.product:
                return Product.name
            case SubscriptionSortProperty.discount:
                return Discount.name

    async def get_started_at_by_ids(
        self, subscription_ids: Sequence[UUID]
    ) -> dict[UUID, datetime | None]:
        """`started_at` of the subscriptions, including soft-deleted ones."""
        statement = select(Subscription.id, Subscription.started_at).where(
            Subscription.id.in_(subscription_ids)
        )
        result = await self.session.execute(statement)
        return {subscription_id: started_at for subscription_id, started_at in result}


class SubscriptionProductPriceRepository(
    RepositorySoftDeletionIDMixin[SubscriptionProductPrice, UUID],
    RepositorySoftDeletionMixin[SubscriptionProductPrice],
    RepositoryBase[SubscriptionProductPrice],
):
    model = SubscriptionProductPrice

    async def get_by_customer_and_meter(
        self, customer_id: UUID, meter_id: UUID
    ) -> CustomerSubscriptionProductPrice | None:
        """
        Get the paying customer and subscription product price for a customer and meter.

        If the customer has a direct subscription with the meter, returns that.
        If the customer is a seat holder, returns the billing manager's subscription.
        """
        result = await self._get_direct_subscription_price(customer_id, meter_id)
        if result is not None:
            return result

        return await self._get_seat_subscription_price(customer_id, meter_id)

    async def get_by_customers_and_meter(
        self, customer_ids: Sequence[UUID], meter_id: UUID
    ) -> dict[UUID, CustomerSubscriptionProductPrice | None]:
        """
        Get prices for multiple customers in two queries.

        Direct subscriptions take priority over seat-derived subscriptions.
        """
        unique_customer_ids = list(dict.fromkeys(customer_ids))
        if not unique_customer_ids:
            return {}

        direct_prices = await self._get_direct_subscription_prices(
            unique_customer_ids, meter_id
        )
        seat_prices = await self._get_seat_subscription_prices(
            unique_customer_ids, meter_id
        )

        return {
            customer_id: direct_prices.get(customer_id, seat_prices.get(customer_id))
            for customer_id in unique_customer_ids
        }

    async def _get_direct_subscription_price(
        self, customer_id: UUID, meter_id: UUID
    ) -> CustomerSubscriptionProductPrice | None:
        return (
            await self._get_direct_subscription_prices([customer_id], meter_id)
        ).get(customer_id)

    async def _get_direct_subscription_prices(
        self, customer_ids: Sequence[UUID], meter_id: UUID
    ) -> dict[UUID, CustomerSubscriptionProductPrice]:
        price = with_polymorphic(
            ProductPrice, [ProductPriceMeteredUnit, ProductPriceMeteredTiers]
        )
        customer_ids_parameter = sa.bindparam(
            "customer_ids", customer_ids, type_=sa.ARRAY(sa.Uuid())
        )
        statement = (
            self.get_base_statement()
            .join(
                price,
                SubscriptionProductPrice.product_price_id == price.id,
            )
            .join(
                Subscription,
                Subscription.id == SubscriptionProductPrice.subscription_id,
            )
            .where(
                price.is_metered,
                price.ProductPriceMeteredUnit.meter_id == meter_id,
                Subscription.billable,
                Subscription.customer_id == sa.any_(customer_ids_parameter),
            )
            # In case customer has several subscriptions, take the earliest one
            .distinct(Subscription.customer_id)
            .order_by(Subscription.customer_id, Subscription.started_at.asc())
            .options(
                contains_eager(SubscriptionProductPrice.product_price),
                contains_eager(SubscriptionProductPrice.subscription).options(
                    joinedload(Subscription.customer).raiseload(Customer.owner),
                    raiseload(Subscription.subscription_product_prices),
                    raiseload(Subscription.meters),
                ),
            )
        )

        subscription_product_prices = await self.get_all(statement)
        return {
            subscription_product_price.subscription.customer_id: CustomerSubscriptionProductPrice(
                customer_id=subscription_product_price.subscription.customer_id,
                subscription_product_price=subscription_product_price,
            )
            for subscription_product_price in subscription_product_prices
        }

    async def _get_seat_subscription_price(
        self, customer_id: UUID, meter_id: UUID
    ) -> CustomerSubscriptionProductPrice | None:
        return (await self._get_seat_subscription_prices([customer_id], meter_id)).get(
            customer_id
        )

    async def _get_seat_subscription_prices(
        self, customer_ids: Sequence[UUID], meter_id: UUID
    ) -> dict[UUID, CustomerSubscriptionProductPrice]:
        seats = await self._get_active_seats_for_customers(customer_ids)
        customer_prices: dict[UUID, CustomerSubscriptionProductPrice] = {}
        for seat in seats:
            if seat.customer_id is None or seat.subscription is None:
                continue

            metered_price = self._find_metered_price_in_subscription(
                seat.subscription, meter_id
            )
            if metered_price is None:
                continue

            set_committed_value(metered_price, "subscription", seat.subscription)
            customer_prices[seat.customer_id] = CustomerSubscriptionProductPrice(
                customer_id=seat.subscription.customer_id,
                subscription_product_price=metered_price,
            )

        return customer_prices

    async def _get_active_seats_for_customers(
        self, customer_ids: Sequence[UUID]
    ) -> Sequence[CustomerSeat]:
        """Get active seats for customers, with subscription data eagerly loaded."""
        customer_ids_parameter = sa.bindparam(
            "customer_ids", customer_ids, type_=sa.ARRAY(sa.Uuid())
        )
        statement = (
            select(CustomerSeat)
            .where(
                CustomerSeat.customer_id == sa.any_(customer_ids_parameter),
                CustomerSeat.status == SeatStatus.claimed,
            )
            .distinct(CustomerSeat.customer_id)
            # In case a customer holds several claimed seats across
            # different subscriptions, take the oldest claimed one.
            # Without this tiebreaker, PostgreSQL's DISTINCT ON picks an
            # arbitrary row, leading to non-deterministic metered pricing.
            .order_by(CustomerSeat.customer_id, CustomerSeat.claimed_at.asc())
            .options(
                joinedload(CustomerSeat.subscription).options(
                    joinedload(Subscription.customer).raiseload(Customer.owner),
                    joinedload(Subscription.subscription_product_prices).options(
                        joinedload(SubscriptionProductPrice.product_price),
                    ),
                    raiseload(Subscription.meters),
                )
            )
        )
        result = await self.session.execute(statement)
        return result.scalars().unique().all()

    def _find_metered_price_in_subscription(
        self, subscription: Subscription, meter_id: UUID
    ) -> SubscriptionProductPrice | None:
        """
        Find a metered price for the given meter in a subscription.

        Returns None if no matching metered price is found.
        """
        for spp in subscription.subscription_product_prices:
            if (
                is_metered_price(spp.product_price)
                and spp.product_price.meter_id == meter_id
            ):
                return spp
        return None


class SubscriptionUpdateRepository(
    RepositorySoftDeletionIDMixin[SubscriptionUpdate, UUID],
    RepositorySoftDeletionMixin[SubscriptionUpdate],
    RepositoryBase[SubscriptionUpdate],
):
    model = SubscriptionUpdate

    async def upsert(
        self, object: SubscriptionUpdate, *, flush: bool = False
    ) -> SubscriptionUpdate:
        existing = await self.get_unapplied_by_subscription_id(object.subscription_id)
        if existing is None:
            return await self.create(object, flush=flush)

        # Merge partial updates: a pending product change and a pending
        # seat change can coexist on one row. We check `object.product`
        # rather than `object.product_id` because SQLAlchemy doesn't sync
        # the FK column on a transient instance until flush.
        existing.applies_at = object.applies_at
        if object.product is not None:
            existing.product = object.product
            existing.new_cycle_start = object.new_cycle_start
            existing.new_cycle_end = object.new_cycle_end
        if object.seats is not None:
            existing.seats = object.seats
        if object.units is not None:
            existing.units = object.units
        if object.discount is not None or object.discount_unset:
            existing.discount_unset = object.discount_unset
            existing.discount = object.discount
        return await self.update(existing, flush=flush)

    async def soft_delete_unapplied_by_subscription_id(
        self, subscription_id: UUID
    ) -> None:
        existing = await self.get_unapplied_by_subscription_id(subscription_id)
        if existing is not None:
            await self.soft_delete(existing)

    async def get_unapplied_by_subscription_id(
        self, subscription_id: UUID, *, options: Options = ()
    ) -> SubscriptionUpdate | None:
        statement = (
            self.get_base_statement()
            .where(
                SubscriptionUpdate.subscription_id == subscription_id,
                SubscriptionUpdate.applied_at.is_(None),
                ~SubscriptionUpdate.is_deleted,
            )
            .limit(1)
            .options(*options)
        )
        return await self.get_one_or_none(statement)


class SubscriptionBulkUpdateRepository(
    RepositorySoftDeletionIDMixin[SubscriptionBulkUpdate, UUID],
    RepositorySoftDeletionMixin[SubscriptionBulkUpdate],
    RepositoryBase[SubscriptionBulkUpdate],
):
    model = SubscriptionBulkUpdate

    def get_readable_statement(
        self, auth_subject: AuthSubject[User | Organization]
    ) -> Select[SubscriptionBulkUpdate]:
        statement = self.get_base_statement()
        if is_user(auth_subject):
            statement = statement.where(
                SubscriptionBulkUpdate.organization_id.in_(
                    select_accessible_org_ids(
                        auth_subject, permission=OrganizationPermission.sales_read
                    )
                )
            )
        elif is_organization(auth_subject):
            statement = statement.where(
                SubscriptionBulkUpdate.organization_id == auth_subject.subject.id
            )
        return statement
