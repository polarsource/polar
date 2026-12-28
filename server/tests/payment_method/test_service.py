from datetime import timedelta
from typing import cast
from unittest.mock import MagicMock

import pytest
import stripe as stripe_lib
from pytest_mock import MockerFixture
from sqlalchemy import update

from polar.enums import PaymentProcessor, SubscriptionRecurringInterval
from polar.integrations.stripe.service import (
    STRIPE_METADATA_SHARED_PAYMENT_TOKEN,
    StripeService,
)
from polar.kit.utils import utc_now
from polar.models import Customer, Order, Organization, PaymentMethod, Product
from polar.models.customer import CustomerType
from polar.models.organization import OrganizationCustomerEmailSettings
from polar.models.payment_method import SHARED_PAYMENT_TOKEN_TYPE
from polar.models.subscription import SubscriptionStatus
from polar.payment_method.repository import PaymentMethodRepository
from polar.payment_method.service import (
    NoGeneratedSEPAPaymentMethod,
    PaymentMethodInUseByActiveSubscription,
)
from polar.payment_method.service import (
    payment_method as payment_method_service,
)
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_payment_method,
    create_product,
    create_subscription,
)
from tests.fixtures.stripe import build_stripe_payment_method


@pytest.mark.anyio
class TestResolveFromStripeIntent:
    @pytest.mark.parametrize("method_type", ["ideal", "bancontact", "sofort"])
    @pytest.mark.parametrize(
        "intent_type", ["charge", "setup_intent", "payment_intent"]
    )
    async def test_generated_sepa(
        self,
        session: AsyncSession,
        customer: Customer,
        mocker: MockerFixture,
        method_type: str,
        intent_type: str,
    ) -> None:
        original = build_stripe_payment_method(type=method_type)
        generated = build_stripe_payment_method(
            type="sepa_debit", details={"last4": "1234"}
        )
        generated.id = "pm_generated"
        get_method = mocker.patch(
            "polar.payment_method.service.stripe_service.get_payment_method",
            side_effect=[original, generated],
        )
        details = {
            "type": method_type,
            method_type: {"generated_sepa_debit": generated.id},
        }
        charge = stripe_lib.Charge.construct_from(
            {
                "id": "ch_test",
                "payment_method": original.id,
                "payment_method_details": details,
            },
            None,
        )
        intent: stripe_lib.Charge | stripe_lib.SetupIntent | stripe_lib.PaymentIntent
        if intent_type == "setup_intent":
            intent = stripe_lib.SetupIntent.construct_from(
                {
                    "id": "seti_test",
                    "payment_method": original.id,
                    "latest_attempt": {
                        "id": "setatt_test",
                        "object": "setup_attempt",
                        "payment_method_details": details,
                    },
                },
                None,
            )
            mocker.patch(
                "polar.payment_method.service.stripe_service.get_setup_intent",
                return_value=intent,
            )
        elif intent_type == "payment_intent":
            intent = stripe_lib.PaymentIntent.construct_from(
                {
                    "id": "pi_test",
                    "payment_method": original.id,
                    "latest_charge": charge.id,
                },
                None,
            )
            mocker.patch(
                "polar.payment_method.service.stripe_service.get_charge",
                return_value=charge,
            )
        else:
            intent = charge

        if isinstance(intent, stripe_lib.PaymentIntent):
            saved = await payment_method_service.upsert_from_stripe_payment_intent_for_order(
                session, intent, Order(customer_id=customer.id, product=None)
            )
        else:
            saved = await payment_method_service.upsert_from_stripe_intent(
                session, intent, customer
            )
        assert saved is not None
        assert saved.processor_id == generated.id
        assert saved.type == "sepa_debit"
        assert saved.method_metadata == {"last4": "1234"}
        get_method.assert_any_await(generated.id)

    @pytest.mark.parametrize("expanded", [False, True])
    async def test_card_unchanged(self, mocker: MockerFixture, expanded: bool) -> None:
        method = build_stripe_payment_method(type="card")
        get_method = mocker.patch(
            "polar.payment_method.service.stripe_service.get_payment_method",
            return_value=method,
        )
        intent = stripe_lib.SetupIntent.construct_from(
            {"id": "seti_card", "payment_method": method if expanded else method.id},
            None,
        )
        assert await payment_method_service.resolve_from_stripe_intent(intent) == method
        assert get_method.await_count == (0 if expanded else 1)

    async def test_missing_generated_method(self, mocker: MockerFixture) -> None:
        original = build_stripe_payment_method(type="ideal")
        mocker.patch(
            "polar.payment_method.service.stripe_service.get_payment_method",
            return_value=original,
        )
        charge = stripe_lib.Charge.construct_from(
            {
                "id": "ch_missing",
                "payment_method": original.id,
                "payment_method_details": {
                    "type": "ideal",
                    "ideal": {"generated_sepa_debit": None},
                },
            },
            None,
        )
        with pytest.raises(NoGeneratedSEPAPaymentMethod):
            await payment_method_service.resolve_from_stripe_intent(charge)


@pytest.mark.anyio
class TestUpsertFromStripe:
    async def test_create_new_payment_method(
        self,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        # Build a stripe payment method
        stripe_payment_method = build_stripe_payment_method(
            type="card",
            details={"brand": "visa", "last4": "4242"},
        )

        # Test upsert_from_stripe
        payment_method = await payment_method_service.upsert_from_stripe(
            session, customer, stripe_payment_method
        )

        # Verify payment method was created correctly
        assert payment_method.processor == PaymentProcessor.stripe
        assert payment_method.processor_id == stripe_payment_method.id
        assert payment_method.type == "card"
        assert payment_method.method_metadata == {"brand": "visa", "last4": "4242"}
        assert payment_method.customer == customer

    async def test_create_new_kr_card_payment_method(
        self,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        stripe_payment_method = build_stripe_payment_method(
            type="kr_card",
            details={"brand": "kookmin", "last4": "1234"},
        )

        payment_method = await payment_method_service.upsert_from_stripe(
            session, customer, stripe_payment_method
        )

        assert payment_method.processor == PaymentProcessor.stripe
        assert payment_method.processor_id == stripe_payment_method.id
        assert payment_method.type == "kr_card"
        assert payment_method.method_metadata == {"brand": "kookmin", "last4": "1234"}
        assert payment_method.customer == customer

    async def test_update_existing_payment_method(
        self,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        # First create a payment method
        stripe_payment_method = build_stripe_payment_method(
            type="card",
            details={"brand": "visa", "last4": "4242"},
        )
        payment_method = await payment_method_service.upsert_from_stripe(
            session, customer, stripe_payment_method
        )

        # Now update it with new details
        updated_stripe_payment_method = build_stripe_payment_method(
            type="card",
            details={"brand": "mastercard", "last4": "9999"},
        )
        updated_payment_method = await payment_method_service.upsert_from_stripe(
            session, customer, updated_stripe_payment_method
        )

        # Verify it's the same payment method but with updated details
        assert updated_payment_method.id == payment_method.id
        assert updated_payment_method.processor == PaymentProcessor.stripe
        assert updated_payment_method.processor_id == updated_stripe_payment_method.id
        assert updated_payment_method.type == "card"
        assert updated_payment_method.method_metadata == {
            "brand": "mastercard",
            "last4": "9999",
        }
        assert updated_payment_method.customer == customer

    async def test_existing_row_inserted_concurrently(
        self,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        """
        A row inserted between the lookup and the insert (concurrent request)
        must not raise a unique violation.
        """
        stripe_payment_method = build_stripe_payment_method(
            type="card",
            details={"brand": "visa", "last4": "4242"},
        )
        repository = PaymentMethodRepository.from_session(session)
        await repository.insert_on_conflict_do_nothing(
            customer_id=customer.id,
            processor=PaymentProcessor.stripe,
            processor_id=stripe_payment_method.id,
            type="card",
            method_metadata={"brand": "visa", "last4": "4242"},
        )

        results = [
            await payment_method_service.upsert_from_stripe(
                session, customer, stripe_payment_method, flush=True
            )
            for _ in range(2)
        ]

        assert results[0].id == results[1].id

    async def test_restores_soft_deleted_payment_method(
        self,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        stripe_payment_method = build_stripe_payment_method(type="card")
        payment_method = await payment_method_service.upsert_from_stripe(
            session, customer, stripe_payment_method, flush=True
        )
        payment_method.set_deleted_at()
        await session.flush()

        restored = await payment_method_service.upsert_from_stripe(
            session, customer, stripe_payment_method, flush=True
        )

        assert restored.id == payment_method.id
        assert restored.deleted_at is None


@pytest.mark.anyio
class TestUpsertFromStripeIntent:
    async def test_sets_default_when_customer_has_none(
        self,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        stripe_payment_method = build_stripe_payment_method(type="card")
        intent = stripe_lib.SetupIntent.construct_from(
            {"id": "seti_test", "payment_method": stripe_payment_method}, None
        )

        payment_method = await payment_method_service.upsert_from_stripe_intent(
            session, intent, customer
        )

        assert customer.default_payment_method == payment_method

    async def test_keeps_existing_default(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        existing_default = await create_payment_method(save_fixture, customer)
        customer.default_payment_method = existing_default
        await save_fixture(customer)
        stripe_payment_method = build_stripe_payment_method(type="card")
        intent = stripe_lib.SetupIntent.construct_from(
            {"id": "seti_test", "payment_method": stripe_payment_method}, None
        )

        payment_method = await payment_method_service.upsert_from_stripe_intent(
            session, intent, customer
        )

        assert payment_method.id != existing_default.id
        assert customer.default_payment_method_id == existing_default.id

    async def test_keeps_default_set_concurrently(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        concurrent_default = await create_payment_method(save_fixture, customer)
        await session.execute(
            update(Customer)
            .where(Customer.id == customer.id)
            .values(default_payment_method_id=concurrent_default.id)
            .execution_options(synchronize_session=False)
        )
        assert customer.default_payment_method_id is None
        stripe_payment_method = build_stripe_payment_method(type="card")
        intent = stripe_lib.SetupIntent.construct_from(
            {"id": "seti_test", "payment_method": stripe_payment_method}, None
        )

        await payment_method_service.upsert_from_stripe_intent(
            session, intent, customer
        )
        await session.flush()

        await session.refresh(customer, {"default_payment_method_id"})
        assert customer.default_payment_method_id == concurrent_default.id


@pytest.mark.anyio
class TestSharedPaymentToken:
    async def test_upsert_from_stripe_intent(
        self,
        session: AsyncSession,
        customer: Customer,
        mocker: MockerFixture,
    ) -> None:
        resolve = mocker.patch.object(
            payment_method_service, "resolve_from_stripe_intent"
        )
        charge = stripe_lib.Charge.construct_from(
            {
                "id": "ch_test",
                "payment_method": "pm_cloned",
                "metadata": {STRIPE_METADATA_SHARED_PAYMENT_TOKEN: "spt_123"},
            },
            None,
        )

        saved = await payment_method_service.upsert_from_stripe_intent(
            session, charge, customer
        )

        resolve.assert_not_called()
        assert saved.processor_id == "spt_123"
        assert saved.is_shared_payment_token
        assert saved.method_metadata == {}

    async def test_order_payment_intent_saves_token(
        self,
        session: AsyncSession,
        customer: Customer,
        mocker: MockerFixture,
    ) -> None:
        resolve = mocker.patch.object(
            payment_method_service, "resolve_from_stripe_intent"
        )
        payment_intent = stripe_lib.PaymentIntent.construct_from(
            {
                "id": "pi_test",
                "payment_method": "pm_cloned",
                "metadata": {STRIPE_METADATA_SHARED_PAYMENT_TOKEN: "spt_123"},
            },
            None,
        )

        saved = (
            await payment_method_service.upsert_from_stripe_payment_intent_for_order(
                session, payment_intent, Order(customer_id=customer.id, product=None)
            )
        )

        resolve.assert_not_called()
        assert saved is not None
        assert saved.processor_id == "spt_123"
        assert saved.is_shared_payment_token

    async def test_not_a_customer_fallback(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
    ) -> None:
        await create_payment_method(
            save_fixture,
            customer,
            processor_id="spt_123",
            type=SHARED_PAYMENT_TOKEN_TYPE,
        )

        assert (
            await payment_method_service.get_customer_payment_method(session, customer)
            is None
        )


@pytest.mark.anyio
class TestDelete:
    @pytest.fixture(autouse=True)
    def stripe_service_mock(self, mocker: MockerFixture) -> MagicMock:
        mock = MagicMock(spec=StripeService)
        mocker.patch("polar.payment_method.service.stripe_service", new=mock)
        return mock

    async def test_delete_payment_method_with_no_subscriptions(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
    ) -> None:
        payment_method = PaymentMethod(
            processor=PaymentProcessor.stripe,
            processor_id="pm_test_123",
            type="card",
            method_metadata={"brand": "visa", "last4": "4242"},
            customer=customer,
        )
        await save_fixture(payment_method)

        await payment_method_service.delete(session, payment_method)

        await session.flush()
        await session.refresh(payment_method)
        assert payment_method.deleted_at is not None

    @pytest.mark.parametrize(
        "status",
        [
            SubscriptionStatus.trialing,
            SubscriptionStatus.active,
            SubscriptionStatus.past_due,
        ],
    )
    async def test_delete_payment_method_with_renewing_subscription_raises_exception(
        self,
        status: SubscriptionStatus,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        payment_method = PaymentMethod(
            processor=PaymentProcessor.stripe,
            processor_id="pm_test_456",
            type="card",
            method_metadata={"brand": "visa", "last4": "4242"},
            customer=customer,
        )
        await save_fixture(payment_method)

        subscription = await create_subscription(
            save_fixture,
            status=status,
            product=product,
            customer=customer,
        )
        subscription.payment_method = payment_method
        await save_fixture(subscription)

        with pytest.raises(PaymentMethodInUseByActiveSubscription) as exc_info:
            await payment_method_service.delete(session, payment_method)

        assert subscription.id in exc_info.value.subscription_ids

        await session.refresh(payment_method)
        assert payment_method.deleted_at is None

    @pytest.mark.parametrize(
        "status",
        [SubscriptionStatus.trialing, SubscriptionStatus.active],
    )
    async def test_delete_payment_method_with_subscription_ending_at_period_end_succeeds(
        self,
        status: SubscriptionStatus,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        payment_method = PaymentMethod(
            processor=PaymentProcessor.stripe,
            processor_id="pm_test_ending",
            type="card",
            method_metadata={"brand": "visa", "last4": "4242"},
            customer=customer,
        )
        await save_fixture(payment_method)

        subscription = await create_subscription(
            save_fixture,
            status=status,
            product=product,
            customer=customer,
            cancel_at_period_end=True,
        )
        subscription.payment_method = payment_method
        await save_fixture(subscription)

        await payment_method_service.delete(session, payment_method)

        await session.flush()
        await session.refresh(payment_method)
        assert payment_method.deleted_at is not None

    async def test_delete_payment_method_with_past_due_subscription_ending_raises_exception(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        payment_method = PaymentMethod(
            processor=PaymentProcessor.stripe,
            processor_id="pm_test_past_due",
            type="card",
            method_metadata={"brand": "visa", "last4": "4242"},
            customer=customer,
        )
        await save_fixture(payment_method)

        subscription = await create_subscription(
            save_fixture,
            status=SubscriptionStatus.past_due,
            product=product,
            customer=customer,
            cancel_at_period_end=True,
        )
        subscription.payment_method = payment_method
        await save_fixture(subscription)

        with pytest.raises(PaymentMethodInUseByActiveSubscription):
            await payment_method_service.delete(session, payment_method)

        await session.refresh(payment_method)
        assert payment_method.deleted_at is None

    async def test_delete_payment_method_with_metered_subscription_ending_raises_exception(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product_recurring_metered: Product,
    ) -> None:
        payment_method = PaymentMethod(
            processor=PaymentProcessor.stripe,
            processor_id="pm_test_metered",
            type="card",
            method_metadata={"brand": "visa", "last4": "4242"},
            customer=customer,
        )
        await save_fixture(payment_method)

        subscription = await create_subscription(
            save_fixture,
            status=SubscriptionStatus.active,
            product=product_recurring_metered,
            customer=customer,
            cancel_at_period_end=True,
        )
        subscription.payment_method = payment_method
        await save_fixture(subscription)

        with pytest.raises(PaymentMethodInUseByActiveSubscription):
            await payment_method_service.delete(session, payment_method)

        await session.refresh(payment_method)
        assert payment_method.deleted_at is None

    async def test_delete_payment_method_with_scheduled_resume_raises_exception(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        payment_method = PaymentMethod(
            processor=PaymentProcessor.stripe,
            processor_id="pm_test_paused",
            type="card",
            method_metadata={"brand": "visa", "last4": "4242"},
            customer=customer,
        )
        await save_fixture(payment_method)

        subscription = await create_subscription(
            save_fixture,
            status=SubscriptionStatus.paused,
            product=product,
            customer=customer,
        )
        subscription.payment_method = payment_method
        subscription.paused_at = utc_now()
        subscription.resumes_at = utc_now() + timedelta(days=30)
        await save_fixture(subscription)

        with pytest.raises(PaymentMethodInUseByActiveSubscription):
            await payment_method_service.delete(session, payment_method)

        await session.refresh(payment_method)
        assert payment_method.deleted_at is None

    async def test_delete_payment_method_with_canceled_subscription_succeeds(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        payment_method = PaymentMethod(
            processor=PaymentProcessor.stripe,
            processor_id="pm_test_789",
            type="card",
            method_metadata={"brand": "visa", "last4": "4242"},
            customer=customer,
        )
        await save_fixture(payment_method)

        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.canceled,
        )
        subscription.payment_method = payment_method
        await save_fixture(subscription)

        await payment_method_service.delete(session, payment_method)

        await session.flush()
        await session.refresh(payment_method)
        assert payment_method.deleted_at is not None

    async def test_delete_payment_method_with_active_subscription_and_alternative_succeeds(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        payment_method_1 = PaymentMethod(
            processor=PaymentProcessor.stripe,
            processor_id="pm_test_primary",
            type="card",
            method_metadata={"brand": "visa", "last4": "4242"},
            customer=customer,
        )
        await save_fixture(payment_method_1)

        payment_method_2 = PaymentMethod(
            processor=PaymentProcessor.stripe,
            processor_id="pm_test_alternative",
            type="card",
            method_metadata={"brand": "mastercard", "last4": "9999"},
            customer=customer,
        )
        await save_fixture(payment_method_2)

        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        subscription.payment_method = payment_method_1
        await save_fixture(subscription)

        await payment_method_service.delete(session, payment_method_1)

        # Payment method should be soft deleted
        await session.flush()
        await session.refresh(payment_method_1)
        assert payment_method_1.deleted_at is not None

        # Subscription should be reassigned to the alternative payment method
        await session.refresh(subscription)
        assert subscription.payment_method_id == payment_method_2.id

    async def test_delete_payment_method_ignores_shared_payment_token_alternative(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        card = await create_payment_method(save_fixture, customer)
        await create_payment_method(
            save_fixture,
            customer,
            processor_id="spt_123",
            type=SHARED_PAYMENT_TOKEN_TYPE,
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.payment_method = card
        await save_fixture(subscription)

        with pytest.raises(PaymentMethodInUseByActiveSubscription):
            await payment_method_service.delete(session, card)

    async def test_delete_shared_payment_token(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        stripe_service_mock: MagicMock,
    ) -> None:
        payment_method = await create_payment_method(
            save_fixture,
            customer,
            processor_id="spt_123",
            type=SHARED_PAYMENT_TOKEN_TYPE,
        )

        await payment_method_service.delete(session, payment_method)

        stripe_service_mock.delete_payment_method.assert_not_called()
        await session.flush()
        await session.refresh(payment_method)
        assert payment_method.deleted_at is not None

    async def test_delete_payment_method_prefers_default_payment_method(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        payment_method_1 = PaymentMethod(
            processor=PaymentProcessor.stripe,
            processor_id="pm_test_primary",
            type="card",
            method_metadata={"brand": "visa", "last4": "4242"},
            customer=customer,
        )
        await save_fixture(payment_method_1)

        payment_method_2 = PaymentMethod(
            processor=PaymentProcessor.stripe,
            processor_id="pm_test_alternative1",
            type="card",
            method_metadata={"brand": "mastercard", "last4": "9999"},
            customer=customer,
        )
        await save_fixture(payment_method_2)

        payment_method_default = PaymentMethod(
            processor=PaymentProcessor.stripe,
            processor_id="pm_test_default",
            type="card",
            method_metadata={"brand": "amex", "last4": "1234"},
            customer=customer,
        )
        await save_fixture(payment_method_default)

        customer.default_payment_method = payment_method_default
        await save_fixture(customer)

        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        subscription.payment_method = payment_method_1
        await save_fixture(subscription)

        await payment_method_service.delete(session, payment_method_1)

        await session.flush()
        await session.refresh(payment_method_1)
        assert payment_method_1.deleted_at is not None

        # Subscription should be reassigned to the default payment method
        await session.refresh(subscription)
        assert subscription.payment_method_id == payment_method_default.id


@pytest.fixture
def enqueue_email_template_mock(mocker: MockerFixture) -> MagicMock:
    return mocker.patch(
        "polar.payment_method.service.enqueue_email_template", autospec=True
    )


async def create_expiring_card(
    save_fixture: SaveFixture, customer: Customer
) -> PaymentMethod:
    return await create_payment_method(
        save_fixture,
        customer,
        method_metadata={
            "brand": "visa",
            "last4": "4242",
            "exp_month": 4,
            "exp_year": 2026,
        },
    )


@pytest.mark.anyio
class TestSendExpiringReminderEmail:
    async def test_team_contact_without_membership(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
        organization: Organization,
        enqueue_email_template_mock: MagicMock,
    ) -> None:
        customer.type = CustomerType.team
        payment_method = await create_expiring_card(save_fixture, customer)
        await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            payment_method=payment_method,
        )

        await payment_method_service.send_expiration_reminder_email(
            session, payment_method
        )

        enqueue_email_template_mock.assert_called_once()
        assert (
            enqueue_email_template_mock.call_args.kwargs["to_email_addr"]
            == customer.email
        )
        email = enqueue_email_template_mock.call_args.args[0]
        assert email.props.url == f"{organization.hosted_portal_url}/settings"

    async def test_enqueues_email_naming_the_product(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
        enqueue_email_template_mock: MagicMock,
    ) -> None:
        payment_method = await create_expiring_card(save_fixture, customer)
        await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            payment_method=payment_method,
        )

        await payment_method_service.send_expiration_reminder_email(
            session, payment_method
        )

        enqueue_email_template_mock.assert_called_once()
        email = enqueue_email_template_mock.call_args.args[0]
        assert email.template == "payment_method_expiration_reminder"
        assert email.props.product_names == [product.name]
        assert email.props.expiration_date == "April 2026"
        assert email.props.payment_method.method_metadata.last4 == "4242"
        assert (
            enqueue_email_template_mock.call_args.kwargs["subject"]
            == "Your card ending in 4242 expires soon"
        )

    async def test_passes_deduplication_key(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
        enqueue_email_template_mock: MagicMock,
    ) -> None:
        payment_method = await create_expiring_card(save_fixture, customer)
        await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            payment_method=payment_method,
        )

        await payment_method_service.send_expiration_reminder_email(
            session, payment_method
        )

        assert (
            enqueue_email_template_mock.call_args.kwargs["deduplication_key"]
            == f"payment_method_expiration_reminder:{payment_method.id}:2026-4"
        )

    async def test_names_every_billable_product_once(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        enqueue_email_template_mock: MagicMock,
    ) -> None:
        other_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            name="Another Product",
        )
        payment_method = await create_expiring_card(save_fixture, customer)
        for subscribed_product in (product, other_product, product):
            await create_active_subscription(
                save_fixture,
                product=subscribed_product,
                customer=customer,
                payment_method=payment_method,
            )

        await payment_method_service.send_expiration_reminder_email(
            session, payment_method
        )

        email = enqueue_email_template_mock.call_args.args[0]
        assert email.props.product_names == sorted({product.name, "Another Product"})

    async def test_ignores_products_of_non_billable_subscriptions(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        enqueue_email_template_mock: MagicMock,
    ) -> None:
        canceled_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            name="Canceled Product",
        )
        payment_method = await create_expiring_card(save_fixture, customer)
        await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            payment_method=payment_method,
        )
        await create_subscription(
            save_fixture,
            product=canceled_product,
            customer=customer,
            payment_method=payment_method,
            status=SubscriptionStatus.canceled,
        )

        await payment_method_service.send_expiration_reminder_email(
            session, payment_method
        )

        email = enqueue_email_template_mock.call_args.args[0]
        assert email.props.product_names == [product.name]

    async def test_skips_when_no_billable_subscription(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        enqueue_email_template_mock: MagicMock,
    ) -> None:
        payment_method = await create_expiring_card(save_fixture, customer)

        await payment_method_service.send_expiration_reminder_email(
            session, payment_method
        )

        enqueue_email_template_mock.assert_not_called()

    async def test_skips_when_the_subscription_ends_at_period_end(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
        enqueue_email_template_mock: MagicMock,
    ) -> None:
        payment_method = await create_expiring_card(save_fixture, customer)
        await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            payment_method=payment_method,
            cancel_at_period_end=True,
        )

        await payment_method_service.send_expiration_reminder_email(
            session, payment_method
        )

        enqueue_email_template_mock.assert_not_called()

    async def test_sends_when_the_ending_subscription_is_metered(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product_recurring_metered: Product,
        enqueue_email_template_mock: MagicMock,
    ) -> None:
        payment_method = await create_expiring_card(save_fixture, customer)
        await create_active_subscription(
            save_fixture,
            product=product_recurring_metered,
            customer=customer,
            payment_method=payment_method,
            cancel_at_period_end=True,
        )

        await payment_method_service.send_expiration_reminder_email(
            session, payment_method
        )

        enqueue_email_template_mock.assert_called_once()
        email = enqueue_email_template_mock.call_args.args[0]
        assert email.props.product_names == [product_recurring_metered.name]

    async def test_skips_non_card_payment_method(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        enqueue_email_template_mock: MagicMock,
    ) -> None:
        payment_method = await create_payment_method(
            save_fixture, customer, type="link", method_metadata={}
        )

        await payment_method_service.send_expiration_reminder_email(
            session, payment_method
        )

        enqueue_email_template_mock.assert_not_called()

    async def test_skips_when_organization_disabled_the_cycle_email(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        enqueue_email_template_mock: MagicMock,
    ) -> None:
        """An organization predating this template has no stored key, so the
        setting is inherited from their subscription cycle preference."""
        stored = {
            key: value
            for key, value in organization.customer_email_settings.items()
            if key != "payment_method_expiration_reminder"
        } | {"subscription_cycled": False}
        organization.customer_email_settings = cast(
            OrganizationCustomerEmailSettings, stored
        )
        await save_fixture(organization)

        payment_method = await create_expiring_card(save_fixture, customer)
        await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            payment_method=payment_method,
        )

        await payment_method_service.send_expiration_reminder_email(
            session, payment_method
        )

        enqueue_email_template_mock.assert_not_called()

    async def test_skips_when_organization_disabled_the_email(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        enqueue_email_template_mock: MagicMock,
    ) -> None:
        organization.customer_email_settings = {
            **organization.customer_email_settings,
            "payment_method_expiration_reminder": False,
        }
        await save_fixture(organization)

        payment_method = await create_expiring_card(save_fixture, customer)
        await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            payment_method=payment_method,
        )

        await payment_method_service.send_expiration_reminder_email(
            session, payment_method
        )

        enqueue_email_template_mock.assert_not_called()
