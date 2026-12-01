import pytest
from authlib.oauth2.rfc7523.jwt_bearer import JWT_BEARER_GRANT_TYPE
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.auth.scope import SCOPES_SUPPORTED
from polar.oauth2.constants import CLAIM_GRANT_TYPE, ISSUER


@pytest.mark.anyio
async def test_jwks(client: AsyncClient) -> None:
    response = await client.get("/.well-known/jwks.json")

    assert response.status_code == 200
    json = response.json()

    assert len(json["keys"]) > 0
    for key in json["keys"]:
        assert "kid" in key
        assert "d" not in key


@pytest.mark.anyio
@pytest.mark.parametrize(
    "path",
    [
        "/.well-known/openid-configuration",
        "/.well-known/oauth-authorization-server",
    ],
)
async def test_authorization_server_metadata(client: AsyncClient, path: str) -> None:
    response = await client.get(path)

    assert response.status_code == 200

    json = response.json()
    assert len(json["revocation_endpoint_auth_methods_supported"]) > 0
    assert len(json["introspection_endpoint_auth_methods_supported"]) > 0
    assert len(json["code_challenge_methods_supported"]) > 0
    assert json["authorization_response_iss_parameter_supported"] is True
    assert json["id_token_signing_alg_values_supported"] == ["RS256"]


@pytest.mark.anyio
async def test_authorization_server_metadata_with_both_signers(
    client: AsyncClient, mocker: MockerFixture
) -> None:
    mocker.patch(
        "polar.oauth2.metadata.get_signers_by_algorithm",
        return_value={"ES256": mocker.sentinel.es256, "RS256": mocker.sentinel.rs256},
    )

    response = await client.get("/.well-known/openid-configuration")

    assert response.status_code == 200
    assert response.json()["id_token_signing_alg_values_supported"] == [
        "RS256",
        "ES256",
    ]


@pytest.mark.anyio
async def test_authorization_server_metadata_agent_sign_up(
    client: AsyncClient,
) -> None:
    response = await client.get("/.well-known/oauth-authorization-server")

    assert response.status_code == 200
    json = response.json()
    assert JWT_BEARER_GRANT_TYPE in json["grant_types_supported"]
    assert CLAIM_GRANT_TYPE in json["grant_types_supported"]
    assert json["agent_auth"] == {
        "skill": "http://test/auth.md",
        "identity_endpoint": "http://test/v1/agent/identity",
        "claim_endpoint": "http://test/v1/agent/identity/claim",
        "identity_types_supported": ["anonymous"],
    }


@pytest.mark.anyio
class TestProtectedResourceMetadata:
    async def test_valid(self, client: AsyncClient) -> None:
        response = await client.get("/.well-known/oauth-protected-resource")

        assert response.status_code == 200
        json = response.json()
        assert json["resource"] == ISSUER
        assert json["authorization_servers"] == [ISSUER]
        assert json["scopes_supported"] == SCOPES_SUPPORTED
        assert json["bearer_methods_supported"] == ["header"]


UNAUTHORIZED_HEADERS = [
    pytest.param({}, id="no token"),
    pytest.param({"Authorization": "Bearer polar_at_u_invalid"}, id="bad token"),
]


@pytest.mark.anyio
class TestUnauthorizedChallenge:
    @pytest.mark.parametrize("headers", UNAUTHORIZED_HEADERS)
    async def test_points_to_protected_resource_metadata(
        self, client: AsyncClient, headers: dict[str, str]
    ) -> None:
        response = await client.get("/v1/oauth2/userinfo", headers=headers)

        assert response.status_code == 401
        assert (
            f'resource_metadata="{ISSUER}/.well-known/oauth-protected-resource"'
            in response.headers["WWW-Authenticate"]
        )
