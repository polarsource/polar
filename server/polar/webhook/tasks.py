import base64
import math
from collections import OrderedDict
from datetime import datetime
from ssl import SSLError
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID

import httpx2
import idna
import sentry_sdk
import structlog
from apscheduler.triggers.cron import CronTrigger
from dramatiq import Retry
from dramatiq.common import compute_backoff
from redis.exceptions import RedisError
from standardwebhooks.webhooks import Webhook as StandardWebhook

from polar.config import Environment, settings
from polar.kit.db.postgres import AsyncSession
from polar.kit.http import SSRFBlockedError, retry_after_seconds
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.models.webhook_delivery import WebhookDelivery
from polar.models.webhook_endpoint import WebhookEndpoint, WebhookFormat
from polar.observability.task_logging import LoggableField
from polar.webhook.repository import (
    WebhookDeliveryRepository,
    WebhookEndpointRepository,
    WebhookEventRepository,
)
from polar.worker import (
    HTTPXMiddleware,
    RedisMiddleware,
    SQLAlchemyMiddleware,
    TaskPriority,
    TaskQueue,
    actor,
    enqueue_job,
)

from .constants import MCP_WEBHOOK_MAX_DELIVERIES, uses_standard_webhook_signature
from .service import webhook as webhook_service

log: Logger = structlog.get_logger()

RATE_LIMIT_COOLDOWN_DEFAULT_SECONDS = 30
RATE_LIMIT_COOLDOWN_MAX_SECONDS = 600

_signing_secrets: OrderedDict[str, str] = OrderedDict()
_SIGNING_SECRETS_MAX_SIZE = 4096


async def get_cached_signing_secret(endpoint: WebhookEndpoint) -> str:
    assert endpoint.secret_encrypted is not None
    key = endpoint.secret_encrypted.encrypted_value
    secret = _signing_secrets.get(key)
    if secret is not None:
        _signing_secrets.move_to_end(key)
        return secret
    secret = _signing_secrets[key] = await endpoint.get_secret()
    if len(_signing_secrets) > _SIGNING_SECRETS_MAX_SIZE:
        _signing_secrets.popitem(last=False)
    return secret


def sign_webhook(
    secret: str,
    msg_id: str,
    timestamp: datetime,
    payload: str,
    *,
    secret_generated_at: datetime | None,
) -> str:
    key = (
        secret
        if uses_standard_webhook_signature(secret_generated_at)
        else base64.b64encode(secret.encode("utf-8")).decode("utf-8")
    )
    return StandardWebhook(key).sign(msg_id, timestamp, payload)


def _rate_limit_key(endpoint: WebhookEndpoint) -> str:
    host = urlsplit(endpoint.url).hostname
    if endpoint.platform_id is not None:
        return f"webhook:rate_limited:platform:{endpoint.platform_id}:{host}"
    return f"webhook:rate_limited:{endpoint.organization_id}:{host}"


# Safety-guard max_retries: enough for all ordering retries within the age
# limit window plus the actual HTTP delivery attempts.
_ordering_max_retries = int(
    settings.WEBHOOK_FIFO_GUARD_MAX_AGE.total_seconds()
    * 1000
    / settings.WEBHOOK_FIFO_GUARD_DELAY_MS
)
_webhook_max_retries = _ordering_max_retries + settings.WEBHOOK_MAX_RETRIES


@actor(
    actor_name="webhook_event.send",
    max_retries=_webhook_max_retries,
    queue_name=TaskQueue.WEBHOOKS,
)
async def webhook_event_send(
    webhook_event_id: Annotated[UUID, LoggableField],
    redeliver: Annotated[bool, LoggableField] = False,
) -> None:
    session = SQLAlchemyMiddleware.get()
    return await _webhook_event_send(
        session, webhook_event_id=webhook_event_id, redeliver=redeliver
    )


async def _webhook_event_send(
    session: AsyncSession, *, webhook_event_id: UUID, redeliver: bool = False
) -> None:
    repository = WebhookEventRepository.from_session(session)
    event = await repository.get_by_id(
        webhook_event_id, options=repository.get_eager_options()
    )
    if event is None:
        sentry_sdk.capture_exception(
            Exception(f"webhook event not found id={webhook_event_id}")
        )
        return

    bound_log = log.bind(
        id=webhook_event_id,
        type=event.type,
        webhook_endpoint_id=event.webhook_endpoint_id,
    )

    if event.webhook_endpoint.is_deleted or not event.webhook_endpoint.enabled:
        bound_log.info("Webhook endpoint is deleted or disabled, skipping")
        event.skipped = True
        session.add(event)
        return

    is_mcp = event.webhook_endpoint.format == WebhookFormat.mcp

    if event.payload is None:
        bound_log.info("Archived event, skipping")
        return

    if event.succeeded and not redeliver:
        bound_log.info("Event already succeeded, skipping")
        return

    redis = RedisMiddleware.get()
    rate_limit_key = _rate_limit_key(event.webhook_endpoint)
    cooldown_ms = await redis.pttl(rate_limit_key)
    if cooldown_ms > 0:
        enqueue_job(
            "webhook_event.send",
            webhook_event_id=webhook_event_id,
            redeliver=redeliver,
            delay=cooldown_ms,
        )
        return

    earlier_pending_count = await webhook_service.count_earlier_pending_events(
        session, event
    )
    if earlier_pending_count > 0:
        log.info(
            "Earlier events need to be delivered first, retrying later",
            id=event.id,
            type=event.type,
            webhook_endpoint_id=event.webhook_endpoint_id,
            earlier_pending_count=earlier_pending_count,
        )
        raise Retry(
            delay=min(
                earlier_pending_count * settings.WEBHOOK_FIFO_GUARD_DELAY_MS,
                int(settings.WEBHOOK_FIFO_GUARD_MAX_AGE.total_seconds() * 1000),
            )
        )

    if event.skipped:
        event.skipped = False
        session.add(event)

    ts = utc_now()
    signature = sign_webhook(
        await get_cached_signing_secret(event.webhook_endpoint),
        str(event.id),
        ts,
        event.payload,
        secret_generated_at=event.webhook_endpoint.secret_generated_at,
    )

    headers = {
        "user-agent": "polar.sh webhooks",
        "content-type": "application/json",
        "webhook-id": str(event.id),
        "webhook-timestamp": str(int(ts.timestamp())),
        "webhook-signature": signature,
        "webhook-api-version": str(event.api_version),
    }
    if is_mcp:
        headers["X-MCP-Subscription-Id"] = str(event.webhook_endpoint_id)

    delivery = WebhookDelivery(
        webhook_event_id=webhook_event_id,
        webhook_endpoint_id=event.webhook_endpoint_id,
        organization_id=event.organization_id,
        platform_id=event.webhook_endpoint.platform_id,
    )

    client = HTTPXMiddleware.get()
    try:
        # In development, don't send webhooks for real
        # Fail-safe to make sure we don't sent data in the real world
        if settings.ENV == Environment.development:
            delivery.http_code = event.last_http_code = 200
            delivery.response = None
        else:
            response = await client.post(
                httpx2.URL(event.webhook_endpoint.url),
                content=event.payload,
                headers=headers,
                timeout=10.0,
            )
            delivery.http_code = response.status_code
            delivery.response = (
                # Limit to first 2048 characters to avoid bloating the DB
                # Strip null bytes which are invalid in PostgreSQL UTF-8 VARCHAR columns
                response.text.replace("\x00", "")[:2048] if response.text else None
            )
            event.last_http_code = response.status_code
            response.raise_for_status()
    # Error
    except (httpx2.HTTPError, SSLError, SSRFBlockedError) as e:
        bound_log.info("An error occurred while sending a webhook", error=e)

        delivery.succeeded = False
        if delivery.response is None:
            delivery.response = str(e)

        if isinstance(e, httpx2.HTTPStatusError) and e.response.status_code == 429:
            retry_after = retry_after_seconds(e.response)
            cooldown = min(
                RATE_LIMIT_COOLDOWN_DEFAULT_SECONDS
                if retry_after is None
                else retry_after,
                RATE_LIMIT_COOLDOWN_MAX_SECONDS,
            )
            cooldown_seconds = math.ceil(cooldown)
            if cooldown_seconds > 0:
                try:
                    async with redis.pipeline(transaction=True) as pipe:
                        await pipe.set(rate_limit_key, 1, ex=cooldown_seconds, nx=True)
                        await pipe.expire(rate_limit_key, cooldown_seconds, gt=True)
                        await pipe.execute()
                except RedisError:
                    bound_log.warning(
                        "Failed to set webhook rate limit cooldown in Redis",
                        exc_info=True,
                    )
            if "discord" in event.webhook_endpoint.url.lower():
                bound_log.warning(
                    "Discord rate limit exceeded",
                    status_code=e.response.status_code,
                    error_type=type(e).__name__,
                )

        # Count actual HTTP delivery attempts (excluding current) to decide
        # whether to retry. +1 accounts for the current attempt not yet committed.
        delivery_repository = WebhookDeliveryRepository.from_session(session)
        delivery_count = await delivery_repository.count_by_event(webhook_event_id) + 1
        max_deliveries = (
            MCP_WEBHOOK_MAX_DELIVERIES if is_mcp else settings.WEBHOOK_MAX_RETRIES
        )

        if is_mcp and delivery.http_code == 410:
            event.succeeded = False
            endpoint_repository = WebhookEndpointRepository.from_session(session)
            await endpoint_repository.soft_delete(event.webhook_endpoint)
        # Permanent failure
        elif delivery_count >= max_deliveries or (is_mcp and delivery.http_code == 413):
            if event.succeeded is not True:
                event.succeeded = False
            enqueue_job(
                "webhook_event.failed",
                webhook_event_id=webhook_event_id,
                webhook_endpoint_id=event.webhook_endpoint_id,
            )
        # Retry – compute backoff from delivery attempts only, so that
        # unrelated NotLatestEvent retries don't inflate the delay.
        else:
            _, delay = compute_backoff(
                delivery_count,
                factor=settings.WORKER_MIN_BACKOFF_MILLISECONDS,
                max_backoff=20 * 60_000,
            )
            raise Retry(delay=delay) from e
    # Invalid IDN hostname in the URL (e.g. em dash, trailing hyphen):
    # permanently fail, no retry.
    except idna.IDNAError as e:
        bound_log.warning("Unexpected error while sending a webhook", error=e)
        delivery.succeeded = False
        event.succeeded = False
        delivery.response = str(e)
        enqueue_job(
            "webhook_event.failed",
            webhook_event_id=webhook_event_id,
            webhook_endpoint_id=event.webhook_endpoint_id,
        )
    # Success
    else:
        delivery.succeeded = True
        event.succeeded = True
        enqueue_job("webhook_event.success", webhook_event_id=webhook_event_id)
    # Either way, save the delivery
    finally:
        assert delivery.succeeded is not None
        session.add(delivery)
        session.add(event)
        await session.commit()


@actor(
    actor_name="webhook_event.success",
    priority=TaskPriority.HIGH,
)
async def webhook_event_success(
    webhook_event_id: Annotated[UUID, LoggableField],
) -> None:
    session = SQLAlchemyMiddleware.get()
    return await webhook_service.on_event_success(session, webhook_event_id)


def _webhook_event_failed_debounce_key(
    webhook_event_id: UUID, webhook_endpoint_id: UUID | None = None
) -> str | None:
    if webhook_endpoint_id is None:
        return None
    return f"webhook_event.failed:{webhook_endpoint_id}"


@actor(
    actor_name="webhook_event.failed",
    priority=TaskPriority.HIGH,
    debounce_key=_webhook_event_failed_debounce_key,
)
async def webhook_event_failed(
    webhook_event_id: Annotated[UUID, LoggableField],
    webhook_endpoint_id: Annotated[UUID | None, LoggableField] = None,
) -> None:
    session = SQLAlchemyMiddleware.get()
    return await webhook_service.on_event_failed(session, webhook_event_id)


@actor(
    actor_name="webhook_event.archive",
    cron_trigger=CronTrigger(hour=0, minute=0),
    priority=TaskPriority.LOW,
)
async def webhook_event_archive() -> None:
    session = SQLAlchemyMiddleware.get()
    return await webhook_service.archive_events(
        session, older_than=utc_now() - settings.WEBHOOK_EVENT_RETENTION_PERIOD
    )


@actor(
    actor_name="webhook_delivery.prune",
    cron_trigger=CronTrigger(hour=0, minute=30),
    priority=TaskPriority.LOW,
)
async def webhook_delivery_prune() -> None:
    session = SQLAlchemyMiddleware.get()
    await webhook_service.delete_expired_deliveries(
        session, older_than=utc_now() - settings.WEBHOOK_DELIVERY_RETENTION_PERIOD
    )


@actor(
    actor_name="webhook_event.publish",
    priority=TaskPriority.MEDIUM,
)
async def webhook_event_publish(
    webhook_event_id: Annotated[UUID, LoggableField],
    organization_id: Annotated[UUID, LoggableField],
) -> None:
    """
    Publish a webhook event to the eventstream for CLI listeners.

    Args:
        webhook_event_id: ID of the webhook event to publish
        organization_id: ID of the organization (used as signing secret)
    """
    session = SQLAlchemyMiddleware.get()
    return await _webhook_event_publish(
        session, webhook_event_id=webhook_event_id, organization_id=organization_id
    )


async def _webhook_event_publish(
    session: AsyncSession, *, webhook_event_id: UUID, organization_id: UUID
) -> None:
    from polar.eventstream.service import publish
    from polar.webhook.eventstream import WebhookEvent

    repository = WebhookEventRepository.from_session(session)
    event = await repository.get_by_id(
        webhook_event_id, options=repository.get_eager_options()
    )
    if event is None:
        log.warning(
            "Webhook event not found for eventstream publishing",
            webhook_event_id=webhook_event_id,
        )
        return

    if event.payload is None:
        log.debug(
            "Webhook event has no payload, skipping eventstream publish",
            webhook_event_id=webhook_event_id,
        )
        return

    try:
        # Publish raw webhook event data to eventstream
        # The CLI endpoint will apply transformation (headers, signing) when sending to client
        await publish(
            WebhookEvent.webhook_created,
            {
                "webhook_event_id": str(event.id),
                "payload": event.payload,
            },
            organization_id=organization_id,
        )
    except Exception as e:
        log.warning(
            "Failed to publish webhook to eventstream",
            webhook_event_id=webhook_event_id,
            organization_id=organization_id,
            error=str(e),
        )
