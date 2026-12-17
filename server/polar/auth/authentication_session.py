import typing
from datetime import UTC, datetime

from fastapi import Depends, Request, Response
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
from polar.models import AuthenticationSession
from polar.postgres import AsyncSession, get_db_session

from .factors import get_factors, get_org_factors
from .schemas import AuthenticationSession as AuthenticationSessionSchema

TOKEN_PREFIX = "polar_auth_session_v2_"


class AuthenticationSessionException(PolarError): ...


class InvalidAuthenticationSession(AuthenticationSessionException):
    def __init__(self) -> None:
        super().__init__("Invalid or missing authentication session token.", 401)


class AuthenticationSessionService(SQLAlchemyAuthenticationSessionService):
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
        return await self.to_schema(session)

    async def to_schema(
        self, authentication_session: AuthenticationSessionDataclass
    ) -> AuthenticationSessionSchema:
        factors = await self.get_available_factors(authentication_session)
        return AuthenticationSessionSchema.from_session_and_factors(
            authentication_session, factors
        )


async def get_authentication_session_service(
    session: AsyncSession = Depends(get_db_session),
    factors: set[FactorBase[typing.Any]] = Depends(get_factors),
) -> AuthenticationSessionService:
    return AuthenticationSessionService(
        await session.connection(),
        auth_table(AuthenticationSession),
        token_provider=get_token_provider(TOKEN_PREFIX),
        factors=factors,
        lifetime=settings.AUTHENTICATION_SESSION_TTL,
    )


async def get_org_authentication_session_service(
    session: AsyncSession = Depends(get_db_session),
    factors: set[FactorBase[typing.Any]] = Depends(get_org_factors),
) -> AuthenticationSessionService:
    return await get_authentication_session_service(session, factors)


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
