from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    and_,
    delete,
    func,
    literal,
    or_,
    select,
    union,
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
from polar.models.email_lookup import (
    EMAIL_LOOKUP_IGNORED_CHARS,
    email_local_part,
    email_lookup_expressions,
)
from polar.models.order import OrderStatus
from polar.models.payment import PaymentStatus
from polar.models.refund import RefundReason, RefundStatus


def _matches_normalized_email(
    column: InstrumentedAttribute[str | None], normalized_email: str
) -> ColumnElement[bool]:
    """Match stored addresses using only the rules for the target mailbox's domain."""
    local_part, domain = normalized_email.rsplit("@", 1)
    lookup_key, stored_domain = email_lookup_expressions(column)
    stored_local = email_local_part(column)
    if transparent := transparent_local_part_chars(domain):
        stored_local = func.translate(stored_local, transparent, "")
    return and_(
        lookup_key
        == local_part.translate(str.maketrans("", "", EMAIL_LOOKUP_IGNORED_CHARS)),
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

        checkouts = redemptions.join(
            Checkout, Checkout.id == DiscountRedemption.checkout_id
        )
        subscriptions = redemptions.join(
            Subscription, Subscription.id == DiscountRedemption.subscription_id
        )
        sources = []
        if customer_id is not None:
            sources.extend(
                [
                    checkouts.where(Checkout.customer_id == customer_id),
                    subscriptions.where(Subscription.customer_id == customer_id),
                ]
            )
        if customer_email is not None:
            sources.extend(
                [
                    checkouts.where(
                        _matches_normalized_email(
                            Checkout.customer_email, customer_email
                        )
                    ),
                    subscriptions.join(
                        Customer, Customer.id == Subscription.customer_id
                    ).where(_matches_normalized_email(Customer.email, customer_email)),
                ]
            )
        if payment_method_fingerprint is not None:
            sources.append(
                redemptions.join(
                    Payment,
                    or_(
                        Payment.checkout_id == DiscountRedemption.checkout_id,
                        Payment.order_id == DiscountRedemption.order_id,
                    ),
                ).where(
                    Payment.status == PaymentStatus.succeeded,
                    Payment.method_metadata[
                        literal("fingerprint", literal_execute=True)
                    ].astext
                    == payment_method_fingerprint,
                )
            )
        if not sources:
            return 0

        # UNION removes matches across signals. A single source can still match
        # several successful payments for the same redemption.
        matched = (
            union(*sources) if len(sources) > 1 else sources[0].distinct()
        ).subquery("matched_redemptions")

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
