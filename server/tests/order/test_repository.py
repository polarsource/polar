from collections.abc import AsyncGenerator
from datetime import timedelta

import pytest
from pytest_mock import MockerFixture
from sqlalchemy import Select, update
from sqlalchemy.dialects import postgresql

from polar.kit.utils import utc_now
from polar.models import Customer, Order, Product
from polar.models.order import OrderBillingReasonInternal, OrderStatus
from polar.order.repository import OrderRepository
from polar.order.sorting import OrderSortProperty
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_order, create_subscription


@pytest.mark.anyio
class TestReleasePaymentLock:
    @pytest.mark.parametrize("stale", [False, True])
    async def test_releases_lock(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        stale: bool,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        assert order.payment_lock_acquired_at is None
        await session.execute(
            update(Order)
            .where(Order.id == order.id)
            .values(payment_lock_acquired_at=utc_now())
            .execution_options(synchronize_session=False if stale else "fetch")
        )
        assert (order.payment_lock_acquired_at is None) == stale

        repository = OrderRepository.from_session(session)
        await repository.release_payment_lock(order)
        assert order.payment_lock_acquired_at is None
        await session.refresh(order)

        assert order.payment_lock_acquired_at is None


@pytest.mark.anyio
class TestGetSortingClause:
    async def test_status(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
    ) -> None:
        expected_statuses = [
            OrderStatus.draft,
            OrderStatus.pending,
            OrderStatus.paid,
            OrderStatus.partially_refunded,
            OrderStatus.refunded,
            OrderStatus.void,
        ]
        for status in reversed(expected_statuses):
            await create_order(save_fixture, customer=customer, status=status)

        repository = OrderRepository.from_session(session)
        statement = repository.apply_sorting(
            repository.get_base_statement(),
            [(OrderSortProperty.status, False)],
        )
        orders = await repository.get_all(statement)

        assert [order.status for order in orders] == expected_statuses


@pytest.mark.anyio
class TestStreamStalePaymentLock:
    async def test_predicate_stays_indexable(
        self, mocker: MockerFixture, session: AsyncSession
    ) -> None:
        captured: list[Select[Order]] = []

        async def capture(
            self: OrderRepository, statement: Select[Order]
        ) -> AsyncGenerator[Order]:
            captured.append(statement)
            empty: list[Order] = []
            for order in empty:
                yield order

        mocker.patch.object(OrderRepository, "stream", capture)

        repository = OrderRepository.from_session(session)
        async for _ in repository.stream_stale_payment_lock():
            pass

        compiled = str(captured[0].compile(dialect=postgresql.dialect()))
        # Wrapping the comparison in `IS TRUE` costs us
        # ix_orders_payment_lock_acquired_at and scans every order.
        assert "IS true" not in compiled
        assert "orders.payment_lock_acquired_at <= now()" in compiled


@pytest.mark.anyio
class TestCountDunningBySubscription:
    async def test_excludes_meter_cycle_orders(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture, product=product, customer=customer
        )
        await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
            billing_reason=OrderBillingReasonInternal.subscription_meter_cycle,
            next_payment_attempt_at=utc_now() + timedelta(days=1),
        )

        repository = OrderRepository.from_session(session)
        assert await repository.count_dunning_by_subscription(subscription.id) == 0

        await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
            billing_reason=OrderBillingReasonInternal.subscription_cycle,
            next_payment_attempt_at=utc_now() + timedelta(days=2),
        )

        assert await repository.count_dunning_by_subscription(subscription.id) == 1
