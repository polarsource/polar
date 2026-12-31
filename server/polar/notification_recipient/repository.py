from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from polar.kit.repository import (
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
)
from polar.kit.repository.base import Options
from polar.kit.utils import utc_now
from polar.models.notification_recipient import NotificationRecipient

from .schemas import NotificationRecipientPlatform


class NotificationRecipientRepository(
    RepositorySoftDeletionIDMixin[NotificationRecipient, UUID],
    RepositorySoftDeletionMixin[NotificationRecipient],
    RepositoryBase[NotificationRecipient],
):
    model = NotificationRecipient

    async def delete(
        self, notification_recipient_id: UUID, user_id: UUID, *, flush: bool = False
    ) -> None:
        # First get the notification recipient
        statement = (
            self.get_base_statement()
            .where(NotificationRecipient.id == notification_recipient_id)
            .where(NotificationRecipient.user_id == user_id)
        )
        notification_recipient = await self.get_one_or_none(statement)

        # If notification recipient exists, soft delete it
        if notification_recipient:
            await self.soft_delete(notification_recipient, flush=flush)

    async def list_by_user(
        self,
        user_id: UUID,
        platform: NotificationRecipientPlatform | None,
        expo_push_token: str | None,
        *,
        options: Options = (),
    ) -> Sequence[NotificationRecipient]:
        statement = self.get_base_statement().where(
            NotificationRecipient.user_id == user_id
        )

        if expo_push_token:
            statement = statement.where(
                NotificationRecipient.expo_push_token == expo_push_token
            )

        if platform:
            statement = statement.where(NotificationRecipient.platform == platform)

        return await self.get_all(statement.options(*options))

    async def soft_delete_by_expo_token_for_other_users(
        self, expo_push_token: str, user_id: UUID
    ) -> None:
        statement = (
            update(NotificationRecipient)
            .where(
                NotificationRecipient.expo_push_token == expo_push_token,
                NotificationRecipient.user_id != user_id,
                NotificationRecipient.deleted_at.is_(None),
            )
            .values(deleted_at=utc_now())
        )
        await self.session.execute(statement)

    async def upsert(
        self,
        *,
        user_id: UUID,
        platform: NotificationRecipientPlatform,
        expo_push_token: str,
    ) -> NotificationRecipient:
        statement = (
            pg_insert(NotificationRecipient)
            .values(user_id=user_id, platform=platform, expo_push_token=expo_push_token)
            .on_conflict_do_update(
                index_elements=["user_id", "expo_push_token", "deleted_at"],
                set_={"modified_at": utc_now()},
            )
            .returning(NotificationRecipient)
        )
        result = await self.session.execute(
            statement, execution_options={"populate_existing": True}
        )
        return result.scalar_one()
