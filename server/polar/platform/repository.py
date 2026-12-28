from uuid import UUID

from sqlalchemy import Select

from polar.kit.repository import (
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
)
from polar.models import Platform


class PlatformRepository(
    RepositorySoftDeletionIDMixin[Platform, UUID],
    RepositorySoftDeletionMixin[Platform],
    RepositoryBase[Platform],
):
    model = Platform

    def get_list_statement(self) -> Select[Platform]:
        return self.get_base_statement().order_by(Platform.name, Platform.id)
