"""Serve the deprecated subscription preview endpoints from the order preview,
until the dashboard moves to `POST /v1/orders/preview`."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from polar.kit.db.postgres import AsyncReadSession
from polar.models.order import OrderBillingReasonInternal
from polar.order.schemas import OrderPreview, OrderPreviewItem
from polar.product.guard import is_metered_price
from polar.product.repository import ProductPriceRepository

from .schemas import (
    SubscriptionCancelPreview,
    SubscriptionChangePreview,
    SubscriptionChargePreview,
    SubscriptionChargePreviewProration,
    SubscriptionMeterChargePreview,
)
from .service import SubscriptionOrdersPreview


async def to_charge_preview(
    session: AsyncReadSession, preview: SubscriptionOrdersPreview
) -> SubscriptionChargePreview | None:
    renewal = _get_renewal_order(preview)
    if renewal is None:
        return None
    charges = [item for item in renewal.items if not item.proration]
    metered_price_ids = await _get_metered_price_ids(session, charges)
    prorations = _get_prorations(renewal.items)
    return SubscriptionChargePreview(
        base_amount=sum(
            item.amount
            for item in charges
            if item.product_price_id not in metered_price_ids
        ),
        metered_amount=sum(
            item.amount
            for item in charges
            if item.product_price_id in metered_price_ids
        ),
        proration_amount=sum(proration.amount for proration in prorations),
        prorations=prorations,
        **_get_totals(renewal),
    )


def to_meter_charge_preview(
    preview: SubscriptionOrdersPreview,
) -> SubscriptionMeterChargePreview:
    meter_cycle_order = next(
        (
            order
            for order in preview.upcoming_orders
            if order.billing_reason
            == OrderBillingReasonInternal.subscription_meter_cycle
        ),
        None,
    )
    if meter_cycle_order is None:
        return SubscriptionMeterChargePreview(
            metered_amount=0,
            subtotal_amount=0,
            discount_amount=0,
            net_amount=0,
            tax_amount=0,
            total_amount=0,
        )
    totals = _get_totals(meter_cycle_order)
    del totals["applied_balance_amount"], totals["due_amount"]
    return SubscriptionMeterChargePreview(
        metered_amount=meter_cycle_order.subtotal_amount, **totals
    )


def to_change_preview(preview: SubscriptionOrdersPreview) -> SubscriptionChangePreview:
    assert preview.proration_behavior is not None
    order = preview.immediate_order
    if order is not None:
        prorations = _get_prorations(order.items)
        totals = _get_totals(order)
    else:
        # Billed on the renewal: only the change's prorations are reported.
        renewal = _get_renewal_order(preview)
        items = [item for item in (renewal.items if renewal else []) if item.proration]
        prorations = _get_prorations(items)
        amount = sum(item.amount for item in items)
        tax_amount = sum(item.tax_amount for item in items)
        totals = {
            "subtotal_amount": amount,
            "discount_amount": 0,
            "net_amount": amount,
            "tax_amount": tax_amount,
            "total_amount": amount + tax_amount,
            "applied_balance_amount": 0,
            "due_amount": max(0, amount + tax_amount),
        }
    return SubscriptionChangePreview(
        base_amount=0,
        metered_amount=0,
        proration_amount=sum(proration.amount for proration in prorations),
        prorations=prorations,
        proration_behavior=preview.proration_behavior,
        **totals,
    )


def to_cancel_preview(
    preview: SubscriptionOrdersPreview, *, stops_collection: bool
) -> SubscriptionCancelPreview:
    return SubscriptionCancelPreview(
        stops_collection=stops_collection,
        outstanding_amount=(
            sum(order.due_amount for order in preview.voided_orders)
            if preview.voided_orders
            else None
        ),
    )


async def _get_metered_price_ids(
    session: AsyncReadSession, items: Sequence[OrderPreviewItem]
) -> set[UUID]:
    repository = ProductPriceRepository.from_session(session)
    metered_price_ids: set[UUID] = set()
    for price_id in {item.product_price_id for item in items}:
        if price_id is None:
            continue
        price = await repository.get_by_id(price_id, include_deleted=True)
        if price is not None and is_metered_price(price):
            metered_price_ids.add(price_id)
    return metered_price_ids


def _get_renewal_order(preview: SubscriptionOrdersPreview) -> OrderPreview | None:
    return next(
        (
            order
            for order in preview.upcoming_orders
            if order.billing_reason
            != OrderBillingReasonInternal.subscription_meter_cycle
        ),
        None,
    )


def _get_prorations(
    items: Sequence[OrderPreviewItem],
) -> list[SubscriptionChargePreviewProration]:
    return [
        SubscriptionChargePreviewProration(label=item.label, amount=item.amount)
        for item in items
        if item.proration
    ]


def _get_totals(order: OrderPreview) -> dict[str, Any]:
    return {
        "subtotal_amount": order.subtotal_amount,
        "discount_amount": order.discount_amount,
        "net_amount": order.net_amount,
        "tax_amount": order.tax_amount,
        "total_amount": order.total_amount,
        "applied_balance_amount": order.applied_balance_amount,
        "due_amount": order.due_amount,
    }
