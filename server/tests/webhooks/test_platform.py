import json
from unittest.mock import Mock

import httpx2
import pytest
from pytest_mock import MockerFixture

from polar.checkout.eventstream import CheckoutEvent
from polar.checkout.service import checkout as checkout_service
from polar.config import settings
from polar.models import (
    Organization,
    Platform,
    Product,
    Subscription,
    UserOrganization,
    WebhookEndpoint,
    WebhookEvent,
)
from polar.models.webhook_endpoint import WebhookEventType
from polar.postgres import AsyncSession
from polar.webhook.repository import WebhookDeliveryRepository
from polar.webhook.service import webhook as webhook_service
from polar.webhook.tasks import _rate_limit_key, _webhook_event_send
from tests.fixtures.database import SaveFixture
from tests.fixtures.notifications import DeliverEmails
from tests.fixtures.random_objects import create_checkout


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
        http_mocks: dict[tuple[str, str], Mock],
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
        assert _rate_limit_key(platform_endpoint) != _rate_limit_key(
            webhook_endpoint_organization
        )
        route = http_mocks["POST", platform_endpoint.url] = Mock(
            return_value=httpx2.Response(200)
        )
        await _webhook_event_send(session, webhook_event_id=event.id)
        organization.external_id = "changed"
        await _webhook_event_send(session, webhook_event_id=event.id, redeliver=True)
        assert route.call_count == 2
        assert json.loads(route.call_args.args[0].content) == payload
        deliveries = await WebhookDeliveryRepository.from_session(
            session
        ).get_all_by_event(event.id)
        assert len(deliveries) == 2
        for delivery in deliveries:
            assert delivery.platform_id == platform_endpoint.platform_id
            assert delivery.organization_id == organization.id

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

    async def test_platform_delivery_does_not_gate_checkout(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        platform_endpoint: WebhookEndpoint,
        mocker: MockerFixture,
    ) -> None:
        checkout = await create_checkout(save_fixture, products=[product])
        enqueue = mocker.patch("polar.webhook.service.enqueue_job")
        publish = mocker.patch("polar.checkout.service.publish_checkout_event")
        await checkout_service._after_checkout_updated(session, checkout)
        publish.assert_awaited_with(
            checkout.client_secret,
            CheckoutEvent.webhook_event_delivered,
            {"status": checkout.status},
        )
        enqueue.assert_called_once()
        event_id = enqueue.call_args.kwargs["webhook_event_id"]
        event = await session.get(WebhookEvent, event_id)
        assert event is not None
        event.succeeded = True
        other_publish = mocker.patch("polar.webhook.service.publish_checkout_event")
        await webhook_service.on_event_success(session, event_id)
        other_publish.assert_not_awaited()

    async def test_disable_without_notifying_merchants(
        self,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        platform_endpoint: WebhookEndpoint,
        mocker: MockerFixture,
        deliver_emails: DeliverEmails,
    ) -> None:
        mocker.patch.object(settings, "WEBHOOK_FAILURE_THRESHOLD", 1)
        event = WebhookEvent(
            organization=organization,
            webhook_endpoint=platform_endpoint,
            type=WebhookEventType.subscription_created,
            payload="{}",
            succeeded=False,
        )
        session.add(event)
        await session.flush()
        await webhook_service.on_event_failed(session, event.id)
        assert not platform_endpoint.enabled
        assert await deliver_emails() == []
