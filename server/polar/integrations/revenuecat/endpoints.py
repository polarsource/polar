from fastapi import Depends

from polar.authz.dependencies import AuthorizeOrgManage, AuthorizeOrgManageRead
from polar.exceptions import ResourceNotFound
from polar.models import Organization, RevenueCatIntegration
from polar.openapi import APITag
from polar.postgres import (
    AsyncReadSession,
    AsyncSession,
    get_db_read_session,
    get_db_session,
)
from polar.routing import APIRouter

from .schemas import RevenueCatIntegration as RevenueCatIntegrationSchema
from .schemas import RevenueCatIntegrationConnect
from .service import revenuecat as revenuecat_service

router = APIRouter(
    prefix="/organizations/{id}/revenuecat",
    tags=["integrations_revenuecat", APITag.private],
)

IntegrationNotFound = {
    "description": "Organization not found, or RevenueCat not enabled or connected.",
    "model": ResourceNotFound.schema(),
}


def _assert_enabled(organization: Organization) -> None:
    if not organization.feature_settings.get("revenuecat_enabled", False):
        raise ResourceNotFound()


@router.get(
    "",
    response_model=RevenueCatIntegrationSchema,
    responses={404: IntegrationNotFound},
)
async def get(
    authz: AuthorizeOrgManageRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> RevenueCatIntegration:
    """Get the RevenueCat integration of an organization."""
    _assert_enabled(authz.organization)
    integration = await revenuecat_service.get(session, authz.organization.id)
    if integration is None:
        raise ResourceNotFound()
    return integration


@router.put(
    "",
    response_model=RevenueCatIntegrationSchema,
    responses={404: IntegrationNotFound},
)
async def connect(
    authz: AuthorizeOrgManage,
    connect: RevenueCatIntegrationConnect,
    session: AsyncSession = Depends(get_db_session),
) -> RevenueCatIntegration:
    """Connect RevenueCat, or replace the API key of the existing integration."""
    _assert_enabled(authz.organization)
    return await revenuecat_service.connect(
        session, authz.organization.id, connect.api_key
    )


@router.delete("", status_code=204, responses={404: IntegrationNotFound})
async def disconnect(
    authz: AuthorizeOrgManage,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Disconnect RevenueCat and delete its API key."""
    integration = await revenuecat_service.get(session, authz.organization.id)
    if integration is None:
        raise ResourceNotFound()
    await revenuecat_service.disconnect(session, integration)
