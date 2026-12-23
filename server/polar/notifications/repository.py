from collections.abc import Collection, Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from polar.auth.models import AuthSubject, User
from polar.authz.repository import select_accessible_org_ids
from polar.kit.repository import RepositoryBase, RepositoryIDMixin
from polar.kit.utils import utc_now
from polar.models.notification import Notification
from polar.models.notification_event import NotificationEvent
from polar.types import JSONDict

from .notification import NotificationType


class NotificationRepository(RepositoryBase[Notification]):
    model = Notification

    async def list_readable(
        self,
        auth_subject: AuthSubject[User],
        *,
        types: Collection[NotificationType],
        limit: int,
    ) -> Sequence[Notification]:
        statement = (
            self.get_base_statement()
            .where(
                Notification.user_id == auth_subject.subject.id,
                Notification.type.in_(types),
                or_(
                    Notification.organization_id.is_(None),
                    Notification.organization_id.in_(
                        select_accessible_org_ids(auth_subject)
                    ),
                ),
            )
            .order_by(Notification.created_at.desc())
            .limit(limit)
        )
        return await self.get_all(statement)

    async def mark_read_until(
        self, user_id: UUID, notification_id: UUID, *, types: Collection[str]
    ) -> None:
        target_created_at = (
            select(Notification.created_at)
            .where(Notification.id == notification_id, Notification.user_id == user_id)
            .scalar_subquery()
        )
        statement = (
            update(Notification)
            .where(
                Notification.user_id == user_id,
                Notification.type.in_(types),
                Notification.read_at.is_(None),
                Notification.created_at <= target_created_at,
            )
            .values(read_at=utc_now())
            .execution_options(synchronize_session=False)
        )
        await self.session.execute(statement)

    async def insert_for_event(
        self, event: NotificationEvent, user_ids: Collection[UUID]
    ) -> dict[UUID, UUID]:
        """
        Returns the notification id of each user for the event, after inserting
        the missing ones.
        """
        if not user_ids:
            return {}
        await self.session.execute(
            insert(Notification).on_conflict_do_nothing(
                index_elements=["event_id", "user_id"],
                index_where=Notification.event_id.is_not(None),
            ),
            [
                {
                    "user_id": user_id,
                    "event_id": event.id,
                    "organization_id": event.organization_id,
                    "type": event.type,
                    "payload": event.payload,
                }
                for user_id in user_ids
            ],
        )
        result = await self.session.execute(
            select(Notification.user_id, Notification.id).where(
                Notification.event_id == event.id,
                Notification.user_id.in_(user_ids),
            )
        )
        return {user_id: id for user_id, id in result}


class NotificationEventRepository(
    RepositoryIDMixin[NotificationEvent, UUID], RepositoryBase[NotificationEvent]
):
    model = NotificationEvent

    async def insert_or_get_undispatched(
        self,
        *,
        organization_id: UUID,
        type: str,
        payload: JSONDict,
        dedup_key: str,
        is_free_product: bool,
    ) -> UUID | None:
        """
        Returns the id of the event to dispatch: the new one, or the existing one if
        it was never dispatched. `None` if the existing one was. The existing event
        keeps what its first call stored.
        """
        statement = (
            insert(NotificationEvent)
            .values(
                organization_id=organization_id,
                type=type,
                payload=payload,
                dedup_key=dedup_key,
                is_free_product=is_free_product,
            )
            .on_conflict_do_update(
                index_elements=["organization_id", "type", "dedup_key"],
                set_={"modified_at": utc_now()},
                where=NotificationEvent.dispatched_at.is_(None),
            )
            .returning(NotificationEvent.id)
        )
        return await self.session.scalar(statement)

    async def delete_before(self, before: datetime) -> None:
        statement = delete(NotificationEvent).where(
            NotificationEvent.created_at < before
        )
        await self.session.execute(statement)
