import json
import uuid
from unittest.mock import MagicMock, Mock

import httpx2
import pytest
from dramatiq import Retry
from pytest_mock import MockerFixture
from redis.exceptions import RedisError
from sqlalchemy import select

from polar.config import settings
from polar.kit.encryption import EncryptedString
from polar.kit.versioning import api_version_context
from polar.models import (
    Notification,
    NotificationEvent,
    Organization,
    Subscription,
    User,
    UserOrganization,
    WebhookEndpoint,
    WebhookEvent,
)
from polar.models.user_organization import OrganizationRole
from polar.models.webhook_endpoint import WebhookEventType
from polar.organization.schemas import Organization as OrganizationSchema
from polar.postgres import AsyncSession
from polar.redis import Redis
from polar.subscription.schemas import Subscription as SubscriptionSchema
from polar.version import CURRENT_API_VERSION
from polar.webhook.repository import WebhookDeliveryRepository
from polar.webhook.service import webhook as webhook_service
from polar.webhook.tasks import (
    RATE_LIMIT_COOLDOWN_DEFAULT_SECONDS,
    _rate_limit_key,
    _signing_secrets,
    _webhook_event_failed_debounce_key,
    _webhook_event_send,
    get_cached_signing_secret,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.notifications import DeliverEmails, assert_default_sender_emails


@pytest.fixture
def enqueue_job_mock(mocker: MockerFixture) -> MagicMock:
    return mocker.patch("polar.webhook.tasks.enqueue_job")


@pytest.mark.anyio
class TestWebhookEventSend:
    async def test_disabled_endpoint_skips_send(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        webhook_endpoint_organization: WebhookEndpoint,
    ) -> None:
        # Disable the endpoint
        webhook_endpoint_organization.enabled = False
        await save_fixture(webhook_endpoint_organization)

        # Create an event for the disabled endpoint
        event = WebhookEvent(
            organization_id=webhook_endpoint_organization.organization_id,
            webhook_endpoint_id=webhook_endpoint_organization.id,
            type=WebhookEventType.customer_created,
            api_version=CURRENT_API_VERSION,
            payload='{"foo":"bar"}',
        )
        await save_fixture(event)

        # Send should skip without error
        await _webhook_event_send(session, webhook_event_id=event.id)

        # Event should not be marked as succeeded or failed
        await session.refresh(event)
        assert event.succeeded is None

    async def test_missing_event_skips_send(self, session: AsyncSession) -> None:
        await _webhook_event_send(session, webhook_event_id=uuid.uuid4())

    async def test_mcp_envelope_and_headers(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        http_mocks: dict[tuple[str, str], Mock],
        organization: Organization,
        subscription: Subscription,
        webhook_endpoint_mcp: WebhookEndpoint,
    ) -> None:
        mocker.patch("polar.webhook.service.enqueue_job")
        route = http_mocks["POST", webhook_endpoint_mcp.url] = Mock(
            return_value=httpx2.Response(200)
        )
        [event] = await webhook_service.send(
            session, organization, WebhookEventType.subscription_created, subscription
        )
        event_id, timestamp = event.id, event.created_at

        await _webhook_event_send(session, webhook_event_id=event_id)

        with api_version_context(CURRENT_API_VERSION):
            expected_data = SubscriptionSchema.model_validate(subscription).model_dump(
                mode="json"
            )
        request = route.call_args.args[0]
        assert json.loads(request.content) == {
            "eventId": str(event_id),
            "name": "subscription.created",
            "timestamp": timestamp.isoformat(),
            "data": expected_data,
            "cursor": None,
        }
        assert request.headers["webhook-id"] == str(event_id)
        assert request.headers["X-MCP-Subscription-Id"] == str(webhook_endpoint_mcp.id)

    async def test_mcp_gone_soft_deletes_endpoint(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        http_mocks: dict[tuple[str, str], Mock],
        enqueue_job_mock: MagicMock,
        webhook_endpoint_mcp: WebhookEndpoint,
    ) -> None:
        http_mocks["POST", webhook_endpoint_mcp.url] = Mock(
            return_value=httpx2.Response(410)
        )
        event = WebhookEvent(
            organization_id=webhook_endpoint_mcp.organization_id,
            webhook_endpoint=webhook_endpoint_mcp,
            type=WebhookEventType.subscription_created,
            api_version=CURRENT_API_VERSION,
            payload='{"foo":"bar"}',
        )
        await save_fixture(event)

        await _webhook_event_send(session, webhook_event_id=event.id)

        await session.refresh(event)
        await session.refresh(webhook_endpoint_mcp)
        assert event.succeeded is False
        assert webhook_endpoint_mcp.deleted_at is not None
        enqueue_job_mock.assert_not_called()

    async def test_mcp_payload_too_large_does_not_retry(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        http_mocks: dict[tuple[str, str], Mock],
        enqueue_job_mock: MagicMock,
        webhook_endpoint_mcp: WebhookEndpoint,
    ) -> None:
        http_mocks["POST", webhook_endpoint_mcp.url] = Mock(
            return_value=httpx2.Response(413)
        )
        event = WebhookEvent(
            organization_id=webhook_endpoint_mcp.organization_id,
            webhook_endpoint=webhook_endpoint_mcp,
            type=WebhookEventType.subscription_created,
            api_version=CURRENT_API_VERSION,
            payload='{"foo":"bar"}',
        )
        await save_fixture(event)

        await _webhook_event_send(session, webhook_event_id=event.id)

        await session.refresh(event)
        assert event.succeeded is False
        enqueue_job_mock.assert_called_once_with(
            "webhook_event.failed",
            webhook_event_id=event.id,
            webhook_endpoint_id=webhook_endpoint_mcp.id,
        )

    async def test_rate_limited_sets_cooldown(
        self,
        session: AsyncSession,
        redis: Redis,
        http_mocks: dict[tuple[str, str], Mock],
        webhook_endpoint_organization: WebhookEndpoint,
        save_fixture: SaveFixture,
    ) -> None:
        event = WebhookEvent(
            organization_id=webhook_endpoint_organization.organization_id,
            webhook_endpoint=webhook_endpoint_organization,
            type=WebhookEventType.customer_created,
            api_version=CURRENT_API_VERSION,
            payload='{"foo":"bar"}',
        )
        await save_fixture(event)
        http_mocks["POST", webhook_endpoint_organization.url] = Mock(
            return_value=httpx2.Response(429, headers={"Retry-After": "120"})
        )

        with pytest.raises(Retry):
            await _webhook_event_send(session, webhook_event_id=event.id)

        assert await redis.ttl(_rate_limit_key(webhook_endpoint_organization)) == 120

    async def test_rate_limited_until_max_deliveries_fails_permanently(
        self,
        session: AsyncSession,
        redis: Redis,
        http_mocks: dict[tuple[str, str], Mock],
        webhook_endpoint_organization: WebhookEndpoint,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
    ) -> None:
        event = WebhookEvent(
            organization_id=webhook_endpoint_organization.organization_id,
            webhook_endpoint=webhook_endpoint_organization,
            type=WebhookEventType.customer_created,
            api_version=CURRENT_API_VERSION,
            payload='{"foo":"bar"}',
        )
        await save_fixture(event)
        route = http_mocks["POST", webhook_endpoint_organization.url] = Mock(
            return_value=httpx2.Response(429, headers={"Retry-After": "30"})
        )
        rate_limit_key = _rate_limit_key(webhook_endpoint_organization)

        for _ in range(settings.WEBHOOK_MAX_RETRIES - 1):
            await redis.delete(rate_limit_key)
            with pytest.raises(Retry):
                await _webhook_event_send(session, webhook_event_id=event.id)

        await redis.delete(rate_limit_key)
        await _webhook_event_send(session, webhook_event_id=event.id)

        assert route.call_count == settings.WEBHOOK_MAX_RETRIES
        delivery_repository = WebhookDeliveryRepository.from_session(session)
        deliveries = await delivery_repository.get_all_by_event(event.id)
        assert len(deliveries) == settings.WEBHOOK_MAX_RETRIES
        assert all(d.succeeded is False and d.http_code == 429 for d in deliveries)
        assert event.succeeded is False
        enqueue_job_mock.assert_called_once_with(
            "webhook_event.failed",
            webhook_event_id=event.id,
            webhook_endpoint_id=webhook_endpoint_organization.id,
        )

    async def test_cooldown_reenqueues_without_sending_or_retrying(
        self,
        session: AsyncSession,
        redis: Redis,
        http_mocks: dict[tuple[str, str], Mock],
        webhook_endpoint_organization: WebhookEndpoint,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
    ) -> None:
        event = WebhookEvent(
            organization_id=webhook_endpoint_organization.organization_id,
            webhook_endpoint=webhook_endpoint_organization,
            type=WebhookEventType.customer_created,
            api_version=CURRENT_API_VERSION,
            payload='{"foo":"bar"}',
        )
        await save_fixture(event)
        route = http_mocks["POST", webhook_endpoint_organization.url] = Mock(
            return_value=httpx2.Response(200)
        )
        await redis.set(_rate_limit_key(webhook_endpoint_organization), 1, ex=60)

        await _webhook_event_send(session, webhook_event_id=event.id, redeliver=True)

        enqueue_job_mock.assert_called_once()
        args, kwargs = enqueue_job_mock.call_args
        assert args == ("webhook_event.send",)
        assert kwargs["webhook_event_id"] == event.id
        assert kwargs["redeliver"] is True
        assert 0 < kwargs["delay"] <= 60_000
        route.assert_not_called()
        delivery_repository = WebhookDeliveryRepository.from_session(session)
        assert await delivery_repository.count_by_event(event.id) == 0

    async def test_cooldown_does_not_defer_disabled_endpoint(
        self,
        session: AsyncSession,
        redis: Redis,
        webhook_endpoint_organization: WebhookEndpoint,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
    ) -> None:
        webhook_endpoint_organization.enabled = False
        await save_fixture(webhook_endpoint_organization)
        event = WebhookEvent(
            organization_id=webhook_endpoint_organization.organization_id,
            webhook_endpoint=webhook_endpoint_organization,
            type=WebhookEventType.customer_created,
            api_version=CURRENT_API_VERSION,
            payload='{"foo":"bar"}',
        )
        await save_fixture(event)
        await redis.set(_rate_limit_key(webhook_endpoint_organization), 1, ex=60)

        await _webhook_event_send(session, webhook_event_id=event.id)

        enqueue_job_mock.assert_not_called()
        assert event.skipped is True

    async def test_rate_limited_nan_retry_after_uses_default(
        self,
        session: AsyncSession,
        redis: Redis,
        http_mocks: dict[tuple[str, str], Mock],
        webhook_endpoint_organization: WebhookEndpoint,
        save_fixture: SaveFixture,
    ) -> None:
        event = WebhookEvent(
            organization_id=webhook_endpoint_organization.organization_id,
            webhook_endpoint=webhook_endpoint_organization,
            type=WebhookEventType.customer_created,
            api_version=CURRENT_API_VERSION,
            payload='{"foo":"bar"}',
        )
        await save_fixture(event)
        http_mocks["POST", webhook_endpoint_organization.url] = Mock(
            return_value=httpx2.Response(429, headers={"Retry-After": "nan"})
        )

        with pytest.raises(Retry):
            await _webhook_event_send(session, webhook_event_id=event.id)

        assert (
            await redis.ttl(_rate_limit_key(webhook_endpoint_organization))
            == RATE_LIMIT_COOLDOWN_DEFAULT_SECONDS
        )
        delivery_repository = WebhookDeliveryRepository.from_session(session)
        assert await delivery_repository.count_by_event(event.id) == 1

    async def test_rate_limited_zero_retry_after_skips_cooldown(
        self,
        session: AsyncSession,
        redis: Redis,
        http_mocks: dict[tuple[str, str], Mock],
        webhook_endpoint_organization: WebhookEndpoint,
        save_fixture: SaveFixture,
    ) -> None:
        event = WebhookEvent(
            organization_id=webhook_endpoint_organization.organization_id,
            webhook_endpoint=webhook_endpoint_organization,
            type=WebhookEventType.customer_created,
            api_version=CURRENT_API_VERSION,
            payload='{"foo":"bar"}',
        )
        await save_fixture(event)
        http_mocks["POST", webhook_endpoint_organization.url] = Mock(
            return_value=httpx2.Response(429, headers={"Retry-After": "0"})
        )

        with pytest.raises(Retry):
            await _webhook_event_send(session, webhook_event_id=event.id)

        assert await redis.exists(_rate_limit_key(webhook_endpoint_organization)) == 0
        delivery_repository = WebhookDeliveryRepository.from_session(session)
        assert await delivery_repository.count_by_event(event.id) == 1

    async def test_rate_limited_preserves_longer_existing_cooldown(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        http_mocks: dict[tuple[str, str], Mock],
        webhook_endpoint_organization: WebhookEndpoint,
        save_fixture: SaveFixture,
    ) -> None:
        event = WebhookEvent(
            organization_id=webhook_endpoint_organization.organization_id,
            webhook_endpoint=webhook_endpoint_organization,
            type=WebhookEventType.customer_created,
            api_version=CURRENT_API_VERSION,
            payload='{"foo":"bar"}',
        )
        await save_fixture(event)
        key = _rate_limit_key(webhook_endpoint_organization)
        http_mocks["POST", webhook_endpoint_organization.url] = Mock(
            return_value=httpx2.Response(429, headers={"Retry-After": "30"})
        )
        original_pttl = redis.pttl

        async def pttl_then_populate(k: str) -> int:
            result = await original_pttl(k)
            await redis.set(key, 1, ex=120)
            return result

        mocker.patch.object(redis, "pttl", side_effect=pttl_then_populate)

        with pytest.raises(Retry):
            await _webhook_event_send(session, webhook_event_id=event.id)

        ttl = await redis.ttl(key)
        assert 100 < ttl <= 120

    async def test_rate_limited_extends_shorter_existing_cooldown(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        http_mocks: dict[tuple[str, str], Mock],
        webhook_endpoint_organization: WebhookEndpoint,
        save_fixture: SaveFixture,
    ) -> None:
        event = WebhookEvent(
            organization_id=webhook_endpoint_organization.organization_id,
            webhook_endpoint=webhook_endpoint_organization,
            type=WebhookEventType.customer_created,
            api_version=CURRENT_API_VERSION,
            payload='{"foo":"bar"}',
        )
        await save_fixture(event)
        key = _rate_limit_key(webhook_endpoint_organization)
        http_mocks["POST", webhook_endpoint_organization.url] = Mock(
            return_value=httpx2.Response(429, headers={"Retry-After": "120"})
        )
        original_pttl = redis.pttl

        async def pttl_then_populate(k: str) -> int:
            result = await original_pttl(k)
            await redis.set(key, 1, ex=30)
            return result

        mocker.patch.object(redis, "pttl", side_effect=pttl_then_populate)

        with pytest.raises(Retry):
            await _webhook_event_send(session, webhook_event_id=event.id)

        ttl = await redis.ttl(key)
        assert 100 < ttl <= 120

    async def test_rate_limited_redis_error_still_records_delivery(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        http_mocks: dict[tuple[str, str], Mock],
        webhook_endpoint_organization: WebhookEndpoint,
        save_fixture: SaveFixture,
    ) -> None:
        event = WebhookEvent(
            organization_id=webhook_endpoint_organization.organization_id,
            webhook_endpoint=webhook_endpoint_organization,
            type=WebhookEventType.customer_created,
            api_version=CURRENT_API_VERSION,
            payload='{"foo":"bar"}',
        )
        await save_fixture(event)
        http_mocks["POST", webhook_endpoint_organization.url] = Mock(
            return_value=httpx2.Response(429, headers={"Retry-After": "120"})
        )
        mocker.patch.object(
            redis, "pipeline", side_effect=RedisError("Redis unavailable")
        )

        with pytest.raises(Retry):
            await _webhook_event_send(session, webhook_event_id=event.id)

        delivery_repository = WebhookDeliveryRepository.from_session(session)
        assert await delivery_repository.count_by_event(event.id) == 1


async def _exhaust_endpoint(
    save_fixture: SaveFixture, endpoint: WebhookEndpoint
) -> WebhookEvent:
    """Fails as many events as it takes to disable the endpoint, returns the last."""
    for _ in range(settings.WEBHOOK_FAILURE_THRESHOLD):
        event = WebhookEvent(
            organization_id=endpoint.organization_id,
            webhook_endpoint_id=endpoint.id,
            type=WebhookEventType.customer_created,
            api_version=CURRENT_API_VERSION,
            payload='{"foo":"bar"}',
            succeeded=False,
        )
        await save_fixture(event)
    return event


@pytest.mark.anyio
class TestOnEventFailed:
    async def test_disables_endpoint_after_threshold_failures(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        webhook_endpoint_organization: WebhookEndpoint,
    ) -> None:
        # Create multiple failed events
        events = []
        for i in range(settings.WEBHOOK_FAILURE_THRESHOLD):
            event = WebhookEvent(
                organization_id=webhook_endpoint_organization.organization_id,
                webhook_endpoint_id=webhook_endpoint_organization.id,
                type=WebhookEventType.customer_created,
                api_version=CURRENT_API_VERSION,
                payload='{"foo":"bar"}',
                succeeded=False,
            )
            await save_fixture(event)
            events.append(event)

        # Trigger the failure handler
        await webhook_service.on_event_failed(session, events[-1].id)

        # Check that the endpoint is now disabled
        await session.refresh(webhook_endpoint_organization)
        assert webhook_endpoint_organization.enabled is False

    async def test_does_not_disable_endpoint_below_threshold(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        webhook_endpoint_organization: WebhookEndpoint,
    ) -> None:
        # Create fewer failed events than threshold
        events = []
        for i in range(settings.WEBHOOK_FAILURE_THRESHOLD - 1):
            event = WebhookEvent(
                organization_id=webhook_endpoint_organization.organization_id,
                webhook_endpoint_id=webhook_endpoint_organization.id,
                type=WebhookEventType.customer_created,
                api_version=CURRENT_API_VERSION,
                payload='{"foo":"bar"}',
                succeeded=False,
            )
            await save_fixture(event)
            events.append(event)

        # Trigger the failure handler
        await webhook_service.on_event_failed(session, events[-1].id)

        # Check that the endpoint is still enabled
        await session.refresh(webhook_endpoint_organization)
        assert webhook_endpoint_organization.enabled is True

    async def test_does_not_disable_with_mixed_results(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        webhook_endpoint_organization: WebhookEndpoint,
    ) -> None:
        # Create failed events
        events = []
        for i in range(settings.WEBHOOK_FAILURE_THRESHOLD - 2):
            event = WebhookEvent(
                organization_id=webhook_endpoint_organization.organization_id,
                webhook_endpoint_id=webhook_endpoint_organization.id,
                type=WebhookEventType.customer_created,
                api_version=CURRENT_API_VERSION,
                payload='{"foo":"bar"}',
                succeeded=False,
            )
            await save_fixture(event)
            events.append(event)

        # Add a successful event in the middle
        success_event = WebhookEvent(
            organization_id=webhook_endpoint_organization.organization_id,
            webhook_endpoint_id=webhook_endpoint_organization.id,
            type=WebhookEventType.customer_created,
            api_version=CURRENT_API_VERSION,
            payload='{"foo":"bar"}',
            succeeded=True,
        )
        await save_fixture(success_event)

        # Add more failed events
        for i in range(2):
            event = WebhookEvent(
                organization_id=webhook_endpoint_organization.organization_id,
                webhook_endpoint_id=webhook_endpoint_organization.id,
                type=WebhookEventType.customer_created,
                api_version=CURRENT_API_VERSION,
                payload='{"foo":"bar"}',
                succeeded=False,
            )
            await save_fixture(event)
            events.append(event)

        # Trigger the failure handler
        await webhook_service.on_event_failed(session, events[-1].id)

        # Check that the endpoint is still enabled (success broke the streak)
        await session.refresh(webhook_endpoint_organization)
        assert webhook_endpoint_organization.enabled is True

    async def test_ignores_already_disabled_endpoint(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        webhook_endpoint_organization: WebhookEndpoint,
    ) -> None:
        # Disable the endpoint first
        webhook_endpoint_organization.enabled = False
        await save_fixture(webhook_endpoint_organization)

        # Create a failed event
        event = WebhookEvent(
            organization_id=webhook_endpoint_organization.organization_id,
            webhook_endpoint_id=webhook_endpoint_organization.id,
            type=WebhookEventType.customer_created,
            api_version=CURRENT_API_VERSION,
            payload='{"foo":"bar"}',
            succeeded=False,
        )
        await save_fixture(event)

        # Trigger the failure handler
        await webhook_service.on_event_failed(session, event.id)

        # Endpoint should remain disabled
        await session.refresh(webhook_endpoint_organization)
        assert webhook_endpoint_organization.enabled is False

    async def test_disables_endpoint_ignoring_pending_events(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        webhook_endpoint_organization: WebhookEndpoint,
    ) -> None:
        # Create threshold number of failed events
        events = []
        for i in range(settings.WEBHOOK_FAILURE_THRESHOLD):
            event = WebhookEvent(
                organization_id=webhook_endpoint_organization.organization_id,
                webhook_endpoint_id=webhook_endpoint_organization.id,
                type=WebhookEventType.customer_created,
                api_version=CURRENT_API_VERSION,
                payload='{"foo":"bar"}',
                succeeded=False,
            )
            await save_fixture(event)
            events.append(event)

        # Add some pending events (succeeded=None) - these should be ignored
        for i in range(5):
            pending_event = WebhookEvent(
                organization_id=webhook_endpoint_organization.organization_id,
                webhook_endpoint_id=webhook_endpoint_organization.id,
                type=WebhookEventType.customer_created,
                api_version=CURRENT_API_VERSION,
                payload='{"foo":"bar"}',
                succeeded=None,
            )
            await save_fixture(pending_event)

        # Trigger the failure handler on one of the failed events
        await webhook_service.on_event_failed(session, events[-1].id)

        # Check that the endpoint is disabled (pending events should not block this)
        await session.refresh(webhook_endpoint_organization)
        assert webhook_endpoint_organization.enabled is False

    async def test_marks_pending_events_as_skipped_when_disabled(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        webhook_endpoint_organization: WebhookEndpoint,
    ) -> None:
        # Create threshold number of failed events
        events = []
        for i in range(settings.WEBHOOK_FAILURE_THRESHOLD):
            event = WebhookEvent(
                organization_id=webhook_endpoint_organization.organization_id,
                webhook_endpoint_id=webhook_endpoint_organization.id,
                type=WebhookEventType.customer_created,
                api_version=CURRENT_API_VERSION,
                payload='{"foo":"bar"}',
                succeeded=False,
            )
            await save_fixture(event)
            events.append(event)

        # Add some pending events (succeeded=None)
        pending_events = []
        for i in range(3):
            pending_event = WebhookEvent(
                organization_id=webhook_endpoint_organization.organization_id,
                webhook_endpoint_id=webhook_endpoint_organization.id,
                type=WebhookEventType.customer_created,
                api_version=CURRENT_API_VERSION,
                payload='{"foo":"bar"}',
                succeeded=None,
                skipped=False,
            )
            await save_fixture(pending_event)
            pending_events.append(pending_event)

        # Trigger the failure handler
        await webhook_service.on_event_failed(session, events[-1].id)

        # Check that the endpoint is disabled
        await session.refresh(webhook_endpoint_organization)
        assert webhook_endpoint_organization.enabled is False

        # Check that pending events are now marked as skipped
        for pending_event in pending_events:
            await session.refresh(pending_event)
            assert pending_event.skipped is True

    async def test_emails_every_member(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        member_by_role_settings_off: dict[OrganizationRole, User],
        webhook_endpoint_organization: WebhookEndpoint,
        deliver_emails: DeliverEmails,
    ) -> None:
        event = await _exhaust_endpoint(save_fixture, webhook_endpoint_organization)

        await webhook_service.on_event_failed(session, event.id)

        assert_default_sender_emails(
            await deliver_emails(),
            member_by_role_settings_off.values(),
            template="webhook_endpoint_disabled",
            subject=f"Webhook endpoint disabled for {organization.name}",
            props={
                "organization": OrganizationSchema.model_validate(
                    organization
                ).model_dump(mode="json"),
                "webhook_endpoint_url": "https://example.com/foo",
                "dashboard_url": (
                    f"{settings.FRONTEND_BASE_URL}/dashboard/{organization.slug}"
                    "/settings/webhooks"
                ),
            },
        )

    async def test_endpoint_disabled_again_notifies_again(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        webhook_endpoint_organization: WebhookEndpoint,
        deliver_emails: DeliverEmails,
    ) -> None:
        endpoint = webhook_endpoint_organization
        event = await _exhaust_endpoint(save_fixture, endpoint)

        sent = []
        for enabled in (True, False, True):
            endpoint.enabled = enabled
            await save_fixture(endpoint)
            await webhook_service.on_event_failed(session, event.id)
            sent.append(len(await deliver_emails()))

        assert sent == [1, 0, 1]
        events = (await session.scalars(select(NotificationEvent))).all()
        assert {event.type for event in events} == {"webhook_endpoint_disabled"}
        assert {event.organization_id for event in events} == {organization.id}
        assert len({event.dedup_key for event in events}) == 2
        assert all(event.dedup_key.startswith(f"{endpoint.id}:") for event in events)
        inbox = (await session.scalars(select(Notification.user_id))).all()
        assert inbox == [user_organization.user_id] * 2

    async def test_soft_deletes_mcp_endpoint_without_email(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        webhook_endpoint_mcp: WebhookEndpoint,
        deliver_emails: DeliverEmails,
    ) -> None:
        for _ in range(settings.WEBHOOK_FAILURE_THRESHOLD):
            event = WebhookEvent(
                organization_id=webhook_endpoint_mcp.organization_id,
                webhook_endpoint=webhook_endpoint_mcp,
                type=WebhookEventType.subscription_created,
                api_version=CURRENT_API_VERSION,
                payload='{"foo":"bar"}',
                succeeded=False,
            )
            await save_fixture(event)

        await webhook_service.on_event_failed(session, event.id)

        assert webhook_endpoint_mcp.deleted_at is not None
        assert webhook_endpoint_mcp.enabled is True
        assert await deliver_emails() == []


class TestWebhookEventFailedDebounceKey:
    def test_collapses_concurrent_events_for_same_endpoint(self) -> None:
        endpoint_id = uuid.uuid4()
        first = _webhook_event_failed_debounce_key(uuid.uuid4(), endpoint_id)
        second = _webhook_event_failed_debounce_key(uuid.uuid4(), endpoint_id)
        assert first == second

    def test_no_key_without_endpoint(self) -> None:
        assert _webhook_event_failed_debounce_key(uuid.uuid4()) is None


async def _build_endpoint(secret: str) -> WebhookEndpoint:
    id = WebhookEndpoint.generate_id()
    return WebhookEndpoint(
        id=id, secret_encrypted=await WebhookEndpoint.encrypt_secret(id, secret)
    )


@pytest.mark.anyio
class TestGetCachedSigningSecret:
    @pytest.fixture(autouse=True)
    def clear_cache(self) -> None:
        _signing_secrets.clear()

    async def test_decrypts_once_per_ciphertext(self, mocker: MockerFixture) -> None:
        decrypt = mocker.spy(EncryptedString, "decrypt")
        endpoint = await _build_endpoint("whsec_one")

        assert await get_cached_signing_secret(endpoint) == "whsec_one"
        assert await get_cached_signing_secret(endpoint) == "whsec_one"

        assert decrypt.call_count == 1

    async def test_new_ciphertext_after_reset(self, mocker: MockerFixture) -> None:
        decrypt = mocker.spy(EncryptedString, "decrypt")
        endpoint = await _build_endpoint("whsec_old")
        assert await get_cached_signing_secret(endpoint) == "whsec_old"

        endpoint.secret_encrypted = await WebhookEndpoint.encrypt_secret(
            endpoint.id, "whsec_new"
        )

        assert await get_cached_signing_secret(endpoint) == "whsec_new"
        assert decrypt.call_count == 2

    async def test_evicts_least_recently_used(self, mocker: MockerFixture) -> None:
        mocker.patch("polar.webhook.tasks._SIGNING_SECRETS_MAX_SIZE", 2)
        decrypt = mocker.spy(EncryptedString, "decrypt")
        first = await _build_endpoint("whsec_first")
        second = await _build_endpoint("whsec_second")
        third = await _build_endpoint("whsec_third")

        await get_cached_signing_secret(first)
        await get_cached_signing_secret(second)
        await get_cached_signing_secret(first)
        await get_cached_signing_secret(third)
        assert decrypt.call_count == 3

        await get_cached_signing_secret(first)
        assert decrypt.call_count == 3
        await get_cached_signing_secret(second)
        assert decrypt.call_count == 4
