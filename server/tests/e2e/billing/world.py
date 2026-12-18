"""A small billing world for E2E billing tests.

Drives the real API, task drain and scheduler through time, and exposes the
orders and billing entries so tests can check money invariants on them.
"""

import json
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import stripe as stripe_lib
import time_machine
from httpx2 import AsyncClient
from sqlalchemy import select

from polar.enums import SubscriptionRecurringInterval
from polar.kit.db.postgres import AsyncSession
from polar.meter.aggregation import AggregationFunction, PropertyAggregation
from polar.meter.filter import Filter, FilterClause, FilterConjunction, FilterOperator
from polar.models import Discount, Meter, Organization, Product, Subscription
from polar.models.benefit import BenefitType
from polar.models.discount import DiscountDuration, DiscountType
from polar.redis import Redis
from polar.reducer.service import reducer as reducer_service
from tests.e2e.infra import DrainFn, SchedulerSimulator, StripeSimulator
from tests.e2e.infra.stripe_simulator import simulate_webhook
from tests.e2e.infra.task_drain import QUEUE_NAMES
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    METER_TEST_EVENT,
    create_benefit,
    create_discount,
    create_meter,
    create_product,
    set_product_benefits,
)

BILLING_ADDRESS = {
    "country": "US",
    "city": "San Francisco",
    "postal_code": "94105",
    "line1": "123 Market St",
    "state": "CA",
}

Json = dict[str, Any]

# Debounced actors run seconds after they're enqueued in production. The task
# drain skips delayed messages, so the world releases these ones explicitly.
DEBOUNCED_ACTORS = frozenset(
    {"subscription.update_meters", "customer_meter.update_customer"}
)


class World:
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
        self.redis = redis
        self.client = client
        self.session = session
        self.stripe_sim = stripe_sim
        self.drain = drain
        self.scheduler_sim = scheduler_sim
        self.organization = organization
        self.save_fixture = save_fixture
        self.meter: Meter | None = None
        self.paid_order_ids: set[str] = set()
        self.currency = "usd"

    async def settle(self) -> None:
        await self.drain(ignored_actors={"email.send"})
        for _ in range(5):
            if not await self._release_debounced():
                break
            await self.drain(ignored_actors={"email.send"})

    async def _release_debounced(self) -> int:
        released = 0
        for queue_name in QUEUE_NAMES:
            delayed_key = f"dramatiq:{queue_name}.DQ"
            delayed_msgs_key = f"{delayed_key}.msgs"
            for raw_id in await self.redis.lrange(delayed_key, 0, -1):
                message_id = raw_id.decode() if isinstance(raw_id, bytes) else raw_id
                encoded = await self.redis.hget(delayed_msgs_key, message_id)
                if encoded is None:
                    continue
                if json.loads(encoded)["actor_name"] not in DEBOUNCED_ACTORS:
                    continue
                await self.redis.lrem(delayed_key, 1, message_id)
                await self.redis.hdel(delayed_msgs_key, message_id)
                await self.redis.hset(
                    f"dramatiq:{queue_name}.msgs", message_id, encoded
                )
                await self.redis.rpush(f"dramatiq:{queue_name}", message_id)
                released += 1
        return released

    # Catalog

    async def with_sum_meter(self) -> Meter:
        self.organization.feature_settings = {
            **self.organization.feature_settings,
            "reducer_billing_enabled": True,
        }
        await self.save_fixture(self.organization)
        meter = await create_meter(
            self.save_fixture,
            organization=self.organization,
            id=uuid.uuid4(),
            name=f"Meter {METER_TEST_EVENT}",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="name",
                        operator=FilterOperator.eq,
                        value=METER_TEST_EVENT,
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        await reducer_service.sync_meter(self.session, meter)
        self.meter = meter
        return meter

    async def plan(
        self,
        name: str,
        *,
        base: int,
        interval: SubscriptionRecurringInterval = SubscriptionRecurringInterval.month,
        meter_interval: SubscriptionRecurringInterval | None = None,
        unit_cents: Decimal | None = None,
        credits: int | None = None,
        rollover: bool = False,
    ) -> Product:
        meter = self.meter
        prices: list[Any] = [(base, self.currency)]
        if unit_cents is not None:
            assert meter is not None
            prices.append((meter, unit_cents, None, self.currency))
        product = await create_product(
            self.save_fixture,
            organization=self.organization,
            name=name,
            recurring_interval=interval,
            meter_interval=meter_interval,
            prices=prices,
            is_tax_applicable=False,
        )
        if credits is not None:
            assert meter is not None
            benefit = await create_benefit(
                self.save_fixture,
                organization=self.organization,
                type=BenefitType.meter_credit,
                properties={
                    "meter_id": str(meter.id),
                    "units": credits,
                    "rollover": rollover,
                },
                description=f"{credits} credits",
            )
            product = await set_product_benefits(
                self.save_fixture, product=product, benefits=[benefit]
            )
        return product

    async def percentage_discount(
        self,
        basis_points: int,
        duration: DiscountDuration,
        *,
        months: int | None = None,
    ) -> Discount:
        return await create_discount(
            self.save_fixture,
            type=DiscountType.percentage,
            basis_points=basis_points,
            duration=duration,
            duration_in_months=months,
            organization=self.organization,
        )

    async def fixed_discount(
        self,
        amount: int,
        duration: DiscountDuration,
        *,
        months: int | None = None,
    ) -> Discount:
        return await create_discount(
            self.save_fixture,
            type=DiscountType.fixed,
            amounts={self.currency: amount},
            duration=duration,
            duration_in_months=months,
            organization=self.organization,
        )

    # Customer actions

    async def subscribe(
        self,
        plan: Product,
        *,
        at: datetime,
        discount: Discount | None = None,
    ) -> Json:
        email = f"buyer-{uuid.uuid4().hex[:8]}@example.com"
        self.stripe_sim.customer_id = f"cus_e2e_{uuid.uuid4().hex[:8]}"
        self.stripe_sim.payment_intent_id = f"pi_e2e_{uuid.uuid4().hex[:8]}"
        body: Json = {"products": [str(plan.id)], "currency": self.currency}
        if discount is not None:
            body["discount_id"] = str(discount.id)
        with time_machine.travel(at, tick=False):
            response = await self.client.post("/v1/checkouts/", json=body)
            assert response.status_code == 201, response.text
            checkout = response.json()
            await self.settle()

            free = checkout["total_amount"] == 0
            if free:
                self.stripe_sim.expect_setup(
                    customer_email=email, billing_address=BILLING_ADDRESS
                )
            else:
                self.stripe_sim.expect_payment(
                    amount=checkout["total_amount"],
                    currency=checkout["currency"],
                    customer_email=email,
                    billing_address=BILLING_ADDRESS,
                )
            response = await self.client.post(
                f"/v1/checkouts/client/{checkout['client_secret']}/confirm",
                json={
                    "confirmation_token_id": "tok_test_confirm",
                    "customer_email": email,
                    "customer_billing_address": BILLING_ADDRESS,
                },
            )
            assert response.status_code == 200, response.text
            await self.settle()

            if free:
                await self._send_setup_intent_succeeded(checkout["id"])
            else:
                await self.stripe_sim.send_charge_webhook(
                    self.session,
                    organization_id=self.organization.id,
                    checkout_id=checkout["id"],
                )
            await self.settle()

        subscription = await self._subscription_for_checkout(checkout["id"])
        for order in await self.orders():
            if order["status"] == "paid":
                self.paid_order_ids.add(order["id"])
        return {
            "checkout": checkout,
            "subscription_id": str(subscription.id),
            "customer_id": str(subscription.customer_id),
        }

    async def _send_setup_intent_succeeded(self, checkout_id: str) -> None:
        setup_intent_mock = self.stripe_sim.mock.create_setup_intent.return_value
        setup_intent = stripe_lib.SetupIntent.construct_from(
            {
                "id": setup_intent_mock.id,
                "object": "setup_intent",
                "client_secret": setup_intent_mock.client_secret,
                "status": "succeeded",
                "customer": self.stripe_sim.customer_id,
                "payment_method": "pm_e2e_setup",
                "metadata": {
                    "organization_id": str(self.organization.id),
                    "checkout_id": checkout_id,
                    "type": "product",
                },
            },
            None,
        )
        await simulate_webhook(self.session, "setup_intent.succeeded", setup_intent)

    async def _subscription_for_checkout(self, checkout_id: str) -> Subscription:
        result = await self.session.execute(
            select(Subscription).where(
                Subscription.checkout_id == uuid.UUID(checkout_id)
            )
        )
        subscription = result.scalar_one()
        return subscription

    async def report_usage(
        self,
        customer_id: str,
        value: int | float,
        *,
        at: datetime,
    ) -> None:
        with time_machine.travel(at + timedelta(minutes=10), tick=False):
            response = await self.client.post(
                "/v1/events/ingest",
                json={
                    "events": [
                        {
                            "name": METER_TEST_EVENT,
                            "customer_id": customer_id,
                            "organization_id": str(self.organization.id),
                            "timestamp": at.isoformat(),
                            "metadata": {"tokens": value},
                        }
                    ]
                },
            )
            assert response.status_code == 200, response.text
            await self.settle()

    async def update(
        self, subscription_id: str, body: Json, *, at: datetime
    ) -> tuple[int, Json]:
        with time_machine.travel(at, tick=False):
            response = await self.client.patch(
                f"/v1/subscriptions/{subscription_id}", json=body
            )
            if response.status_code == 200:
                await self.settle()
                await self.pay_pending_orders()
            return response.status_code, response.json()

    async def change_plan(
        self,
        subscription_id: str,
        plan: Product,
        *,
        at: datetime,
        behavior: str = "prorate",
    ) -> tuple[int, Json]:
        return await self.update(
            subscription_id,
            {"product_id": str(plan.id), "proration_behavior": behavior},
            at=at,
        )

    async def run_scheduler(
        self,
        *,
        at: datetime,
        expected: int | None = None,
        decline: bool = False,
    ) -> int:
        async def drain(**_kwargs: object) -> object:
            result = await self.drain(
                ignored_actors={"email.send"}, raise_on_failure=not decline
            )
            for _ in range(5):
                if not await self._release_debounced():
                    break
                await self.drain(
                    ignored_actors={"email.send"}, raise_on_failure=not decline
                )
            return result

        with time_machine.travel(at, tick=False):
            due = await self.scheduler_sim.get_due_count()
            if expected is not None:
                assert due == expected, f"expected {expected} due cycles, got {due}"
            if due:
                if decline:
                    self.stripe_sim.expect_off_session_payment(amount=0, declined=True)
                await self.scheduler_sim.trigger_due_cycles(drain)  # type: ignore[arg-type]
                if decline:
                    self.stripe_sim.mock.create_payment_intent.side_effect = None
                    for order in await self.orders():
                        if order["status"] == "pending":
                            self.paid_order_ids.add(order["id"])
                else:
                    await self.pay_pending_orders()
        return due

    async def fail_order_payment(self, order_id: str, *, at: datetime) -> None:
        with time_machine.travel(at, tick=False):
            order = next(o for o in await self.orders() if o["id"] == order_id)
            charge = self.stripe_sim._build_order_charge(
                amount=order["due_amount"],
                currency=order["currency"],
                metadata={
                    "organization_id": str(self.organization.id),
                    "order_id": order_id,
                },
            )
            charge["status"] = "failed"
            charge["paid"] = False
            charge["failure_code"] = "card_declined"
            charge["failure_message"] = "Your card was declined."
            charge["outcome"] = stripe_lib.StripeObject.construct_from(
                {
                    "network_status": "declined_by_network",
                    "reason": "generic_decline",
                    "risk_level": "normal",
                    "seller_message": "The bank did not return any further details.",
                    "type": "issuer_declined",
                },
                None,
            )
            await simulate_webhook(self.session, "charge.failed", charge)
            await self.settle()

    async def pay_order(self, order_id: str, *, at: datetime) -> None:
        with time_machine.travel(at, tick=False):
            order = next(o for o in await self.orders() if o["id"] == order_id)
            await self.stripe_sim.send_order_charge_webhook(
                self.session,
                organization_id=self.organization.id,
                order_id=order_id,
                amount=order["due_amount"],
            )
            await self.settle()

    async def pay_pending_orders(self) -> None:
        for order in await self.orders():
            if order["id"] in self.paid_order_ids:
                continue
            if order["status"] == "pending" and order["total_amount"] > 0:
                await self.stripe_sim.send_order_charge_webhook(
                    self.session,
                    organization_id=self.organization.id,
                    order_id=order["id"],
                    amount=order["total_amount"],
                )
                await self.settle()
            self.paid_order_ids.add(order["id"])

    # Observations

    async def orders(self) -> list[Json]:
        response = await self.client.get(
            "/v1/orders/", params={"limit": 100, "sorting": "created_at"}
        )
        assert response.status_code == 200, response.text
        return response.json()["items"]

    async def subscription(self, subscription_id: str) -> Json:
        response = await self.client.get(f"/v1/subscriptions/{subscription_id}")
        assert response.status_code == 200, response.text
        return response.json()

    async def balance(self, customer_id: str, *, at: datetime) -> Json:
        meter = self.meter
        assert meter is not None
        with time_machine.travel(at, tick=False):
            response = await self.client.get(
                "/v1/customer-meters/",
                params={"customer_id": customer_id, "meter_id": str(meter.id)},
            )
        assert response.status_code == 200, response.text
        items = response.json()["items"]
        assert len(items) <= 1
        return items[0] if items else {}
