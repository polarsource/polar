from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    ColumnExpressionArgument,
    and_,
    delete,
    func,
    or_,
    select,
    update,
)
from sqlalchemy.orm import InstrumentedAttribute, raiseload

from polar.kit.repository import RepositoryBase, RepositoryIDMixin
from polar.models import (
    Checkout,
    Customer,
    Discount,
    DiscountRedemption,
    Order,
    Payment,
    Refund,
    Subscription,
)
from polar.models.order import OrderStatus
from polar.models.payment import PaymentStatus
from polar.models.refund import RefundReason, RefundStatus


class DiscountRepository(RepositoryBase[Discount], RepositoryIDMixin[Discount, UUID]):
    model = Discount

    async def get_by_code_and_organization_for_update(
        self,
        code: str,
        organization_id: UUID,
        *,
        nowait: bool = False,
    ) -> Discount | None:
        """Get discount by code and organization with FOR UPDATE lock."""
        statement = (
            select(Discount)
            .where(
                func.upper(Discount.code) == code.upper(),
                Discount.organization_id == organization_id,
                ~Discount.is_deleted,
            )
            .with_for_update(nowait=nowait)
            .options(raiseload(Discount.organization))
        )
        return await self.get_one_or_none(statement)


class DiscountRedemptionRepository(
    RepositoryBase[DiscountRedemption], RepositoryIDMixin[DiscountRedemption, UUID]
):
    model = DiscountRedemption

    async def delete_by_order_id(self, order_id: UUID) -> None:
        await self.session.execute(
            delete(DiscountRedemption).where(DiscountRedemption.order_id == order_id)
        )

    async def set_subscription_by_checkout(
        self, checkout_id: UUID, subscription_id: UUID
    ) -> None:
        statement = (
            update(DiscountRedemption)
            .values(subscription_id=subscription_id)
            .where(DiscountRedemption.checkout_id == checkout_id)
        )
        await self.session.execute(statement)

    async def count_redemptions_by_customer(
        self,
        discount_id: UUID,
        *,
        exclude_checkout_id: UUID | None,
        customer_id: UUID | None = None,
        customer_email: str | None = None,
        payment_method_fingerprint: str | None = None,
    ) -> int:
        """
        Count past redemptions of a discount attributable to a given customer.

        The customer is identified by any of the provided hints (OR logic), mirroring
        the trial-abuse feature: customer ID, unaliased email, or payment method
        fingerprint. Identity is derived by joining the redemption's linked checkout
        (customer ID + email), its subscription (customer ID + email, for discounts
        applied to an existing subscription) and payment (card fingerprint, only
        present when a charge occurred).

        A redemption whose orders are all fully refunded doesn't count, unless the
        refund was issued to head off a chargeback. The global ``max_redemptions``
        budget is unaffected.

        The current, in-progress redemption is excluded via ``exclude_checkout_id``.
        """

        def unalias(column: InstrumentedAttribute[str | None]) -> ColumnElement[str]:
            # Strip the `+alias` suffix from the local part in SQL, mirroring
            # `polar.kit.email.unalias_email`. The provided `customer_email` is
            # expected to be already unaliased and lowercased.
            return func.regexp_replace(func.lower(column), r"\+[^@]*", "")

        clauses: list[ColumnExpressionArgument[bool]] = []

        if customer_id is not None:
            clauses.append(Checkout.customer_id == customer_id)
            clauses.append(Subscription.customer_id == customer_id)

        if customer_email is not None:
            clauses.append(unalias(Checkout.customer_email) == customer_email)
            clauses.append(unalias(Customer.email) == customer_email)

        if payment_method_fingerprint is not None:
            clauses.append(
                Payment.method_metadata["fingerprint"].astext
                == payment_method_fingerprint
            )

        # No hints to match against: nothing can be attributed to the customer.
        if not clauses:
            return 0

        redemptions = select(
            DiscountRedemption.id,
            DiscountRedemption.order_id,
            DiscountRedemption.checkout_id,
            DiscountRedemption.subscription_id,
        ).where(DiscountRedemption.discount_id == discount_id)
        if exclude_checkout_id is not None:
            redemptions = redemptions.where(
                DiscountRedemption.checkout_id.is_distinct_from(exclude_checkout_id)
            )

        # Restrict the input to this discount before joining the identity tables.
        candidates = redemptions.cte("candidates").prefix_with("MATERIALIZED")
        matches = (
            select(candidates)
            .outerjoin(Checkout, Checkout.id == candidates.c.checkout_id)
            .outerjoin(Subscription, Subscription.id == candidates.c.subscription_id)
            .outerjoin(Customer, Customer.id == Subscription.customer_id)
            .where(or_(*clauses))
        )
        if payment_method_fingerprint is not None:
            matches = matches.outerjoin(
                Payment,
                or_(
                    Payment.checkout_id == candidates.c.checkout_id,
                    Payment.order_id == candidates.c.order_id,
                )
                # A retried checkout keeps its declined attempts.
                & (Payment.status == PaymentStatus.succeeded),
            )

        # A redemption may match multiple payments. Deduplicate before running
        # the correlated order and refund checks so they only run for this customer.
        matched = matches.distinct().subquery("matched_redemptions")

        # NULL-safe: a checkout-less redemption never matches a checkout-less order.
        redemption_orders = select(Order.id).where(
            or_(
                Order.id == matched.c.order_id,
                and_(
                    matched.c.order_id.is_(None),
                    or_(
                        Order.checkout_id == matched.c.checkout_id,
                        Order.subscription_id == matched.c.subscription_id,
                    ),
                ),
            )
        )
        chargeback_prevented = (
            select(Refund.id)
            .where(
                Refund.order_id == Order.id,
                Refund.status == RefundStatus.succeeded,
                Refund.reason == RefundReason.dispute_prevention,
            )
            .exists()
        )

        statement = (
            select(func.count())
            .select_from(matched)
            .where(
                or_(
                    ~redemption_orders.exists(),
                    redemption_orders.where(
                        or_(
                            Order.status.in_(OrderStatus.paid_statuses()),
                            and_(
                                matched.c.order_id.is_not(None),
                                Order.status == OrderStatus.pending,
                            ),
                        )
                    ).exists(),
                    redemption_orders.where(chargeback_prevented).exists(),
                ),
            )
        )

        result = await self.session.execute(statement)
        return result.scalar_one()
