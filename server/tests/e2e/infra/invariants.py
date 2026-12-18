"""Billing rules every E2E test must leave true, whatever it did.

They read the database directly, so they hold whichever API, task or
scheduler path produced the data.
"""

from collections import defaultdict
from uuid import UUID

from sqlalchemy import select

from polar.kit.db.postgres import AsyncSession
from polar.models import BillingEntry, CustomerMeter, Order, OrderItem, Subscription
from polar.models.billing_entry import BillingEntryType


async def billing_invariant_violations(session: AsyncSession) -> list[str]:
    return [
        *await _order_arithmetic(session),
        *await _pending_billing_entries(session),
        *await _meter_balances(session),
    ]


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
