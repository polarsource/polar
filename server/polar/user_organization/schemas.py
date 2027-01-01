from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import MISSING, AliasPath, Field

from polar.kit.email import EmailStrDNS
from polar.kit.schemas import Schema
from polar.kit.versioning import Omissible
from polar.models.user_organization import (
    OrganizationNotificationSettings,
    OrganizationRole,
)
from polar.notifications.notification import (
    NotificationCategory,
    NotificationChannel,
    NotificationType,
)


class OrganizationMember(Schema):
    user_id: UUID = Field(
        validation_alias=AliasPath("user", "id"),
        description="The ID of the user.",
    )
    created_at: datetime = Field(
        description="The time the OrganizationMember was created."
    )
    email: str = Field(validation_alias=AliasPath("user", "email"))
    avatar_url: str | None = Field(validation_alias=AliasPath("user", "avatar_url"))
    role: OrganizationRole = Field(
        description="The user's role on the organization.",
    )


AssignableOrganizationRole = Literal[
    OrganizationRole.admin,
    OrganizationRole.finance,
    OrganizationRole.member,
]


class OrganizationMemberInvite(Schema):
    email: EmailStrDNS = Field(description="Email address of the user to invite")
    role: AssignableOrganizationRole = Field(
        default=OrganizationRole.member,
        description="The role the user gets once they accept the invitation.",
    )


class OrganizationMemberRoleUpdate(Schema):
    role: AssignableOrganizationRole = Field(
        description=(
            "The role to assign. `owner` is rejected — ownership transfers "
            "go through a separate flow."
        ),
    )


class UserOrganizationNotificationSettings(Schema):
    notification_settings: OrganizationNotificationSettings = Field(
        description="The authenticated user's notification preferences for this organization.",
    )


class UserOrganizationNotificationSettingsUpdate(Schema):
    notification_settings: OrganizationNotificationSettings = Field(
        description="The notification settings to store for the current user on this organization.",
    )


class NotificationTypePreferences(Schema):
    type: NotificationType
    category: NotificationCategory
    label: str = Field(description="Name of the notification.")
    description: str = Field(description="What triggers the notification.")
    default_channels: list[NotificationChannel] = Field(
        description="Channels the notification uses until the member chooses."
    )
    required_channels: list[NotificationChannel] = Field(
        description="Channels the member cannot turn off."
    )
    channels: list[NotificationChannel] = Field(
        description=(
            "Channels the member gets the notification on. "
            "Empty if the notification is off."
        )
    )


class UserOrganizationNotificationPreferences(Schema):
    types: list[NotificationTypePreferences] = Field(
        description="The notifications the member's role can receive."
    )
    exclude_free_products: bool = Field(
        description="Whether sales of free products are left out."
    )


class UserOrganizationNotificationPreferencesUpdate(Schema):
    types: Omissible[dict[str, list[NotificationChannel]]] = Field(
        default=MISSING,
        description=(
            "Channels to set, by notification type. Types left out keep their "
            "channels. An empty list turns the notification off. "
            "`email` and `push` require `inbox`."
        ),
    )
    exclude_free_products: Omissible[bool] = Field(
        default=MISSING, description="Whether sales of free products are left out."
    )
