import base64
import json
import secrets
import uuid
from datetime import timedelta
from typing import Annotated, cast
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import httpx2
import pytest
from dramatiq import Retry
from pydantic import Field
from pydantic.json_schema import JsonSchemaMode
from pytest_mock import MockerFixture
from sqlalchemy import func, select
from standardwebhooks.webhooks import Webhook as StandardWebhook

from polar.config import settings
from polar.kit.db.postgres import AsyncSession
from polar.kit.schemas import IDSchema
from polar.kit.utils import utc_now
from polar.kit.versioning import APIVersion, Version
from polar.models.organization import Organization
from polar.models.subscription import (
    CustomerCancellationReason,
    Subscription,
    SubscriptionStatus,
)
from polar.models.webhook_delivery import WebhookDelivery
from polar.models.webhook_endpoint import (
    WebhookEndpoint,
    WebhookEventType,
    WebhookFormat,
)
from polar.models.webhook_event import WebhookEvent
from polar.subscription.schemas import PendingSubscriptionUpdate
from polar.subscription.schemas import Subscription as SubscriptionSchema
from polar.version import CURRENT_API_VERSION, V2026_10, V2027_01
from polar.webhook.constants import (
    WEBHOOK_SECRET_KEY_BYTES,
    WEBHOOK_SECRET_PREFIX,
    WEBHOOK_STANDARD_SIGNATURE_CUTOFF,
    uses_standard_webhook_signature,
)
from polar.webhook.repository import WebhookDeliveryRepository
from polar.webhook.schemas import WebhookEndpoint as WebhookEndpointSchema
from polar.webhook.service import generate_webhook_secret
from polar.webhook.service import webhook as webhook_service
from polar.webhook.tasks import (
    _webhook_event_send,
    sign_webhook,
    webhook_event_send,
)
from polar.webhook.webhooks import (
    BaseWebhookPayload,
    SkipEvent,
    WebhookCustomerCreatedPayload,
    WebhookSubscriptionCanceledPayload,
    WebhookSubscriptionUpdatedPayload,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import webhook_endpoint_secret
from tests.kit.test_versioning import CURRENT_VERSION, NEXT_VERSION


def _subscription_schema(
    subscription: Subscription, **update: object
) -> SubscriptionSchema:
    schema = SubscriptionSchema.model_validate(subscription)
    customer = schema.customer.model_copy(
        update={"name": "Jane <!channel> Doe", "email": "jane@example.com"}
    )
    return schema.model_copy(update={"customer": customer, **update})


def _slack_fields(raw_payload: str) -> list[str]:
    payload = json.loads(raw_payload)
    return [field["text"] for field in payload["blocks"][0]["fields"]]


def _discord_fields(raw_payload: str) -> dict[str, str]:
    payload = json.loads(raw_payload)
    return {field["name"]: field["value"] for field in payload["embeds"][0]["fields"]}


@pytest.fixture
def enqueue_job_mock(mocker: MockerFixture) -> MagicMock:
    return mocker.patch("polar.webhook.service.enqueue_job")


class TestWebhookJsonSchema:
    @pytest.mark.parametrize("mode", ["validation", "serialization"])
    def test_datetime_and_event_type_examples(self, mode: JsonSchemaMode) -> None:
        schema = WebhookCustomerCreatedPayload.model_json_schema(mode=mode)

        assert schema["properties"]["timestamp"]["examples"] == [
            "2026-01-01T00:00:00.000000Z"
        ]
        assert schema["properties"]["type"]["examples"] == ["customer.created"]


def test_versioned_raw_payload() -> None:
    class VersionedProduct(IDSchema):
        name: str
        shared_field: Annotated[
            str, Version(starting_from=CURRENT_VERSION, up_to=NEXT_VERSION)
        ] = "shared"
        current_field: Annotated[str, Version(up_to=CURRENT_VERSION)] = "current"
        next_field: Annotated[
            str,
            Version(starting_from=NEXT_VERSION),
            Field(description="Only available in the next API version."),
        ] = "next"

    class VersionedWebhookPayload(BaseWebhookPayload):
        data: VersionedProduct

    current_payload = VersionedWebhookPayload(
        organization_id=uuid4(),
        external_organization_id=None,
        type=WebhookEventType.product_created,
        timestamp=utc_now(),
        api_version=CURRENT_VERSION,
        data=VersionedProduct(id=uuid.uuid4(), name="Test Product"),
    )
    current_payload_data = json.loads(current_payload.get_raw_payload())
    assert "shared_field" in current_payload_data["data"]
    assert "current_field" in current_payload_data["data"]
    assert "next_field" not in current_payload_data["data"]

    next_payload = VersionedWebhookPayload(
        organization_id=uuid4(),
        external_organization_id=None,
        type=WebhookEventType.product_created,
        timestamp=utc_now(),
        api_version=NEXT_VERSION,
        data=VersionedProduct(id=uuid.uuid4(), name="Test Product"),
    )
    next_payload_data = json.loads(next_payload.get_raw_payload())
    assert "shared_field" in next_payload_data["data"]
    assert "current_field" not in next_payload_data["data"]
    assert "next_field" in next_payload_data["data"]


@pytest.mark.parametrize(
    ("api_version", "included"), [(V2026_10, False), (V2027_01, True)]
)
def test_raw_payload_identifiers(api_version: APIVersion, included: bool) -> None:
    payload = BaseWebhookPayload(
        organization_id=uuid4(),
        external_organization_id=None,
        type=WebhookEventType.product_created,
        timestamp=utc_now(),
        api_version=api_version,
        data=IDSchema(id=uuid.uuid4()),
    )

    payload_data = json.loads(payload.get_raw_payload())

    assert ("organization_id" in payload_data) is included
    assert ("external_organization_id" in payload_data) is included
    assert ("event_id" in payload_data) is included
    if included:
        assert payload_data["event_id"] == str(payload.event_id)
        assert payload_data["organization_id"] == str(payload.organization_id)
        assert payload_data["external_organization_id"] is None


class TestUsesStandardWebhookSignature:
    def test_none_keeps_legacy(self) -> None:
        assert uses_standard_webhook_signature(None) is False

    def test_before_cutoff_keeps_legacy(self) -> None:
        assert (
            uses_standard_webhook_signature(
                WEBHOOK_STANDARD_SIGNATURE_CUTOFF - timedelta(microseconds=1)
            )
            is False
        )

    def test_at_or_after_cutoff_uses_spec(self) -> None:
        assert (
            uses_standard_webhook_signature(WEBHOOK_STANDARD_SIGNATURE_CUTOFF) is True
        )
        assert (
            uses_standard_webhook_signature(
                WEBHOOK_STANDARD_SIGNATURE_CUTOFF + timedelta(days=1)
            )
            is True
        )


class TestWebhookEndpointSchema:
    def _payload(self, **overrides: object) -> dict[str, object]:
        payload: dict[str, object] = {
            "id": uuid4(),
            "created_at": utc_now(),
            "modified_at": None,
            "url": "https://example.com/hook",
            "name": None,
            "api_version": CURRENT_API_VERSION,
            "format": WebhookFormat.raw,
            "secret": "whsec_test",
            "organization_id": uuid4(),
            "events": [],
            "enabled": True,
            "secret_generated_at": None,
            "external_id": None,
        }
        payload.update(overrides)
        return payload

    def test_null_secret_generated_at_is_legacy(self) -> None:
        schema = WebhookEndpointSchema.model_validate(self._payload())
        dumped = schema.model_dump()
        assert schema.uses_standard_webhook_signature is False
        assert "secret_generated_at" not in dumped
        assert dumped["uses_standard_webhook_signature"] is False

    def test_at_cutoff_uses_spec(self) -> None:
        schema = WebhookEndpointSchema.model_validate(
            self._payload(secret_generated_at=WEBHOOK_STANDARD_SIGNATURE_CUTOFF)
        )
        assert schema.uses_standard_webhook_signature is True
        assert schema.model_dump()["uses_standard_webhook_signature"] is True


class TestGenerateWebhookSecret:
    def test_always_prefixed(self) -> None:
        secret = generate_webhook_secret()
        assert secret.startswith(WEBHOOK_SECRET_PREFIX)

    def test_spec_format_after_cutoff(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from polar.webhook import service

        monkeypatch.setattr(
            service,
            "utc_now",
            lambda: WEBHOOK_STANDARD_SIGNATURE_CUTOFF + timedelta(seconds=1),
        )
        secret = generate_webhook_secret()
        remainder = secret.removeprefix(WEBHOOK_SECRET_PREFIX)
        decoded = base64.b64decode(remainder)
        assert len(decoded) == WEBHOOK_SECRET_KEY_BYTES

    def test_polar_token_before_cutoff(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from polar.webhook import service

        monkeypatch.setattr(
            service,
            "utc_now",
            lambda: WEBHOOK_STANDARD_SIGNATURE_CUTOFF - timedelta(seconds=1),
        )
        secret = generate_webhook_secret()
        remainder = secret.removeprefix(WEBHOOK_SECRET_PREFIX)
        assert len(remainder) == 43


class TestSignWebhook:
    def test_legacy_matches_utf8_hmac(self) -> None:
        secret = "whsec_legacyPolarToken"
        payload = '{"foo":"bar"}'
        timestamp = utc_now()
        signature = sign_webhook(
            secret,
            "msg_1",
            timestamp,
            payload,
            secret_generated_at=None,
        )
        StandardWebhook(secret.encode("utf-8")).verify(
            payload.encode(),
            {
                "webhook-id": "msg_1",
                "webhook-timestamp": str(int(timestamp.timestamp())),
                "webhook-signature": signature,
            },
        )

    def test_before_cutoff_stays_legacy_even_when_stamped(self) -> None:
        secret = "whsec_legacyPolarToken"
        payload = '{"foo":"bar"}'
        timestamp = utc_now()
        signature = sign_webhook(
            secret,
            "msg_1",
            timestamp,
            payload,
            secret_generated_at=WEBHOOK_STANDARD_SIGNATURE_CUTOFF
            - timedelta(microseconds=1),
        )
        StandardWebhook(secret.encode("utf-8")).verify(
            payload.encode(),
            {
                "webhook-id": "msg_1",
                "webhook-timestamp": str(int(timestamp.timestamp())),
                "webhook-signature": signature,
            },
        )

    def test_spec_matches_standard_webhooks_library(self) -> None:
        key = secrets.token_bytes(WEBHOOK_SECRET_KEY_BYTES)
        secret = f"{WEBHOOK_SECRET_PREFIX}{base64.b64encode(key).decode()}"
        payload = '{"foo":"bar"}'
        timestamp = utc_now()
        signature = sign_webhook(
            secret,
            "msg_1",
            timestamp,
            payload,
            secret_generated_at=WEBHOOK_STANDARD_SIGNATURE_CUTOFF,
        )
        StandardWebhook(secret).verify(
            payload.encode(),
            {
                "webhook-id": "msg_1",
                "webhook-timestamp": str(int(timestamp.timestamp())),
                "webhook-signature": signature,
            },
        )


@pytest.mark.anyio
async def test_webhook_send(
    session: AsyncSession,
    save_fixture: SaveFixture,
    enqueue_job_mock: MagicMock,
    organization: Organization,
    subscription: Subscription,
) -> None:
    endpoint = WebhookEndpoint(
        url="https://example.com/hook",
        format=WebhookFormat.raw,
        organization_id=organization.id,
        **await webhook_endpoint_secret("mysecret"),
        events=[WebhookEventType.subscription_created],  # subscribe to event
    )
    await save_fixture(endpoint)

    events = await webhook_service.send(
        session, organization, WebhookEventType.subscription_created, subscription
    )
    assert len(events) == 1

    event = events[0]
    assert event.webhook_endpoint == endpoint
    assert event.organization_id == organization.id

    enqueue_job_mock.assert_called_once_with(
        "webhook_event.send", webhook_event_id=event.id
    )


@pytest.mark.anyio
async def test_webhook_send_stamps_events_in_order_on_the_database_clock(
    mocker: MockerFixture,
    session: AsyncSession,
    save_fixture: SaveFixture,
    enqueue_job_mock: MagicMock,
    organization: Organization,
    subscription: Subscription,
) -> None:
    mocker.patch(
        "polar.webhook.service.utc_now", return_value=utc_now() + timedelta(days=1)
    )
    endpoint = WebhookEndpoint(
        url="https://example.com/hook",
        format=WebhookFormat.raw,
        organization_id=organization.id,
        **await webhook_endpoint_secret("mysecret"),
        events=[
            WebhookEventType.subscription_created,
            WebhookEventType.subscription_active,
        ],
    )
    await save_fixture(endpoint)

    [created] = await webhook_service.send(
        session, organization, WebhookEventType.subscription_created, subscription
    )
    [active] = await webhook_service.send(
        session, organization, WebhookEventType.subscription_active, subscription
    )
    database_now = (await session.execute(select(func.clock_timestamp()))).scalar_one()

    assert created.created_at < active.created_at <= database_now
    assert await webhook_service.count_earlier_pending_events(session, active) == 1


@pytest.mark.anyio
async def test_webhook_send_subscription_migrated(
    session: AsyncSession,
    save_fixture: SaveFixture,
    enqueue_job_mock: MagicMock,
    organization: Organization,
    subscription: Subscription,
) -> None:
    endpoint = WebhookEndpoint(
        url="https://example.com/hook",
        format=WebhookFormat.raw,
        organization_id=organization.id,
        **await webhook_endpoint_secret("mysecret"),
        events=[WebhookEventType.subscription_migrated],
        api_version=CURRENT_API_VERSION,
    )
    await save_fixture(endpoint)

    events = await webhook_service.send(
        session,
        organization,
        WebhookEventType.subscription_migrated,
        subscription,
        provider="stripe",
        provider_subscription_id="sub_123",
    )
    assert len(events) == 1

    raw_payload = events[0].payload
    assert raw_payload is not None
    payload = json.loads(raw_payload)
    assert payload["type"] == "subscription.migrated"
    assert payload["provider"] == "stripe"
    assert payload["provider_subscription_id"] == "sub_123"
    assert payload["data"]["id"] == str(subscription.id)

    enqueue_job_mock.assert_called_once_with(
        "webhook_event.send", webhook_event_id=events[0].id
    )


@pytest.mark.anyio
async def test_webhook_send_not_subscribed_to_event(
    session: AsyncSession,
    save_fixture: SaveFixture,
    enqueue_job_mock: MagicMock,
    organization: Organization,
    subscription: Subscription,
) -> None:
    endpoint = WebhookEndpoint(
        url="https://example.com/hook",
        format=WebhookFormat.raw,
        organization_id=organization.id,
        **await webhook_endpoint_secret("mysecret"),
        events=[],  # not subscribing
    )
    await save_fixture(endpoint)

    events = await webhook_service.send(
        session, organization, WebhookEventType.subscription_created, subscription
    )

    assert len(events) == 0
    enqueue_job_mock.assert_not_called()


@pytest.mark.anyio
async def test_webhook_send_expired_endpoint(
    session: AsyncSession,
    save_fixture: SaveFixture,
    enqueue_job_mock: MagicMock,
    organization: Organization,
    subscription: Subscription,
) -> None:
    endpoint = WebhookEndpoint(
        url="https://example.com/hook",
        format=WebhookFormat.mcp,
        organization_id=organization.id,
        **await webhook_endpoint_secret("mysecret"),
        events=[WebhookEventType.subscription_created],
        expires_at=utc_now() - timedelta(minutes=1),
    )
    await save_fixture(endpoint)

    events = await webhook_service.send(
        session, organization, WebhookEventType.subscription_created, subscription
    )

    assert len(events) == 0
    enqueue_job_mock.assert_not_called()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (httpx2.Response(200, json={"status": "ok"}), '{"status":"ok"}'),
        (httpx2.Response(200), None),
        pytest.param(
            httpx2.Response(200, text="a" * 8192),
            "a" * 2048,
            id="long response that is truncated",
        ),
        pytest.param(
            httpx2.Response(200, content=b"foo\x00bar"),
            "foobar",
            id="response with null bytes",
        ),
    ],
)
async def test_webhook_delivery_success(
    response: httpx2.Response,
    expected: str,
    session: AsyncSession,
    save_fixture: SaveFixture,
    http_mocks: dict[tuple[str, str], Mock],
    organization: Organization,
) -> None:
    http_mocks["POST", "https://example.com/hook"] = Mock(return_value=response)

    endpoint = WebhookEndpoint(
        url="https://example.com/hook",
        format=WebhookFormat.raw,
        organization_id=organization.id,
        **await webhook_endpoint_secret("mysecret"),
    )
    await save_fixture(endpoint)

    event = WebhookEvent(
        organization_id=endpoint.organization_id,
        webhook_endpoint_id=endpoint.id,
        type=WebhookEventType.customer_created,
        api_version=CURRENT_API_VERSION,
        payload='{"foo":"bar"}',
    )
    await save_fixture(event)

    await webhook_event_send(webhook_event_id=event.id)

    delivery_repository = WebhookDeliveryRepository.from_session(session)
    deliveries = await delivery_repository.get_all_by_event(event.id)
    assert len(deliveries) == 1
    delivery = deliveries[0]
    assert delivery.succeeded is True
    assert delivery.response == expected
    assert delivery.organization_id == organization.id


@pytest.mark.anyio
async def test_webhook_delivery_500(
    session: AsyncSession,
    save_fixture: SaveFixture,
    http_mocks: dict[tuple[str, str], Mock],
    organization: Organization,
) -> None:
    http_mocks["POST", "https://example.com/hook"] = Mock(
        return_value=httpx2.Response(500, text="Internal Error")
    )

    endpoint = WebhookEndpoint(
        url="https://example.com/hook",
        format=WebhookFormat.raw,
        organization_id=organization.id,
        **await webhook_endpoint_secret("mysecret"),
    )
    await save_fixture(endpoint)

    event = WebhookEvent(
        organization_id=endpoint.organization_id,
        webhook_endpoint_id=endpoint.id,
        type=WebhookEventType.customer_created,
        api_version=CURRENT_API_VERSION,
        payload='{"foo":"bar"}',
    )
    await save_fixture(event)

    # First attempt: should retry
    with pytest.raises(Retry):
        await _webhook_event_send(session=session, webhook_event_id=event.id)

    # Simulate enough prior failed deliveries to reach the max.
    # The first call already committed 1 delivery, so add enough to make the
    # next attempt see delivery_count >= WEBHOOK_MAX_RETRIES.
    for _ in range(settings.WEBHOOK_MAX_RETRIES - 2):
        await save_fixture(
            WebhookDelivery(
                webhook_event_id=event.id,
                webhook_endpoint_id=endpoint.id,
                organization_id=endpoint.organization_id,
                succeeded=False,
            )
        )

    # Last attempt: does not raise, records permanent failure
    await _webhook_event_send(session=session, webhook_event_id=event.id)

    delivery_repository = WebhookDeliveryRepository.from_session(session)
    deliveries = await delivery_repository.get_all_by_event(event.id)

    assert len(deliveries) == settings.WEBHOOK_MAX_RETRIES
    for delivery in deliveries:
        assert delivery.succeeded is False
    assert deliveries[0].organization_id == organization.id
    assert deliveries[-1].organization_id == organization.id


@pytest.mark.anyio
async def test_webhook_delivery_http_error(
    session: AsyncSession,
    save_fixture: SaveFixture,
    http_mocks: dict[tuple[str, str], Mock],
    organization: Organization,
) -> None:
    http_mocks["POST", "https://example.com/hook"] = Mock(
        side_effect=httpx2.HTTPError("ERROR")
    )

    endpoint = WebhookEndpoint(
        url="https://example.com/hook",
        format=WebhookFormat.raw,
        organization_id=organization.id,
        **await webhook_endpoint_secret("mysecret"),
    )
    await save_fixture(endpoint)

    event = WebhookEvent(
        organization_id=endpoint.organization_id,
        webhook_endpoint_id=endpoint.id,
        type=WebhookEventType.customer_created,
        api_version=CURRENT_API_VERSION,
        payload='{"foo":"bar"}',
    )
    await save_fixture(event)

    # First attempt: should retry
    with pytest.raises(Retry):
        await _webhook_event_send(session=session, webhook_event_id=event.id)

    # Simulate enough prior failed deliveries to reach the max
    for _ in range(settings.WEBHOOK_MAX_RETRIES - 2):
        await save_fixture(
            WebhookDelivery(
                webhook_event_id=event.id,
                webhook_endpoint_id=endpoint.id,
                organization_id=endpoint.organization_id,
                succeeded=False,
            )
        )

    # Last attempt: does not raise, records permanent failure
    await _webhook_event_send(session=session, webhook_event_id=event.id)

    delivery_repository = WebhookDeliveryRepository.from_session(session)
    deliveries = await delivery_repository.get_all_by_event(event.id)
    assert len(deliveries) == settings.WEBHOOK_MAX_RETRIES
    for delivery in deliveries:
        assert delivery.succeeded is False


@pytest.mark.anyio
async def test_webhook_standard_webhooks_compatible(
    session: AsyncSession,
    save_fixture: SaveFixture,
    http_mocks: dict[tuple[str, str], Mock],
    organization: Organization,
) -> None:
    secret = "mysecret"
    route_mock = http_mocks["POST", "https://example.com/hook"] = Mock(
        return_value=httpx2.Response(200)
    )

    endpoint = WebhookEndpoint(
        url="https://example.com/hook",
        format=WebhookFormat.raw,
        organization_id=organization.id,
        **await webhook_endpoint_secret(secret),
    )
    await save_fixture(endpoint)

    event = WebhookEvent(
        organization_id=endpoint.organization_id,
        webhook_endpoint_id=endpoint.id,
        type=WebhookEventType.customer_created,
        api_version=CURRENT_API_VERSION,
        payload='{"foo":"bar"}',
    )
    await save_fixture(event)

    await _webhook_event_send(session=session, webhook_event_id=event.id)

    # Check that the generated signature is correct
    request = route_mock.call_args.args[0]
    w = StandardWebhook(secret.encode("utf-8"))
    assert w.verify(request.content, cast(dict[str, str], request.headers)) is not None


@pytest.mark.anyio
async def test_webhook_legacy_signature_when_secret_generated_before_cutoff(
    session: AsyncSession,
    save_fixture: SaveFixture,
    http_mocks: dict[tuple[str, str], Mock],
    organization: Organization,
) -> None:
    secret = "whsec_postColumnButPreSpec"
    route_mock = http_mocks["POST", "https://example.com/hook"] = Mock(
        return_value=httpx2.Response(200)
    )

    endpoint = WebhookEndpoint(
        url="https://example.com/hook",
        format=WebhookFormat.raw,
        organization_id=organization.id,
        **await webhook_endpoint_secret(secret),
        secret_generated_at=WEBHOOK_STANDARD_SIGNATURE_CUTOFF - timedelta(days=1),
    )
    await save_fixture(endpoint)

    event = WebhookEvent(
        organization_id=endpoint.organization_id,
        webhook_endpoint_id=endpoint.id,
        type=WebhookEventType.customer_created,
        api_version=CURRENT_API_VERSION,
        payload='{"foo":"bar"}',
    )
    await save_fixture(event)

    await _webhook_event_send(session=session, webhook_event_id=event.id)

    request = route_mock.call_args.args[0]
    w = StandardWebhook(secret.encode("utf-8"))
    assert w.verify(request.content, cast(dict[str, str], request.headers)) is not None


@pytest.mark.anyio
async def test_webhook_spec_signature_when_secret_generated_at_cutoff(
    session: AsyncSession,
    save_fixture: SaveFixture,
    http_mocks: dict[tuple[str, str], Mock],
    organization: Organization,
) -> None:
    key = secrets.token_bytes(WEBHOOK_SECRET_KEY_BYTES)
    secret = f"{WEBHOOK_SECRET_PREFIX}{base64.b64encode(key).decode()}"
    route_mock = http_mocks["POST", "https://example.com/hook"] = Mock(
        return_value=httpx2.Response(200)
    )

    endpoint = WebhookEndpoint(
        url="https://example.com/hook",
        format=WebhookFormat.raw,
        organization_id=organization.id,
        **await webhook_endpoint_secret(secret),
        secret_generated_at=WEBHOOK_STANDARD_SIGNATURE_CUTOFF,
    )
    await save_fixture(endpoint)

    event = WebhookEvent(
        organization_id=endpoint.organization_id,
        webhook_endpoint_id=endpoint.id,
        type=WebhookEventType.customer_created,
        api_version=CURRENT_API_VERSION,
        payload='{"foo":"bar"}',
    )
    await save_fixture(event)

    await _webhook_event_send(session=session, webhook_event_id=event.id)

    request = route_mock.call_args.args[0]
    w = StandardWebhook(secret)
    assert w.verify(request.content, cast(dict[str, str], request.headers)) is not None


@pytest.mark.anyio
class TestSlackSubscriptionPayload:
    async def test_canceled_includes_customer_and_reason(
        self, organization: Organization, subscription: Subscription
    ) -> None:
        now = utc_now()
        payload = WebhookSubscriptionCanceledPayload(
            organization_id=organization.id,
            external_organization_id=organization.external_id,
            type=WebhookEventType.subscription_canceled,
            timestamp=now,
            api_version=CURRENT_API_VERSION,
            data=_subscription_schema(
                subscription,
                ends_at=now + timedelta(days=10),
                customer_cancellation_reason=CustomerCancellationReason.too_expensive,
                customer_cancellation_comment="Too pricey <@U123> & more",
            ),
        )

        fields = _slack_fields(payload.get_payload(WebhookFormat.slack, organization))

        assert "*Customer*\nJane &lt;!channel&gt; Doe\njane@example.com" in fields
        assert "*Reason*\nToo expensive" in fields
        assert "*Comment*\nToo pricey &lt;@U123&gt; &amp; more" in fields

    async def test_updated_with_new_pending_update(
        self, organization: Organization, subscription: Subscription
    ) -> None:
        now = utc_now()
        new_product_id = uuid4()
        applies_at = now + timedelta(days=10)
        payload = WebhookSubscriptionUpdatedPayload(
            organization_id=organization.id,
            external_organization_id=organization.external_id,
            type=WebhookEventType.subscription_updated,
            timestamp=now,
            api_version=CURRENT_API_VERSION,
            data=_subscription_schema(
                subscription,
                status=SubscriptionStatus.active,
                pending_update=PendingSubscriptionUpdate(
                    id=uuid4(),
                    created_at=now,
                    modified_at=None,
                    applies_at=applies_at,
                    product_id=new_product_id,
                    seats=None,
                    units=None,
                    discount_id=None,
                    discount_unset=False,
                    catalog_migration_id=None,
                ),
            ),
        )

        raw_payload = payload.get_payload(WebhookFormat.slack, organization)

        assert json.loads(raw_payload)["text"] == (
            "Subscription change has been scheduled."
        )
        fields = _slack_fields(raw_payload)
        assert f"*New Product ID*\n{new_product_id}" in fields
        assert any(field.startswith("*Applies At*") for field in fields)

    async def test_updated_with_stale_pending_update_is_skipped(
        self, organization: Organization, subscription: Subscription
    ) -> None:
        now = utc_now()
        payload = WebhookSubscriptionUpdatedPayload(
            organization_id=organization.id,
            external_organization_id=organization.external_id,
            type=WebhookEventType.subscription_updated,
            timestamp=now,
            api_version=CURRENT_API_VERSION,
            data=_subscription_schema(
                subscription,
                status=SubscriptionStatus.active,
                pending_update=PendingSubscriptionUpdate(
                    id=uuid4(),
                    created_at=now - timedelta(days=2),
                    modified_at=None,
                    applies_at=now + timedelta(days=10),
                    product_id=uuid4(),
                    seats=None,
                    units=None,
                    discount_id=None,
                    discount_unset=False,
                    catalog_migration_id=None,
                ),
            ),
        )

        with pytest.raises(SkipEvent):
            payload.get_payload(WebhookFormat.slack, organization)

    async def test_updated_with_previous_product(
        self, organization: Organization, subscription: Subscription
    ) -> None:
        payload = WebhookSubscriptionUpdatedPayload(
            organization_id=organization.id,
            external_organization_id=organization.external_id,
            type=WebhookEventType.subscription_updated,
            timestamp=utc_now(),
            api_version=CURRENT_API_VERSION,
            data=_subscription_schema(subscription, status=SubscriptionStatus.active),
            previous_product_name="Starter <Team>",
        )

        raw_payload = payload.get_payload(WebhookFormat.slack, organization)

        assert json.loads(raw_payload)["text"] == "Subscription plan has changed."
        fields = _slack_fields(raw_payload)
        assert "*Previous Product*\nStarter &lt;Team&gt;" in fields
        assert f"*Product*\n{subscription.product.name}" in fields
        assert "previous_product_name" not in payload.get_raw_payload()


@pytest.mark.anyio
class TestDiscordSubscriptionPayload:
    async def test_canceled_includes_customer_and_reason(
        self, organization: Organization, subscription: Subscription
    ) -> None:
        now = utc_now()
        payload = WebhookSubscriptionCanceledPayload(
            organization_id=organization.id,
            external_organization_id=organization.external_id,
            type=WebhookEventType.subscription_canceled,
            timestamp=now,
            api_version=CURRENT_API_VERSION,
            data=_subscription_schema(
                subscription,
                ends_at=now + timedelta(days=10),
                customer_cancellation_reason=CustomerCancellationReason.too_expensive,
                customer_cancellation_comment="Too pricey",
            ),
        )

        fields = _discord_fields(
            payload.get_payload(WebhookFormat.discord, organization)
        )

        assert fields["Customer"] == "Jane <!channel> Doe\njane@example.com"
        assert fields["Reason"] == "Too expensive"
        assert fields["Comment"] == "Too pricey"

    async def test_updated_with_new_pending_update(
        self, organization: Organization, subscription: Subscription
    ) -> None:
        now = utc_now()
        new_product_id = uuid4()
        payload = WebhookSubscriptionUpdatedPayload(
            organization_id=organization.id,
            external_organization_id=organization.external_id,
            type=WebhookEventType.subscription_updated,
            timestamp=now,
            api_version=CURRENT_API_VERSION,
            data=_subscription_schema(
                subscription,
                status=SubscriptionStatus.active,
                pending_update=PendingSubscriptionUpdate(
                    id=uuid4(),
                    created_at=now,
                    modified_at=None,
                    applies_at=now + timedelta(days=10),
                    product_id=new_product_id,
                    seats=None,
                    units=None,
                    discount_id=None,
                    discount_unset=False,
                    catalog_migration_id=None,
                ),
            ),
        )

        raw_payload = payload.get_payload(WebhookFormat.discord, organization)

        assert json.loads(raw_payload)["content"] == (
            "Subscription change has been scheduled."
        )
        fields = _discord_fields(raw_payload)
        assert fields["New Product ID"] == str(new_product_id)
        assert "Applies At" in fields

    async def test_updated_with_stale_pending_update_is_skipped(
        self, organization: Organization, subscription: Subscription
    ) -> None:
        now = utc_now()
        payload = WebhookSubscriptionUpdatedPayload(
            organization_id=organization.id,
            external_organization_id=organization.external_id,
            type=WebhookEventType.subscription_updated,
            timestamp=now,
            api_version=CURRENT_API_VERSION,
            data=_subscription_schema(
                subscription,
                status=SubscriptionStatus.active,
                pending_update=PendingSubscriptionUpdate(
                    id=uuid4(),
                    created_at=now - timedelta(days=2),
                    modified_at=None,
                    applies_at=now + timedelta(days=10),
                    product_id=uuid4(),
                    seats=None,
                    units=None,
                    discount_id=None,
                    discount_unset=False,
                    catalog_migration_id=None,
                ),
            ),
        )

        with pytest.raises(SkipEvent):
            payload.get_payload(WebhookFormat.discord, organization)

    async def test_updated_with_previous_product(
        self, organization: Organization, subscription: Subscription
    ) -> None:
        payload = WebhookSubscriptionUpdatedPayload(
            organization_id=organization.id,
            external_organization_id=organization.external_id,
            type=WebhookEventType.subscription_updated,
            timestamp=utc_now(),
            api_version=CURRENT_API_VERSION,
            data=_subscription_schema(subscription, status=SubscriptionStatus.active),
            previous_product_name="Starter",
        )

        raw_payload = payload.get_payload(WebhookFormat.discord, organization)

        assert json.loads(raw_payload)["content"] == "Subscription plan has changed."
        fields = _discord_fields(raw_payload)
        assert fields["Previous Product"] == "Starter"
        assert fields["Product"] == subscription.product.name
