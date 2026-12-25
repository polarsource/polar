import hashlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import IO, Any, cast
from unittest.mock import Mock
from uuid import UUID, uuid4

import dramatiq
import httpx2
import pytest
import stripe as stripe_lib
import time_machine
from pytest_mock import MockerFixture
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession as SQLAlchemyAsyncSession
from sqlalchemy.orm import selectinload

from polar.auth.models import AuthSubject
from polar.benefit.repository import BenefitRepository
from polar.benefit.strategies.downloadables.properties import (
    BenefitDownloadablesProperties,
)
from polar.config import Environment, settings
from polar.customer.repository import CustomerRepository
from polar.customer.service import customer as customer_service
from polar.discount.service import discount as discount_service
from polar.email.schemas import MerchantMigrationSwitchReadyEmail
from polar.enums import PaymentProcessor, RecurringInterval
from polar.file.s3 import S3_SERVICES
from polar.kit import encryption
from polar.kit.encryption import LocalKeyProvider
from polar.kit.pagination import PaginationParams
from polar.kit.utils import utc_now
from polar.merchant_migration import card_mapping_import
from polar.merchant_migration.adapters.base import ExtractionPage
from polar.merchant_migration.adapters.lemon_squeezy import (
    LemonSqueezyAdapter,
    LemonSqueezyStoreRequired,
)
from polar.merchant_migration.benefits import FileCopyFailed, list_proposals
from polar.merchant_migration.canonical import (
    CanonicalAccount,
    CanonicalBenefit,
    CanonicalBenefitFile,
    CanonicalCollectionMethod,
    CanonicalCustomer,
    CanonicalDiscountDuration,
    CanonicalLicenseKey,
    CanonicalLicenseKeyActivation,
    CanonicalLicenseKeySettings,
    CanonicalPaymentMethod,
    CanonicalPaymentMethodType,
    CanonicalPrice,
    CanonicalPricingScheme,
    CanonicalProduct,
    CanonicalPurchase,
    CanonicalRecord,
    CanonicalSubscription,
    CanonicalSubscriptionStatus,
    PaymentMethodAssessment,
    deserialize,
    serialize,
)
from polar.merchant_migration.card_mapping_import import (
    CardMappingImportFile,
    CardMappingImportStatus,
)
from polar.merchant_migration.card_status import MerchantMigrationCardStatus
from polar.merchant_migration.cards import (
    AmbiguousCopiedCard,
    PaymentMethodMappingCSVError,
)
from polar.merchant_migration.cutover import CutoverOutcome, SubscriptionCutover
from polar.merchant_migration.errors import MerchantMigrationError
from polar.merchant_migration.importer import CatalogImporter
from polar.merchant_migration.pan_transfer import (
    STEP_CUTOVER,
    STEP_MOVE_SUBSCRIPTIONS,
    STEP_VERIFY_CARDS,
    STRIPE_MIGRATION_REQUEST_ID_INPUT,
    PanStepActor,
    PanStepStatus,
    PanTransferNotReady,
    ProviderCopyUnavailableInSandbox,
)
from polar.merchant_migration.repository import (
    MerchantMigrationRecordRepository,
    MerchantMigrationRepository,
)
from polar.merchant_migration.schemas import (
    MerchantMigrationBenefitsCreate,
    MerchantMigrationImportReport,
    MerchantMigrationLemonSqueezyCreate,
    MerchantMigrationMissingFileAdd,
    MerchantMigrationStripeCreate,
    MerchantMigrationUpdate,
    PrecheckEntity,
    PrecheckReasonLevel,
    PrecheckRecordStatus,
)
from polar.merchant_migration.service import (
    BenefitsCatalogVersioned,
    BenefitsNotReady,
    BenefitsUnavailable,
    CatalogImportBlocked,
    CatalogImportNotReady,
    CutoverNotStarted,
    ImportScopeLocked,
    InvalidSourceCredentials,
    MigrationNotFinishable,
    MigrationOperationInProgress,
    MissingFileNotAccepted,
    MissingStripeScopes,
    OrganizationNotOnboarded,
    PaymentMethodMappingImport,
    SourceAccountAlreadyMigrated,
    SourceAccountNotMigratable,
    SourceKeyModeMismatch,
    SourceNotConnected,
    SourceVerificationUnavailable,
    UnsupportedMigrationSource,
    _next_renewal,
)
from polar.merchant_migration.service import merchant_migration as service
from polar.models import (
    Benefit,
    BenefitGrant,
    Customer,
    Discount,
    DiscountProduct,
    File,
    MerchantMigration,
    MerchantMigrationRecord,
    Organization,
    PaymentMethod,
    Product,
    ProductBenefit,
    Subscription,
    User,
    UserOrganization,
)
from polar.models.benefit import BenefitType
from polar.models.checkout import CheckoutStatus
from polar.models.discount import DiscountDuration
from polar.models.file import FileServiceTypes
from polar.models.merchant_migration import (
    MerchantMigrationImportScope,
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
from polar.models.organization import STATUS_CAPABILITIES, OrganizationStatus
from polar.models.product_price import ProductPriceFixed
from polar.models.subscription import SubscriptionStatus
from polar.payment_method.repository import PaymentMethodRepository
from polar.postgres import AsyncSession
from polar.product.schemas import PRODUCT_NAME_MAX_LENGTH
from polar.product.service import product as product_service
from polar.redis import Redis
from polar.subscription.repository import SubscriptionRepository
from polar.tax.tax_id import TaxIDFormat
from polar.worker import SQLAlchemyMiddleware
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_benefit,
    create_benefit_grant,
    create_checkout,
    create_customer,
    create_payment_method,
    create_subscription,
)
from tests.fixtures.stripe import build_stripe_payment_method
from tests.merchant_migration._helpers import (
    MAPPING_CSV_HEADER,
    assert_no_migrations,
    awaiting_copy,
    build_connected_migration,
    canonical_discount,
    canonical_subscription,
    copied_cards,
    imported_customer,
    pan_steps_until,
)


class _FakeAdapter:
    def __init__(
        self,
        records: list[CanonicalRecord] | None = None,
        *,
        missing_scopes: list[str] | None = None,
        verify_error: Exception | None = None,
        account_id: str | None = "acct_test",
        source_account: CanonicalAccount | None = None,
        page_size: int | None = None,
    ) -> None:
        self._records = records or []
        self._missing_scopes = missing_scopes or []
        self._verify_error = verify_error
        self._account_id = account_id
        self._source_account = source_account or CanonicalAccount(
            country="US", has_connected_accounts=False
        )
        self._page_size = page_size
        self.stopped: list[str] = []

    async def verify_scopes(self) -> list[str]:
        if self._verify_error is not None:
            raise self._verify_error
        return self._missing_scopes

    async def get_account_id(self) -> str | None:
        return self._account_id

    async def extract(self) -> AsyncIterator[CanonicalRecord]:
        for record in self._records:
            yield record

    async def extract_page(
        self, cursor: dict[str, Any] | None = None
    ) -> ExtractionPage:
        offset = int((cursor or {}).get("offset", 0))
        page_size = self._page_size or len(self._records) or 1
        next_offset = offset + page_size
        return ExtractionPage(
            self._records[offset:next_offset],
            {"offset": next_offset} if next_offset < len(self._records) else None,
        )

    async def get_source_account(self) -> CanonicalAccount:
        return self._source_account

    async def get_subscription(self, source_id: str) -> CanonicalSubscription | None:
        for record in self._records:
            if (
                isinstance(record, CanonicalSubscription)
                and record.source_id == source_id
            ):
                return record
        return None

    async def get_license_key(self, subscription: CanonicalSubscription) -> None:
        return None

    async def stop_source_subscription(
        self,
        source_id: str,
        *,
        reference: str,
        cancel_at_period_end: bool = False,
    ) -> None:
        self.stopped.append(source_id)


def _create_schema(organization: Organization) -> MerchantMigrationStripeCreate:
    return MerchantMigrationStripeCreate(
        organization_id=organization.id,
        source_platform=MerchantMigrationSourcePlatform.stripe,
        api_key="rk_test_123",
    )


class _FakeLemonSqueezyAdapter:
    def __init__(
        self, *, error: Exception | None = None, livemode: bool = False
    ) -> None:
        self._error = error
        self._livemode = livemode

    async def is_live_key(self) -> bool:
        return self._livemode

    async def resolve_store(self) -> dict[str, Any]:
        if self._error is not None:
            raise self._error
        return {"id": "1", "attributes": {"name": "Acme"}}

    async def get_source_account(self) -> CanonicalAccount:
        return CanonicalAccount(country="US", has_connected_accounts=False)


def _lemon_squeezy_create_schema(
    organization: Organization,
) -> MerchantMigrationLemonSqueezyCreate:
    return MerchantMigrationLemonSqueezyCreate(
        organization_id=organization.id,
        source_platform=MerchantMigrationSourcePlatform.lemon_squeezy,
        api_key="ls_key",
    )


def _lemon_squeezy_http_error(status_code: int) -> httpx2.HTTPStatusError:
    request = httpx2.Request("GET", "https://api.lemonsqueezy.com/v1/stores")
    return httpx2.HTTPStatusError(
        "error",
        request=request,
        response=httpx2.Response(status_code, request=request),
    )


@pytest.mark.anyio
class TestCreateLemonSqueezy:
    @pytest.mark.auth
    async def test_stores_key_and_store_then_queues_precheck(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        adapter = mocker.patch(
            "polar.merchant_migration.service.LemonSqueezyAdapter",
            return_value=_FakeLemonSqueezyAdapter(),
        )
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")

        migration = await service.create(
            session, auth_subject, _lemon_squeezy_create_schema(organization)
        )

        assert enqueue.call_args_list == [
            mocker.call(
                "merchant_migration.notify_created", merchant_migration_id=migration.id
            ),
            mocker.call(
                "merchant_migration.precheck", merchant_migration_id=migration.id
            ),
        ]
        adapter.assert_any_call("ls_key", None)
        adapter.assert_called_with("ls_key", "1")
        assert (
            migration.source_platform == MerchantMigrationSourcePlatform.lemon_squeezy
        )
        assert migration.import_scope == MerchantMigrationImportScope.everything
        assert migration.source_connected is True
        assert migration.source_credentials["store_id"] == "1"
        assert migration.source_credentials["store_name"] == "Acme"
        assert migration.source_credentials["livemode"] is False
        assert await service._decrypt_api_key(migration) == "ls_key"

    @pytest.mark.auth
    async def test_sandbox_rejects_a_live_key(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch(
            "polar.merchant_migration.service.LemonSqueezyAdapter",
            return_value=_FakeLemonSqueezyAdapter(livemode=True),
        )

        with pytest.raises(SourceKeyModeMismatch):
            await service.create(
                session, auth_subject, _lemon_squeezy_create_schema(organization)
            )

        await assert_no_migrations(session, organization)

    @pytest.mark.auth
    async def test_production_rejects_a_test_key(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch.object(settings, "is_production", return_value=True)
        mocker.patch(
            "polar.merchant_migration.service.LemonSqueezyAdapter",
            return_value=_FakeLemonSqueezyAdapter(livemode=False),
        )

        with pytest.raises(SourceKeyModeMismatch):
            await service.create(
                session, auth_subject, _lemon_squeezy_create_schema(organization)
            )

        await assert_no_migrations(session, organization)

    @pytest.mark.auth
    async def test_production_accepts_a_live_key(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch.object(settings, "is_production", return_value=True)
        mocker.patch.object(
            encryption,
            "get_key_provider",
            return_value=LocalKeyProvider(settings.ENCRYPTION_LOCAL_KEY),
        )
        mocker.patch(
            "polar.merchant_migration.service.LemonSqueezyAdapter",
            return_value=_FakeLemonSqueezyAdapter(livemode=True),
        )
        mocker.patch("polar.merchant_migration.service.enqueue_job")

        migration = await service.create(
            session, auth_subject, _lemon_squeezy_create_schema(organization)
        )

        assert migration.source_credentials["livemode"] is True

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("error", "expected"),
        [
            (_lemon_squeezy_http_error(401), InvalidSourceCredentials),
            (_lemon_squeezy_http_error(500), SourceVerificationUnavailable),
            (LemonSqueezyStoreRequired(["1", "2"]), LemonSqueezyStoreRequired),
        ],
    )
    async def test_rejects_key_it_cannot_use(
        self,
        error: Exception,
        expected: type[Exception],
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch(
            "polar.merchant_migration.service.LemonSqueezyAdapter",
            return_value=_FakeLemonSqueezyAdapter(error=error),
        )

        with pytest.raises(expected):
            await service.create(
                session, auth_subject, _lemon_squeezy_create_schema(organization)
            )

        await assert_no_migrations(session, organization)

    @pytest.mark.auth
    async def test_rejects_store_used_by_another_organization(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await save_fixture(
            MerchantMigration(
                organization_id=organization_second.id,
                source_platform=MerchantMigrationSourcePlatform.lemon_squeezy,
                step=MerchantMigrationStep.source_setup,
                source_credentials={"api_key_encrypted": "v1.x", "store_id": "1"},
            )
        )
        mocker.patch(
            "polar.merchant_migration.service.LemonSqueezyAdapter",
            return_value=_FakeLemonSqueezyAdapter(),
        )

        with pytest.raises(SourceAccountAlreadyMigrated):
            await service.create(
                session, auth_subject, _lemon_squeezy_create_schema(organization)
            )

        await assert_no_migrations(session, organization)


@pytest.mark.anyio
class TestCreate:
    @pytest.mark.auth
    async def test_validates_key_stores_it_and_creates(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        stripe_adapter = mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(),
        )
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")

        migration = await service.create(
            session, auth_subject, _create_schema(organization)
        )

        assert enqueue.call_args_list == [
            mocker.call(
                "merchant_migration.notify_created", merchant_migration_id=migration.id
            ),
            mocker.call(
                "merchant_migration.precheck", merchant_migration_id=migration.id
            ),
        ]
        stripe_adapter.assert_called_with("rk_test_123")
        assert migration.step == MerchantMigrationStep.source_setup
        assert migration.import_scope == MerchantMigrationImportScope.subscriptions
        assert migration.source_connected is True
        credentials = migration.source_credentials
        assert credentials["stripe_user_id"] == "acct_test"
        assert credentials["livemode"] is False
        assert credentials["has_connected_accounts"] is False
        assert credentials["api_key_encrypted"].startswith("v1.")
        assert await service._decrypt_api_key(migration) == "rk_test_123"

    @pytest.mark.auth
    @pytest.mark.parametrize(
        "status",
        [
            OrganizationStatus.CREATED,
            OrganizationStatus.SNOOZED,
            OrganizationStatus.DENIED,
            OrganizationStatus.OFFBOARDING,
            OrganizationStatus.OFFBOARDED,
        ],
    )
    async def test_rejects_organization_not_onboarded(
        self,
        status: OrganizationStatus,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.status = status
        stripe_adapter = mocker.patch("polar.merchant_migration.service.StripeAdapter")

        with pytest.raises(OrganizationNotOnboarded):
            await service.create(session, auth_subject, _create_schema(organization))

        stripe_adapter.assert_not_called()
        await assert_no_migrations(session, organization)

    @pytest.mark.auth
    @pytest.mark.parametrize(
        "status", [OrganizationStatus.ACTIVE, OrganizationStatus.REVIEW]
    )
    async def test_allows_active_or_review_organization(
        self,
        status: OrganizationStatus,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.status = status
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(),
        )
        mocker.patch("polar.merchant_migration.service.enqueue_job")

        migration = await service.create(
            session, auth_subject, _create_schema(organization)
        )

        assert migration.organization_id == organization.id

    @pytest.mark.auth
    async def test_starts_the_precheck(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(_catalog()),
        )
        mocker.patch("polar.merchant_migration.service.enqueue_job")

        migration = await service.create(
            session, auth_subject, _create_schema(organization)
        )

        assert migration.operation is not None
        assert migration.operation.status == MerchantMigrationOperationStatus.pending
        assert migration.operation.kind == MerchantMigrationOperationKind.precheck
        with pytest.raises(MigrationOperationInProgress):
            await service.start_precheck(session, auth_subject, migration.id)

        await service.execute_precheck(session, migration.id)

        repository = MerchantMigrationRepository.from_session(session)
        updated = await repository.get_by_id(migration.id)
        assert updated is not None
        assert updated.step == MerchantMigrationStep.pre_check
        assert updated.operation is not None
        assert updated.operation.status == MerchantMigrationOperationStatus.done

    @pytest.mark.auth
    async def test_lost_precheck_job_can_be_started_again_once_stalled(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(),
        )
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await service.create(
            session, auth_subject, _create_schema(organization)
        )
        assert migration.operation is not None
        migration.operation = migration.operation.model_copy(
            update={
                "last_progress_at": utc_now() - STALL_THRESHOLD - timedelta(minutes=1)
            }
        )
        await save_fixture(migration)
        enqueue.reset_mock()

        restarted = await service.start_precheck(session, auth_subject, migration.id)

        assert restarted.operation is not None
        assert restarted.operation.status == MerchantMigrationOperationStatus.pending
        assert restarted.operation.stalled is False
        enqueue.assert_called_once_with(
            "merchant_migration.precheck", merchant_migration_id=migration.id
        )

    @pytest.mark.auth
    async def test_repeated_create_queues_one_precheck_per_migration(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(),
        )
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")

        first = await service.create(
            session, auth_subject, _create_schema(organization)
        )
        second = await service.create(
            session, auth_subject, _create_schema(organization)
        )

        assert first.id != second.id
        precheck_calls = [
            call
            for call in enqueue.call_args_list
            if call.args == ("merchant_migration.precheck",)
        ]
        assert precheck_calls == [
            mocker.call("merchant_migration.precheck", merchant_migration_id=first.id),
            mocker.call("merchant_migration.precheck", merchant_migration_id=second.id),
        ]

    @pytest.mark.auth
    async def test_rejects_stripe_account_used_by_another_migration(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await build_connected_migration(save_fixture, organization_second)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(account_id="acct_test"),
        )

        with pytest.raises(SourceAccountAlreadyMigrated):
            await service.create(session, auth_subject, _create_schema(organization))

        await assert_no_migrations(session, organization)

    @pytest.mark.auth
    async def test_allows_stripe_account_from_same_organization_migration(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        existing = await build_connected_migration(save_fixture, organization)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(account_id="acct_test"),
        )

        migration = await service.create(
            session, auth_subject, _create_schema(organization)
        )

        assert migration.id != existing.id
        assert migration.source_credentials["stripe_user_id"] == "acct_test"

    @pytest.mark.auth
    async def test_allows_stripe_account_from_soft_deleted_migration(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        existing = await build_connected_migration(save_fixture, organization_second)
        repository = MerchantMigrationRepository.from_session(session)
        await repository.soft_delete(existing)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(account_id="acct_test"),
        )

        migration = await service.create(
            session, auth_subject, _create_schema(organization)
        )

        assert migration.source_credentials["stripe_user_id"] == "acct_test"

    @pytest.mark.auth
    async def test_rejects_source_without_stripe_account_id(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(account_id=None),
        )

        with pytest.raises(MissingStripeScopes) as exc_info:
            await service.create(session, auth_subject, _create_schema(organization))

        assert exc_info.value.missing == ["Accounts"]
        await assert_no_migrations(session, organization)

    @pytest.mark.auth
    async def test_missing_scopes_raises_and_persists_nothing(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(
                missing_scopes=["Payment Methods", "Subscriptions (write)"]
            ),
        )
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")

        with pytest.raises(MissingStripeScopes) as exc_info:
            await service.create(session, auth_subject, _create_schema(organization))

        assert exc_info.value.missing == ["Payment Methods", "Subscriptions (write)"]
        await assert_no_migrations(session, organization)
        enqueue.assert_not_called()

    @pytest.mark.auth
    async def test_non_migratable_source_raises_and_persists_nothing(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(
                source_account=CanonicalAccount(
                    country="IN", has_connected_accounts=False
                )
            ),
        )

        with pytest.raises(SourceAccountNotMigratable) as exc_info:
            await service.create(session, auth_subject, _create_schema(organization))

        assert exc_info.value.blockers == ["india_account"]
        await assert_no_migrations(session, organization)

    @pytest.mark.auth
    async def test_source_with_connected_accounts_is_accepted(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(
                source_account=CanonicalAccount(
                    country="US", has_connected_accounts=True
                )
            ),
        )

        migration = await service.create(
            session, auth_subject, _create_schema(organization)
        )

        assert migration.source is not None
        assert migration.source["has_connected_accounts"] is True

    @pytest.mark.auth
    async def test_invalid_key_raises(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(
                verify_error=stripe_lib.AuthenticationError("bad key")
            ),
        )
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")

        with pytest.raises(InvalidSourceCredentials):
            await service.create(session, auth_subject, _create_schema(organization))

        await assert_no_migrations(session, organization)
        enqueue.assert_not_called()

    @pytest.mark.auth
    async def test_transient_stripe_error_fails_closed(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(
                verify_error=stripe_lib.RateLimitError("rate limited")
            ),
        )

        # A non-permission Stripe failure must not create a migration.
        with pytest.raises(SourceVerificationUnavailable):
            await service.create(session, auth_subject, _create_schema(organization))

        await assert_no_migrations(session, organization)

    @pytest.mark.auth
    async def test_sandbox_rejects_a_live_key(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # The test environment is not production, so a live-mode key is rejected
        # before Stripe is ever contacted.
        with pytest.raises(SourceKeyModeMismatch):
            await service.create(
                session,
                auth_subject,
                MerchantMigrationStripeCreate(
                    organization_id=organization.id,
                    source_platform=MerchantMigrationSourcePlatform.stripe,
                    api_key="rk_live_123",
                ),
            )

    @pytest.mark.auth
    async def test_production_requires_a_live_key(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch.object(settings, "is_production", return_value=True)
        # `get_key_provider` is cached, so faking production would otherwise reach
        # for KMS whenever this test happens to be the first caller in the process.
        mocker.patch.object(
            encryption,
            "get_key_provider",
            return_value=LocalKeyProvider(settings.ENCRYPTION_LOCAL_KEY),
        )

        # A test-mode key is rejected in production...
        with pytest.raises(SourceKeyModeMismatch):
            await service.create(session, auth_subject, _create_schema(organization))

        # ...and a live key is accepted, stored as livemode.
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(),
        )
        migration = await service.create(
            session,
            auth_subject,
            MerchantMigrationStripeCreate(
                organization_id=organization.id,
                source_platform=MerchantMigrationSourcePlatform.stripe,
                api_key="rk_live_123",
            ),
        )
        assert migration.source_credentials["livemode"] is True


@pytest.mark.anyio
class TestRunPrecheck:
    @pytest.mark.auth
    async def test_extracts_with_stored_key_and_advances_step(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        adapter = _FakeAdapter(
            [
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
        )
        stripe_adapter = mocker.patch(
            "polar.merchant_migration.service.StripeAdapter", return_value=adapter
        )

        report = await service.run_precheck(session, auth_subject, migration.id)

        assert report.can_start is True
        # the adapter is built from the decrypted, pasted key
        stripe_adapter.assert_called_once_with("rk_test_123")

        repository = MerchantMigrationRepository.from_session(session)
        updated = await repository.get_by_id(migration.id)
        assert updated is not None
        assert updated.step == MerchantMigrationStep.pre_check

        # the extracted canonical records are staged in the ledger
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        records = await record_repository.get_all(
            record_repository.get_base_statement()
        )
        assert len(records) == 1
        assert records[0].source_id == "prod_1:month:1"
        assert records[0].merchant_migration_id == migration.id
        assert records[0].canonical["name"] == "Pro"

    @pytest.mark.auth
    async def test_stages_benefits_next_to_the_catalog(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(
                [*_catalog_with_subscription(), _license_benefit()]
            ),
        )

        report = await service.run_precheck(session, auth_subject, migration.id)

        assert report.can_start is True
        record = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.benefit,
            source_id="1:license_keys:3:1:year",
        )
        assert record is not None
        assert record.merchant_migration_id == migration.id
        assert record.status == MerchantMigrationRecordStatus.pending

    @pytest.mark.auth
    async def test_warns_when_a_polar_product_already_exists(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        existing = Product(
            organization=organization,
            name="Pro",
            recurring_interval="month",
            recurring_interval_count=1,
            prices=[ProductPriceFixed(price_amount=1000, price_currency="usd")],
            all_prices=[ProductPriceFixed(price_amount=1000, price_currency="usd")],
            product_benefits=[],
            product_medias=[],
            attached_custom_fields=[],
        )
        await save_fixture(existing)

        migration = await build_connected_migration(save_fixture, organization)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(_catalog()),
        )

        report = await service.run_precheck(session, auth_subject, migration.id)

        codes = {issue.code for issue in report.issues}
        assert "product_exists_in_polar" in codes

    @pytest.mark.auth
    async def test_source_not_connected(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = MerchantMigration(
            organization_id=organization.id,
            source_platform=MerchantMigrationSourcePlatform.stripe,
            step=MerchantMigrationStep.source_setup,
        )
        await save_fixture(migration)

        with pytest.raises(SourceNotConnected):
            await service.run_precheck(session, auth_subject, migration.id)

    @pytest.mark.auth
    async def test_unsupported_source(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = MerchantMigration(
            organization_id=organization.id,
            source_platform=MerchantMigrationSourcePlatform.paddle,
            step=MerchantMigrationStep.source_setup,
        )
        await save_fixture(migration)

        with pytest.raises(UnsupportedMigrationSource):
            await service.run_precheck(session, auth_subject, migration.id)


@pytest.mark.anyio
class TestStartPrecheck:
    @pytest.mark.auth
    async def test_enqueues_and_sets_pending(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(),
        )
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")

        started = await service.start_precheck(session, auth_subject, migration.id)

        assert started.operation is not None
        assert started.operation.status == MerchantMigrationOperationStatus.pending
        assert started.step == MerchantMigrationStep.source_setup
        enqueue.assert_called_once_with(
            "merchant_migration.precheck", merchant_migration_id=migration.id
        )

    @pytest.mark.auth
    async def test_rejects_a_second_start_while_running(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(),
        )
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        await service.start_precheck(session, auth_subject, migration.id)

        with pytest.raises(MigrationOperationInProgress):
            await service.start_precheck(session, auth_subject, migration.id)

    @pytest.mark.auth
    async def test_replaces_a_stalled_run(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running,
            last_progress_at=utc_now() - STALL_THRESHOLD - timedelta(minutes=1),
        )
        await save_fixture(migration)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(),
        )
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")

        started = await service.start_precheck(session, auth_subject, migration.id)

        assert started.operation is not None
        assert started.operation.status == MerchantMigrationOperationStatus.pending
        enqueue.assert_called_once()


@pytest.mark.anyio
class TestExecutePrecheck:
    @pytest.mark.auth
    async def test_fetches_page_before_locking_the_migration(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        adapter = _FakeAdapter(_catalog())
        events: list[str] = []
        extract_page = adapter.extract_page
        refresh_for_update = MerchantMigrationRepository.refresh_for_update

        async def fetch_page(cursor: dict[str, Any] | None = None) -> ExtractionPage:
            events.append("fetch")
            return await extract_page(cursor)

        async def lock_migration(
            repository: MerchantMigrationRepository,
            migration: MerchantMigration,
        ) -> None:
            events.append("lock")
            await refresh_for_update(repository, migration)

        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=adapter,
        )
        mocker.patch.object(adapter, "extract_page", side_effect=fetch_page)
        mocker.patch.object(
            MerchantMigrationRepository,
            "refresh_for_update",
            lock_migration,
        )
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        await service.start_precheck(session, auth_subject, migration.id)

        await service.execute_precheck(session, migration.id)

        assert events == ["fetch", "lock"]

    @pytest.mark.auth
    async def test_stages_and_marks_done(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(_catalog()),
        )
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        await service.start_precheck(session, auth_subject, migration.id)

        await service.execute_precheck(session, migration.id)

        repository = MerchantMigrationRepository.from_session(session)
        updated = await repository.get_by_id(migration.id)
        assert updated is not None
        assert updated.step == MerchantMigrationStep.pre_check
        assert updated.operation is not None
        assert updated.operation.status == MerchantMigrationOperationStatus.done
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        records = await record_repository.get_all(
            record_repository.get_base_statement()
        )
        assert len(records) == 2

    @pytest.mark.auth
    async def test_stages_one_page_and_enqueues_the_next(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(_catalog(), page_size=1),
        )
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")
        await service.start_precheck(session, auth_subject, migration.id)
        enqueue.reset_mock()

        await service.execute_precheck(session, migration.id)

        assert migration.step == MerchantMigrationStep.source_setup
        assert migration.operation is not None
        assert migration.operation.status == MerchantMigrationOperationStatus.running
        assert migration.operation.cursor == {"offset": 1}
        enqueue.assert_called_once_with(
            "merchant_migration.precheck", merchant_migration_id=migration.id
        )

        enqueue.reset_mock()
        await service.execute_precheck(session, migration.id)

        assert migration.step.value == MerchantMigrationStep.pre_check.value
        assert migration.operation is not None
        assert (
            migration.operation.status.value
            == MerchantMigrationOperationStatus.done.value
        )
        assert migration.operation.cursor is None
        enqueue.assert_not_called()

    @pytest.mark.auth
    async def test_merges_prices_for_a_product_split_across_pages(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        products: list[CanonicalRecord] = [
            CanonicalProduct(
                source_id="prod_1:month:1",
                product_source_id="prod_1",
                name="Pro",
                recurring_interval="month",
                recurring_interval_count=1,
                prices=[
                    CanonicalPrice(
                        source_id=price_id,
                        currency=currency,
                        amount=amount,
                        pricing_scheme=CanonicalPricingScheme.fixed,
                    )
                ],
            )
            for price_id, currency, amount in (
                ("price_usd", "usd", 1000),
                ("price_eur", "eur", 900),
            )
        ]
        migration = await build_connected_migration(save_fixture, organization)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(products, page_size=1),
        )
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        await service.start_precheck(session, auth_subject, migration.id)

        await service.execute_precheck(session, migration.id)
        await service.execute_precheck(session, migration.id)

        record_repository = MerchantMigrationRecordRepository.from_session(session)
        records = await record_repository.get_all(
            record_repository.get_base_statement()
        )
        assert len(records) == 1
        product = deserialize(records[0].type, records[0].canonical)
        assert isinstance(product, CanonicalProduct)
        assert {(price.source_id, price.currency) for price in product.prices} == {
            ("price_usd", "usd"),
            ("price_eur", "eur"),
        }

    async def test_skips_when_no_active_operation(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)

        await service.execute_precheck(session, migration.id)

        repository = MerchantMigrationRepository.from_session(session)
        updated = await repository.get_by_id(migration.id)
        assert updated is not None
        assert updated.step == MerchantMigrationStep.source_setup

    @pytest.mark.auth
    async def test_leaves_an_import_operation_alone(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        adapter = _FakeAdapter(_catalog())
        import_operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.pending,
            kind=MerchantMigrationOperationKind.import_catalog,
        )

        async def replaced_by_import(
            cursor: dict[str, Any] | None = None,
        ) -> ExtractionPage:
            migration.operation = import_operation
            await save_fixture(migration)
            return ExtractionPage(_catalog(), None)

        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=adapter,
        )
        mocker.patch.object(adapter, "extract_page", side_effect=replaced_by_import)
        await service.start_precheck(session, auth_subject, migration.id)

        await service.execute_precheck(session, migration.id)

        assert migration.operation == import_operation

    @pytest.mark.auth
    async def test_marks_failed_on_merchant_migration_error(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        adapter = _FakeAdapter()
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=adapter,
        )
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        await service.start_precheck(session, auth_subject, migration.id)
        mocker.patch.object(adapter, "extract_page", side_effect=SourceNotConnected())

        await service.execute_precheck(session, migration.id)

        repository = MerchantMigrationRepository.from_session(session)
        updated = await repository.get_by_id(migration.id)
        assert updated is not None
        assert updated.step == MerchantMigrationStep.source_setup
        assert updated.operation is not None
        assert updated.operation.status == MerchantMigrationOperationStatus.failed
        assert updated.operation.error == "The migration source is not connected yet."

    @pytest.mark.auth
    async def test_marks_failed_on_stripe_error(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        adapter = _FakeAdapter()
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=adapter,
        )
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        await service.start_precheck(session, auth_subject, migration.id)
        mocker.patch.object(
            adapter,
            "extract_page",
            side_effect=stripe_lib.APIConnectionError("Stripe unavailable"),
        )

        await service.execute_precheck(session, migration.id)

        repository = MerchantMigrationRepository.from_session(session)
        updated = await repository.get_by_id(migration.id)
        assert updated is not None
        assert updated.operation is not None
        assert updated.operation.status == MerchantMigrationOperationStatus.failed
        assert updated.operation.error == SourceVerificationUnavailable().message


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
        ),
        CanonicalProduct(
            source_id="prod_2:one_time",
            product_source_id="prod_2",
            name="Legacy",
            recurring_interval=None,
            recurring_interval_count=1,
            prices=[
                CanonicalPrice(
                    source_id="price_2",
                    currency="usd",
                    amount=500,
                    pricing_scheme=CanonicalPricingScheme.fixed,
                )
            ],
        ),
    ]


@pytest.mark.anyio
class TestListRecords:
    @pytest.mark.auth
    async def test_classifies_and_paginates(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(_catalog()),
        )

        await service.run_precheck(session, auth_subject, migration.id)
        items, count = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.products,
            status=None,
            pagination=PaginationParams(page=1, limit=1),
        )

        assert count == 2
        assert len(items) == 1

    @pytest.mark.auth
    async def test_status_filter(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(_catalog()),
        )

        await service.run_precheck(session, auth_subject, migration.id)
        items, count = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.products,
            status=PrecheckRecordStatus.skipped,
            pagination=PaginationParams(page=1, limit=20),
        )

        assert count == 1
        assert items[0].source_id == "prod_2"
        assert items[0].reason_code == "one_time_product"

    @pytest.mark.auth
    async def test_items_carry_ledger_record_id(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(_catalog()),
        )

        await service.run_precheck(session, auth_subject, migration.id)
        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.products,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )

        record_repository = MerchantMigrationRecordRepository.from_session(session)
        # every product row exposes the ledger id + status of its staged record
        for item in items:
            assert item.record_id is not None
            assert item.import_status == MerchantMigrationRecordStatus.pending
        prod_1 = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.product,
            source_id="prod_1:month:1",
        )
        assert prod_1 is not None
        assert prod_1.id in {item.record_id for item in items}

    @pytest.mark.auth
    async def test_imported_customer_wins_duplicate_email_classification(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=[
                *_catalog(),
                CanonicalCustomer(
                    source_id="cus_current",
                    email="shared@example.com",
                    name="Current",
                    country="US",
                ),
                canonical_subscription(
                    customer_source_id="cus_reused",
                    price_source_id="price_1",
                ),
            ],
        )
        earlier = await build_connected_migration(save_fixture, organization)
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="shared@example.com",
            stripe_customer_id="cus_reused",
        )
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=earlier,
                organization=organization,
                type=MerchantMigrationRecordType.customer,
                status=MerchantMigrationRecordStatus.imported,
                source_id="cus_reused",
                target_id=customer.id,
                canonical=serialize(
                    CanonicalCustomer(
                        source_id="cus_reused",
                        email="shared@example.com",
                        name="Reused",
                        country="US",
                    )
                ),
            )
        )

        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )

        assert items[0].status == PrecheckRecordStatus.importable
        customer_items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.customers,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )
        assert len(customer_items) == 1
        assert customer_items[0].source_id == "cus_current"
        assert customer_items[0].status == PrecheckRecordStatus.skipped
        assert customer_items[0].reason_code == "duplicate_customer_email"


def _importable_catalog() -> list[CanonicalRecord]:
    """An importable recurring product, a one-time product that's skipped, and
    a customer."""
    return [
        *_catalog(),
        CanonicalCustomer(
            source_id="cus_1",
            email="alice@example.com",
            name="Alice",
            country="US",
        ),
    ]


async def _staged_migration(
    mocker: MockerFixture,
    session: AsyncSession,
    save_fixture: SaveFixture,
    auth_subject: AuthSubject[User],
    organization: Organization,
    records: list[CanonicalRecord] | None = None,
) -> MerchantMigration:
    migration = await build_connected_migration(save_fixture, organization)
    mocker.patch(
        "polar.merchant_migration.service.StripeAdapter",
        return_value=_FakeAdapter(
            records if records is not None else _catalog_with_subscription()
        ),
    )
    await service.run_precheck(session, auth_subject, migration.id)
    return migration


def _catalog_with_subscription() -> list[CanonicalRecord]:
    """The importable catalog plus an active subscription on the Pro price."""
    return [
        *_importable_catalog(),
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


async def _imported_discounts(
    session: AsyncSession, organization: Organization
) -> list[Discount]:
    result = await session.execute(
        select(Discount).where(Discount.organization_id == organization.id)
    )
    return list(result.scalars().all())


async def _discount_product_names(
    session: AsyncSession, organization: Organization
) -> set[str]:
    result = await session.execute(
        select(Product.name)
        .join(DiscountProduct, DiscountProduct.product_id == Product.id)
        .join(Discount, Discount.id == DiscountProduct.discount_id)
        .where(Discount.organization_id == organization.id)
    )
    return set(result.scalars().all())


def _catalog_with_discounted_subscription(
    *, max_redemptions: int | None = None
) -> list[CanonicalRecord]:
    """Same catalog as `_catalog_with_subscription`, with a coupon on the sub."""
    return [
        *_importable_catalog(),
        canonical_discount(max_redemptions=max_redemptions),
        canonical_subscription(
            has_discount=True,
            discount_source_ids=["coupon_1"],
        ),
    ]


def _multi_currency_catalog() -> list[CanonicalRecord]:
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
                    currency="eur",
                    amount=900,
                    pricing_scheme=CanonicalPricingScheme.fixed,
                ),
                CanonicalPrice(
                    source_id="price_1",
                    currency="usd",
                    amount=1000,
                    pricing_scheme=CanonicalPricingScheme.fixed,
                ),
            ],
        ),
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


async def _products(session: AsyncSession, organization: Organization) -> list[Product]:
    result = await session.execute(
        select(Product)
        .where(Product.organization_id == organization.id)
        .options(selectinload(Product.prices))
    )
    return list(result.scalars().unique().all())


async def _import_catalog(
    session: AsyncSession,
    auth_subject: AuthSubject[User],
    migration_id: UUID,
    **kwargs: Any,
) -> MerchantMigrationImportReport:
    await service.import_catalog(session, auth_subject, migration_id, **kwargs)
    for _ in range(30):
        report = await service.execute_import(session, migration_id)
        if report is not None:
            return report
    raise AssertionError("catalog import did not finish")


def _catalog_with_past_buyer() -> list[CanonicalRecord]:
    """The subscription catalog plus a customer who never subscribed."""
    return [
        *_catalog_with_subscription(),
        CanonicalCustomer(
            source_id="cus_2",
            email="bob@example.com",
            name="Bob",
            country="US",
        ),
    ]


async def _import_everything(
    session: AsyncSession, auth_subject: AuthSubject[User], migration_id: UUID
) -> None:
    await service.update(
        session,
        auth_subject,
        migration_id,
        MerchantMigrationUpdate(import_scope=MerchantMigrationImportScope.everything),
    )


@pytest.mark.anyio
class TestUpdate:
    @pytest.mark.auth
    async def test_sets_the_import_scope(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )

        await _import_everything(session, auth_subject, migration.id)

        assert migration.import_scope == MerchantMigrationImportScope.everything

    @pytest.mark.auth
    async def test_locked_once_the_catalog_import_is_behind(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        migration.step = MerchantMigrationStep.copy_cards
        await save_fixture(migration)

        with pytest.raises(ImportScopeLocked):
            await _import_everything(session, auth_subject, migration.id)


@pytest.mark.anyio
class TestImportCatalog:
    @pytest.mark.auth
    async def test_imports_everything(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=_catalog_with_past_buyer(),
        )
        await _import_everything(session, auth_subject, migration.id)

        report = await _import_catalog(session, auth_subject, migration.id)

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.products].imported == 2
        assert results[PrecheckEntity.customers].imported == 2
        products = {
            product.name: product for product in await _products(session, organization)
        }
        assert products["Legacy"].recurring_interval is None
        assert products["Pro"].recurring_interval == "month"

    @pytest.mark.auth
    async def test_imports_only_subscription_dependencies_by_default(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=_catalog_with_past_buyer(),
        )

        report = await _import_catalog(session, auth_subject, migration.id)

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.products].imported == 1
        assert results[PrecheckEntity.customers].imported == 1

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("payment_method", "expected_country"),
        [
            (
                CanonicalPaymentMethod(
                    source_id="pm_1",
                    type=CanonicalPaymentMethodType.card,
                    billing_country="DE",
                    card_country="US",
                ),
                "DE",
            ),
            (None, None),
        ],
    )
    async def test_missing_billing_country_does_not_block_import(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        payment_method: CanonicalPaymentMethod | None,
        expected_country: str | None,
    ) -> None:
        records = _catalog_with_subscription()
        customer = next(
            record for record in records if isinstance(record, CanonicalCustomer)
        )
        customer.country = None
        subscription = next(
            record for record in records if isinstance(record, CanonicalSubscription)
        )
        subscription.payment_method = payment_method
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=records,
        )

        report = await _import_catalog(session, auth_subject, migration.id)

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.customers].imported == 1
        imported = await CustomerRepository.from_session(
            session
        ).get_by_email_and_organization("alice@example.com", organization.id)
        assert imported is not None
        if expected_country is None:
            assert imported.billing_address is None
        else:
            assert imported.billing_address is not None
            assert imported.billing_address.country == expected_country

    @pytest.mark.auth
    async def test_imports_catalog_and_advances_step(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )

        report = await _import_catalog(session, auth_subject, migration.id)

        assert report.step == MerchantMigrationStep.create_catalog
        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.products].imported == 1
        assert results[PrecheckEntity.products].skipped == 0
        assert results[PrecheckEntity.customers].imported == 1
        assert results[PrecheckEntity.customers].skipped == 0

        products = await _products(session, organization)
        assert len(products) == 1
        product = products[0]
        assert product.name == "Pro"
        assert product.recurring_interval == "month"
        assert len(product.prices) == 1
        price = product.prices[0]
        assert isinstance(price, ProductPriceFixed)
        assert price.price_amount == 1000
        assert price.price_currency == "usd"

        customer_repository = CustomerRepository.from_session(session)
        customer = await customer_repository.get_by_email_and_organization(
            "alice@example.com", organization.id
        )
        assert customer is not None
        assert customer.stripe_customer_id is None
        assert customer.billing_address is not None
        assert customer.billing_address.country == "US"
        assert customer.tax_id is None

        migration_repository = MerchantMigrationRepository.from_session(session)
        updated = await migration_repository.get_by_id(migration.id)
        assert updated is not None
        assert updated.step == MerchantMigrationStep.create_catalog

    @pytest.mark.auth
    async def test_copies_tax_id_onto_polar_customer(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        records: list[CanonicalRecord] = [
            *_catalog(),
            CanonicalCustomer(
                source_id="cus_1",
                email="alice@example.com",
                name="Alice",
                country="FR",
                tax_id=("FR61954506077", TaxIDFormat.eu_vat),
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
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=records,
        )

        await _import_catalog(session, auth_subject, migration.id)

        customer_repository = CustomerRepository.from_session(session)
        customer = await customer_repository.get_by_email_and_organization(
            "alice@example.com", organization.id
        )
        assert customer is not None
        assert customer.tax_id == ("FR61954506077", TaxIDFormat.eu_vat)

    @pytest.mark.auth
    async def test_imports_archived_catalog_product_as_subscription_dependency(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        records: list[CanonicalRecord] = [
            *_importable_catalog(),
            CanonicalProduct(
                source_id="prod_archived:month:1",
                product_source_id="prod_archived",
                name="Legacy",
                recurring_interval="month",
                recurring_interval_count=1,
                prices=[
                    CanonicalPrice(
                        source_id="price_archived",
                        currency="usd",
                        amount=500,
                        pricing_scheme=CanonicalPricingScheme.fixed,
                    )
                ],
                archived=True,
            ),
            CanonicalSubscription(
                source_id="sub_live",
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
            CanonicalSubscription(
                source_id="sub_legacy",
                customer_source_id="cus_1",
                price_source_id="price_archived",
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
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=records,
        )

        report = await _import_catalog(session, auth_subject, migration.id)

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.products].imported == 2
        products = await _products(session, organization)
        by_amount = {
            price.price_amount: product
            for product in products
            for price in product.prices
            if isinstance(price, ProductPriceFixed)
        }
        assert set(by_amount) == {1000, 500}
        assert by_amount[1000].is_archived is False
        assert by_amount[500].is_archived is True

        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )
        by_source = {item.source_id: item for item in items}
        assert set(by_source) == {"sub_live", "sub_legacy"}
        assert by_source["sub_live"].status == PrecheckRecordStatus.importable
        assert by_source["sub_live"].dependencies_imported is True
        assert by_source["sub_legacy"].status == PrecheckRecordStatus.importable
        assert by_source["sub_legacy"].dependencies_imported is True

    @pytest.mark.auth
    async def test_price_from_an_older_store_currency_imports_archived_in_it(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        records: list[CanonicalRecord] = [
            CanonicalProduct(
                source_id="variant_1",
                product_source_id="variant_1",
                name="Standard Monthly",
                recurring_interval="month",
                recurring_interval_count=1,
                prices=[
                    CanonicalPrice(
                        source_id="price_old",
                        currency="usd",
                        amount=30000,
                        pricing_scheme=CanonicalPricingScheme.fixed,
                        active=False,
                    ),
                    CanonicalPrice(
                        source_id="price_new",
                        currency="usd",
                        amount=500,
                        pricing_scheme=CanonicalPricingScheme.fixed,
                        is_default=True,
                    ),
                    CanonicalPrice(
                        source_id="price_old",
                        currency="php",
                        amount=30000,
                        pricing_scheme=CanonicalPricingScheme.fixed,
                        active=False,
                    ),
                ],
            ),
            CanonicalCustomer(
                source_id="cus_1", email="alice@example.com", name="Alice", country="PH"
            ),
            CanonicalSubscription(
                source_id="sub_php",
                customer_source_id="cus_1",
                price_source_id="price_old",
                status=CanonicalSubscriptionStatus.active,
                collection_method=CanonicalCollectionMethod.charge_automatically,
                current_period_start=None,
                current_period_end=None,
                trialing=False,
                paused_collection=False,
                line_item_count=1,
                quantity=1,
                payment_method=None,
                currency="php",
            ),
        ]
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=records,
        )

        await _import_catalog(session, auth_subject, migration.id)

        [product] = (
            (
                await session.execute(
                    select(Product)
                    .where(Product.organization_id == organization.id)
                    .options(selectinload(Product.all_prices))
                )
            )
            .scalars()
            .all()
        )
        assert product.is_archived is False
        assert {
            (price.price_currency, price.price_amount, price.is_archived)
            for price in product.all_prices
            if isinstance(price, ProductPriceFixed)
        } == {("usd", 500, False), ("usd", 30000, True), ("php", 30000, True)}
        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )
        [item] = items
        assert item.status == PrecheckRecordStatus.importable
        assert (item.amount, item.currency) == (30000, "php")
        assert item.dependencies_imported is True

    @pytest.mark.auth
    async def test_skipped_row_sharing_a_price_does_not_hold_back_the_pending_one(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        archived = CanonicalProduct(
            source_id="prod_1:month:1:archived",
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
            archived=True,
        )
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=[*_catalog_with_subscription(), archived],
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        sibling = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.product,
            source_id=archived.source_id,
        )
        assert sibling is not None
        sibling.status = MerchantMigrationRecordStatus.skipped
        sibling.created_at = utc_now() + timedelta(hours=1)
        await save_fixture(sibling)

        await _import_catalog(session, auth_subject, migration.id)

        [polar_product] = await _products(session, organization)
        record = await record_repository.get_imported_product_dependency(
            organization.id, "price_1"
        )
        assert record is not None
        assert record.source_id == "prod_1:month:1"
        assert record.target_id == polar_product.id

    @pytest.mark.auth
    async def test_a_price_added_after_an_earlier_import_joins_its_product(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        earlier = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        await _import_catalog(session, auth_subject, earlier.id)
        records = _catalog_with_subscription()
        product = next(
            record for record in records if isinstance(record, CanonicalProduct)
        )
        product.prices = [
            replace(product.prices[0], active=False),
            CanonicalPrice(
                source_id="price_downgrade",
                currency="usd",
                amount=700,
                pricing_scheme=CanonicalPricingScheme.fixed,
                is_default=True,
            ),
        ]
        subscription = next(
            record for record in records if isinstance(record, CanonicalSubscription)
        )
        subscription.price_source_id = "price_downgrade"
        later = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization, records
        )

        items, _ = await service.list_records(
            session,
            auth_subject,
            later.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )
        [item] = items
        assert item.status == PrecheckRecordStatus.importable
        assert (item.amount, item.currency) == (700, "usd")
        assert item.dependencies_imported is True

        await _import_catalog(session, auth_subject, later.id)

        [polar_product] = await _products(session, organization)
        record = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_imported_product_dependency(organization.id, "price_downgrade", "usd")
        assert record is not None
        assert record.source_id == "prod_1:month:1"
        assert record.target_id == polar_product.id

    @pytest.mark.auth
    async def test_older_currency_copy_on_an_imported_product_joins_it(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        def standard_monthly(*prices: CanonicalPrice) -> CanonicalProduct:
            return CanonicalProduct(
                source_id="variant_1",
                product_source_id="variant_1",
                name="Standard Monthly",
                recurring_interval="month",
                recurring_interval_count=1,
                prices=list(prices),
            )

        old_usd = CanonicalPrice(
            source_id="price_old",
            currency="usd",
            amount=30000,
            pricing_scheme=CanonicalPricingScheme.fixed,
            active=False,
        )
        new_usd = CanonicalPrice(
            source_id="price_new",
            currency="usd",
            amount=500,
            pricing_scheme=CanonicalPricingScheme.fixed,
            is_default=True,
        )
        customer = CanonicalCustomer(
            source_id="cus_1", email="alice@example.com", name="Alice", country="PH"
        )
        subscription = CanonicalSubscription(
            source_id="sub_php",
            customer_source_id="cus_1",
            price_source_id="price_old",
            status=CanonicalSubscriptionStatus.active,
            collection_method=CanonicalCollectionMethod.charge_automatically,
            current_period_start=None,
            current_period_end=None,
            trialing=False,
            paused_collection=False,
            line_item_count=1,
            quantity=1,
            payment_method=None,
            currency="php",
        )
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=[
                standard_monthly(old_usd, new_usd),
                customer,
                replace(subscription, currency="usd"),
            ],
        )
        await _import_catalog(session, auth_subject, migration.id)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(
                [
                    standard_monthly(
                        old_usd, new_usd, replace(old_usd, currency="php")
                    ),
                    customer,
                    subscription,
                ]
            ),
        )
        await service.run_precheck(session, auth_subject, migration.id)

        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )
        [item] = items
        assert item.status == PrecheckRecordStatus.importable
        assert (item.amount, item.currency) == (30000, "php")

        await _import_catalog(session, auth_subject, migration.id)

        [polar_product] = await _products(session, organization)
        record = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_imported_product_dependency(organization.id, "price_old", "php")
        assert record is not None
        assert record.source_id == "variant_1"
        assert record.target_id == polar_product.id

    @pytest.mark.auth
    async def test_reprecheck_after_archiving_a_price_keeps_one_product(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        await _import_catalog(session, auth_subject, migration.id)
        archived = CanonicalProduct(
            source_id="prod_1:month:1:archived",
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
            archived=True,
        )
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(
                [
                    archived,
                    *_catalog_with_subscription()[1:],
                    canonical_discount(product_source_ids=["prod_1"]),
                ]
            ),
        )
        await service.run_precheck(session, auth_subject, migration.id)

        await _import_catalog(session, auth_subject, migration.id)

        [polar_product] = await _products(session, organization)
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        record = await record_repository.get_imported_product_dependency(
            organization.id, "price_1"
        )
        assert record is not None
        assert record.target_id == polar_product.id
        coupon = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.discount,
            source_id="coupon_1",
        )
        assert coupon is not None
        assert coupon.status == MerchantMigrationRecordStatus.imported
        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )
        [subscription] = items
        assert subscription.status == PrecheckRecordStatus.importable
        assert subscription.dependencies_imported is True

    @pytest.mark.auth
    async def test_rejects_while_precheck_is_running(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running,
            last_progress_at=utc_now(),
        )
        await save_fixture(migration)

        with pytest.raises(MigrationOperationInProgress):
            await service.import_catalog(session, auth_subject, migration.id)

    @pytest.mark.auth
    async def test_blocked_organization_cannot_import(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        organization.status = OrganizationStatus.CREATED
        await save_fixture(organization)

        with pytest.raises(CatalogImportBlocked):
            await service.import_catalog(session, auth_subject, migration.id)

        assert await _products(session, organization) == []

    @pytest.mark.auth
    async def test_blocked_source_account_cannot_import(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # Migrations created before the source account grew a blocker, or before
        # `create` started rejecting them, still have to be caught here.
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter",
            return_value=_FakeAdapter(
                source_account=CanonicalAccount(
                    country="IN", has_connected_accounts=False
                )
            ),
        )

        with pytest.raises(CatalogImportBlocked) as exc_info:
            await service.import_catalog(session, auth_subject, migration.id)

        assert exc_info.value.blockers == ["india_account"]
        assert await _products(session, organization) == []

    @pytest.mark.auth
    async def test_settled_records_are_not_reimported(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        records = await record_repository.list_by_migration(migration.id)
        for record in records:
            if record.type == MerchantMigrationRecordType.product:
                await record_repository.update(
                    record,
                    update_dict={"status": MerchantMigrationRecordStatus.skipped},
                )

        report = await _import_catalog(session, auth_subject, migration.id)

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.products].imported == 0
        assert await _products(session, organization) == []

    @pytest.mark.auth
    async def test_continues_subscriptions_an_earlier_migration_prepared(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        earlier = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        await _import_catalog(session, auth_subject, earlier.id)
        later = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        summary = await service.summarize_records(session, auth_subject, later.id)
        subscriptions = next(
            entity
            for entity in summary.entities
            if entity.entity == PrecheckEntity.subscriptions
        )
        assert subscriptions.selectable == 0
        assert subscriptions.ready == 1

        report = await _import_catalog(session, auth_subject, later.id, record_ids=[])

        assert report.step == MerchantMigrationStep.create_catalog
        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.products].imported == 0
        assert results[PrecheckEntity.customers].imported == 0
        assert len(await _products(session, organization)) == 1
        subscription = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.subscription,
            source_id="sub_1",
        )
        assert subscription is not None
        assert subscription.merchant_migration_id == later.id
        assert subscription.status == MerchantMigrationRecordStatus.pending
        after = {
            entity.entity: entity
            for entity in (
                await service.summarize_records(session, auth_subject, later.id)
            ).entities
        }
        assert after[PrecheckEntity.customers].imported == 0
        assert after[PrecheckEntity.products].imported == 0
        assert after[PrecheckEntity.subscriptions].ready == 1

    @pytest.mark.auth
    async def test_imports_a_product_with_a_name_over_the_polar_limit(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        records = _catalog_with_subscription()
        product = next(
            record for record in records if isinstance(record, CanonicalProduct)
        )
        product.name = "Live Workshop Ticket " * 5
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=records,
        )

        report = await _import_catalog(session, auth_subject, migration.id)

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.products].imported == 1
        products = await _products(session, organization)
        assert [p.name for p in products] == [
            ("Live Workshop Ticket " * 5)[:PRODUCT_NAME_MAX_LENGTH].rstrip()
        ]

    @pytest.mark.auth
    async def test_import_does_not_notify_for_each_product(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        notify_created = mocker.spy(product_service, "notify_created")

        await _import_catalog(session, auth_subject, migration.id)

        notify_created.assert_not_called()

    @pytest.mark.auth
    async def test_empty_selection_imports_nothing_and_advances(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=_catalog_with_discounted_subscription(),
        )

        report = await _import_catalog(
            session, auth_subject, migration.id, record_ids=[]
        )

        assert report.step == MerchantMigrationStep.create_catalog
        assert await _imported_discounts(session, organization) == []
        assert await _products(session, organization) == []

    @pytest.mark.auth
    async def test_no_selection_without_subscriptions_imports_discounts(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=[*_importable_catalog(), canonical_discount()],
        )

        report = await _import_catalog(session, auth_subject, migration.id)

        assert report.step == MerchantMigrationStep.create_catalog
        assert [
            discount.code
            for discount in await _imported_discounts(session, organization)
        ] == ["LAUNCH"]
        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.customers].imported == 0
        assert await _products(session, organization) == []

    @pytest.mark.auth
    async def test_imports_discounts_without_notify(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=_catalog_with_discounted_subscription(),
        )
        send_webhook = mocker.spy(discount_service, "_send_webhook")

        report = await _import_catalog(session, auth_subject, migration.id)

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.discounts].imported == 1
        send_webhook.assert_not_called()

        discounts = await _imported_discounts(session, organization)
        assert len(discounts) == 1
        assert discounts[0].name == "Launch"
        assert discounts[0].code == "LAUNCH"
        assert discounts[0].user_metadata["stripe_coupon_id"] == "coupon_1"

        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )
        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].dependencies_imported is True

    @pytest.mark.auth
    async def test_exhausted_discount_keeps_its_code_and_terms_at_its_limit(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=[
                *_importable_catalog(),
                canonical_discount(
                    code="MIGRATIONS",
                    duration=CanonicalDiscountDuration.repeating,
                    duration_in_months=6,
                    max_redemptions=0,
                ),
            ],
        )

        await _import_catalog(session, auth_subject, migration.id)

        discounts = await _imported_discounts(session, organization)
        assert len(discounts) == 1
        discount = discounts[0]
        assert discount.code == "MIGRATIONS"
        assert discount.max_redemptions == 0
        assert discount.ends_at is None
        assert discount.duration == DiscountDuration.repeating
        assert discount.duration_in_months == 6
        assert not await discount_service.is_redeemable_discount(session, discount)

    @pytest.mark.auth
    async def test_product_restricted_discount_skips_when_products_were_not_imported(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=[
                *_importable_catalog(),
                canonical_discount(product_source_ids=["prod_1"]),
                canonical_subscription(
                    has_discount=True,
                    discount_source_ids=["coupon_1"],
                ),
            ],
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        for record in await record_repository.list_by_migration(migration.id):
            if record.type == MerchantMigrationRecordType.product:
                await record_repository.update(
                    record,
                    update_dict={"status": MerchantMigrationRecordStatus.skipped},
                )

        report = await _import_catalog(session, auth_subject, migration.id)

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.discounts].imported == 0
        assert results[PrecheckEntity.discounts].skipped == 1
        discount_record = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.discount,
            source_id="coupon_1",
        )
        assert discount_record is not None
        assert discount_record.status == MerchantMigrationRecordStatus.skipped
        assert discount_record.error is not None
        assert "weren't imported" in discount_record.error

        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )
        assert items[0].dependencies_imported is False

    @pytest.mark.auth
    async def test_subscription_waits_for_kept_coupon_not_a_later_imported_one(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=[
                *_importable_catalog(),
                canonical_discount(source_id="coupon_kept", name="Kept", code="KEPT"),
                canonical_discount(
                    source_id="coupon_other", name="Other", code="OTHER"
                ),
                canonical_subscription(
                    has_discount=True,
                    discount_source_ids=["coupon_kept", "coupon_other"],
                ),
            ],
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        await _import_catalog(session, auth_subject, migration.id)

        kept = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.discount,
            source_id="coupon_kept",
        )
        assert kept is not None
        await record_repository.update(
            kept,
            update_dict={
                "status": MerchantMigrationRecordStatus.pending,
                "target_id": None,
            },
        )
        other = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.discount,
            source_id="coupon_other",
        )
        assert other is not None
        assert other.status == MerchantMigrationRecordStatus.imported

        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )
        assert items[0].dependencies_imported is False

    @pytest.mark.auth
    async def test_listing_reflects_import_status_after_import(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        await _import_catalog(session, auth_subject, migration.id)

        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.products,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )
        by_source = {item.source_id: item for item in items}
        # Only subscription dependencies are settled by import.
        assert by_source["prod_1"].import_status == (
            MerchantMigrationRecordStatus.imported
        )
        assert (
            by_source["prod_2"].import_status == MerchantMigrationRecordStatus.pending
        )

    @pytest.mark.auth
    async def test_listing_filters_on_import_status(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        await _import_catalog(session, auth_subject, migration.id)

        items, count = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.products,
            status=None,
            import_status=MerchantMigrationRecordStatus.imported,
            pagination=PaginationParams(page=1, limit=20),
        )

        assert count == 1
        assert [item.source_id for item in items] == ["prod_1"]

        items, count = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.products,
            status=None,
            exclude_import_status=MerchantMigrationRecordStatus.imported,
            pagination=PaginationParams(page=1, limit=20),
        )

        assert count == 1
        assert [item.source_id for item in items] == ["prod_2"]

    @pytest.mark.auth
    async def test_imports_subscription_dependencies_without_creating_subscription(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=_catalog_with_subscription(),
        )

        report = await _import_catalog(session, auth_subject, migration.id)

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.products].imported == 1
        assert results[PrecheckEntity.customers].imported == 1
        assert results[PrecheckEntity.subscriptions].imported == 0
        assert results[PrecheckEntity.subscriptions].skipped == 0

        result = await session.execute(
            select(Subscription).where(Subscription.organization_id == organization.id)
        )
        assert result.scalars().all() == []

        record_repository = MerchantMigrationRecordRepository.from_session(session)
        subscription_record = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.subscription,
            source_id="sub_1",
        )
        assert subscription_record is not None
        assert subscription_record.status == MerchantMigrationRecordStatus.pending
        assert subscription_record.target_id is None
        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )
        assert len(items) == 1
        assert items[0].dependencies_imported is True
        ready_items, ready_count = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=PrecheckRecordStatus.importable,
            import_status=MerchantMigrationRecordStatus.pending,
            dependencies_imported=True,
            pagination=PaginationParams(page=1, limit=20),
        )
        assert ready_count == 1
        assert ready_items[0].source_id == "sub_1"
        summary = await service.summarize_records(session, auth_subject, migration.id)
        subscriptions = next(
            entry
            for entry in summary.entities
            if entry.entity == PrecheckEntity.subscriptions
        )
        assert subscriptions.selectable == 0
        assert subscriptions.ready == 1

    @pytest.mark.auth
    async def test_excluded_subscription_leaves_its_dependencies_pending(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=_catalog_with_subscription(),
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        subscription_record = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.subscription,
            source_id="sub_1",
        )
        assert subscription_record is not None

        report = await _import_catalog(
            session,
            auth_subject,
            migration.id,
            exclude_record_ids=[subscription_record.id],
        )

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.products].imported == 0
        assert results[PrecheckEntity.customers].imported == 0
        assert results[PrecheckEntity.subscriptions].imported == 0
        assert results[PrecheckEntity.subscriptions].skipped == 0
        product_record = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.product,
            source_id="prod_1:month:1",
        )
        customer_record = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.customer,
            source_id="cus_1",
        )
        assert product_record is not None
        assert customer_record is not None
        assert product_record.status == MerchantMigrationRecordStatus.pending
        assert customer_record.status == MerchantMigrationRecordStatus.pending
        assert subscription_record.status == MerchantMigrationRecordStatus.pending
        assert subscription_record.target_id is None

    @pytest.mark.auth
    async def test_multiple_subscriptions_prepare_shared_dependencies_once(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        catalog = _catalog_with_subscription()
        catalog.append(
            CanonicalSubscription(
                source_id="sub_2",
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
            )
        )
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization, records=catalog
        )

        report = await _import_catalog(session, auth_subject, migration.id)

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.products].imported == 1
        assert results[PrecheckEntity.customers].imported == 1
        assert results[PrecheckEntity.subscriptions].imported == 0
        assert results[PrecheckEntity.subscriptions].skipped == 0
        result = await session.execute(
            select(Subscription).where(Subscription.organization_id == organization.id)
        )
        assert result.scalars().all() == []
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        records = await record_repository.list_by_migration(migration.id)
        subscription_records = [
            record
            for record in records
            if record.type == MerchantMigrationRecordType.subscription
        ]
        assert len(subscription_records) == 2
        assert all(
            record.status == MerchantMigrationRecordStatus.pending
            and record.target_id is None
            for record in subscription_records
        )

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("subscribed", "reason_code"),
        [
            (False, "customer_stripe_id_conflict"),
            (True, "customer_subscribed_on_polar"),
        ],
    )
    async def test_customer_skipped_on_stripe_id_conflict(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
        subscribed: bool,
        reason_code: str,
    ) -> None:
        # An existing Polar customer whose own Stripe id still holds a saved card
        # or bills a subscription can't be moved onto the source id, or those
        # would stop charging.
        polar_customer = await customer_service.create_for_organization(
            session,
            organization,
            email="alice@example.com",
            name="Alice",
            billing_address=None,
            stripe_customer_id="cus_existing",
        )
        if subscribed:
            await create_subscription(
                save_fixture,
                product=product,
                customer=polar_customer,
                status=SubscriptionStatus.active,
            )
        else:
            await create_payment_method(save_fixture, polar_customer)
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )

        report = await _import_catalog(session, auth_subject, migration.id)

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.customers].imported == 0
        assert results[PrecheckEntity.customers].skipped == 1
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        customer_record = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.customer,
            source_id="cus_1",
        )
        assert customer_record is not None
        assert customer_record.status == MerchantMigrationRecordStatus.skipped
        assert customer_record.error is not None

        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )
        assert items[0].reason_code == reason_code
        assert items[0].conflicting_customer_id == polar_customer.id
        assert items[0].reason_level == PrecheckReasonLevel.action_required

    @pytest.mark.auth
    async def test_customer_imported_when_own_stripe_id_unused(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        polar_customer = await create_customer(
            save_fixture,
            organization=organization,
            email="alice@example.com",
            stripe_customer_id="cus_existing",
        )
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )

        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )
        assert items[0].status == PrecheckRecordStatus.importable

        report = await _import_catalog(session, auth_subject, migration.id)

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.customers].imported == 1
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        customer_record = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.customer,
            source_id="cus_1",
        )
        assert customer_record is not None
        assert customer_record.target_id == polar_customer.id
        assert polar_customer.stripe_customer_id == "cus_existing"

    @pytest.mark.auth
    async def test_rerunning_precheck_does_not_regress_step(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        await _import_catalog(session, auth_subject, migration.id)

        # Re-running precheck after import must not push the step back to pre_check.
        await service.run_precheck(session, auth_subject, migration.id)

        migration_repository = MerchantMigrationRepository.from_session(session)
        updated = await migration_repository.get_by_id(migration.id)
        assert updated is not None
        assert updated.step == MerchantMigrationStep.create_catalog

    @pytest.mark.auth
    async def test_marks_records_in_the_ledger(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )

        await _import_catalog(session, auth_subject, migration.id)

        record_repository = MerchantMigrationRecordRepository.from_session(session)
        imported = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.product,
            source_id="prod_1:month:1",
        )
        assert imported is not None
        assert imported.status == MerchantMigrationRecordStatus.imported
        assert imported.target_id is not None

        unrelated = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.product,
            source_id="prod_2:one_time",
        )
        assert unrelated is not None
        assert unrelated.status == MerchantMigrationRecordStatus.pending
        assert unrelated.error is None
        assert unrelated.target_id is None

    @pytest.mark.auth
    async def test_reuses_existing_customer_by_email(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        existing = Customer(
            email="alice@example.com",
            name="Existing Alice",
            organization=organization,
        )
        await save_fixture(existing)

        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        await _import_catalog(session, auth_subject, migration.id)

        customer_repository = CustomerRepository.from_session(session)
        matches = await session.execute(
            select(Customer).where(
                Customer.organization_id == organization.id,
                Customer.email == "alice@example.com",
            )
        )
        customers = list(matches.scalars().all())
        assert len(customers) == 1
        reused = customers[0]
        assert reused.id == existing.id
        assert reused.stripe_customer_id is None

    @pytest.mark.auth
    async def test_is_idempotent_on_rerun(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )

        first = await _import_catalog(session, auth_subject, migration.id)
        second = await _import_catalog(session, auth_subject, migration.id)

        # the second run reports the same counts but creates nothing new
        assert second.results == first.results
        assert len(await _products(session, organization)) == 1
        matches = await session.execute(
            select(Customer).where(
                Customer.organization_id == organization.id,
                Customer.email == "alice@example.com",
            )
        )
        assert len(list(matches.scalars().all())) == 1

    @pytest.mark.auth
    async def test_product_and_customer_ids_do_not_select_dependencies(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        product_record = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.product,
            source_id="prod_1:month:1",
        )
        assert product_record is not None

        report = await _import_catalog(
            session, auth_subject, migration.id, record_ids=[product_record.id]
        )

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.products].imported == 0
        assert results[PrecheckEntity.customers].imported == 0

        assert await _products(session, organization) == []
        customer_record = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.customer,
            source_id="cus_1",
        )
        assert customer_record is not None
        assert customer_record.status == MerchantMigrationRecordStatus.pending

    @pytest.mark.auth
    async def test_import_then_cutover_creates_and_activates_subscription(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        catalog = [*_importable_catalog(), canonical_subscription()]
        adapter = _FakeAdapter(catalog)
        mocker.patch(
            "polar.merchant_migration.service.StripeAdapter", return_value=adapter
        )
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        migration = await build_connected_migration(save_fixture, organization)
        await service.run_precheck(session, auth_subject, migration.id)
        await _import_catalog(session, auth_subject, migration.id)

        result = await session.execute(
            select(Subscription).where(Subscription.organization_id == organization.id)
        )
        assert result.scalars().unique().all() == []

        record_repository = MerchantMigrationRecordRepository.from_session(session)
        record = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.subscription,
            source_id="sub_1",
        )
        assert record is not None
        assert record.status == MerchantMigrationRecordStatus.pending

        outcome = await SubscriptionCutover(session, migration, adapter).run(record)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert adapter.stopped == ["sub_1"]
        switched = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.subscription,
            source_id="sub_1",
        )
        assert switched is not None
        assert switched.status == MerchantMigrationRecordStatus.imported
        assert switched.target_id is not None
        subscription = await SubscriptionRepository.from_session(session).get_by_id(
            switched.target_id
        )
        assert subscription is not None
        assert subscription.status == SubscriptionStatus.active
        assert subscription.user_metadata["provider"] == "stripe"
        assert subscription.user_metadata["provider_subscription_id"] == "sub_1"

    @pytest.mark.auth
    async def test_excluded_product_id_is_ignored_when_subscriptions_exist(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=_catalog_with_subscription(),
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        product_record = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.product,
            source_id="prod_1:month:1",
        )
        assert product_record is not None

        report = await _import_catalog(
            session,
            auth_subject,
            migration.id,
            exclude_record_ids=[product_record.id],
        )

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.products].imported == 1
        assert results[PrecheckEntity.customers].imported == 1
        assert results[PrecheckEntity.subscriptions].imported == 0
        assert product_record.status == MerchantMigrationRecordStatus.imported

    @pytest.mark.auth
    async def test_catalog_without_subscriptions_imports_nothing(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=_importable_catalog(),
        )
        report = await _import_catalog(session, auth_subject, migration.id)

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.products].imported == 0
        assert results[PrecheckEntity.customers].imported == 0
        assert await _products(session, organization) == []

    @pytest.mark.auth
    async def test_requires_precheck_first(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)

        with pytest.raises(CatalogImportNotReady):
            await service.import_catalog(session, auth_subject, migration.id)

    @pytest.mark.auth
    async def test_import_resumes_after_a_partial_batch(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        mocker.patch("polar.merchant_migration.importer.IMPORT_BATCH_SIZE", 1)
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")
        await service.import_catalog(session, auth_subject, migration.id)
        enqueue.reset_mock()
        import_next_batch = CatalogImporter.import_next_batch

        with time_machine.travel(utc_now(), tick=False) as frozen_time:

            async def slow_batch(
                importer: CatalogImporter,
            ) -> MerchantMigrationImportReport | None:
                report = await import_next_batch(importer)
                frozen_time.shift(timedelta(minutes=9))
                return report

            slow = mocker.patch.object(
                CatalogImporter,
                "import_next_batch",
                autospec=True,
                side_effect=slow_batch,
            )
            assert await service.execute_import(session, migration.id) is None
            batch_finished_at = utc_now()
        mocker.stop(slow)

        assert migration.operation is not None
        assert migration.operation.is_active
        assert migration.operation.last_progress_at == batch_finished_at
        assert len(await _products(session, organization)) == 1
        enqueue.assert_called_once_with(
            "merchant_migration.import_catalog", merchant_migration_id=migration.id
        )

        assert await service.execute_import(session, migration.id) is None
        report = await service.execute_import(session, migration.id)

        assert report is not None
        await session.refresh(migration)
        assert migration.step == MerchantMigrationStep.create_catalog
        assert migration.operation is not None
        assert migration.operation.status == MerchantMigrationOperationStatus.done
        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.products].imported == 1
        assert results[PrecheckEntity.customers].imported == 1

    @pytest.mark.auth
    async def test_import_failure_stays_on_review_and_keeps_nothing(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        mocker.patch(
            "polar.merchant_migration.importer.product_service.create",
            side_effect=MerchantMigrationError("alice@example.com"),
        )
        await service.import_catalog(session, auth_subject, migration.id)

        assert await service.execute_import(session, migration.id) is None

        assert migration.step == MerchantMigrationStep.pre_check
        assert migration.operation is not None
        assert migration.operation.status == MerchantMigrationOperationStatus.failed
        assert migration.operation.error == (
            "We couldn't prepare these subscriptions. Please try again."
        )
        assert await _products(session, organization) == []

    @pytest.mark.auth
    async def test_unexpected_import_error_retries_then_fails_on_the_last_retry(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        current_message: dramatiq.Message[Any],
    ) -> None:
        max_retries = (
            dramatiq.get_broker()
            .get_actor("merchant_migration.import_catalog")
            .options["max_retries"]
        )
        assert max_retries == 3
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        mocker.patch(
            "polar.merchant_migration.importer.product_service.create",
            side_effect=RuntimeError("boom"),
        )
        await service.import_catalog(session, auth_subject, migration.id)

        current_message.options.update(retries=max_retries - 1, max_retries=max_retries)
        with pytest.raises(RuntimeError):
            await service.execute_import(session, migration.id)
        await session.refresh(migration)
        assert migration.operation is not None
        assert migration.operation.is_active
        assert await _products(session, organization) == []

        current_message.options["retries"] = max_retries
        assert await service.execute_import(session, migration.id) is None
        await session.refresh(migration)
        assert migration.operation is not None
        assert migration.operation.status == MerchantMigrationOperationStatus.failed
        assert await _products(session, organization) == []

    @pytest.mark.auth
    async def test_multi_currency_price_imports_every_currency(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        records = _multi_currency_catalog()
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=records,
        )

        report = await _import_catalog(session, auth_subject, migration.id)

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.products].imported == 1
        assert results[PrecheckEntity.subscriptions].imported == 0

        products = await _products(session, organization)
        assert len(products) == 1
        assert {
            (price.price_currency, price.price_amount)
            for price in products[0].prices
            if isinstance(price, ProductPriceFixed)
        } == {("eur", 900), ("usd", 1000)}

    @pytest.mark.auth
    async def test_extra_prices_in_one_currency_import_as_archived_prices(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        records: list[CanonicalRecord] = [
            CanonicalProduct(
                source_id="prod_1:month:1",
                product_source_id="prod_1",
                name="Pro",
                recurring_interval="month",
                recurring_interval_count=1,
                prices=[
                    CanonicalPrice(
                        source_id=source_id,
                        currency="usd",
                        amount=amount,
                        pricing_scheme=CanonicalPricingScheme.fixed,
                        is_default=source_id == "price_new",
                    )
                    for source_id, amount in [
                        ("price_old", 1000),
                        ("price_new", 1200),
                        ("price_same", 1200),
                    ]
                ],
            ),
            CanonicalCustomer(
                source_id="cus_1",
                email="alice@example.com",
                name="Alice",
                country="US",
            ),
            canonical_subscription(price_source_id="price_old"),
        ]
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization, records=records
        )

        report = await _import_catalog(session, auth_subject, migration.id)

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.products].imported == 1
        [product] = (
            (
                await session.execute(
                    select(Product)
                    .where(Product.organization_id == organization.id)
                    .options(selectinload(Product.all_prices))
                )
            )
            .scalars()
            .all()
        )
        assert {
            (price.price_amount, price.is_archived)
            for price in product.all_prices
            if isinstance(price, ProductPriceFixed)
        } == {(1200, False), (1000, True)}
        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )
        assert items[0].status == PrecheckRecordStatus.importable
        assert items[0].dependencies_imported is True

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("live_amount", "expected_prices", "product_archived", "product_note"),
        [
            (1200, {(1200, False), (1000, True)}, False, None),
            (None, {(1000, False)}, True, "product_not_sold_in_default_currency"),
        ],
    )
    async def test_inactive_prices_import_onto_their_product(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        live_amount: int | None,
        expected_prices: set[tuple[int, bool]],
        product_archived: bool,
        product_note: str | None,
    ) -> None:
        prices = [
            CanonicalPrice(
                source_id="price_old",
                currency="usd",
                amount=1000,
                pricing_scheme=CanonicalPricingScheme.fixed,
                active=False,
            )
        ]
        if live_amount is not None:
            prices.append(
                CanonicalPrice(
                    source_id="price_new",
                    currency="usd",
                    amount=live_amount,
                    pricing_scheme=CanonicalPricingScheme.fixed,
                )
            )
        records: list[CanonicalRecord] = [
            CanonicalProduct(
                source_id="prod_1:month:1",
                product_source_id="prod_1",
                name="Pro",
                recurring_interval="month",
                recurring_interval_count=1,
                prices=prices,
            ),
            CanonicalCustomer(
                source_id="cus_1",
                email="alice@example.com",
                name="Alice",
                country="US",
            ),
            canonical_subscription(price_source_id="price_old"),
        ]
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization, records=records
        )
        [product_item], _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.products,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )

        await _import_catalog(session, auth_subject, migration.id)

        assert product_item.reason_code == product_note
        [product] = (
            (
                await session.execute(
                    select(Product)
                    .where(Product.organization_id == organization.id)
                    .options(selectinload(Product.all_prices))
                )
            )
            .scalars()
            .all()
        )
        assert product.is_archived is product_archived
        assert {
            (price.price_amount, price.is_archived)
            for price in product.all_prices
            if isinstance(price, ProductPriceFixed)
        } == expected_prices
        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            pagination=PaginationParams(page=1, limit=20),
        )
        assert items[0].dependencies_imported is True

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("deleted_in_between", "in_a_new_migration", "expected"),
        [
            (False, False, {"Pro", "Team"}),
            (True, False, {"Pro"}),
            (False, True, {"Pro", "Team"}),
        ],
    )
    async def test_product_restricted_discount_follows_products_imported_later(
        self,
        deleted_in_between: bool,
        in_a_new_migration: bool,
        expected: set[str],
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        records: list[CanonicalRecord] = [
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
            ),
            CanonicalProduct(
                source_id="prod_2:month:1",
                product_source_id="prod_2",
                name="Team",
                recurring_interval="month",
                recurring_interval_count=1,
                prices=[
                    CanonicalPrice(
                        source_id="price_2",
                        currency="usd",
                        amount=2000,
                        pricing_scheme=CanonicalPricingScheme.fixed,
                    )
                ],
            ),
            CanonicalCustomer(
                source_id="cus_1",
                email="alice@example.com",
                name="Alice",
                country="US",
            ),
            canonical_discount(
                name="Both",
                code="BOTH",
                product_source_ids=["prod_1", "prod_2"],
            ),
            canonical_subscription(source_id="sub_1", price_source_id="price_1"),
            canonical_subscription(source_id="sub_2", price_source_id="price_2"),
        ]
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization, records=records
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        first_subscription = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.subscription,
            source_id="sub_1",
        )
        second_subscription = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.subscription,
            source_id="sub_2",
        )
        assert first_subscription is not None
        assert second_subscription is not None

        first = await _import_catalog(
            session,
            auth_subject,
            migration.id,
            record_ids=[first_subscription.id],
        )
        first_results = {result.entity: result for result in first.results}
        assert first_results[PrecheckEntity.discounts].imported == 1
        assert await _discount_product_names(session, organization) == {"Pro"}
        if deleted_in_between:
            [discount] = await _imported_discounts(session, organization)
            discount.deleted_at = utc_now()
            await session.flush()
        if in_a_new_migration:
            migration = await _staged_migration(
                mocker,
                session,
                save_fixture,
                auth_subject,
                organization,
                records=records,
            )

        await _import_catalog(
            session,
            auth_subject,
            migration.id,
            record_ids=[second_subscription.id],
        )

        assert len(await _imported_discounts(session, organization)) == 1
        assert await _discount_product_names(session, organization) == expected

    @pytest.mark.auth
    async def test_product_restricted_discount_waits_for_a_product_still_pending(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=[
                *(
                    CanonicalProduct(
                        source_id=f"{product}:month:1",
                        product_source_id=product,
                        name=name,
                        recurring_interval="month",
                        recurring_interval_count=1,
                        prices=[
                            CanonicalPrice(
                                source_id=price,
                                currency="usd",
                                amount=1000,
                                pricing_scheme=CanonicalPricingScheme.fixed,
                            )
                        ],
                    )
                    for product, name, price in (
                        ("prod_1", "Pro", "price_1"),
                        ("prod_2", "Team", "price_2"),
                    )
                ),
                CanonicalCustomer(
                    source_id="cus_1",
                    email="alice@example.com",
                    name="Alice",
                    country="US",
                ),
                canonical_discount(product_source_ids=["prod_2"]),
                canonical_subscription(source_id="sub_1", price_source_id="price_1"),
                canonical_subscription(source_id="sub_2", price_source_id="price_2"),
            ],
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        first_subscription = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.subscription,
            source_id="sub_1",
        )
        second_subscription = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.subscription,
            source_id="sub_2",
        )
        assert first_subscription is not None
        assert second_subscription is not None

        first = await _import_catalog(
            session, auth_subject, migration.id, record_ids=[first_subscription.id]
        )

        first_results = {result.entity: result for result in first.results}
        assert first_results[PrecheckEntity.discounts].imported == 0
        assert first_results[PrecheckEntity.discounts].skipped == 0

        await _import_catalog(
            session, auth_subject, migration.id, record_ids=[second_subscription.id]
        )

        assert await _discount_product_names(session, organization) == {"Team"}

    @pytest.mark.auth
    async def test_product_restricted_discount_skips_an_interval_nobody_is_on(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=[
                *(
                    CanonicalProduct(
                        source_id=f"prod_1:{interval}:1",
                        product_source_id="prod_1",
                        name=f"Pro {interval}",
                        recurring_interval=interval,
                        recurring_interval_count=1,
                        prices=[
                            CanonicalPrice(
                                source_id=f"price_{interval}",
                                currency="usd",
                                amount=1000,
                                pricing_scheme=CanonicalPricingScheme.fixed,
                            )
                        ],
                    )
                    for interval in ("month", "year")
                ),
                CanonicalCustomer(
                    source_id="cus_1",
                    email="alice@example.com",
                    name="Alice",
                    country="US",
                ),
                canonical_discount(product_source_ids=["prod_1"]),
                canonical_subscription(price_source_id="price_month"),
            ],
        )

        report = await _import_catalog(session, auth_subject, migration.id)

        results = {result.entity: result for result in report.results}
        assert results[PrecheckEntity.discounts].imported == 1
        assert await _discount_product_names(session, organization) == {"Pro month"}


@pytest.mark.anyio
class TestSummarizeRecords:
    @pytest.mark.auth
    @pytest.mark.parametrize("everything", [False, True])
    async def test_counts_each_import_scope(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        everything: bool,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=_catalog_with_past_buyer(),
        )
        if everything:
            await _import_everything(session, auth_subject, migration.id)

        summary = await service.summarize_records(session, auth_subject, migration.id)

        scopes = {
            count.entity: (count.subscriptions, count.everything)
            for count in summary.import_scopes
        }
        assert scopes == {
            PrecheckEntity.products: (1, 2),
            PrecheckEntity.customers: (1, 2),
            PrecheckEntity.discounts: (0, 0),
        }

    @pytest.mark.auth
    async def test_counts_only_the_subscribed_interval(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=[
                *(
                    CanonicalProduct(
                        source_id=f"prod_1:{interval}:1",
                        product_source_id="prod_1",
                        name=f"Pro {interval}",
                        recurring_interval=interval,
                        recurring_interval_count=1,
                        prices=[
                            CanonicalPrice(
                                source_id=f"price_{interval}",
                                currency="usd",
                                amount=1000,
                                pricing_scheme=CanonicalPricingScheme.fixed,
                            )
                        ],
                    )
                    for interval in ("month", "year")
                ),
                CanonicalCustomer(
                    source_id="cus_1",
                    email="alice@example.com",
                    name="Alice",
                    country="US",
                ),
                canonical_subscription(price_source_id="price_month"),
            ],
        )

        summary = await service.summarize_records(session, auth_subject, migration.id)

        products = next(
            count
            for count in summary.import_scopes
            if count.entity == PrecheckEntity.products
        )
        assert (products.subscriptions, products.everything) == (1, 2)

    @pytest.mark.auth
    async def test_summary_counts_match_the_listing_after_import(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        await _import_catalog(session, auth_subject, migration.id)

        summary = await service.summarize_records(session, auth_subject, migration.id)

        by_entity = {entry.entity: entry for entry in summary.entities}
        # prices ride along with their product, so they get no row of their own
        assert set(by_entity) == {
            PrecheckEntity.products,
            PrecheckEntity.customers,
            PrecheckEntity.discounts,
            PrecheckEntity.subscriptions,
        }

        products = by_entity[PrecheckEntity.products]
        # the fixture stages one importable product and one the pre-check skips
        assert products.total == 2
        assert products.importable == 1
        assert products.skipped == 1
        assert products.imported == 1
        assert products.ready == 0
        assert products.action_required == 0
        assert products.selectable == 0

        customers = by_entity[PrecheckEntity.customers]
        assert customers.total == 1
        assert customers.imported == 1
        assert customers.ready == 0
        assert customers.selectable == 0

        subscriptions = by_entity[PrecheckEntity.subscriptions]
        assert subscriptions.ready == 1

        items, count = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=None,
            status=None,
            reason_level=PrecheckReasonLevel.action_required,
            pagination=PaginationParams(page=1, limit=100),
        )
        assert summary.action_required == count
        assert sum(entity.action_required for entity in summary.entities) == count

    @pytest.mark.auth
    async def test_summary_counts_what_is_still_selectable(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _staged_migration(
            mocker, session, save_fixture, auth_subject, organization
        )

        summary = await service.summarize_records(session, auth_subject, migration.id)

        by_entity = {entry.entity: entry for entry in summary.entities}
        products = by_entity[PrecheckEntity.products]
        assert products.imported == 0
        assert products.ready == 0
        assert products.selectable == 0
        subscriptions = by_entity[PrecheckEntity.subscriptions]
        assert subscriptions.ready == 0
        assert subscriptions.selectable == 1

    @pytest.mark.auth
    async def test_summary_counts_moving_subscriptions_per_payment_method(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        def subscription(
            source_id: str,
            payment_method: CanonicalPaymentMethod | None,
            price_source_id: str = "price_1",
        ) -> CanonicalSubscription:
            return _canonical_subscription(
                source_id=source_id,
                payment_method=payment_method,
                customer_source_id="cus_1",
                price_source_id=price_source_id,
            )

        def card(source_id: str, country: str) -> CanonicalPaymentMethod:
            return CanonicalPaymentMethod(
                source_id=source_id,
                type=CanonicalPaymentMethodType.card,
                card_country=country,
            )

        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=[
                *_importable_catalog(),
                subscription("sub_card", card("pm_us", "US")),
                subscription("sub_india", card("pm_in", "IN")),
                subscription(
                    "sub_paypal",
                    CanonicalPaymentMethod(
                        source_id="pm_paypal", type=CanonicalPaymentMethodType.paypal
                    ),
                ),
                subscription("sub_none", None),
                subscription("sub_skipped", card("pm_skipped", "IN"), "price_missing"),
            ],
        )

        summary = await service.summarize_records(session, auth_subject, migration.id)

        assert {entry.assessment: entry.count for entry in summary.payment_methods} == {
            PaymentMethodAssessment.copyable: 1,
            PaymentMethodAssessment.india_card: 1,
            PaymentMethodAssessment.paypal: 1,
            PaymentMethodAssessment.missing: 1,
        }


def _canonical_subscription(
    *,
    source_id: str,
    payment_method: CanonicalPaymentMethod | None,
    customer_source_id: str | None = None,
    price_source_id: str | None = None,
) -> CanonicalSubscription:
    return CanonicalSubscription(
        source_id=source_id,
        customer_source_id=customer_source_id or f"cus_{source_id}",
        price_source_id=price_source_id or f"price_{source_id}",
        status=CanonicalSubscriptionStatus.active,
        collection_method=CanonicalCollectionMethod.charge_automatically,
        current_period_start=utc_now(),
        current_period_end=utc_now() + timedelta(days=30),
        trialing=False,
        paused_collection=False,
        line_item_count=1,
        quantity=1,
        payment_method=payment_method,
        has_discount=False,
        cancel_at_period_end=False,
        trial_end=None,
        stopped_for_migration=False,
        currency="usd",
    )


async def _imported_subscription(
    save_fixture: SaveFixture,
    migration: MerchantMigration,
    organization: Organization,
    product: Product,
    *,
    source_id: str,
    email: str,
    payment_method: CanonicalPaymentMethod | None = None,
) -> MerchantMigrationRecord:
    """A pending subscription whose customer and product are already in Polar."""
    customer = await create_customer(
        save_fixture,
        organization=organization,
        email=email,
        stripe_customer_id=f"cus_{source_id}",
    )
    await save_fixture(
        MerchantMigrationRecord(
            merchant_migration=migration,
            organization=organization,
            type=MerchantMigrationRecordType.customer,
            status=MerchantMigrationRecordStatus.imported,
            source_id=f"cus_{source_id}",
            target_id=customer.id,
            canonical=serialize(
                CanonicalCustomer(
                    source_id=f"cus_{source_id}",
                    email=email,
                    name=None,
                    country=None,
                )
            ),
        )
    )
    await save_fixture(
        MerchantMigrationRecord(
            merchant_migration=migration,
            organization=organization,
            type=MerchantMigrationRecordType.product,
            status=MerchantMigrationRecordStatus.imported,
            source_id=f"prod_{source_id}:month:1",
            target_id=product.id,
            canonical=serialize(
                CanonicalProduct(
                    source_id=f"prod_{source_id}:month:1",
                    product_source_id=f"prod_{source_id}",
                    name="Product",
                    recurring_interval="month",
                    recurring_interval_count=1,
                    prices=[
                        CanonicalPrice(
                            source_id=f"price_{source_id}",
                            currency="usd",
                            amount=1000,
                            pricing_scheme=CanonicalPricingScheme.fixed,
                        )
                    ],
                )
            ),
        )
    )
    record = MerchantMigrationRecord(
        merchant_migration=migration,
        organization=organization,
        type=MerchantMigrationRecordType.subscription,
        status=MerchantMigrationRecordStatus.pending,
        source_id=source_id,
        canonical=serialize(
            _canonical_subscription(source_id=source_id, payment_method=payment_method)
        ),
    )
    await save_fixture(record)
    return record


@pytest.mark.anyio
class TestMatchPaymentMethodMapping:
    async def test_matches_the_migration_with_the_files_customers(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        stripe_migration = await awaiting_copy(
            save_fixture, organization, MerchantMigrationSourcePlatform.stripe
        )
        await imported_customer(
            save_fixture, stripe_migration, organization, source_id="cus_1"
        )
        lemon_squeezy_migration = await awaiting_copy(
            save_fixture,
            organization_second,
            MerchantMigrationSourcePlatform.lemon_squeezy,
        )
        await create_customer(
            save_fixture,
            organization=organization_second,
            email="ls@example.com",
            stripe_customer_id="cus_ls_1",
        )

        stripe_match = await service.match_payment_method_mapping(
            session, MAPPING_CSV_HEADER + b"cus_1,pm_1,cus_1,pm_2\ncus_x,,cus_x,\n"
        )
        lemon_squeezy_match = await service.match_payment_method_mapping(
            session, MAPPING_CSV_HEADER + b"cus_ls_1,pm_1,cus_ls_1,pm_2\n"
        )

        assert stripe_match.customers == 2
        assert [
            (candidate.migration.id, candidate.matched_customers)
            for candidate in stripe_match.candidates
        ] == [(stripe_migration.id, 1)]
        assert [
            candidate.migration.id for candidate in lemon_squeezy_match.candidates
        ] == [lemon_squeezy_migration.id]

    async def test_matches_lemon_squeezy_customers_before_they_are_bound(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await awaiting_copy(
            save_fixture, organization, MerchantMigrationSourcePlatform.lemon_squeezy
        )
        await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="ls_customer_1",
            own_stripe_customer_id=None,
            copied_stripe_customer_id="cus_ls_1",
        )

        match = await service.match_payment_method_mapping(
            session, _LEMON_SQUEEZY_MAPPING
        )

        assert [
            (candidate.migration.id, candidate.matched_customers)
            for candidate in match.candidates
        ] == [(migration.id, 1)]

    async def test_puts_the_migration_named_by_the_file_first(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migrations = [
            await awaiting_copy(
                save_fixture,
                organization,
                MerchantMigrationSourcePlatform.lemon_squeezy,
            )
            for _ in range(2)
        ]
        named = migrations[1]
        named.pan_transfer_steps = [
            step.model_copy(
                update={
                    "inputs": {
                        STRIPE_MIGRATION_REQUEST_ID_INPUT: "migreq_1UiRJlEkNJHWF2"
                    }
                }
            )
            if step.key == "start_copy"
            else step
            for step in named.pan_transfer_steps
        ]
        await save_fixture(named)
        await create_customer(
            save_fixture,
            organization=organization,
            email="ls@example.com",
            stripe_customer_id="cus_ls_1",
        )

        match = await service.match_payment_method_mapping(
            session,
            MAPPING_CSV_HEADER + b"cus_ls_1,pm_1,cus_ls_1,pm_2\n",
            filename="payment_methods_migreq_1UiRJmDG1jUQrXw.csv",
        )

        assert [
            (candidate.migration.id, candidate.request_id_matches)
            for candidate in match.candidates
        ] == [(named.id, True), (migrations[0].id, False)]

    @pytest.mark.parametrize("until", ["start_copy", "authorize_copy"])
    async def test_matches_a_migration_still_before_its_copy(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        until: str,
    ) -> None:
        migration = await awaiting_copy(
            save_fixture,
            organization,
            MerchantMigrationSourcePlatform.stripe,
            until=until,
        )
        await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="customer_1",
            own_stripe_customer_id=None,
            copied_stripe_customer_id="cus_1",
        )

        match = await service.match_payment_method_mapping(
            session,
            MAPPING_CSV_HEADER + b"cus_1,pm_1,cus_1,pm_2\n",
            filename="payment_methods_migreq_1UiRJmDG1jUQrXw.csv",
        )

        assert match.request_id == "migreq_1UiRJmDG1jUQrXw"
        assert [
            (candidate.migration.id, candidate.matched_customers)
            for candidate in match.candidates
        ] == [(migration.id, 1)]

    async def test_skips_a_closed_migration_before_its_copy(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await awaiting_copy(
            save_fixture,
            organization,
            MerchantMigrationSourcePlatform.stripe,
            until="start_copy",
        )
        migration.step = MerchantMigrationStep.closed
        await save_fixture(migration)
        await imported_customer(
            save_fixture, migration, organization, source_id="cus_1"
        )

        match = await service.match_payment_method_mapping(
            session, MAPPING_CSV_HEADER + b"cus_1,pm_1,cus_1,pm_2\n"
        )

        assert match.candidates == []

    async def test_skips_a_migration_past_its_copy(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await awaiting_copy(
            save_fixture,
            organization,
            MerchantMigrationSourcePlatform.stripe,
            until="verify_cards",
        )
        await imported_customer(
            save_fixture, migration, organization, source_id="cus_1"
        )

        match = await service.match_payment_method_mapping(
            session, MAPPING_CSV_HEADER + b"cus_1,pm_1,cus_1,pm_2\n"
        )

        assert match.candidates == []

    async def test_refuses_an_invalid_file(self, session: AsyncSession) -> None:
        with pytest.raises(PaymentMethodMappingCSVError):
            await service.match_payment_method_mapping(session, b"not,a,mapping\n")


_LEMON_SQUEEZY_MAPPING = MAPPING_CSV_HEADER + b"cus_ls_1,pm_old,cus_ls_1,pm_new\n"


@pytest.mark.anyio
class TestImportPaymentMethodMappings:
    async def test_binds_the_copied_stripe_customer(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await awaiting_copy(
            save_fixture, organization, MerchantMigrationSourcePlatform.lemon_squeezy
        )
        customer = await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="ls_customer_1",
            own_stripe_customer_id=None,
            copied_stripe_customer_id="cus_ls_1",
        )
        stripe_payment_method = build_stripe_payment_method(customer="cus_ls_1")
        stripe_payment_method.id = "pm_new"
        mocker.patch(
            "polar.merchant_migration.cards.stripe_service.get_payment_method",
            new=mocker.AsyncMock(return_value=stripe_payment_method),
        )

        await service.import_payment_method_mappings(
            session, migration, _LEMON_SQUEEZY_MAPPING
        )

        assert customer.stripe_customer_id == "cus_ls_1"
        payment_method = await PaymentMethodRepository.from_session(
            session
        ).get_by_customer_and_processor_id(
            customer.id, PaymentProcessor.stripe, "pm_new"
        )
        assert payment_method is not None

    @pytest.mark.parametrize("charge", ["saved_card", "payment_in_progress"])
    async def test_keeps_a_stripe_customer_charged_during_the_copy(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        charge: str,
    ) -> None:
        migration = await awaiting_copy(
            save_fixture, organization, MerchantMigrationSourcePlatform.lemon_squeezy
        )
        customer = await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="ls_customer_1",
            own_stripe_customer_id="cus_paid_on_polar",
            copied_stripe_customer_id="cus_ls_1",
        )
        if charge == "saved_card":
            await create_payment_method(save_fixture, customer)
        else:
            await create_checkout(
                save_fixture,
                products=[product],
                customer=customer,
                status=CheckoutStatus.confirmed,
            )
        get_payment_method = mocker.patch(
            "polar.merchant_migration.cards.stripe_service.get_payment_method"
        )

        unknown = await service.import_payment_method_mappings(
            session, migration, _LEMON_SQUEEZY_MAPPING
        )

        assert unknown == PaymentMethodMappingImport()
        assert customer.stripe_customer_id == "cus_paid_on_polar"
        get_payment_method.assert_not_called()

    async def test_reaches_a_lemon_squeezy_customer_by_its_stripe_customer(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = MerchantMigration(
            organization=organization,
            source_platform=MerchantMigrationSourcePlatform.lemon_squeezy,
            step=MerchantMigrationStep.copy_cards,
        )
        await save_fixture(migration)
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="ls@example.com",
            stripe_customer_id="cus_ls_1",
        )
        stripe_payment_method = build_stripe_payment_method(customer="cus_ls_1")
        stripe_payment_method.id = "pm_new"
        mocker.patch(
            "polar.merchant_migration.cards.stripe_service.get_payment_method",
            new=mocker.AsyncMock(return_value=stripe_payment_method),
        )

        await service.import_payment_method_mappings(
            session,
            migration,
            (
                b"customer_id_old,source_id_old,customer_id_new,source_id_new\n"
                b"cus_ls_1,pm_old,cus_ls_1,pm_new\n"
            ),
        )

        payment_method = await PaymentMethodRepository.from_session(
            session
        ).get_by_customer_and_processor_id(
            customer.id, PaymentProcessor.stripe, "pm_new"
        )
        assert payment_method is not None

    async def test_imports_and_assigns_the_exact_payment_method(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        mapped = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_1",
            email="mapped@example.com",
            payment_method=CanonicalPaymentMethod(
                source_id="pm_old",
                type=CanonicalPaymentMethodType.card,
            ),
        )
        uncovered = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_uncovered",
            email="uncovered@example.com",
            payment_method=CanonicalPaymentMethod(
                source_id="pm_uncovered",
                type=CanonicalPaymentMethodType.card,
            ),
        )
        uncovered_subscription = deserialize(uncovered.type, uncovered.canonical)
        assert isinstance(uncovered_subscription, CanonicalSubscription)
        uncovered_subscription.customer_source_id = "cus_sub_1"
        uncovered.canonical = serialize(uncovered_subscription)
        await save_fixture(uncovered)
        stripe_payment_method = build_stripe_payment_method(customer="cus_sub_1")
        stripe_payment_method.id = "pm_new"
        mocker.patch(
            "polar.merchant_migration.cards.stripe_service.get_payment_method",
            new=mocker.AsyncMock(return_value=stripe_payment_method),
        )

        await service.import_payment_method_mappings(
            session,
            migration,
            (
                b"customer_id_old,source_id_old,customer_id_new,source_id_new\n"
                b"cus_sub_1,pm_old,cus_sub_1,pm_new\n"
            ),
        )

        customer_record = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_imported_customer_dependency(migration.organization_id, "cus_sub_1")
        assert customer_record is not None
        assert customer_record.target_id is not None
        customer = await session.get(Customer, customer_record.target_id)
        assert customer is not None
        assert customer.stripe_customer_id == "cus_sub_1"
        payment_method = await PaymentMethodRepository.from_session(
            session
        ).get_by_customer_and_processor_id(
            customer.id, PaymentProcessor.stripe, "pm_new"
        )
        assert payment_method is not None
        mapped_subscription = deserialize(mapped.type, mapped.canonical)
        assert isinstance(mapped_subscription, CanonicalSubscription)
        assert mapped_subscription.payment_method is not None
        assert mapped_subscription.payment_method.source_id == "pm_new"
        uncovered_subscription = deserialize(uncovered.type, uncovered.canonical)
        assert isinstance(uncovered_subscription, CanonicalSubscription)
        assert uncovered_subscription.payment_method is not None
        assert uncovered_subscription.payment_method.source_id == "pm_uncovered"
        coverage = await MerchantMigrationRecordRepository.from_session(
            session
        ).payment_method_coverage(migration.id, exact=True)
        assert coverage == {mapped.id}
        customer.default_payment_method_id = payment_method.id
        await session.flush()
        coverage = await MerchantMigrationRecordRepository.from_session(
            session
        ).payment_method_coverage(migration.id, exact=True)
        assert coverage == {mapped.id, uncovered.id}

    async def test_ignores_a_lemon_squeezy_source_id_in_the_mapping(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await awaiting_copy(
            save_fixture, organization, MerchantMigrationSourcePlatform.lemon_squeezy
        )
        await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="ls_customer_1",
            own_stripe_customer_id=None,
        )

        with pytest.raises(PaymentMethodMappingCSVError, match="None of the 1"):
            await service.import_payment_method_mappings(
                session,
                migration,
                MAPPING_CSV_HEADER + b"ls_customer_1,pm_old,ls_customer_1,pm_new\n",
            )

    async def test_rejects_a_mapping_for_another_migration(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        await imported_customer(
            save_fixture, migration, organization, source_id="cus_1"
        )

        with pytest.raises(PaymentMethodMappingCSVError, match="None of the 1"):
            await service.import_payment_method_mappings(
                session,
                migration,
                (
                    b"customer_id_old,source_id_old,customer_id_new,source_id_new\n"
                    b"cus_unknown,pm_old,cus_unknown,pm_new\n"
                ),
            )

    async def test_rejects_a_mapping_without_customers(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)

        with pytest.raises(PaymentMethodMappingCSVError, match="no customers"):
            await service.import_payment_method_mappings(
                session,
                migration,
                b"customer_id_old,source_id_old,customer_id_new,source_id_new\n",
            )

    async def test_counts_customers_from_outside_this_migration(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        earlier = await build_connected_migration(save_fixture, organization)
        await imported_customer(save_fixture, earlier, organization, source_id="cus_1")
        migration = await build_connected_migration(save_fixture, organization)
        await imported_customer(
            save_fixture, migration, organization, source_id="cus_2"
        )

        unknown = await service.import_payment_method_mappings(
            session,
            migration,
            (
                b"customer_id_old,source_id_old,customer_id_new,source_id_new\n"
                b"cus_1,,cus_1,\n"
                b"cus_2,,cus_2,\n"
                b"cus_later,,cus_later,\n"
            ),
        )

        assert unknown == PaymentMethodMappingImport(unknown_customers=1)

    async def test_tells_customers_left_out_of_the_migration_from_unknown_ones(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        await imported_customer(
            save_fixture, migration, organization, source_id="cus_1"
        )
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=migration,
                organization=organization,
                type=MerchantMigrationRecordType.customer,
                status=MerchantMigrationRecordStatus.pending,
                source_id="cus_past_buyer",
                canonical=serialize(
                    CanonicalCustomer(
                        source_id="cus_past_buyer",
                        email="past@example.com",
                        name=None,
                        country=None,
                    )
                ),
            )
        )

        skipped = await service.import_payment_method_mappings(
            session,
            migration,
            (
                b"customer_id_old,source_id_old,customer_id_new,source_id_new\n"
                b"cus_1,,cus_1,\n"
                b"cus_past_buyer,,cus_past_buyer,\n"
                b"cus_later,,cus_later,\n"
            ),
        )

        assert skipped == PaymentMethodMappingImport(
            not_migrated_customers=1, unknown_customers=1
        )

    async def test_lemon_squeezy_accepts_customers_it_did_not_import(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = MerchantMigration(
            organization=organization,
            source_platform=MerchantMigrationSourcePlatform.lemon_squeezy,
            step=MerchantMigrationStep.copy_cards,
        )
        await save_fixture(migration)
        await create_customer(
            save_fixture,
            organization=organization,
            email="ls@example.com",
            stripe_customer_id="cus_ls_1",
        )

        unknown = await service.import_payment_method_mappings(
            session,
            migration,
            (
                b"customer_id_old,source_id_old,customer_id_new,source_id_new\n"
                b"cus_ls_1,,cus_ls_1,\n"
                b"cus_not_imported,,cus_not_imported,\n"
            ),
        )

        assert unknown == PaymentMethodMappingImport(unknown_customers=1)

    async def test_rejects_a_lemon_squeezy_mapping_for_another_merchant(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        migration = MerchantMigration(
            organization=organization,
            source_platform=MerchantMigrationSourcePlatform.lemon_squeezy,
            step=MerchantMigrationStep.copy_cards,
        )
        await save_fixture(migration)
        await create_customer(
            save_fixture,
            organization=organization_second,
            email="ls@example.com",
            stripe_customer_id="cus_ls_1",
        )

        with pytest.raises(PaymentMethodMappingCSVError, match="None of the 1"):
            await service.import_payment_method_mappings(
                session,
                migration,
                (
                    b"customer_id_old,source_id_old,customer_id_new,source_id_new\n"
                    b"cus_ls_1,pm_old,cus_ls_1,pm_new\n"
                ),
            )

    async def test_all_customers_without_payment_method(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        record = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_1",
            email="nocard@example.com",
        )
        get_payment_method = mocker.patch(
            "polar.merchant_migration.cards.stripe_service.get_payment_method"
        )

        await service.import_payment_method_mappings(
            session,
            migration,
            (
                b"customer_id_old,source_id_old,customer_id_new,source_id_new\n"
                b"cus_sub_1,,cus_sub_1,\n"
            ),
        )

        get_payment_method.assert_not_called()
        staged = deserialize(record.type, record.canonical)
        assert isinstance(staged, CanonicalSubscription)
        assert staged.payment_method is None

    async def test_mixed_file(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        with_card = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_card",
            email="card@example.com",
            payment_method=CanonicalPaymentMethod(
                source_id="pm_old", type=CanonicalPaymentMethodType.card
            ),
        )
        await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_nocard",
            email="nocard@example.com",
        )
        half = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_half",
            email="half@example.com",
            payment_method=CanonicalPaymentMethod(
                source_id="pm_half", type=CanonicalPaymentMethodType.card
            ),
        )
        stripe_payment_method = build_stripe_payment_method(customer="cus_sub_card")
        stripe_payment_method.id = "pm_new"
        get_payment_method = mocker.patch(
            "polar.merchant_migration.cards.stripe_service.get_payment_method",
            new=mocker.AsyncMock(return_value=stripe_payment_method),
        )

        await service.import_payment_method_mappings(
            session,
            migration,
            (
                b"customer_id_old,source_id_old,customer_id_new,source_id_new\n"
                b"cus_sub_card,pm_old,cus_sub_card,pm_new\n"
                b"cus_sub_nocard,,cus_sub_nocard,\n"
                b"cus_sub_half,pm_half,cus_sub_half,\n"
            ),
        )

        get_payment_method.assert_awaited_once_with("pm_new")
        staged_with_card = deserialize(with_card.type, with_card.canonical)
        assert isinstance(staged_with_card, CanonicalSubscription)
        assert staged_with_card.payment_method is not None
        assert staged_with_card.payment_method.source_id == "pm_new"
        staged_half = deserialize(half.type, half.canonical)
        assert isinstance(staged_half, CanonicalSubscription)
        assert staged_half.payment_method is not None
        assert staged_half.payment_method.source_id == "pm_half"


@pytest.mark.anyio
class TestRunCardVerification:
    async def test_emails_managers_once_cards_are_verified(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        user_organization_second: UserOrganization,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        enqueue_email = mocker.patch(
            "polar.merchant_migration.service.enqueue_email_template"
        )
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_VERIFY_CARDS
        )
        await save_fixture(migration)

        await service.run_card_verification(session, migration.id)

        enqueue_email.assert_called_once()
        email = enqueue_email.call_args.args[0]
        assert isinstance(email, MerchantMigrationSwitchReadyEmail)
        assert email.props.organization_name == organization.name
        assert email.props.source_platform == "Stripe"
        assert email.props.migration_url.endswith(
            f"/dashboard/{organization.slug}/settings/migrations/{migration.id}"
        )
        assert enqueue_email.call_args.kwargs["to_email_addr"] == (
            user_organization.user.email
        )

    @pytest.mark.auth
    async def test_links_card_to_pending_subscription_customer(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await _staged_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            records=_catalog_with_subscription(),
        )
        await _import_catalog(session, auth_subject, migration.id)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_VERIFY_CARDS
        )
        migration.source_platform = MerchantMigrationSourcePlatform.lemon_squeezy
        await save_fixture(migration)
        customer = await CustomerRepository.from_session(
            session
        ).get_by_email_and_organization("alice@example.com", organization.id)
        assert customer is not None
        payment_method = await create_payment_method(
            save_fixture, customer, processor_id="pm_pending"
        )
        link = mocker.patch(
            "polar.merchant_migration.service.link_payment_method",
            new=mocker.AsyncMock(return_value=payment_method),
        )

        await service.run_card_verification(session, migration.id)

        link.assert_awaited_once()
        result = await session.execute(
            select(Subscription).where(Subscription.organization_id == organization.id)
        )
        assert result.scalars().all() == []

    async def test_links_landed_cards_and_reports_the_shortfall(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_VERIFY_CARDS
        )
        migration.source_platform = MerchantMigrationSourcePlatform.lemon_squeezy
        await save_fixture(migration)
        await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_covered",
            email="covered@example.com",
        )
        await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_uncovered",
            email="uncovered@example.com",
        )
        covered_customer = await CustomerRepository.from_session(
            session
        ).get_by_email_and_organization("covered@example.com", organization.id)
        assert covered_customer is not None
        payment_method = await create_payment_method(
            save_fixture, covered_customer, processor_id="pm_copied"
        )
        mocker.patch(
            "polar.merchant_migration.service.link_payment_method",
            new=mocker.AsyncMock(
                side_effect=lambda _session, customer, **_kwargs: (
                    payment_method if customer.id == covered_customer.id else None
                )
            ),
        )

        await service.run_card_verification(session, migration.id)

        checklist = service._checklist(migration)
        assert checklist.current_step_key == STEP_CUTOVER

    async def test_re_running_picks_up_only_what_arrived_since(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        """Merchants re-run the copy for the customers it missed, so this runs
        again over subscriptions it has already linked."""
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_VERIFY_CARDS
        )
        migration.source_platform = MerchantMigrationSourcePlatform.lemon_squeezy
        await save_fixture(migration)
        await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_first",
            email="first@example.com",
        )
        await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_late",
            email="late@example.com",
        )
        customer_repository = CustomerRepository.from_session(session)
        first_customer = await customer_repository.get_by_email_and_organization(
            "first@example.com", organization.id
        )
        late_customer = await customer_repository.get_by_email_and_organization(
            "late@example.com", organization.id
        )
        assert first_customer is not None
        assert late_customer is not None

        landed: dict[UUID, PaymentMethod] = {}

        async def _link(
            _session: AsyncSession, customer: Customer, **_kwargs: object
        ) -> PaymentMethod | None:
            return landed.get(customer.id)

        link = mocker.patch(
            "polar.merchant_migration.service.link_payment_method",
            new=mocker.AsyncMock(side_effect=_link),
        )

        landed[first_customer.id] = await create_payment_method(
            save_fixture, first_customer, processor_id="pm_first"
        )
        await service.run_card_verification(session, migration.id)

        landed[late_customer.id] = await create_payment_method(
            save_fixture, late_customer, processor_id="pm_late"
        )
        link.reset_mock()
        await service.run_card_verification(session, migration.id)

        assert {call.args[1].id for call in link.await_args_list} == {
            first_customer.id,
            late_customer.id,
        }

    async def test_links_the_card_the_source_was_charging(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_VERIFY_CARDS
        )
        migration.source_platform = MerchantMigrationSourcePlatform.lemon_squeezy
        await save_fixture(migration)
        charged = CanonicalPaymentMethod(
            source_id="pm_source",
            type=CanonicalPaymentMethodType.card,
            brand="visa",
            last4="4242",
            exp_month=4,
            exp_year=2030,
        )
        await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_1",
            email="two-cards@example.com",
            payment_method=charged,
        )
        customer = await CustomerRepository.from_session(
            session
        ).get_by_email_and_organization("two-cards@example.com", organization.id)
        assert customer is not None
        linked = await create_payment_method(
            save_fixture, customer, processor_id="pm_charged"
        )
        link = mocker.patch(
            "polar.merchant_migration.service.link_payment_method",
            new=mocker.AsyncMock(return_value=linked),
        )

        await service.run_card_verification(session, migration.id)

        # Without this the wrong copy can be attached, and the switch keeps it.
        assert link.await_args is not None
        assert link.await_args.kwargs["source_method"] == charged

    async def test_an_ambiguous_card_skips_that_customer_only(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_VERIFY_CARDS
        )
        migration.source_platform = MerchantMigrationSourcePlatform.lemon_squeezy
        await save_fixture(migration)
        await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_ambiguous",
            email="ambiguous@example.com",
        )
        await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_clear",
            email="clear@example.com",
        )
        customer_repository = CustomerRepository.from_session(session)
        ambiguous_customer = await customer_repository.get_by_email_and_organization(
            "ambiguous@example.com", organization.id
        )
        clear_customer = await customer_repository.get_by_email_and_organization(
            "clear@example.com", organization.id
        )
        assert ambiguous_customer is not None
        assert clear_customer is not None
        linked = await create_payment_method(
            save_fixture, clear_customer, processor_id="pm_clear"
        )

        async def _link(
            _session: AsyncSession, customer: Customer, **_kwargs: object
        ) -> PaymentMethod | None:
            if customer.id == ambiguous_customer.id:
                raise AmbiguousCopiedCard(customer.id, 2)
            return linked

        mocker.patch(
            "polar.merchant_migration.service.link_payment_method",
            new=mocker.AsyncMock(side_effect=_link),
        )

        await service.run_card_verification(session, migration.id)

        checklist = service._checklist(migration)
        assert checklist.current_step_key == STEP_CUTOVER

    async def test_lists_a_customer_once_however_many_subscriptions(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_VERIFY_CARDS
        )
        migration.source_platform = MerchantMigrationSourcePlatform.lemon_squeezy
        await save_fixture(migration)
        first = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_one",
            email="holder@example.com",
        )
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=migration,
                organization=organization,
                type=MerchantMigrationRecordType.subscription,
                status=MerchantMigrationRecordStatus.pending,
                source_id="sub_two",
                canonical=first.canonical,
            )
        )
        customer = await CustomerRepository.from_session(
            session
        ).get_by_email_and_organization("holder@example.com", organization.id)
        assert customer is not None
        linked = await create_payment_method(
            save_fixture, customer, processor_id="pm_shared"
        )
        link = mocker.patch(
            "polar.merchant_migration.service.link_payment_method",
            new=mocker.AsyncMock(return_value=linked),
        )

        await service.run_card_verification(session, migration.id)

        assert link.await_count == 1


def _fake_cutover(
    mocker: MockerFixture,
    outcome: CutoverOutcome | None = None,
) -> Mock:
    """Stand in for the Stripe-touching engine: record every subscription it's
    asked to switch and answer with a fixed outcome."""
    outcome = outcome or CutoverOutcome(MerchantMigrationCutoverStatus.moved)
    runner = mocker.Mock(run=mocker.AsyncMock(return_value=outcome))
    mocker.patch(
        "polar.merchant_migration.service.SubscriptionCutover",
        return_value=runner,
    )
    mocker.patch.object(
        service, "_build_adapter", new=mocker.AsyncMock(return_value=object())
    )
    return runner


@pytest.mark.anyio
class TestAnnotatePanStep:
    async def test_persists_note(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_VERIFY_CARDS
        )
        await save_fixture(migration)

        await service.annotate_pan_step(
            session, migration, STEP_VERIFY_CARDS, note="Waiting for verification"
        )
        await session.flush()
        await session.refresh(migration)

        step = next(
            step
            for step in migration.pan_transfer_steps
            if step.key == STEP_VERIFY_CARDS
        )
        assert step.note == "Waiting for verification"


@pytest.mark.anyio
class TestFinishCardChecks:
    async def test_moves_the_migration_onto_the_switch(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await build_connected_migration(save_fixture, organization)
        migration.step = MerchantMigrationStep.copy_cards
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_VERIFY_CARDS
        )
        await save_fixture(migration)

        await service._complete_step(session, migration, STEP_VERIFY_CARDS)

        await session.flush()
        await session.refresh(migration)
        checklist = service._checklist(migration)
        assert checklist.current_step_key == STEP_CUTOVER
        assert migration.step == MerchantMigrationStep.activate_subscriptions


@pytest.mark.anyio
class TestStartCutover:
    @pytest.mark.auth
    async def test_confirms_step_stores_selection_and_enqueues(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_CUTOVER
        )
        await save_fixture(migration)
        record = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_1",
            email="a@example.com",
        )

        report = await service.start_cutover(
            session, auth_subject, migration.id, record_ids=[record.id]
        )

        await session.refresh(migration)
        assert service._step_completed(migration, STEP_CUTOVER)
        # Confirming the step moves the migration into the switch phase.
        assert migration.step == MerchantMigrationStep.activate_subscriptions
        assert migration.operation is not None
        assert migration.operation.status == MerchantMigrationOperationStatus.running
        assert migration.operation.selection is not None
        assert migration.operation.selection.record_ids == [record.id]
        enqueue.assert_called_once_with(
            "merchant_migration.cutover", merchant_migration_id=migration.id
        )
        assert report.started is True
        assert report.running is True

    @pytest.mark.auth
    async def test_not_reachable_before_the_switch_step(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_VERIFY_CARDS
        )
        await save_fixture(migration)

        with pytest.raises(CutoverNotStarted):
            await service.start_cutover(session, auth_subject, migration.id)

    @pytest.mark.auth
    async def test_retry_reopens_only_non_moved(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await build_connected_migration(save_fixture, organization)
        # Already switched a subset once: the step is done, the migration isn't.
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, None
        )
        migration.step = MerchantMigrationStep.activate_subscriptions
        await save_fixture(migration)
        moved = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_moved",
            email="moved@example.com",
        )
        skipped = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_skipped",
            email="skipped@example.com",
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        await record_repository.update(
            moved,
            update_dict={"cutover_status": MerchantMigrationCutoverStatus.moved},
            flush=True,
        )
        await record_repository.update(
            skipped,
            update_dict={
                "cutover_status": MerchantMigrationCutoverStatus.skipped,
                "cutover_error": "Renews too soon.",
            },
            flush=True,
        )

        await service.start_cutover(session, auth_subject, migration.id)

        await session.refresh(moved)
        await session.refresh(skipped)
        # What moved stays moved; the skipped one re-opens for another look.
        assert moved.cutover_status == MerchantMigrationCutoverStatus.moved
        assert skipped.cutover_status is None
        assert skipped.cutover_error is None
        enqueue.assert_called_once_with(
            "merchant_migration.cutover", merchant_migration_id=migration.id
        )

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("step", "reached_switch"),
        [
            (MerchantMigrationStep.completed, True),
            (MerchantMigrationStep.closed, False),
        ],
    )
    async def test_finished_migration_cannot_retry(
        self,
        step: MerchantMigrationStep,
        reached_switch: bool,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await build_connected_migration(save_fixture, organization)
        if reached_switch:
            migration.pan_transfer_steps = pan_steps_until(
                migration.pan_transfer_method, None
            )
        migration.step = step
        migration.source_credentials = {"stripe_user_id": "acct_123"}
        await save_fixture(migration)
        failed = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_failed",
            email="failed@example.com",
        )
        await MerchantMigrationRecordRepository.from_session(session).update(
            failed,
            update_dict={"cutover_status": MerchantMigrationCutoverStatus.failed},
            flush=True,
        )

        with pytest.raises(CutoverNotStarted, match="finished"):
            await service.start_cutover(session, auth_subject, migration.id)

        await session.refresh(failed)
        assert failed.cutover_status == MerchantMigrationCutoverStatus.failed
        enqueue.assert_not_called()


@pytest.mark.anyio
class TestStartPanTransfer:
    async def _prepared(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        *,
        cards_on_polar: set[str],
    ) -> MerchantMigration:
        mocker.patch.object(
            settings, "MERCHANT_MIGRATION_DESTINATION_STRIPE_ACCOUNT_ID", "acct_polar"
        )
        migration = await build_connected_migration(save_fixture, organization)
        migration.step = MerchantMigrationStep.create_catalog
        await save_fixture(migration)
        customer_repository = CustomerRepository.from_session(session)
        for source_id in ("sub_1", "sub_2"):
            await _imported_subscription(
                save_fixture,
                migration,
                organization,
                product,
                source_id=source_id,
                email=f"{source_id}@example.com",
                payment_method=CanonicalPaymentMethod(
                    source_id=f"pm_{source_id}",
                    type=CanonicalPaymentMethodType.card,
                ),
            )
            if source_id in cards_on_polar:
                customer = await customer_repository.get_by_email_and_organization(
                    f"{source_id}@example.com", organization.id
                )
                assert customer is not None
                await create_payment_method(
                    save_fixture, customer, processor_id=f"pm_{source_id}"
                )
        return migration

    @pytest.mark.auth
    async def test_goes_straight_to_the_switch_when_every_card_is_on_polar(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await self._prepared(
            mocker,
            session,
            save_fixture,
            organization,
            product,
            cards_on_polar={"sub_1", "sub_2"},
        )

        checklist = await service.start_pan_transfer(
            session, auth_subject, migration.id
        )
        await session.flush()

        assert checklist.current_step_key == STEP_CUTOVER
        await session.refresh(migration)
        assert migration.step == MerchantMigrationStep.activate_subscriptions
        before_cutover = [
            step
            for step in migration.pan_transfer_steps
            if step.key != STEP_CUTOVER and step.key != STEP_MOVE_SUBSCRIPTIONS
        ]
        assert before_cutover
        assert all(
            step.status == PanStepStatus.completed
            and step.completed_by == PanStepActor.system
            for step in before_cutover
        )
        # No one is asked to authorize a transfer that isn't happening.
        enqueue.assert_not_called()

    @pytest.mark.auth
    async def test_lemon_squeezy_starts_on_requesting_the_copy(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await self._prepared(
            mocker,
            session,
            save_fixture,
            organization,
            product,
            cards_on_polar=set(),
        )
        migration.source_platform = MerchantMigrationSourcePlatform.lemon_squeezy
        await save_fixture(migration)
        with pytest.raises(PanTransferNotReady):
            await service.start_pan_transfer(session, auth_subject, migration.id)

        migration.step = MerchantMigrationStep.set_up_benefits
        await save_fixture(migration)
        checklist = await service.start_pan_transfer(
            session, auth_subject, migration.id
        )

        assert checklist.current_step_key == "request_copy"

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("earlier_store_id", "earlier_until", "expected_step"),
        [
            pytest.param("store_1", STEP_VERIFY_CARDS, STEP_VERIFY_CARDS, id="copied"),
            pytest.param(
                "store_2", STEP_VERIFY_CARDS, "request_copy", id="other store"
            ),
            pytest.param("store_1", "stripe_copy", "request_copy", id="copy pending"),
        ],
    )
    async def test_lemon_squeezy_reuses_an_earlier_copy_of_the_store(
        self,
        earlier_store_id: str,
        earlier_until: str,
        expected_step: str,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")
        earlier = MerchantMigration(
            organization=organization,
            source_platform=MerchantMigrationSourcePlatform.lemon_squeezy,
            step=MerchantMigrationStep.copy_cards,
            source_credentials={"store_id": earlier_store_id},
        )
        earlier.pan_transfer_steps = pan_steps_until(
            earlier.pan_transfer_method, earlier_until
        )
        await save_fixture(earlier)
        migration = await self._prepared(
            mocker,
            session,
            save_fixture,
            organization,
            product,
            cards_on_polar=set(),
        )
        migration.source_platform = MerchantMigrationSourcePlatform.lemon_squeezy
        migration.source_credentials = {"store_id": "store_1"}
        migration.step = MerchantMigrationStep.set_up_benefits
        await save_fixture(migration)

        checklist = await service.start_pan_transfer(
            session, auth_subject, migration.id
        )

        assert checklist.current_step_key == expected_step
        verify_queued = any(
            call.args == ("merchant_migration.verify_cards",)
            for call in enqueue.call_args_list
        )
        assert verify_queued == (expected_step == STEP_VERIFY_CARDS)

    @pytest.mark.auth
    async def test_lemon_squeezy_refuses_in_sandbox(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        mocker.patch.object(settings, "ENV", Environment.sandbox)
        migration = await self._prepared(
            mocker,
            session,
            save_fixture,
            organization,
            product,
            cards_on_polar=set(),
        )
        migration.source_platform = MerchantMigrationSourcePlatform.lemon_squeezy
        migration.step = MerchantMigrationStep.set_up_benefits
        await save_fixture(migration)

        with pytest.raises(ProviderCopyUnavailableInSandbox):
            await service.start_pan_transfer(session, auth_subject, migration.id)

        await session.refresh(migration)
        assert migration.pan_transfer_steps == []

    @pytest.mark.auth
    async def test_lemon_squeezy_refuses_after_failed_benefits(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await self._prepared(
            mocker,
            session,
            save_fixture,
            organization,
            product,
            cards_on_polar=set(),
        )
        migration.source_platform = MerchantMigrationSourcePlatform.lemon_squeezy
        migration.step = MerchantMigrationStep.set_up_benefits
        migration.operation = MerchantMigrationOperation(
            kind=MerchantMigrationOperationKind.benefits,
            status=MerchantMigrationOperationStatus.failed,
        )
        await save_fixture(migration)

        with pytest.raises(BenefitsNotReady):
            await service.start_pan_transfer(session, auth_subject, migration.id)

    @pytest.mark.auth
    @pytest.mark.parametrize("stalled", [False, True])
    async def test_refuses_while_an_import_runs(
        self,
        stalled: bool,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await self._prepared(
            mocker,
            session,
            save_fixture,
            organization,
            product,
            cards_on_polar={"sub_1", "sub_2"},
        )
        migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running,
            kind=MerchantMigrationOperationKind.import_catalog,
            last_progress_at=utc_now()
            - (STALL_THRESHOLD * 2 if stalled else timedelta()),
        )
        await save_fixture(migration)

        with pytest.raises(MigrationOperationInProgress):
            await service.start_pan_transfer(session, auth_subject, migration.id)

    @pytest.mark.auth
    async def test_keeps_the_checklist_while_a_card_is_missing(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await self._prepared(
            mocker,
            session,
            save_fixture,
            organization,
            product,
            cards_on_polar={"sub_1"},
        )

        checklist = await service.start_pan_transfer(
            session, auth_subject, migration.id
        )
        await session.flush()

        assert checklist.current_step_key == "start_copy"
        await session.refresh(migration)
        assert migration.step == MerchantMigrationStep.copy_cards


@pytest.mark.anyio
class TestStreamCustomerIdsToCopy:
    @pytest.mark.auth
    async def test_lists_taken_over_customers_whose_card_is_still_missing(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        earlier = await build_connected_migration(save_fixture, organization)
        later = await build_connected_migration(save_fixture, organization)
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        for source_id in ("sub_moved", "sub_missing"):
            subscription = await _imported_subscription(
                save_fixture,
                earlier,
                organization,
                product,
                source_id=source_id,
                email=f"{source_id}@example.com",
                payment_method=CanonicalPaymentMethod(
                    source_id=f"pm_{source_id}",
                    type=CanonicalPaymentMethodType.card,
                ),
            )
            await record_repository.update(
                subscription,
                update_dict={"merchant_migration_id": later.id},
                flush=True,
            )
        customer = await CustomerRepository.from_session(
            session
        ).get_by_email_and_organization("sub_moved@example.com", organization.id)
        assert customer is not None
        await create_payment_method(save_fixture, customer, processor_id="pm_sub_moved")
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=later,
                organization=organization,
                type=MerchantMigrationRecordType.customer,
                status=MerchantMigrationRecordStatus.imported,
                source_id="cus_own",
                canonical={},
            )
        )

        source_ids = await service.stream_imported_customer_source_ids(
            session, auth_subject, later.id
        )

        assert [source_id async for source_id in source_ids] == [
            "cus_own",
            "cus_sub_missing",
        ]

    @pytest.mark.auth
    async def test_drops_its_own_customers_whose_card_is_on_polar(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        for source_id in ("sub_moved", "sub_missing"):
            await _imported_subscription(
                save_fixture,
                migration,
                organization,
                product,
                source_id=source_id,
                email=f"{source_id}@example.com",
                payment_method=CanonicalPaymentMethod(
                    source_id=f"pm_{source_id}",
                    type=CanonicalPaymentMethodType.card,
                ),
            )
        customer = await CustomerRepository.from_session(
            session
        ).get_by_email_and_organization("sub_moved@example.com", organization.id)
        assert customer is not None
        await create_payment_method(save_fixture, customer, processor_id="pm_sub_moved")

        source_ids = await service.stream_imported_customer_source_ids(
            session, auth_subject, migration.id
        )

        # Imported here and still missing a card: listed once, not twice.
        assert [source_id async for source_id in source_ids] == ["cus_sub_missing"]


@pytest.mark.anyio
class TestRunCutover:
    async def test_moves_one_then_reenqueues(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")
        runner = _fake_cutover(mocker)
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_MOVE_SUBSCRIPTIONS
        )
        migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running
        )
        await save_fixture(migration)
        first = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_1",
            email="1@example.com",
        )
        await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_2",
            email="2@example.com",
        )

        await service.run_cutover(session, migration.id)

        await session.flush()
        await session.refresh(first)
        # One subscription per run, and it hands off to the next.
        assert runner.run.await_count == 1
        assert first.cutover_status == MerchantMigrationCutoverStatus.moved
        enqueue.assert_called_once_with(
            "merchant_migration.cutover", merchant_migration_id=migration.id
        )

    async def test_finishes_when_nothing_is_left(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        _fake_cutover(mocker)
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_MOVE_SUBSCRIPTIONS
        )
        migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running
        )
        await save_fixture(migration)
        settled = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_done",
            email="done@example.com",
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        await record_repository.update(
            settled,
            update_dict={"cutover_status": MerchantMigrationCutoverStatus.moved},
            flush=True,
        )

        await service.run_cutover(session, migration.id)

        await session.flush()
        await session.refresh(migration)
        assert service._step_completed(migration, STEP_MOVE_SUBSCRIPTIONS)
        assert migration.step == MerchantMigrationStep.completed
        assert "api_key_encrypted" not in migration.source_credentials
        assert migration.source_credentials["stripe_user_id"] is not None
        assert migration.operation is not None
        assert migration.operation.status == MerchantMigrationOperationStatus.done

    async def test_honours_the_selection(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        runner = _fake_cutover(mocker)
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_MOVE_SUBSCRIPTIONS
        )
        picked = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_picked",
            email="picked@example.com",
        )
        untouched = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_untouched",
            email="untouched@example.com",
        )
        migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running,
            selection=MerchantMigrationOperationSelection(record_ids=[picked.id]),
        )
        await save_fixture(migration)

        # Run until the selected subset is exhausted.
        await service.run_cutover(session, migration.id)
        await session.flush()
        await service.run_cutover(session, migration.id)
        await session.flush()

        await session.refresh(picked)
        await session.refresh(untouched)
        await session.refresh(migration)
        assert runner.run.await_count == 1
        assert picked.cutover_status == MerchantMigrationCutoverStatus.moved
        # Outside the selection: never looked at.
        assert untouched.cutover_status is None
        assert migration.operation is not None
        assert migration.operation.status == MerchantMigrationOperationStatus.done
        # Still to switch, so the migration isn't finished and keeps its key.
        assert migration.step != MerchantMigrationStep.completed
        assert migration.source_credentials["api_key_encrypted"]

    async def test_a_later_switch_of_the_rest_finishes(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        runner = _fake_cutover(mocker)
        migration = await build_connected_migration(save_fixture, organization)
        migration.step = MerchantMigrationStep.activate_subscriptions
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, None
        )
        migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running
        )
        await save_fixture(migration)
        moved = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_moved",
            email="moved@example.com",
        )
        await MerchantMigrationRecordRepository.from_session(session).update(
            moved,
            update_dict={"cutover_status": MerchantMigrationCutoverStatus.moved},
            flush=True,
        )
        await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_rest",
            email="rest@example.com",
        )

        await service.run_cutover(session, migration.id)
        await session.flush()
        await service.run_cutover(session, migration.id)
        await session.flush()

        await session.refresh(migration)
        assert runner.run.await_count == 1
        assert migration.step == MerchantMigrationStep.completed
        assert "api_key_encrypted" not in migration.source_credentials

    async def test_skips_when_renewals_disabled(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        runner = _fake_cutover(mocker)
        organization.capabilities = {**STATUS_CAPABILITIES[OrganizationStatus.CREATED]}
        await save_fixture(organization)
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_MOVE_SUBSCRIPTIONS
        )
        migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running
        )
        await save_fixture(migration)
        record = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_1",
            email="1@example.com",
        )

        await service.run_cutover(session, migration.id)

        await session.refresh(record)
        await session.refresh(migration)
        # Nothing on the source is touched while the org can't bill renewals.
        assert runner.run.await_count == 0
        assert record.cutover_status is None
        assert migration.operation is not None
        assert migration.operation.status == MerchantMigrationOperationStatus.failed
        assert migration.operation.error is not None

    async def test_does_not_finish_while_another_worker_holds_the_lock(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        runner = _fake_cutover(mocker)
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_MOVE_SUBSCRIPTIONS
        )
        migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running
        )
        await save_fixture(migration)
        await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_1",
            email="1@example.com",
        )

        record_repository = MerchantMigrationRecordRepository.from_session(session)
        mocker.patch.object(
            record_repository,
            "get_next_cutover_candidate",
            return_value=None,
        )
        mocker.patch.object(
            record_repository,
            "has_pending_cutover_candidates",
            return_value=True,
        )
        mocker.patch.object(
            MerchantMigrationRecordRepository,
            "from_session",
            return_value=record_repository,
        )

        await service.run_cutover(session, migration.id)

        await session.refresh(migration)
        assert runner.run.await_count == 0
        assert migration.operation.status == MerchantMigrationOperationStatus.running
        assert migration.step != MerchantMigrationStep.completed

    async def test_skips_when_operation_is_terminal(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        runner = _fake_cutover(mocker)
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_MOVE_SUBSCRIPTIONS
        )
        migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.failed,
            error="Switch stalled with no progress; start it again to resume.",
        )
        await save_fixture(migration)
        await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_1",
            email="1@example.com",
        )

        await service.run_cutover(session, migration.id)

        assert runner.run.await_count == 0

    async def test_fails_a_stalled_switch_without_resuming(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")
        runner = _fake_cutover(mocker)
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_MOVE_SUBSCRIPTIONS
        )
        migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running,
            last_progress_at=utc_now() - STALL_THRESHOLD - timedelta(minutes=1),
        )
        await save_fixture(migration)
        await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_1",
            email="1@example.com",
        )

        await service.run_cutover(session, migration.id)

        await session.flush()
        await session.refresh(migration)
        assert runner.run.await_count == 0
        enqueue.assert_not_called()
        assert migration.operation is not None
        assert migration.operation.status == MerchantMigrationOperationStatus.failed

    async def test_keeps_a_restart_that_landed_after_loading_the_stall(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")
        runner = _fake_cutover(mocker)
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_MOVE_SUBSCRIPTIONS
        )
        migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running,
            last_progress_at=utc_now() - STALL_THRESHOLD - timedelta(minutes=1),
        )
        await save_fixture(migration)
        restarted = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running,
            kind=MerchantMigrationOperationKind.cutover,
            last_progress_at=utc_now(),
        )

        refresh_for_update = MerchantMigrationRepository.refresh_for_update

        async def restart_then_lock(
            repository: MerchantMigrationRepository,
            locked: MerchantMigration,
        ) -> None:
            await session.execute(
                update(MerchantMigration)
                .where(MerchantMigration.id == locked.id)
                .values(operation=restarted)
            )
            await refresh_for_update(repository, locked)

        mocker.patch.object(
            MerchantMigrationRepository, "refresh_for_update", restart_then_lock
        )

        await service.run_cutover(session, migration.id)

        await session.flush()
        await session.refresh(migration)
        assert runner.run.await_count == 0
        enqueue.assert_not_called()
        assert migration.operation is not None
        assert migration.operation.status == MerchantMigrationOperationStatus.running
        assert migration.operation.stalled is False


@pytest.mark.anyio
class TestGetCutoverReport:
    @pytest.mark.auth
    async def test_counts_the_imported_subscriptions(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_CUTOVER
        )
        await save_fixture(migration)
        moved = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_moved",
            email="moved@example.com",
        )
        await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_pending",
            email="pending@example.com",
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        await record_repository.update(
            moved,
            update_dict={"cutover_status": MerchantMigrationCutoverStatus.moved},
            flush=True,
        )

        report = await service.get_cutover_report(session, auth_subject, migration.id)

        assert report.total == 2
        assert report.moved == 1
        assert report.pending == 1
        assert report.started is False

    @pytest.mark.auth
    async def test_counts_card_statuses_of_what_has_not_switched(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        for source_id, country, cutover_status in [
            ("sub_ready", "US", None),
            ("sub_india", "IN", None),
            ("sub_moved", "IN", MerchantMigrationCutoverStatus.moved),
            ("sub_none", None, None),
        ]:
            record = await _imported_subscription(
                save_fixture,
                migration,
                organization,
                product,
                source_id=source_id,
                email=f"{source_id}@example.com",
            )
            if country is not None:
                customer = await CustomerRepository.from_session(
                    session
                ).get_by_email_and_organization(
                    f"{source_id}@example.com", organization.id
                )
                assert customer is not None
                await create_payment_method(
                    save_fixture,
                    customer,
                    processor_id=f"pm_{source_id}",
                    method_metadata={"country": country},
                )
            await record_repository.update(
                record, update_dict={"cutover_status": cutover_status}, flush=True
            )

        report = await service.get_cutover_report(session, auth_subject, migration.id)

        assert {entry.status: entry.count for entry in report.card_statuses} == {
            MerchantMigrationCardStatus.ready: 1,
            MerchantMigrationCardStatus.india_card: 1,
            MerchantMigrationCardStatus.no_card: 1,
        }

    @pytest.mark.auth
    async def test_counts_all_imports_even_with_a_selection(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_CUTOVER
        )
        picked = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_picked",
            email="picked@example.com",
        )
        await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_outside",
            email="outside@example.com",
        )
        migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running,
            selection=MerchantMigrationOperationSelection(record_ids=[picked.id]),
        )
        await save_fixture(migration)

        report = await service.get_cutover_report(session, auth_subject, migration.id)

        # The picker lists every imported subscription; tab counts must match.
        assert report.total == 2
        assert report.pending == 2

    @pytest.mark.auth
    async def test_reports_a_stalled_switch_stopped_without_writing(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, STEP_MOVE_SUBSCRIPTIONS
        )
        migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running,
            last_progress_at=utc_now() - STALL_THRESHOLD - timedelta(minutes=1),
        )
        await save_fixture(migration)

        report = await service.get_cutover_report(session, auth_subject, migration.id)

        await session.refresh(migration)
        assert report.running is False
        assert report.completed is True
        assert migration.operation is not None
        assert migration.operation.status == MerchantMigrationOperationStatus.running


class TestNextRenewal:
    @pytest.mark.parametrize(
        ("period_end", "interval", "count", "anchor_day", "expected"),
        [
            pytest.param(
                datetime(2027, 1, 8, tzinfo=UTC),
                RecurringInterval.month,
                1,
                8,
                datetime(2027, 1, 8, tzinfo=UTC),
                id="still ahead",
            ),
            pytest.param(
                datetime(2026, 10, 8, tzinfo=UTC),
                RecurringInterval.month,
                1,
                8,
                datetime(2027, 1, 8, tzinfo=UTC),
                id="several renewals behind",
            ),
            pytest.param(
                datetime(2026, 11, 30, tzinfo=UTC),
                RecurringInterval.month,
                1,
                31,
                datetime(2026, 12, 31, tzinfo=UTC),
                id="keeps a month-end anchor",
            ),
            pytest.param(
                datetime(2026, 9, 8, tzinfo=UTC),
                RecurringInterval.month,
                3,
                8,
                datetime(2027, 3, 8, tzinfo=UTC),
                id="quarterly",
            ),
        ],
    )
    def test_rolls_forward(
        self,
        period_end: datetime,
        interval: RecurringInterval,
        count: int,
        anchor_day: int,
        expected: datetime,
    ) -> None:
        now = datetime(2026, 12, 13, tzinfo=UTC)
        assert _next_renewal(period_end, interval, count, anchor_day, now) == expected


@pytest.mark.anyio
class TestListRecordsCutover:
    @pytest.mark.auth
    async def test_carries_cutover_fields_and_coverage(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        await save_fixture(migration)
        record = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_1",
            email="a@example.com",
        )
        customer = await CustomerRepository.from_session(
            session
        ).get_by_email_and_organization("a@example.com", organization.id)
        assert customer is not None
        await create_payment_method(save_fixture, customer, processor_id="pm_1")
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        await record_repository.update(
            record,
            update_dict={
                "cutover_status": MerchantMigrationCutoverStatus.skipped,
                "cutover_error": "Renews too soon.",
            },
            flush=True,
        )

        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            pagination=PaginationParams(page=1, limit=50),
        )

        assert len(items) == 1
        item = items[0]
        assert item.cutover_status == MerchantMigrationCutoverStatus.skipped
        assert item.cutover_error == "Renews too soon."
        assert item.has_payment_method is True
        assert item.renews_at is not None

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("cancel_at_period_end", "cancel_at", "expected"),
        [
            (False, None, datetime(2027, 1, 8, tzinfo=UTC)),
            (True, None, datetime(2026, 12, 8, tzinfo=UTC)),
            (
                False,
                datetime(2026, 12, 20, tzinfo=UTC),
                datetime(2026, 12, 8, tzinfo=UTC),
            ),
        ],
    )
    async def test_rolls_a_past_renewal_forward(
        self,
        cancel_at_period_end: bool,
        cancel_at: datetime | None,
        expected: datetime,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        record = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_1",
            email="a@example.com",
        )
        staged = _canonical_subscription(source_id="sub_1", payment_method=None)
        staged.current_period_start = datetime(2026, 11, 8, tzinfo=UTC)
        staged.current_period_end = datetime(2026, 12, 8, tzinfo=UTC)
        staged.cancel_at_period_end = cancel_at_period_end
        staged.cancel_at = cancel_at
        record.canonical = serialize(staged)
        await save_fixture(record)

        with time_machine.travel(datetime(2026, 12, 13, tzinfo=UTC), tick=False):
            items, _ = await service.list_records(
                session,
                auth_subject,
                migration.id,
                entity=PrecheckEntity.subscriptions,
                status=None,
                pagination=PaginationParams(page=1, limit=50),
            )

        assert items[0].renews_at == expected

    @pytest.mark.auth
    async def test_reads_the_status_of_the_card_it_would_charge(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        for source_id, cards in [
            ("sub_ready", [{"country": "US"}]),
            ("sub_india", [{"country": "US"}, {"country": "IN"}]),
            ("sub_none", []),
        ]:
            await _imported_subscription(
                save_fixture,
                migration,
                organization,
                product,
                source_id=source_id,
                email=f"{source_id}@example.com",
            )
            customer = await CustomerRepository.from_session(
                session
            ).get_by_email_and_organization(f"{source_id}@example.com", organization.id)
            assert customer is not None
            for index, method_metadata in enumerate(cards):
                payment_method = await create_payment_method(
                    save_fixture,
                    customer,
                    processor_id=f"pm_{source_id}_{index}",
                    method_metadata=method_metadata,
                )
            if cards:
                customer.default_payment_method = payment_method
                await save_fixture(customer)

        items, _ = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            pagination=PaginationParams(page=1, limit=50),
        )

        assert {
            item.source_id: (item.card_status, item.has_payment_method)
            for item in items
        } == {
            "sub_ready": (MerchantMigrationCardStatus.ready, True),
            "sub_india": (MerchantMigrationCardStatus.india_card, False),
            "sub_none": (MerchantMigrationCardStatus.no_card, False),
        }

    @pytest.mark.auth
    async def test_filters_on_cutover_status(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)
        await save_fixture(migration)
        skipped = await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_skipped",
            email="skipped@example.com",
        )
        await _imported_subscription(
            save_fixture,
            migration,
            organization,
            product,
            source_id="sub_pending",
            email="pending@example.com",
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        await record_repository.update(
            skipped,
            update_dict={"cutover_status": MerchantMigrationCutoverStatus.skipped},
            flush=True,
        )

        items, count = await service.list_records(
            session,
            auth_subject,
            migration.id,
            entity=PrecheckEntity.subscriptions,
            status=None,
            cutover_status=MerchantMigrationCutoverStatus.skipped,
            pagination=PaginationParams(page=1, limit=50),
        )

        assert count == 1
        assert items[0].source_id == "sub_skipped"


def _license_benefit() -> CanonicalBenefit:
    return CanonicalBenefit(
        source_id="1:license_keys:3:1:year",
        kind="license_keys",
        description="Pro license key",
        product_source_ids=["prod_1:month:1", "variant_lifetime"],
        license_keys=CanonicalLicenseKeySettings(
            activation_limit=3, expires_ttl=1, expires_timeframe="year"
        ),
    )


def _file_benefit(*file_names: str) -> CanonicalBenefit:
    return CanonicalBenefit(
        source_id="1:downloadables:10",
        kind="downloadables",
        description="Sample pack",
        product_source_ids=["variant_lifetime"],
        files=[
            CanonicalBenefitFile(source_id=name, name=name, size=4)
            for name in file_names
        ],
    )


async def _uploaded_file(
    save_fixture: SaveFixture, organization: Organization, name: str
) -> File:
    file_id = uuid4()
    file = File(
        id=file_id,
        organization=organization,
        name=name,
        path=f"downloadable/{organization.id}/{file_id}/{name}",
        mime_type="application/octet-stream",
        size=4,
        service=FileServiceTypes.downloadable,
        is_uploaded=True,
        is_enabled=True,
    )
    await save_fixture(file)
    return file


@pytest.fixture
def failing_downloads(mocker: MockerFixture) -> dict[str, int]:
    """Files named in the returned dict answer with that status; the rest
    download."""
    failing: dict[str, int] = {}

    async def download(url: str, buffer: IO[bytes]) -> tuple[int, Any]:
        status = failing.get(url.rsplit("/", 1)[-1])
        if status is not None:
            raise FileCopyFailed(status)
        buffer.write(b"data")
        return 4, hashlib.sha256(b"data")

    mocker.patch("polar.merchant_migration.benefits._download", new=download)
    s3 = mocker.Mock()
    s3.get_head_or_raise.return_value = {}
    mocker.patch.dict(S3_SERVICES, {FileServiceTypes.downloadable: s3})
    return failing


async def _lemon_squeezy_imported_migration(
    mocker: MockerFixture,
    session: AsyncSession,
    save_fixture: SaveFixture,
    auth_subject: AuthSubject[User],
    organization: Organization,
    *,
    step: MerchantMigrationStep | None = None,
) -> MerchantMigration:
    migration = await _staged_migration(
        mocker, session, save_fixture, auth_subject, organization
    )
    await _import_catalog(session, auth_subject, migration.id)
    migration.source_platform = MerchantMigrationSourcePlatform.lemon_squeezy
    migration.source_credentials = {**migration.source_credentials, "store_id": "1"}
    if step is not None:
        migration.step = step
    await save_fixture(migration)
    await MerchantMigrationRecordRepository.from_session(session).upsert(
        migration, organization, _license_benefit()
    )
    return migration


def _run(migration: MerchantMigration) -> str:
    assert migration.operation is not None
    return str((migration.operation.cursor or {})["run"])


def _benefits_adapter(
    mocker: MockerFixture, purchases: list[CanonicalPurchase] | None = None
) -> Any:
    adapter = mocker.Mock(spec=LemonSqueezyAdapter)
    adapter.list_purchases = mocker.AsyncMock(return_value=(purchases or [], False))
    adapter.file_download_url = mocker.AsyncMock(
        side_effect=lambda file_source_id: f"https://files.test/{file_source_id}"
    )
    mocker.patch.object(
        service, "_benefits_adapter", new=mocker.AsyncMock(return_value=adapter)
    )
    return adapter


@pytest.mark.anyio
class TestExecutePastPurchases:
    @pytest.mark.auth
    async def test_grants_buyers_the_migration_left_out(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        redis: Redis,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        _benefits_adapter(
            mocker,
            purchases=[
                CanonicalPurchase(
                    source_id="order_1",
                    product_source_id="variant_lifetime",
                    email="bob@example.com",
                    name="Bob",
                    license_key=CanonicalLicenseKey(key="KEY-BOB", activations=[]),
                )
            ],
        )
        enqueue = mocker.patch("polar.merchant_migration.service.enqueue_job")
        mocker.patch("polar.benefit.grant.service.enqueue_job")
        mocker.patch("polar.merchant_migration.benefits.enqueue_job")
        await service.set_up_benefits(
            session,
            auth_subject,
            migration.id,
            MerchantMigrationBenefitsCreate(ids=["1:license_keys:3:1:year"]),
        )
        for _ in range(5):
            await service.execute_benefits(
                session, redis, migration.id, _run(migration)
            )
        enqueue.reset_mock()

        await service.execute_past_purchases(session, redis, migration.id, 1)

        benefit = await BenefitRepository.from_session(
            session
        ).get_by_external_id_and_organization(
            "lemon_squeezy:1:license_keys:3:1:year", organization.id
        )
        assert benefit is not None
        result = await session.execute(
            select(BenefitGrant).where(BenefitGrant.benefit_id == benefit.id)
        )
        [grant] = result.scalars().all()
        assert dict(grant.properties) == {"user_provided_key": "KEY-BOB"}
        enqueue.assert_not_called()


class TestQueuePastPurchases:
    def test_needs_the_source_key(
        self, benefits_only_migration: MerchantMigration
    ) -> None:
        benefits_only_migration.source_credentials = {"store_id": "1"}

        with pytest.raises(SourceNotConnected):
            service.queue_past_purchases(benefits_only_migration)


@pytest.fixture
async def benefits_only_migration(
    save_fixture: SaveFixture, organization: Organization
) -> MerchantMigration:
    migration = MerchantMigration(
        organization=organization,
        source_platform=MerchantMigrationSourcePlatform.lemon_squeezy,
        step=MerchantMigrationStep.set_up_benefits,
        source_credentials={"api_key_encrypted": "encrypted", "store_id": "1"},
    )
    await save_fixture(migration)
    return migration


@pytest.mark.anyio
class TestFinishWithoutSubscriptions:
    @pytest.mark.auth
    async def test_completes_and_drops_the_key(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        benefits_only_migration: MerchantMigration,
    ) -> None:
        finished = await service.finish_without_subscriptions(
            session, auth_subject, benefits_only_migration.id
        )

        assert finished.step == MerchantMigrationStep.completed
        assert "api_key_encrypted" not in finished.source_credentials

    @pytest.mark.auth
    async def test_refuses_with_subscriptions_to_move(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker,
            session,
            save_fixture,
            auth_subject,
            organization,
            step=MerchantMigrationStep.set_up_benefits,
        )

        with pytest.raises(MigrationNotFinishable):
            await service.finish_without_subscriptions(
                session, auth_subject, migration.id
            )

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("step", "error"),
        [
            (MerchantMigrationStep.create_catalog, BenefitsNotReady),
            (MerchantMigrationStep.completed, MigrationNotFinishable),
        ],
    )
    async def test_refuses_outside_the_benefits_step(
        self,
        step: MerchantMigrationStep,
        error: type[Exception],
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        benefits_only_migration: MerchantMigration,
    ) -> None:
        benefits_only_migration.step = step
        await save_fixture(benefits_only_migration)

        with pytest.raises(error):
            await service.finish_without_subscriptions(
                session, auth_subject, benefits_only_migration.id
            )

    @pytest.mark.auth
    async def test_refuses_while_benefits_are_running(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        benefits_only_migration: MerchantMigration,
    ) -> None:
        benefits_only_migration.operation = MerchantMigrationOperation(
            status=MerchantMigrationOperationStatus.running,
            kind=MerchantMigrationOperationKind.benefits,
            last_progress_at=utc_now(),
        )
        await save_fixture(benefits_only_migration)

        with pytest.raises(MigrationOperationInProgress):
            await service.finish_without_subscriptions(
                session, auth_subject, benefits_only_migration.id
            )


@pytest.mark.anyio
class TestAddMissingFile:
    async def _failed_file_benefit(
        self,
        session: AsyncSession,
        migration: MerchantMigration,
        organization: Organization,
        *file_names: str,
        created: Benefit | None = None,
    ) -> MerchantMigrationRecord:
        repository = MerchantMigrationRecordRepository.from_session(session)
        record = await repository.upsert(
            migration,
            organization,
            replace(_file_benefit(*file_names), product_source_ids=["prod_1:month:1"]),
        )
        return await repository.update(
            record,
            update_dict={
                "status": MerchantMigrationRecordStatus.failed,
                "target_id": created.id if created else None,
                "error": "Couldn't copy",
            },
        )

    @pytest.mark.auth
    async def test_adds_the_file_and_imports_the_record_once_none_lacks(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch("polar.benefit.service.enqueue_job")
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        copied = await _uploaded_file(save_fixture, organization, "manual.pdf")
        created = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.downloadables,
            properties={"archived": {}, "files": [str(copied.id)]},
            external_id="lemon_squeezy:1:downloadables:10",
        )
        record = await self._failed_file_benefit(
            session,
            migration,
            organization,
            "manual.pdf",
            "pack.zip",
            "bonus.mp3",
            created=created,
        )
        pack = await _uploaded_file(save_fixture, organization, "pack.zip")
        bonus = await _uploaded_file(save_fixture, organization, "bonus.mp3")

        first = await service.add_missing_file(
            session,
            redis,
            auth_subject,
            migration.id,
            MerchantMigrationMissingFileAdd(id="1:downloadables:10", file_id=pack.id),
        )
        assert first.items[1].missing_files == ["bonus.mp3"]

        last = await service.add_missing_file(
            session,
            redis,
            auth_subject,
            migration.id,
            MerchantMigrationMissingFileAdd(id="1:downloadables:10", file_id=bonus.id),
        )

        assert last.items[1].missing_files == []
        assert record.status == MerchantMigrationRecordStatus.imported
        assert record.error is None
        assert [
            str(file_id)
            for file_id in cast(BenefitDownloadablesProperties, created.properties)[
                "files"
            ]
        ] == [str(copied.id), str(pack.id), str(bonus.id)]

    @pytest.mark.auth
    async def test_creates_a_benefit_that_wasnt_created_on_its_products(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch("polar.benefit.service.enqueue_job")
        mocker.patch("polar.product.service.enqueue_job")
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        record = await self._failed_file_benefit(
            session, migration, organization, "pack.zip"
        )
        pack = await _uploaded_file(save_fixture, organization, "pack.zip")

        listed = await service.add_missing_file(
            session,
            redis,
            auth_subject,
            migration.id,
            MerchantMigrationMissingFileAdd(id="1:downloadables:10", file_id=pack.id),
        )

        benefit = await BenefitRepository.from_session(
            session
        ).get_by_external_id_and_organization(
            "lemon_squeezy:1:downloadables:10", organization.id
        )
        assert benefit is not None
        assert listed.items[1].benefit_id == benefit.id
        assert listed.items[1].missing_files == []
        assert record.target_id == benefit.id
        assert record.status == MerchantMigrationRecordStatus.imported
        attached = await session.execute(
            select(ProductBenefit.product_id).where(
                ProductBenefit.benefit_id == benefit.id
            )
        )
        assert [product.id for product in listed.items[1].products] == list(
            attached.scalars().all()
        )
        assert listed.items[1].products

    @pytest.mark.auth
    @pytest.mark.parametrize("file_name", ["renamed.zip", "manual.pdf"])
    async def test_refuses_a_file_the_benefit_doesnt_lack(
        self,
        file_name: str,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        copied = await _uploaded_file(save_fixture, organization, "manual.pdf")
        created = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.downloadables,
            properties={"archived": {}, "files": [str(copied.id)]},
            external_id="lemon_squeezy:1:downloadables:10",
        )
        await self._failed_file_benefit(
            session, migration, organization, "manual.pdf", "pack.zip", created=created
        )
        upload = await _uploaded_file(save_fixture, organization, file_name)

        with pytest.raises(MissingFileNotAccepted):
            await service.add_missing_file(
                session,
                redis,
                auth_subject,
                migration.id,
                MerchantMigrationMissingFileAdd(
                    id="1:downloadables:10", file_id=upload.id
                ),
            )

    @pytest.mark.auth
    async def test_refuses_a_file_buyers_cant_download(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        await self._failed_file_benefit(session, migration, organization, "pack.zip")
        pack = await _uploaded_file(save_fixture, organization, "pack.zip")
        pack.flagged_malicious_at = utc_now()
        await save_fixture(pack)

        with pytest.raises(MissingFileNotAccepted):
            await service.add_missing_file(
                session,
                redis,
                auth_subject,
                migration.id,
                MerchantMigrationMissingFileAdd(
                    id="1:downloadables:10", file_id=pack.id
                ),
            )

    @pytest.mark.auth
    async def test_refuses_a_benefit_a_created_sibling_already_covers(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        await MerchantMigrationRecordRepository.from_session(session).upsert(
            migration,
            organization,
            replace(
                _file_benefit("manual.pdf"),
                source_id="1:downloadables:11",
                product_source_ids=["prod_1:month:1"],
            ),
        )
        await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.downloadables,
            external_id="lemon_squeezy:1:downloadables:11",
        )
        await self._failed_file_benefit(session, migration, organization, "pack.zip")
        pack = await _uploaded_file(save_fixture, organization, "pack.zip")

        with pytest.raises(MissingFileNotAccepted):
            await service.add_missing_file(
                session,
                redis,
                auth_subject,
                migration.id,
                MerchantMigrationMissingFileAdd(
                    id="1:downloadables:10", file_id=pack.id
                ),
            )


@pytest.mark.anyio
class TestGetBenefits:
    @pytest.mark.auth
    async def test_lists_what_precheck_staged(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )

        listed = await service.get_benefits(session, auth_subject, migration.id)

        assert [item.id for item in listed.items] == ["1:license_keys:3:1:year"]
        assert listed.items[0].type == "license_keys"
        assert listed.items[0].activation_limit == 3
        assert listed.items[0].benefit_id is None

    @pytest.mark.auth
    async def test_keeps_benefits_an_earlier_migration_created(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        earlier = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        record = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.benefit,
            source_id="1:license_keys:3:1:year",
        )
        assert record is not None
        record.status = MerchantMigrationRecordStatus.imported
        await save_fixture(record)
        earlier.step = MerchantMigrationStep.closed
        await save_fixture(earlier)
        later = MerchantMigration(
            organization=organization,
            source_platform=MerchantMigrationSourcePlatform.lemon_squeezy,
            step=MerchantMigrationStep.set_up_benefits,
            source_credentials={"store_id": "1"},
        )
        await save_fixture(later)

        listed = await service.get_benefits(session, auth_subject, later.id)

        assert [item.id for item in listed.items] == ["1:license_keys:3:1:year"]

    @pytest.mark.auth
    async def test_leaves_out_a_split_of_a_created_benefit(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        created = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.license_keys,
            properties={"prefix": None, "expires": None, "activations": None},
            external_id="lemon_squeezy:1:license_keys:3:1:year",
        )
        repository = MerchantMigrationRecordRepository.from_session(session)
        for staged in (
            CanonicalBenefit(
                source_id="1:license_keys:3:variant_lifetime:3:1:year",
                kind="license_keys",
                description="Pro - Lifetime license key",
                product_source_ids=["variant_lifetime"],
                license_keys=CanonicalLicenseKeySettings(
                    activation_limit=3, expires_ttl=1, expires_timeframe="year"
                ),
            ),
            _file_benefit("pack.zip"),
        ):
            await repository.upsert(migration, organization, staged)

        listed = await service.get_benefits(session, auth_subject, migration.id)

        assert [(item.id, item.benefit_id) for item in listed.items] == [
            ("1:license_keys:3:1:year", created.id),
            ("1:downloadables:10", None),
        ]

    @pytest.mark.auth
    async def test_lists_every_file_of_a_benefit_that_wasnt_created(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        repository = MerchantMigrationRecordRepository.from_session(session)
        record = await repository.upsert(
            migration, organization, _file_benefit("pack.zip", "manual.pdf")
        )
        await repository.update(
            record, update_dict={"status": MerchantMigrationRecordStatus.failed}
        )

        listed = await service.get_benefits(session, auth_subject, migration.id)

        assert {item.id: item.missing_files for item in listed.items} == {
            "1:license_keys:3:1:year": [],
            "1:downloadables:10": ["pack.zip", "manual.pdf"],
        }

    @pytest.mark.auth
    async def test_drops_a_missing_file_once_the_merchant_uploads_it(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        files = [
            await _uploaded_file(save_fixture, organization, name)
            for name in ("manual.pdf", "pack.zip")
        ]
        created = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.downloadables,
            properties={"archived": {}, "files": [str(files[0].id)]},
            external_id="lemon_squeezy:1:downloadables:10",
        )
        repository = MerchantMigrationRecordRepository.from_session(session)
        record = await repository.upsert(
            migration,
            organization,
            _file_benefit("pack.zip", "manual.pdf", "bonus.mp3"),
        )
        await repository.update(
            record,
            update_dict={
                "status": MerchantMigrationRecordStatus.failed,
                "target_id": created.id,
            },
        )

        before = await service.get_benefits(session, auth_subject, migration.id)
        created.properties = {
            "archived": {},
            "files": [str(file.id) for file in files],
        }
        await save_fixture(created)
        after = await service.get_benefits(session, auth_subject, migration.id)

        assert before.items[1].missing_files == ["pack.zip", "bonus.mp3"]
        assert after.items[1].missing_files == ["bonus.mp3"]

    async def test_keeps_a_benefit_for_variants_a_created_one_misses(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        settings = CanonicalLicenseKeySettings(
            activation_limit=3, expires_ttl=1, expires_timeframe="year"
        )
        created = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.license_keys,
            properties={"prefix": None, "expires": None, "activations": None},
            external_id="lemon_squeezy:1:license_keys:3:variant_lifetime:3:1:year",
        )
        sources = [
            CanonicalBenefit(
                source_id="1:license_keys:3:variant_lifetime:3:1:year",
                kind="license_keys",
                description="Pro - Lifetime license key",
                product_source_ids=["variant_lifetime"],
                license_keys=settings,
            ),
            CanonicalBenefit(
                source_id="1:license_keys:3:3:1:year",
                kind="license_keys",
                description="Pro license key",
                product_source_ids=["variant_lifetime", "variant_new"],
                license_keys=settings,
            ),
        ]

        proposals = await list_proposals(session, organization.id, sources)

        assert [
            (proposal.source.source_id, proposal.source.product_source_ids)
            for proposal in proposals
            if proposal.source.kind == "license_keys"
        ] == [
            ("1:license_keys:3:variant_lifetime:3:1:year", ["variant_lifetime"]),
            ("1:license_keys:3:3:1:year", ["variant_new"]),
        ]
        assert proposals[0].created == created

    @pytest.mark.auth
    async def test_leaves_out_other_stores(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        migration.source_credentials = {**migration.source_credentials, "store_id": "2"}
        await save_fixture(migration)

        listed = await service.get_benefits(session, auth_subject, migration.id)

        assert listed.items == []

    @pytest.mark.auth
    async def test_stripe_migration_has_none(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)

        with pytest.raises(BenefitsUnavailable):
            await service.get_benefits(session, auth_subject, migration.id)


@pytest.mark.anyio
class TestSetUpBenefits:
    @pytest.mark.auth
    async def test_stripe_migration_has_none(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await build_connected_migration(save_fixture, organization)

        with pytest.raises(BenefitsUnavailable):
            await service.set_up_benefits(
                session,
                auth_subject,
                migration.id,
                MerchantMigrationBenefitsCreate(ids=[]),
            )

    @pytest.mark.auth
    async def test_empty_selection_skips_the_step(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        _benefits_adapter(mocker)
        enqueue_job = mocker.patch("polar.merchant_migration.service.enqueue_job")

        await service.set_up_benefits(
            session,
            auth_subject,
            migration.id,
            MerchantMigrationBenefitsCreate(ids=[]),
        )

        assert migration.step == MerchantMigrationStep.set_up_benefits
        assert migration.operation is None
        enqueue_job.assert_not_called()

    @pytest.mark.auth
    async def test_selection_is_queued(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        _benefits_adapter(mocker)
        enqueue_job = mocker.patch("polar.merchant_migration.service.enqueue_job")

        await service.set_up_benefits(
            session,
            auth_subject,
            migration.id,
            MerchantMigrationBenefitsCreate(ids=["1:license_keys:3:1:year"]),
        )

        assert migration.operation is not None
        assert migration.operation.kind == MerchantMigrationOperationKind.benefits
        enqueue_job.assert_called_once_with(
            "merchant_migration.set_up_benefits",
            merchant_migration_id=migration.id,
            run=_run(migration),
        )

    @pytest.mark.auth
    async def test_rejected_when_the_catalog_is_versioned(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        _benefits_adapter(mocker)
        organization.feature_settings = {
            **organization.feature_settings,
            "catalog_versioning_enabled": True,
        }
        await save_fixture(organization)

        with pytest.raises(BenefitsCatalogVersioned):
            await service.set_up_benefits(
                session,
                auth_subject,
                migration.id,
                MerchantMigrationBenefitsCreate(ids=["1:license_keys:3:1:year"]),
            )

        assert migration.step == MerchantMigrationStep.create_catalog


@pytest.mark.anyio
class TestExecuteBenefits:
    @pytest.mark.auth
    async def test_job_of_a_replaced_run_does_nothing(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        redis: Redis,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        _benefits_adapter(mocker)
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        await service.set_up_benefits(
            session,
            auth_subject,
            migration.id,
            MerchantMigrationBenefitsCreate(ids=["1:license_keys:3:1:year"]),
        )

        await service.execute_benefits(session, redis, migration.id, "replaced")

        assert migration.operation is not None
        assert migration.operation.status == MerchantMigrationOperationStatus.pending
        assert (
            await BenefitRepository.from_session(
                session
            ).get_by_external_id_and_organization(
                "lemon_squeezy:1:license_keys:3:1:year", organization.id
            )
            is None
        )

    @pytest.mark.auth
    async def test_reads_the_migration_through_the_snapshot(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        redis: Redis,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        _benefits_adapter(mocker)
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        await service.set_up_benefits(
            session,
            auth_subject,
            migration.id,
            MerchantMigrationBenefitsCreate(ids=["1:license_keys:3:1:year"]),
        )
        await session.flush()
        snapshot_sessions: list[SQLAlchemyAsyncSession] = []

        @asynccontextmanager
        async def snapshot() -> AsyncIterator[AsyncSession]:
            async with SQLAlchemyAsyncSession(
                bind=session.bind, expire_on_commit=False
            ) as snapshot_session:
                snapshot_sessions.append(snapshot_session)
                yield cast(AsyncSession, snapshot_session)

        from_session = mocker.spy(MerchantMigrationRepository, "from_session")

        await service.execute_benefits(
            session, redis, migration.id, _run(migration), snapshot=snapshot
        )

        [snapshot_session] = snapshot_sessions
        assert from_session.call_args_list[0].args[-1] is snapshot_session
        assert (
            await BenefitRepository.from_session(
                session
            ).get_by_external_id_and_organization(
                "lemon_squeezy:1:license_keys:3:1:year", organization.id
            )
            is not None
        )

    @pytest.mark.auth
    async def test_creates_benefits_on_imported_products(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        redis: Redis,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        _benefits_adapter(mocker)
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        await service.set_up_benefits(
            session,
            auth_subject,
            migration.id,
            MerchantMigrationBenefitsCreate(ids=["1:license_keys:3:1:year"]),
        )

        for _ in range(5):
            await service.execute_benefits(
                session, redis, migration.id, _run(migration)
            )

        assert migration.operation is not None
        assert migration.operation.status == MerchantMigrationOperationStatus.done
        benefit = await BenefitRepository.from_session(
            session
        ).get_by_external_id_and_organization(
            "lemon_squeezy:1:license_keys:3:1:year", organization.id
        )
        assert benefit is not None
        assert dict(benefit.properties).get("activations") == {
            "limit": 3,
            "enable_customer_admin": True,
        }
        [product] = [
            product
            for product in await _products(session, organization)
            if product.is_recurring
        ]
        attached = await session.execute(
            select(ProductBenefit.benefit_id).where(
                ProductBenefit.product_id == product.id
            )
        )
        assert attached.scalars().all() == [benefit.id]
        record = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.benefit,
            source_id="1:license_keys:3:1:year",
        )
        assert record is not None
        assert record.status == MerchantMigrationRecordStatus.imported
        assert record.target_id == benefit.id

    @pytest.mark.auth
    async def test_links_a_benefit_created_before_its_row_was_staged(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        redis: Redis,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        _benefits_adapter(mocker)
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        create = MerchantMigrationBenefitsCreate(ids=["1:license_keys:3:1:year"])
        await service.set_up_benefits(session, auth_subject, migration.id, create)
        for _ in range(5):
            await service.execute_benefits(
                session, redis, migration.id, _run(migration)
            )
        record = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.benefit,
            source_id="1:license_keys:3:1:year",
        )
        assert record is not None
        record.status = MerchantMigrationRecordStatus.pending
        record.target_id = None
        await save_fixture(record)

        await service.set_up_benefits(session, auth_subject, migration.id, create)
        await service.execute_benefits(session, redis, migration.id, _run(migration))

        assert record.status == MerchantMigrationRecordStatus.imported
        assert record.target_id is not None

    @pytest.mark.auth
    async def test_grants_past_buyers_their_key(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        redis: Redis,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        _benefits_adapter(
            mocker,
            purchases=[
                CanonicalPurchase(
                    source_id="order_1",
                    product_source_id="variant_lifetime",
                    email="bob@example.com",
                    name="Bob",
                    license_key=CanonicalLicenseKey(
                        key="KEY-LIFETIME",
                        expires_at=datetime(2027, 3, 1, tzinfo=UTC),
                        activations=[
                            CanonicalLicenseKeyActivation(
                                id="16a12ab5-d7b7-442e-a2db-e9dfa14a05de",
                                label="Studio Mac",
                            )
                        ],
                    ),
                ),
                CanonicalPurchase(
                    source_id="order_2",
                    product_source_id="variant_without_benefits",
                    email="carol@example.com",
                    name="Carol",
                    license_key=None,
                ),
            ],
        )
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        mocker.patch("polar.benefit.grant.service.enqueue_job")
        keep_activations = mocker.patch("polar.merchant_migration.benefits.enqueue_job")
        await service.set_up_benefits(
            session,
            auth_subject,
            migration.id,
            MerchantMigrationBenefitsCreate(
                ids=["1:license_keys:3:1:year"], grant_past_purchases=True
            ),
        )

        for _ in range(5):
            await service.execute_benefits(
                session, redis, migration.id, _run(migration)
            )

        listed = await service.get_benefits(session, auth_subject, migration.id)
        assert listed.past_buyers_granted == 1
        benefit = await BenefitRepository.from_session(
            session
        ).get_by_external_id_and_organization(
            "lemon_squeezy:1:license_keys:3:1:year", organization.id
        )
        assert benefit is not None
        result = await session.execute(
            select(BenefitGrant).where(BenefitGrant.benefit_id == benefit.id)
        )
        [grant] = result.scalars().all()
        assert dict(grant.properties) == {"user_provided_key": "KEY-LIFETIME"}
        keep_activations.assert_called_once_with(
            "merchant_migration.keep_license_key_activations",
            benefit_grant_id=grant.id,
            activations=[
                {"id": "16a12ab5-d7b7-442e-a2db-e9dfa14a05de", "label": "Studio Mac"}
            ],
            keep_expiry=True,
            expires_at="2027-03-01T00:00:00+00:00",
        )
        customer_repository = CustomerRepository.from_session(session)
        assert (
            await customer_repository.get_by_email_and_organization(
                "carol@example.com", organization.id
            )
            is None
        )

        # Neither a revoked grant nor one the merchant adds later counts.
        grant.manually_revoked_at = utc_now()
        await save_fixture(grant)
        late_buyer = await create_customer(
            save_fixture, organization=organization, email="dan@example.com"
        )
        await create_benefit_grant(save_fixture, late_buyer, benefit)
        listed = await service.get_benefits(session, auth_subject, migration.id)
        assert listed.past_buyers_granted == 0

    @pytest.mark.auth
    async def test_grants_a_deleted_variants_buyers_their_product_key(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        redis: Redis,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )

        adapter = _benefits_adapter(
            mocker,
            purchases=[
                CanonicalPurchase(
                    source_id="order_1",
                    product_source_id="variant_deleted",
                    source_product_id="3",
                    email="bob@example.com",
                    name=None,
                    license_key=CanonicalLicenseKey(key="KEY-BOB", activations=[]),
                ),
                CanonicalPurchase(
                    source_id="order_2",
                    product_source_id="variant_deleted",
                    source_product_id="3",
                    email="carol@example.com",
                    name=None,
                    license_key=None,
                ),
                CanonicalPurchase(
                    source_id="order_3",
                    product_source_id="variant_free",
                    source_product_id="3",
                    email="dan@example.com",
                    name=None,
                    license_key=CanonicalLicenseKey(key="KEY-DAN", activations=[]),
                ),
            ],
        )
        adapter.variant_exists = mocker.AsyncMock(
            side_effect=lambda variant_id: variant_id != "variant_deleted"
        )
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        mocker.patch("polar.benefit.grant.service.enqueue_job")
        mocker.patch("polar.merchant_migration.benefits.enqueue_job")
        await service.set_up_benefits(
            session,
            auth_subject,
            migration.id,
            MerchantMigrationBenefitsCreate(
                ids=["1:license_keys:3:1:year"], grant_past_purchases=True
            ),
        )

        for _ in range(5):
            await service.execute_benefits(
                session, redis, migration.id, _run(migration)
            )

        benefit = await BenefitRepository.from_session(
            session
        ).get_by_external_id_and_organization(
            "lemon_squeezy:1:license_keys:3:1:year", organization.id
        )
        assert benefit is not None
        result = await session.execute(
            select(BenefitGrant).where(BenefitGrant.benefit_id == benefit.id)
        )
        [grant] = result.scalars().all()
        assert dict(grant.properties) == {"user_provided_key": "KEY-BOB"}

    @pytest.mark.auth
    async def test_skips_a_deleted_variant_whose_product_has_several_key_settings(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        redis: Redis,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        await MerchantMigrationRecordRepository.from_session(session).upsert(
            migration,
            organization,
            CanonicalBenefit(
                source_id="1:license_keys:3:5:never:never",
                kind="license_keys",
                description="Team license key",
                product_source_ids=["variant_team"],
                license_keys=CanonicalLicenseKeySettings(
                    activation_limit=5, expires_ttl=None, expires_timeframe=None
                ),
            ),
        )
        adapter = _benefits_adapter(
            mocker,
            purchases=[
                CanonicalPurchase(
                    source_id="order_1",
                    product_source_id="variant_deleted",
                    source_product_id="3",
                    email="bob@example.com",
                    name=None,
                    license_key=CanonicalLicenseKey(key="KEY-BOB", activations=[]),
                )
            ],
        )
        adapter.variant_exists = mocker.AsyncMock(return_value=False)
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        mocker.patch("polar.benefit.grant.service.enqueue_job")
        await service.set_up_benefits(
            session,
            auth_subject,
            migration.id,
            MerchantMigrationBenefitsCreate(
                ids=["1:license_keys:3:1:year"], grant_past_purchases=True
            ),
        )

        for _ in range(5):
            await service.execute_benefits(
                session, redis, migration.id, _run(migration)
            )

        benefit = await BenefitRepository.from_session(
            session
        ).get_by_external_id_and_organization(
            "lemon_squeezy:1:license_keys:3:1:year", organization.id
        )
        assert benefit is not None
        result = await session.execute(
            select(BenefitGrant).where(BenefitGrant.benefit_id == benefit.id)
        )
        assert result.scalars().all() == []

    @pytest.mark.auth
    async def test_skips_a_file_that_fails_to_download(
        self,
        mocker: MockerFixture,
        failing_downloads: dict[str, int],
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        redis: Redis,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        await record_repository.upsert(
            migration, organization, _file_benefit("broken.zip", "manual.pdf")
        )
        _benefits_adapter(
            mocker,
            purchases=[
                CanonicalPurchase(
                    source_id="order_1",
                    product_source_id="variant_lifetime",
                    email="bob@example.com",
                    name="Bob",
                    license_key=None,
                )
            ],
        )
        failing_downloads["broken.zip"] = 403
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        mocker.patch("polar.benefit.grant.service.enqueue_job")
        await service.set_up_benefits(
            session,
            auth_subject,
            migration.id,
            MerchantMigrationBenefitsCreate(
                ids=["1:license_keys:3:1:year", "1:downloadables:10"],
                grant_past_purchases=True,
            ),
        )

        for _ in range(5):
            await service.execute_benefits(
                session, redis, migration.id, _run(migration)
            )

        assert migration.operation is not None
        assert migration.operation.status == MerchantMigrationOperationStatus.done
        benefit = await BenefitRepository.from_session(
            session
        ).get_by_external_id_and_organization(
            "lemon_squeezy:1:downloadables:10", organization.id
        )
        assert benefit is not None
        assert (
            len(cast(BenefitDownloadablesProperties, benefit.properties)["files"]) == 1
        )
        record = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.benefit,
            source_id="1:downloadables:10",
        )
        assert record is not None
        assert record.status == MerchantMigrationRecordStatus.failed
        assert record.target_id == benefit.id
        assert record.error is not None
        assert "broken.zip" in record.error
        assert "manual.pdf" not in record.error
        license_benefit = await BenefitRepository.from_session(
            session
        ).get_by_external_id_and_organization(
            "lemon_squeezy:1:license_keys:3:1:year", organization.id
        )
        assert license_benefit is not None
        granted = await session.execute(
            select(BenefitGrant.benefit_id).where(
                BenefitGrant.benefit_id.in_([benefit.id, license_benefit.id])
            )
        )
        assert set(granted.scalars().all()) == {benefit.id, license_benefit.id}

    @pytest.mark.auth
    @pytest.mark.parametrize("refused_by", ["storage", "file_lookup"])
    async def test_goes_on_when_no_file_of_a_benefit_downloads(
        self,
        refused_by: str,
        mocker: MockerFixture,
        failing_downloads: dict[str, int],
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        redis: Redis,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        await record_repository.upsert(
            migration, organization, _file_benefit("broken.zip")
        )
        adapter = _benefits_adapter(mocker)
        if refused_by == "storage":
            failing_downloads["broken.zip"] = 403
        else:
            adapter.file_download_url.side_effect = httpx2.HTTPStatusError(
                "Not Found",
                request=httpx2.Request("GET", "https://api.test/files/broken.zip"),
                response=httpx2.Response(404),
            )
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        await service.set_up_benefits(
            session,
            auth_subject,
            migration.id,
            MerchantMigrationBenefitsCreate(
                ids=["1:downloadables:10", "1:license_keys:3:1:year"]
            ),
        )

        for _ in range(5):
            await service.execute_benefits(
                session, redis, migration.id, _run(migration)
            )

        assert migration.operation is not None
        assert migration.operation.status == MerchantMigrationOperationStatus.done
        benefit_repository = BenefitRepository.from_session(session)
        assert (
            await benefit_repository.get_by_external_id_and_organization(
                "lemon_squeezy:1:downloadables:10", organization.id
            )
            is None
        )
        assert (
            await benefit_repository.get_by_external_id_and_organization(
                "lemon_squeezy:1:license_keys:3:1:year", organization.id
            )
            is not None
        )
        record = await record_repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.benefit,
            source_id="1:downloadables:10",
        )
        assert record is not None
        assert record.status == MerchantMigrationRecordStatus.failed
        assert record.target_id is None
        assert record.error is not None
        assert "broken.zip" in record.error

    @pytest.mark.auth
    async def test_retries_a_file_the_storage_failed_to_serve(
        self,
        mocker: MockerFixture,
        failing_downloads: dict[str, int],
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        redis: Redis,
    ) -> None:
        migration = await _lemon_squeezy_imported_migration(
            mocker, session, save_fixture, auth_subject, organization
        )
        await MerchantMigrationRecordRepository.from_session(session).upsert(
            migration, organization, _file_benefit("busy.zip")
        )
        _benefits_adapter(mocker)
        failing_downloads["busy.zip"] = 503
        mocker.patch("polar.merchant_migration.service.enqueue_job")
        mocker.patch("polar.merchant_migration.service.can_retry", return_value=True)
        await service.set_up_benefits(
            session,
            auth_subject,
            migration.id,
            MerchantMigrationBenefitsCreate(ids=["1:downloadables:10"]),
        )

        with pytest.raises(RuntimeError):
            await service.execute_benefits(
                session, redis, migration.id, _run(migration)
            )


@pytest.mark.anyio
class TestRunCardMappingImport:
    async def test_fails_a_file_whose_contents_expired(
        self, session: AsyncSession, redis: Redis
    ) -> None:
        import_id = await card_mapping_import.create(
            redis, [(CardMappingImportFile("mapping.csv", uuid4(), "Acme"), b"")]
        )
        await card_mapping_import.delete_contents(redis, import_id, 0)

        await service.run_card_mapping_import(
            redis, import_id, 0, transaction=SQLAlchemyMiddleware.transaction
        )

        file = await card_mapping_import.get_file(redis, import_id, 0)
        assert file is not None
        assert file.status == CardMappingImportStatus.failed
        assert file.message is not None
        assert "expired" in file.message

    async def test_fails_the_file_on_an_unexpected_error(
        self, mocker: MockerFixture, session: AsyncSession, redis: Redis
    ) -> None:
        mocker.patch.object(
            service, "_import_card_mapping", side_effect=RuntimeError("boom")
        )
        import_id = await card_mapping_import.create(
            redis, [(CardMappingImportFile("mapping.csv", uuid4(), "Acme"), b"x")]
        )

        with pytest.raises(RuntimeError):
            await service.run_card_mapping_import(
                redis, import_id, 0, transaction=SQLAlchemyMiddleware.transaction
            )

        file = await card_mapping_import.get_file(redis, import_id, 0)
        assert file is not None
        assert file.status == CardMappingImportStatus.failed
