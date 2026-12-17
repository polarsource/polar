import secrets
import typing
from collections.abc import Awaitable

from fastapi import Depends, Form, Query, Request
from fastapi.responses import RedirectResponse
from reauth.authentication_session import (
    AuthenticationSession,
    AuthenticationSessionException,
)
from reauth.factors.oauth2.base import (
    OAuth2CallbackException,
    OAuth2Factor,
    OAuth2GetProfileException,
    OAuth2IdentityMismatchException,
    OAuth2TokenException,
)
from reauth.factors.oauth2.oidc import OIDCException
from reauth.factors.oauth2.state import ExpiredStateException, InvalidStateException

from polar.authz.dependencies import AuthorizeWebUserWrite
from polar.config import settings
from polar.kit.http import ReturnTo
from polar.postgres import AsyncSession, get_db_session
from polar.routing import APIRouter
from polar.user.repository import UserRepository
from polar.user.service import UserCannotAuthenticate
from polar.user.service import user as user_service

from ..authentication_session import (
    AuthenticationSessionService,
    get_authentication_session,
    get_authentication_session_service,
)
from ..exceptions import GetEmailError, PolarAuthRedirectionError
from ..helpers import (
    OIDC_ERROR_MESSAGE,
    check_factor,
    get_sso_redirect_url,
    set_state_cookie,
)
from .factor import OAuth2FactorMixin


async def _get_sso_redirect(
    session: AsyncSession, email: str, context: dict[str, typing.Any] | None
) -> RedirectResponse | None:
    url = await get_sso_redirect_url(session, email, context)
    return RedirectResponse(url, status_code=303) if url is not None else None


def get_oauth_login_router(
    factor_dependency: typing.Callable[..., Awaitable[OAuth2Factor[typing.Any]]],
    identifier: str,
    *,
    callback_method: typing.Literal["GET", "POST"] = "GET",
) -> APIRouter:  # type: ignore[valid-type]
    router = APIRouter(prefix=f"/{identifier}", include_in_schema=False)
    cross_site_callback = callback_method == "POST"

    @router.get("/authorize", name=f"auth.{identifier}.authorize")
    async def _authorize(
        request: Request,
        authentication_session: AuthenticationSession = Depends(
            get_authentication_session
        ),
        authentication_session_service: AuthenticationSessionService = Depends(
            get_authentication_session_service
        ),
        factor: OAuth2Factor[typing.Any] = Depends(factor_dependency),
    ) -> RedirectResponse:
        factors = await authentication_session_service.get_available_factors(
            authentication_session
        )
        check_factor(factor, factors)

        redirect_uri = str(request.url_for(f"auth.{identifier}.callback"))

        try:
            authorization_url, state, oauth2_state = await factor.start(
                redirect_uri=redirect_uri,
                scope=typing.cast(OAuth2FactorMixin, factor).SCOPE,
                nonce=secrets.token_urlsafe(16),
                authentication_session_id=str(authentication_session.id),
            )
        except OIDCException as e:
            raise PolarAuthRedirectionError(OIDC_ERROR_MESSAGE) from e

        response = RedirectResponse(authorization_url, status_code=303)
        set_state_cookie(
            request,
            response,
            state,
            min(oauth2_state.expires_at, authentication_session.expires_at),
            cross_site=cross_site_callback,
        )
        return response

    QueryOrForm = Query if callback_method == "GET" else Form

    @router.api_route(
        "/callback", name=f"auth.{identifier}.callback", methods=[callback_method]
    )
    async def _callback(
        request: Request,
        code: str | None = QueryOrForm(None),
        error: str | None = QueryOrForm(None),
        error_description: str | None = QueryOrForm(None),
        error_uri: str | None = QueryOrForm(None),
        state: str | None = QueryOrForm(None),
        factor: OAuth2Factor[typing.Any] = Depends(factor_dependency),
        session: AsyncSession = Depends(get_db_session),
        authentication_session_service: AuthenticationSessionService = Depends(
            get_authentication_session_service
        ),
    ) -> RedirectResponse:
        if state is None:
            raise PolarAuthRedirectionError("Missing OAuth2 state")

        state_cookie = request.cookies.get(settings.OAUTH2_SESSION_STATE_COOKIE_KEY)
        if state_cookie is None:
            raise PolarAuthRedirectionError("Missing OAuth2 state cookie")

        token = request.cookies.get(settings.AUTHENTICATION_SESSION_COOKIE_KEY)
        if cross_site_callback:
            apple_token = request.cookies.get(
                settings.AUTHENTICATION_SESSION_APPLE_COOKIE_KEY
            )
            if token is not None and token != apple_token:
                raise PolarAuthRedirectionError("Invalid authentication session")
            token = apple_token
        if not token:
            raise PolarAuthRedirectionError("No active authentication session")

        try:
            authentication_session = await authentication_session_service.validate(
                token
            )
            enrollment, oauth_account, oauth_state = await factor.callback(
                code=code,
                state=state,
                expected_state=state_cookie,
                error=error,
                error_description=error_description,
                error_uri=error_uri,
            )
        except AuthenticationSessionException as e:
            raise PolarAuthRedirectionError("No active authentication session") from e
        except (ExpiredStateException, InvalidStateException) as e:
            raise PolarAuthRedirectionError("OAuth2 session expired") from e
        except GetEmailError as e:
            raise PolarAuthRedirectionError(e.message) from e
        except OAuth2CallbackException as e:
            raise PolarAuthRedirectionError(e.message or "OAuth2 callback error") from e
        except OAuth2TokenException as e:
            raise PolarAuthRedirectionError("OAuth2 error") from e
        except OAuth2GetProfileException as e:
            raise PolarAuthRedirectionError("OAuth2 error") from e
        except OIDCException as e:
            raise PolarAuthRedirectionError(OIDC_ERROR_MESSAGE) from e

        if (oauth_state.context or {}).get("authentication_session_id") != str(
            authentication_session.id
        ):
            raise PolarAuthRedirectionError("Invalid OAuth2 state")
        context = authentication_session.context

        # Existing or linked user
        if enrollment is not None:
            identity_id = enrollment.identity_id
            user = await UserRepository.from_session(session).get_by_id(identity_id)
            if user is not None and (
                sso_redirect := await _get_sso_redirect(session, user.email, context)
            ):
                set_state_cookie(
                    request, sso_redirect, "", 0, cross_site=cross_site_callback
                )
                return sso_redirect
        # New user
        else:
            assert oauth_account is not None

            try:
                email = await typing.cast(OAuth2FactorMixin, factor).get_email(
                    oauth_account
                )
            except GetEmailError as e:
                raise PolarAuthRedirectionError(e.message) from e

            if sso_redirect := await _get_sso_redirect(session, email, context):
                set_state_cookie(
                    request, sso_redirect, "", 0, cross_site=cross_site_callback
                )
                return sso_redirect

            try:
                user, _ = await user_service.get_by_email_or_create(session, email)
            except UserCannotAuthenticate as e:
                raise PolarAuthRedirectionError(e.message) from e
            try:
                enrollment = await factor.enroll(user.id, oauth_account)
            except OAuth2GetProfileException as e:
                raise PolarAuthRedirectionError("OAuth2 error") from e
            except GetEmailError as e:
                raise PolarAuthRedirectionError(e.message) from e
            identity_id = user.id

        try:
            await authentication_session_service.advance(token, identity_id, factor)
        except AuthenticationSessionException as e:
            raise PolarAuthRedirectionError("Invalid authentication session") from e
        response = RedirectResponse(
            settings.generate_frontend_url("/auth"), status_code=303
        )
        set_state_cookie(request, response, "", 0, cross_site=cross_site_callback)
        return response

    return router


def get_oauth_link_router(
    factor_dependency: typing.Callable[..., Awaitable[OAuth2Factor[typing.Any]]],
    identifier: str,
) -> APIRouter:  # type: ignore[valid-type]
    router = APIRouter(prefix=f"/{identifier}/link", include_in_schema=False)

    @router.get("/authorize", name=f"auth.{identifier}.link_authorize")
    async def _authorize(
        request: Request,
        auth_subject: AuthorizeWebUserWrite,
        return_to: ReturnTo,
        factor: OAuth2Factor[typing.Any] = Depends(factor_dependency),
    ) -> RedirectResponse:
        redirect_uri = str(request.url_for(f"auth.{identifier}.link_callback"))

        try:
            authorization_url, state, oauth2_state = await factor.start(
                redirect_uri=redirect_uri,
                scope=typing.cast(OAuth2FactorMixin, factor).SCOPE,
                identity_id=auth_subject.subject.id,
                nonce=secrets.token_urlsafe(16),
                extra={"prompt": "select_account"},
                return_to=return_to,
            )
        except OIDCException as e:
            raise PolarAuthRedirectionError(
                OIDC_ERROR_MESSAGE,
                url=return_to,
                type="oauth_link_error",
                factor=identifier,
            ) from e

        response = RedirectResponse(authorization_url, status_code=303)
        set_state_cookie(request, response, state, oauth2_state.expires_at)
        return response

    @router.get("/callback", name=f"auth.{identifier}.link_callback")
    async def _callback(
        request: Request,
        auth_subject: AuthorizeWebUserWrite,
        code: str | None = Query(None),
        error: str | None = Query(None),
        error_description: str | None = Query(None),
        error_uri: str | None = Query(None),
        state: str | None = Query(None),
        factor: OAuth2Factor[typing.Any] = Depends(factor_dependency),
    ) -> RedirectResponse:
        default_return_to = settings.generate_frontend_url(
            "/dashboard/account/preferences"
        )
        error_parameters = {"type": "oauth_link_error", "factor": identifier}
        if state is None:
            raise PolarAuthRedirectionError(
                "Missing OAuth2 state", url=default_return_to, **error_parameters
            )

        state_cookie = request.cookies.get(settings.OAUTH2_SESSION_STATE_COOKIE_KEY)
        if state_cookie is None:
            raise PolarAuthRedirectionError(
                "Missing OAuth2 state cookie", url=default_return_to, **error_parameters
            )

        try:
            _, _, oauth_state = await factor.callback(
                code=code,
                state=state,
                expected_state=state_cookie,
                error=error,
                error_description=error_description,
                error_uri=error_uri,
            )
        except (ExpiredStateException, InvalidStateException) as e:
            raise PolarAuthRedirectionError(
                "OAuth2 session expired", url=default_return_to, **error_parameters
            ) from e
        except OAuth2IdentityMismatchException as e:
            return_to = e.state.context.get("return_to") if e.state.context else None
            raise PolarAuthRedirectionError(
                "This account is already linked to another user",
                url=return_to or default_return_to,
                **error_parameters,
            ) from e
        except OAuth2CallbackException as e:
            return_to = e.state.context.get("return_to") if e.state.context else None
            raise PolarAuthRedirectionError(
                e.message or "OAuth2 callback error",
                url=return_to or default_return_to,
                **error_parameters,
            ) from e
        except OAuth2TokenException as e:
            return_to = e.state.context.get("return_to") if e.state.context else None
            raise PolarAuthRedirectionError(
                "OAuth2 error", url=return_to or default_return_to, **error_parameters
            ) from e
        except OAuth2GetProfileException as e:
            raise PolarAuthRedirectionError(
                "OAuth2 error", url=default_return_to, **error_parameters
            ) from e
        except GetEmailError as e:
            raise PolarAuthRedirectionError(
                e.message, url=default_return_to, **error_parameters
            ) from e
        except OIDCException as e:
            raise PolarAuthRedirectionError(
                OIDC_ERROR_MESSAGE, url=default_return_to, **error_parameters
            ) from e

        return_to = (
            oauth_state.context.get("return_to") if oauth_state.context else None
        )
        response = RedirectResponse(return_to or default_return_to, status_code=303)
        set_state_cookie(request, response, "", 0)
        return response

    return router
