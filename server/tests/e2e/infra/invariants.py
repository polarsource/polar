"""Billing rules every E2E test must leave true, whatever it did.

They read the database directly, so they hold whichever API, task or
scheduler path produced the data.
"""

from collections import defaultdict
from typing import Any
from uuid import UUID

from polar_currency import get_minimum_currency_amount
from sqlalchemy import func, select

from polar.event.system import SystemEvent
from polar.kit.db.postgres import AsyncSession
from polar.models import (
    Benefit,
    BenefitGrant,
    BillingEntry,
    Checkout,
    CustomerMeter,
    Event,
    Order,
    OrderItem,
    Subscription,
)
from polar.models.benefit import BenefitType
from polar.models.billing_entry import BillingEntryType
from polar.models.event import EventSource
from polar.models.order import OrderBillingReasonInternal

CUSTOMER_INITIATED_REASONS = {
    OrderBillingReasonInternal.purchase,
    OrderBillingReasonInternal.subscription_create,
}


async def billing_invariant_violations(session: AsyncSession) -> list[str]:
    violations: list[str] = []
    for rule in (
        _order_arithmetic,
        _pending_billing_entries,
        _meter_balances,
        _checkout_minimum_charge,
        _credits_once_per_period,
    ):
        violations.extend(await rule(session))
    return violations


async def _order_arithmetic(session: AsyncSession) -> list[str]:
    items: dict[UUID, list[tuple[int, bool]]] = defaultdict(list)
    for order_id, amount, proration in await session.execute(
        select(OrderItem.order_id, OrderItem.amount, OrderItem.proration)
    ):
        items[order_id].append((amount, proration))

    violations: list[str] = []
    orders = await session.execute(
        select(
            Order.id,
            Order.billing_reason,
            Order.subtotal_amount,
            Order.discount_amount,
            Order.net_amount,
            Order.tax_amount,
        )
    )
    for order_id, reason, subtotal, discount, net, tax in orders:
        order_items = items[order_id]
        if not order_items:
            continue
        label = f"order {order_id} ({reason})"
        if subtotal != sum(amount for amount, _ in order_items):
            violations.append(
                f"{label}: subtotal {subtotal} isn't the sum of its items"
            )
        if net != subtotal - discount:
            violations.append(f"{label}: net {net} != {subtotal} - discount {discount}")
        discountable = sum(amount for amount, proration in order_items if not proration)
        if not 0 <= discount <= max(discountable, 0):
            violations.append(
                f"{label}: discount {discount} outside 0..{max(discountable, 0)}"
            )
        if tax < 0 <= net:
            violations.append(f"{label}: negative tax {tax}")
    return violations


async def _pending_billing_entries(session: AsyncSession) -> list[str]:
    """An ended subscription has nothing left to bill, and a live one has
    billed everything recorded before its current period started."""
    entries = await session.execute(
        select(
            BillingEntry.id,
            BillingEntry.type,
            BillingEntry.start_timestamp,
            BillingEntry.created_at,
            Subscription.id,
            Subscription.ended_at,
            Subscription.current_period_start,
            Subscription.current_meter_period_start,
        )
        .join(Subscription, Subscription.id == BillingEntry.subscription_id)
        .where(BillingEntry.order_item_id.is_(None), BillingEntry.deleted_at.is_(None))
    )
    violations: list[str] = []
    for (
        entry_id,
        type,
        start,
        created_at,
        sub_id,
        ended_at,
        period_start,
        meter_period_start,
    ) in entries:
        if type == BillingEntryType.metered and meter_period_start is not None:
            period_start = meter_period_start
        if ended_at is not None:
            violations.append(
                f"subscription {sub_id} ended with {type} entry {entry_id} unbilled"
            )
        elif start < period_start and created_at < period_start:
            violations.append(
                f"subscription {sub_id}: {type} entry {entry_id} from {start:%Y-%m-%d}"
                f" left out of the cycle that started {period_start:%Y-%m-%d}"
            )
    return violations


async def _meter_balances(session: AsyncSession) -> list[str]:
    meters = await session.execute(
        select(
            CustomerMeter.id,
            CustomerMeter.credited_units,
            CustomerMeter.consumed_units,
            CustomerMeter.balance,
        )
    )
    return [
        f"customer meter {meter_id}: balance {balance} != {credited} - {consumed}"
        for meter_id, credited, consumed, balance in meters
        if balance != credited - consumed
    ]


async def _checkout_minimum_charge(session: AsyncSession) -> list[str]:
    """A checkout charges the card on the spot, so it can't ask for less than
    the processor accepts. Off-session orders under it go to the balance
    instead, by design."""
    checkouts = await session.execute(
        select(
            Checkout.id,
            Checkout.currency,
            Checkout.net_amount + func.coalesce(Checkout.tax_amount, 0),
        )
    )
    orders = await session.execute(
        select(
            Order.id,
            Order.currency,
            Order.total_amount,
        ).where(Order.billing_reason.in_(CUSTOMER_INITIATED_REASONS))
    )
    return [
        f"{kind} {object_id}: total {total} {currency}"
        f" under the {minimum} minimum charge"
        for kind, rows in (("checkout", checkouts), ("order", orders))
        for object_id, currency, total in rows
        if 0 < total < (minimum := get_minimum_currency_amount(currency))
    ]


async def _credits_once_per_period(session: AsyncSession) -> list[str]:
    """Between two resets of a customer meter, the non-rollover credits its
    benefits grant, net of what revokes took back, never exceed one round of
    every grant the customer has held on that meter. A grant moved to another
    customer counts for both, as each was credited by it."""
    benefits = await session.execute(
        select(Benefit.id, Benefit.properties).where(
            Benefit.type == BenefitType.meter_credit
        )
    )
    credit_benefits: dict[str, dict[str, Any]] = {
        str(benefit_id): dict(properties) for benefit_id, properties in benefits
    }
    current_holders = await session.execute(
        select(BenefitGrant.customer_id, BenefitGrant.id, BenefitGrant.benefit_id)
    )
    grant_events = await session.execute(
        select(Event.customer_id, Event.user_metadata).where(
            Event.source == EventSource.system,
            Event.name.in_([SystemEvent.benefit_granted, SystemEvent.benefit_cycled]),
        )
    )
    held: set[tuple[UUID | None, str, str]] = {
        (holder_id, str(grant_id), str(benefit_id))
        for holder_id, grant_id, benefit_id in current_holders
    } | {
        (holder_id, metadata["benefit_grant_id"], metadata["benefit_id"])
        for holder_id, metadata in grant_events
    }
    per_round: dict[tuple[UUID | None, str], float] = defaultdict(float)
    for holder_id, _, benefit_id in held:
        properties = credit_benefits.get(benefit_id)
        if properties is not None and not properties.get("rollover", False):
            per_round[(holder_id, properties["meter_id"])] += properties["units"]

    events = await session.execute(
        select(Event.customer_id, Event.name, Event.user_metadata)
        .where(
            Event.source == EventSource.system,
            Event.name.in_([SystemEvent.meter_credited, SystemEvent.meter_reset]),
        )
        .order_by(
            Event.timestamp,
            (Event.name == SystemEvent.meter_credited).asc(),
            Event.ingested_at,
        )
    )
    windows: dict[tuple[UUID | None, str], list[float]] = defaultdict(list)
    violations: list[str] = []

    def close(key: tuple[UUID | None, str]) -> None:
        credited = windows.pop(key, [])
        positive = [units for units in credited if units > 0]
        allowed = max([per_round.get(key, 0.0), *positive])
        if sum(credited) > allowed:
            violations.append(
                f"customer {key[0]} meter {key[1]}: credited {sum(credited)} units"
                f" in one period, its grants give {allowed}"
            )

    for customer_id, name, metadata in events:
        key = (customer_id, metadata["meter_id"])
        if name == SystemEvent.meter_reset:
            close(key)
        elif metadata.get("reason", "benefit") == "benefit" and not metadata.get(
            "rollover", False
        ):
            windows[key].append(metadata["units"])
    for key in list(windows):
        close(key)
    return violations
