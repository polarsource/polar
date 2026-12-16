import asyncio
import hashlib
import hmac
import json
import time
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any

import pytest
import stripe as stripe_lib
from httpx2 import AsyncClient, Response
from pytest_mock import MockerFixture

from polar.config import settings
from polar.models import Organization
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
            "api_version": "v1",
            "created_at": "2026-12-16T14:00:00.000Z",
            "deadline_at": "2026-12-16T14:00:01.500Z",
            "data": {
                "alert_network_id": "ETH-1",
                "organisation_id": "org_1",
                "merchant_ids": ["mrch_1"],
                "enrolment_id": "enrl_1",
                "enrolment_type": "ETHOCA_ALERT",
                "transaction_amount_in_cents": 4999,
                "transaction_currency_code": "USD",
                "integration_transaction_id": None,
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

    @pytest.mark.parametrize(
        "header",
        [
            pytest.param("t=\u0661\u0662,v1=abc", id="non-ascii timestamp"),
            pytest.param(f"t={'9' * 400},v1=abc", id="oversized timestamp"),
            pytest.param("t={now},v1=\u00e9", id="non-ascii signature"),
        ],
    )
    async def test_malformed_header(self, header: str, client: AsyncClient) -> None:
        response = await client.post(
            REAL_TIME_URL,
            content=b"{}",
            headers={b"X-Signature": header.format(now=int(time.time())).encode()},
        )

        assert response.status_code == 401


@pytest.mark.anyio
class TestAlertDecision:
    @pytest.mark.parametrize(
        ("amount", "action"),
        [
            pytest.param(4999, "REFUND", id="under_limit"),
            pytest.param(10_000, "REFUND", id="at_limit"),
            pytest.param(10_001, "ACCEPT_DISPUTE", id="over_limit"),
        ],
    )
    async def test_amount_limit(
        self,
        amount: int,
        action: str,
        post_real_time: PostRealTime,
        alert_request: AlertRequest,
    ) -> None:
        response = await post_real_time(
            alert_request(transaction_amount_in_cents=amount)
        )

        assert response.status_code == 200
        # ChargebackStop rejects any other content type.
        assert response.headers["content-type"] == "application/json"
        reply = response.json()
        assert reply["action"] == action
        assert reply["note"].startswith("Polar: ")

    @pytest.mark.parametrize("transaction_id", ["ch_large", "pi_large"])
    async def test_unknown_amount_uses_payment(
        self,
        transaction_id: str,
        post_real_time: PostRealTime,
        alert_request: AlertRequest,
        save_fixture: SaveFixture,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        get_payment_intent = mocker.patch(
            "polar.integrations.chargeback_stop.real_time.service.stripe_service.get_payment_intent",
            return_value=SimpleNamespace(latest_charge="ch_large"),
        )
        await create_payment(
            save_fixture, organization, processor_id="ch_large", amount=25_000
        )

        response = await post_real_time(
            alert_request(
                transaction_amount_in_cents=None,
                transaction_currency_code=None,
                integration_transaction_id=transaction_id,
            )
        )

        assert get_payment_intent.called == transaction_id.startswith("pi_")

        assert response.json()["action"] == "ACCEPT_DISPUTE"

    async def test_unknown_amount_without_payment(
        self, post_real_time: PostRealTime, alert_request: AlertRequest
    ) -> None:
        response = await post_real_time(
            alert_request(
                transaction_amount_in_cents=None, transaction_currency_code=None
            )
        )

        assert response.json()["action"] == "REFUND"

    @pytest.mark.parametrize(
        ("amount", "action"),
        [
            # ¥1,000,000 at 0.0065 settles near $65.
            pytest.param(1_000_000, "REFUND", id="under_limit"),
            # ¥2,000,000 at 0.0065 settles near $130.
            pytest.param(2_000_000, "ACCEPT_DISPUTE", id="over_limit"),
        ],
    )
    async def test_converts_at_settled_rate(
        self,
        amount: int,
        action: str,
        post_real_time: PostRealTime,
        alert_request: AlertRequest,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await create_payment(
            save_fixture,
            organization,
            processor_id="ch_jpy",
            amount=amount,
            currency="jpy",
        )
        await create_payment_transaction(
            save_fixture, charge_id="ch_jpy", exchange_rate=0.0065
        )

        response = await post_real_time(
            alert_request(
                transaction_amount_in_cents=amount,
                transaction_currency_code="JPY",
                integration_transaction_id="ch_jpy",
            )
        )

        assert response.json()["action"] == action

    async def test_slow_decision_lets_chargeback_stop_fall_back(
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

    async def test_stripe_error_lets_chargeback_stop_fall_back(
        self,
        post_real_time: PostRealTime,
        alert_request: AlertRequest,
        mocker: MockerFixture,
    ) -> None:
        mocker.patch(
            "polar.integrations.chargeback_stop.real_time.service.stripe_service.get_payment_intent",
            side_effect=stripe_lib.APIConnectionError("unreachable"),
        )

        response = await post_real_time(
            alert_request(integration_transaction_id="pi_unreachable")
        )

        assert response.status_code == 503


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

        assert response.status_code == 200
        assert response.json() == {"order": None}

    @pytest.mark.parametrize(
        "data",
        [
            pytest.param({"alert_network_id": None}, id="missing alert id"),
            pytest.param({"transaction_amount_in_cents": -1}, id="negative amount"),
        ],
    )
    async def test_invalid_alert_payload(
        self,
        data: dict[str, Any],
        post_real_time: PostRealTime,
        alert_request: AlertRequest,
    ) -> None:
        event = alert_request(**data)

        response = await post_real_time(event)

        assert response.status_code == 400

    async def test_unknown_type(self, post_real_time: PostRealTime) -> None:
        response = await post_real_time(
            {"id": "rtevt_x", "type": "something.new", "data": {}}
        )

        assert response.status_code == 404
