import json
import uuid
from datetime import timedelta
from typing import Any
from unittest.mock import MagicMock

import jwt
import pytest
import stripe as stripe_lib
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from httpx2 import AsyncClient
from jwt.algorithms import OKPAlgorithm
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.config import settings
from polar.integrations.stripe.service import stripe_risk_client
from polar.kit.db.postgres import Session
from polar.kit.utils import utc_now
from polar.models import Customer, Member, MemberSession, Organization, Product
from polar.models.customer import CustomerType
from polar.models.member import MemberRole
from polar.models.member_session import MEMBER_SESSION_TOKEN_PREFIX
from polar.models.payment_method import SHARED_PAYMENT_TOKEN_TYPE
from polar.models.payment_recovery_session import PAYMENT_RECOVERY_SESSION_TOKEN_PREFIX
from polar.models.subscription import Subscription, SubscriptionStatus
from polar.oauth2.constants import ACCESS_TOKEN_TYPE, TOKEN_EXCHANGE_GRANT_TYPE
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_member,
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

    async def test_token_of_two_customers(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        product: Product,
        customer_second: Customer,
        subscription: Subscription,
        current_token_mock: MagicMock,
    ) -> None:
        payment_method = await create_payment_method(
            save_fixture,
            customer_second,
            processor_id="spt_current",
            type=SHARED_PAYMENT_TOKEN_TYPE,
        )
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
