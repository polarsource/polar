from unittest.mock import Mock

import httpx2
import pytest

from polar.integrations.revenuecat.repository import RevenueCatIntegrationRepository
from polar.models import Organization, RevenueCatIntegration, UserOrganization
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture


@pytest.fixture(autouse=True)
async def enabled_organization(
    save_fixture: SaveFixture, organization: Organization
) -> Organization:
    organization.feature_settings = {
        **organization.feature_settings,
        "revenuecat_enabled": True,
    }
    await save_fixture(organization)
    return organization


@pytest.mark.anyio
class TestRevenueCatIntegration:
    @pytest.mark.parametrize("method", ["GET", "PUT", "DELETE"])
    async def test_anonymous(
        self, method: str, client: httpx2.AsyncClient, organization: Organization
    ) -> None:
        response = await client.request(
            method, f"/v1/organizations/{organization.id}/revenuecat"
        )

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_member(
        self,
        client: httpx2.AsyncClient,
        organization: Organization,
        integration: RevenueCatIntegration,
    ) -> None:
        response = await client.get(f"/v1/organizations/{organization.id}/revenuecat")

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_feature_disabled(
        self,
        client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.feature_settings = {}
        await save_fixture(organization)

        response = await client.put(
            f"/v1/organizations/{organization.id}/revenuecat",
            json={"api_key": "sk_test"},
        )

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_connect(
        self,
        client: httpx2.AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        verify_mock: Mock,
    ) -> None:
        response = await client.put(
            f"/v1/organizations/{organization.id}/revenuecat",
            json={"api_key": " sk_test\n"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "active"
        assert "sk_test" not in response.text
        repository = RevenueCatIntegrationRepository.from_session(session)
        integration = await repository.get_by_organization(organization.id)
        assert integration is not None
        assert await integration.get_api_key() == "sk_test"

    @pytest.mark.auth
    async def test_connect_invalid_key(
        self,
        client: httpx2.AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        verify_mock: Mock,
    ) -> None:
        verify_mock.return_value = httpx2.Response(401)

        response = await client.put(
            f"/v1/organizations/{organization.id}/revenuecat",
            json={"api_key": "sk_invalid"},
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "api_key"]
        repository = RevenueCatIntegrationRepository.from_session(session)
        assert await repository.get_by_organization(organization.id) is None

    @pytest.mark.auth
    async def test_disconnect(
        self,
        client: httpx2.AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        integration: RevenueCatIntegration,
    ) -> None:
        url = f"/v1/organizations/{organization.id}/revenuecat"

        assert (await client.get(url)).status_code == 200
        assert (await client.delete(url)).status_code == 204
        assert (await client.get(url)).status_code == 404
