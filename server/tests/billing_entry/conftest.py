from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from polar.billing_interval.service import billing_interval as billing_interval_service
from polar.meter.aggregation import UniqueAggregation
from polar.models import Customer, Meter, Organization, Product, Subscription
from polar.order.service import order as order_service
from polar.postgres import AsyncSession
from polar.redis import Redis
from polar.reducer.service import reducer as reducer_service
from tests.fixtures.database import SaveFixture
from tests.fixtures.events import stage_event
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_meter_cycle_product,
)

START = datetime(2026, 6, 1, tzinfo=UTC)
DAY = timedelta(days=1)
END = START + 30 * DAY


@dataclass
class MeteredCycle:
    session: AsyncSession
    redis: Redis
    save: SaveFixture
    sub: Subscription
    meter: Meter

    async def record(
        self, at: datetime = START, *, external: bool = False, **metadata: object
    ) -> None:
        event = await stage_event(
            self.session,
            self.sub.organization_id,
            at,
            metadata,
            customer_id=None if external else self.sub.customer_id,
            external_customer_id=self.sub.customer.external_id if external else None,
        )
        await reducer_service.rollup(
            self.session, self.redis, self.sub.organization_id, [event]
        )

    async def settle(
        self,
        start: datetime = START,
        end: datetime = END,
        product: Product | None = None,
    ) -> int | None:
        order = await order_service.settle_meter_cycle_order(
            self.session,
            self.sub,
            period_start=start,
            cutoff=end,
            product=product,
            price_ids=[product.prices[0].id] if product else None,
        )
        return order.subtotal_amount if order else None


@pytest.fixture
async def cycle(
    session: AsyncSession,
    redis: Redis,
    save_fixture: SaveFixture,
    customer: Customer,
    meter: Meter,
    organization: Organization,
    request: pytest.FixtureRequest,
) -> MeteredCycle:
    organization.feature_settings = {
        "reducer_billing_enabled": True,
        "reducer_unique_meters_enabled": True,
    }
    await save_fixture(organization)
    customer.external_id = "external"
    await save_fixture(customer)
    meter.aggregation = getattr(request, "param", UniqueAggregation(property="seat"))
    await save_fixture(meter)
    await reducer_service.sync_meter(session, meter)
    product = await create_meter_cycle_product(save_fixture, meter, Decimal(200))
    sub = await create_active_subscription(
        save_fixture,
        product=product,
        customer=customer,
        started_at=START,
        current_period_start=START,
    )
    sub.meter_interval = product.meter_interval
    sub.meter_interval_count = 1
    sub.initialize_meter_period(START)
    await billing_interval_service.record_subscription(session, sub, effective_at=START)
    return MeteredCycle(session, redis, save_fixture, sub, meter)
