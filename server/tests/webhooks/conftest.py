from datetime import timedelta

import pytest

from polar.kit.utils import utc_now
from polar.models import (
    Organization,
    User,
    WebhookDelivery,
    WebhookEndpoint,
    WebhookEvent,
)
from polar.models.webhook_endpoint import WebhookEventType, WebhookFormat
from polar.version import CURRENT_API_VERSION
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import webhook_endpoint_secret


@pytest.fixture
async def webhook_endpoint_user(
    save_fixture: SaveFixture, user: User
) -> WebhookEndpoint:
    endpoint = WebhookEndpoint(
        url="https://example.com/foo",
        format=WebhookFormat.raw,
        user_id=user.id,
        **await webhook_endpoint_secret("foobar"),
    )
    await save_fixture(endpoint)
    return endpoint


@pytest.fixture
async def webhook_event_user(
    save_fixture: SaveFixture,
    webhook_endpoint_user: WebhookEndpoint,
) -> WebhookEvent:
    event = WebhookEvent(
        webhook_endpoint_id=webhook_endpoint_user.id,
        last_http_code=200,
        succeeded=True,
        type=WebhookEventType.customer_created,
        api_version=CURRENT_API_VERSION,
        payload='{"foo":"bar"}',
    )
    await save_fixture(event)
    return event


@pytest.fixture
async def webhook_endpoint_organization(
    save_fixture: SaveFixture, organization: Organization
) -> WebhookEndpoint:
    endpoint = WebhookEndpoint(
        url="https://example.com/foo",
        format=WebhookFormat.raw,
        organization_id=organization.id,
        **await webhook_endpoint_secret("foobar"),
    )
    await save_fixture(endpoint)
    return endpoint


@pytest.fixture
async def webhook_event_organization(
    save_fixture: SaveFixture,
    webhook_endpoint_organization: WebhookEndpoint,
) -> WebhookEvent:
    event = WebhookEvent(
        webhook_endpoint_id=webhook_endpoint_organization.id,
        last_http_code=200,
        succeeded=True,
        type=WebhookEventType.customer_created,
        api_version=CURRENT_API_VERSION,
        payload='{"foo":"bar"}',
    )
    await save_fixture(event)
    return event


@pytest.fixture
async def webhook_delivery(
    save_fixture: SaveFixture,
    webhook_endpoint_organization: WebhookEndpoint,
    webhook_event_organization: WebhookEvent,
) -> WebhookDelivery:
    delivery = WebhookDelivery(
        webhook_endpoint_id=webhook_endpoint_organization.id,
        webhook_event_id=webhook_event_organization.id,
        organization_id=webhook_endpoint_organization.organization_id,
        http_code=200,
        succeeded=True,
    )
    await save_fixture(delivery)
    return delivery


@pytest.fixture
async def webhook_endpoint_mcp(
    save_fixture: SaveFixture, organization: Organization
) -> WebhookEndpoint:
    endpoint = WebhookEndpoint(
        url="https://example.com/mcp",
        format=WebhookFormat.mcp,
        organization_id=organization.id,
        **await webhook_endpoint_secret("foobar"),
        events=[WebhookEventType.subscription_created],
        expires_at=utc_now() + timedelta(hours=1),
    )
    await save_fixture(endpoint)
    return endpoint


@pytest.fixture
async def webhook_endpoint_agent_callback(
    save_fixture: SaveFixture, organization: Organization
) -> WebhookEndpoint:
    endpoint = WebhookEndpoint(
        url="https://agent.example.com/polar/spt",
        format=WebhookFormat.mcp,
        organization_id=organization.id,
        **await webhook_endpoint_secret("foobar"),
        events=[WebhookEventType("subscription.shared_payment_token_required")],
    )
    await save_fixture(endpoint)
    return endpoint
