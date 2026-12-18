"""
E2E: Lifecycle — meter credits across a plan change on a separate meter cycle.

A mid-meter-cycle plan change defers usage settlement to the meter boundary so
both plans' usage is billed together against the period's net credits, matching
the customer's balance.
"""

import uuid
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
import time_machine
from httpx2 import AsyncClient

from polar.auth.scope import Scope
from polar.customer_meter.service import customer_meter as customer_meter_service
from polar.enums import SubscriptionRecurringInterval
from polar.kit.db.postgres import AsyncSession
from polar.meter.aggregation import AggregationFunction, PropertyAggregation
from polar.models import Customer, Meter, Organization, Product
from polar.models.benefit import BenefitType
from polar.reducer.service import reducer as reducer_service
from tests.e2e.infra import DrainFn, SchedulerSimulator, StripeSimulator
from tests.e2e.purchase.conftest import complete_purchase
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    METER_TEST_EVENT,
    create_benefit,
    create_meter,
    create_product,
    set_product_benefits,
)

CENTS_PER_UNIT = 100

JAN_15 = datetime.fromisoformat("2024-01-15T12:00:00+00:00")
JAN_20 = datetime.fromisoformat("2024-01-20T12:00:00+00:00")
JAN_31 = datetime.fromisoformat("2024-01-31T00:00:00+00:00")
FEB_5 = datetime.fromisoformat("2024-02-05T12:00:00+00:00")
FEB_15 = datetime.fromisoformat("2024-02-15T12:00:00+00:00")

auth_subject_fixture = pytest.mark.auth(
    AuthSubjectFixture(
        subject="user",
        scopes={
            Scope.checkouts_read,
            Scope.checkouts_write,
            Scope.orders_read,
            Scope.subscriptions_read,
            Scope.subscriptions_write,
            Scope.events_write,
        },
    )
)


class Scenario:
    def __init__(
        self,
        client: AsyncClient,
        session: AsyncSession,
        stripe_sim: StripeSimulator,
        drain: DrainFn,
        scheduler_sim: SchedulerSimulator,
        organization: Organization,
        save_fixture: SaveFixture,
    ) -> None:
        self.client = client
        self.session = session
        self.stripe_sim = stripe_sim
        self.drain = drain
        self.scheduler_sim = scheduler_sim
        self.organization = organization
        self.save_fixture = save_fixture
        self.meter: Meter
        self.metered_price_ids: set[str] = set()
        self.customer_id: str
        self.subscription_id: str

    async def _drain(self) -> None:
        await self.drain(ignored_actors={"email.send"})

    async def given_an_organization_with_a_sum_meter(self) -> None:
        self.organization.feature_settings = {"reducer_billing_enabled": True}
        await self.save_fixture(self.organization)
        self.meter = await create_meter(
            self.save_fixture,
            organization=self.organization,
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        await reducer_service.sync_meter(self.session, self.meter)

    async def given_a_yearly_plan_with_a_monthly_meter_cycle(
        self, name: str, *, base: int, credits: int
    ) -> Product:
        product = await create_product(
            self.save_fixture,
            organization=self.organization,
            name=name,
            recurring_interval=SubscriptionRecurringInterval.year,
            meter_interval=SubscriptionRecurringInterval.month,
            prices=[
                (base, "usd"),
                (self.meter, Decimal(CENTS_PER_UNIT), None, "usd"),
            ],
            is_tax_applicable=False,
        )
        benefit = await create_benefit(
            self.save_fixture,
            organization=self.organization,
            type=BenefitType.meter_credit,
            properties={
                "meter_id": str(self.meter.id),
                "units": credits,
                "rollover": False,
            },
            description=f"{credits} credits",
        )
        await set_product_benefits(
            self.save_fixture, product=product, benefits=[benefit]
        )
        self.metered_price_ids.update(
            str(price.id)
            for price in product.prices
            if getattr(price, "meter_id", None)
        )
        return product

    async def when_the_customer_subscribes(
        self, plan: Product, *, at: datetime
    ) -> None:
        with time_machine.travel(at, tick=False):
            purchase = await complete_purchase(
                self.client,
                self.session,
                self.stripe_sim,
                self.drain,
                self.organization,
                plan,
                amount=plan.prices[0].price_amount,  # type: ignore[attr-defined]
            )
        self.customer_id = purchase.order["customer_id"]
        self.subscription_id = purchase.order["subscription_id"]

    async def when_usage_is_reported(self, value: int, *, at: datetime) -> None:
        with time_machine.travel(at + timedelta(minutes=10), tick=False):
            response = await self.client.post(
                "/v1/events/ingest",
                json={
                    "events": [
                        {
                            "name": METER_TEST_EVENT,
                            "customer_id": self.customer_id,
                            "organization_id": str(self.organization.id),
                            "timestamp": at.isoformat(),
                            "metadata": {"tokens": value},
                        }
                    ]
                },
            )
            assert response.status_code == 200, response.text
            await self._drain()

    async def when_the_customer_switches_to(
        self, plan: Product, *, at: datetime
    ) -> None:
        with time_machine.travel(at, tick=False):
            response = await self.client.patch(
                f"/v1/subscriptions/{self.subscription_id}",
                json={"product_id": str(plan.id), "proration_behavior": "prorate"},
            )
            assert response.status_code == 200, response.text
            await self._drain()

    async def when_the_meter_cycles(self, *, at: datetime) -> None:
        async def drain(**_kwargs: object) -> None:
            await self._drain()

        with time_machine.travel(at + timedelta(seconds=1), tick=False):
            assert await self.scheduler_sim.get_due_count() == 1
            await self.scheduler_sim.trigger_due_cycles(drain)  # type: ignore[arg-type]

    async def then_the_balance(self, *, at: datetime) -> Decimal:
        with time_machine.travel(at + timedelta(minutes=30), tick=False):
            customer = await self.session.get(Customer, uuid.UUID(self.customer_id))
            assert customer is not None
            rollover, non_rollover = await customer_meter_service.get_unused_units(
                self.session, customer, self.meter
            )
            return Decimal(rollover + non_rollover)

    async def then_the_billed_usage(self) -> int:
        response = await self.client.get("/v1/orders/", params={"limit": 20})
        assert response.status_code == 200
        return sum(
            item["amount"]
            for order in response.json()["items"]
            if order["billing_reason"] == "subscription_meter_cycle"
            for item in order["items"]
            if item["product_price_id"] in self.metered_price_ids
        )


@pytest.fixture
def scenario(
    client: AsyncClient,
    session: AsyncSession,
    stripe_sim: StripeSimulator,
    drain: DrainFn,
    scheduler_sim: SchedulerSimulator,
    organization: Organization,
    save_fixture: SaveFixture,
) -> Scenario:
    return Scenario(
        client, session, stripe_sim, drain, scheduler_sim, organization, save_fixture
    )


@pytest.mark.anyio
class TestDowngradeMidMeterCycle:
    @auth_subject_fixture
    async def test_usage_within_the_credits_is_not_billed(
        self, scenario: Scenario
    ) -> None:
        await scenario.given_an_organization_with_a_sum_meter()
        large = await scenario.given_a_yearly_plan_with_a_monthly_meter_cycle(
            "Large", base=20000, credits=30
        )
        small = await scenario.given_a_yearly_plan_with_a_monthly_meter_cycle(
            "Small", base=10000, credits=10
        )

        await scenario.when_the_customer_subscribes(large, at=JAN_15)
        await scenario.when_usage_is_reported(5, at=JAN_20)
        await scenario.when_the_customer_switches_to(small, at=JAN_31)
        await scenario.when_usage_is_reported(4, at=FEB_5)

        # 30 - 30 + 10 credits, 9 units used
        assert await scenario.then_the_balance(at=FEB_5) == 1

        await scenario.when_the_meter_cycles(at=FEB_15)

        assert await scenario.then_the_billed_usage() == 0

    @auth_subject_fixture
    async def test_usage_above_the_credits_bills_only_the_overage(
        self, scenario: Scenario
    ) -> None:
        await scenario.given_an_organization_with_a_sum_meter()
        large = await scenario.given_a_yearly_plan_with_a_monthly_meter_cycle(
            "Large", base=20000, credits=30
        )
        small = await scenario.given_a_yearly_plan_with_a_monthly_meter_cycle(
            "Small", base=10000, credits=10
        )

        await scenario.when_the_customer_subscribes(large, at=JAN_15)
        await scenario.when_usage_is_reported(5, at=JAN_20)
        await scenario.when_the_customer_switches_to(small, at=JAN_31)
        await scenario.when_usage_is_reported(8, at=FEB_5)

        # 30 - 30 + 10 credits, 13 units used -> 3 overage units
        assert await scenario.then_the_balance(at=FEB_5) == 0

        await scenario.when_the_meter_cycles(at=FEB_15)

        assert await scenario.then_the_billed_usage() == 3 * CENTS_PER_UNIT
