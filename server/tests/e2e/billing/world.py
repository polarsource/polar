"""Drives the real API, task drain and scheduler through time for billing tests."""

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import time_machine
from httpx2 import AsyncClient

from polar.kit.db.postgres import AsyncSession
from polar.meter.aggregation import AggregationFunction, PropertyAggregation
from polar.models import Meter, Organization, Product
from polar.redis import Redis
from polar.reducer.service import reducer as reducer_service
from polar.subscription.repository import SubscriptionRepository
from tests.e2e.infra import DrainFn, SchedulerSimulator, StripeSimulator
from tests.e2e.infra.task_drain import QUEUE_NAMES, DrainResult
from tests.e2e.purchase.conftest import BILLING_ADDRESS
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import METER_TEST_EVENT, create_meter

Json = dict[str, Any]

# Debounced actors run seconds after they're enqueued in production. The task
# drain skips delayed messages, so the world releases these ones explicitly.
DEBOUNCED_ACTORS = frozenset(
    {"subscription.update_meters", "customer_meter.update_customer"}
)


def at(value: str) -> datetime:
    return datetime.fromisoformat(f"{value}+00:00")


@dataclass
class World:
    client: AsyncClient
    session: AsyncSession
    stripe_sim: StripeSimulator
    drain: DrainFn
    scheduler_sim: SchedulerSimulator
    organization: Organization
    save_fixture: SaveFixture
    redis: Redis
    meter: Meter | None = None
    paid_order_ids: set[str] = field(default_factory=set)

    async def settle(self, **_: object) -> DrainResult:
        result = await self.drain(ignored_actors={"email.send"})
        for _attempt in range(5):
            if not await self._release_debounced():
                break
            await self.drain(ignored_actors={"email.send"})
        return result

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

    async def with_sum_meter(self) -> Meter:
        self.organization.feature_settings = {
            **self.organization.feature_settings,
            "reducer_billing_enabled": True,
        }
        await self.save_fixture(self.organization)
        self.meter = await create_meter(
            self.save_fixture,
            organization=self.organization,
            name=f"Meter {METER_TEST_EVENT}",
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        await reducer_service.sync_meter(self.session, self.meter)
        return self.meter

    async def subscribe(self, plan: Product, *, at: datetime) -> Json:
        email = f"buyer-{uuid.uuid4().hex[:8]}@example.com"
        self.stripe_sim.customer_id = f"cus_e2e_{uuid.uuid4().hex[:8]}"
        self.stripe_sim.payment_intent_id = f"pi_e2e_{uuid.uuid4().hex[:8]}"
        with time_machine.travel(at, tick=False):
            response = await self.client.post(
                "/v1/checkouts/", json={"products": [str(plan.id)]}
            )
            assert response.status_code == 201, response.text
            checkout = response.json()
            self.stripe_sim.expect_payment(
                amount=checkout["total_amount"],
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
            await self.stripe_sim.send_charge_webhook(
                self.session,
                organization_id=self.organization.id,
                checkout_id=checkout["id"],
            )
            await self.settle()

        subscription = await SubscriptionRepository.from_session(
            self.session
        ).get_by_checkout_id(uuid.UUID(checkout["id"]))
        assert subscription is not None
        self.paid_order_ids.update(order["id"] for order in await self.orders())
        return {
            "subscription_id": str(subscription.id),
            "customer_id": str(subscription.customer_id),
        }

    async def report_usage(self, customer_id: str, value: int, *, at: datetime) -> None:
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

    async def change_plan(
        self, subscription_id: str, plan: Product, *, at: datetime
    ) -> None:
        with time_machine.travel(at, tick=False):
            response = await self.client.patch(
                f"/v1/subscriptions/{subscription_id}",
                json={"product_id": str(plan.id), "proration_behavior": "prorate"},
            )
            assert response.status_code == 200, response.text
            await self.settle()
            await self.pay_pending_orders()

    async def revoke(self, subscription_id: str, *, at: datetime) -> None:
        with time_machine.travel(at, tick=False):
            response = await self.client.delete(f"/v1/subscriptions/{subscription_id}")
            assert response.status_code == 200, response.text
            await self.settle()
            await self.pay_pending_orders()

    async def run_scheduler(self, *, at: datetime) -> None:
        with time_machine.travel(at, tick=False):
            if await self.scheduler_sim.get_due_count():
                await self.scheduler_sim.trigger_due_cycles(self.settle)
                await self.pay_pending_orders()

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

    async def balance(self, customer_id: str, *, at: datetime) -> int | None:
        assert self.meter is not None
        with time_machine.travel(at, tick=False):
            response = await self.client.get(
                "/v1/customer-meters/",
                params={"customer_id": customer_id, "meter_id": str(self.meter.id)},
            )
        assert response.status_code == 200, response.text
        items = response.json()["items"]
        return items[0]["balance"] if items else None
