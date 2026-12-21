import json
from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock, Mock

import httpx2
import pytest
from pytest_mock import MockerFixture

from polar.models import Customer, Organization, RevenueCatIntegration
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_customer

REPORT_URL = ("POST", "https://api.revenuecat.com/v1/receipts/external")
VERIFY_URL = (
    "PATCH",
    "https://api.revenuecat.com/v1/receipts/external/payments/polar-connection-check",
)


@pytest.fixture
def report_mock(http_mocks: dict[tuple[str, str], Mock]) -> Mock:
    mock = Mock(return_value=httpx2.Response(200, json={}))
    http_mocks[REPORT_URL] = mock
    return mock


@pytest.fixture
def verify_mock(http_mocks: dict[tuple[str, str], Mock]) -> Mock:
    mock = Mock(return_value=httpx2.Response(404, json={"code": 7259}))
    http_mocks[VERIFY_URL] = mock
    return mock


@pytest.fixture
def reports(report_mock: Mock) -> Callable[[], list[dict[str, Any]]]:
    return lambda: [
        json.loads(call.args[0].content) for call in report_mock.call_args_list
    ]


@pytest.fixture
async def integration(
    save_fixture: SaveFixture, organization: Organization
) -> RevenueCatIntegration:
    id = RevenueCatIntegration.generate_id()
    integration = RevenueCatIntegration(
        id=id,
        organization_id=organization.id,
        api_key_encrypted=await RevenueCatIntegration.encrypt_api_key(id, "sk_test"),
    )
    await save_fixture(integration)
    return integration


@pytest.fixture
async def app_customer(
    save_fixture: SaveFixture, organization: Organization
) -> Customer:
    return await create_customer(
        save_fixture,
        organization=organization,
        external_id="app-user",
        email="app@example.com",
        stripe_customer_id="STRIPE_APP_CUSTOMER",
    )


@pytest.fixture
def enqueue_job_mock(mocker: MockerFixture) -> MagicMock:
    return mocker.patch("polar.integrations.revenuecat.service.enqueue_job")
