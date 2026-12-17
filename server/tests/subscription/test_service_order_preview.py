from datetime import timedelta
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
from polar.models.subscription import SubscriptionStatus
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

PERSISTED_ROW_COUNTS = select(
    *(
        select(func.count()).select_from(model).scalar_subquery()
        for model in (
            BillingEntry,
            Event,
            Order,
            OrderItem,
            SubscriptionUpdate,
        )
    )
)


@pytest.fixture(autouse=True)
def enqueue_job_mock(mocker: MockerFixture) -> None:
    mocker.patch("polar.order.service.enqueue_job")
    mocker.patch("polar.subscription.service.enqueue_job")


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


@pytest.fixture
def subscription_repository(session: AsyncSession) -> SubscriptionRepository:
    return SubscriptionRepository.from_session(session)


@pytest.fixture
async def new_product(save_fixture: SaveFixture, organization: Organization) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[(5000, "usd")],
    )


@pytest.fixture
async def seat_subscription(
    save_fixture: SaveFixture,
    organization: Organization,
    customer: Customer,
    payment_method: PaymentMethod,
) -> Subscription:
    product = await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[("seat", 1000, "usd")],
    )
    return await create_subscription(
        save_fixture,
        product=product,
        customer=customer,
        payment_method=payment_method,
        status=SubscriptionStatus.active,
        current_period_start=utc_now() - timedelta(days=10),
        seats=2,
    )


@pytest.fixture
async def metered_subscription(
    save_fixture: SaveFixture,
    session: AsyncSession,
    product_recurring_fixed_and_metered: Product,
    customer: Customer,
) -> Subscription:
    """Subscription with 3 units of unbilled usage of its metered price."""
    subscription = await create_active_subscription(
        save_fixture,
        product=product_recurring_fixed_and_metered,
        customer=customer,
        current_period_start=utc_now() - timedelta(days=10),
    )
    [price] = [price for price in subscription.prices if is_metered_price(price)]
    bucket_start = get_reducer_bucket_start(
        subscription.current_period_start + timedelta(days=1)
    )
    await save_fixture(
        BillingInterval(
            organization=subscription.organization,
            subscription=subscription,
            customer=customer,
            meter=price.meter,
            product_price=price,
            period_start=bucket_start,
            usage_policy=UsagePolicy.charge,
        )
    )
    await save_fixture(
        ReducerBucket(
            organization=subscription.organization,
            reducer=await reducer_service.sync_meter(session, price.meter),
            customer=customer,
            bucket_start=bucket_start,
            bucket_end=bucket_start + REDUCER_BUCKET_SIZE,
            count=3,
            sum=Decimal(3),
        )
    )
    return subscription


@pytest.mark.anyio
class TestPreviewOrders:
    async def test_renewal_matches_real_cycle_order(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        subscription_repository: SubscriptionRepository,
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
        [price] = subscription.prices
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

        assert preview.immediate_order is None
        assert preview.voided_orders == []
        assert preview.proration_behavior is None
        [renewal] = preview.upcoming_orders
        assert sorted(
            (item.proration, item.product_price_id) for item in renewal.items
        ) == [(False, price.id), (True, price.id)]
        assert renewal.discount_amount == 250
        assert renewal.applied_balance_amount == -100

        reloaded = await subscription_repository.get_by_id(
            subscription_id, options=subscription_repository.get_eager_options()
        )
        assert reloaded is not None
        cycle_at = reloaded.current_period_end
        period_start = reloaded.current_period_start
        async with SubscriptionUpdateContext(
            session, reloaded, subscription_service
        ) as ctx:
            cycled = await subscription_service.cycle(session, ctx, reloaded)
        order = await order_service.create_subscription_order(
            session,
            cycled,
            OrderBillingReasonInternal.subscription_cycle,
            cutoff=cycle_at,
            period_start=period_start,
        )

        assert renewal == OrderPreview.from_order(order, billed_at=cycle_at)

    async def test_metered_usage_matches_real_cycle_order(
        self,
        session: AsyncSession,
        redis: Redis,
        subscription_repository: SubscriptionRepository,
        metered_subscription: Subscription,
    ) -> None:
        subscription_id = metered_subscription.id
        [metered_price] = [
            price for price in metered_subscription.prices if is_metered_price(price)
        ]

        preview = await subscription_service.preview_orders(
            session, redis, metered_subscription
        )

        [renewal] = preview.upcoming_orders
        [metered_item] = [
            item for item in renewal.items if item.product_price_id == metered_price.id
        ]
        assert metered_item.amount == 300

        reloaded = await subscription_repository.get_by_id(
            subscription_id, options=subscription_repository.get_eager_options()
        )
        assert reloaded is not None
        cycle_at = reloaded.current_period_end
        period_start = reloaded.current_period_start
        async with SubscriptionUpdateContext(
            session, reloaded, subscription_service
        ) as ctx:
            cycled = await subscription_service.cycle(session, ctx, reloaded)
        order = await order_service.create_subscription_order(
            session,
            cycled,
            OrderBillingReasonInternal.subscription_cycle,
            cutoff=cycle_at,
            period_start=period_start,
        )

        assert renewal == OrderPreview.from_order(order, billed_at=cycle_at)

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
        [metered_price] = [price for price in product.prices if is_metered_price(price)]
        [static_price] = [price for price in product.prices if is_static_price(price)]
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
        bucket_start = get_reducer_bucket_start(now - timedelta(days=5))
        await save_fixture(
            BillingInterval(
                organization=organization,
                subscription=subscription,
                customer=customer,
                meter=meter,
                product_price=metered_price,
                period_start=bucket_start,
                usage_policy=UsagePolicy.charge,
            )
        )
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=await reducer_service.sync_meter(session, meter),
                customer=customer,
                bucket_start=bucket_start,
                bucket_end=bucket_start + REDUCER_BUCKET_SIZE,
                count=2,
                sum=Decimal(2),
            )
        )
        await create_wallet_billing(
            save_fixture, customer=customer, initial_balance=100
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
        ] == [(False, metered_price.id)]
        assert meter_cycle.subtotal_amount == 60
        assert meter_cycle.applied_balance_amount == -60
        assert renewal.billing_reason == OrderBillingReasonInternal.subscription_cycle
        assert [(item.proration, item.product_price_id) for item in renewal.items] == [
            (False, static_price.id)
        ]
        assert renewal.subtotal_amount == 10000
        assert renewal.applied_balance_amount == -40

    async def test_meter_cycle_without_usage_bills_no_usage_order(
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
        assert subscription_service.bills_usage_on_meter_cycle(subscription)

        preview = await subscription_service.preview_orders(
            session, redis, subscription
        )

        [renewal] = preview.upcoming_orders
        assert renewal.billing_reason == OrderBillingReasonInternal.subscription_cycle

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

    @pytest.mark.parametrize(
        "subscription_kwargs",
        [
            pytest.param({"status": SubscriptionStatus.paused}, id="paused"),
            pytest.param({"revoke": True}, id="revoked"),
        ],
    )
    async def test_ended_has_no_upcoming_orders(
        self,
        subscription_kwargs: dict[str, Any],
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture, product=product, customer=customer, **subscription_kwargs
        )

        preview = await subscription_service.preview_orders(
            session, redis, subscription
        )

        assert preview.upcoming_orders == []

    async def test_pending_product_change_persists_nothing(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        product: Product,
        new_product: Product,
        customer: Customer,
    ) -> None:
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
        period_end = subscription.current_period_end
        row_counts = (await session.execute(PERSISTED_ROW_COUNTS)).one()

        preview = await subscription_service.preview_orders(
            session, redis, subscription
        )
        await session.flush()

        [renewal] = preview.upcoming_orders
        assert renewal.product_id == new_product.id
        assert [item.product_price_id for item in renewal.items] == [
            new_product.prices[0].id
        ]
        assert renewal.subtotal_amount == 5000

        await session.refresh(subscription)
        await session.refresh(subscription_update)
        assert subscription.product_id == product.id
        assert subscription.current_period_end == period_end
        assert subscription_update.applied_at is None
        assert (await session.execute(PERSISTED_ROW_COUNTS)).one() == row_counts


@pytest.mark.anyio
class TestPreviewChangeOrders:
    @time_machine.travel("2026-06-15T12:00:00Z", tick=False)
    async def test_invoice_seats_matches_real_update_order(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        subscription_repository: SubscriptionRepository,
        seat_subscription: Subscription,
    ) -> None:
        mocker.patch.object(order_service, "trigger_payment")
        subscription_id = seat_subscription.id
        [seat_price] = seat_subscription.prices

        preview = await subscription_service.preview_change_orders(
            session,
            redis,
            seat_subscription,
            seats=5,
            proration_behavior=SubscriptionProrationBehavior.invoice,
        )

        assert preview.proration_behavior == SubscriptionProrationBehavior.invoice
        immediate = preview.immediate_order
        assert immediate is not None
        assert (
            immediate.billing_reason == OrderBillingReasonInternal.subscription_update
        )
        assert {
            (item.proration, item.product_price_id) for item in immediate.items
        } == {(True, seat_price.id)}
        [renewal] = preview.upcoming_orders
        assert renewal.subtotal_amount == 5000
        assert [(item.proration, item.product_price_id) for item in renewal.items] == [
            (False, seat_price.id)
        ]

        subscription = await subscription_repository.get_by_id(
            subscription_id, options=subscription_repository.get_eager_options()
        )
        assert subscription is not None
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
        order = await session.scalar(
            select(Order).where(Order.subscription_id == subscription_id)
        )
        assert order is not None

        assert immediate == OrderPreview.from_order(
            order, billed_at=immediate.billed_at
        )

    async def test_downgrade_invoice_returns_credit(
        self,
        session: AsyncSession,
        redis: Redis,
        seat_subscription: Subscription,
    ) -> None:
        preview = await subscription_service.preview_change_orders(
            session,
            redis,
            seat_subscription,
            seats=1,
            proration_behavior=SubscriptionProrationBehavior.invoice,
        )

        assert preview.immediate_order is not None
        assert preview.immediate_order.total_amount < 0

    @time_machine.travel("2026-06-15T12:00:00Z", tick=False)
    async def test_prorate_product_change_matches_real_renewal(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        subscription_repository: SubscriptionRepository,
        product: Product,
        new_product: Product,
        customer: Customer,
    ) -> None:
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

        reloaded = await subscription_repository.get_by_id(
            subscription_id, options=subscription_repository.get_eager_options()
        )
        assert reloaded is not None
        async with SubscriptionUpdateContext(
            session, reloaded, subscription_service
        ) as ctx:
            await subscription_service.update_product(
                session,
                ctx,
                reloaded,
                product_id=new_product.id,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        reloaded = await subscription_repository.get_by_id(
            subscription_id, options=subscription_repository.get_eager_options()
        )
        assert reloaded is not None
        cycle_at = reloaded.current_period_end
        async with SubscriptionUpdateContext(
            session, reloaded, subscription_service
        ) as ctx:
            cycled = await subscription_service.cycle(session, ctx, reloaded)
        order = await order_service.create_subscription_order(
            session,
            cycled,
            OrderBillingReasonInternal.subscription_cycle,
            cutoff=cycle_at,
        )

        assert renewal == OrderPreview.from_order(order, billed_at=cycle_at)

    async def test_next_period_product_change(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        product: Product,
        new_product: Product,
        customer: Customer,
    ) -> None:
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
        product: Product,
        new_product: Product,
        customer: Customer,
    ) -> None:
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
        product: Product,
        new_product: Product,
        customer: Customer,
    ) -> None:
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
        subscription_repository: SubscriptionRepository,
        seat_subscription: Subscription,
    ) -> None:
        subscription_id = seat_subscription.id
        row_counts = (await session.execute(PERSISTED_ROW_COUNTS)).one()

        await subscription_service.preview_change_orders(
            session,
            redis,
            seat_subscription,
            seats=5,
            proration_behavior=SubscriptionProrationBehavior.invoice,
        )
        subscription = await subscription_repository.get_by_id(
            subscription_id, options=subscription_repository.get_eager_options()
        )
        assert subscription is not None
        await subscription_service.preview_change_orders(
            session,
            redis,
            subscription,
            seats=4,
            proration_behavior=SubscriptionProrationBehavior.next_period,
        )
        await session.flush()

        await session.refresh(subscription)
        assert subscription.seats == 2
        assert (await session.execute(PERSISTED_ROW_COUNTS)).one() == row_counts


@pytest.mark.anyio
class TestPreviewRevokeOrders:
    @pytest.mark.parametrize(
        ("grace_period", "voids_pending_order"), [(0, True), (7, False)]
    )
    async def test_past_due(
        self,
        grace_period: int,
        voids_pending_order: bool,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        organization.subscription_settings = {
            **organization.subscription_settings,
            "benefit_revocation_grace_period": grace_period,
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

        assert [order.id for order in preview.voided_orders] == (
            [pending_order.id] if voids_pending_order else []
        )
        assert preview.immediate_order is None
        assert preview.upcoming_orders == []
        assert preview.proration_behavior is None

    async def test_active_bills_usage(
        self,
        session: AsyncSession,
        redis: Redis,
        metered_subscription: Subscription,
    ) -> None:
        [metered_price] = [
            price for price in metered_subscription.prices if is_metered_price(price)
        ]

        preview = await subscription_service.preview_revoke_orders(
            session, redis, metered_subscription, bill_usage=True
        )

        immediate = preview.immediate_order
        assert immediate is not None
        assert (
            immediate.billing_reason
            == OrderBillingReasonInternal.subscription_meter_cycle
        )
        assert [
            (item.proration, item.product_price_id) for item in immediate.items
        ] == [(False, metered_price.id)]
        assert immediate.subtotal_amount == 300

        await session.refresh(metered_subscription)
        assert metered_subscription.status == SubscriptionStatus.active
        assert metered_subscription.ended_at is None

    async def test_customer_revoke_bills_no_usage(
        self,
        session: AsyncSession,
        redis: Redis,
        metered_subscription: Subscription,
    ) -> None:
        preview = await subscription_service.preview_revoke_orders(
            session, redis, metered_subscription, bill_usage=False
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
