"""
E2E: Lifecycle — subscription renewal.

An active subscription reaches the end of its billing period.
The scheduler picks it up via SubscriptionJobStore → enqueues subscription.cycle →
billing entries created → order.create_subscription_order runs →
new order with billing_reason=subscription_cycle.

Uses time_machine to control time so the scheduler's cron job picker logic is
exercised with realistic time progression instead of manual date manipulation.
"""

import uuid

import pytest
import time_machine
from httpx2 import AsyncClient

from polar.kit.db.postgres import AsyncSession
from polar.models import Organization, Product
from polar.models.order import OrderBillingReasonInternal
from polar.order.tasks import create_subscription_order
from tests.e2e.conftest import E2E_AUTH
from tests.e2e.infra import DrainFn, SchedulerSimulator, StripeSimulator
from tests.e2e.purchase.conftest import complete_purchase
from tests.fixtures.database import SaveFixture

# Purchase happens on Jan 15 → monthly sub ends Feb 15
PURCHASE_DATE = "2024-01-15T12:00:00Z"
RENEWAL_DATE = "2024-02-15T12:00:01Z"


@pytest.mark.anyio
class TestRenewal:
    @E2E_AUTH
    async def test_multiple_cycles(
        self,
        client: AsyncClient,
        session: AsyncSession,
        stripe_sim: StripeSimulator,
        drain: DrainFn,
        scheduler_sim: SchedulerSimulator,
        organization: Organization,
        monthly_product: Product,
    ) -> None:
        # Given: purchase a subscription
        with time_machine.travel(PURCHASE_DATE, tick=False):
            await complete_purchase(
                client,
                session,
                stripe_sim,
                drain,
                organization,
                monthly_product,
                amount=1500,
            )

        # Run 3 consecutive monthly cycles
        cycle_dates = [
            "2024-02-15T12:00:01Z",  # 1st renewal
            "2024-03-15T12:00:01Z",  # 2nd renewal
            "2024-04-15T12:00:01Z",  # 3rd renewal
        ]

        for cycle_date in cycle_dates:
            with time_machine.travel(cycle_date, tick=False):
                assert await scheduler_sim.get_due_count() == 1, (
                    f"Expected 1 due sub at {cycle_date}"
                )
                await scheduler_sim.trigger_due_cycles(drain)

        # Verify all orders exist: 1 creation + 3 renewals = 4 total
        response = await client.get("/v1/orders/", params={"limit": 10})
        assert response.status_code == 200
        orders = response.json()
        assert orders["pagination"]["total_count"] == 4

        cycle_orders = [
            o for o in orders["items"] if o["billing_reason"] == "subscription_cycle"
        ]
        assert len(cycle_orders) == 3

        # Subscription period should now be Apr 15 → May 15
        response = await client.get("/v1/subscriptions/")
        sub = response.json()["items"][0]
        assert sub["current_period_start"].startswith("2024-04-15")
        assert sub["current_period_end"].startswith("2024-05-15")

    @pytest.mark.parametrize(
        ("checkout_payments", "subscription_renewals", "expect_renewal"),
        [
            pytest.param(True, True, True, id="both-on"),
            pytest.param(False, True, True, id="checkout-off-renewals-on"),
            pytest.param(True, False, False, id="renewals-off"),
        ],
    )
    @E2E_AUTH
    async def test_capability_gates_renewal(
        self,
        checkout_payments: bool,
        subscription_renewals: bool,
        expect_renewal: bool,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        stripe_sim: StripeSimulator,
        drain: DrainFn,
        scheduler_sim: SchedulerSimulator,
        organization: Organization,
        monthly_product: Product,
    ) -> None:
        """The org has two capabilities that govern recurring billing:
        ``checkout_payments`` (gates first-time / non-renewal payments) and
        ``subscription_renewals`` (gates renewal payments AND scheduler
        picking). The ``checkout=off, renewals=on`` case used to drop
        renewals because they were tagged with ``PaymentTrigger.purchase``."""
        with time_machine.travel(PURCHASE_DATE, tick=False):
            await complete_purchase(
                client,
                session,
                stripe_sim,
                drain,
                organization,
                monthly_product,
                amount=1500,
            )

        # Flip capabilities after the initial purchase has paid — toggling
        # checkout_payments beforehand would block the purchase itself.
        organization.capabilities = {
            **organization.capabilities,
            "checkout_payments": checkout_payments,
            "subscription_renewals": subscription_renewals,
        }
        await save_fixture(organization)
        stripe_sim.mock.create_payment_intent.reset_mock()

        with time_machine.travel(RENEWAL_DATE, tick=False):
            assert await scheduler_sim.get_due_count() == (1 if expect_renewal else 0)
            await scheduler_sim.trigger_due_cycles(drain)

        assert stripe_sim.mock.create_payment_intent.called is expect_renewal
        response = await client.get("/v1/orders/", params={"limit": 10})
        cycle_orders = [
            o
            for o in response.json()["items"]
            if o["billing_reason"] == "subscription_cycle"
        ]
        assert len(cycle_orders) == (1 if expect_renewal else 0)

    @E2E_AUTH
    async def test_revoke_during_grace_period_does_not_charge(
        self,
        client: AsyncClient,
        session: AsyncSession,
        stripe_sim: StripeSimulator,
        drain: DrainFn,
        scheduler_sim: SchedulerSimulator,
        organization: Organization,
        monthly_product: Product,
    ) -> None:
        with time_machine.travel(PURCHASE_DATE, tick=False):
            await complete_purchase(
                client,
                session,
                stripe_sim,
                drain,
                organization,
                monthly_product,
                amount=1500,
            )

        stripe_sim.mock.create_payment_intent.reset_mock()

        with time_machine.travel(RENEWAL_DATE, tick=False):
            assert await scheduler_sim.get_due_count() == 1

            async def _drain_defer_order(**_kwargs: object) -> object:
                return await drain(ignored_actors={"order.create_subscription_order"})

            await scheduler_sim.trigger_due_cycles(_drain_defer_order)  # type: ignore[arg-type]

        response = await client.get("/v1/subscriptions/")
        assert response.status_code == 200
        sub = response.json()["items"][0]
        assert sub["current_period_start"].startswith("2024-02-15")
        sub_id = sub["id"]

        with time_machine.travel("2024-02-15T12:05:00Z", tick=False):
            response = await client.delete(f"/v1/subscriptions/{sub_id}")
            assert response.status_code == 200
            assert response.json()["ended_at"] is not None
            await drain()

        with time_machine.travel("2024-02-15T12:15:01Z", tick=False):
            await create_subscription_order(
                uuid.UUID(sub_id),
                OrderBillingReasonInternal.subscription_cycle,
                cutoff="2024-02-15T12:00:00+00:00",
            )
            await drain()

        assert not stripe_sim.mock.create_payment_intent.called
        response = await client.get("/v1/orders/", params={"limit": 10})
        assert response.status_code == 200
        cycle_orders = [
            o
            for o in response.json()["items"]
            if o["billing_reason"] == "subscription_cycle"
        ]
        assert len(cycle_orders) == 0
