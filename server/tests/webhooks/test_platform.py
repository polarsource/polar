import json

import pytest
from pytest_mock import MockerFixture

from polar.models import (
    Organization,
    Platform,
    Subscription,
    WebhookEndpoint,
)
from polar.models.webhook_endpoint import WebhookEventType
from polar.postgres import AsyncSession
from polar.webhook.service import webhook as webhook_service


@pytest.mark.anyio
class TestPlatformDispatch:
    async def test_deliver_to_both_owners(
        self,
        session: AsyncSession,
        organization: Organization,
        subscription: Subscription,
        webhook_endpoint_organization: WebhookEndpoint,
        platform_endpoint: WebhookEndpoint,
        mocker: MockerFixture,
    ) -> None:
        enqueue = mocker.patch("polar.webhook.service.enqueue_job")
        publish = mocker.patch("polar.webhook.service.publish_webhook_event")
        webhook_endpoint_organization.events = [WebhookEventType.subscription_created]
        organization.external_id = "merchant_123"
        await session.flush()

        events = await webhook_service.send(
            session, organization, WebhookEventType.subscription_created, subscription
        )

        assert {event.webhook_endpoint_id for event in events} == {
            webhook_endpoint_organization.id,
            platform_endpoint.id,
        }
        assert len({event.id for event in events}) == 2
        assert enqueue.call_count == 2
        publish.assert_awaited_once()
        event = next(e for e in events if e.webhook_endpoint_id == platform_endpoint.id)
        assert event.organization_id == organization.id
        assert event.payload is not None
        payload = json.loads(event.payload)
        assert payload["organization_id"] == str(organization.id)
        assert payload["external_organization_id"] == "merchant_123"
        assert payload["event_id"] == str(event.id)

    @pytest.mark.parametrize("target", ["independent", "another_platform", "disabled"])
    async def test_no_matching_platform(
        self,
        session: AsyncSession,
        organization: Organization,
        subscription: Subscription,
        platform_endpoint: WebhookEndpoint,
        webhook_endpoint_organization: WebhookEndpoint,
        organization_second: Organization,
        target: str,
    ) -> None:
        webhook_endpoint_organization.organization = organization_second
        webhook_endpoint_organization.events = [WebhookEventType.subscription_created]
        if target == "disabled":
            platform_endpoint.enabled = False
        else:
            organization.platform = (
                Platform(name="Other") if target == "another_platform" else None
            )
        await session.flush()
        events = await webhook_service.send(
            session, organization, WebhookEventType.subscription_created, subscription
        )
        assert events == []
