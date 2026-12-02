import json
import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import dramatiq
import pytest
import stripe as stripe_lib
from dramatiq import Retry
from pytest_mock import MockerFixture
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from polar.customer.repository import CustomerRepository
from polar.enums import PaymentProcessor, SubscriptionRecurringInterval
from polar.integrations.stripe.account_risk import UnknownAccountRiskEvaluation
from polar.integrations.stripe.tasks import (
    account_risk_signal,
    payment_intent_succeeded,
    payment_method_automatically_updated,
    payment_method_detached,
)
from polar.models import (
    Customer,
    Organization,
    OrganizationRiskSignal,
    PaymentMethod,
    User,
)
from polar.models.organization import OrganizationStatus
from polar.models.payment_method import SHARED_PAYMENT_TOKEN_TYPE
from polar.models.webhook_endpoint import (
    WebhookEndpoint,
    WebhookEventType,
    WebhookFormat,
)
from polar.models.webhook_event import WebhookEvent
from polar.organization.repository import OrganizationRepository
from polar.payment_method.repository import PaymentMethodRepository
from polar.postgres import AsyncSession
from polar.subscription.repository import SubscriptionRepository
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_order,
    create_payment_method,
    create_payout_account,
    create_product,
    webhook_endpoint_secret,
)


def build_stripe_payment_intent(
    *,
    payment_method_id: str = "pm_test",
    customer_id: str = "cus_test",
    order_id: str | None = None,
    amount: int = 1000,
    status: str = "succeeded",
) -> stripe_lib.PaymentIntent:
    metadata = {}
    if order_id:
        metadata["order_id"] = order_id

    return stripe_lib.PaymentIntent.construct_from(
        {
            "id": "pi_test",
            "object": "payment_intent",
            "amount": amount,
            "amount_received": amount,
            "currency": "usd",
            "status": status,
            "payment_method": payment_method_id,
            "customer": customer_id,
            "metadata": metadata,
            "invoice": None,
            "latest_charge": "ch_test",
            "receipt_email": None,
        },
        stripe_lib.api_key,
    )


@pytest.mark.anyio
class TestAccountRiskSignal:
    def _mock_event(self, mocker: MockerFixture, data: dict[str, object]) -> None:
        event_mock = mocker.MagicMock()
        event_mock.data = data
        context_mock = mocker.patch(
            "polar.integrations.stripe.tasks.external_event_service.handle_stripe"
        )
        context_mock.return_value.__aenter__ = AsyncMock(return_value=event_mock)
        context_mock.return_value.__aexit__ = AsyncMock(return_value=None)

    def _mock_unmatched_website_signal(self, mocker: MockerFixture) -> None:
        self._mock_event(
            mocker,
            {
                "id": "evt_website",
                "type": "v2.signals.account_signal.fraudulent_website_ready",
                "related_object": {"id": "acctsig_789"},
            },
        )
        mocker.patch(
            "polar.integrations.stripe.tasks.stripe_service.get_account_signal",
            new=AsyncMock(
                return_value={
                    "id": "acctsig_789",
                    "type": "fraudulent_website",
                    "account_evaluation": "acctevl_missing",
                    "fraudulent_website": {
                        "risk_level": "highest",
                        "details": "Deceptive website",
                    },
                }
            ),
        )

    async def test_website_signal_matches_org_by_evaluation_id(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.website = "https://example.com"
        await save_fixture(organization)
        await save_fixture(
            OrganizationRiskSignal(
                organization=organization,
                source=OrganizationRiskSignal.Source.STRIPE,
                type=OrganizationRiskSignal.Type.FRAUDULENT_WEBSITE,
                risk_level="unknown",
                account_evaluation_id="acctevl_789",
            )
        )

        self._mock_event(
            mocker,
            {
                "id": "evt_website",
                "type": "v2.signals.account_signal.fraudulent_website_ready",
                "related_object": {"id": "acctsig_789"},
            },
        )
        mocker.patch(
            "polar.integrations.stripe.tasks.stripe_service.get_account_signal",
            new=AsyncMock(
                return_value={
                    "id": "acctsig_789",
                    "type": "fraudulent_website",
                    "account_evaluation": "acctevl_789",
                    "account_details": {
                        "data": {
                            "defaults": {
                                "profile": {"business_url": "https://unrelated.example"}
                            }
                        }
                    },
                    "fraudulent_website": {
                        "risk_level": "highest",
                        "details": "Deceptive website",
                    },
                }
            ),
        )

        await account_risk_signal(uuid.uuid4())

        updated = await OrganizationRepository.from_session(session).get_by_id(
            organization.id
        )
        assert updated is not None
        assert updated.status == OrganizationStatus.REVIEW

    async def test_merchant_signal_matches_payout_account(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
    ) -> None:
        await create_payout_account(
            save_fixture, organization, user, stripe_id="acct_123"
        )

        self._mock_event(
            mocker,
            {
                "id": "evt_merchant",
                "type": "v2.signals.account_signal.fraudulent_merchant_ready",
                "related_object": {"id": "acctsig_123"},
            },
        )
        mocker.patch(
            "polar.integrations.stripe.tasks.stripe_service.get_account_signal",
            new=AsyncMock(
                return_value={
                    "id": "acctsig_123",
                    "type": "fraudulent_merchant",
                    "account_details": {"account": "acct_123"},
                    "fraudulent_merchant": {
                        "risk_level": "highest",
                        "probability": "91.2",
                    },
                }
            ),
        )

        await account_risk_signal(uuid.uuid4())

        updated = await OrganizationRepository.from_session(session).get_by_id(
            organization.id
        )
        assert updated is not None
        assert updated.status == OrganizationStatus.REVIEW

    async def test_unmatched_evaluation_retries(
        self,
        mocker: MockerFixture,
    ) -> None:
        self._mock_unmatched_website_signal(mocker)
        mocker.patch("polar.integrations.stripe.tasks.can_retry", return_value=True)

        with pytest.raises(Retry):
            await account_risk_signal(uuid.uuid4())

    async def test_unmatched_evaluation_raises_when_retries_exhausted(
        self,
        mocker: MockerFixture,
    ) -> None:
        self._mock_unmatched_website_signal(mocker)
        mocker.patch("polar.integrations.stripe.tasks.can_retry", return_value=False)

        with pytest.raises(UnknownAccountRiskEvaluation):
            await account_risk_signal(uuid.uuid4())


@pytest.mark.anyio
class TestPaymentIntentSucceeded:
    async def test_retry_payment_saves_payment_method_and_updates_subscription(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Subscription with existing payment method
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )

        old_payment_method = PaymentMethod(
            processor=PaymentProcessor.stripe,
            processor_id="pm_old",
            type="card",
            customer=customer,
        )
        await save_fixture(old_payment_method)

        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        subscription.payment_method = old_payment_method
        await save_fixture(subscription)

        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
        )

        payment_intent = build_stripe_payment_intent(
            payment_method_id="pm_new",
            customer_id=customer.stripe_customer_id,  # type: ignore
            order_id=str(order.id),
        )

        event_mock = mocker.MagicMock()
        event_mock.stripe_data.data.object = payment_intent

        context_mock = mocker.patch(
            "polar.integrations.stripe.tasks.external_event_service.handle_stripe"
        )
        context_mock.return_value.__aenter__ = AsyncMock(return_value=event_mock)
        context_mock.return_value.__aexit__ = AsyncMock(return_value=None)

        # Mock Stripe API calls
        mocker.patch(
            "polar.integrations.stripe.tasks.payment.resolve_order", return_value=order
        )

        stripe_payment_method = stripe_lib.PaymentMethod.construct_from(
            {
                "id": "pm_new",
                "object": "payment_method",
                "type": "card",
                "customer": customer.stripe_customer_id,
                "card": {
                    "brand": "visa",
                    "last4": "4242",
                    "exp_month": 12,
                    "exp_year": 2025,
                },
            },
            stripe_lib.api_key,
        )
        mocker.patch(
            "polar.integrations.stripe.service.stripe.get_payment_method",
            return_value=stripe_payment_method,
        )

        # When: Process webhook
        event_id = uuid.uuid4()
        await payment_intent_succeeded(event_id)

        # Then: Subscription payment method is updated in database
        subscription_repo = SubscriptionRepository.from_session(session)
        updated_subscription = await subscription_repo.get_by_id(
            subscription.id,
            options=(selectinload(subscription_repo.model.payment_method),),
        )
        assert updated_subscription is not None
        assert updated_subscription.payment_method is not None
        assert updated_subscription.payment_method.processor_id == "pm_new"

    async def test_retry_payment_one_time_product_does_not_save_payment_method(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: One-time product (no subscription)
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
        )

        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=None,
        )

        # Mock external services
        payment_intent = build_stripe_payment_intent(
            payment_method_id="pm_new",
            customer_id=customer.stripe_customer_id,  # type: ignore
            order_id=str(order.id),
        )

        event_mock = mocker.MagicMock()
        event_mock.stripe_data.data.object = payment_intent

        context_mock = mocker.patch(
            "polar.integrations.stripe.tasks.external_event_service.handle_stripe"
        )
        context_mock.return_value.__aenter__ = AsyncMock(return_value=event_mock)
        context_mock.return_value.__aexit__ = AsyncMock(return_value=None)

        mocker.patch(
            "polar.integrations.stripe.tasks.payment.resolve_order", return_value=order
        )

        subscription_service_mock = mocker.patch(
            "polar.integrations.stripe.tasks.subscription_service.update_payment_method_from_retry"
        )

        # When: Process webhook
        event_id = uuid.uuid4()
        await payment_intent_succeeded(event_id)

        # Then: Subscription service is not called (no recurring product)
        subscription_service_mock.assert_not_called()

    async def test_payment_intent_without_order_metadata_ignored(
        self,
        mocker: MockerFixture,
    ) -> None:
        # Given: PaymentIntent without order metadata (not a retry payment)
        payment_intent = build_stripe_payment_intent()

        event_mock = mocker.MagicMock()
        event_mock.stripe_data.data.object = payment_intent

        context_mock = mocker.patch(
            "polar.integrations.stripe.tasks.external_event_service.handle_stripe"
        )
        context_mock.return_value.__aenter__ = AsyncMock(return_value=event_mock)
        context_mock.return_value.__aexit__ = AsyncMock(return_value=None)

        payment_method_service_mock = mocker.patch(
            "polar.integrations.stripe.tasks.payment_method_service.upsert_from_stripe_payment_intent_for_order"
        )

        # When: Process webhook
        event_id = uuid.uuid4()
        await payment_intent_succeeded(event_id)

        # Then: Payment method service is not called (no retry metadata)
        payment_method_service_mock.assert_not_called()


def build_stripe_card_payment_method(
    *,
    payment_method_id: str = "pm_test",
    customer_id: str | None = None,
    brand: str = "visa",
    last4: str = "4242",
    exp_month: int = 12,
    exp_year: int = 2030,
) -> stripe_lib.PaymentMethod:
    return stripe_lib.PaymentMethod.construct_from(
        {
            "id": payment_method_id,
            "object": "payment_method",
            "type": "card",
            "customer": customer_id,
            "card": {
                "brand": brand,
                "last4": last4,
                "exp_month": exp_month,
                "exp_year": exp_year,
            },
        },
        stripe_lib.api_key,
    )


def patch_stripe_event(
    mocker: MockerFixture, stripe_object: stripe_lib.StripeObject
) -> None:
    event_mock = mocker.MagicMock()
    event_mock.stripe_data.data.object = stripe_object

    context_mock = mocker.patch(
        "polar.integrations.stripe.tasks.external_event_service.handle_stripe"
    )
    context_mock.return_value.__aenter__ = AsyncMock(return_value=event_mock)
    context_mock.return_value.__aexit__ = AsyncMock(return_value=None)


@pytest.mark.anyio
class TestPaymentMethodDetached:
    async def test_soft_deletes_matching_payment_method(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
    ) -> None:
        # Given: Customer with a stored payment method set as default
        payment_method = await create_payment_method(
            save_fixture,
            customer,
            processor_id="pm_detach_test",
            method_metadata={"brand": "visa", "last4": "4242"},
        )
        customer.default_payment_method = payment_method
        await save_fixture(customer)

        patch_stripe_event(
            mocker,
            build_stripe_card_payment_method(payment_method_id="pm_detach_test"),
        )
        # Stripe already detached on their side; our delete_payment_method call
        # would fail — swallow it.
        mocker.patch(
            "polar.payment_method.service.stripe_service.delete_payment_method",
            side_effect=stripe_lib.InvalidRequestError("already detached", param=None),
        )

        # When: Process webhook
        await payment_method_detached(uuid.uuid4())

        # Then: Payment method is soft-deleted and unlinked from the customer
        pm_repo = PaymentMethodRepository.from_session(session)
        stored = await pm_repo.get_all_by_processor_id(
            PaymentProcessor.stripe, "pm_detach_test"
        )
        assert len(stored) == 0

        customer_repo = CustomerRepository.from_session(session)
        refreshed_customer = await customer_repo.get_by_id(customer.id)
        assert refreshed_customer is not None
        assert refreshed_customer.default_payment_method_id is None

    async def test_unknown_payment_method_is_noop(
        self,
        mocker: MockerFixture,
    ) -> None:
        # Given: Webhook for a payment method we don't have on file
        patch_stripe_event(
            mocker,
            build_stripe_card_payment_method(payment_method_id="pm_unknown"),
        )
        delete_mock = mocker.patch(
            "polar.integrations.stripe.tasks.payment_method_service.delete"
        )

        # When: Process webhook
        await payment_method_detached(uuid.uuid4())

        # Then: The service is not invoked
        delete_mock.assert_not_called()


@pytest.mark.anyio
class TestPaymentMethodAutomaticallyUpdated:
    async def test_updates_matching_payment_method(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
    ) -> None:
        await create_payment_method(
            save_fixture,
            customer,
            processor_id="pm_update_test",
            method_metadata={
                "brand": "visa",
                "last4": "4242",
                "exp_month": 12,
                "exp_year": 2026,
            },
        )

        patch_stripe_event(
            mocker,
            build_stripe_card_payment_method(
                payment_method_id="pm_update_test",
                customer_id="cus_test",
                brand="mastercard",
                last4="9999",
                exp_month=6,
                exp_year=2032,
            ),
        )

        await payment_method_automatically_updated(uuid.uuid4())

        repository = PaymentMethodRepository.from_session(session)
        payment_methods = await repository.get_all_by_processor_id(
            PaymentProcessor.stripe, "pm_update_test"
        )
        assert len(payment_methods) == 1
        payment_method = payment_methods[0]
        assert payment_method is not None
        assert payment_method.method_metadata == {
            "brand": "mastercard",
            "last4": "9999",
            "exp_month": 6,
            "exp_year": 2032,
        }

    async def test_unknown_payment_method_is_noop(
        self,
        mocker: MockerFixture,
    ) -> None:
        patch_stripe_event(
            mocker,
            build_stripe_card_payment_method(payment_method_id="pm_unknown"),
        )
        upsert_mock = mocker.patch(
            "polar.integrations.stripe.tasks.payment_method_service.upsert_from_stripe"
        )

        await payment_method_automatically_updated(uuid.uuid4())

        upsert_mock.assert_not_called()


@pytest.mark.anyio
class TestSharedPaymentGrantedTokenDeactivated:
    @pytest.mark.parametrize(
        ("deactivated_reason", "ended_at", "notified"),
        [
            pytest.param("revoked", None, True, id="revoked"),
            pytest.param("expired", None, True, id="expired"),
            pytest.param("consumed", None, True, id="consumed"),
            pytest.param("resolved", None, False, id="resolved"),
            pytest.param(
                "revoked",
                datetime(2026, 12, 1, tzinfo=UTC),
                False,
                id="ended_subscription",
            ),
        ],
    )
    async def test_notifies_agent(
        self,
        deactivated_reason: str,
        ended_at: datetime | None,
        notified: bool,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        endpoint = WebhookEndpoint(
            url="https://agent.example.com/polar/spt",
            format=WebhookFormat.mcp,
            organization=organization,
            events=[WebhookEventType("subscription.shared_payment_token_required")],
            **await webhook_endpoint_secret("foobar"),
        )
        await save_fixture(endpoint)
        payment_method = await create_payment_method(
            save_fixture,
            customer,
            processor_id="spt_123",
            type=SHARED_PAYMENT_TOKEN_TYPE,
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            payment_method=payment_method,
            ended_at=ended_at,
        )
        patch_stripe_event(
            mocker,
            stripe_lib.StripeObject.construct_from(
                {
                    "id": "spt_123",
                    "object": "shared_payment.granted_token",
                    "deactivated_at": 1796208828,
                    "deactivated_reason": deactivated_reason,
                    "shared_metadata": {
                        "polar_callback_url": "https://agent.example.com/polar/spt",
                        "polar_callback_secret": "whsec_" + "a" * 32,
                    },
                },
                None,
            ),
        )

        task = dramatiq.get_broker().get_actor(
            "stripe.webhook.shared_payment.granted_token.deactivated"
        )
        await task(uuid.uuid4())

        events = list(
            (
                await session.execute(
                    select(WebhookEvent).where(
                        WebhookEvent.webhook_endpoint_id == endpoint.id
                    )
                )
            ).scalars()
        )
        if not notified:
            assert events == []
            return
        [event] = events
        assert event.payload is not None
        assert json.loads(event.payload)["data"] == {
            "subscription_id": str(subscription.id),
            "order_id": None,
            "shared_payment_token_id": "spt_123",
            "reason": deactivated_reason,
        }
