import builtins
from typing import Annotated

from fastapi import Depends, Query, status
from pydantic import UUID4

from polar.catalog.publish import catalog_publish as catalog_publish_service
from polar.catalog_migration.schemas import (
    CatalogOutdatedParams,
    CatalogOutdatedSubscriptionsParams,
    CatalogOutdatedSummary,
)
from polar.catalog_migration.service import NoLiveCatalog
from polar.catalog_migration.service import (
    catalog_migration as catalog_migration_service,
)
from polar.exceptions import NotPermitted, ResourceNotFound
from polar.kit.pagination import ListResource, PaginationParamsQuery
from polar.openapi import APITag
from polar.postgres import (
    AsyncReadSession,
    AsyncSession,
    get_db_read_session,
    get_db_session,
)
from polar.routing import APIRouter
from polar.subscription.schemas import Subscription as SubscriptionSchema

from . import auth
from .schemas import Catalog as CatalogSchema
from .schemas import (
    CatalogEnable,
    CatalogListParams,
    CatalogPublish,
    CatalogUpdate,
    CatalogVersion,
    RemovedCatalogItem,
    RemovedCatalogItemsParams,
)
from .service import (
    CatalogExternalIDConflict,
    CatalogMissingCurrency,
    CatalogNotDraft,
    CatalogNotFound,
    CatalogUniqueAggregationUnsupported,
)
from .service import catalog as catalog_service

router = APIRouter(prefix="/catalogs", tags=["catalogs", APITag.private])


@router.get(
    "/",
    summary="List Catalogs",
    response_model=ListResource[CatalogSchema],
)
async def list(
    filters: Annotated[CatalogListParams, Query()],
    auth_subject: auth.CatalogRead,
    pagination: PaginationParamsQuery,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> ListResource[CatalogSchema]:
    """List the catalogs of organizations using config as code, newest first."""
    results, count = await catalog_service.list(
        session,
        auth_subject,
        organization_id=filters.organization_id,
        status=filters.status,
        published_after=filters.published_after,
        published_before=filters.published_before,
        pagination=pagination,
    )
    changes = await catalog_service.get_changes(session, results)
    return ListResource.from_paginated_results(
        [
            CatalogSchema.model_validate_overlay(result, changes=changes[result.id])
            for result in results
        ],
        count,
        pagination,
    )


@router.get(
    "/removed",
    summary="List Removed Catalog Items",
    response_model=builtins.list[RemovedCatalogItem],
)
async def list_removed(
    filters: Annotated[RemovedCatalogItemsParams, Query()],
    auth_subject: auth.CatalogRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> builtins.list[RemovedCatalogItem]:
    """List the products and benefits a published catalog listed but the live
    one doesn't, newest removal first. They're deprecated while customers still
    use them, and removed once nobody does."""
    return await catalog_service.list_removed(
        session, auth_subject, filters.organization_id
    )


@router.get(
    "/outdated",
    summary="Get Outdated Catalog Summary",
    response_model=CatalogOutdatedSummary,
    responses={
        403: {
            "description": (
                "You can't read this organization's subscriptions, or it "
                "doesn't use config as code."
            ),
            "model": NotPermitted.schema(),
        },
        409: {
            "description": "The organization has no live catalog.",
            "model": NoLiveCatalog.schema(),
        },
    },
)
async def get_outdated(
    params: Annotated[CatalogOutdatedParams, Query()],
    auth_subject: auth.CatalogRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> CatalogOutdatedSummary:
    """Count the customers still on older versions of the live catalog's
    products and meters, and what a migration started now would do with them.
    To count for some customers only, create a migration with `dry_run`."""
    return await catalog_migration_service.get_outdated(session, auth_subject, params)


@router.get(
    "/outdated/subscriptions",
    summary="List Outdated Subscriptions",
    response_model=ListResource[SubscriptionSchema],
    responses={
        403: {
            "description": (
                "You can't read this organization's subscriptions, or it "
                "doesn't use config as code."
            ),
            "model": NotPermitted.schema(),
        }
    },
)
async def list_outdated_subscriptions(
    params: Annotated[CatalogOutdatedSubscriptionsParams, Query()],
    auth_subject: auth.CatalogRead,
    pagination: PaginationParamsQuery,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> ListResource[SubscriptionSchema]:
    """List the subscriptions still on older versions of the live catalog's
    products, by next renewal."""
    results, count = await catalog_migration_service.list_outdated_subscriptions(
        session, auth_subject, params, pagination
    )
    return ListResource.from_paginated_results(
        [SubscriptionSchema.model_validate(result) for result in results],
        count,
        pagination,
    )


CatalogNotFoundResponse = {
    "description": "Catalog not found.",
    "model": ResourceNotFound.schema(),
}


@router.get(
    "/{id}",
    summary="Get Catalog",
    response_model=CatalogVersion,
    responses={404: CatalogNotFoundResponse},
)
async def get(
    id: UUID4,
    auth_subject: auth.CatalogRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> CatalogVersion:
    """Get a catalog version and the products in it."""
    catalog = await catalog_service.get(session, auth_subject, id)
    if catalog is None:
        raise ResourceNotFound()
    changes = await catalog_service.get_changes(session, [catalog])
    return CatalogVersion.model_validate_overlay(catalog, changes=changes[catalog.id])


@router.post(
    "/enable",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Enable Catalog Versioning",
    responses={
        204: {"description": "Catalog ready for versioning."},
        403: {
            "description": (
                "Not allowed to manage this organization, or catalog versioning "
                "isn't enabled for it."
            ),
            "model": NotPermitted.schema(),
        },
        409: {
            "description": "Another request gave a resource the same external ID.",
            "model": CatalogExternalIDConflict.schema(),
        },
    },
)
async def enable(
    catalog_enable: CatalogEnable,
    auth_subject: auth.CatalogOrganizationWrite,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """
    Get the organization's catalog ready for versioning.

    With `external_ids`, also give existing meters, benefits and products
    without an `external_id` the requested one. Requires the write scope of
    each resource type the assignments touch.

    The products, benefits and meters that have an `external_id` are published
    as the first catalog, unless one is already live.

    Catalog versioning has to be enabled for the organization, which Polar
    does for now. From then on, changing them through the API changes the
    draft catalog.
    """
    await catalog_service.enable(session, auth_subject, catalog_enable)


@router.patch(
    "/{id}",
    summary="Update Catalog",
    response_model=CatalogSchema,
    responses={
        404: {
            "description": "No catalog with this ID.",
            "model": CatalogNotFound.schema(),
        },
    },
)
async def update(
    id: UUID4,
    catalog_update: CatalogUpdate,
    auth_subject: auth.CatalogWrite,
    session: AsyncSession = Depends(get_db_session),
) -> CatalogSchema:
    """Update a catalog."""
    catalog = await catalog_service.get_for_write(session, auth_subject, id)
    catalog = await catalog_service.update(session, catalog, catalog_update)
    changes = await catalog_service.get_changes(session, [catalog])
    return CatalogSchema.model_validate_overlay(catalog, changes=changes[catalog.id])


@router.post(
    "/{id}/publish",
    summary="Publish Draft Catalog",
    response_model=CatalogSchema,
    responses={
        404: {
            "description": "No catalog with this ID.",
            "model": CatalogNotFound.schema(),
        },
        403: {
            "description": "Not allowed to publish this organization's catalog.",
            "model": NotPermitted.schema(),
        },
        409: {
            "description": (
                "The catalog isn't a draft, publishing it would leave an "
                "active product without a price in the default currency, or it "
                "adds a meter with an unsupported aggregation."
            ),
            "model": CatalogNotDraft.schema()
            | CatalogMissingCurrency.schema()
            | CatalogUniqueAggregationUnsupported.schema(),
        },
    },
)
async def publish(
    id: UUID4,
    auth_subject: auth.CatalogWrite,
    catalog_publish: CatalogPublish | None = None,
    session: AsyncSession = Depends(get_db_session),
) -> CatalogSchema:
    """Publish the draft catalog. Its new products and benefits replace the live
    ones for new sales. Existing customers stay on their versions until moved.

    Requires `catalogs:write` and `products:write`, `benefits:write` when the
    draft changes benefits, `meters:write` when it changes meters,
    `custom_fields:write` when it changes custom fields, and
    `organizations:write` when it changes settings. Users need the owner or
    admin role."""
    draft = await catalog_service.get_draft_for_write(session, auth_subject, id)
    catalog = await catalog_publish_service.publish_draft(
        session,
        auth_subject,
        draft.organization,
        draft,
        name=catalog_publish.name if catalog_publish is not None else None,
    )
    changes = await catalog_service.get_changes(session, [catalog])
    return CatalogSchema.model_validate_overlay(catalog, changes=changes[catalog.id])
