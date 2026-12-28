from typing import Annotated

from fastapi import Depends, Path, Query
from pydantic import UUID4

from polar.exceptions import ResourceNotFound
from polar.kit.pagination import ListResource, PaginationParamsQuery
from polar.kit.schemas import SetSchemaReference
from polar.kit.versioning import version
from polar.models import WebhookEndpoint
from polar.openapi import APITag, cli_preview, destructive, open_world
from polar.postgres import AsyncSession, get_db_session
from polar.routing import APIRouter
from polar.version import V2026_10, V2027_01

from .auth import WebhooksRead, WebhooksWrite
from .schemas import (
    DeprecatedWebhookEndpointCreateWithSecret,
    DeprecatedWebhookEndpointUpdateWithSecret,
    WebhookDeliveryListParams,
    WebhookEndpointCreate,
    WebhookEndpointListParams,
    WebhookEndpointUpdate,
    WebhookEndpointWithSecret,
)
from .schemas import WebhookDelivery as WebhookDeliverySchema
from .schemas import WebhookEndpoint as WebhookEndpointSchema
from .service import webhook as webhook_service

router = APIRouter(
    prefix="/webhooks", tags=["webhooks", APITag.public, APITag.mcp, APITag.cli]
)

WebhookEndpointID = Annotated[UUID4, Path(description="The webhook endpoint ID.")]
WebhookEndpointNotFound = {
    "description": "Webhook endpoint not found.",
    "model": ResourceNotFound.schema(),
}


def _endpoint_schema(endpoint: WebhookEndpoint) -> WebhookEndpointSchema:
    return WebhookEndpointSchema.model_validate_overlay(endpoint, secret="")


async def _endpoint_with_secret(endpoint: WebhookEndpoint) -> WebhookEndpointWithSecret:
    return WebhookEndpointWithSecret.model_validate_overlay(
        endpoint, secret=await endpoint.get_secret()
    )


@router.get("/endpoints", response_model=ListResource[WebhookEndpointSchema])
async def list_webhook_endpoints(
    filters: Annotated[WebhookEndpointListParams, Query()],
    pagination: PaginationParamsQuery,
    auth_subject: WebhooksRead,
    session: AsyncSession = Depends(get_db_session),
) -> ListResource[WebhookEndpointSchema]:
    """List webhook endpoints."""
    results, count = await webhook_service.list_endpoints(
        session,
        auth_subject,
        organization_id=filters.organization_id,
        format=filters.format,
        pagination=pagination,
    )
    return ListResource.from_paginated_results(
        [_endpoint_schema(result) for result in results],
        count,
        pagination,
    )


@router.get(
    "/endpoints/{id}",
    response_model=WebhookEndpointSchema,
    openapi_extra=cli_preview(
        ("id", "ID"), ("name", "Name"), ("url", "URL"), ("enabled", "Enabled")
    ),
    responses={404: WebhookEndpointNotFound},
)
async def get_webhook_endpoint(
    id: WebhookEndpointID,
    auth_subject: WebhooksRead,
    session: AsyncSession = Depends(get_db_session),
) -> WebhookEndpointSchema:
    """Get a webhook endpoint by ID."""
    endpoint = await webhook_service.get_endpoint(session, auth_subject, id)
    if not endpoint:
        raise ResourceNotFound()

    return _endpoint_schema(endpoint)


@router.post(
    "/endpoints",
    response_model=WebhookEndpointSchema,
    openapi_extra=open_world(),
    status_code=201,
    responses={201: {"description": "Webhook endpoint created."}},
)
async def create_webhook_endpoint(
    endpoint_create: Annotated[
        DeprecatedWebhookEndpointCreateWithSecret,
        SetSchemaReference("WebhookEndpointCreate"),
    ],
    auth_subject: WebhooksWrite,
    session: AsyncSession = Depends(get_db_session),
) -> WebhookEndpointWithSecret:
    """
    Create a webhook endpoint.
    """
    return await _endpoint_with_secret(
        await webhook_service.create_endpoint(session, auth_subject, endpoint_create)
    )


@router.post(
    "/endpoints",
    name="create_webhook_endpoint",
    openapi_extra=open_world(),
    response_model=WebhookEndpointSchema,
    status_code=201,
    responses={201: {"description": "Webhook endpoint created."}},
)
@version(starting_from=V2026_10, up_to=V2026_10)
async def create_webhook_endpoint_v2026_10(
    endpoint_create: WebhookEndpointCreate,
    auth_subject: WebhooksWrite,
    session: AsyncSession = Depends(get_db_session),
) -> WebhookEndpointWithSecret:
    """
    Create a webhook endpoint.
    """
    return await _endpoint_with_secret(
        await webhook_service.create_endpoint(session, auth_subject, endpoint_create)
    )


@router.post(
    "/endpoints",
    name="create_webhook_endpoint",
    openapi_extra=open_world(),
    response_model=WebhookEndpointWithSecret,
    status_code=201,
    responses={201: {"description": "Webhook endpoint created."}},
)
@version(starting_from=V2027_01)
async def create_webhook_endpoint_v2027_01(
    endpoint_create: WebhookEndpointCreate,
    auth_subject: WebhooksWrite,
    session: AsyncSession = Depends(get_db_session),
) -> WebhookEndpointWithSecret:
    """Create a webhook endpoint.

    Save the signing secret now. You can only retrieve it when creating the endpoint or rotating the secret.
    """
    return await create_webhook_endpoint_v2026_10(
        endpoint_create, auth_subject, session
    )


@router.patch(
    "/endpoints/{id}",
    response_model=WebhookEndpointSchema,
    openapi_extra=open_world(),
    responses={
        200: {"description": "Webhook endpoint updated."},
        404: WebhookEndpointNotFound,
    },
)
async def update_webhook_endpoint(
    id: WebhookEndpointID,
    update: Annotated[
        DeprecatedWebhookEndpointUpdateWithSecret,
        SetSchemaReference("WebhookEndpointUpdate"),
    ],
    auth_subject: WebhooksWrite,
    session: AsyncSession = Depends(get_db_session),
) -> WebhookEndpointSchema:
    """
    Update a webhook endpoint.
    """
    endpoint = await webhook_service.get_endpoint(session, auth_subject, id)
    if not endpoint:
        raise ResourceNotFound()

    return _endpoint_schema(
        await webhook_service.update_endpoint(
            session, auth_subject, endpoint=endpoint, update_schema=update
        )
    )


@router.patch(
    "/endpoints/{id}",
    name="update_webhook_endpoint",
    openapi_extra=open_world(),
    response_model=WebhookEndpointSchema,
    responses={
        200: {"description": "Webhook endpoint updated."},
        404: WebhookEndpointNotFound,
    },
)
@version(starting_from=V2026_10)
async def update_webhook_endpoint_v2026_10(
    id: WebhookEndpointID,
    update: WebhookEndpointUpdate,
    auth_subject: WebhooksWrite,
    session: AsyncSession = Depends(get_db_session),
) -> WebhookEndpointSchema:
    """
    Update a webhook endpoint.
    """
    endpoint = await webhook_service.get_endpoint(session, auth_subject, id)
    if not endpoint:
        raise ResourceNotFound()

    return _endpoint_schema(
        await webhook_service.update_endpoint(
            session, auth_subject, endpoint=endpoint, update_schema=update
        )
    )


@router.patch(
    "/endpoints/{id}/secret",
    openapi_extra=destructive(),
    response_model=WebhookEndpointSchema,
    responses={
        200: {"description": "Webhook endpoint secret reset."},
        404: WebhookEndpointNotFound,
    },
)
async def reset_webhook_endpoint_secret(
    id: WebhookEndpointID,
    auth_subject: WebhooksWrite,
    session: AsyncSession = Depends(get_db_session),
) -> WebhookEndpointWithSecret:
    """
    Regenerate a webhook endpoint secret.
    """
    endpoint = await webhook_service.get_endpoint(session, auth_subject, id)
    if not endpoint:
        raise ResourceNotFound()

    return await _endpoint_with_secret(
        await webhook_service.reset_endpoint_secret(
            session, auth_subject, endpoint=endpoint
        )
    )


@router.patch(
    "/endpoints/{id}/secret",
    name="reset_webhook_endpoint_secret",
    openapi_extra=destructive(),
    response_model=WebhookEndpointWithSecret,
    responses={
        200: {"description": "Webhook endpoint secret reset."},
        404: WebhookEndpointNotFound,
    },
)
@version(starting_from=V2027_01)
async def reset_webhook_endpoint_secret_v2027_01(
    id: WebhookEndpointID,
    auth_subject: WebhooksWrite,
    session: AsyncSession = Depends(get_db_session),
) -> WebhookEndpointWithSecret:
    """Regenerate a webhook endpoint secret.

    Save the new signing secret now. You cannot retrieve it again.
    """
    return await reset_webhook_endpoint_secret(id, auth_subject, session)


@router.delete(
    "/endpoints/{id}",
    status_code=204,
    responses={
        204: {"description": "Webhook endpoint deleted."},
        404: WebhookEndpointNotFound,
    },
)
async def delete_webhook_endpoint(
    id: WebhookEndpointID,
    auth_subject: WebhooksWrite,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """
    Delete a webhook endpoint.
    """
    endpoint = await webhook_service.get_endpoint(session, auth_subject, id)
    if not endpoint:
        raise ResourceNotFound()

    await webhook_service.delete_endpoint(session, auth_subject, endpoint=endpoint)


@router.get(
    "/deliveries",
    response_model=ListResource[WebhookDeliverySchema],
)
async def list_webhook_deliveries(
    filters: Annotated[WebhookDeliveryListParams, Query()],
    pagination: PaginationParamsQuery,
    auth_subject: WebhooksRead,
    session: AsyncSession = Depends(get_db_session),
) -> ListResource[WebhookDeliverySchema]:
    """
    List webhook deliveries.

    Deliveries are all the attempts to deliver a webhook event to an endpoint.
    """
    results, count = await webhook_service.list_deliveries(
        session,
        auth_subject,
        endpoint_id=filters.endpoint_id,
        start_timestamp=filters.start_timestamp,
        end_timestamp=filters.end_timestamp,
        succeeded=filters.succeeded,
        query=filters.query,
        http_code_class=filters.http_code_class,
        event_type=filters.event_type,
        pagination=pagination,
    )

    return ListResource.from_paginated_results(
        [WebhookDeliverySchema.model_validate(result) for result in results],
        count,
        pagination,
    )


@router.post(
    "/events/{id}/redeliver",
    status_code=202,
    openapi_extra=open_world(),
    responses={
        202: {"description": "Webhook event re-delivery scheduled."},
        404: {
            "description": "Webhook event not found.",
            "model": ResourceNotFound.schema(),
        },
    },
)
async def redeliver_webhook_event(
    id: Annotated[UUID4, Path(..., description="The webhook event ID.")],
    auth_subject: WebhooksWrite,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """
    Schedule the re-delivery of a webhook event.
    """
    return await webhook_service.redeliver_event(session, auth_subject, id)
