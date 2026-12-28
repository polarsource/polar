import uuid

import pytest
from httpx2 import AsyncClient

from polar.models import Organization, OrganizationSSOConnection
from polar.models.organization_sso_connection import (
    OIDCAuthMethod,
    OIDCConfiguration,
    OrganizationSSOConnectionType,
)
from tests.fixtures.database import SaveFixture


async def create_sso_connection(
    save_fixture: SaveFixture,
    organization: Organization,
    *,
    enabled: bool = True,
    name: str | None = None,
) -> OrganizationSSOConnection:
    configuration: OIDCConfiguration = {
        "issuer": "https://idp.example.com",
        "client_id": "client-id",
        "auth_method": OIDCAuthMethod.client_secret,
        "authorization_parameters": {},
    }
    organization.feature_settings = {
        **organization.feature_settings,
        "sso_enabled": True,
    }
    await save_fixture(organization)
    id = OrganizationSSOConnection.generate_id()
    connection = OrganizationSSOConnection(
        id=id,
        client_secret_encrypted=await OrganizationSSOConnection.encrypt_client_secret(
            id, "secret"
        ),
        organization=organization,
        type=OrganizationSSOConnectionType.oidc,
        configuration=configuration,
        enabled=enabled,
        name=name,
    )
    await save_fixture(connection)
    return connection


@pytest.mark.anyio
class TestStart:
    async def test_unknown_slug(self, client: AsyncClient) -> None:
        response = await client.post("/v1/auth/does-not-exist/start", json={})
        assert response.status_code == 404

    async def test_exposes_enabled_sso_connections(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        enabled = await create_sso_connection(
            save_fixture, organization, name="Acme SSO"
        )
        await create_sso_connection(save_fixture, organization, enabled=False)

        response = await client.post(f"/v1/auth/{organization.slug}/start", json={})

        assert response.status_code == 201
        sso_factors = [
            factor
            for factor in response.json()["available_factors"]
            if factor["type"] == "sso"
        ]
        assert [factor["connection_id"] for factor in sso_factors] == [str(enabled.id)]
        assert sso_factors[0]["name"] == "Acme SSO"

        assert {f["type"] for f in response.json()["available_factors"]} == {
            "sso",
            "apple",
            "google",
            "github",
            "email_otp",
        }

    async def test_feature_disabled(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        login_client: AsyncClient,
    ) -> None:
        await create_sso_connection(save_fixture, organization)
        organization.feature_settings = {"sso_enabled": False}
        await save_fixture(organization)
        response = await login_client.post(
            f"/v1/auth/{organization.slug}/start", json={}
        )
        assert {f["type"] for f in response.json()["available_factors"]} == {
            "apple",
            "google",
            "github",
            "email_otp",
        }

    async def test_enforced_sso_on_global_routes(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        login_client: AsyncClient,
    ) -> None:
        connection = await create_sso_connection(save_fixture, organization)
        organization.sso_enforced = True
        await save_fixture(organization)
        start = await login_client.post(f"/v1/auth/{organization.slug}/start", json={})
        status = await login_client.get("/v1/auth/status")
        assert status.json() == start.json()
        assert [f["connection_id"] for f in status.json()["available_factors"]] == [
            str(connection.id)
        ]
        response = await login_client.get("/v1/auth/google/authorize")
        assert "error=" in response.headers["location"]

    async def test_enforced_without_enabled_connections(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        login_client: AsyncClient,
    ) -> None:
        organization.sso_enforced = True
        await create_sso_connection(save_fixture, organization, enabled=False)
        start = await login_client.post(f"/v1/auth/{organization.slug}/start", json={})
        assert start.status_code == 404

    async def test_enforcement_change_invalidates_session(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        login_client: AsyncClient,
    ) -> None:
        await create_sso_connection(save_fixture, organization)
        start = await login_client.post(f"/v1/auth/{organization.slug}/start", json={})
        assert start.status_code == 201
        organization.sso_enforced = True
        await save_fixture(organization)
        status = await login_client.get("/v1/auth/status")
        assert status.status_code == 401
        assert status.json()["error"] == "InvalidAuthenticationSession"
        organization.sso_enforced = False
        await save_fixture(organization)
        assert (await login_client.get("/v1/auth/status")).status_code == 401


@pytest.mark.anyio
class TestAuthorize:
    @pytest.mark.parametrize("kind", ["unknown", "disabled", "other_organization"])
    async def test_unavailable_connection(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        login_client: AsyncClient,
        kind: str,
    ) -> None:
        connection = await create_sso_connection(
            save_fixture,
            organization_second if kind == "other_organization" else organization,
            enabled=kind != "disabled",
        )
        connection_id = uuid.uuid4() if kind == "unknown" else connection.id
        await login_client.post(f"/v1/auth/{organization.slug}/start", json={})
        response = await login_client.get(
            f"/v1/auth/{organization.slug}/sso/{connection_id}/authorize"
        )
        assert response.status_code == 404
