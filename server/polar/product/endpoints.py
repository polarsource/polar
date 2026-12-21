from typing import Annotated

from fastapi import Depends, Query, Response

from polar.authz.dependencies import AuthorizeWebUserRead, AuthorizeWebUserWrite
from polar.catalog.service import (
    CatalogArchiveNotSupported,
    CatalogExternalIDRequired,
    CatalogLiveVersionNotEditable,
    CatalogVersionNotEditable,
)
from polar.exceptions import NotPermitted, ResourceNotFound
from polar.kit.metadata import MetadataQuery, get_metadata_query_openapi_schema
from polar.kit.pagination import ListResource, PaginationParamsQuery
from polar.kit.sorting import Sorting, SortingGetter
from polar.kit.versioning import version
from polar.models import Product
from polar.openapi import APITag, cli_api_version, cli_preview, destructive, open_world
from polar.postgres import (
    AsyncReadSession,
    AsyncSession,
    get_db_read_session,
    get_db_session,
)
from polar.product.schemas import ProductListParams
from polar.routing import APIRouter
from polar.version import V2027_01

from . import auth, legacy_schemas
from .name_check import check_product_name
from .schemas import Product as ProductSchema
from .schemas import (
    ProductBenefitsUpdate,
    ProductCreate,
    ProductFlaggedNameReport,
    ProductID,
    ProductNameCheck,
    ProductNameCheckRequest,
    ProductUpdate,
)
from .service import AmbiguousExternalProductID, ProductNotDeletable
from .service import product as product_service
from .sorting import ProductSortProperty

router = APIRouter(
    prefix="/products",
    tags=["products", APITag.public, APITag.mcp, APITag.cli],
)

ProductNotFound = {
    "description": "Product not found.",
    "model": ResourceNotFound.schema(),
}

AmbiguousExternalProduct = {
    "description": "The external ID matches products in several "
    "accessible organizations.",
    "model": AmbiguousExternalProductID.schema(),
}


ListSorting = Annotated[
    list[Sorting[ProductSortProperty]],
    Depends(SortingGetter(ProductSortProperty, ["-created_at"])),
]


@router.get(
    "/",
    summary="List Products",
    response_model=ListResource[ProductSchema],
    openapi_extra={
        "parameters": [get_metadata_query_openapi_schema()],
        **cli_api_version(V2027_01),
    },
)
async def list(
    pagination: PaginationParamsQuery,
    sorting: ListSorting,
    auth_subject: auth.CreatorProductsRead,
    metadata: MetadataQuery,
    filters: Annotated[ProductListParams, Query()],
    session: AsyncReadSession = Depends(get_db_read_session),
) -> ListResource[ProductSchema]:
    """List products."""
    results, count = await product_service.list(
        session,
        auth_subject,
        id=filters.id,
        external_id=filters.external_id,
        organization_id=filters.organization_id,
        catalog_id=filters.catalog_id,
        catalog_status=filters.catalog_status,
        query=filters.query,
        is_archived=filters.is_archived,
        is_recurring=filters.is_recurring,
        visibility=filters.visibility,
        benefit_id=filters.benefit_id,
        meter_id=filters.meter_id,
        metadata=metadata,
        pagination=pagination,
        sorting=sorting,
    )
    return ListResource.from_paginated_results(
        [ProductSchema.model_validate(result) for result in results], count, pagination
    )


@router.get(
    "/external/{external_id}",
    summary="Get Product by External ID",
    openapi_extra=cli_preview(
        ("id", "ID"), ("name", "Name"), ("is_archived", "Archived")
    ),
    response_model=ProductSchema,
    responses={404: ProductNotFound, 409: AmbiguousExternalProduct},
)
@version(starting_from=V2027_01)
async def get_external(
    external_id: str,
    auth_subject: auth.CreatorProductsRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> Product:
    """Get a product by external ID."""
    product = await product_service.get_external(session, auth_subject, external_id)

    if product is None:
        raise ResourceNotFound()

    return product


@router.get(
    "/{id}",
    summary="Get Product",
    openapi_extra=cli_preview(
        ("id", "ID"), ("name", "Name"), ("is_archived", "Archived")
    ),
    response_model=ProductSchema,
    responses={404: ProductNotFound},
)
async def get(
    id: ProductID,
    auth_subject: auth.CreatorProductsRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> Product:
    """Get a product by ID."""
    product = await product_service.get(session, auth_subject, id)

    if product is None:
        raise ResourceNotFound()

    return product


@router.post(
    "/name-check",
    summary="Check Product Name",
    response_model=ProductNameCheck,
    tags=[APITag.private],
)
async def name_check(
    auth_subject: AuthorizeWebUserRead,
    name_check_request: ProductNameCheckRequest,
) -> ProductNameCheck:
    """Warn when a product name suggests a use case the Acceptable Use Policy forbids."""
    return await check_product_name(name_check_request.name)


@router.post(
    "/{id}/flagged-name",
    summary="Report Flagged Product Name",
    status_code=204,
    responses={
        204: {"description": "Report recorded."},
        403: {
            "description": "You don't have the permission to manage this product.",
            "model": NotPermitted.schema(),
        },
        404: ProductNotFound,
    },
    tags=[APITag.private],
)
async def report_flagged_name(
    id: ProductID,
    auth_subject: AuthorizeWebUserWrite,
    report: ProductFlaggedNameReport,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Record that a product was created after its name showed the warning."""
    product = await product_service.get(session, auth_subject, id)

    if product is None:
        raise ResourceNotFound()

    await product_service.report_flagged_name(session, auth_subject, product, report)


@router.post(
    "/",
    response_model=ProductSchema,
    status_code=201,
    summary="Create Product",
    openapi_extra=open_world(),
    responses={201: {"description": "Product created."}},
)
async def create(
    product_create: legacy_schemas.ProductCreate,
    auth_subject: auth.CreatorProductsWrite,
    session: AsyncSession = Depends(get_db_session),
) -> Product:
    """Create a product."""
    return await product_service.create(session, product_create, auth_subject)


@router.post(
    "/",
    name="create",
    response_model=ProductSchema,
    status_code=201,
    summary="Create Product",
    openapi_extra=open_world(),
    responses={
        201: {"description": "Product created."},
        403: {
            "model": NotPermitted.schema(),
            "description": "Organization product limit reached.",
        },
    },
)
@version(starting_from=V2027_01)
async def create_v2027_01(
    product_create: ProductCreate,
    auth_subject: auth.CreatorProductsWrite,
    session: AsyncSession = Depends(get_db_session),
) -> Product:
    """Create a product."""
    return await product_service.create(session, product_create, auth_subject)


@router.patch(
    "/{id}",
    response_model=ProductSchema,
    summary="Update Product",
    openapi_extra=open_world(),
    responses={
        200: {"description": "Product updated."},
        403: {
            "description": "You don't have the permission to update this product.",
            "model": NotPermitted.schema(),
        },
        404: ProductNotFound,
    },
)
async def update(
    id: ProductID,
    product_update: legacy_schemas.ProductUpdate,
    auth_subject: auth.CreatorProductsWrite,
    session: AsyncSession = Depends(get_db_session),
) -> Product:
    """Update a product."""
    product = await product_service.get(session, auth_subject, id)

    if product is None:
        raise ResourceNotFound()

    return await product_service.update(session, product, product_update, auth_subject)


@router.patch(
    "/{id}",
    name="update",
    response_model=ProductSchema,
    summary="Update Product",
    openapi_extra=open_world(),
    responses={
        200: {"description": "Product updated."},
        403: {
            "description": "You don't have the permission to update this product.",
            "model": NotPermitted.schema(),
        },
        404: ProductNotFound,
        409: {
            "description": (
                "The organization versions its catalog, and this is the live "
                "version of the product: create its draft version and update "
                "that one instead. Or the product has no external ID, is an "
                "earlier version, or the update archives it."
            ),
            "model": CatalogLiveVersionNotEditable.schema()
            | CatalogExternalIDRequired.schema()
            | CatalogVersionNotEditable.schema()
            | CatalogArchiveNotSupported.schema(),
        },
    },
)
@version(starting_from=V2027_01)
async def update_v2027_01(
    id: ProductID,
    product_update: ProductUpdate,
    auth_subject: auth.CreatorProductsWrite,
    session: AsyncSession = Depends(get_db_session),
) -> Product:
    """Update a product."""
    product = await product_service.get(session, auth_subject, id)

    if product is None:
        raise ResourceNotFound()

    return await product_service.update(session, product, product_update, auth_subject)


@router.post(
    "/{id}/draft",
    response_model=ProductSchema,
    status_code=201,
    summary="Create Product Draft",
    openapi_extra=open_world(),
    responses={
        200: {
            "description": "The draft catalog already had a version of the product.",
            "model": ProductSchema,
        },
        201: {"description": "Draft version of the product created."},
        403: {
            "description": (
                "You don't have the permission to update this product, or "
                "catalog versioning isn't enabled for its organization."
            ),
            "model": NotPermitted.schema(),
        },
        404: ProductNotFound,
        409: {
            "description": "The product has no external ID or is an earlier version.",
            "model": CatalogExternalIDRequired.schema()
            | CatalogVersionNotEditable.schema(),
        },
    },
)
@version(starting_from=V2027_01)
async def create_draft(
    id: ProductID,
    response: Response,
    auth_subject: auth.CreatorProductsWrite,
    session: AsyncSession = Depends(get_db_session),
) -> Product:
    """
    Create the draft version of a product.

    When catalog versioning is enabled, a live product can't be changed
    directly. This adds a copy of it to the draft catalog, which is created
    when there is none yet. The copy has its own ID: update it like any other
    product, and it replaces the live one when the draft catalog is published.

    When the draft catalog already has a version of the product, that one is
    returned.
    """
    product = await product_service.get(session, auth_subject, id)

    if product is None:
        raise ResourceNotFound()

    version, created = await product_service.create_draft(
        session, product, auth_subject
    )
    if not created:
        response.status_code = 200
    return version


@router.post(
    "/{id}/benefits",
    response_model=ProductSchema,
    summary="Update Product Benefits",
    openapi_extra={**destructive(), **open_world()},
    responses={
        200: {"description": "Product benefits updated."},
        403: {
            "description": "You don't have the permission to update this product.",
            "model": NotPermitted.schema(),
        },
        404: ProductNotFound,
    },
)
async def update_benefits(
    id: ProductID,
    benefits_update: ProductBenefitsUpdate,
    auth_subject: auth.CreatorProductsWrite,
    session: AsyncSession = Depends(get_db_session),
) -> Product:
    """Update benefits granted by a product."""
    product = await product_service.get(session, auth_subject, id)

    if product is None:
        raise ResourceNotFound()

    product, _, _ = await product_service.update_benefits(
        session, product, benefits_update.benefits, auth_subject
    )
    return product


@router.delete(
    "/{id}",
    status_code=204,
    summary="Delete Product",
    responses={
        204: {"description": "Product deleted."},
        403: {
            "description": "You don't have the permission to delete this product.",
            "model": NotPermitted.schema(),
        },
        404: ProductNotFound,
        409: {
            "description": "Product is in use and cannot be deleted.",
            "model": ProductNotDeletable.schema(),
        },
    },
)
async def delete(
    id: ProductID,
    auth_subject: auth.CreatorProductsWrite,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """
    Delete a product.

    Only products without orders, subscriptions, trials or discounts can be deleted.
    Products that are in use can only be archived.
    """
    product = await product_service.get(session, auth_subject, id)

    if product is None:
        raise ResourceNotFound()

    await product_service.delete(session, product, auth_subject)
