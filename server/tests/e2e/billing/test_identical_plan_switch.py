"""Metamorphic test: switching to an identical plan must change nothing.

Two customers live through the same timeline: same plan, same usage, same
discount. One of them switches mid-period to a copy of their plan. Whatever
the billing code does, both must end up paying the same, on the same dates,
with the same meter balance. The test knows nothing about how any price is
computed, so it needs no hand-computed amounts.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
import time_machine

from polar.enums import SubscriptionRecurringInterval
from polar.models import Discount, Product
from polar.models.discount import DiscountDuration
from polar.product.tiers import Tier, Tiers, TierType
from tests.e2e.infra.invariants import billing_invariant_violations
from tests.fixtures.random_objects import (
    create_product,
    create_product_price_metered_tiers,
)

from .conftest import BILLING_AUTH, known_bug
from .world import Json, World

PlanFactory = Callable[[World, str], Awaitable[Product]]
DiscountFactory = Callable[[World], Awaitable[Discount]]

ROUNDING_TOLERANCE = 2


def at(value: str) -> datetime:
    return datetime.fromisoformat(f"{value}+00:00")


async def unit_plan(world: World, name: str) -> Product:
    return await world.plan(name, base=1_000, unit_cents=Decimal(100))


async def credits_plan(world: World, name: str) -> Product:
    return await world.plan(name, base=1_000, unit_cents=Decimal(100), credits=50)


async def rollover_plan(world: World, name: str) -> Product:
    return await world.plan(
        name, base=1_000, unit_cents=Decimal(100), credits=50, rollover=True
    )


async def cap_plan(world: World, name: str) -> Product:
    assert world.meter is not None
    return await create_product(
        world.save_fixture,
        organization=world.organization,
        name=name,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[
            (1_000, world.currency),
            (world.meter, Decimal(100), 2_000, world.currency),
        ],
        is_tax_applicable=False,
    )


async def free_tier_plan(world: World, name: str) -> Product:
    assert world.meter is not None
    product = await world.plan(name, base=1_000)
    await create_product_price_metered_tiers(
        world.save_fixture,
        product=product,
        meter=world.meter,
        tiers=Tiers(
            type=TierType.graduated,
            tiers=[
                Tier(bound=100, unit_amount=Decimal(0)),
                Tier(unit_amount=Decimal(10)),
            ],
        ),
        currency=world.currency,
    )
    return product


async def yearly_metered_plan(world: World, name: str) -> Product:
    return await world.plan(
        name,
        base=120_000,
        interval=SubscriptionRecurringInterval.year,
        meter_interval=SubscriptionRecurringInterval.month,
        unit_cents=Decimal(100),
    )


async def half_off_for_six_months(world: World) -> Discount:
    return await world.percentage_discount(5000, DiscountDuration.repeating, months=6)


async def ten_dollars_once(world: World) -> Discount:
    return await world.fixed_discount(1_000, DiscountDuration.once)


@dataclass
class Variant:
    plan: PlanFactory
    start: datetime
    switch_at: datetime
    until: datetime
    behavior: str = "prorate"
    usage: list[tuple[datetime, int]] = field(default_factory=list)
    discount: DiscountFactory | None = None
    revoke_at: datetime | None = None


JAN_15 = at("2024-01-15T12:00:00")
MID_JANUARY_USAGE = [(at("2024-01-20T12:00:00"), 30), (at("2024-01-28T12:00:00"), 30)]


def monthly(plan: PlanFactory, **kwargs: object) -> Variant:
    return Variant(
        plan=plan,
        start=JAN_15,
        switch_at=at("2024-01-25T12:00:00"),
        until=at("2024-03-20T12:00:00"),
        usage=MID_JANUARY_USAGE,
        **kwargs,  # type: ignore[arg-type]
    )


VARIANTS = {
    "unit-prorate": monthly(unit_plan),
    "unit-invoice": monthly(unit_plan, behavior="invoice"),
    "unit-next_period": monthly(unit_plan, behavior="next_period"),
    "unit-once-discount": monthly(unit_plan, discount=ten_dollars_once),
    "cap": monthly(cap_plan),
    "free-tier": Variant(
        plan=free_tier_plan,
        start=JAN_15,
        switch_at=at("2024-01-25T12:00:00"),
        until=at("2024-03-20T12:00:00"),
        usage=[(at("2024-01-20T12:00:00"), 80), (at("2024-01-28T12:00:00"), 80)],
    ),
    "credits": monthly(credits_plan),
    "credits-rollover": monthly(rollover_plan),
    "month-end": Variant(
        plan=unit_plan,
        start=at("2024-01-31T12:00:00"),
        switch_at=at("2024-03-10T12:00:00"),
        until=at("2024-07-05T12:00:00"),
    ),
    "yearly-monthly-meter-discount": Variant(
        plan=yearly_metered_plan,
        start=JAN_15,
        switch_at=at("2024-05-20T12:00:00"),
        until=at("2025-01-20T12:00:00"),
        usage=[(at("2024-05-10T12:00:00"), 30), (at("2024-05-25T12:00:00"), 30)],
        discount=half_off_for_six_months,
    ),
    "revoke": monthly(unit_plan, revoke_at=at("2024-02-01T12:00:00")),
}


KNOWN_BUGS = {
    "cap": "Each plan's metered price applies its own cap, so a mid-period change doubles the cap",
    "free-tier": "Each plan's metered price restarts its tiers, so a mid-period change grants the free tier twice",
    "month-end": "A plan change between Feb 29 and Mar 30 moves a month-end anchor day to the change's period start",
    "revoke": "Revoking after a prorated plan change leaves the proration entries pending forever",
}


def checkpoints(variant: Variant) -> list[datetime]:
    """Every day a period of either customer can end on, at second one."""
    days = {variant.start.day, 28, 29, 30, 31, 1}
    moments = []
    current = variant.start + timedelta(days=1)
    while current <= variant.until:
        if current.day in days:
            moments.append(current.replace(hour=12, minute=0, second=1))
        current += timedelta(days=1)
    return moments


async def outcome(world: World, bought: Json, *, at: datetime) -> Json:
    subscription = await world.subscription(bought["subscription_id"])
    orders = [
        order
        for order in await world.orders()
        if order["customer_id"] == bought["customer_id"]
    ]
    result: Json = {
        "charged": sum(order["total_amount"] for order in orders),
        "status": subscription["status"],
        "current_period_start": subscription["current_period_start"],
        "current_period_end": subscription["current_period_end"],
    }
    if world.meter is not None:
        result["meter_balance"] = (
            await world.balance(bought["customer_id"], at=at)
        ).get("balance")
    return result


@pytest.mark.anyio
class TestSwitchingToAnIdenticalPlan:
    @pytest.mark.parametrize(
        "variant",
        [
            pytest.param(
                variant,
                id=name,
                marks=[known_bug(KNOWN_BUGS[name])] if name in KNOWN_BUGS else [],
            )
            for name, variant in VARIANTS.items()
        ],
    )
    @pytest.mark.parametrize("currency", ["usd", "eur"])
    @BILLING_AUTH
    async def test_changes_nothing(
        self, world: World, variant: Variant, currency: str
    ) -> None:
        world.currency = currency
        await world.with_sum_meter()
        plan = await variant.plan(world, "Plan")
        copy = await variant.plan(world, "Plan (copy)")
        discount = await variant.discount(world) if variant.discount else None

        control = await world.subscribe(plan, at=variant.start, discount=discount)
        switched = await world.subscribe(plan, at=variant.start, discount=discount)

        events: list[tuple[datetime, str, int]] = [
            (moment, "usage", units) for moment, units in variant.usage
        ]
        events.append((variant.switch_at, "switch", 0))
        if variant.revoke_at is not None:
            events.append((variant.revoke_at, "revoke", 0))
        events.extend((moment, "scheduler", 0) for moment in checkpoints(variant))

        for moment, kind, units in sorted(events):
            if kind == "usage":
                for bought in (control, switched):
                    await world.report_usage(bought["customer_id"], units, at=moment)
            elif kind == "switch":
                status, body = await world.change_plan(
                    switched["subscription_id"],
                    copy,
                    at=moment,
                    behavior=variant.behavior,
                )
                assert status == 200, body
            elif kind == "revoke":
                with time_machine.travel(moment, tick=False):
                    for bought in (control, switched):
                        response = await world.client.delete(
                            f"/v1/subscriptions/{bought['subscription_id']}"
                        )
                        assert response.status_code == 200, response.text
                    await world.settle()
                    await world.pay_pending_orders()
            else:
                await world.run_scheduler(at=moment)

        expected = await outcome(world, control, at=variant.until)
        actual = await outcome(world, switched, at=variant.until)
        assert abs(actual.pop("charged") - expected.pop("charged")) <= (
            ROUNDING_TOLERANCE
        ), (
            "Charged differently",
            await outcome(world, control, at=variant.until),
            await outcome(world, switched, at=variant.until),
        )
        assert actual == expected
        assert await billing_invariant_violations(world.session) == []
