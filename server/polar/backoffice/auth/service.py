from urllib.parse import urlsplit

from fastapi import Request, Response
from reauth.factors.oauth2.oidc import OIDCFactor
from reauth.integrations.sqlalchemy.authentication_session import (
    SQLAlchemyAuthenticationSessionService,
)

from polar.auth.repository import auth_table
from polar.config import settings
from polar.kit.auth_tokens import get_token_provider
from polar.kit.crypto import generate_token_hash_pair
from polar.kit.http import is_localhost
from polar.kit.utils import utc_now
from polar.models import (
    BackofficeAuthenticationSession,
    BackofficeUser,
    BackofficeUserSession,
)
from polar.postgres import AsyncSession

from .repository import BackofficeUserSessionRepository

AUTHENTICATION_TOKEN_PREFIX = "polar_backoffice_auth_v2_"
USER_SESSION_TOKEN_PREFIX = "polar_backoffice_session_"


async def get_authentication_service(
    session: AsyncSession, factor: OIDCFactor
) -> SQLAlchemyAuthenticationSessionService:
    return SQLAlchemyAuthenticationSessionService(
        await session.connection(),
        auth_table(BackofficeAuthenticationSession),
        token_provider=get_token_provider(AUTHENTICATION_TOKEN_PREFIX),
        factors={factor},
        lifetime=settings.BACKOFFICE_AUTHENTICATION_SESSION_TTL,
    )


def set_cookie(
    request: Request, response: Response, key: str, value: str, max_age: int
) -> None:
    response.set_cookie(
        key,
        value,
        max_age=max_age,
        path=urlsplit(settings.generate_backoffice_url("/")).path.rstrip("/") or "/",
        httponly=True,
        secure=not is_localhost(request),
        samesite="lax",
    )


def get_return_url(return_to: str | None) -> str:
    base = urlsplit(settings.generate_backoffice_url("/"))
    if return_to is None or not return_to.startswith(base.path):
        return base.geturl()
    return f"{base.scheme}://{base.netloc}{return_to}"


def get_user_session_token(request: Request) -> str | None:
    token = request.cookies.get(settings.BACKOFFICE_USER_SESSION_COOKIE_KEY, "")
    if token.startswith(USER_SESSION_TOKEN_PREFIX) and token.isascii():
        return token
    return None


async def get_user_session(
    request: Request, session: AsyncSession
) -> BackofficeUserSession | None:
    token = get_user_session_token(request)
    if token is None:
        return None
    return await BackofficeUserSessionRepository.from_session(session).get_active(token)


async def create_user_session(session: AsyncSession, user: BackofficeUser) -> str:
    token, token_hash = generate_token_hash_pair(prefix=USER_SESSION_TOKEN_PREFIX)
    await BackofficeUserSessionRepository.from_session(session).create(
        BackofficeUserSession(
            user=user,
            token_hash=token_hash,
            expires_at=utc_now() + settings.BACKOFFICE_USER_SESSION_TTL,
        ),
        flush=True,
    )
    return token
