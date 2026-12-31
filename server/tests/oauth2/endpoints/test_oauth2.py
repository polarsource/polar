import threading
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import jwt
import pytest
from authlib.oauth2.rfc6749.errors import InvalidScopeError
from authlib.oauth2.rfc7636 import create_s256_code_challenge
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from httpx2 import AsyncClient, Response
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.auth.models import AuthSubject, Subject
from polar.auth.scope import (
    CLAIMED_AGENT_SCOPES,
    DEFAULT_CLIENT_SCOPES,
    READ_ONLY_SCOPES,
    SCOPES_SUPPORTED,
    UNCLAIMED_AGENT_SCOPES,
    WORKLOAD_SCOPES,
    Scope,
    scope_to_set,
)
from polar.auth.service import USER_SESSION_TOKEN_PREFIX
from polar.config import settings
from polar.kit.crypto import generate_token_hash_pair, get_token_hash
from polar.kit.db.postgres import Session
from polar.kit.encryption import EncryptedString
from polar.kit.hash_secrets import HashSecrets
from polar.kit.signer import KMSSigner, get_signer
from polar.kit.utils import utc_now
from polar.models import (
    Agent,
    OAuth2AuthorizationCode,
    OAuth2Client,
    OAuth2Grant,
    OAuth2GrantOrganization,
    OAuth2Token,
    Organization,
    User,
    UserOrganization,
    UserSession,
)
from polar.models.user_organization import OrganizationRole
from polar.models.user_session_organization import UserSessionOrganization
from polar.oauth2.authorization_server import AuthorizationServer
from polar.oauth2.constants import CLI_CLIENT_IDS
from polar.oauth2.service.oauth2_grant import oauth2_grant as oauth2_grant_service
from polar.oauth2.sub_type import SubType
from polar.organization_access_token.schemas import AvailableScope
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_agent

from ..conftest import create_oauth2_authorization_code, create_oauth2_token

SYNCHRONOUS_AUTHORIZATION_SERVER_METHODS = (
    "create_authorization_response",
    "create_endpoint_response",
    "create_token_response",
    "get_consent_grant",
)


@pytest.fixture(autouse=True)
def authorization_server_runs_off_the_event_loop(
    mocker: MockerFixture,
) -> Iterator[None]:
    calling_threads: set[int] = set()

    def record_calling_thread(method: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            calling_threads.add(threading.get_ident())
            return method(*args, **kwargs)

        return wrapper

    for method_name in SYNCHRONOUS_AUTHORIZATION_SERVER_METHODS:
        mocker.patch.object(
            AuthorizationServer,
            method_name,
            autospec=True,
            side_effect=record_calling_thread(
                getattr(AuthorizationServer, method_name)
            ),
        )

    yield

    assert threading.get_ident() not in calling_threads


@pytest.fixture
def oidc_es256_signer(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
) -> KMSSigner:
    rsa_signer = get_signer()
    key = ec.generate_private_key(ec.SECP256R1())
    kms = mocker.patch("polar.kit.signer.boto3.client").return_value
    kms.get_public_key.return_value = {
        "PublicKey": key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    }

    def sign(
        *, KeyId: str, Message: bytes, MessageType: str, SigningAlgorithm: str
    ) -> dict[str, bytes]:
        assert SigningAlgorithm == "ECDSA_SHA_256"
        return {"Signature": key.sign(Message, ec.ECDSA(hashes.SHA256()))}

    kms.sign.side_effect = sign
    es256_signer = KMSSigner("test-oidc-es256")
    mocker.patch("polar.kit.signer._get_configured_signer", return_value=es256_signer)
    mocker.patch("polar.kit.signer._kms_signer", return_value=rsa_signer)
    monkeypatch.setattr(settings, "AWS_JWKS_KMS_PUBLISHED_KEY_IDS", [rsa_signer.kid])
    monkeypatch.setattr(
        settings, "AWS_JWKS_KMS_SIGNING_KEY_IDS", [rsa_signer.kid, es256_signer.kid]
    )
    return es256_signer


@pytest.fixture
async def oauth2_client(save_fixture: SaveFixture, user: User) -> OAuth2Client:
    oauth2_client = OAuth2Client(client_id="polar_ci_123", user=user)
    await oauth2_client.set_client_secret("polar_cs_123")
    await oauth2_client.set_registration_access_token("polar_crt_123")
    oauth2_client.set_client_metadata(
        {
            "client_name": "Test Client",
            "redirect_uris": ["http://127.0.0.1:8000/docs/oauth2-redirect"],
            "token_endpoint_auth_method": "client_secret_post",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "scope": "openid profile email",
            "default_sub_type": "organization",
        }
    )
    await save_fixture(oauth2_client)
    return oauth2_client


@pytest.fixture
async def public_oauth2_client(save_fixture: SaveFixture, user: User) -> OAuth2Client:
    oauth2_client = OAuth2Client(client_id="polar_ci_public", user=user)
    await oauth2_client.set_client_secret("polar_cs_123")
    await oauth2_client.set_registration_access_token("polar_crt_123")
    oauth2_client.set_client_metadata(
        {
            "client_name": "Test Client",
            "redirect_uris": ["http://127.0.0.1:8000/docs/oauth2-redirect"],
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "scope": "openid profile email",
            "default_sub_type": "organization",
        }
    )
    await save_fixture(oauth2_client)
    return oauth2_client


@pytest.fixture
async def first_party_oauth2_client(
    save_fixture: SaveFixture, user: User
) -> OAuth2Client:
    oauth2_client = OAuth2Client(client_id="polar_ci_123", first_party=True, user=user)
    await oauth2_client.set_client_secret("polar_cs_123")
    await oauth2_client.set_registration_access_token("polar_crt_123")
    oauth2_client.set_client_metadata(
        {
            "client_name": "Test Client",
            "redirect_uris": ["http://127.0.0.1:8000/docs/oauth2-redirect"],
            "token_endpoint_auth_method": "client_secret_post",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "scope": "openid profile email",
            "default_sub_type": "user",
        }
    )
    await save_fixture(oauth2_client)
    return oauth2_client


@pytest.fixture
async def web_grant_oauth2_client(
    save_fixture: SaveFixture, user: User
) -> OAuth2Client:
    oauth2_client = OAuth2Client(client_id="polar_ci_123", user=user)
    await oauth2_client.set_client_secret("polar_cs_123")
    await oauth2_client.set_registration_access_token("polar_crt_123")
    oauth2_client.set_client_metadata(
        {
            "client_name": "Test Client",
            "redirect_uris": ["http://127.0.0.1:8000/docs/oauth2-redirect"],
            "token_endpoint_auth_method": "client_secret_post",
            "grant_types": ["web"],
            "response_types": [],
            "scope": "openid profile email",
        }
    )
    await save_fixture(oauth2_client)
    return oauth2_client


async def create_oauth2_grant(
    save_fixture: SaveFixture,
    *,
    client: OAuth2Client,
    scopes: list[str],
    user: User | None = None,
    organization: Organization | None = None,
    organizations: list[Organization] | None = None,
) -> OAuth2Grant:
    oauth2_grant = OAuth2Grant(
        client_id=client.client_id,
        user_id=user.id if user is not None else None,
        organization_id=organization.id if organization is not None else None,
        scope=" ".join(scopes),
        organization_scopes=[
            OAuth2GrantOrganization(organization_id=organization.id)
            for organization in organizations or []
        ],
    )
    await save_fixture(oauth2_grant)
    return oauth2_grant


@pytest.mark.anyio
class TestOAuth2Register:
    @pytest.mark.parametrize(
        "redirect_uri",
        [
            "http://example.com",
            "http://192.0.2.1/callback",
            "foobar",
            f"http://{'a' * 54773}slocalhost/callback",
            "http://localhost.evil/callback",
            "http://localhostevil/callback",
            "http://localhost./callback",
        ],
    )
    @pytest.mark.auth
    async def test_invalid_redirect_uri(
        self, redirect_uri: str, client: AsyncClient
    ) -> None:
        response = await client.post(
            "/v1/oauth2/register",
            json={"client_name": "Test Client", "redirect_uris": [redirect_uri]},
        )

        assert response.status_code == 422

    @pytest.mark.auth(
        AuthSubjectFixture(subject="anonymous"),
        AuthSubjectFixture(subject="user"),
    )
    @pytest.mark.parametrize(
        "redirect_uri",
        [
            "https://example.com",
            "http://localhost:8000/callback",
            "http://foo.localhost:8000/callback",
            "http://127.0.0.1:8000/callback",
        ],
    )
    async def test_valid(self, redirect_uri: str, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/oauth2/register",
            json={
                "client_name": "Test Client",
                "redirect_uris": [redirect_uri],
                "scope": "openid email",
            },
        )

        assert response.status_code == 201
        json = response.json()

        assert "registration_access_token" in json
        assert json["token_endpoint_auth_method"] == "client_secret_post"
        assert json["id_token_signed_response_alg"] == "RS256"
        assert json["scope"] == "openid email"
        for value in json.values():
            assert value is not None

    @pytest.mark.auth
    async def test_default_scope_excludes_catalogs_write(
        self, client: AsyncClient
    ) -> None:
        response = await client.post(
            "/v1/oauth2/register",
            json={
                "client_name": "Test Client",
                "redirect_uris": ["https://example.com/callback"],
            },
        )

        assert response.status_code == 201
        scopes = response.json()["scope"].split()
        assert Scope.products_write in scopes
        assert Scope.catalogs_read in scopes
        assert Scope.catalogs_write not in scopes

    async def test_identity_token_scope_rejected(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/oauth2/register",
            json={
                "client_name": "Test Client",
                "redirect_uris": ["https://example.com/callback"],
                "scope": "openid identity_tokens:write",
            },
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_client_metadata"

    @pytest.mark.parametrize("algorithm", ["ES256", "PS256"])
    async def test_unavailable_id_token_algorithm(
        self, client: AsyncClient, algorithm: str
    ) -> None:
        response = await client.post(
            "/v1/oauth2/register",
            json={
                "client_name": "Test Client",
                "redirect_uris": ["https://example.com/callback"],
                "id_token_signed_response_alg": algorithm,
            },
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_client_metadata"

    @pytest.mark.usefixtures("oidc_es256_signer")
    async def test_register_and_update_id_token_algorithm(
        self, client: AsyncClient
    ) -> None:
        configuration = {
            "client_name": "Test Client",
            "redirect_uris": ["https://example.com/callback"],
        }
        response = await client.post(
            "/v1/oauth2/register",
            json={**configuration, "id_token_signed_response_alg": "ES256"},
        )
        assert response.status_code == 201
        registration = response.json()
        assert registration["id_token_signed_response_alg"] == "ES256"

        response = await client.put(
            registration["registration_client_uri"],
            headers={
                "Authorization": f"Bearer {registration['registration_access_token']}"
            },
            json={**configuration, "client_id": registration["client_id"]},
        )
        assert response.status_code == 200
        assert response.json()["id_token_signed_response_alg"] == "RS256"

    @pytest.mark.auth(AuthSubjectFixture(subject="user"))
    async def test_valid_public_client(self, client: AsyncClient) -> None:
        """Test that public clients (token_endpoint_auth_method='none') don't receive client_secret."""
        response = await client.post(
            "/v1/oauth2/register",
            json={
                "client_name": "Test Public Client",
                "redirect_uris": ["https://example.com/callback"],
                "token_endpoint_auth_method": "none",
                "scope": "openid email",
            },
        )

        assert response.status_code == 201
        json = response.json()

        # Verify the client was registered as public
        assert json["token_endpoint_auth_method"] == "none"

        # Temporary workaround: client_secret should NOT be in the response
        assert "client_secret" not in json
        assert "client_secret_expires_at" not in json

        # Other fields should still be present
        assert "client_id" in json
        assert "registration_access_token" in json
        assert json["scope"] == "openid email"

    @pytest.mark.auth(AuthSubjectFixture(subject="user"))
    async def test_writes_hashed_and_encrypted_secrets(
        self, client: AsyncClient, sync_session: Session
    ) -> None:
        response = await client.post(
            "/v1/oauth2/register",
            json={
                "client_name": "Test Client",
                "redirect_uris": ["https://example.com/callback"],
            },
        )

        assert response.status_code == 201
        data = response.json()

        oauth2_client = (
            sync_session.execute(
                select(OAuth2Client).where(OAuth2Client.client_id == data["client_id"])
            )
            .unique()
            .scalar_one()
        )

        assert oauth2_client.client_secret_hash == OAuth2Client.hash_secret(
            data["client_secret"]
        )
        assert oauth2_client.registration_access_token_hash == OAuth2Client.hash_secret(
            data["registration_access_token"]
        )
        assert isinstance(oauth2_client.client_secret_encrypted, EncryptedString)
        assert isinstance(
            oauth2_client.registration_access_token_encrypted, EncryptedString
        )
        assert (
            await oauth2_client.client_secret_encrypted.decrypt(
                id=str(oauth2_client.id)
            )
            == data["client_secret"]
        )
        assert (
            await oauth2_client.registration_access_token_encrypted.decrypt(
                id=str(oauth2_client.id)
            )
            == data["registration_access_token"]
        )


@pytest.mark.anyio
class TestOAuth2ConfigureGet:
    async def test_unauthenticated(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        response = await client.get(f"/v1/oauth2/register/{oauth2_client.client_id}")

        assert response.status_code == 401
        assert response.headers["www-authenticate"].startswith("Bearer")

    async def test_token_not_existing_client(self, client: AsyncClient) -> None:
        response = await client.get(
            "/v1/oauth2/register/INVALID_CLIENT_ID",
            headers={"Authorization": "Bearer REGISTRATION_ACCESS_TOKEN"},
        )

        assert response.status_code == 401

    async def test_token_invalid_token(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        response = await client.get(
            f"/v1/oauth2/register/{oauth2_client.client_id}",
            headers={"Authorization": "Bearer INVALID_REGISTRATION_ACCESS_TOKEN"},
        )

        assert response.status_code == 401

    async def test_token_valid(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        response = await client.get(
            f"/v1/oauth2/register/{oauth2_client.client_id}",
            headers={"Authorization": f"Bearer {'polar_crt_123'}"},
        )

        assert response.status_code == 200
        json = response.json()
        assert json["client_id"] == oauth2_client.client_id
        assert json["id_token_signed_response_alg"] == "RS256"
        for value in json.values():
            assert value is not None

    @pytest.mark.auth(AuthSubjectFixture(subject="user_second"))
    async def test_user_not_owner(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        response = await client.get(f"/v1/oauth2/register/{oauth2_client.client_id}")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_valid(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        response = await client.get(f"/v1/oauth2/register/{oauth2_client.client_id}")

        assert response.status_code == 200
        json = response.json()
        assert json["client_id"] == oauth2_client.client_id
        for value in json.values():
            assert value is not None

    async def test_public_client_no_secret(
        self, client: AsyncClient, public_oauth2_client: OAuth2Client
    ) -> None:
        """Test that public clients don't receive client_secret when retrieving config."""
        response = await client.get(
            f"/v1/oauth2/register/{public_oauth2_client.client_id}",
            headers={"Authorization": f"Bearer {'polar_crt_123'}"},
        )

        assert response.status_code == 200
        json = response.json()

        # Verify the client is public
        assert json["token_endpoint_auth_method"] == "none"

        # Temporary workaround: client_secret should NOT be in the response
        assert "client_secret" not in json
        assert "client_secret_expires_at" not in json

        # Other fields should still be present
        assert json["client_id"] == public_oauth2_client.client_id
        assert "registration_access_token" in json


@pytest.mark.anyio
class TestOAuth2ConfigurePut:
    @pytest.mark.auth
    async def test_identity_token_scope_rejected(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        response = await client.put(
            f"/v1/oauth2/register/{oauth2_client.client_id}",
            json={
                "client_id": oauth2_client.client_id,
                "client_name": "Test Client",
                "redirect_uris": ["https://example.com/callback"],
                "scope": "openid identity_tokens:write",
            },
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_client_metadata"

    async def test_token_valid(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        response = await client.put(
            f"/v1/oauth2/register/{oauth2_client.client_id}",
            headers={"Authorization": f"Bearer {'polar_crt_123'}"},
            json={
                "client_id": oauth2_client.client_id,
                "client_name": "Test Client Updated",
                "redirect_uris": ["https://example.com/callback"],
            },
        )

        assert response.status_code == 200
        json = response.json()
        assert json["client_id"] == oauth2_client.client_id
        assert json["client_name"] == "Test Client Updated"
        assert json["redirect_uris"] == ["https://example.com/callback"]
        for value in json.values():
            assert value is not None

    @pytest.mark.auth
    async def test_user_valid(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        response = await client.put(
            f"/v1/oauth2/register/{oauth2_client.client_id}",
            json={
                "client_id": oauth2_client.client_id,
                "client_name": "Test Client Updated",
                "redirect_uris": ["https://example.com/callback"],
            },
        )

        assert response.status_code == 200
        json = response.json()
        assert json["client_id"] == oauth2_client.client_id
        assert json["client_name"] == "Test Client Updated"
        assert json["redirect_uris"] == ["https://example.com/callback"]
        for value in json.values():
            assert value is not None


@pytest.mark.anyio
class TestOAuth2ConfigureDelete:
    async def test_token_valid(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        response = await client.delete(
            f"/v1/oauth2/register/{oauth2_client.client_id}",
            headers={"Authorization": f"Bearer {'polar_crt_123'}"},
        )

        assert response.status_code == 204

    @pytest.mark.auth
    async def test_user_valid(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        response = await client.delete(f"/v1/oauth2/register/{oauth2_client.client_id}")

        assert response.status_code == 204

    async def test_revokes_client_tokens(
        self,
        client: AsyncClient,
        oauth2_client: OAuth2Client,
        user: User,
        save_fixture: SaveFixture,
        sync_session: Session,
    ) -> None:
        other_client = OAuth2Client(client_id="polar_ci_other", user_id=user.id)
        other_client.set_client_metadata(oauth2_client.client_metadata)
        await save_fixture(other_client)
        tokens = [
            await create_oauth2_token(
                save_fixture,
                client=token_client,
                access_token=f"polar_at_{index}",
                refresh_token=f"polar_rt_{index}",
                scopes=["openid"],
                user=user,
            )
            for index, token_client in enumerate(
                (oauth2_client, oauth2_client, other_client)
            )
        ]

        response = await client.delete(
            f"/v1/oauth2/register/{oauth2_client.client_id}",
            headers={"Authorization": "Bearer polar_crt_123"},
        )

        assert response.status_code == 204
        for token in tokens[:2]:
            saved_token = sync_session.get(OAuth2Token, token.id)
            assert saved_token is not None
            assert saved_token.access_token_revoked_at > 0
            assert saved_token.refresh_token_revoked_at > 0
        other_token = sync_session.get(OAuth2Token, tokens[2].id)
        assert other_token is not None
        assert other_token.access_token_revoked_at == 0
        assert other_token.refresh_token_revoked_at == 0


@pytest.mark.parametrize("value", ["platform:webhooks:read", "platform:webhooks:write"])
def test_platform_webhook_scope_is_reserved_for_platforms(
    sync_session: Session, value: str
) -> None:
    scope = Scope(value)
    assert scope not in READ_ONLY_SCOPES
    assert scope_to_set(value) == {scope}
    assert scope not in DEFAULT_CLIENT_SCOPES
    assert scope not in CLAIMED_AGENT_SCOPES
    assert scope not in UNCLAIMED_AGENT_SCOPES
    assert scope not in WORKLOAD_SCOPES
    assert scope not in SCOPES_SUPPORTED
    assert value not in AvailableScope
    with pytest.raises(InvalidScopeError):
        AuthorizationServer.build(sync_session).validate_requested_scope(value)


def test_identity_token_scope_is_reserved() -> None:
    scope = Scope.identity_tokens_write
    assert scope_to_set("identity_tokens:write") == {scope}
    assert scope not in DEFAULT_CLIENT_SCOPES
    assert scope not in CLAIMED_AGENT_SCOPES
    assert scope not in SCOPES_SUPPORTED
    assert scope.value not in AvailableScope


async def submit_consent(
    client: AsyncClient, *, params: dict[str, str], data: dict[str, Any]
) -> Response:
    pending = await client.get("/v1/oauth2/authorize", params=params)
    assert pending.status_code == 200
    return await client.post(
        "/v1/oauth2/consent",
        params=params,
        data={**data, "authorization_request": pending.headers["Polar-Consent"]},
    )


@pytest.mark.anyio
class TestOAuth2Authorize:
    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("prompt", "age", "elapsed", "expected"),
        [
            ("login", None, 0, 401),
            ("select_account", None, 0, 401),
            (None, 0, 0, 401),
            (None, 60, 30, 303),
            (None, 60, 120, 401),
            ("none", 60, 120, 303),
            ("none", 60, None, 303),
            ("none", 0, 0, 303),
        ],
    )
    async def test_login_requirements(
        self,
        client: AsyncClient,
        auth_subject: AuthSubject[User],
        first_party_oauth2_client: OAuth2Client,
        prompt: str | None,
        age: int | None,
        elapsed: int | None,
        expected: int,
    ) -> None:
        assert isinstance(auth_subject.session, UserSession)
        auth_subject.session.authenticated_at = (
            utc_now() - timedelta(seconds=elapsed) if elapsed is not None else None
        )
        params = {
            "client_id": first_party_oauth2_client.client_id,
            "redirect_uri": first_party_oauth2_client.redirect_uris[0],
            "response_type": "code",
            "scope": "openid",
            "state": "login",
        }
        if prompt:
            params["prompt"] = prompt
        if age is not None:
            params["max_age"] = str(age)
        result = await client.get("/v1/oauth2/authorize", params=params)
        assert result.status_code == expected
        if expected == 303:
            query = parse_qs(urlparse(result.headers["location"]).query)
            assert query["state"] == ["login"]
            assert query["iss"] == [settings.BASE_URL]
            if prompt == "none":
                assert query["error"] == ["login_required"]
                assert "code" not in query
            else:
                assert "code" in query

    @pytest.mark.auth
    async def test_code_expires_from_issuance(
        self,
        client: AsyncClient,
        auth_subject: AuthSubject[User],
        first_party_oauth2_client: OAuth2Client,
        sync_session: Session,
    ) -> None:
        assert isinstance(auth_subject.session, UserSession)
        login = utc_now() - timedelta(hours=2)
        auth_subject.session.authenticated_at = login
        params = {
            "client_id": first_party_oauth2_client.client_id,
            "redirect_uri": first_party_oauth2_client.redirect_uris[0],
            "response_type": "code",
            "scope": "openid",
        }
        result = await client.get("/v1/oauth2/authorize", params=params)
        code = parse_qs(urlparse(result.headers["location"]).query)["code"][0]
        saved = sync_session.scalars(select(OAuth2AuthorizationCode)).unique().one()
        assert saved.auth_time == int(login.timestamp())
        assert not saved.is_expired()
        saved.issued_at -= 301
        sync_session.flush()
        expired = await client.post(
            "/v1/oauth2/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": params["client_id"],
                "client_secret": "polar_cs_123",
                "redirect_uri": params["redirect_uri"],
            },
        )
        assert expired.json()["error"] == "invalid_grant"

    @pytest.mark.auth
    @pytest.mark.parametrize("prompt", ["login", "select_account", "login consent"])
    async def test_resume_after_login(
        self,
        client: AsyncClient,
        auth_subject: AuthSubject[User],
        oauth2_client: OAuth2Client,
        prompt: str,
        sync_session: Session,
    ) -> None:
        params = {
            "client_id": oauth2_client.client_id,
            "redirect_uri": oauth2_client.redirect_uris[0],
            "response_type": "code",
            "scope": "openid",
            "sub_type": "user",
            "prompt": prompt,
            "nonce": "nonce",
        }
        for browser in ("tab-one", "tab-two"):
            start = await client.get(
                "/v1/oauth2/authorize",
                params=params,
                headers={"Polar-Login-Start": browser},
            )
            assert start.status_code == 401

        auth_subject.session = UserSession(
            id=uuid4(),
            user=auth_subject.subject,
            authenticated_at=utc_now(),
            amr=["otp"],
        )
        headers = {"Polar-Login-Resume": "tab-one"}
        changed = await client.get(
            "/v1/oauth2/authorize",
            params={**params, "scope": "openid email"},
            headers=headers,
        )
        assert changed.status_code == 400
        first = await client.get("/v1/oauth2/authorize", params=params, headers=headers)
        assert first.status_code == 200
        assert (
            await client.get("/v1/oauth2/authorize", params=params, headers=headers)
        ).status_code == 400
        second = await client.get(
            "/v1/oauth2/authorize",
            params=params,
            headers={"Polar-Login-Resume": "tab-two"},
        )
        assert second.status_code == 200
        assert first.headers["Polar-Consent"] != second.headers["Polar-Consent"]
        form = {
            "action": "allow",
            "authorization_request": first.headers["Polar-Consent"],
        }
        session_id = auth_subject.session.id
        auth_subject.session.id = uuid4()
        wrong_session = await client.post(
            "/v1/oauth2/consent", params=params, data=form
        )
        assert wrong_session.status_code == 400
        auth_subject.session.id = session_id
        approved = await client.post("/v1/oauth2/consent", params=params, data=form)
        assert approved.status_code == 303
        code = parse_qs(urlparse(approved.headers["location"]).query)["code"][0]
        saved = sync_session.scalars(select(OAuth2AuthorizationCode)).unique().one()
        assert auth_subject.session.authenticated_at is not None
        assert saved.auth_time == int(auth_subject.session.authenticated_at.timestamp())
        assert saved.amr == "otp"
        assert (
            await client.post("/v1/oauth2/consent", params=params, data=form)
        ).status_code == 400
        exchange = {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": oauth2_client.client_id,
            "client_secret": "polar_cs_123",
            "redirect_uri": params["redirect_uri"],
        }
        token = await client.post("/v1/oauth2/token", data=exchange)
        replay = await client.post("/v1/oauth2/token", data=exchange)
        assert replay.json()["error"] == "invalid_grant"
        id_token = token.json()["id_token"]
        jwks = await client.get("/.well-known/jwks.json")
        key = jwt.PyJWKSet.from_dict(jwks.json())[
            jwt.get_unverified_header(id_token)["kid"]
        ]
        claims = jwt.decode(
            id_token, key.key, algorithms=["RS256"], audience=oauth2_client.client_id
        )
        assert claims["nonce"] == "nonce"
        assert claims["auth_time"] == saved.auth_time
        assert claims["amr"] == ["otp"]
        assert "acr" not in claims

    @pytest.mark.auth
    @pytest.mark.parametrize(
        "client_scope", ["user:read", "user:read identity_tokens:write"]
    )
    async def test_cli_identity_token_scope(
        self,
        client: AsyncClient,
        cli_issuer: str,
        save_fixture: SaveFixture,
        client_scope: str,
    ) -> None:
        client_id = CLI_CLIENT_IDS[cli_issuer]
        oauth_client = OAuth2Client(client_id=client_id)
        redirect_uri = "http://127.0.0.1:3333/oauth/callback"
        oauth_client.set_client_metadata(
            {
                "redirect_uris": [redirect_uri],
                "token_endpoint_auth_method": "none",
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
                "scope": client_scope,
            }
        )
        await save_fixture(oauth_client)
        verifier = "A" * 43
        response = await submit_consent(
            client,
            params={
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": "user:read identity_tokens:write",
                "code_challenge": create_s256_code_challenge(verifier),
                "code_challenge_method": "S256",
            },
            data={"action": "allow"},
        )
        query = parse_qs(urlparse(response.headers["location"]).query)
        response = await client.post(
            "/v1/oauth2/token",
            data={
                "grant_type": "authorization_code",
                "code": query["code"][0],
                "client_id": client_id,
                "code_verifier": verifier,
                "redirect_uri": redirect_uri,
            },
        )
        assert response.json()["scope"] == client_scope
        refresh = {
            "client_id": client_id,
            "grant_type": "refresh_token",
            "refresh_token": response.json()["refresh_token"],
        }
        response = await client.post("/v1/oauth2/token", data=refresh)
        assert response.json()["scope"] == client_scope
        refresh["refresh_token"] = response.json()["refresh_token"]
        response = await client.post(
            "/v1/oauth2/token", data={**refresh, "scope": "user:read"}
        )
        assert response.json()["scope"] == "user:read"
        refresh["refresh_token"] = response.json()["refresh_token"]
        response = await client.post(
            "/v1/oauth2/token", data={**refresh, "scope": "identity_tokens:write"}
        )
        assert response.json()["error"] == "invalid_scope"

    async def test_unauthenticated(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
        }
        response = await client.get("/v1/oauth2/authorize", params=params)

        assert response.status_code == 401

    async def test_anonymous_login_continuation(
        self,
        client: AsyncClient,
        auth_subject: AuthSubject[Subject],
        user: User,
        oauth2_client: OAuth2Client,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        params = {
            "client_id": oauth2_client.client_id,
            "redirect_uri": oauth2_client.redirect_uris[0],
            "response_type": "code",
            "scope": "openid",
            "max_age": "0",
        }
        for browser in ("expired", "active"):
            monkeypatch.setattr(
                "polar.oauth2.authorization_session.REQUEST_TTL",
                0 if browser == "expired" else 600,
            )
            result = await client.get(
                "/v1/oauth2/authorize",
                params=params,
                headers={"Polar-Login-Start": browser},
            )
            assert result.status_code == 401
        auth_subject.subject = user
        auth_subject.session = UserSession(
            id=uuid4(), user=user, authenticated_at=utc_now()
        )
        for browser, status in (("expired", 400), ("active", 200)):
            result = await client.get(
                "/v1/oauth2/authorize",
                params=params,
                headers={"Polar-Login-Resume": browser},
            )
            assert result.status_code == status

    async def test_unauthenticated_prompt_none(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "prompt": "none",
        }
        response = await client.get("/v1/oauth2/authorize", params=params)

        assert response.status_code == 303
        location = response.headers["location"]
        assert "error=login_required" in location

    @pytest.mark.auth
    @pytest.mark.parametrize("sub_type", ["foo", "agent"])
    async def test_authenticated_invalid_sub_type(
        self, sub_type: str, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "sub_type": sub_type,
        }
        response = await client.get("/v1/oauth2/authorize", params=params)

        assert response.status_code == 400

    @pytest.mark.auth
    @pytest.mark.parametrize("input_sub_type", [None, "user", "organization"])
    async def test_authenticated(
        self,
        input_sub_type: str | None,
        client: AsyncClient,
        oauth2_client: OAuth2Client,
    ) -> None:
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
        }
        if input_sub_type is not None:
            params["sub_type"] = input_sub_type
        response = await client.get("/v1/oauth2/authorize", params=params)

        assert response.status_code == 200

        json = response.json()
        assert json["client"]["client_id"] == oauth2_client.client_id
        assert set(json["scopes"]) == {"openid", "profile", "email"}
        # The OAuth server only issues user tokens now, regardless of sub_type.
        assert json["sub_type"] == "user"
        # Org mode resolves from the param OR the client's default_sub_type
        # (here "organization"), and is surfaced so the consent UI can force a
        # single-org selection.
        assert json["requires_single_organization"] is (input_sub_type != "user")

    @pytest.mark.auth
    async def test_dynamically_registered_client_defaults_to_user(
        self, client: AsyncClient
    ) -> None:
        """`default_sub_type` is not an RFC 7591 registered claim, so it's
        stripped from the metadata of dynamically-registered clients. The
        authorize flow must then fall back to a user-scoped grant instead of
        forcing organization selection."""
        register_response = await client.post(
            "/v1/oauth2/register",
            json={
                "client_name": "Test DCR Client",
                "redirect_uris": ["https://example.com/callback"],
                "scope": "openid profile email",
            },
        )
        assert register_response.status_code == 201
        client_id = register_response.json()["client_id"]

        params = {
            "client_id": client_id,
            "response_type": "code",
            "redirect_uri": "https://example.com/callback",
            "scope": "openid profile email",
        }
        response = await client.get("/v1/oauth2/authorize", params=params)

        assert response.status_code == 200
        assert response.json()["sub_type"] == "user"

    @pytest.mark.auth
    async def test_authenticated_prompt_login(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "prompt": "login",
        }
        response = await client.get("/v1/oauth2/authorize", params=params)

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_no_scope(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
        }
        response = await client.get("/v1/oauth2/authorize", params=params)

        assert response.status_code == 200

        json = response.json()
        assert json["client"]["client_id"] == oauth2_client.client_id
        assert set(json["scopes"]) == set(oauth2_client.scope.split(" "))

    @pytest.mark.auth
    @pytest.mark.parametrize("prompt", [None, "none", "consent"])
    async def test_no_scope_first_party_client(
        self,
        prompt: str | None,
        client: AsyncClient,
        first_party_oauth2_client: OAuth2Client,
    ) -> None:
        params = {
            "client_id": first_party_oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
        }
        if prompt is not None:
            params["prompt"] = prompt
        response = await client.get("/v1/oauth2/authorize", params=params)

        assert response.status_code == 303
        location = response.headers["location"]
        assert location.startswith(params["redirect_uri"])
        assert "code=" in location
        assert parse_qs(urlparse(location).query)["iss"] == [settings.BASE_URL]

    @pytest.mark.auth
    async def test_new_scope(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        oauth2_client: OAuth2Client,
    ) -> None:
        await create_oauth2_grant(
            save_fixture,
            client=oauth2_client,
            user=user,
            scopes=["openid", "profile"],
        )
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
        }
        response = await client.get("/v1/oauth2/authorize", params=params)

        assert response.status_code == 200

        json = response.json()
        assert json["client"]["client_id"] == oauth2_client.client_id
        assert set(json["scopes"]) == {"openid", "profile", "email"}

    @pytest.mark.auth
    async def test_requested_scope_outside_client_scope(
        self,
        client: AsyncClient,
        user: User,
        oauth2_client: OAuth2Client,
        sync_session: Session,
    ) -> None:
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email user:read",
            "sub_type": "user",
        }
        response = await client.get("/v1/oauth2/authorize", params=params)

        assert response.status_code == 200
        assert set(response.json()["scopes"]) == {"openid", "profile", "email"}

        consent = await client.post(
            "/v1/oauth2/consent",
            params=params,
            data={
                "action": "allow",
                "authorization_request": response.headers["Polar-Consent"],
            },
        )
        assert consent.status_code == 303
        code = parse_qs(urlparse(consent.headers["location"]).query)["code"][0]

        grant = oauth2_grant_service.get_by_sub_and_client_id(
            sync_session,
            sub_type=SubType.user,
            sub_id=user.id,
            client_id=oauth2_client.client_id,
        )
        assert grant is not None
        assert grant.scope == "openid profile email"

        authorization_code = (
            sync_session.execute(
                select(OAuth2AuthorizationCode).where(
                    OAuth2AuthorizationCode.code == get_token_hash(code)
                )
            )
            .unique()
            .scalar_one()
        )
        assert authorization_code.scope == "openid profile email"
        assert authorization_code.auth_time is None
        assert not authorization_code.is_expired()

        token_response = await client.post(
            "/v1/oauth2/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": oauth2_client.client_id,
                "client_secret": "polar_cs_123",
                "redirect_uri": params["redirect_uri"],
            },
        )
        assert token_response.status_code == 200
        assert token_response.json()["scope"] == "openid profile email"

    @pytest.mark.auth
    @pytest.mark.parametrize("prompt", [None, "none", "consent"])
    async def test_requested_scope_entirely_outside_client_scope(
        self,
        prompt: str | None,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        oauth2_client: OAuth2Client,
        sync_session: Session,
    ) -> None:
        await create_oauth2_grant(
            save_fixture,
            client=oauth2_client,
            user=user,
            scopes=["openid", "profile"],
        )
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "user:read",
            "sub_type": "user",
            "state": "xyz123",
        }
        if prompt is not None:
            params["prompt"] = prompt
        response = await client.get("/v1/oauth2/authorize", params=params)

        assert response.status_code == 303
        query = parse_qs(urlparse(response.headers["location"]).query)
        assert query["error"] == ["invalid_scope"]
        assert query["state"] == ["xyz123"]
        assert "code" not in query

        consent = await client.post(
            "/v1/oauth2/consent", params=params, data={"action": "allow"}
        )
        assert consent.status_code == 303
        query = parse_qs(urlparse(consent.headers["location"]).query)
        assert query["error"] == ["invalid_scope"]
        assert "code" not in query

        grant = oauth2_grant_service.get_by_sub_and_client_id(
            sync_session,
            sub_type=SubType.user,
            sub_id=user.id,
            client_id=oauth2_client.client_id,
        )
        assert grant is not None
        assert set(grant.scopes) == {"openid", "profile"}

    @pytest.mark.auth
    @pytest.mark.parametrize("prompt", [None, "none", "consent"])
    async def test_new_scope_first_party_client(
        self,
        prompt: str | None,
        sync_session: Session,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        first_party_oauth2_client: OAuth2Client,
    ) -> None:
        grant = await create_oauth2_grant(
            save_fixture,
            client=first_party_oauth2_client,
            user=user,
            scopes=["openid", "profile"],
        )
        params = {
            "client_id": first_party_oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
        }
        if prompt is not None:
            params["prompt"] = prompt
        response = await client.get("/v1/oauth2/authorize", params=params)

        assert response.status_code == 303
        location = response.headers["location"]
        assert location.startswith(params["redirect_uri"])
        assert "code=" in location

        updated_grant = sync_session.get(OAuth2Grant, grant.id)
        assert updated_grant is not None
        assert set(updated_grant.scopes) == set(
            first_party_oauth2_client.scope.split(" ")
        )

    @pytest.mark.auth
    @pytest.mark.parametrize("scope", ["openid", "openid profile email"])
    async def test_granted(
        self,
        scope: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        oauth2_client: OAuth2Client,
    ) -> None:
        await create_oauth2_grant(
            save_fixture,
            client=oauth2_client,
            user=user,
            scopes=["openid", "profile", "email"],
        )
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": scope,
            "sub_type": "user",
        }
        response = await client.get("/v1/oauth2/authorize", params=params)

        assert response.status_code == 303
        location = response.headers["location"]
        assert location.startswith(params["redirect_uri"])
        assert "code=" in location

    @pytest.mark.auth
    @pytest.mark.parametrize("prompt", [None, "none"])
    @pytest.mark.parametrize("organization_count", [0, 1, 2])
    async def test_granted_restores_organization_selection(
        self,
        prompt: str | None,
        organization_count: int,
        client: AsyncClient,
        user: User,
        organization: Organization,
        organization_second: Organization,
        oauth2_client: OAuth2Client,
        save_fixture: SaveFixture,
        sync_session: Session,
    ) -> None:
        organizations = [organization, organization_second]
        for org in organizations:
            await save_fixture(
                UserOrganization(
                    user=user, organization=org, role=OrganizationRole.member
                )
            )
        selected_ids = {org.id for org in organizations[:organization_count]}
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "sub_type": "user",
        }
        consent = await submit_consent(
            client,
            params=params,
            data={
                "action": "allow",
                "organizations": [
                    str(organization_id) for organization_id in selected_ids
                ],
            },
        )
        assert consent.status_code == 303
        assert "code=" in consent.headers["location"]

        saved_grant = oauth2_grant_service.get_by_sub_and_client_id(
            sync_session,
            sub_type=SubType.user,
            sub_id=user.id,
            client_id=oauth2_client.client_id,
        )
        assert saved_grant is not None
        assert {
            scope.organization_id for scope in saved_grant.organization_scopes
        } == selected_ids
        consent_timestamps = (saved_grant.created_at, saved_grant.modified_at)

        params["scope"] = "openid profile"
        if prompt is not None:
            params["prompt"] = prompt
        response = await client.request(
            "GET",
            "/v1/oauth2/authorize",
            params=params,
            data={"organizations": str(organization_second.id)},
        )
        assert response.status_code == 303
        code = parse_qs(urlparse(response.headers["location"]).query)["code"][0]
        authorization_code = (
            sync_session.scalars(
                select(OAuth2AuthorizationCode).where(
                    OAuth2AuthorizationCode.code == get_token_hash(code)
                )
            )
            .unique()
            .one()
        )
        assert {
            scope.organization_id for scope in authorization_code.organization_scopes
        } == selected_ids
        assert authorization_code.scope == "openid profile"

        token_response = await client.post(
            "/v1/oauth2/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": oauth2_client.client_id,
                "client_secret": "polar_cs_123",
                "redirect_uri": params["redirect_uri"],
            },
        )
        assert token_response.status_code == 200
        token = (
            sync_session.scalars(
                select(OAuth2Token).where(
                    OAuth2Token.access_token
                    == get_token_hash(token_response.json()["access_token"])
                )
            )
            .unique()
            .one()
        )
        assert {
            scope.organization_id for scope in token.organization_scopes
        } == selected_ids
        assert token.scope == "openid profile"
        sync_session.refresh(
            saved_grant, ["created_at", "modified_at", "scope", "organization_scopes"]
        )
        assert (saved_grant.created_at, saved_grant.modified_at) == consent_timestamps
        assert saved_grant.scope == "openid profile email"
        assert {
            scope.organization_id for scope in saved_grant.organization_scopes
        } == selected_ids

    @pytest.mark.auth
    @pytest.mark.parametrize("restricted", [False, True])
    @pytest.mark.parametrize("session_matches", [False, True])
    async def test_granted_respects_session_organization_scope(
        self,
        restricted: bool,
        session_matches: bool,
        auth_subject: AuthSubject[User],
        client: AsyncClient,
        user: User,
        organization: Organization,
        organization_second: Organization,
        oauth2_client: OAuth2Client,
        save_fixture: SaveFixture,
        sync_session: Session,
    ) -> None:
        for org in (organization, organization_second):
            await save_fixture(
                UserOrganization(
                    user=user, organization=org, role=OrganizationRole.member
                )
            )
        await create_oauth2_grant(
            save_fixture,
            client=oauth2_client,
            user=user,
            scopes=["profile"],
            organizations=[organization] if restricted else [],
        )
        session_organization = organization if session_matches else organization_second
        auth_subject.organization_ids = frozenset({session_organization.id})
        response = await client.get(
            "/v1/oauth2/authorize",
            params={
                "client_id": oauth2_client.client_id,
                "response_type": "code",
                "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
                "scope": "profile",
                "sub_type": "user",
            },
        )
        if restricted and not session_matches:
            assert response.status_code == 400
            assert response.json()["error"] == "invalid_request"
        else:
            assert response.status_code == 303
            code = parse_qs(urlparse(response.headers["location"]).query)["code"][0]
            authorization_code = (
                sync_session.scalars(
                    select(OAuth2AuthorizationCode).where(
                        OAuth2AuthorizationCode.code == get_token_hash(code)
                    )
                )
                .unique()
                .one()
            )
            assert {
                scope.organization_id
                for scope in authorization_code.organization_scopes
            } == {session_organization.id}

    @pytest.mark.auth
    @pytest.mark.parametrize("sso_enforced", [False, True])
    async def test_granted_rejects_inaccessible_organization(
        self,
        sso_enforced: bool,
        client: AsyncClient,
        user: User,
        organization: Organization,
        oauth2_client: OAuth2Client,
        save_fixture: SaveFixture,
        sync_session: Session,
    ) -> None:
        if sso_enforced:
            organization.sso_enforced = True
            await save_fixture(organization)
            await save_fixture(
                UserOrganization(
                    user=user, organization=organization, role=OrganizationRole.member
                )
            )
        await create_oauth2_grant(
            save_fixture,
            client=oauth2_client,
            user=user,
            scopes=["openid", "profile"],
            organizations=[organization],
        )
        response = await client.get(
            "/v1/oauth2/authorize",
            params={
                "client_id": oauth2_client.client_id,
                "response_type": "code",
                "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
                "scope": "openid profile",
                "sub_type": "user",
                "prompt": "none",
            },
        )
        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"
        assert sync_session.scalars(select(OAuth2AuthorizationCode)).first() is None

    @pytest.mark.auth
    async def test_granted_prompt_consent(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        oauth2_client: OAuth2Client,
    ) -> None:
        await create_oauth2_grant(
            save_fixture,
            client=oauth2_client,
            user=user,
            scopes=["openid", "profile", "email"],
        )
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "prompt": "consent",
            "sub_type": "user",
        }
        response = await client.get("/v1/oauth2/authorize", params=params)

        json = response.json()
        assert json["client"]["client_id"] == oauth2_client.client_id
        assert set(json["scopes"]) == {"openid", "profile", "email"}

    @pytest.mark.auth
    @pytest.mark.parametrize("granted_organization_count", [0, 2])
    async def test_granted_without_single_organization_requires_consent(
        self,
        granted_organization_count: int,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        organization: Organization,
        organization_second: Organization,
        oauth2_client: OAuth2Client,
    ) -> None:
        organizations = [organization, organization_second]
        for org in organizations:
            await save_fixture(
                UserOrganization(
                    user=user, organization=org, role=OrganizationRole.member
                )
            )
        await create_oauth2_grant(
            save_fixture,
            client=oauth2_client,
            user=user,
            scopes=["openid", "profile", "email"],
            organizations=organizations[:granted_organization_count],
        )
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "sub_type": "organization",
        }

        response = await client.get("/v1/oauth2/authorize", params=params)
        assert response.status_code == 200
        json = response.json()
        assert json["client"]["client_id"] == oauth2_client.client_id
        assert json["requires_single_organization"] is True

        response = await client.get(
            "/v1/oauth2/authorize", params={**params, "prompt": "none"}
        )
        assert response.status_code == 303
        assert "error=consent_required" in response.headers["location"]

    @pytest.mark.auth
    async def test_granted_single_organization_skips_consent(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        organization: Organization,
        oauth2_client: OAuth2Client,
        sync_session: Session,
    ) -> None:
        await save_fixture(
            UserOrganization(
                user=user, organization=organization, role=OrganizationRole.member
            )
        )
        await create_oauth2_grant(
            save_fixture,
            client=oauth2_client,
            user=user,
            scopes=["openid", "profile", "email"],
            organizations=[organization],
        )
        response = await client.get(
            "/v1/oauth2/authorize",
            params={
                "client_id": oauth2_client.client_id,
                "response_type": "code",
                "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
                "scope": "openid profile email",
                "sub_type": "organization",
            },
        )
        assert response.status_code == 303
        code = parse_qs(urlparse(response.headers["location"]).query)["code"][0]
        authorization_code = (
            sync_session.scalars(
                select(OAuth2AuthorizationCode).where(
                    OAuth2AuthorizationCode.code == get_token_hash(code)
                )
            )
            .unique()
            .one()
        )
        assert {
            scope.organization_id for scope in authorization_code.organization_scopes
        } == {organization.id}

    @pytest.mark.auth
    @pytest.mark.parametrize("granted_scope", [None, ["openid", "profile"]])
    async def test_not_granted_prompt_none(
        self,
        save_fixture: SaveFixture,
        granted_scope: list[str],
        client: AsyncClient,
        oauth2_client: OAuth2Client,
    ) -> None:
        if granted_scope is not None:
            await create_oauth2_grant(
                save_fixture,
                client=oauth2_client,
                user=oauth2_client.user,
                scopes=granted_scope,
            )

        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "prompt": "none",
            "sub_type": "user",
        }
        response = await client.get("/v1/oauth2/authorize", params=params)

        assert response.status_code == 303
        location = response.headers["location"]
        assert "error=consent_required" in location

    @pytest.mark.auth
    async def test_user_response_includes_organizations_field(
        self,
        client: AsyncClient,
        user: User,
        oauth2_client: OAuth2Client,
    ) -> None:
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "sub_type": "user",
        }
        response = await client.get("/v1/oauth2/authorize", params=params)

        assert response.status_code == 200
        json = response.json()
        assert json["sub_type"] == "user"
        assert isinstance(json["organizations"], list)


@pytest.mark.anyio
class TestOAuth2Consent:
    async def test_unauthenticated(self, client: AsyncClient) -> None:
        response = await client.post("/v1/oauth2/consent")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_requires_pending_consent(
        self, client: AsyncClient, oauth2_client: OAuth2Client, sync_session: Session
    ) -> None:
        params = {
            "client_id": oauth2_client.client_id,
            "redirect_uri": oauth2_client.redirect_uris[0],
            "response_type": "code",
            "scope": "openid",
            "sub_type": "user",
            "state": "consent",
        }
        pending = await client.get("/v1/oauth2/authorize", params=params)
        handle = pending.headers["Polar-Consent"]
        for query, form in (
            (params, {}),
            ({**params, "scope": "openid email"}, {"authorization_request": handle}),
            (params, {"authorization_request": handle, "scope": "openid email"}),
        ):
            invalid = await client.post(
                "/v1/oauth2/consent", params=query, data={"action": "allow", **form}
            )
            assert invalid.status_code == 400
            assert invalid.json()["state"] == "consent"
        denied = await client.post(
            "/v1/oauth2/consent",
            params=params,
            data={"action": "deny", "authorization_request": handle},
        )
        assert "error=access_denied" in denied.headers["location"]
        replay = await client.post(
            "/v1/oauth2/consent",
            params=params,
            data={"action": "allow", "authorization_request": handle},
        )
        assert replay.status_code == 400
        assert sync_session.scalar(select(OAuth2AuthorizationCode)) is None
        assert sync_session.scalar(select(OAuth2Grant)) is None

    @pytest.mark.auth
    async def test_deny(self, client: AsyncClient, oauth2_client: OAuth2Client) -> None:
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "sub_type": "user",
            "state": "deny-state",
        }
        response = await submit_consent(client, params=params, data={"action": "deny"})

        assert response.status_code == 303
        location = response.headers["location"]
        assert response.next_request is not None
        assert response.next_request.method == "GET"
        assert not response.next_request.content
        assert parse_qs(urlparse(location).query)["state"] == ["deny-state"]
        assert "error=access_denied" in location
        assert parse_qs(urlparse(location).query)["iss"] == [settings.BASE_URL]

    @pytest.mark.auth
    @pytest.mark.parametrize("scoped_session", [False, True])
    async def test_allow(
        self,
        scoped_session: bool,
        auth_subject: AuthSubject[User],
        client: AsyncClient,
        user: User,
        organization: Organization,
        oauth2_client: OAuth2Client,
        save_fixture: SaveFixture,
        sync_session: Session,
    ) -> None:
        if scoped_session:
            await save_fixture(
                UserOrganization(
                    user=user, organization=organization, role=OrganizationRole.member
                )
            )
            auth_subject.organization_ids = frozenset({organization.id})
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "sub_type": "user",
        }
        response = await submit_consent(client, params=params, data={"action": "allow"})

        assert response.status_code == 303
        location = response.headers["location"]
        assert location.startswith(params["redirect_uri"])
        assert "code=" in location

        grant = oauth2_grant_service.get_by_sub_and_client_id(
            sync_session,
            sub_type=SubType.user,
            sub_id=user.id,
            client_id=oauth2_client.client_id,
        )
        assert grant is not None
        assert grant.scopes == ["openid", "profile", "email"]
        assert {scope.organization_id for scope in grant.organization_scopes} == (
            {organization.id} if scoped_session else set()
        )

    @pytest.mark.auth
    async def test_allow_user_with_organizations_down_scope(
        self,
        client: AsyncClient,
        user: User,
        organization: Organization,
        oauth2_client: OAuth2Client,
        save_fixture: SaveFixture,
        sync_session: Session,
    ) -> None:
        await save_fixture(
            UserOrganization(
                user=user,
                organization=organization,
                role=OrganizationRole.member,
            )
        )
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "sub_type": "user",
        }
        response = await submit_consent(
            client,
            params=params,
            data={"action": "allow", "organizations": str(organization.id)},
        )

        assert response.status_code == 303
        location = response.headers["location"]
        code = parse_qs(urlparse(location).query)["code"][0]

        authorization_code = (
            sync_session.execute(
                select(OAuth2AuthorizationCode).where(
                    OAuth2AuthorizationCode.code == get_token_hash(code)
                )
            )
            .unique()
            .scalar_one()
        )
        assert {
            scope.organization_id for scope in authorization_code.organization_scopes
        } == {organization.id}

    @pytest.mark.auth
    async def test_consent_replaces_organization_selection(
        self,
        client: AsyncClient,
        user: User,
        organization: Organization,
        organization_second: Organization,
        oauth2_client: OAuth2Client,
        save_fixture: SaveFixture,
        sync_session: Session,
    ) -> None:
        for org in (organization, organization_second):
            await save_fixture(
                UserOrganization(
                    user=user, organization=org, role=OrganizationRole.member
                )
            )
        grant_id = None
        for selected in (
            [organization],
            [organization, organization_second],
            [organization_second],
            [],
        ):
            response = await submit_consent(
                client,
                params={
                    "client_id": oauth2_client.client_id,
                    "response_type": "code",
                    "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
                    "scope": "openid profile",
                    "prompt": "consent",
                    "sub_type": "user",
                },
                data={
                    "action": "allow",
                    "organizations": [str(org.id) for org in selected],
                },
            )
            assert response.status_code == 303
            assert "code=" in response.headers["location"]
            grant = oauth2_grant_service.get_by_sub_and_client_id(
                sync_session,
                sub_type=SubType.user,
                sub_id=user.id,
                client_id=oauth2_client.client_id,
            )
            assert grant is not None
            assert {scope.organization_id for scope in grant.organization_scopes} == {
                org.id for org in selected
            }
            if grant_id is None:
                grant_id = grant.id
            else:
                assert grant.id == grant_id
                assert grant.modified_at is not None

    @pytest.mark.auth
    async def test_allow_user_organizations_deduplicated(
        self,
        client: AsyncClient,
        user: User,
        organization: Organization,
        oauth2_client: OAuth2Client,
        save_fixture: SaveFixture,
        sync_session: Session,
    ) -> None:
        await save_fixture(
            UserOrganization(
                user=user,
                organization=organization,
                role=OrganizationRole.member,
            )
        )
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "sub_type": "user",
        }
        response = await submit_consent(
            client,
            params=params,
            data={
                "action": "allow",
                "organizations": [str(organization.id), str(organization.id)],
            },
        )

        assert response.status_code == 303
        location = response.headers["location"]
        code = parse_qs(urlparse(location).query)["code"][0]

        authorization_code = (
            sync_session.execute(
                select(OAuth2AuthorizationCode).where(
                    OAuth2AuthorizationCode.code == get_token_hash(code)
                )
            )
            .unique()
            .scalar_one()
        )
        assert [
            scope.organization_id for scope in authorization_code.organization_scopes
        ] == [organization.id]

    @pytest.mark.auth
    async def test_organization_sub_type_issues_user_down_scope(
        self,
        client: AsyncClient,
        user: User,
        organization: Organization,
        oauth2_client: OAuth2Client,
        save_fixture: SaveFixture,
        sync_session: Session,
    ) -> None:
        # sub_type=organization now mints a USER code down-scoped to the picked
        # org (chosen via `organizations`, not `sub`), not an organization code.
        await save_fixture(
            UserOrganization(
                user=user,
                organization=organization,
                role=OrganizationRole.member,
            )
        )
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "sub_type": "organization",
        }
        response = await submit_consent(
            client,
            params=params,
            data={"action": "allow", "organizations": str(organization.id)},
        )

        assert response.status_code == 303
        code = parse_qs(urlparse(response.headers["location"]).query)["code"][0]

        authorization_code = (
            sync_session.execute(
                select(OAuth2AuthorizationCode).where(
                    OAuth2AuthorizationCode.code == get_token_hash(code)
                )
            )
            .unique()
            .scalar_one()
        )
        assert authorization_code.sub_type == SubType.user
        assert [
            scope.organization_id for scope in authorization_code.organization_scopes
        ] == [organization.id]

    @pytest.mark.auth
    async def test_organization_sub_type_keeps_single_org_on_multiple(
        self,
        client: AsyncClient,
        user: User,
        organization: Organization,
        organization_second: Organization,
        oauth2_client: OAuth2Client,
        save_fixture: SaveFixture,
        sync_session: Session,
    ) -> None:
        # Defensive fallback: sub_type=organization with >1 orgs (URL tampering)
        # keeps only one.
        for org in (organization, organization_second):
            await save_fixture(
                UserOrganization(
                    user=user, organization=org, role=OrganizationRole.member
                )
            )
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "sub_type": "organization",
        }
        response = await submit_consent(
            client,
            params=params,
            data={
                "action": "allow",
                "organizations": [str(organization.id), str(organization_second.id)],
            },
        )

        assert response.status_code == 303
        code = parse_qs(urlparse(response.headers["location"]).query)["code"][0]

        authorization_code = (
            sync_session.execute(
                select(OAuth2AuthorizationCode).where(
                    OAuth2AuthorizationCode.code == get_token_hash(code)
                )
            )
            .unique()
            .scalar_one()
        )
        assert authorization_code.sub_type == SubType.user
        assert len(authorization_code.organization_scopes) == 1

    @pytest.mark.auth
    async def test_organization_sub_type_requires_an_organization(
        self,
        client: AsyncClient,
        user: User,
        oauth2_client: OAuth2Client,
    ) -> None:
        # sub_type=organization without a selection must not mint an unrestricted
        # token — the server enforces it regardless of the UI.
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "sub_type": "organization",
        }
        response = await submit_consent(client, params=params, data={"action": "allow"})

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    @pytest.mark.auth
    async def test_state_echoed_on_invalid_scope_redirect(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email invalid_scope_xyz",
            "sub_type": "user",
            "state": "xyz123",
        }
        response = await client.post(
            "/v1/oauth2/consent", params=params, data={"action": "allow"}
        )

        assert response.status_code == 303
        location = response.headers["location"]
        query = parse_qs(urlparse(location).query)
        assert query["error"] == ["invalid_scope"]
        assert query["state"] == ["xyz123"]
        assert query["iss"] == [settings.BASE_URL]

    @pytest.mark.auth
    async def test_state_echoed_on_unsupported_response_type_redirect(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "token",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "sub_type": "user",
            "state": "abc456",
        }
        response = await client.post(
            "/v1/oauth2/consent", params=params, data={"action": "allow"}
        )

        assert response.status_code == 303
        location = response.headers["location"]
        query = parse_qs(urlparse(location).query)
        assert query["error"] == ["unsupported_response_type"]
        assert query["state"] == ["abc456"]

    @pytest.mark.auth
    async def test_state_echoed_on_invalid_request_json(
        self, client: AsyncClient, oauth2_client: OAuth2Client
    ) -> None:
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "sub_type": "organization",
            "state": "jsonstate",
        }
        response = await submit_consent(client, params=params, data={"action": "allow"})

        assert response.status_code == 400
        body = response.json()
        assert body["error"] == "invalid_request"
        assert body["state"] == "jsonstate"

    @pytest.mark.auth
    async def test_organization_deny(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        oauth2_client: OAuth2Client,
        sync_session: Session,
    ) -> None:
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "sub_type": "organization",
            "sub": str(organization.id),
        }
        response = await submit_consent(client, params=params, data={"action": "deny"})

        assert response.status_code == 303
        location = response.headers["location"]
        assert "error=access_denied" in location

    @pytest.mark.auth
    async def test_reject_selecting_sso_enforced_organization(
        self,
        client: AsyncClient,
        user: User,
        organization: Organization,
        oauth2_client: OAuth2Client,
        save_fixture: SaveFixture,
    ) -> None:
        # A non-SSO session can't scope a token to an SSO-enforced org, even when
        # the org is passed directly (the UI already hides it from the list).
        organization.sso_enforced = True
        await save_fixture(organization)
        await save_fixture(
            UserOrganization(
                user=user, organization=organization, role=OrganizationRole.member
            )
        )
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "sub_type": "user",
        }
        response = await submit_consent(
            client,
            params=params,
            data={"action": "allow", "organizations": str(organization.id)},
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    @pytest.mark.auth
    async def test_sso_enforced_membership_still_issues_unrestricted_token(
        self,
        client: AsyncClient,
        user: User,
        organization: Organization,
        oauth2_client: OAuth2Client,
        save_fixture: SaveFixture,
        sync_session: Session,
    ) -> None:
        # No explicit selection still mints an unrestricted token; the enforced
        # org is filtered at request time, not issuance, so there's no lockout.
        organization.sso_enforced = True
        await save_fixture(organization)
        await save_fixture(
            UserOrganization(
                user=user, organization=organization, role=OrganizationRole.member
            )
        )
        params = {
            "client_id": oauth2_client.client_id,
            "response_type": "code",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
            "scope": "openid profile email",
            "sub_type": "user",
        }
        response = await submit_consent(client, params=params, data={"action": "allow"})

        assert response.status_code == 303
        code = parse_qs(urlparse(response.headers["location"]).query)["code"][0]

        authorization_code = (
            sync_session.execute(
                select(OAuth2AuthorizationCode).where(
                    OAuth2AuthorizationCode.code == get_token_hash(code)
                )
            )
            .unique()
            .scalar_one()
        )
        assert authorization_code.organization_scopes == []


@pytest.mark.anyio
class TestOAuth2Token:
    async def test_authorization_code_sub_user(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        oauth2_client: OAuth2Client,
    ) -> None:
        await create_oauth2_authorization_code(
            save_fixture,
            client=oauth2_client,
            code="CODE",
            scopes=["openid", "profile", "email"],
            redirect_uri="http://127.0.0.1:8000/docs/oauth2-redirect",
            user=user,
        )

        data = {
            "grant_type": "authorization_code",
            "code": "CODE",
            "client_id": oauth2_client.client_id,
            "client_secret": "polar_cs_123",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        json = response.json()

        access_token = json["access_token"]
        assert access_token.startswith("polar_at_u_")
        refresh_token = json["refresh_token"]
        assert refresh_token.startswith("polar_rt_u_")

    async def test_authorization_code_user_carries_organization_down_scope(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        organization: Organization,
        oauth2_client: OAuth2Client,
    ) -> None:
        await create_oauth2_authorization_code(
            save_fixture,
            client=oauth2_client,
            code="CODE",
            scopes=["openid", "profile", "email"],
            redirect_uri="http://127.0.0.1:8000/docs/oauth2-redirect",
            user=user,
            organizations=[organization],
        )

        data = {
            "grant_type": "authorization_code",
            "code": "CODE",
            "client_id": oauth2_client.client_id,
            "client_secret": "polar_cs_123",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        access_token = response.json()["access_token"]
        assert access_token.startswith("polar_at_u_")

        oauth2_token = (
            sync_session.execute(
                select(OAuth2Token).where(
                    OAuth2Token.access_token == get_token_hash(access_token)
                )
            )
            .unique()
            .scalar_one()
        )
        assert {
            scope.organization_id for scope in oauth2_token.organization_scopes
        } == {organization.id}

    async def test_authorization_code_public_client(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        public_oauth2_client: OAuth2Client,
    ) -> None:
        code_verifier = "A" * 43
        await create_oauth2_authorization_code(
            save_fixture,
            client=public_oauth2_client,
            code="CODE",
            scopes=["openid", "profile", "email"],
            redirect_uri="http://127.0.0.1:8000/docs/oauth2-redirect",
            user=user,
            code_verifier=code_verifier,
            code_challenge_method="S256",
        )

        data = {
            "grant_type": "authorization_code",
            "code": "CODE",
            "client_id": public_oauth2_client.client_id,
            "code_verifier": code_verifier,
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        json = response.json()

        access_token = json["access_token"]
        assert access_token.startswith("polar_at_u_")
        refresh_token = json["refresh_token"]
        assert refresh_token.startswith("polar_rt_u_")

    async def test_authorization_code_sub_organization(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        oauth2_client: OAuth2Client,
    ) -> None:
        await create_oauth2_authorization_code(
            save_fixture,
            client=oauth2_client,
            code="CODE",
            scopes=["openid", "profile", "email"],
            redirect_uri="http://127.0.0.1:8000/docs/oauth2-redirect",
            organization=organization,
        )

        data = {
            "grant_type": "authorization_code",
            "code": "CODE",
            "client_id": oauth2_client.client_id,
            "client_secret": "polar_cs_123",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        json = response.json()

        access_token = json["access_token"]
        assert access_token.startswith("polar_at_o_")
        refresh_token = json["refresh_token"]
        assert refresh_token.startswith("polar_rt_o_")

    @pytest.mark.parametrize("algorithm", [None, "ES256"])
    async def test_authorization_code_id_token_signed_with_published_key(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        oauth2_client: OAuth2Client,
        oidc_es256_signer: KMSSigner,
        algorithm: str | None,
    ) -> None:
        if algorithm is not None:
            oauth2_client.set_client_metadata(
                {
                    **oauth2_client.client_metadata,
                    "id_token_signed_response_alg": algorithm,
                }
            )
            await save_fixture(oauth2_client)
        await create_oauth2_authorization_code(
            save_fixture,
            client=oauth2_client,
            code="CODE",
            scopes=["openid", "profile", "email"],
            redirect_uri="http://127.0.0.1:8000/docs/oauth2-redirect",
            user=user,
        )

        data = {
            "grant_type": "authorization_code",
            "code": "CODE",
            "client_id": oauth2_client.client_id,
            "client_secret": "polar_cs_123",
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        id_token = response.json()["id_token"]

        header = jwt.get_unverified_header(id_token)
        assert header["typ"] == "JWT"
        assert header["alg"] == (algorithm or "RS256")
        assert header["kid"] == (
            oidc_es256_signer.kid if algorithm else settings.LOCAL_JWK_KID
        )

        jwks_response = await client.get("/.well-known/jwks.json")
        signing_key = jwt.PyJWKSet.from_dict(jwks_response.json())[header["kid"]]
        claims = jwt.decode(
            id_token,
            signing_key.key,
            algorithms=[header["alg"]],
            audience=oauth2_client.client_id,
        )

        assert claims["iss"] == settings.BASE_URL
        assert claims["sub"] == str(user.id)
        assert "kid" not in claims

    async def test_authorization_code_revoked_public_client(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        public_oauth2_client: OAuth2Client,
    ) -> None:
        code_verifier = "A" * 43
        authorization_code = await create_oauth2_authorization_code(
            save_fixture,
            client=public_oauth2_client,
            code="CODE",
            scopes=["openid", "profile", "email"],
            redirect_uri="http://127.0.0.1:8000/docs/oauth2-redirect",
            user=user,
            code_verifier=code_verifier,
            code_challenge_method="S256",
        )
        authorization_code.set_deleted_at()
        sync_session.add(authorization_code)
        sync_session.flush()
        sync_session.expunge(authorization_code)

        data = {
            "grant_type": "authorization_code",
            "code": "CODE",
            "client_id": public_oauth2_client.client_id,
            "code_verifier": code_verifier,
            "redirect_uri": "http://127.0.0.1:8000/docs/oauth2-redirect",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 400
        json = response.json()
        assert "access_token" not in json
        assert "refresh_token" not in json

    async def test_refresh_token_reuse_revokes_only_its_family(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        oauth2_client: OAuth2Client,
        public_oauth2_client: OAuth2Client,
    ) -> None:
        parent = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="ACCESS_TOKEN",
            refresh_token="REFRESH_TOKEN",
            scopes=["openid", "profile", "email"],
            user=user,
        )
        independent = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="INDEPENDENT_ACCESS_TOKEN",
            refresh_token="INDEPENDENT_REFRESH_TOKEN",
            scopes=["openid"],
            user=user,
        )

        data = {
            "grant_type": "refresh_token",
            "refresh_token": "REFRESH_TOKEN",
            "client_id": oauth2_client.client_id,
            "client_secret": "polar_cs_123",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        json = response.json()

        access_token = json["access_token"]
        assert access_token.startswith("polar_at_u_")
        refresh_token = json["refresh_token"]
        assert refresh_token.startswith("polar_rt_u_")

        response = await client.post(
            "/v1/oauth2/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": "REFRESH_TOKEN",
                "client_id": public_oauth2_client.client_id,
            },
        )
        assert response.status_code == 400
        assert response.json()["error"] == "invalid_grant"

        response = await client.post(
            "/v1/oauth2/token", data={**data, "refresh_token": refresh_token}
        )
        assert response.status_code == 200
        grandchild = (
            sync_session.scalars(
                select(OAuth2Token).where(
                    OAuth2Token.access_token
                    == get_token_hash(response.json()["access_token"])
                )
            )
            .unique()
            .one()
        )
        assert grandchild.refresh_token_family_id == parent.id

        response = await client.post("/v1/oauth2/token", data=data)
        assert response.status_code == 400
        assert response.json()["error"] == "invalid_grant"
        sync_session.refresh(grandchild)
        assert grandchild.access_token_revoked_at
        assert grandchild.refresh_token_revoked_at
        assert not sync_session.get_one(OAuth2Token, independent.id).is_revoked()

    async def test_refresh_token_preserves_organization_down_scope(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        organization: Organization,
        oauth2_client: OAuth2Client,
    ) -> None:
        await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="ACCESS_TOKEN",
            refresh_token="REFRESH_TOKEN",
            scopes=["openid", "profile", "email"],
            user=user,
            organizations=[organization],
        )

        data = {
            "grant_type": "refresh_token",
            "refresh_token": "REFRESH_TOKEN",
            "client_id": oauth2_client.client_id,
            "client_secret": "polar_cs_123",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        access_token = response.json()["access_token"]

        oauth2_token = (
            sync_session.execute(
                select(OAuth2Token).where(
                    OAuth2Token.access_token == get_token_hash(access_token)
                )
            )
            .unique()
            .scalar_one()
        )
        assert {
            scope.organization_id for scope in oauth2_token.organization_scopes
        } == {organization.id}

    async def test_refresh_token_sub_organization(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        oauth2_client: OAuth2Client,
    ) -> None:
        await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="ACCESS_TOKEN",
            refresh_token="REFRESH_TOKEN",
            scopes=["openid", "profile", "email"],
            organization=organization,
        )

        data = {
            "grant_type": "refresh_token",
            "refresh_token": "REFRESH_TOKEN",
            "client_id": oauth2_client.client_id,
            "client_secret": "polar_cs_123",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        json = response.json()

        access_token = json["access_token"]
        assert access_token.startswith("polar_at_o_")
        refresh_token = json["refresh_token"]
        assert refresh_token.startswith("polar_rt_o_")

    async def test_refresh_token_migrates_single_member_org_token(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        organization: Organization,
        oauth2_client: OAuth2Client,
    ) -> None:
        # An org with exactly one member has an unambiguous authorizing user, so
        # refreshing its legacy org token migrates it to a user token down-scoped
        # to the org.
        await save_fixture(
            UserOrganization(
                user=user, organization=organization, role=OrganizationRole.member
            )
        )
        await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="ACCESS_TOKEN",
            refresh_token="REFRESH_TOKEN",
            scopes=["openid", "profile", "email"],
            organization=organization,
        )

        data = {
            "grant_type": "refresh_token",
            "refresh_token": "REFRESH_TOKEN",
            "client_id": oauth2_client.client_id,
            "client_secret": "polar_cs_123",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        access_token = response.json()["access_token"]
        assert access_token.startswith("polar_at_u_")

        oauth2_token = (
            sync_session.execute(
                select(OAuth2Token).where(
                    OAuth2Token.access_token == get_token_hash(access_token)
                )
            )
            .unique()
            .scalar_one()
        )
        assert oauth2_token.sub_type == SubType.user
        assert oauth2_token.user_id == user.id
        assert {
            scope.organization_id for scope in oauth2_token.organization_scopes
        } == {organization.id}

    async def test_refresh_token_keeps_multi_member_org_token(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        user_second: User,
        organization: Organization,
        oauth2_client: OAuth2Client,
    ) -> None:
        # A multi-member org can't be disambiguated to a single user, so its org
        # token stays org-bound and simply ages out.
        for member in (user, user_second):
            await save_fixture(
                UserOrganization(
                    user=member,
                    organization=organization,
                    role=OrganizationRole.member,
                )
            )
        await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="ACCESS_TOKEN",
            refresh_token="REFRESH_TOKEN",
            scopes=["openid", "profile", "email"],
            organization=organization,
        )

        data = {
            "grant_type": "refresh_token",
            "refresh_token": "REFRESH_TOKEN",
            "client_id": oauth2_client.client_id,
            "client_secret": "polar_cs_123",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        access_token = response.json()["access_token"]
        assert access_token.startswith("polar_at_o_")

    async def test_refresh_token_unauthenticated_private_client(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        oauth2_client: OAuth2Client,
    ) -> None:
        await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="ACCESS_TOKEN",
            refresh_token="REFRESH_TOKEN",
            scopes=["openid", "profile", "email"],
            user=user,
        )

        data = {
            "grant_type": "refresh_token",
            "refresh_token": "REFRESH_TOKEN",
            "client_id": oauth2_client.client_id,
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 401

    async def test_refresh_token_public_client(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        public_oauth2_client: OAuth2Client,
    ) -> None:
        await create_oauth2_token(
            save_fixture,
            client=public_oauth2_client,
            access_token="ACCESS_TOKEN",
            refresh_token="REFRESH_TOKEN",
            scopes=["openid", "profile", "email"],
            user=user,
        )

        data = {
            "grant_type": "refresh_token",
            "refresh_token": "REFRESH_TOKEN",
            "client_id": public_oauth2_client.client_id,
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        json = response.json()

        access_token = json["access_token"]
        assert access_token.startswith("polar_at_u_")
        refresh_token = json["refresh_token"]
        assert refresh_token.startswith("polar_rt_u_")

    @pytest.mark.parametrize(
        "payload",
        [
            pytest.param({"grant_type": "web"}, id="missing session_token"),
            pytest.param(
                {
                    "grant_type": "web",
                    "session_token": "TOKEN",
                    "sub_type": "invalid",
                },
                id="invalid sub_type",
            ),
            pytest.param(
                {
                    "grant_type": "web",
                    "session_token": "TOKEN",
                    "sub_type": "user",
                    "sub": "USER_ID",
                },
                id="sub set for user sub_type",
            ),
            pytest.param(
                {
                    "grant_type": "web",
                    "session_token": "TOKEN",
                    "sub_type": "organization",
                },
                id="missing sub for organization sub_type",
            ),
            pytest.param(
                {
                    "grant_type": "web",
                    "session_token": "TOKEN",
                    "sub_type": "organization",
                    "sub": "ORGANIZATION_ID",
                },
                id="invalid uuid sub for organization sub_type",
            ),
            pytest.param(
                {
                    "grant_type": "web",
                    "session_token": "TOKEN",
                    "sub_type": "user",
                    "scope": "invalid_scope",
                },
                id="invalid scope",
            ),
        ],
    )
    async def test_web_grant_invalid_request(
        self,
        payload: dict[str, str],
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        web_grant_oauth2_client: OAuth2Client,
    ) -> None:
        data = {
            **payload,
            "client_id": web_grant_oauth2_client.client_id,
            "client_secret": "polar_cs_123",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 400

    async def test_web_grant_rehashes_a_session_under_a_retired_secret(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        web_grant_oauth2_client: OAuth2Client,
        mocker: MockerFixture,
    ) -> None:
        """The cookie path rehashes on every request; this one is the only way
        in for a session that never touches the dashboard."""
        secrets = {"k1": "retired", "k2": "current"}
        mocker.patch(
            "polar.kit.crypto.get_hash_secrets",
            return_value=HashSecrets(secrets, "k1", "legacy"),
        )
        # The fixture hashed the client secret before the patch.
        await web_grant_oauth2_client.set_client_secret("polar_cs_123")
        await save_fixture(web_grant_oauth2_client)
        token, token_hash = generate_token_hash_pair(prefix=USER_SESSION_TOKEN_PREFIX)
        user_session = UserSession(
            token=token_hash,
            user_agent="tests",
            user=user,
            scopes=set(Scope),
            expires_at=utc_now() + timedelta(seconds=60),
        )
        await save_fixture(user_session)

        mocker.patch(
            "polar.kit.crypto.get_hash_secrets",
            return_value=HashSecrets(secrets, "k2", "legacy"),
        )
        data = {
            "grant_type": "web",
            "session_token": token,
            "client_id": web_grant_oauth2_client.client_id,
            "client_secret": "polar_cs_123",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        refreshed = sync_session.get(UserSession, user_session.id)
        assert refreshed is not None
        assert refreshed.token == get_token_hash(token)

    async def test_web_grant_not_allowed_client(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        oauth2_client: OAuth2Client,
    ) -> None:
        token, token_hash = generate_token_hash_pair(prefix=USER_SESSION_TOKEN_PREFIX)
        user_session = UserSession(
            token=token_hash,
            user_agent="tests",
            user=user,
            scopes=set(Scope),
            expires_at=utc_now() + timedelta(seconds=60),
        )
        await save_fixture(user_session)

        data = {
            "grant_type": "web",
            "session_token": token,
            "client_id": oauth2_client.client_id,
            "client_secret": "polar_cs_123",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 400

    async def test_web_grant_sub_organization_not_member(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        organization: Organization,
        web_grant_oauth2_client: OAuth2Client,
    ) -> None:
        token, token_hash = generate_token_hash_pair(prefix=USER_SESSION_TOKEN_PREFIX)
        user_session = UserSession(
            token=token_hash,
            user_agent="tests",
            user=user,
            scopes=set(Scope),
            expires_at=utc_now() + timedelta(seconds=60),
        )
        await save_fixture(user_session)

        data = {
            "grant_type": "web",
            "session_token": token,
            "client_id": web_grant_oauth2_client.client_id,
            "client_secret": "polar_cs_123",
            "sub_type": "organization",
            "sub": str(organization.id),
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 400

    async def test_web_grant_sub_user(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        web_grant_oauth2_client: OAuth2Client,
    ) -> None:
        token, token_hash = generate_token_hash_pair(prefix=USER_SESSION_TOKEN_PREFIX)
        user_session = UserSession(
            token=token_hash,
            user_agent="tests",
            user=user,
            scopes=set(Scope),
            expires_at=utc_now() + timedelta(seconds=60),
        )
        await save_fixture(user_session)

        data = {
            "grant_type": "web",
            "session_token": token,
            "client_id": web_grant_oauth2_client.client_id,
            "client_secret": "polar_cs_123",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        json = response.json()

        access_token = json["access_token"]
        assert access_token.startswith("polar_at_u_")
        assert "refresh_token" not in json

    async def test_web_grant_sub_agent(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        web_grant_oauth2_client: OAuth2Client,
    ) -> None:
        token, token_hash = generate_token_hash_pair(prefix=USER_SESSION_TOKEN_PREFIX)
        user_session = UserSession(
            token=token_hash,
            user_agent="tests",
            user=user,
            scopes=set(Scope),
            expires_at=utc_now() + timedelta(seconds=60),
        )
        await save_fixture(user_session)

        data = {
            "grant_type": "web",
            "session_token": token,
            "sub_type": "agent",
            "client_id": web_grant_oauth2_client.client_id,
            "client_secret": "polar_cs_123",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 400

    async def test_web_grant_sub_organization(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        organization: Organization,
        user_organization: UserOrganization,
        web_grant_oauth2_client: OAuth2Client,
    ) -> None:
        token, token_hash = generate_token_hash_pair(prefix=USER_SESSION_TOKEN_PREFIX)
        user_session = UserSession(
            token=token_hash,
            user_agent="tests",
            user=user,
            scopes=set(Scope),
            expires_at=utc_now() + timedelta(seconds=60),
        )
        await save_fixture(user_session)

        data = {
            "grant_type": "web",
            "session_token": token,
            "client_id": web_grant_oauth2_client.client_id,
            "client_secret": "polar_cs_123",
            "sub_type": "organization",
            "sub": str(organization.id),
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        json = response.json()

        access_token = json["access_token"]
        assert access_token.startswith("polar_at_u_")
        assert "refresh_token" not in json

        oauth2_token = (
            sync_session.execute(
                select(OAuth2Token).where(
                    OAuth2Token.access_token == get_token_hash(access_token)
                )
            )
            .unique()
            .scalar_one()
        )
        assert oauth2_token.sub_type == SubType.user
        assert oauth2_token.organization_ids == frozenset({organization.id})

    async def test_web_grant_sub_organization_member_allowed(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        organization: Organization,
        web_grant_oauth2_client: OAuth2Client,
    ) -> None:
        await save_fixture(
            UserOrganization(
                user=user,
                organization=organization,
                role=OrganizationRole.member,
            )
        )
        token, token_hash = generate_token_hash_pair(prefix=USER_SESSION_TOKEN_PREFIX)
        user_session = UserSession(
            token=token_hash,
            user_agent="tests",
            user=user,
            scopes=set(Scope),
            expires_at=utc_now() + timedelta(seconds=60),
        )
        await save_fixture(user_session)

        data = {
            "grant_type": "web",
            "session_token": token,
            "client_id": web_grant_oauth2_client.client_id,
            "client_secret": "polar_cs_123",
            "sub_type": "organization",
            "sub": str(organization.id),
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        access_token = response.json()["access_token"]
        assert access_token.startswith("polar_at_u_")

        oauth2_token = (
            sync_session.execute(
                select(OAuth2Token).where(
                    OAuth2Token.access_token == get_token_hash(access_token)
                )
            )
            .unique()
            .scalar_one()
        )
        assert oauth2_token.organization_ids == frozenset({organization.id})

    async def test_web_grant_user_inherits_session_down_scope(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        organization: Organization,
        web_grant_oauth2_client: OAuth2Client,
    ) -> None:
        token, token_hash = generate_token_hash_pair(prefix=USER_SESSION_TOKEN_PREFIX)
        user_session = UserSession(
            token=token_hash,
            user_agent="tests",
            user=user,
            scopes=set(Scope),
            expires_at=utc_now() + timedelta(seconds=60),
            organization_scopes=[
                UserSessionOrganization(organization_id=organization.id)
            ],
        )
        await save_fixture(user_session)

        data = {
            "grant_type": "web",
            "session_token": token,
            "client_id": web_grant_oauth2_client.client_id,
            "client_secret": "polar_cs_123",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        access_token = response.json()["access_token"]
        assert access_token.startswith("polar_at_u_")

        oauth2_token = (
            sync_session.execute(
                select(OAuth2Token).where(
                    OAuth2Token.access_token == get_token_hash(access_token)
                )
            )
            .unique()
            .scalar_one()
        )
        assert {
            scope.organization_id for scope in oauth2_token.organization_scopes
        } == {organization.id}

    async def test_web_grant_user_without_organizations_is_unrestricted(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        web_grant_oauth2_client: OAuth2Client,
    ) -> None:
        token, token_hash = generate_token_hash_pair(prefix=USER_SESSION_TOKEN_PREFIX)
        user_session = UserSession(
            token=token_hash,
            user_agent="tests",
            user=user,
            scopes=set(Scope),
            expires_at=utc_now() + timedelta(seconds=60),
        )
        await save_fixture(user_session)

        data = {
            "grant_type": "web",
            "session_token": token,
            "client_id": web_grant_oauth2_client.client_id,
            "client_secret": "polar_cs_123",
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        access_token = response.json()["access_token"]

        oauth2_token = (
            sync_session.execute(
                select(OAuth2Token).where(
                    OAuth2Token.access_token == get_token_hash(access_token)
                )
            )
            .unique()
            .scalar_one()
        )
        assert oauth2_token.organization_scopes == []

    async def test_web_grant_sub_organization_admin(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        organization: Organization,
        web_grant_oauth2_client: OAuth2Client,
    ) -> None:
        await save_fixture(
            UserOrganization(
                user=user,
                organization=organization,
                role=OrganizationRole.admin,
            )
        )
        token, token_hash = generate_token_hash_pair(prefix=USER_SESSION_TOKEN_PREFIX)
        user_session = UserSession(
            token=token_hash,
            user_agent="tests",
            user=user,
            scopes=set(Scope),
            expires_at=utc_now() + timedelta(seconds=60),
        )
        await save_fixture(user_session)

        data = {
            "grant_type": "web",
            "session_token": token,
            "client_id": web_grant_oauth2_client.client_id,
            "client_secret": "polar_cs_123",
            "sub_type": "organization",
            "sub": str(organization.id),
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        access_token = response.json()["access_token"]
        assert access_token.startswith("polar_at_u_")

        oauth2_token = (
            sync_session.execute(
                select(OAuth2Token).where(
                    OAuth2Token.access_token == get_token_hash(access_token)
                )
            )
            .unique()
            .scalar_one()
        )
        assert oauth2_token.organization_ids == frozenset({organization.id})

    async def test_web_grant_sub_organization_non_member_forbidden(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        organization: Organization,
        organization_second: Organization,
        web_grant_oauth2_client: OAuth2Client,
    ) -> None:
        await save_fixture(
            UserOrganization(
                user=user,
                organization=organization_second,
                role=OrganizationRole.owner,
            )
        )
        token, token_hash = generate_token_hash_pair(prefix=USER_SESSION_TOKEN_PREFIX)
        user_session = UserSession(
            token=token_hash,
            user_agent="tests",
            user=user,
            scopes=set(Scope),
            expires_at=utc_now() + timedelta(seconds=60),
        )
        await save_fixture(user_session)

        data = {
            "grant_type": "web",
            "session_token": token,
            "client_id": web_grant_oauth2_client.client_id,
            "client_secret": "polar_cs_123",
            "sub_type": "organization",
            "sub": str(organization.id),
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 400

    async def test_web_grant_sub_organization_within_session_down_scope(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        organization: Organization,
        user_organization: UserOrganization,
        web_grant_oauth2_client: OAuth2Client,
    ) -> None:
        token, token_hash = generate_token_hash_pair(prefix=USER_SESSION_TOKEN_PREFIX)
        user_session = UserSession(
            token=token_hash,
            user_agent="tests",
            user=user,
            scopes=set(Scope),
            expires_at=utc_now() + timedelta(seconds=60),
            organization_scopes=[
                UserSessionOrganization(organization_id=organization.id)
            ],
        )
        await save_fixture(user_session)

        data = {
            "grant_type": "web",
            "session_token": token,
            "client_id": web_grant_oauth2_client.client_id,
            "client_secret": "polar_cs_123",
            "sub_type": "organization",
            "sub": str(organization.id),
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        access_token = response.json()["access_token"]
        assert access_token.startswith("polar_at_u_")

        oauth2_token = (
            sync_session.execute(
                select(OAuth2Token).where(
                    OAuth2Token.access_token == get_token_hash(access_token)
                )
            )
            .unique()
            .scalar_one()
        )
        assert oauth2_token.organization_ids == frozenset({organization.id})

    async def test_web_grant_sub_organization_sso_enforced_non_sso_session_forbidden(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        organization: Organization,
        web_grant_oauth2_client: OAuth2Client,
    ) -> None:
        # An unscoped (non-SSO) session can't scope a token to an SSO-enforced org.
        organization.sso_enforced = True
        await save_fixture(organization)
        await save_fixture(
            UserOrganization(
                user=user, organization=organization, role=OrganizationRole.member
            )
        )
        token, token_hash = generate_token_hash_pair(prefix=USER_SESSION_TOKEN_PREFIX)
        user_session = UserSession(
            token=token_hash,
            user_agent="tests",
            user=user,
            scopes=set(Scope),
            expires_at=utc_now() + timedelta(seconds=60),
        )
        await save_fixture(user_session)

        data = {
            "grant_type": "web",
            "session_token": token,
            "client_id": web_grant_oauth2_client.client_id,
            "client_secret": "polar_cs_123",
            "sub_type": "organization",
            "sub": str(organization.id),
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 400

    async def test_web_grant_sub_organization_sso_enforced_within_sso_session(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        organization: Organization,
        web_grant_oauth2_client: OAuth2Client,
    ) -> None:
        # An SSO-scoped session carries the enforced org, so it can still mint a
        # token scoped to it.
        organization.sso_enforced = True
        await save_fixture(organization)
        await save_fixture(
            UserOrganization(
                user=user, organization=organization, role=OrganizationRole.member
            )
        )
        token, token_hash = generate_token_hash_pair(prefix=USER_SESSION_TOKEN_PREFIX)
        user_session = UserSession(
            token=token_hash,
            user_agent="tests",
            user=user,
            scopes=set(Scope),
            expires_at=utc_now() + timedelta(seconds=60),
            organization_scopes=[
                UserSessionOrganization(organization_id=organization.id)
            ],
        )
        await save_fixture(user_session)

        data = {
            "grant_type": "web",
            "session_token": token,
            "client_id": web_grant_oauth2_client.client_id,
            "client_secret": "polar_cs_123",
            "sub_type": "organization",
            "sub": str(organization.id),
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 200
        access_token = response.json()["access_token"]
        oauth2_token = (
            sync_session.execute(
                select(OAuth2Token).where(
                    OAuth2Token.access_token == get_token_hash(access_token)
                )
            )
            .unique()
            .scalar_one()
        )
        assert oauth2_token.organization_ids == frozenset({organization.id})

    async def test_web_grant_sub_organization_outside_session_down_scope_forbidden(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
        web_grant_oauth2_client: OAuth2Client,
    ) -> None:
        await save_fixture(
            UserOrganization(
                user=user,
                organization=organization_second,
                role=OrganizationRole.owner,
            )
        )
        token, token_hash = generate_token_hash_pair(prefix=USER_SESSION_TOKEN_PREFIX)
        user_session = UserSession(
            token=token_hash,
            user_agent="tests",
            user=user,
            scopes=set(Scope),
            expires_at=utc_now() + timedelta(seconds=60),
            organization_scopes=[
                UserSessionOrganization(organization_id=organization_second.id)
            ],
        )
        await save_fixture(user_session)

        data = {
            "grant_type": "web",
            "session_token": token,
            "client_id": web_grant_oauth2_client.client_id,
            "client_secret": "polar_cs_123",
            "sub_type": "organization",
            "sub": str(organization.id),
        }

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 400


@pytest.mark.anyio
class TestOAuth2Revoke:
    @pytest.mark.parametrize("token_type", ["access_token", "refresh_token"])
    @pytest.mark.parametrize(
        "hint", ["access_token", "refresh_token", None, "unknown", ""]
    )
    async def test_revokes_token_pair(
        self,
        token_type: str,
        hint: str | None,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        oauth2_client: OAuth2Client,
        user: User,
    ) -> None:
        token = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_revoke",
            refresh_token="polar_rt_u_revoke",
            scopes=["openid"],
            user=user,
        )
        credentials = {
            "client_id": oauth2_client.client_id,
            "client_secret": "polar_cs_123",
        }
        data = {
            **credentials,
            "token": "polar_at_u_revoke"
            if token_type == "access_token"
            else "polar_rt_u_revoke",
        }
        if hint is not None:
            data["token_type_hint"] = hint

        response = await client.post("/v1/oauth2/revoke", data=data)

        assert response.status_code == 200
        saved_token = sync_session.get(OAuth2Token, token.id)
        assert saved_token is not None
        assert saved_token.access_token_revoked_at > 0
        assert saved_token.refresh_token_revoked_at > 0

        introspection = await client.post(
            "/v1/oauth2/introspect",
            data={**credentials, "token": "polar_at_u_revoke"},
        )
        assert introspection.status_code == 200
        assert introspection.json() == {"active": False}

        refresh = await client.post(
            "/v1/oauth2/token",
            data={
                **credentials,
                "grant_type": "refresh_token",
                "refresh_token": "polar_rt_u_revoke",
            },
        )
        assert refresh.status_code == 400
        assert refresh.json()["error"] == "invalid_grant"

        repeated = await client.post("/v1/oauth2/revoke", data=data)
        assert repeated.status_code == 200

    @pytest.mark.parametrize(
        "hint", ["access_token", "refresh_token", None, "unknown", ""]
    )
    async def test_agent_token_without_client_credentials(
        self,
        hint: str | None,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        agent: Agent,
    ) -> None:
        token = await create_oauth2_token(
            save_fixture,
            client=agent.oauth2_client,
            access_token="polar_at_a_123",
            refresh_token=None,
            scopes=sorted(UNCLAIMED_AGENT_SCOPES),
            agent=agent,
        )

        data = {"token": "polar_at_a_123"}
        if hint is not None:
            data["token_type_hint"] = hint

        response = await client.post(
            "/v1/oauth2/revoke",
            data=data,
        )

        assert response.status_code == 200
        saved_token = sync_session.get(OAuth2Token, token.id)
        assert saved_token is not None
        assert saved_token.access_token_revoked_at > 0

    async def test_agent_token_with_other_client_id(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        agent: Agent,
    ) -> None:
        other_agent = await create_agent(save_fixture)
        token = await create_oauth2_token(
            save_fixture,
            client=agent.oauth2_client,
            access_token="polar_at_a_123",
            refresh_token=None,
            scopes=sorted(UNCLAIMED_AGENT_SCOPES),
            agent=agent,
        )

        response = await client.post(
            "/v1/oauth2/revoke",
            data={
                "token": "polar_at_a_123",
                "token_type_hint": "access_token",
                "client_id": other_agent.oauth2_client.client_id,
            },
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_grant"
        saved_token = sync_session.get(OAuth2Token, token.id)
        assert saved_token is not None
        assert saved_token.access_token_revoked_at == 0

    async def test_public_client_token_without_client_credentials(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        public_oauth2_client: OAuth2Client,
    ) -> None:
        await create_oauth2_token(
            save_fixture,
            client=public_oauth2_client,
            access_token="polar_at_u_123",
            refresh_token=None,
            scopes=["openid"],
            user=user,
        )

        response = await client.post(
            "/v1/oauth2/revoke",
            data={"token": "polar_at_u_123", "token_type_hint": "access_token"},
        )

        assert response.status_code == 401
        assert response.json()["error"] == "invalid_client"

    async def test_public_client_token_with_client_id(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        public_oauth2_client: OAuth2Client,
    ) -> None:
        token = await create_oauth2_token(
            save_fixture,
            client=public_oauth2_client,
            access_token="polar_at_u_123",
            refresh_token="polar_rt_u_123",
            scopes=["openid"],
            user=user,
        )

        response = await client.post(
            "/v1/oauth2/revoke",
            data={
                "client_id": public_oauth2_client.client_id,
                "token": "polar_rt_u_123",
            },
        )

        assert response.status_code == 200
        saved_token = sync_session.get(OAuth2Token, token.id)
        assert saved_token is not None
        assert saved_token.access_token_revoked_at > 0
        assert saved_token.refresh_token_revoked_at > 0

    async def test_confidential_client_token_with_client_id_only(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        user: User,
        oauth2_client: OAuth2Client,
    ) -> None:
        token = await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_123",
            refresh_token=None,
            scopes=["openid"],
            user=user,
        )

        response = await client.post(
            "/v1/oauth2/revoke",
            data={"client_id": oauth2_client.client_id, "token": "polar_at_u_123"},
        )

        assert response.status_code == 401
        assert response.json()["error"] == "invalid_client"
        saved_token = sync_session.get(OAuth2Token, token.id)
        assert saved_token is not None
        assert saved_token.access_token_revoked_at == 0

    @pytest.mark.parametrize(
        ("token", "status_code"),
        [(None, 400), ("", 200), ("unknown-token", 200)],
    )
    async def test_missing_or_unknown_token(
        self,
        token: str | None,
        status_code: int,
        client: AsyncClient,
        oauth2_client: OAuth2Client,
    ) -> None:
        data = {
            "client_id": oauth2_client.client_id,
            "client_secret": "polar_cs_123",
            "token_type_hint": "unknown",
        }
        if token is not None:
            data["token"] = token

        response = await client.post("/v1/oauth2/revoke", data=data)

        assert response.status_code == status_code
        if token is None:
            assert response.json()["error"] == "invalid_request"

    async def test_cannot_revoke_another_clients_token(
        self,
        save_fixture: SaveFixture,
        sync_session: Session,
        client: AsyncClient,
        oauth2_client: OAuth2Client,
        agent: Agent,
    ) -> None:
        token = await create_oauth2_token(
            save_fixture,
            client=agent.oauth2_client,
            access_token="polar_at_a_other_client",
            refresh_token=None,
            scopes=sorted(UNCLAIMED_AGENT_SCOPES),
            agent=agent,
        )

        response = await client.post(
            "/v1/oauth2/revoke",
            data={
                "client_id": oauth2_client.client_id,
                "client_secret": "polar_cs_123",
                "token": "polar_at_a_other_client",
                "token_type_hint": "unknown",
            },
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_grant"
        saved_token = sync_session.get(OAuth2Token, token.id)
        assert saved_token is not None
        assert saved_token.access_token_revoked_at == 0
        assert saved_token.refresh_token_revoked_at == 0


@pytest.mark.anyio
class TestOAuth2Introspect:
    async def test_hint_cannot_change_expiry(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        oauth2_client: OAuth2Client,
        user: User,
    ) -> None:
        await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="expired-access",
            refresh_token="active-refresh",
            scopes=["openid"],
            user=user,
            issued_at=int(utc_now().timestamp()) - 7200,
            expires_in=3600,
        )
        for token, hint, active in [
            ("expired-access", "refresh_token", False),
            ("active-refresh", "access_token", True),
        ]:
            response = await client.post(
                "/v1/oauth2/introspect",
                data={
                    "client_id": oauth2_client.client_id,
                    "client_secret": "polar_cs_123",
                    "token": token,
                    "token_type_hint": hint,
                },
            )
            assert response.json()["active"] is active

    @pytest.mark.parametrize("token_type", ["access_token", "refresh_token"])
    @pytest.mark.parametrize("hint", ["access_token", "refresh_token", None])
    async def test_finds_token_regardless_of_hint(
        self,
        token_type: str,
        hint: str | None,
        save_fixture: SaveFixture,
        client: AsyncClient,
        oauth2_client: OAuth2Client,
        user: User,
    ) -> None:
        await create_oauth2_token(
            save_fixture,
            client=oauth2_client,
            access_token="polar_at_u_introspect",
            refresh_token="polar_rt_u_introspect",
            scopes=["openid"],
            user=user,
        )
        data = {
            "client_id": oauth2_client.client_id,
            "client_secret": "polar_cs_123",
            "token": "polar_at_u_introspect"
            if token_type == "access_token"
            else "polar_rt_u_introspect",
        }
        if hint is not None:
            data["token_type_hint"] = hint

        response = await client.post("/v1/oauth2/introspect", data=data)

        assert response.status_code == 200
        assert response.json()["active"] is True
        assert response.json()["sub"] == str(user.id)
