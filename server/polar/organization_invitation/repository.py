from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import Select
from sqlalchemy.orm import contains_eager, joinedload

from polar.kit.crypto import get_token_hash_candidates
from polar.kit.db.locking import pg_advisory_xact_lock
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

    async def lock(self, organization_id: UUID) -> None:
        """Serialize invitation sends for an organization."""
        await pg_advisory_xact_lock(
            self.session, "organization_invitation", organization_id
        )

    async def count_created_since(self, organization_id: UUID, since: datetime) -> int:
        """Count the organization's invitations, accepted and revoked ones included."""
        return await self.count(
            self.get_base_statement(include_deleted=True).where(
                OrganizationInvitation.organization_id == organization_id,
                OrganizationInvitation.created_at > since,
            )
        )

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

    def get_pending_by_organization_statement(
        self, organization_id: UUID
    ) -> Select[OrganizationInvitation]:
        return self.get_base_statement().where(
            OrganizationInvitation.organization_id == organization_id,
            OrganizationInvitation.accepted_at.is_(None),
        )

    async def list_pending_by_organization(
        self, organization_id: UUID
    ) -> Sequence[OrganizationInvitation]:
        statement = (
            self.get_pending_by_organization_statement(organization_id)
            .where(OrganizationInvitation.expires_at > utc_now())
            .options(joinedload(OrganizationInvitation.inviter))
            .order_by(OrganizationInvitation.created_at.desc())
        )
        return await self.get_all(statement)

    async def get_pending_by_id(
        self, organization_id: UUID, id: UUID
    ) -> OrganizationInvitation | None:
        statement = self.get_pending_by_organization_statement(organization_id).where(
            OrganizationInvitation.id == id
        )
        return await self.get_one_or_none(statement)

    async def get_pending_by_email(
        self, organization_id: UUID, email: str
    ) -> OrganizationInvitation | None:
        statement = self.get_pending_by_organization_statement(organization_id).where(
            OrganizationInvitation.email == email.lower()
        )
        return await self.get_one_or_none(statement)
