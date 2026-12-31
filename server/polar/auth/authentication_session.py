import typing
from datetime import UTC, datetime
from uuid import UUID

from fastapi import Depends, Request, Response
from fastapi.responses import RedirectResponse
from reauth.authentication_session import (
    AuthenticationSession as AuthenticationSessionDataclass,
)
from reauth.authentication_session import (
    AuthenticationSessionException as ReauthSessionException,
)
from reauth.authentication_session import (
    ExpiredSessionException,
    InvalidSessionTokenException,
)
from reauth.factors import FactorBase
from reauth.integrations.sqlalchemy.authentication_session import (
    SQLAlchemyAuthenticationSessionService,
)

from polar.auth.repository import auth_table
from polar.config import settings
from polar.exceptions import PolarError
from polar.kit.auth_tokens import get_token_provider
from polar.kit.http import is_localhost
from polar.kit.utils import utc_now
from polar.models import AuthenticationSession
from polar.postgres import AsyncSession, get_db_session
from polar.user.repository import UserRepository
from polar.user_organization.repository import UserOrganizationRepository

from .exceptions import PolarAuthRedirectionError
from .factors import AuthenticationPolicy
from .schemas import AuthenticationSession as AuthenticationSessionSchema
from .schemas import LoginMethod
from .service import auth as auth_service

TOKEN_PREFIX = "polar_auth_session_v3_"


class AuthenticationSessionException(PolarError): ...


class InvalidAuthenticationSession(AuthenticationSessionException):
    def __init__(self) -> None:
        super().__init__("Invalid or missing authentication session token.", 401)


class AuthenticationSessionService(SQLAlchemyAuthenticationSessionService):
    policy: AuthenticationPolicy

    async def set_cookie(
        self, request: Request, response: Response, value: str, expires_at: int
    ) -> None:
        expires_datetime = datetime.fromtimestamp(expires_at, tz=UTC)
        response.set_cookie(
            key=settings.AUTHENTICATION_SESSION_COOKIE_KEY,
            value=value,
            domain=settings.AUTHENTICATION_SESSION_COOKIE_DOMAIN,
            path="/",
            httponly=True,
            secure=not is_localhost(request),
            samesite="lax",
            expires=expires_datetime,
        )

    async def advance(
        self, token: str, identity_id: typing.Any, factor: FactorBase[typing.Any]
    ) -> AuthenticationSessionDataclass:
        authentication = await super().advance(token, identity_id, factor)
        if authentication.pending_factors is None:
            # Completion can be delayed, and verifier rotation also updates the row.
            authentication.context["authenticated_at"] = utc_now().isoformat()
            await self.update(authentication)
        return authentication

    async def advance_and_get_schema(
        self, request: Request, identity_id: typing.Any, factor: FactorBase[typing.Any]
    ) -> AuthenticationSessionSchema:
        try:
            session = await self.advance(
                request.cookies[settings.AUTHENTICATION_SESSION_COOKIE_KEY],
                identity_id,
                factor,
            )
        except ReauthSessionException as e:
            raise InvalidAuthenticationSession() from e
        return self.to_schema(session)

    async def complete_login(
        self,
        request: Request,
        session: AsyncSession,
        authentication_session: AuthenticationSessionDataclass,
    ) -> RedirectResponse:
        try:
            identity_id, verified_factors = await self.complete(
                request.cookies[settings.AUTHENTICATION_SESSION_COOKIE_KEY]
            )
        except ReauthSessionException as e:
            raise PolarAuthRedirectionError(
                "Authentication session cannot be completed"
            ) from e

        user_repository = UserRepository.from_session(session)
        user = await user_repository.get_by_id(identity_id)
        if user is None:
            raise PolarAuthRedirectionError("User not found for authenticated identity")

        context = authentication_session.context

        organization_ids: frozenset[UUID] | None = None
        factor: LoginMethod
        if verified_factors[0] in self.policy.sso_factors:
            organization_id = UUID(context["organization_id"])
            user_organization_repository = UserOrganizationRepository.from_session(
                session
            )
            membership = (
                await user_organization_repository.get_by_user_and_organization(
                    user.id, organization_id
                )
            )
            if membership is None:
                raise PolarAuthRedirectionError(
                    "You are not a member of this organization"
                )
            organization_ids = frozenset({organization_id})
            factor = "sso"
        else:
            factor = typing.cast(LoginMethod, verified_factors[0])

        authenticated_at = context.get("authenticated_at")
        response = await auth_service.get_login_response(
            session,
            request,
            user,
            return_to=context.get("return_to"),
            factor=factor,
            authenticated_at=datetime.fromisoformat(authenticated_at)
            if authenticated_at
            else None,
            amr=["otp"]
            if {"email_otp", "totp"}.intersection(verified_factors)
            else None,
            organization_ids=organization_ids,
        )
        await self.set_cookie(request, response, "", 0)
        return response

    def to_schema(
        self, authentication_session: AuthenticationSessionDataclass
    ) -> AuthenticationSessionSchema:
        return AuthenticationSessionSchema.from_session_and_factors(
            authentication_session, self.policy.sso_factors
        )


async def get_authentication_session_service(
    session: AsyncSession = Depends(get_db_session),
    policy: AuthenticationPolicy = Depends(),
) -> AuthenticationSessionService:
    return AuthenticationSessionService(
        await session.connection(),
        auth_table(AuthenticationSession),
        token_provider=get_token_provider(TOKEN_PREFIX),
        policy=policy,
        lifetime=settings.AUTHENTICATION_SESSION_TTL,
    )


async def get_optional_authentication_session(
    request: Request,
    authentication_session_service: AuthenticationSessionService = Depends(
        get_authentication_session_service
    ),
) -> AuthenticationSessionDataclass | None:
    token = request.cookies.get(settings.AUTHENTICATION_SESSION_COOKIE_KEY)
    if token is None or not token.isascii():
        return None
    try:
        return await authentication_session_service.validate(token)
    except InvalidSessionTokenException, ExpiredSessionException:
        return None


async def get_authentication_session(
    authentication_session: AuthenticationSessionDataclass | None = Depends(
        get_optional_authentication_session
    ),
) -> AuthenticationSessionDataclass:
    if authentication_session is None:
        raise InvalidAuthenticationSession()
    return authentication_session
