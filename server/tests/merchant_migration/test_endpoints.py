from collections.abc import Awaitable, Callable
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
import stripe as stripe_lib
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.auth.scope import READ_ONLY_SCOPES, Scope
from polar.config import settings
from polar.kit.utils import utc_now
from polar.merchant_migration.adapters.base import ExtractionPage
from polar.merchant_migration.canonical import (
    CanonicalAccount,
    CanonicalCollectionMethod,
    CanonicalCustomer,
    CanonicalPrice,
    CanonicalPricingScheme,
    CanonicalProduct,
    CanonicalRecord,
    CanonicalSubscription,
    CanonicalSubscriptionStatus,
    serialize,
)
from polar.merchant_migration.repository import (
    MerchantMigrationRecordRepository,
    MerchantMigrationRepository,
)
from polar.merchant_migration.service import (
    merchant_migration as merchant_migration_service,
)
from polar.models import (
    MerchantMigration,
    MerchantMigrationRecord,
    Organization,
    UserOrganization,
)
from polar.models.merchant_migration import (
    MerchantMigrationSourcePlatform,
    MerchantMigrationStep,
)
from polar.models.merchant_migration_operation import (
    STALL_THRESHOLD,
    MerchantMigrationOperation,
    MerchantMigrationOperationKind,
    MerchantMigrationOperationSelection,
    MerchantMigrationOperationStatus,
)
from polar.models.merchant_migration_record import (
    MerchantMigrationCutoverStatus,
    MerchantMigrationRecordStatus,
    MerchantMigrationRecordType,
)
from polar.postgres import AsyncSession
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.merchant_migration._helpers import (
    assert_no_migrations,
    build_connected_migration,
    canonical_subscription,
    pan_steps_until,
)

VALID_BODY = {
    "source_platform": "stripe",
    "api_key": "rk_test_123",
}


def _body(organization: Organization, **overrides: object) -> dict[str, object]:
    return {**VALID_BODY, "organization_id": str(organization.id), **overrides}


def _mock_stripe_adapter(
    mocker: MockerFixture,
    *,
    missing_scopes: list[str] | None = None,
    auth_error: Exception | None = None,
    country: str = "US",
) -> None:
    adapter = mocker.MagicMock()
    if auth_error is not None:
        adapter.verify_scopes = mocker.AsyncMock(side_effect=auth_error)
    else:
        adapter.verify_scopes = mocker.AsyncMock(return_value=missing_scopes or [])
    adapter.get_account_id = mocker.AsyncMock(return_value="acct_test")
    adapter.get_source_account = mocker.AsyncMock(
        return_value=CanonicalAccount(country=country, has_connected_accounts=False)
    )
    mocker.patch("polar.merchant_migration.service.StripeAdapter", return_value=adapter)


@pytest.mark.anyio
class TestCreate:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.post(
            "/v1/merchant-migrations/", json=_body(organization)
        )
        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_not_member_returns_403(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.post(
            "/v1/merchant-migrations/", json=_body(organization)
        )
        assert response.status_code == 403

    @pytest.mark.parametrize(
        ("source_platform", "api_key"),
        [
            ("stripe", "nope"),
            ("stripe", "rk_test_abc\r\ndef"),
            ("lemon_squeezy", "eyJ0eXAi.abc\r\ndef"),
        ],
    )
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_invalid_key_format_returns_422(
        self,
        source_platform: str,
        api_key: str,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/merchant-migrations/",
            json=_body(organization, source_platform=source_platform, api_key=api_key),
        )
        assert response.status_code == 422

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_unsupported_source_returns_422(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/merchant-migrations/",
            json=_body(organization, source_platform="paddle"),
        )
        assert response.status_code == 422

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_missing_scopes_returns_400(
        self,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        _mock_stripe_adapter(mocker, missing_scopes=["Subscriptions (write)"])

        response = await client.post(
            "/v1/merchant-migrations/", json=_body(organization)
        )
        assert response.status_code == 400
        assert "Subscriptions (write)" in response.text

        await assert_no_migrations(session, organization)

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_invalid_key_returns_400(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        _mock_stripe_adapter(
            mocker, auth_error=stripe_lib.AuthenticationError("bad key")
        )

        response = await client.post(
            "/v1/merchant-migrations/", json=_body(organization)
        )
        assert response.status_code == 400

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_non_migratable_source_returns_400(
        self,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        _mock_stripe_adapter(mocker, country="IN")

        response = await client.post(
            "/v1/merchant-migrations/", json=_body(organization)
        )
        assert response.status_code == 400
        assert "India" in response.text

        await assert_no_migrations(session, organization)

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_creates_connected_migration(
        self,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        _mock_stripe_adapter(mocker)
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")

        response = await client.post(
            "/v1/merchant-migrations/", json=_body(organization)
        )
        assert response.status_code == 201
        body = response.json()
        assert body["source_platform"] == "stripe"
        assert body["step"] == "source_setup"
        assert body["source_connected"] is True
        assert body["source"]["stripe_user_id"] == "acct_test"
        assert "source_credentials" not in body
        assert body["operation"] == {
            "status": "pending",
            "kind": "precheck",
            "stalled": False,
            "error": None,
        }
        enqueue.assert_any_call(
            "merchant_migration.precheck", merchant_migration_id=UUID(body["id"])
        )

        repository = MerchantMigrationRepository.from_session(session)
        stored = await repository.get_by_id(body["id"])
        assert stored is not None
        assert stored.source_credentials["api_key_encrypted"].startswith("v1.")

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_reused_stripe_account_returns_409(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        await build_connected_migration(save_fixture, organization_second)
        _mock_stripe_adapter(mocker)

        response = await client.post(
            "/v1/merchant-migrations/", json=_body(organization)
        )

        assert response.status_code == 409
        assert (
            "already used by another organization's merchant migration" in response.text
        )

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_same_organization_can_reuse_stripe_account(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        existing = await build_connected_migration(save_fixture, organization)
        _mock_stripe_adapter(mocker)

        response = await client.post(
            "/v1/merchant-migrations/", json=_body(organization)
        )

        assert response.status_code == 201
        body = response.json()
        assert body["id"] != str(existing.id)
        assert body["source"]["stripe_user_id"] == "acct_test"


@pytest.mark.anyio
class TestGet:
    async def test_anonymous(
        self, client: AsyncClient, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        response = await client.get(f"/v1/merchant-migrations/{migration.id}")
        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_read}))
    async def test_not_member_returns_404(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization_second: Organization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization_second)
        response = await client.get(f"/v1/merchant-migrations/{migration.id}")
        assert response.status_code == 404

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_read}))
    async def test_member_returns_migration(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        response = await client.get(f"/v1/merchant-migrations/{migration.id}")
        assert response.status_code == 200
        json_body = response.json()
        assert json_body["id"] == str(migration.id)
        assert json_body["source_platform"] == "stripe"
        assert json_body["operation"] is None
        assert "source_credentials" not in json_body

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_read}))
    async def test_returns_stalled_operation(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running,
            last_progress_at=utc_now() - STALL_THRESHOLD - timedelta(minutes=1),
        )
        await save_fixture(migration)

        response = await client.get(f"/v1/merchant-migrations/{migration.id}")

        assert response.status_code == 200
        assert response.json()["operation"]["stalled"] is True


@pytest.mark.anyio
class TestList:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(
            "/v1/merchant-migrations/",
            params={"organization_id": str(organization.id)},
        )
        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_read}))
    async def test_returns_only_org_migrations(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        await _create_migration(save_fixture, organization_second)

        response = await client.get(
            "/v1/merchant-migrations/",
            params={"organization_id": str(organization.id)},
        )
        assert response.status_code == 200
        json_body = response.json()
        assert json_body["pagination"]["total_count"] == 1
        item = json_body["items"][0]
        assert item["id"] == str(migration.id)
        assert item["step"] == "source_setup"
        assert item["operation"] is None
        assert "source_credentials" not in item


@pytest.mark.anyio
class TestPrecheck:
    async def test_anonymous(
        self, client: AsyncClient, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        response = await client.post(f"/v1/merchant-migrations/{migration.id}/precheck")
        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_starts_and_returns_pending_operation(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=mocker.MagicMock(),
        )
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")

        response = await client.post(f"/v1/merchant-migrations/{migration.id}/precheck")
        assert response.status_code == 200
        json_body = response.json()
        assert json_body["id"] == str(migration.id)
        assert json_body["step"] == "source_setup"
        assert json_body["operation"]["status"] == "pending"
        enqueue.assert_called_once_with(
            "merchant_migration.precheck", merchant_migration_id=migration.id
        )


StartAndExecutePrecheck = Callable[[MerchantMigration], Awaitable[None]]


@pytest.fixture
def start_and_execute_precheck(
    client: AsyncClient, session: AsyncSession, mocker: MockerFixture
) -> StartAndExecutePrecheck:
    async def run(migration: MerchantMigration) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        response = await client.post(f"/v1/merchant-migrations/{migration.id}/precheck")
        assert response.status_code == 200
        await merchant_migration_service.execute_precheck(session, migration.id)
        await session.flush()

    return run


def _catalog() -> list[CanonicalRecord]:
    return [
        CanonicalProduct(
            source_id="prod_1:month:1",
            product_source_id="prod_1",
            name="Pro",
            recurring_interval="month",
            recurring_interval_count=1,
            prices=[
                CanonicalPrice(
                    source_id="price_1",
                    currency="usd",
                    amount=1000,
                    pricing_scheme=CanonicalPricingScheme.fixed,
                )
            ],
        )
    ]


@pytest.mark.anyio
class TestRecords:
    async def test_anonymous(
        self, client: AsyncClient, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        response = await client.get(
            f"/v1/merchant-migrations/{migration.id}/records",
            params={"entity": "products"},
        )
        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_lists_classified_records(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
        start_and_execute_precheck: StartAndExecutePrecheck,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        adapter = mocker.MagicMock()
        adapter.extract_page = mocker.AsyncMock(
            return_value=ExtractionPage(_catalog(), None)
        )
        adapter.get_source_account = mocker.AsyncMock(
            return_value=CanonicalAccount(country="US", has_connected_accounts=False)
        )
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter", return_value=adapter
        )

        await start_and_execute_precheck(migration)

        response = await client.get(
            f"/v1/merchant-migrations/{migration.id}/records",
            params={"entity": "products"},
        )
        assert response.status_code == 200
        json_body = response.json()
        assert json_body["pagination"]["total_count"] == 1
        assert json_body["items"][0]["source_id"] == "prod_1"
        assert json_body["items"][0]["status"] == "importable"

    @pytest.mark.auth(AuthSubjectFixture(scopes=READ_ONLY_SCOPES))
    async def test_read_only_session_can_review(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)

        records = await client.get(f"/v1/merchant-migrations/{migration.id}/records")
        summary = await client.get(
            f"/v1/merchant-migrations/{migration.id}/records/summary"
        )

        assert records.status_code == 200
        assert summary.status_code == 200


def _catalog_with_customer() -> list[CanonicalRecord]:
    return [
        *_catalog(),
        CanonicalCustomer(
            source_id="cus_1",
            email="alice@example.com",
            name="Alice",
            country="US",
        ),
        CanonicalSubscription(
            source_id="sub_1",
            customer_source_id="cus_1",
            price_source_id="price_1",
            status=CanonicalSubscriptionStatus.active,
            collection_method=CanonicalCollectionMethod.charge_automatically,
            current_period_start=None,
            current_period_end=None,
            trialing=False,
            paused_collection=False,
            line_item_count=1,
            quantity=1,
            payment_method=None,
            currency="usd",
        ),
    ]


@pytest.mark.anyio
class TestImport:
    async def test_anonymous(
        self, client: AsyncClient, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        response = await client.post(f"/v1/merchant-migrations/{migration.id}/import")
        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_precheck_required_returns_409(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        response = await client.post(f"/v1/merchant-migrations/{migration.id}/import")
        assert response.status_code == 409

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_imports_catalog(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
        start_and_execute_precheck: StartAndExecutePrecheck,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        adapter = mocker.MagicMock()
        adapter.extract_page = mocker.AsyncMock(
            return_value=ExtractionPage(_catalog_with_customer(), None)
        )
        adapter.get_source_account = mocker.AsyncMock(
            return_value=CanonicalAccount(country="US", has_connected_accounts=False)
        )
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter", return_value=adapter
        )

        await start_and_execute_precheck(migration)
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")

        response = await client.post(f"/v1/merchant-migrations/{migration.id}/import")
        assert response.status_code == 200
        json_body = response.json()
        assert json_body["step"] == "pre_check"
        assert json_body["operation"]["status"] == "pending"
        assert json_body["operation"]["kind"] == "import"
        enqueue.assert_called_once_with(
            "merchant_migration.import_catalog", merchant_migration_id=migration.id
        )

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_imports_selected_subscription_dependencies(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
        start_and_execute_precheck: StartAndExecutePrecheck,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        adapter = mocker.MagicMock()
        adapter.extract_page = mocker.AsyncMock(
            return_value=ExtractionPage(_catalog_with_customer(), None)
        )
        adapter.get_source_account = mocker.AsyncMock(
            return_value=CanonicalAccount(country="US", has_connected_accounts=False)
        )
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter", return_value=adapter
        )

        await start_and_execute_precheck(migration)

        records = await client.get(
            f"/v1/merchant-migrations/{migration.id}/records",
            params={"entity": "subscriptions"},
        )
        subscription_record_id = records.json()["items"][0]["record_id"]
        assert subscription_record_id is not None
        assert records.json()["items"][0]["tax_behavior"] == "inclusive"

        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/import",
            json={"record_ids": [subscription_record_id]},
        )
        assert response.status_code == 200
        queued = await MerchantMigrationRepository.from_session(session).get_by_id(
            migration.id
        )
        assert queued is not None
        assert queued.operation is not None
        assert queued.operation.selection == MerchantMigrationOperationSelection(
            record_ids=[UUID(subscription_record_id)]
        )


def _configure_destination(mocker: MockerFixture) -> None:
    mocker.patch.object(
        settings, "MERCHANT_MIGRATION_DESTINATION_STRIPE_ACCOUNT_ID", "acct_polar"
    )


@pytest.mark.anyio
class TestGetPanTransfer:
    async def test_anonymous(
        self, client: AsyncClient, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        response = await client.get(
            f"/v1/merchant-migrations/{migration.id}/pan-transfer"
        )
        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_not_started_still_reports_the_method(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        _configure_destination(mocker)
        migration = await _create_migration(save_fixture, organization)

        response = await client.get(
            f"/v1/merchant-migrations/{migration.id}/pan-transfer"
        )
        assert response.status_code == 200
        json_body = response.json()
        assert json_body["method"] == "pan_copy"
        assert json_body["started"] is False
        assert json_body["steps"] == []
        assert json_body["current_step_key"] is None

    @pytest.mark.auth(AuthSubjectFixture(scopes=READ_ONLY_SCOPES))
    async def test_read_only_session(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        _configure_destination(mocker)
        migration = await _create_migration(save_fixture, organization)

        response = await client.get(
            f"/v1/merchant-migrations/{migration.id}/pan-transfer"
        )
        assert response.status_code == 200


@pytest.mark.anyio
class TestFinish:
    async def test_anonymous(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.set_up_benefits
        )

        response = await client.post(f"/v1/merchant-migrations/{migration.id}/finish")
        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_finishes_with_no_subscriptions(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = MerchantMigration(
            organization=organization,
            source_platform=MerchantMigrationSourcePlatform.lemon_squeezy,
            step=MerchantMigrationStep.set_up_benefits,
            source_credentials={"api_key_encrypted": "encrypted", "store_id": "1"},
        )
        await save_fixture(migration)

        response = await client.post(f"/v1/merchant-migrations/{migration.id}/finish")
        assert response.status_code == 200
        assert response.json()["step"] == "completed"
        stored = await MerchantMigrationRepository.from_session(session).get_by_id(
            migration.id
        )
        assert stored is not None
        assert stored.source_credentials == {"store_id": "1"}

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_refuses_before_benefits(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.create_catalog,
            source_platform=MerchantMigrationSourcePlatform.lemon_squeezy,
        )

        response = await client.post(f"/v1/merchant-migrations/{migration.id}/finish")
        assert response.status_code == 409
        assert response.json()["error"] == "BenefitsNotReady"


@pytest.mark.anyio
class TestStartPanTransfer:
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_start_requires_an_imported_catalog(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        _configure_destination(mocker)
        migration = await _create_migration(save_fixture, organization)

        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/pan-transfer"
        )
        assert response.status_code == 409

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_start_needs_a_destination_account(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        mocker.patch.object(
            settings, "MERCHANT_MIGRATION_DESTINATION_STRIPE_ACCOUNT_ID", ""
        )
        migration = await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.create_catalog
        )

        # Otherwise we'd tell the merchant we shared an account and show nothing.
        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/pan-transfer"
        )
        assert response.status_code == 409

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_start_lays_out_the_checklist(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        _configure_destination(mocker)
        migration = await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.create_catalog
        )

        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/pan-transfer"
        )
        assert response.status_code == 200
        json_body = response.json()
        assert json_body["started"] is True
        # Sharing our destination account is information only, so the merchant
        # opens on the step they actually have to do.
        assert json_body["current_step_key"] == "start_copy"

        migration_response = await client.get(f"/v1/merchant-migrations/{migration.id}")
        assert migration_response.json()["step"] == "copy_cards"

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_start_is_not_repeatable(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        _configure_destination(mocker)
        migration = await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.create_catalog
        )
        assert (
            await client.post(f"/v1/merchant-migrations/{migration.id}/pan-transfer")
        ).status_code == 200

        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/pan-transfer"
        )
        assert response.status_code == 409


@pytest.mark.anyio
class TestBenefits:
    async def test_anonymous(
        self, client: AsyncClient, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        response = await client.get(f"/v1/merchant-migrations/{migration.id}/benefits")
        assert response.status_code == 401

    @pytest.mark.parametrize("method", ["GET", "POST"])
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_stripe_migration_has_none(
        self,
        method: str,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.create_catalog
        )

        response = await client.request(
            method,
            f"/v1/merchant-migrations/{migration.id}/benefits",
            json={"ids": []} if method == "POST" else None,
        )

        assert response.status_code == 409


@pytest.mark.anyio
class TestAddMissingFile:
    async def test_anonymous(
        self, client: AsyncClient, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/benefits/files",
            json={"id": "1:downloadables:10", "file_id": str(uuid4())},
        )
        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_rejects_a_malformed_body(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/benefits/files",
            json={"id": "1:downloadables:10", "file_id": "not-a-uuid"},
        )
        assert response.status_code == 422

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_stripe_migration_has_none(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.create_catalog
        )
        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/benefits/files",
            json={"id": "1:downloadables:10", "file_id": str(uuid4())},
        )
        assert response.status_code == 409


@pytest.mark.anyio
class TestCompletePanTransferStep:
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_complete_advances_and_persists(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        _configure_destination(mocker)
        migration = await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.create_catalog
        )
        await client.post(f"/v1/merchant-migrations/{migration.id}/pan-transfer")
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")

        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/pan-transfer/steps/start_copy/complete",
            json={"inputs": {"stripe_migration_request_id": "migreq_123"}},
        )
        assert response.status_code == 200
        assert response.json()["current_step_key"] == "authorize_copy"
        enqueue.assert_called_once_with(
            "merchant_migration.notify_waiting_for_ops",
            merchant_migration_id=migration.id,
            step_key="authorize_copy",
        )

        reread = await client.get(
            f"/v1/merchant-migrations/{migration.id}/pan-transfer"
        )
        steps = {step["key"]: step for step in reread.json()["steps"]}
        assert steps["start_copy"]["status"] == "completed"
        assert steps["start_copy"]["completed_by"] == "merchant"
        assert steps["start_copy"]["inputs"] == {
            "stripe_migration_request_id": "migreq_123"
        }

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_complete_requires_stripe_migration_id(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        _configure_destination(mocker)
        migration = await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.create_catalog
        )
        await client.post(f"/v1/merchant-migrations/{migration.id}/pan-transfer")

        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/pan-transfer/steps/start_copy/complete",
            json={"inputs": {}},
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == [
            "body",
            "inputs",
            "stripe_migration_request_id",
        ]

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_complete_rejects_invalid_stripe_migration_id(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        _configure_destination(mocker)
        migration = await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.create_catalog
        )
        await client.post(f"/v1/merchant-migrations/{migration.id}/pan-transfer")

        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/pan-transfer/steps/start_copy/complete",
            json={"inputs": {"stripe_migration_request_id": "mig_123"}},
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["type"] == "string_pattern_mismatch"
        assert response.json()["detail"][0]["loc"] == [
            "body",
            "inputs",
            "stripe_migration_request_id",
        ]

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_complete_rejects_an_ops_step(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        _configure_destination(mocker)
        migration = await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.create_catalog
        )
        await client.post(f"/v1/merchant-migrations/{migration.id}/pan-transfer")
        await client.post(
            f"/v1/merchant-migrations/{migration.id}/pan-transfer/steps/start_copy/complete",
            json={"inputs": {"stripe_migration_request_id": "migreq_123"}},
        )

        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/pan-transfer/steps/authorize_copy/complete"
        )
        assert response.status_code == 403

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_complete_rejects_skipping_ahead(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        _configure_destination(mocker)
        migration = await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.create_catalog
        )
        await client.post(f"/v1/merchant-migrations/{migration.id}/pan-transfer")

        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/pan-transfer/steps/cutover/complete"
        )
        assert response.status_code == 409

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_complete_rejects_unknown_inputs(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        _configure_destination(mocker)
        migration = await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.create_catalog
        )
        await client.post(f"/v1/merchant-migrations/{migration.id}/pan-transfer")

        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/pan-transfer/steps/start_copy/complete",
            json={
                "inputs": {
                    "stripe_migration_request_id": "migreq_123",
                    "whatever": "x",
                }
            },
        )
        # Per-field, so the client can point at the offending input.
        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "inputs", "whatever"]

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_complete_before_start(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        _configure_destination(mocker)
        migration = await _create_migration(save_fixture, organization)

        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/pan-transfer/steps/start_copy/complete"
        )
        assert response.status_code == 409


@pytest.mark.anyio
class TestCutover:
    async def test_anonymous(
        self, client: AsyncClient, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        response = await client.post(f"/v1/merchant-migrations/{migration.id}/cutover")
        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_not_reachable_returns_409(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, "verify_cards"
        )
        await save_fixture(migration)

        response = await client.post(f"/v1/merchant-migrations/{migration.id}/cutover")
        assert response.status_code == 409

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_confirms_and_reports(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        mocker: MockerFixture,
    ) -> None:
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, "cutover"
        )
        await save_fixture(migration)

        response = await client.post(f"/v1/merchant-migrations/{migration.id}/cutover")
        assert response.status_code == 200
        assert response.json()["started"] is True
        assert response.json()["running"] is True
        enqueue.assert_called_once_with(
            "merchant_migration.cutover", merchant_migration_id=migration.id
        )

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_get_report_before_confirmation(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, "cutover"
        )
        await save_fixture(migration)

        response = await client.get(f"/v1/merchant-migrations/{migration.id}/cutover")
        assert response.status_code == 200
        body = response.json()
        assert body["started"] is False
        assert body["running"] is False
        assert body["total"] == 0

    @pytest.mark.auth(AuthSubjectFixture(scopes=READ_ONLY_SCOPES))
    async def test_read_only_session_sees_stalled_switch_stopped(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, "cutover"
        )
        migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running,
            last_progress_at=utc_now() - STALL_THRESHOLD - timedelta(minutes=1),
        )
        await save_fixture(migration)

        response = await client.get(f"/v1/merchant-migrations/{migration.id}/cutover")

        assert response.status_code == 200
        body = response.json()
        assert body["running"] is False
        assert body["completed"] is True


@pytest.mark.anyio
class TestExportCustomerIds:
    async def test_anonymous(
        self, client: AsyncClient, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        response = await client.get(
            f"/v1/merchant-migrations/{migration.id}/customer-ids.csv"
        )
        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_exports_imported_customer_ids_only(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        records = (
            (
                MerchantMigrationRecordType.customer,
                MerchantMigrationRecordStatus.imported,
                "cus_second",
            ),
            (
                MerchantMigrationRecordType.customer,
                MerchantMigrationRecordStatus.imported,
                "cus_first",
            ),
            (
                MerchantMigrationRecordType.customer,
                MerchantMigrationRecordStatus.pending,
                "cus_pending",
            ),
            (
                MerchantMigrationRecordType.subscription,
                MerchantMigrationRecordStatus.imported,
                "sub_imported",
            ),
        )
        for type, status, source_id in records:
            await save_fixture(
                MerchantMigrationRecord(
                    merchant_migration=migration,
                    organization=organization,
                    type=type,
                    status=status,
                    source_id=source_id,
                    canonical={},
                )
            )

        response = await client.get(
            f"/v1/merchant-migrations/{migration.id}/customer-ids.csv"
        )

        assert response.status_code == 200
        assert response.headers["content-type"] == "text/csv; charset=utf-8"
        assert (
            response.headers["content-disposition"]
            == 'attachment; filename="stripe-customer-ids.csv"'
        )
        assert response.text == "cus_second\r\ncus_first\r\n"


@pytest.mark.anyio
class TestUpdateRecord:
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_foreign_record_returns_404(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        other = await _create_migration(save_fixture, organization)
        record = MerchantMigrationRecord(
            merchant_migration=other,
            organization=organization,
            type=MerchantMigrationRecordType.subscription,
            status=MerchantMigrationRecordStatus.pending,
            source_id="sub_1",
            canonical=serialize(canonical_subscription()),
        )
        await save_fixture(record)
        response = await client.patch(
            f"/v1/merchant-migrations/{migration.id}/records/{record.id}",
            json={"tax_behavior": "exclusive"},
        )
        assert response.status_code == 404

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    @pytest.mark.parametrize(
        ("kind", "expected"),
        [("subscription", 200), ("moved", 409), ("customer", 400)],
    )
    async def test_patches_tax(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        kind: str,
        expected: int,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        subscription = kind != "customer"
        record = MerchantMigrationRecord(
            merchant_migration=migration,
            organization=organization,
            type=(
                MerchantMigrationRecordType.subscription
                if subscription
                else MerchantMigrationRecordType.customer
            ),
            status=(
                MerchantMigrationRecordStatus.imported
                if kind == "moved"
                else MerchantMigrationRecordStatus.pending
            ),
            source_id="sub_1" if subscription else "cus_1",
            cutover_status=(
                MerchantMigrationCutoverStatus.moved if kind == "moved" else None
            ),
            canonical=serialize(canonical_subscription()) if subscription else {},
        )
        await save_fixture(record)
        response = await client.patch(
            f"/v1/merchant-migrations/{migration.id}/records/{record.id}",
            json={"tax_behavior": "exclusive"},
        )
        assert response.status_code == expected
        if expected != 200:
            return
        assert response.json()["tax_behavior"] == "exclusive"
        reloaded = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_by_id(record.id)
        assert reloaded is not None
        assert reloaded.canonical["tax_behavior"] == "exclusive"
        touched = await MerchantMigrationRepository.from_session(session).get_by_id(
            migration.id
        )
        assert touched is not None
        assert touched.modified_at is not None


@pytest.mark.anyio
class TestSetTaxBehavior:
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_sets_every_subscription_not_moved(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        other = await _create_migration(save_fixture, organization)

        def subscription(
            target: MerchantMigration,
            source_id: str,
            cutover_status: MerchantMigrationCutoverStatus | None = None,
        ) -> MerchantMigrationRecord:
            return MerchantMigrationRecord(
                merchant_migration=target,
                organization=organization,
                type=MerchantMigrationRecordType.subscription,
                source_id=source_id,
                cutover_status=cutover_status,
                canonical=serialize(canonical_subscription(source_id=source_id)),
            )

        pending = subscription(migration, "sub_pending")
        already = subscription(migration, "sub_already")
        already.canonical = {**already.canonical, "tax_behavior": "exclusive"}
        skipped = subscription(
            migration, "sub_skipped", MerchantMigrationCutoverStatus.skipped
        )
        moved = subscription(
            migration, "sub_moved", MerchantMigrationCutoverStatus.moved
        )
        elsewhere = subscription(other, "sub_elsewhere")
        customer = MerchantMigrationRecord(
            merchant_migration=migration,
            organization=organization,
            type=MerchantMigrationRecordType.customer,
            source_id="cus_1",
            canonical={},
        )
        for record in (pending, already, skipped, moved, elsewhere, customer):
            await save_fixture(record)

        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/records/tax-behavior",
            json={"tax_behavior": "exclusive"},
        )

        assert response.status_code == 200
        assert response.json() == {"updated": 2}
        repository = MerchantMigrationRecordRepository.from_session(session)
        for record, expected in (
            (pending, "exclusive"),
            (already, "exclusive"),
            (skipped, "exclusive"),
            (moved, None),
            (elsewhere, None),
        ):
            reloaded = await repository.get_by_id(record.id)
            assert reloaded is not None
            assert reloaded.canonical.get("tax_behavior") == expected
        touched = await MerchantMigrationRepository.from_session(session).get_by_id(
            migration.id
        )
        assert touched is not None
        assert touched.modified_at is not None
        reloaded_customer = await repository.get_by_id(customer.id)
        assert reloaded_customer is not None
        assert reloaded_customer.canonical == {}

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    @pytest.mark.parametrize(
        ("progress_age", "detail"),
        [
            (timedelta(0), "Wait for it to finish"),
            (STALL_THRESHOLD + timedelta(minutes=1), "Start it again"),
        ],
        ids=["running", "stalled"],
    )
    async def test_active_operation_returns_409(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        progress_age: timedelta,
        detail: str,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        migration.operation = MerchantMigrationOperation(
            kind=MerchantMigrationOperationKind.cutover,
            status=MerchantMigrationOperationStatus.running,
            last_progress_at=utc_now() - progress_age,
        )
        await save_fixture(migration)

        response = await client.post(
            f"/v1/merchant-migrations/{migration.id}/records/tax-behavior",
            json={"tax_behavior": "exclusive"},
        )

        assert response.status_code == 409
        assert detail in response.json()["detail"]


@pytest.mark.anyio
class TestUpdateBillingAddress:
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_updates_staged_customer(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        customer = MerchantMigrationRecord(
            merchant_migration=migration,
            organization=organization,
            type=MerchantMigrationRecordType.customer,
            source_id="cus_1",
            canonical=serialize(
                CanonicalCustomer(
                    source_id="cus_1",
                    email="customer@example.com",
                    name="Customer",
                    country=None,
                    country_hint="DE",
                )
            ),
        )
        subscription = MerchantMigrationRecord(
            merchant_migration=migration,
            organization=organization,
            type=MerchantMigrationRecordType.subscription,
            source_id="sub_1",
            canonical=serialize(canonical_subscription()),
        )
        await save_fixture(customer)
        await save_fixture(subscription)

        billing_address = {
            "line1": "123 Main Street",
            "city": "New York",
            "state": "NY",
            "postal_code": "10001",
            "country": "US",
        }
        response = await client.patch(
            f"/v1/merchant-migrations/{migration.id}/records/{subscription.id}",
            json={"billing_address": billing_address},
        )

        assert response.status_code == 200
        saved_address = response.json()["billing_address"]
        assert saved_address["state"] == "US-NY"
        reloaded = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_by_id(customer.id)
        assert reloaded is not None
        assert reloaded.canonical["country"] == "US"
        assert reloaded.canonical["country_hint"] is None
        assert reloaded.canonical["billing_address"] == saved_address


@pytest.mark.anyio
class TestUpdate:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization, save_fixture: SaveFixture
    ) -> None:
        migration = await _create_migration(save_fixture, organization)

        response = await client.patch(
            f"/v1/merchant-migrations/{migration.id}",
            json={"import_scope": "everything"},
        )

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_sets_import_scope(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)

        response = await client.patch(
            f"/v1/merchant-migrations/{migration.id}",
            json={"import_scope": "everything"},
        )

        assert response.status_code == 200
        assert response.json()["import_scope"] == "everything"

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_write}))
    async def test_locked_after_catalog_returns_409(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _create_migration(
            save_fixture, organization, MerchantMigrationStep.copy_cards
        )

        response = await client.patch(
            f"/v1/merchant-migrations/{migration.id}",
            json={"import_scope": "everything"},
        )

        assert response.status_code == 409


async def _create_migration(
    save_fixture: SaveFixture,
    organization: Organization,
    step: MerchantMigrationStep = MerchantMigrationStep.source_setup,
    source_platform: MerchantMigrationSourcePlatform = (
        MerchantMigrationSourcePlatform.stripe
    ),
) -> MerchantMigration:
    migration = MerchantMigration(
        organization_id=organization.id,
        source_platform=source_platform,
        step=step,
    )
    await save_fixture(migration)
    return migration
