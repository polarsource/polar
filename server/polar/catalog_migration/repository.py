from uuid import UUID

from sqlalchemy import Select, select

from polar.authz.types import AccessibleOrganizationID
from polar.kit.repository import (
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
)
from polar.models import CatalogMigration


class CatalogMigrationRepository(
    RepositorySoftDeletionIDMixin[CatalogMigration, UUID],
    RepositorySoftDeletionMixin[CatalogMigration],
    RepositoryBase[CatalogMigration],
):
    model = CatalogMigration

    async def has_running(self, organization_id: UUID) -> bool:
        statement = select(
            self.get_base_statement()
            .where(
                CatalogMigration.organization_id == organization_id,
                CatalogMigration.completed_at.is_(None),
            )
            .exists()
        )
        return bool(await self.session.scalar(statement))

    def get_statement_by_org_ids(
        self, org_ids: set[AccessibleOrganizationID]
    ) -> Select[CatalogMigration]:
        return (
            self.get_base_statement()
            .where(CatalogMigration.organization_id.in_(org_ids))
            .order_by(CatalogMigration.created_at.desc(), CatalogMigration.id.desc())
        )
