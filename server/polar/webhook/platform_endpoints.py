from typing import Annotated

from fastapi import Depends, Path, Query
from pydantic import UUID4

from polar.exceptions import ResourceNotFound
from polar.kit.pagination import ListResource, PaginationParamsQuery
from polar.kit.versioning import version
from polar.models import WebhookEndpoint
from polar.openapi import APITag, destructive, open_world
from polar.postgres import (
    AsyncReadSession,
    AsyncSession,
    get_db_read_session,
    get_db_session,
)
from polar.routing import APIRouter
from polar.version import V2027_01

from .auth import PlatformWebhooksRead, PlatformWebhooksWrite
from .endpoints import WebhookEndpointID, WebhookEndpointNotFound
from .schemas import (
    PlatformWebhookEndpoint,
    PlatformWebhookEndpointCreate,
    PlatformWebhookEndpointUpdate,
    PlatformWebhookEndpointWithSecret,
    WebhookDelivery,
    WebhookDeliveryListParams,
)
from .service import webhook as webhook_service

router = APIRouter(
    prefix="/platforms/webhooks", tags=["platform_webhooks", APITag.public]
)


@router.get("/endpoints", response_model=ListResource[PlatformWebhookEndpoint])
@version(starting_from=V2027_01)
async def list_endpoints(
    auth_subject: PlatformWebhooksRead,
    pagination: PaginationParamsQuery,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> ListResource[PlatformWebhookEndpoint]:
    """List webhook endpoints owned by the platform."""
    results, count = await webhook_service.list_platform_endpoints(
        session, auth_subject, pagination
    )
    return ListResource.from_paginated_results(
        [PlatformWebhookEndpoint.model_validate(endpoint) for endpoint in results],
        count,
        pagination,
    )


@router.get(
    "/endpoints/{id}",
    response_model=PlatformWebhookEndpoint,
    responses={404: WebhookEndpointNotFound},
)
@version(starting_from=V2027_01)
async def get_endpoint(
    id: WebhookEndpointID,
    auth_subject: PlatformWebhooksRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> WebhookEndpoint:
    """Get a platform webhook endpoint by ID."""
    return await webhook_service.get_platform_endpoint(session, auth_subject, id)


@router.post(
    "/endpoints",
    response_model=PlatformWebhookEndpointWithSecret,
    status_code=201,
    openapi_extra=open_world(),
)
@version(starting_from=V2027_01)
async def create_endpoint(
    endpoint_create: PlatformWebhookEndpointCreate,
    auth_subject: PlatformWebhooksWrite,
    session: AsyncSession = Depends(get_db_session),
) -> PlatformWebhookEndpointWithSecret:
    """Subscribe to events from all organizations managed by this platform.

    Save the signing secret. You can only retrieve it when creating the endpoint or rotating the secret.
    """
    endpoint = await webhook_service.create_platform_endpoint(
        session, auth_subject, endpoint_create
    )
    return PlatformWebhookEndpointWithSecret.model_validate_overlay(
        endpoint, secret=await endpoint.get_secret()
    )


@router.patch(
    "/endpoints/{id}",
    response_model=PlatformWebhookEndpoint,
    responses={404: WebhookEndpointNotFound},
    openapi_extra=open_world(),
)
@version(starting_from=V2027_01)
async def update_endpoint(
    id: WebhookEndpointID,
    update: PlatformWebhookEndpointUpdate,
    auth_subject: PlatformWebhooksWrite,
    session: AsyncSession = Depends(get_db_session),
) -> WebhookEndpoint:
    """Update a platform webhook endpoint."""
    endpoint = await webhook_service.get_platform_endpoint(session, auth_subject, id)
    return await webhook_service.update_endpoint(
        session, auth_subject, endpoint=endpoint, update_schema=update
    )


@router.patch(
    "/endpoints/{id}/secret",
    response_model=PlatformWebhookEndpointWithSecret,
    responses={404: WebhookEndpointNotFound},
    openapi_extra=destructive(),
)
@version(starting_from=V2027_01)
async def reset_endpoint_secret(
    id: WebhookEndpointID,
    auth_subject: PlatformWebhooksWrite,
    session: AsyncSession = Depends(get_db_session),
) -> PlatformWebhookEndpointWithSecret:
    """Rotate the signing secret for a platform webhook endpoint."""
    endpoint = await webhook_service.get_platform_endpoint(session, auth_subject, id)
    updated = await webhook_service.reset_endpoint_secret(
        session, auth_subject, endpoint=endpoint
    )
    return PlatformWebhookEndpointWithSecret.model_validate_overlay(
        updated, secret=await updated.get_secret()
    )


@router.delete(
    "/endpoints/{id}", status_code=204, responses={404: WebhookEndpointNotFound}
)
@version(starting_from=V2027_01)
async def delete_endpoint(
    id: WebhookEndpointID,
    auth_subject: PlatformWebhooksWrite,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Delete a platform webhook endpoint."""
    endpoint = await webhook_service.get_platform_endpoint(session, auth_subject, id)
    await webhook_service.delete_endpoint(session, auth_subject, endpoint=endpoint)


@router.get("/deliveries", response_model=ListResource[WebhookDelivery])
@version(starting_from=V2027_01)
async def list_deliveries(
    filters: Annotated[WebhookDeliveryListParams, Query()],
    auth_subject: PlatformWebhooksRead,
    pagination: PaginationParamsQuery,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> ListResource[WebhookDelivery]:
    """List delivery attempts to platform-owned endpoints."""
    results, count = await webhook_service.list_platform_deliveries(
        session, auth_subject, filters, pagination
    )
    return ListResource.from_paginated_results(
        [WebhookDelivery.model_validate(delivery) for delivery in results],
        count,
        pagination,
    )


@router.post(
    "/events/{id}/redeliver",
    status_code=202,
    openapi_extra=open_world(),
    responses={404: {"model": ResourceNotFound.schema()}},
)
@version(starting_from=V2027_01)
async def redeliver_event(
    id: Annotated[UUID4, Path(description="The webhook event ID.")],
    auth_subject: PlatformWebhooksWrite,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Schedule a platform webhook event for redelivery."""
    await webhook_service.redeliver_platform_event(session, auth_subject, id)
