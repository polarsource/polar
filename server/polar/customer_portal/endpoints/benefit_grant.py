from typing import Annotated

from fastapi import Depends, Path, Query, Request
from pydantic import UUID4

from polar.exceptions import NotPermitted, ResourceNotFound
from polar.kit.db.postgres import AsyncSession
from polar.kit.pagination import ListResource, PaginationParamsQuery
from polar.kit.sorting import Sorting, SortingGetter
from polar.kit.versioning import APIVersion
from polar.models import BenefitGrant
from polar.openapi import APITag
from polar.postgres import get_db_session
from polar.routing import APIRouter
from polar.version import V2026_10

from .. import auth
from ..schemas.benefit_grant import (
    CustomerBenefitGrant,
    CustomerBenefitGrantAdapter,
    CustomerBenefitGrantUpdate,
    CustomerPortalBenefitGrantListParams,
)
from ..schemas.customer import CustomerPortalCustomer
from ..service.benefit_grant import CustomerBenefitGrantSortProperty
from ..service.benefit_grant import (
    customer_benefit_grant as customer_benefit_grant_service,
)

router = APIRouter(
    prefix="/benefit-grants",
    tags=["benefit-grants", APITag.public],
)

BenefitGrantID = Annotated[UUID4, Path(description="The benefit grant ID.")]
BenefitGrantNotFound = {
    "description": "Benefit grant not found.",
    "model": ResourceNotFound.schema(),
}

ListSorting = Annotated[
    list[Sorting[CustomerBenefitGrantSortProperty]],
    Depends(
        SortingGetter(
            CustomerBenefitGrantSortProperty, ["product_benefit", "-granted_at"]
        )
    ),
]


def _grant_response(
    grant: BenefitGrant,
    auth_subject: auth.CustomerPortalUnionRead,
    api_version: APIVersion,
) -> CustomerBenefitGrant:
    response = CustomerBenefitGrantAdapter.validate_python(grant)
    if api_version <= V2026_10:
        response.customer = (
            CustomerPortalCustomer.model_validate(grant.customer)
            if auth.has_billing_access(auth_subject)
            else CustomerPortalCustomer.for_non_billing_member(grant.customer)
        )
    return response


@router.get(
    "/",
    summary="List Benefit Grants",
    response_model=ListResource[CustomerBenefitGrant],
)
async def list(
    request: Request,
    filters: Annotated[CustomerPortalBenefitGrantListParams, Query()],
    auth_subject: auth.CustomerPortalUnionRead,
    pagination: PaginationParamsQuery,
    sorting: ListSorting,
    session: AsyncSession = Depends(get_db_session),
) -> ListResource[CustomerBenefitGrant]:
    """List benefits grants of the authenticated customer."""
    results, count = await customer_benefit_grant_service.list(
        session,
        auth_subject,
        query=filters.query,
        type=filters.type,
        benefit_id=filters.benefit_id,
        checkout_id=filters.checkout_id,
        order_id=filters.order_id,
        subscription_id=filters.subscription_id,
        member_id=filters.member_id,
        pagination=pagination,
        sorting=sorting,
    )

    return ListResource.from_paginated_results(
        [
            _grant_response(result, auth_subject, request.state.api_version)
            for result in results
        ],
        count,
        pagination,
    )


@router.get(
    "/{id}",
    summary="Get Benefit Grant",
    response_model=CustomerBenefitGrant,
    responses={404: BenefitGrantNotFound},
)
async def get(
    request: Request,
    id: BenefitGrantID,
    auth_subject: auth.CustomerPortalUnionRead,
    session: AsyncSession = Depends(get_db_session),
) -> CustomerBenefitGrant:
    """Get a benefit grant by ID for the authenticated customer."""
    benefit_grant = await customer_benefit_grant_service.get_by_id(
        session, auth_subject, id
    )

    if benefit_grant is None:
        raise ResourceNotFound()

    return _grant_response(benefit_grant, auth_subject, request.state.api_version)


@router.patch(
    "/{id}",
    summary="Update Benefit Grant",
    response_model=CustomerBenefitGrant,
    responses={
        200: {"description": "Benefit grant updated."},
        403: {
            "description": "The benefit grant is revoked and cannot be updated.",
            "model": NotPermitted.schema(),
        },
        404: BenefitGrantNotFound,
    },
)
async def update(
    request: Request,
    id: BenefitGrantID,
    benefit_grant_update: CustomerBenefitGrantUpdate,
    auth_subject: auth.CustomerPortalUnionWrite,
    session: AsyncSession = Depends(get_db_session),
) -> CustomerBenefitGrant:
    """Update a benefit grant for the authenticated customer."""
    benefit_grant = await customer_benefit_grant_service.get_by_id(
        session, auth_subject, id
    )

    if benefit_grant is None:
        raise ResourceNotFound()

    updated = await customer_benefit_grant_service.update(
        session, benefit_grant, benefit_grant_update
    )
    return _grant_response(updated, auth_subject, request.state.api_version)
