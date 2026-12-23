from datetime import UTC, datetime

from fastapi import Depends, Request, Response
from reauth.authentication_session import (
    AuthenticationSession as AuthenticationSessionDataclass,
)
from reauth.authentication_session import (
    ExpiredSessionException,
    InvalidSessionTokenException,
)
from reauth.integrations.sqlalchemy.authentication_session import (
    SQLAlchemyAuthenticationSessionService,
)

from polar.auth.authentication_session import InvalidAuthenticationSession
from polar.auth.repository import auth_table
from polar.config import settings
from polar.kit.auth_tokens import get_token_provider
from polar.kit.http import is_localhost
from polar.models import CustomerSessionAuthenticationSession
from polar.postgres import AsyncSession, get_db_session

from .factors import CustomerSessionEmailOTPFactor, get_email_otp_factor

TOKEN_PREFIX = "polar_customer_auth_session_v3_"


class CustomerSessionAuthenticationSessionService(
    SQLAlchemyAuthenticationSessionService
):
    async def set_cookie(
        self, request: Request, response: Response, value: str, expires_at: int
    ) -> None:
        expires_datetime = datetime.fromtimestamp(expires_at, tz=UTC)
        response.set_cookie(
            key=settings.CUSTOMER_SESSION_AUTHENTICATION_SESSION_COOKIE_KEY,
            value=value,
            domain=settings.AUTHENTICATION_SESSION_COOKIE_DOMAIN,
            path="/",
            httponly=True,
            secure=not is_localhost(request),
            samesite="lax",
            expires=expires_datetime,
        )


async def get_authentication_session_service(
    session: AsyncSession = Depends(get_db_session),
    email_otp_factor: CustomerSessionEmailOTPFactor = Depends(get_email_otp_factor),
) -> CustomerSessionAuthenticationSessionService:
    return CustomerSessionAuthenticationSessionService(
        await session.connection(),
        auth_table(CustomerSessionAuthenticationSession),
        token_provider=get_token_provider(TOKEN_PREFIX),
        policy=email_otp_factor,
        lifetime=settings.AUTHENTICATION_SESSION_TTL,
    )


async def get_authentication_session(
    request: Request,
    authentication_session_service: CustomerSessionAuthenticationSessionService = (
        Depends(get_authentication_session_service)
    ),
) -> AuthenticationSessionDataclass:
    token = request.cookies.get(
        settings.CUSTOMER_SESSION_AUTHENTICATION_SESSION_COOKIE_KEY
    )
    if token is None or not token.isascii():
        raise InvalidAuthenticationSession()
    try:
        return await authentication_session_service.validate(token)
    except (InvalidSessionTokenException, ExpiredSessionException) as e:
        raise InvalidAuthenticationSession() from e
