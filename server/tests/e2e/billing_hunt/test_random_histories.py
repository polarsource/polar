"""Seeded random subscription histories, checked against billing invariants.

Each seed builds one customer's history from a small catalog: usage, plan
changes with every proration behavior, discount swaps, cancellations and
renewals. After every step the history must keep the invariants below. A
failure prints the seed and its steps, so it can be replayed on its own.

- Every order's amounts add up.
- A renewal charges what the charge preview showed a minute before.
- Usage above the credits is billed at the plan's unit price.
- Periods follow each other without gaps, last one interval and keep the
  day of the month they're anchored to.
- A customer meter's balance is its credits minus its consumption.
- Without discounts, the base fees in all orders equal the time spent on
  each plan, priced pro rata. This is an oracle independent of the
  proration code.

Set BILLING_HUNT_SEEDS (and BILLING_HUNT_FIRST_SEED) to run more histories.
"""

import calendar
import os
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
import time_machine

from polar.auth.scope import Scope
from polar.enums import SubscriptionRecurringInterval
from polar.models import Discount, Product
from polar.models.discount import DiscountDuration
from tests.fixtures.auth import AuthSubjectFixture

from .world import World, order_identity_violations

FIRST_SEED = int(os.environ.get("BILLING_HUNT_FIRST_SEED", "0"))
SEEDS = range(FIRST_SEED, FIRST_SEED + int(os.environ.get("BILLING_HUNT_SEEDS", "10")))
CURRENCIES = os.environ.get("BILLING_HUNT_CURRENCIES", "usd,eur").split(",")
START = datetime.fromisoformat(
    os.environ.get("BILLING_HUNT_START", "2024-01-15T12:00:00+00:00")
)
MONEY_KEYS = (
    "subtotal_amount",
    "discount_amount",
    "net_amount",
    "tax_amount",
    "total_amount",
    "applied_balance_amount",
)
BEHAVIORS = ("prorate", "invoice", "next_period", None)
ACTIONS = ("usage", "change", "discount", "cancel", "renew")
ACTION_WEIGHTS = (4, 2, 1, 1, 3)
LIVE = ("active", "trialing", "past_due")

RANDOM_AUTH = pytest.mark.auth(
    AuthSubjectFixture(
        subject="user",
        scopes={
            Scope.checkouts_read,
            Scope.checkouts_write,
            Scope.orders_read,
            Scope.orders_write,
            Scope.subscriptions_read,
            Scope.subscriptions_write,
            Scope.events_write,
            Scope.customers_read,
            Scope.customers_write,
            Scope.customer_meters_read,
            Scope.products_read,
        },
    )
)

type Json = dict[str, Any]


@dataclass
class Plan:
    name: str
    product: Product
    base: int
    credits: int
    rollover: bool
    unit_cents: Decimal
    yearly: bool
    metered_price_id: str = ""


@dataclass
class Story:
    seed: int
    steps: list[str] = field(default_factory=list)

    def log(self, text: str) -> None:
        self.steps.append(text)

    def __str__(self) -> str:
        return "\n".join([f"seed {self.seed}:", *self.steps])


def parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def next_boundary(state: Json) -> tuple[datetime, bool]:
    period_end = parse(state["current_period_end"])
    meter_end = state.get("current_meter_period_end")
    if meter_end is not None and parse(meter_end) < period_end:
        return parse(meter_end), True
    return period_end, False


async def build_catalog(world: World) -> list[Plan]:
    await world.with_sum_meter()
    specs = [
        ("Small", 1_000, Decimal(100), 10, False, False),
        ("Medium", 2_500, Decimal(50), 30, True, False),
        ("Large", 5_000, Decimal(25), 100, False, False),
        ("Yearly", 12_000, Decimal(50), 20, False, True),
    ]
    plans: list[Plan] = []
    for name, base, unit_cents, credits, rollover, yearly in specs:
        product = await world.plan(
            name,
            base=base,
            unit_cents=unit_cents,
            credits=credits,
            rollover=rollover,
            interval=SubscriptionRecurringInterval.year
            if yearly
            else SubscriptionRecurringInterval.month,
            meter_interval=SubscriptionRecurringInterval.month if yearly else None,
        )
        plans.append(Plan(name, product, base, credits, rollover, unit_cents, yearly))
    return plans


async def build_discounts(world: World) -> list[tuple[str, Discount]]:
    return [
        (
            "20% forever",
            await world.percentage_discount(2_000, DiscountDuration.forever),
        ),
        ("$5 forever", await world.fixed_discount(500, DiscountDuration.forever)),
        ("50% once", await world.percentage_discount(5_000, DiscountDuration.once)),
        (
            "$7 for 2 months",
            await world.fixed_discount(700, DiscountDuration.repeating, months=2),
        ),
    ]


async def load_metered_prices(world: World, plans: list[Plan]) -> None:
    for plan in plans:
        response = await world.client.get(f"/v1/products/{plan.product.id}")
        assert response.status_code == 200, response.text
        plan.metered_price_id = next(
            price["id"]
            for price in response.json()["prices"]
            if price["amount_type"] == "metered_unit"
        )


class BaseFeeLedger:
    """What the base fees should add up to: each plan's price, pro rata to
    the share of its billing period the customer spent on it."""

    def __init__(self, state: Json, base: int) -> None:
        self.cost = Decimal(0)
        self.period = (
            parse(state["current_period_start"]),
            parse(state["current_period_end"]),
        )
        self.since = self.period[0]
        self.base = base
        self.changes = 0

    def accrue(self, until: datetime) -> None:
        start, end = self.period
        share = Decimal((until - self.since).total_seconds()) / Decimal(
            (end - start).total_seconds()
        )
        self.cost += self.base * share
        self.since = until

    def switch(self, at: datetime, state: Json, base: int) -> None:
        self.accrue(at)
        self.period = (
            parse(state["current_period_start"]),
            parse(state["current_period_end"]),
        )
        self.since = at
        self.base = base
        self.changes += 1

    def renew(self, state: Json, base: int) -> None:
        self.accrue(self.period[1])
        self.period = (
            parse(state["current_period_start"]),
            parse(state["current_period_end"]),
        )
        self.since = self.period[0]
        self.base = base


class History:
    def __init__(
        self,
        world: World,
        rng: random.Random,
        story: Story,
        plans: list[Plan],
        discounts: list[tuple[str, Discount]],
    ) -> None:
        self.world = world
        self.rng = rng
        self.story = story
        self.plans = plans
        self.discounts = discounts if rng.random() < 0.5 else []
        self.usage: list[tuple[datetime, int]] = []
        self.plan = rng.choice(plans)
        self.held_rollover_credits = self.plan.rollover
        self.changed_in_period = False
        self.canceling = False
        self.ended = False
        self.now = START
        self.anchor_day = START.day
        self.subscription_id = ""
        self.customer_id = ""
        self.ledger: BaseFeeLedger | None = None

    def fail(self, message: str) -> None:
        pytest.fail(f"{message}\n{self.story}", pytrace=False)

    def plan_named(self, name: str) -> Plan:
        return next(plan for plan in self.plans if plan.name == name)

    async def start(self) -> None:
        name, discount = self.rng.choice([("none", None), *self.discounts])
        self.story.log(f"subscribe to {self.plan.name} with discount {name}")
        bought = await self.world.subscribe(
            self.plan.product, at=START, discount=discount
        )
        self.subscription_id = bought["subscription_id"]
        self.customer_id = bought["customer_id"]
        state = await self.world.subscription(self.subscription_id)
        self.ledger = BaseFeeLedger(state, self.plan.base)

    async def step(self) -> bool:
        state = await self.world.subscription(self.subscription_id)
        if state["status"] not in LIVE:
            return False
        boundary, meter_only = next_boundary(state)
        action = self.rng.choices(ACTIONS, weights=ACTION_WEIGHTS)[0]
        if action == "discount" and not self.discounts:
            action = "usage"
        latest = boundary - timedelta(hours=2)
        earliest = self.now + timedelta(hours=1)
        if action == "renew" or earliest >= latest:
            await self.renew(state, boundary, meter_only)
            return True

        seconds = int((latest - earliest).total_seconds())
        at = earliest + timedelta(seconds=self.rng.randint(0, seconds))
        self.now = at
        match action:
            case "usage":
                units = self.rng.randint(1, 60)
                self.story.log(f"{at:%Y-%m-%d %H:%M} use {units} units")
                await self.world.report_usage(self.customer_id, units, at=at)
                self.usage.append((at, units))
            case "change":
                await self.change(state, at)
            case "discount":
                name, discount = self.rng.choice([("none", None), *self.discounts])
                status, response = await self.world.update(
                    self.subscription_id,
                    {"discount_id": None if discount is None else str(discount.id)},
                    at=at,
                )
                self.story.log(f"{at:%Y-%m-%d %H:%M} set discount {name} -> {status}")
                self.expect_handled(status, response)
            case "cancel":
                cancel = not self.canceling
                status, response = await self.world.update(
                    self.subscription_id, {"cancel_at_period_end": cancel}, at=at
                )
                self.story.log(
                    f"{at:%Y-%m-%d %H:%M} cancel_at_period_end={cancel} -> {status}"
                )
                self.expect_handled(status, response)
                if status == 200:
                    self.canceling = cancel
        await self.check_orders()
        return True

    async def change(self, state: Json, at: datetime) -> None:
        target = self.rng.choice([p for p in self.plans if p is not self.plan])
        behavior = self.rng.choice(BEHAVIORS)
        body: Json = {"product_id": str(target.product.id)}
        if behavior is not None:
            body["proration_behavior"] = behavior
        status, response = await self.world.update(self.subscription_id, body, at=at)
        self.expect_handled(status, response)
        after = await self.world.subscription(self.subscription_id)
        immediate = after["product"]["id"] != state["product"]["id"]
        self.story.log(
            f"{at:%Y-%m-%d %H:%M} change to {target.name} ({behavior or 'default'})"
            f" -> {status}, {'now' if immediate else 'scheduled'}"
            + (
                f", new period {after['current_period_start'][:10]}"
                if after["current_period_start"] != state["current_period_start"]
                else ""
            )
        )
        if status != 200:
            return
        self.changed_in_period = True
        self.held_rollover_credits |= target.rollover
        if after["current_period_start"] != state["current_period_start"]:
            self.anchor_day = at.day
        if immediate:
            self.plan = self.plan_named(after["product"]["name"])
            assert self.ledger is not None
            self.ledger.switch(at, after, self.plan.base)

    def expect_handled(self, status: int, response: Json) -> None:
        if status >= 500:
            self.fail(f"server error {status}: {response}")

    async def check_orders(self) -> None:
        for order in await self.world.orders():
            problems = order_identity_violations(order)
            if problems:
                self.fail(f"order {order['billing_reason']} breaks {problems}")

    async def check_meter_balance(self) -> None:
        balance = await self.world.balance(self.customer_id, at=self.now)
        if not balance:
            return
        expected = balance["credited_units"] - balance["consumed_units"]
        if balance["balance"] != expected:
            self.fail(f"meter balance {balance}")

    async def preview(self, meter_only: bool, at: datetime) -> Json | None:
        path = "meter-charge-preview" if meter_only else "charge-preview"
        with time_machine.travel(at, tick=False):
            response = await self.world.client.get(
                f"/v1/subscriptions/{self.subscription_id}/{path}"
            )
        if response.status_code >= 500:
            self.fail(f"{path} failed with {response.status_code}")
        return response.json() if response.status_code == 200 else None

    async def renew_now(self) -> bool:
        state = await self.world.subscription(self.subscription_id)
        if state["status"] not in LIVE:
            return False
        boundary, meter_only = next_boundary(state)
        await self.renew(state, boundary, meter_only)
        return True

    async def renew(self, state: Json, boundary: datetime, meter_only: bool) -> None:
        preview = await self.preview(meter_only, boundary - timedelta(minutes=1))
        known = {order["id"] for order in await self.world.orders()}
        self.story.log(
            f"{boundary:%Y-%m-%d %H:%M} {'meter cycle' if meter_only else 'renewal'}"
        )
        due = await self.world.run_scheduler(at=boundary + timedelta(seconds=1))
        if due != 1:
            self.fail(f"expected the subscription to be due at {boundary}, got {due}")
        self.now = boundary + timedelta(seconds=1)
        cycle_orders = [
            order
            for order in await self.world.orders()
            if order["id"] not in known
            and order["billing_reason"]
            in ("subscription_cycle", "subscription_meter_cycle")
        ]
        if len(cycle_orders) > 1:
            self.fail(f"{len(cycle_orders)} cycle orders at {boundary}")
        await self.check_orders()
        await self.check_meter_balance()

        if preview is not None and not self.canceling:
            if cycle_orders:
                keys = [key for key in MONEY_KEYS if key in preview]
                expected = {key: preview[key] for key in keys}
                actual = {key: cycle_orders[0][key] for key in keys}
                if expected != actual:
                    self.fail(f"preview {expected} != charged {actual}")
            elif preview["total_amount"] != 0:
                self.fail(f"preview {preview['total_amount']} but nothing charged")

        # Rolled-over credits outlive a plan change, see the report.
        if (
            not meter_only
            and not self.changed_in_period
            and not self.held_rollover_credits
        ):
            self.check_usage_charge(state, cycle_orders)

        after = await self.world.subscription(self.subscription_id)
        if after["status"] in LIVE:
            self.check_continuity(state, after, meter_only)
        if meter_only:
            return
        self.changed_in_period = False
        assert self.ledger is not None
        if after["status"] in LIVE:
            self.plan = self.plan_named(after["product"]["name"])
            self.ledger.renew(after, self.plan.base)
        else:
            self.ledger.accrue(self.ledger.period[1])
            self.ended = True

    def check_usage_charge(self, state: Json, cycle_orders: list[Json]) -> None:
        if self.plan.yearly:
            return
        start = parse(state["current_period_start"])
        end = parse(state["current_period_end"])
        used = sum(units for at, units in self.usage if start <= at < end)
        overage = max(0, used - self.plan.credits)
        expected = int(overage * self.plan.unit_cents)
        charged = sum(
            item["amount"]
            for order in cycle_orders
            for item in order["items"]
            if item.get("product_price_id") == self.plan.metered_price_id
        )
        if charged != expected:
            self.fail(
                f"{self.plan.name}: used {used} with {self.plan.credits} credits,"
                f" expected {expected} for usage, charged {charged}"
            )

    def check_continuity(self, before: Json, after: Json, meter_only: bool) -> None:
        if meter_only:
            if (
                after["current_meter_period_start"]
                != before["current_meter_period_end"]
            ):
                self.fail(
                    "meter period gap: "
                    f"{before['current_meter_period_end']} -> "
                    f"{after['current_meter_period_start']}"
                )
            return
        if after["current_period_start"] != before["current_period_end"]:
            self.fail(
                f"period gap: {before['current_period_end']}"
                f" -> {after['current_period_start']}"
            )
        end = parse(after["current_period_end"])
        if after["recurring_interval"] == "month":
            last_day = calendar.monthrange(end.year, end.month)[1]
            if end.day != min(self.anchor_day, last_day):
                self.fail(
                    f"period ends on day {end.day}, the anchor is day {self.anchor_day}"
                )
        days = (end - parse(after["current_period_start"])).days
        allowed = (
            range(365, 367) if after["recurring_interval"] == "year" else range(28, 32)
        )
        if days not in allowed:
            self.fail(f"{after['recurring_interval']} period lasts {days} days")

    async def check_base_fees(self) -> None:
        if self.discounts:
            return
        assert self.ledger is not None
        if not self.ended:
            self.ledger.accrue(self.ledger.period[1])
        metered = {plan.metered_price_id for plan in self.plans}
        paid = sum(
            item["amount"]
            for order in await self.world.orders()
            for item in order["items"]
            if item.get("product_price_id") not in metered
        )
        expected = round(self.ledger.cost)
        if abs(paid - expected) > 2 * (self.ledger.changes + 1):
            self.fail(f"base fees: paid {paid}, time on each plan costs {expected}")


@pytest.mark.anyio
class TestRandomHistories:
    @pytest.mark.parametrize("currency", CURRENCIES)
    @pytest.mark.parametrize("seed", SEEDS)
    @RANDOM_AUTH
    async def test_history_keeps_the_invariants(
        self, world: World, seed: int, currency: str
    ) -> None:
        world.currency = currency
        rng = random.Random(seed)
        plans = await build_catalog(world)
        discounts = await build_discounts(world)
        await load_metered_prices(world, plans)
        history = History(world, rng, Story(seed), plans, discounts)
        await history.start()
        for _ in range(rng.randint(6, 10)):
            if not await history.step():
                break
        for _ in range(2):
            if not await history.renew_now():
                break
        await history.check_base_fees()
