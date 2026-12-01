import ssl
from typing import Annotated, Any, TypedDict
from uuid import UUID

import requests
import structlog
from exponent_server_sdk import (
    DeviceNotRegisteredError,
    PushClient,
    PushMessage,
    PushServerError,
)
from requests.adapters import HTTPAdapter

from polar.notification_recipient.service import (
    notification_recipient as notification_recipient_service,
)
from polar.notifications.service import notifications
from polar.observability.task_logging import LoggableField
from polar.worker import AsyncSessionMaker, TaskPriority, actor

log = structlog.get_logger()


class PushMessageExtra(TypedDict, total=False):
    notification_id: str


class _TLS13Adapter(HTTPAdapter):
    def init_poolmanager(self, *args: Any, **kwargs: Any) -> None:
        kwargs["ssl_minimum_version"] = ssl.TLSVersion.TLSv1_3
        super().init_poolmanager(*args, **kwargs)

    def proxy_manager_for(self, proxy: str, **proxy_kwargs: Any) -> Any:
        proxy_kwargs["ssl_minimum_version"] = ssl.TLSVersion.TLSv1_3
        return super().proxy_manager_for(proxy, **proxy_kwargs)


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


_push_client = PushClient(session=_create_push_session())


def send_push_message(
    token: str, message: str, extra: PushMessageExtra | None = None
) -> None:
    """Send a push message to a specific device token."""
    try:
        response = _push_client.publish(
            PushMessage(
                to=token,
                body=message,
                data=extra,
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
            )
        )
    except PushServerError as exc:
        log.error("notifications.push.server_error", error=str(exc))
        raise
    except DeviceNotRegisteredError:
        log.warning(
            "notifications.push.device_not_registered",
            notification_id=extra.get("notification_id") if extra else None,
        )
        raise
    except Exception as exc:
        log.error("notifications.push.unknown_error", error=str(exc))
        raise

    try:
        response.validate_response()
    except Exception as exc:
        log.error("notifications.push.validation_error", error=str(exc))
        raise


@actor(
    actor_name="notifications.push",
    priority=TaskPriority.LOW,
)
async def notifications_push(notification_id: Annotated[UUID, LoggableField]) -> None:
    async with AsyncSessionMaker() as session:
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
                log.warning(
                    "notifications.push.no_push_token",
                    user_id=notification_recipient.user_id,
                )
                continue

            notification_type = notifications.parse_payload(notif)
            subject = notification_type.subject()

            send_push_message(
                token=notification_recipient.expo_push_token,
                message=subject,
                extra={"notification_id": str(notification_id)},
            )
