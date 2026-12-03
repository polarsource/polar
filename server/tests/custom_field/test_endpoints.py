import pytest
from httpx2 import AsyncClient

from polar.models import Organization
from polar.models.custom_field import CustomFieldText, CustomFieldType
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_custom_field


@pytest.fixture
async def text_field(
    save_fixture: SaveFixture, organization: Organization
) -> CustomFieldText:
    return await create_custom_field(
        save_fixture,
        type=CustomFieldType.text,
        slug="text1",
        organization=organization,
    )


@pytest.fixture
async def text_field_organization_second(
    save_fixture: SaveFixture, organization_second: Organization
) -> CustomFieldText:
    return await create_custom_field(
        save_fixture,
        type=CustomFieldType.text,
        slug="text2",
        organization=organization_second,
    )


@pytest.mark.anyio
class TestListCustomFields:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/custom-fields/")

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_sees_only_its_organization(
        self,
        client: AsyncClient,
        text_field: CustomFieldText,
        text_field_organization_second: CustomFieldText,
    ) -> None:
        response = await client.get("/v1/custom-fields/")

        assert response.status_code == 200
        json = response.json()
        assert [item["id"] for item in json["items"]] == [str(text_field.id)]


@pytest.mark.anyio
class TestGetCustomField:
    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_other_organization(
        self,
        client: AsyncClient,
        text_field_organization_second: CustomFieldText,
    ) -> None:
        response = await client.get(
            f"/v1/custom-fields/{text_field_organization_second.id}"
        )

        assert response.status_code == 404


@pytest.mark.anyio
class TestCreateCustomField:
    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent(self, client: AsyncClient, organization: Organization) -> None:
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
        json = response.json()
        assert json["slug"] == "company"
        assert json["organization_id"] == str(organization.id)


@pytest.mark.anyio
class TestUpdateCustomField:
    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent(
        self, client: AsyncClient, text_field: CustomFieldText
    ) -> None:
        response = await client.patch(
            f"/v1/custom-fields/{text_field.id}",
            json={"type": "text", "name": "Renamed"},
        )

        assert response.status_code == 200
        assert response.json()["name"] == "Renamed"

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_other_organization(
        self,
        client: AsyncClient,
        text_field_organization_second: CustomFieldText,
    ) -> None:
        response = await client.patch(
            f"/v1/custom-fields/{text_field_organization_second.id}",
            json={"type": "text", "name": "Renamed"},
        )

        assert response.status_code == 404


@pytest.mark.anyio
class TestDeleteCustomField:
    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent(
        self, client: AsyncClient, text_field: CustomFieldText
    ) -> None:
        response = await client.delete(f"/v1/custom-fields/{text_field.id}")

        assert response.status_code == 204
