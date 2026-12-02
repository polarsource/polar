import uuid
from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import jwt
import pytest
import stripe as stripe_lib
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from httpx2 import AsyncClient
from jwt.algorithms import OKPAlgorithm
from pytest_mock import MockerFixture

from polar.integrations.stripe.service import StripeService
from polar.integrations.stripe.service import stripe as stripe_service
from polar.kit.address import Address
from polar.kit.utils import utc_now
from polar.models import Customer, Order, Product
from polar.models.order import OrderStatus
from polar.models.payment_method import SHARED_PAYMENT_TOKEN_TYPE
from polar.version import V2027_01
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_order,
    create_payment_method,
    create_subscription,
)

AGENT_KEY = Ed25519PrivateKey.generate()
OTHER_KEY = Ed25519PrivateKey.generate()
AGENT_PUBLIC_KEY = OKPAlgorithm.to_jwk(AGENT_KEY.public_key())


def build_proof(
    order_id: uuid.UUID,
    /,
    *,
    key: Ed25519PrivateKey = AGENT_KEY,
    shared_payment_token_id: str = "spt_new",
    issued: timedelta = timedelta(0),
    lifetime: timedelta = timedelta(minutes=1),
    **claims: Any,
) -> str:
    issued_at = utc_now() + issued
    return jwt.encode(
        {
            "order_id": str(order_id),
            "shared_payment_token_id": shared_payment_token_id,
            "iat": issued_at,
            "exp": issued_at + lifetime,
            **claims,
        },
        key,
        algorithm="EdDSA",
    )


@pytest.fixture(autouse=True)
def stripe_service_mock(mocker: MockerFixture) -> MagicMock:
    mock = MagicMock(spec=StripeService)
    mocker.patch("polar.order.service.stripe_service", new=mock)
    return mock


@pytest.fixture(autouse=True)
def current_token_mock(mocker: MockerFixture) -> AsyncMock:
    """The token that pays the subscription today, as Stripe returns it."""
    return mocker.patch.object(
        stripe_service,
        "get_shared_payment_granted_token",
        new=AsyncMock(
            return_value={"shared_metadata": {"polar_public_key": AGENT_PUBLIC_KEY}}
        ),
    )


@pytest.fixture
async def order(
    save_fixture: SaveFixture, product: Product, customer: Customer
) -> Order:
    customer.stripe_customer_id = "cus_test"
    await save_fixture(customer)
    payment_method = await create_payment_method(
        save_fixture,
        customer,
        processor_id="spt_current",
        type=SHARED_PAYMENT_TOKEN_TYPE,
    )
    subscription = await create_subscription(
        save_fixture, customer=customer, product=product, payment_method=payment_method
    )
    return await create_order(
        save_fixture,
        product=product,
        customer=customer,
        subscription=subscription,
        status=OrderStatus.pending,
        billing_address=Address.model_validate({"country": "FR"}),
    )


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
class TestPayOrder:
    async def test_valid(
        self, client: AsyncClient, order: Order, stripe_service_mock: MagicMock
    ) -> None:
        assert order.subscription is not None
        stripe_service_mock.get_shared_payment_granted_token.return_value = {
            "usage_limits": {
                "currency": order.currency,
                "recurring": {
                    "interval": order.subscription.recurring_interval,
                    "interval_count": order.subscription.recurring_interval_count,
                },
            }
        }
        create_payment_intent = (
            stripe_service_mock.create_payment_intent_from_shared_payment_token
        )
        create_payment_intent.return_value = stripe_lib.PaymentIntent.construct_from(
            {"id": "pi_test", "status": "succeeded", "client_secret": "pi_secret"},
            None,
        )

        response = await client.post(
            f"/v1/shared-payment-tokens/orders/{order.id}/pay",
            json={"shared_payment_token_id": "spt_new", "proof": build_proof(order.id)},
        )

        assert response.status_code == 202, response.text
        assert response.json() == {
            "id": str(order.id),
            "status": OrderStatus.pending,
            "intent_status": "succeeded",
            "intent_next_action_type": None,
        }
        create_payment_intent.assert_awaited_once()
        assert create_payment_intent.call_args.args == ("spt_new",)

    @pytest.mark.parametrize(
        "proof_params",
        [
            pytest.param({"key": OTHER_KEY}, id="other_key"),
            pytest.param({"issued": timedelta(minutes=-10)}, id="expired"),
            pytest.param({"lifetime": timedelta(hours=1)}, id="too_long"),
            pytest.param({"order_id": str(uuid.uuid4())}, id="other_order"),
            pytest.param({"shared_payment_token_id": "spt_other"}, id="other_token"),
            pytest.param({"order_id": None}, id="no_order"),
            pytest.param({"iat": "1796200000"}, id="issued_at_not_a_number"),
        ],
    )
    async def test_invalid_proof(
        self,
        proof_params: dict[str, Any],
        client: AsyncClient,
        order: Order,
        stripe_service_mock: MagicMock,
    ) -> None:
        response = await client.post(
            f"/v1/shared-payment-tokens/orders/{order.id}/pay",
            json={
                "shared_payment_token_id": "spt_new",
                "proof": build_proof(order.id, **proof_params),
            },
        )

        assert response.status_code == 401, response.text
        stripe_service_mock.create_payment_intent_from_shared_payment_token.assert_not_awaited()

    async def test_unsigned_proof(
        self, client: AsyncClient, order: Order, stripe_service_mock: MagicMock
    ) -> None:
        response = await client.post(
            f"/v1/shared-payment-tokens/orders/{order.id}/pay",
            json={"shared_payment_token_id": "spt_new", "proof": "not-a-jwt"},
        )

        assert response.status_code == 401, response.text
        stripe_service_mock.create_payment_intent_from_shared_payment_token.assert_not_awaited()

    async def test_unknown_order(self, client: AsyncClient) -> None:
        order_id = uuid.uuid4()
        response = await client.post(
            f"/v1/shared-payment-tokens/orders/{order_id}/pay",
            json={"shared_payment_token_id": "spt_new", "proof": build_proof(order_id)},
        )

        assert response.status_code == 404, response.text

    async def test_new_token_not_covering_the_subscription(
        self, client: AsyncClient, order: Order, stripe_service_mock: MagicMock
    ) -> None:
        stripe_service_mock.get_shared_payment_granted_token.return_value = {
            "usage_limits": {"currency": order.currency}
        }

        response = await client.post(
            f"/v1/shared-payment-tokens/orders/{order.id}/pay",
            json={"shared_payment_token_id": "spt_new", "proof": build_proof(order.id)},
        )

        assert response.status_code == 422, response.text
        stripe_service_mock.create_payment_intent_from_shared_payment_token.assert_not_awaited()

    async def test_unknown_current_token(
        self, client: AsyncClient, order: Order, current_token_mock: AsyncMock
    ) -> None:
        current_token_mock.side_effect = stripe_lib.InvalidRequestError(
            "No such token.", param="id"
        )

        response = await client.post(
            f"/v1/shared-payment-tokens/orders/{order.id}/pay",
            json={"shared_payment_token_id": "spt_new", "proof": build_proof(order.id)},
        )

        assert response.status_code == 404, response.text

    async def test_token_without_public_key(
        self, client: AsyncClient, order: Order, current_token_mock: AsyncMock
    ) -> None:
        current_token_mock.return_value = {"shared_metadata": {}}

        response = await client.post(
            f"/v1/shared-payment-tokens/orders/{order.id}/pay",
            json={"shared_payment_token_id": "spt_new", "proof": build_proof(order.id)},
        )

        assert response.status_code == 404, response.text

    async def test_subscription_paid_by_card(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        current_token_mock: AsyncMock,
    ) -> None:
        payment_method = await create_payment_method(save_fixture, customer)
        subscription = await create_subscription(
            save_fixture,
            customer=customer,
            product=product,
            payment_method=payment_method,
        )
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
        )

        response = await client.post(
            f"/v1/shared-payment-tokens/orders/{order.id}/pay",
            json={"shared_payment_token_id": "spt_new", "proof": build_proof(order.id)},
        )

        assert response.status_code == 404, response.text
        current_token_mock.assert_not_awaited()
