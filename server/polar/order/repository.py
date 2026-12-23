from collections.abc import AsyncGenerator, Sequence
from datetime import datetime
from typing import TYPE_CHECKING, cast
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    CursorResult,
    NotNullable,
    Select,
    SQLColumnExpression,
    case,
    exists,
    func,
    or_,
    select,
    update,
)
from sqlalchemy.orm import contains_eager, joinedload, raiseload, selectinload

from polar.auth.models import (
    AuthSubject,
    Member,
    User,
    is_customer,
    is_member,
    is_organization,
    is_platform,
    is_user,
)
from polar.auth.permission import OrganizationPermission
from polar.authz.repository import select_accessible_org_ids
from polar.authz.types import AccessibleOrganizationID
from polar.kit.repository import (
    Options,
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
    RepositorySortingMixin,
    SortingClause,
)
from polar.kit.utils import utc_now
from polar.metrics.fx import (
    closest_recorded_exchange_rate,
    payment_exchange_rate,
    usd_settled_payment_clauses,
)
from polar.models import (
    Customer,
    Discount,
    Dispute,
    Order,
    OrderItem,
    Organization,
    Payment,
    Platform,
    Product,
    ProductPrice,
    Refund,
    Subscription,
    Transaction,
)
from polar.models.dispute import DisputeStatus
from polar.models.order import (
    OrderBillingReason,
    OrderBillingReasonInternal,
    OrderStatus,
)
from polar.models.payment import PaymentStatus
from polar.models.refund import RefundStatus
from polar.models.subscription import SubscriptionStatus

from .sorting import OrderSortProperty

if TYPE_CHECKING:
    from sqlalchemy.orm.strategy_options import _AbstractLoad


def order_benefits_revoked_clause(
    order_id: SQLColumnExpression[UUID | None] | UUID,
) -> ColumnElement[bool]:
    revoking_refund = exists().where(
        Refund.order_id == order_id,
        Refund.revoke_benefits.is_(True),
        Refund.status.in_([RefundStatus.pending, RefundStatus.succeeded]),
    )
    revoking_dispute = exists().where(
        Dispute.order_id == order_id,
        Dispute.status.in_(DisputeStatus.closed_statuses()),
    )
    return or_(revoking_refund, revoking_dispute)


class OrderRepository(
    RepositorySortingMixin[Order, OrderSortProperty],
    RepositorySoftDeletionIDMixin[Order, UUID],
    RepositorySoftDeletionMixin[Order],
    RepositoryBase[Order],
):
    model = Order

    async def has_draft_for_subscription(self, subscription_id: UUID) -> bool:
        statement = select(
            self.get_base_statement()
            .where(
                Order.subscription_id == subscription_id,
                Order.status == OrderStatus.draft,
            )
            .exists()
        )
        return bool(await self.session.scalar(statement))

    async def get_revenue_by_customer(
        self,
        organization_id: UUID,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 10,
    ) -> Sequence[tuple[Customer, int, int]]:
        """Customers ranked by paid net revenue: (customer, order count, net
        revenue in USD cents), descending.

        Partially refunded orders count with the refunded portion subtracted,
        so the ranking reflects money actually kept.

        Orders in every currency count: each converts at the exchange rate of
        its payment transaction. Orders without one (e.g. paid from customer
        balance) use the recorded rate of the closest payment in time, before
        or after, then an identity rate.

        A repository aggregation (not the metrics layer) on purpose: ranking
        across all customers cannot be expressed as bounded per-entity metric
        queries the way products can.
        """
        order_exchange_rate = (
            select(func.avg(payment_exchange_rate()))
            .where(Transaction.order_id == Order.id, *usd_settled_payment_clauses())
            .correlate(Order)
            .scalar_subquery()
        )
        order_currency = func.lower(Order.currency)
        closest_exchange_rate = (
            closest_recorded_exchange_rate(order_currency, Order.created_at)
            .correlate(Order)
            .scalar_subquery()
        )
        kept_amount = Order.net_amount - Order.refunded_amount
        kept_usd_amount = case(
            (kept_amount == 0, 0),
            (order_currency == "usd", kept_amount),
            else_=func.round(
                kept_amount
                * func.coalesce(
                    order_exchange_rate,
                    closest_exchange_rate,
                    1,
                )
            ),
        )
        net_revenue = func.coalesce(func.sum(kept_usd_amount), 0)
        revenue_statement = (
            select(
                Order.customer_id,
                func.count(Order.id).label("order_count"),
                net_revenue.label("net_revenue"),
            )
            .where(
                Order.organization_id == organization_id,
                Order.status.in_(OrderStatus.paid_statuses()),
                ~Order.is_deleted,
            )
            .group_by(Order.customer_id)
            .order_by(net_revenue.desc())
            .limit(limit)
        )
        if start is not None:
            revenue_statement = revenue_statement.where(Order.created_at >= start)
        if end is not None:
            revenue_statement = revenue_statement.where(Order.created_at < end)
        revenue = revenue_statement.subquery("revenue")
        statement = (
            select(Customer, revenue.c.order_count, revenue.c.net_revenue)
            .join(revenue, revenue.c.customer_id == Customer.id)
            .order_by(revenue.c.net_revenue.desc())
        )
        result = await self.session.execute(statement)
        return [(row[0], int(row[1]), int(row[2])) for row in result.all()]

    async def get_paid_revenue_by_country(
        self,
        organization_id: UUID,
        *,
        since: datetime,
        limit: int = 30,
    ) -> Sequence[tuple[str, int, int]]:
        """(country, order count, kept net revenue in cents) for paid orders
        since the cutoff, largest revenue first. Orders without a billing
        country are excluded."""
        country = Order.billing_address["country"].astext
        net_revenue = func.coalesce(
            func.sum(Order.net_amount - Order.refunded_amount), 0
        )
        statement = (
            select(country, func.count(Order.id), net_revenue)
            .where(
                Order.organization_id == organization_id,
                Order.status.in_(OrderStatus.paid_statuses()),
                ~Order.is_deleted,
                Order.created_at >= since,
                country.is_not(None),
            )
            .group_by(country)
            .order_by(net_revenue.desc())
            .limit(limit)
        )
        result = await self.session.execute(statement)
        return [(row[0], int(row[1]), int(row[2])) for row in result.all()]

    async def get_top_product_ids_by_revenue(
        self,
        organization_id: UUID,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 10,
    ) -> Sequence[UUID]:
        """Product ids ordered by kept net revenue, descending.

        Candidate *selection* only: the assistant reports revenue numbers from
        the metrics layer so they match the dashboard; this narrows which
        products are worth those per-product metric queries.
        """
        net_revenue = func.coalesce(
            func.sum(Order.net_amount - Order.refunded_amount), 0
        )
        statement = (
            select(NotNullable(Order.product_id))
            .where(
                Order.organization_id == organization_id,
                Order.status.in_(OrderStatus.paid_statuses()),
                ~Order.is_deleted,
                # product_id is nullable; a NULL revenue group would waste a
                # candidate slot and poison the returned id list.
                Order.product_id.is_not(None),
            )
            .group_by(Order.product_id)
            .order_by(net_revenue.desc())
            .limit(limit)
        )
        if start is not None:
            statement = statement.where(Order.created_at >= start)
        if end is not None:
            statement = statement.where(Order.created_at < end)
        result = await self.session.execute(statement)
        return [row[0] for row in result.all()]

    async def get_all_by_customer(
        self,
        customer_id: UUID,
        *,
        status: OrderStatus | None = None,
        options: Options = (),
    ) -> Sequence[Order]:
        statement = (
            self.get_base_statement()
            .where(Order.customer_id == customer_id)
            .options(*options)
        )
        if status is not None:
            statement = statement.where(Order.status == status)
        return await self.get_all(statement)

    async def get_all_by_subscription(
        self,
        subscription_id: UUID,
        *,
        status: OrderStatus | None = None,
        options: Options = (),
    ) -> Sequence[Order]:
        statement = (
            self.get_base_statement()
            .where(Order.subscription_id == subscription_id)
            .options(*options)
        )
        if status is not None:
            statement = statement.where(Order.status == status)
        return await self.get_all(statement)

    async def get_earlier_undisputed_paid(
        self, order: Order, *, limit: int
    ) -> tuple[list[Order], int]:
        statement = (
            self.get_base_statement()
            .where(
                Order.customer_id == order.customer_id,
                Order.status.in_(OrderStatus.paid_statuses()),
                Order.created_at < order.created_at,
                ~select(Dispute.id).where(Dispute.order_id == Order.id).exists(),
            )
            .order_by(Order.created_at.desc())
        )
        return await self.paginate(statement, limit=limit, page=1)

    async def count_dunning_by_subscription(self, subscription_id: UUID) -> int:
        statement = self.get_base_statement().where(
            Order.subscription_id == subscription_id,
            Order.status == OrderStatus.pending,
            Order.next_payment_attempt_at.is_not(None),
            Order.billing_reason != OrderBillingReasonInternal.subscription_meter_cycle,
        )
        return await self.count(statement)

    async def get_by_stripe_invoice_id(
        self, stripe_invoice_id: str, *, options: Options = ()
    ) -> Order | None:
        statement = (
            self.get_base_statement()
            .where(Order.stripe_invoice_id == stripe_invoice_id)
            .options(*options)
        )
        return await self.get_one_or_none(statement)

    async def get_earliest_by_checkout_id(
        self, checkout_id: UUID, *, options: Options = ()
    ) -> Order | None:
        statement = (
            self.get_base_statement()
            .where(Order.checkout_id == checkout_id)
            .order_by(Order.created_at.asc())
            .limit(1)
            .options(*options)
        )
        return await self.get_one_or_none(statement)

    async def get_readable_by_id(
        self,
        auth_subject: AuthSubject[Platform | User | Organization | Customer | Member],
        id: UUID,
        *,
        options: Options = (),
    ) -> Order | None:
        statement = (
            self.get_readable_statement(auth_subject)
            .where(Order.id == id)
            .options(*options)
        )
        return await self.get_one_or_none(statement)

    async def get_earliest_readable_by_checkout_id(
        self,
        auth_subject: AuthSubject[Platform | User | Organization | Customer | Member],
        checkout_id: UUID,
        *,
        options: Options = (),
    ) -> Order | None:
        statement = (
            self.get_readable_statement(auth_subject)
            .where(Order.checkout_id == checkout_id)
            .order_by(Order.created_at.asc())
            .limit(1)
            .options(*options)
        )
        return await self.get_one_or_none(statement)

    async def lock_for_receipt_allocation(self, order_id: UUID) -> str | None:
        """Lock the Order row and return its current ``receipt_number``.

        Returns the scalar value rather than the ORM instance so the caller
        sees the fresh, lock-protected number — the identity map would
        otherwise hand back a stale cached ``Order``. Raises if the order
        does not exist.
        """
        statement = (
            select(Order.receipt_number)
            .where(Order.id == order_id)
            .with_for_update(of=Order)
        )
        result = await self.session.execute(statement)
        return result.scalar_one()

    async def get_due_dunning_orders(self, *, options: Options = ()) -> Sequence[Order]:
        """Get orders that are due for dunning retry based on next_payment_attempt_at.

        Skips orders for organizations whose ``subscription_renewals`` capability
        is disabled — recurring billing pause covers both cycle and dunning.
        """

        statement = (
            self.get_base_statement()
            .join(Organization, Organization.id == Order.organization_id)
            .where(
                Order.next_payment_attempt_at.is_not(None),
                Order.next_payment_attempt_at <= utc_now(),
                ~Order.is_void,
                ~Organization.is_deleted,
                Organization.can_renew_subscriptions,
            )
            .order_by(Order.next_payment_attempt_at.asc())
            .options(*options)
        )
        return await self.get_all(statement)

    async def get_pending_orders_for_past_due_subscriptions(
        self, customer_id: UUID
    ) -> Sequence[Order]:
        """Get pending subscription orders where the subscription is past_due
        and still within the dunning window (past_due_deadline not yet expired)."""
        statement = (
            self.get_base_statement()
            .join(Subscription, Order.subscription_id == Subscription.id)
            .where(
                Order.customer_id == customer_id,
                Order.status == OrderStatus.pending,
                Order.subscription_id.is_not(None),
                Subscription.status == SubscriptionStatus.past_due,
                Subscription.canceled_at.is_(None),
                Subscription.past_due_deadline.is_not(None),
                Subscription.past_due_deadline > utc_now(),
            )
            .options(joinedload(Order.subscription))
        )
        return await self.get_all(statement)

    async def get_latest_by_customer_ids(
        self,
        customer_ids: Sequence[UUID],
        *,
        limit: int,
        options: Options = (),
    ) -> Sequence[Order]:
        statement = (
            self.get_base_statement()
            .join(Customer, onclause=Customer.id == Order.customer_id)
            .join(Product, onclause=Product.id == Order.product_id, isouter=True)
            .where(Order.customer_id.in_(customer_ids))
            .order_by(Order.created_at.desc())
            .limit(limit)
            .options(*options)
        )
        return await self.get_all(statement)

    async def count_subscription_cycle_orders(self, subscription_id: UUID) -> int:
        statement = self.get_base_statement().where(
            Order.subscription_id == subscription_id,
            Order.billing_reason.in_(
                (
                    OrderBillingReasonInternal.subscription_cycle,
                    OrderBillingReasonInternal.subscription_cycle_after_trial,
                    OrderBillingReasonInternal.subscription_meter_cycle,
                    OrderBillingReasonInternal.subscription_update,
                )
            ),
        )
        return await self.count(statement)

    async def get_pending_orders_for_subscription(
        self, subscription_id: UUID, *, options: Options = ()
    ) -> Sequence[Order]:
        """Get pending orders for a specific subscription."""
        statement = (
            self.get_base_statement()
            .where(
                Order.subscription_id == subscription_id,
                Order.status == OrderStatus.pending,
            )
            .options(joinedload(Order.subscription), *options)
        )
        return await self.get_all(statement)

    async def acquire_payment_lock_by_id(self, order_id: UUID) -> bool:
        """
        Internal method to acquire a payment lock by order ID.
        This is the original acquire_payment_lock logic.

        Returns:
            True if lock was acquired, False if already locked
        """
        statement = (
            update(Order)
            .where(Order.id == order_id, Order.payment_lock_acquired_at.is_(None))
            .values(payment_lock_acquired_at=utc_now())
        )

        # https://github.com/sqlalchemy/sqlalchemy/commit/67f62aac5b49b6d048ca39019e5bd123d3c9cfb2
        result = cast(CursorResult[Order], await self.session.execute(statement))
        return result.rowcount > 0

    async def refresh_for_payment_update(self, order: Order) -> None:
        await self.session.refresh(
            order, with_for_update={"of": Order, "key_share": True}
        )

    async def release_payment_lock(self, order: Order) -> Order:
        """Release a payment lock for an order."""
        statement = (
            update(Order)
            .where(Order.id == order.id)
            .values(payment_lock_acquired_at=None)
        )
        await self.session.execute(statement)
        return order

    async def start_finalization(self, order_id: UUID) -> bool:
        """
        Atomically transition a draft order to `pending` so it can be charged.

        Used to claim a draft order for finalization: only one concurrent
        request wins the transition, so two finalize calls can't both proceed
        (and consume two invoice numbers / race the order status).

        Returns:
            True if this call transitioned the order from draft to pending,
            False if it was no longer a draft (already claimed / non-draft).
        """
        statement = (
            update(Order)
            .where(Order.id == order_id, Order.status == OrderStatus.draft)
            .values(status=OrderStatus.pending)
        )
        result = cast(CursorResult[Order], await self.session.execute(statement))
        return result.rowcount > 0

    async def stream_stale_payment_lock(self) -> AsyncGenerator[Order]:
        statement = (
            self.get_base_statement()
            # Bare, not `.is_(True)`: the `IS TRUE` wrapper defeats the partial index.
            .where(Order.is_payment_lock_stale)
            .order_by(Order.payment_lock_acquired_at.asc())
        )
        async for order in self.stream(statement):
            yield order

    async def get_pending_with_succeeded_payment_ids(
        self, since: datetime, older_than: datetime, *, limit: int
    ) -> tuple[list[UUID], int]:
        statement = (
            select(Order.id, func.count().over())
            .where(
                Order.deleted_at.is_(None),
                Order.status == OrderStatus.pending,
                Order.created_at > since,
                func.coalesce(Order.modified_at, Order.created_at) < older_than,
                select(Payment.id)
                .where(
                    Payment.order_id == Order.id,
                    Payment.deleted_at.is_(None),
                    Payment.status == PaymentStatus.succeeded,
                    func.coalesce(Payment.modified_at, Payment.created_at) < older_than,
                )
                .exists(),
            )
            .order_by(Order.created_at.asc(), Order.id.asc())
            .limit(limit)
        )
        result = await self.session.execute(statement)
        rows = result.fetchall()
        return [row[0] for row in rows], rows[0][1] if rows else 0

    def get_statement_by_org_ids(
        self, org_ids: set[AccessibleOrganizationID]
    ) -> Select[Order]:
        return self.get_base_statement().where(Order.organization_id.in_(org_ids))

    def get_readable_statement(
        self,
        auth_subject: AuthSubject[Platform | User | Organization | Customer | Member],
    ) -> Select[Order]:
        statement = self.get_base_statement()

        if is_platform(auth_subject) or is_user(auth_subject):
            statement = statement.where(
                Order.organization_id.in_(
                    select_accessible_org_ids(
                        auth_subject, permission=OrganizationPermission.sales_read
                    )
                )
            )
        elif is_organization(auth_subject):
            statement = statement.where(
                Order.organization_id == auth_subject.subject.id,
            )
        elif is_customer(auth_subject):
            customer = auth_subject.subject
            statement = statement.where(
                Order.customer_id == customer.id,
                ~Order.is_deleted,
            )
        elif is_member(auth_subject):
            member = auth_subject.subject
            statement = statement.where(
                Order.customer_id == member.customer_id,
                ~Order.is_deleted,
            )

        return statement

    def get_eager_options(
        self, *, product_load: "_AbstractLoad | None" = None
    ) -> Options:
        return (
            joinedload(Order.customer),
            joinedload(Order.organization),
            joinedload(Order.discount),
            product_load if product_load else joinedload(Order.product),
            joinedload(Order.subscription).joinedload(Subscription.customer),
            selectinload(Order.items)
            .joinedload(OrderItem.product_price)
            .joinedload(ProductPrice.product),
        )

    @staticmethod
    def get_billing_reason_clause(
        billing_reasons: Sequence[OrderBillingReason],
    ) -> ColumnElement[bool]:
        return Order.billing_reason.in_(
            [
                reason
                for reason in OrderBillingReasonInternal
                if OrderBillingReasonInternal.to_public(reason) in billing_reasons
            ]
        )

    @staticmethod
    def get_custom_field_answered_clause(slugs: Sequence[str]) -> ColumnElement[bool]:
        return or_(
            *(Order.custom_field_data[slug].astext.is_not(None) for slug in slugs)
        )

    def get_list_eager_options(self) -> Options:
        """
        Options for statements joining `Order.customer`, `Order.discount` and
        `Order.product`, that only load what the `Order` schema serializes.
        """
        skip_product_collections = (
            raiseload(Product.prices),
            raiseload(Product.product_benefits),
        )
        return (
            contains_eager(Order.customer),
            contains_eager(Order.product).options(*skip_product_collections),
            contains_eager(Order.discount).options(
                selectinload(Discount.organization),
                raiseload(Discount.discount_products),
            ),
            joinedload(Order.subscription).options(
                joinedload(Subscription.customer),
                raiseload(Subscription.discount),
            ),
            selectinload(Order.items)
            .joinedload(OrderItem.product_price)
            .joinedload(ProductPrice.product)
            .options(*skip_product_collections),
        )

    def get_sorting_clause(self, property: OrderSortProperty) -> SortingClause:
        match property:
            case OrderSortProperty.created_at:
                return Order.created_at
            case OrderSortProperty.status:
                return case(
                    (Order.status == OrderStatus.draft, 1),
                    (Order.status == OrderStatus.pending, 2),
                    (Order.status == OrderStatus.paid, 3),
                    (Order.status == OrderStatus.partially_refunded, 4),
                    (Order.status == OrderStatus.refunded, 5),
                    (Order.status == OrderStatus.void, 6),
                )
            case OrderSortProperty.invoice_number:
                return Order.invoice_number
            case OrderSortProperty.amount | OrderSortProperty.net_amount:
                return Order.net_amount
            case OrderSortProperty.customer:
                return Customer.email
            case OrderSortProperty.product:
                return Product.name
            case OrderSortProperty.discount:
                return Discount.name
            case OrderSortProperty.subscription:
                return Order.subscription_id
