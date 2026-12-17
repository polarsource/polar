"""Proration credits must refund what the customer actually paid."""

from datetime import datetime, timedelta

import pytest

from polar.enums import SubscriptionRecurringInterval
from polar.models.billing_entry import BillingEntryDirection, BillingEntryType
from polar.models.discount import DiscountDuration

from .conftest import HUNT_AUTH, known_bug
from .world import World, order_identity_violations

JAN_15 = datetime.fromisoformat("2024-01-15T12:00:00+00:00")
MAY_15 = datetime.fromisoformat("2024-05-15T12:00:00+00:00")
NEXT_JAN_15 = datetime.fromisoformat("2025-01-15T12:00:00+00:00")


def month_boundaries(start: datetime, count: int) -> list[datetime]:
    boundaries = []
    current = start
    for _ in range(count):
        month = current.month % 12 + 1
        year = current.year + (current.month // 12)
        current = current.replace(year=year, month=month)
        boundaries.append(current)
    return boundaries


@pytest.mark.anyio
class TestYearlyPlanWithMeterCycleAndRepeatingDiscount:
    @pytest.mark.parametrize(
        "meter_interval",
        [
            None,
            pytest.param(
                SubscriptionRecurringInterval.month,
                marks=known_bug(
                    "A monthly meter cycle clears a repeating discount mid-year, so the upgrade credit ignores the discount the customer paid with"
                ),
            ),
        ],
    )
    @HUNT_AUTH
    async def test_upgrade_credit_matches_the_discounted_payment(
        self, world: World, meter_interval: SubscriptionRecurringInterval | None
    ) -> None:
        basic = await world.plan(
            "Basic",
            base=120_000,
            interval=SubscriptionRecurringInterval.year,
            meter_interval=meter_interval,
        )
        pro = await world.plan(
            "Pro",
            base=240_000,
            interval=SubscriptionRecurringInterval.year,
            meter_interval=meter_interval,
        )
        discount = await world.percentage_discount(
            5000, DiscountDuration.repeating, months=3
        )

        bought = await world.subscribe(basic, at=JAN_15, discount=discount)
        (first_order,) = await world.orders()
        assert first_order["net_amount"] == 60_000

        if meter_interval is not None:
            for boundary in month_boundaries(JAN_15, 3):
                await world.run_scheduler(
                    at=boundary + timedelta(seconds=1), expected=1
                )

        status, body = await world.change_plan(
            bought["subscription_id"], pro, at=MAY_15, behavior="prorate"
        )
        assert status == 200, body

        entries = await world.billing_entries(bought["subscription_id"])
        credits = [
            e
            for e in entries
            if e.type == BillingEntryType.proration
            and e.direction == BillingEntryDirection.credit
        ]
        assert len(credits) == 1
        remaining = (NEXT_JAN_15 - MAY_15) / (NEXT_JAN_15 - JAN_15)
        paid_for_unused_time = round(first_order["net_amount"] * remaining)
        assert credits[0].amount == paid_for_unused_time

        for order in await world.orders():
            assert order_identity_violations(order) == []
