import uuid
from collections.abc import AsyncGenerator

import httpx2
import pytest

from polar.backoffice.app import app as backoffice_app
from polar.backoffice.dependencies import get_admin
from polar.models import Organization, Platform, WebhookEndpoint
from polar.models.backoffice_user_session import BackofficeUserSession
from polar.models.webhook_endpoint import WebhookFormat
from polar.postgres import AsyncSession, get_db_read_session, get_db_session
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import webhook_endpoint_secret


@pytest.fixture
async def backoffice_client(
    session: AsyncSession, backoffice_user_session: BackofficeUserSession
) -> AsyncGenerator[httpx2.AsyncClient]:
    backoffice_app.dependency_overrides[get_db_session] = lambda: session
    backoffice_app.dependency_overrides[get_db_read_session] = lambda: session
    backoffice_app.dependency_overrides[get_admin] = lambda: backoffice_user_session
    try:
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=backoffice_app),
            base_url="http://test",
        ) as client:
            yield client
    finally:
        backoffice_app.dependency_overrides.pop(get_db_session, None)
        backoffice_app.dependency_overrides.pop(get_db_read_session, None)
        backoffice_app.dependency_overrides.pop(get_admin, None)


@pytest.fixture
async def platform_endpoint(save_fixture: SaveFixture) -> WebhookEndpoint:
    endpoint = WebhookEndpoint(
        platform=Platform(name="Acme Partner"),
        url="https://example.com/partner-hook",
        format=WebhookFormat.raw,
        enabled=True,
        **await webhook_endpoint_secret("secret"),
    )
    await save_fixture(endpoint)
    return endpoint


@pytest.fixture
async def organization_endpoint(
    save_fixture: SaveFixture, organization: Organization
) -> WebhookEndpoint:
    endpoint = WebhookEndpoint(
        organization_id=organization.id,
        url="https://example.com/merchant-hook",
        format=WebhookFormat.raw,
        **await webhook_endpoint_secret("secret"),
    )
    await save_fixture(endpoint)
    return endpoint


@pytest.mark.anyio
class TestList:
    async def test_identifies_both_owners(
        self,
        backoffice_client: httpx2.AsyncClient,
        platform_endpoint: WebhookEndpoint,
        organization_endpoint: WebhookEndpoint,
    ) -> None:
        response = await backoffice_client.get("/webhooks/")

        assert response.status_code == 200
        assert ">Platform<" in response.text
        assert "Acme Partner" in response.text
        assert (
            f"/platforms/{platform_endpoint.platform_id}/federation-policies"
            in response.text
        )
        assert ">Organization<" in response.text
        assert (
            f"/organizations/{organization_endpoint.organization_id}" in response.text
        )

    @pytest.mark.parametrize("by_id", [False, True])
    async def test_search_platform(
        self,
        backoffice_client: httpx2.AsyncClient,
        platform_endpoint: WebhookEndpoint,
        organization_endpoint: WebhookEndpoint,
        by_id: bool,
    ) -> None:
        query = str(platform_endpoint.platform_id) if by_id else "acme"
        response = await backoffice_client.get("/webhooks/", params={"query": query})

        assert response.status_code == 200
        assert platform_endpoint.url in response.text
        assert organization_endpoint.url not in response.text


@pytest.mark.anyio
class TestGet:
    async def test_platform_webhook_is_read_only(
        self,
        backoffice_client: httpx2.AsyncClient,
        platform_endpoint: WebhookEndpoint,
    ) -> None:
        response = await backoffice_client.get(f"/webhooks/{platform_endpoint.id}")

        assert response.status_code == 200
        assert ">Platform<" in response.text
        assert "Acme Partner" in response.text
        assert (
            f"/platforms/{platform_endpoint.platform_id}/federation-policies"
            in response.text
        )
        assert "Enabled" in response.text
        assert "confirm-toggle-enabled" not in response.text

    async def test_organization_webhook_remains_editable(
        self,
        backoffice_client: httpx2.AsyncClient,
        organization_endpoint: WebhookEndpoint,
        organization: Organization,
    ) -> None:
        response = await backoffice_client.get(f"/webhooks/{organization_endpoint.id}")

        assert response.status_code == 200
        assert ">Organization<" in response.text
        assert organization.slug is not None
        assert organization.slug in response.text
        assert f"/organizations/{organization.id}" in response.text
        assert (
            f"/webhooks/{organization_endpoint.id}/confirm-toggle-enabled"
            in response.text
        )


@pytest.mark.anyio
class TestToggleEnabled:
    @pytest.mark.parametrize(
        ("method", "action"),
        [("GET", "confirm-toggle-enabled"), ("POST", "toggle-enabled")],
    )
    async def test_rejects_platform_webhook(
        self,
        backoffice_client: httpx2.AsyncClient,
        platform_endpoint: WebhookEndpoint,
        session: AsyncSession,
        method: str,
        action: str,
    ) -> None:
        response = await backoffice_client.request(
            method, f"/webhooks/{platform_endpoint.id}/{action}"
        )

        assert response.status_code == 404
        await session.refresh(platform_endpoint)
        assert platform_endpoint.enabled is True

    async def test_toggle_unknown_endpoint_returns_404(
        self, backoffice_client: httpx2.AsyncClient
    ) -> None:
        response = await backoffice_client.post(
            f"/webhooks/{uuid.uuid4()}/toggle-enabled"
        )

        assert response.status_code == 404

    async def test_enable_with_valid_url_succeeds(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        endpoint = WebhookEndpoint(
            url="https://example.com/hook",
            format=WebhookFormat.raw,
            organization_id=organization.id,
            **await webhook_endpoint_secret("foobar"),
            enabled=False,
        )
        await save_fixture(endpoint)

        response = await backoffice_client.post(
            f"/webhooks/{endpoint.id}/toggle-enabled"
        )

        assert response.status_code == 200
        assert "Webhook enabled successfully" in response.text
        await session.refresh(endpoint)
        assert endpoint.enabled is True

    async def test_disable_with_valid_url_succeeds(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        endpoint = WebhookEndpoint(
            url="https://example.com/hook",
            format=WebhookFormat.raw,
            organization_id=organization.id,
            **await webhook_endpoint_secret("foobar"),
            enabled=True,
        )
        await save_fixture(endpoint)

        response = await backoffice_client.post(
            f"/webhooks/{endpoint.id}/toggle-enabled"
        )

        assert response.status_code == 200
        assert "Webhook disabled successfully" in response.text
        await session.refresh(endpoint)
        assert endpoint.enabled is False

    async def test_reject_enable_with_localhost_url(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        endpoint = WebhookEndpoint(
            url="https://127.0.0.1/hook",
            format=WebhookFormat.raw,
            organization_id=organization.id,
            **await webhook_endpoint_secret("foobar"),
            enabled=False,
        )
        await save_fixture(endpoint)

        response = await backoffice_client.post(
            f"/webhooks/{endpoint.id}/toggle-enabled"
        )

        assert response.status_code == 200
        assert (
            "Cannot enable a webhook with a localhost or private IP URL"
            in response.text
        )
        assert "alert-error" in response.text
        await session.refresh(endpoint)
        assert endpoint.enabled is False

    async def test_reject_enable_with_private_ip_url(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        endpoint = WebhookEndpoint(
            url="https://10.0.0.1/hook",
            format=WebhookFormat.raw,
            organization_id=organization.id,
            **await webhook_endpoint_secret("foobar"),
            enabled=False,
        )
        await save_fixture(endpoint)

        response = await backoffice_client.post(
            f"/webhooks/{endpoint.id}/toggle-enabled"
        )

        assert response.status_code == 200
        assert (
            "Cannot enable a webhook with a localhost or private IP URL"
            in response.text
        )
        await session.refresh(endpoint)
        assert endpoint.enabled is False

    async def test_reject_enable_with_ipv6_loopback_url(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        endpoint = WebhookEndpoint(
            url="https://[::1]/hook",
            format=WebhookFormat.raw,
            organization_id=organization.id,
            **await webhook_endpoint_secret("foobar"),
            enabled=False,
        )
        await save_fixture(endpoint)

        response = await backoffice_client.post(
            f"/webhooks/{endpoint.id}/toggle-enabled"
        )

        assert response.status_code == 200
        assert (
            "Cannot enable a webhook with a localhost or private IP URL"
            in response.text
        )
        await session.refresh(endpoint)
        assert endpoint.enabled is False

    async def test_reject_enable_with_invalid_hostname(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        endpoint = WebhookEndpoint(
            url="https://exa\u2014mple.com/hook",
            format=WebhookFormat.raw,
            organization_id=organization.id,
            **await webhook_endpoint_secret("foobar"),
            enabled=False,
        )
        await save_fixture(endpoint)

        response = await backoffice_client.post(
            f"/webhooks/{endpoint.id}/toggle-enabled"
        )

        assert response.status_code == 200
        assert (
            "Cannot enable a webhook with a localhost or private IP URL"
            in response.text
        )
        await session.refresh(endpoint)
        assert endpoint.enabled is False

    async def test_disable_with_localhost_url_succeeds(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        endpoint = WebhookEndpoint(
            url="https://127.0.0.1/hook",
            format=WebhookFormat.raw,
            organization_id=organization.id,
            **await webhook_endpoint_secret("foobar"),
            enabled=True,
        )
        await save_fixture(endpoint)

        response = await backoffice_client.post(
            f"/webhooks/{endpoint.id}/toggle-enabled"
        )

        assert response.status_code == 200
        assert "Webhook disabled successfully" in response.text
        await session.refresh(endpoint)
        assert endpoint.enabled is False
