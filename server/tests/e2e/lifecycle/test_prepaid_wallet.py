"""
E2E: Lifecycle — a prepaid wallet of credits, spent by the second.

One credit is one cent. The plan grants whole credits each month, the customer
buys more by the unit off-session, and usage is reported in fractions of a
credit: a runner priced by the minute is billed by the second.
"""

from datetime import datetime, timedelta
from typing import Any

import pytest
import time_machine
from httpx2 import AsyncClient

from polar.auth.scope import Scope
from polar.enums import SubscriptionRecurringInterval
from polar.kit.db.postgres import AsyncSession
from polar.kit.versioning import VERSION_HEADER
from polar.meter.aggregation import AggregationFunction, PropertyAggregation
from polar.meter.filter import Filter, FilterClause, FilterConjunction, FilterOperator
from polar.models import Meter, Organization, Product
from polar.models.benefit import BenefitType
from polar.reducer.service import reducer as reducer_service
from polar.version import V2027_01
from tests.e2e.infra import DrainFn, SchedulerSimulator, StripeSimulator
from tests.e2e.purchase.conftest import complete_purchase
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_benefit,
    create_meter,
    create_product,
    create_product_unit_based,
    set_product_benefits,
)

CREDIT_IN_DOLLARS = 0.01
PLAN_PRICE = 2000
PLAN_CREDITS = 2000
REVIEW_CREDITS = 100
DOLLARS_PER_MINUTE = {"alpine": 0.008, "debian": 0.016, "fedora": 0.022}

JAN_15 = datetime.fromisoformat("2024-01-15T12:00:00+00:00")
JAN_20 = datetime.fromisoformat("2024-01-20T12:00:00+00:00")
JAN_25 = datetime.fromisoformat("2024-01-25T12:00:00+00:00")
FEB_15 = datetime.fromisoformat("2024-02-15T12:00:00+00:00")

auth_subject_fixture = pytest.mark.auth(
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
            Scope.customers_write,
            Scope.customer_meters_read,
        },
    )
)


def credits_for(dollars_per_minute: float, seconds: int) -> float:
    return seconds * dollars_per_minute / 60 / CREDIT_IN_DOLLARS


class Wallet:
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
        self.plan: Product
        self.top_up: Product
        self.customer_id: str
        self._minutes = 0

    async def given_a_plan_and_a_top_up(self) -> None:
        self.organization.feature_settings = {
            "reducer_billing_enabled": True,
            "off_session_charges_enabled": True,
        }
        await self.save_fixture(self.organization)
        self.meter = await create_meter(
            self.save_fixture,
            organization=self.organization,
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="name", operator=FilterOperator.eq, value="usage"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="credits"
            ),
        )
        await reducer_service.sync_meter(self.session, self.meter)
        plan = await create_product(
            self.save_fixture,
            organization=self.organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(PLAN_PRICE, "usd")],
            is_tax_applicable=False,
        )
        monthly_credits = await create_benefit(
            self.save_fixture,
            organization=self.organization,
            type=BenefitType.meter_credit,
            properties={
                "meter_id": str(self.meter.id),
                "units": PLAN_CREDITS,
                "rollover": False,
            },
        )
        self.plan = await set_product_benefits(
            self.save_fixture, product=plan, benefits=[monthly_credits]
        )
        self.top_up = await create_product_unit_based(
            self.save_fixture,
            organization=self.organization,
            price_per_unit=1,
            recurring_interval=None,
        )
        self.top_up.is_tax_applicable = False
        await self.save_fixture(self.top_up)

    async def when_the_customer_subscribes(self, *, at: datetime) -> None:
        with time_machine.travel(at, tick=False):
            purchase = await complete_purchase(
                self.client,
                self.session,
                self.stripe_sim,
                self.drain,
                self.organization,
                self.plan,
                amount=PLAN_PRICE,
            )
        self.customer_id = purchase.order["customer_id"]

    async def when_credits_are_used(self, credits: float, *, at: datetime) -> None:
        self._minutes += 1
        timestamp = at + timedelta(minutes=self._minutes)
        with time_machine.travel(timestamp + timedelta(minutes=10), tick=False):
            response = await self.client.post(
                "/v1/events/ingest",
                json={
                    "events": [
                        {
                            "name": "usage",
                            "customer_id": self.customer_id,
                            "organization_id": str(self.organization.id),
                            "timestamp": timestamp.isoformat(),
                            "metadata": {"credits": credits},
                        }
                    ]
                },
            )
            assert response.status_code == 200, response.text
            await self.drain(ignored_actors={"email.send"})

    async def when_a_runner_runs(
        self, runner: str, seconds: int, *, at: datetime
    ) -> None:
        await self.when_credits_are_used(
            credits_for(DOLLARS_PER_MINUTE[runner], seconds), at=at
        )

    async def when_a_review_is_bought(self, *, at: datetime) -> None:
        await self.when_credits_are_used(REVIEW_CREDITS, at=at)

    async def when_a_top_up_is_charged(
        self, units: int, *, at: datetime, declined: bool = False
    ) -> tuple[int, dict[str, Any]]:
        with time_machine.travel(at, tick=False):
            response = await self.client.post(
                "/v1/orders/",
                json={
                    "organization_id": str(self.organization.id),
                    "customer_id": self.customer_id,
                    "product_id": str(self.top_up.id),
                    "units": units,
                },
            )
            assert response.status_code == 201, response.text
            draft = response.json()
            self.stripe_sim.expect_off_session_payment(
                amount=draft["total_amount"], declined=declined
            )
            response = await self.client.post(
                f"/v1/orders/{draft['id']}/finalize", json={}
            )
            await self.drain(ignored_actors={"email.send"})
        return response.status_code, draft if declined else response.json()

    async def when_the_order_is_credited(
        self, order: dict[str, Any], *, at: datetime
    ) -> None:
        with time_machine.travel(at, tick=False):
            response = await self.client.post(
                "/v1/customer-meters/credits",
                json={
                    "customer_id": self.customer_id,
                    "meter_id": str(self.meter.id),
                    "units": order["units"],
                    "rollover": True,
                    "external_id": order["id"],
                },
                headers={VERSION_HEADER: str(V2027_01)},
            )
            assert response.status_code in {200, 201}, response.text
            await self.drain(ignored_actors={"email.send"})

    async def when_the_customer_tops_up(self, units: int, *, at: datetime) -> None:
        status_code, order = await self.when_a_top_up_is_charged(units, at=at)
        assert status_code == 200, order
        await self.when_the_order_is_credited(order, at=at + timedelta(seconds=1))

    async def when_the_subscription_renews(
        self, *, at: datetime, paid: bool = True
    ) -> None:
        async def drain(**_kwargs: object) -> object:
            return await self.drain(ignored_actors={"email.send"})

        with time_machine.travel(at + timedelta(seconds=1), tick=False):
            assert await self.scheduler_sim.get_due_count() == 1
            await self.scheduler_sim.trigger_due_cycles(drain)  # type: ignore[arg-type]
            response = await self.client.get(
                "/v1/orders/", params={"sorting": "-created_at", "limit": 1}
            )
            (renewal,) = response.json()["items"]
            assert renewal["billing_reason"] == "subscription_cycle"
            if not paid:
                return
            await self.stripe_sim.send_order_charge_webhook(
                self.session,
                organization_id=self.organization.id,
                order_id=renewal["id"],
                amount=renewal["total_amount"],
            )
            await drain()

    async def then_the_balance(self, *, at: datetime) -> float:
        with time_machine.travel(at, tick=False):
            response = await self.client.get(
                "/v1/customer-meters/",
                params={
                    "customer_id": self.customer_id,
                    "meter_id": str(self.meter.id),
                },
            )
        assert response.status_code == 200, response.text
        (customer_meter,) = response.json()["items"]
        return customer_meter["balance"]

    async def then_the_order(self, order_id: str) -> dict[str, Any]:
        response = await self.client.get(f"/v1/orders/{order_id}")
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture
async def wallet(
    client: AsyncClient,
    session: AsyncSession,
    stripe_sim: StripeSimulator,
    drain: DrainFn,
    scheduler_sim: SchedulerSimulator,
    organization: Organization,
    save_fixture: SaveFixture,
) -> Wallet:
    wallet = Wallet(
        client, session, stripe_sim, drain, scheduler_sim, organization, save_fixture
    )
    await wallet.given_a_plan_and_a_top_up()
    await wallet.when_the_customer_subscribes(at=JAN_15)
    return wallet


@pytest.mark.anyio
class TestUsage:
    @auth_subject_fixture
    async def test_the_plan_grants_its_credits(self, wallet: Wallet) -> None:
        assert await wallet.then_the_balance(at=JAN_20) == PLAN_CREDITS

    @auth_subject_fixture
    async def test_usage_by_the_second_leaves_the_exact_balance(
        self, wallet: Wallet
    ) -> None:
        await wallet.when_a_runner_runs("alpine", 90, at=JAN_20)
        await wallet.when_a_runner_runs("debian", 45, at=JAN_20)
        await wallet.when_a_runner_runs("fedora", 30, at=JAN_20)
        await wallet.when_a_runner_runs("fedora", 1, at=JAN_20)
        await wallet.when_a_review_is_bought(at=JAN_20)

        used = 1.2 + 1.2 + 1.1 + 11 / 300 + 100
        assert await wallet.then_the_balance(at=JAN_25) == pytest.approx(
            PLAN_CREDITS - used, abs=1e-9
        )

    @auth_subject_fixture
    async def test_a_runner_at_a_new_price_needs_nothing_new(
        self, wallet: Wallet
    ) -> None:
        await wallet.when_credits_are_used(credits_for(0.0375, 7), at=JAN_20)

        assert await wallet.then_the_balance(at=JAN_25) == pytest.approx(
            PLAN_CREDITS - 0.4375, abs=1e-9
        )


@pytest.mark.anyio
class TestTopUp:
    @auth_subject_fixture
    async def test_a_top_up_charges_its_units_and_credits_them(
        self, wallet: Wallet
    ) -> None:
        status_code, order = await wallet.when_a_top_up_is_charged(1500, at=JAN_20)
        assert status_code == 200
        assert (order["status"], order["total_amount"]) == ("paid", 1500)

        await wallet.when_the_order_is_credited(order, at=JAN_20)

        assert await wallet.then_the_balance(at=JAN_25) == PLAN_CREDITS + 1500

    @auth_subject_fixture
    async def test_an_order_credited_twice_is_credited_once(
        self, wallet: Wallet
    ) -> None:
        _, order = await wallet.when_a_top_up_is_charged(1500, at=JAN_20)

        await wallet.when_the_order_is_credited(order, at=JAN_20)
        await wallet.when_the_order_is_credited(order, at=JAN_20 + timedelta(minutes=1))

        assert await wallet.then_the_balance(at=JAN_25) == PLAN_CREDITS + 1500

    @auth_subject_fixture
    async def test_a_declined_top_up_leaves_a_draft_to_charge_again(
        self, wallet: Wallet
    ) -> None:
        status_code, draft = await wallet.when_a_top_up_is_charged(
            1500, at=JAN_20, declined=True
        )

        assert status_code == 402
        assert (await wallet.then_the_order(draft["id"]))["status"] == "draft"
        assert await wallet.then_the_balance(at=JAN_25) == PLAN_CREDITS

    @auth_subject_fixture
    async def test_a_top_up_pays_back_an_overdraft(self, wallet: Wallet) -> None:
        await wallet.when_credits_are_used(PLAN_CREDITS - 1, at=JAN_20)
        await wallet.when_a_runner_runs("fedora", 60, at=JAN_20)
        assert await wallet.then_the_balance(at=JAN_25) == pytest.approx(-1.2, abs=1e-9)

        await wallet.when_the_customer_tops_up(500, at=JAN_25)

        assert await wallet.then_the_balance(at=JAN_25) == pytest.approx(
            498.8, abs=1e-9
        )


@pytest.mark.anyio
class TestRenewal:
    @auth_subject_fixture
    async def test_plan_credits_expire_and_bought_credits_carry_over(
        self, wallet: Wallet
    ) -> None:
        await wallet.when_credits_are_used(500, at=JAN_20)
        await wallet.when_the_customer_tops_up(1500, at=JAN_25)

        await wallet.when_the_subscription_renews(at=FEB_15)

        assert await wallet.then_the_balance(at=FEB_15) == PLAN_CREDITS + 1500

    @auth_subject_fixture
    async def test_plan_credits_wait_for_the_renewal_to_be_paid(
        self, wallet: Wallet
    ) -> None:
        await wallet.when_the_customer_tops_up(1500, at=JAN_25)

        await wallet.when_the_subscription_renews(at=FEB_15, paid=False)

        assert await wallet.then_the_balance(at=FEB_15) == 1500

    @auth_subject_fixture
    async def test_bought_credits_carry_over_with_their_decimals(
        self, wallet: Wallet
    ) -> None:
        await wallet.when_credits_are_used(PLAN_CREDITS + 0.5, at=JAN_20)
        await wallet.when_the_customer_tops_up(1500, at=JAN_25)
        assert await wallet.then_the_balance(at=JAN_25) == 1499.5

        await wallet.when_the_subscription_renews(at=FEB_15)

        assert await wallet.then_the_balance(at=FEB_15) == PLAN_CREDITS + 1499.5

    @auth_subject_fixture
    async def test_an_overdraft_carries_over_at_renewal(self, wallet: Wallet) -> None:
        await wallet.when_credits_are_used(PLAN_CREDITS + 2.2, at=JAN_20)

        await wallet.when_the_subscription_renews(at=FEB_15)

        assert await wallet.then_the_balance(at=FEB_15) == pytest.approx(
            PLAN_CREDITS - 2.2, abs=1e-9
        )

    @auth_subject_fixture
    async def test_a_top_up_after_renewal_adds_to_the_carried_overdraft(
        self, wallet: Wallet
    ) -> None:
        await wallet.when_credits_are_used(PLAN_CREDITS + 2.2, at=JAN_20)
        await wallet.when_the_subscription_renews(at=FEB_15)

        await wallet.when_the_customer_tops_up(5000, at=FEB_15 + timedelta(hours=1))

        assert await wallet.then_the_balance(
            at=FEB_15 + timedelta(hours=1)
        ) == pytest.approx(PLAN_CREDITS - 2.2 + 5000, abs=1e-9)
