"""Translate Polar subscriptions, orders and refunds into RevenueCat payloads."""

import dataclasses
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from polar_currency import get_currency_decimal_factor

from polar.config import settings
from polar.models import Order, Refund, RevenueCatSubscription, Subscription
from polar.models.order import OrderStatus
from polar.models.subscription import SubscriptionStatus as PolarSubscriptionStatus

from .client import (
    Amount,
    AutoRenewalStatus,
    Environment,
    ExternalPayment,
    ExternalPurchase,
    ExternalSubscription,
    SubscriptionStatus,
    format_datetime,
)


@dataclasses.dataclass(frozen=True)
class SubscriptionState:
    product_id: UUID
    source_period_start: datetime
    period_start: datetime
    period_end: datetime
    status: SubscriptionStatus
    auto_renewal_status: AutoRenewalStatus

    def matches(self, reported: RevenueCatSubscription) -> bool:
        return all(
            getattr(reported, field.name) == getattr(self, field.name)
            for field in dataclasses.fields(self)
        )


def get_environment() -> Environment:
    return "production" if settings.is_production() else "sandbox"


def _truncate_to_milliseconds(value: datetime) -> datetime:
    return value.replace(microsecond=value.microsecond // 1000 * 1000)


def _get_grace_period_end(subscription: Subscription) -> datetime | None:
    if subscription.past_due_at is None:
        return None
    days = int(subscription.organization.benefit_revocation_grace_period)
    return _truncate_to_milliseconds(subscription.past_due_at + timedelta(days=days))


def _get_status(subscription: Subscription, now: datetime) -> SubscriptionStatus | None:
    match subscription.status:
        case PolarSubscriptionStatus.trialing:
            return "trialing"
        case PolarSubscriptionStatus.active:
            return "active"
        case PolarSubscriptionStatus.past_due | PolarSubscriptionStatus.unpaid:
            grace_period_end = _get_grace_period_end(subscription)
            if grace_period_end is not None and grace_period_end > now:
                return "in_grace_period"
            if subscription.status == PolarSubscriptionStatus.unpaid:
                return "expired"
            return "in_billing_retry"
        case PolarSubscriptionStatus.paused:
            return "paused"
        case PolarSubscriptionStatus.canceled | PolarSubscriptionStatus.trial_ended:
            return "expired"
        case (
            PolarSubscriptionStatus.incomplete
            | PolarSubscriptionStatus.incomplete_expired
        ):
            return None


def _get_auto_renewal_status(
    subscription: Subscription, status: SubscriptionStatus
) -> AutoRenewalStatus:
    if status == "expired" or subscription.cancel_at_period_end:
        return "will_not_renew"
    if subscription.pause_at_period_end:
        return "will_pause"
    if status == "paused" and subscription.resumes_at is None:
        return "will_not_renew"
    return "will_renew"


def get_subscription_state(
    subscription: Subscription,
    reported: RevenueCatSubscription | None,
    now: datetime,
) -> SubscriptionState | None:
    status = _get_status(subscription, now)
    if status is None:
        return None

    auto_renewal_status = _get_auto_renewal_status(subscription, status)
    source_period_start = _truncate_to_milliseconds(subscription.current_period_start)
    period_start = source_period_start

    if reported is not None:
        if status == "expired":
            # Ending a subscription closes the period RevenueCat knows about. Moving
            # its end would be reported to the merchant as an extension.
            return SubscriptionState(
                product_id=reported.product_id,
                source_period_start=reported.source_period_start,
                period_start=reported.period_start,
                period_end=reported.period_end,
                status=status,
                auto_renewal_status=auto_renewal_status,
            )
        if reported.source_period_start == source_period_start:
            # The product of a RevenueCat period is fixed: changing it opens a new one.
            period_start = (
                reported.period_start
                if reported.product_id == subscription.product_id
                else _truncate_to_milliseconds(now)
            )

    return SubscriptionState(
        product_id=subscription.product_id,
        source_period_start=source_period_start,
        period_start=period_start,
        period_end=_truncate_to_milliseconds(subscription.current_period_end),
        status=status,
        auto_renewal_status=auto_renewal_status,
    )


def build_subscription(
    subscription: Subscription,
    state: SubscriptionState,
    *,
    app_user_id: str,
    reported_at: datetime,
) -> ExternalSubscription:
    period_end = state.period_end
    if state.status == "in_grace_period":
        grace_period_end = _get_grace_period_end(subscription)
        assert grace_period_end is not None
        period_end = grace_period_end

    return {
        "object": "external_subscription",
        "customer_id": app_user_id,
        "source_subscription_identifier": str(subscription.id),
        "source_product_identifier": str(state.product_id),
        "updated_at": format_datetime(reported_at),
        "current_period_starts_at": format_datetime(state.period_start),
        "current_period_ends_at": format_datetime(period_end),
        "gives_access": state.status in {"trialing", "active", "in_grace_period"},
        "status": state.status,
        "auto_renewal_status": state.auto_renewal_status,
        "environment": get_environment(),
    }


def build_purchase(
    order: Order, *, app_user_id: str, refunded: bool
) -> ExternalPurchase:
    assert order.product_id is not None
    return {
        "object": "external_purchase",
        "customer_id": app_user_id,
        "source_purchase_identifier": str(order.id),
        "source_product_identifier": str(order.product_id),
        # RevenueCat only accepts edits carrying the exact date first reported.
        "updated_at": format_datetime(order.created_at),
        "status": "refunded" if refunded else "owned",
        "environment": get_environment(),
    }


def is_fully_refunded(order: Order) -> bool:
    return order.status == OrderStatus.refunded


def build_order_payment(order: Order, processed_at: datetime) -> ExternalPayment | None:
    if order.due_amount == 0:
        return None

    # A customer balance may cover part of the order: report what was charged.
    charged_ratio = min(Decimal(1), Decimal(order.due_amount) / order.total_amount)
    return _build_payment(
        order,
        identifier=str(order.id),
        processed_at=processed_at,
        currency=order.currency,
        gross=order.due_amount,
        tax=round(order.tax_amount * charged_ratio),
    )


def build_refund_payment(refund: Refund, order: Order) -> ExternalPayment:
    return _build_payment(
        order,
        identifier=str(refund.id),
        processed_at=refund.created_at,
        currency=refund.currency,
        gross=-refund.total_amount,
        tax=-refund.tax_amount,
    )


def _build_payment(
    order: Order,
    *,
    identifier: str,
    processed_at: datetime,
    currency: str,
    gross: int,
    tax: int,
) -> ExternalPayment:
    amount: Amount = {
        "currency": currency.upper(),
        "gross": _to_major_unit(gross, currency),
        "tax": _to_major_unit(tax, currency),
    }
    payment: ExternalPayment
    if order.subscription_id is not None:
        payment = {
            "object": "external_subscription_payment",
            "source_subscription_identifier": str(order.subscription_id),
            "payment_identifier": identifier,
            "processed_at": format_datetime(processed_at),
            "amount_in_local_currency": amount,
        }
    else:
        payment = {
            "object": "external_purchase_payment",
            "source_purchase_identifier": str(order.id),
            "payment_identifier": identifier,
            "processed_at": format_datetime(processed_at),
            "amount_in_local_currency": amount,
        }
    if order.billing_address is not None:
        payment["country"] = order.billing_address.country
    return payment


def _to_major_unit(amount: int, currency: str) -> str:
    return str(Decimal(amount) / get_currency_decimal_factor(currency))
