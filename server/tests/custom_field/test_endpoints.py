import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.catalog.repository import CatalogRepository
from polar.models import Organization, UserOrganization
from polar.models.custom_field import CustomFieldType
from polar.models.webhook_endpoint import WebhookEventType
from polar.postgres import AsyncSession
from polar.version import V2027_01
from polar.webhook.service import webhook as webhook_service
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_custom_field, create_product


@pytest.mark.anyio
class TestListCustomFields:
    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        field = await create_custom_field(
            save_fixture, type=CustomFieldType.text, slug="a", organization=organization
        )
        await create_custom_field(
            save_fixture,
            type=CustomFieldType.text,
            slug="b",
            organization=organization_second,
        )

        response = await client.get("/v1/custom-fields/")

        assert response.status_code == 200
        assert [item["id"] for item in response.json()["items"]] == [str(field.id)]


@pytest.mark.anyio
class TestCreateCustomField:
    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/custom-fields/",
            json={
                "type": "text",
                "slug": "company",
                "name": "Company",
                "properties": {},
            },
        )

        assert response.status_code == 201


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
@pytest.mark.auth
@pytest.mark.usefixtures("catalog_versioning_enabled")
class TestCatalogVersioning:
    async def test_update_goes_to_draft_with_the_products_asking_for_it(
        self,
        mocker: MockerFixture,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        custom_field = await create_custom_field(
            save_fixture,
            type=CustomFieldType.text,
            slug="company",
            organization=organization,
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="pro",
            attached_custom_fields=[(custom_field, False)],
        )
        send = mocker.spy(webhook_service, "send")

        response = await client.patch(
            f"/v1/custom-fields/{custom_field.id}",
            json={"type": "text", "slug": "employer"},
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "slug"]

        response = await client.patch(
            f"/v1/custom-fields/{custom_field.id}",
            json={"type": "text", "name": "Company"},
        )

        assert response.status_code == 200
        version = response.json()
        assert version["id"] != str(custom_field.id)
        assert version["is_current"] is False
        assert [call.args[2] for call in send.call_args_list] == [
            WebhookEventType.product_created
        ]

        response = await client.patch(
            f"/v1/custom-fields/{custom_field.id}",
            json={"type": "text", "name": "Company name"},
        )

        assert response.json()["id"] == version["id"]

        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        response = await client.post(f"/v1/catalogs/{draft.id}/publish")

        assert response.status_code == 200
        response = await client.get(
            "/v1/products/", params={"organization_id": str(organization.id)}
        )
        [current] = [item for item in response.json()["items"] if item["is_current"]]
        assert current["id"] != str(product.id)
        [attached] = current["attached_custom_fields"]
        assert attached["custom_field_id"] == version["id"]
        assert attached["custom_field"]["name"] == "Company name"

    async def test_create_goes_to_draft(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        payload = {
            "type": "text",
            "slug": "company",
            "name": "Company",
            "properties": {},
            "organization_id": str(organization.id),
        }

        response = await client.post("/v1/custom-fields/", json=payload)

        assert response.status_code == 201
        assert response.json()["is_current"] is False

        response = await client.post("/v1/custom-fields/", json=payload)

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "slug"]

    async def test_delete_removes_from_draft_and_products(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        custom_field = await create_custom_field(
            save_fixture,
            type=CustomFieldType.text,
            slug="company",
            organization=organization,
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="pro",
            attached_custom_fields=[(custom_field, False)],
        )

        response = await client.delete(f"/v1/custom-fields/{custom_field.id}")

        assert response.status_code == 204
        response = await client.get(f"/v1/products/{product.id}")
        assert [
            attached["custom_field_id"]
            for attached in response.json()["attached_custom_fields"]
        ] == [str(custom_field.id)]

        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        await client.post(f"/v1/catalogs/{draft.id}/publish")

        response = await client.get(
            "/v1/products/", params={"organization_id": str(organization.id)}
        )
        [current] = [item for item in response.json()["items"] if item["is_current"]]
        assert current["id"] != str(product.id)
        assert current["attached_custom_fields"] == []
