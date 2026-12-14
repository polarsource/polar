import asyncio
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import delete, text

from polar.config import settings
from polar.enums import PaymentProcessor
from polar.kit.db.postgres import (
    AsyncSessionMaker,
    create_async_engine,
    create_async_sessionmaker,
)
from polar.models import Account, Customer, Organization, Payment, Product, User
from polar.models.payment import PaymentStatus, PaymentTrigger
from polar.models.wallet import WalletType
from polar.payment.service import payment as payment_service
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture, get_database_url, save_fixture_factory
from tests.fixtures.random_objects import (
    create_account,
    create_checkout,
    create_order,
    create_organization,
    create_user,
    create_wallet,
)
from tests.fixtures.stripe import build_stripe_charge, build_stripe_payment_intent


@pytest.fixture
async def sessionmaker(
    worker_id: str, initialize_test_database: None
) -> AsyncIterator[AsyncSessionMaker]:
    engine = create_async_engine(
        dsn=get_database_url(worker_id),
        application_name=f"test_{worker_id}_payment_upsert_concurrency",
        pool_size=3,
        pool_recycle=settings.DATABASE_POOL_RECYCLE_SECONDS,
    )
    yield create_async_sessionmaker(engine)
    await engine.dispose()


@pytest.fixture
async def committed_organization(
    sessionmaker: AsyncSessionMaker,
) -> AsyncIterator[Organization]:
    async with sessionmaker() as session:
        save_fixture = save_fixture_factory(session)
        user = await create_user(save_fixture)
        account = await create_account(save_fixture, user)
        organization = await create_organization(save_fixture, account)
        await session.commit()

    yield organization

    async with sessionmaker() as session:
        await session.execute(
            delete(Payment).where(Payment.organization_id == organization.id)
        )
        await session.execute(
            delete(Organization).where(Organization.id == organization.id)
        )
        await session.execute(delete(Account).where(Account.id == account.id))
        await session.execute(delete(User).where(User.id == user.id))
        await session.commit()


async def _wait_for_lock_waiter(sessionmaker: AsyncSessionMaker) -> None:
    async with sessionmaker() as session:
        for _ in range(500):
            waiting = await session.scalar(
                text(
                    "SELECT count(*) FROM pg_locks "
                    "WHERE locktype = 'transactionid' AND NOT granted"
                )
            )
            if waiting:
                return
            await asyncio.sleep(0.01)
    raise AssertionError("The second transaction never waited for the first one")


@pytest.mark.anyio
class TestUpsertFromStripeCharge:
    async def test_concurrent_upsert(
        self,
        sessionmaker: AsyncSessionMaker,
        committed_organization: Organization,
    ) -> None:
        charge = build_stripe_charge(
            status="succeeded",
            payment_method_details={"card": {"brand": "visa"}, "type": "card"},
            billing_details={"email": "test@example.com"},
        )

        async def upsert(session: AsyncSession) -> Payment:
            organization = await session.get_one(
                Organization, committed_organization.id
            )
            payment = await payment_service.upsert_from_stripe_charge(
                session, charge, organization, None, None, None
            )
            await session.flush()
            return payment

        async with sessionmaker() as first, sessionmaker() as second:
            first_payment = await upsert(first)

            second_upsert = asyncio.create_task(upsert(second))
            await _wait_for_lock_waiter(sessionmaker)
            await first.commit()

            second_payment = await second_upsert
            await second.commit()

        assert second_payment.id == first_payment.id

    async def test_new_payment_with_checkout(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Create a checkout
        checkout = await create_checkout(save_fixture, products=[product])

        # Create a charge with checkout_id in metadata
        charge = build_stripe_charge(
            amount=1000,
            status="succeeded",
            metadata={"checkout_id": str(checkout.id)},
            payment_method_details={"card": {"brand": "visa"}, "type": "card"},
            billing_details={"email": "test@example.com"},
            outcome={
                "risk_level": "normal",
                "risk_score": 10,
            },
        )

        # Test upsert_from_stripe_charge
        payment = await payment_service.upsert_from_stripe_charge(
            session, charge, organization, checkout, None, None
        )

        # Verify payment was created correctly
        assert payment.processor == PaymentProcessor.stripe
        assert payment.processor_id == charge.id
        assert payment.status == PaymentStatus.succeeded
        assert payment.amount == 1000
        assert payment.currency == "usd"
        assert payment.method == "card"
        assert payment.method_metadata == {"brand": "visa"}
        assert payment.customer_email == "test@example.com"
        assert payment.checkout == checkout
        assert payment.organization == organization
        assert payment.risk_level == "normal"
        assert payment.risk_score == 10

    async def test_new_payment_with_order(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Create an order
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
        )

        # Create a charge with invoice
        charge = build_stripe_charge(
            amount=1000,
            status="succeeded",
            invoice="INVOICE_ID",
            payment_method_details={"card": {"brand": "visa"}, "type": "card"},
            billing_details={"email": "test@example.com"},
        )

        # Test upsert_from_stripe_charge
        payment = await payment_service.upsert_from_stripe_charge(
            session, charge, organization, None, None, order
        )

        # Verify payment was created correctly
        assert payment.processor == PaymentProcessor.stripe
        assert payment.processor_id == charge.id
        assert payment.status == PaymentStatus.succeeded
        assert payment.amount == 1000
        assert payment.currency == "usd"
        assert payment.method == "card"
        assert payment.method_metadata == {"brand": "visa"}
        assert payment.customer_email == "test@example.com"
        assert payment.order == order
        assert payment.organization == organization

    async def test_new_payment_with_checkout_and_order(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Create a checkout
        checkout = await create_checkout(
            save_fixture,
            products=[product],
        )

        # Create an order from the checkout
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            checkout=checkout,
        )

        # Create a charge with checkout_id in metadata
        charge = build_stripe_charge(
            amount=1000,
            status="succeeded",
            metadata={"checkout_id": str(checkout.id)},
            payment_method_details={"card": {"brand": "visa"}, "type": "card"},
            billing_details={"email": "test@example.com"},
        )

        # Test upsert_from_stripe_charge
        payment = await payment_service.upsert_from_stripe_charge(
            session, charge, organization, checkout, None, order
        )

        # Verify payment was created correctly
        assert payment.processor == PaymentProcessor.stripe
        assert payment.processor_id == charge.id
        assert payment.status == PaymentStatus.succeeded
        assert payment.amount == 1000
        assert payment.currency == "usd"
        assert payment.method == "card"
        assert payment.method_metadata == {"brand": "visa"}
        assert payment.customer_email == "test@example.com"
        assert payment.checkout == checkout
        assert payment.order == order
        assert payment.organization == organization

    async def test_new_payment_with_wallet(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        wallet = await create_wallet(
            save_fixture, type=WalletType.usage, customer=customer
        )

        # Create a charge with wallet_id in metadata
        charge = build_stripe_charge(
            amount=1000,
            status="succeeded",
            metadata={"wallet_id": str(wallet.id)},
            payment_method_details={"card": {"brand": "visa"}, "type": "card"},
            billing_details={"email": "test@example.com"},
            outcome={
                "risk_level": "normal",
                "risk_score": 10,
            },
        )

        # Test upsert_from_stripe_charge
        payment = await payment_service.upsert_from_stripe_charge(
            session, charge, organization, None, wallet, None
        )

        # Verify payment was created correctly
        assert payment.processor == PaymentProcessor.stripe
        assert payment.processor_id == charge.id
        assert payment.status == PaymentStatus.succeeded
        assert payment.amount == 1000
        assert payment.currency == "usd"
        assert payment.method == "card"
        assert payment.method_metadata == {"brand": "visa"}
        assert payment.customer_email == "test@example.com"
        assert payment.wallet == wallet
        assert payment.organization == organization
        assert payment.risk_level == "normal"
        assert payment.risk_score == 10

    async def test_failed_payment(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
    ) -> None:
        # Create a checkout
        checkout = await create_checkout(
            save_fixture,
            products=[product],
        )

        # Create a charge with checkout_id in metadata
        charge = build_stripe_charge(
            amount=1000,
            status="failed",
            metadata={"checkout_id": str(checkout.id)},
            payment_method_details={"card": {"brand": "visa"}, "type": "card"},
            billing_details={"email": "test@example.com"},
            outcome={
                "risk_level": "high",
                "risk_score": 90,
                "reason": "fraud",
                "seller_message": "This payment was declined due to suspected fraud",
            },
        )

        # Test upsert_from_stripe_charge
        payment = await payment_service.upsert_from_stripe_charge(
            session, charge, organization, checkout, None, None
        )

        # Verify payment was created correctly
        assert payment.processor == PaymentProcessor.stripe
        assert payment.processor_id == charge.id
        assert payment.status == PaymentStatus.failed
        assert payment.amount == 1000
        assert payment.currency == "usd"
        assert payment.method == "card"
        assert payment.method_metadata == {"brand": "visa"}
        assert payment.customer_email == "test@example.com"
        assert payment.checkout == checkout
        assert payment.organization == organization
        assert payment.risk_level == "high"
        assert payment.risk_score == 90
        assert payment.decline_reason == "fraud"
        assert (
            payment.decline_message
            == "This payment was declined due to suspected fraud"
        )

    async def test_trigger_is_persisted(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        """Test that the trigger parameter is correctly stored on the payment."""
        checkout = await create_checkout(save_fixture, products=[product])
        charge = build_stripe_charge(
            amount=1000,
            status="succeeded",
            metadata={"checkout_id": str(checkout.id)},
            payment_method_details={"card": {"brand": "visa"}, "type": "card"},
            billing_details={"email": "test@example.com"},
        )

        payment = await payment_service.upsert_from_stripe_charge(
            session,
            charge,
            organization,
            checkout,
            None,
            None,
            trigger=PaymentTrigger.purchase,
        )

        assert payment.trigger == PaymentTrigger.purchase

    async def test_trigger_defaults_to_none(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        """Backward compat: when no trigger is passed, it should be None."""
        checkout = await create_checkout(save_fixture, products=[product])
        charge = build_stripe_charge(
            amount=1000,
            status="succeeded",
            metadata={"checkout_id": str(checkout.id)},
            payment_method_details={"card": {"brand": "visa"}, "type": "card"},
            billing_details={"email": "test@example.com"},
        )

        payment = await payment_service.upsert_from_stripe_charge(
            session, charge, organization, checkout, None, None
        )

        assert payment.trigger is None


@pytest.mark.anyio
class TestUpsertFromStripePaymentIntent:
    async def test_new_payment_with_checkout(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Create a checkout
        checkout = await create_checkout(save_fixture, products=[product])

        # Create a payment intent with last_payment_error
        payment_intent = build_stripe_payment_intent(
            id="pi_test123",
            amount=1000,
            currency="usd",
            receipt_email="test@example.com",
            metadata={"checkout_id": str(checkout.id)},
            latest_charge=None,
            last_payment_error={
                "code": "card_declined",
                "message": "Your card was declined",
                "payment_method": {
                    "id": "pm_test123",
                    "type": "card",
                    "card": {"brand": "visa", "last4": "4242"},
                },
            },
        )

        # Test upsert_from_stripe_payment_intent
        payment = await payment_service.upsert_from_stripe_payment_intent(
            session, payment_intent, organization, checkout, None
        )

        # Verify payment was created correctly
        assert payment.processor == PaymentProcessor.stripe
        assert payment.processor_id == "pi_test123"
        assert payment.status == PaymentStatus.failed
        assert payment.amount == 1000
        assert payment.currency == "usd"
        assert payment.method == "card"
        assert payment.method_metadata == {"brand": "visa", "last4": "4242"}
        assert payment.customer_email == "test@example.com"
        assert payment.checkout == checkout
        assert payment.organization == organization
        assert payment.decline_reason == "card_declined"
        assert payment.decline_message == "Your card was declined"

    async def test_new_payment_with_order(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Create an order
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
        )

        # Create a payment intent with last_payment_error
        payment_intent = build_stripe_payment_intent(
            id="pi_test123",
            amount=1000,
            currency="usd",
            receipt_email="test@example.com",
            metadata={"order_id": str(order.id)},
            latest_charge=None,
            last_payment_error={
                "code": "card_declined",
                "message": "Your card was declined",
                "payment_method": {
                    "id": "pm_test123",
                    "type": "card",
                    "card": {"brand": "visa", "last4": "4242"},
                },
            },
        )

        # Test upsert_from_stripe_payment_intent
        payment = await payment_service.upsert_from_stripe_payment_intent(
            session, payment_intent, organization, None, order
        )

        # Verify payment was created correctly
        assert payment.processor == PaymentProcessor.stripe
        assert payment.processor_id == "pi_test123"
        assert payment.status == PaymentStatus.failed
        assert payment.amount == 1000
        assert payment.currency == "usd"
        assert payment.method == "card"
        assert payment.method_metadata == {"brand": "visa", "last4": "4242"}
        assert payment.customer_email == "test@example.com"
        assert payment.order == order
        assert payment.organization == organization
        assert payment.decline_reason == "card_declined"
        assert payment.decline_message == "Your card was declined"

    async def test_update_existing_payment(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Create an order
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
        )

        # Create first payment intent with one error
        payment_intent_1 = build_stripe_payment_intent(
            id="pi_test123",
            amount=1000,
            currency="usd",
            receipt_email="test@example.com",
            metadata={"order_id": str(order.id)},
            latest_charge=None,
            last_payment_error={
                "code": "card_declined",
                "message": "Your card was declined",
                "payment_method": {
                    "id": "pm_test123",
                    "type": "card",
                    "card": {"brand": "visa", "last4": "4242"},
                },
            },
        )

        # First call - creates the payment
        payment_1 = await payment_service.upsert_from_stripe_payment_intent(
            session, payment_intent_1, organization, None, order
        )
        await session.flush()

        # Verify initial payment
        assert payment_1.processor_id == "pi_test123"
        assert payment_1.decline_reason == "card_declined"
        assert payment_1.decline_message == "Your card was declined"
        payment_id = payment_1.id

        # Create second payment intent with different error (simulating retry)
        payment_intent_2 = build_stripe_payment_intent(
            id="pi_test123",  # Same payment intent ID
            amount=1000,
            currency="usd",
            receipt_email="test@example.com",
            metadata={"order_id": str(order.id)},
            latest_charge=None,
            last_payment_error={
                "code": "authentication_required",
                "message": "3D Secure authentication failed",
                "payment_method": {
                    "id": "pm_test456",
                    "type": "card",
                    "card": {"brand": "mastercard", "last4": "5555"},
                },
            },
        )

        # Second call - updates the existing payment
        payment_2 = await payment_service.upsert_from_stripe_payment_intent(
            session, payment_intent_2, organization, None, order
        )
        await session.flush()

        # Verify it's the same payment object updated
        assert payment_2.id == payment_id
        assert payment_2.processor_id == "pi_test123"
        assert payment_2.decline_reason == "authentication_required"
        assert payment_2.decline_message == "3D Secure authentication failed"
        assert payment_2.method == "card"
        assert payment_2.method_metadata == {"brand": "mastercard", "last4": "5555"}

    async def test_no_error_code(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Create an order
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
        )

        # Create a payment intent with last_payment_error
        payment_intent = build_stripe_payment_intent(
            id="pi_test123",
            amount=1000,
            currency="usd",
            receipt_email="test@example.com",
            metadata={"order_id": str(order.id)},
            latest_charge=None,
            last_payment_error={
                "message": "Generic error",
                "type": "invalid_request_error",
                "payment_method": {
                    "id": "pm_test123",
                    "type": "card",
                    "card": {"brand": "visa", "last4": "4242"},
                },
            },
        )

        # Test upsert_from_stripe_payment_intent
        payment = await payment_service.upsert_from_stripe_payment_intent(
            session, payment_intent, organization, None, order
        )

        # Verify payment was created correctly
        assert payment.processor == PaymentProcessor.stripe
        assert payment.decline_reason is None
        assert payment.decline_message == "Generic error"

    async def test_trigger_is_persisted(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        """Test that the trigger parameter is correctly stored on the payment."""
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
        )

        payment_intent = build_stripe_payment_intent(
            id="pi_trigger_test",
            amount=1000,
            currency="usd",
            receipt_email="test@example.com",
            metadata={"order_id": str(order.id)},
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

        payment = await payment_service.upsert_from_stripe_payment_intent(
            session,
            payment_intent,
            organization,
            None,
            order,
            trigger=PaymentTrigger.retry_customer,
        )

        assert payment.trigger == PaymentTrigger.retry_customer

    async def test_trigger_defaults_to_none(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        """Backward compat: pre-deployment payment intents should have trigger=None."""
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
        )

        payment_intent = build_stripe_payment_intent(
            id="pi_no_trigger",
            amount=1000,
            currency="usd",
            receipt_email="test@example.com",
            metadata={"order_id": str(order.id)},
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

        payment = await payment_service.upsert_from_stripe_payment_intent(
            session, payment_intent, organization, None, order
        )

        assert payment.trigger is None
