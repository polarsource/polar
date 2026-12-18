import asyncio
import hashlib
import hmac
import json
import time
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any, cast

import pytest
from httpx2 import AsyncClient, Response
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.config import settings
from polar.integrations.chargeback_stop.real_time.repository import (
    ChargebackStopAlertDecisionRepository,
)
from polar.models import ChargebackStopAlertDecision, Organization
from polar.models.organization import OrganizationDisputeSettings
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_payment, create_payment_transaction

REAL_TIME_URL = "/v1/integrations/chargeback-stop/real-time"
SECRET = "rtsec_current"

PostRealTime = Callable[..., Awaitable[Response]]
AlertRequest = Callable[..., dict[str, Any]]


@pytest.fixture(autouse=True)
def secrets(mocker: MockerFixture) -> None:
    mocker.patch.object(
        settings, "CHARGEBACK_STOP_RTE_SECRETS", ["rtsec_previous", SECRET]
    )


@pytest.fixture
def post_real_time(client: AsyncClient) -> PostRealTime:
    async def post(event: dict[str, Any], secret: str = SECRET) -> Response:
        body = json.dumps(event).encode()
        ts = str(int(time.time()))
        signature = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha512)
        return await client.post(
            REAL_TIME_URL,
            content=body,
            headers={"X-Signature": f"t={ts},v1={signature.hexdigest()}"},
        )

    return post


@pytest.fixture
def alert_request() -> AlertRequest:
    def build(**data: Any) -> dict[str, Any]:
        return {
            "id": "rtevt_test",
            "type": "alert.decision.ethoca_alert",
            "data": {
                "alert_network_id": "ETH-1",
                "enrolment_id": "enrl_1",
                "transaction_amount_in_cents": 4999,
                "transaction_currency_code": "USD",
                **data,
            },
        }

    return build


@pytest.mark.anyio
class TestSignature:
    @pytest.mark.parametrize(
        ("secret", "status_code"),
        [
            pytest.param(SECRET, 200, id="current"),
            pytest.param("rtsec_previous", 200, id="previous"),
            pytest.param("rtsec_unknown", 401, id="unknown"),
        ],
    )
    async def test_secrets(
        self,
        secret: str,
        status_code: int,
        post_real_time: PostRealTime,
        alert_request: AlertRequest,
    ) -> None:
        response = await post_real_time(alert_request(), secret)

        assert response.status_code == status_code

    async def test_no_secret_configured(
        self,
        post_real_time: PostRealTime,
        alert_request: AlertRequest,
        mocker: MockerFixture,
    ) -> None:
        mocker.patch.object(settings, "CHARGEBACK_STOP_RTE_SECRETS", [""])

        response = await post_real_time(alert_request(), "")

        assert response.status_code == 401


@pytest.mark.anyio
class TestAlertDecision:
    @pytest.mark.parametrize(
        ("amount", "action"),
        [
            pytest.param(10_000, "REFUND", id="at_limit"),
            pytest.param(10_001, "ACCEPT_DISPUTE", id="over_limit"),
        ],
    )
    async def test_usd_amount_limit(
        self,
        amount: int,
        action: str,
        post_real_time: PostRealTime,
        alert_request: AlertRequest,
        session: AsyncSession,
    ) -> None:
        response = await post_real_time(
            alert_request(transaction_amount_in_cents=amount)
        )

        assert response.status_code == 200
        # ChargebackStop rejects any other content type.
        assert response.headers["content-type"] == "application/json"
        assert response.json()["action"] == action
        decision = await ChargebackStopAlertDecisionRepository.from_session(
            session
        ).get_one(select(ChargebackStopAlertDecision))
        assert decision.action == action
        assert decision.amount_in_usd == amount

    @pytest.mark.parametrize("transaction_id", ["ch_jpy", "pi_jpy"])
    async def test_uses_settled_usd_amount(
        self,
        transaction_id: str,
        post_real_time: PostRealTime,
        alert_request: AlertRequest,
        save_fixture: SaveFixture,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        mocker.patch(
            "polar.integrations.chargeback_stop.real_time.service.stripe_service.get_payment_intent",
            return_value=SimpleNamespace(latest_charge="ch_jpy"),
        )
        await create_payment(
            save_fixture,
            organization,
            processor_id="ch_jpy",
            amount=2_000_000,
            currency="jpy",
        )
        await create_payment_transaction(
            save_fixture, charge_id="ch_jpy", amount=12_000, tax_amount=1_000
        )

        response = await post_real_time(
            alert_request(
                transaction_amount_in_cents=2_000_000,
                transaction_currency_code="JPY",
                integration_transaction_id=transaction_id,
            )
        )

        assert response.json()["action"] == "ACCEPT_DISPUTE"

    async def test_organization_refund_limit(
        self,
        post_real_time: PostRealTime,
        alert_request: AlertRequest,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.dispute_settings = cast(
            OrganizationDisputeSettings,
            {**organization.dispute_settings, "prevention_refund_up_to_amount": 20_000},
        )
        await save_fixture(organization)
        await create_payment(
            save_fixture, organization, processor_id="ch_usd", amount=15_000
        )

        response = await post_real_time(
            alert_request(
                transaction_amount_in_cents=15_000,
                integration_transaction_id="ch_usd",
            )
        )

        assert response.json()["action"] == "REFUND"

    async def test_slow_decision_falls_back(
        self,
        post_real_time: PostRealTime,
        alert_request: AlertRequest,
        mocker: MockerFixture,
    ) -> None:
        async def slow_decision(*args: Any, **kwargs: Any) -> None:
            await asyncio.sleep(1)

        mocker.patch(
            "polar.integrations.chargeback_stop.real_time.endpoints.DECISION_TIMEOUT_SECONDS",
            0.01,
        )
        mocker.patch(
            "polar.integrations.chargeback_stop.real_time.endpoints.real_time_service.decide_alert",
            side_effect=slow_decision,
        )

        response = await post_real_time(alert_request())

        assert response.status_code == 503

    async def test_unknown_usd_amount_falls_back(
        self,
        post_real_time: PostRealTime,
        alert_request: AlertRequest,
        session: AsyncSession,
    ) -> None:
        response = await post_real_time(alert_request(transaction_currency_code="JPY"))

        assert response.status_code == 503
        decision = await ChargebackStopAlertDecisionRepository.from_session(
            session
        ).get_one(select(ChargebackStopAlertDecision))
        assert decision.action is None
        assert decision.fallback_reason == "unknown_amount"


@pytest.mark.anyio
class TestOtherEvents:
    async def test_order_lookup(self, post_real_time: PostRealTime) -> None:
        response = await post_real_time(
            {
                "id": "rtevt_lookup",
                "type": "lookup.order.verifi_order_insight",
                "data": {"type": "VERIFI_ORDER_INSIGHT"},
            }
        )

        assert response.json() == {"order": None}

    async def test_invalid_alert_payload(
        self, post_real_time: PostRealTime, alert_request: AlertRequest
    ) -> None:
        response = await post_real_time(alert_request(transaction_amount_in_cents=-1))

        assert response.status_code == 400
