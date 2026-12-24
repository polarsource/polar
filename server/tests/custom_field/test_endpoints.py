from typing import Any

import pytest
from httpx2 import AsyncClient

from polar.models import CustomField, Organization
from polar.models.custom_field import CustomFieldType
from polar.version import V2027_01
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


@pytest.fixture
async def custom_field(
    save_fixture: SaveFixture, organization: Organization
) -> CustomField:
    custom_field = await create_custom_field(
        save_fixture,
        type=CustomFieldType.text,
        slug="company",
        organization=organization,
    )
    custom_field.user_metadata = {"source": "crm"}
    await save_fixture(custom_field)
    return custom_field


def next_version_payload(custom_field: CustomField) -> dict[str, Any]:
    return {
        "type": custom_field.type,
        "slug": custom_field.slug,
        "name": custom_field.name,
        "properties": {},
        "organization_id": str(custom_field.organization_id),
    }


async def get_draft_product(
    client: AsyncClient, organization: Organization
) -> dict[str, Any]:
    response = await client.get(
        "/v1/products/", params={"organization_id": str(organization.id)}
    )
    [draft] = [item for item in response.json()["items"] if not item["is_current"]]
    return draft


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
@pytest.mark.auth
@pytest.mark.usefixtures("catalog_versioning_enabled", "user_organization")
class TestCatalogVersioning:
    async def test_draft_version_is_created_with_the_products_asking_for_it(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        custom_field: CustomField,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="pro",
            attached_custom_fields=[(custom_field, False)],
        )
        payload = next_version_payload(custom_field)

        response = await client.post(
            "/v1/custom-fields/", json={**payload, "type": "number"}
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "type"]

        response = await client.post("/v1/custom-fields/", json=payload)

        assert response.status_code == 201
        version = response.json()
        assert version["id"] != str(custom_field.id)
        assert version["is_current"] is False
        assert version["metadata"] == {"source": "crm"}
        draft = await get_draft_product(client, organization)
        [attached] = draft["attached_custom_fields"]
        assert attached["custom_field_id"] == version["id"]

        response = await client.post("/v1/custom-fields/", json=payload)

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogDraftVersionExists"

    async def test_only_the_draft_version_is_updated(
        self, client: AsyncClient, custom_field: CustomField
    ) -> None:
        new_slug = {"type": "text", "slug": "employer"}

        response = await client.patch(
            f"/v1/custom-fields/{custom_field.id}", json=new_slug
        )

        assert response.status_code == 409
        assert "POST /v1/custom-fields/ and the same slug" in response.json()["detail"]

        response = await client.post(
            "/v1/custom-fields/", json=next_version_payload(custom_field)
        )
        url = f"/v1/custom-fields/{response.json()['id']}"
        response = await client.patch(url, json=new_slug)

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "slug"]

        response = await client.patch(
            url, json={"type": "text", "name": "Company name"}
        )

        assert response.status_code == 200
        assert response.json()["name"] == "Company name"

    async def test_draft_product_asks_for_the_draft_version_of_an_attached_field(
        self,
        client: AsyncClient,
        organization: Organization,
        custom_field: CustomField,
    ) -> None:
        response = await client.post(
            "/v1/custom-fields/", json=next_version_payload(custom_field)
        )
        version_id = response.json()["id"]
        both_versions = {
            "attached_custom_fields": [
                {"custom_field_id": str(custom_field.id), "required": False},
                {"custom_field_id": version_id, "required": False},
            ]
        }

        response = await client.post(
            "/v1/products/",
            json={
                "external_id": "pro",
                "name": "Pro",
                "organization_id": str(organization.id),
                "prices": [{"amount_type": "free"}],
                **both_versions,
            },
        )

        [attached] = response.json()["attached_custom_fields"]
        assert attached["custom_field_id"] == version_id

        response = await client.patch(
            f"/v1/products/{response.json()['id']}", json=both_versions
        )

        [attached] = response.json()["attached_custom_fields"]
        assert attached["custom_field_id"] == version_id

    async def test_delete_removes_from_draft_and_products(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        custom_field: CustomField,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="pro",
            attached_custom_fields=[(custom_field, False)],
        )

        response = await client.delete(f"/v1/custom-fields/{custom_field.id}")

        assert response.status_code == 204
        draft = await get_draft_product(client, organization)
        assert draft["attached_custom_fields"] == []
