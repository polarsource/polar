import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta
from unittest.mock import ANY, AsyncMock, MagicMock

import pytest
import stripe as stripe_lib
from dramatiq import Retry
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.config import settings
from polar.kit.db.postgres import AsyncSession
from polar.kit.utils import utc_now
from polar.models import (
    Notification,
    NotificationEvent,
    Order,
    OrderItem,
    Organization,
    Product,
    User,
    UserOrganization,
)
from polar.models.order import OrderBillingReasonInternal, OrderStatus
from polar.models.payment import PaymentStatus, PaymentTrigger
from polar.models.subscription import SubscriptionStatus
from polar.models.user_organization import (
    OrganizationNotificationSettings,
    OrganizationRole,
)
from polar.notifications.notification import (
    MaintainerNewProductSaleNotificationPayload,
    MaintainerSubscriptionRenewalNotificationPayload,
    NotificationType,
)
from polar.notifications.service import preferences_from_legacy
from polar.notifications.tasks.dispatch import notifications_dispatch
from polar.order.repository import OrderRepository
from polar.order.service import order as order_service
from polar.order.tasks import (
    OrderDoesNotExist,
    create_meter_cycle_order,
    create_subscription_order,
    enqueue_stale_payment_locks,
    order_admin_notification,
    order_subscription_renewal_notification,
    process_dunning,
    process_dunning_order,
    process_stale_payment_lock,
    trigger_payment,
)
from polar.subscription.repository import SubscriptionRepository
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    PriceFixtureType,
    create_customer,
    create_order,
    create_payment,
    create_payment_method,
    create_product,
    create_subscription,
    create_user,
)


@pytest.mark.anyio
class TestCreateSubscriptionOrder:
    @pytest.mark.parametrize("force", [False, True])
    async def test_uses_cutoff_from_job_payload(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
        force: bool,
    ) -> None:
        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
        )
        cutoff = (
            utc_now() + timedelta(days=1)
            if force
            else subscription.current_period_start - timedelta(days=1)
        )
        create_order_mock = mocker.patch.object(
            order_service, "create_subscription_order", new=AsyncMock()
        )

        await create_subscription_order(
            subscription.id,
            OrderBillingReasonInternal.subscription_cycle,
            cutoff.isoformat(),
            force=force,
        )

        create_order_mock.assert_awaited_once_with(
            ANY,
            ANY,
            OrderBillingReasonInternal.subscription_cycle,
            cutoff=cutoff,
            reducer_cutoff=cutoff,
            period_start=None,
        )

    async def test_cancel_settles_without_cutoff_except_reducer(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.canceled,
        )
        cutoff = (
            utc_now() - settings.SUBSCRIPTION_ORDER_GRACE_PERIOD - timedelta(minutes=1)
        )
        create_order_mock = mocker.patch.object(
            order_service, "create_subscription_order", new=AsyncMock()
        )

        await create_subscription_order(
            subscription.id,
            OrderBillingReasonInternal.subscription_cancel,
            cutoff.isoformat(),
        )

        create_order_mock.assert_awaited_once_with(
            ANY,
            ANY,
            OrderBillingReasonInternal.subscription_cancel,
            cutoff=None,
            reducer_cutoff=cutoff,
            period_start=None,
        )

    @pytest.mark.parametrize(
        "order_reason",
        [
            OrderBillingReasonInternal.subscription_cycle,
            OrderBillingReasonInternal.subscription_cycle_after_trial,
            OrderBillingReasonInternal.subscription_cancel,
        ],
    )
    async def test_defers_until_grace_period_elapsed(
        self,
        order_reason: OrderBillingReasonInternal,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
        )
        cutoff = utc_now() - timedelta(minutes=5)
        create_order_mock = mocker.patch.object(
            order_service, "create_subscription_order", new=AsyncMock()
        )
        enqueue_job_mock = mocker.patch("polar.order.tasks.enqueue_job")

        await create_subscription_order(
            subscription.id, order_reason, cutoff.isoformat()
        )

        create_order_mock.assert_not_awaited()
        enqueue_job_mock.assert_called_once_with(
            "order.create_subscription_order",
            subscription.id,
            order_reason,
            cutoff=cutoff.isoformat(),
            period_start=None,
            delay=ANY,
        )
        delay = enqueue_job_mock.call_args.kwargs["delay"]
        expected = settings.SUBSCRIPTION_ORDER_GRACE_PERIOD - timedelta(minutes=5)
        assert 0 < delay <= expected.total_seconds() * 1000

    @pytest.mark.parametrize(
        "order_reason",
        [
            OrderBillingReasonInternal.subscription_cycle,
            OrderBillingReasonInternal.subscription_cycle_after_trial,
            OrderBillingReasonInternal.subscription_update,
        ],
    )
    async def test_skips_ended_subscription(
        self,
        order_reason: OrderBillingReasonInternal,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.canceled,
            ended_at=utc_now(),
        )
        cutoff = utc_now() - timedelta(minutes=5)
        create_order_mock = mocker.patch.object(
            order_service, "create_subscription_order", new=AsyncMock()
        )
        enqueue_job_mock = mocker.patch("polar.order.tasks.enqueue_job")

        await create_subscription_order(
            subscription.id, order_reason, cutoff.isoformat()
        )

        create_order_mock.assert_not_awaited()
        enqueue_job_mock.assert_not_called()

    async def test_cancel_still_settles_ended_subscription(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.canceled,
            ended_at=utc_now(),
        )
        cutoff = (
            utc_now() - settings.SUBSCRIPTION_ORDER_GRACE_PERIOD - timedelta(minutes=1)
        )
        create_order_mock = mocker.patch.object(
            order_service, "create_subscription_order", new=AsyncMock()
        )

        await create_subscription_order(
            subscription.id,
            OrderBillingReasonInternal.subscription_cancel,
            cutoff.isoformat(),
        )

        create_order_mock.assert_awaited_once_with(
            ANY,
            ANY,
            OrderBillingReasonInternal.subscription_cancel,
            cutoff=None,
            reducer_cutoff=cutoff,
            period_start=None,
        )


@pytest.mark.anyio
class TestCreateMeterCycleOrder:
    async def test_defers_until_grace_period_elapsed(
        self, mocker: MockerFixture
    ) -> None:
        subscription_id = uuid.uuid4()
        product_id = uuid.uuid4()
        cutoff = utc_now() - timedelta(minutes=5)
        settle_mock = mocker.patch.object(
            order_service, "settle_meter_cycle_order", new=AsyncMock()
        )
        enqueue_job_mock = mocker.patch("polar.order.tasks.enqueue_job")

        await create_meter_cycle_order(
            subscription_id, cutoff.isoformat(), product_id=product_id
        )

        settle_mock.assert_not_awaited()
        enqueue_job_mock.assert_called_once_with(
            "order.create_meter_cycle_order",
            subscription_id,
            cutoff.isoformat(),
            product_id=product_id,
            period_start=None,
            delay=ANY,
        )

    async def test_settles_with_cutoff_and_snapshot(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
        )
        cutoff = (
            utc_now() - settings.SUBSCRIPTION_ORDER_GRACE_PERIOD - timedelta(minutes=1)
        )
        settle_mock = mocker.patch.object(
            order_service, "settle_meter_cycle_order", new=AsyncMock()
        )

        await create_meter_cycle_order(
            subscription.id, cutoff.isoformat(), product_id=product.id
        )

        settle_mock.assert_awaited_once_with(
            ANY, ANY, cutoff=cutoff, product=ANY, period_start=None
        )
        assert settle_mock.call_args.kwargs["product"].id == product.id


@pytest.mark.anyio
class TestProcessDunning:
    async def test_enqueues_tasks_for_due_orders(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        # Given
        customer = await create_customer(save_fixture, organization=organization)
        past_time = utc_now() - timedelta(hours=1)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.pending,
        )
        order.next_payment_attempt_at = past_time
        await save_fixture(order)

        enqueue_job_mock = mocker.patch("polar.order.tasks.enqueue_job")

        # When
        await process_dunning()

        # Then
        enqueue_job_mock.assert_called_once_with(
            "order.process_dunning_order",
            order.id,
        )

    async def test_order_in_future_skipped(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        # Given
        customer = await create_customer(save_fixture, organization=organization)
        future_time = utc_now() + timedelta(hours=1)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.pending,
        )
        order.next_payment_attempt_at = future_time
        await save_fixture(order)

        enqueue_job_mock = mocker.patch("polar.order.tasks.enqueue_job")

        # When
        await process_dunning()

        # Then
        enqueue_job_mock.assert_not_called()

    async def test_enqueues_multiple_due_orders(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        # Given
        customer = await create_customer(save_fixture, organization=organization)
        past_time = utc_now() - timedelta(hours=1)

        order1 = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.pending,
        )
        order1.next_payment_attempt_at = past_time
        await save_fixture(order1)

        order2 = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.pending,
        )
        order2.next_payment_attempt_at = past_time
        await save_fixture(order2)

        enqueue_job_mock = mocker.patch("polar.order.tasks.enqueue_job")

        # When
        await process_dunning()

        # Then
        assert enqueue_job_mock.call_count == 2
        enqueue_job_mock.assert_any_call("order.process_dunning_order", order1.id)
        enqueue_job_mock.assert_any_call("order.process_dunning_order", order2.id)


@pytest.mark.anyio
class TestProcessDunningOrder:
    async def test_order_without_subscription_skipped(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        # Given
        log_mock = mocker.patch("polar.order.service.log")
        customer = await create_customer(save_fixture, organization=organization)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=None,
        )

        # When
        await process_dunning_order(order.id)

        # Then
        log_mock.warning.assert_called_once_with(
            "Order has no subscription, skipping dunning",
            order_id=order.id,
        )

    async def test_cancelled_subscription_order_cleared_from_dunning(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
    ) -> None:
        # Given
        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.canceled,
        )
        past_time = utc_now() - timedelta(hours=1)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
        )
        order.next_payment_attempt_at = past_time
        await save_fixture(order)

        # When
        await process_dunning_order(order.id)

        # Then
        repository = OrderRepository.from_session(session)
        updated_order = await repository.get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.next_payment_attempt_at is None

    async def test_subscription_without_payment_method_skipped(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        # Given
        log_mock = mocker.patch("polar.order.service.log")
        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
        )
        subscription.payment_method_id = None
        await save_fixture(subscription)

        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
            billing_reason=OrderBillingReasonInternal.subscription_cycle,
        )

        # When
        await process_dunning_order(order.id)

        # Then
        log_mock.warning.assert_called_once_with(
            "Order subscription has no payment method, record a failure",
            order_id=order.id,
            subscription_id=subscription.id,
        )

    async def test_valid_order_triggers_payment_retry(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        # Given
        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
        )
        payment_method = await create_payment_method(save_fixture, customer=customer)
        subscription.payment_method = payment_method
        await save_fixture(subscription)

        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
            billing_reason=OrderBillingReasonInternal.subscription_cycle,
        )

        enqueue_job_mock = mocker.patch("polar.order.service.enqueue_job")

        # When
        await process_dunning_order(order.id)

        # Then
        enqueue_job_mock.assert_called_once_with(
            "order.trigger_payment",
            order_id=order.id,
            payment_method_id=subscription.payment_method_id,
            payment_trigger="retry_dunning",
        )

    async def test_payment_retry_success_clears_dunning_and_reactivates_subscription(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        # Given: subscription is past due with pending retry
        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.past_due,
        )
        payment_method = await create_payment_method(save_fixture, customer=customer)
        subscription.payment_method = payment_method
        await save_fixture(subscription)

        past_time = utc_now() - timedelta(hours=1)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
            billing_reason=OrderBillingReasonInternal.subscription_cycle,
        )
        order.next_payment_attempt_at = past_time
        await save_fixture(order)

        payment = await create_payment(
            save_fixture,
            organization,
            status=PaymentStatus.succeeded,
            order=order,
        )

        # When: payment succeeds
        result_order = await order_service.handle_payment(session, order, payment)

        # Then: order is paid, dunning cleared, and subscription reactivated
        assert result_order.status == OrderStatus.paid
        assert result_order.next_payment_attempt_at is None

        from polar.subscription.repository import SubscriptionRepository

        subscription_repo = SubscriptionRepository.from_session(session)
        updated_subscription = await subscription_repo.get_by_id(subscription.id)
        assert updated_subscription is not None
        assert updated_subscription.status == SubscriptionStatus.active

    async def test_payment_retry_failure_schedules_next_attempt(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
    ) -> None:
        # Given: order already failed once and is due for first retry
        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.past_due,
        )

        first_retry_time = utc_now() - timedelta(hours=1)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
            billing_reason=OrderBillingReasonInternal.subscription_cycle,
        )
        order.next_payment_attempt_at = first_retry_time
        await save_fixture(order)

        await create_payment(
            save_fixture,
            organization,
            status=PaymentStatus.failed,
            trigger=PaymentTrigger.purchase,
            order=order,
        )
        await create_payment(
            save_fixture,
            organization,
            status=PaymentStatus.failed,
            trigger=PaymentTrigger.purchase,
            order=order,
        )

        # When: retry attempt fails
        result_order = await order_service.handle_payment_failure(session, order)

        # Then: next retry is scheduled according to second interval (5 days)
        assert result_order.next_payment_attempt_at is not None
        expected_next_attempt = utc_now() + timedelta(days=5)
        time_diff = abs(
            (
                result_order.next_payment_attempt_at - expected_next_attempt
            ).total_seconds()
        )
        assert time_diff < 1  # Within 1 second

    async def test_payment_retry_failure_final_attempt_marks_canceled(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        # Given: order has exhausted all retry attempts
        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.past_due,
        )

        very_old_time = utc_now() - timedelta(days=30)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
            billing_reason=OrderBillingReasonInternal.subscription_cycle,
        )
        order.next_payment_attempt_at = very_old_time
        await save_fixture(order)

        # Initial cycle failure + all DUNNING_RETRY_INTERVALS retries failed
        for _ in range(len(settings.DUNNING_RETRY_INTERVALS) + 1):
            await create_payment(
                save_fixture,
                organization,
                status=PaymentStatus.failed,
                trigger=PaymentTrigger.purchase,
                order=order,
            )

        # When: final retry attempt fails
        result_order = await order_service.handle_payment_failure(session, order)

        # Then: order removed from dunning and subscription marked as canceled
        assert result_order.next_payment_attempt_at is None

        subscription_repo = SubscriptionRepository.from_session(session)
        updated_subscription = await subscription_repo.get_by_id(subscription.id)
        assert updated_subscription is not None
        assert updated_subscription.status == SubscriptionStatus.canceled


@pytest.mark.anyio
class TestEnqueueStalePaymentLocks:
    async def test_enqueues_stale_payment_lock(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        customer = await create_customer(save_fixture, organization=organization)
        stale_order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            payment_lock_acquired_at=utc_now()
            - settings.PAYMENT_LOCK_STALE_THRESHOLD
            - timedelta(minutes=1),
        )
        await create_order(
            save_fixture,
            product=product,
            customer=customer,
        )
        enqueue_job_mock = mocker.patch("polar.order.tasks.enqueue_job")

        await enqueue_stale_payment_locks()

        enqueue_job_mock.assert_called_once_with(
            "order.process_stale_payment_lock", stale_order.id
        )


@pytest.mark.anyio
class TestProcessStalePaymentLock:
    async def test_keeps_lock_with_successful_payment(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
    ) -> None:
        customer = await create_customer(save_fixture, organization=organization)
        payment_method = await create_payment_method(save_fixture, customer)
        lock_acquired_at = (
            utc_now() - settings.PAYMENT_LOCK_STALE_THRESHOLD - timedelta(minutes=1)
        )
        next_payment_attempt_at = utc_now() - timedelta(minutes=1)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.pending,
            payment_lock_acquired_at=lock_acquired_at,
            next_payment_attempt_at=next_payment_attempt_at,
        )
        await create_payment(save_fixture, organization, order=order)
        await create_payment(
            save_fixture, organization, order=order, status=PaymentStatus.failed
        )
        create_payment_intent = mocker.patch(
            "polar.order.service.stripe_service.create_payment_intent"
        )

        await process_stale_payment_lock(order.id)

        updated_order = await OrderRepository.from_session(session).get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.status == OrderStatus.pending
        assert updated_order.payment_lock_acquired_at == lock_acquired_at
        assert updated_order.next_payment_attempt_at == next_payment_attempt_at

        await trigger_payment(
            order.id, payment_method.id, payment_trigger=PaymentTrigger.retry_dunning
        )

        create_payment_intent.assert_not_called()

    @pytest.mark.parametrize(
        ("intent_status", "same_order", "keeps_lock"),
        [
            ("processing", True, True),
            ("succeeded", True, True),
            ("canceled", True, False),
            ("processing", False, False),
        ],
    )
    async def test_payment_intent(
        self,
        intent_status: str,
        same_order: bool,
        keeps_lock: bool,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
    ) -> None:
        customer = await create_customer(save_fixture, organization=organization)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.pending,
            payment_lock_acquired_at=utc_now()
            - settings.PAYMENT_LOCK_STALE_THRESHOLD
            - timedelta(minutes=1),
        )
        list_payment_intents = mocker.patch(
            "stripe.PaymentIntent.list_async",
            return_value=stripe_lib.ListObject.construct_from(
                {
                    "object": "list",
                    "url": "/v1/payment_intents",
                    "has_more": False,
                    "data": [
                        {
                            "id": "pi_123",
                            "object": "payment_intent",
                            "status": intent_status,
                            "metadata": {
                                "order_id": str(
                                    order.id if same_order else uuid.uuid4()
                                )
                            },
                        }
                    ],
                },
                None,
            ),
        )

        await process_stale_payment_lock(order.id)

        list_payment_intents.assert_called_once_with(
            customer=customer.stripe_customer_id, limit=100
        )
        updated_order = await OrderRepository.from_session(session).get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.status == OrderStatus.pending
        assert (updated_order.payment_lock_acquired_at is not None) is keeps_lock


@pytest.mark.anyio
class TestTriggerPayment:
    async def test_trigger_payment_success(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        # Given
        customer = await create_customer(save_fixture, organization=organization)
        payment_method = await create_payment_method(save_fixture, customer=customer)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.pending,
        )

        # Mock the Stripe service instead of the order service
        mock_create_payment_intent = mocker.patch(
            "polar.order.service.stripe_service.create_payment_intent",
            return_value=MagicMock(status="succeeded", id="pi_test_success"),
        )

        # When
        await trigger_payment(order.id, payment_method.id)

        # Then
        mock_create_payment_intent.assert_called_once()

    async def test_trigger_payment_card_error_no_retry(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        # Given
        customer = await create_customer(save_fixture, organization=organization)
        payment_method = await create_payment_method(save_fixture, customer=customer)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.pending,
        )

        # Mock Stripe service to raise CardError
        card_error = stripe_lib.CardError(
            message="Your card was declined.",
            param="card",
            code="card_declined",
        )
        mock_create_payment_intent = mocker.patch(
            "polar.order.service.stripe_service.create_payment_intent",
            side_effect=card_error,
        )

        # When
        await trigger_payment(order.id, payment_method.id)

        # Then
        mock_create_payment_intent.assert_called_once()
        # Task should complete without raising exception (no retry)

    async def test_trigger_payment_already_in_progress_no_retry(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        # Given an order that already holds a payment lock
        customer = await create_customer(save_fixture, organization=organization)
        payment_method = await create_payment_method(save_fixture, customer=customer)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.pending,
            payment_lock_acquired_at=utc_now(),
        )

        mock_create_payment_intent = mocker.patch(
            "polar.order.service.stripe_service.create_payment_intent",
        )

        # When
        await trigger_payment(order.id, payment_method.id)

        # Then the task returns without charging or raising (no retry)
        mock_create_payment_intent.assert_not_called()

    async def test_trigger_payment_api_error_with_retry(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        # Given
        customer = await create_customer(save_fixture, organization=organization)
        payment_method = await create_payment_method(save_fixture, customer=customer)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.pending,
        )

        # Mock Stripe service to raise APIConnectionError
        api_error = stripe_lib.APIConnectionError("Network error")
        mock_create_payment_intent = mocker.patch(
            "polar.order.service.stripe_service.create_payment_intent",
            side_effect=api_error,
        )

        # Mock can_retry to return True
        mocker.patch("polar.order.tasks.can_retry", return_value=True)

        # When/Then - should raise Retry exception
        with pytest.raises(Retry):  # Retry exception
            await trigger_payment(order.id, payment_method.id)

        mock_create_payment_intent.assert_called_once()

    async def test_trigger_payment_order_not_found(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        # Given
        import uuid

        customer = await create_customer(save_fixture, organization=organization)
        payment_method = await create_payment_method(save_fixture, customer=customer)
        non_existent_order_id = uuid.uuid4()

        # When/Then
        with pytest.raises(OrderDoesNotExist):
            await trigger_payment(non_existent_order_id, payment_method.id)

    async def test_trigger_payment_payment_method_not_found(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        # Given
        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
        )
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
            billing_reason=OrderBillingReasonInternal.subscription_cycle,
        )
        non_existent_payment_method_id = uuid.uuid4()

        # When
        await trigger_payment(order.id, non_existent_payment_method_id)

        # Then
        order_repository = OrderRepository.from_session(session)
        updated_order = await order_repository.get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.next_payment_attempt_at is not None

    async def test_trigger_payment_passes_payment_trigger(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        """Test that payment_trigger is passed through to order_service.trigger_payment."""
        customer = await create_customer(save_fixture, organization=organization)
        payment_method = await create_payment_method(save_fixture, customer=customer)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.pending,
        )

        mock_create_payment_intent = mocker.patch(
            "polar.order.service.stripe_service.create_payment_intent",
            return_value=MagicMock(status="succeeded", id="pi_test_success"),
        )

        # When
        await trigger_payment(
            order.id, payment_method.id, payment_trigger="retry_dunning"
        )

        # Then — verify payment_trigger is in the PI metadata
        mock_create_payment_intent.assert_called_once()
        call_kwargs = mock_create_payment_intent.call_args[1]
        assert call_kwargs["metadata"]["payment_trigger"] == "retry_dunning"

    async def test_trigger_payment_without_payment_trigger(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        """Backward compat: pre-existing enqueued messages won't have payment_trigger.
        The task should still work with payment_trigger=None."""
        customer = await create_customer(save_fixture, organization=organization)
        payment_method = await create_payment_method(save_fixture, customer=customer)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.pending,
        )

        mock_create_payment_intent = mocker.patch(
            "polar.order.service.stripe_service.create_payment_intent",
            return_value=MagicMock(status="succeeded", id="pi_test_success"),
        )

        # When — called without payment_trigger (default None)
        await trigger_payment(order.id, payment_method.id)

        # Then — payment_trigger should NOT be in metadata
        mock_create_payment_intent.assert_called_once()
        call_kwargs = mock_create_payment_intent.call_args[1]
        assert "payment_trigger" not in call_kwargs["metadata"]

    async def test_trigger_payment_skips_ended_subscription_renewal(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        customer = await create_customer(save_fixture, organization=organization)
        payment_method = await create_payment_method(save_fixture, customer=customer)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            payment_method=payment_method,
            status=SubscriptionStatus.canceled,
            ended_at=utc_now(),
        )
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
            billing_reason=OrderBillingReasonInternal.subscription_cycle,
        )

        mock_create_payment_intent = mocker.patch(
            "polar.order.service.stripe_service.create_payment_intent"
        )

        await trigger_payment(order.id, payment_method.id)

        mock_create_payment_intent.assert_not_called()


async def _add_member(
    save_fixture: SaveFixture,
    organization: Organization,
    user: User,
    notification_settings: OrganizationNotificationSettings | None = None,
) -> None:
    user_organization = UserOrganization(
        user_id=user.id,
        organization_id=organization.id,
        role=OrganizationRole.member,
    )
    if notification_settings is not None:
        user_organization.notification_settings = notification_settings
        user_organization.notification_preferences = preferences_from_legacy(
            notification_settings
        )
    await save_fixture(user_organization)


type DispatchNotifications = Callable[[], Awaitable[None]]


@pytest.fixture
def dispatch_notifications(mocker: MockerFixture) -> DispatchNotifications:
    enqueue_job_mock = mocker.patch("polar.notifications.service.enqueue_job")

    async def dispatch() -> None:
        for job in list(enqueue_job_mock.call_args_list):
            if job.args == ("notifications.dispatch",):
                await notifications_dispatch(**job.kwargs)

    return dispatch


@pytest.mark.anyio
class TestOrderAdminNotification:
    async def test_replay_sends_one_notification(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_one_time: Product,
        organization: Organization,
    ) -> None:
        customer = await create_customer(save_fixture, organization=organization)
        order = await create_order(
            save_fixture, product=product_one_time, customer=customer
        )

        for _ in range(2):
            await order_admin_notification(order.id)

        event = (await session.scalars(select(NotificationEvent))).one()
        assert event.organization_id == organization.id
        assert event.type == NotificationType.maintainer_new_product_sale
        assert event.dedup_key == str(order.id)
        assert event.payload == MaintainerNewProductSaleNotificationPayload(
            customer_email=customer.email,
            customer_name=customer.display_name,
            billing_address_country=None,
            billing_address_city=None,
            billing_address_line1=None,
            product_name=product_one_time.name,
            product_price_amount=order.net_amount,
            product_image_url=None,
            order_id=str(order.id),
            order_date=order.created_at.isoformat(),
            organization_name=organization.name,
            organization_slug=organization.slug,
            billing_reason=order.billing_reason,
            currency=order.currency,
        ).model_dump(mode="json")

    @pytest.mark.parametrize(
        ("price", "amount", "discount_amount", "exclude_free_products", "expected"),
        [
            pytest.param((None, "usd"), 0, 0, True, 0, id="free, excluded"),
            pytest.param((None, "usd"), 0, 0, False, 1, id="free, not excluded"),
            pytest.param(
                (None, "usd"),
                1000,
                0,
                True,
                1,
                id="free charged a custom amount, excluded",
            ),
            pytest.param((1000, "usd"), 1000, 0, True, 1, id="paid, excluded"),
            pytest.param(
                (1000, "usd"), 1000, 1000, True, 1, id="paid fully discounted, excluded"
            ),
            pytest.param(
                (0, None, None, "usd"),
                0,
                0,
                True,
                1,
                id="pay what you want at $0, excluded",
            ),
        ],
    )
    async def test_exclude_free_products(
        self,
        price: PriceFixtureType,
        amount: int,
        discount_amount: int,
        exclude_free_products: bool,
        expected: int,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        dispatch_notifications: DispatchNotifications,
    ) -> None:
        member = await create_user(save_fixture)
        await _add_member(
            save_fixture,
            organization,
            member,
            notification_settings=OrganizationNotificationSettings(
                new_order=True,
                new_subscription=True,
                chargeback_prevention=True,
                subscription_renewal=True,
                exclude_free_products=exclude_free_products,
            ),
        )
        customer = await create_customer(save_fixture, organization=organization)
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            prices=[price, (1000, "eur")],
        )
        item = OrderItem(
            label=product.name,
            amount=amount,
            net_amount=amount,
            tax_amount=0,
            product_price=product.prices[0],
        )
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=amount,
            discount_amount=discount_amount,
            order_items=[item],
        )

        session.expunge_all()
        await order_admin_notification(order.id)
        await dispatch_notifications()

        result = await session.execute(
            select(Notification).where(Notification.user_id == member.id)
        )
        notifications = result.scalars().all()
        assert [n.type for n in notifications] == [
            NotificationType.maintainer_new_product_sale.value
        ] * expected


@pytest.mark.anyio
class TestOrderSubscriptionRenewalNotification:
    async def test_missing_order_raises(self) -> None:
        with pytest.raises(OrderDoesNotExist):
            await order_subscription_renewal_notification(uuid.uuid4())

    async def _create_renewal_order(
        self,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
    ) -> Order:
        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
        )
        return await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            billing_reason=OrderBillingReasonInternal.subscription_cycle,
        )

    async def _notifications_for(
        self, session: AsyncSession, user: User
    ) -> list[Notification]:
        result = await session.execute(
            select(Notification).where(Notification.user_id == user.id)
        )
        return list(result.scalars().all())

    async def test_notifies_member_who_opted_in(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        dispatch_notifications: DispatchNotifications,
    ) -> None:
        member = await create_user(save_fixture)
        await _add_member(
            save_fixture,
            organization,
            member,
            notification_settings=OrganizationNotificationSettings(
                new_order=True,
                new_subscription=True,
                chargeback_prevention=True,
                subscription_renewal=True,
            ),
        )
        order = await self._create_renewal_order(save_fixture, product, organization)

        await order_subscription_renewal_notification(order.id)
        await dispatch_notifications()

        notifications = await self._notifications_for(session, member)
        assert len(notifications) == 1
        assert (
            notifications[0].type
            == NotificationType.maintainer_subscription_renewal.value
        )
        assert notifications[0].payload["subscription_id"] == str(order.subscription_id)

    async def test_replay_sends_one_notification(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
    ) -> None:
        order = await self._create_renewal_order(save_fixture, product, organization)

        for _ in range(2):
            await order_subscription_renewal_notification(order.id)

        event = (await session.scalars(select(NotificationEvent))).one()
        assert event.type == NotificationType.maintainer_subscription_renewal
        assert event.dedup_key == str(order.id)
        assert event.payload == MaintainerSubscriptionRenewalNotificationPayload(
            customer_email=order.customer.email,
            customer_name=order.customer.display_name,
            product_name=product.name,
            product_price_amount=order.net_amount,
            organization_slug=organization.slug,
            subscription_id=str(order.subscription_id),
            recurring_interval="month",
            currency=order.currency,
        ).model_dump(mode="json")

    async def test_skips_member_who_opted_out(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        dispatch_notifications: DispatchNotifications,
    ) -> None:
        member = await create_user(save_fixture)
        await _add_member(
            save_fixture,
            organization,
            member,
            notification_settings=OrganizationNotificationSettings(
                new_order=True,
                new_subscription=True,
                chargeback_prevention=True,
                subscription_renewal=False,
            ),
        )
        order = await self._create_renewal_order(save_fixture, product, organization)

        await order_subscription_renewal_notification(order.id)
        await dispatch_notifications()

        assert await self._notifications_for(session, member) == []

    async def test_skips_free_product_when_excluded(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_free_price: Product,
        organization: Organization,
        dispatch_notifications: DispatchNotifications,
    ) -> None:
        member = await create_user(save_fixture)
        await _add_member(
            save_fixture,
            organization,
            member,
            notification_settings=OrganizationNotificationSettings(
                new_order=True,
                new_subscription=True,
                chargeback_prevention=True,
                subscription_renewal=True,
                exclude_free_products=True,
            ),
        )
        order = await self._create_renewal_order(
            save_fixture, product_recurring_free_price, organization
        )

        await order_subscription_renewal_notification(order.id)
        await dispatch_notifications()

        assert await self._notifications_for(session, member) == []

    async def test_notifies_fully_discounted_paid_product_when_free_excluded(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        dispatch_notifications: DispatchNotifications,
    ) -> None:
        member = await create_user(save_fixture)
        await _add_member(
            save_fixture,
            organization,
            member,
            notification_settings=OrganizationNotificationSettings(
                new_order=True,
                new_subscription=True,
                chargeback_prevention=True,
                subscription_renewal=True,
                exclude_free_products=True,
            ),
        )
        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
        )
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            billing_reason=OrderBillingReasonInternal.subscription_cycle,
            subtotal_amount=1000,
            discount_amount=1000,
        )
        assert order.net_amount == 0

        await order_subscription_renewal_notification(order.id)
        await dispatch_notifications()

        notifications = await self._notifications_for(session, member)
        assert len(notifications) == 1

    async def _create_trial_conversion_order(
        self, save_fixture: SaveFixture, product: Product, organization: Organization
    ) -> Order:
        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
        )
        return await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            billing_reason=OrderBillingReasonInternal.subscription_cycle_after_trial,
        )

    @pytest.mark.parametrize(
        ("new_subscription", "subscription_renewal", "expected"),
        [
            (True, False, [NotificationType.maintainer_new_paid_subscription.value]),
            (True, True, [NotificationType.maintainer_new_paid_subscription.value]),
            (False, True, []),
        ],
    )
    async def test_trial_conversion_is_a_new_subscription(
        self,
        new_subscription: bool,
        subscription_renewal: bool,
        expected: list[str],
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        dispatch_notifications: DispatchNotifications,
    ) -> None:
        member = await create_user(save_fixture)
        await _add_member(
            save_fixture,
            organization,
            member,
            notification_settings=OrganizationNotificationSettings(
                new_order=True,
                new_subscription=new_subscription,
                chargeback_prevention=True,
                subscription_renewal=subscription_renewal,
            ),
        )
        order = await self._create_trial_conversion_order(
            save_fixture, product, organization
        )

        await order_subscription_renewal_notification(order.id)
        await dispatch_notifications()

        notifications = await self._notifications_for(session, member)
        assert [n.type for n in notifications] == expected

    async def test_replayed_trial_conversion_sends_one_notification(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
    ) -> None:
        order = await self._create_trial_conversion_order(
            save_fixture, product, organization
        )

        for _ in range(2):
            await order_subscription_renewal_notification(order.id)

        event = (await session.scalars(select(NotificationEvent))).one()
        assert event.type == NotificationType.maintainer_new_paid_subscription
        assert event.dedup_key == str(order.id)

    async def test_member_setting_is_always_present(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        dispatch_notifications: DispatchNotifications,
    ) -> None:
        # The setting is a required key, so a membership always carries it and
        # the notification path can index it directly.
        member = await create_user(save_fixture)
        await _add_member(save_fixture, organization, member)
        order = await self._create_renewal_order(save_fixture, product, organization)

        await order_subscription_renewal_notification(order.id)
        await dispatch_notifications()

        result = await session.execute(
            select(UserOrganization).where(UserOrganization.user_id == member.id)
        )
        user_organization = result.scalar_one()
        assert "subscription_renewal" in user_organization.notification_settings
        assert await self._notifications_for(session, member) == []
