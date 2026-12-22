from fastapi import Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

from polar.config import settings
from polar.exception_handlers import polar_exception_handler
from polar.kit.http import add_query_parameters

from .authentication_session import InvalidAuthenticationSession
from .exceptions import PolarAuthRedirectionError, SSORequired
from .helpers import set_apple_session_cookie


async def auth_redirection_error_exception_handler(
    request: Request, exc: Exception
) -> Response:
    assert isinstance(exc, PolarAuthRedirectionError)
    error_url = add_query_parameters(exc.url, error=exc.message, **exc.extra)
    response = RedirectResponse(error_url, exc.status_code)
    if settings.AUTHENTICATION_SESSION_APPLE_COOKIE_KEY in request.cookies:
        set_apple_session_cookie(request, response, "", 0)
    return response


async def policy_changed_exception_handler(
    request: Request, exc: Exception
) -> Response:
    # Initial validation deleted the stale session. Let the middleware commit it.
    request.state.transaction_failed = False
    return await polar_exception_handler(request, InvalidAuthenticationSession())


async def sso_required_exception_handler(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, SSORequired)
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": type(exc).__name__,
            "detail": exc.message,
            "redirect_url": exc.redirect_url,
        },
    )


__all__ = [
    "PolarAuthRedirectionError",
    "SSORequired",
    "auth_redirection_error_exception_handler",
    "policy_changed_exception_handler",
    "sso_required_exception_handler",
]
