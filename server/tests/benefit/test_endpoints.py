import uuid
from typing import Any

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.auth.scope import Scope
from polar.catalog.repository import CatalogRepository
from polar.kit.utils import utc_now
from polar.kit.visibility import Visibility
from polar.models import (
    Benefit,
    Catalog,
    Customer,
    Downloadable,
    File,
    Member,
    Organization,
    Product,
    Subscription,
    User,
    UserOrganization,
)
from polar.models.benefit import BenefitType
from polar.models.catalog import CatalogStatus
from polar.models.downloadable import DownloadableStatus
from polar.models.file import FileServiceTypes
from polar.models.webhook_endpoint import WebhookEventType
from polar.postgres import AsyncSession
from polar.version import V2026_04, V2026_10, V2027_01
from polar.webhook.service import webhook as webhook_service
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_benefit,
    create_benefit_grant,
    create_support_case_attachment_file,
    set_product_benefits,
)


@pytest.fixture
async def benefit_second_organization(
    save_fixture: SaveFixture,
    organization_second: Organization,
) -> Benefit:
    return await create_benefit(save_fixture, organization=organization_second)


@pytest.mark.anyio
class TestListBenefits:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/benefits/")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_not_organization_member(
        self, client: AsyncClient, benefits: list[Benefit]
    ) -> None:
        response = await client.get("/v1/benefits/")

        assert response.status_code == 200

        json = response.json()
        assert json["pagination"]["total_count"] == 0

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.benefits_read}),
    )
    async def test_user_valid(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        benefits: list[Benefit],
    ) -> None:
        response = await client.get("/v1/benefits/")

        assert response.status_code == 200

        json = response.json()
        assert json["pagination"]["total_count"] == 3

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.benefits_read}),
    )
    async def test_organization(
        self, client: AsyncClient, benefits: list[Benefit]
    ) -> None:
        response = await client.get("/v1/benefits/")

        assert response.status_code == 200

        json = response.json()
        assert json["pagination"]["total_count"] == 3


@pytest.mark.anyio
class TestListBenefitsFilters:
    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.benefits_read}),
    )
    async def test_id_filter(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        benefits: list[Benefit],
    ) -> None:
        ids_to_include = [str(benefits[0].id), str(benefits[1].id)]
        response = await client.get(
            "/v1/benefits/",
            params={"id": ids_to_include},
        )

        assert response.status_code == 200

        json = response.json()
        assert json["pagination"]["total_count"] == 2
        returned_ids = {item["id"] for item in json["items"]}
        assert returned_ids == set(ids_to_include)

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.benefits_read}),
    )
    async def test_exclude_id_filter(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        benefits: list[Benefit],
    ) -> None:
        ids_to_exclude = [str(benefits[0].id)]
        response = await client.get(
            "/v1/benefits/",
            params={"exclude_id": ids_to_exclude},
        )

        assert response.status_code == 200

        json = response.json()
        assert json["pagination"]["total_count"] == 2
        returned_ids = {item["id"] for item in json["items"]}
        assert str(benefits[0].id) not in returned_ids
        assert str(benefits[1].id) in returned_ids
        assert str(benefits[2].id) in returned_ids

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.benefits_read}),
    )
    async def test_user_order_sorting(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        benefits: list[Benefit],
    ) -> None:
        ordered_ids = [str(benefits[2].id), str(benefits[0].id), str(benefits[1].id)]
        response = await client.get(
            "/v1/benefits/",
            params={
                "id": ordered_ids,
                "sorting": ["user_order"],
            },
        )

        assert response.status_code == 200

        json = response.json()
        assert json["pagination"]["total_count"] == 3
        returned_ids = [item["id"] for item in json["items"]]
        assert returned_ids == ordered_ids

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.benefits_read}),
    )
    async def test_user_order_sorting_descending(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        benefits: list[Benefit],
    ) -> None:
        ordered_ids = [str(benefits[0].id), str(benefits[1].id), str(benefits[2].id)]
        response = await client.get(
            "/v1/benefits/",
            params={
                "id": ordered_ids,
                "sorting": ["-user_order"],
            },
        )

        assert response.status_code == 200

        json = response.json()
        assert json["pagination"]["total_count"] == 3
        returned_ids = [item["id"] for item in json["items"]]
        assert returned_ids == list(reversed(ordered_ids))

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.benefits_read}),
    )
    async def test_user_order_without_id_falls_back_to_default(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        benefits: list[Benefit],
    ) -> None:
        response = await client.get(
            "/v1/benefits/",
            params={"sorting": ["user_order"]},
        )

        assert response.status_code == 200

        json = response.json()
        assert json["pagination"]["total_count"] == 3

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.benefits_read}),
    )
    async def test_combined_id_and_exclude_id(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        benefits: list[Benefit],
    ) -> None:
        response = await client.get(
            "/v1/benefits/",
            params={
                "id": [str(benefits[0].id), str(benefits[1].id)],
                "exclude_id": [str(benefits[0].id)],
            },
        )

        assert response.status_code == 200

        json = response.json()
        assert json["pagination"]["total_count"] == 1
        assert json["items"][0]["id"] == str(benefits[1].id)

    @pytest.mark.auth
    @pytest.mark.api_version(V2027_01)
    async def test_external_id_filter(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        deleted_benefit = await create_benefit(
            save_fixture, organization=organization, external_id="pro"
        )
        deleted_benefit.set_deleted_at()
        await save_fixture(deleted_benefit)
        benefit = await create_benefit(
            save_fixture, organization=organization, external_id="pro"
        )
        await create_benefit(
            save_fixture, organization=organization, external_id="team"
        )
        await create_benefit(save_fixture, organization=organization)

        response = await client.get(
            "/v1/benefits/", params={"external_id": ["pro", "missing"]}
        )

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 1
        assert json["items"][0]["id"] == str(benefit.id)


@pytest.mark.anyio
class TestGetBenefit:
    async def test_anonymous(
        self, client: AsyncClient, benefit_organization: Benefit
    ) -> None:
        response = await client.get(f"/v1/benefits/{benefit_organization.id}")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_existing(self, client: AsyncClient) -> None:
        response = await client.get(f"/v1/benefits/{uuid.uuid4()}")

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(f"/v1/benefits/{benefit_organization.id}")

        assert response.status_code == 200

        json = response.json()
        assert json["id"] == str(benefit_organization.id)
        assert "properties" in json

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_benefit(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        benefit_second_organization: Benefit,
    ) -> None:
        response = await client.get(f"/v1/benefits/{benefit_second_organization.id}")

        assert response.status_code == 404

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_catalog_id(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        catalog = Catalog(
            organization=organization,
            version_hash="abc123",
            status=CatalogStatus.archived,
            published_at=utc_now(),
        )
        await save_fixture(catalog)
        benefit_organization.catalog = catalog
        await save_fixture(benefit_organization)

        response = await client.get(f"/v1/benefits/{benefit_organization.id}")

        assert response.status_code == 200
        assert response.json()["catalog_id"] == str(catalog.id)


@pytest.mark.anyio
class TestGetExternalBenefit:
    @pytest.mark.api_version(V2027_01)
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/benefits/external/discord_role")

        assert response.status_code == 401

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        benefit = await create_benefit(
            save_fixture, organization=organization, external_id="discord_role"
        )

        response = await client.get("/v1/benefits/external/discord_role")

        assert response.status_code == 200
        json = response.json()
        assert json["id"] == str(benefit.id)
        assert json["external_id"] == "discord_role"
        assert "properties" in json

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_returns_the_current_version(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        await create_benefit(
            save_fixture,
            organization=organization,
            external_id="discord_role",
            is_current=False,
        )
        current = await create_benefit(
            save_fixture, organization=organization, external_id="discord_role"
        )

        response = await client.get("/v1/benefits/external/discord_role")

        assert response.status_code == 200
        assert response.json()["id"] == str(current.id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_benefit(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization_second: Organization,
    ) -> None:
        await create_benefit(
            save_fixture, organization=organization_second, external_id="discord_role"
        )

        response = await client.get("/v1/benefits/external/discord_role")

        assert response.status_code == 404

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_ambiguous_across_organizations(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        user_organization: UserOrganization,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        await save_fixture(
            UserOrganization(user=user, organization=organization_second)
        )
        for org in (organization, organization_second):
            await create_benefit(
                save_fixture, organization=org, external_id="discord_role"
            )

        response = await client.get("/v1/benefits/external/discord_role")

        assert response.status_code == 409

    @pytest.mark.api_version(V2026_04, V2026_10)
    @pytest.mark.auth
    async def test_not_available_before_2027_01(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        await create_benefit(
            save_fixture, organization=organization, external_id="discord_role"
        )

        response = await client.get("/v1/benefits/external/discord_role")

        assert response.status_code == 404


@pytest.mark.anyio
class TestListBenefitFiles:
    async def test_anonymous(
        self, client: AsyncClient, benefit_organization: Benefit
    ) -> None:
        response = await client.get(f"/v1/benefits/{benefit_organization.id}/files")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_existing(self, client: AsyncClient) -> None:
        response = await client.get(f"/v1/benefits/{uuid.uuid4()}/files")

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_not_downloadables(
        self,
        client: AsyncClient,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(f"/v1/benefits/{benefit_organization.id}/files")

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_other_organization(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        benefit = await create_benefit(
            save_fixture,
            type=BenefitType.downloadables,
            organization=organization_second,
            properties={"files": [], "archived": {}},
        )

        response = await client.get(f"/v1/benefits/{benefit.id}/files")

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        downloaded_file = await create_support_case_attachment_file(
            save_fixture,
            organization,
            name="macos.dmg",
            service=FileServiceTypes.downloadable,
        )
        not_downloaded_file = await create_support_case_attachment_file(
            save_fixture,
            organization,
            name="windows.exe",
            service=FileServiceTypes.downloadable,
        )
        archived_file = await create_support_case_attachment_file(
            save_fixture,
            organization,
            name="archive.zip",
            service=FileServiceTypes.downloadable,
        )
        product_media_file = await create_support_case_attachment_file(
            save_fixture,
            organization,
            name="cover.png",
            service=FileServiceTypes.product_media,
        )
        benefit = await create_benefit(
            save_fixture,
            type=BenefitType.downloadables,
            organization=organization,
            properties={
                "files": [
                    str(downloaded_file.id),
                    str(not_downloaded_file.id),
                    str(archived_file.id),
                    str(product_media_file.id),
                ],
                "archived": {str(archived_file.id): True},
            },
        )
        await save_fixture(
            Downloadable(
                file=downloaded_file,
                status=DownloadableStatus.granted,
                customer=customer,
                benefit=benefit,
                downloaded=3,
            )
        )
        await save_fixture(
            Downloadable(
                file=downloaded_file,
                status=DownloadableStatus.revoked,
                customer=customer_second,
                benefit=benefit,
                downloaded=2,
            )
        )
        other_benefit = await create_benefit(
            save_fixture,
            type=BenefitType.downloadables,
            organization=organization,
            properties={"files": [str(downloaded_file.id)], "archived": {}},
        )
        await save_fixture(
            Downloadable(
                file=downloaded_file,
                status=DownloadableStatus.granted,
                customer=customer,
                benefit=other_benefit,
                downloaded=4,
            )
        )

        response = await client.get(f"/v1/benefits/{benefit.id}/files")

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 2
        assert [file["id"] for file in json["items"]] == [
            str(downloaded_file.id),
            str(not_downloaded_file.id),
        ]
        assert json["items"][0]["downloaders"] == 2
        assert json["items"][0]["downloads"] == 5
        assert json["items"][1]["downloaders"] == 0
        assert json["items"][1]["downloads"] == 0

        paginated_response = await client.get(
            f"/v1/benefits/{benefit.id}/files", params={"limit": 1}
        )

        assert paginated_response.status_code == 200
        paginated_json = paginated_response.json()
        assert paginated_json["pagination"]["total_count"] == 2
        assert len(paginated_json["items"]) == 1


@pytest.mark.anyio
class TestCreateBenefit:
    @pytest.mark.auth
    async def test_organization_limit(
        self,
        client: AsyncClient,
        organization: Organization,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
    ) -> None:
        organization.benefits_limit = 1
        benefit_organization.deleted_at = utc_now()
        await save_fixture(organization)
        await save_fixture(benefit_organization)
        payload = {
            "organization_id": str(organization.id),
            "type": "custom",
            "description": "Benefit",
            "properties": {"note": None},
        }

        response = await client.post("/v1/benefits/", json=payload)
        assert response.status_code == 201

        response = await client.post("/v1/benefits/", json=payload)
        assert response.status_code == 403
        assert (
            response.json()["detail"]
            == "Organization has reached its limit of 1 benefits."
        )

    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/benefits/",
            json={
                "type": "custom",
                "description": "Benefit",
                "properties": {"note": None},
                "organization_id": str(uuid.uuid4()),
            },
        )

        assert response.status_code == 401

    @pytest.mark.parametrize(
        "payload",
        [
            {
                "properties": {"note": None},
                "description": (
                    "This is just a simple benefit description that should not be allowed because it's too long"
                ),
            },
            {
                "properties": {"note": None},
                "description": "Th",
            },
        ],
    )
    @pytest.mark.auth
    async def test_validation(
        self,
        payload: dict[str, Any],
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/benefits/",
            json={
                "type": "custom",
                "organization_id": str(organization.id),
                **payload,
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="agent"),
    )
    async def test_valid(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/benefits/",
            json={
                "type": "custom",
                "description": "Benefit",
                "properties": {"note": None},
                "organization_id": str(organization.id),
            },
        )

        assert response.status_code == 201

        json = response.json()
        assert "properties" in json

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_cannot_create_github_repository_benefit(
        self, client: AsyncClient
    ) -> None:
        response = await client.post(
            "/v1/benefits/",
            json={
                "type": "github_repository",
                "description": "Benefit",
                "properties": {
                    "repository_owner": "polarsource",
                    "repository_name": "polar",
                    "permission": "pull",
                },
            },
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["type"] == "invalid_auth_subject"

    @pytest.mark.auth
    async def test_custom_respects_private_visibility(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/benefits/",
            json={
                "type": "custom",
                "description": "Custom benefit",
                "properties": {"note": None},
                "organization_id": str(organization.id),
                "visibility": Visibility.private,
            },
        )

        assert response.status_code == 201

        json = response.json()
        assert json["visibility"] == Visibility.private

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_external_id_2027_01(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/benefits/",
            json={
                "type": "custom",
                "description": "Benefit",
                "properties": {"note": None},
                "organization_id": str(organization.id),
                "external_id": "ext_1337",
            },
        )

        assert response.status_code == 201
        assert response.json()["external_id"] == "ext_1337"


@pytest.mark.anyio
class TestUpdateBenefit:
    async def test_anonymous(
        self,
        client: AsyncClient,
        benefit_organization: Benefit,
    ) -> None:
        response = await client.patch(
            f"/v1/benefits/{benefit_organization.id}",
            json={
                "type": benefit_organization.type,
                "description": "Updated Name",
            },
        )

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_existing(self, client: AsyncClient) -> None:
        response = await client.patch(
            f"/v1/benefits/{uuid.uuid4()}",
            json={"type": "custom", "description": "Updated Name"},
        )

        assert response.status_code == 404

    @pytest.mark.parametrize(
        "payload",
        [
            {
                "description": (
                    "This is just a simple product description that should be allowed"
                )
            },
        ],
    )
    @pytest.mark.auth
    async def test_validation(
        self,
        payload: dict[str, Any],
        client: AsyncClient,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/benefits/{benefit_organization.id}",
            json={"type": benefit_organization.type, **payload},
        )

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/benefits/{benefit_organization.id}",
            json={
                "type": benefit_organization.type,
                "description": "Updated Description",
            },
        )

        assert response.status_code == 200

        json = response.json()
        assert json["description"] == "Updated Description"
        assert "properties" in json

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="agent"),
    )
    async def test_cannot_access_other_organization_benefit(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        benefit_second_organization: Benefit,
    ) -> None:
        response = await client.patch(
            f"/v1/benefits/{benefit_second_organization.id}",
            json={
                "type": benefit_second_organization.type,
                "description": "Updated Name",
            },
        )

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_can_update_custom_properties(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        benefit = await create_benefit(
            save_fixture,
            type=BenefitType.custom,
            organization=organization,
            properties={"note": "NOTE"},
        )

        response = await client.patch(
            f"/v1/benefits/{benefit.id}",
            json={
                "type": benefit.type,
                "description": "Updated Description",
                "properties": {"note": "UPDATED NOTE"},
            },
        )

        assert response.status_code == 200

        json = response.json()
        assert json["description"] == "Updated Description"
        assert "properties" in json
        assert json["properties"]["note"] == "UPDATED NOTE"

    @pytest.mark.auth
    async def test_ignores_visibility_update_for_non_configurable_benefit(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.discord,
            properties={
                "guild_id": "123",
                "role_id": "456",
                "kick_member": False,
            },
        )

        response = await client.patch(
            f"/v1/benefits/{benefit.id}",
            json={
                "type": benefit.type,
                "visibility": Visibility.private,
            },
        )

        assert response.status_code == 200
        json = response.json()
        assert json["visibility"] == Visibility.public

    @pytest.mark.auth
    async def test_allows_visibility_update_for_custom_benefit(
        self,
        client: AsyncClient,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/benefits/{benefit_organization.id}",
            json={
                "type": benefit_organization.type,
                "visibility": Visibility.private,
            },
        )

        assert response.status_code == 200

        json = response.json()
        assert json["visibility"] == Visibility.private


@pytest.mark.anyio
class TestDeleteBenefit:
    async def test_anonymous(
        self,
        client: AsyncClient,
        benefit_organization: Benefit,
    ) -> None:
        response = await client.delete(f"/v1/benefits/{benefit_organization.id}")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_existing(self, client: AsyncClient) -> None:
        response = await client.delete(f"/v1/benefits/{uuid.uuid4()}")

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.delete(f"/v1/benefits/{benefit_organization.id}")

        assert response.status_code == 204

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_benefit(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        benefit_second_organization: Benefit,
    ) -> None:
        response = await client.delete(f"/v1/benefits/{benefit_second_organization.id}")

        assert response.status_code == 404


@pytest.mark.anyio
class TestViewGrants:
    async def test_anonymous(
        self,
        client: AsyncClient,
        benefit_organization: Benefit,
    ) -> None:
        response = await client.get(
            f"/v1/benefits/{benefit_organization.id}/grants",
        )

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_cannot_view_grants_of_its_own_benefit(
        self, client: AsyncClient, benefit_organization: Benefit
    ) -> None:
        response = await client.get(f"/v1/benefits/{benefit_organization.id}/grants")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_existing(self, client: AsyncClient) -> None:
        response = await client.get(
            f"/v1/benefits/{uuid.uuid4()}/grants",
        )

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_benefit(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        benefit_second_organization: Benefit,
    ) -> None:
        response = await client.get(
            f"/v1/benefits/{benefit_second_organization.id}/grants",
        )

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_empty_grants(
        self,
        client: AsyncClient,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(
            f"/v1/benefits/{benefit_organization.id}/grants",
        )

        assert response.status_code == 200

        json = response.json()
        assert json["items"] == []

    @pytest.mark.auth
    async def test_with_granted_grants(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
        customer: Customer,
        subscription: Subscription,
    ) -> None:
        grant = await create_benefit_grant(
            save_fixture,
            customer,
            benefit_organization,
            granted=True,
            subscription=subscription,
        )

        response = await client.get(
            f"/v1/benefits/{benefit_organization.id}/grants",
        )

        assert response.status_code == 200

        json = response.json()
        assert len(json["items"]) == 1

        granted_item = json["items"][0]
        assert granted_item["id"] == str(grant.id)
        assert granted_item["is_granted"] is True
        assert granted_item["granted_at"] is not None
        assert granted_item["is_revoked"] is False
        assert granted_item["revoked_at"] is None
        assert granted_item["customer_id"] == str(customer.id)
        assert granted_item["benefit_id"] == str(benefit_organization.id)
        assert granted_item["subscription_id"] == str(subscription.id)
        assert granted_item["error"] is None

    @pytest.mark.auth
    async def test_with_revoked_grants(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
        customer: Customer,
        subscription: Subscription,
    ) -> None:
        revoked_grant = await create_benefit_grant(
            save_fixture,
            customer,
            benefit_organization,
            granted=False,
            subscription=subscription,
        )

        response = await client.get(
            f"/v1/benefits/{benefit_organization.id}/grants",
        )

        assert response.status_code == 200

        json = response.json()
        assert len(json["items"]) == 1

        revoked_item = json["items"][0]
        assert revoked_item["id"] == str(revoked_grant.id)
        assert revoked_item["is_granted"] is False
        assert revoked_item["granted_at"] is None
        assert revoked_item["is_revoked"] is True
        assert revoked_item["revoked_at"] is not None
        assert revoked_item["customer_id"] == str(customer.id)
        assert revoked_item["benefit_id"] == str(benefit_organization.id)
        assert revoked_item["subscription_id"] == str(subscription.id)
        assert revoked_item["error"] is None

    @pytest.mark.auth
    async def test_with_errored_grants(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
        customer: Customer,
        subscription: Subscription,
    ) -> None:
        error_grant = await create_benefit_grant(
            save_fixture,
            customer,
            benefit_organization,
            subscription=subscription,
        )
        error_message = "Test error message"
        error_grant.set_grant_failed(Exception(error_message))
        await save_fixture(error_grant)

        response = await client.get(
            f"/v1/benefits/{benefit_organization.id}/grants",
        )

        assert response.status_code == 200

        json = response.json()
        assert len(json["items"]) == 1

        error_item = json["items"][0]
        assert error_item["id"] == str(error_grant.id)
        assert error_item["is_granted"] is False
        assert error_item["granted_at"] is None
        assert error_item["is_revoked"] is False
        assert error_item["error"] is not None
        assert error_item["error"]["message"] == error_message
        assert error_item["error"]["type"] == "Exception"
        assert "timestamp" in error_item["error"]

    @pytest.mark.auth
    async def test_with_member_id_filter(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
        customer: Customer,
        organization: Organization,
        subscription: Subscription,
    ) -> None:
        member1 = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email="member1@example.com",
            name="Member 1",
            role="member",
        )
        await save_fixture(member1)

        member2 = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email="member2@example.com",
            name="Member 2",
            role="member",
        )
        await save_fixture(member2)

        grant_with_member1 = await create_benefit_grant(
            save_fixture,
            customer,
            benefit_organization,
            granted=True,
            member=member1,
            subscription=subscription,
        )

        await create_benefit_grant(
            save_fixture,
            customer,
            benefit_organization,
            granted=True,
            member=member2,
            subscription=subscription,
        )

        response = await client.get(
            f"/v1/benefits/{benefit_organization.id}/grants",
            params={"member_id": str(member1.id)},
        )

        assert response.status_code == 200

        json = response.json()
        assert len(json["items"]) == 1
        assert json["items"][0]["id"] == str(grant_with_member1.id)
        assert json["items"][0]["member_id"] == str(member1.id)

    @pytest.mark.auth
    async def test_member_id_in_response(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
        customer: Customer,
        organization: Organization,
        subscription: Subscription,
    ) -> None:
        member = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email="member@example.com",
            name="Member",
            role="member",
        )
        await save_fixture(member)

        grant_with_member = await create_benefit_grant(
            save_fixture,
            customer,
            benefit_organization,
            granted=True,
            member=member,
            subscription=subscription,
        )

        grant_without_member = await create_benefit_grant(
            save_fixture,
            customer,
            benefit_organization,
            granted=True,
            subscription=subscription,
        )

        response = await client.get(
            f"/v1/benefits/{benefit_organization.id}/grants",
        )

        assert response.status_code == 200

        json = response.json()
        assert len(json["items"]) == 2

        items_by_id = {item["id"]: item for item in json["items"]}
        assert items_by_id[str(grant_with_member.id)]["member_id"] == str(member.id)
        assert items_by_id[str(grant_without_member.id)]["member_id"] is None


def next_version_payload(benefit: Benefit) -> dict[str, Any]:
    return {
        "external_id": benefit.external_id,
        "type": benefit.type,
        "description": benefit.description,
        "properties": {"note": None},
        "organization_id": str(benefit.organization_id),
    }


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
@pytest.mark.auth
@pytest.mark.usefixtures("catalog_versioning_enabled")
class TestCatalogVersioning:
    async def test_draft_version_is_created_with_the_products_granting_it(
        self,
        mocker: MockerFixture,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        benefit_organization.external_id = "support"
        benefit_organization.user_metadata = {"tier": "pro"}
        benefit_organization.visibility = Visibility.private
        await save_fixture(benefit_organization)
        product.external_id = "pro"
        await set_product_benefits(
            save_fixture, product=product, benefits=[benefit_organization]
        )
        send = mocker.spy(webhook_service, "send")
        payload = next_version_payload(benefit_organization)

        response = await client.post(
            "/v1/benefits/",
            json={**payload, "type": "feature_flag", "properties": {}},
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "type"]

        response = await client.post("/v1/benefits/", json=payload)

        assert response.status_code == 201
        version = response.json()
        assert version["is_current"] is False
        assert version["metadata"] == {"tier": "pro"}
        assert version["visibility"] == "private"
        assert version["id"] != str(benefit_organization.id)
        assert [(call.args[2], call.args[3].id) for call in send.call_args_list] == [
            (WebhookEventType.benefit_created, uuid.UUID(version["id"])),
            (WebhookEventType.product_created, mocker.ANY),
        ]

        response = await client.post("/v1/benefits/", json=payload)

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogDraftVersionExists"
        assert version["id"] in response.json()["detail"]

        response = await client.patch(
            f"/v1/benefits/{version['id']}",
            json={"type": "custom", "description": "Premium support"},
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
        assert [benefit["id"] for benefit in current["benefits"]] == [version["id"]]
        assert current["benefits"][0]["description"] == "Premium support"

    async def test_update_live_version_rejected(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        benefit_organization.external_id = "support"
        await save_fixture(benefit_organization)

        response = await client.patch(
            f"/v1/benefits/{benefit_organization.id}",
            json={"type": "custom", "description": "Renamed"},
        )

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogVersionNotEditable"

    async def test_draft_product_grants_the_draft_version_of_an_attached_benefit(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        product: Product,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        benefit_organization.external_id = "support"
        await save_fixture(benefit_organization)
        product.external_id = "pro"
        await save_fixture(product)

        response = await client.post(
            "/v1/benefits/", json=next_version_payload(benefit_organization)
        )
        version = response.json()
        response = await client.post(
            "/v1/products/",
            json={
                "external_id": "pro",
                "name": "Pro",
                "organization_id": str(product.organization_id),
                "recurring_interval": "month",
                "prices": [
                    {
                        "amount_type": "fixed",
                        "price_amount": 1000,
                        "price_currency": "usd",
                    }
                ],
            },
        )
        response = await client.post(
            f"/v1/products/{response.json()['id']}/benefits",
            json={"benefits": [str(benefit_organization.id), version["id"]]},
        )

        assert response.status_code == 200
        assert [benefit["id"] for benefit in response.json()["benefits"]] == [
            version["id"]
        ]

    async def test_update_without_external_id_rejected(
        self,
        client: AsyncClient,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/benefits/{benefit_organization.id}",
            json={"type": "custom", "description": "Renamed"},
        )

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogExternalIDRequired"

    async def test_create_goes_to_draft(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        payload = {
            "type": "custom",
            "description": "Support",
            "properties": {"note": None},
            "organization_id": str(organization.id),
        }

        response = await client.post("/v1/benefits/", json=payload)

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "external_id"]

        response = await client.post(
            "/v1/benefits/", json={**payload, "external_id": "support"}
        )

        assert response.status_code == 201
        assert response.json()["is_current"] is False

        response = await client.post(
            "/v1/benefits/", json={**payload, "external_id": "support"}
        )

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogDraftVersionExists"

    async def test_delete_removes_from_draft_and_products(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        benefit_organization.external_id = "support"
        await save_fixture(benefit_organization)
        product.external_id = "pro"
        await set_product_benefits(
            save_fixture, product=product, benefits=[benefit_organization]
        )

        response = await client.delete(f"/v1/benefits/{benefit_organization.id}")

        assert response.status_code == 204
        response = await client.get(f"/v1/products/{product.id}")
        assert [benefit["id"] for benefit in response.json()["benefits"]] == [
            str(benefit_organization.id)
        ]

        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        await client.post(f"/v1/catalogs/{draft.id}/publish")

        response = await client.get(
            "/v1/products/", params={"organization_id": str(organization.id)}
        )
        [current] = [item for item in response.json()["items"] if item["is_current"]]
        assert current["id"] != str(product.id)
        assert current["benefits"] == []

    async def test_delete_draft_version_removes_it_from_draft_products(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        benefit_organization.external_id = "support"
        await save_fixture(benefit_organization)
        product.external_id = "pro"
        await set_product_benefits(
            save_fixture, product=product, benefits=[benefit_organization]
        )
        response = await client.post(
            "/v1/benefits/", json=next_version_payload(benefit_organization)
        )

        response = await client.delete(f"/v1/benefits/{response.json()['id']}")

        assert response.status_code == 204
        response = await client.get(
            "/v1/products/", params={"organization_id": str(organization.id)}
        )
        [draft] = [item for item in response.json()["items"] if not item["is_current"]]
        assert draft["benefits"] == []

    async def test_omitted_archived_files_stay_archived(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        uploaded_logo_jpg: File,
        user_organization: UserOrganization,
    ) -> None:
        file_id = str(uploaded_logo_jpg.id)
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.downloadables,
            properties={"files": [file_id], "archived": {file_id: True}},
        )
        benefit.external_id = "files"
        await save_fixture(benefit)

        response = await client.post(
            "/v1/benefits/",
            json={**next_version_payload(benefit), "properties": {"files": [file_id]}},
        )

        assert response.status_code == 201
        assert response.json()["properties"]["archived"] == {file_id: True}

    @pytest.mark.parametrize(
        ("path", "payload"),
        [
            (
                "/v1/benefits/",
                {"type": "custom", "description": "Support", "properties": {}},
            ),
            (
                "/v1/products/",
                {
                    "name": "Pro",
                    "recurring_interval": "month",
                    "prices": [{"amount_type": "free"}],
                },
            ),
        ],
    )
    async def test_api_version_without_external_id_rejected(
        self,
        path: str,
        payload: dict[str, Any],
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            path,
            headers={"Polar-Version": str(V2026_10)},
            json={
                **payload,
                "external_id": "new",
                "organization_id": str(organization.id),
            },
        )

        assert response.status_code == 422
        [error] = response.json()["detail"]
        assert error["loc"] == ["body", "external_id"]
        assert str(V2027_01) in error["msg"]
