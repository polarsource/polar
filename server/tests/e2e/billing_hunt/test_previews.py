"""A preview must announce exactly what the customer is then charged."""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
import time_machine

from polar.enums import SubscriptionRecurringInterval
from polar.models import Discount
from polar.models.discount import DiscountDuration

from .conftest import HUNT_AUTH
from .world import World, order_identity_violations

JAN_15 = datetime.fromisoformat("2024-01-15T12:00:00+00:00")
JAN_20 = datetime.fromisoformat("2024-01-20T12:00:00+00:00")
JAN_25 = datetime.fromisoformat("2024-01-25T12:00:00+00:00")
FEB_15 = datetime.fromisoformat("2024-02-15T12:00:00+00:00")
MAR_15 = datetime.fromisoformat("2024-03-15T12:00:00+00:00")

DISCOUNTS = ["none", "pct_forever", "fixed_forever", "pct_once", "fixed_repeating"]


async def make_discount(world: World, kind: str) -> Discount | None:
    match kind:
        case "none":
            return None
        case "pct_forever":
            return await world.percentage_discount(2000, DiscountDuration.forever)
        case "fixed_forever":
            return await world.fixed_discount(500, DiscountDuration.forever)
        case "pct_once":
            return await world.percentage_discount(5000, DiscountDuration.once)
        case "fixed_repeating":
            return await world.fixed_discount(700, DiscountDuration.repeating, months=2)
    raise AssertionError(kind)


def money(order_or_preview: dict[str, Any]) -> dict[str, int]:
    return {
        key: order_or_preview[key]
        for key in (
            "subtotal_amount",
            "discount_amount",
            "net_amount",
            "tax_amount",
            "total_amount",
            "applied_balance_amount",
        )
    }


@pytest.mark.anyio
class TestChargePreview:
    @pytest.mark.parametrize("discount_kind", DISCOUNTS)
    @pytest.mark.parametrize("upgrade", [None, "prorate"])
    @HUNT_AUTH
    async def test_renewal_matches_the_preview(
        self, world: World, discount_kind: str, upgrade: str | None
    ) -> None:
        await world.with_sum_meter()
        small = await world.plan(
            "Small", base=1000, unit_cents=Decimal(100), credits=10
        )
        large = await world.plan("Large", base=3000, unit_cents=Decimal(50), credits=30)
        discount = await make_discount(world, discount_kind)

        bought = await world.subscribe(small, at=JAN_15, discount=discount)
        sub, cust = bought["subscription_id"], bought["customer_id"]
        await world.report_usage(cust, 15, at=JAN_20)
        if upgrade is not None:
            status, body = await world.change_plan(
                sub, large, at=JAN_25, behavior=upgrade
            )
            assert status == 200, body
            await world.report_usage(cust, 40, at=JAN_25 + timedelta(days=1))

        preview = await world.charge_preview(sub, at=FEB_15 - timedelta(minutes=1))
        await world.run_scheduler(at=FEB_15 + timedelta(seconds=1), expected=1)
        renewal = (await world.orders())[-1]
        assert renewal["billing_reason"] == "subscription_cycle"
        assert order_identity_violations(renewal) == []
        assert money(preview) == money(renewal), (preview, renewal)

    @pytest.mark.parametrize("discount_kind", DISCOUNTS)
    @HUNT_AUTH
    async def test_second_renewal_matches_the_preview(
        self, world: World, discount_kind: str
    ) -> None:
        await world.with_sum_meter()
        small = await world.plan(
            "Small", base=1000, unit_cents=Decimal(100), credits=10
        )
        discount = await make_discount(world, discount_kind)

        bought = await world.subscribe(small, at=JAN_15, discount=discount)
        sub, cust = bought["subscription_id"], bought["customer_id"]
        await world.run_scheduler(at=FEB_15 + timedelta(seconds=1), expected=1)
        await world.report_usage(cust, 25, at=FEB_15 + timedelta(days=3))

        preview = await world.charge_preview(sub, at=MAR_15 - timedelta(minutes=1))
        await world.run_scheduler(at=MAR_15 + timedelta(seconds=1), expected=1)
        renewal = (await world.orders())[-1]
        assert renewal["billing_reason"] == "subscription_cycle"
        assert order_identity_violations(renewal) == []
        assert money(preview) == money(renewal), (preview, renewal)


@pytest.mark.anyio
class TestChangePreview:
    @pytest.mark.parametrize("discount_kind", DISCOUNTS)
    @pytest.mark.parametrize("direction", ["up", "down"])
    @HUNT_AUTH
    async def test_invoiced_change_matches_the_preview(
        self, world: World, discount_kind: str, direction: str
    ) -> None:
        await world.with_sum_meter()
        small = await world.plan(
            "Small", base=1000, unit_cents=Decimal(100), credits=10
        )
        large = await world.plan("Large", base=3000, unit_cents=Decimal(50), credits=30)
        discount = await make_discount(world, discount_kind)
        start, target = (small, large) if direction == "up" else (large, small)

        bought = await world.subscribe(start, at=JAN_15, discount=discount)
        sub, cust = bought["subscription_id"], bought["customer_id"]
        await world.report_usage(cust, 15, at=JAN_20)

        change = {"product_id": str(target.id), "proration_behavior": "invoice"}
        status, preview = await world.preview_change(sub, change, at=JAN_25)
        assert status == 200, preview
        status, body = await world.update(sub, change, at=JAN_25)
        assert status == 200, body
        update_order = (await world.orders())[-1]
        assert update_order["billing_reason"] == "subscription_update"
        assert order_identity_violations(update_order) == []
        assert money(preview) == money(update_order), (preview, update_order)


@pytest.mark.anyio
class TestMeterChargePreview:
    @pytest.mark.parametrize("discount_kind", DISCOUNTS)
    @HUNT_AUTH
    async def test_meter_cycle_matches_the_preview(
        self, world: World, discount_kind: str
    ) -> None:
        await world.with_sum_meter()
        yearly = await world.plan(
            "Yearly",
            base=12_000,
            interval=SubscriptionRecurringInterval.year,
            meter_interval=SubscriptionRecurringInterval.month,
            unit_cents=Decimal(100),
            credits=10,
        )
        discount = await make_discount(world, discount_kind)

        bought = await world.subscribe(yearly, at=JAN_15, discount=discount)
        sub, cust = bought["subscription_id"], bought["customer_id"]
        await world.report_usage(cust, 25, at=JAN_20)

        with_time = FEB_15 - timedelta(minutes=1)
        with time_machine.travel(with_time, tick=False):
            response = await world.client.get(
                f"/v1/subscriptions/{sub}/meter-charge-preview"
            )
        assert response.status_code == 200, response.text
        preview = response.json()

        await world.run_scheduler(at=FEB_15 + timedelta(seconds=1), expected=1)
        meter_order = (await world.orders())[-1]
        assert meter_order["billing_reason"] == "subscription_meter_cycle"
        assert order_identity_violations(meter_order) == []
        for key in ("subtotal_amount", "discount_amount", "net_amount", "total_amount"):
            assert preview[key] == meter_order[key], (key, preview, meter_order)
