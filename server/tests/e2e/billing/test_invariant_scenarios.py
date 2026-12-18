"""Billing paths the identical-plan test doesn't take, left to the invariants.

Each test only drives a flow; the billing invariants decide whether the money
it left behind is right.
"""

from datetime import datetime
from decimal import Decimal

import pytest

from polar.enums import SubscriptionRecurringInterval
from polar.models.discount import DiscountDuration
from tests.e2e.infra.invariants import billing_invariant_violations

from .conftest import BILLING_AUTH, known_bug
from .world import World


def at(value: str) -> datetime:
    return datetime.fromisoformat(f"{value}+00:00")


@pytest.mark.anyio
class TestPastDueRecovery:
    @pytest.mark.parametrize(
        "meter_interval",
        [
            None,
            pytest.param(
                SubscriptionRecurringInterval.month,
                marks=known_bug(
                    "Recovering from past_due with a grace period and a meter cycle grants the period's credits twice"
                ),
            ),
        ],
    )
    @BILLING_AUTH
    async def test_renewal_paid_within_the_grace_period(
        self, world: World, meter_interval: SubscriptionRecurringInterval | None
    ) -> None:
        world.organization.subscription_settings = {
            **world.organization.subscription_settings,
            "benefit_revocation_grace_period": 7,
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
        await world.report_usage(bought["customer_id"], 4, at=at("2024-01-20T12:00:00"))

        await world.run_scheduler(
            at=at("2024-02-15T12:00:01"), expected=1, decline=True
        )
        renewal = (await world.orders())[-1]
        await world.fail_order_payment(renewal["id"], at=at("2024-02-15T12:00:05"))
        await world.pay_order(renewal["id"], at=at("2024-02-17T12:00:00"))

        subscription = await world.subscription(bought["subscription_id"])
        assert subscription["status"] == "active"
        assert await billing_invariant_violations(world.session) == []


@pytest.mark.anyio
class TestDiscountedCheckout:
    @pytest.mark.parametrize(
        "discount_amount",
        [
            900,
            pytest.param(
                975,
                marks=known_bug(
                    "A discount can leave a checkout total under the processor's minimum charge"
                ),
            ),
        ],
    )
    @BILLING_AUTH
    async def test_fixed_discount_close_to_the_price(
        self, world: World, discount_amount: int
    ) -> None:
        plan = await world.plan("Basic", base=1_000)
        discount = await world.fixed_discount(discount_amount, DiscountDuration.once)

        response = await world.client.post(
            "/v1/checkouts/",
            json={"products": [str(plan.id)], "discount_id": str(discount.id)},
        )

        assert response.status_code == 201, response.text
        assert await billing_invariant_violations(world.session) == []
