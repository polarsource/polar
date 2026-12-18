"""Metamorphic test: switching to an identical plan must change nothing.

Two customers live through the same timeline. One of them switches mid-period
to a copy of their plan. Both must end up paying the same, on the same dates,
with the same meter balance, so the test needs no hand-computed amounts.
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from httpx2 import AsyncClient

from polar.auth.scope import Scope
from polar.billing_entry.repository import BillingEntryRepository
from polar.enums import SubscriptionRecurringInterval
from polar.kit.db.postgres import AsyncSession
from polar.models import Organization, Product
from polar.product.tiers import Tier, Tiers, TierType
from polar.redis import Redis
from tests.e2e.infra import DrainFn, SchedulerSimulator, StripeSimulator
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_product,
    create_product_price_metered_tiers,
)

from .world import Json, World, at

ROUNDING_TOLERANCE = 2


async def unit_plan(world: World, name: str, *, cap: int | None = None) -> Product:
    assert world.meter is not None
    return await create_product(
        world.save_fixture,
        organization=world.organization,
        name=name,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[(1_000, "usd"), (world.meter, Decimal(100), cap, "usd")],
        is_tax_applicable=False,
    )


async def cap_plan(world: World, name: str) -> Product:
    return await unit_plan(world, name, cap=2_000)


async def free_tier_plan(world: World, name: str) -> Product:
    assert world.meter is not None
    product = await create_product(
        world.save_fixture,
        organization=world.organization,
        name=name,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[(1_000, "usd")],
        is_tax_applicable=False,
    )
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
    )
    return product


JAN_15 = at("2024-01-15T12:00:00")
JAN_25 = at("2024-01-25T12:00:00")
MAR_20 = at("2024-03-20T12:00:00")


@dataclass
class Variant:
    plan: Callable[[World, str], Awaitable[Product]]
    start: datetime = JAN_15
    switch_at: datetime = JAN_25
    until: datetime = MAR_20
    usage: list[tuple[datetime, int]] = field(
        default_factory=lambda: [
            (at("2024-01-20T12:00:00"), 80),
            (at("2024-01-28T12:00:00"), 80),
        ]
    )
    revoke_at: datetime | None = None


VARIANTS = {
    "cap": Variant(cap_plan),
    "free-tier": Variant(free_tier_plan),
    "month-end": Variant(
        unit_plan,
        start=at("2024-01-31T12:00:00"),
        switch_at=at("2024-03-10T12:00:00"),
        until=at("2024-07-05T12:00:00"),
        usage=[],
    ),
    "revoke": Variant(unit_plan, revoke_at=at("2024-02-01T12:00:00")),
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


async def outcome(
    world: World, bought: Json, orders: list[Json], *, at: datetime
) -> Json:
    subscription = await world.subscription(bought["subscription_id"])
    return {
        "charged": sum(
            order["total_amount"]
            for order in orders
            if order["customer_id"] == bought["customer_id"]
        ),
        "status": subscription["status"],
        "current_period_start": subscription["current_period_start"],
        "current_period_end": subscription["current_period_end"],
        "meter_balance": await world.balance(bought["customer_id"], at=at),
        "unbilled_entries": len(
            await BillingEntryRepository.from_session(
                world.session
            ).get_pending_by_subscription(uuid.UUID(bought["subscription_id"]))
        ),
    }


@pytest.fixture
def world(
    client: AsyncClient,
    session: AsyncSession,
    stripe_sim: StripeSimulator,
    drain: DrainFn,
    scheduler_sim: SchedulerSimulator,
    organization: Organization,
    save_fixture: SaveFixture,
    redis: Redis,
) -> World:
    return World(
        client,
        session,
        stripe_sim,
        drain,
        scheduler_sim,
        organization,
        save_fixture,
        redis,
    )


@pytest.mark.anyio
class TestSwitchingToAnIdenticalPlan:
    @pytest.mark.parametrize("variant", VARIANTS.values(), ids=VARIANTS.keys())
    @pytest.mark.auth(
        AuthSubjectFixture(
            subject="user",
            scopes={
                Scope.checkouts_read,
                Scope.checkouts_write,
                Scope.orders_read,
                Scope.subscriptions_read,
                Scope.subscriptions_write,
                Scope.events_write,
                Scope.customer_meters_read,
            },
        )
    )
    async def test_changes_nothing(self, world: World, variant: Variant) -> None:
        await world.with_sum_meter()
        plan = await variant.plan(world, "Plan")
        copy = await variant.plan(world, "Plan (copy)")
        control = await world.subscribe(plan, at=variant.start)
        switched = await world.subscribe(plan, at=variant.start)

        events = [(moment, "usage", units) for moment, units in variant.usage]
        events.append((variant.switch_at, "switch", 0))
        if variant.revoke_at is not None:
            events.append((variant.revoke_at, "revoke", 0))
        events.extend((moment, "scheduler", 0) for moment in checkpoints(variant))
        for moment, kind, units in sorted(events):
            if kind == "usage":
                for bought in (control, switched):
                    await world.report_usage(bought["customer_id"], units, at=moment)
            elif kind == "switch":
                await world.change_plan(switched["subscription_id"], copy, at=moment)
            elif kind == "revoke":
                for bought in (control, switched):
                    await world.revoke(bought["subscription_id"], at=moment)
            else:
                await world.run_scheduler(at=moment)

        orders = await world.orders()
        expected = await outcome(world, control, orders, at=variant.until)
        actual = await outcome(world, switched, orders, at=variant.until)
        assert abs(actual["charged"] - expected["charged"]) <= ROUNDING_TOLERANCE, (
            expected,
            actual,
        )
        assert {**actual, "charged": None} == {**expected, "charged": None}
