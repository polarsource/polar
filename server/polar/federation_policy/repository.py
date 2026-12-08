from uuid import UUID

from sqlalchemy import Select
from sqlalchemy.orm import joinedload

from polar.kit.repository import (
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
)
from polar.models import FederationPolicy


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
