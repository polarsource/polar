from collections.abc import Collection, Iterable, Sequence
from typing import Literal, LiteralString
from uuid import UUID

import structlog
from pydantic import MISSING, BaseModel
from sqlalchemy.orm import joinedload

from polar.auth.models import AuthSubject, User
from polar.auth.permission import roles_with_permission
from polar.email.sender import enqueue_email_template
from polar.exceptions import (
    PolarRequestValidationError,
    ResourceNotFound,
    ValidationError,
)
from polar.kit.extensions.sqlalchemy import sql
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.models import Organization, UserOrganization
from polar.models.notification import Notification
from polar.models.user_notification import UserNotification
from polar.models.user_organization import (
    NotificationPreferences,
    OrganizationNotificationSettings,
)
from polar.postgres import AsyncReadSession, AsyncSession
from polar.user_organization.schemas import (
    NotificationTypePreferences,
    UserOrganizationNotificationPreferences,
    UserOrganizationNotificationPreferencesUpdate,
)
from polar.user_organization.service import (
    user_organization as user_organization_service,
)
from polar.worker import enqueue_job

from .notification import (
    ALL_CHANNELS,
    INBOX_AND_EMAIL,
    NOTIFICATIONS,
    NOTIFICATIONS_BY_PAYLOAD,
    NotificationCategory,
    NotificationChannel,
    NotificationDefinition,
    NotificationPayload,
    NotificationPayloadBase,
    NotificationType,
)
from .repository import NotificationEventRepository, NotificationRepository

log: Logger = structlog.get_logger()

INBOX_UNREAD_COUNT_MAX = 100


class PartialNotification(BaseModel):
    type: NotificationType
    payload: NotificationPayload


def _legacy_channels(
    settings: OrganizationNotificationSettings, type: NotificationType
) -> frozenset[NotificationChannel] | None:
    """Channels chosen through the legacy settings, `None` if they don't cover `type`."""
    match type:
        case NotificationType.maintainer_new_product_sale:
            enabled = settings.get("new_order", False)
        case NotificationType.maintainer_new_paid_subscription:
            enabled = settings.get("new_subscription", False)
        case NotificationType.maintainer_subscription_renewal:
            enabled = settings.get("subscription_renewal", False)
        case NotificationType.maintainer_new_trial:
            enabled = settings.get("new_trial", settings.get("new_subscription", False))
        case NotificationType.maintainer_subscription_cancellation:
            enabled = settings.get("subscription_cancellation", False)
        case NotificationType.chargeback_prevention_refund:
            enabled = settings.get("chargeback_prevention", False)
            return INBOX_AND_EMAIL if enabled else frozenset()
        case _:
            return None
    return ALL_CHANNELS if enabled else frozenset()


def _chosen_channels(
    preferences: NotificationPreferences, definition: NotificationDefinition
) -> frozenset[NotificationChannel]:
    chosen = preferences["types"].get(definition.type)
    if chosen is None:
        return definition.default_channels
    return frozenset(NotificationChannel(channel) for channel in chosen)


def _with_inbox(
    channels: frozenset[NotificationChannel],
) -> frozenset[NotificationChannel]:
    """Email and push require the inbox."""
    return channels | {NotificationChannel.inbox} if channels else channels


def effective_channels(
    member: UserOrganization,
    definition: NotificationDefinition,
    *,
    is_free_product: bool,
) -> frozenset[NotificationChannel]:
    """Channels `member` gets `definition` on. Empty: the member gets nothing."""
    preferences = member.notification_preferences
    if preferences is None:
        settings = member.notification_settings
        if is_free_product and settings.get("exclude_free_products", False):
            return frozenset()
        chosen = _legacy_channels(settings, definition.type)
        channels = definition.default_channels if chosen is None else chosen
    else:
        if is_free_product and preferences["exclude_free_products"]:
            return frozenset()
        channels = _chosen_channels(preferences, definition)

    channels |= definition.required_channels
    return _with_inbox(channels)


def _stored(channels: Iterable[NotificationChannel]) -> list[str]:
    return sorted({channel.value for channel in channels})


def preferences_from_legacy(
    settings: OrganizationNotificationSettings,
) -> NotificationPreferences:
    """Preferences that deliver exactly what the legacy `settings` deliver."""
    types = {}
    for definition in NOTIFICATIONS.values():
        chosen = _legacy_channels(settings, definition.type)
        if chosen is not None and chosen != definition.default_channels:
            types[definition.type.value] = _stored(chosen)
    return {
        "types": types,
        "exclude_free_products": settings.get("exclude_free_products", False),
    }


def legacy_from_preferences(
    preferences: NotificationPreferences,
) -> OrganizationNotificationSettings:
    """Legacy settings for `preferences`: on when the type has a channel on."""

    def enabled(type: NotificationType) -> bool:
        return bool(_chosen_channels(preferences, NOTIFICATIONS[type]))

    return {
        "new_order": enabled(NotificationType.maintainer_new_product_sale),
        "new_subscription": enabled(NotificationType.maintainer_new_paid_subscription),
        "new_trial": enabled(NotificationType.maintainer_new_trial),
        "chargeback_prevention": enabled(NotificationType.chargeback_prevention_refund),
        "subscription_renewal": enabled(
            NotificationType.maintainer_subscription_renewal
        ),
        "subscription_cancellation": enabled(
            NotificationType.maintainer_subscription_cancellation
        ),
        "exclude_free_products": preferences["exclude_free_products"],
    }


def _member_preferences(member: UserOrganization) -> NotificationPreferences:
    preferences = member.notification_preferences
    if preferences is None:
        return preferences_from_legacy(member.notification_settings)
    return preferences


def _member_definitions(member: UserOrganization) -> list[NotificationDefinition]:
    """The types the role of `member` can receive."""
    return [
        definition
        for definition in NOTIFICATIONS.values()
        if definition.audience is None
        or member.role in roles_with_permission(definition.audience)
    ]


def _legacy_types() -> list[NotificationType]:
    return [type for type, definition in NOTIFICATIONS.items() if definition.legacy]


class NotificationsService:
    async def get(self, session: AsyncSession, id: UUID) -> Notification | None:
        stmt = (
            sql.select(Notification)
            .where(Notification.id == id)
            .options(joinedload(Notification.user))
        )

        res = await session.execute(stmt)
        return res.scalars().unique().one_or_none()

    async def get_for_user(
        self, session: AsyncReadSession, auth_subject: AuthSubject[User]
    ) -> Sequence[Notification]:
        repository = NotificationRepository.from_session(session)
        return await repository.list_readable(
            auth_subject, types=_legacy_types(), limit=100
        )

    async def list_inbox(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[User],
        *,
        organization_id: Collection[UUID] | None,
        category: Collection[NotificationCategory] | None,
        unread: bool | None,
        cursor: UUID | None,
        limit: int,
    ) -> tuple[Sequence[Notification], bool]:
        repository = NotificationRepository.from_session(session)
        return await repository.list_inbox(
            auth_subject,
            organization_id=organization_id,
            category=category,
            unread=unread,
            cursor=cursor,
            limit=limit,
        )

    async def count_inbox_unread(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[User],
        *,
        organization_id: Collection[UUID] | None,
    ) -> int:
        repository = NotificationRepository.from_session(session)
        return await repository.count_inbox_unread(
            auth_subject,
            organization_id=organization_id,
            limit=INBOX_UNREAD_COUNT_MAX,
        )

    async def update_inbox_notification(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        id: UUID,
        *,
        read: bool,
    ) -> Notification:
        repository = NotificationRepository.from_session(session)
        notification = await repository.get_inbox_notification(auth_subject, id)
        if notification is None:
            raise ResourceNotFound()
        if read == (notification.read_at is not None):
            return notification
        return await repository.update(
            notification, update_dict={"read_at": utc_now() if read else None}
        )

    async def mark_inbox_read(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        *,
        organization_id: UUID | None,
    ) -> None:
        repository = NotificationRepository.from_session(session)
        await repository.mark_inbox_read(
            auth_subject,
            organization_id=None if organization_id is None else [organization_id],
        )

    async def send_to_user(
        self,
        session: AsyncSession,
        user_id: UUID,
        organization_id: UUID,
        notif: PartialNotification,
    ) -> bool:
        notification = Notification(
            user_id=user_id,
            organization_id=organization_id,
            type=notif.type,
            payload=notif.payload.model_dump(mode="json"),
        )

        session.add(notification)
        await session.flush()
        enqueue_job("notifications.send", notification_id=notification.id)
        enqueue_job("notifications.push", notification_id=notification.id)
        return True

    async def send_to_org_members(
        self,
        session: AsyncSession,
        org_id: UUID,
        notif: PartialNotification,
        *,
        is_free_product: bool = False,
    ) -> None:
        _SETTING_KEY: dict[
            NotificationType,
            Literal["new_order", "new_subscription", "subscription_renewal"],
        ] = {
            NotificationType.maintainer_new_product_sale: "new_order",
            NotificationType.maintainer_new_paid_subscription: "new_subscription",
            NotificationType.maintainer_subscription_renewal: "subscription_renewal",
        }
        key = _SETTING_KEY.get(notif.type)
        members = await user_organization_service.list_by_org(session, org_id)

        for member in members:
            settings = member.notification_settings
            if key is not None and not settings[key]:
                continue

            if notif.type == NotificationType.maintainer_new_trial and not settings.get(
                "new_trial", settings["new_subscription"]
            ):
                continue

            if (
                notif.type == NotificationType.maintainer_subscription_cancellation
                and not settings.get("subscription_cancellation", False)
            ):
                continue

            if is_free_product and settings.get("exclude_free_products", False):
                continue

            await self.send_to_user(
                session=session,
                user_id=member.user_id,
                organization_id=org_id,
                notif=notif,
            )

    async def notify(
        self,
        session: AsyncSession,
        organization: Organization,
        payload: NotificationPayloadBase,
        *,
        dedup_key: str,
        is_free_product: bool = False,
    ) -> None:
        """
        Notify the members of `organization`.

        `dedup_key` names the occurrence of the fact: a second call with the same key
        for the same organization and type records nothing. It enqueues the dispatch
        again until the event is dispatched, because jobs are sent after the commit
        and the first one may never have reached Redis.
        """
        definition = NOTIFICATIONS_BY_PAYLOAD[type(payload)]
        repository = NotificationEventRepository.from_session(session)
        event_id = await repository.insert_or_get_undispatched(
            organization_id=organization.id,
            type=definition.type,
            payload=payload.model_dump(mode="json"),
            dedup_key=dedup_key,
            is_free_product=is_free_product,
        )
        if event_id is not None:
            enqueue_job("notifications.dispatch", event_id=event_id)

    async def dispatch(self, session: AsyncSession, event_id: UUID) -> None:
        event_repository = NotificationEventRepository.from_session(session)
        event = await event_repository.get_by_id(event_id)
        if event is None or event.dispatched_at is not None:
            return

        definition = NOTIFICATIONS[NotificationType(event.type)]
        members = await user_organization_service.list_by_org(
            session, event.organization_id
        )
        if definition.audience is not None:
            roles = roles_with_permission(definition.audience)
            members = [member for member in members if member.role in roles]

        recipients = {}
        for member in members:
            channels = effective_channels(
                member, definition, is_free_product=event.is_free_product
            )
            if channels:
                recipients[member.user_id] = (member, channels)

        repository = NotificationRepository.from_session(session)
        rows = await repository.insert_for_event(event, recipients.keys())

        # Jobs leave after the commit. Redis queues are written in the order each
        # was first used: emails go first and `notifications.dispatched` last, so
        # the event is marked dispatched only if every delivery reached its queue.
        # Until then a replay delivers again. Jobs routed to SQS leave after every
        # Redis job: if `email.send` or `notifications.push` is routed to SQS,
        # `notifications.dispatched` must be too.
        payload = definition.payload.model_validate(event.payload)
        emails = pushes = 0
        for user_id in rows:
            member, channels = recipients[user_id]
            if NotificationChannel.email in channels:
                enqueue_email_template(
                    payload.to_email(member.user.email),
                    to_email_addr=member.user.email,
                    subject=payload.subject(),
                    deduplication_key=event.dedup_key,
                    **payload.email_options(),
                )
                emails += 1
        for user_id, notification_id in rows.items():
            if NotificationChannel.push in recipients[user_id][1]:
                enqueue_job("notifications.push", notification_id=notification_id)
                pushes += 1
        enqueue_job("notifications.dispatched", event_id=event.id)

        log.info(
            "notifications.dispatch",
            event_id=event.id,
            type=event.type,
            recipients=len(rows),
            emails=emails,
            pushes=pushes,
        )

    async def mark_dispatched(self, session: AsyncSession, event_id: UUID) -> None:
        repository = NotificationEventRepository.from_session(session)
        event = await repository.get_by_id(event_id)
        if event is not None and event.dispatched_at is None:
            await repository.update(event, update_dict={"dispatched_at": utc_now()})

    def get_preferences(
        self, member: UserOrganization
    ) -> UserOrganizationNotificationPreferences:
        return UserOrganizationNotificationPreferences(
            types=[
                NotificationTypePreferences.model_validate_overlay(
                    definition,
                    default_channels=sorted(definition.default_channels),
                    required_channels=sorted(_with_inbox(definition.required_channels)),
                    channels=sorted(
                        effective_channels(member, definition, is_free_product=False)
                    ),
                )
                for definition in _member_definitions(member)
            ],
            exclude_free_products=_member_preferences(member)["exclude_free_products"],
        )

    def update_preferences(
        self,
        member: UserOrganization,
        update: UserOrganizationNotificationPreferencesUpdate,
    ) -> None:
        preferences = _member_preferences(member)
        types = dict(preferences["types"])
        if update.types is not MISSING:
            receivable = _member_definitions(member)
            errors: list[ValidationError] = []
            for name, channels in update.types.items():
                if name not in NOTIFICATIONS:
                    continue
                definition = NOTIFICATIONS[NotificationType(name)]
                error: LiteralString | None = None
                if definition not in receivable:
                    error = "Your role does not receive this notification."
                elif channels and NotificationChannel.inbox not in channels:
                    error = "Email and push require the inbox."
                elif not definition.required_channels <= set(channels):
                    error = "A required channel is missing."
                if error is None:
                    types[name] = _stored(channels)
                else:
                    errors.append(
                        {
                            "type": "value_error",
                            "loc": ("body", "types", name),
                            "msg": error,
                            "input": channels,
                        }
                    )
            if errors:
                raise PolarRequestValidationError(errors)

        member.notification_preferences = {
            "types": types,
            "exclude_free_products": (
                preferences["exclude_free_products"]
                if update.exclude_free_products is MISSING
                else update.exclude_free_products
            ),
        }
        member.notification_settings = legacy_from_preferences(
            member.notification_preferences
        )

    def get_legacy_settings(
        self, member: UserOrganization
    ) -> OrganizationNotificationSettings:
        return legacy_from_preferences(_member_preferences(member))

    def update_legacy_settings(
        self, member: UserOrganization, settings: OrganizationNotificationSettings
    ) -> None:
        """
        Write the legacy `settings` and bring the preferences in line with them.

        A setting turned off turns its type off. A setting turned on gives its type
        the legacy channels only if the type was off: channels chosen one by one
        survive an update from a client that only knows the settings.
        """
        preferences = member.notification_preferences
        if preferences is None:
            preferences = preferences_from_legacy(
                {**member.notification_settings, **settings}
            )
        merged: OrganizationNotificationSettings = {
            **legacy_from_preferences(preferences),
            **settings,
        }
        types = dict(preferences["types"])
        for definition in NOTIFICATIONS.values():
            legacy = _legacy_channels(merged, definition.type)
            if legacy is not None and bool(legacy) != bool(
                _chosen_channels(preferences, definition)
            ):
                types[definition.type.value] = _stored(legacy)

        member.notification_settings = merged
        member.notification_preferences = {
            "types": types,
            "exclude_free_products": merged.get("exclude_free_products", False),
        }

    def parse_payload(self, n: Notification) -> NotificationPayloadBase:
        definition = NOTIFICATIONS[NotificationType(n.type)]
        return definition.payload.model_validate(n.payload)

    async def get_user_last_read(
        self,
        session: AsyncReadSession,
        user_id: UUID,
        newest_first: Sequence[Notification],
    ) -> UUID | None:
        stmt = sql.select(UserNotification).where(UserNotification.user_id == user_id)
        res = await session.execute(stmt)
        user_notif = res.scalar_one_or_none()
        stored = user_notif.last_read_notification_id if user_notif else None

        # The installed app shows its badge unless this is the newest row, so it
        # stops before the oldest unread one. Rows up to the stored cursor are read.
        last_read = None
        for notification in newest_first:
            if notification.id == stored:
                break
            if notification.read_at is None:
                last_read = None
            elif last_read is None:
                last_read = notification.id
        return last_read or stored

    async def set_user_last_read(
        self, session: AsyncSession, user_id: UUID, notification_id: UUID
    ) -> None:
        stmt = (
            sql.insert(UserNotification)
            .values(user_id=user_id, last_read_notification_id=notification_id)
            .on_conflict_do_update(
                index_elements=[UserNotification.user_id],
                set_={"last_read_notification_id": notification_id},
            )
        )
        await session.execute(stmt)

        repository = NotificationRepository.from_session(session)
        await repository.mark_read_until(
            user_id, notification_id, types=_legacy_types()
        )


notifications = NotificationsService()
