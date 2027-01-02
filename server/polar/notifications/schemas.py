from datetime import datetime
from typing import Self

from pydantic import UUID4, Field

from polar.kit.schemas import IDSchema, MultipleQueryFilter, Schema
from polar.kit.versioning import QuerySchema
from polar.models import Notification as NotificationModel
from polar.notification_recipient.schemas import NotificationRecipientPlatform
from polar.notifications.notification import (
    NOTIFICATIONS,
    Notification,
    NotificationCategory,
    NotificationTarget,
    NotificationType,
)
from polar.organization.schemas import OrganizationID


class NotificationsList(Schema):
    notifications: list[Notification]
    last_read_notification_id: UUID4 | None


class NotificationsMarkRead(Schema):
    notification_id: UUID4


class NotificationsListParams(QuerySchema):
    expo_push_token: str | None = Field(None, description="Filter by Expo push token.")
    platform: NotificationRecipientPlatform | None = Field(
        None, description="Filter by platform."
    )


class InboxNotificationOrganization(Schema):
    id: UUID4
    name: str | None
    slug: str | None
    avatar_url: str | None


class InboxNotification(IDSchema):
    created_at: datetime = Field(description="Creation timestamp of the notification.")
    read_at: datetime | None = Field(
        description="When the user read the notification. `None` if it is unread."
    )
    type: NotificationType
    category: NotificationCategory
    title: str = Field(description="One short line: who did what.")
    subtitle: str | None = Field(
        description="The detail under the title, such as the product and the amount."
    )
    organization: InboxNotificationOrganization
    target: NotificationTarget | None = Field(
        description="The resource the notification is about, if it can be opened."
    )

    @classmethod
    def from_notification(cls, notification: NotificationModel) -> Self:
        definition = NOTIFICATIONS[NotificationType(notification.type)]
        payload = definition.payload.model_validate(notification.payload)
        return cls.model_validate_overlay(
            notification,
            category=definition.category,
            title=payload.title(),
            subtitle=payload.subtitle(),
            target=payload.target(),
        )


class InboxUnreadCountParams(QuerySchema):
    organization_id: MultipleQueryFilter[OrganizationID] | None = Field(
        None, title="OrganizationID Filter", description="Filter by organization ID."
    )


class InboxListParams(InboxUnreadCountParams):
    category: MultipleQueryFilter[NotificationCategory] | None = Field(
        None, title="Category Filter", description="Filter by category."
    )
    unread: bool | None = Field(
        None,
        description=(
            "Filter by read state: `true` for unread notifications only, "
            "`false` for read ones only."
        ),
    )


class InboxUnreadCount(Schema):
    count: int = Field(
        description="Number of unread notifications. Counting stops at 100."
    )


class InboxNotificationUpdate(Schema):
    read: bool = Field(
        description="`true` marks the notification as read, `false` as unread."
    )


class InboxMarkRead(Schema):
    organization_id: OrganizationID | None = Field(
        None,
        description=(
            "Mark only the notifications of this organization as read. "
            "By default, those of every organization are."
        ),
    )
