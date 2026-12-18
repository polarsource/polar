from fastapi import Depends

from polar.kit.versioning import version
from polar.models import CustomerSession, MemberSession
from polar.models.organization import HostedPortalUnavailable
from polar.openapi import APITag
from polar.postgres import AsyncSession, get_db_session
from polar.routing import APIRouter
from polar.version import V2027_01

from . import auth
from .schemas import CustomerSession as CustomerSessionSchema
from .schemas import CustomerSessionCreate, CustomerSessionCreateV2027_01
from .service import AmbiguousExternalCustomerID
from .service import customer_session as customer_session_service

router = APIRouter(
    prefix="/customer-sessions",
    tags=["customer-sessions", APITag.public],
)

AmbiguousExternalCustomer = {
    "description": "The external customer ID matches customers in several "
    "accessible organizations.",
    "model": AmbiguousExternalCustomerID.schema(),
}


@router.post(
    "/",
    response_model=CustomerSessionSchema,
    status_code=201,
    summary="Create Customer Session",
    responses={
        201: {"description": "Customer session created."},
        409: AmbiguousExternalCustomer,
    },
)
async def create(
    customer_session_create: CustomerSessionCreate,
    auth_subject: auth.CustomerSessionWrite,
    session: AsyncSession = Depends(get_db_session),
) -> CustomerSession | MemberSession:
    """
    Create a customer session.

    For organizations with `member_model_enabled`, this will automatically
    create a member session for the owner member of the customer.
    """
    return await customer_session_service.create(
        session, auth_subject, customer_session_create
    )


@router.post(
    "/",
    name="create",
    response_model=CustomerSessionSchema,
    status_code=201,
    summary="Create Customer Session",
    responses={
        201: {"description": "Customer session created."},
        403: {
            "description": "Hosted portal unavailable.",
            "model": HostedPortalUnavailable.schema(),
        },
        409: AmbiguousExternalCustomer,
    },
)
@version(starting_from=V2027_01)
async def create_v2027_01(
    customer_session_create: CustomerSessionCreateV2027_01,
    auth_subject: auth.CustomerSessionWrite,
    session: AsyncSession = Depends(get_db_session),
) -> CustomerSession | MemberSession:
    """
    Create a customer session.

    If your organization has `member_model_enabled`, pass `member_id` or
    `external_member_id` to create a member session for a specific member of a
    team customer. If you omit both, Polar creates a member session for the
    customer's owner.
    """
    return await create(customer_session_create, auth_subject, session)
