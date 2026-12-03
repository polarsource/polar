import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture
from sqlalchemy import update

from polar.auth.models import AuthSubject
from polar.kit.utils import utc_now
from polar.kit.versioning import APIVersion
from polar.models import Organization, OrganizationDomain, User, UserOrganization
from polar.postgres import AsyncSession
from polar.version import V2026_10, V2027_01
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
class TestListOrganizationDomains:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(f"/v1/organizations/{organization.id}/domains/")
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_member(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(f"/v1/organizations/{organization.id}/domains/")
        assert response.status_code == 404

    @pytest.mark.api_version(V2026_10)
    @pytest.mark.auth
    async def test_not_available_before_2027_01(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(f"/v1/organizations/{organization.id}/domains/")
        assert response.status_code == 404

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent(self, client: AsyncClient, organization: Organization) -> None:
        response = await client.get(f"/v1/organizations/{organization.id}/domains/")
        assert response.status_code == 401

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await save_fixture(
            OrganizationDomain(
                organization=organization, domain="acme.com", verified_at=utc_now()
            )
        )
        await save_fixture(
            OrganizationDomain(
                organization=organization,
                domain="pending.com",
                verification_record_value="TOKEN",
            )
        )
        await save_fixture(
            OrganizationDomain(organization=organization_second, domain="other.com")
        )

        response = await client.get(f"/v1/organizations/{organization.id}/domains/")
        assert response.status_code == 200

        json = response.json()
        assert json["pagination"]["total_count"] == 2
        assert [item["domain"] for item in json["items"]] == [
            "acme.com",
            "pending.com",
        ]
        assert json["items"][1]["verified_at"] is None
        assert json["items"][1]["verification_record_name"] == (
            "_polar-challenge.pending.com"
        )
        assert json["items"][1]["verification_record_value"] == "TOKEN"


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
class TestCreateOrganizationDomain:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/",
            json={"domain": "acme.com"},
        )
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_member(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/",
            json={"domain": "acme.com"},
        )
        assert response.status_code == 404

    @pytest.mark.api_version(V2026_10)
    @pytest.mark.auth
    async def test_not_available_before_2027_01(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/",
            json={"domain": "acme.com"},
        )
        assert response.status_code == 404

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent(self, client: AsyncClient, organization: Organization) -> None:
        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/",
            json={"domain": "acme.com"},
        )
        assert response.status_code == 401

    @pytest.mark.auth
    @pytest.mark.parametrize(
        "domain", ["localhost", "1.2.3.4", "acme.notatld", "https://", "a b.com"]
    )
    async def test_invalid_domain(
        self,
        domain: str,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/",
            json={"domain": domain},
        )
        assert response.status_code == 422

    @pytest.mark.auth
    async def test_already_exists(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await save_fixture(
            OrganizationDomain(organization=organization, domain="acme.com")
        )

        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/",
            json={"domain": "ACME.com"},
        )
        assert response.status_code == 409

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    @pytest.mark.parametrize(
        "domain",
        [
            " Acme.COM. ",
            "https://acme.com",
            "https://Acme.com/pricing",
            "acme.com/path",
        ],
    )
    async def test_valid(
        self,
        domain: str,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/",
            json={"domain": domain},
        )
        assert response.status_code == 201

        json = response.json()
        assert json["domain"] == "acme.com"
        assert json["verified_at"] is None
        assert json["verification_record_value"]


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
class TestDeleteOrganizationDomain:
    async def test_anonymous(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        domain = OrganizationDomain(organization=organization, domain="acme.com")
        await save_fixture(domain)

        response = await client.delete(
            f"/v1/organizations/{organization.id}/domains/{domain.id}"
        )
        assert response.status_code == 401

    @pytest.mark.api_version(V2026_10)
    @pytest.mark.auth
    async def test_not_available_before_2027_01(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        domain = OrganizationDomain(organization=organization, domain="acme.com")
        await save_fixture(domain)

        response = await client.delete(
            f"/v1/organizations/{organization.id}/domains/{domain.id}"
        )
        assert response.status_code == 404

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        domain = OrganizationDomain(organization=organization, domain="acme.com")
        await save_fixture(domain)

        response = await client.delete(
            f"/v1/organizations/{organization.id}/domains/{domain.id}"
        )
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_other_organization_domain(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        other = OrganizationDomain(organization=organization_second, domain="acme.com")
        await save_fixture(other)

        response = await client.delete(
            f"/v1/organizations/{organization.id}/domains/{other.id}"
        )
        assert response.status_code == 404

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        domain = OrganizationDomain(organization=organization, domain="acme.com")
        await save_fixture(domain)

        response = await client.delete(
            f"/v1/organizations/{organization.id}/domains/{domain.id}"
        )
        assert response.status_code == 204

        response = await client.get(f"/v1/organizations/{organization.id}/domains/")
        assert response.json()["pagination"]["total_count"] == 0

    @pytest.mark.auth
    async def test_unregisters_payment_method_domains(
        self,
        mocker: MockerFixture,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization_domain.service.enqueue_job")
        organization.embed_hosts = ["acme.com", "*.acme.com"]
        await save_fixture(organization)
        domain = OrganizationDomain(
            organization=organization, domain="acme.com", verified_at=utc_now()
        )
        await save_fixture(domain)

        response = await client.delete(
            f"/v1/organizations/{organization.id}/domains/{domain.id}"
        )

        assert response.status_code == 204
        enqueue_job_mock.assert_called_once_with(
            "organization_domain.unregister_payment_method_domains",
            domains=["acme.com"],
        )

    @pytest.mark.auth
    async def test_last_verified_domain_sso_enforced(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.sso_enforced = True
        await save_fixture(organization)
        auth_subject.organization_ids = frozenset({organization.id})
        domain = OrganizationDomain(
            organization=organization, domain="acme.com", verified_at=utc_now()
        )
        await save_fixture(domain)

        response = await client.delete(
            f"/v1/organizations/{organization.id}/domains/{domain.id}"
        )

        assert response.status_code == 409
        response = await client.get(f"/v1/organizations/{organization.id}/domains/")
        assert response.json()["pagination"]["total_count"] == 1

    @pytest.mark.auth
    async def test_pending_domain_sso_enforced(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.sso_enforced = True
        await save_fixture(organization)
        auth_subject.organization_ids = frozenset({organization.id})
        await save_fixture(
            OrganizationDomain(
                organization=organization, domain="acme.com", verified_at=utc_now()
            )
        )
        pending = OrganizationDomain(organization=organization, domain="acme.dev")
        await save_fixture(pending)

        response = await client.delete(
            f"/v1/organizations/{organization.id}/domains/{pending.id}"
        )

        assert response.status_code == 204

    @pytest.mark.auth
    async def test_other_verified_domain_sso_enforced(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.sso_enforced = True
        await save_fixture(organization)
        auth_subject.organization_ids = frozenset({organization.id})
        await save_fixture(
            OrganizationDomain(
                organization=organization, domain="acme.com", verified_at=utc_now()
            )
        )
        domain = OrganizationDomain(
            organization=organization, domain="acme.dev", verified_at=utc_now()
        )
        await save_fixture(domain)

        response = await client.delete(
            f"/v1/organizations/{organization.id}/domains/{domain.id}"
        )

        assert response.status_code == 204


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
class TestVerifyOrganizationDomain:
    async def test_anonymous(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        domain = OrganizationDomain(
            organization=organization,
            domain="acme.com",
            verification_record_value="TOKEN",
        )
        await save_fixture(domain)

        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/{domain.id}/verify"
        )
        assert response.status_code == 401

    @pytest.mark.api_version(V2026_10)
    @pytest.mark.auth
    async def test_not_available_before_2027_01(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        domain = OrganizationDomain(
            organization=organization,
            domain="acme.com",
            verification_record_value="TOKEN",
        )
        await save_fixture(domain)

        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/{domain.id}/verify"
        )
        assert response.status_code == 404

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        domain = OrganizationDomain(
            organization=organization,
            domain="acme.com",
            verification_record_value="TOKEN",
        )
        await save_fixture(domain)

        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/{domain.id}/verify"
        )
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_other_organization_domain(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        other = OrganizationDomain(
            organization=organization_second,
            domain="acme.com",
            verification_record_value="TOKEN",
        )
        await save_fixture(other)

        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/{other.id}/verify"
        )
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_record_not_found(
        self,
        mocker: MockerFixture,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        lookup_txt_mock = mocker.patch(
            "polar.organization_domain.service._lookup_txt", return_value={"OTHER"}
        )
        domain = OrganizationDomain(
            organization=organization,
            domain="acme.com",
            verification_record_value="TOKEN",
        )
        await save_fixture(domain)

        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/{domain.id}/verify"
        )
        assert response.status_code == 400
        lookup_txt_mock.assert_called_once_with("_polar-challenge.acme.com")

    @pytest.mark.auth
    async def test_verified_elsewhere(
        self,
        mocker: MockerFixture,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch(
            "polar.organization_domain.service._lookup_txt", return_value={"TOKEN"}
        )
        await save_fixture(
            OrganizationDomain(
                organization=organization_second,
                domain="acme.com",
                verified_at=utc_now(),
            )
        )
        domain = OrganizationDomain(
            organization=organization,
            domain="acme.com",
            verification_record_value="TOKEN",
        )
        await save_fixture(domain)

        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/{domain.id}/verify"
        )
        assert response.status_code == 409

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch(
            "polar.organization_domain.service._lookup_txt",
            return_value={"v=spf1 -all", "TOKEN"},
        )
        enqueue_job_mock = mocker.patch("polar.organization_domain.service.enqueue_job")
        organization.embed_hosts = [
            "localhost:3000",
            "acme.com",
            "shop.acme.com",
            "notacme.com",
        ]
        await save_fixture(organization)
        domain = OrganizationDomain(
            organization=organization,
            domain="acme.com",
            verification_record_value="TOKEN",
        )
        await save_fixture(domain)

        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/{domain.id}/verify"
        )
        assert response.status_code == 200
        assert response.json()["verified_at"] is not None
        updated = await session.get(Organization, organization.id)
        assert updated is not None
        assert updated.embed_hosts == [
            "localhost:3000",
            "acme.com",
            "shop.acme.com",
            "notacme.com",
            "*.acme.com",
        ]
        enqueue_job_mock.assert_called_once_with(
            "organization_domain.register_payment_method_domains",
            domains=["acme.com", "shop.acme.com"],
        )

    @pytest.mark.auth
    async def test_valid_subdomain(
        self,
        mocker: MockerFixture,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch(
            "polar.organization_domain.service._lookup_txt", return_value={"TOKEN"}
        )
        enqueue_job_mock = mocker.patch("polar.organization_domain.service.enqueue_job")
        domain = OrganizationDomain(
            organization=organization,
            domain="shop.acme.com",
            verification_record_value="TOKEN",
        )
        await save_fixture(domain)

        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/{domain.id}/verify"
        )
        assert response.status_code == 200
        enqueue_job_mock.assert_called_once_with(
            "organization_domain.register_payment_method_domains",
            domains=["shop.acme.com"],
        )

    @pytest.mark.auth
    async def test_valid_concurrent_embed_hosts_update(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        async def lookup_txt(name: str) -> set[str]:
            await session.execute(
                update(Organization)
                .where(Organization.id == organization.id)
                .values(embed_hosts=["other.com"])
                .execution_options(synchronize_session=False)
            )
            return {"TOKEN"}

        mocker.patch(
            "polar.organization_domain.service._lookup_txt", side_effect=lookup_txt
        )
        domain = OrganizationDomain(
            organization=organization,
            domain="acme.com",
            verification_record_value="TOKEN",
        )
        await save_fixture(domain)

        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/{domain.id}/verify"
        )
        assert response.status_code == 200
        updated = await session.get(Organization, organization.id)
        assert updated is not None
        assert updated.embed_hosts == ["other.com", "acme.com", "*.acme.com"]

    @pytest.mark.auth
    async def test_valid_shared_host(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch(
            "polar.organization_domain.service._lookup_txt", return_value={"TOKEN"}
        )
        domain = OrganizationDomain(
            organization=organization,
            domain="github.io",
            verification_record_value="TOKEN",
        )
        await save_fixture(domain)

        response = await client.post(
            f"/v1/organizations/{organization.id}/domains/{domain.id}/verify"
        )
        assert response.status_code == 200
        updated = await session.get(Organization, organization.id)
        assert updated is not None
        assert updated.embed_hosts == ["github.io"]
