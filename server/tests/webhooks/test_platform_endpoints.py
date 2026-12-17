import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.auth.models import AuthSubject
from polar.auth.scope import Scope
from polar.models import (
    Organization,
    Platform,
    WebhookDelivery,
    WebhookEndpoint,
    WebhookEvent,
)
from polar.models.webhook_endpoint import WebhookEventType, WebhookFormat
from polar.version import V2026_10, V2027_01
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import webhook_endpoint_secret

ENDPOINTS = "/v1/platforms/webhooks/endpoints"
DELIVERIES = "/v1/platforms/webhooks/deliveries"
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


@pytest.fixture
async def platform_event(
    save_fixture: SaveFixture,
    platform_endpoint: WebhookEndpoint,
    organization: Organization,
) -> WebhookEvent:
    event = WebhookEvent(
        webhook_endpoint=platform_endpoint,
        organization=organization,
        type=WebhookEventType.subscription_created,
        payload="{}",
        api_version=V2027_01,
    )
    await save_fixture(event)
    delivery = WebhookDelivery(
        webhook_endpoint=platform_endpoint,
        webhook_event=event,
        organization=organization,
        platform=platform_endpoint.platform,
        succeeded=True,
    )
    await save_fixture(delivery)
    return event


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
class TestPlatformDeliveries:
    @pytest.mark.auth(WRITE)
    async def test_another_platform_cannot_read_or_replay(
        self,
        client: AsyncClient,
        platform_event: WebhookEvent,
        auth_subject: AuthSubject[Platform],
        save_fixture: SaveFixture,
        mocker: MockerFixture,
    ) -> None:
        other = Platform(name="Another platform")
        await save_fixture(other)
        auth_subject.subject = other
        enqueue = mocker.patch("polar.webhook.service.enqueue_job")
        response = await client.get(DELIVERIES)
        assert response.status_code == 200
        assert response.json()["items"] == []
        replay = await client.post(
            f"/v1/platforms/webhooks/events/{platform_event.id}/redeliver"
        )
        assert replay.status_code == 404
        enqueue.assert_not_called()

    @pytest.mark.auth(WRITE)
    async def test_list_and_redeliver(
        self,
        client: AsyncClient,
        platform_event: WebhookEvent,
        webhook_delivery: WebhookDelivery,
        mocker: MockerFixture,
    ) -> None:
        response = await client.get(DELIVERIES)
        assert response.status_code == 200
        [item] = response.json()["items"]
        assert item["webhook_event"]["id"] == str(platform_event.id)
        filtered = await client.get(
            DELIVERIES,
            params={"endpoint_id": str(webhook_delivery.webhook_endpoint_id)},
        )
        assert filtered.json()["pagination"]["total_count"] == 0
        enqueue = mocker.patch("polar.webhook.service.enqueue_job")
        for event_id, expected in (
            (webhook_delivery.webhook_event_id, 404),
            (platform_event.id, 202),
        ):
            result = await client.post(
                f"/v1/platforms/webhooks/events/{event_id}/redeliver"
            )
            assert result.status_code == expected
        enqueue.assert_called_once_with(
            "webhook_event.send", webhook_event_id=platform_event.id, redeliver=True
        )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization"),
        AuthSubjectFixture(subject="platform"),
    )
    async def test_invisible_on_organization_routes(
        self, client: AsyncClient, platform_event: WebhookEvent, mocker: MockerFixture
    ) -> None:
        enqueue = mocker.patch("polar.webhook.service.enqueue_job")
        assert (await client.get("/v1/webhooks/endpoints")).json()["items"] == []
        assert (
            await client.get(
                f"/v1/webhooks/endpoints/{platform_event.webhook_endpoint_id}"
            )
        ).status_code == 404
        assert (await client.get("/v1/webhooks/deliveries")).json()["items"] == []
        assert (
            await client.post(f"/v1/webhooks/events/{platform_event.id}/redeliver")
        ).status_code == 404
        enqueue.assert_not_called()
