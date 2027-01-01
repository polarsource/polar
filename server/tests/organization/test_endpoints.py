import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.agent.repository import AgentRepository
from polar.auth.models import AuthSubject
from polar.auth.scope import Scope
from polar.auth.service import auth as auth_service
from polar.config import settings
from polar.integrations.polar.service import PolarSelfService
from polar.kit.utils import utc_now
from polar.kit.versioning import APIVersion
from polar.models import (
    Agent,
    Customer,
    OAuth2Token,
    OrganizationDomain,
    OrganizationInvitation,
    OrganizationSSOConnection,
    Platform,
    Product,
    User,
)
from polar.models.account import Account
from polar.models.organization import (
    Organization,
    OrganizationSocials,
    OrganizationStatus,
)
from polar.models.organization_sso_connection import (
    OIDCAuthMethod,
    OIDCConfiguration,
    OrganizationSSOConnectionType,
)
from polar.models.subscription import SubscriptionStatus
from polar.models.user_organization import OrganizationRole, UserOrganization
from polar.organization.repository import OrganizationRepository
from polar.organization.schemas import DISPUTE_AUTO_ACCEPT_MAX_AMOUNT
from polar.organization_invitation.repository import OrganizationInvitationRepository
from polar.organization_review.schemas import ReviewContext
from polar.payout_account.service import PayoutAccountServiceError
from polar.postgres import AsyncSession
from polar.user_organization.service import (
    user_organization as user_organization_service,
)
from polar.version import V2026_10, V2027_01
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_account,
    create_appeal_case,
    create_customer,
    create_order,
    create_organization_review,
    create_payout_account,
    create_subscription,
    create_user,
    create_verified_organization_email,
)

# The organization fixture is created now, which is past the cutoff from
# 4 August 2026 onwards. Tests that assert the unenforced behaviour pin it.


@pytest.mark.anyio
class TestListOrganizations:
    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_platform_can_list_and_get_owned_blocked_organization(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        organization.set_status(OrganizationStatus.BLOCKED)
        await save_fixture(organization)

        response = await client.get("/v1/organizations/")
        assert response.status_code == 200
        assert [item["id"] for item in response.json()["items"]] == [
            str(organization.id)
        ]

        response = await client.get(f"/v1/organizations/{organization.id}")
        assert response.status_code == 200
        response = await client.get(f"/v1/organizations/{organization_second.id}")
        assert response.status_code == 404

    @pytest.mark.api_version(V2026_10, V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_external_id_filter(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        organization: Organization,
        organization_second: Organization,
        save_fixture: SaveFixture,
    ) -> None:
        organization.external_id = "acme"
        organization_second.platform = Platform(name="Other")
        organization_second.external_id = "other"
        await save_fixture(organization_second)

        response = await client.get(
            "/v1/organizations/", params={"external_id": "other"}
        )
        assert response.status_code == 200
        assert response.json()["pagination"]["total_count"] == (
            0 if api_version == V2027_01 else 1
        )

        response = await client.get(
            "/v1/organizations/", params={"external_id": ["other", "acme"]}
        )
        assert [item["id"] for item in response.json()["items"]] == [
            str(organization.id)
        ]

    @pytest.mark.auth
    async def test_slug_filter_excludes_platform_organizations(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.platform = Platform(name="Partner")
        await save_fixture(organization)

        response = await client.get(
            "/v1/organizations/", params={"slug": organization.slug}
        )
        assert response.status_code == 200
        assert response.json()["items"] == []

        response = await client.get(f"/v1/organizations/{organization.id}")
        assert response.status_code == 200

    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/organizations/")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_member(self, client: AsyncClient) -> None:
        response = await client.get("/v1/organizations/")

        assert response.status_code == 200

        json = response.json()
        assert json["pagination"]["total_count"] == 0

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
        AuthSubjectFixture(subject="agent"),
    )
    async def test_valid(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get("/v1/organizations/")

        assert response.status_code == 200

        json = response.json()
        assert json["pagination"]["total_count"] == 1
        assert json["items"][0]["id"] == str(organization.id)


@pytest.mark.anyio
class TestListRoles:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(f"/v1/organizations/{organization.id}/roles")
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_member(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(f"/v1/organizations/{organization.id}/roles")
        assert response.status_code == 404

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(f"/v1/organizations/{organization.id}/roles")

        assert response.status_code == 200
        roles = response.json()
        role_ids = {entry["id"] for entry in roles}
        assert role_ids == {
            OrganizationRole.member.value,
            OrganizationRole.admin.value,
            OrganizationRole.owner.value,
            OrganizationRole.finance.value,
        }
        # Every role's permissions list is non-empty.
        for entry in roles:
            assert isinstance(entry["permissions"], list)
            assert len(entry["permissions"]) > 0


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
class TestOrganizationExternalID:
    @pytest.mark.auth(
        AuthSubjectFixture(subject="platform", scopes={Scope.organizations_write}),
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
        AuthSubjectFixture(subject="agent"),
    )
    async def test_update_and_get(
        self,
        client: AsyncClient,
        organization: Organization,
        platform: Platform,
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
    ) -> None:
        organization.external_id = "slug"
        await save_fixture(organization)

        response = await client.patch(
            "/v1/organizations/external/slug", json={"name": "Acme"}
        )
        assert response.status_code == 200
        assert response.json()["id"] == str(organization.id)

        response = await client.get("/v1/organizations/external/slug")
        assert response.status_code == 200
        assert response.json()["name"] == "Acme"

    @pytest.mark.auth(
        AuthSubjectFixture(subject="platform", scopes={Scope.organizations_read})
    )
    async def test_read_only(
        self,
        client: AsyncClient,
        organization: Organization,
        save_fixture: SaveFixture,
    ) -> None:
        organization.external_id = "acme"
        await save_fixture(organization)

        response = await client.get("/v1/organizations/external/acme")
        assert response.status_code == 200
        response = await client.patch(
            "/v1/organizations/external/acme", json={"name": "Updated"}
        )
        assert response.status_code == 403

    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_other_platform(
        self,
        client: AsyncClient,
        organization_second: Organization,
        save_fixture: SaveFixture,
    ) -> None:
        organization_second.platform = Platform(name="Other")
        organization_second.external_id = "acme"
        await save_fixture(organization_second)

        response = await client.get("/v1/organizations/external/acme")
        assert response.status_code == 404
        response = await client.patch(
            "/v1/organizations/external/acme", json={"name": "Updated"}
        )
        assert response.status_code == 404

    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_outside_requested_organization(
        self,
        client: AsyncClient,
        auth_subject: AuthSubject[Platform],
        organization: Organization,
        organization_second: Organization,
        save_fixture: SaveFixture,
    ) -> None:
        organization.external_id = "acme"
        organization_second.platform = auth_subject.subject
        await save_fixture(organization)
        await save_fixture(organization_second)
        auth_subject.organization_ids = frozenset({organization_second.id})

        response = await client.get("/v1/organizations/external/acme")
        assert response.status_code == 404
        response = await client.patch(
            "/v1/organizations/external/acme", json={"name": "Updated"}
        )
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_member_cannot_update(
        self,
        client: AsyncClient,
        organization: Organization,
        platform: Platform,
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
    ) -> None:
        organization.external_id = "acme"
        user_organization.role = OrganizationRole.member
        await save_fixture(user_organization)

        response = await client.get("/v1/organizations/external/acme")
        assert response.status_code == 200
        response = await client.patch(
            "/v1/organizations/external/acme", json={"name": "Updated"}
        )
        assert response.status_code == 403

    @pytest.mark.auth
    async def test_ambiguous_external_id(
        self,
        client: AsyncClient,
        organization: Organization,
        organization_second: Organization,
        platform: Platform,
        user: User,
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
    ) -> None:
        organization.external_id = organization_second.external_id = "acme"
        organization_second.platform = Platform(name="Other")
        await save_fixture(
            UserOrganization(user=user, organization=organization_second)
        )

        response = await client.get("/v1/organizations/external/acme")
        assert response.status_code == 409
        response = await client.patch(
            "/v1/organizations/external/acme", json={"name": "Updated"}
        )
        assert response.status_code == 409

        response = await client.get(
            "/v1/organizations/", params={"external_id": "acme"}
        )
        assert {item["id"] for item in response.json()["items"]} == {
            str(organization.id),
            str(organization_second.id),
        }

    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/organizations/external/acme")
        assert response.status_code == 401
        response = await client.patch("/v1/organizations/external/acme", json={})
        assert response.status_code == 401

    @pytest.mark.api_version(V2026_10)
    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_frozen_version(self, client: AsyncClient) -> None:
        response = await client.get("/v1/organizations/external/acme")
        assert response.status_code == 404
        response = await client.patch("/v1/organizations/external/acme", json={})
        assert response.status_code == 404


@pytest.mark.anyio
class TestGetOrganization:
    @pytest.mark.api_version(V2026_10, V2027_01)
    @pytest.mark.auth
    async def test_nullable_identity(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.platform = Platform(name="Platform")
        organization.name = None
        organization.slug = None
        await save_fixture(organization)

        response = await client.get(f"/v1/organizations/{organization.id}")

        assert response.status_code == 200
        data = response.json()
        if api_version == V2026_10:
            assert "display_name" not in data
            assert data["name"] == data["slug"] == ""
        else:
            assert data["display_name"] == str(organization.id)
            assert data["name"] is None
            assert data["slug"] is None

    @pytest.mark.api_version(V2026_10, V2027_01)
    @pytest.mark.auth
    async def test_snoozed_reported_as_review(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.status = OrganizationStatus.SNOOZED
        await save_fixture(organization)

        response = await client.get(f"/v1/organizations/{organization.id}")

        assert response.status_code == 200
        assert response.json()["status"] == "review"

    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(f"/v1/organizations/{organization.id}")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_member(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(f"/v1/organizations/{organization.id}")

        assert response.status_code == 404

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_not_existing(self, client: AsyncClient) -> None:
        response = await client.get(f"/v1/organizations/{uuid.uuid4()}")

        assert response.status_code == 404

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
        AuthSubjectFixture(subject="agent"),
    )
    async def test_valid(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(f"/v1/organizations/{organization.id}")

        assert response.status_code == 200

        json = response.json()
        assert json["id"] == str(organization.id)

    @pytest.mark.auth
    async def test_auto_proration_behavior(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.subscription_settings = {
            **organization.subscription_settings,
            "proration_behavior": "auto",
        }
        await save_fixture(organization)

        response = await client.get(f"/v1/organizations/{organization.id}")

        assert response.status_code == 200
        json = response.json()
        assert json["proration_behavior"] == "auto"
        assert json["subscription_settings"]["proration_behavior"] == "auto"


@pytest.mark.anyio
class TestCreateOrganization:
    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_without_organization_creates_one_and_is_linked_to_it(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        auth_subject: AuthSubject[Agent],
    ) -> None:
        auth_subject.subject.organization = None
        await save_fixture(auth_subject.subject)

        response = await client.post(
            "/v1/organizations/",
            json={"name": "Agent Organization", "slug": "agent-organization"},
        )

        assert response.status_code == 201
        agent = await AgentRepository.from_session(session).get_by_id(
            auth_subject.subject.id
        )
        assert agent is not None
        assert str(agent.organization_id) == response.json()["id"]

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_that_already_has_an_organization_cannot_create_another(
        self, session: AsyncSession, client: AsyncClient
    ) -> None:
        response = await client.post(
            "/v1/organizations/",
            json={"name": "Second Organization", "slug": "second-organization"},
        )

        assert response.status_code == 403
        assert response.json()["error"] == "CannotCreateOrganizationError"
        repository = OrganizationRepository.from_session(session)
        assert await repository.slug_exists("second-organization") is False

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_platform_without_slug(
        self,
        session: AsyncSession,
        client: AsyncClient,
        platform: Platform,
    ) -> None:
        response = await client.post(
            "/v1/organizations/", json={"name": "Platform Organization"}
        )

        assert response.status_code == 201
        repository = OrganizationRepository.from_session(session)
        organization = await repository.get_by_id(uuid.UUID(response.json()["id"]))
        assert organization is not None
        assert organization.platform_id == platform.id
        assert organization.slug is None
        assert organization.customer_invoice_prefix == str(organization.id)[:8].upper()
        members = await session.scalars(
            select(UserOrganization).where(
                UserOrganization.organization_id == organization.id
            )
        )
        assert members.all() == []

    @pytest.mark.api_version(V2026_10)
    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_platform_frozen_version(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/organizations/",
            json={"name": "Platform Organization", "slug": "platform-organization"},
        )

        assert response.status_code == 401

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_platform_external_id_and_invoice_prefix(
        self,
        client: AsyncClient,
        platform: Platform,
    ) -> None:
        response = await client.post(
            "/v1/organizations/",
            json={
                "name": "Platform Organization",
                "external_id": "acme",
                "customer_invoice_prefix": "acme",
            },
        )

        assert response.status_code == 201
        json = response.json()
        assert json["platform_id"] == str(platform.id)
        assert json["external_id"] == "acme"

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_platform_null_invoice_prefix(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/organizations/",
            json={"name": "Platform Organization", "customer_invoice_prefix": None},
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == [
            "body",
            "customer_invoice_prefix",
        ]

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_platform_slug_taken_outside_platform(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization_second: Organization,
        platform: Platform,
    ) -> None:
        response = await client.post(
            "/v1/organizations/",
            json={"name": "Platform Organization", "slug": organization_second.slug},
        )

        assert response.status_code == 201

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_platform_slug_taken_in_platform(
        self,
        client: AsyncClient,
        organization: Organization,
        platform: Platform,
    ) -> None:
        response = await client.post(
            "/v1/organizations/",
            json={"name": "Platform Organization", "slug": organization.slug},
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "slug"]

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_platform_external_id_taken(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        platform: Platform,
    ) -> None:
        organization.external_id = "acme"
        await save_fixture(organization)

        response = await client.post(
            "/v1/organizations/",
            json={"name": "Platform Organization", "external_id": "acme"},
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "external_id"]

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    @pytest.mark.parametrize(
        "payload",
        [
            pytest.param({"name": "User Organization"}, id="no slug"),
            pytest.param(
                {"name": "User Organization", "slug": "user-org", "external_id": "a"},
                id="external_id",
            ),
            pytest.param(
                {
                    "name": "User Organization",
                    "slug": "user-org",
                    "customer_invoice_prefix": "USER",
                },
                id="customer_invoice_prefix",
            ),
        ],
    )
    async def test_user_platform_fields(
        self, client: AsyncClient, payload: dict[str, str]
    ) -> None:
        response = await client.post("/v1/organizations/", json=payload)

        assert response.status_code == 422


@pytest.mark.anyio
class TestEnablePreviewAccess:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.post(
            f"/v1/organizations/{organization.id}/enable-preview-access"
        )

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_existing(self, client: AsyncClient) -> None:
        response = await client.post(
            f"/v1/organizations/{uuid.uuid4()}/enable-preview-access"
        )

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_not_admin(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.post(
            f"/v1/organizations/{organization.id}/enable-preview-access"
        )

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_forbidden_outside_sandbox(
        self,
        client: AsyncClient,
        mocker: MockerFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch.object(settings, "is_sandbox", return_value=False)

        response = await client.post(
            f"/v1/organizations/{organization.id}/enable-preview-access"
        )

        assert response.status_code == 403

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch.object(settings, "is_sandbox", return_value=True)
        organization.feature_settings = {"issue_funding_enabled": True}
        await save_fixture(organization)

        response = await client.post(
            f"/v1/organizations/{organization.id}/enable-preview-access"
        )

        assert response.status_code == 200
        feature_settings = response.json()["feature_settings"]
        for flag in PolarSelfService.PREVIEW_ACCESS_FEATURE_FLAGS:
            assert feature_settings[flag] is True
        # Existing flags are preserved.
        assert feature_settings["issue_funding_enabled"] is True


@pytest.mark.anyio
class TestUpdateOrganization:
    @pytest.mark.api_version(V2026_10, V2027_01)
    @pytest.mark.auth
    async def test_retired_details_are_removed_in_january(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        session: AsyncSession,
        save_fixture: SaveFixture,
    ) -> None:
        organization.details = {
            "about": "Historical description",
            "previous_annual_revenue": 1000,
        }
        await save_fixture(organization)
        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "details": {
                    "product_description": "Updated product",
                    "about": "Retired input",
                    "previous_annual_revenue": 2000,
                },
            },
        )
        assert response.status_code == 200

        repository = OrganizationRepository.from_session(session)
        updated_organization = await repository.get_by_id(organization.id)
        assert updated_organization is not None
        assert updated_organization.details is not None
        assert (
            updated_organization.details.get("product_description") == "Updated product"
        )
        if api_version == V2026_10:
            assert updated_organization.details.get("about") == "Retired input"
            assert updated_organization.details.get("previous_annual_revenue") == 2000
        else:
            assert "about" not in updated_organization.details
            assert "previous_annual_revenue" not in updated_organization.details

        response = await client.get(f"/v1/organizations/{updated_organization.id}/kyc")
        assert response.status_code == 200
        details = response.json()["details"]
        assert ("about" in details) is (api_version == V2026_10)
        assert ("previous_annual_revenue" in details) is (api_version == V2026_10)

    @pytest.mark.api_version(V2026_10, V2027_01)
    @pytest.mark.auth
    async def test_socials_are_ignored_and_removed_in_january(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        session: AsyncSession,
        save_fixture: SaveFixture,
    ) -> None:
        existing_socials: list[OrganizationSocials] = [
            {"platform": "x", "url": "https://x.com/polar"}
        ]
        organization.socials = existing_socials
        await save_fixture(organization)

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "socials": [{"platform": "github", "url": "https://github.com/polar"}]
            },
        )

        assert response.status_code == 200
        json = response.json()
        if api_version == V2026_10:
            assert json["socials"] == existing_socials
        else:
            assert "socials" not in json

        repository = OrganizationRepository.from_session(session)
        updated_organization = await repository.get_by_id(organization.id)
        assert updated_organization is not None
        assert updated_organization.socials == existing_socials

    @pytest.mark.api_version(V2026_10, V2027_01)
    @pytest.mark.auth
    async def test_embed_hosts_are_removed_in_january(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        session: AsyncSession,
    ) -> None:
        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={"embed_hosts": ["example.com"]},
        )

        assert response.status_code == 200
        assert ("embed_hosts" in response.json()) is (api_version == V2026_10)

        repository = OrganizationRepository.from_session(session)
        updated_organization = await repository.get_by_id(organization.id)
        assert updated_organization is not None
        assert updated_organization.embed_hosts == (
            ["example.com"] if api_version == V2026_10 else []
        )

    @pytest.mark.auth
    async def test_not_existing(self, client: AsyncClient) -> None:
        response = await client.patch(f"/v1/organizations/{uuid.uuid4()}", json={})

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_not_admin(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.patch(f"/v1/organizations/{organization.id}", json={})

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_valid_user(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/organizations/{organization.id}", json={"name": "Updated"}
        )

        assert response.status_code == 200

        json = response.json()
        assert json["name"] == "Updated"

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_can_update_its_own_organization(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.patch(
            f"/v1/organizations/{organization.id}", json={"name": "Updated"}
        )

        assert response.status_code == 200
        assert response.json()["name"] == "Updated"

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_cannot_update_another_agents_organization(
        self, client: AsyncClient, organization_second: Organization
    ) -> None:
        response = await client.patch(
            f"/v1/organizations/{organization_second.id}", json={"name": "Updated"}
        )

        assert response.status_code == 404

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_trial_ended_reactivation_period(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        subscription_settings = {
            "allow_multiple_subscriptions": False,
            "allow_customer_updates": True,
            "proration_behavior": "prorate",
            "benefit_revocation_grace_period": 0,
            "prevent_trial_abuse": False,
        }
        response = await client.get(f"/v1/organizations/{organization.id}")
        assert (
            response.json()["subscription_settings"]["trial_ended_reactivation_period"]
            == 14
        )

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "subscription_settings": {
                    **subscription_settings,
                    "trial_ended_reactivation_period": 0,
                }
            },
        )
        assert response.status_code == 200
        assert (
            response.json()["subscription_settings"]["trial_ended_reactivation_period"]
            == 0
        )

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "subscription_settings": {
                    **subscription_settings,
                    "benefit_revocation_grace_period": 7,
                }
            },
        )
        assert response.status_code == 200
        json = response.json()["subscription_settings"]
        assert json["benefit_revocation_grace_period"] == 7
        assert json["trial_ended_reactivation_period"] == 0

    @pytest.mark.api_version(V2026_10)
    @pytest.mark.auth
    async def test_trial_ended_reactivation_period_hidden_before_2027_01(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.subscription_settings = {
            **organization.subscription_settings,
            "trial_ended_reactivation_period": 0,
        }
        await save_fixture(organization)

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "subscription_settings": {
                    "allow_multiple_subscriptions": False,
                    "allow_customer_updates": True,
                    "proration_behavior": "prorate",
                    "benefit_revocation_grace_period": 7,
                    "prevent_trial_abuse": False,
                }
            },
        )

        assert response.status_code == 200
        json = response.json()["subscription_settings"]
        assert json["benefit_revocation_grace_period"] == 7
        assert "trial_ended_reactivation_period" not in json
        assert organization.trial_ended_reactivation_period == 0

    @pytest.mark.auth
    async def test_negative_trial_ended_reactivation_period(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "subscription_settings": {
                    "allow_multiple_subscriptions": False,
                    "allow_customer_updates": True,
                    "proration_behavior": "prorate",
                    "benefit_revocation_grace_period": 0,
                    "prevent_trial_abuse": False,
                    "trial_ended_reactivation_period": -1,
                }
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_negative_revenue_validation(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # Test negative future_annual_revenue
        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "details": {
                    "about": "Test company",
                    "product_description": "SaaS product",
                    "future_annual_revenue": -1000,
                    "switching": False,
                    "previous_annual_revenue": 25000,
                }
            },
        )

        assert response.status_code == 422
        error_detail = response.json()["detail"]
        assert any("future_annual_revenue" in str(error) for error in error_detail)

    @pytest.mark.auth
    async def test_negative_previous_revenue_validation(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # Test negative previous_annual_revenue
        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "details": {
                    "about": "Test company",
                    "product_description": "SaaS product",
                    "future_annual_revenue": 50000,
                    "switching": False,
                    "previous_annual_revenue": -5000,
                }
            },
        )

        assert response.status_code == 422
        error_detail = response.json()["detail"]
        assert any("previous_annual_revenue" in str(error) for error in error_detail)

    @pytest.mark.auth
    async def test_non_updatable_feature_flags_ignored(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.feature_settings = {
            "preview_access_enabled": True,
        }
        await save_fixture(organization)

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "feature_settings": {
                    "preview_access_enabled": False,
                    "off_session_charges_enabled": True,
                    "checkout_localization_enabled": True,
                },
            },
        )

        assert response.status_code == 200
        feature_settings = response.json()["feature_settings"]
        assert feature_settings["preview_access_enabled"] is True
        assert feature_settings["off_session_charges_enabled"] is False
        assert feature_settings["checkout_localization_enabled"] is True

    @pytest.mark.auth
    async def test_update_customer_portal_settings_without_customer_key(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # Regression test: orgs created before `customer.allow_email_change`
        # was added have no "customer" key in customer_portal_settings.
        # The frontend form sends the full settings on any toggle without
        # necessarily providing a "customer" value, which previously failed
        # validation with a 422.
        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "customer_portal_settings": {
                    "usage": {"show": True},
                    "subscription": {
                        "update_seats": False,
                        "update_plan": True,
                    },
                },
            },
        )

        assert response.status_code == 200
        settings = response.json()["customer_portal_settings"]
        assert settings["subscription"]["update_seats"] is False
        assert settings["subscription"]["update_plan"] is True

    @pytest.mark.auth
    async def test_update_customer_portal_settings_with_empty_customer(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # Regression test: react-hook-form registers the
        # `customer.allow_email_change` field but existing orgs have no
        # value, so the form serializes `customer: {}` (undefined stripped
        # by JSON). allow_email_change must be NotRequired so this validates.
        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "customer_portal_settings": {
                    "usage": {"show": True},
                    "subscription": {
                        "update_seats": False,
                        "update_plan": True,
                    },
                    "customer": {},
                },
            },
        )

        assert response.status_code == 200
        assert (
            response.json()["customer_portal_settings"]["subscription"]["update_seats"]
            is False
        )

    @pytest.mark.auth
    async def test_update_customer_portal_settings_with_full_customer(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "customer_portal_settings": {
                    "usage": {"show": True},
                    "subscription": {
                        "update_seats": True,
                        "update_plan": True,
                    },
                    "customer": {"allow_email_change": True},
                },
            },
        )

        assert response.status_code == 200
        settings = response.json()["customer_portal_settings"]
        assert settings["customer"]["allow_email_change"] is True

    @pytest.mark.auth
    async def test_update_customer_portal_settings_merge_preserves_omitted_keys(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # A PATCH omitting the NotRequired `update_units`, `pause` and
        # `customer` keys must preserve them, while the keys it does send
        # override. The follow-up GET reads from the database, so it covers
        # persistence too.
        organization.customer_portal_settings = {
            **organization.customer_portal_settings,
            "subscription": {
                **organization.customer_portal_settings.get("subscription", {}),
                "update_units": True,
                "pause": True,
            },
            "customer": {"allow_email_change": True},
        }
        await save_fixture(organization)

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "customer_portal_settings": {
                    "usage": {"show": False},
                    "subscription": {
                        "update_seats": False,
                        "update_plan": True,
                    },
                },
            },
        )
        assert response.status_code == 200

        response = await client.get(f"/v1/organizations/{organization.id}")
        assert response.status_code == 200
        settings = response.json()["customer_portal_settings"]
        assert settings["usage"]["show"] is False
        sub = settings["subscription"]
        assert sub["update_seats"] is False
        assert sub["update_plan"] is True
        assert sub["update_units"] is True
        assert sub["pause"] is True
        assert settings["customer"]["allow_email_change"] is True

    @pytest.mark.auth
    async def test_update_customer_portal_settings_empty_customer_preserves_stored_value(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # Every nested group is merged, not just `subscription`.
        organization.customer_portal_settings = {
            **organization.customer_portal_settings,
            "customer": {"allow_email_change": True},
        }
        await save_fixture(organization)

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "customer_portal_settings": {
                    "usage": {"show": True},
                    "subscription": {"update_seats": True, "update_plan": True},
                    "customer": {},
                },
            },
        )

        assert response.status_code == 200
        settings = response.json()["customer_portal_settings"]
        assert settings["customer"]["allow_email_change"] is True

    @pytest.mark.auth
    async def test_submit_for_review_requires_relevant_fields(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        update_response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "details": {
                    "product_description": "Too short",
                    "selling_categories": ["Software / SaaS"],
                    "pricing_models": ["Subscription"],
                    "switching": False,
                }
            },
        )
        assert update_response.status_code == 200

        response = await client.post(
            f"/v1/organizations/{organization.id}/submit-review"
        )

        assert response.status_code == 422
        error_locations = {tuple(error["loc"]) for error in response.json()["detail"]}
        assert ("body", "website") in error_locations
        assert ("body", "email") in error_locations
        assert ("body", "details", "product_description") in error_locations

    @pytest.mark.auth
    async def test_submit_for_review_requires_details(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        update_response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "website": "https://example.com",
                "email": "support@example.com",
            },
        )
        assert update_response.status_code == 200

        response = await client.post(
            f"/v1/organizations/{organization.id}/submit-review"
        )

        assert response.status_code == 422
        error_locations = {tuple(error["loc"]) for error in response.json()["detail"]}
        assert ("body", "details", "product_description") in error_locations

    @pytest.mark.auth
    async def test_submit_for_review_valid(
        self,
        client: AsyncClient,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        organization.status = OrganizationStatus.CREATED
        await save_fixture(organization)
        await create_verified_organization_email(
            save_fixture, organization, "support@example.com"
        )

        update_response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "website": "https://example.com",
                "email": "support@example.com",
                "details": {
                    "product_description": "Subscription SaaS for software teams and agencies.",
                    "selling_categories": ["Software / SaaS"],
                    "pricing_models": ["Subscription"],
                    "switching": False,
                },
            },
        )
        assert update_response.status_code == 200

        response = await client.post(
            f"/v1/organizations/{organization.id}/submit-review"
        )

        assert response.status_code == 200
        assert response.json()["details_submitted_at"] is not None
        enqueue_job_mock.assert_any_call(
            "organization_review.run_agent",
            organization_id=organization.id,
            context=ReviewContext.SUBMISSION,
        )

    @pytest.mark.auth
    async def test_submit_for_review_not_existing(self, client: AsyncClient) -> None:
        response = await client.post(f"/v1/organizations/{uuid.uuid4()}/submit-review")

        assert response.status_code == 404


@pytest.mark.anyio
class TestUpdateDisputeSettings:
    async def _enable(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        *,
        auto_accept: bool = True,
    ) -> None:
        organization.feature_settings = {"dispute_auto_accept_enabled": auto_accept}
        await save_fixture(organization)

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await self._enable(save_fixture, organization)

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={"dispute_settings": {"auto_accept_below_amount": 2500}},
        )

        assert response.status_code == 200
        dispute_settings = response.json()["dispute_settings"]
        assert dispute_settings["auto_accept_below_amount"] == 2500

    @pytest.mark.auth
    async def test_flag_disabled(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await self._enable(save_fixture, organization, auto_accept=False)

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={"dispute_settings": {"auto_accept_below_amount": 2500}},
        )

        assert response.status_code == 403

    @pytest.mark.auth
    async def test_above_ceiling(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await self._enable(save_fixture, organization)

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={
                "dispute_settings": {
                    "auto_accept_below_amount": DISPUTE_AUTO_ACCEPT_MAX_AMOUNT + 1,
                },
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_clear(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await self._enable(save_fixture, organization)
        organization.dispute_settings = {"auto_accept_below_amount": 2500}
        await save_fixture(organization)

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={"dispute_settings": {"auto_accept_below_amount": None}},
        )

        assert response.status_code == 200
        assert response.json()["dispute_settings"]["auto_accept_below_amount"] is None

    @pytest.mark.auth
    async def test_empty_object_keeps_threshold(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await self._enable(save_fixture, organization)
        organization.dispute_settings = {"auto_accept_below_amount": 2500}
        await save_fixture(organization)

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={"dispute_settings": {}},
        )

        assert response.status_code == 200
        assert response.json()["dispute_settings"]["auto_accept_below_amount"] == 2500

    @pytest.mark.auth
    async def test_flag_not_self_grantable(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await self._enable(save_fixture, organization, auto_accept=False)

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={"feature_settings": {"dispute_auto_accept_enabled": True}},
        )

        assert response.status_code == 200
        assert (
            response.json()["feature_settings"]["dispute_auto_accept_enabled"] is False
        )


@pytest.mark.anyio
class TestInviteOrganization:
    @pytest.mark.auth
    async def test_not_existing(self, client: AsyncClient) -> None:
        response = await client.post(
            f"/v1/organizations/{uuid.uuid4()}/members/invite",
            json={"email": "test@polar.sh"},
        )

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_inviter_not_part_of_org(
        self,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        # user_organization: UserOrganization,
    ) -> None:
        members_before = await user_organization_service.list_by_org(
            session, organization.id
        )
        response = await client.post(
            f"/v1/organizations/{organization.id}/members/invite",
            json={"email": "test@polar.sh"},
        )
        assert response.status_code == 404

        members_after = await user_organization_service.list_by_org(
            session, organization.id
        )

        assert set(members_after) == set(members_before)

    @pytest.mark.auth
    @pytest.mark.keep_session_state
    async def test_inviter_part_of_org(
        self,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        email_to_invite = "Test@polar.sh"

        members_before = await user_organization_service.list_by_org(
            session, organization.id
        )
        response = await client.post(
            f"/v1/organizations/{organization.id}/members/invite",
            json={"email": email_to_invite},
        )
        assert response.status_code == 201
        assert response.json()["email"] == "test@polar.sh"

        members_after = await user_organization_service.list_by_org(
            session, organization.id
        )
        assert set(members_after) == set(members_before)

        user = await session.scalar(select(User).where(User.email == "test@polar.sh"))
        assert user is None

        invitations = (
            await session.scalars(
                select(OrganizationInvitation).where(
                    OrganizationInvitation.organization_id == organization.id
                )
            )
        ).all()
        assert len(invitations) == 1
        assert invitations[0].email == "test@polar.sh"
        assert invitations[0].role == OrganizationRole.member
        assert invitations[0].accepted_at is None

    @pytest.mark.auth
    async def test_with_role(
        self,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            f"/v1/organizations/{organization.id}/members/invite",
            json={"email": "test@polar.sh", "role": "finance"},
        )

        assert response.status_code == 201
        assert response.json()["role"] == "finance"
        invitation = (
            await session.scalars(
                select(OrganizationInvitation).where(
                    OrganizationInvitation.organization_id == organization.id
                )
            )
        ).one()
        assert invitation.role == OrganizationRole.finance

    @pytest.mark.auth
    async def test_owner_role(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            f"/v1/organizations/{organization.id}/members/invite",
            json={"email": "test@polar.sh", "role": "owner"},
        )

        assert response.status_code == 422

    @pytest.mark.auth
    @pytest.mark.keep_session_state
    async def test_reinvite_refreshes_token(
        self,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        token_hashes = []
        for role in ("member", "finance"):
            response = await client.post(
                f"/v1/organizations/{organization.id}/members/invite",
                json={"email": "test@polar.sh", "role": role},
            )
            assert response.status_code == 201

            invitations = (
                await session.scalars(
                    select(OrganizationInvitation)
                    .where(OrganizationInvitation.organization_id == organization.id)
                    .execution_options(populate_existing=True)
                )
            ).all()
            assert len(invitations) == 1
            assert invitations[0].role == role
            token_hashes.append(invitations[0].token_hash)

        assert token_hashes[0] != token_hashes[1]

    @pytest.mark.auth
    async def test_concurrent_invite_reuses_pending(
        self,
        mocker: MockerFixture,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            f"/v1/organizations/{organization.id}/members/invite",
            json={"email": "test@polar.sh"},
        )
        assert response.status_code == 201
        statement = select(OrganizationInvitation).where(
            OrganizationInvitation.organization_id == organization.id
        )
        pending = (await session.scalars(statement)).one()
        first_token_hash = pending.token_hash

        mocker.patch.object(
            OrganizationInvitationRepository,
            "get_pending_by_email",
            side_effect=[None, pending],
        )
        response = await client.post(
            f"/v1/organizations/{organization.id}/members/invite",
            json={"email": "test@polar.sh"},
        )

        assert response.status_code == 201
        invitations = (
            await session.scalars(statement.execution_options(populate_existing=True))
        ).all()
        assert len(invitations) == 1
        assert invitations[0].token_hash != first_token_hash

    @pytest.mark.auth
    @pytest.mark.keep_session_state
    async def test_already_member(
        self,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        user_organization_second: UserOrganization,
    ) -> None:
        response = await client.post(
            f"/v1/organizations/{organization.id}/members/invite",
            json={"email": user_organization_second.user.email.upper()},
        )
        assert response.status_code == 409

        invitations = (
            await session.scalars(
                select(OrganizationInvitation).where(
                    OrganizationInvitation.organization_id == organization.id
                )
            )
        ).all()
        assert invitations == []


@pytest.mark.anyio
class TestSetMemberRole:
    @pytest.mark.auth
    @pytest.mark.keep_session_state
    async def test_promote_member_to_admin(
        self,
        client: AsyncClient,
        organization: Organization,
        user_second: User,
        user_organization: UserOrganization,
        user_organization_second: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/organizations/{organization.id}/members/{user_second.id}",
            json={"role": "admin"},
        )

        assert response.status_code == 200
        json = response.json()
        assert json["user_id"] == str(user_second.id)
        assert json["role"] == "admin"

    @pytest.mark.auth
    @pytest.mark.keep_session_state
    async def test_assign_finance_role(
        self,
        client: AsyncClient,
        organization: Organization,
        user_second: User,
        user_organization: UserOrganization,
        user_organization_second: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/organizations/{organization.id}/members/{user_second.id}",
            json={"role": "finance"},
        )

        assert response.status_code == 200
        assert response.json()["role"] == "finance"

    @pytest.mark.auth
    @pytest.mark.keep_session_state
    async def test_demote_admin_to_member(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_second: User,
        user_organization: UserOrganization,
        user_organization_second: UserOrganization,
    ) -> None:
        user_organization_second.role = OrganizationRole.admin
        await save_fixture(user_organization_second)

        response = await client.patch(
            f"/v1/organizations/{organization.id}/members/{user_second.id}",
            json={"role": "member"},
        )

        assert response.status_code == 200
        assert response.json()["role"] == "member"

    @pytest.mark.auth
    async def test_owner_role_in_body_rejected(
        self,
        client: AsyncClient,
        organization: Organization,
        user_second: User,
        user_organization: UserOrganization,
        user_organization_second: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/organizations/{organization.id}/members/{user_second.id}",
            json={"role": "owner"},
        )

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_cannot_demote_owner(
        self,
        client: AsyncClient,
        organization: Organization,
        user: User,
        user_organization: UserOrganization,
    ) -> None:
        # `user_organization` defaults to role=owner; the endpoint must
        # refuse moving the owner to admin/member.
        response = await client.patch(
            f"/v1/organizations/{organization.id}/members/{user.id}",
            json={"role": "admin"},
        )

        assert response.status_code == 403
        assert "owner" in response.json()["detail"].lower()

    @pytest.mark.auth
    async def test_target_user_not_member_returns_404(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/organizations/{organization.id}/members/{uuid.uuid4()}",
            json={"role": "admin"},
        )

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_caller_not_admin_returns_403(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_second: User,
        user_organization: UserOrganization,
        user_organization_second: UserOrganization,
    ) -> None:
        # Caller is a regular member, not an admin/owner.
        user_organization.role = OrganizationRole.member
        await save_fixture(user_organization)

        response = await client.patch(
            f"/v1/organizations/{organization.id}/members/{user_second.id}",
            json={"role": "admin"},
        )

        assert response.status_code == 403


@pytest.mark.anyio
@pytest.mark.auth
async def test_list_members(
    session: AsyncSession,
    organization: Organization,
    user_organization: UserOrganization,  # makes User a member of Organization
    user_organization_second: UserOrganization,  # adds another member
    client: AsyncClient,
) -> None:
    response = await client.get(f"/v1/organizations/{organization.id}/members")

    assert response.status_code == 200

    json = response.json()
    assert len(json["items"]) == 2


@pytest.mark.anyio
@pytest.mark.auth
async def test_list_members_not_member(
    session: AsyncSession,
    organization: Organization,
    # user_organization: UserOrganization,  # makes User a member of Organization
    user_organization_second: UserOrganization,  # adds another member
    client: AsyncClient,
) -> None:
    response = await client.get(f"/v1/organizations/{organization.id}/members")

    assert response.status_code == 404


@pytest.mark.anyio
class TestGetEmbedStatus:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(f"/v1/organizations/{organization.id}/embed-status")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_hosts_configured(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.embed_hosts = ["example.com"]
        await save_fixture(organization)

        response = await client.get(f"/v1/organizations/{organization.id}/embed-status")

        assert response.status_code == 200
        json = response.json()
        assert json["embed_hosts"] == ["example.com"]

    @pytest.mark.auth
    async def test_wallet_hosts(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.embed_hosts = [
            "acme.com",
            "shop.acme.com:8443",
            "*.acme.com",
            "other.com",
        ]
        await save_fixture(organization)
        await save_fixture(
            OrganizationDomain(
                organization=organization, domain="acme.com", verified_at=utc_now()
            )
        )

        response = await client.get(f"/v1/organizations/{organization.id}/embed-status")

        assert response.status_code == 200
        json = response.json()
        assert json["wallet_hosts"] == ["acme.com", "shop.acme.com:8443"]
        assert json["pending_wallet_hosts"] == []

    @pytest.mark.auth
    async def test_pending_wallet_hosts(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        organization.embed_hosts = ["shop.acme.com", "*.acme.com", "other.com"]
        await save_fixture(organization)
        await save_fixture(
            OrganizationDomain(
                organization=organization, domain="acme.com", verified_at=utc_now()
            )
        )

        response = await client.get(f"/v1/organizations/{organization.id}/embed-status")

        assert response.status_code == 200
        json = response.json()
        assert json["wallet_hosts"] == []
        assert json["pending_wallet_hosts"] == ["shop.acme.com"]


@pytest.mark.anyio
class TestListEmbedHosts:
    @pytest.mark.api_version(V2026_10)
    @pytest.mark.auth
    async def test_not_available_before_2027_01(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(f"/v1/organizations/{organization.id}/embed-hosts")

        assert response.status_code == 404

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_not_member(
        self, api_version: APIVersion, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(f"/v1/organizations/{organization.id}/embed-hosts")

        assert response.status_code == 404

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
        AuthSubjectFixture(subject="agent"),
    )
    async def test_valid(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.embed_hosts = ["example.com", "*.example.com"]
        await save_fixture(organization)

        response = await client.get(f"/v1/organizations/{organization.id}/embed-hosts")

        assert response.status_code == 200
        assert response.json() == {"hosts": ["example.com", "*.example.com"]}


@pytest.mark.anyio
class TestAddEmbedHosts:
    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_not_member(
        self, api_version: APIVersion, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.post(
            f"/v1/organizations/{organization.id}/embed-hosts",
            json={"hosts": ["example.com"]},
        )

        assert response.status_code == 404

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_invalid_host(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            f"/v1/organizations/{organization.id}/embed-hosts",
            json={"hosts": ["example.com", "https://example.com/path"]},
        )

        assert response.status_code == 422

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_valid(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.embed_hosts = ["example.com"]
        await save_fixture(organization)

        response = await client.post(
            f"/v1/organizations/{organization.id}/embed-hosts",
            json={"hosts": ["*.example.com", "example.com", "localhost:3000"]},
        )

        assert response.status_code == 200
        assert response.json() == {
            "hosts": ["example.com", "*.example.com", "localhost:3000"]
        }


@pytest.mark.anyio
class TestRemoveEmbedHost:
    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_not_member(
        self, api_version: APIVersion, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.delete(
            f"/v1/organizations/{organization.id}/embed-hosts",
            params={"host": "example.com"},
        )

        assert response.status_code == 404

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_unknown_host(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.embed_hosts = ["example.com"]
        await save_fixture(organization)

        response = await client.delete(
            f"/v1/organizations/{organization.id}/embed-hosts",
            params={"host": "other.com"},
        )

        assert response.status_code == 200
        assert response.json() == {"hosts": ["example.com"]}

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_valid(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.embed_hosts = ["example.com", "*.example.com"]
        await save_fixture(organization)

        response = await client.delete(
            f"/v1/organizations/{organization.id}/embed-hosts",
            params={"host": "*.example.com"},
        )

        assert response.status_code == 200
        assert response.json() == {"hosts": ["example.com"]}


@pytest.mark.anyio
class TestGetPaymentStatus:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(
            f"/v1/organizations/{organization.id}/payment-status"
        )
        assert response.status_code == 200
        json = response.json()
        assert "payment_ready" in json
        assert "organization_status" in json
        assert "onboarding_resubmission_requested_at" in json

    @pytest.mark.auth
    async def test_valid_grandfathered_organization(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # Make organization grandfathered
        organization.created_at = datetime(2025, 8, 4, 8, 0, tzinfo=UTC)
        await save_fixture(organization)

        response = await client.get(
            f"/v1/organizations/{organization.id}/payment-status"
        )
        assert response.status_code == 200

        json = response.json()
        # Should be payment ready even without completing steps
        assert json["payment_ready"] is True

    async def test_resubmission_null_for_initial_onboarding(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """A freshly created organization that was never reset has a null
        resubmission timestamp — the dashboard should show the initial
        onboarding checklist, not the resubmission banner."""
        organization.status = OrganizationStatus.CREATED
        organization.onboarding_resubmission_requested_at = None
        await save_fixture(organization)

        response = await client.get(
            f"/v1/organizations/{organization.id}/payment-status"
        )
        assert response.status_code == 200
        json = response.json()
        assert json["organization_status"] == "created"
        assert json["onboarding_resubmission_requested_at"] is None

    async def test_resubmission_set_after_backoffice_reset(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """After backoffice resets an organization for review, the fresh
        payment-status response must surface the resubmission timestamp so
        the dashboard can show ResubmissionBanner instead of the initial
        onboarding checklist — even while the cached organization prop is
        stale."""
        reset_at = datetime(2026, 7, 28, 12, 0, tzinfo=UTC)
        organization.status = OrganizationStatus.CREATED
        organization.onboarding_resubmission_requested_at = reset_at
        await save_fixture(organization)

        response = await client.get(
            f"/v1/organizations/{organization.id}/payment-status"
        )
        assert response.status_code == 200
        json = response.json()
        assert json["organization_status"] == "created"
        assert json["onboarding_resubmission_requested_at"] is not None
        assert json["onboarding_resubmission_requested_at"].startswith(
            "2026-07-28T12:00:00"
        )

    async def test_snoozed_reported_as_review(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.SNOOZED
        await save_fixture(organization)

        response = await client.get(
            f"/v1/organizations/{organization.id}/payment-status"
        )
        assert response.status_code == 200
        assert response.json()["organization_status"] == "review"


@pytest.mark.anyio
class TestSetPayoutAccount:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.patch(
            f"/v1/organizations/{organization.id}/payout-account",
            json={"payout_account_id": str(uuid.uuid4())},
        )
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_non_member_returns_404(
        self,
        client: AsyncClient,
        organization: Organization,
    ) -> None:
        response = await client.patch(
            f"/v1/organizations/{organization.id}/payout-account",
            json={"payout_account_id": str(uuid.uuid4())},
        )
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_non_admin_member_returns_403(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        user: User,
    ) -> None:
        """A regular org member (not admin) cannot set the payout account."""
        user_organization.role = OrganizationRole.member
        await save_fixture(user_organization)

        payout_account = await create_payout_account(save_fixture, organization, user)
        organization.payout_account = None
        await save_fixture(organization)

        response = await client.patch(
            f"/v1/organizations/{organization.id}/payout-account",
            json={"payout_account_id": str(payout_account.id)},
        )
        assert response.status_code == 403

    @pytest.mark.auth
    async def test_admin_can_set_own_payout_account(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        user: User,
    ) -> None:
        """An org admin can set the payout account to one they own."""
        organization.account = await create_account(save_fixture, user=user)
        await save_fixture(organization)

        payout_account = await create_payout_account(save_fixture, organization, user)
        organization.payout_account = None
        await save_fixture(organization)

        response = await client.patch(
            f"/v1/organizations/{organization.id}/payout-account",
            json={"payout_account_id": str(payout_account.id)},
        )
        assert response.status_code == 200
        assert response.json()["id"] == str(organization.id)

    @pytest.mark.auth
    async def test_admin_cannot_set_other_users_payout_account(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        user: User,
    ) -> None:
        """An org admin cannot assign a payout account they don't own."""
        organization.account = await create_account(save_fixture, user=user)
        await save_fixture(organization)

        other_user = await create_user(save_fixture)
        payout_account = await create_payout_account(
            save_fixture, organization, other_user
        )
        organization.payout_account = None
        await save_fixture(organization)

        response = await client.patch(
            f"/v1/organizations/{organization.id}/payout-account",
            json={"payout_account_id": str(payout_account.id)},
        )
        assert response.status_code == 422

    @pytest.mark.auth
    async def test_unknown_payout_account_returns_422(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        user: User,
    ) -> None:
        organization.account = await create_account(save_fixture, user=user)
        await save_fixture(organization)

        response = await client.patch(
            f"/v1/organizations/{organization.id}/payout-account",
            json={"payout_account_id": str(uuid.uuid4())},
        )
        assert response.status_code == 422


@pytest.mark.anyio
class TestUpdateSlug:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.patch(
            f"/v1/organizations/{organization.id}/slug", json={"slug": "new-slug"}
        )
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_non_member(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.patch(
            f"/v1/organizations/{organization.id}/slug", json={"slug": "new-slug"}
        )
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_non_admin_member(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        user_organization.role = OrganizationRole.member
        await save_fixture(user_organization)

        response = await client.patch(
            f"/v1/organizations/{organization.id}/slug", json={"slug": "new-slug"}
        )
        assert response.status_code == 403

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/organizations/{organization.id}/slug", json={"slug": "new-slug"}
        )
        assert response.status_code == 200
        assert response.json()["slug"] == "new-slug"

    @pytest.mark.auth
    async def test_taken(
        self,
        client: AsyncClient,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/organizations/{organization.id}/slug",
            json={"slug": organization_second.slug},
        )
        assert response.status_code == 422

    @pytest.mark.auth
    async def test_second_change_after_an_order(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        await create_order(save_fixture, customer=customer)
        response = await client.patch(
            f"/v1/organizations/{organization.id}/slug", json={"slug": "new-slug"}
        )
        assert response.status_code == 200

        response = await client.patch(
            f"/v1/organizations/{organization.id}/slug", json={"slug": "newer-slug"}
        )
        assert response.status_code == 403

    @pytest.mark.auth
    async def test_second_change_after_the_interval(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        await create_order(save_fixture, customer=customer)
        changed_at = (datetime.now(UTC) - timedelta(days=181)).isoformat()
        organization.slug_history = [{"slug": "old-slug", "changed_at": changed_at}]
        await save_fixture(organization)

        response = await client.patch(
            f"/v1/organizations/{organization.id}/slug", json={"slug": "new-slug"}
        )
        assert response.status_code == 200


@pytest.mark.anyio
class TestGetSlugState:
    @pytest.mark.auth
    async def test_change_without_orders(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        old_slug = organization.slug
        await client.patch(
            f"/v1/organizations/{organization.id}/slug", json={"slug": "new-slug"}
        )

        response = await client.get(f"/v1/organizations/{organization.id}/slug")

        assert response.status_code == 200
        json = response.json()
        assert json["slug"] == "new-slug"
        assert json["editable"] is True
        [change] = json["history"]
        assert change["slug"] == old_slug
        assert change["released_at"] == change["changed_at"]

    @pytest.mark.auth
    async def test_change_after_an_order(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        await create_order(save_fixture, customer=customer)
        old_slug = organization.slug
        await client.patch(
            f"/v1/organizations/{organization.id}/slug", json={"slug": "new-slug"}
        )

        response = await client.get(f"/v1/organizations/{organization.id}/slug")

        assert response.status_code == 200
        json = response.json()
        assert json["editable"] is False
        [change] = json["history"]
        assert change["slug"] == old_slug
        assert change["released_at"] is None


@pytest.mark.anyio
class TestDeleteOrganization:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.delete(f"/v1/organizations/{organization.id}")
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_member(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.delete(f"/v1/organizations/{organization.id}")
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_not_existing(self, client: AsyncClient) -> None:
        response = await client.delete(f"/v1/organizations/{uuid.uuid4()}")
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_valid_no_activity(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        # Mock the enqueue_job to prevent actual task execution
        mock_enqueue = mocker.patch("polar.organization.service.enqueue_job")

        response = await client.delete(f"/v1/organizations/{organization.id}")

        assert response.status_code == 200
        json = response.json()
        assert json["deleted"] is True
        assert json["requires_support"] is False
        assert json["blocked_reasons"] == []

        # Ensure no background task was enqueued (immediate deletion)
        mock_enqueue.assert_not_called()

    @pytest.mark.auth
    async def test_blocked_has_orders(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
        mocker: MockerFixture,
    ) -> None:
        # Create a customer and order for this organization
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="customer@example.com",
            stripe_customer_id="STRIPE_CUSTOMER_ID",
        )
        await create_order(save_fixture, customer=customer, product=product)

        # Mock the enqueue_job to prevent actual task execution
        mock_enqueue = mocker.patch("polar.organization.service.enqueue_job")

        response = await client.delete(f"/v1/organizations/{organization.id}")

        assert response.status_code == 200
        json = response.json()
        assert json["deleted"] is False
        assert json["requires_support"] is True
        assert "has_orders" in json["blocked_reasons"]

        # Ensure background task was enqueued for support ticket
        mock_enqueue.assert_called_once()

    @pytest.mark.auth
    async def test_blocked_has_active_subscriptions(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
        mocker: MockerFixture,
    ) -> None:
        # Create a customer and active subscription for this organization
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="customer@example.com",
            stripe_customer_id="STRIPE_CUSTOMER_ID",
        )
        await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
        )

        # Mock the enqueue_job to prevent actual task execution
        mock_enqueue = mocker.patch("polar.organization.service.enqueue_job")

        response = await client.delete(f"/v1/organizations/{organization.id}")

        assert response.status_code == 200
        json = response.json()
        assert json["deleted"] is False
        assert json["requires_support"] is True
        assert "has_active_subscriptions" in json["blocked_reasons"]

        # Ensure background task was enqueued for support ticket
        mock_enqueue.assert_called_once()

    @pytest.mark.auth
    async def test_valid_with_payout_account_deletion(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        account: Account,
        stripe_payout_account: Account,
        user_organization: UserOrganization,
        user: User,
        mocker: MockerFixture,
    ) -> None:
        # Mock payout account deletion to succeed (returns None on success)
        payout_account_delete_mock = mocker.patch(
            "polar.organization.service.payout_account_service.unlink_and_maybe_delete",
            return_value=None,
        )
        mock_enqueue = mocker.patch("polar.organization.service.enqueue_job")

        response = await client.delete(f"/v1/organizations/{organization.id}")

        assert response.status_code == 200
        json = response.json()
        assert json["deleted"] is True
        assert json["requires_support"] is False
        assert json["blocked_reasons"] == []

        # Payout account should have been deleted
        payout_account_delete_mock.assert_called_once()
        # No background task should be enqueued (immediate deletion)
        mock_enqueue.assert_not_called()

    @pytest.mark.auth
    async def test_payout_account_deletion_failure(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        account: Account,
        stripe_payout_account: Account,
        user_organization: UserOrganization,
        user: User,
        mocker: MockerFixture,
    ) -> None:
        # Mock payout account deletion to fail with an exception
        # Mock payout account deletion to succeed (returns None on success)
        payout_account_delete_mock = mocker.patch(
            "polar.organization.service.payout_account_service.unlink_and_maybe_delete",
            side_effect=PayoutAccountServiceError("Stripe account deletion failed"),
        )
        mock_enqueue = mocker.patch("polar.organization.service.enqueue_job")

        response = await client.delete(f"/v1/organizations/{organization.id}")

        assert response.status_code == 200
        json = response.json()
        assert json["deleted"] is False
        assert json["requires_support"] is True
        assert "stripe_account_deletion_failed" in json["blocked_reasons"]

        # Payout account deletion should have been attempted
        payout_account_delete_mock.assert_called_once()
        # Background task should be enqueued for support ticket
        mock_enqueue.assert_called_once()

    @pytest.mark.auth
    async def test_not_admin_with_account(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        user: User,
        mocker: MockerFixture,
    ) -> None:
        # User is a regular member, not an admin.
        user_organization.role = OrganizationRole.member
        await save_fixture(user_organization)

        response = await client.delete(f"/v1/organizations/{organization.id}")

        assert response.status_code == 403
        json = response.json()
        assert json["detail"] == "You don't have permission to manage the organization"


@pytest.mark.anyio
class TestGetReview:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(f"/v1/organizations/{organization.id}/review")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_member(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(f"/v1/organizations/{organization.id}/review")

        assert response.status_code == 404

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        """Returns the checklist shape: a flat list of leaf checks."""
        response = await client.get(f"/v1/organizations/{organization.id}/review")

        assert response.status_code == 200
        json = response.json()

        assert [step["key"] for step in json["preliminary_steps"]] == [
            "product_configuration",
            "setup_readiness",
            "identity.stripe_identity_verification",
            "payout_account",
            "product_description",
            "product_url",
            "identity.email",
        ]

    @pytest.mark.auth
    async def test_empty_org_blocks_submission(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        """A freshly created org with no details has every check pending."""
        response = await client.get(f"/v1/organizations/{organization.id}/review")

        assert response.status_code == 200
        json = response.json()
        assert json["can_submit"] is False
        assert json["submitted_at"] is None
        assert json["verdict"] is None
        assert json["appeal"] is None
        assert all(step["status"] == "pending" for step in json["preliminary_steps"])
        # Aggregate checks carry reasons on sub_checks, not the parent.
        for step in json["preliminary_steps"]:
            targets = step["sub_checks"] or [step]
            assert all("not_started" in node["reasons"] for node in targets)


@pytest.mark.anyio
class TestCheckSlugAvailability:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/organizations/check-slug",
            json={"slug": "available-slug", "name": "Acme Inc"},
        )

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_platform(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/organizations/check-slug",
            json={"slug": "available-slug", "name": "Acme Inc"},
        )

        assert response.status_code == 401

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"), AuthSubjectFixture(subject="agent")
    )
    async def test_taken(self, client: AsyncClient, organization: Organization) -> None:
        response = await client.post(
            "/v1/organizations/check-slug",
            json={"slug": organization.slug, "name": "Acme Inc"},
        )

        assert response.status_code == 200
        json = response.json()
        assert json["available"] is False
        assert json["preview"] is not None

    @pytest.mark.auth
    async def test_preview(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/organizations/check-slug",
            json={"slug": "a-very-long-organization-slug", "name": "Acme Inc"},
        )

        assert response.status_code == 200
        assert response.json()["preview"] == {
            "customer_portal_url": f"{settings.FRONTEND_BASE_URL.rstrip('/')}"
            "/a-very-long-organization-slug/portal",
            "statement_descriptor": "POLAR* A-VERY-LONG-ORG",
            "invoice_prefix": "A-VERY-LONG-ORGANIZATION-SLUG",
            "invoice_sender_name": f"Acme Inc via {settings.INVOICES_NAME}",
            "email_sender_name": f"Acme Inc (via {settings.EMAIL_FROM_NAME})",
            "email_sender_address": "a-very-long-organization-slug"
            f"@{settings.EMAIL_FROM_DOMAIN}",
        }

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("slug", "available"),
        [
            pytest.param("brand-new-slug", True, id="available"),
            pytest.param("ab", False, id="too_short"),
            pytest.param("a" * 65, False, id="too_long"),
            pytest.param("Invalid Slug!", False, id="invalid_format"),
            pytest.param("dashboard", False, id="reserved"),
            pytest.param("porn-shop", False, id="blocked_word"),
        ],
    )
    async def test_slug_availability(
        self, client: AsyncClient, slug: str, available: bool
    ) -> None:
        response = await client.post(
            "/v1/organizations/check-slug", json={"slug": slug, "name": "Acme Inc"}
        )

        assert response.status_code == 200
        assert response.json()["available"] is available


@pytest.mark.anyio
class TestGetReviewStatus:
    @pytest.mark.auth
    async def test_appeal_case_id_present_when_case_exists(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        review = await create_organization_review(save_fixture, organization)
        case = await create_appeal_case(save_fixture, organization, review=review)

        response = await client.get(
            f"/v1/organizations/{organization.id}/review-status"
        )

        assert response.status_code == 200
        assert response.json()["appeal_case_id"] == str(case.id)

    @pytest.mark.auth
    async def test_appeal_case_id_null_without_case(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await create_organization_review(save_fixture, organization)

        response = await client.get(
            f"/v1/organizations/{organization.id}/review-status"
        )

        assert response.status_code == 200
        assert response.json()["appeal_case_id"] is None


@pytest.mark.anyio
class TestUpdateSSOEnforced:
    async def _create_connection(
        self, save_fixture: SaveFixture, organization: Organization
    ) -> OrganizationSSOConnection:
        configuration: OIDCConfiguration = {
            "issuer": "https://idp.example.com",
            "client_id": "client-id",
            "auth_method": OIDCAuthMethod.client_secret,
            "authorization_parameters": {},
        }
        id = OrganizationSSOConnection.generate_id()
        connection = OrganizationSSOConnection(
            id=id,
            client_secret_encrypted=await OrganizationSSOConnection.encrypt_client_secret(
                id, "secret"
            ),
            organization=organization,
            type=OrganizationSSOConnectionType.oidc,
            configuration=configuration,
            enabled=True,
        )
        await save_fixture(connection)
        return connection

    @pytest.mark.auth
    @pytest.mark.parametrize("header_scoped", [False, True])
    async def test_enable_from_global_session_forbidden(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        header_scoped: bool,
    ) -> None:
        # A non-SSO session must not be able to turn on enforcement.
        await self._create_connection(save_fixture, organization)
        _, auth_subject.session = await auth_service._create_user_session(
            session,
            auth_subject.subject,
            user_agent="test",
            scopes=[],
            organization_ids=frozenset(),
        )
        if header_scoped:
            auth_subject.organization_ids = frozenset({organization.id})

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={"sso_enforced": True},
        )

        assert response.status_code == 403

    @pytest.mark.auth
    async def test_enable_from_scoped_token_forbidden(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # A token's down-scope doesn't prove an SSO login.
        await self._create_connection(save_fixture, organization)
        auth_subject.session = MagicMock(spec=OAuth2Token)
        auth_subject.organization_ids = frozenset({organization.id})

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={"sso_enforced": True},
        )

        assert response.status_code == 403

    @pytest.mark.auth
    async def test_enable_without_connection_forbidden(
        self,
        client: AsyncClient,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # Scoped session but no enabled connection would lock the org out.
        auth_subject.organization_ids = frozenset({organization.id})
        _, auth_subject.session = await auth_service._create_user_session(
            session,
            auth_subject.subject,
            user_agent="test",
            scopes=[],
            organization_ids=frozenset({organization.id}),
        )

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={"sso_enforced": True},
        )

        assert response.status_code == 409

    @pytest.mark.auth
    async def test_enable_without_verified_domain_forbidden(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await self._create_connection(save_fixture, organization)
        await save_fixture(
            OrganizationDomain(organization=organization, domain="example.com")
        )
        auth_subject.organization_ids = frozenset({organization.id})
        _, auth_subject.session = await auth_service._create_user_session(
            session,
            auth_subject.subject,
            user_agent="test",
            scopes=[],
            organization_ids=frozenset({organization.id}),
        )

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={"sso_enforced": True},
        )

        assert response.status_code == 409
        assert response.json()["error"] == "SSORequiresVerifiedDomain"

    @pytest.mark.auth
    async def test_enable_from_scoped_session(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await self._create_connection(save_fixture, organization)
        await save_fixture(
            OrganizationDomain(
                organization=organization, domain="example.com", verified_at=utc_now()
            )
        )
        auth_subject.organization_ids = frozenset({organization.id})
        _, auth_subject.session = await auth_service._create_user_session(
            session,
            auth_subject.subject,
            user_agent="test",
            scopes=[],
            organization_ids=frozenset({organization.id}),
        )

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={"sso_enforced": True},
        )

        assert response.status_code == 200
        assert response.json()["sso_enforced"] is True

    @pytest.mark.auth
    async def test_disable_from_scoped_session(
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

        response = await client.patch(
            f"/v1/organizations/{organization.id}",
            json={"sso_enforced": False},
        )

        assert response.status_code == 200
        assert response.json()["sso_enforced"] is False


@pytest.mark.anyio
class TestAgentClosedRoutes:
    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("PATCH", "/payout-account"),
            ("POST", "/submit-review"),
            ("POST", "/members/invite"),
        ],
    )
    async def test_agent_cannot_use_organization_routes_not_opened_to_agents(
        self, client: AsyncClient, organization: Organization, method: str, path: str
    ) -> None:
        response = await client.request(
            method,
            f"/v1/organizations/{organization.id}{path}",
            json={},
        )

        assert response.status_code == 401
