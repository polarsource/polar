from datetime import timedelta

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.kit.utils import utc_now
from polar.kit.visibility import Visibility
from polar.models import Organization, Platform, Product
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_benefit, set_product_benefits


@pytest.mark.anyio
class TestGetOrganization:
    async def test_resolves_only_polar_slugs(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        organization_second.platform = Platform(name="Partner")
        await save_fixture(organization_second)
        path = "/v1/customer-portal/organizations"
        response = await client.get(f"{path}/{organization_second.slug}")
        assert response.status_code == 404

        organization_second.slug = organization.slug
        await save_fixture(organization_second)
        response = await client.get(f"{path}/{organization.slug}")
        assert response.status_code == 200
        assert response.json()["organization"]["id"] == str(organization.id)

    async def test_resolves_a_reserved_old_slug(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.slug_history = [
            {"slug": "old-slug", "changed_at": utc_now().isoformat()}
        ]
        await save_fixture(organization)

        response = await client.get("/v1/customer-portal/organizations/old-slug")

        assert response.status_code == 200
        assert response.json()["organization"]["slug"] == organization.slug

    async def test_ignores_a_released_old_slug(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        now = utc_now().isoformat()
        organization.slug_history = [
            {"slug": "old-slug", "changed_at": now, "released_at": now}
        ]
        await save_fixture(organization)

        response = await client.get("/v1/customer-portal/organizations/old-slug")

        assert response.status_code == 404

    async def test_resolves_the_most_recent_reservation(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        capture_message = mocker.patch("sentry_sdk.capture_message")
        now = utc_now()
        organization.slug_history = [
            {"slug": "old-slug", "changed_at": (now - timedelta(days=1)).isoformat()}
        ]
        organization_second.slug_history = [
            {"slug": "old-slug", "changed_at": now.isoformat()}
        ]
        await save_fixture(organization)
        await save_fixture(organization_second)

        response = await client.get("/v1/customer-portal/organizations/old-slug")

        assert response.status_code == 200
        assert response.json()["organization"]["id"] == str(organization_second.id)
        capture_message.assert_called_once()

    async def test_excludes_non_public_benefits(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        public_benefit = await create_benefit(
            save_fixture, organization=organization, description="Public benefit"
        )
        private_benefit = await create_benefit(
            save_fixture, organization=organization, description="Private benefit"
        )
        private_benefit.visibility = Visibility.private
        await save_fixture(private_benefit)
        await set_product_benefits(
            save_fixture,
            product=product,
            benefits=[public_benefit, private_benefit],
        )

        response = await client.get(
            f"/v1/customer-portal/organizations/{organization.slug}"
        )

        assert response.status_code == 200

        json = response.json()
        product_data = next(
            item for item in json["products"] if item["id"] == str(product.id)
        )
        benefit_ids = {benefit["id"] for benefit in product_data["benefits"]}
        assert str(public_benefit.id) in benefit_ids
        assert str(private_benefit.id) not in benefit_ids
