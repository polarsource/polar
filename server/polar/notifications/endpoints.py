from typing import Annotated

from fastapi import Depends, Path, Query
from pydantic import UUID4

from polar.exceptions import ResourceNotFound
from polar.kit.pagination import (
    ListResource,
    ListResourceWithCursorPagination,
    PaginationParamsQuery,
)
from polar.notification_recipient import (
    auth as notification_recipient_auth,
)
from polar.notification_recipient.schemas import (
    NotificationRecipientCreate,
    NotificationRecipientSchema,
)
from polar.notification_recipient.service import (
    notification_recipient as notification_recipient_service,
)
from polar.notifications import (
    auth as notifications_auth,
)
from polar.openapi import APITag
from polar.postgres import (
    AsyncReadSession,
    AsyncSession,
    get_db_read_session,
    get_db_session,
)
from polar.routing import APIRouter

from .schemas import (
    InboxListParams,
    InboxMarkRead,
    InboxNotification,
    InboxNotificationUpdate,
    InboxUnreadCount,
    InboxUnreadCountParams,
    NotificationsList,
    NotificationsListParams,
    NotificationsMarkRead,
)
from .service import notifications

NotificationRecipientID = Annotated[
    UUID4, Path(description="The notification recipient ID.")
]
NotificationID = Annotated[UUID4, Path(description="The notification ID.")]

router = APIRouter(tags=["notifications", APITag.private])


@router.get("/notifications", response_model=NotificationsList)
async def get(
    auth_subject: notifications_auth.NotificationsRead,
    session: AsyncSession = Depends(get_db_session),
) -> NotificationsList:
    notifs = await notifications.get_for_user(session, auth_subject)
    last_read_notification_id = await notifications.get_user_last_read(
        session, auth_subject.subject.id, notifs
    )

    return NotificationsList(
        notifications=notifs,  # type: ignore
        last_read_notification_id=last_read_notification_id,
    )


@router.post("/notifications/read")
async def mark_read(
    read: NotificationsMarkRead,
    auth_subject: notifications_auth.NotificationsWrite,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    await notifications.set_user_last_read(
        session, auth_subject.subject.id, read.notification_id
    )


@router.get(
    "/notifications/inbox",
    summary="List Inbox Notifications",
    response_model=ListResourceWithCursorPagination[InboxNotification],
)
async def list_inbox(
    filters: Annotated[InboxListParams, Query()],
    auth_subject: notifications_auth.NotificationsRead,
    cursor: Annotated[
        UUID4 | None,
        Query(description="The ID of the last notification of the previous page."),
    ] = None,
    limit: Annotated[int, Query(description="Size of a page.", ge=1, le=100)] = 20,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> ListResourceWithCursorPagination[InboxNotification]:
    """List the notifications of the authenticated user, newest first."""
    results, has_next_page = await notifications.list_inbox(
        session,
        auth_subject,
        organization_id=filters.organization_id,
        category=filters.category,
        unread=filters.unread,
        cursor=cursor,
        limit=limit,
    )
    return ListResourceWithCursorPagination.from_results(
        [InboxNotification.from_notification(result) for result in results],
        has_next_page,
    )


@router.get(
    "/notifications/inbox/unread-count",
    summary="Get Inbox Unread Count",
    response_model=InboxUnreadCount,
)
async def get_inbox_unread_count(
    filters: Annotated[InboxUnreadCountParams, Query()],
    auth_subject: notifications_auth.NotificationsRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> InboxUnreadCount:
    """Count the unread notifications of the authenticated user, up to 100."""
    count = await notifications.count_inbox_unread(
        session, auth_subject, organization_id=filters.organization_id
    )
    return InboxUnreadCount(count=count)


@router.patch(
    "/notifications/inbox/{id}",
    summary="Update Inbox Notification",
    response_model=InboxNotification,
    responses={
        404: {
            "description": "Notification not found.",
            "model": ResourceNotFound.schema(),
        }
    },
)
async def update_inbox_notification(
    id: NotificationID,
    notification_update: InboxNotificationUpdate,
    auth_subject: notifications_auth.NotificationsWrite,
    session: AsyncSession = Depends(get_db_session),
) -> InboxNotification:
    """Mark a notification as read or unread."""
    notification = await notifications.update_inbox_notification(
        session, auth_subject, id, read=notification_update.read
    )
    return InboxNotification.from_notification(notification)


@router.post(
    "/notifications/inbox/read-all",
    summary="Mark Inbox Read",
    status_code=204,
)
async def mark_inbox_read(
    auth_subject: notifications_auth.NotificationsWrite,
    body: InboxMarkRead | None = None,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Mark every unread notification of the authenticated user as read."""
    await notifications.mark_inbox_read(
        session,
        auth_subject,
        organization_id=body.organization_id if body else None,
    )


@router.post(
    "/notifications/recipients",
    response_model=NotificationRecipientSchema,
    status_code=201,
    summary="Subscribes a device to notifications",
    responses={201: {"description": "Device subscribed to notifications."}},
)
async def create(
    notification_recipient_create: NotificationRecipientCreate,
    auth_subject: notification_recipient_auth.NotificationRecipientWrite,
    session: AsyncSession = Depends(get_db_session),
) -> NotificationRecipientSchema:
    """Create a notification recipient."""
    notification_recipient = await notification_recipient_service.create(
        session, notification_recipient_create, auth_subject
    )
    return NotificationRecipientSchema.model_validate(notification_recipient)


@router.get(
    "/notifications/recipients",
    response_model=ListResource[NotificationRecipientSchema],
    status_code=200,
    summary="Lists all notification recipients subscribed to notifications",
)
async def list(
    filters: Annotated[NotificationsListParams, Query()],
    auth_subject: notification_recipient_auth.NotificationRecipientRead,
    pagination: PaginationParamsQuery,
    session: AsyncSession = Depends(get_db_session),
) -> ListResource[NotificationRecipientSchema]:
    """List all devices subscribed to notifications."""
    notification_recipients = await notification_recipient_service.list_by_user(
        session, auth_subject.subject.id, filters.expo_push_token, filters.platform
    )

    return ListResource.from_paginated_results(
        [
            NotificationRecipientSchema.model_validate(result)
            for result in notification_recipients
        ],
        len(notification_recipients),
        pagination,
    )


@router.delete(
    "/notifications/recipients/{id}",
    status_code=204,
    responses={
        204: {"description": "Notification recipient unsubscribed from notifications."},
        404: {"description": "Notification recipient not found."},
    },
)
async def delete(
    id: NotificationRecipientID,
    auth_subject: notification_recipient_auth.NotificationRecipientWrite,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Delete a notification recipient."""
    await notification_recipient_service.delete(session, auth_subject, id)
