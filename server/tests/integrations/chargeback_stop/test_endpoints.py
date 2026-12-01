import hashlib
import hmac
import json
import time

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.external_event.repository import ExternalEventRepository
from polar.models.external_event import ExternalEventSource
from polar.postgres import AsyncSession

WEBHOOK_URL = "/v1/integrations/chargeback-stop/webhook"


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
