"""Usage and prorations split by a plan change or ended by a revoke."""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest
import time_machine

from polar.enums import SubscriptionRecurringInterval
from polar.models import Product
from polar.product.tiers import Tier, Tiers, TierType
from tests.fixtures.random_objects import (
    create_product,
    create_product_price_metered_tiers,
)

from .conftest import HUNT_AUTH, known_bug
from .world import World


def at(value: str) -> datetime:
    return datetime.fromisoformat(f"{value}+00:00")


JAN_15 = at("2024-01-15T12:00:00")
FEB_15 = at("2024-02-15T12:00:00")

FREE_FIRST_100 = Tiers(
    type=TierType.graduated,
    tiers=[Tier(bound=100, unit_amount=Decimal(0)), Tier(unit_amount=Decimal(10))],
)


async def tiered_plan(world: World, name: str, base: int) -> Product:
    assert world.meter is not None
    product = await world.plan(name, base=base)
    await create_product_price_metered_tiers(
        world.save_fixture,
        product=product,
        meter=world.meter,
        tiers=FREE_FIRST_100,
        currency=world.currency,
    )
    return product


async def capped_plan(world: World, name: str, base: int) -> Product:
    assert world.meter is not None
    return await create_product(
        world.save_fixture,
        organization=world.organization,
        name=name,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[
            (base, world.currency),
            (world.meter, Decimal(100), 2_000, world.currency),
        ],
        is_tax_applicable=False,
    )


@pytest.mark.anyio
class TestTiersAcrossAPlanChange:
    """U6: 160 units on graduated tiers whose first 100 units are free."""

    @pytest.mark.parametrize(
        "change_plan",
        [
            False,
            pytest.param(
                True,
                marks=known_bug(
                    "Each plan's metered price restarts its tiers, so a mid-period change grants the free tier twice"
                ),
            ),
        ],
    )
    @HUNT_AUTH
    async def test_free_tier_counts_once_per_period(
        self, world: World, change_plan: bool
    ) -> None:
        await world.with_sum_meter()
        basic = await tiered_plan(world, "Basic", 1_000)
        pro = await tiered_plan(world, "Pro", 3_000)

        bought = await world.subscribe(basic if change_plan else pro, at=JAN_15)
        sub, cust = bought["subscription_id"], bought["customer_id"]
        await world.report_usage(cust, 80, at=at("2024-01-20T12:00:00"))
        if change_plan:
            status, body = await world.change_plan(
                sub, pro, at=at("2024-01-25T12:00:00"), behavior="prorate"
            )
            assert status == 200, body
        await world.report_usage(cust, 80, at=at("2024-01-28T12:00:00"))

        await world.run_scheduler(at=FEB_15 + timedelta(seconds=1), expected=1)
        renewal = (await world.orders())[-1]
        assert renewal["billing_reason"] == "subscription_cycle"
        metered = [item for item in renewal["items"] if "Meter" in item["label"]]
        assert sum(item["amount"] for item in metered) == 600, renewal["items"]


@pytest.mark.anyio
class TestCapAcrossAPlanChange:
    """U6 variant: $1 per unit capped at $20 a period, 60 units used."""

    @pytest.mark.parametrize(
        "change_plan",
        [
            False,
            pytest.param(
                True,
                marks=known_bug(
                    "Each plan's metered price applies its own cap, so a mid-period change doubles the cap"
                ),
            ),
        ],
    )
    @HUNT_AUTH
    async def test_cap_applies_once_per_period(
        self, world: World, change_plan: bool
    ) -> None:
        await world.with_sum_meter()
        basic = await capped_plan(world, "Basic", 1_000)
        pro = await capped_plan(world, "Pro", 3_000)

        bought = await world.subscribe(basic if change_plan else pro, at=JAN_15)
        sub, cust = bought["subscription_id"], bought["customer_id"]
        await world.report_usage(cust, 30, at=at("2024-01-20T12:00:00"))
        if change_plan:
            status, body = await world.change_plan(
                sub, pro, at=at("2024-01-25T12:00:00"), behavior="prorate"
            )
            assert status == 200, body
        await world.report_usage(cust, 30, at=at("2024-01-28T12:00:00"))

        await world.run_scheduler(at=FEB_15 + timedelta(seconds=1), expected=1)
        renewal = (await world.orders())[-1]
        assert renewal["billing_reason"] == "subscription_cycle"
        metered = [item for item in renewal["items"] if "Meter" in item["label"]]
        assert sum(item["amount"] for item in metered) == 2_000, renewal["items"]


@pytest.mark.anyio
class TestRevokeAfterAProratedUpgrade:
    """P5: revoking leaves no billing entry pending forever."""

    @pytest.mark.parametrize(
        "behavior",
        [
            pytest.param(
                "prorate",
                marks=known_bug(
                    "Revoking after a prorated upgrade leaves the proration entries pending forever"
                ),
            ),
            "invoice",
        ],
    )
    @HUNT_AUTH
    async def test_no_entry_is_left_pending(self, world: World, behavior: str) -> None:
        small = await world.plan("Small", base=1_000)
        large = await world.plan("Large", base=3_000)
        bought = await world.subscribe(small, at=JAN_15)
        sub = bought["subscription_id"]
        status, body = await world.change_plan(
            sub, large, at=at("2024-01-25T12:00:00"), behavior=behavior
        )
        assert status == 200, body

        with time_machine.travel(at("2024-02-01T12:00:00"), tick=False):
            response = await world.client.delete(f"/v1/subscriptions/{sub}")
            assert response.status_code == 200, response.text
            await world.settle()
            await world.pay_pending_orders()

        pending = [
            (entry.type, entry.direction, entry.amount)
            for entry in await world.billing_entries(sub)
            if entry.order_item_id is None
        ]
        orders = [
            (order["billing_reason"], order["total_amount"])
            for order in await world.orders()
        ]
        assert pending == [], (pending, orders)
