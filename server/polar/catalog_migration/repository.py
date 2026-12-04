from uuid import UUID

from sqlalchemy import select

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
