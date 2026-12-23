import secrets
from uuid import UUID

from fastapi import Depends, Query, Request, Response
from fastapi.responses import RedirectResponse
from reauth.authentication_session import (
    AuthenticationSession,
    AuthenticationSessionException,
    InvalidPolicyHistoryException,
)
from reauth.factors.oauth2.base import (
    OAuth2CallbackException,
    OAuth2GetProfileException,
    OAuth2TokenException,
)
from reauth.factors.oauth2.oidc import OIDCException
from reauth.factors.oauth2.state import ExpiredStateException, InvalidStateException

from polar.config import settings
from polar.exceptions import ResourceNotFound
from polar.kit.email import validate_email_syntax
from polar.models import Organization
from polar.openapi import APITag
from polar.organization.repository import OrganizationRepository
from polar.organization.service import organization as organization_service
from polar.organization_domain.repository import OrganizationDomainRepository
from polar.postgres import AsyncSession, get_db_session
from polar.routing import APIRouter
from polar.user.service import UserCannotAuthenticate
from polar.user.service import user as user_service
from polar.user_organization.repository import UserOrganizationRepository

from ..authentication_session import (
    AuthenticationSessionService,
    get_authentication_session,
    get_authentication_session_service,
)
from ..exceptions import GetEmailError, PolarAuthRedirectionError
from ..helpers import OIDC_ERROR_MESSAGE, require_factor, set_state_cookie
from ..oauth2.factor import get_verified_email
from ..schemas import AuthenticationSession as AuthenticationSessionSchema
from ..schemas import AuthenticationSessionStart

SSO_SCOPE = ["openid", "email"]


async def get_login_organization(
    slug: str,
    session: AsyncSession = Depends(get_db_session),
) -> Organization:
    organization = await OrganizationRepository.from_session(session).get_by_slug(slug)
    if organization is None:
        raise ResourceNotFound()
    return organization


async def get_org_authentication_session(
    organization: Organization = Depends(get_login_organization),
    authentication_session: AuthenticationSession = Depends(get_authentication_session),
) -> AuthenticationSession:
    """The authentication session, verified to belong to the URL's organization.

    A session is bound to its organization at `/{slug}/start`; this rejects a
    session that is then driven to a different organization's endpoints.
    """
    if authentication_session.context.get("organization_id") != str(organization.id):
        raise PolarAuthRedirectionError(
            "This authentication session was not started for this organization"
        )
    return authentication_session


router = APIRouter(prefix="/{slug}")


@router.post(
    "/start",
    name="auth.sso.start",
    status_code=201,
    tags=[APITag.private],
    responses={
        404: {
            "description": "Organization not found",
            "model": ResourceNotFound.schema(),
        }
    },
)
async def start(
    request: Request,
    response: Response,
    authentication_session_start: AuthenticationSessionStart,
    organization: Organization = Depends(get_login_organization),
    authentication_session_service: AuthenticationSessionService = Depends(
        get_authentication_session_service
    ),
) -> AuthenticationSessionSchema:
    try:
        token, authentication_session = await authentication_session_service.start(
            return_to=authentication_session_start.return_to,
            organization_id=str(organization.id),
        )
    except InvalidPolicyHistoryException as e:
        raise ResourceNotFound() from e
    await authentication_session_service.set_cookie(
        request, response, token, authentication_session.expires_at
    )
    return authentication_session_service.to_schema(authentication_session)


@router.get(
    "/sso/{connection_id}/authorize",
    name="auth.sso.authorize",
    include_in_schema=False,
)
async def authorize(
    request: Request,
    slug: str,
    connection_id: UUID,
    authentication_session: AuthenticationSession = Depends(
        get_org_authentication_session
    ),
    authentication_session_service: AuthenticationSessionService = Depends(
        get_authentication_session_service
    ),
) -> RedirectResponse:
    factor = authentication_session_service.policy.sso_factors.get(str(connection_id))
    if factor is None:
        raise ResourceNotFound()
    require_factor(factor, authentication_session, redirect=True)

    redirect_uri = str(request.url_for("auth.sso.callback", slug=slug))
    try:
        authorization_url, state, oauth2_state = await factor.start(
            redirect_uri=redirect_uri,
            scope=SSO_SCOPE,
            nonce=secrets.token_urlsafe(16),
            authentication_session_id=str(authentication_session.id),
        )
    except OIDCException as e:
        raise PolarAuthRedirectionError(OIDC_ERROR_MESSAGE) from e

    authentication_session.context["sso_connection_id"] = str(connection_id)
    await authentication_session_service.update(authentication_session)
    response = RedirectResponse(authorization_url, status_code=303)
    set_state_cookie(request, response, state, oauth2_state.expires_at)
    return response


@router.get("/sso/callback", name="auth.sso.callback", include_in_schema=False)
async def callback(
    request: Request,
    slug: str,
    code: str | None = Query(None),
    error: str | None = Query(None),
    error_description: str | None = Query(None),
    error_uri: str | None = Query(None),
    state: str | None = Query(None),
    organization: Organization = Depends(get_login_organization),
    authentication_session: AuthenticationSession = Depends(
        get_org_authentication_session
    ),
    authentication_session_service: AuthenticationSessionService = Depends(
        get_authentication_session_service
    ),
    session: AsyncSession = Depends(get_db_session),
) -> RedirectResponse:
    if state is None:
        raise PolarAuthRedirectionError("Missing OAuth2 state")

    state_cookie = request.cookies.get(settings.OAUTH2_SESSION_STATE_COOKIE_KEY)
    if state_cookie is None:
        raise PolarAuthRedirectionError("Missing OAuth2 state cookie")

    connection_id = authentication_session.context.get("sso_connection_id")
    if connection_id is None:
        raise PolarAuthRedirectionError("Invalid OAuth2 state")

    factor = authentication_session_service.policy.sso_factors.get(connection_id)
    if factor is None:
        raise ResourceNotFound()
    require_factor(factor, authentication_session, redirect=True)

    try:
        _, oauth_account, oauth2_state = await factor.callback(
            expected_state=state_cookie,
            code=code,
            state=state,
            error=error,
            error_description=error_description,
            error_uri=error_uri,
        )
    except (ExpiredStateException, InvalidStateException) as e:
        raise PolarAuthRedirectionError("OAuth2 session expired") from e
    except OAuth2CallbackException as e:
        raise PolarAuthRedirectionError(e.message or "OAuth2 callback error") from e
    except (OAuth2TokenException, OAuth2GetProfileException) as e:
        raise PolarAuthRedirectionError("OAuth2 error") from e
    except OIDCException as e:
        raise PolarAuthRedirectionError(OIDC_ERROR_MESSAGE) from e

    if (oauth2_state.context or {}).get("authentication_session_id") != str(
        authentication_session.id
    ):
        raise PolarAuthRedirectionError("Invalid OAuth2 state")
    if oauth_account is None or oauth_account.id_token is None:
        raise PolarAuthRedirectionError(OIDC_ERROR_MESSAGE)

    try:
        email = await get_verified_email(factor, oauth_account)
    except GetEmailError as e:
        raise PolarAuthRedirectionError(e.message) from e

    domain = validate_email_syntax(email).domain
    domain_repository = OrganizationDomainRepository.from_session(session)
    if (
        await domain_repository.get_verified_by_organization_and_domain(
            organization.id, domain
        )
        is None
    ):
        raise PolarAuthRedirectionError(
            "This email address is not in a verified domain of this organization"
        )

    try:
        user, created = await user_service.get_by_email_or_create(session, email)
    except UserCannotAuthenticate as e:
        raise PolarAuthRedirectionError(e.message) from e
    if created:
        user.email_verified = True
        session.add(user)

    user_organization_repository = UserOrganizationRepository.from_session(session)
    membership = await user_organization_repository.get_by_user_and_organization(
        user.id, organization.id
    )
    if membership is None:
        await organization_service.add_user(session, organization, user)

    try:
        await authentication_session_service.advance(
            request.cookies[settings.AUTHENTICATION_SESSION_COOKIE_KEY], user.id, factor
        )
    except AuthenticationSessionException as e:
        raise PolarAuthRedirectionError("Invalid authentication session") from e

    response = RedirectResponse(
        settings.generate_frontend_url(f"/auth/sso/{slug}"), status_code=303
    )
    set_state_cookie(request, response, "", 0)
    return response


@router.get("/complete", name="auth.sso.complete", include_in_schema=False)
async def complete(
    request: Request,
    authentication_session: AuthenticationSession = Depends(
        get_org_authentication_session
    ),
    authentication_session_service: AuthenticationSessionService = Depends(
        get_authentication_session_service
    ),
    session: AsyncSession = Depends(get_db_session),
) -> RedirectResponse:
    if not any(
        identifier in authentication_session_service.policy.sso_factors
        for identifier in authentication_session.verified_factors
    ):
        raise PolarAuthRedirectionError("Single sign-on is required")
    return await authentication_session_service.complete_login(
        request, session, authentication_session
    )
