from uuid import UUID

from fastapi import Depends

from polar.auth.exceptions import SessionNotFreshError
from polar.authz.dependencies import (
    AuthorizeOrgManageUser,
    AuthorizeOrgManageUserRead,
    ensure_session_fresh,
)
from polar.exceptions import NotPermitted, ResourceNotFound
from polar.kit.pagination import ListResource, PaginationParamsQuery
from polar.models import FederationPolicy
from polar.openapi import APITag
from polar.organization.endpoints import OrganizationNotFound
from polar.postgres import (
    AsyncReadSession,
    AsyncSession,
    get_db_read_session,
    get_db_session,
)
from polar.routing import APIRouter

from .schemas import FederationPolicy as FederationPolicySchema
from .schemas import FederationPolicyCreate, FederationPolicyUpdate
from .service import FederationPolicyAlreadyExists
from .service import federation_policy as federation_policy_service

router = APIRouter(
    prefix="/organizations/{id}/federation-policies",
    tags=["federation_policies", APITag.private],
)

FederationPolicyNotFound = {
    "description": "Organization or federation policy not found.",
    "model": ResourceNotFound.schema(),
}

FederationPolicyAlreadyExistsResponse = {
    "description": "A policy already trusts this issuer, audience and subject.",
    "model": FederationPolicyAlreadyExists.schema(),
}


@router.get(
    "/",
    summary="List Federation Policies",
    response_model=ListResource[FederationPolicySchema],
    responses={403: {"model": NotPermitted.schema()}, 404: OrganizationNotFound},
)
async def list(
    authz: AuthorizeOrgManageUserRead,
    pagination: PaginationParamsQuery,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> ListResource[FederationPolicySchema]:
    results, count = await federation_policy_service.list(
        session, authz.organization, pagination=pagination
    )
    return ListResource.from_paginated_results(
        [FederationPolicySchema.model_validate(result) for result in results],
        count,
        pagination,
    )


@router.get(
    "/{federation_policy_id}",
    summary="Get Federation Policy",
    response_model=FederationPolicySchema,
    responses={
        403: {"model": NotPermitted.schema()},
        404: FederationPolicyNotFound,
    },
)
async def get(
    federation_policy_id: UUID,
    authz: AuthorizeOrgManageUserRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> FederationPolicy:
    federation_policy = await federation_policy_service.get(
        session, authz.organization, federation_policy_id
    )
    if federation_policy is None:
        raise ResourceNotFound()
    return federation_policy


@router.post(
    "/",
    summary="Create Federation Policy",
    response_model=FederationPolicySchema,
    status_code=201,
    responses={
        403: {"model": SessionNotFreshError.schema() | NotPermitted.schema()},
        404: OrganizationNotFound,
        409: FederationPolicyAlreadyExistsResponse,
    },
)
async def create(
    create_schema: FederationPolicyCreate,
    authz: AuthorizeOrgManageUser,
    session: AsyncSession = Depends(get_db_session),
) -> FederationPolicy:
    ensure_session_fresh(authz.auth_subject)
    return await federation_policy_service.create(
        session, authz.auth_subject.scopes, authz.organization, create_schema
    )


@router.patch(
    "/{federation_policy_id}",
    summary="Update Federation Policy",
    response_model=FederationPolicySchema,
    responses={
        403: {"model": SessionNotFreshError.schema() | NotPermitted.schema()},
        404: FederationPolicyNotFound,
        409: FederationPolicyAlreadyExistsResponse,
    },
)
async def update(
    federation_policy_id: UUID,
    update_schema: FederationPolicyUpdate,
    authz: AuthorizeOrgManageUser,
    session: AsyncSession = Depends(get_db_session),
) -> FederationPolicy:
    ensure_session_fresh(authz.auth_subject)
    federation_policy = await federation_policy_service.get(
        session, authz.organization, federation_policy_id
    )
    if federation_policy is None:
        raise ResourceNotFound()
    return await federation_policy_service.update(
        session, authz.auth_subject.scopes, federation_policy, update_schema
    )


@router.delete(
    "/{federation_policy_id}",
    summary="Delete Federation Policy",
    status_code=204,
    responses={
        403: {"model": SessionNotFreshError.schema() | NotPermitted.schema()},
        404: FederationPolicyNotFound,
    },
)
async def delete(
    federation_policy_id: UUID,
    authz: AuthorizeOrgManageUser,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    ensure_session_fresh(authz.auth_subject)
    federation_policy = await federation_policy_service.get(
        session, authz.organization, federation_policy_id
    )
    if federation_policy is None:
        raise ResourceNotFound()
    await federation_policy_service.delete(session, federation_policy)
