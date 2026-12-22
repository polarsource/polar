from typing import Annotated

from fastapi import Depends, Path, Query
from pydantic import UUID4

from polar.catalog.service import CatalogDraftVersionExists
from polar.exceptions import ResourceNotFound
from polar.kit.pagination import ListResource, PaginationParamsQuery
from polar.kit.versioning import version
from polar.models import CustomField
from polar.openapi import APITag, cli_preview
from polar.postgres import (
    AsyncReadSession,
    AsyncSession,
    get_db_read_session,
    get_db_session,
)
from polar.routing import APIRouter
from polar.version import V2027_01

from . import auth, sorting
from .schemas import CustomField as CustomFieldSchema
from .schemas import (
    CustomFieldAdapter,
    CustomFieldCreate,
    CustomFieldListParams,
    CustomFieldUpdate,
)
from .service import custom_field as custom_field_service

router = APIRouter(
    prefix="/custom-fields",
    tags=["custom-fields", APITag.public, APITag.mcp, APITag.cli],
)


CustomFieldID = Annotated[UUID4, Path(description="The custom field ID.")]
CustomFieldNotFound = {
    "description": "Custom field not found.",
    "model": ResourceNotFound.schema(),
}


@router.get(
    "/", summary="List Custom Fields", response_model=ListResource[CustomFieldSchema]
)
async def list(
    filters: Annotated[CustomFieldListParams, Query()],
    auth_subject: auth.CustomFieldRead,
    pagination: PaginationParamsQuery,
    sorting: sorting.ListSorting,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> ListResource[CustomFieldSchema]:
    """List custom fields."""
    results, count = await custom_field_service.list(
        session,
        auth_subject,
        organization_id=filters.organization_id,
        query=filters.query,
        type=filters.type,
        catalog_id=filters.catalog_id,
        catalog_status=filters.catalog_status,
        pagination=pagination,
        sorting=sorting,
    )

    return ListResource.from_paginated_results(
        [CustomFieldAdapter.validate_python(result) for result in results],
        count,
        pagination,
    )


@router.get(
    "/{id}",
    summary="Get Custom Field",
    openapi_extra=cli_preview(
        ("id", "ID"), ("name", "Name"), ("slug", "Slug"), ("type", "Type")
    ),
    response_model=CustomFieldSchema,
    responses={404: CustomFieldNotFound},
)
async def get(
    id: CustomFieldID,
    auth_subject: auth.CustomFieldRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> CustomField:
    """Get a custom field by ID."""
    custom_field = await custom_field_service.get_by_id(session, auth_subject, id)

    if custom_field is None:
        raise ResourceNotFound()

    return custom_field


@router.post(
    "/",
    response_model=CustomFieldSchema,
    status_code=201,
    summary="Create Custom Field",
    responses={201: {"description": "Custom field created."}},
)
async def create(
    custom_field_create: CustomFieldCreate,
    auth_subject: auth.CustomFieldWrite,
    session: AsyncSession = Depends(get_db_session),
) -> CustomField:
    """Create a custom field."""
    return await custom_field_service.create(session, custom_field_create, auth_subject)


@router.post(
    "/",
    name="create",
    response_model=CustomFieldSchema,
    status_code=201,
    summary="Create Custom Field",
    responses={
        201: {"description": "Custom field created."},
        409: {
            "description": (
                "The organization versions its catalog, and the draft already "
                "has its own version of the custom field: update that one "
                "instead."
            ),
            "model": CatalogDraftVersionExists.schema(),
        },
    },
)
@version(starting_from=V2027_01)
async def create_v2027_01(
    custom_field_create: CustomFieldCreate,
    auth_subject: auth.CustomFieldWrite,
    session: AsyncSession = Depends(get_db_session),
) -> CustomField:
    """
    Create a custom field.

    When catalog versioning is enabled, the custom field is added to the draft
    catalog and goes live when that is published. With the slug of a live
    custom field, this creates its next version, which replaces the live one on
    publish. The next version keeps the live one's metadata if you leave it
    out, and its type can't change. The live products asking for the custom
    field get a draft version that asks for the new one.
    """
    return await custom_field_service.create(session, custom_field_create, auth_subject)


@router.patch(
    "/{id}",
    response_model=CustomFieldSchema,
    summary="Update Custom Field",
    responses={
        200: {"description": "Custom field updated."},
        404: CustomFieldNotFound,
    },
)
async def update(
    id: CustomFieldID,
    custom_field_update: CustomFieldUpdate,
    auth_subject: auth.CustomFieldWrite,
    session: AsyncSession = Depends(get_db_session),
) -> CustomField:
    """Update a custom field."""
    custom_field = await custom_field_service.get_by_id(session, auth_subject, id)

    if custom_field is None:
        raise ResourceNotFound()

    return await custom_field_service.update(
        session, custom_field, custom_field_update, auth_subject
    )


@router.delete(
    "/{id}",
    status_code=204,
    summary="Delete Custom Field",
    responses={
        204: {"description": "Custom field deleted."},
        404: CustomFieldNotFound,
    },
)
async def delete(
    id: CustomFieldID,
    auth_subject: auth.CustomFieldWrite,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Delete a custom field."""
    custom_field = await custom_field_service.get_by_id(session, auth_subject, id)

    if custom_field is None:
        raise ResourceNotFound()

    await custom_field_service.delete(session, custom_field, auth_subject)
