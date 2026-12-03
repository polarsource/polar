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

    async def get_readable_by_id(
        self, organization_ids: set[UUID], id: UUID
    ) -> CatalogMigration | None:
        statement = self.get_base_statement().where(
            CatalogMigration.id == id,
            CatalogMigration.organization_id.in_(organization_ids),
        )
        return await self.get_one_or_none(statement)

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
