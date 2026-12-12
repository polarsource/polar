import hashlib
import hmac
import json
import time

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.config import settings
from polar.external_event.repository import ExternalEventRepository
from polar.integrations.chargeback_stop.thresholds import REFUND_THRESHOLD_PER_CURRENCY
from polar.kit.currency import PresentmentCurrency
from polar.models.external_event import ExternalEventSource
from polar.postgres import AsyncSession

WEBHOOK_URL = "/v1/integrations/chargeback-stop/webhook"
REAL_TIME_URL = "/v1/integrations/chargeback-stop/real-time"


@pytest.mark.anyio
class TestWebhook:
    @pytest.mark.parametrize(
        ("secret", "status_code", "stored"),
        [
            pytest.param("", 401, False, id="empty_secret"),
            pytest.param("test_chargeback_stop_secret", 202, True, id="valid_secret"),
        ],
    )
    async def test_webhook_secret(
        self,
        secret: str,
        status_code: int,
        stored: bool,
        client: AsyncClient,
        session: AsyncSession,
        mocker: MockerFixture,
    ) -> None:
        mocker.patch(
            "polar.integrations.chargeback_stop.endpoints.settings.CHARGEBACK_STOP_WEBHOOK_SECRET",
            secret,
        )
        event = {"id": "evt_test", "type": "alert.created"}
        body = json.dumps(event).encode()
        ts = str(int(time.time()))
        sig = hmac.new(
            secret.encode(), f"{ts}.{body.decode()}".encode(), hashlib.sha512
        ).hexdigest()

        response = await client.post(
            WEBHOOK_URL,
            content=body,
            headers={"X-Signature": f"t={ts},v1={sig}"},
        )

        assert response.status_code == status_code
        repository = ExternalEventRepository.from_session(session)
        stored_event = await repository.get_by_source_and_external_id(
            ExternalEventSource.chargeback_stop, "evt_test"
        )
        assert (stored_event is not None) == stored
        if stored_event is not None:
            assert stored_event.data == event


@pytest.mark.anyio
class TestRealTime:
    @pytest.mark.parametrize(
        ("network", "currency", "amount", "action"),
        [
            ("verifi_rdr", "USD", 9999, "REFUND"),
            ("verifi_rdr", "USD", 10000, "ACCEPT_DISPUTE"),
            ("verifi_rdr", "USD", 10001, "ACCEPT_DISPUTE"),
            ("verifi_cdrn", "EUR", 9099, "REFUND"),
            ("verifi_cdrn", "EUR", 9100, "ACCEPT_DISPUTE"),
            ("ethoca_alert", "JPY", 15999, "REFUND"),
            ("ethoca_alert", "JPY", 16000, "ACCEPT_DISPUTE"),
            ("ethoca_alert", None, 10, "ACCEPT_DISPUTE"),
            ("verifi_cdrn", "USD", None, "ACCEPT_DISPUTE"),
            ("verifi_rdr", "XYZ", 1, "ACCEPT_DISPUTE"),
        ],
    )
    async def test_decision(
        self,
        client: AsyncClient,
        mocker: MockerFixture,
        network: str,
        currency: str | None,
        amount: int | None,
        action: str,
    ) -> None:
        secret = "rtsec_test"
        mocker.patch.object(settings, "CHARGEBACK_STOP_REAL_TIME_SECRET", secret)
        body = json.dumps(
            {
                "type": f"alert.decision.{network}",
                "api_version": "v1",
                "data": {
                    "transaction_currency_code": currency,
                    "transaction_amount_in_cents": amount,
                },
            }
        ).encode()
        ts = str(int(time.time()))
        signature = hmac.digest(
            secret.encode(), ts.encode() + b"." + body, "sha512"
        ).hex()

        response = await client.post(
            REAL_TIME_URL,
            content=body,
            headers={"X-Signature": f"t={ts},v1={signature}"},
        )

        assert response.status_code == 200
        assert response.json() == {"action": action}

    async def test_invalid_signature(
        self, client: AsyncClient, mocker: MockerFixture
    ) -> None:
        mocker.patch.object(settings, "CHARGEBACK_STOP_REAL_TIME_SECRET", "rtsec_test")
        response = await client.post(
            REAL_TIME_URL,
            content=b"{}",
            headers={"X-Signature": f"t={int(time.time())},v1=invalid"},
        )
        assert response.status_code == 401

    def test_presentment_currencies(self) -> None:
        assert set(REFUND_THRESHOLD_PER_CURRENCY) == set(PresentmentCurrency)
