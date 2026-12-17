"""Usage-based billing hypotheses from the code review, run end to end."""

from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest

from polar.enums import SubscriptionRecurringInterval

from .conftest import HUNT_AUTH, known_bug
from .world import World, order_identity_violations


def at(value: str) -> datetime:
    return datetime.fromisoformat(value + "+00:00")


def billed_usage(orders: list[dict[str, Any]], marker: str = "consumed") -> int:
    return sum(
        item["amount"]
        for order in orders
        for item in order["items"]
        if marker in item["label"]
    )


@pytest.mark.anyio
class TestPastDueRecovery:
    """U1: a recovered renewal grants the period's credits once."""

    @pytest.mark.parametrize(
        ("meter_interval", "grace_days"),
        [
            (None, 0),
            (None, 7),
            (SubscriptionRecurringInterval.month, 0),
            pytest.param(
                SubscriptionRecurringInterval.month,
                7,
                marks=known_bug(
                    "Recovering from past_due with a grace period and a meter cycle grants the period's credits twice"
                ),
            ),
        ],
    )
    @HUNT_AUTH
    async def test_credits_after_recovery(
        self,
        world: World,
        meter_interval: SubscriptionRecurringInterval | None,
        grace_days: int,
    ) -> None:
        world.organization.subscription_settings = {
            **world.organization.subscription_settings,
            "benefit_revocation_grace_period": grace_days,
        }
        await world.save_fixture(world.organization)
        await world.with_sum_meter()
        plan = await world.plan(
            "Metered",
            base=1_000,
            unit_cents=Decimal(100),
            credits=10,
            meter_interval=meter_interval,
        )
        bought = await world.subscribe(plan, at=at("2024-01-15T12:00:00"))
        sub, cust = bought["subscription_id"], bought["customer_id"]
        await world.report_usage(cust, 4, at=at("2024-01-20T12:00:00"))

        await world.run_scheduler(
            at=at("2024-02-15T12:00:01"), expected=1, decline=True
        )
        renewal = (await world.orders())[-1]
        assert renewal["status"] == "pending"
        await world.fail_order_payment(renewal["id"], at=at("2024-02-15T12:00:05"))
        assert (await world.subscription(sub))["status"] == "past_due"

        await world.pay_order(renewal["id"], at=at("2024-02-17T12:00:00"))
        assert (await world.subscription(sub))["status"] == "active"

        balance = await world.balance(cust, at=at("2024-02-17T13:00:00"))
        assert balance["credited_units"] == 10, balance
        assert balance["balance"] == 10, balance


@pytest.mark.anyio
class TestSwitchToAPlanOnAnotherMeter:
    """U2: usage covered by the old plan's credits stays covered after a switch."""

    @pytest.mark.parametrize("behavior", ["prorate", "invoice"])
    @known_bug(
        "Product decision: usage within the old plan's credits is billed in full after a switch to a plan on another meter"
    )
    @HUNT_AUTH
    async def test_old_usage_within_credits_is_not_billed(
        self, world: World, behavior: str
    ) -> None:
        api = await world.with_sum_meter(event="api_call")
        storage = await world.with_sum_meter(event="storage_gb")
        plan_a = await world.plan(
            "API", base=1_000, unit_cents=Decimal(100), credits=10, meter=api
        )
        plan_b = await world.plan(
            "Storage", base=1_000, unit_cents=Decimal(100), credits=10, meter=storage
        )
        bought = await world.subscribe(plan_a, at=at("2024-01-15T12:00:00"))
        sub, cust = bought["subscription_id"], bought["customer_id"]
        await world.report_usage(
            cust, 5, at=at("2024-01-16T12:00:00"), event="api_call"
        )

        status, body = await world.change_plan(
            sub, plan_b, at=at("2024-01-20T12:00:00"), behavior=behavior
        )
        assert status == 200, body
        await world.report_usage(
            cust, 3, at=at("2024-01-25T12:00:00"), event="storage_gb"
        )

        await world.run_scheduler(at=at("2024-02-15T12:00:01"), expected=1)
        orders = await world.orders()
        for order in orders:
            assert order_identity_violations(order) == []
        assert billed_usage(orders) == 0, [o["items"] for o in orders]


@pytest.mark.anyio
class TestLateEventsAndRollover:
    """U3: an event reported late costs the same as on time."""

    @pytest.mark.parametrize(
        "rollover",
        [
            pytest.param(
                False,
                marks=known_bug(
                    "Product decision: a late event is billed in full instead of being covered by the period's credits"
                ),
            ),
            True,
        ],
    )
    @HUNT_AUTH
    async def test_late_event_matches_on_time(
        self, world: World, rollover: bool
    ) -> None:
        await world.with_sum_meter()
        plan = await world.plan(
            "Metered",
            base=1_000,
            unit_cents=Decimal(100),
            credits=10,
            rollover=rollover,
        )
        results = {}
        for label in ("on_time", "late"):
            bought = await world.subscribe(plan, at=at("2024-01-15T12:00:00"))
            results[label] = bought
        on_time, late = results["on_time"], results["late"]

        for bought in (on_time, late):
            await world.report_usage(
                bought["customer_id"], 4, at=at("2024-01-20T12:00:00")
            )
        await world.report_usage(
            on_time["customer_id"], 5, at=at("2024-02-15T11:00:00")
        )
        await world.run_scheduler(at=at("2024-02-15T12:00:01"), expected=2)
        await world.report_usage(
            late["customer_id"],
            5,
            at=at("2024-02-15T11:00:00"),
            ingested_at=at("2024-02-15T13:00:00"),
        )
        for bought in (on_time, late):
            await world.report_usage(
                bought["customer_id"], 12, at=at("2024-02-20T12:00:00")
            )
        await world.run_scheduler(at=at("2024-03-15T12:00:01"), expected=2)

        def customer_orders(
            orders: list[dict[str, Any]], customer_id: str
        ) -> list[dict[str, Any]]:
            return [o for o in orders if o["customer_id"] == customer_id]

        orders = await world.orders()
        summary = {}
        for label, bought in results.items():
            mine = customer_orders(orders, bought["customer_id"])
            balance = await world.balance(
                bought["customer_id"], at=at("2024-03-15T13:00:00")
            )
            summary[label] = (
                billed_usage(mine),
                [o["total_amount"] for o in mine],
                balance.get("balance"),
            )
        assert summary["late"] == summary["on_time"], summary
