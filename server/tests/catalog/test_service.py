import uuid
from datetime import timedelta

import pytest
from polar_currency import PresentmentCurrency
from pytest_mock import MockerFixture
from sqlalchemy import update

from polar.auth.models import AuthSubject
from polar.auth.scope import Scope
from polar.catalog.members import CatalogMembers, CatalogRemovals
from polar.catalog.members import catalog_members as catalog_members_service
from polar.catalog.schemas import CatalogUpdate
from polar.catalog.service import (
    CatalogMissingCurrency,
    CatalogNotDraft,
    CatalogNotFound,
    CatalogReducerBillingRequired,
    CatalogUniqueAggregationUnsupported,
)
from polar.catalog.service import catalog as catalog_service
from polar.enums import TaxBehaviorOption
from polar.exceptions import NotPermitted
from polar.kit.utils import utc_now
from polar.meter.aggregation import UniqueAggregation
from polar.models import (
    Catalog,
    CatalogBenefit,
    CatalogMeter,
    CatalogProduct,
    Organization,
    User,
    UserOrganization,
)
from polar.models.catalog import CatalogStatus
from polar.models.user_organization import OrganizationRole
from polar.models.webhook_endpoint import WebhookEventType
from polar.oauth2.exceptions import InsufficientScopeError
from polar.postgres import AsyncSession
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_benefit, create_meter, create_product


@pytest.fixture
async def catalogs(
    save_fixture: SaveFixture,
    organization: Organization,
    organization_second: Organization,
) -> tuple[Catalog, Catalog, Catalog, Catalog]:
    now = utc_now()
    archived = Catalog(
        organization=organization,
        version_hash="a" * 64,
        status=CatalogStatus.archived,
        published_at=now - timedelta(days=1),
    )
    live = Catalog(
        organization=organization,
        version_hash="b" * 64,
        status=CatalogStatus.live,
        published_at=now,
    )
    draft = Catalog(organization=organization, status=CatalogStatus.draft)
    other_organization = Catalog(
        organization=organization_second,
        version_hash="c" * 64,
        status=CatalogStatus.live,
        published_at=now,
    )
    for catalog in (archived, live, draft, other_organization):
        await save_fixture(catalog)
    return archived, live, draft, other_organization


@pytest.mark.anyio
class TestResolve:
    async def test_live_before_first_publish(
        self, session: AsyncSession, organization: Organization
    ) -> None:
        assert await catalog_service.resolve(session, organization, None) is None

    async def test_live(
        self,
        session: AsyncSession,
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        _, live, _, _ = catalogs

        assert await catalog_service.resolve(session, organization, None) == live

    async def test_archived_by_id(
        self,
        session: AsyncSession,
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        archived, _, _, _ = catalogs

        assert (
            await catalog_service.resolve(session, organization, archived.id)
            == archived
        )

    @pytest.mark.usefixtures("catalogs")
    async def test_unknown_id(
        self, session: AsyncSession, organization: Organization
    ) -> None:
        with pytest.raises(CatalogNotFound):
            await catalog_service.resolve(session, organization, uuid.uuid4())

    async def test_draft(
        self,
        session: AsyncSession,
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        _, _, draft, _ = catalogs

        assert await catalog_service.resolve(session, organization, draft.id) == draft

    async def test_other_organization(
        self,
        session: AsyncSession,
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        _, _, _, other_organization = catalogs

        with pytest.raises(CatalogNotFound):
            await catalog_service.resolve(session, organization, other_organization.id)


@pytest.mark.anyio
class TestGetCatalogBenefits:
    async def test_versioning_boundary(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        archived, live, _, _ = catalogs
        current = await create_benefit(
            save_fixture, organization=organization, external_id="beta"
        )
        await save_fixture(
            CatalogBenefit(catalog=live, benefit=current, external_id="beta")
        )
        emptied = Catalog(
            organization=organization,
            status=CatalogStatus.archived,
            published_at=live.published_at,
        )
        await save_fixture(emptied)

        assert [
            await catalog_members_service.get_catalog_benefits(
                session, organization, catalog
            )
            for catalog in (archived, emptied)
        ] == [{"beta": current}, {}]


@pytest.mark.anyio
class TestGetCatalogMeters:
    async def test_draft_saved_before_meters_were_versioned(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        _, live, legacy_draft, _ = catalogs
        assert live.published_at is not None
        legacy_draft.created_at = live.published_at - timedelta(minutes=1)
        legacy_draft.modified_at = legacy_draft.created_at
        await save_fixture(legacy_draft)
        current = await create_meter(
            save_fixture, organization=organization, external_id="tool-calls"
        )
        emptied = Catalog(
            organization=organization,
            status=CatalogStatus.archived,
            published_at=live.published_at,
        )
        emptied_draft = Catalog(organization=organization, status=CatalogStatus.draft)
        await save_fixture(emptied)
        await save_fixture(emptied_draft)
        await save_fixture(
            CatalogMeter(catalog=live, meter=current, external_id="tool-calls")
        )

        assert [
            await catalog_members_service.get_catalog_meters(
                session, organization, catalog
            )
            for catalog in (legacy_draft, emptied, emptied_draft)
        ] == [{"tool-calls": current}, {}, {}]


@pytest.mark.anyio
@pytest.mark.usefixtures("config_as_code_enabled")
class TestPublishDraft:
    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_reducer_billing_required(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        _, live, draft, _ = catalogs
        organization.feature_settings = {
            **organization.feature_settings,
            "reducer_billing_enabled": False,
        }
        await save_fixture(organization)

        with pytest.raises(CatalogReducerBillingRequired):
            await catalog_service.publish_draft(
                session, auth_subject, organization, draft
            )
        assert draft.status == CatalogStatus.draft
        assert live.status == CatalogStatus.live

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_discarded_meanwhile(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        _, _, draft, _ = catalogs
        await catalog_members_service.discard_draft(session, draft)

        with pytest.raises(CatalogNotDraft):
            await catalog_service.publish_draft(
                session, auth_subject, organization, draft
            )

    @pytest.mark.parametrize("unique_meters", [False, True])
    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_unique_aggregation_meter(
        self,
        unique_meters: bool,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")
        _, _, draft, _ = catalogs
        organization.feature_settings = {
            **organization.feature_settings,
            "reducer_unique_meters_enabled": unique_meters,
        }
        await save_fixture(organization)
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
            is_current=False,
            catalog=draft,
        )
        await save_fixture(
            CatalogMeter(catalog=draft, meter=meter, external_id="seats")
        )

        if unique_meters:
            await catalog_service.publish_draft(
                session, auth_subject, organization, draft
            )
            assert meter.is_current
            return

        with pytest.raises(CatalogUniqueAggregationUnsupported):
            await catalog_service.publish_draft(
                session, auth_subject, organization, draft
            )

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_settings(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        send_mock = mocker.patch("polar.catalog.service.webhook_service.send")
        _, _, draft, _ = catalogs
        draft.settings = {"default_tax_behavior": "exclusive"}
        organization.default_presentment_currency = PresentmentCurrency.eur
        for model in (draft, organization):
            await save_fixture(model)

        await catalog_service.publish_draft(session, auth_subject, organization, draft)

        assert draft.settings == {
            "default_presentment_currency": "eur",
            "default_tax_behavior": TaxBehaviorOption.exclusive,
            "allow_multiple_subscriptions": False,
            "proration_behavior": "prorate",
            "benefit_revocation_grace_period": 0,
            "trial_ended_reactivation_period": 14,
            "prevent_trial_abuse": False,
            "customer_portal_usage_show": True,
            "customer_portal_subscription_update_plan": True,
            "customer_portal_subscription_update_seats": True,
            "customer_portal_subscription_update_units": False,
            "customer_portal_subscription_pause": False,
            "customer_portal_customer_allow_email_change": False,
            "customer_email_order_confirmation": True,
            "customer_email_payment_method_expiration_reminder": True,
            "customer_email_subscription_cancellation": True,
            "customer_email_subscription_confirmation": True,
            "customer_email_subscription_cycled": True,
            "customer_email_subscription_cycled_after_trial": True,
            "customer_email_subscription_past_due": True,
            "customer_email_subscription_paused": True,
            "customer_email_subscription_resumed": True,
            "customer_email_subscription_renewal_reminder": True,
            "customer_email_subscription_revoked": True,
            "customer_email_subscription_trial_conversion_reminder": True,
            "customer_email_subscription_uncanceled": True,
            "customer_email_subscription_updated": True,
        }
        send_mock.assert_called_once_with(
            session, organization, WebhookEventType.organization_updated, organization
        )

    @pytest.mark.auth(
        AuthSubjectFixture(
            subject="organization",
            scopes={Scope.products_write, Scope.catalogs_write},
        )
    )
    async def test_unchanged_settings(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        send_mock = mocker.patch("polar.catalog.service.webhook_service.send")
        _, _, draft, _ = catalogs
        draft.settings = {"default_tax_behavior": "location"}
        await save_fixture(draft)

        await catalog_service.publish_draft(session, auth_subject, organization, draft)

        send_mock.assert_not_called()

    @pytest.mark.auth(
        AuthSubjectFixture(
            subject="organization",
            scopes={Scope.products_write, Scope.catalogs_write},
        )
    )
    async def test_name_replaces_draft_name(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        _, _, draft, _ = catalogs
        draft.name = "Spring launch"
        await save_fixture(draft)

        published = await catalog_service.publish_draft(
            session, auth_subject, organization, draft, name="BFCM"
        )

        assert published.name == "BFCM"

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_currency_missing_on_product(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )
        _, _, draft, _ = catalogs
        draft.settings = {"default_presentment_currency": "eur"}
        await save_fixture(draft)

        with pytest.raises(CatalogMissingCurrency):
            await catalog_service.publish_draft(
                session, auth_subject, organization, draft
            )

    @pytest.mark.auth(
        AuthSubjectFixture(
            subject="organization",
            scopes={Scope.products_write, Scope.catalogs_write},
        )
    )
    async def test_settings_require_organizations_scope(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        _, _, draft, _ = catalogs
        draft.settings = {"default_tax_behavior": "exclusive"}
        await save_fixture(draft)

        with pytest.raises(InsufficientScopeError):
            await catalog_service.publish_draft(
                session, auth_subject, organization, draft
            )

    @pytest.mark.auth
    async def test_settings_require_organization_manage(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        user_organization.role = OrganizationRole.member
        await save_fixture(user_organization)
        _, _, draft, _ = catalogs
        draft.settings = {"default_tax_behavior": "exclusive"}
        await save_fixture(draft)

        with pytest.raises(NotPermitted):
            await catalog_service.publish_draft(
                session, auth_subject, organization, draft
            )


@pytest.mark.anyio
class TestSaveDraft:
    async def test_keeps_name_when_config_has_none(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        _, live, draft, _ = catalogs
        draft.name = "Spring launch"
        await save_fixture(draft)

        saved = await catalog_members_service.save_draft(
            session,
            organization,
            live,
            CatalogMembers(),
            "d" * 64,
            CatalogRemovals(),
            {},
        )

        assert (saved.id, saved.name) == (draft.id, "Spring launch")


@pytest.mark.anyio
class TestDiscardDraft:
    async def test_deletes_rows_only_the_draft_has(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        _, _, draft, _ = catalogs
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            is_current=False,
            catalog=draft,
        )
        await save_fixture(
            CatalogProduct(catalog=draft, product=product, external_id="pro")
        )

        await catalog_members_service.discard_draft(session, draft)

        await session.refresh(product)
        assert (draft.deleted_at is not None, product.deleted_at is not None) == (
            True,
            True,
        )


@pytest.mark.anyio
class TestUpdate:
    async def test_discarded_concurrently(
        self,
        session: AsyncSession,
        catalogs: tuple[Catalog, Catalog, Catalog, Catalog],
    ) -> None:
        _, _, draft, _ = catalogs
        await session.execute(
            update(Catalog)
            .where(Catalog.id == draft.id)
            .values(deleted_at=utc_now())
            .execution_options(synchronize_session=False)
        )
        assert draft.deleted_at is None

        with pytest.raises(CatalogNotFound):
            await catalog_service.update(session, draft, CatalogUpdate(name="Renamed"))
