from contextlib import AsyncExitStack
from datetime import timedelta
from uuid import UUID

import dramatiq
import logfire
import structlog
from fastapi import Response, WebSocket
from fastapi.requests import HTTPConnection
from fastapi.security.utils import get_authorization_scheme_param
from starlette.types import ASGIApp, Receive, Send
from starlette.types import Scope as ASGIScope

from polar.authz.service import (
    get_accessible_organization,
    get_platform_organization_id,
)
from polar.config import settings
from polar.customer_session.service import (
    CUSTOMER_SESSION_TOKEN_PREFIX,
)
from polar.customer_session.service import (
    customer_session as customer_session_service,
)
from polar.exception_handlers import polar_exception_handler
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.member_session.service import member_session as member_session_service
from polar.models import (
    Agent,
    CustomerSession,
    MemberSession,
    OAuth2Token,
    Organization,
    OrganizationAccessToken,
    PersonalAccessToken,
    Platform,
    User,
    UserSession,
)
from polar.models.member_session import MEMBER_SESSION_TOKEN_PREFIX
from polar.models.payment_recovery_session import PAYMENT_RECOVERY_SESSION_TOKEN_PREFIX
from polar.oauth2.constants import is_access_token_prefix, is_registration_token_prefix
from polar.oauth2.exception_handlers import OAuth2Error, oauth2_error_exception_handler
from polar.oauth2.exceptions import InvalidTokenError
from polar.oauth2.service.oauth2_token import oauth2_token as oauth2_token_service
from polar.organization_access_token.service import (
    TOKEN_PREFIX as ORGANIZATION_ACCESS_TOKEN_PREFIX,
)
from polar.organization_access_token.service import (
    organization_access_token as organization_access_token_service,
)
from polar.personal_access_token.service import (
    TOKEN_PREFIX as PERSONAL_ACCESS_TOKEN_PREFIX,
)
from polar.personal_access_token.service import (
    personal_access_token as personal_access_token_service,
)
from polar.postgres import AsyncSession
from polar.redis import Redis
from polar.sentry import set_sentry_user
from polar.shared_payment_token.repository import PaymentRecoverySessionRepository
from polar.worker import JobQueueManager, enqueue_job

from .exceptions import (
    InvalidRequestedOrganization,
    PolarAuthError,
    RequestedOrganizationNotAccessible,
)
from .models import (
    ORGANIZATION_HEADER,
    Anonymous,
    AuthSubject,
    Subject,
)
from .scope import Scope
from .service import auth as auth_service

log: Logger = structlog.get_logger(__name__)

RECORD_USAGE_INTERVAL = timedelta(minutes=1)


async def _should_record_usage(
    connection: HTTPConnection, actor: str, token_id: UUID
) -> bool:
    if not settings.is_test():
        return True
    redis: Redis = connection.state.redis
    return bool(
        await redis.set(f"{actor}:{token_id}", 1, nx=True, ex=RECORD_USAGE_INTERVAL)
    )


async def get_user_session(
    connection: HTTPConnection, session: AsyncSession
) -> UserSession | None:
    return await auth_service.authenticate(session, connection)


def get_bearer_token(connection: HTTPConnection) -> str | None:
    authorization = connection.headers.get("Authorization")
    scheme, value = get_authorization_scheme_param(authorization)
    if not scheme or not value or scheme.lower() != "bearer":
        return None
    if not value.isascii():
        return None
    return value


async def get_oauth2_token(session: AsyncSession, value: str) -> OAuth2Token | None:
    return await oauth2_token_service.get_by_access_token(session, value)


async def get_personal_access_token(
    connection: HTTPConnection, session: AsyncSession, value: str
) -> PersonalAccessToken | None:
    token = await personal_access_token_service.get_by_token(session, value)

    if token is not None and await _should_record_usage(
        connection, "personal_access_token.record_usage", token.id
    ):
        enqueue_job(
            "personal_access_token.record_usage",
            personal_access_token_id=token.id,
            last_used_at=utc_now().timestamp(),
        )

    return token


async def get_organization_access_token(
    connection: HTTPConnection, session: AsyncSession, value: str
) -> OrganizationAccessToken | None:
    token = await organization_access_token_service.get_by_token(session, value)

    if token is not None and await _should_record_usage(
        connection, "organization_access_token.record_usage", token.id
    ):
        enqueue_job(
            "organization_access_token.record_usage",
            organization_access_token_id=token.id,
            last_used_at=utc_now().timestamp(),
        )

    return token


async def get_customer_session(
    session: AsyncSession, value: str
) -> CustomerSession | None:
    return await customer_session_service.get_by_token(session, value)


async def get_member_session(session: AsyncSession, value: str) -> MemberSession | None:
    return await member_session_service.get_by_token(session, value)


async def get_auth_subject(
    connection: HTTPConnection, session: AsyncSession
) -> AuthSubject[Subject]:
    subject: Platform | User | Organization | Agent
    credential: (
        UserSession | OAuth2Token | PersonalAccessToken | OrganizationAccessToken
    )
    organization_ids: frozenset[UUID] | None = None
    token = get_bearer_token(connection)
    if token is not None and is_registration_token_prefix(token):
        return AuthSubject(Anonymous(), set(), None)

    if token is not None and token.startswith(PAYMENT_RECOVERY_SESSION_TOKEN_PREFIX):
        recovery = await PaymentRecoverySessionRepository.from_session(
            session
        ).get_by_token(token)
        if recovery is None:
            raise InvalidTokenError()
        return AuthSubject(recovery, {Scope.payment_recovery}, None)

    if token is not None and token.startswith(MEMBER_SESSION_TOKEN_PREFIX):
        member_session = await get_member_session(session, token)
        if member_session is None:
            raise InvalidTokenError()
        return AuthSubject(
            member_session.member,
            {Scope.customer_portal_write},
            member_session,
        )

    if token is not None and token.startswith(CUSTOMER_SESSION_TOKEN_PREFIX):
        customer_session = await get_customer_session(session, token)
        if customer_session is None:
            raise InvalidTokenError()
        return AuthSubject(
            customer_session.customer,
            {Scope.customer_portal_write},
            customer_session,
        )

    if token is not None and token.startswith(ORGANIZATION_ACCESS_TOKEN_PREFIX):
        organization_access_token = await get_organization_access_token(
            connection, session, token
        )
        if organization_access_token is None:
            raise InvalidTokenError()
        subject = organization_access_token.organization
        scopes = organization_access_token.scopes
        credential = organization_access_token

    elif token is not None and is_access_token_prefix(token):
        oauth2_token = await get_oauth2_token(session, token)
        if oauth2_token is None:
            raise InvalidTokenError()
        subject = oauth2_token.sub
        scopes = oauth2_token.scopes
        credential = oauth2_token
        organization_ids = oauth2_token.organization_ids

    elif token is not None and token.startswith(PERSONAL_ACCESS_TOKEN_PREFIX):
        personal_access_token = await get_personal_access_token(
            connection, session, token
        )
        if personal_access_token is None:
            raise InvalidTokenError()
        subject = personal_access_token.user
        scopes = personal_access_token.scopes
        credential = personal_access_token
    elif token is not None:
        raise InvalidTokenError()
    else:
        user_session = await get_user_session(connection, session)
        if user_session is None:
            return AuthSubject(Anonymous(), set(), None)
        subject = user_session.user
        scopes = set(user_session.scopes)
        credential = user_session
        organization_ids = (
            frozenset(
                scope.organization_id for scope in user_session.organization_scopes
            )
            or None
        )

    organization_id = get_requested_organization_id(connection)
    if isinstance(organization_id, str):
        if not isinstance(subject, Platform):
            raise InvalidRequestedOrganization(
                "Only a platform credential can address an organization by external ID."
            )
        organization_id = await get_platform_organization_id(
            session, subject.id, organization_id
        )
        if organization_id is None:
            raise RequestedOrganizationNotAccessible()
    if (
        organization_id is not None
        and isinstance(subject, Organization)
        and organization_id != subject.id
    ):
        raise RequestedOrganizationNotAccessible()

    if (
        organization_id is not None
        and isinstance(subject, Agent)
        and organization_id != subject.organization_id
    ):
        raise RequestedOrganizationNotAccessible()

    if organization_id is not None and isinstance(subject, (Platform, User)):
        credential_auth_subject = AuthSubject(
            subject, scopes, credential, organization_ids
        )
        if (
            await get_accessible_organization(
                session, credential_auth_subject, organization_id
            )
            is None
        ):
            raise RequestedOrganizationNotAccessible()
        organization_ids = frozenset({organization_id})

    return AuthSubject(subject, scopes, credential, organization_ids)


EXTERNAL_ID_PREFIX = "external/"


def get_requested_organization_id(connection: HTTPConnection) -> UUID | str | None:
    """The organization ID, or the external ID after an ``external/`` prefix."""
    value = connection.headers.get(ORGANIZATION_HEADER)
    if value is None:
        return None
    if value.startswith(EXTERNAL_ID_PREFIX):
        if external_id := value.removeprefix(EXTERNAL_ID_PREFIX):
            return external_id
    else:
        try:
            return UUID(value)
        except ValueError:
            pass
    raise InvalidRequestedOrganization(
        f"The {ORGANIZATION_HEADER} header must be an organization ID "
        f"or {EXTERNAL_ID_PREFIX}{{external_id}}."
    )


class AuthSubjectMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: ASGIScope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        connection = HTTPConnection(scope)
        session: AsyncSession
        response: Response | None
        auth_subject: AuthSubject[Subject]

        try:
            async with AsyncExitStack() as stack:
                if scope["type"] == "websocket":
                    session = await stack.enter_async_context(
                        connection.state.async_sessionmaker()
                    )
                    await stack.enter_async_context(
                        JobQueueManager.open(
                            dramatiq.get_broker(), connection.state.redis, session
                        )
                    )
                    await stack.enter_async_context(session.begin())
                else:
                    session = connection.state.async_session
                auth_subject = await get_auth_subject(connection, session)
        except OAuth2Error as e:
            response = await oauth2_error_exception_handler(connection, e)
        except PolarAuthError as e:
            response = await polar_exception_handler(connection, e)
        else:
            response = None

        if response is not None:
            if scope["type"] == "websocket":
                return await WebSocket(scope, receive, send).send_denial_response(
                    response
                )
            connection.state.transaction_failed = True
            return await response(scope, receive, send)

        scope["state"]["auth_subject"] = auth_subject

        root_span = scope.get("logfire.span")
        if root_span is not None and isinstance(auth_subject.session, OAuth2Token):
            root_span.set_attribute("oauth2_client_id", auth_subject.session.client_id)

        with logfire.set_baggage(**auth_subject.log_context):
            log.info("Authenticated subject", **auth_subject.log_context)
            set_sentry_user(auth_subject)
            # Other scope types (lifespan, etc.)
            await self.app(scope, receive, send)
