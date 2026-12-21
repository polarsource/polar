from unittest.mock import MagicMock

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.customer_email_update.service import TOKEN_PREFIX
from polar.integrations.stripe.service import StripeService
from polar.kit.address import Address, CountryAlpha2
from polar.kit.crypto import generate_token_hash_pair
from polar.kit.versioning import APIVersion
from polar.models import Customer, Organization, PaymentMethod, Product
from polar.models.customer import (
    CustomerOAuthAccount,
    CustomerOAuthPlatform,
    CustomerType,
)
from polar.models.customer_email_verification import CustomerEmailVerification
from polar.models.payment_method import SHARED_PAYMENT_TOKEN_TYPE
from polar.models.subscription import SubscriptionStatus
from polar.postgres import AsyncSession
from polar.tax.tax_id import TaxIDFormat
from polar.version import V2026_04, V2026_10, V2027_01
from tests.fixtures.auth import (
    CUSTOMER_AUTH_SUBJECT,
    MEMBER_AUTH_SUBJECT,
    MEMBER_BILLING_MANAGER_AUTH_SUBJECT,
    MEMBER_OWNER_AUTH_SUBJECT,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_customer,
    create_payment_method,
    create_subscription,
)


@pytest.mark.anyio
class TestGetCustomer:
    @pytest.fixture
    async def billing_customer(
        self,
        customer: Customer,
        payment_method: PaymentMethod,
        save_fixture: SaveFixture,
    ) -> Customer:
        customer.type = CustomerType.team
        customer.locale = "fr"
        customer.email = "billing@example.com"
        customer.email_verified = True
        customer.billing_name = "Billing contact"
        customer.billing_address = Address(country=CountryAlpha2("FR"))
        customer.tax_id = ("FR61954506077", TaxIDFormat.eu_vat)
        customer.default_payment_method = payment_method
        await customer.set_oauth_account(
            CustomerOAuthAccount(account_id="123", account_username="billing"),
            CustomerOAuthPlatform.github,
        )
        await save_fixture(customer)
        return customer

    @pytest.mark.auth(MEMBER_AUTH_SUBJECT)
    @pytest.mark.api_version(V2026_04, V2026_10)
    async def test_regular_member_gets_limited_profile(
        self, client: AsyncClient, billing_customer: Customer
    ) -> None:
        response = await client.get("/v1/customer-portal/customers/me")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(billing_customer.id)
        assert data["type"] == "team"
        assert data["locale"] == "fr"
        assert data["email"] is None
        assert data["email_verified"] is False
        assert data["name"] is None
        assert data["billing_name"] is None
        assert data["billing_address"] is None
        assert data["tax_id"] is None
        assert data["default_payment_method_id"] is None
        assert data["oauth_accounts"] == {}

    @pytest.mark.auth(MEMBER_AUTH_SUBJECT)
    @pytest.mark.api_version(V2027_01)
    async def test_regular_member_forbidden(self, client: AsyncClient) -> None:
        response = await client.get("/v1/customer-portal/customers/me")

        assert response.status_code == 403

    @pytest.mark.api_version(V2026_04, V2026_10, V2027_01)
    @pytest.mark.auth(
        CUSTOMER_AUTH_SUBJECT,
        MEMBER_OWNER_AUTH_SUBJECT,
        MEMBER_BILLING_MANAGER_AUTH_SUBJECT,
    )
    async def test_billing_access(
        self,
        client: AsyncClient,
        billing_customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        response = await client.get("/v1/customer-portal/customers/me")

        assert response.status_code == 200
        data = response.json()
        assert data["email"] == "billing@example.com"
        assert data["email_verified"] is True
        assert data["name"] == billing_customer.name
        assert data["billing_name"] == "Billing contact"
        assert data["billing_address"]["country"] == "FR"
        assert data["tax_id"] == ["FR61954506077", "eu_vat"]
        assert data["default_payment_method_id"] == str(payment_method.id)
        assert data["oauth_accounts"]["github:123"]["account_username"] == "billing"


@pytest.mark.anyio
class TestExport:
    @pytest.mark.auth(MEMBER_AUTH_SUBJECT)
    async def test_regular_member_forbidden(self, client: AsyncClient) -> None:
        response = await client.get("/v1/customer-portal/customers/me/export")
        assert response.status_code == 403

    @pytest.mark.auth(
        CUSTOMER_AUTH_SUBJECT,
        MEMBER_OWNER_AUTH_SUBJECT,
        MEMBER_BILLING_MANAGER_AUTH_SUBJECT,
    )
    async def test_billing_access(
        self, client: AsyncClient, customer: Customer
    ) -> None:
        response = await client.get("/v1/customer-portal/customers/me/export")
        assert response.status_code == 200
        assert response.json()["customer"]["id"] == str(customer.id)


@pytest.mark.anyio
class TestGetEmbedPolicy:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/customer-portal/customers/me/embed-policy")
        assert response.status_code == 401

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT, MEMBER_AUTH_SUBJECT)
    async def test_configured(
        self,
        client: AsyncClient,
        organization: Organization,
        save_fixture: SaveFixture,
    ) -> None:
        organization.embed_hosts = ["example.com", "*.shop.example.com"]
        await save_fixture(organization)

        response = await client.get("/v1/customer-portal/customers/me/embed-policy")

        assert response.status_code == 200
        assert response.json()["frame_ancestors"] == [
            "https://example.com",
            "https://*.shop.example.com",
        ]

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_not_configured(
        self,
        client: AsyncClient,
        organization: Organization,
        save_fixture: SaveFixture,
    ) -> None:
        await save_fixture(organization)

        response = await client.get("/v1/customer-portal/customers/me/embed-policy")

        assert response.status_code == 200
        assert response.json()["frame_ancestors"] == ["'none'"]

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT, MEMBER_AUTH_SUBJECT)
    @pytest.mark.parametrize(
        ("embed_hosts", "embed_origin", "expected"),
        [
            (["*.example.com"], "https://shop.example.com", "https://shop.example.com"),
            (["*.example.com"], "https://example.com", None),
            (
                ["192.168.1.43:5500"],
                "http://192.168.1.43:5500",
                "http://192.168.1.43:5500",
            ),
            (["example.com"], "http://example.com", None),
            ([], "https://example.com", None),
        ],
    )
    async def test_embed_origin(
        self,
        embed_hosts: list[str],
        embed_origin: str,
        expected: str | None,
        client: AsyncClient,
        organization: Organization,
        save_fixture: SaveFixture,
    ) -> None:
        organization.embed_hosts = embed_hosts
        await save_fixture(organization)

        response = await client.get(
            "/v1/customer-portal/customers/me/embed-policy",
            params={"embed_origin": embed_origin},
        )

        assert response.status_code == 200
        assert response.json()["embed_origin"] == expected


@pytest.fixture(autouse=True)
def stripe_service_mock(mocker: MockerFixture) -> MagicMock:
    mock = MagicMock(spec=StripeService)
    mocker.patch("polar.payment_method.service.stripe_service", new=mock)
    mocker.patch("polar.customer_email_update.service.stripe_service", new=mock)
    mocker.patch("polar.customer_portal.service.customer.stripe_service", new=mock)
    return mock


@pytest.fixture
async def organization_allow_email_change(
    save_fixture: SaveFixture, organization: Organization
) -> Organization:
    organization.customer_portal_settings = {
        **organization.customer_portal_settings,
        "customer": {"allow_email_change": True},
    }
    await save_fixture(organization)
    return organization


@pytest.mark.anyio
class TestSharedPaymentToken:
    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_not_listed(
        self, client: AsyncClient, save_fixture: SaveFixture, customer: Customer
    ) -> None:
        await create_payment_method(
            save_fixture,
            customer,
            processor_id="spt_123",
            type=SHARED_PAYMENT_TOKEN_TYPE,
        )

        response = await client.get("/v1/customer-portal/customers/me/payment-methods")

        assert response.status_code == 200
        assert response.json()["pagination"]["total_count"] == 0

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_not_deletable(
        self, client: AsyncClient, save_fixture: SaveFixture, customer: Customer
    ) -> None:
        payment_method = await create_payment_method(
            save_fixture,
            customer,
            processor_id="spt_123",
            type=SHARED_PAYMENT_TOKEN_TYPE,
        )

        response = await client.delete(
            f"/v1/customer-portal/customers/me/payment-methods/{payment_method.id}"
        )

        assert response.status_code == 404


@pytest.mark.anyio
class TestDeletePaymentMethod:
    async def test_anonymous(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
    ) -> None:
        payment_method = await create_payment_method(save_fixture, customer)
        response = await client.delete(
            f"/v1/customer-portal/customers/me/payment-methods/{payment_method.id}"
        )
        assert response.status_code == 401

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_delete_payment_method_not_found(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
    ) -> None:
        # Try to delete a non-existent payment method with a valid UUID
        import uuid

        fake_id = str(uuid.uuid4())
        response = await client.delete(
            f"/v1/customer-portal/customers/me/payment-methods/{fake_id}"
        )
        assert response.status_code == 404

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_delete_payment_method_success(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
    ) -> None:
        # Create a payment method with no subscriptions
        payment_method = await create_payment_method(save_fixture, customer)

        response = await client.delete(
            f"/v1/customer-portal/customers/me/payment-methods/{payment_method.id}"
        )
        assert response.status_code == 204

        # Verify payment method is soft deleted
        await session.refresh(payment_method)
        assert payment_method.deleted_at is not None

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_delete_payment_method_with_active_subscription_and_alternative_succeeds(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        # Create two payment methods for the same customer
        payment_method_1 = await create_payment_method(save_fixture, customer)
        payment_method_2 = await create_payment_method(save_fixture, customer)

        # Create an active subscription using the first payment method
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        subscription.payment_method = payment_method_1
        await save_fixture(subscription)

        response = await client.delete(
            f"/v1/customer-portal/customers/me/payment-methods/{payment_method_1.id}"
        )
        assert response.status_code == 204

        # Verify payment method is soft deleted
        await session.refresh(payment_method_1)
        assert payment_method_1.deleted_at is not None

        # Verify subscription is reassigned to the alternative payment method
        await session.refresh(subscription)
        assert subscription.payment_method_id == payment_method_2.id

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_delete_payment_method_with_active_subscription_fails(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        # Create a payment method
        payment_method = await create_payment_method(save_fixture, customer)

        # Create an active subscription using this payment method
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        subscription.payment_method = payment_method
        await save_fixture(subscription)

        response = await client.delete(
            f"/v1/customer-portal/customers/me/payment-methods/{payment_method.id}"
        )
        assert response.status_code == 400

        # Verify payment method is NOT deleted
        await session.refresh(payment_method)
        assert payment_method.deleted_at is None

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_delete_payment_method_with_canceled_subscription_succeeds(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        # Create a payment method
        payment_method = await create_payment_method(save_fixture, customer)

        # Create a canceled subscription using this payment method
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.canceled,
        )
        subscription.payment_method = payment_method
        await save_fixture(subscription)

        response = await client.delete(
            f"/v1/customer-portal/customers/me/payment-methods/{payment_method.id}"
        )
        assert response.status_code == 204

        # Verify payment method is soft deleted
        await session.refresh(payment_method)
        assert payment_method.deleted_at is not None

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_delete_payment_method_with_subscription_ending_at_period_end_succeeds(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        # Create a payment method
        payment_method = await create_payment_method(save_fixture, customer)

        # Create a subscription set to cancel at period end using this payment method
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
            cancel_at_period_end=True,
        )
        subscription.payment_method = payment_method
        await save_fixture(subscription)

        response = await client.delete(
            f"/v1/customer-portal/customers/me/payment-methods/{payment_method.id}"
        )
        assert response.status_code == 204

        # Verify payment method is soft deleted
        await session.refresh(payment_method)
        assert payment_method.deleted_at is not None


@pytest.mark.anyio
class TestUpdateDefaultPaymentMethod:
    async def test_anonymous(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        customer: Customer,
    ) -> None:
        payment_method = await create_payment_method(save_fixture, customer)
        response = await client.patch(
            "/v1/customer-portal/customers/me",
            json={"default_payment_method_id": str(payment_method.id)},
        )
        assert response.status_code == 401

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_payment_method_not_found(
        self,
        client: AsyncClient,
    ) -> None:
        import uuid

        response = await client.patch(
            "/v1/customer-portal/customers/me",
            json={"default_payment_method_id": str(uuid.uuid4())},
        )
        assert response.status_code == 422

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_payment_method_not_owned_by_customer(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        other_customer = await create_customer(
            save_fixture,
            organization=organization,
            email="other@example.com",
            stripe_customer_id="STRIPE_OTHER_CUSTOMER_ID",
        )
        other_payment_method = await create_payment_method(save_fixture, other_customer)

        response = await client.patch(
            "/v1/customer-portal/customers/me",
            json={"default_payment_method_id": str(other_payment_method.id)},
        )
        assert response.status_code == 422

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_shared_payment_token(
        self, client: AsyncClient, save_fixture: SaveFixture, customer: Customer
    ) -> None:
        payment_method = await create_payment_method(
            save_fixture,
            customer,
            processor_id="spt_123",
            type=SHARED_PAYMENT_TOKEN_TYPE,
        )

        response = await client.patch(
            "/v1/customer-portal/customers/me",
            json={"default_payment_method_id": str(payment_method.id)},
        )

        assert response.status_code == 422

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    @pytest.mark.api_version(V2026_04, V2026_10, V2027_01)
    async def test_null_default_payment_method_id(
        self,
        client: AsyncClient,
        api_version: APIVersion,
    ) -> None:
        response = await client.patch(
            "/v1/customer-portal/customers/me",
            json={"default_payment_method_id": None},
        )
        assert response.status_code == (422 if api_version == V2027_01 else 200)

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_success(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        stripe_service_mock: MagicMock,
    ) -> None:
        payment_method = await create_payment_method(save_fixture, customer)

        response = await client.patch(
            "/v1/customer-portal/customers/me",
            json={"default_payment_method_id": str(payment_method.id)},
        )
        assert response.status_code == 200

        body = response.json()
        assert body["default_payment_method_id"] == str(payment_method.id)

        await session.refresh(customer)
        assert customer.default_payment_method_id == payment_method.id

        stripe_service_mock.update_customer.assert_awaited_once()
        call_kwargs = stripe_service_mock.update_customer.await_args.kwargs
        assert "invoice_settings" not in call_kwargs


@pytest.mark.anyio
class TestUpdateCustomerTaxId:
    """E2E HTTP verification of tax_id clearing via the customer portal API."""

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_clear_tax_id_with_empty_string(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        stripe_service_mock: MagicMock,
    ) -> None:
        """Procedure 5 (G1 + G12): clearing tax_id is not synced to Stripe."""
        # Set a tax_id + billing_address directly on the authenticated customer.
        customer.billing_address = Address(country=CountryAlpha2("FR"))
        customer.tax_id = ("FR61954506077", TaxIDFormat.eu_vat)
        await save_fixture(customer)

        response = await client.patch(
            "/v1/customer-portal/customers/me",
            json={"tax_id": ""},
        )
        assert response.status_code == 200, response.text
        assert response.json()["tax_id"] is None

        stripe_service_mock.update_customer.assert_awaited_once()
        call_kwargs = stripe_service_mock.update_customer.await_args.kwargs
        assert "tax_id" not in call_kwargs
        assert "address" not in call_kwargs

        await session.refresh(customer)
        assert customer.tax_id is None


async def _create_verification(
    save_fixture: SaveFixture,
    customer: Customer,
    email: str = "new@example.com",
) -> tuple[CustomerEmailVerification, str]:
    token, token_hash = generate_token_hash_pair(prefix=TOKEN_PREFIX)
    record = CustomerEmailVerification(
        email=email,
        token_hash=token_hash,
        customer_id=customer.id,
        organization_id=customer.organization_id,
    )
    await save_fixture(record)
    return record, token


@pytest.mark.anyio
class TestRequestEmailUpdate:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/customer-portal/customers/me/email-update/request",
            json={"email": "new@example.com"},
        )
        assert response.status_code == 401

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_not_allowed(
        self,
        client: AsyncClient,
        customer: Customer,
    ) -> None:
        response = await client.post(
            "/v1/customer-portal/customers/me/email-update/request",
            json={"email": "brand-new@example.com"},
        )
        assert response.status_code == 403

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_request_email_update(
        self,
        client: AsyncClient,
        mocker: MockerFixture,
        customer: Customer,
        organization_allow_email_change: Organization,
    ) -> None:
        mocker.patch("polar.customer_email_update.service.enqueue_email_template")
        response = await client.post(
            "/v1/customer-portal/customers/me/email-update/request",
            json={"email": "brand-new@example.com"},
        )
        assert response.status_code == 202

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_same_email(
        self,
        client: AsyncClient,
        customer: Customer,
        organization_allow_email_change: Organization,
    ) -> None:
        response = await client.post(
            "/v1/customer-portal/customers/me/email-update/request",
            json={"email": customer.email},
        )
        assert response.status_code == 422


@pytest.mark.anyio
class TestCheckEmailUpdate:
    async def test_valid_token(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        customer: Customer,
    ) -> None:
        _record, token = await _create_verification(save_fixture, customer)
        response = await client.get(
            "/v1/customer-portal/customers/me/email-update/check",
            params={"token": token},
        )
        assert response.status_code == 204

    async def test_invalid_token(self, client: AsyncClient) -> None:
        response = await client.get(
            "/v1/customer-portal/customers/me/email-update/check",
            params={"token": "polar_cev_bogus"},
        )
        assert response.status_code == 401


@pytest.mark.anyio
class TestVerifyEmailUpdate:
    async def test_invalid_token(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/customer-portal/customers/me/email-update/verify",
            json={"token": "polar_cev_bogus"},
        )
        assert response.status_code == 401

    @pytest.mark.keep_session_state
    async def test_verify_success(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        mocker: MockerFixture,
    ) -> None:
        mocker.patch("polar.customer_email_update.service.enqueue_email_template")
        _record, token = await _create_verification(
            save_fixture, customer, "verified@example.com"
        )
        response = await client.post(
            "/v1/customer-portal/customers/me/email-update/verify",
            json={"token": token},
        )
        assert response.status_code == 200
        data = response.json()
        assert "token" in data
        assert len(data["token"]) > 0

    @pytest.mark.keep_session_state
    async def test_verify_email_taken(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        mocker: MockerFixture,
    ) -> None:
        mocker.patch("polar.customer_email_update.service.enqueue_email_template")
        # Create another customer with the target email
        await create_customer(
            save_fixture,
            organization=organization,
            email="taken@example.com",
            stripe_customer_id="STRIPE_OTHER",
        )

        _record, token = await _create_verification(
            save_fixture, customer, "taken@example.com"
        )
        response = await client.post(
            "/v1/customer-portal/customers/me/email-update/verify",
            json={"token": token},
        )
        assert response.status_code == 422
