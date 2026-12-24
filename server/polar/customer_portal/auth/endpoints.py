from uuid import UUID

from fastapi import Depends, Request, Response
from reauth.authentication_session import (
    AuthenticationSession,
    AuthenticationSessionException,
)
from reauth.factors.email_otp import ExpiredOTPException, InvalidOTPException

from polar.auth.authentication_session import InvalidAuthenticationSession
from polar.auth.helpers import require_factor
from polar.auth.turnstile import verify_turnstile
from polar.config import settings
from polar.customer.repository import CustomerRepository
from polar.exceptions import NotPermitted
from polar.kit.http import get_ip_address
from polar.member.repository import MemberRepository
from polar.member_session.service import member_session as member_session_service
from polar.models import Member
from polar.openapi import APITag
from polar.postgres import AsyncSession, get_db_session
from polar.routing import APIRouter

from ..schemas.customer_session import (
    CustomerSelectionOption,
    CustomerSelectionRequiredResponse,
    CustomerSessionAuthenticationStart,
    CustomerSessionCodeAuthenticateResponse,
    CustomerSessionEmailOTPRequest,
    CustomerSessionEmailOTPVerify,
    CustomerSessionSelect,
)
from ..service.customer_session import (
    CustomerDoesNotExist,
    CustomerSessionCodeInvalidOrExpired,
    OrganizationDoesNotExist,
)
from ..service.customer_session import customer_session as customer_session_service
from .authentication_session import (
    CustomerSessionAuthenticationSessionService,
    get_authentication_session,
    get_authentication_session_service,
)
from .factors import CustomerSessionEmailOTPFactor, get_email_otp_factor

router = APIRouter(prefix="/customer-session", tags=["customer-session"])


@router.post(
    "/start",
    name="customer_portal.customer_session.start",
    status_code=201,
    response_model=None,
    tags=[APITag.private],
)
async def start(
    authentication_start: CustomerSessionAuthenticationStart,
    request: Request,
    response: Response,
    authentication_session_service: CustomerSessionAuthenticationSessionService = (
        Depends(get_authentication_session_service)
    ),
) -> None:
    token, authentication_session = await authentication_session_service.start(
        organization_id=str(authentication_start.organization_id)
    )
    await authentication_session_service.set_cookie(
        request, response, token, authentication_session.expires_at
    )


@router.post(
    "/email-otp/request",
    name="customer_portal.customer_session.email_otp_request",
    status_code=202,
    response_model=None,
    tags=[APITag.private],
    responses={
        401: {"model": InvalidAuthenticationSession.schema()},
        403: {
            "description": "Turnstile verification failed",
            "model": NotPermitted.schema(),
        },
    },
)
async def email_otp_request(
    email_otp_request: CustomerSessionEmailOTPRequest,
    request: Request,
    authentication_session: AuthenticationSession = Depends(get_authentication_session),
    email_otp_factor: CustomerSessionEmailOTPFactor = Depends(get_email_otp_factor),
) -> None:
    await verify_turnstile(email_otp_request.turnstile_token, get_ip_address(request))

    require_factor(email_otp_factor, authentication_session)

    if "verified_email" in authentication_session.context:
        raise InvalidAuthenticationSession()

    try:
        await email_otp_factor.request(email_otp_request.email, authentication_session)
    except CustomerDoesNotExist, OrganizationDoesNotExist:
        # We don't want to leak information about whether the customer or organization exists
        return


@router.post(
    "/email-otp/verify",
    name="customer_portal.customer_session.email_otp_verify",
    responses={
        401: {
            "description": (
                "Invalid or expired verification code, "
                "or invalid authentication session."
            ),
            "model": CustomerSessionCodeInvalidOrExpired.schema()
            | InvalidAuthenticationSession.schema(),
        }
    },
    tags=[APITag.private],
)
async def email_otp_verify(
    email_otp_verify: CustomerSessionEmailOTPVerify,
    request: Request,
    response: Response,
    authentication_session: AuthenticationSession = Depends(get_authentication_session),
    authentication_session_service: CustomerSessionAuthenticationSessionService = (
        Depends(get_authentication_session_service)
    ),
    email_otp_factor: CustomerSessionEmailOTPFactor = Depends(get_email_otp_factor),
    session: AsyncSession = Depends(get_db_session),
) -> CustomerSessionCodeAuthenticateResponse | CustomerSelectionRequiredResponse:
    require_factor(email_otp_factor, authentication_session)

    try:
        identity_id, email = await email_otp_factor.consume(
            email_otp_verify.code, authentication_session.id
        )
    except (InvalidOTPException, ExpiredOTPException) as e:
        raise CustomerSessionCodeInvalidOrExpired() from e

    member_repository = MemberRepository.from_session(session)
    members = await member_repository.list_by_email_and_organization(
        email, UUID(authentication_session.context["organization_id"])
    )
    if identity_id is not None:
        members = [m for m in members if m.id == identity_id]
    if not members:
        raise CustomerSessionCodeInvalidOrExpired()
    if len(members) > 1:
        authentication_session.context["verified_email"] = email
        await authentication_session_service.update(authentication_session)
        return CustomerSelectionRequiredResponse(
            customers=[
                CustomerSelectionOption.model_validate(m.customer) for m in members
            ]
        )

    return await _complete_login(
        request,
        response,
        session,
        authentication_session_service,
        email_otp_factor,
        members[0],
    )


@router.post(
    "/select",
    name="customer_portal.customer_session.select",
    responses={
        401: {
            "model": CustomerSessionCodeInvalidOrExpired.schema()
            | InvalidAuthenticationSession.schema(),
        }
    },
    tags=[APITag.private],
)
async def select_customer(
    selection: CustomerSessionSelect,
    request: Request,
    response: Response,
    authentication_session: AuthenticationSession = Depends(get_authentication_session),
    authentication_session_service: CustomerSessionAuthenticationSessionService = (
        Depends(get_authentication_session_service)
    ),
    email_otp_factor: CustomerSessionEmailOTPFactor = Depends(get_email_otp_factor),
    session: AsyncSession = Depends(get_db_session),
) -> CustomerSessionCodeAuthenticateResponse:
    email = authentication_session.context.get("verified_email")
    if not email:
        raise InvalidAuthenticationSession()

    member = await customer_session_service.get_member_for_selection(
        session,
        email,
        UUID(authentication_session.context["organization_id"]),
        selection.customer_id,
    )
    return await _complete_login(
        request,
        response,
        session,
        authentication_session_service,
        email_otp_factor,
        member,
    )


async def _complete_login(
    request: Request,
    response: Response,
    session: AsyncSession,
    authentication_session_service: CustomerSessionAuthenticationSessionService,
    email_otp_factor: CustomerSessionEmailOTPFactor,
    member: Member,
) -> CustomerSessionCodeAuthenticateResponse:
    token = request.cookies[settings.CUSTOMER_SESSION_AUTHENTICATION_SESSION_COOKIE_KEY]
    try:
        await authentication_session_service.advance(token, member.id, email_otp_factor)
        await authentication_session_service.complete(token)
    except AuthenticationSessionException as e:
        raise InvalidAuthenticationSession() from e

    customer = member.customer
    if customer.email is not None and member.email.lower() == customer.email.lower():
        customer_repository = CustomerRepository.from_session(session)
        await customer_repository.update(customer, update_dict={"email_verified": True})

    token, _ = await member_session_service.create_member_session(session, member)
    await authentication_session_service.set_cookie(request, response, "", 0)
    return CustomerSessionCodeAuthenticateResponse(token=token)
