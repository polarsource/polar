from uuid import UUID

from fastapi import Depends

from polar.authz.dependencies import AuthorizeOrgManage, AuthorizeOrgManageRead
from polar.exceptions import NotPermitted, ResourceNotFound
from polar.kit.pagination import ListResource, PaginationParamsQuery
from polar.kit.versioning import version
from polar.models import OrganizationDomain
from polar.openapi import APITag, open_world
from polar.postgres import (
    AsyncReadSession,
    AsyncSession,
    get_db_read_session,
    get_db_session,
)
from polar.routing import APIRouter
from polar.version import V2027_01

from .schemas import OrganizationDomain as OrganizationDomainSchema
from .schemas import OrganizationDomainCreate
from .service import (
    OrganizationDomainAlreadyExists,
    OrganizationDomainRequiredBySSO,
    OrganizationDomainVerificationFailed,
    OrganizationDomainVerifiedElsewhere,
)
from .service import organization_domain as organization_domain_service

router = APIRouter(
    prefix="/organizations/{id}/domains",
    tags=["organization_domains", APITag.public, APITag.mcp, APITag.cli],
)

OrganizationNotFound = {
    "description": "Organization not found.",
    "model": ResourceNotFound.schema(),
}

OrganizationDomainNotFound = {
    "description": "Organization or domain not found.",
    "model": ResourceNotFound.schema(),
}

NotPermittedResponse = {
    "description": "You don't have the permission to manage the organization.",
    "model": NotPermitted.schema(),
}


@router.get(
    "/",
    summary="List Organization Domains",
    response_model=ListResource[OrganizationDomainSchema],
    responses={403: NotPermittedResponse, 404: OrganizationNotFound},
)
@version(starting_from=V2027_01)
async def list(
    authz: AuthorizeOrgManageRead,
    pagination: PaginationParamsQuery,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> ListResource[OrganizationDomainSchema]:
    """List the domains of an organization, verified or pending."""
    results, count = await organization_domain_service.list(
        session, authz.organization, pagination=pagination
    )
    return ListResource.from_paginated_results(
        [OrganizationDomainSchema.model_validate(result) for result in results],
        count,
        pagination,
    )


@router.post(
    "/",
    summary="Create Organization Domain",
    response_model=OrganizationDomainSchema,
    status_code=201,
    responses={
        403: NotPermittedResponse,
        404: OrganizationNotFound,
        409: {
            "description": "The domain is already added to this organization.",
            "model": OrganizationDomainAlreadyExists.schema(),
        },
    },
)
@version(starting_from=V2027_01)
async def create(
    create: OrganizationDomainCreate,
    authz: AuthorizeOrgManage,
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationDomain:
    """
    Add a domain to an organization, pending verification.

    Add a DNS TXT record with the returned `verification_record_name` and
    `verification_record_value`, then verify the domain.
    """
    return await organization_domain_service.create(session, authz.organization, create)


@router.delete(
    "/{domain_id}",
    summary="Delete Organization Domain",
    status_code=204,
    responses={
        403: NotPermittedResponse,
        404: OrganizationDomainNotFound,
        409: {
            "description": (
                "The organization enforces SSO and this is its last verified domain."
            ),
            "model": OrganizationDomainRequiredBySSO.schema(),
        },
    },
    openapi_extra=open_world(),
)
@version(starting_from=V2027_01)
async def delete(
    domain_id: UUID,
    authz: AuthorizeOrgManage,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """
    Remove a domain from an organization.

    Apple Pay and Google Pay stop on its hosts. The domain stays in the embed
    hosts.
    """
    organization_domain = await organization_domain_service.get(
        session, authz.organization, domain_id
    )
    if organization_domain is None:
        raise ResourceNotFound()
    await organization_domain_service.delete(
        session, authz.organization, organization_domain
    )


@router.post(
    "/{domain_id}/verify",
    summary="Verify Organization Domain",
    response_model=OrganizationDomainSchema,
    responses={
        400: {
            "description": "The DNS TXT record was not found.",
            "model": OrganizationDomainVerificationFailed.schema(),
        },
        403: NotPermittedResponse,
        404: OrganizationDomainNotFound,
        409: {
            "description": "Another organization already verified the domain.",
            "model": OrganizationDomainVerifiedElsewhere.schema(),
        },
    },
    openapi_extra=open_world(),
)
@version(starting_from=V2027_01)
async def verify(
    domain_id: UUID,
    authz: AuthorizeOrgManage,
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationDomain:
    """
    Verify a domain by looking up its DNS TXT record.

    Adds the domain and its subdomains to the embed hosts. Once the organization
    can take payments, Apple Pay and Google Pay work on them. DNS changes can
    take a few minutes to propagate: retry on a 400. Verifying a verified domain
    returns it unchanged.
    """
    organization_domain = await organization_domain_service.get(
        session, authz.organization, domain_id
    )
    if organization_domain is None:
        raise ResourceNotFound()
    return await organization_domain_service.verify(
        session, authz.organization, organization_domain
    )
