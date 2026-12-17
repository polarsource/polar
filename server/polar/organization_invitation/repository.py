from sqlalchemy.orm import contains_eager, joinedload

from polar.kit.crypto import get_token_hash_candidates
from polar.kit.repository import (
    RepositoryBase,
    RepositorySoftDeletionMixin,
    RepositoryTokenHashMixin,
)
from polar.kit.utils import utc_now
from polar.models import Organization, OrganizationInvitation


class OrganizationInvitationRepository(
    RepositoryTokenHashMixin[OrganizationInvitation],
    RepositorySoftDeletionMixin[OrganizationInvitation],
    RepositoryBase[OrganizationInvitation],
):
    model = OrganizationInvitation
    token_hash_attribute = "token_hash"

    async def get_pending_by_token(self, token: str) -> OrganizationInvitation | None:
        if not token.isascii():
            return None
        statement = (
            self.get_base_statement()
            .join(OrganizationInvitation.organization)
            .where(
                self.token_hash_clause(get_token_hash_candidates(token)),
                OrganizationInvitation.accepted_at.is_(None),
                OrganizationInvitation.expires_at > utc_now(),
                Organization.deleted_at.is_(None),
            )
            .options(
                contains_eager(OrganizationInvitation.organization),
                joinedload(OrganizationInvitation.inviter),
            )
        )
        return await self.get_one_or_none(statement)
