import asyncio
from typing import Annotated
from uuid import UUID

import requests
import structlog
from dramatiq import Retry
from exponent_server_sdk import (
    DeviceNotRegisteredError,
    MessageRateExceededError,
    PushClient,
    PushMessage,
    PushTicketError,
)
from requests.adapters import HTTPAdapter

from polar.kit.http import require_tls13
from polar.notification_recipient.repository import NotificationRecipientRepository
from polar.notification_recipient.service import (
    notification_recipient as notification_recipient_service,
)
from polar.notifications.service import notifications
from polar.observability.task_logging import LoggableField
from polar.worker import SQLAlchemyMiddleware, TaskPriority, actor, enqueue_job

log = structlog.get_logger()


class _TLS13Adapter(HTTPAdapter): ...


require_tls13(_TLS13Adapter)


def _create_push_session() -> requests.Session:
    session = requests.Session()
    session.mount("https://", _TLS13Adapter())
    # PushClient only sets its default headers on a session it creates itself.
    session.headers.update(
        {
            "accept": "application/json",
            "accept-encoding": "gzip, deflate",
            "content-type": "application/json",
        }
    )
    return session


_push_client = PushClient(session=_create_push_session(), timeout=30)


@actor(
    actor_name="notifications.push",
    priority=TaskPriority.LOW,
)
async def notifications_push(notification_id: Annotated[UUID, LoggableField]) -> None:
    session = SQLAlchemyMiddleware.get()
    notif = await notifications.get(session, notification_id)
    if not notif:
        log.warning("notifications.push.not_found")
        return

    notification_recipients = await notification_recipient_service.list_by_user(
        session=session,
        user_id=notif.user_id,
        expo_push_token=None,
        platform=None,
    )

    if not notification_recipients:
        log.warning("notifications.push.devices_not_found", user_id=notif.user_id)
        return

    for notification_recipient in notification_recipients:
        if not notification_recipient.expo_push_token:
            log.warning("notifications.push.no_push_token", user_id=notif.user_id)
            continue
        enqueue_job(
            "notifications.push_device",
            notification_id=notification_id,
            recipient_id=notification_recipient.id,
        )


@actor(
    actor_name="notifications.push_device",
    priority=TaskPriority.LOW,
    max_retries=5,
)
async def notifications_push_device(
    notification_id: Annotated[UUID, LoggableField],
    recipient_id: Annotated[UUID, LoggableField],
) -> None:
    bound_log = log.bind(notification_id=notification_id, recipient_id=recipient_id)
    session = SQLAlchemyMiddleware.get()
    notif = await notifications.get(session, notification_id)
    if not notif:
        bound_log.warning("notifications.push_device.notification_not_found")
        return

    repository = NotificationRecipientRepository.from_session(session)
    recipient = await repository.get_by_id(recipient_id)
    if not recipient:
        bound_log.info("notifications.push_device.recipient_not_found")
        return

    ticket = await asyncio.to_thread(
        _push_client.publish,
        PushMessage(
            to=recipient.expo_push_token,
            body=notifications.parse_payload(notif).subject(),
            data={"notification_id": str(notification_id)},
            title="Polar",
            sound="default",
            ttl=60 * 60 * 24,
            expiration=None,
            priority="high",
            badge=1,
            category="default",
            display_in_foreground=True,
            channel_id="default",
            subtitle="",
            mutable_content=False,
        ),
    )

    # Expo ticket messages contain the push token: never log or chain them.
    try:
        ticket.validate_response()
    except DeviceNotRegisteredError:
        bound_log.info("notifications.push_device.not_registered")
        await repository.soft_delete(recipient)
    except MessageRateExceededError:
        bound_log.warning("notifications.push_device.rate_exceeded")
        raise Retry() from None
    except PushTicketError:
        bound_log.error(
            "notifications.push_device.ticket_error",
            error_code=(ticket.details or {}).get("error"),
        )
