import pytest
from httpx2 import AsyncClient

from polar.models import Organization
from polar.models.custom_field import CustomFieldType
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_custom_field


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
