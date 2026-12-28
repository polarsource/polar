from collections.abc import AsyncGenerator

import httpx2
import pytest
from sqlalchemy import select

from polar.backoffice.app import app as backoffice_app
from polar.backoffice.dependencies import get_admin
from polar.config import Environment, settings
from polar.models import (
    BackofficeUserSession,
    FederationPolicy,
    Organization,
    Platform,
    User,
)
from polar.postgres import AsyncSession, get_db_read_session, get_db_session
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_federation_policy

POLICY = {
    "issuer": "https://issuer.example.com",
    "audience": "polar",
    "subject": "service:billing",
    "scopes": ["orders:read", "products:read"],
}


@pytest.fixture
async def backoffice_client(
    session: AsyncSession, backoffice_user_session: BackofficeUserSession
) -> AsyncGenerator[httpx2.AsyncClient]:
    overrides = {
        get_db_session: lambda: session,
        get_db_read_session: lambda: session,
        get_admin: lambda: backoffice_user_session,
    }
    backoffice_app.dependency_overrides.update(overrides)
    try:
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=backoffice_app),
            base_url="http://test",
            headers={"HX-Request": "true"},
        ) as client:
            yield client
    finally:
        for dependency in overrides:
            backoffice_app.dependency_overrides.pop(dependency, None)


@pytest.mark.anyio
class TestPlatforms:
    async def test_create_and_list(
        self, backoffice_client: httpx2.AsyncClient, session: AsyncSession
    ) -> None:
        form = await backoffice_client.get("/platforms/create")
        assert 'name="name"' in form.text
        invalid = await backoffice_client.post("/platforms/create", data={"name": " "})
        assert "input-error" in invalid.text

        response = await backoffice_client.post(
            "/platforms/create", data={"name": " Acme "}
        )
        platform = (await session.scalars(select(Platform))).one()
        assert platform.name == "Acme"
        assert response.headers["HX-Redirect"].endswith(
            f"/platforms/{platform.id}/federation-policies"
        )
        listing = await backoffice_client.get("/platforms/")
        assert platform.name in listing.text
        assert response.headers["HX-Redirect"] in listing.text
        assert f"platform_id={platform.id}" in listing.text

    async def test_deleted_platform(
        self,
        backoffice_client: httpx2.AsyncClient,
        platform: Platform,
        save_fixture: SaveFixture,
    ) -> None:
        platform.set_deleted_at()
        await save_fixture(platform)
        listing = await backoffice_client.get("/platforms/")
        assert str(platform.id) not in listing.text
        response = await backoffice_client.post(
            f"/platforms/{platform.id}/federation-policies/edit", data=POLICY
        )
        assert response.status_code == 404


@pytest.mark.anyio
class TestPlatformPolicies:
    async def test_webhook_scopes(
        self,
        backoffice_client: httpx2.AsyncClient,
        platform: Platform,
        session: AsyncSession,
    ) -> None:
        url = f"/platforms/{platform.id}/federation-policies/edit"
        form = await backoffice_client.get(url)
        assert 'value="platform:webhooks:read"' in form.text
        assert 'value="platform:webhooks:write"' in form.text
        response = await backoffice_client.post(
            url, data={**POLICY, "scopes": "platform:webhooks:read"}
        )
        assert response.headers["HX-Redirect"].endswith("/federation-policies")
        policy = (await session.scalars(select(FederationPolicy))).one()
        assert policy.scope == "platform:webhooks:read"
        response = await backoffice_client.post(
            f"{url}?policy_id={policy.id}",
            data={**POLICY, "scopes": "platform:webhooks:write"},
        )
        assert response.headers["HX-Redirect"].endswith("/federation-policies")
        await session.refresh(policy, ["scope", "oauth2_client"])
        assert policy.scope == policy.oauth2_client.scope == "platform:webhooks:write"

    async def test_polar_cli_preset(
        self,
        backoffice_client: httpx2.AsyncClient,
        platform: Platform,
        cli_issuer: str,
        user: User,
        session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        environment = (
            Environment.sandbox
            if cli_issuer == "https://sandbox-api.polar.sh"
            else Environment.production
        )
        monkeypatch.setattr(settings, "ENV", environment)
        url = f"/platforms/{platform.id}/federation-policies/edit"
        form = await backoffice_client.get(url)
        assert "Polar CLI" in form.text
        assert f'data-issuer="{cli_issuer}"' in form.text
        assert f'data-audience="{cli_issuer}"' in form.text
        assert f"polar auth identity --{environment.value}" in form.text

        response = await backoffice_client.post(
            url,
            data={
                "issuer": cli_issuer,
                "audience": cli_issuer,
                "subject": str(user.id),
                "scopes": "orders:read",
            },
        )
        assert "HX-Redirect" in response.headers
        policy = (await session.scalars(select(FederationPolicy))).one()
        assert policy.issuer == policy.audience == cli_issuer
        assert policy.subject == str(user.id)

    async def test_presets(
        self, backoffice_client: httpx2.AsyncClient, platform: Platform
    ) -> None:
        response = await backoffice_client.get(
            f"/platforms/{platform.id}/federation-policies/edit"
        )
        assert (
            'data-issuer="https://token.actions.githubusercontent.com"' in response.text
        )
        assert 'data-issuer="https://accounts.google.com"' in response.text
        assert 'data-issuer-example="https://oidc.vercel.com/acme"' in response.text
        assert (
            'data-subject-example="arn:aws:iam::123456789012:role/billing-worker"'
            in response.text
        )
        assert 'data-issuer-example="https://oidc.example.com"' in response.text

    async def test_create_edit_delete(
        self,
        backoffice_client: httpx2.AsyncClient,
        platform: Platform,
        session: AsyncSession,
    ) -> None:
        url = f"/platforms/{platform.id}/federation-policies"
        form = await backoffice_client.get(f"{url}/edit")
        assert f'value="{settings.BASE_URL}"' in form.text
        for scope in ("openid", "profile", "email", "user:read", "user:write"):
            assert f'value="{scope}"' not in form.text
        response = await backoffice_client.post(f"{url}/edit", data=POLICY)
        assert response.headers["HX-Redirect"].endswith(url)
        policy = (await session.scalars(select(FederationPolicy))).one()
        assert policy.platform_id == platform.id
        assert policy.organization_id is None
        assert policy.scope == "orders:read products:read"
        listing = await backoffice_client.get(url)
        assert policy.subject in listing.text
        edit_url = f"{url}/edit?policy_id={policy.id}"
        assert edit_url in listing.text
        edit = await backoffice_client.get(edit_url)
        assert f'value="{policy.subject}"' in edit.text
        assert edit.text.count(" checked") == 2

        updated = await backoffice_client.post(
            edit_url,
            data={**POLICY, "subject": "service:orders", "scopes": "orders:read"},
        )
        assert updated.headers["HX-Redirect"].endswith(url)
        await session.refresh(policy, ["subject", "scope", "oauth2_client"])
        assert policy.subject == "service:orders"
        assert policy.scope == policy.oauth2_client.scope == "orders:read"

        delete_url = f"{url}/{policy.id}/delete"
        assert f'hx-get="http://test{delete_url}"' in listing.text
        dialog = await backoffice_client.get(delete_url)
        assert "<dialog" in dialog.text
        assert "Cancel" in dialog.text
        assert policy.subject in dialog.text
        assert f'hx-post="http://test{delete_url}"' in dialog.text
        assert not policy.is_deleted
        assert not policy.oauth2_client.is_deleted

        deleted = await backoffice_client.post(delete_url)
        assert deleted.headers["HX-Redirect"].endswith(url)
        assert policy.is_deleted
        assert policy.oauth2_client.is_deleted
        assert policy.subject not in (await backoffice_client.get(url)).text
        assert (await backoffice_client.get(edit_url)).status_code == 404

    @pytest.mark.parametrize(
        "invalid_fields",
        [
            {"issuer": "http://example.com"},
            {"scopes": "identity_tokens:write"},
            {"scopes": ["orders:read", "user:read"]},
            {"scopes": []},
        ],
    )
    async def test_validation(
        self,
        backoffice_client: httpx2.AsyncClient,
        platform: Platform,
        session: AsyncSession,
        invalid_fields: dict[str, str | list[str]],
    ) -> None:
        url = f"/platforms/{platform.id}/federation-policies/edit"
        invalid = await backoffice_client.post(url, data={**POLICY, **invalid_fields})
        assert invalid.status_code == 200
        assert "text-error" in invalid.text
        assert 'value="service:billing"' in invalid.text
        assert await session.scalar(select(FederationPolicy)) is None

    async def test_reject_identity_scope_on_edit(
        self,
        backoffice_client: httpx2.AsyncClient,
        platform: Platform,
        save_fixture: SaveFixture,
    ) -> None:
        policy = await create_federation_policy(save_fixture, platform=platform)
        response = await backoffice_client.post(
            f"/platforms/{platform.id}/federation-policies/edit?policy_id={policy.id}",
            data={**POLICY, "scopes": "openid"},
        )
        assert "text-error" in response.text
        assert policy.scope == "products:read orders:read"

    async def test_duplicate(
        self,
        backoffice_client: httpx2.AsyncClient,
        platform: Platform,
        session: AsyncSession,
    ) -> None:
        url = f"/platforms/{platform.id}/federation-policies/edit"
        await backoffice_client.post(url, data=POLICY)
        duplicate = await backoffice_client.post(url, data=POLICY)
        assert "already exists" in duplicate.text
        assert duplicate.text.count(" checked") == 2
        assert (
            await session.scalars(select(FederationPolicy))
        ).one().platform_id == platform.id

    async def test_other_owners(
        self,
        backoffice_client: httpx2.AsyncClient,
        platform: Platform,
        organization: Organization,
        save_fixture: SaveFixture,
    ) -> None:
        url = f"/platforms/{platform.id}/federation-policies"
        for policy in (
            await create_federation_policy(save_fixture, organization=organization),
            await create_federation_policy(
                save_fixture, platform=Platform(name="Other")
            ),
        ):
            assert policy.subject not in (await backoffice_client.get(url)).text
            edit = await backoffice_client.post(
                f"{url}/edit?policy_id={policy.id}", data=POLICY
            )
            delete = await backoffice_client.post(f"{url}/{policy.id}/delete")
            assert edit.status_code == delete.status_code == 404
            assert not policy.is_deleted
