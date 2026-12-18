"""
E2E: Lifecycle — a subscription moved to a team customer of its own.

An owner holds two workspaces' subscriptions on one customer, each with 10
included units at $1 beyond. Each scenario reads top to bottom: what the
workspaces used, which ones move, then what each customer holds and what the
renewals bill.
"""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest
import time_machine
from httpx2 import AsyncClient

from polar.auth.scope import Scope
from polar.enums import SubscriptionRecurringInterval
from polar.kit.db.postgres import AsyncSession
from polar.meter.aggregation import Aggregation
from polar.models import Customer, Organization, PaymentMethod, Subscription
from polar.models.benefit import BenefitType
from polar.redis import Redis
from polar.reducer.service import reducer as reducer_service
from scripts.move_subscription_to_team_customer import MoveRefused, move
from tests.e2e.infra import DrainFn, SchedulerSimulator, StripeSimulator
from tests.e2e.lifecycle.test_reducer_billing import (
    BASE_FEE,
    FEB_15,
    JAN_15,
    JAN_20,
    Scenario,
    average_of,
    max_of,
    sum_of,
)
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    METER_TEST_EVENT,
    create_benefit,
    create_product,
    set_product_benefits,
)

JAN_16 = datetime.fromisoformat("2024-01-16T12:00:00+00:00")
JAN_25 = datetime.fromisoformat("2024-01-25T12:00:00+00:00")
JAN_26 = datetime.fromisoformat("2024-01-26T12:00:00+00:00")
FEB_16 = datetime.fromisoformat("2024-02-16T12:00:00+00:00")

INCLUDED_UNITS = 10
WORKSPACE_KEY = "workspace"
SUBSCRIPTION_KEY = "workspace_id"

pytestmark = pytest.mark.billing_invariants_skip(
    "credits_once_per_period",
    "The move hands benefit grants to the new customer, while the credits "
    "they gave stay with the old one",
)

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
            Scope.customers_read,
            Scope.customers_write,
            Scope.customer_meters_read,
        },
    )
)


class Owner(Scenario):
    def __init__(
        self,
        client: AsyncClient,
        session: AsyncSession,
        stripe_sim: StripeSimulator,
        drain: DrainFn,
        scheduler_sim: SchedulerSimulator,
        organization: Organization,
        save_fixture: SaveFixture,
        redis: Redis,
    ) -> None:
        super().__init__(
            client,
            session,
            stripe_sim,
            drain,
            scheduler_sim,
            organization,
            save_fixture,
        )
        self.redis = redis
        self.subscriptions: dict[str, str] = {}
        self.customers: dict[str, str] = {}

    async def given_two_workspaces_on_a_meter(
        self, aggregation: Aggregation, *, unit_amounts: tuple[int, int] = (100, 100)
    ) -> None:
        self.organization.subscription_settings = {
            **self.organization.subscription_settings,
            "allow_multiple_subscriptions": True,
        }
        await self.given_a_meter(aggregation)
        included = await create_benefit(
            self.save_fixture,
            organization=self.organization,
            type=BenefitType.meter_credit,
            properties={
                "meter_id": str(self.meter.id),
                "units": INCLUDED_UNITS,
                "rollover": False,
            },
        )
        plans = [
            await set_product_benefits(
                self.save_fixture,
                product=await create_product(
                    self.save_fixture,
                    organization=self.organization,
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[
                        (BASE_FEE, "usd"),
                        (self.meter, Decimal(unit_amount), None, "usd"),
                    ],
                    is_tax_applicable=False,
                ),
                benefits=[included],
            )
            for unit_amount in unit_amounts
        ]
        for workspace, at, plan in (
            ("workspace_1", JAN_15, plans[0]),
            ("workspace_2", JAN_16, plans[1]),
        ):
            await self.when_the_customer_subscribes(plan, at=at)
            self.subscriptions[workspace] = self.subscription_id
            await self.given_the_subscription_names(workspace, workspace)
        self.customers["owner"] = self.customer_id

    async def given_the_subscription_names(
        self, subscription: str, workspace: str | None
    ) -> None:
        model = await self.session.get_one(
            Subscription, self.subscriptions[subscription]
        )
        model.user_metadata = {} if workspace is None else {SUBSCRIPTION_KEY: workspace}
        await self.session.flush()

    async def when_a_workspace_uses(
        self, workspace: str, value: int, *, at: datetime
    ) -> None:
        customer = (
            {"external_customer_id": workspace}
            if workspace in self.customers
            else {"customer_id": self.customers["owner"]}
        )
        with time_machine.travel(at + timedelta(minutes=10), tick=False):
            response = await self.client.post(
                "/v1/events/ingest",
                json={
                    "events": [
                        {
                            "name": METER_TEST_EVENT,
                            **customer,
                            "organization_id": str(self.organization.id),
                            "timestamp": at.isoformat(),
                            "metadata": {"tokens": value, WORKSPACE_KEY: workspace},
                        }
                    ]
                },
            )
            assert response.status_code == 200, response.text
            await self.drain(ignored_actors={"email.send"})

    async def when_a_workspace_moves(self, workspace: str, *, at: datetime) -> None:
        with time_machine.travel(at, tick=False):
            await move(
                self.session,
                self.redis,
                self.subscriptions[workspace],  # type: ignore[arg-type]
                SUBSCRIPTION_KEY,
                WORKSPACE_KEY,
                None,
            )
            await self.session.flush()
            await self.drain(ignored_actors={"email.send"})
        # The carried usage sits in the open bucket until the periodic sync.
        synced_at = at + timedelta(minutes=6)
        with time_machine.travel(synced_at, tick=False):
            await reducer_service.enqueue_bucket_syncs(self.session, at=synced_at)
            await self.drain(ignored_actors={"email.send"})
        self.session.expire_all()
        response = await self.client.get(f"/v1/customers/external/{workspace}")
        assert response.status_code == 200, response.text
        self.customers[workspace] = response.json()["id"]

    async def when_the_renewal_is_paid(self, *, at: datetime) -> int:
        await self.when_the_subscription_renews(at=at)
        with time_machine.travel(at + timedelta(seconds=2), tick=False):
            response = await self.client.get(
                "/v1/orders/", params={"sorting": "-created_at", "limit": 1}
            )
            (order,) = response.json()["items"]
            await self.stripe_sim.send_order_charge_webhook(
                self.session,
                organization_id=self.organization.id,
                order_id=order["id"],
                amount=order["total_amount"],
            )
            await self.drain(ignored_actors={"email.send"})
        return order["total_amount"] - BASE_FEE

    async def then_the_meter_of(self, customer: str) -> tuple[float, float]:
        response = await self.client.get(
            "/v1/customer-meters/", params={"customer_id": self.customers[customer]}
        )
        assert response.status_code == 200, response.text
        (meter,) = response.json()["items"]
        return meter["consumed_units"], meter["credited_units"]


@pytest.fixture
def owner(
    client: AsyncClient,
    session: AsyncSession,
    stripe_sim: StripeSimulator,
    drain: DrainFn,
    scheduler_sim: SchedulerSimulator,
    organization: Organization,
    save_fixture: SaveFixture,
    redis: Redis,
) -> Owner:
    return Owner(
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
class TestSumMeter:
    @auth_subject_fixture
    @pytest.mark.parametrize(
        "order",
        [("workspace_1", "workspace_2"), ("workspace_2", "workspace_1")],
    )
    async def test_the_shared_balance_is_settled_at_the_move_whatever_the_order(
        self, owner: Owner, order: tuple[str, str]
    ) -> None:
        await owner.given_two_workspaces_on_a_meter(sum_of("tokens"))
        await owner.when_a_workspace_uses("workspace_1", 12, at=JAN_20)
        await owner.when_a_workspace_uses("workspace_2", 5, at=JAN_20)

        for workspace in order:
            await owner.when_a_workspace_moves(workspace, at=JAN_25)

        # workspace_2's unused units cover the 2 workspace_1 overdrew.
        assert await owner.then_the_meter_of("workspace_1") == (10, 10)
        assert await owner.then_the_meter_of("workspace_2") == (7, 10)
        assert await owner.then_the_meter_of("owner") == (17, 17)

        await owner.when_a_workspace_uses("workspace_1", 3, at=JAN_26)

        assert await owner.when_the_renewal_is_paid(at=FEB_15) == 300
        assert await owner.when_the_renewal_is_paid(at=FEB_16) == 0

    @auth_subject_fixture
    async def test_the_workspace_left_behind_is_billed_by_the_owner(
        self, owner: Owner
    ) -> None:
        await owner.given_two_workspaces_on_a_meter(sum_of("tokens"))
        await owner.when_a_workspace_uses("workspace_1", 12, at=JAN_20)
        await owner.when_a_workspace_uses("workspace_2", 5, at=JAN_20)

        await owner.when_a_workspace_moves("workspace_2", at=JAN_25)

        assert await owner.then_the_meter_of("workspace_2") == (7, 10)
        assert await owner.then_the_meter_of("owner") == (17, 17)

        await owner.when_a_workspace_uses("workspace_1", 3, at=JAN_26)

        assert await owner.when_the_renewal_is_paid(at=FEB_15) == 300
        assert await owner.when_the_renewal_is_paid(at=FEB_16) == 0


@pytest.mark.anyio
class TestMaxMeter:
    @auth_subject_fixture
    async def test_each_workspace_carries_its_peak(
        self, owner: Owner, capsys: pytest.CaptureFixture[str]
    ) -> None:
        await owner.given_two_workspaces_on_a_meter(max_of("tokens"))
        await owner.when_a_workspace_uses("workspace_1", 12, at=JAN_20)
        await owner.when_a_workspace_uses("workspace_2", 5, at=JAN_20)

        await owner.when_a_workspace_moves("workspace_2", at=JAN_25)

        assert "bills $0.00 before the move, $2.00 after" in capsys.readouterr().out
        # The owner is left with workspace_1's peak against its own units.
        assert await owner.then_the_meter_of("workspace_2") == (5, 10)
        assert await owner.then_the_meter_of("owner") == (12, 10)

        await owner.when_a_workspace_moves("workspace_1", at=JAN_25)

        assert "bills $2.00 before the move, $2.00 after" in capsys.readouterr().out
        assert await owner.then_the_meter_of("workspace_1") == (12, 10)
        assert await owner.then_the_meter_of("owner") == (12, 12)

        assert await owner.when_the_renewal_is_paid(at=FEB_15) == 200
        assert await owner.when_the_renewal_is_paid(at=FEB_16) == 0

    @auth_subject_fixture
    async def test_the_owner_is_billed_at_the_price_of_its_own_plan(
        self, owner: Owner, capsys: pytest.CaptureFixture[str]
    ) -> None:
        await owner.given_two_workspaces_on_a_meter(
            max_of("tokens"), unit_amounts=(100, 300)
        )
        await owner.when_a_workspace_uses("workspace_1", 12, at=JAN_20)
        await owner.when_a_workspace_uses("workspace_2", 5, at=JAN_20)

        await owner.when_a_workspace_moves("workspace_2", at=JAN_25)

        assert "bills $0.00 before the move, $2.00 after" in capsys.readouterr().out
        assert await owner.when_the_renewal_is_paid(at=FEB_15) == 200


@pytest.mark.anyio
class TestPaymentMethod:
    @auth_subject_fixture
    async def test_a_subscription_without_its_own_takes_the_owner_default(
        self, owner: Owner, session: AsyncSession
    ) -> None:
        await owner.given_two_workspaces_on_a_meter(sum_of("tokens"))
        subscription = await session.get_one(
            Subscription, owner.subscriptions["workspace_1"]
        )
        subscription.payment_method_id = None
        await session.flush()

        await owner.when_a_workspace_moves("workspace_1", at=JAN_25)

        source = await session.get_one(Customer, owner.customers["owner"])
        target = await session.get_one(Customer, owner.customers["workspace_1"])
        assert source.default_payment_method_id is not None
        assert target.default_payment_method_id is not None
        default = await session.get_one(PaymentMethod, source.default_payment_method_id)
        copy = await session.get_one(PaymentMethod, target.default_payment_method_id)
        assert copy.processor_id == default.processor_id


@pytest.mark.anyio
class TestRefusal:
    @auth_subject_fixture
    async def test_an_average_meter_is_refused(self, owner: Owner) -> None:
        await owner.given_two_workspaces_on_a_meter(average_of("tokens"))

        with pytest.raises(MoveRefused):
            await owner.when_a_workspace_moves("workspace_1", at=JAN_25)

    @auth_subject_fixture
    async def test_a_subscription_that_names_no_workspace_is_refused(
        self, owner: Owner
    ) -> None:
        await owner.given_two_workspaces_on_a_meter(sum_of("tokens"))
        await owner.given_the_subscription_names("workspace_1", None)

        with pytest.raises(MoveRefused):
            await owner.when_a_workspace_moves("workspace_1", at=JAN_25)

    @auth_subject_fixture
    async def test_a_workspace_with_two_subscriptions_is_refused(
        self, owner: Owner
    ) -> None:
        await owner.given_two_workspaces_on_a_meter(sum_of("tokens"))
        await owner.given_the_subscription_names("workspace_2", "workspace_1")

        with pytest.raises(MoveRefused):
            await owner.when_a_workspace_moves("workspace_1", at=JAN_25)

    @auth_subject_fixture
    async def test_a_workspace_that_already_has_a_customer_is_refused(
        self, owner: Owner
    ) -> None:
        await owner.given_two_workspaces_on_a_meter(sum_of("tokens"))
        response = await owner.client.post(
            "/v1/customers/",
            json={
                "email": "workspace@example.com",
                "external_id": "workspace_1",
                "organization_id": str(owner.organization.id),
            },
        )
        assert response.status_code == 201, response.text

        with pytest.raises(MoveRefused):
            await owner.when_a_workspace_moves("workspace_1", at=JAN_25)
