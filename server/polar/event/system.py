from datetime import datetime
from enum import StrEnum
from typing import (
    Annotated,
    Any,
    Literal,
    NotRequired,
    TypedDict,
    overload,
)

from pydantic import Field

from polar.enums import SubscriptionProrationBehavior
from polar.kit.address import AddressDict
from polar.kit.utils import utc_now
from polar.kit.versioning import IntegerUpTo, Version
from polar.models import Customer, Event, Organization
from polar.models.benefit import BenefitType
from polar.models.event import EventSource
from polar.version import V2026_10, V2027_01


class SystemEvent(StrEnum):
    meter_credited = "meter.credited"
    meter_reset = "meter.reset"
    benefit_granted = "benefit.granted"
    benefit_cycled = "benefit.cycled"
    benefit_updated = "benefit.updated"
    benefit_revoked = "benefit.revoked"
    benefit_manually_granted = "benefit.manually_granted"
    benefit_manually_revoked = "benefit.manually_revoked"
    benefit_unrevoked = "benefit.unrevoked"
    subscription_created = "subscription.created"
    subscription_updated = "subscription.updated"
    subscription_canceled = "subscription.canceled"
    subscription_cycled = "subscription.cycled"
    subscription_revoked = "subscription.revoked"
    subscription_past_due = "subscription.past_due"
    subscription_reactivated = "subscription.reactivated"
    subscription_reinstated = "subscription.reinstated"
    subscription_paused = "subscription.paused"
    subscription_resumed = "subscription.resumed"
    subscription_migrated = "subscription.migrated"
    subscription_uncanceled = "subscription.uncanceled"
    subscription_product_updated = "subscription.product_updated"
    subscription_seats_updated = "subscription.seats_updated"
    subscription_units_updated = "subscription.units_updated"
    subscription_billing_period_updated = "subscription.billing_period_updated"
    subscription_update_cleared = "subscription.update_cleared"
    order_paid = "order.paid"
    order_refunded = "order.refunded"
    order_voided = "order.voided"
    order_unvoided = "order.unvoided"
    checkout_created = "checkout.created"
    customer_created = "customer.created"
    customer_updated = "customer.updated"
    customer_deleted = "customer.deleted"
    balance_order = "balance.order"
    balance_credit_order = "balance.credit_order"
    balance_refund = "balance.refund"
    balance_refund_reversal = "balance.refund_reversal"
    balance_dispute = "balance.dispute"
    balance_dispute_reversal = "balance.dispute_reversal"


SYSTEM_EVENT_LABELS: dict[str, str] = {
    "benefit.granted": "Benefit Granted",
    "benefit.cycled": "Benefit Cycled",
    "benefit.updated": "Benefit Updated",
    "benefit.revoked": "Benefit Revoked",
    "benefit.manually_granted": "Benefit Manually Granted",
    "benefit.manually_revoked": "Benefit Manually Revoked",
    "benefit.unrevoked": "Benefit Unrevoked",
    "subscription.created": "Subscription Created",
    "subscription.updated": "Subscription Updated",
    "subscription.canceled": "Subscription Canceled",
    "subscription.cycled": "Subscription Cycled",
    "subscription.revoked": "Subscription Revoked",
    "subscription.past_due": "Subscription Past Due",
    "subscription.reactivated": "Subscription Reactivated",
    "subscription.reinstated": "Subscription Reinstated",
    "subscription.paused": "Subscription Paused",
    "subscription.resumed": "Subscription Resumed",
    "subscription.migrated": "Subscription Migrated",
    "subscription.uncanceled": "Subscription Uncanceled",
    "subscription.product_updated": "Subscription Product Updated",
    "order.paid": "Order Paid",
    "order.refunded": "Order Refunded",
    "order.voided": "Order Voided",
    "order.unvoided": "Order Unvoided",
    "checkout.created": "Checkout Created",
    "subscription.seats_updated": "Subscription Seats Updated",
    "subscription.units_updated": "Subscription Units Updated",
    "subscription.billing_period_updated": "Subscription Billing Period Updated",
    "subscription.update_cleared": "Subscription Update Cleared",
    "customer.created": "Customer Created",
    "customer.updated": "Customer Updated",
    "customer.deleted": "Customer Deleted",
    "meter.credited": "Meter Credited",
    "meter.reset": "Meter Reset",
    "balance.order": "Balance Order",
    "balance.credit_order": "Balance Credit Order",
    "balance.refund": "Balance Refund",
    "balance.refund_reversal": "Balance Refund Reversal",
    "balance.dispute": "Balance Dispute",
    "balance.dispute_reversal": "Balance Dispute Reversal",
}


class MeterCreditedMetadata(TypedDict):
    meter_id: str
    units: Annotated[float, IntegerUpTo(up_to=V2026_10)]
    rollover: bool
    reason: Annotated[
        NotRequired[Literal["benefit", "manual", "meter_version_change", "overdraft"]],
        Field(default="benefit"),
        Version(starting_from=V2027_01),
    ]
    # Set when `reason` is `meter_version_change`: the meter version the
    # credits came from, and what moved them.
    from_meter_id: Annotated[NotRequired[str], Version(starting_from=V2027_01)]
    subscription_id: Annotated[NotRequired[str], Version(starting_from=V2027_01)]
    catalog_migration_id: Annotated[NotRequired[str], Version(starting_from=V2027_01)]


class MeterResetMetadata(TypedDict):
    meter_id: str
    # Set when the unused credits moved to another version of the meter.
    to_meter_id: Annotated[NotRequired[str], Version(starting_from=V2027_01)]


class BenefitGrantMetadata(TypedDict):
    benefit_id: str
    benefit_grant_id: str
    benefit_type: BenefitType
    member_id: NotRequired[str]


class CustomerCreatedMetadata(TypedDict):
    customer_id: str
    customer_email: str | None
    customer_name: str | None
    customer_external_id: str | None


class CustomerUpdatedFields(TypedDict):
    name: NotRequired[str | None]
    billing_name: NotRequired[str | None]
    email: NotRequired[str | None]
    billing_address: NotRequired[AddressDict | None]
    tax_id: NotRequired[str | None]
    metadata: NotRequired[dict[str, str | int | bool] | None]


class CustomerUpdatedMetadata(TypedDict):
    customer_id: str
    customer_email: str | None
    customer_name: str | None
    customer_external_id: str | None
    updated_fields: CustomerUpdatedFields


class CustomerDeletedMetadata(TypedDict):
    customer_id: str
    customer_email: str | None
    customer_name: str | None
    customer_external_id: str | None


class SubscriptionCreatedMetadata(TypedDict):
    subscription_id: str
    product_id: str
    amount: int
    currency: str
    recurring_interval: str
    recurring_interval_count: int
    started_at: str


class SubscriptionUpdatedMetadataFields(TypedDict, total=False):
    product_id: str
    proration_behavior: SubscriptionProrationBehavior
    discount_id: str | None
    trial_end: str
    seats: int
    units: int
    billing_period_end: str


class SubscriptionUpdatedMetadata(SubscriptionUpdatedMetadataFields):
    subscription_id: str


class SubscriptionCanceledMetadata(TypedDict):
    subscription_id: str
    product_id: NotRequired[str]
    amount: int
    currency: str
    recurring_interval: str
    recurring_interval_count: int
    customer_cancellation_reason: NotRequired[str]
    customer_cancellation_comment: NotRequired[str]
    canceled_at: str
    ends_at: NotRequired[str]
    cancel_at_period_end: NotRequired[bool]


class SubscriptionCycledMetadata(TypedDict):
    subscription_id: str
    product_id: NotRequired[str]
    amount: NotRequired[int]
    currency: NotRequired[str]
    recurring_interval: NotRequired[str]
    recurring_interval_count: NotRequired[int]


class SubscriptionRevokedMetadata(TypedDict):
    subscription_id: str
    product_id: NotRequired[str]
    amount: NotRequired[int]
    currency: NotRequired[str]
    recurring_interval: NotRequired[str]
    recurring_interval_count: NotRequired[int]


class SubscriptionPastDueMetadata(TypedDict):
    subscription_id: str
    product_id: NotRequired[str]
    past_due_at: str
    amount: NotRequired[int]
    currency: NotRequired[str]
    recurring_interval: NotRequired[str]
    recurring_interval_count: NotRequired[int]


class SubscriptionReactivatedMetadata(TypedDict):
    subscription_id: str
    product_id: NotRequired[str]
    amount: NotRequired[int]
    currency: NotRequired[str]
    recurring_interval: NotRequired[str]
    recurring_interval_count: NotRequired[int]


class SubscriptionReinstatedMetadata(TypedDict):
    subscription_id: str
    product_id: NotRequired[str]
    amount: NotRequired[int]
    currency: NotRequired[str]
    recurring_interval: NotRequired[str]
    recurring_interval_count: NotRequired[int]


class SubscriptionPausedMetadata(TypedDict):
    subscription_id: str
    product_id: NotRequired[str]
    amount: NotRequired[int]
    currency: NotRequired[str]
    recurring_interval: NotRequired[str]
    recurring_interval_count: NotRequired[int]
    paused_at: str
    resumes_at: NotRequired[str]


class SubscriptionResumedMetadata(TypedDict):
    subscription_id: str
    product_id: NotRequired[str]
    amount: NotRequired[int]
    currency: NotRequired[str]
    recurring_interval: NotRequired[str]
    recurring_interval_count: NotRequired[int]


class SubscriptionMigratedMetadata(TypedDict):
    subscription_id: str
    provider: str
    provider_subscription_id: str
    product_id: str


class SubscriptionUncanceledMetadata(TypedDict):
    subscription_id: str
    product_id: str
    amount: int
    currency: str
    recurring_interval: str
    recurring_interval_count: int


class SubscriptionProductUpdatedMetadata(TypedDict):
    subscription_id: str
    old_product_id: str
    new_product_id: str


class SubscriptionSeatsUpdatedMetadata(TypedDict):
    subscription_id: str
    old_seats: int
    new_seats: int
    proration_behavior: str


class SubscriptionUnitsUpdatedMetadata(TypedDict):
    subscription_id: str
    old_units: int
    new_units: int
    proration_behavior: str


class SubscriptionBillingPeriodUpdatedMetadata(TypedDict):
    subscription_id: str
    old_period_end: str
    new_period_end: str


class SubscriptionUpdateClearedMetadata(TypedDict):
    subscription_id: str


class OrderPaidMetadata(TypedDict):
    order_id: str
    product_id: NotRequired[str]
    billing_type: NotRequired[str]
    amount: int
    currency: NotRequired[str]
    net_amount: NotRequired[int]
    tax_amount: NotRequired[int]
    applied_balance_amount: NotRequired[int]
    discount_amount: NotRequired[int]
    discount_id: NotRequired[str]
    platform_fee: NotRequired[int]
    subscription_id: NotRequired[str]
    recurring_interval: NotRequired[str]
    recurring_interval_count: NotRequired[int]


class OrderRefundedMetadata(TypedDict):
    order_id: str
    refunded_amount: int
    currency: str


class OrderVoidedMetadata(TypedDict):
    order_id: str
    amount: int
    currency: str


class OrderUnvoidedMetadata(TypedDict):
    order_id: str
    amount: int
    currency: str


class CheckoutCreatedMetadata(TypedDict):
    checkout_id: str
    checkout_status: str
    product_id: NotRequired[str]


class BalanceOrderMetadata(TypedDict):
    transaction_id: str
    order_id: str
    product_id: NotRequired[str]
    subscription_id: NotRequired[str]
    amount: int
    net_amount: NotRequired[int]
    currency: str
    presentment_amount: int
    presentment_currency: str
    tax_amount: int
    tax_state: NotRequired[str | None]
    tax_country: NotRequired[str | None]
    fee: int
    exchange_rate: NotRequired[float]


class BalanceCreditOrderMetadata(TypedDict):
    order_id: str
    product_id: NotRequired[str]
    subscription_id: NotRequired[str]
    amount: int
    currency: str
    tax_amount: int
    tax_state: NotRequired[str | None]
    tax_country: NotRequired[str | None]
    fee: int
    exchange_rate: NotRequired[float]


class BalanceRefundMetadata(TypedDict):
    transaction_id: str
    refund_id: str
    order_id: NotRequired[str]
    order_created_at: NotRequired[str]
    product_id: NotRequired[str]
    subscription_id: NotRequired[str]
    amount: int
    currency: str
    presentment_amount: int
    presentment_currency: str
    refundable_amount: NotRequired[int]
    tax_amount: int
    tax_state: NotRequired[str | None]
    tax_country: NotRequired[str | None]
    fee: int
    exchange_rate: NotRequired[float]


class BalanceDisputeMetadata(TypedDict):
    transaction_id: str
    dispute_id: str
    order_id: NotRequired[str]
    order_created_at: NotRequired[str]
    product_id: NotRequired[str]
    subscription_id: NotRequired[str]
    amount: int
    currency: str
    presentment_amount: int
    presentment_currency: str
    tax_amount: int
    tax_state: NotRequired[str | None]
    tax_country: NotRequired[str | None]
    fee: int
    exchange_rate: NotRequired[float]


@overload
def build_system_event(
    name: Literal[SystemEvent.meter_credited],
    customer: Customer,
    organization: Organization,
    metadata: MeterCreditedMetadata,
    *,
    timestamp: datetime | None = None,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.meter_reset],
    customer: Customer,
    organization: Organization,
    metadata: MeterResetMetadata,
    *,
    timestamp: datetime | None = None,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.benefit_granted],
    customer: Customer,
    organization: Organization,
    metadata: BenefitGrantMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.benefit_cycled],
    customer: Customer,
    organization: Organization,
    metadata: BenefitGrantMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.benefit_updated],
    customer: Customer,
    organization: Organization,
    metadata: BenefitGrantMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.benefit_revoked],
    customer: Customer,
    organization: Organization,
    metadata: BenefitGrantMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[
        SystemEvent.benefit_manually_granted,
        SystemEvent.benefit_manually_revoked,
        SystemEvent.benefit_unrevoked,
    ],
    customer: Customer,
    organization: Organization,
    metadata: BenefitGrantMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.customer_created],
    customer: Customer,
    organization: Organization,
    metadata: CustomerCreatedMetadata,
    *,
    timestamp: datetime | None = None,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.customer_updated],
    customer: Customer,
    organization: Organization,
    metadata: CustomerUpdatedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.customer_deleted],
    customer: Customer,
    organization: Organization,
    metadata: CustomerDeletedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_created],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionCreatedMetadata,
    *,
    timestamp: datetime | None = None,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_updated],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionUpdatedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_canceled],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionCanceledMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_cycled],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionCycledMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_revoked],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionRevokedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_past_due],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionPastDueMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_reactivated],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionReactivatedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_reinstated],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionReinstatedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_paused],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionPausedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_resumed],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionResumedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_migrated],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionMigratedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_uncanceled],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionUncanceledMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_product_updated],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionProductUpdatedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_seats_updated],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionSeatsUpdatedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_units_updated],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionUnitsUpdatedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_billing_period_updated],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionBillingPeriodUpdatedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.subscription_update_cleared],
    customer: Customer,
    organization: Organization,
    metadata: SubscriptionUpdateClearedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.order_paid],
    customer: Customer,
    organization: Organization,
    metadata: OrderPaidMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.order_refunded],
    customer: Customer,
    organization: Organization,
    metadata: OrderRefundedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.order_voided],
    customer: Customer,
    organization: Organization,
    metadata: OrderVoidedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.order_unvoided],
    customer: Customer,
    organization: Organization,
    metadata: OrderUnvoidedMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.balance_order],
    customer: Customer,
    organization: Organization,
    metadata: BalanceOrderMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.balance_credit_order],
    customer: Customer,
    organization: Organization,
    metadata: BalanceCreditOrderMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.balance_refund],
    customer: Customer,
    organization: Organization,
    metadata: BalanceRefundMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.balance_dispute],
    customer: Customer,
    organization: Organization,
    metadata: BalanceDisputeMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.balance_dispute_reversal],
    customer: Customer,
    organization: Organization,
    metadata: BalanceDisputeMetadata,
) -> Event: ...


@overload
def build_system_event(
    name: Literal[SystemEvent.balance_refund_reversal],
    customer: Customer,
    organization: Organization,
    metadata: BalanceRefundMetadata,
) -> Event: ...


def build_system_event(
    name: SystemEvent,
    customer: Customer,
    organization: Organization,
    metadata: Any,
    *,
    timestamp: datetime | None = None,
) -> Event:
    event = Event(
        name=name,
        source=EventSource.system,
        customer_id=customer.id,
        organization=organization,
        user_metadata=metadata,
    )
    if timestamp is None:
        timestamp = event.ingested_at = utc_now()
    event.timestamp = timestamp
    return event


def build_checkout_event(
    name: Literal[SystemEvent.checkout_created],
    organization: Organization,
    metadata: CheckoutCreatedMetadata,
) -> Event:
    return Event(
        name=name,
        source=EventSource.system,
        customer_id=None,
        organization=organization,
        user_metadata=metadata,
    )
