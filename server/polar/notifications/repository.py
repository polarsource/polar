from collections.abc import Collection, Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, and_, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import joinedload

from polar.auth.models import AuthSubject, User
from polar.auth.permission import OrganizationPermission
from polar.authz.repository import select_accessible_org_ids
from polar.kit.pagination import count_subquery
from polar.kit.repository import RepositoryBase, RepositoryIDMixin
from polar.kit.utils import utc_now
from polar.models.notification import Notification
from polar.models.notification_event import NotificationEvent
from polar.types import JSONDict

from .notification import NOTIFICATIONS, NotificationCategory, NotificationType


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
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(limit)
        )
        return await self.get_all(statement)

    async def list_inbox(
        self,
        auth_subject: AuthSubject[User],
        *,
        organization_id: Collection[UUID] | None,
        category: Collection[NotificationCategory] | None,
        unread: bool | None,
        cursor: UUID | None,
        limit: int,
    ) -> tuple[Sequence[Notification], bool]:
        """
        Returns a page of notifications, newest first, and whether another one follows.

        `cursor` is the id of the last notification of the previous page.
        """
        statement = (
            self.get_base_statement()
            .where(*self._get_inbox_clauses(auth_subject, organization_id, category))
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .options(joinedload(Notification.organization))
        )
        if unread is not None:
            statement = statement.where(
                Notification.read_at.is_(None)
                if unread
                else Notification.read_at.is_not(None)
            )
        if cursor is not None:
            cursor_created_at = (
                select(Notification.created_at)
                .where(
                    Notification.id == cursor,
                    Notification.user_id == auth_subject.subject.id,
                )
                .scalar_subquery()
            )
            statement = statement.where(
                Notification.created_at <= cursor_created_at,
                or_(
                    Notification.created_at < cursor_created_at,
                    Notification.id < cursor,
                ),
            )
        return await self.paginate_has_more(statement, limit=limit, page=1)

    async def count_inbox_unread(
        self,
        auth_subject: AuthSubject[User],
        *,
        organization_id: Collection[UUID] | None,
        limit: int,
    ) -> int:
        statement = (
            self.get_base_statement()
            .where(
                *self._get_inbox_clauses(auth_subject, organization_id),
                Notification.read_at.is_(None),
            )
            .limit(limit)
        )
        result = await self.session.execute(
            select(func.count()).select_from(count_subquery(statement))
        )
        return result.scalar_one()

    async def get_inbox_notification(
        self, auth_subject: AuthSubject[User], id: UUID
    ) -> Notification | None:
        statement = (
            self.get_base_statement()
            .where(Notification.id == id, *self._get_inbox_clauses(auth_subject))
            .options(joinedload(Notification.organization))
        )
        return await self.get_one_or_none(statement)

    async def mark_inbox_read(
        self,
        auth_subject: AuthSubject[User],
        *,
        organization_id: Collection[UUID] | None,
    ) -> None:
        statement = (
            update(Notification)
            .where(
                *self._get_inbox_clauses(auth_subject, organization_id),
                Notification.read_at.is_(None),
            )
            .values(read_at=utc_now())
            .execution_options(synchronize_session=False)
        )
        await self.session.execute(statement)

    def _get_inbox_clauses(
        self,
        auth_subject: AuthSubject[User],
        organization_id: Collection[UUID] | None = None,
        category: Collection[NotificationCategory] | None = None,
    ) -> list[ColumnElement[bool]]:
        types_by_audience: dict[
            OrganizationPermission | None, list[NotificationType]
        ] = {}
        for type, definition in NOTIFICATIONS.items():
            if category is None or definition.category in category:
                types_by_audience.setdefault(definition.audience, []).append(type)
        clauses = [
            Notification.user_id == auth_subject.subject.id,
            or_(
                *(
                    and_(
                        Notification.type.in_(types),
                        Notification.organization_id.in_(
                            select_accessible_org_ids(auth_subject, permission=audience)
                        ),
                    )
                    for audience, types in types_by_audience.items()
                )
            ),
        ]
        if organization_id is not None:
            clauses.append(Notification.organization_id.in_(organization_id))
        return clauses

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
