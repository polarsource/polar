import pytest
from httpx2 import AsyncClient
from sqlalchemy import select, text, update

from polar.auth.models import AuthSubject
from polar.auth.permission import ROLE_PERMISSIONS, OrganizationPermission
from polar.auth.scope import READ_ONLY_SCOPES, Scope
from polar.kit.utils import utc_now
from polar.models import OAuth2Token, Organization, User, UserOrganization
from polar.models.organization import OrganizationStatus
from polar.models.user_organization import OrganizationRole
from polar.notifications.notification import NOTIFICATIONS, NotificationType
from polar.postgres import AsyncSession
from polar.version import V2026_10, V2027_01
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture


@pytest.mark.anyio
@pytest.mark.auth
async def test_get_users_me_authed(user: User, client: AsyncClient) -> None:
    response = await client.get("/v1/users/me")

    assert response.status_code == 200
    json = response.json()

    assert json["email"] == user.email
    assert "oauth_accounts" in json
    assert json["organizations"] == []


@pytest.mark.anyio
@pytest.mark.auth
@pytest.mark.api_version(V2026_10, V2027_01)
async def test_get_users_me_embeds_organizations_with_role(
    client: AsyncClient,
    save_fixture: SaveFixture,
    organization: Organization,
    user_organization: UserOrganization,
) -> None:
    user_organization.role = OrganizationRole.admin
    await save_fixture(user_organization)

    response = await client.get("/v1/users/me")

    assert response.status_code == 200
    organizations = response.json()["organizations"]
    assert len(organizations) == 1
    assert organizations[0]["id"] == str(organization.id)
    assert organizations[0]["role"] == OrganizationRole.admin.value
    # Admin embeds the finance scopes the dashboard gates on.
    permissions = organizations[0]["permissions"]
    assert OrganizationPermission.finance_read in permissions
    assert OrganizationPermission.organization_manage in permissions
    assert permissions == sorted(ROLE_PERMISSIONS[OrganizationRole.admin])


@pytest.mark.anyio
@pytest.mark.auth
async def test_get_users_me_embeds_member_permissions_without_admin_scopes(
    client: AsyncClient,
    save_fixture: SaveFixture,
    organization: Organization,
    user_organization: UserOrganization,
) -> None:
    user_organization.role = OrganizationRole.member
    await save_fixture(user_organization)

    response = await client.get("/v1/users/me")

    assert response.status_code == 200
    permissions = response.json()["organizations"][0]["permissions"]
    assert OrganizationPermission.finance_read not in permissions
    assert OrganizationPermission.organization_manage not in permissions


@pytest.mark.anyio
@pytest.mark.auth
async def test_get_users_me_embeds_finance_permissions(
    client: AsyncClient,
    save_fixture: SaveFixture,
    user_organization: UserOrganization,
) -> None:
    user_organization.role = OrganizationRole.finance
    await save_fixture(user_organization)

    response = await client.get("/v1/users/me")

    assert response.status_code == 200
    organization = response.json()["organizations"][0]
    assert organization["role"] == OrganizationRole.finance
    assert set(organization["permissions"]) == {
        OrganizationPermission.members_read,
        OrganizationPermission.sales_read,
        OrganizationPermission.sales_manage,
        OrganizationPermission.finance_read,
        OrganizationPermission.customers_read,
        OrganizationPermission.products_read,
        OrganizationPermission.custom_fields_read,
        OrganizationPermission.analytics_read,
    }


@pytest.mark.anyio
@pytest.mark.auth
async def test_get_users_me_excludes_blocked_organizations(
    client: AsyncClient,
    save_fixture: SaveFixture,
    organization: Organization,
    user_organization: UserOrganization,
) -> None:
    # Blocked orgs are filtered out by `GET /v1/organizations/`; mirror
    # that here so frontend redirect targets stay consistent and users
    # don't land on a dashboard that 404s on the org slug lookup.
    organization.set_status(OrganizationStatus.BLOCKED)
    await save_fixture(organization)

    response = await client.get("/v1/users/me")

    assert response.status_code == 200
    assert response.json()["organizations"] == []


@pytest.mark.anyio
@pytest.mark.auth
async def test_get_users_me_excludes_sso_enforced_org_for_global_session(
    client: AsyncClient,
    save_fixture: SaveFixture,
    organization: Organization,
    user_organization: UserOrganization,
) -> None:
    # A non-SSO session cannot reach an org that enforces SSO, so it's excluded
    # from the accessible `organizations` list but still surfaced under
    # `member_organizations` (flagged `requires_sso`) so the dashboard can
    # redirect the member to SSO rather than 404.
    organization.sso_enforced = True
    await save_fixture(organization)

    response = await client.get("/v1/users/me")

    assert response.status_code == 200
    json = response.json()
    assert json["organizations"] == []
    assert json["member_organizations"] == [
        {
            "id": str(organization.id),
            "slug": organization.slug,
            "name": organization.name,
            "display_name": organization.display_name,
            "avatar_url": organization.avatar_url,
            "requires_sso": True,
            "platform_id": None,
        }
    ]


@pytest.mark.anyio
@pytest.mark.auth
async def test_get_users_me_includes_sso_enforced_org_for_sso_session(
    client: AsyncClient,
    save_fixture: SaveFixture,
    auth_subject: AuthSubject[User],
    organization: Organization,
    user_organization: UserOrganization,
) -> None:
    organization.sso_enforced = True
    await save_fixture(organization)
    auth_subject.organization_ids = frozenset({organization.id})

    response = await client.get("/v1/users/me")

    assert response.status_code == 200
    json = response.json()
    organizations = json["organizations"]
    assert len(organizations) == 1
    assert organizations[0]["id"] == str(organization.id)
    # It's accessible in an SSO-scoped session and still listed as a membership.
    assert json["member_organizations"] == [
        {
            "id": str(organization.id),
            "slug": organization.slug,
            "name": organization.name,
            "display_name": organization.display_name,
            "avatar_url": organization.avatar_url,
            "requires_sso": True,
            "platform_id": None,
        }
    ]


@pytest.mark.anyio
async def test_get_users_me_no_auth(client: AsyncClient) -> None:
    response = await client.get("/v1/users/me")

    assert response.status_code == 401


@pytest.mark.anyio
class TestDeleteUser:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.delete("/v1/users/me")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_no_organizations(
        self,
        client: AsyncClient,
        user: User,
    ) -> None:
        response = await client.delete("/v1/users/me")

        assert response.status_code == 200
        json = response.json()
        assert json["deleted"] is True
        assert json["blocked_reasons"] == []
        assert json["blocking_organizations"] == []

    @pytest.mark.auth
    async def test_blocked_with_active_organization(
        self,
        client: AsyncClient,
        user: User,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.delete("/v1/users/me")

        assert response.status_code == 200
        json = response.json()
        assert json["deleted"] is False
        assert "has_active_organizations" in json["blocked_reasons"]
        assert len(json["blocking_organizations"]) == 1
        assert json["blocking_organizations"][0]["id"] == str(organization.id)
        assert json["blocking_organizations"][0]["slug"] == organization.slug

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.user_write}))
    @pytest.mark.parametrize("member_of_selected_org", [True, False])
    async def test_blocked_deletion_only_lists_selected_organizations(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        organization_second: Organization,
        member_of_selected_org: bool,
    ) -> None:
        auth_subject.session = OAuth2Token()
        auth_subject.organization_ids = frozenset({organization_second.id})
        expected_organizations = []
        if member_of_selected_org:
            await save_fixture(
                UserOrganization(
                    user=auth_subject.subject, organization=organization_second
                )
            )
            expected_organizations.append(
                {
                    "id": str(organization_second.id),
                    "slug": organization_second.slug,
                    "name": organization_second.name,
                }
            )

        response = await client.delete("/v1/users/me")

        assert response.status_code == 200
        json = response.json()
        assert json["deleted"] is False
        assert json["blocked_reasons"] == ["has_active_organizations"]
        assert json["blocking_organizations"] == expected_organizations

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.user_write}))
    async def test_blocked_deletion_hides_sso_org_from_unrestricted_oauth_token(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        auth_subject.session = OAuth2Token()
        organization.sso_enforced = True
        await save_fixture(organization)

        response = await client.delete("/v1/users/me")

        assert response.status_code == 200
        json = response.json()
        assert json["deleted"] is False
        assert json["blocked_reasons"] == ["has_active_organizations"]
        assert json["blocking_organizations"] == []

    @pytest.mark.auth
    async def test_with_deleted_organization(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user: User,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.deleted_at = utc_now()
        await save_fixture(organization)

        response = await client.delete("/v1/users/me")

        assert response.status_code == 200
        json = response.json()
        assert json["deleted"] is True
        assert json["blocked_reasons"] == []

    @pytest.mark.auth
    async def test_pii_anonymization(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user: User,
    ) -> None:
        user.avatar_url = "https://example.com/avatar.png"
        user.meta = {"signup": {"intent": "creator"}}
        await save_fixture(user)

        response = await client.delete("/v1/users/me")

        assert response.status_code == 200
        json = response.json()
        assert json["deleted"] is True


@pytest.mark.anyio
class TestImpersonationGate:
    """Sessions with ``READ_ONLY_SCOPES`` (i.e. backoffice impersonation)
    can read user-personal endpoints but cannot mutate them."""

    @pytest.mark.auth(AuthSubjectFixture(scopes=READ_ONLY_SCOPES))
    async def test_can_get_me(self, user: User, client: AsyncClient) -> None:
        response = await client.get("/v1/users/me")
        assert response.status_code == 200

    @pytest.mark.auth(AuthSubjectFixture(scopes=READ_ONLY_SCOPES))
    async def test_cannot_patch_me(self, user: User, client: AsyncClient) -> None:
        response = await client.patch(
            "/v1/users/me", json={"avatar_url": "https://example.com/x.png"}
        )
        assert response.status_code == 403

    @pytest.mark.auth(AuthSubjectFixture(scopes=READ_ONLY_SCOPES))
    async def test_cannot_delete_me(self, user: User, client: AsyncClient) -> None:
        response = await client.delete("/v1/users/me")
        assert response.status_code == 403


@pytest.mark.anyio
class TestGetMyNotificationSettings:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(
            f"/v1/users/me/organizations/{organization.id}/notification-settings"
        )
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_member(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        user_organization.notification_preferences = {
            "types": {NotificationType.maintainer_new_paid_subscription: []},
            "exclude_free_products": False,
        }
        await save_fixture(user_organization)

        response = await client.get(
            f"/v1/users/me/organizations/{organization.id}/notification-settings"
        )

        assert response.status_code == 200
        assert response.json()["notification_settings"] == {
            "new_order": True,
            "new_subscription": False,
            "chargeback_prevention": True,
            "subscription_renewal": False,
        }

    @pytest.mark.auth
    async def test_non_member_returns_404(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        # Authed user is not a member of `organization` (no user_organization
        # fixture requested). The frontend treats this 404 as "no settings".
        response = await client.get(
            f"/v1/users/me/organizations/{organization.id}/notification-settings"
        )
        assert response.status_code == 404


@pytest.mark.anyio
class TestUpdateMyNotificationSettings:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.patch(
            f"/v1/users/me/organizations/{organization.id}/notification-settings",
            json={
                "notification_settings": {
                    "new_order": True,
                    "new_subscription": True,
                }
            },
        )
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_member_updates_and_persists(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        url = f"/v1/users/me/organizations/{organization.id}/notification-settings"
        response = await client.patch(
            url,
            json={
                "notification_settings": {
                    "new_order": False,
                    "new_subscription": True,
                    "chargeback_prevention": True,
                    "subscription_renewal": False,
                }
            },
        )

        assert response.status_code == 200
        assert response.json()["notification_settings"] == {
            "new_order": False,
            "new_subscription": True,
            "chargeback_prevention": True,
            "subscription_renewal": False,
        }

        # Persisted: a subsequent read returns the new value.
        get_response = await client.get(url)
        assert get_response.json()["notification_settings"] == {
            "new_order": False,
            "new_subscription": True,
            "chargeback_prevention": True,
            "subscription_renewal": False,
        }

    @pytest.mark.auth
    async def test_chargeback_prevention_round_trips(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        url = f"/v1/users/me/organizations/{organization.id}/notification-settings"
        response = await client.patch(
            url,
            json={
                "notification_settings": {
                    "new_order": True,
                    "new_subscription": True,
                    "chargeback_prevention": False,
                    "subscription_renewal": False,
                }
            },
        )

        assert response.status_code == 200
        assert response.json()["notification_settings"] == {
            "new_order": True,
            "new_subscription": True,
            "chargeback_prevention": False,
            "subscription_renewal": False,
        }

        get_response = await client.get(url)
        assert get_response.json()["notification_settings"] == {
            "new_order": True,
            "new_subscription": True,
            "chargeback_prevention": False,
            "subscription_renewal": False,
        }

    @pytest.mark.auth
    async def test_subscription_renewal_round_trips(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        url = f"/v1/users/me/organizations/{organization.id}/notification-settings"
        response = await client.patch(
            url,
            json={
                "notification_settings": {
                    "new_order": True,
                    "new_subscription": True,
                    "chargeback_prevention": True,
                    "subscription_renewal": True,
                }
            },
        )

        assert response.status_code == 200
        assert response.json()["notification_settings"]["subscription_renewal"] is True

        get_response = await client.get(url)
        assert (
            get_response.json()["notification_settings"]["subscription_renewal"] is True
        )

    @pytest.mark.auth
    async def test_subscription_renewal_is_required(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # Every key is required: a partial body is rejected rather than silently
        # resetting the omitted setting.
        url = f"/v1/users/me/organizations/{organization.id}/notification-settings"
        response = await client.patch(
            url,
            json={
                "notification_settings": {
                    "new_order": True,
                    "new_subscription": True,
                    "chargeback_prevention": True,
                }
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_non_member_returns_404(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.patch(
            f"/v1/users/me/organizations/{organization.id}/notification-settings",
            json={
                "notification_settings": {
                    "new_order": True,
                    "new_subscription": True,
                    "chargeback_prevention": True,
                    "subscription_renewal": False,
                }
            },
        )
        assert response.status_code == 404


@pytest.mark.anyio
class TestGetMyNotificationPreferences:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(
            f"/v1/users/me/organizations/{organization.id}/notification-preferences"
        )
        assert response.status_code == 401

    @pytest.mark.auth
    async def test_non_member_returns_404(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(
            f"/v1/users/me/organizations/{organization.id}/notification-preferences"
        )
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_member(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(
            f"/v1/users/me/organizations/{organization.id}/notification-preferences"
        )

        assert response.status_code == 200
        json = response.json()
        assert [type["type"] for type in json["types"]] == list(NOTIFICATIONS)
        assert json["types"][0] == {
            "type": "MaintainerNewProductSaleNotification",
            "category": "sales",
            "label": "New orders",
            "description": "A customer buys a one-time product.",
            "default_channels": ["email", "inbox", "push"],
            "required_channels": [],
            "channels": ["email", "inbox", "push"],
        }
        assert next(
            type
            for type in json["types"]
            if type["type"] == NotificationType.dispute_opened
        ) == {
            "type": "dispute_opened",
            "category": "disputes",
            "label": "Disputes opened",
            "description": "A customer disputes a payment.",
            "default_channels": ["email", "inbox"],
            "required_channels": ["email", "inbox"],
            "channels": ["email", "inbox"],
        }
        assert json["exclude_free_products"] is False


@pytest.mark.anyio
class TestUpdateMyNotificationPreferences:
    @pytest.mark.auth
    async def test_non_member_returns_404(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.patch(
            f"/v1/users/me/organizations/{organization.id}/notification-preferences",
            json={"exclude_free_products": True},
        )
        assert response.status_code == 404

    @pytest.mark.auth
    async def test_named_types_change_and_the_others_keep_their_value(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        url = f"/v1/users/me/organizations/{organization.id}/notification-preferences"
        sale = NotificationType.maintainer_new_product_sale
        renewal = NotificationType.maintainer_subscription_renewal

        await client.patch(url, json={"types": {sale: ["inbox"]}})
        response = await client.patch(
            url,
            json={"types": {renewal: ["inbox", "push"]}, "exclude_free_products": True},
        )

        assert response.status_code == 200
        json = response.json()
        channels = {type["type"]: type["channels"] for type in json["types"]}
        assert channels[sale] == ["inbox"]
        assert channels[renewal] == ["inbox", "push"]
        assert channels[NotificationType.maintainer_new_paid_subscription] == [
            "email",
            "inbox",
            "push",
        ]
        assert json["exclude_free_products"] is True
        assert (await client.get(url)).json() == json

    @pytest.mark.auth
    @pytest.mark.parametrize(
        "types",
        [
            {NotificationType.dispute_opened: ["inbox"]},
            {NotificationType.dispute_opened: []},
            {NotificationType.maintainer_new_product_sale: ["email"]},
            {NotificationType.maintainer_new_product_sale: ["push"]},
            {NotificationType.maintainer_new_product_sale: ["inbox", "sms"]},
        ],
        ids=[
            "required channel removed",
            "type with a required channel turned off",
            "email without inbox",
            "push without inbox",
            "unknown channel",
        ],
    )
    async def test_invalid_channels_are_rejected(
        self,
        types: dict[str, list[str]],
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        stored = user_organization.notification_preferences

        response = await client.patch(
            f"/v1/users/me/organizations/{organization.id}/notification-preferences",
            json={"types": types},
        )

        assert response.status_code == 422
        assert (
            await session.scalar(select(UserOrganization.notification_preferences))
            == stored
        )

    @pytest.mark.auth
    async def test_unknown_type_is_ignored(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        url = f"/v1/users/me/organizations/{organization.id}/notification-preferences"
        before = (await client.get(url)).json()

        response = await client.patch(url, json={"types": {"unknown": ["inbox"]}})

        assert response.status_code == 200
        assert response.json() == before

    @pytest.mark.auth
    async def test_types_follow_the_current_role(
        self,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        url = f"/v1/users/me/organizations/{organization.id}/notification-preferences"
        chargeback = NotificationType.chargeback_prevention_refund
        manager_types = {
            NotificationType.dispute_opened,
            NotificationType.dispute_response_reminder,
            NotificationType.dispute_status_changed,
            NotificationType.dispute_new_message,
            chargeback,
            NotificationType.domain_verification_lost,
            NotificationType.merchant_migration_switch_ready,
        }
        await session.execute(
            update(UserOrganization).values(role=OrganizationRole.admin)
        )

        response = await client.patch(url, json={"types": {chargeback: []}})

        assert response.status_code == 200
        assert manager_types <= {type["type"] for type in response.json()["types"]}

        await session.execute(
            update(UserOrganization).values(role=OrganizationRole.member)
        )

        response = await client.get(url)
        assert manager_types.isdisjoint(
            type["type"] for type in response.json()["types"]
        )
        response = await client.patch(url, json={"types": {chargeback: ["inbox"]}})
        assert response.status_code == 422

        await session.execute(
            update(UserOrganization).values(role=OrganizationRole.admin)
        )

        response = await client.get(url)
        channels = {type["type"]: type["channels"] for type in response.json()["types"]}
        assert channels[chargeback] == []


@pytest.mark.anyio
@pytest.mark.auth
class TestNotificationSettingsAndPreferencesStayInStep:
    async def test_settings_update_keeps_a_finer_choice_of_channels(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        base = f"/v1/users/me/organizations/{organization.id}"
        sale = NotificationType.maintainer_new_product_sale
        settings = {
            "new_order": True,
            "new_subscription": True,
            "chargeback_prevention": True,
            "subscription_renewal": False,
        }

        async def sale_channels_after(new_order: bool) -> list[str]:
            await client.patch(
                f"{base}/notification-settings",
                json={"notification_settings": {**settings, "new_order": new_order}},
            )
            response = await client.get(f"{base}/notification-preferences")
            return next(
                type["channels"]
                for type in response.json()["types"]
                if type["type"] == sale
            )

        await client.patch(
            f"{base}/notification-preferences", json={"types": {sale: ["inbox"]}}
        )

        assert await sale_channels_after(new_order=True) == ["inbox"]
        assert await sale_channels_after(new_order=False) == []
        assert await sale_channels_after(new_order=True) == ["email", "inbox", "push"]

    async def test_app_settings_update_keeps_a_push_chosen_on_a_newer_type(
        self,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        base = f"/v1/users/me/organizations/{organization.id}"
        app_headers = {"Polar-Version": "2027-01"}
        every_channel = ["email", "inbox", "push"]
        chosen = {
            NotificationType.dispute_opened: every_channel,
            NotificationType.chargeback_prevention_refund: every_channel,
        }
        await client.patch(f"{base}/notification-preferences", json={"types": chosen})
        response = await client.get(
            f"{base}/notification-settings", headers=app_headers
        )
        settings = response.json()["notification_settings"]

        response = await client.patch(
            f"{base}/notification-settings",
            json={"notification_settings": {**settings, "new_order": False}},
            headers=app_headers,
        )

        assert response.status_code == 200
        assert await session.scalar(
            select(UserOrganization.notification_preferences)
        ) == {
            "types": {**chosen, NotificationType.maintainer_new_product_sale: []},
            "exclude_free_products": False,
        }

    async def test_settings_are_a_view_of_the_preferences(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        user_organization.notification_preferences = {
            "types": {
                NotificationType.maintainer_new_product_sale: ["inbox"],
                NotificationType.maintainer_new_trial: [],
                NotificationType.maintainer_subscription_renewal: ["email", "inbox"],
            },
            "exclude_free_products": True,
        }
        await save_fixture(user_organization)
        url = f"/v1/users/me/organizations/{organization.id}/notification-settings"
        app_headers = {"Polar-Version": "2027-01"}

        response = await client.get(url, headers=app_headers)

        assert response.status_code == 200
        settings = response.json()["notification_settings"]
        assert settings == {
            "new_order": True,
            "new_subscription": True,
            "new_trial": False,
            "chargeback_prevention": True,
            "subscription_renewal": True,
            "subscription_cancellation": False,
            "exclude_free_products": True,
        }

        updated = {**settings, "new_trial": True, "subscription_renewal": False}
        response = await client.patch(
            url, json={"notification_settings": updated}, headers=app_headers
        )

        assert response.status_code == 200
        assert response.json()["notification_settings"] == updated
        assert (
            await session.execute(
                text(
                    "SELECT notification_preferences, notification_settings "
                    "FROM user_organizations"
                )
            )
        ).one() == (
            {
                "types": {
                    NotificationType.maintainer_new_product_sale: ["inbox"],
                    NotificationType.maintainer_new_trial: ["email", "inbox", "push"],
                    NotificationType.maintainer_subscription_renewal: [],
                },
                "exclude_free_products": True,
            },
            None,
        )

    async def test_preferences_update_writes_the_settings(
        self,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/users/me/organizations/{organization.id}/notification-preferences",
            json={
                "types": {
                    NotificationType.maintainer_new_product_sale: [],
                    NotificationType.maintainer_subscription_renewal: ["inbox"],
                },
                "exclude_free_products": True,
            },
        )

        assert response.status_code == 200
        assert await session.scalar(select(UserOrganization.notification_settings)) == {
            "new_order": False,
            "new_subscription": True,
            "new_trial": True,
            "chargeback_prevention": True,
            "subscription_renewal": True,
            "subscription_cancellation": False,
            "exclude_free_products": True,
        }
