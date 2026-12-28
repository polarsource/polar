import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from decimal import Decimal

import httpx2
import pytest
from pytest_mock import MockerFixture

from polar.backoffice.app import app as backoffice_app
from polar.backoffice.dependencies import get_admin
from polar.enums import SubscriptionRecurringInterval
from polar.kit.utils import utc_now
from polar.meter.aggregation import UniqueAggregation, hash_unique_value
from polar.models import (
    BillingInterval,
    Customer,
    Meter,
    Organization,
    Product,
    ReducerBucket,
    Subscription,
)
from polar.models.backoffice_user_session import BackofficeUserSession
from polar.models.billing_interval import UsagePolicy
from polar.models.order import OrderStatus
from polar.models.subscription import SubscriptionStatus
from polar.postgres import AsyncSession, get_db_read_session, get_db_session
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_meter,
    create_order,
    create_product,
    create_reducer,
    create_subscription,
)


@pytest.fixture
async def backoffice_client(
    session: AsyncSession, backoffice_user_session: BackofficeUserSession
) -> AsyncGenerator[httpx2.AsyncClient]:
    backoffice_app.dependency_overrides[get_db_session] = lambda: session
    backoffice_app.dependency_overrides[get_db_read_session] = lambda: session
    backoffice_app.dependency_overrides[get_admin] = lambda: backoffice_user_session
    try:
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=backoffice_app),
            base_url="http://test",
        ) as client:
            yield client
    finally:
        backoffice_app.dependency_overrides.pop(get_db_session, None)
        backoffice_app.dependency_overrides.pop(get_db_read_session, None)
        backoffice_app.dependency_overrides.pop(get_admin, None)


@pytest.mark.anyio
class TestList:
    async def test_query_by_organization_id(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        subscription: Subscription,
        product_organization_second: Product,
        customer_organization_second: Customer,
    ) -> None:
        other_subscription = await create_active_subscription(
            save_fixture,
            product=product_organization_second,
            customer=customer_organization_second,
        )

        response = await backoffice_client.get(
            "/subscriptions/", params={"query": str(organization.id)}
        )

        assert response.status_code == 200
        assert str(subscription.id) in response.text
        assert str(other_subscription.id) not in response.text


@pytest.mark.anyio
class TestGet:
    async def test_renders_billing_intervals(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        product_recurring_metered: Product,
        meter: Meter,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product_recurring_metered, customer=customer
        )
        await save_fixture(
            BillingInterval(
                organization_id=subscription.organization_id,
                subscription=subscription,
                customer_id=subscription.customer_id,
                meter_id=meter.id,
                product_price_id=product_recurring_metered.prices[0].id,
                period_start=datetime(2026, 1, 1, tzinfo=UTC),
                period_end=None,
                usage_policy=UsagePolicy.trial,
            )
        )

        response = await backoffice_client.get(f"/subscriptions/{subscription.id}")

        assert response.status_code == 200
        assert "Billing Intervals" in response.text
        assert meter.name in response.text
        assert "2026-01-01 00:00:00 → ongoing" in response.text
        assert "No usage" in response.text
        assert "Consumed Units" not in response.text

    async def test_renders_generations(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        product_recurring_metered: Product,
        meter: Meter,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product_recurring_metered, customer=customer
        )
        await save_fixture(
            BillingInterval(
                organization_id=subscription.organization_id,
                subscription=subscription,
                customer_id=subscription.customer_id,
                meter_id=meter.id,
                product_price_id=product_recurring_metered.prices[0].id,
                period_start=datetime(2026, 1, 1, tzinfo=UTC),
                period_end=None,
                usage_policy=UsagePolicy.charge,
            )
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        for generation, count, sealed_at in (
            (1, 3, datetime(2026, 1, 2, tzinfo=UTC)),
            (2, 2, None),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    customer_id=customer.id,
                    external_customer_id=None,
                    bucket_start=datetime(2026, 1, 1, tzinfo=UTC),
                    bucket_end=datetime(2026, 1, 1, 1, tzinfo=UTC),
                    generation=generation,
                    count=count,
                    sum=Decimal(count),
                    min=Decimal(1),
                    max=Decimal(1),
                    sealed_at=sealed_at,
                )
            )

        response = await backoffice_client.get(f"/subscriptions/{subscription.id}")

        assert response.status_code == 200
        assert "$3.00" in response.text
        assert "Unbilled" in response.text
        assert "$2.00" in response.text
        assert "Open" in response.text

    async def test_renders_unique_meter_usage(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        unique_meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        unique_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(unique_meter, Decimal(100), None, "usd")],
        )
        subscription = await create_active_subscription(
            save_fixture, product=unique_product, customer=customer
        )
        await save_fixture(
            BillingInterval(
                organization_id=subscription.organization_id,
                subscription=subscription,
                customer_id=subscription.customer_id,
                meter_id=unique_meter.id,
                product_price_id=unique_product.prices[0].id,
                period_start=datetime(2026, 1, 1, tzinfo=UTC),
                period_end=None,
                usage_policy=UsagePolicy.charge,
            )
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[unique_meter]
        )
        h_alice = hash_unique_value("alice")
        h_bob = hash_unique_value("bob")
        h_carol = hash_unique_value("carol")
        assert h_alice is not None
        assert h_bob is not None
        assert h_carol is not None
        for bucket_start, bucket_end, hashes in (
            (
                datetime(2026, 1, 1, 0, 0, tzinfo=UTC),
                datetime(2026, 1, 1, 0, 5, tzinfo=UTC),
                sorted([h_alice, h_bob]),
            ),
            (
                datetime(2026, 1, 1, 0, 5, tzinfo=UTC),
                datetime(2026, 1, 1, 0, 10, tzinfo=UTC),
                sorted([h_bob, h_carol]),
            ),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    customer_id=customer.id,
                    external_customer_id=None,
                    bucket_start=bucket_start,
                    bucket_end=bucket_end,
                    generation=1,
                    count=len(hashes),
                    sum=Decimal(0),
                    hashes=hashes,
                    sealed_at=datetime(2026, 1, 2, tzinfo=UTC),
                )
            )

        response = await backoffice_client.get(f"/subscriptions/{subscription.id}")

        assert response.status_code == 200
        assert unique_meter.name in response.text
        assert "$3.00" in response.text
        assert "Unbilled" in response.text


@pytest.mark.anyio
class TestUpdateStatus:
    async def test_returns_404_for_unknown_subscription(
        self, backoffice_client: httpx2.AsyncClient
    ) -> None:
        response = await backoffice_client.get(
            f"/subscriptions/{uuid.uuid4()}/update_status"
        )

        assert response.status_code == 404

    async def test_get_renders_modal_for_past_due_subscription(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.past_due,
            started_at=utc_now(),
            past_due_at=utc_now(),
        )

        response = await backoffice_client.get(
            f"/subscriptions/{subscription.id}/update_status"
        )

        assert response.status_code == 200
        assert "Update subscription status" in response.text
        assert 'value="active"' in response.text
        assert "Void pending orders" in response.text

    async def test_no_valid_targets(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        response = await backoffice_client.get(
            f"/subscriptions/{subscription.id}/update_status"
        )

        assert response.status_code == 200
        assert "cannot be updated" in response.text
        assert "Update subscription status" not in response.text

    async def test_post_past_due_to_active(
        self,
        mocker: MockerFixture,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        customer: Customer,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.subscription.service.enqueue_job")
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.past_due,
            started_at=utc_now(),
            past_due_at=utc_now(),
        )

        response = await backoffice_client.post(
            f"/subscriptions/{subscription.id}/update_status",
            data={"status": "active"},
        )

        assert response.status_code == 303
        await session.refresh(subscription)
        assert subscription.status == SubscriptionStatus.active
        assert subscription.past_due_at is None
        enqueue_job_mock.assert_any_call(
            "customer.state_changed", subscription.customer_id
        )

    async def test_post_past_due_to_active_voids_pending_orders(
        self,
        mocker: MockerFixture,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        customer: Customer,
    ) -> None:
        mocker.patch("polar.subscription.service.enqueue_job")
        mocker.patch("polar.order.service.enqueue_job")
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.past_due,
            started_at=utc_now(),
            past_due_at=utc_now(),
        )
        order = await create_order(
            save_fixture,
            customer=customer,
            product=product,
            subscription=subscription,
            status=OrderStatus.pending,
            next_payment_attempt_at=utc_now(),
        )

        response = await backoffice_client.post(
            f"/subscriptions/{subscription.id}/update_status",
            data={"status": "active", "void_pending_orders": "on"},
        )

        assert response.status_code == 303
        await session.refresh(subscription)
        assert subscription.status == SubscriptionStatus.active
        await session.refresh(order)
        assert order.status == OrderStatus.void
        assert order.next_payment_attempt_at is None

    async def test_post_invalid_target(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.past_due,
            started_at=utc_now(),
            past_due_at=utc_now(),
        )

        response = await backoffice_client.post(
            f"/subscriptions/{subscription.id}/update_status",
            data={"status": "canceled"},
        )

        assert response.status_code == 200
        assert "Cannot update this subscription to canceled." in response.text
        await session.refresh(subscription)
        assert subscription.status == SubscriptionStatus.past_due
