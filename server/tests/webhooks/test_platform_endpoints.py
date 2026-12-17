import pytest
from httpx2 import AsyncClient

from polar.auth.models import AuthSubject
from polar.auth.scope import Scope
from polar.models import (
    Organization,
    Platform,
    WebhookEndpoint,
)
from polar.models.webhook_endpoint import WebhookFormat
from polar.version import V2026_10, V2027_01
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import webhook_endpoint_secret

ENDPOINTS = "/v1/platforms/webhooks/endpoints"
CREATE = {"url": "https://example.com/webhooks", "events": ["order.paid"]}
READ = AuthSubjectFixture(subject="platform", scopes={Scope.platform_webhooks_read})
WRITE = AuthSubjectFixture(subject="platform", scopes={Scope.platform_webhooks_write})


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
class TestPlatformWebhookEndpoints:
    @pytest.mark.auth(WRITE)
    async def test_manage_endpoint(
        self, client: AsyncClient, platform: Platform
    ) -> None:
        created = await client.post(ENDPOINTS, json=CREATE)
        assert created.status_code == 201
        data = created.json()
        assert data["platform_id"] == str(platform.id)
        assert data["api_version"] == "2027-01"
        assert data["format"] == "raw"
        assert data["secret"].startswith("whsec_")
        url = f"{ENDPOINTS}/{data['id']}"
        endpoint = await client.get(url)
        assert endpoint.status_code == 200
        assert "secret" not in endpoint.json()
        updated = await client.patch(url, json={"name": "Orders", "enabled": False})
        assert updated.status_code == 200
        assert updated.json()["name"] == "Orders"
        assert updated.json()["enabled"] is False
        assert updated.json()["events"] == ["order.paid"]
        rotated = await client.patch(f"{url}/secret")
        assert rotated.status_code == 200
        assert rotated.json()["secret"] != data["secret"]
        assert (await client.delete(url)).status_code == 204
        assert (await client.get(url)).status_code == 404
        assert (await client.get(ENDPOINTS)).json()["items"] == []

    @pytest.mark.auth(READ)
    async def test_read_only(
        self,
        client: AsyncClient,
        platform_endpoint: WebhookEndpoint,
        webhook_endpoint_organization: WebhookEndpoint,
    ) -> None:
        response = await client.get(ENDPOINTS)
        assert response.status_code == 200
        [endpoint] = response.json()["items"]
        assert endpoint["id"] == str(platform_endpoint.id)
        assert "secret" not in endpoint
        assert (await client.post(ENDPOINTS, json=CREATE)).status_code == 403
        assert (
            await client.patch(f"{ENDPOINTS}/{platform_endpoint.id}/secret")
        ).status_code == 403
        assert (
            await client.get(f"{ENDPOINTS}/{webhook_endpoint_organization.id}")
        ).status_code == 404

    @pytest.mark.auth(WRITE)
    async def test_other_platform(
        self, client: AsyncClient, save_fixture: SaveFixture
    ) -> None:
        other = WebhookEndpoint(
            platform=Platform(name="Another platform"),
            url="https://example.com/other",
            format=WebhookFormat.raw,
            api_version=V2027_01,
            **await webhook_endpoint_secret("secret"),
        )
        await save_fixture(other)
        url = f"{ENDPOINTS}/{other.id}"
        assert (await client.get(ENDPOINTS)).json()["items"] == []
        assert (await client.get(url)).status_code == 404
        assert (await client.patch(url, json={"enabled": False})).status_code == 404
        assert (await client.patch(f"{url}/secret")).status_code == 404
        assert (await client.delete(url)).status_code == 404

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization"),
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="agent"),
    )
    async def test_wrong_subject(self, client: AsyncClient) -> None:
        assert (await client.get(ENDPOINTS)).status_code == 401

    @pytest.mark.auth(
        AuthSubjectFixture(subject="platform", scopes={Scope.webhooks_write})
    )
    async def test_organization_scope(self, client: AsyncClient) -> None:
        assert (await client.get(ENDPOINTS)).status_code == 403

    @pytest.mark.auth(WRITE)
    async def test_downscoped(
        self,
        client: AsyncClient,
        auth_subject: AuthSubject[Platform],
        organization: Organization,
    ) -> None:
        auth_subject.organization_ids = frozenset({organization.id})
        assert (await client.get(ENDPOINTS)).status_code == 403
        assert (await client.post(ENDPOINTS, json=CREATE)).status_code == 403

    @pytest.mark.auth(WRITE)
    async def test_cannot_choose_owner_or_private_url(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        for field in (
            {"organization_id": str(organization.id)},
            {"platform_id": str(organization.id)},
            {"url": "https://127.0.0.1"},
            {"format": "mcp"},
        ):
            response = await client.post(ENDPOINTS, json={**CREATE, **field})
            assert response.status_code == 422

    @pytest.mark.auth(WRITE)
    @pytest.mark.api_version(V2026_10)
    async def test_previous_version(self, client: AsyncClient) -> None:
        assert (await client.get(ENDPOINTS)).status_code == 404
