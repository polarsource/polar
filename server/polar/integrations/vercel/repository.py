from uuid import UUID

from polar.kit.repository import RepositoryBase, RepositorySoftDeletionMixin
from polar.models import VercelDrain


class VercelDrainRepository(
    RepositorySoftDeletionMixin[VercelDrain], RepositoryBase[VercelDrain]
):
    model = VercelDrain

    async def get_by_organization_id(self, organization_id: UUID) -> VercelDrain | None:
        statement = self.get_base_statement().where(
            VercelDrain.organization_id == organization_id
        )
        return await self.get_one_or_none(statement)
