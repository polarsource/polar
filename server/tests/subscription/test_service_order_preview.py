import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
import time_machine
from pytest_mock import MockerFixture
from sqlalchemy import func, select

from polar.enums import (
    SubscriptionProrationBehavior,
    SubscriptionRecurringInterval,
    TaxBehaviorOption,
    TaxProcessor,
)
from polar.kit.address import Address
from polar.kit.utils import utc_now
from polar.models import (
    BillingEntry,
    BillingInterval,
    Customer,
    Event,
    Order,
    OrderItem,
    Organization,
    PaymentMethod,
    Product,
    ReducerBucket,
    Subscription,
    SubscriptionUpdate,
)
from polar.models.billing_entry import BillingEntryDirection, BillingEntryType
from polar.models.billing_interval import UsagePolicy
from polar.models.discount import DiscountDuration, DiscountType
from polar.models.order import OrderBillingReasonInternal, OrderStatus
from polar.models.product_price import ProductPriceFixed
from polar.models.subscription import SubscriptionStatus
from polar.order.repository import OrderRepository
from polar.order.schemas import OrderPreview
from polar.order.service import order as order_service
from polar.postgres import AsyncSession
from polar.product.guard import is_metered_price, is_static_price
from polar.redis import Redis
from polar.reducer.service import REDUCER_BUCKET_SIZE, get_reducer_bucket_start
from polar.reducer.service import reducer as reducer_service
from polar.subscription.repository import SubscriptionRepository
from polar.subscription.service import (
    AlreadyCanceledSubscription,
    SubscriptionUpdateContext,
)
from polar.subscription.service import subscription as subscription_service
from polar.subscription.update import generate_subscription_update
from polar.tax.calculation import get_tax_behavior_from_option
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_billing_entry,
    create_customer,
    create_discount,
    create_meter,
    create_order,
    create_product,
    create_subscription,
    create_wallet_billing,
)


@pytest.fixture(autouse=True)
def enqueue_job_mock(mocker: MockerFixture) -> MagicMock:
    mocker.patch("polar.order.service.enqueue_job")
    return mocker.patch("polar.subscription.service.enqueue_job")


@pytest.fixture
def tax_mock(mocker: MockerFixture) -> MagicMock:
    tax_mock = mocker.patch("polar.order.amounts.tax_calculation_service")

    async def calculate(
        reference: str,
        currency: str,
        taxable_amount: int,
        tax_behavior_option: TaxBehaviorOption,
        tax_code: Any,
        address: Address,
        tax_ids: list[Any],
        tax_exempted: bool,
    ) -> tuple[dict[str, Any], TaxProcessor]:
        return (
            {
                "processor_id": "TAX_PROCESSOR_ID",
                "amount": taxable_amount // 5,
                "currency": currency,
                "tax_behavior": get_tax_behavior_from_option(
                    tax_behavior_option, address
                ),
                "tax_breakdown": [],
            },
            TaxProcessor.stripe,
        )

    tax_mock.calculate = AsyncMock(side_effect=calculate)
    return tax_mock


async def add_metered_usage(
    save_fixture: SaveFixture,
    session: AsyncSession,
    subscription: Subscription,
    *,
    units: int,
    at: datetime | None = None,
) -> None:
    """Unbilled usage of the subscription's metered price, in a bucket at ``at``."""
    [price] = [price for price in subscription.prices if is_metered_price(price)]
    reducer = await reducer_service.sync_meter(session, price.meter)
    start = get_reducer_bucket_start(at or subscription.current_period_start)
    await save_fixture(
        BillingInterval(
            organization=subscription.organization,
            subscription=subscription,
            customer=subscription.customer,
            meter=price.meter,
            product_price=price,
            period_start=start,
            usage_policy=UsagePolicy.charge,
        )
    )
    await save_fixture(
        ReducerBucket(
            organization=subscription.organization,
            reducer=reducer,
            customer=subscription.customer,
            bucket_start=start,
            bucket_end=start + REDUCER_BUCKET_SIZE,
            count=units,
            sum=Decimal(units),
        )
    )


def get_metered_price_id(product: Product) -> uuid.UUID:
    [price] = [price for price in product.prices if is_metered_price(price)]
    return price.id


def get_static_price_id(product: Product) -> uuid.UUID:
    [price] = [price for price in product.prices if is_static_price(price)]
    return price.id


async def reload(session: AsyncSession, subscription_id: uuid.UUID) -> Subscription:
    repository = SubscriptionRepository.from_session(session)
    subscription = await repository.get_by_id(
        subscription_id, options=repository.get_eager_options()
    )
    assert subscription is not None
    return subscription


async def get_subscription_orders(
    session: AsyncSession, subscription_id: uuid.UUID
) -> Sequence[Order]:
    repository = OrderRepository.from_session(session)
    return await repository.get_all(
        repository.get_base_statement()
        .where(Order.subscription_id == subscription_id)
        .options(*repository.get_eager_options())
    )


def assert_matches_order(preview: OrderPreview, order: Order) -> None:
    assert preview.billing_reason == order.billing_reason
    assert preview.subtotal_amount == order.subtotal_amount
    assert preview.discount_amount == order.discount_amount
    assert preview.net_amount == order.net_amount
    assert preview.tax_amount == order.tax_amount
    assert preview.total_amount == order.total_amount
    assert preview.applied_balance_amount == order.applied_balance_amount
    assert preview.due_amount == order.due_amount
    assert sorted(
        (
            item.label,
            item.amount,
            item.proration,
            item.product_price_id,
            item.start_timestamp,
            item.end_timestamp,
        )
        for item in preview.items
    ) == sorted(
        (
            item.label,
            item.amount,
            item.proration,
            item.product_price_id,
            item.start_timestamp,
            item.end_timestamp,
        )
        for item in order.items
    )


async def count(session: AsyncSession, model: type[Any]) -> int:
    result = await session.scalar(select(func.count()).select_from(model))
    assert result is not None
    return result


@pytest.mark.anyio
class TestPreviewOrders:
    async def test_renewal_items_per_price(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        period_end = subscription.current_period_end
        [price] = subscription.prices

        preview = await subscription_service.preview_orders(
            session, redis, subscription
        )

        assert preview.immediate_order is None
        assert preview.voided_orders == []
        assert preview.proration_behavior is None
        [renewal] = preview.upcoming_orders
        assert renewal.billing_reason == OrderBillingReasonInternal.subscription_cycle
        assert renewal.billed_at == period_end
        assert renewal.product_id == product.id
        [item] = renewal.items
        assert item.proration is False
        assert item.product_price_id == price.id
        assert item.amount == 1000
        assert item.start_timestamp == period_end
        assert item.end_timestamp is not None
        assert item.end_timestamp > period_end
        assert product.name in item.label
        assert renewal.total_amount == 1000

    async def test_renewal_matches_real_cycle_order(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        tax_mock: MagicMock,
    ) -> None:
        customer = await create_customer(
            save_fixture,
            organization=organization,
            billing_address=Address(country="FR"),  # type: ignore[arg-type]
        )
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=2500,
            duration=DiscountDuration.forever,
            organization=organization,
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer, discount=discount
        )
        price = subscription.product.prices[0]
        assert isinstance(price, ProductPriceFixed)
        await create_billing_entry(
            save_fixture,
            type=BillingEntryType.proration,
            direction=BillingEntryDirection.credit,
            customer=customer,
            product_price=price,
            subscription=subscription,
            amount=300,
            currency="usd",
            start_timestamp=subscription.current_period_start,
            end_timestamp=subscription.current_period_end,
        )
        await create_wallet_billing(
            save_fixture, customer=customer, initial_balance=100
        )
        subscription_id = subscription.id

        preview = await subscription_service.preview_orders(
            session, redis, subscription
        )
        [renewal] = preview.upcoming_orders

        subscription = await reload(session, subscription_id)
        cycle_at = subscription.current_period_end
        period_start = subscription.current_period_start
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            subscription = await subscription_service.cycle(session, ctx, subscription)
        order = await order_service.create_subscription_order(
            session,
            subscription,
            OrderBillingReasonInternal.subscription_cycle,
            cutoff=cycle_at,
            period_start=period_start,
        )

        assert renewal.billed_at == cycle_at
        assert sorted(
            (item.proration, item.product_price_id) for item in renewal.items
        ) == [
            (False, price.id),
            (True, price.id),
        ]
        assert renewal.discount_amount == 250
        assert renewal.applied_balance_amount == -100
        assert_matches_order(renewal, order)

    async def test_metered_usage_matches_real_cycle_order(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        product_recurring_fixed_and_metered: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product_recurring_fixed_and_metered,
            customer=customer,
            current_period_start=utc_now() - timedelta(days=10),
        )
        await add_metered_usage(
            save_fixture,
            session,
            subscription,
            units=3,
            at=subscription.current_period_start + timedelta(days=1),
        )
        subscription_id = subscription.id

        preview = await subscription_service.preview_orders(
            session, redis, subscription
        )
        [renewal] = preview.upcoming_orders

        subscription = await reload(session, subscription_id)
        cycle_at = subscription.current_period_end
        period_start = subscription.current_period_start
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            subscription = await subscription_service.cycle(session, ctx, subscription)
        order = await order_service.create_subscription_order(
            session,
            subscription,
            OrderBillingReasonInternal.subscription_cycle,
            cutoff=cycle_at,
            period_start=period_start,
        )

        metered_price_id = get_metered_price_id(product_recurring_fixed_and_metered)
        [metered_item] = [
            item for item in renewal.items if item.product_price_id == metered_price_id
        ]
        assert metered_item.proration is False
        assert metered_item.amount == 300
        assert_matches_order(renewal, order)

    async def test_meter_cycle_order_before_renewal(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
            meter_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(30), None, "usd"), (10000, "usd")],
        )
        now = utc_now()
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            current_period_start=now - timedelta(days=40),
        )
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = now - timedelta(days=10)
        subscription.current_meter_period_end = now + timedelta(days=20)
        await save_fixture(subscription)
        await add_metered_usage(
            save_fixture, session, subscription, units=2, at=now - timedelta(days=5)
        )

        preview = await subscription_service.preview_orders(
            session, redis, subscription
        )

        meter_cycle, renewal = preview.upcoming_orders
        assert (
            meter_cycle.billing_reason
            == OrderBillingReasonInternal.subscription_meter_cycle
        )
        assert meter_cycle.billed_at == now + timedelta(days=20)
        assert [
            (item.proration, item.product_price_id) for item in meter_cycle.items
        ] == [(False, get_metered_price_id(product))]
        assert meter_cycle.subtotal_amount == 60
        assert renewal.billing_reason == OrderBillingReasonInternal.subscription_cycle
        assert [(item.proration, item.product_price_id) for item in renewal.items] == [
            (False, get_static_price_id(product))
        ]
        assert renewal.subtotal_amount == 10000

    async def test_wallet_balance_carried_to_the_next_order(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
            meter_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(30), None, "usd"), (10000, "usd")],
        )
        now = utc_now()
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            current_period_start=now - timedelta(days=40),
        )
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = now - timedelta(days=10)
        subscription.current_meter_period_end = now + timedelta(days=20)
        await save_fixture(subscription)
        await add_metered_usage(
            save_fixture, session, subscription, units=2, at=now - timedelta(days=5)
        )
        await create_wallet_billing(
            save_fixture, customer=customer, initial_balance=100
        )

        preview = await subscription_service.preview_orders(
            session, redis, subscription
        )

        meter_cycle, renewal = preview.upcoming_orders
        assert meter_cycle.applied_balance_amount == -60
        assert renewal.applied_balance_amount == -40

    async def test_pending_next_period_product_change(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(5000, "usd")],
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.next_period,
            product=new_product,
        )
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        await save_fixture(subscription)

        preview = await subscription_service.preview_orders(
            session, redis, subscription
        )

        [renewal] = preview.upcoming_orders
        assert renewal.product_id == new_product.id
        [item] = renewal.items
        assert item.product_price_id == new_product.prices[0].id
        assert renewal.subtotal_amount == 5000

    async def test_cancel_at_period_end_bills_no_renewal(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer, cancel_at_period_end=True
        )

        preview = await subscription_service.preview_orders(
            session, redis, subscription
        )

        [final] = preview.upcoming_orders
        assert final.billing_reason == OrderBillingReasonInternal.subscription_cancel
        assert final.items == []
        assert final.total_amount == 0

    async def test_paused_with_resume(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        resumes_at = subscription.current_period_end + timedelta(days=60)
        subscription.status = SubscriptionStatus.paused
        subscription.resumes_at = resumes_at
        await save_fixture(subscription)

        preview = await subscription_service.preview_orders(
            session, redis, subscription
        )

        [renewal] = preview.upcoming_orders
        assert renewal.billed_at == resumes_at
        [item] = renewal.items
        assert item.start_timestamp == resumes_at
        assert renewal.total_amount == 1000

    async def test_paused_without_resume(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.status = SubscriptionStatus.paused
        await save_fixture(subscription)

        preview = await subscription_service.preview_orders(
            session, redis, subscription
        )

        assert preview.upcoming_orders == []

    async def test_revoked(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture, product=product, customer=customer, revoke=True
        )

        preview = await subscription_service.preview_orders(
            session, redis, subscription
        )

        assert preview.upcoming_orders == []

    async def test_persists_nothing(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(5000, "usd")],
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.next_period,
            product=new_product,
        )
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        await save_fixture(subscription)
        subscription_id = subscription.id
        period_end = subscription.current_period_end
        entries_before = await count(session, BillingEntry)
        events_before = await count(session, Event)

        await subscription_service.preview_orders(session, redis, subscription)
        await session.flush()

        subscription = await reload(session, subscription_id)
        assert subscription.product_id == product.id
        assert subscription.current_period_end == period_end
        assert subscription.pending_update is not None
        assert subscription.pending_update.applied_at is None
        assert await count(session, BillingEntry) == entries_before
        assert await count(session, Event) == events_before
        assert await count(session, OrderItem) == 0
        assert await count(session, Order) == 0


@pytest.mark.anyio
class TestPreviewChangeOrders:
    @time_machine.travel("2026-06-15T12:00:00Z", tick=False)
    async def test_invoice_seats_matches_real_update_order(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        mocker.patch.object(order_service, "trigger_payment")
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            payment_method=payment_method,
            status=SubscriptionStatus.active,
            current_period_start=utc_now() - timedelta(days=10),
            seats=2,
        )
        subscription_id = subscription.id

        preview = await subscription_service.preview_change_orders(
            session,
            redis,
            subscription,
            seats=5,
            proration_behavior=SubscriptionProrationBehavior.invoice,
        )

        assert preview.proration_behavior == SubscriptionProrationBehavior.invoice
        immediate = preview.immediate_order
        assert immediate is not None
        assert (
            immediate.billing_reason == OrderBillingReasonInternal.subscription_update
        )
        assert immediate.items
        seat_price_id = product.prices[0].id
        assert {
            (item.proration, item.product_price_id) for item in immediate.items
        } == {(True, seat_price_id)}
        [renewal] = preview.upcoming_orders
        assert renewal.subtotal_amount == 5000
        assert [(item.proration, item.product_price_id) for item in renewal.items] == [
            (False, seat_price_id)
        ]

        subscription = await reload(session, subscription_id)
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=5,
                proration_behavior=SubscriptionProrationBehavior.invoice,
            )
        [order] = await get_subscription_orders(session, subscription_id)

        assert_matches_order(immediate, order)

    async def test_downgrade_invoice_returns_credit(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
            current_period_start=utc_now() - timedelta(days=10),
            seats=5,
        )

        preview = await subscription_service.preview_change_orders(
            session,
            redis,
            subscription,
            seats=2,
            proration_behavior=SubscriptionProrationBehavior.invoice,
        )

        immediate = preview.immediate_order
        assert immediate is not None
        assert immediate.total_amount < 0

    async def test_prorate_product_change_bills_on_renewal(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(5000, "usd")],
        )
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            current_period_start=utc_now() - timedelta(days=10),
        )

        preview = await subscription_service.preview_change_orders(
            session,
            redis,
            subscription,
            product_id=new_product.id,
            proration_behavior=SubscriptionProrationBehavior.prorate,
        )

        assert preview.proration_behavior == SubscriptionProrationBehavior.prorate
        assert preview.immediate_order is None
        [renewal] = preview.upcoming_orders
        assert renewal.product_id == new_product.id
        old_price_id = product.prices[0].id
        new_price_id = new_product.prices[0].id
        assert sorted(
            (item.proration, str(item.product_price_id)) for item in renewal.items
        ) == sorted(
            [
                (True, str(old_price_id)),
                (True, str(new_price_id)),
                (False, str(new_price_id)),
            ]
        )

    @time_machine.travel("2026-06-15T12:00:00Z", tick=False)
    async def test_prorate_product_change_matches_real_renewal(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(5000, "usd")],
        )
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            current_period_start=utc_now() - timedelta(days=10),
        )
        subscription_id = subscription.id

        preview = await subscription_service.preview_change_orders(
            session,
            redis,
            subscription,
            product_id=new_product.id,
            proration_behavior=SubscriptionProrationBehavior.prorate,
        )
        [renewal] = preview.upcoming_orders

        subscription = await reload(session, subscription_id)
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            subscription = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=new_product.id,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        subscription = await reload(session, subscription_id)
        cycle_at = subscription.current_period_end
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            subscription = await subscription_service.cycle(session, ctx, subscription)
        order = await order_service.create_subscription_order(
            session,
            subscription,
            OrderBillingReasonInternal.subscription_cycle,
            cutoff=cycle_at,
        )

        assert_matches_order(renewal, order)

    async def test_next_period_product_change(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(5000, "usd")],
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        preview = await subscription_service.preview_change_orders(
            session,
            redis,
            subscription,
            product_id=new_product.id,
            proration_behavior=SubscriptionProrationBehavior.next_period,
        )

        assert preview.proration_behavior == SubscriptionProrationBehavior.next_period
        assert preview.immediate_order is None
        [renewal] = preview.upcoming_orders
        assert renewal.product_id == new_product.id
        assert renewal.subtotal_amount == 5000

    async def test_product_change_ending_trial_bills_first_period(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(5000, "usd")],
        )
        now = utc_now()
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.trialing,
            current_period_start=now - timedelta(days=3),
            current_period_end=now + timedelta(days=4),
            trial_start=now - timedelta(days=3),
            trial_end=now + timedelta(days=4),
        )

        preview = await subscription_service.preview_change_orders(
            session,
            redis,
            subscription,
            product_id=new_product.id,
            proration_behavior=SubscriptionProrationBehavior.invoice,
        )

        immediate = preview.immediate_order
        assert immediate is not None
        assert (
            immediate.billing_reason
            == OrderBillingReasonInternal.subscription_cycle_after_trial
        )
        assert immediate.product_id == new_product.id
        assert immediate.subtotal_amount == 5000
        [renewal] = preview.upcoming_orders
        assert renewal.billing_reason == OrderBillingReasonInternal.subscription_cycle
        assert renewal.billed_at > immediate.billed_at
        assert renewal.subtotal_amount == 5000

    async def test_already_canceled(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(5000, "usd")],
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer, cancel_at_period_end=True
        )

        with pytest.raises(AlreadyCanceledSubscription):
            await subscription_service.preview_change_orders(
                session, redis, subscription, product_id=new_product.id
            )

    async def test_persists_nothing(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
            current_period_start=utc_now() - timedelta(days=10),
            seats=2,
        )
        subscription_id = subscription.id
        entries_before = await count(session, BillingEntry)
        events_before = await count(session, Event)

        await subscription_service.preview_change_orders(
            session,
            redis,
            subscription,
            seats=5,
            proration_behavior=SubscriptionProrationBehavior.invoice,
        )
        await subscription_service.preview_change_orders(
            session,
            redis,
            await reload(session, subscription_id),
            seats=4,
            proration_behavior=SubscriptionProrationBehavior.next_period,
        )
        await session.flush()

        subscription = await reload(session, subscription_id)
        assert subscription.seats == 2
        assert subscription.pending_update is None
        assert await count(session, SubscriptionUpdate) == 0
        assert await count(session, BillingEntry) == entries_before
        assert await count(session, Event) == events_before
        assert await count(session, Order) == 0


@pytest.mark.anyio
class TestPreviewRevokeOrders:
    async def test_past_due_without_grace_period_voids_pending_orders(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        organization.subscription_settings = {
            **organization.subscription_settings,
            "benefit_revocation_grace_period": 0,
        }
        await save_fixture(organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.past_due,
            past_due_at=utc_now(),
        )
        pending_order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
        )

        preview = await subscription_service.preview_revoke_orders(
            session, redis, subscription, bill_usage=True
        )

        assert [order.id for order in preview.voided_orders] == [pending_order.id]
        assert preview.immediate_order is None
        assert preview.upcoming_orders == []
        assert preview.proration_behavior is None

    async def test_grace_period_keeps_collecting(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        organization.subscription_settings = {
            **organization.subscription_settings,
            "benefit_revocation_grace_period": 7,
        }
        await save_fixture(organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.past_due,
            past_due_at=utc_now(),
        )
        await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
        )

        preview = await subscription_service.preview_revoke_orders(
            session, redis, subscription, bill_usage=True
        )

        assert preview.voided_orders == []

    async def test_active_bills_usage(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        product_recurring_fixed_and_metered: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product_recurring_fixed_and_metered,
            customer=customer,
            current_period_start=utc_now() - timedelta(days=10),
        )
        await add_metered_usage(
            save_fixture,
            session,
            subscription,
            units=3,
            at=subscription.current_period_start + timedelta(days=1),
        )
        subscription_id = subscription.id

        preview = await subscription_service.preview_revoke_orders(
            session, redis, subscription, bill_usage=True
        )

        immediate = preview.immediate_order
        assert immediate is not None
        assert (
            immediate.billing_reason
            == OrderBillingReasonInternal.subscription_meter_cycle
        )
        assert [
            (item.proration, item.product_price_id) for item in immediate.items
        ] == [(False, get_metered_price_id(product_recurring_fixed_and_metered))]
        assert immediate.subtotal_amount == 300

        subscription = await reload(session, subscription_id)
        assert subscription.status == SubscriptionStatus.active
        assert subscription.ended_at is None

    async def test_customer_revoke_bills_no_usage(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        product_recurring_fixed_and_metered: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product_recurring_fixed_and_metered,
            customer=customer,
            current_period_start=utc_now() - timedelta(days=10),
        )
        await add_metered_usage(
            save_fixture,
            session,
            subscription,
            units=3,
            at=subscription.current_period_start + timedelta(days=1),
        )

        preview = await subscription_service.preview_revoke_orders(
            session, redis, subscription, bill_usage=False
        )

        assert preview.immediate_order is None

    async def test_active_without_usage(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        preview = await subscription_service.preview_revoke_orders(
            session, redis, subscription, bill_usage=True
        )

        assert preview.immediate_order is None
        assert preview.voided_orders == []

    async def test_already_revoked(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture, product=product, customer=customer, revoke=True
        )

        with pytest.raises(AlreadyCanceledSubscription):
            await subscription_service.preview_revoke_orders(
                session, redis, subscription, bill_usage=True
            )
