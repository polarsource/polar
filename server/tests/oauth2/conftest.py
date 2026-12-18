"""
🚨 The following fixtures are intended to test OAuth2 features.

It's a bit tricky since we need to handle a synchronous database session.

Bear in mind that there are lot of gotchas, especially if you try to rely on a DB
state that's managed by the async database session.
"""

import os
from collections.abc import Iterator
from typing import Literal, cast

import pytest
from authlib.oauth2.rfc7636 import create_s256_code_challenge

from polar.app import app
from polar.config import settings
from polar.kit.crypto import get_token_hash
from polar.kit.db.postgres import Engine, Session, create_sync_engine
from polar.models import (
    Agent,
    Model,
    OAuth2AuthorizationCode,
    OAuth2AuthorizationCodeOrganization,
    OAuth2Client,
    OAuth2Token,
    OAuth2TokenOrganization,
    Organization,
    Platform,
    User,
)
from polar.oauth2.authorization_server import AuthorizationServer
from polar.oauth2.dependencies import get_authorization_server
from polar.oauth2.sub_type import SubType
from tests.fixtures.database import SaveFixture, get_database_url


@pytest.fixture(scope="package", autouse=True)
def authlib_insecure_transport() -> None:
    os.environ["AUTHLIB_INSECURE_TRANSPORT"] = "true"


@pytest.fixture(scope="package")
def sync_engine(worker_id: str, initialize_test_database: None) -> Iterator[Engine]:
    engine = create_sync_engine(
        dsn=get_database_url(worker_id, driver="psycopg"),
        application_name=f"test_sync_{worker_id}",
        pool_size=settings.DATABASE_POOL_SIZE,
        pool_recycle=settings.DATABASE_POOL_RECYCLE_SECONDS,
    )
    yield engine
    engine.dispose()


@pytest.fixture
def sync_session(sync_engine: Engine) -> Iterator[Session]:
    connection = sync_engine.connect()
    transaction = connection.begin()

    session = Session(bind=connection, expire_on_commit=False)

    yield session

    transaction.rollback()
    connection.close()


@pytest.fixture
def save_fixture(sync_session: Session) -> SaveFixture:
    """
    Override locally save_fixture to use the synchronous session.

    This is necessary because the OAuth2 features rely on the synchronous session.

    🚨 As such, objects won't be present in the async session. Code that works with
    the async session won't be able to see the objects saved by this fixture.

    🧠 You might be tempted to save the object in the async session as well.
    This **won't** work. Underneath, there are two different connections
    and transactions to the database; so you'll end up with conflicts or locks.
    😢 Time lost on this: 4 hours.
    """

    async def _save_fixture(model: Model) -> None:
        sync_session.add(model)
        sync_session.flush()
        sync_session.expunge(model)

    return _save_fixture


@pytest.fixture(autouse=True)
def override_get_authorization_server(sync_session: Session) -> Iterator[None]:
    # Built per request, as in production: the registered grants depend on settings.
    app.dependency_overrides[get_authorization_server] = lambda: (
        AuthorizationServer.build(sync_session)
    )
    yield
    app.dependency_overrides.pop(get_authorization_server)


async def create_oauth2_token(
    save_fixture: SaveFixture,
    *,
    client: OAuth2Client,
    access_token: str,
    refresh_token: str | None,
    scopes: list[str],
    user: User | None = None,
    organization: Organization | None = None,
    agent: Agent | None = None,
    platform: Platform | None = None,
    organizations: list[Organization] | None = None,
    access_token_revoked_at: int | None = None,
    refresh_token_revoked_at: int | None = None,
    issued_at: int | None = None,
    expires_in: int | None = None,
) -> OAuth2Token:
    extra: dict[str, int] = {}
    if issued_at is not None:
        extra["issued_at"] = issued_at
    if expires_in is not None:
        extra["expires_in"] = expires_in

    token = OAuth2Token(
        client_id=client.client_id,
        token_type="bearer",
        access_token=get_token_hash(access_token),
        refresh_token=(
            get_token_hash(refresh_token) if refresh_token is not None else None
        ),
        scope=" ".join(scopes),
        access_token_revoked_at=access_token_revoked_at,
        refresh_token_revoked_at=refresh_token_revoked_at,
        **extra,
    )
    if user is not None:
        token.user_id = user.id
        token.sub_type = SubType.user
    if organization is not None:
        token.organization_id = organization.id
        token.sub_type = SubType.organization
    if agent is not None:
        token.agent_id = agent.id
        token.sub_type = SubType.agent
    if platform is not None:
        token.platform_id = platform.id
        token.sub_type = SubType.platform
    if organizations is not None:
        token.organization_scopes = [
            OAuth2TokenOrganization(organization_id=organization.id)
            for organization in organizations
        ]
    await save_fixture(token)
    return token


async def create_oauth2_authorization_code(
    save_fixture: SaveFixture,
    *,
    client: OAuth2Client,
    code: str,
    scopes: list[str],
    redirect_uri: str,
    user: User | None = None,
    organization: Organization | None = None,
    organizations: list[Organization] | None = None,
    code_verifier: str | None = None,
    code_challenge_method: Literal["plain", "S256"] | None = None,
) -> OAuth2AuthorizationCode:
    authorization_code = OAuth2AuthorizationCode(
        code=get_token_hash(code),
        client_id=client.client_id,
        scope=" ".join(scopes),
        redirect_uri=redirect_uri,
    )
    if organizations is not None:
        authorization_code.organization_scopes = [
            OAuth2AuthorizationCodeOrganization(organization_id=organization.id)
            for organization in organizations
        ]
    if code_challenge_method is not None:
        assert code_verifier is not None, "code_verifier must be provided"
        authorization_code.code_challenge_method = code_challenge_method  # pyright: ignore
        authorization_code.code_challenge = cast(  # pyright: ignore
            str,
            (
                create_s256_code_challenge(code_verifier)
                if code_challenge_method == "S256"
                else code_verifier
            ),
        )
    if user is not None:
        authorization_code.user_id = user.id
        authorization_code.sub_type = SubType.user
    if organization is not None:
        authorization_code.organization_id = organization.id
        authorization_code.sub_type = SubType.organization
    await save_fixture(authorization_code)
    return authorization_code
