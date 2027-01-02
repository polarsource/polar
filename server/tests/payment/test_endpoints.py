import uuid
from typing import Any

import pytest
from httpx2 import AsyncClient

from polar.auth.scope import Scope
from polar.models import Customer, Organization, Payment, Product, UserOrganization
from polar.models.payment import PaymentStatus, PaymentTrigger
from polar.payment.repository import PaymentRepository
from polar.postgres import AsyncSession
from polar.version import V2027_01
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_checkout, create_order, create_payment

RULE_STRIPE_MESSAGE = "One of your rules blocked this payment."
RULE_MESSAGE = "Polar blocked this payment because of suspicious activity."
BANK_BLOCK_STRIPE_MESSAGE = (
    "You previously attempted to charge this card. When the customer's bank declined "
    "that payment, it directed Stripe to block future attempts."
)
BANK_BLOCK_MESSAGE = (
    "The customer's bank asked to block further attempts on this card "
    "when it declined an earlier payment."
)


@pytest.fixture
async def payment_organization_second(
    save_fixture: SaveFixture, organization_second: Organization
) -> Payment:
    return await create_payment(save_fixture, organization_second)


@pytest.mark.anyio
class TestListPayments:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/payments/")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_does_not_see_other_organization_payments(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        payment_organization_second: Payment,
    ) -> None:
        response = await client.get("/v1/payments/")

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 0

    @pytest.mark.auth
    async def test_filter_by_customer_id(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        order_second = await create_order(save_fixture, customer=customer_second)
        payment = await create_payment(save_fixture, organization, order=order)
        await create_payment(save_fixture, organization, order=order_second)

        response = await client.get(
            "/v1/payments/", params={"customer_id": str(customer.id)}
        )

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 1
        assert json["items"][0]["id"] == str(payment.id)

    @pytest.mark.auth
    async def test_filter_by_customer_id_includes_checkout_payments_without_order(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture, products=[product], customer=customer
        )
        failed_checkout_payment = await create_payment(
            save_fixture, organization, checkout=checkout, order=None
        )

        response = await client.get(
            "/v1/payments/", params={"customer_id": str(customer.id)}
        )

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 1
        assert json["items"][0]["id"] == str(failed_checkout_payment.id)

    @pytest.mark.auth
    async def test_overrides_misleading_decline_messages(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        for decline_reason, decline_message in (
            ("rule", RULE_STRIPE_MESSAGE),
            ("previously_declined_do_not_retry", BANK_BLOCK_STRIPE_MESSAGE),
        ):
            await create_payment(
                save_fixture,
                organization,
                status=PaymentStatus.failed,
                method_metadata={"brand": "visa", "last4": "4242"},
                decline_reason=decline_reason,
                decline_message=decline_message,
            )

        response = await client.get("/v1/payments/")

        assert response.status_code == 200
        assert {
            item["decline_reason"]: item["decline_message"]
            for item in response.json()["items"]
        } == {
            "rule": RULE_MESSAGE,
            "previously_declined_do_not_retry": BANK_BLOCK_MESSAGE,
        }


@pytest.mark.anyio
class TestGetPayment:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get(f"/v1/payments/{uuid.uuid4()}")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_payment(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        payment_organization_second: Payment,
    ) -> None:
        response = await client.get(f"/v1/payments/{payment_organization_second.id}")

        assert response.status_code == 404

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.payments_read}),
    )
    async def test_trigger(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        payment = await create_payment(
            save_fixture,
            organization,
            order=order,
            trigger=PaymentTrigger.retry_dunning,
        )

        response = await client.get(f"/v1/payments/{payment.id}")

        assert response.status_code == 200
        assert response.json()["trigger"] == PaymentTrigger.retry_dunning

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.payments_read}),
    )
    @pytest.mark.api_version(V2027_01)
    @pytest.mark.parametrize(
        ("stored_wallet", "expected_wallet"),
        [
            ({"wallet": {"type": "apple_pay", "apple_pay": {}}}, "apple_pay"),
            ({"wallet": None}, None),
            ({}, None),
        ],
    )
    async def test_card_wallet(
        self,
        stored_wallet: dict[str, Any],
        expected_wallet: str | None,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        payment = await create_payment(
            save_fixture,
            organization,
            method_metadata={"brand": "visa", "last4": "4242", **stored_wallet},
        )

        response = await client.get(f"/v1/payments/{payment.id}")

        assert response.status_code == 200
        assert response.json()["method_metadata"] == {
            "brand": "visa",
            "last4": "4242",
            "wallet": expected_wallet,
        }

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.payments_read}),
    )
    @pytest.mark.parametrize(
        ("decline_reason", "stored_message", "expected_message"),
        [
            pytest.param("rule", RULE_STRIPE_MESSAGE, RULE_MESSAGE, id="radar rule"),
            pytest.param(
                "previously_declined_do_not_retry",
                BANK_BLOCK_STRIPE_MESSAGE,
                BANK_BLOCK_MESSAGE,
                id="bank block",
            ),
            pytest.param(
                "previously_declined_do_not_retry",
                "Stripe blocked this payment.",
                "Stripe blocked this payment.",
                id="stripe retry block",
            ),
            pytest.param(
                "insufficient_funds",
                "Your card has insufficient funds.",
                "Your card has insufficient funds.",
                id="ordinary decline",
            ),
            pytest.param("do_not_honor", None, None, id="no message"),
        ],
    )
    async def test_decline_message(
        self,
        decline_reason: str,
        stored_message: str | None,
        expected_message: str | None,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        payment = await create_payment(
            save_fixture,
            organization,
            status=PaymentStatus.failed,
            decline_reason=decline_reason,
            decline_message=stored_message,
        )

        response = await client.get(f"/v1/payments/{payment.id}")

        assert response.status_code == 200
        json = response.json()
        assert json["decline_reason"] == decline_reason
        assert json["decline_message"] == expected_message

        stored_payment = await PaymentRepository.from_session(session).get_by_id(
            payment.id
        )
        assert stored_payment is not None
        assert stored_payment.decline_message == stored_message
