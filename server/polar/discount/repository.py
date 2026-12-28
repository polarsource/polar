from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    ColumnExpressionArgument,
    and_,
    delete,
    distinct,
    func,
    or_,
    select,
    update,
)
from sqlalchemy.orm import InstrumentedAttribute, raiseload

from polar.kit.email import email_domain_variants, transparent_local_part_chars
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


def _matches_normalized_email(
    column: InstrumentedAttribute[str | None], normalized_email: str
) -> ColumnElement[bool]:
    """Match stored addresses using only the rules for the target mailbox's domain."""
    local_part, domain = normalized_email.rsplit("@", 1)
    address = func.lower(column)
    stored_domain = func.split_part(address, "@", 2)
    stored_local = func.split_part(func.split_part(address, "@", 1), "+", 1)
    if transparent := transparent_local_part_chars(domain):
        stored_local = func.translate(stored_local, transparent, "")
    return and_(
        stored_domain.in_(email_domain_variants(domain)),
        stored_local == local_part,
    )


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
        the trial-abuse feature: customer ID, normalized email, or payment method
        fingerprint. Identity is derived by joining the redemption's linked checkout
        (customer ID + email), its subscription (customer ID + email, for discounts
        applied to an existing subscription) and payment (card fingerprint, only
        present when a charge occurred).

        A redemption whose orders are all fully refunded doesn't count, unless the
        refund was issued to head off a chargeback. The global ``max_redemptions``
        budget is unaffected.

        The current, in-progress redemption is excluded via ``exclude_checkout_id``.
        """

        clauses: list[ColumnExpressionArgument[bool]] = []

        if customer_id is not None:
            clauses.append(Checkout.customer_id == customer_id)
            clauses.append(Subscription.customer_id == customer_id)

        if customer_email is not None:
            clauses.append(
                _matches_normalized_email(Checkout.customer_email, customer_email)
            )
            clauses.append(_matches_normalized_email(Customer.email, customer_email))

        if payment_method_fingerprint is not None:
            clauses.append(
                Payment.method_metadata["fingerprint"].astext
                == payment_method_fingerprint
            )

        # No hints to match against: nothing can be attributed to the customer.
        if not clauses:
            return 0

        # NULL-safe: a checkout-less redemption never matches a checkout-less order.
        redemption_orders = select(Order.id).where(
            or_(
                Order.id == DiscountRedemption.order_id,
                and_(
                    DiscountRedemption.order_id.is_(None),
                    or_(
                        Order.checkout_id == DiscountRedemption.checkout_id,
                        Order.subscription_id == DiscountRedemption.subscription_id,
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
            select(func.count(distinct(DiscountRedemption.id)))
            .join(Checkout, Checkout.id == DiscountRedemption.checkout_id, isouter=True)
            .join(
                Subscription,
                Subscription.id == DiscountRedemption.subscription_id,
                isouter=True,
            )
            .join(Customer, Customer.id == Subscription.customer_id, isouter=True)
            .where(
                DiscountRedemption.discount_id == discount_id,
                or_(*clauses),
                or_(
                    ~redemption_orders.exists(),
                    redemption_orders.where(
                        or_(
                            Order.status.in_(OrderStatus.paid_statuses()),
                            and_(
                                DiscountRedemption.order_id.is_not(None),
                                Order.status == OrderStatus.pending,
                            ),
                        )
                    ).exists(),
                    redemption_orders.where(chargeback_prevented).exists(),
                ),
            )
        )

        if exclude_checkout_id is not None:
            statement = statement.where(
                DiscountRedemption.checkout_id.is_distinct_from(exclude_checkout_id)
            )

        if payment_method_fingerprint is not None:
            statement = statement.join(
                Payment,
                or_(
                    Payment.checkout_id == DiscountRedemption.checkout_id,
                    Payment.order_id == DiscountRedemption.order_id,
                )
                # A retried checkout keeps its declined attempts.
                & (Payment.status == PaymentStatus.succeeded),
                isouter=True,
            )

        result = await self.session.execute(statement)
        return result.scalar_one()
