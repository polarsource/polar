"""Hypotheses from the code review, each run end to end."""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from polar.enums import SubscriptionRecurringInterval
from polar.models.billing_entry import BillingEntryDirection, BillingEntryType
from polar.models.discount import DiscountDuration

from .conftest import HUNT_AUTH, known_bug
from .world import World, order_identity_violations


def at(value: str) -> datetime:
    return datetime.fromisoformat(value + "+00:00")


def monthly_boundaries(start: datetime, count: int) -> list[datetime]:
    boundaries = []
    for offset in range(1, count + 1):
        month = (start.month - 1 + offset) % 12 + 1
        year = start.year + (start.month - 1 + offset) // 12
        boundaries.append(start.replace(year=year, month=month))
    return boundaries


@pytest.mark.anyio
class TestDiscountRemovedMidPeriod:
    """P1: the credit must refund what was paid, not the current discount."""

    @HUNT_AUTH
    @known_bug(
        "The upgrade credit refunds the full price after the discount was removed"
    )
    async def test_upgrade_after_removing_the_discount(self, world: World) -> None:
        basic = await world.plan("Basic", base=10_000)
        pro = await world.plan("Pro", base=20_000)
        discount = await world.percentage_discount(5000, DiscountDuration.forever)
        start, change_at, end = (
            at("2024-01-15T12:00:00"),
            at("2024-01-30T12:00:00"),
            at("2024-02-15T12:00:00"),
        )

        bought = await world.subscribe(basic, at=start, discount=discount)
        sub = bought["subscription_id"]
        (first_order,) = await world.orders()
        assert first_order["net_amount"] == 5_000

        status, body = await world.update(sub, {"discount_id": None}, at=change_at)
        assert status == 200, body
        status, body = await world.change_plan(
            sub, pro, at=change_at, behavior="invoice"
        )
        assert status == 200, body

        remaining = (end - change_at) / (end - start)
        credit = [
            e
            for e in await world.billing_entries(sub)
            if e.type == BillingEntryType.proration
            and e.direction == BillingEntryDirection.credit
        ]
        assert [e.amount for e in credit] == [round(5_000 * remaining)]


@pytest.mark.anyio
class TestDiscountAddedMidYearWithMeterCycles:
    """P3: a discount attached mid-period must reach the next renewal."""

    @pytest.mark.parametrize(
        "meter_interval",
        [
            None,
            pytest.param(
                SubscriptionRecurringInterval.month,
                marks=known_bug(
                    "Meter cycles expire a discount attached mid-year before the yearly renewal it was meant for"
                ),
            ),
        ],
    )
    @pytest.mark.parametrize("kind", ["fixed_once", "pct_once", "fixed_repeating_2"])
    @HUNT_AUTH
    async def test_discount_reaches_the_yearly_renewal(
        self,
        world: World,
        kind: str,
        meter_interval: SubscriptionRecurringInterval | None,
    ) -> None:
        yearly = await world.plan(
            "Yearly",
            base=120_000,
            interval=SubscriptionRecurringInterval.year,
            meter_interval=meter_interval,
        )
        match kind:
            case "fixed_once":
                discount = await world.fixed_discount(10_000, DiscountDuration.once)
                expected = 10_000
            case "pct_once":
                discount = await world.percentage_discount(1000, DiscountDuration.once)
                expected = 12_000
            case "fixed_repeating_2":
                discount = await world.fixed_discount(
                    10_000, DiscountDuration.repeating, months=2
                )
                expected = 10_000
        start = at("2024-01-15T12:00:00")
        bought = await world.subscribe(yearly, at=start)
        sub = bought["subscription_id"]

        boundaries = monthly_boundaries(start, 12)
        if meter_interval is None:
            boundaries = boundaries[-1:]
        attach_at = at("2024-06-20T12:00:00")
        for boundary in [b for b in boundaries if b < attach_at]:
            await world.run_scheduler(at=boundary + timedelta(seconds=1), expected=1)
        status, body = await world.update(
            sub, {"discount_id": str(discount.id)}, at=attach_at
        )
        assert status == 200, body
        for boundary in [b for b in boundaries if b > attach_at]:
            await world.run_scheduler(at=boundary + timedelta(seconds=1), expected=1)

        renewal = [
            o
            for o in await world.orders()
            if o["billing_reason"] == "subscription_cycle"
        ]
        assert len(renewal) == 1
        assert order_identity_violations(renewal[0]) == []
        assert renewal[0]["discount_amount"] == expected


@pytest.mark.anyio
class TestMonthEndAnchor:
    """P4/C1: a plan change must not move the billing day."""

    @pytest.mark.parametrize(
        "behavior",
        [
            None,
            *(
                pytest.param(
                    behavior,
                    marks=known_bug(
                        "A same-interval product change copies the current period start day into anchor_day"
                    ),
                )
                for behavior in ("prorate", "invoice", "next_period")
            ),
        ],
    )
    @HUNT_AUTH
    async def test_anchor_survives_a_change_in_a_short_month(
        self, world: World, behavior: str | None
    ) -> None:
        basic = await world.plan("Basic", base=1_000)
        pro = await world.plan("Pro", base=2_000)
        bought = await world.subscribe(basic, at=at("2024-01-31T12:00:00"))
        sub = bought["subscription_id"]

        await world.run_scheduler(at=at("2024-02-29T12:00:01"), expected=1)
        subscription = await world.subscription(sub)
        assert subscription["current_period_end"].startswith("2024-03-31")

        if behavior is not None:
            status, body = await world.change_plan(
                sub, pro, at=at("2024-03-11T12:00:00"), behavior=behavior
            )
            assert status == 200, body

        await world.run_scheduler(at=at("2024-03-31T12:00:01"), expected=1)
        subscription = await world.subscription(sub)
        assert subscription["current_period_start"].startswith("2024-03-31")
        assert subscription["current_period_end"].startswith("2024-04-30")


@pytest.mark.anyio
class TestFinalUsageDiscount:
    """P11: the last period's usage gets the same discount whether it renews or ends."""

    @pytest.mark.parametrize(
        "ending",
        [
            "renews",
            pytest.param(
                "cancels_at_period_end",
                marks=known_bug(
                    "A once discount is applied again to the final usage order of a subscription canceled at period end"
                ),
            ),
        ],
    )
    @HUNT_AUTH
    async def test_once_discount_on_the_usage_of_the_first_period(
        self, world: World, ending: str
    ) -> None:
        await world.with_sum_meter()
        plan = await world.plan("Metered", base=1_000, unit_cents=Decimal(100))
        discount = await world.percentage_discount(5000, DiscountDuration.once)
        start = at("2024-01-15T12:00:00")

        bought = await world.subscribe(plan, at=start, discount=discount)
        sub, cust = bought["subscription_id"], bought["customer_id"]
        await world.report_usage(cust, 20, at=at("2024-01-18T12:00:00"))
        if ending == "cancels_at_period_end":
            status, body = await world.update(
                sub, {"cancel_at_period_end": True}, at=at("2024-01-20T12:00:00")
            )
            assert status == 200, body

        await world.run_scheduler(at=at("2024-02-15T12:00:01"), expected=1)
        last = (await world.orders())[-1]
        assert order_identity_violations(last) == []
        usage_items = [i for i in last["items"] if "consumed" in i["label"]]
        assert sum(i["amount"] for i in usage_items) == 2_000
        assert last["discount_amount"] == 0, last
