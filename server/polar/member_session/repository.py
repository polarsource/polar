from uuid import UUID

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import contains_eager

from polar.kit.crypto import get_token_hash_candidates
from polar.kit.repository import (
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
    RepositoryTokenHashMixin,
)
from polar.kit.utils import utc_now
from polar.models import Member, MemberSession
from polar.models.customer import Customer


class MemberSessionRepository(
    RepositorySoftDeletionIDMixin[MemberSession, UUID],
    RepositorySoftDeletionMixin[MemberSession],
    RepositoryTokenHashMixin[MemberSession],
    RepositoryBase[MemberSession],
):
    model = MemberSession
    token_hash_attribute = "token"

    async def get_by_token(
        self, token: str, *, expired: bool = False
    ) -> MemberSession | None:
        candidates = get_token_hash_candidates(token)
        statement = (
            select(MemberSession)
            .join(MemberSession.member)
            .join(Member.customer)
            .where(
                self.token_hash_clause(candidates),
                ~MemberSession.is_deleted,
                ~Member.is_deleted,
                Customer.can_authenticate,
            )
            .options(
                contains_eager(MemberSession.member)
                .contains_eager(Member.customer)
                .joinedload(Customer.organization)
            )
        )
        if not expired:
            statement = statement.where(MemberSession.expires_at > utc_now())

        result = await self.session.execute(statement)
        member_session = result.unique().scalar_one_or_none()
        if member_session is None:
            return None
        return await self.rehash_token(member_session, candidates)

    async def revoke_by_member_id(self, member_id: UUID) -> None:
        await self.session.execute(
            update(MemberSession)
            .where(MemberSession.member_id == member_id, ~MemberSession.is_deleted)
            .values(deleted_at=utc_now())
        )

    async def delete_expired(self) -> None:
        now = utc_now()
        statement = delete(MemberSession).where(
            MemberSession.expires_at < now,
            # `proof_nonce` refuses a replayed proof for as long as the row exists.
            or_(
                MemberSession.proof_expires_at.is_(None),
                MemberSession.proof_expires_at < now,
            ),
        )
        await self.session.execute(statement)
