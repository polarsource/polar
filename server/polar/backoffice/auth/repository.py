from uuid import UUID

from reauth.timestamp import get_current_timestamp
from sqlalchemy import delete, select
from sqlalchemy.orm import contains_eager

from polar.kit.crypto import get_token_hash_candidates
from polar.kit.repository import RepositoryBase, RepositoryTokenHashMixin
from polar.kit.utils import utc_now
from polar.models import (
    BackofficeAuthenticationSession,
    BackofficeUser,
    BackofficeUserSession,
)


class BackofficeAuthenticationSessionRepository(
    RepositoryBase[BackofficeAuthenticationSession]
):
    model = BackofficeAuthenticationSession

    async def is_deleted(self, id: UUID) -> bool:
        return bool(
            await self.session.scalar(
                select(BackofficeAuthenticationSession.deleted_at).where(
                    BackofficeAuthenticationSession.id == id
                )
            )
        )

    async def delete_expired(self) -> None:
        await self.session.execute(
            delete(BackofficeAuthenticationSession).where(
                BackofficeAuthenticationSession.expires_at <= get_current_timestamp()
            )
        )


class BackofficeUserSessionRepository(
    RepositoryBase[BackofficeUserSession],
    RepositoryTokenHashMixin[BackofficeUserSession],
):
    model = BackofficeUserSession
    token_hash_attribute = "token_hash"

    async def get_active(self, token: str) -> BackofficeUserSession | None:
        candidates = get_token_hash_candidates(token)
        statement = (
            select(BackofficeUserSession)
            .join(BackofficeUserSession.user)
            .options(contains_eager(BackofficeUserSession.user))
            .where(
                self.token_hash_clause(candidates),
                BackofficeUserSession.expires_at > utc_now(),
                BackofficeUserSession.deleted_at.is_(None),
                BackofficeUser.deleted_at.is_(None),
            )
        )
        user_session = await self.get_one_or_none(statement)
        if user_session is None:
            return None
        return await self.rehash_token(user_session, candidates)

    async def revoke(self, token: str) -> None:
        await self.session.execute(
            delete(BackofficeUserSession).where(
                self.token_hash_clause(get_token_hash_candidates(token))
            )
        )

    async def delete_expired(self) -> None:
        await self.session.execute(
            delete(BackofficeUserSession).where(
                BackofficeUserSession.expires_at <= utc_now()
            )
        )
