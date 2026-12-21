from unittest.mock import MagicMock, call

import pytest
from pytest_mock import MockerFixture

from polar.models import Customer, Organization, Product, RevenueCatIntegration
from polar.models.order import OrderStatus
from polar.models.revenuecat_integration import RevenueCatIntegrationStatus
from polar.order.service import order as order_service
from polar.postgres import AsyncSession
from polar.refund.service import refund as refund_service
from polar.subscription.service import SubscriptionUpdateContext
from polar.subscription.service import subscription as subscription_service
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_order,
    create_payment,
    create_refund,
)


@pytest.mark.anyio
class TestHooks:
    async def test_subscription_cycle(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        integration: RevenueCatIntegration,
        product: Product,
        app_customer: Customer,
        enqueue_job_mock: MagicMock,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=app_customer
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.cycle(session, ctx, subscription)

        assert (
            call("revenuecat.sync_subscription", subscription.id)
            in enqueue_job_mock.call_args_list
        )

    @pytest.mark.parametrize("active", [True, False])
    async def test_order_paid(
        self,
        active: bool,
        session: AsyncSession,
        save_fixture: SaveFixture,
        integration: RevenueCatIntegration,
        product_one_time: Product,
        app_customer: Customer,
        enqueue_job_mock: MagicMock,
    ) -> None:
        if not active:
            integration.status = RevenueCatIntegrationStatus.invalid_credentials
            await save_fixture(integration)
        order = await create_order(
            save_fixture, product=product_one_time, customer=app_customer
        )

        await order_service._on_order_updated(session, order, OrderStatus.pending)

        assert enqueue_job_mock.called is active
        if active:
            assert enqueue_job_mock.call_args.args[:2] == (
                "revenuecat.sync_order",
                order.id,
            )

    async def test_refund_succeeded(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        integration: RevenueCatIntegration,
        product_one_time: Product,
        app_customer: Customer,
        enqueue_job_mock: MagicMock,
    ) -> None:
        mocker.patch("polar.refund.service.refund_transaction_service.create")
        order = await create_order(
            save_fixture, product=product_one_time, customer=app_customer
        )
        payment = await create_payment(save_fixture, organization, order=order)
        refund = await create_refund(save_fixture, order, payment)
        refund.order = order

        await refund_service._on_succeeded(session, refund)

        enqueue_job_mock.assert_called_once_with("revenuecat.sync_refund", refund.id)
