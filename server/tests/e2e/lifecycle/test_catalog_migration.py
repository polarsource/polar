"""
E2E: Lifecycle — moving customers from an archived catalog version to the live one.

The live version changed the meter, so it's a new meter row. Credits the customer
hasn't used must follow them to the live meter instead of staying on the old one.
"""

import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
import time_machine
from httpx2 import AsyncClient
from sqlalchemy import select

from polar.auth.scope import Scope
from polar.catalog_migration.service import (
    catalog_migration as catalog_migration_service,
)
from polar.customer_meter.repository import CustomerMeterRepository
from polar.customer_meter.service import customer_meter as customer_meter_service
from polar.enums import SubscriptionRecurringInterval
from polar.event.system import SystemEvent
from polar.kit.db.postgres import AsyncSession
from polar.kit.versioning import VERSION_HEADER
from polar.meter.aggregation import AggregationFunction, PropertyAggregation
from polar.models import (
    Catalog,
    Customer,
    Event,
    Meter,
    Organization,
    Product,
    SubscriptionUpdate,
)
from polar.models.benefit import BenefitType
from polar.models.catalog import CatalogStatus
from polar.models.event import EventSource
from polar.reducer.service import reducer as reducer_service
from polar.subscription.service import subscription as subscription_service
from polar.version import V2027_01
from tests.e2e.infra import DrainFn, SchedulerSimulator, StripeSimulator
from tests.e2e.purchase.conftest import complete_purchase
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    METER_TEST_EVENT,
    create_benefit,
    create_customer,
    create_meter,
    create_product,
    set_product_benefits,
)

JAN_1 = datetime.fromisoformat("2024-01-01T12:00:00+00:00")
JAN_5 = datetime.fromisoformat("2024-01-05T12:00:00+00:00")
JAN_16 = datetime.fromisoformat("2024-01-16T12:00:00+00:00")
JAN_10 = datetime.fromisoformat("2024-01-10T12:00:00+00:00")
JAN_20 = datetime.fromisoformat("2024-01-20T12:00:00+00:00")
JAN_25 = datetime.fromisoformat("2024-01-25T12:00:00+00:00")
FEB_1 = datetime.fromisoformat("2024-02-01T12:00:00+00:00")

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
            Scope.meters_read,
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
        self.customer_id: str
        self.subscription_id: str
        self.catalog_migration_id: str

    async def _drain(self) -> None:
        await self.drain(ignored_actors={"email.send"})

    async def given_a_meter(self, name: str, *, external_id: str = "tokens") -> Meter:
        meter = await create_meter(
            self.save_fixture,
            organization=self.organization,
            id=uuid.uuid4(),
            name=name,
            external_id=external_id,
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        await reducer_service.sync_meter(self.session, meter)
        return meter

    async def given_a_monthly_plan(
        self,
        name: str,
        *,
        meter: Meter,
        base: int,
        credits: int,
        metered: bool = True,
    ) -> Product:
        product = await create_product(
            self.save_fixture,
            organization=self.organization,
            name=name,
            external_id="max",
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(base, "usd"), (meter, Decimal(1), None, "usd")]
            if metered
            else [(base, "usd")],
            is_tax_applicable=False,
        )
        benefit = await create_benefit(
            self.save_fixture,
            organization=self.organization,
            type=BenefitType.meter_credit,
            external_id="max_credits",
            properties={"meter_id": str(meter.id), "units": credits, "rollover": False},
            description=f"{credits} credits",
        )
        await set_product_benefits(
            self.save_fixture, product=product, benefits=[benefit]
        )
        return product

    async def given_a_new_catalog_version(self, *archived: Meter | Product) -> None:
        for row in archived:
            row.is_current = False
            await self.save_fixture(row)
            if isinstance(row, Product):
                for benefit in row.benefits:
                    benefit.is_current = False
                    await self.save_fixture(benefit)
        await self.save_fixture(
            Catalog(organization=self.organization, status=CatalogStatus.live)
        )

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

    async def given_a_customer_without_subscription(self) -> None:
        customer = await create_customer(
            self.save_fixture, organization=self.organization
        )
        self.customer_id = str(customer.id)

    async def when_a_pack_is_credited(
        self, units: int, *, meter: Meter, at: datetime
    ) -> None:
        with time_machine.travel(at, tick=False):
            response = await self.client.post(
                "/v1/customer-meters/credits",
                json={
                    "customer_id": self.customer_id,
                    "meter_id": str(meter.id),
                    "units": units,
                    "rollover": True,
                },
                headers={VERSION_HEADER: str(V2027_01)},
            )
            assert response.status_code == 201, response.text
            await self._drain()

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

    async def when_late_usage_arrives(
        self, value: int, *, happened_at: datetime, arrived_at: datetime
    ) -> None:
        with time_machine.travel(arrived_at, tick=False):
            response = await self.client.post(
                "/v1/events/ingest",
                json={
                    "events": [
                        {
                            "name": METER_TEST_EVENT,
                            "customer_id": self.customer_id,
                            "organization_id": str(self.organization.id),
                            "timestamp": happened_at.isoformat(),
                            "metadata": {"tokens": value},
                        }
                    ]
                },
            )
            assert response.status_code == 200, response.text
            await self._drain()

    async def when_the_meter_resets(self, meter: Meter, *, at: datetime) -> None:
        with time_machine.travel(at, tick=False):
            customer = await self.session.get(Customer, uuid.UUID(self.customer_id))
            assert customer is not None
            await subscription_service.reset_customer_meter(
                self.session, self.organization, customer, meter, reset_at=at
            )
            await self._drain()

    async def when_the_catalog_migration_runs(
        self, *, at: datetime, refresh_balances: bool = True
    ) -> None:
        with time_machine.travel(at, tick=False):
            migration = await catalog_migration_service.start(
                self.session, self.organization
            )
            self.catalog_migration_id = str(migration.id)
            await self.drain(
                ignored_actors={"email.send"}
                if refresh_balances
                else {"email.send", "customer_meter.update_customer"}
            )

    async def then_the_customers_left_to_migrate(self) -> int:
        return await CustomerMeterRepository.from_session(
            self.session
        ).count_retired_meter_customers(self.organization.id)

    async def when_the_subscription_renews(self, *, at: datetime) -> None:
        async def drain(**_kwargs: object) -> None:
            await self._drain()

        with time_machine.travel(at + timedelta(seconds=1), tick=False):
            assert await self.scheduler_sim.get_due_count() == 1
            await self.scheduler_sim.trigger_due_cycles(drain)  # type: ignore[arg-type]

    async def then_the_subscription(self) -> dict[str, Any]:
        response = await self.client.get(f"/v1/subscriptions/{self.subscription_id}")
        assert response.status_code == 200
        return response.json()

    async def then_the_balance_on(self, meter: Meter, *, at: datetime) -> Decimal:
        with time_machine.travel(at + timedelta(minutes=30), tick=False):
            customer = await self.session.get(Customer, uuid.UUID(self.customer_id))
            assert customer is not None
            rollover, non_rollover = await customer_meter_service.get_unused_units(
                self.session, customer, meter
            )
            return Decimal(rollover + non_rollover)

    async def then_the_moved_credits(
        self,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """The reset that moved credits off a meter, and the credits it moved."""
        events = (
            await self.session.scalars(
                select(Event).where(
                    Event.customer_id == uuid.UUID(self.customer_id),
                    Event.source == EventSource.system,
                    Event.name.in_(
                        [SystemEvent.meter_reset, SystemEvent.meter_credited]
                    ),
                )
            )
        ).all()
        resets = [
            event
            for event in events
            if event.name == SystemEvent.meter_reset
            and "to_meter_id" in event.user_metadata
        ]
        assert len(resets) == 1
        reset = resets[0]
        credits = [event for event in events if event.parent_id == reset.id]
        assert all(credit.root_id == reset.root_id for credit in credits)
        return reset.user_metadata, [credit.user_metadata for credit in credits]

    async def then_the_latest_renewal_usage_lines(self) -> list[tuple[str, int]]:
        response = await self.client.get("/v1/orders/", params={"limit": 20})
        assert response.status_code == 200
        renewals = [
            order
            for order in response.json()["items"]
            if order["billing_reason"] == "subscription_cycle"
        ]
        latest = max(renewals, key=lambda order: order["created_at"])
        return [
            (item["label"], item["amount"])
            for item in latest["items"]
            if "consumed units" in item["label"]
        ]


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
class TestCatalogMigration:
    # Unmetered: the live meter is only credited, so the renewal resets it before
    # the move. Otherwise usage from before the move would eat the credits.
    @pytest.mark.parametrize("metered", [True, False])
    @auth_subject_fixture
    async def test_unused_rollover_credits_move_to_the_live_meter_at_renewal(
        self, scenario: Scenario, metered: bool
    ) -> None:
        tokens_v1 = await scenario.given_a_meter("Tokens v1")
        max_v1 = await scenario.given_a_monthly_plan(
            "Max v1", meter=tokens_v1, base=10000, credits=1000, metered=metered
        )

        await scenario.when_the_customer_subscribes(max_v1, at=JAN_1)
        await scenario.when_a_pack_is_credited(500, meter=tokens_v1, at=JAN_1)
        await scenario.when_usage_is_reported(800, at=JAN_5)

        await scenario.given_a_new_catalog_version(tokens_v1, max_v1)
        tokens_v2 = await scenario.given_a_meter("Tokens v2")
        await scenario.given_a_monthly_plan(
            "Max v2", meter=tokens_v2, base=20000, credits=2000, metered=metered
        )

        await scenario.when_the_catalog_migration_runs(at=JAN_16)
        subscription = await scenario.then_the_subscription()
        assert subscription["product"]["name"] == "Max v1"
        assert subscription["pending_update"] is not None
        assert await scenario.session.scalar(
            select(SubscriptionUpdate.catalog_migration_id).where(
                SubscriptionUpdate.id == uuid.UUID(subscription["pending_update"]["id"])
            )
        ) == uuid.UUID(scenario.catalog_migration_id)

        await scenario.when_usage_is_reported(200, at=JAN_20)
        await scenario.when_the_subscription_renews(at=FEB_1)

        subscription = await scenario.then_the_subscription()
        assert subscription["product"]["name"] == "Max v2"
        # 1,000 + 500 credited, 1,000 used: the pack's 500 are left and move to
        # v2, next to the 2,000 Max v2 grants.
        assert await scenario.then_the_balance_on(tokens_v1, at=FEB_1) == 0
        assert await scenario.then_the_balance_on(tokens_v2, at=FEB_1) == 2500
        if metered:
            assert await scenario.then_the_latest_renewal_usage_lines() == [
                (
                    "Tokens v1 — (1,000 consumed units - 1,500 credited units) × $0.01",
                    0,
                )
            ]
        # The move is auditable: which meter, why, and what moved it.
        reset, credits = await scenario.then_the_moved_credits()
        assert reset == {
            "meter_id": str(tokens_v1.id),
            "to_meter_id": str(tokens_v2.id),
        }
        assert credits == [
            {
                "meter_id": str(tokens_v2.id),
                "units": 500,
                "rollover": True,
                "reason": "meter_version_change",
                "from_meter_id": str(tokens_v1.id),
                "subscription_id": scenario.subscription_id,
            }
        ]

    @auth_subject_fixture
    async def test_credits_of_a_customer_without_subscription_move_right_away(
        self, scenario: Scenario
    ) -> None:
        tokens_v1 = await scenario.given_a_meter("Tokens v1")
        await scenario.given_a_customer_without_subscription()
        await scenario.when_a_pack_is_credited(500, meter=tokens_v1, at=JAN_1)
        await scenario.when_usage_is_reported(200, at=JAN_5)

        await scenario.given_a_new_catalog_version(tokens_v1)
        tokens_v2 = await scenario.given_a_meter("Tokens v2")

        await scenario.when_the_catalog_migration_runs(at=JAN_16)

        assert await scenario.then_the_balance_on(tokens_v1, at=JAN_16) == 0
        assert await scenario.then_the_balance_on(tokens_v2, at=JAN_16) == 300
        reset, credits = await scenario.then_the_moved_credits()
        assert reset == {
            "meter_id": str(tokens_v1.id),
            "to_meter_id": str(tokens_v2.id),
        }
        assert credits == [
            {
                "meter_id": str(tokens_v2.id),
                "units": 300,
                "rollover": True,
                "reason": "meter_version_change",
                "from_meter_id": str(tokens_v1.id),
                "catalog_migration_id": scenario.catalog_migration_id,
            }
        ]

    @auth_subject_fixture
    async def test_credits_of_a_customer_with_subscription_move_at_renewal(
        self, scenario: Scenario
    ) -> None:
        tokens = await scenario.given_a_meter("Tokens")
        images_v1 = await scenario.given_a_meter("Images v1", external_id="images")
        max_v1 = await scenario.given_a_monthly_plan(
            "Max v1", meter=tokens, base=10000, credits=1000, metered=False
        )

        await scenario.when_the_customer_subscribes(max_v1, at=JAN_1)
        await scenario.when_a_pack_is_credited(500, meter=images_v1, at=JAN_1)

        await scenario.given_a_new_catalog_version(images_v1, max_v1)
        images_v2 = await scenario.given_a_meter("Images v2", external_id="images")
        await scenario.given_a_monthly_plan(
            "Max v2", meter=tokens, base=20000, credits=2000, metered=False
        )

        await scenario.when_the_catalog_migration_runs(at=JAN_16)
        assert await scenario.then_the_balance_on(images_v1, at=JAN_16) == 500
        assert await scenario.then_the_balance_on(images_v2, at=JAN_16) == 0

        await scenario.when_the_subscription_renews(at=FEB_1)

        subscription = await scenario.then_the_subscription()
        assert subscription["product"]["name"] == "Max v2"
        assert await scenario.then_the_balance_on(images_v1, at=FEB_1) == 0
        assert await scenario.then_the_balance_on(images_v2, at=FEB_1) == 500
        reset, credits = await scenario.then_the_moved_credits()
        assert reset == {
            "meter_id": str(images_v1.id),
            "to_meter_id": str(images_v2.id),
        }
        assert credits == [
            {
                "meter_id": str(images_v2.id),
                "units": 500,
                "rollover": True,
                "reason": "meter_version_change",
                "from_meter_id": str(images_v1.id),
                "subscription_id": scenario.subscription_id,
            }
        ]

    @auth_subject_fixture
    async def test_credits_of_a_customer_whose_plan_did_not_change_move_right_away(
        self, scenario: Scenario
    ) -> None:
        tokens = await scenario.given_a_meter("Tokens")
        images_v1 = await scenario.given_a_meter("Images v1", external_id="images")
        max_v1 = await scenario.given_a_monthly_plan(
            "Max", meter=tokens, base=10000, credits=1000, metered=False
        )

        await scenario.when_the_customer_subscribes(max_v1, at=JAN_1)
        await scenario.when_a_pack_is_credited(500, meter=images_v1, at=JAN_1)

        await scenario.given_a_new_catalog_version(images_v1)
        images_v2 = await scenario.given_a_meter("Images v2", external_id="images")

        await scenario.when_the_catalog_migration_runs(at=JAN_16)

        assert await scenario.then_the_balance_on(images_v1, at=JAN_16) == 0
        assert await scenario.then_the_balance_on(images_v2, at=JAN_16) == 500
        reset, credits = await scenario.then_the_moved_credits()
        assert reset == {
            "meter_id": str(images_v1.id),
            "to_meter_id": str(images_v2.id),
        }
        assert credits == [
            {
                "meter_id": str(images_v2.id),
                "units": 500,
                "rollover": True,
                "reason": "meter_version_change",
                "from_meter_id": str(images_v1.id),
                "catalog_migration_id": scenario.catalog_migration_id,
            }
        ]

    @auth_subject_fixture
    async def test_usage_arriving_after_a_reset_counts_before_it(
        self, scenario: Scenario
    ) -> None:
        tokens_v1 = await scenario.given_a_meter("Tokens v1")
        await scenario.given_a_customer_without_subscription()
        await scenario.when_a_pack_is_credited(1300, meter=tokens_v1, at=JAN_1)
        await scenario.when_usage_is_reported(300, at=JAN_5)
        await scenario.when_the_meter_resets(tokens_v1, at=JAN_16)
        await scenario.when_late_usage_arrives(
            1400, happened_at=JAN_10, arrived_at=JAN_20
        )
        assert await scenario.then_the_balance_on(tokens_v1, at=JAN_20) == 1000

        await scenario.given_a_new_catalog_version(tokens_v1)
        tokens_v2 = await scenario.given_a_meter("Tokens v2")
        assert await scenario.then_the_customers_left_to_migrate() == 1

        await scenario.when_the_catalog_migration_runs(at=JAN_25)

        assert await scenario.then_the_balance_on(tokens_v1, at=JAN_25) == 0
        assert await scenario.then_the_balance_on(tokens_v2, at=JAN_25) == 1000
        assert await scenario.then_the_customers_left_to_migrate() == 0

    @auth_subject_fixture
    async def test_moved_customer_is_not_left_to_migrate_before_balances_refresh(
        self, scenario: Scenario
    ) -> None:
        tokens_v1 = await scenario.given_a_meter("Tokens v1")
        await scenario.given_a_customer_without_subscription()
        await scenario.when_a_pack_is_credited(500, meter=tokens_v1, at=JAN_1)
        await scenario.when_usage_is_reported(200, at=JAN_5)

        await scenario.given_a_new_catalog_version(tokens_v1)
        await scenario.given_a_meter("Tokens v2")
        assert await scenario.then_the_customers_left_to_migrate() == 1

        await scenario.when_the_catalog_migration_runs(
            at=JAN_16, refresh_balances=False
        )

        assert await scenario.then_the_customers_left_to_migrate() == 0
