from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.orm import Session, contains_eager, joinedload

from polar.kit.repository import (
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
)
from polar.models import FederationPolicy, OAuth2Client, Organization


class FederationPolicyRepository(
    RepositorySoftDeletionIDMixin[FederationPolicy, UUID],
    RepositorySoftDeletionMixin[FederationPolicy],
    RepositoryBase[FederationPolicy],
):
    model = FederationPolicy

    def get_statement_by_organization(
        self, organization_id: UUID
    ) -> Select[FederationPolicy]:
        return self.get_base_statement().where(
            FederationPolicy.organization_id == organization_id
        )

    async def get_by_organization_and_id(
        self, organization_id: UUID, id: UUID
    ) -> FederationPolicy | None:
        statement = (
            self.get_statement_by_organization(organization_id)
            .where(FederationPolicy.id == id)
            .options(joinedload(FederationPolicy.oauth2_client))
        )
        return await self.get_one_or_none(statement)


def get_matching_federation_policies(
    session: Session,
    *,
    organization_id: UUID,
    issuer: str,
    subject: str,
    audiences: Sequence[str],
) -> Sequence[FederationPolicy]:
    statement = (
        select(FederationPolicy)
        .join(FederationPolicy.organization)
        .join(FederationPolicy.oauth2_client)
        .where(
            ~FederationPolicy.is_deleted,
            FederationPolicy.organization_id == organization_id,
            FederationPolicy.issuer == issuer,
            FederationPolicy.subject == subject,
            FederationPolicy.audience.in_(audiences),
            Organization.can_authenticate,
            ~OAuth2Client.is_deleted,
        )
        .options(
            contains_eager(FederationPolicy.organization),
            contains_eager(FederationPolicy.oauth2_client),
        )
    )
    return session.execute(statement).unique().scalars().all()
