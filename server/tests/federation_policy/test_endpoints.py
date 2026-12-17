import time
import uuid

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select

from polar.auth.models import AuthSubject
from polar.auth.scope import Scope
from polar.config import settings
from polar.models import (
    FederationPolicy,
    OAuth2Client,
    OAuth2Token,
    Organization,
    User,
    UserOrganization,
)
from polar.oauth2.constants import TOKEN_EXCHANGE_GRANT_TYPE
from polar.oauth2.sub_type import SubType
from polar.postgres import AsyncSession
from tests.fixtures.auth import AuthSubjectFixture, make_session_stale
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_federation_policy

PAYLOAD = {
    "issuer": "https://token.actions.githubusercontent.com",
    "audience": "polar",
    "subject": "repo:acme/app:ref:refs/heads/release",
    "scopes": ["orders:read", "products:read"],
}


def _url(
    organization: Organization, federation_policy_id: uuid.UUID | None = None
) -> str:
    return (
        f"/v1/organizations/{organization.id}/federation-policies/"
        f"{federation_policy_id or ''}"
    )


@pytest.fixture
async def federation_policy(
    save_fixture: SaveFixture, organization: Organization
) -> FederationPolicy:
    return await create_federation_policy(save_fixture, organization=organization)


@pytest.mark.anyio
class TestListFederationPolicies:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(_url(organization))
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_member(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(_url(organization))
        assert response.status_code == 404

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.organizations_write})
    )
    async def test_organization_token(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(_url(organization))
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
        federation_policy: FederationPolicy,
    ) -> None:
        await create_federation_policy(save_fixture, organization=organization_second)

        response = await client.get(_url(organization))

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 1
        item = json["items"][0]
        assert item["id"] == str(federation_policy.id)
        assert item["organization_id"] == str(organization.id)
        assert item["issuer"] == federation_policy.issuer
        assert item["audience"] == federation_policy.audience
        assert item["subject"] == federation_policy.subject
        assert item["scopes"] == ["orders:read", "products:read"]


@pytest.mark.anyio
class TestGetFederationPolicy:
    @pytest.mark.auth
    async def test_other_organization(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        other = await create_federation_policy(
            save_fixture, organization=organization_second
        )
        response = await client.get(_url(organization, other.id))
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        federation_policy: FederationPolicy,
    ) -> None:
        response = await client.get(_url(organization, federation_policy.id))
        assert response.status_code == 200
        assert response.json()["id"] == str(federation_policy.id)


@pytest.mark.anyio
class TestCreateFederationPolicy:
    @pytest.mark.auth
    async def test_not_member(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.post(_url(organization), json=PAYLOAD)
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_stale_session(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        auth_subject: AuthSubject[User],
    ) -> None:
        make_session_stale(auth_subject)
        response = await client.post(_url(organization), json=PAYLOAD)
        assert response.status_code == 403
        assert response.json()["error"] == "SessionNotFreshError"

    @pytest.mark.parametrize(
        "override",
        [
            {"issuer": "http://token.actions.githubusercontent.com"},
            {"audience": " "},
            {"subject": ""},
            {"scopes": []},
            {"scopes": ["organization_access_tokens:write"]},
            {"scopes": ["openid"]},
            {"scopes": ["profile"]},
            {"scopes": ["email"]},
            {"scopes": ["user:read"]},
            {"scopes": ["orders:read", "user:write"]},
        ],
    )
    @pytest.mark.auth
    async def test_invalid(
        self,
        override: dict[str, object],
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(_url(organization), json={**PAYLOAD, **override})
        assert response.status_code == 422

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_scopes_exceed_caller(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(_url(organization), json=PAYLOAD)
        assert response.status_code == 422

    @pytest.mark.auth
    async def test_duplicate(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        federation_policy: FederationPolicy,
    ) -> None:
        response = await client.post(
            _url(organization),
            json={**PAYLOAD, "subject": federation_policy.subject},
        )
        assert response.status_code == 409

    @pytest.mark.auth
    async def test_default_audience(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        payload = PAYLOAD.copy()
        del payload["audience"]
        response = await client.post(_url(organization), json=payload)

        assert response.status_code == 201
        assert response.json()["audience"] == settings.BASE_URL

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(_url(organization), json=PAYLOAD)

        assert response.status_code == 201
        json = response.json()
        assert json["issuer"] == PAYLOAD["issuer"]
        assert json["audience"] == PAYLOAD["audience"]
        assert json["scopes"] == PAYLOAD["scopes"]

        oauth2_client = await session.scalar(
            select(OAuth2Client)
            .join(
                FederationPolicy, FederationPolicy.oauth2_client_id == OAuth2Client.id
            )
            .where(FederationPolicy.id == uuid.UUID(json["id"]))
        )
        assert oauth2_client is not None
        assert oauth2_client.client_id == f"polar_ci_fpi_{json['id']}"
        assert oauth2_client.client_secret_hash is None
        assert oauth2_client.token_endpoint_auth_method == "none"
        assert oauth2_client.grant_types == [TOKEN_EXCHANGE_GRANT_TYPE]
        assert oauth2_client.scope == "orders:read products:read"


@pytest.mark.anyio
class TestUpdateFederationPolicy:
    @pytest.mark.auth
    async def test_identity_scope(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        federation_policy: FederationPolicy,
    ) -> None:
        response = await client.patch(
            _url(organization, federation_policy.id),
            json={"scopes": ["orders:read", "email"]},
        )
        assert response.status_code == 422

    @pytest.mark.auth
    async def test_stale_session(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        federation_policy: FederationPolicy,
        auth_subject: AuthSubject[User],
    ) -> None:
        make_session_stale(auth_subject)
        response = await client.patch(
            _url(organization, federation_policy.id), json={"audience": "other"}
        )
        assert response.status_code == 403

    @pytest.mark.auth
    async def test_duplicate(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        federation_policy: FederationPolicy,
    ) -> None:
        other = await create_federation_policy(
            save_fixture, organization=organization, subject="other"
        )
        response = await client.patch(
            _url(organization, other.id), json={"subject": federation_policy.subject}
        )
        assert response.status_code == 409

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        federation_policy: FederationPolicy,
    ) -> None:
        token = OAuth2Token(
            client_id=federation_policy.oauth2_client.client_id,
            token_type="bearer",
            access_token=uuid.uuid4().hex,
            scope=federation_policy.scope,
            issued_at=int(time.time()),
            expires_in=3600,
            sub_type=SubType.organization,
            organization=federation_policy.organization,
        )
        await save_fixture(token)

        response = await client.patch(
            _url(organization, federation_policy.id),
            json={"scopes": ["products:read"]},
        )

        assert response.status_code == 200
        json = response.json()
        assert json["scopes"] == ["products:read"]
        assert json["subject"] == federation_policy.subject
        assert json["audience"] == federation_policy.audience

        oauth2_client = await session.scalar(
            select(OAuth2Client)
            .join(
                FederationPolicy, FederationPolicy.oauth2_client_id == OAuth2Client.id
            )
            .where(FederationPolicy.id == federation_policy.id)
        )
        assert oauth2_client is not None
        assert oauth2_client.scope == "products:read"
        revoked_at = await session.scalar(
            select(OAuth2Token.access_token_revoked_at).where(
                OAuth2Token.id == token.id
            )
        )
        assert revoked_at != 0


@pytest.mark.anyio
class TestDeleteFederationPolicy:
    @pytest.mark.auth
    async def test_stale_session(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        federation_policy: FederationPolicy,
        auth_subject: AuthSubject[User],
    ) -> None:
        make_session_stale(auth_subject)
        response = await client.delete(_url(organization, federation_policy.id))
        assert response.status_code == 403
        assert response.json()["error"] == "SessionNotFreshError"

    @pytest.mark.auth
    async def test_not_existing(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.delete(_url(organization, uuid.uuid4()))
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        federation_policy: FederationPolicy,
    ) -> None:
        response = await client.delete(_url(organization, federation_policy.id))
        assert response.status_code == 204

        oauth2_client = await session.scalar(
            select(OAuth2Client)
            .join(
                FederationPolicy, FederationPolicy.oauth2_client_id == OAuth2Client.id
            )
            .where(FederationPolicy.id == federation_policy.id)
        )
        assert oauth2_client is not None
        assert oauth2_client.deleted_at is not None

        response = await client.get(_url(organization, federation_policy.id))
        assert response.status_code == 404
