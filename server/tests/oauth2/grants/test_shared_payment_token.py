import json
import uuid
from datetime import timedelta
from typing import Any
from unittest.mock import MagicMock

import jwt
import pytest
import stripe as stripe_lib
import time_machine
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI, Request
from httpx2 import AsyncClient
from jwt.algorithms import OKPAlgorithm
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.auth.dependencies import _auth_subject_factory_cache
from polar.auth.middlewares import get_auth_subject
from polar.auth.models import AuthSubject, Subject
from polar.config import settings
from polar.integrations.stripe.service import StripeService, stripe_risk_client
from polar.kit.address import Address
from polar.kit.db.postgres import Session
from polar.kit.utils import utc_now
from polar.models import Customer, Member, MemberSession, Organization, Product
from polar.models.customer import CustomerType
from polar.models.member import MemberRole
from polar.models.member_session import MEMBER_SESSION_TOKEN_PREFIX
from polar.models.order import Order, OrderStatus
from polar.models.payment_method import SHARED_PAYMENT_TOKEN_TYPE
from polar.models.payment_recovery_session import PAYMENT_RECOVERY_SESSION_TOKEN_PREFIX
from polar.models.subscription import Subscription, SubscriptionStatus
from polar.oauth2.authorization_server import AuthorizationServer
from polar.oauth2.constants import ACCESS_TOKEN_TYPE, TOKEN_EXCHANGE_GRANT_TYPE
from polar.oauth2.grants.shared_payment_token import (
    SharedPaymentTokenProofGrant,
    UnverifiedProofError,
)
from polar.postgres import AsyncSession
from polar.version import V2026_10, V2027_01
from tests.fixtures.database import SaveFixture, save_fixture_factory
from tests.fixtures.random_objects import (
    create_member,
    create_order,
    create_payment_method,
    create_subscription,
)

JWT_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:jwt"
PROOF_TYPE = "polar-spt-proof+jwt"
AGENT_KEY = Ed25519PrivateKey.generate()
OTHER_KEY = Ed25519PrivateKey.generate()
AGENT_PUBLIC_KEY = OKPAlgorithm.to_jwk(AGENT_KEY.public_key())


def build_proof(
    *,
    key: Ed25519PrivateKey = AGENT_KEY,
    issued: timedelta = timedelta(0),
    lifetime: timedelta = timedelta(minutes=1),
    typ: str | None = PROOF_TYPE,
    **claims: Any,
) -> str:
    issued_at = utc_now() + issued
    return jwt.encode(
        {
            "aud": settings.BASE_URL,
            "iat": issued_at,
            "exp": issued_at + lifetime,
            "jti": str(uuid.uuid4()),
            "spt": "spt_current",
            **claims,
        },
        key,
        algorithm="EdDSA",
        headers={"typ": typ},
    )


def _data(**overrides: str) -> dict[str, str]:
    return {
        "grant_type": TOKEN_EXCHANGE_GRANT_TYPE,
        "subject_token": build_proof(),
        "subject_token_type": JWT_TOKEN_TYPE,
        **overrides,
    }


@pytest.fixture(autouse=True)
def current_token_mock(mocker: MockerFixture) -> MagicMock:
    """The token named by the proof, as Stripe returns it."""
    return mocker.patch.object(
        stripe_risk_client,
        "raw_request",
        return_value=MagicMock(
            body=json.dumps({"shared_metadata": {"polar_public_key": AGENT_PUBLIC_KEY}})
        ),
    )


@pytest.fixture
async def owner(
    save_fixture: SaveFixture, customer: Customer, organization: Organization
) -> Member:
    return await create_member(
        save_fixture,
        customer=customer,
        organization=organization,
        role=MemberRole.owner,
    )


@pytest.fixture
async def subscription(
    save_fixture: SaveFixture, product: Product, customer: Customer
) -> Subscription:
    payment_method = await create_payment_method(
        save_fixture,
        customer,
        processor_id="spt_current",
        type=SHARED_PAYMENT_TOKEN_TYPE,
    )
    return await create_subscription(
        save_fixture,
        customer=customer,
        product=product,
        payment_method=payment_method,
        status=SubscriptionStatus.past_due,
    )


@pytest.mark.anyio
class TestSharedPaymentTokenProofGrant:
    @pytest.mark.parametrize(
        "customer_type", [CustomerType.individual, CustomerType.team]
    )
    async def test_valid(
        self,
        customer_type: CustomerType,
        client: AsyncClient,
        sync_session: Session,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        subscription: Subscription,
        owner: Member,
        current_token_mock: MagicMock,
    ) -> None:
        customer.type = customer_type
        await save_fixture(customer)
        await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            email="member@example.com",
        )

        response = await client.post("/v1/oauth2/token", data=_data())

        assert response.status_code == 200, response.text
        json = response.json()
        assert not json["access_token"].startswith(MEMBER_SESSION_TOKEN_PREFIX)
        assert json["issued_token_type"] == ACCESS_TOKEN_TYPE
        assert json["token_type"] == "Bearer"
        assert json["expires_in"] == settings.CUSTOMER_SESSION_TTL.total_seconds()
        assert "refresh_token" not in json

        assert (
            sync_session.scalar(
                select(MemberSession).where(MemberSession.member_id == owner.id)
            )
            is None
        )
        assert "spt_current" in current_token_mock.call_args.args[1]

    @pytest.mark.parametrize(
        "proof_params",
        [
            pytest.param({"key": OTHER_KEY}, id="other_key"),
            pytest.param({"issued": timedelta(minutes=-10)}, id="expired"),
            pytest.param({"lifetime": timedelta(hours=1)}, id="too_long"),
            pytest.param({"aud": "https://example.com"}, id="other_audience"),
            pytest.param({"aud": None}, id="no_audience"),
            pytest.param({"iat": "1796200000"}, id="issued_at_not_a_number"),
            pytest.param({"typ": "JWT"}, id="other_type"),
            pytest.param({"typ": None}, id="no_type"),
            pytest.param({"jti": None}, id="no_jti"),
            pytest.param({"jti": ""}, id="empty_jti"),
            pytest.param({"spt": None}, id="no_token"),
            pytest.param({"spt": 123}, id="token_not_a_string"),
        ],
    )
    async def test_invalid_proof(
        self,
        proof_params: dict[str, Any],
        client: AsyncClient,
        subscription: Subscription,
    ) -> None:
        response = await client.post(
            "/v1/oauth2/token",
            data=_data(subject_token=build_proof(**proof_params)),
        )

        assert response.status_code == 400, response.text
        assert response.json()["error"] == "invalid_request"

    async def test_replayed_proof(
        self, client: AsyncClient, subscription: Subscription
    ) -> None:
        data = _data()

        first = await client.post("/v1/oauth2/token", data=data)
        second = await client.post("/v1/oauth2/token", data=data)

        assert first.status_code == 200, first.text
        assert second.status_code == 400, second.text
        assert second.json()["error"] == "invalid_request"

    async def test_not_a_jwt(
        self, client: AsyncClient, subscription: Subscription
    ) -> None:
        response = await client.post(
            "/v1/oauth2/token", data=_data(subject_token="not-a-jwt")
        )

        assert response.status_code == 400, response.text
        assert response.json()["error"] == "invalid_request"

    async def test_unknown_token(
        self,
        client: AsyncClient,
        subscription: Subscription,
        current_token_mock: MagicMock,
    ) -> None:
        response = await client.post(
            "/v1/oauth2/token",
            data=_data(subject_token=build_proof(spt="spt_unknown")),
        )

        assert response.status_code == 400, response.text
        assert response.json()["error"] == "invalid_request"
        current_token_mock.assert_not_called()

    async def test_token_paying_no_subscription(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        customer: Customer,
        owner: Member,
        current_token_mock: MagicMock,
    ) -> None:
        await create_payment_method(
            save_fixture,
            customer,
            processor_id="spt_current",
            type=SHARED_PAYMENT_TOKEN_TYPE,
        )

        response = await client.post("/v1/oauth2/token", data=_data())

        assert response.status_code == 400, response.text
        assert response.json()["error"] == "invalid_request"
        current_token_mock.assert_not_called()

    @pytest.mark.parametrize(
        "other_status", [SubscriptionStatus.past_due, SubscriptionStatus.canceled]
    )
    async def test_token_paying_multiple_subscriptions(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        subscription: Subscription,
        customer: Customer,
        product: Product,
        other_status: SubscriptionStatus,
    ) -> None:
        await create_subscription(
            save_fixture,
            customer=customer,
            product=product,
            payment_method=subscription.payment_method,
            status=other_status,
        )
        response = await client.post("/v1/oauth2/token", data=_data())
        assert response.status_code == 200, response.text
        assert response.json()["access_token"].startswith(
            PAYMENT_RECOVERY_SESSION_TOKEN_PREFIX
        )

    @pytest.mark.parametrize(
        "second_customer_has_subscription",
        [
            pytest.param(True, id="both_with_subscriptions"),
            pytest.param(False, id="second_without_subscription"),
        ],
    )
    async def test_token_of_two_customers(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        product: Product,
        customer_second: Customer,
        subscription: Subscription,
        second_customer_has_subscription: bool,
        current_token_mock: MagicMock,
    ) -> None:
        payment_method = await create_payment_method(
            save_fixture,
            customer_second,
            processor_id="spt_current",
            type=SHARED_PAYMENT_TOKEN_TYPE,
        )
        if second_customer_has_subscription:
            await create_subscription(
                save_fixture,
                customer=customer_second,
                product=product,
                payment_method=payment_method,
            )

        response = await client.post("/v1/oauth2/token", data=_data())

        assert response.status_code == 400, response.text
        assert response.json()["error"] == "invalid_request"
        current_token_mock.assert_not_called()

    async def test_unknown_current_token(
        self,
        client: AsyncClient,
        subscription: Subscription,
        current_token_mock: MagicMock,
    ) -> None:
        current_token_mock.side_effect = stripe_lib.InvalidRequestError(
            "No such token.", param="id"
        )

        response = await client.post("/v1/oauth2/token", data=_data())

        assert response.status_code == 400, response.text
        assert response.json()["error"] == "invalid_request"

    async def test_token_without_public_key(
        self,
        client: AsyncClient,
        subscription: Subscription,
        current_token_mock: MagicMock,
    ) -> None:
        current_token_mock.return_value = MagicMock(
            body=json.dumps({"shared_metadata": {}})
        )

        response = await client.post("/v1/oauth2/token", data=_data())

        assert response.status_code == 400, response.text
        assert response.json()["error"] == "invalid_request"

    async def test_customer_without_owner_can_recover_payment(
        self,
        client: AsyncClient,
        sync_session: Session,
        save_fixture: SaveFixture,
        subscription: Subscription,
        owner: Member,
    ) -> None:
        owner.role = MemberRole.member
        await save_fixture(owner)

        response = await client.post("/v1/oauth2/token", data=_data())

        assert response.status_code == 200, response.text
        assert response.json()["access_token"].startswith(
            PAYMENT_RECOVERY_SESSION_TOKEN_PREFIX
        )
        assert (
            sync_session.scalar(
                select(MemberSession.id).where(MemberSession.member_id == owner.id)
            )
            is None
        )


@pytest.fixture
async def renewal(
    save_fixture: SaveFixture,
    product: Product,
    customer: Customer,
    subscription: Subscription,
) -> Order:
    customer.stripe_customer_id = "cus_test"
    customer.billing_name = "Original"
    await save_fixture(customer)
    order = await create_order(
        save_fixture,
        customer=customer,
        subscription=subscription,
        product=product,
        status=OrderStatus.pending,
        billing_name="Invoice",
        billing_address=Address.model_validate({"country": "FR"}),
    )
    order.payment_processor_metadata = {
        "intent_client_secret": "private",
        "unrelated": "private",
    }
    await save_fixture(order)
    return order


def exchange_proof(session: Session) -> str:
    grant = SharedPaymentTokenProofGrant(
        MagicMock(form=_data()), AuthorizationServer.build(session)
    )
    grant.validate_token_request()
    body = grant.create_token_response().body
    assert isinstance(body, dict)
    return str(body["access_token"])


@pytest.fixture
async def recovery_client(
    app: FastAPI,
    session: AsyncSession,
    client: AsyncClient,
    subscription: Subscription,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncClient:
    token = await session.run_sync(exchange_proof)
    client.headers["Authorization"] = f"Bearer {token}"

    async def authenticate(request: Request) -> AuthSubject[Subject]:
        return await get_auth_subject(request, session)

    for getter in _auth_subject_factory_cache.values():
        monkeypatch.setitem(app.dependency_overrides, getter, authenticate)
    return client


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
class TestPaymentRecovery:
    @pytest.fixture
    def save_fixture(self, session: AsyncSession) -> SaveFixture:
        # Run the sync OAuth grant and the async portal in one transaction.
        return save_fixture_factory(session)

    @pytest.mark.parametrize(
        "path",
        [
            "customers/me",
            "customer-session/user",
            "orders/",
            "subscriptions/",
            "benefit-grants/",
        ],
    )
    async def test_no_portal_access(
        self, recovery_client: AsyncClient, path: str
    ) -> None:
        response = await recovery_client.get(f"/v1/customer-portal/{path}")
        assert response.status_code in {401, 403}

    async def test_expired_recovery(
        self, renewal: Order, recovery_client: AsyncClient
    ) -> None:
        with time_machine.travel(
            utc_now() + settings.CUSTOMER_SESSION_TTL + timedelta(seconds=1)
        ):
            response = await recovery_client.get(
                f"/v1/customer-portal/orders/{renewal.id}"
            )
        assert response.status_code == 401

    async def test_minimal_order(
        self, renewal: Order, recovery_client: AsyncClient
    ) -> None:
        url = f"/v1/customer-portal/orders/{renewal.id}"
        response = await recovery_client.get(url)
        assert response.status_code == 200, response.text
        assert response.json() == {
            "type": "payment_recovery_order",
            "due_amount": renewal.due_amount,
            "currency": renewal.currency,
            "status": "pending",
            "payment_processor_metadata": {},
        }
        assert (
            await recovery_client.patch(url, json={"billing_name": "Changed"})
        ).status_code in {401, 403}

    @pytest.mark.api_version(V2026_10)
    async def test_no_legacy_order(
        self, renewal: Order, recovery_client: AsyncClient
    ) -> None:
        response = await recovery_client.get(f"/v1/customer-portal/orders/{renewal.id}")
        assert response.status_code in {401, 403}

    @pytest.mark.parametrize(
        "body",
        [
            {"payment_method_id": str(uuid.uuid4())},
            {"confirmation_token_id": "ctoken_test", "payment_processor": "stripe"},
            {"shared_payment_token_id": "spt_new", "billing_name": "Changed"},
            {"shared_payment_token_id": "spt_current"},
            {},
        ],
    )
    async def test_only_replacement_spt(
        self,
        renewal: Order,
        recovery_client: AsyncClient,
        body: dict[str, str],
        mocker: MockerFixture,
    ) -> None:
        pay = mocker.patch(
            "polar.customer_portal.service.order.order_service.handle_on_session_payment",
            side_effect=AssertionError("Unexpected payment attempt"),
        )
        response = await recovery_client.patch(
            f"/v1/customer-portal/orders/{renewal.id}/pay", json=body
        )
        assert response.status_code == 403
        pay.assert_not_awaited()

    async def test_payment_already_in_progress(
        self,
        renewal: Order,
        save_fixture: SaveFixture,
        recovery_client: AsyncClient,
        mocker: MockerFixture,
    ) -> None:
        renewal.payment_lock_acquired_at = utc_now()
        renewal.payment_processor_metadata = {
            "intent_id": "pi_existing",
            "intent_status": "requires_action",
        }
        await save_fixture(renewal)
        stripe = mocker.patch("polar.order.service.stripe_service", spec=StripeService)
        response = await recovery_client.patch(
            f"/v1/customer-portal/orders/{renewal.id}/pay",
            json={"shared_payment_token_id": "spt_new"},
        )
        assert response.status_code == 409
        assert not stripe.mock_calls

    async def test_pay(
        self,
        renewal: Order,
        subscription: Subscription,
        recovery_client: AsyncClient,
        session: AsyncSession,
        mocker: MockerFixture,
    ) -> None:
        stripe = MagicMock(spec=StripeService)
        mocker.patch("polar.order.service.stripe_service", new=stripe)
        stripe.get_shared_payment_granted_token.return_value = {
            "usage_limits": {
                "currency": renewal.currency,
                "recurring": {
                    "interval": subscription.recurring_interval,
                    "interval_count": subscription.recurring_interval_count,
                },
            }
        }
        stripe.create_payment_intent_from_shared_payment_token.return_value = (
            stripe_lib.PaymentIntent.construct_from(
                {
                    "id": "pi_test",
                    "status": "requires_action",
                    "client_secret": "private",
                    "next_action": {"type": "shared_payment_token_action"},
                },
                None,
            )
        )
        response = await recovery_client.patch(
            f"/v1/customer-portal/orders/{renewal.id}/pay",
            json={"shared_payment_token_id": "spt_new"},
        )
        assert response.status_code == 202, response.text
        assert response.json() == {
            "type": "payment_recovery_order",
            "due_amount": renewal.due_amount,
            "currency": renewal.currency,
            "status": "pending",
            "payment_processor_metadata": {
                "intent_status": "requires_action",
                "intent_next_action_type": "shared_payment_token_action",
            },
        }
        stripe.create_payment_intent_from_shared_payment_token.assert_awaited_once()
        customer = await session.get(
            Customer, renewal.customer_id, populate_existing=True
        )
        assert customer is not None
        assert customer.billing_name == "Original"
        assert customer.billing_address is None

    async def test_recovery_follows_the_current_payment_method(
        self,
        session: AsyncSession,
        renewal: Order,
        recovery_client: AsyncClient,
        subscription: Subscription,
        customer: Customer,
        product: Product,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
    ) -> None:
        other_subscription = await create_subscription(
            save_fixture,
            customer=customer,
            product=product,
            payment_method=subscription.payment_method,
            status=SubscriptionStatus.past_due,
        )
        other_order = await create_order(
            save_fixture,
            customer=customer,
            subscription=other_subscription,
            product=product,
            status=OrderStatus.pending,
            billing_address=renewal.billing_address,
        )
        first = f"/v1/customer-portal/orders/{renewal.id}"
        second = f"/v1/customer-portal/orders/{other_order.id}"
        assert (await recovery_client.get(first)).status_code == 200
        assert (await recovery_client.get(second)).status_code == 200

        subscription.payment_method = await create_payment_method(
            save_fixture,
            customer,
            processor_id="spt_replaced",
            type=SHARED_PAYMENT_TOKEN_TYPE,
        )
        await save_fixture(subscription)

        pay = mocker.patch(
            "polar.customer_portal.service.order.order_service.handle_on_session_payment",
            return_value=other_order,
        )
        body = {"shared_payment_token_id": "spt_new"}
        assert (await recovery_client.get(first)).status_code == 404
        assert (
            await recovery_client.patch(f"{first}/pay", json=body)
        ).status_code == 404
        pay.assert_not_awaited()

        assert (await recovery_client.get(second)).status_code == 200
        response = await recovery_client.patch(f"{second}/pay", json=body)
        assert response.status_code == 202, response.text
        pay.assert_awaited_once_with(
            session,
            other_order,
            shared_payment_token_id="spt_new",
            intent_type="payment",
        )

    @pytest.mark.parametrize(
        "reason", ["other_subscription", "no_subscription", "paid", "ended", "replaced"]
    )
    async def test_denied_order(
        self,
        reason: str,
        session: AsyncSession,
        renewal: Order,
        recovery_client: AsyncClient,
        subscription: Subscription,
        customer: Customer,
        product: Product,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
    ) -> None:
        if reason == "other_subscription":
            renewal.subscription = await create_subscription(
                save_fixture,
                customer=customer,
                product=product,
                payment_method=await create_payment_method(
                    save_fixture,
                    customer,
                    processor_id="spt_other",
                    type=SHARED_PAYMENT_TOKEN_TYPE,
                ),
                status=SubscriptionStatus.past_due,
            )
        elif reason == "no_subscription":
            renewal.subscription = None
        elif reason == "paid":
            renewal.status = OrderStatus.paid
        elif reason == "ended":
            subscription.ended_at = utc_now()
            subscription.status = SubscriptionStatus.canceled
        else:
            subscription.payment_method = await create_payment_method(
                save_fixture,
                customer,
                processor_id="spt_replaced",
                type=SHARED_PAYMENT_TOKEN_TYPE,
            )
        await save_fixture(subscription)
        await save_fixture(renewal)
        pay = mocker.patch(
            "polar.customer_portal.service.order.order_service.handle_on_session_payment",
            side_effect=AssertionError("Unexpected payment attempt"),
        )
        url = f"/v1/customer-portal/orders/{renewal.id}"
        assert (await recovery_client.get(url)).status_code == 404
        assert (
            await recovery_client.patch(
                url + "/pay", json={"shared_payment_token_id": "spt_new"}
            )
        ).status_code == 404
        pay.assert_not_awaited()
        if reason in {"replaced", "ended"}:
            with pytest.raises(UnverifiedProofError):
                await session.run_sync(exchange_proof)
