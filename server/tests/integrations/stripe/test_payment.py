import asyncio
from datetime import timedelta

import pytest
import stripe as stripe_lib
import time_machine
from pytest_mock import MockerFixture
from sqlalchemy import delete, select

from polar.checkout.repository import CheckoutRepository
from polar.checkout.service import NotConfirmedCheckout
from polar.checkout.tasks import checkout_success
from polar.enums import PaymentProcessor, SubscriptionRecurringInterval
from polar.integrations.stripe.payment import (
    _resolve_trigger,
    handle_failure,
    handle_success,
)
from polar.kit.db.postgres import (
    AsyncSession,
    create_async_engine,
    create_async_sessionmaker,
)
from polar.kit.trial import TrialInterval
from polar.kit.utils import utc_now
from polar.models import (
    Account,
    Checkout,
    Customer,
    Organization,
    Product,
    Subscription,
    TrialRedemption,
    User,
)
from polar.models.checkout import CheckoutStatus
from polar.models.order import OrderStatus
from polar.models.payment import PaymentTrigger
from polar.models.subscription import SubscriptionStatus
from polar.models.wallet import WalletType
from polar.order.repository import OrderRepository
from polar.order.tasks import order_paid, wallet_order
from polar.payment.repository import PaymentRepository
from polar.payment_method.repository import PaymentMethodRepository
from polar.subscription.repository import SubscriptionRepository
from polar.wallet.repository import WalletTransactionRepository
from tests.fixtures.database import SaveFixture, get_database_url, save_fixture_factory
from tests.fixtures.random_objects import (
    create_account,
    create_checkout,
    create_customer,
    create_order,
    create_organization,
    create_product,
    create_subscription,
    create_user,
    create_wallet,
    create_wallet_transaction,
)
from tests.fixtures.stripe import (
    build_stripe_charge,
    build_stripe_payment_intent,
    build_stripe_payment_method,
)


@pytest.mark.anyio
class TestHandleFailure:
    """Integration tests for the failed payment. If it's an order, the subscription
    will be marked as past due, benefits will be revoked, and the order will have its next
    payment attempt scheduled."""

    @pytest.mark.parametrize("current_intent_id", ["pi_failed", "pi_new"])
    async def test_failure_waits_for_confirmation(
        self, worker_id: str, initialize_test_database: None, current_intent_id: str
    ) -> None:
        engine = create_async_engine(
            dsn=get_database_url(worker_id), pool_size=2, pool_recycle=3600
        )
        sessionmaker = create_async_sessionmaker(engine)
        async with sessionmaker() as setup:
            save = save_fixture_factory(setup)
            user = await create_user(save)
            account = await create_account(save, user)
            organization = await create_organization(save, account)
            product = await create_product(
                save, organization=organization, recurring_interval=None
            )
            checkout = await create_checkout(save, products=[product])
            await setup.commit()

        charge = build_stripe_charge(
            status="failed",
            payment_intent="pi_failed",
            metadata={
                "organization_id": str(organization.id),
                "checkout_id": str(checkout.id),
            },
            billing_details={"email": "test@example.com"},
            payment_method_details={"type": "card", "card": {"last4": "4242"}},
        )
        try:
            async with sessionmaker() as confirmation, sessionmaker() as failure:
                locked_checkout = await CheckoutRepository.from_session(
                    confirmation
                ).get_by_client_secret(checkout.client_secret, for_update=True)
                assert locked_checkout is not None
                locked_checkout.status = CheckoutStatus.confirmed
                locked_checkout.payment_processor_metadata = {
                    "intent_id": current_intent_id,
                    "intent_status": "requires_action",
                }
                await confirmation.flush()

                async with asyncio.TaskGroup() as tasks:
                    failure_task = tasks.create_task(handle_failure(failure, charge))
                    done, _ = await asyncio.wait({failure_task}, timeout=0.1)
                    assert not done
                    await confirmation.commit()

                updated_checkout = await CheckoutRepository.from_session(
                    failure
                ).get_by_id(checkout.id)
                assert updated_checkout is not None
                assert updated_checkout.status == (
                    CheckoutStatus.open
                    if current_intent_id == "pi_failed"
                    else CheckoutStatus.confirmed
                )
                assert (
                    updated_checkout.payment_processor_metadata["intent_id"]
                    == current_intent_id
                )
        finally:
            async with sessionmaker() as cleanup:
                await cleanup.execute(
                    delete(Checkout).where(Checkout.id == checkout.id)
                )
                await cleanup.execute(delete(Product).where(Product.id == product.id))
                await cleanup.execute(
                    delete(Organization).where(Organization.id == organization.id)
                )
                await cleanup.execute(delete(Account).where(Account.id == account.id))
                await cleanup.execute(delete(User).where(User.id == user.id))
                await cleanup.commit()
            await engine.dispose()

    @pytest.mark.parametrize(
        "current_intent_id", [None, "intent_current", "intent_stale"]
    )
    @pytest.mark.parametrize(
        "failure",
        [
            build_stripe_charge(
                status="failed",
                payment_intent="intent_current",
                billing_details={"email": "test@example.com"},
                payment_method_details={"type": "card", "card": {"last4": "4242"}},
            ),
            build_stripe_payment_intent(
                id="intent_current",
                last_payment_error={
                    "message": "Authentication failed",
                    "payment_method": {"type": "card", "card": {"last4": "4242"}},
                },
            ),
            stripe_lib.SetupIntent.construct_from({"id": "intent_current"}, None),
        ],
        ids=["charge", "payment_intent", "setup_intent"],
    )
    async def test_checkout_failure_matches_current_intent(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        failure: stripe_lib.Charge | stripe_lib.PaymentIntent | stripe_lib.SetupIntent,
        current_intent_id: str | None,
    ) -> None:
        metadata = {"intent_status": "requires_action"}
        if current_intent_id is not None:
            metadata["intent_id"] = current_intent_id
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            status=CheckoutStatus.confirmed,
            payment_processor_metadata=metadata,
        )
        failure.metadata = {
            "organization_id": str(product.organization_id),
            "checkout_id": str(checkout.id),
        }

        await handle_failure(session, failure)

        if current_intent_id == "intent_stale":
            assert checkout.status == CheckoutStatus.confirmed
            assert checkout.payment_processor_metadata == metadata
        else:
            assert checkout.status == CheckoutStatus.open
            assert "intent_status" not in checkout.payment_processor_metadata

    @pytest.mark.parametrize(
        ("trigger", "current_intent_id", "failure_applied"),
        [
            (PaymentTrigger.retry_customer, "pi_current", False),
            (PaymentTrigger.retry_customer, "pi_failed", True),
            (PaymentTrigger.retry_customer, None, True),
            (PaymentTrigger.retry_dunning, "pi_current", True),
        ],
    )
    @pytest.mark.parametrize(
        "failure",
        [
            build_stripe_charge(
                status="failed",
                payment_intent="pi_failed",
                billing_details={"email": "test@example.com"},
                payment_method_details={"type": "card", "card": {"last4": "4242"}},
            ),
            build_stripe_payment_intent(
                id="pi_failed",
                last_payment_error={
                    "message": "Authentication failed",
                    "payment_method": {"type": "card", "card": {"last4": "4242"}},
                },
            ),
        ],
        ids=["charge", "payment_intent"],
    )
    async def test_order_failure_matches_current_customer_retry_intent(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription: Subscription,
        customer: Customer,
        product: Product,
        failure: stripe_lib.Charge | stripe_lib.PaymentIntent,
        trigger: PaymentTrigger,
        current_intent_id: str | None,
        failure_applied: bool,
    ) -> None:
        lock_acquired_at = utc_now()
        order = await create_order(
            save_fixture,
            customer=customer,
            product=product,
            subscription=subscription,
            status=OrderStatus.pending,
            payment_lock_acquired_at=lock_acquired_at,
        )
        order.invoice_number = None
        if current_intent_id is not None:
            order.payment_processor_metadata = {"intent_id": current_intent_id}
        await save_fixture(order)

        failure.metadata = {
            "organization_id": str(order.organization_id),
            "order_id": str(order.id),
            "payment_trigger": trigger,
        }

        await handle_failure(session, failure)
        await session.refresh(order)

        if failure_applied:
            assert order.status == OrderStatus.draft
            assert order.payment_lock_acquired_at is None
        else:
            assert order.status == OrderStatus.pending
            assert order.payment_lock_acquired_at == lock_acquired_at
        assert (
            await PaymentRepository.from_session(session).get_by_processor_id(
                PaymentProcessor.stripe, failure.id
            )
            is not None
        )

    @time_machine.travel("2024-01-01T12:00:00Z", tick=False)
    async def test_full_dunning_flow_with_repositories(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription: Subscription,
        customer: Customer,
        product: Product,
    ) -> None:
        """Test the complete dunning flow with actual repository calls"""
        # Given
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
        )

        order.next_payment_attempt_at = None
        assert order.subscription is not None
        await save_fixture(order)

        # Create stripe charge with order_id metadata
        stripe_charge = build_stripe_charge(
            status="failed",
            amount=2000,
            metadata={"order_id": str(order.id)},
            billing_details={"email": "test@example.com"},
            payment_method_details={
                "card": {"brand": "visa", "last4": "4242"},
                "type": "card",
            },
        )

        # When
        await handle_failure(session, stripe_charge)

        # Then
        order_repo = OrderRepository.from_session(session)
        subscription_repo = SubscriptionRepository.from_session(session)

        updated_order = await order_repo.get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.next_payment_attempt_at is not None
        expected_retry_date = utc_now() + timedelta(days=2)
        assert updated_order.next_payment_attempt_at == expected_retry_date

        updated_subscription = await subscription_repo.get_by_id(subscription.id)
        assert updated_subscription is not None
        assert updated_subscription.status == SubscriptionStatus.past_due


class TestResolveTrigger:
    """Test the _resolve_trigger helper that extracts PaymentTrigger from Stripe metadata."""

    def test_explicit_payment_trigger_in_metadata(self) -> None:
        charge = build_stripe_charge(
            metadata={"payment_trigger": "retry_dunning"},
        )
        assert _resolve_trigger(charge) == PaymentTrigger.retry_dunning

    def test_all_trigger_values(self) -> None:
        for trigger in PaymentTrigger:
            charge = build_stripe_charge(metadata={"payment_trigger": trigger.value})
            assert _resolve_trigger(charge) == trigger

    def test_fallback_to_purchase_when_checkout_id_present(self) -> None:
        charge = build_stripe_charge(
            metadata={"checkout_id": "co_123"},
        )
        assert _resolve_trigger(charge) == PaymentTrigger.purchase

    def test_no_trigger_without_metadata_keys(self) -> None:
        """Backward compat: Stripe notifications from before the deployment
        won't have payment_trigger in metadata."""
        charge = build_stripe_charge(
            metadata={"order_id": "ord_123"},
        )
        assert _resolve_trigger(charge) is None

    def test_invalid_trigger_value_ignored(self) -> None:
        """If metadata contains a value we don't recognize, fall back gracefully."""
        charge = build_stripe_charge(
            metadata={"payment_trigger": "unknown_value"},
        )
        assert _resolve_trigger(charge) is None

    def test_explicit_trigger_takes_precedence_over_checkout(self) -> None:
        charge = build_stripe_charge(
            metadata={
                "payment_trigger": "retry_customer",
                "checkout_id": "co_123",
            },
        )
        assert _resolve_trigger(charge) == PaymentTrigger.retry_customer

    def test_payment_intent_with_trigger(self) -> None:
        pi = build_stripe_payment_intent(
            metadata={"payment_trigger": "retry_payment_method_update"},
            latest_charge=None,
            last_payment_error={
                "code": "card_declined",
                "message": "declined",
                "payment_method": {
                    "id": "pm_1",
                    "type": "card",
                    "card": {"brand": "visa", "last4": "4242"},
                },
            },
        )
        assert _resolve_trigger(pi) == PaymentTrigger.retry_payment_method_update

    def test_payment_intent_without_trigger(self) -> None:
        """Pre-deployment payment intents won't have payment_trigger."""
        pi = build_stripe_payment_intent(
            metadata={"order_id": "ord_123"},
            latest_charge=None,
            last_payment_error={
                "code": "card_declined",
                "message": "declined",
                "payment_method": {
                    "id": "pm_1",
                    "type": "card",
                    "card": {"brand": "visa", "last4": "4242"},
                },
            },
        )
        assert _resolve_trigger(pi) is None


@pytest.mark.anyio
class TestHandleFailureTrigger:
    """Test that handle_failure persists the resolved trigger on the payment."""

    async def test_trigger_persisted_on_charge_with_explicit_trigger(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription: Subscription,
        customer: Customer,
        product: Product,
    ) -> None:
        """A retry charge with explicit payment_trigger metadata should persist it."""
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
        )

        charge = build_stripe_charge(
            status="failed",
            amount=2000,
            metadata={
                "order_id": str(order.id),
                "payment_trigger": "retry_dunning",
            },
            billing_details={"email": "test@example.com"},
            payment_method_details={
                "card": {"brand": "visa", "last4": "4242"},
                "type": "card",
            },
        )

        await handle_failure(session, charge)

        payment_repo = PaymentRepository.from_session(session)
        payment = await payment_repo.get_by_processor_id(
            PaymentProcessor.stripe, charge.id
        )
        assert payment is not None
        assert payment.trigger == PaymentTrigger.retry_dunning

    async def test_payment_retry_alert_failure_keeps_dunning_schedule(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription: Subscription,
        customer: Customer,
        product: Product,
    ) -> None:
        next_payment_attempt_at = utc_now() + timedelta(days=3)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
            next_payment_attempt_at=next_payment_attempt_at,
        )
        charge = build_stripe_charge(
            status="failed",
            metadata={
                "order_id": str(order.id),
                "payment_trigger": "retry_payment_alert",
                "payment_retry_alert_id": "alrt_test",
            },
            billing_details={"email": "test@example.com"},
            payment_method_details={"card": {"last4": "4444"}, "type": "card"},
        )

        enqueue = mocker.patch(
            "polar.integrations.payment_retry_alert.service.enqueue_job"
        )

        await handle_failure(session, charge)

        assert order.next_payment_attempt_at == next_payment_attempt_at
        enqueue.assert_called_once_with(
            "payment_retry_alert.report_outcome", alert_id="alrt_test", outcome="FAILED"
        )

    async def test_no_trigger_for_pre_deployment_charge(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription: Subscription,
        customer: Customer,
        product: Product,
    ) -> None:
        """Charges from before the deployment won't have payment_trigger metadata.
        The trigger should be None."""
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
        )

        charge = build_stripe_charge(
            status="failed",
            amount=2000,
            metadata={"order_id": str(order.id)},
            billing_details={"email": "test@example.com"},
            payment_method_details={
                "card": {"brand": "visa", "last4": "4242"},
                "type": "card",
            },
        )

        await handle_failure(session, charge)

        payment_repo = PaymentRepository.from_session(session)
        payment = await payment_repo.get_by_processor_id(
            PaymentProcessor.stripe, charge.id
        )
        assert payment is not None
        assert payment.trigger is None


@pytest.mark.anyio
class TestHandleSuccess:
    async def test_unconfirmed_setup_intent_is_not_enqueued(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
    ) -> None:
        checkout = await create_checkout(save_fixture, products=[product])
        intent = stripe_lib.SetupIntent.construct_from(
            {
                "id": "seti_early",
                "metadata": {
                    "organization_id": str(checkout.organization_id),
                    "checkout_id": str(checkout.id),
                },
            },
            None,
        )
        enqueue = mocker.patch("polar.integrations.stripe.payment.enqueue_job")

        with pytest.raises(NotConfirmedCheckout):
            await handle_success(session, intent)

        enqueue.assert_not_called()

    @pytest.mark.parametrize("recurring", [False, True])
    async def test_charge_checkout(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        product_one_time: Product,
        customer: Customer,
        recurring: bool,
    ) -> None:
        selected_product = product if recurring else product_one_time
        checkout = await create_checkout(
            save_fixture,
            products=[selected_product],
            customer=customer,
            status=CheckoutStatus.confirmed,
            tax_amount=0,
        )
        charge = build_stripe_charge(
            amount=checkout.total_amount,
            currency=checkout.currency,
            metadata={
                "organization_id": str(checkout.organization_id),
                "checkout_id": str(checkout.id),
            },
            billing_details={"email": customer.email},
            payment_method_details={"type": "card", "card": {"last4": "4242"}},
        )
        stripe_method = build_stripe_payment_method(
            details={"fingerprint": "fingerprint"}
        )
        charge.payment_method = stripe_method.id
        mocker.patch(
            "polar.payment_method.service.stripe_service.get_payment_method",
            return_value=stripe_method,
        )
        enqueue = mocker.patch("polar.integrations.stripe.payment.enqueue_job")

        await handle_success(session, charge)

        payment = await PaymentRepository.from_session(session).get_by_processor_id(
            PaymentProcessor.stripe, charge.id
        )
        assert payment is not None
        assert payment.trigger == PaymentTrigger.purchase
        assert checkout.status == CheckoutStatus.confirmed
        assert payment.order_id is None
        method = await PaymentMethodRepository.from_session(
            session
        ).get_by_customer_and_processor_id(
            customer.id, PaymentProcessor.stripe, stripe_method.id
        )
        assert (method is not None) == recurring
        enqueue.assert_called_once_with(
            "checkout.success",
            checkout_id=checkout.id,
            payment_id=payment.id,
            payment_method_id=method.id if method is not None else None,
        )
        kwargs = enqueue.call_args.kwargs
        session.expunge_all()

        await checkout_success(**kwargs)
        await checkout_success(**kwargs)

        succeeded_checkout = await CheckoutRepository.from_session(session).get_by_id(
            checkout.id
        )
        assert succeeded_checkout is not None
        assert succeeded_checkout.status == CheckoutStatus.succeeded
        order = await OrderRepository.from_session(session).get_earliest_by_checkout_id(
            checkout.id,
            options=OrderRepository.from_session(session).get_eager_options(),
        )
        assert order is not None
        assert order.status == OrderStatus.paid
        payment = await PaymentRepository.from_session(session).get_by_id(payment.id)
        assert payment is not None
        assert payment.order_id == order.id
        if recurring:
            assert order.subscription is not None
            assert method is not None
            assert order.subscription.payment_method_id == method.id
        else:
            assert order.subscription is None

    async def test_charge_waits_for_confirmation_creating_customer(
        self,
        mocker: MockerFixture,
        worker_id: str,
        initialize_test_database: None,
    ) -> None:
        engine = create_async_engine(
            dsn=get_database_url(worker_id), pool_size=2, pool_recycle=3600
        )
        sessionmaker = create_async_sessionmaker(engine)
        async with sessionmaker() as setup:
            save = save_fixture_factory(setup)
            user = await create_user(save)
            account = await create_account(save, user)
            organization = await create_organization(save, account)
            product = await create_product(
                save,
                organization=organization,
                recurring_interval=SubscriptionRecurringInterval.month,
            )
            checkout = await create_checkout(save, products=[product], tax_amount=0)
            await setup.commit()

        charge = build_stripe_charge(
            amount=checkout.total_amount,
            currency=checkout.currency,
            metadata={
                "organization_id": str(organization.id),
                "checkout_id": str(checkout.id),
            },
            billing_details={"email": "customer@example.com"},
            payment_method_details={"type": "card", "card": {"last4": "4242"}},
        )
        stripe_method = build_stripe_payment_method()
        charge.payment_method = stripe_method.id
        mocker.patch(
            "polar.payment_method.service.stripe_service.get_payment_method",
            return_value=stripe_method,
        )
        enqueue = mocker.patch("polar.integrations.stripe.payment.enqueue_job")

        customer: Customer | None = None
        try:
            async with sessionmaker() as confirmation, sessionmaker() as success:
                locked_checkout = await CheckoutRepository.from_session(
                    confirmation
                ).get_by_client_secret(checkout.client_secret, for_update=True)
                assert locked_checkout is not None
                customer = await create_customer(
                    save_fixture_factory(confirmation), organization=organization
                )
                locked_checkout.customer = customer
                locked_checkout.status = CheckoutStatus.confirmed
                await confirmation.flush()

                async with asyncio.TaskGroup() as tasks:
                    success_task = tasks.create_task(handle_success(success, charge))
                    done, _ = await asyncio.wait({success_task}, timeout=0.1)
                    assert not done
                    await confirmation.commit()

                payment_method = await PaymentMethodRepository.from_session(
                    success
                ).get_by_customer_and_processor_id(
                    customer.id, PaymentProcessor.stripe, stripe_method.id
                )
                assert payment_method is not None
                assert enqueue.call_args.args == ("checkout.success",)
                assert enqueue.call_args.kwargs["payment_method_id"] == (
                    payment_method.id
                )
        finally:
            async with sessionmaker() as cleanup:
                await cleanup.execute(
                    delete(Checkout).where(Checkout.id == checkout.id)
                )
                if customer is not None:
                    await cleanup.execute(
                        delete(Customer).where(Customer.id == customer.id)
                    )
                await cleanup.execute(delete(Product).where(Product.id == product.id))
                await cleanup.execute(
                    delete(Organization).where(Organization.id == organization.id)
                )
                await cleanup.execute(delete(Account).where(Account.id == account.id))
                await cleanup.execute(delete(User).where(User.id == user.id))
                await cleanup.commit()
            await engine.dispose()

    async def test_setup_intent_trial(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            customer=customer,
            status=CheckoutStatus.confirmed,
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
            tax_amount=0,
            payment_processor_metadata={"intent_client_secret": "current"},
        )
        intent = stripe_lib.SetupIntent.construct_from(
            {
                "id": "seti_current",
                "client_secret": "current",
                "metadata": {
                    "organization_id": str(checkout.organization_id),
                    "checkout_id": str(checkout.id),
                },
                "payment_method": build_stripe_payment_method(
                    details={"fingerprint": "trial_fingerprint"}
                ),
            },
            None,
        )
        enqueue = mocker.patch("polar.integrations.stripe.payment.enqueue_job")

        await handle_success(session, intent)

        kwargs = enqueue.call_args.kwargs
        assert enqueue.call_args.args == ("checkout.success",)
        assert kwargs["payment_id"] is None
        assert kwargs["payment_method_id"] is not None
        assert customer.default_payment_method_id == kwargs["payment_method_id"]
        session.expunge_all()
        await checkout_success(**kwargs)
        order = await OrderRepository.from_session(session).get_earliest_by_checkout_id(
            checkout.id,
            options=OrderRepository.from_session(session).get_eager_options(),
        )
        assert order is not None
        assert order.subscription is not None
        assert order.subscription.status == SubscriptionStatus.trialing
        assert order.subscription.payment_method_id == kwargs["payment_method_id"]
        redemption = (
            await session.execute(
                select(TrialRedemption).where(
                    TrialRedemption.customer_id == customer.id
                )
            )
        ).scalar_one()
        assert redemption.payment_method_fingerprint == "trial_fingerprint"

    @pytest.mark.parametrize("reason", ["expired", "replaced"])
    async def test_outdated_setup_intent(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        reason: str,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            status=CheckoutStatus.expired
            if reason == "expired"
            else CheckoutStatus.open,
            payment_processor_metadata={"intent_client_secret": "current"},
        )
        intent = stripe_lib.SetupIntent.construct_from(
            {
                "id": "seti_test",
                "client_secret": "old" if reason == "replaced" else "current",
                "metadata": {
                    "organization_id": str(checkout.organization_id),
                    "checkout_id": str(checkout.id),
                },
            },
            None,
        )
        save_method = mocker.patch(
            "polar.integrations.stripe.payment.payment_method_service.upsert_from_stripe_intent"
        )
        enqueue = mocker.patch("polar.integrations.stripe.payment.enqueue_job")
        log = mocker.patch("polar.integrations.stripe.payment.log")

        await handle_success(session, intent)

        enqueue.assert_not_called()
        save_method.assert_not_called()
        log.info.assert_called_once()

    async def test_order_payment(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.pending,
            next_payment_attempt_at=utc_now(),
            payment_lock_acquired_at=utc_now(),
        )
        charge = build_stripe_charge(
            metadata={
                "organization_id": str(product.organization_id),
                "order_id": str(order.id),
            },
            billing_details={"email": customer.email},
            payment_method_details={"type": "card", "card": {"last4": "4242"}},
        )
        enqueue = mocker.patch("polar.integrations.stripe.payment.enqueue_job")
        await handle_success(session, charge)
        payment = await PaymentRepository.from_session(session).get_by_processor_id(
            PaymentProcessor.stripe, charge.id
        )
        assert payment is not None
        assert order.status == OrderStatus.pending
        enqueue.assert_called_once_with(
            "order.paid", order_id=order.id, payment_id=payment.id
        )
        session.expunge_all()

        await order_paid(**enqueue.call_args.kwargs)
        await order_paid(**enqueue.call_args.kwargs)

        paid_order = await OrderRepository.from_session(session).get_by_id(order.id)
        assert paid_order is not None
        assert paid_order.status == OrderStatus.paid
        assert paid_order.next_payment_attempt_at is None
        assert paid_order.payment_lock_acquired_at is None

    async def test_order_setup_intent_saves_payment_method(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture, customer=customer, product=product
        )
        order = await create_order(
            save_fixture,
            customer=customer,
            product=product,
            subscription=subscription,
            status=OrderStatus.pending,
            subtotal_amount=0,
        )
        stripe_payment_method = build_stripe_payment_method()
        intent = stripe_lib.SetupIntent.construct_from(
            {
                "id": "seti_test",
                "metadata": {
                    "organization_id": str(order.organization_id),
                    "order_id": str(order.id),
                },
                "payment_method": stripe_payment_method,
            },
            None,
        )
        enqueue = mocker.patch("polar.integrations.stripe.payment.enqueue_job")

        await handle_success(session, intent)
        await session.flush()

        method = await PaymentMethodRepository.from_session(
            session
        ).get_by_customer_and_processor_id(
            customer.id, PaymentProcessor.stripe, stripe_payment_method.id
        )
        assert method is not None
        assert customer.default_payment_method_id == method.id
        assert subscription.payment_method_id == method.id
        assert order.status == OrderStatus.pending
        enqueue.assert_called_once_with(
            "order.paid", order_id=order.id, payment_id=None
        )

    async def test_wallet_order(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
    ) -> None:
        wallet = await create_wallet(
            save_fixture, customer=customer, type=WalletType.billing
        )
        transaction = await create_wallet_transaction(
            save_fixture, wallet=wallet, amount=1000
        )
        charge = build_stripe_charge(
            metadata={
                "organization_id": str(customer.organization_id),
                "wallet_transaction_id": str(transaction.id),
            },
            billing_details={"email": customer.email},
            payment_method_details={"type": "card", "card": {"last4": "4242"}},
        )
        enqueue = mocker.patch("polar.integrations.stripe.payment.enqueue_job")
        await handle_success(session, charge)
        payment = await PaymentRepository.from_session(session).get_by_processor_id(
            PaymentProcessor.stripe, charge.id
        )
        assert payment is not None
        assert transaction.order_id is None
        enqueue.assert_called_once_with(
            "order.wallet_order",
            wallet_transaction_id=transaction.id,
            payment_id=payment.id,
        )
        session.expunge_all()

        await wallet_order(**enqueue.call_args.kwargs)
        paid_transaction = await WalletTransactionRepository.from_session(
            session
        ).get_by_id(transaction.id)
        assert paid_transaction is not None
        order_id = paid_transaction.order_id
        assert order_id is not None
        await wallet_order(**enqueue.call_args.kwargs)
        paid_transaction = await WalletTransactionRepository.from_session(
            session
        ).get_by_id(transaction.id)
        assert paid_transaction is not None
        assert paid_transaction.order_id == order_id
        payment = await PaymentRepository.from_session(session).get_by_id(payment.id)
        assert payment is not None
        assert payment.order_id == order_id
