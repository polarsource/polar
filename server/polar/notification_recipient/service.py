from collections.abc import Sequence
from uuid import UUID

from polar.auth.models import AuthSubject
from polar.kit.db.locking import pg_advisory_xact_lock
from polar.models.notification_recipient import NotificationRecipient
from polar.models.user import User
from polar.postgres import AsyncSession

from .repository import NotificationRecipientRepository
from .schemas import (
    NotificationRecipientCreate,
    NotificationRecipientPlatform,
)


class NotificationRecipientService:
    async def list_by_user(
        self,
        session: AsyncSession,
        user_id: UUID,
        expo_push_token: str | None,
        platform: NotificationRecipientPlatform | None,
    ) -> Sequence[NotificationRecipient]:
        repository = NotificationRecipientRepository.from_session(session)
        return await repository.list_by_user(
            user_id, expo_push_token=expo_push_token, platform=platform
        )

    async def create(
        self,
        session: AsyncSession,
        notification_recipient_create: NotificationRecipientCreate,
        auth_subject: AuthSubject[User],
    ) -> NotificationRecipient:
        repository = NotificationRecipientRepository.from_session(session)

        user_id = auth_subject.subject.id
        expo_push_token = notification_recipient_create.expo_push_token

        # Same device, different account: only the latest account keeps the token.
        # The lock makes two accounts registering it at once take turns.
        await pg_advisory_xact_lock(
            session, "notification_recipient.expo_push_token", expo_push_token
        )
        await repository.soft_delete_by_expo_token_for_other_users(
            expo_push_token, user_id
        )

        return await repository.upsert(
            user_id=user_id,
            platform=notification_recipient_create.platform,
            expo_push_token=expo_push_token,
        )

    async def delete(
        self, session: AsyncSession, auth_subject: AuthSubject[User], id: UUID
    ) -> None:
        repository = NotificationRecipientRepository.from_session(session)
        await repository.delete(id, auth_subject.subject.id)


notification_recipient = NotificationRecipientService()
