import asyncio
import hashlib
import hmac
import json
import time
from typing import Any

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.config import settings
from polar.models import Organization
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_payment, create_payment_transaction

REAL_TIME_URL = "/v1/integrations/chargeback-stop/real-time"
SECRET = "rtsec_current"


def _sign(body: bytes, secret: str = SECRET) -> str:
    ts = str(int(time.time()))
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha512)
    return f"t={ts},v1={sig.hexdigest()}"


def _alert_request(**data: Any) -> dict[str, Any]:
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


async def _post(
    client: AsyncClient, event: dict[str, Any], secret: str = SECRET
) -> Any:
    body = json.dumps(event).encode()
    return await client.post(
        REAL_TIME_URL, content=body, headers={"X-Signature": _sign(body, secret)}
    )


@pytest.fixture(autouse=True)
def secrets(mocker: MockerFixture) -> None:
    mocker.patch.object(
        settings, "CHARGEBACK_STOP_RTE_SECRETS", ["rtsec_previous", SECRET]
    )
    mocker.patch.object(settings, "CHARGEBACK_STOP_ALERT_REFUND_UP_TO", 10_000)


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
        self, secret: str, status_code: int, client: AsyncClient
    ) -> None:
        response = await _post(client, _alert_request(), secret)

        assert response.status_code == status_code

    async def test_no_secret_configured(
        self, client: AsyncClient, mocker: MockerFixture
    ) -> None:
        mocker.patch.object(settings, "CHARGEBACK_STOP_RTE_SECRETS", [""])

        response = await _post(client, _alert_request(), "")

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
        self, amount: int, action: str, client: AsyncClient
    ) -> None:
        response = await _post(
            client, _alert_request(transaction_amount_in_cents=amount)
        )

        assert response.status_code == 200
        assert response.headers["content-type"] == "application/json"
        reply = response.json()
        assert reply["action"] == action
        assert reply["note"].startswith("Polar: ")

    async def test_rdr_request(self, client: AsyncClient) -> None:
        event = _alert_request(enrolment_type="VERIFI_RDR")
        event["type"] = "alert.decision.verifi_rdr"
        del event["data"]["integration_transaction_id"]

        response = await _post(client, event)

        assert response.json()["action"] == "REFUND"

    async def test_test_request(self, client: AsyncClient) -> None:
        response = await _post(
            client,
            _alert_request(is_test=True, integration_transaction_id="txn_test"),
        )

        assert response.status_code == 200
        assert response.json()["action"] == "REFUND"

    async def test_unknown_amount_uses_payment(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await create_payment(
            save_fixture, organization, processor_id="ch_large", amount=25_000
        )

        response = await _post(
            client,
            _alert_request(
                transaction_amount_in_cents=None,
                transaction_currency_code=None,
                integration_transaction_id="ch_large",
            ),
        )

        assert response.json()["action"] == "ACCEPT_DISPUTE"

    async def test_unknown_amount_without_payment(self, client: AsyncClient) -> None:
        response = await _post(
            client,
            _alert_request(
                transaction_amount_in_cents=None, transaction_currency_code=None
            ),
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
        client: AsyncClient,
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

        response = await _post(
            client,
            _alert_request(
                transaction_amount_in_cents=amount,
                transaction_currency_code="JPY",
                integration_transaction_id="ch_jpy",
            ),
        )

        assert response.json()["action"] == action

    async def test_slow_decision_falls_back_to_request_amount(
        self, client: AsyncClient, mocker: MockerFixture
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

        response = await _post(
            client, _alert_request(transaction_amount_in_cents=20_000)
        )

        assert response.status_code == 200
        assert response.json()["action"] == "ACCEPT_DISPUTE"


@pytest.mark.anyio
class TestOtherEvents:
    async def test_order_lookup(self, client: AsyncClient) -> None:
        event = {
            "id": "rtevt_lookup",
            "type": "lookup.order.verifi_order_insight",
            "data": {"type": "VERIFI_ORDER_INSIGHT"},
        }

        response = await _post(client, event)

        assert response.status_code == 200
        assert response.json() == {"order": None}

    async def test_unknown_type(self, client: AsyncClient) -> None:
        response = await _post(
            client, {"id": "rtevt_x", "type": "something.new", "data": {}}
        )

        assert response.status_code == 404
