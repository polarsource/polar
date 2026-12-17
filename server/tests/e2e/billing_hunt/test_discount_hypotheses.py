"""Discount and minimum-amount hypotheses from the code review."""

from datetime import datetime

import pytest
from polar_currency import get_minimum_currency_amount

from polar.auth.scope import Scope
from polar.models.discount import DiscountDuration, DiscountType
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.random_objects import create_discount

from .conftest import known_bug
from .world import World

JAN_15 = datetime.fromisoformat("2024-01-15T12:00:00+00:00")

DISCOUNT_AUTH = pytest.mark.auth(
    AuthSubjectFixture(
        subject="user",
        scopes={
            Scope.checkouts_read,
            Scope.checkouts_write,
            Scope.orders_read,
            Scope.subscriptions_read,
            Scope.subscriptions_write,
            Scope.discounts_read,
            Scope.discounts_write,
        },
    )
)


@pytest.mark.anyio
class TestRedeemedMultiCurrencyDiscount:
    """W2: a redeemed discount's amounts are locked, in every currency."""

    @known_bug(
        "A legacy amount/currency update replaces every currency of a redeemed discount"
    )
    @DISCOUNT_AUTH
    async def test_legacy_update_keeps_the_other_currencies(self, world: World) -> None:
        plan = await world.plan("Basic", base=1_000)
        discount = await create_discount(
            world.save_fixture,
            type=DiscountType.fixed,
            amounts={"usd": 500, "eur": 450},
            duration=DiscountDuration.forever,
            organization=world.organization,
        )
        await world.subscribe(plan, at=JAN_15, discount=discount)

        response = await world.client.get(f"/v1/discounts/{discount.id}")
        assert response.status_code == 200
        assert response.json()["redemptions_count"] >= 1

        patch = await world.client.patch(
            f"/v1/discounts/{discount.id}", json={"amount": 500, "currency": "usd"}
        )
        response = await world.client.get(f"/v1/discounts/{discount.id}")
        assert response.json()["amounts"] == {"usd": 500, "eur": 450}, (
            patch.status_code,
            response.json()["amounts"],
        )


@pytest.mark.anyio
class TestDiscountBelowTheMinimumCharge:
    """W5: a discount must not leave a charge Stripe can't take."""

    @known_bug(
        "A discount can leave a checkout total under the processor's minimum charge"
    )
    @DISCOUNT_AUTH
    async def test_checkout_total_is_zero_or_chargeable(self, world: World) -> None:
        plan = await world.plan("Basic", base=1_000)
        discount = await world.fixed_discount(975, DiscountDuration.once)

        response = await world.client.post(
            "/v1/checkouts/",
            json={"products": [str(plan.id)], "discount_id": str(discount.id)},
        )
        assert response.status_code == 201, response.text
        total = response.json()["total_amount"]
        assert total == 0 or total >= get_minimum_currency_amount("usd"), total


@pytest.mark.anyio
class TestLegacyDiscountUpdateImpact:
    """W2 impact: what happens to a EUR subscriber after the legacy update."""

    @pytest.mark.parametrize(
        "legacy_update",
        [
            False,
            pytest.param(
                True,
                marks=known_bug(
                    "After a legacy update drops EUR from a redeemed discount, the EUR renewal fails with KeyError"
                ),
            ),
        ],
    )
    @DISCOUNT_AUTH
    async def test_eur_subscription_renews_with_its_discount(
        self, world: World, legacy_update: bool
    ) -> None:
        plan = await world.plan("Basic", base=1_000, extra_prices=[(900, "eur")])
        discount = await create_discount(
            world.save_fixture,
            type=DiscountType.fixed,
            amounts={"usd": 500, "eur": 450},
            duration=DiscountDuration.forever,
            organization=world.organization,
        )
        result = await world.subscribe(
            plan, at=JAN_15, discount=discount, currency="eur"
        )
        assert result["checkout"]["currency"] == "eur"
        assert result["checkout"]["discount_amount"] == 450

        body: dict[str, object] = {"name": "Renamed"}
        if legacy_update:
            body |= {"amount": 500, "currency": "usd"}
        patch = await world.client.patch(f"/v1/discounts/{discount.id}", json=body)
        assert patch.status_code == 200, patch.text

        await world.run_scheduler(
            at=datetime.fromisoformat("2024-02-15T12:00:01+00:00"), expected=1
        )
        renewal = [
            o
            for o in await world.orders()
            if o["billing_reason"] == "subscription_cycle"
        ]
        assert len(renewal) == 1, renewal
        assert renewal[0]["currency"] == "eur"
        assert renewal[0]["discount_amount"] == 450, renewal[0]
