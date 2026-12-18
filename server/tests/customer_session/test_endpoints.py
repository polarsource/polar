import uuid

import pytest
from httpx2 import AsyncClient

from polar.kit.versioning import APIVersion
from polar.models import (
    Customer,
    Member,
    Organization,
    Platform,
    User,
    UserOrganization,
)
from polar.models.customer import CustomerType
from polar.models.member import MemberRole
from polar.models.member_session import MEMBER_SESSION_TOKEN_PREFIX
from polar.models.user_organization import OrganizationRole
from polar.version import V2026_10, V2027_01
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_account,
    create_customer,
    create_organization,
)


@pytest.mark.anyio
class TestCreate:
    @pytest.mark.auth
    async def test_hosted_portal_unavailable(
        self,
        client: AsyncClient,
        customer: Customer,
        organization: Organization,
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
    ) -> None:
        organization.platform = Platform(name="Platform")
        await save_fixture(organization)
        response = await client.post(
            "/v1/customer-sessions/", json={"customer_id": str(customer.id)}
        )
        assert response.status_code == 403
        assert response.json()["error"] == "HostedPortalUnavailable"

    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/customer-sessions/", json={"customer_id": str(uuid.uuid4())}
        )
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_cant_manage_customer(
        self, client: AsyncClient, customer: Customer
    ) -> None:
        response = await client.post(
            "/v1/customer-sessions/", json={"customer_id": str(customer.id)}
        )
        assert response.status_code == 422

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_customer_id(
        self,
        client: AsyncClient,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/customer-sessions/", json={"customer_id": str(customer.id)}
        )
        assert response.status_code == 201

        json = response.json()

        assert json["token"].startswith(MEMBER_SESSION_TOKEN_PREFIX)
        assert json["customer_id"] == str(customer.id)
        assert json["token"] in json["customer_portal_url"]

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_external_customer_id(
        self,
        client: AsyncClient,
        customer_external_id: Customer,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/customer-sessions/",
            json={"external_customer_id": customer_external_id.external_id},
        )
        assert response.status_code == 201

        json = response.json()

        assert json["token"].startswith(MEMBER_SESSION_TOKEN_PREFIX)
        assert json["customer_id"] == str(customer_external_id.id)
        assert json["token"] in json["customer_portal_url"]

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_return_url(
        self,
        client: AsyncClient,
        customer_external_id: Customer,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/customer-sessions/",
            json={
                "external_customer_id": customer_external_id.external_id,
                "return_url": "https://example.com/return",
            },
        )
        assert response.status_code == 201

        json = response.json()

        assert json["token"].startswith(MEMBER_SESSION_TOKEN_PREFIX)
        assert json["customer_id"] == str(customer_external_id.id)
        assert json["token"] in json["customer_portal_url"]
        assert json["return_url"] == "https://example.com/return"

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_email_url_encoding(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="contact+test@example.com",
        )

        response = await client.post(
            "/v1/customer-sessions/", json={"customer_id": str(customer.id)}
        )
        assert response.status_code == 201

        json = response.json()
        portal_url = json["customer_portal_url"]

        # The email should be URL-encoded in the portal URL
        # The + should be encoded as %2B, not left as +
        assert (
            "contact%2Btest%40example.com" in portal_url
            or "contact%2Btest@example.com" in portal_url
        )
        # Ensure it's not incorrectly using the unencoded + sign
        assert "contact+test@example.com" not in portal_url

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_allows_when_member_model_not_enabled(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        # An org that isn't migrated to the member model still gets a customer session
        organization.feature_settings = {"member_model_enabled": False}
        await save_fixture(organization)

        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="test@example.com",
        )

        response = await client.post(
            "/v1/customer-sessions/", json={"customer_id": str(customer.id)}
        )

        assert response.status_code == 201
        json = response.json()
        assert json["customer_id"] == str(customer.id)

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_creates_member_session_when_member_model_enabled(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        # When member_model_enabled is true, should create MemberSession for owner
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="test@example.com",
        )

        # Create owner member for the customer
        member = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email=customer.email,
            name="Owner Member",
            role=MemberRole.owner,
        )
        await save_fixture(member)

        response = await client.post(
            "/v1/customer-sessions/", json={"customer_id": str(customer.id)}
        )

        assert response.status_code == 201
        json = response.json()
        # Should return a member session token, not a customer session token
        assert json["token"].startswith(MEMBER_SESSION_TOKEN_PREFIX)
        assert json["customer_id"] == str(customer.id)
        assert json["token"] in json["customer_portal_url"]

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_auto_creates_owner_when_member_model_enabled(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        # When member_model_enabled but no owner member exists,
        # the graceful fallback auto-creates one and returns a MemberSession.
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="test@example.com",
        )

        response = await client.post(
            "/v1/customer-sessions/", json={"customer_id": str(customer.id)}
        )

        assert response.status_code == 201

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_member_id_creates_session_for_specific_member(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        customer = await create_customer(
            save_fixture, organization=organization, email="test@example.com"
        )

        # Create owner and a second member
        owner = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email=customer.email,
            name="Owner",
            role=MemberRole.owner,
        )
        other_member = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email="other@example.com",
            name="Other Member",
            role=MemberRole.member,
        )
        await save_fixture(owner)
        await save_fixture(other_member)

        response = await client.post(
            "/v1/customer-sessions/",
            json={
                "customer_id": str(customer.id),
                "member_id": str(other_member.id),
            },
        )

        assert response.status_code == 201
        json = response.json()
        assert json["token"].startswith(MEMBER_SESSION_TOKEN_PREFIX)
        assert json["customer_id"] == str(customer.id)

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_member_id_not_found(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        customer = await create_customer(
            save_fixture, organization=organization, email="test@example.com"
        )

        response = await client.post(
            "/v1/customer-sessions/",
            json={
                "customer_id": str(customer.id),
                "member_id": str(uuid.uuid4()),
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_team_customer_without_owner(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        customer = await create_customer(
            save_fixture, organization=organization, email="test@example.com"
        )
        customer.type = CustomerType.team
        await save_fixture(customer)

        response = await client.post(
            "/v1/customer-sessions/", json={"customer_id": str(customer.id)}
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "customer_id"]

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_team_customer_with_member_id(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        customer = await create_customer(
            save_fixture, organization=organization, email="test@example.com"
        )
        customer.type = CustomerType.team
        await save_fixture(customer)

        member = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email="member@example.com",
            name="Team Member",
            role=MemberRole.member,
        )
        await save_fixture(member)

        response = await client.post(
            "/v1/customer-sessions/",
            json={
                "customer_id": str(customer.id),
                "member_id": str(member.id),
            },
        )

        assert response.status_code == 201
        json = response.json()
        assert json["token"].startswith(MEMBER_SESSION_TOKEN_PREFIX)
        assert json["customer_id"] == str(customer.id)

    @pytest.mark.api_version(V2026_10, V2027_01)
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_external_member_id(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        customer = await create_customer(
            save_fixture, organization=organization, email="test@example.com"
        )

        member = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email="member@example.com",
            name="Member",
            role=MemberRole.member,
            external_id="ext_member_123",
        )
        await save_fixture(member)

        response = await client.post(
            "/v1/customer-sessions/",
            json={
                "customer_id": str(customer.id),
                "external_member_id": "ext_member_123",
            },
        )

        assert response.status_code == 201
        json = response.json()
        assert json["token"].startswith(MEMBER_SESSION_TOKEN_PREFIX)
        assert json["customer_id"] == str(customer.id)

    @pytest.mark.api_version(V2026_10, V2027_01)
    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("fields", "conflict"),
        [
            (
                {"customer_id", "external_customer_id"},
                "customer_id and external_customer_id",
            ),
            (
                {"customer_id", "member_id", "external_member_id"},
                "member_id and external_member_id",
            ),
        ],
    )
    async def test_polar_and_external_id_of_same_entity(
        self,
        fields: set[str],
        conflict: str,
        api_version: APIVersion,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        customer_external_id: Customer,
    ) -> None:
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)
        member = Member(
            customer_id=customer_external_id.id,
            organization_id=organization.id,
            email="member@example.com",
            role=MemberRole.member,
            external_id="ext_member_123",
        )
        await save_fixture(member)
        body = {
            "customer_id": str(customer_external_id.id),
            "external_customer_id": customer_external_id.external_id,
            "member_id": str(member.id),
            "external_member_id": member.external_id,
        }

        response = await client.post(
            "/v1/customer-sessions/",
            json={key: value for key, value in body.items() if key in fields},
        )

        if api_version == V2027_01:
            assert response.status_code == 422
            assert conflict in response.json()["detail"][0]["msg"]
        else:
            assert response.status_code == 201

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_external_member_id_not_found(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        customer = await create_customer(
            save_fixture, organization=organization, email="test@example.com"
        )

        response = await client.post(
            "/v1/customer-sessions/",
            json={
                "customer_id": str(customer.id),
                "external_member_id": "nonexistent",
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_external_customer_id_ambiguous_across_organizations(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        user: User,
    ) -> None:
        await create_customer(
            save_fixture,
            organization=organization,
            external_id="cus_dup",
            email="a@example.com",
        )

        # A second org the same user belongs to has a customer with the same
        # external ID, making the external lookup ambiguous.
        other_account = await create_account(save_fixture, user)
        other_org = await create_organization(save_fixture, other_account)
        await save_fixture(UserOrganization(user=user, organization=other_org))
        await create_customer(
            save_fixture,
            organization=other_org,
            external_id="cus_dup",
            email="b@example.com",
        )

        response = await client.post(
            "/v1/customer-sessions/",
            json={"external_customer_id": "cus_dup"},
        )
        assert response.status_code == 409


@pytest.mark.anyio
@pytest.mark.auth
@pytest.mark.parametrize("role", list(OrganizationRole))
@pytest.mark.parametrize("customer_type", list(CustomerType))
@pytest.mark.parametrize("id_field", ["customer_id", "external_customer_id"])
class TestOrganizationPermissions:
    async def test_create(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
        member_owner: Member,
        save_fixture: SaveFixture,
        role: OrganizationRole,
        customer_type: CustomerType,
        id_field: str,
    ) -> None:
        user_organization.role = role
        customer.type = customer_type
        customer.external_id = "permission-customer"
        await save_fixture(user_organization)
        await save_fixture(customer)

        body = {
            id_field: str(customer.id)
            if id_field == "customer_id"
            else customer.external_id,
            "member_id": str(member_owner.id),
        }
        response = await client.post("/v1/customer-sessions/", json=body)
        assert response.status_code == (
            403 if role == OrganizationRole.finance else 201
        )
        if role != OrganizationRole.finance:
            assert response.json()["token"].startswith(MEMBER_SESSION_TOKEN_PREFIX)
