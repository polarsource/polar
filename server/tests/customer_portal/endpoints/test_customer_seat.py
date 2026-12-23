import uuid
from unittest.mock import MagicMock

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture
from sqlalchemy.orm import attributes

from polar.enums import SubscriptionRecurringInterval
from polar.kit.crypto import get_token_hash
from polar.models import Customer, CustomerSeat, Organization, Product, Subscription
from polar.postgres import AsyncSession
from tests.fixtures.auth import (
    CUSTOMER_AUTH_SUBJECT,
    MEMBER_AUTH_SUBJECT,
    MEMBER_BILLING_MANAGER_AUTH_SUBJECT,
    MEMBER_OWNER_AUTH_SUBJECT,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_customer_seat,
    create_order_with_seats,
    create_product,
    create_subscription_with_seats,
)


@pytest.fixture(autouse=True)
def email_sender_mock(mocker: MockerFixture) -> MagicMock:
    mock = MagicMock()
    mocker.patch("polar.customer_seat.service.send_seat_invitation_email", new=mock)
    return mock


@pytest.mark.anyio
class TestListSeats:
    @pytest.fixture(params=["subscription", "order"])
    async def seat_list_params(
        self,
        request: pytest.FixtureRequest,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> dict[str, str]:
        recurring = request.param == "subscription"
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month
            if recurring
            else None,
            prices=[("seat", 1000, "usd")],
        )
        if recurring:
            subscription = await create_subscription_with_seats(
                save_fixture, product=product, customer=customer
            )
            await create_customer_seat(
                save_fixture, subscription=subscription, email="invitee@example.com"
            )
            return {"subscription_id": str(subscription.id)}

        order = await create_order_with_seats(
            save_fixture, product=product, customer=customer
        )
        await create_customer_seat(
            save_fixture, order=order, email="invitee@example.com"
        )
        return {"order_id": str(order.id)}

    @pytest.mark.auth(MEMBER_AUTH_SUBJECT)
    async def test_regular_member_forbidden(
        self, client: AsyncClient, seat_list_params: dict[str, str]
    ) -> None:
        response = await client.get(
            "/v1/customer-portal/seats", params=seat_list_params
        )

        assert response.status_code == 403

    @pytest.mark.auth(
        CUSTOMER_AUTH_SUBJECT,
        MEMBER_OWNER_AUTH_SUBJECT,
        MEMBER_BILLING_MANAGER_AUTH_SUBJECT,
    )
    async def test_billing_access(
        self, client: AsyncClient, seat_list_params: dict[str, str]
    ) -> None:
        response = await client.get(
            "/v1/customer-portal/seats", params=seat_list_params
        )

        assert response.status_code == 200
        assert response.json()["seats"][0]["customer_email"] == "invitee@example.com"

    async def test_anonymous(
        self, client: AsyncClient, subscription: Subscription
    ) -> None:
        response = await client.get(
            "/v1/customer-portal/seats",
            params={"subscription_id": str(subscription.id)},
        )
        assert response.status_code == 401

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_not_customer_subscription(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer_second: Customer,
    ) -> None:
        # Create a seat-based product
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        # Create subscription for a different customer
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer_second,
            seats=5,
        )

        response = await client.get(
            "/v1/customer-portal/seats",
            params={"subscription_id": str(subscription.id)},
        )
        assert response.status_code == 404

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_valid(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        # Create a seat-based product
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        # Create subscription
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        response = await client.get(
            "/v1/customer-portal/seats",
            params={"subscription_id": str(subscription.id)},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["total_seats"] == 5
        assert data["available_seats"] == 5
        assert len(data["seats"]) == 0


@pytest.mark.anyio
class TestAssignSeat:
    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT, MEMBER_BILLING_MANAGER_AUTH_SUBJECT)
    @pytest.mark.parametrize("identifier", ["customer_id", "external_customer_id"])
    async def test_other_customer_not_found(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        product_recurring_seat_based: Product,
        customer: Customer,
        customer_external_id: Customer,
        identifier: str,
        email_sender_mock: MagicMock,
    ) -> None:
        subscription = await create_subscription_with_seats(
            save_fixture, product=product_recurring_seat_based, customer=customer
        )
        value = (
            str(customer_external_id.id)
            if identifier == "customer_id"
            else customer_external_id.external_id
        )

        response = await client.post(
            "/v1/customer-portal/seats",
            json={"subscription_id": str(subscription.id), identifier: value},
        )

        assert response.status_code == 404
        email_sender_mock.assert_not_called()

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.parametrize("identifier", ["customer_id", "external_customer_id"])
    async def test_own_customer_identifier(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        product_recurring_seat_based: Product,
        customer: Customer,
        identifier: str,
    ) -> None:
        customer.external_id = "billing-customer"
        subscription = await create_subscription_with_seats(
            save_fixture, product=product_recurring_seat_based, customer=customer
        )
        value = (
            str(customer.id) if identifier == "customer_id" else customer.external_id
        )

        response = await client.post(
            "/v1/customer-portal/seats",
            json={"subscription_id": str(subscription.id), identifier: value},
        )

        assert response.status_code == 200
        assert response.json()["customer_email"] == customer.email

    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/customer-portal/seats",
            json={
                "subscription_id": str(uuid.uuid4()),
                "email": "test@example.com",
            },
        )
        assert response.status_code == 401

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_not_customer_subscription(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer_second: Customer,
    ) -> None:
        # Create a seat-based product
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        # Create subscription for a different customer
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer_second,
            seats=5,
        )

        response = await client.post(
            "/v1/customer-portal/seats",
            json={
                "subscription_id": str(subscription.id),
                "email": "test@example.com",
            },
        )
        assert response.status_code == 404

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_valid(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        # Create a seat-based product
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        # Create subscription
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        # Create a customer to assign the seat to
        new_customer = Customer(
            email="newuser@example.com",
            organization_id=organization.id,
        )
        await save_fixture(new_customer)

        response = await client.post(
            "/v1/customer-portal/seats",
            json={
                "subscription_id": str(subscription.id),
                "email": "newuser@example.com",
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert data["customer_email"] == "newuser@example.com"
        assert data["status"] == "pending"
        assert data["subscription_id"] == str(subscription.id)

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_valid_with_checkout_id(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        from tests.fixtures.random_objects import create_checkout

        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        await session.refresh(product, ["prices"])
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            price=product.prices[0],
            subscription=subscription,
            seats=5,
        )

        subscription.checkout_id = checkout.id
        await save_fixture(subscription)

        response = await client.post(
            "/v1/customer-portal/seats",
            json={
                "checkout_id": str(checkout.id),
                "email": "teammate@example.com",
            },
        )
        assert response.status_code == 200, response.json()
        data = response.json()
        assert data["customer_email"] == "teammate@example.com"
        assert data["status"] == "pending"
        assert data["subscription_id"] == str(subscription.id)

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_valid_with_member_model_enabled(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        organization.feature_settings["member_model_enabled"] = True
        attributes.flag_modified(organization, "feature_settings")
        await save_fixture(organization)

        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        response = await client.post(
            "/v1/customer-portal/seats",
            json={
                "subscription_id": str(subscription.id),
                "email": "teammate@example.com",
                "external_member_id": "ext-member-1",
            },
        )
        assert response.status_code == 200, response.json()
        data = response.json()
        assert data["email"] == "teammate@example.com"
        assert data["member_id"] is not None
        assert data["member"] is not None
        assert data["member"]["email"] == "teammate@example.com"
        assert data["member"]["external_id"] == "ext-member-1"

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_checkout_id_not_customer(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer_second: Customer,
        session: AsyncSession,
    ) -> None:
        from tests.fixtures.random_objects import create_checkout

        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer_second,
            seats=5,
        )

        await session.refresh(product, ["prices"])
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            price=product.prices[0],
            subscription=subscription,
            seats=5,
        )

        subscription.checkout_id = checkout.id
        await save_fixture(subscription)

        response = await client.post(
            "/v1/customer-portal/seats",
            json={
                "checkout_id": str(checkout.id),
                "email": "teammate@example.com",
            },
        )
        assert response.status_code == 404


@pytest.mark.anyio
class TestRevokeSeat:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.delete(
            f"/v1/customer-portal/seats/{uuid.uuid4()}",
        )
        assert response.status_code == 401

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_not_customer_seat(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        # Create a seat-based product
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        # Create subscription for different customer
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer_second,
            seats=5,
        )

        # Create a seat
        seat = CustomerSeat(
            subscription=subscription,
            customer=customer_second,
            status="pending",
        )
        await save_fixture(seat)

        response = await client.delete(
            f"/v1/customer-portal/seats/{seat.id}",
        )
        assert response.status_code == 404

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_valid(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        # Create a seat-based product
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        # Create subscription
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        # Create a seat
        seat = CustomerSeat(
            subscription=subscription,
            customer=customer,
            status="pending",
        )
        await save_fixture(seat)

        response = await client.delete(
            f"/v1/customer-portal/seats/{seat.id}",
        )
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(seat.id)
        assert data["status"] == "revoked"


@pytest.mark.anyio
class TestResendInvitation:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post(
            f"/v1/customer-portal/seats/{uuid.uuid4()}/resend",
        )
        assert response.status_code == 401

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_not_customer_seat(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        # Create a seat-based product
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        # Create subscription for different customer
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer_second,
            seats=5,
        )

        # Create a pending seat
        seat = CustomerSeat(
            subscription=subscription,
            customer=customer_second,
            status="pending",
        )
        await save_fixture(seat)

        response = await client.post(
            f"/v1/customer-portal/seats/{seat.id}/resend",
        )
        assert response.status_code == 404

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_not_pending(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        # Create a seat-based product
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        # Create subscription
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        # Create a claimed seat
        seat = CustomerSeat(
            subscription=subscription,
            customer=customer,
            status="claimed",
        )
        await save_fixture(seat)

        response = await client.post(
            f"/v1/customer-portal/seats/{seat.id}/resend",
        )
        assert response.status_code == 400

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    @pytest.mark.keep_session_state
    async def test_valid(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        # Create a seat-based product
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        # Create subscription
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        # Create a pending seat with invitation token
        seat = CustomerSeat(
            subscription=subscription,
            customer=customer,
            status="pending",
            invitation_token_hash=get_token_hash("test-token-123"),
        )
        await save_fixture(seat)

        response = await client.post(
            f"/v1/customer-portal/seats/{seat.id}/resend",
        )
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(seat.id)
        assert data["status"] == "pending"


@pytest.mark.anyio
class TestListClaimedSubscriptions:
    async def test_anonymous(self, client: AsyncClient) -> None:
        """Verify that unauthenticated requests are rejected."""
        response = await client.get("/v1/customer-portal/seats/subscriptions")
        assert response.status_code == 401

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_empty_list(
        self,
        client: AsyncClient,
        customer: Customer,
    ) -> None:
        """Verify empty list when customer has no claimed seats."""
        response = await client.get("/v1/customer-portal/seats/subscriptions")
        assert response.status_code == 200
        data = response.json()
        assert data["items"] == []

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_only_claimed_seats_returned(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        """Verify only subscriptions with claimed seats are returned."""
        # Create a seat-based product
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        # Create subscription owned by different customer
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer_second,
            seats=5,
        )

        # Create a claimed seat for the authenticated customer
        claimed_seat = CustomerSeat(
            subscription=subscription,
            customer=customer,
            status="claimed",
        )
        await save_fixture(claimed_seat)

        # Create a pending seat (should not be returned)
        pending_seat = CustomerSeat(
            subscription=subscription,
            status="pending",
        )
        await save_fixture(pending_seat)

        response = await client.get("/v1/customer-portal/seats/subscriptions")
        assert response.status_code == 200
        data = response.json()["items"]
        assert len(data) == 1
        assert data[0]["id"] == str(subscription.id)
        assert data[0]["product"]["name"] == product.name
        assert data[0]["product"]["organization"]["name"] == organization.name

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_does_not_include_owned_subscriptions(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        """Verify owned subscriptions are not included in claimed list."""
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        # Create subscription owned by the authenticated customer
        owned_subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        response = await client.get("/v1/customer-portal/seats/subscriptions")
        assert response.status_code == 200
        data = response.json()["items"]
        # Should be empty because customer owns the subscription, not claiming a seat
        assert len(data) == 0

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_revoked_seats_not_returned(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        """Verify revoked seats are not included."""
        # Create a seat-based product
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        # Create subscription owned by different customer
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer_second,
            seats=5,
        )

        # Create a revoked seat
        revoked_seat = CustomerSeat(
            subscription=subscription,
            customer=customer,
            status="revoked",
        )
        await save_fixture(revoked_seat)

        response = await client.get("/v1/customer-portal/seats/subscriptions")
        assert response.status_code == 200
        data = response.json()["items"]
        assert len(data) == 0

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_multiple_claimed_subscriptions(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        """Verify multiple claimed subscriptions are all returned."""
        # Create two seat-based products
        product1 = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        product2 = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        # Create subscriptions owned by different customer
        subscription1 = await create_subscription_with_seats(
            save_fixture,
            product=product1,
            customer=customer_second,
            seats=5,
        )

        subscription2 = await create_subscription_with_seats(
            save_fixture,
            product=product2,
            customer=customer_second,
            seats=3,
        )

        # Create claimed seats for both subscriptions
        claimed_seat1 = CustomerSeat(
            subscription=subscription1,
            customer=customer,
            status="claimed",
        )
        await save_fixture(claimed_seat1)

        claimed_seat2 = CustomerSeat(
            subscription=subscription2,
            customer=customer,
            status="claimed",
        )
        await save_fixture(claimed_seat2)

        response = await client.get("/v1/customer-portal/seats/subscriptions")
        assert response.status_code == 200
        data = response.json()["items"]
        assert len(data) == 2

        subscription_ids = {item["id"] for item in data}
        assert str(subscription1.id) in subscription_ids
        assert str(subscription2.id) in subscription_ids


@pytest.mark.anyio
class TestListSeatsForOrder:
    """Test listing seats for order-based (one-time purchase) products."""

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_valid_order(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,  # One-time purchase
            prices=[("seat", 1000, "usd")],
        )

        order = await create_order_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        response = await client.get(
            "/v1/customer-portal/seats",
            params={"order_id": str(order.id)},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["total_seats"] == 5
        assert data["available_seats"] == 5
        assert len(data["seats"]) == 0


@pytest.mark.anyio
class TestAssignSeatForOrder:
    """Test assigning seats for order-based (one-time purchase) products."""

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_valid_order(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,  # One-time purchase
            prices=[("seat", 1000, "usd")],
        )

        order = await create_order_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        new_customer = Customer(
            email="newuser@example.com",
            organization_id=organization.id,
        )
        await save_fixture(new_customer)

        response = await client.post(
            "/v1/customer-portal/seats",
            json={
                "order_id": str(order.id),
                "email": "newuser@example.com",
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert data["customer_email"] == "newuser@example.com"
        assert data["status"] == "pending"
        assert data["order_id"] == str(order.id)
        assert data["subscription_id"] is None


@pytest.mark.anyio
class TestRevokeSeatForOrder:
    """Test revoking seats for order-based (one-time purchase) products."""

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_valid_order(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,  # One-time purchase
            prices=[("seat", 1000, "usd")],
        )

        order = await create_order_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        seat = CustomerSeat(
            order=order,
            customer=customer,
            status="pending",
        )
        await save_fixture(seat)

        response = await client.delete(
            f"/v1/customer-portal/seats/{seat.id}",
        )
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(seat.id)
        assert data["status"] == "revoked"
