from typing import Annotated

from fastapi import Depends, Query, Response
from pydantic import UUID4

from polar.catalog import auth
from polar.exceptions import NotPermitted, ResourceNotFound
from polar.kit.pagination import ListResource, PaginationParamsQuery
from polar.models import CatalogMigration
from polar.openapi import APITag
from polar.postgres import (
    AsyncReadSession,
    AsyncSession,
    get_db_read_session,
    get_db_session,
)
from polar.routing import APIRouter

from .schemas import CatalogMigration as CatalogMigrationSchema
from .schemas import (
    CatalogMigrationCreate,
    CatalogMigrationListParams,
    CatalogMigrationPreview,
    CatalogMigrationPreviewParams,
)
from .service import CatalogMigrationRunning, NoLiveCatalog
from .service import catalog_migration as catalog_migration_service

router = APIRouter(prefix="/catalogs/migrations", tags=["catalogs", APITag.private])


@router.get(
    "/",
    summary="List Catalog Migrations",
    response_model=ListResource[CatalogMigrationSchema],
)
async def list_migrations(
    filters: Annotated[CatalogMigrationListParams, Query()],
    auth_subject: auth.CatalogRead,
    pagination: PaginationParamsQuery,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> ListResource[CatalogMigrationSchema]:
    """List catalog migrations, newest first."""
    results, count = await catalog_migration_service.list(
        session,
        auth_subject,
        organization_id=filters.organization_id,
        pagination=pagination,
    )
    return ListResource.from_paginated_results(
        [CatalogMigrationSchema.model_validate(result) for result in results],
        count,
        pagination,
    )


@router.post(
    "/",
    summary="Create Catalog Migration",
    status_code=201,
    response_model=CatalogMigrationSchema | CatalogMigrationPreview,
    responses={
        200: {
            "description": "Dry run: what the migration would move.",
            "model": CatalogMigrationPreview,
        },
        201: {"description": "Migration started."},
        403: {
            "description": (
                "You can't move this organization's subscriptions, or it "
                "doesn't use config as code."
            ),
            "model": NotPermitted.schema(),
        },
        409: {
            "description": (
                "The organization has no live catalog, or a migration is "
                "already running."
            ),
            "model": NoLiveCatalog.schema() | CatalogMigrationRunning.schema(),
        },
    },
)
async def create_migration(
    migration_create: CatalogMigrationCreate,
    auth_subject: auth.CatalogMigrationWrite,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
) -> CatalogMigration | CatalogMigrationPreview:
    """Move the customers on archived catalog versions to the live catalog.

    Each subscription switches to the live version of its product at its next
    renewal, and its unused rollover credits move to the live meters then.
    Credits on a meter version none of the customer's subscriptions use move
    right away, for example a pack bought by a customer without a subscription.
    Canceling subscriptions and those with a pending change are left alone.

    With `dry_run`, nothing changes: you get counts of what would move."""
    result = await catalog_migration_service.create(
        session, auth_subject, migration_create
    )
    if isinstance(result, CatalogMigrationPreview):
        response.status_code = 200
    return result


@router.get(
    "/preview",
    summary="Preview Catalog Migration",
    response_model=CatalogMigrationPreview,
    responses={
        403: {
            "description": (
                "You can't read this organization's subscriptions, or it "
                "doesn't use config as code."
            ),
            "model": NotPermitted.schema(),
        },
        409: {
            "description": (
                "The organization has no live catalog, or a migration is "
                "already running."
            ),
            "model": NoLiveCatalog.schema() | CatalogMigrationRunning.schema(),
        },
    },
)
async def preview_migration(
    params: Annotated[CatalogMigrationPreviewParams, Query()],
    auth_subject: auth.CatalogRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> CatalogMigrationPreview:
    """Count what a migration of the whole organization would move if it
    started now. To preview one limited to some customers, create it with
    `dry_run`."""
    return await catalog_migration_service.get_preview(session, auth_subject, params)


@router.get(
    "/{id}",
    summary="Get Catalog Migration",
    response_model=CatalogMigrationSchema,
    responses={
        404: {
            "description": "Catalog migration not found.",
            "model": ResourceNotFound.schema(),
        }
    },
)
async def get_migration(
    id: UUID4,
    auth_subject: auth.CatalogRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> CatalogMigration:
    """Get the progress of a catalog migration."""
    migration = await catalog_migration_service.get(session, auth_subject, id)
    if migration is None:
        raise ResourceNotFound()
    return migration
