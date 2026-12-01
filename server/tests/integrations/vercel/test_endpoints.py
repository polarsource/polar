import pytest
from httpx2 import AsyncClient

from polar.auth.scope import Scope
from polar.integrations.vercel.repository import VercelDrainRepository
from polar.models import Organization, UserOrganization, VercelDrain
from polar.postgres import AsyncSession
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture

URL = "/v1/integrations/vercel/drain"


async def create_drain(
    save_fixture: SaveFixture, organization: Organization
) -> VercelDrain:
    id = VercelDrain.generate_id()
    drain = VercelDrain(
        id=id,
        organization=organization,
        secret_encrypted=await VercelDrain.encrypt_secret(id, "drain-secret"),
    )
    await save_fixture(drain)
    return drain


@pytest.fixture
async def vercel_drain_enabled(
    save_fixture: SaveFixture, organization: Organization
) -> None:
    organization.feature_settings = {
        **organization.feature_settings,
        "vercel_drain_enabled": True,
    }
    await save_fixture(organization)


@pytest.mark.anyio
class TestFeatureFlagDisabled:
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_every_endpoint_is_not_found(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await create_drain(save_fixture, organization)
        params = {"organization_id": str(organization.id)}

        assert (await client.get(URL, params=params)).status_code == 404
        assert (await client.post(URL, json=params)).status_code == 404
        assert (await client.delete(URL, params=params)).status_code == 404


@pytest.mark.anyio
@pytest.mark.usefixtures("vercel_drain_enabled")
class TestGetDrain:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(
            URL, params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_read}))
    async def test_not_member(
        self, client: AsyncClient, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        await create_drain(save_fixture, organization)

        response = await client.get(
            URL, params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 403

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_read}))
    async def test_no_drain(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(
            URL, params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 404

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.organizations_read}),
        AuthSubjectFixture(subject="organization", scopes={Scope.organizations_read}),
    )
    async def test_valid(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        drain = await create_drain(save_fixture, organization)

        response = await client.get(
            URL, params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 200
        json = response.json()
        assert json["id"] == str(drain.id)
        assert json["organization_id"] == str(organization.id)
        assert json["last_delivery_at"] is None
        assert json["url"].endswith(f"/v1/integrations/vercel/drains/{drain.id}/traces")
        assert "secret" not in json
        assert "secret_encrypted" not in json


@pytest.mark.anyio
@pytest.mark.usefixtures("vercel_drain_enabled")
class TestCreateDrain:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.post(
            URL, json={"organization_id": str(organization.id)}
        )

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_read}))
    async def test_missing_scope(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            URL, json={"organization_id": str(organization.id)}
        )

        assert response.status_code == 403

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_not_member(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.post(
            URL, json={"organization_id": str(organization.id)}
        )

        assert response.status_code == 403

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.organizations_write}),
        AuthSubjectFixture(subject="organization", scopes={Scope.organizations_write}),
    )
    async def test_valid(
        self,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            URL, json={"organization_id": str(organization.id)}
        )

        assert response.status_code == 201
        json = response.json()
        assert json["url"].endswith(
            f"/v1/integrations/vercel/drains/{json['id']}/traces"
        )
        repository = VercelDrainRepository.from_session(session)
        drain = await repository.get_by_organization_id(organization.id)
        assert drain is not None
        assert str(drain.id) == json["id"]
        assert len(json["secret"]) >= 32
        assert await drain.get_secret() == json["secret"]

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_already_exists(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await create_drain(save_fixture, organization)

        response = await client.post(
            URL, json={"organization_id": str(organization.id)}
        )

        assert response.status_code == 409


@pytest.mark.anyio
@pytest.mark.usefixtures("vercel_drain_enabled")
class TestDeleteDrain:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.delete(
            URL, params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_not_member(
        self, client: AsyncClient, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        await create_drain(save_fixture, organization)

        response = await client.delete(
            URL, params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 403

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_no_drain(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.delete(
            URL, params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 404

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_valid_then_a_new_drain_can_be_created(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        deleted = await create_drain(save_fixture, organization)

        response = await client.delete(
            URL, params={"organization_id": str(organization.id)}
        )
        assert response.status_code == 204

        response = await client.get(
            URL, params={"organization_id": str(organization.id)}
        )
        assert response.status_code == 404

        response = await client.post(
            URL, json={"organization_id": str(organization.id)}
        )
        assert response.status_code == 201
        assert response.json()["id"] != str(deleted.id)
