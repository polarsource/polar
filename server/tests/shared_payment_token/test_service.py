import json
import uuid
from typing import Any
from unittest.mock import MagicMock, Mock

import dramatiq
import httpx2
import pytest
from dramatiq import Retry
from pytest_mock import MockerFixture
from standardwebhooks.webhooks import Webhook as StandardWebhook

from polar.models import Customer, PaymentMethod
from polar.models.payment_method import SHARED_PAYMENT_TOKEN_TYPE
from polar.payment_method.service import payment_method as payment_method_service
from polar.postgres import AsyncSession
from polar.shared_payment_token.service import (
    shared_payment_token as shared_payment_token_service,
)
from polar.webhook.constants import MCP_WEBHOOK_MAX_DELIVERIES
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_payment_method

AGENT_CALLBACK_URL = "https://agent.example.com/polar/spt"
AGENT_CALLBACK_SECRET = "whsec_" + "a" * 32
EVENT_ID = uuid.uuid4()
TIMESTAMP = "2026-12-15T10:00:00+00:00"
DATA = {
    "subscription_id": str(uuid.uuid4()),
    "order_id": str(uuid.uuid4()),
    "shared_payment_token_id": "spt_123",
    "reason": "declined",
}


@pytest.fixture
def stripe_service_mock(mocker: MockerFixture) -> MagicMock:
    mock = mocker.patch(
        "polar.shared_payment_token.service.stripe_service", autospec=True
    )
    mock.get_shared_payment_granted_token.return_value = {
        "id": "spt_123",
        "shared_metadata": {
            "polar_callback_url": AGENT_CALLBACK_URL,
            "polar_callback_secret": AGENT_CALLBACK_SECRET,
        },
    }
    return mock


@pytest.fixture
async def payment_method(
    save_fixture: SaveFixture, customer: Customer
) -> PaymentMethod:
    return await create_payment_method(
        save_fixture,
        customer=customer,
        processor_id="spt_123",
        type=SHARED_PAYMENT_TOKEN_TYPE,
    )


async def send_callback(session: AsyncSession) -> None:
    await shared_payment_token_service.send_callback(
        session,
        shared_payment_token_id="spt_123",
        event_id=EVENT_ID,
        timestamp=TIMESTAMP,
        data=DATA,
    )


@pytest.mark.anyio
class TestSendCallback:
    async def test_signed_body(
        self,
        session: AsyncSession,
        http_mocks: dict[tuple[str, str], Mock],
        stripe_service_mock: MagicMock,
        payment_method: PaymentMethod,
    ) -> None:
        route = http_mocks["POST", AGENT_CALLBACK_URL] = Mock(
            return_value=httpx2.Response(200)
        )

        await send_callback(session)

        request = route.call_args.args[0]
        assert json.loads(request.content) == {
            "eventId": str(EVENT_ID),
            "name": "subscription.shared_payment_token_required",
            "timestamp": TIMESTAMP,
            "data": DATA,
            "cursor": None,
        }
        assert request.headers["webhook-id"] == str(EVENT_ID)
        StandardWebhook(AGENT_CALLBACK_SECRET).verify(request.content, request.headers)
        assert payment_method.method_metadata == {}

    async def test_failure_retries(
        self,
        session: AsyncSession,
        http_mocks: dict[tuple[str, str], Mock],
        stripe_service_mock: MagicMock,
    ) -> None:
        http_mocks["POST", AGENT_CALLBACK_URL] = Mock(return_value=httpx2.Response(500))

        with pytest.raises(Retry):
            await send_callback(session)

    @pytest.mark.parametrize(
        ("status_code", "retries", "disabled"),
        [
            pytest.param(500, MCP_WEBHOOK_MAX_DELIVERIES - 1, False, id="last_attempt"),
            pytest.param(413, 0, False, id="too_large"),
            pytest.param(410, 0, True, id="gone"),
        ],
    )
    async def test_failure_stops(
        self,
        status_code: int,
        retries: int,
        disabled: bool,
        session: AsyncSession,
        http_mocks: dict[tuple[str, str], Mock],
        stripe_service_mock: MagicMock,
        current_message: dramatiq.Message[Any],
        payment_method: PaymentMethod,
    ) -> None:
        current_message.options["retries"] = retries
        http_mocks["POST", AGENT_CALLBACK_URL] = Mock(
            return_value=httpx2.Response(status_code)
        )

        await send_callback(session)

        assert (
            payment_method.method_metadata.get("callback_disabled", False) is disabled
        )

    async def test_disabled(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        payment_method: PaymentMethod,
    ) -> None:
        payment_method.method_metadata = {"callback_disabled": True}
        await save_fixture(payment_method)

        await send_callback(session)

        stripe_service_mock.get_shared_payment_granted_token.assert_not_called()

    async def test_token_accepted_again(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        payment_method.method_metadata = {"callback_disabled": True}
        await save_fixture(payment_method)

        updated = await payment_method_service.upsert_from_shared_payment_token(
            session, customer, "spt_123"
        )

        assert updated.id == payment_method.id
        assert updated.method_metadata == {}
