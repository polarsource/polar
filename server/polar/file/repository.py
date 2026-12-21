from collections.abc import Collection, Sequence
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.orm import joinedload

from polar.authz.types import AccessibleOrganizationID
from polar.kit.repository import (
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
    RepositorySortingMixin,
    SortingClause,
)
from polar.kit.sorting import Sorting
from polar.models import File
from polar.models.file import FileServiceTypes

from .sorting import FileSortProperty


class FileRepository(
    RepositorySortingMixin[File, FileSortProperty],
    RepositorySoftDeletionIDMixin[File, UUID],
    RepositorySoftDeletionMixin[File],
    RepositoryBase[File],
):
    model = File

    def get_statement_by_org_ids(
        self, org_ids: set[AccessibleOrganizationID]
    ) -> Select[File]:
        statement = self.get_base_statement()
        statement = statement.where(File.organization_id.in_(org_ids))
        return statement

    async def get_names_by_ids(
        self, organization_id: UUID, ids: Collection[UUID]
    ) -> dict[UUID, str]:
        statement = select(File.id, File.name).where(
            File.organization_id == organization_id,
            File.id.in_(ids),
            File.deleted_at.is_(None),
            File.is_enabled.is_(True),
            File.flagged_malicious_at.is_(None),
        )
        result = await self.session.execute(statement)
        return {id: name for id, name in result.all()}

    async def get_by_path(self, path: str) -> File | None:
        statement = (
            self.get_base_statement()
            .where(File.path == path)
            .options(joinedload(File.organization))
        )
        return await self.get_one_or_none(statement)

    async def paginate_by_organization(
        self,
        organization_id: UUID,
        *,
        service: FileServiceTypes | None = None,
        sorting: Sequence[Sorting[FileSortProperty]] = (
            (FileSortProperty.created_at, True),
        ),
        limit: int,
        page: int,
    ) -> tuple[list[File], int]:
        """Get paginated files for an organization, optionally filtered by service type."""
        statement = self.get_base_statement().where(
            File.organization_id == organization_id,
            File.is_uploaded,
        )

        if service is not None:
            statement = statement.where(File.service == service)

        statement = self.apply_sorting(statement, sorting)

        return await self.paginate(statement, limit=limit, page=page)

    def get_sorting_clause(self, property: FileSortProperty) -> SortingClause:
        match property:
            case FileSortProperty.created_at:
                return File.created_at
            case FileSortProperty.file_name:
                return File.name
