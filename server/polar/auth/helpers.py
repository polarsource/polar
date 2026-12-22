import typing
from datetime import UTC, datetime
from urllib.parse import urlencode

from fastapi import Request, Response
from reauth.authentication_session import AuthenticationSession
from reauth.factors import FactorBase

from polar.config import settings
from polar.kit.email import validate_email_syntax
from polar.kit.http import is_localhost
from polar.organization.repository import OrganizationRepository
from polar.postgres import AsyncSession

from .exceptions import PolarAuthRedirectionError, UnavailableFactorError

OIDC_ERROR_MESSAGE = "An authentication error occurred. Please try again."


def set_apple_session_cookie(
    request: Request, response: Response, token: str, expires_at: int
) -> None:
    response.set_cookie(
        settings.AUTHENTICATION_SESSION_APPLE_COOKIE_KEY,
        token,
        path=request.url_for("auth.apple.callback").path,
        secure=True,
        httponly=True,
        samesite="none",
        expires=datetime.fromtimestamp(expires_at, tz=UTC),
    )


def set_state_cookie(
    request: Request,
    response: Response,
    state: str,
    expires_at: int,
    *,
    cross_site: bool = False,
) -> None:
    """
    Set the OAuth2 state cookie binding the flow to the browser that started it.

    `cross_site` must be enabled for providers that call us back with a cross-site
    POST (e.g. Apple `form_post`), so the cookie is still sent with the callback.
    """
    if cross_site:
        token = (
            request.cookies[settings.AUTHENTICATION_SESSION_COOKIE_KEY] if state else ""
        )
        set_apple_session_cookie(request, response, token, expires_at)
    expires_datetime = datetime.fromtimestamp(expires_at, tz=UTC)
    response.set_cookie(
        settings.OAUTH2_SESSION_STATE_COOKIE_KEY,
        state,
        path="/",
        httponly=True,
        secure=cross_site or not is_localhost(request),
        samesite="none" if cross_site else "lax",
        expires=expires_datetime,
    )


def require_factor(
    factor: FactorBase[typing.Any],
    authentication_session: AuthenticationSession,
    *,
    redirect: bool = False,
) -> None:
    if factor.identifier in (authentication_session.pending_factors or []):
        return
    if redirect:
        raise PolarAuthRedirectionError("Factor not available for this session")
    raise UnavailableFactorError(factor.identifier)


async def get_sso_redirect_url(
    session: AsyncSession, email: str, context: dict[str, typing.Any]
) -> str | None:
    if context.get("sso_discovery") is False:
        return None
    domain = validate_email_syntax(email).domain
    organization_repository = OrganizationRepository.from_session(session)
    organization = await organization_repository.get_sso_enforced_by_domain(domain)
    if organization is None or not organization.slug:
        return None
    path = f"/auth/sso/{organization.slug}"
    return_to = context.get("return_to")
    if return_to is not None:
        path = f"{path}?{urlencode({'return_to': return_to})}"
    return settings.generate_frontend_url(path)
