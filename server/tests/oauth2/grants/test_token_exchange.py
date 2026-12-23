import time
import uuid
from typing import Any

import httpx2
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx2 import AsyncClient
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.auth.scope import Scope
from polar.config import settings
from polar.kit.crypto import get_token_hash
from polar.kit.db.postgres import Session
from polar.kit.signer import get_signer, sign_jws
from polar.models import FederationPolicy, OAuth2Token, Organization, Platform, User
from polar.oauth2.constants import (
    ACCESS_TOKEN_TYPE,
    ID_TOKEN_TYPE,
    TOKEN_EXCHANGE_GRANT_TYPE,
)
from polar.oauth2.grants import token_exchange
from polar.oauth2.sub_type import SubType
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_federation_policy

KEY_ID = "key-1"
PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
JWKS = {
    "keys": [
        {
            **jwt.algorithms.RSAAlgorithm.to_jwk(
                PRIVATE_KEY.public_key(), as_dict=True
            ),
            "kid": KEY_ID,
        }
    ]
}


def _subject_token(
    policy: FederationPolicy,
    *,
    private_key: rsa.RSAPrivateKey = PRIVATE_KEY,
    include_jti: bool = True,
    **claims: Any,
) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "iss": policy.issuer,
            "sub": policy.subject,
            "aud": policy.audience,
            "iat": now,
            "exp": now + 300,
            **({"jti": str(uuid.uuid4())} if include_jti else {}),
            **claims,
        },
        private_key,
        algorithm="RS256",
        headers={"kid": KEY_ID},
    )


def _resource(organization_id: uuid.UUID) -> str:
    return settings.generate_external_url(f"/v1/organizations/{organization_id}")


def _external_resource(platform_id: uuid.UUID, external_id: str) -> str:
    return settings.generate_external_url(
        f"/v1/platforms/{platform_id}/organizations/external/{external_id}"
    )


def _platform_resource(platform_id: uuid.UUID) -> str:
    return settings.generate_external_url(f"/v1/platforms/{platform_id}")


def _policy_resource(policy: FederationPolicy) -> str:
    if policy.organization_id is not None:
        return _resource(policy.organization_id)
    assert policy.platform_id is not None
    return _platform_resource(policy.platform_id)


def _data(policy: FederationPolicy, **overrides: str) -> dict[str, str]:
    return {
        "grant_type": TOKEN_EXCHANGE_GRANT_TYPE,
        "subject_token": _subject_token(policy),
        "subject_token_type": ID_TOKEN_TYPE,
        "resource": _policy_resource(policy),
        **overrides,
    }


@pytest.fixture(autouse=True)
def jwks(mocker: MockerFixture) -> None:
    mocker.patch.object(
        token_exchange, "_get_jwks", return_value=jwt.PyJWKSet.from_dict(JWKS)
    )


@pytest.fixture
async def federation_policy(
    save_fixture: SaveFixture, organization: Organization
) -> FederationPolicy:
    return await create_federation_policy(save_fixture, organization=organization)


@pytest.mark.anyio
class TestTokenExchangeGrant:
    async def test_valid(
        self,
        client: AsyncClient,
        sync_session: Session,
        federation_policy: FederationPolicy,
    ) -> None:
        response = await client.post("/v1/oauth2/token", data=_data(federation_policy))

        assert response.status_code == 200
        json = response.json()
        assert json["access_token"].startswith("polar_at_o_")
        assert json["issued_token_type"] == ACCESS_TOKEN_TYPE
        assert json["token_type"] == "Bearer"
        assert json["expires_in"] == 3600
        assert json["scope"] == "products:read orders:read"
        assert "refresh_token" not in json

        token = (
            sync_session.execute(
                select(OAuth2Token).where(
                    OAuth2Token.access_token == get_token_hash(json["access_token"])
                )
            )
            .unique()
            .scalar_one()
        )
        assert token.sub_type == SubType.organization
        assert token.organization_id == federation_policy.organization_id
        assert token.client_id == federation_policy.oauth2_client.client_id
        assert token.refresh_token is None
        assert token.nonce is not None

    async def test_subject_token_reused_for_other_policy(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        federation_policy: FederationPolicy,
        organization_second: Organization,
    ) -> None:
        other_policy = await create_federation_policy(
            save_fixture, organization=organization_second
        )
        subject_token = _subject_token(federation_policy)
        response = await client.post(
            "/v1/oauth2/token",
            data=_data(federation_policy, subject_token=subject_token),
        )
        assert response.status_code == 200

        response = await client.post(
            "/v1/oauth2/token",
            data=_data(other_policy, subject_token=subject_token),
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    async def test_long_lived_subject_token(
        self,
        client: AsyncClient,
        sync_session: Session,
        federation_policy: FederationPolicy,
    ) -> None:
        # Past what a 32-bit integer holds
        expires_at = 2**31 + 86400
        subject_token = _subject_token(federation_policy, exp=expires_at)
        response = await client.post(
            "/v1/oauth2/token",
            data=_data(federation_policy, subject_token=subject_token),
        )

        assert response.status_code == 200
        json = response.json()
        assert json["expires_in"] == 3600

        token = (
            sync_session.execute(
                select(OAuth2Token).where(
                    OAuth2Token.access_token == get_token_hash(json["access_token"])
                )
            )
            .unique()
            .scalar_one()
        )
        assert token.subject_token_expires_at is not None
        assert token.subject_token_expires_at >= expires_at

    @pytest.mark.parametrize("include_jti", [True, False])
    async def test_subject_token_reused(
        self,
        client: AsyncClient,
        federation_policy: FederationPolicy,
        include_jti: bool,
    ) -> None:
        subject_token = _subject_token(federation_policy, include_jti=include_jti)
        data = _data(federation_policy, subject_token=subject_token)
        response = await client.post("/v1/oauth2/token", data=data)
        assert response.status_code == 200

        response = await client.post("/v1/oauth2/token", data=data)

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    async def test_narrowed_scope(
        self, client: AsyncClient, federation_policy: FederationPolicy
    ) -> None:
        response = await client.post(
            "/v1/oauth2/token",
            data=_data(federation_policy, scope="orders:read"),
        )

        assert response.status_code == 200
        assert response.json()["scope"] == "orders:read"

    async def test_scope_beyond_policy(
        self, client: AsyncClient, federation_policy: FederationPolicy
    ) -> None:
        response = await client.post(
            "/v1/oauth2/token",
            data=_data(federation_policy, scope="orders:read orders:write"),
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_scope"

    async def test_audience_list(
        self, client: AsyncClient, federation_policy: FederationPolicy
    ) -> None:
        subject_token = _subject_token(
            federation_policy, aud=["other", federation_policy.audience]
        )
        response = await client.post(
            "/v1/oauth2/token",
            data=_data(federation_policy, subject_token=subject_token),
        )

        assert response.status_code == 200

    @pytest.mark.parametrize(
        "claims",
        [
            {"iss": "https://issuer.example.com"},
            {"sub": "repo:acme/app:ref:refs/heads/other"},
            {"aud": "other"},
            {"exp": int(time.time()) - 300},
            {"jti": None},
            {"iat": int(time.time()) + 300},
        ],
    )
    async def test_invalid_claims(
        self,
        claims: dict[str, Any],
        client: AsyncClient,
        federation_policy: FederationPolicy,
    ) -> None:
        subject_token = _subject_token(federation_policy, **claims)
        response = await client.post(
            "/v1/oauth2/token",
            data=_data(federation_policy, subject_token=subject_token),
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    async def test_invalid_signature(
        self, client: AsyncClient, federation_policy: FederationPolicy
    ) -> None:
        subject_token = _subject_token(federation_policy, private_key=OTHER_PRIVATE_KEY)
        response = await client.post(
            "/v1/oauth2/token",
            data=_data(federation_policy, subject_token=subject_token),
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    async def test_symmetric_algorithm(
        self, client: AsyncClient, federation_policy: FederationPolicy
    ) -> None:
        now = int(time.time())
        subject_token = jwt.encode(
            {
                "iss": federation_policy.issuer,
                "sub": federation_policy.subject,
                "aud": federation_policy.audience,
                "iat": now,
                "exp": now + 300,
            },
            "a-shared-secret-of-at-least-32-bytes",
            algorithm="HS256",
            headers={"kid": KEY_ID},
        )
        response = await client.post(
            "/v1/oauth2/token",
            data=_data(federation_policy, subject_token=subject_token),
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    async def test_not_a_jwt(
        self, client: AsyncClient, federation_policy: FederationPolicy
    ) -> None:
        response = await client.post(
            "/v1/oauth2/token",
            data=_data(federation_policy, subject_token="not-a-jwt"),
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    async def test_other_organization(
        self,
        client: AsyncClient,
        federation_policy: FederationPolicy,
        organization_second: Organization,
    ) -> None:
        response = await client.post(
            "/v1/oauth2/token",
            data=_data(federation_policy, resource=_resource(organization_second.id)),
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    async def test_deleted_policy(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        federation_policy = await create_federation_policy(
            save_fixture, organization=organization, deleted_at=None
        )
        federation_policy.set_deleted_at()
        await save_fixture(federation_policy)

        response = await client.post("/v1/oauth2/token", data=_data(federation_policy))

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    @pytest.mark.parametrize(
        "resource",
        [
            "https://example.com/v1/organizations/05c75984-1375-4716-b002-06738ddcba82",
            settings.generate_external_url("/v1/organizations/not-a-uuid"),
            settings.generate_external_url("/v1/organizations/external/acme"),
            _external_resource(uuid.UUID(int=0), ""),
        ],
    )
    async def test_invalid_resource(
        self, resource: str, client: AsyncClient, federation_policy: FederationPolicy
    ) -> None:
        response = await client.post(
            "/v1/oauth2/token", data=_data(federation_policy, resource=resource)
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_target"

    @pytest.mark.parametrize(
        "overrides",
        [
            {"subject_token": ""},
            {"resource": ""},
            {"subject_token_type": "urn:ietf:params:oauth:token-type:saml2"},
            {"requested_token_type": "urn:ietf:params:oauth:token-type:refresh_token"},
        ],
    )
    async def test_invalid_request(
        self,
        overrides: dict[str, str],
        client: AsyncClient,
        federation_policy: FederationPolicy,
    ) -> None:
        response = await client.post(
            "/v1/oauth2/token", data=_data(federation_policy, **overrides)
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"


@pytest.fixture
async def platform_federation_policy(
    save_fixture: SaveFixture, platform: Platform
) -> FederationPolicy:
    return await create_federation_policy(save_fixture, platform=platform)


def _get_token(sync_session: Session, access_token: str) -> OAuth2Token:
    return (
        sync_session.execute(
            select(OAuth2Token).where(
                OAuth2Token.access_token == get_token_hash(access_token)
            )
        )
        .unique()
        .scalar_one()
    )


@pytest.mark.anyio
class TestPlatformTokenExchange:
    @pytest.mark.parametrize("target", ["platform", "organization", "external"])
    async def test_platform_webhook_scopes(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        platform: Platform,
        organization: Organization,
        target: str,
    ) -> None:
        organization.external_id = "merchant_123"
        await save_fixture(organization)
        policy = await create_federation_policy(
            save_fixture,
            platform=platform,
            scope="orders:read platform:webhooks:read platform:webhooks:write",
        )
        resource = _platform_resource(platform.id)
        if target == "organization":
            resource = _resource(organization.id)
        elif target == "external":
            resource = _external_resource(platform.id, "merchant_123")

        response = await client.post(
            "/v1/oauth2/token", data=_data(policy, resource=resource)
        )
        assert response.status_code == 200
        assert response.json()["scope"] == (
            policy.scope if target == "platform" else "orders:read"
        )

        response = await client.post(
            "/v1/oauth2/token",
            data=_data(policy, resource=resource, scope="platform:webhooks:read"),
        )
        if target == "platform":
            assert response.status_code == 200
            assert response.json()["scope"] == "platform:webhooks:read"
        else:
            assert response.status_code == 400
            assert response.json()["error"] == "invalid_scope"

    async def test_platform_token(
        self,
        client: AsyncClient,
        sync_session: Session,
        platform: Platform,
        platform_federation_policy: FederationPolicy,
    ) -> None:
        response = await client.post(
            "/v1/oauth2/token",
            data=_data(
                platform_federation_policy, resource=_platform_resource(platform.id)
            ),
        )

        assert response.status_code == 200
        json = response.json()
        assert json["access_token"].startswith("polar_at_p_")
        assert json["scope"] == "products:read orders:read"
        assert "refresh_token" not in json

        token = _get_token(sync_session, json["access_token"])
        assert token.sub_type == SubType.platform
        assert token.platform_id == platform.id
        assert token.organization_id is None

    async def test_other_platform(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        platform_federation_policy: FederationPolicy,
    ) -> None:
        other_platform = Platform(name="Other Platform")
        await save_fixture(other_platform)

        response = await client.post(
            "/v1/oauth2/token",
            data=_data(
                platform_federation_policy,
                resource=_platform_resource(other_platform.id),
            ),
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    async def test_deleted_platform(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        platform: Platform,
        platform_federation_policy: FederationPolicy,
    ) -> None:
        platform.set_deleted_at()
        await save_fixture(platform)

        response = await client.post(
            "/v1/oauth2/token",
            data=_data(
                platform_federation_policy, resource=_platform_resource(platform.id)
            ),
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    async def test_organization_policy_platform_resource(
        self,
        client: AsyncClient,
        platform: Platform,
        federation_policy: FederationPolicy,
    ) -> None:
        response = await client.post(
            "/v1/oauth2/token",
            data=_data(federation_policy, resource=_platform_resource(platform.id)),
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    async def test_owned_organization(
        self,
        client: AsyncClient,
        sync_session: Session,
        organization: Organization,
        platform_federation_policy: FederationPolicy,
    ) -> None:
        response = await client.post(
            "/v1/oauth2/token",
            data=_data(platform_federation_policy, resource=_resource(organization.id)),
        )

        assert response.status_code == 200
        json = response.json()
        assert json["access_token"].startswith("polar_at_o_")

        token = _get_token(sync_session, json["access_token"])
        assert token.sub_type == SubType.organization
        assert token.organization_id == organization.id
        assert token.platform_id is None

    async def test_organization_of_other_platform(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization_second: Organization,
        platform_federation_policy: FederationPolicy,
    ) -> None:
        organization_second.platform = Platform(name="Other Platform")
        await save_fixture(organization_second)

        response = await client.post(
            "/v1/oauth2/token",
            data=_data(
                platform_federation_policy, resource=_resource(organization_second.id)
            ),
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    async def test_organization_without_platform(
        self,
        client: AsyncClient,
        organization_second: Organization,
        platform_federation_policy: FederationPolicy,
    ) -> None:
        response = await client.post(
            "/v1/oauth2/token",
            data=_data(
                platform_federation_policy, resource=_resource(organization_second.id)
            ),
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    async def test_owned_organization_external_id(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        sync_session: Session,
        organization: Organization,
        platform: Platform,
        platform_federation_policy: FederationPolicy,
    ) -> None:
        organization.external_id = "acme"
        await save_fixture(organization)

        response = await client.post(
            "/v1/oauth2/token",
            data=_data(
                platform_federation_policy,
                resource=_external_resource(platform.id, "acme"),
            ),
        )

        assert response.status_code == 200
        json = response.json()
        assert json["access_token"].startswith("polar_at_o_")

        token = _get_token(sync_session, json["access_token"])
        assert token.sub_type == SubType.organization
        assert token.organization_id == organization.id

    async def test_external_id_of_other_platform(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization_second: Organization,
        platform: Platform,
        platform_federation_policy: FederationPolicy,
    ) -> None:
        organization_second.platform = Platform(name="Other Platform")
        organization_second.external_id = "acme"
        await save_fixture(organization_second)

        response = await client.post(
            "/v1/oauth2/token",
            data=_data(
                platform_federation_policy,
                resource=_external_resource(platform.id, "acme"),
            ),
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    async def test_wrong_platform_for_external_id(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        platform_federation_policy: FederationPolicy,
    ) -> None:
        organization.external_id = "acme"
        await save_fixture(organization)

        response = await client.post(
            "/v1/oauth2/token",
            data=_data(
                platform_federation_policy,
                resource=_external_resource(uuid.uuid4(), "acme"),
            ),
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    async def test_organization_policy_external_id(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        platform: Platform,
        federation_policy: FederationPolicy,
    ) -> None:
        organization.external_id = "acme"
        await save_fixture(organization)

        response = await client.post(
            "/v1/oauth2/token",
            data=_data(
                federation_policy, resource=_external_resource(platform.id, "acme")
            ),
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"


async def _exchange(
    client: AsyncClient, token: str, resource: str, scope: str = "products:read"
) -> httpx2.Response:
    return await client.post(
        "/v1/oauth2/token",
        data={
            "grant_type": TOKEN_EXCHANGE_GRANT_TYPE,
            "subject_token_type": ID_TOKEN_TYPE,
            "subject_token": token,
            "resource": resource,
            "scope": scope,
        },
    )


@pytest.mark.anyio
@pytest.mark.auth(AuthSubjectFixture(scopes={Scope.identity_tokens_write}))
class TestCLIIdentityTokenExchange:
    async def test_discovery(self, client: AsyncClient, cli_issuer: str) -> None:
        response = await client.get(f"{cli_issuer}/.well-known/openid-configuration")
        discovery = response.json()
        assert discovery["issuer"] == cli_issuer
        assert discovery["jwks_uri"] == f"{cli_issuer}/.well-known/jwks.json"
        assert Scope.identity_tokens_write not in discovery["scopes_supported"]

    @pytest.mark.parametrize("target", ["platform", "organization", "external"])
    async def test_exchange(
        self,
        client: AsyncClient,
        cli_user: User,
        cli_issuer: str,
        save_fixture: SaveFixture,
        organization: Organization,
        platform: Platform,
        target: str,
    ) -> None:
        await create_federation_policy(
            save_fixture,
            organization=organization if target == "organization" else None,
            platform=None if target == "organization" else platform,
            issuer=cli_issuer,
            audience=cli_issuer,
            subject=str(cli_user.id),
        )
        resource = _platform_resource(platform.id)
        if target == "organization":
            resource = _resource(organization.id)
        elif target == "external":
            organization.external_id = "acme"
            await save_fixture(organization)
            resource = _external_resource(platform.id, "acme")

        token = (await client.post("/v1/cli/identity-token")).json()["id_token"]
        unsigned = token.rsplit(".", 1)[0]
        forged = await _exchange(client, f"{unsigned}.AAAA", resource)
        assert forged.json()["error"] == "invalid_request"

        response = await _exchange(client, token, resource, "orders:write")
        assert response.json()["error"] == "invalid_scope"

        response = await _exchange(client, token, resource)
        assert response.status_code == 200
        access = response.json()
        assert access["expires_in"] == 3600
        assert access["scope"] == "products:read"
        assert "refresh_token" not in access
        assert access["access_token"].startswith(
            "polar_at_p_" if target == "platform" else "polar_at_o_"
        )
        replay = await _exchange(client, token, resource)
        assert replay.json()["error"] == "invalid_request"

    async def test_requires_matching_live_policy(
        self,
        client: AsyncClient,
        cli_user: User,
        cli_issuer: str,
        organization: Organization,
        save_fixture: SaveFixture,
    ) -> None:
        resource = _resource(organization.id)
        token = (await client.post("/v1/cli/identity-token")).json()["id_token"]
        assert (await _exchange(client, token, resource)).status_code == 400
        policy = await create_federation_policy(
            save_fixture,
            organization=organization,
            issuer=cli_issuer,
            audience=cli_issuer,
            subject=str(uuid.uuid4()),
        )
        assert (await _exchange(client, token, resource)).status_code == 400
        policy.subject = str(cli_user.id)
        policy.set_deleted_at()
        await save_fixture(policy)
        assert (await _exchange(client, token, resource)).status_code == 400

    @pytest.mark.parametrize(
        "overrides",
        [
            pytest.param({"type": None}, id="login-id-token"),
            {"type": "agent_identity_assertion"},
            {"type": "other"},
            {"aud": "another-client"},
            {"jti": None},
            {"exp": 1},
        ],
    )
    async def test_invalid_assertion_despite_matching_policy(
        self,
        client: AsyncClient,
        cli_issuer: str,
        cli_user: User,
        organization: Organization,
        save_fixture: SaveFixture,
        overrides: dict[str, Any],
    ) -> None:
        now = int(time.time())
        claims = {
            "iss": cli_issuer,
            "sub": str(cli_user.id),
            "aud": cli_issuer,
            "type": "user_identity_assertion",
            "iat": now,
            "exp": now + 300,
            "jti": str(uuid.uuid4()),
            **overrides,
        }
        claims = {key: value for key, value in claims.items() if value is not None}
        await create_federation_policy(
            save_fixture,
            organization=organization,
            issuer=cli_issuer,
            audience=claims["aud"],
            subject=str(cli_user.id),
        )
        token = sign_jws(claims, get_signer())
        response = await _exchange(client, token, _resource(organization.id))
        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"

    async def test_other_environment(
        self,
        client: AsyncClient,
        cli_issuer: str,
        other_cli_issuer: str,
        monkeypatch: pytest.MonkeyPatch,
        cli_user: User,
        organization: Organization,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
    ) -> None:
        token = (await client.post("/v1/cli/identity-token")).json()["id_token"]
        await create_federation_policy(
            save_fixture,
            organization=organization,
            issuer=cli_issuer,
            audience=cli_issuer,
            subject=str(cli_user.id),
        )
        monkeypatch.setattr(settings, "BASE_URL", other_cli_issuer)
        fetch = mocker.patch.object(token_exchange, "_get_jwks")
        response = await _exchange(client, token, _resource(organization.id))
        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"
        fetch.assert_not_called()


ISSUER = "https://issuer.example.com"


def _mock_issuer(mocker: MockerFixture, discovery: dict[str, Any]) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/.well-known/openid-configuration":
            return httpx2.Response(200, json=discovery)
        return httpx2.Response(200, json=JWKS)

    mocker.patch.object(
        token_exchange,
        "SSRFSafeTransport",
        return_value=httpx2.MockTransport(handler),
    )


@pytest.mark.anyio
class TestFetchJWKS:
    async def test_valid(self, mocker: MockerFixture) -> None:
        _mock_issuer(mocker, {"issuer": ISSUER, "jwks_uri": f"{ISSUER}/jwks"})

        assert await token_exchange._fetch_jwks(ISSUER) == JWKS

    @pytest.mark.parametrize(
        ("discovery", "error"),
        [
            (
                {"issuer": "https://other.example.com", "jwks_uri": f"{ISSUER}/jwks"},
                "doesn't belong to the issuer",
            ),
            (
                {"issuer": ISSUER, "jwks_uri": "http://issuer.example.com/jwks"},
                "Not an HTTPS URL",
            ),
            ({"issuer": ISSUER}, "Not an HTTPS URL"),
        ],
    )
    async def test_invalid_discovery(
        self, discovery: dict[str, Any], error: str, mocker: MockerFixture
    ) -> None:
        _mock_issuer(mocker, discovery)

        with pytest.raises(ValueError, match=error):
            await token_exchange._fetch_jwks(ISSUER)

    async def test_insecure_issuer(self) -> None:
        with pytest.raises(ValueError, match="Not an HTTPS URL"):
            await token_exchange._fetch_jwks("http://issuer.example.com")


class TestGetSigningKey:
    def test_rotated_key(self, mocker: MockerFixture) -> None:
        mocker.stopall()
        rotated = {"keys": [{**JWKS["keys"][0], "kid": "key-2"}]}
        fetch = mocker.patch.object(
            token_exchange, "_fetch_jwks", side_effect=[JWKS, rotated, rotated]
        )
        mocker.patch.dict(token_exchange._jwks_cache, clear=True)
        monotonic = mocker.patch("time.monotonic")

        monotonic.return_value = 1000
        assert token_exchange._get_signing_key(ISSUER, KEY_ID).key_id == KEY_ID
        with pytest.raises(KeyError):
            token_exchange._get_signing_key(ISSUER, "key-2")
        assert fetch.call_count == 1

        monotonic.return_value = 1000 + token_exchange.JWKS_MIN_REFRESH
        assert token_exchange._get_signing_key(ISSUER, "key-2").key_id == "key-2"
        assert fetch.call_count == 2
