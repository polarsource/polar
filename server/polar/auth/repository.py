from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Table, delete, update

from polar.kit.crypto import get_token_hash_candidates
from polar.kit.db.models import RecordModel
from polar.kit.repository import RepositoryBase, RepositoryTokenHashMixin
from polar.kit.repository.base import RepositoryIDMixin
from polar.kit.utils import utc_now
from polar.models import (
    AuthenticationSession,
    BackupCodesEnrollment,
    EmailOTP,
    OAuth2State,
    UserSession,
)


def auth_table(model: type[RecordModel]) -> Table:
    table = model.__table__
    assert isinstance(table, Table)
    return table


class BackupCodesEnrollmentRepository(RepositoryBase[BackupCodesEnrollment]):
    model = BackupCodesEnrollment

    async def get_batch(
        self, after: UUID | None, limit: int, *, for_update: bool
    ) -> Sequence[BackupCodesEnrollment]:
        statement = self.get_base_statement().order_by(self.model.id).limit(limit)
        if after is not None:
            statement = statement.where(self.model.id > after)
        if for_update:
            statement = statement.with_for_update().execution_options(
                populate_existing=True
            )
        return await self.get_all(statement)


class EmailOTPRepository(RepositoryBase[EmailOTP], RepositoryIDMixin[EmailOTP, UUID]):
    model = EmailOTP

    async def set_code_verifier(self, id: UUID, verifier: str) -> None:
        await self.session.execute(
            update(EmailOTP).where(EmailOTP.id == id).values(code_verifier=verifier)
        )

    async def delete_expired(self) -> None:
        statement = delete(EmailOTP).where(
            EmailOTP.expires_at < int(utc_now().timestamp())
        )
        await self.session.execute(statement)


class AuthenticationSessionRepository(
    RepositoryBase[AuthenticationSession],
    RepositoryIDMixin[AuthenticationSession, UUID],
):
    model = AuthenticationSession

    async def delete_expired(self) -> None:
        statement = delete(AuthenticationSession).where(
            AuthenticationSession.expires_at < int(utc_now().timestamp())
        )
        await self.session.execute(statement)


class UserSessionRepository(
    RepositoryBase[UserSession],
    RepositoryIDMixin[UserSession, UUID],
    RepositoryTokenHashMixin[UserSession],
):
    model = UserSession
    token_hash_attribute = "token"

    async def get_by_token(
        self, token: str, *, expired: bool = False
    ) -> UserSession | None:
        candidates = get_token_hash_candidates(token)
        statement = self.get_base_statement().where(self.token_hash_clause(candidates))
        if not expired:
            statement = statement.where(UserSession.expires_at > utc_now())
        user_session = await self.get_one_or_none(statement)
        if user_session is None:
            return None
        return await self.rehash_token(user_session, candidates)


class OAuth2StateRepository(RepositoryBase[OAuth2State]):
    model = OAuth2State

    async def delete_expired(self) -> None:
        await self.session.execute(
            delete(OAuth2State).where(
                OAuth2State.expires_at < int(utc_now().timestamp())
            )
        )
