import builtins
from collections import Counter
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any, NamedTuple, TypedDict
from uuid import UUID, uuid4

import httpx2
import stripe as stripe_lib
import structlog
from pydantic import MISSING

from polar.auth.models import AuthSubject, Organization, User
from polar.auth.permission import OrganizationPermission
from polar.auth.scope import Scope
from polar.authz.service import assert_organization_permission
from polar.benefit.grant.repository import BenefitGrantRepository
from polar.config import settings
from polar.customer.repository import CustomerRepository, CustomerStripeIdentity
from polar.email.schemas import (
    MerchantMigrationSwitchReadyEmail,
    MerchantMigrationSwitchReadyProps,
)
from polar.email.sender import enqueue_email_template
from polar.enums import RecurringInterval
from polar.exceptions import NotPermitted, PolarError
from polar.file.repository import FileRepository
from polar.kit.address import Address
from polar.kit.db.postgres import AsyncSession
from polar.kit.encryption import EncryptedString
from polar.kit.pagination import PaginationParams
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.models import (
    Customer,
    MerchantMigration,
    MerchantMigrationRecord,
    PaymentMethod,
    Platform,
)
from polar.models.file import FileServiceTypes
from polar.models.merchant_migration import (
    COPIED_CARD_SOURCES,
    MERCHANT_MIGRATION_FINISHED_STEPS,
    MerchantMigrationImportScope,
    MerchantMigrationSourcePlatform,
    MerchantMigrationStep,
)
from polar.models.merchant_migration_operation import (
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
from polar.organization.repository import OrganizationRepository
from polar.postgres import AsyncReadSession
from polar.product.repository import ProductRepository
from polar.redis import Redis
from polar.user_organization.service import (
    user_organization as user_organization_service,
)
from polar.worker import can_retry, enqueue_job

from . import card_mapping_import, pan_transfer
from .adapters import LemonSqueezyAdapter, PaginatedSourceAdapter, StripeAdapter
from .benefits import (
    MigrationBenefits,
    add_missing_file,
    benefit_source,
    list_proposals,
    missing_files,
    staged_records,
)
from .canonical import (
    CanonicalCustomer,
    CanonicalPaymentMethod,
    CanonicalProduct,
    CanonicalRecord,
    CanonicalSubscription,
    PaymentMethodAssessment,
    deserialize,
    serialize,
)
from .card_status import MerchantMigrationCardStatus, card_status
from .cards import (
    AmbiguousCopiedCard,
    PaymentMethodMapping,
    PaymentMethodMappingCSVError,
    PaymentMethodMappingFile,
    link_mapped_payment_method,
    link_payment_method,
    parse_payment_method_mapping_csv,
)
from .cutover import SubscriptionCutover
from .errors import MerchantMigrationError
from .importer import CatalogImporter
from .pan_transfer import (
    STEP_CUTOVER,
    STEP_MOVE_SUBSCRIPTIONS,
    STEP_VERIFY_CARDS,
    PanStepActor,
    PanStepStatus,
    PanTransferAlreadyStarted,
    PanTransferNotReady,
    PanTransferNotStarted,
    PanTransferStep,
    PanTransferUnavailable,
    ProviderCopyUnavailableInSandbox,
)
from .precheck import (
    RENEWAL_ENABLED_STATUSES,
    account_blockers,
    classify_records,
    import_blockers,
    kept_discount_source_id,
    precheck_engine,
)
from .repository import (
    MerchantMigrationRecordRepository,
    MerchantMigrationRepository,
)
from .schemas import (
    MerchantMigrationBenefit,
    MerchantMigrationBenefitFile,
    MerchantMigrationBenefitProduct,
    MerchantMigrationBenefits,
    MerchantMigrationBenefitsCreate,
    MerchantMigrationCardStatusCount,
    MerchantMigrationCreate,
    MerchantMigrationCutoverReport,
    MerchantMigrationImportReport,
    MerchantMigrationImportScopeCount,
    MerchantMigrationLemonSqueezyCreate,
    MerchantMigrationMissingFileAdd,
    MerchantMigrationPaymentMethodCount,
    MerchantMigrationRecordItem,
    MerchantMigrationRecordSummary,
    MerchantMigrationRecordSummaryEntity,
    MerchantMigrationRecordTaxUpdate,
    MerchantMigrationRecordUpdate,
    MerchantMigrationStripeCreate,
    MerchantMigrationTaxBehaviorUpdateResult,
    MerchantMigrationUpdate,
    PanTransferChecklist,
    PrecheckEntity,
    PrecheckIssue,
    PrecheckReasonLevel,
    PrecheckRecordStatus,
    PrecheckReport,
)

# Opens a short transaction of its own, apart from the job's.
type SnapshotSession = Callable[[], AbstractAsyncContextManager[AsyncSession]]

log: Logger = structlog.get_logger()

IMPORTABLE_STEPS = {
    MerchantMigrationStep.pre_check,
    MerchantMigrationStep.create_catalog,
}
IMPORT_SCOPE_STEPS = {MerchantMigrationStep.source_setup, *IMPORTABLE_STEPS}

_IMPORT_TASK = "merchant_migration.import_catalog"
_BENEFITS_TASK = "merchant_migration.set_up_benefits"
_PAST_PURCHASES_TASK = "merchant_migration.grant_past_purchases"
# The set-up actor's time limit: a run copies all of one benefit's files.
BENEFITS_RUN_LIMIT = timedelta(hours=1)
_BENEFITS_FAILURE = (
    "Some benefits may already exist. Try again to finish the rest, "
    "or contact support if it keeps failing."
)
# None is a pre-check started before operations recorded their kind.
_PRECHECK_KINDS = {None, MerchantMigrationOperationKind.precheck}
_IMPORT_FAILURE = "We couldn't prepare these subscriptions. Please try again."
_STALLED_CUTOVER_ERROR = "Switch stalled with no progress; start it again to resume."
_FINISHED_CUTOVER_ERROR = (
    "This migration is finished and its API key is deleted. "
    "Start a new migration to switch the subscriptions still on the source."
)
_STALLED_OPERATION_ERROR = (
    "The last migration job stalled. Start it again, then try once it finishes."
)
_CARDS_ALREADY_ON_POLAR = "Every card was already on Polar, so nothing had to move."
_MAPPING_ARRIVED_FIRST = (
    "Stripe's card mapping arrived before this step was done, so the copy ran."
)
_PROVIDER_ALREADY_COPIED = (
    "Lemon Squeezy already copied this store's cards to Polar for an earlier "
    "migration, so they're reused. Customers who joined after that copy will "
    "need to enter their card again."
)


def _import_failure_log_fields(error: BaseException) -> dict[str, object]:
    """Operational facts only. Constraint detail can include a customer email."""
    fields: dict[str, object] = {"error_type": type(error).__name__}
    orig = getattr(error, "orig", None)
    if orig is None:
        return fields
    database_error = getattr(orig, "__cause__", None)
    fields["sqlstate"] = getattr(orig, "sqlstate", None)
    fields["constraint_name"] = getattr(database_error, "constraint_name", None)
    return fields


# Entities whose records map 1:1 to a ledger row. Prices live inside a product
# record and are excluded. Discounts import with the catalog but are not listed
# in the subscription review table unless asked for by entity.
_ENTITY_RECORD_TYPE = {
    PrecheckEntity.products: MerchantMigrationRecordType.product,
    PrecheckEntity.customers: MerchantMigrationRecordType.customer,
    PrecheckEntity.discounts: MerchantMigrationRecordType.discount,
    PrecheckEntity.subscriptions: MerchantMigrationRecordType.subscription,
}
_REVIEW_ENTITIES = (
    PrecheckEntity.products,
    PrecheckEntity.customers,
    PrecheckEntity.subscriptions,
)

SOURCE_CREDENTIALS_ENCRYPTION_CONTEXT = {
    "table": "merchant_migrations",
    "column": "source_credentials",
}
type MappedPaymentMethods = dict[tuple[str, str], PaymentMethod]

_STEP_TASKS = {
    STEP_VERIFY_CARDS: "merchant_migration.verify_cards",
    STEP_MOVE_SUBSCRIPTIONS: "merchant_migration.cutover",
}

_MIGRATION_STEP_BY_PAN_STEP = {
    STEP_CUTOVER: MerchantMigrationStep.activate_subscriptions,
    STEP_MOVE_SUBSCRIPTIONS: MerchantMigrationStep.activate_subscriptions,
}

# One Stripe round trip per customer, so a whole catalog can't be one job.
CARD_VERIFICATION_BATCH_SIZE = 25
CLOSE_DELETE_BATCH_SIZE = 1000


class StripeSourceCredentials(TypedDict):
    """Shape of ``MerchantMigration.source_credentials`` for a Stripe source.

    Only ``api_key_encrypted`` is a secret: the ciphertext of the merchant's
    restricted API key, decrypted on demand to read their account. The other
    fields are non-secret metadata surfaced to the API.
    """

    api_key_encrypted: str
    stripe_user_id: str | None
    livemode: bool
    has_connected_accounts: bool


class LemonSqueezySourceCredentials(TypedDict):
    """Shape of ``MerchantMigration.source_credentials`` for a Lemon Squeezy
    source. Only ``api_key_encrypted`` is a secret."""

    api_key_encrypted: str
    store_id: str
    store_name: str | None
    livemode: bool


class MerchantMigrationNotFound(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__("Merchant migration not found.", 404)


class SourceNotConnected(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__("The migration source is not connected yet.", 400)


class UnsupportedMigrationSource(MerchantMigrationError):
    def __init__(self, source_platform: MerchantMigrationSourcePlatform) -> None:
        super().__init__(
            f"Migrations from {source_platform.value} are not supported yet.", 400
        )


class MerchantMigrationNotEnabled(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__(
            "Merchant migration is not enabled for this organization.", 403
        )


class OrganizationNotOnboarded(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__("Finish onboarding before starting a migration.", 403)


class InvalidSourceCredentials(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__(
            "The provided API key is invalid.",
            400,
        )


class MissingStripeScopes(MerchantMigrationError):
    def __init__(self, missing: list[str]) -> None:
        self.missing = missing
        super().__init__(
            "The Stripe API key is missing access to: " + ", ".join(missing) + ".",
            400,
        )


class SourceVerificationUnavailable(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__(
            "We couldn't verify the API key right now. Please try again.",
            502,
        )


class SourceAccountAlreadyMigrated(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__(
            "This account is already used by another organization's "
            "merchant migration.",
            409,
        )


class BenefitsUnavailable(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__(
            "Only Lemon Squeezy migrations bring license keys and files over.", 409
        )


class MissingFileNotAccepted(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__(
            "This file isn't one the benefit is missing. Upload it under the "
            "missing file's name.",
            409,
        )


class BenefitsNotReady(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__(
            "Import your catalog before setting up benefits, and set them up "
            "before moving cards.",
            409,
        )


_BEFORE_BENEFITS = frozenset(
    {
        MerchantMigrationStep.source_setup,
        MerchantMigrationStep.pre_check,
        MerchantMigrationStep.create_catalog,
    }
)


class MigrationNotFinishable(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__(
            "Only a migration setting up benefits, with no subscriptions to "
            "move, can finish here.",
            409,
        )


class CatalogImportNotReady(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__(
            "Run the pre-check before importing the catalog.",
            409,
        )


class ImportScopeLocked(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__(
            "What the import brings over can't change once the catalog is "
            "imported and the migration has moved on.",
            409,
        )


class MigrationOperationInProgress(MerchantMigrationError):
    def __init__(
        self,
        message: str = "This migration already has a job running. Wait for it to finish.",
    ) -> None:
        super().__init__(message, 409)


class CutoverNotStarted(MerchantMigrationError):
    def __init__(
        self,
        message: str = (
            "Reach the switch step in the card transfer before switching "
            "subscriptions over."
        ),
    ) -> None:
        super().__init__(message, 409)


class MerchantMigrationRecordNotFound(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__("Merchant migration record not found.", 404)


class BenefitsCatalogVersioned(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__(
            "Benefits can't be set up once catalog versioning is enabled.", 409
        )


class RecordNotSubscription(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__("Tax can only be set on a subscription.", 400)


class RecordTaxLocked(MerchantMigrationError):
    def __init__(self) -> None:
        super().__init__("This subscription has already switched to Polar.", 409)


class BlockedByPrecheck(MerchantMigrationError):
    """Precheck blockers as an API error: the codes stay machine-readable while
    the merchant reads the joined messages."""

    def __init__(
        self, summary: str, blockers: list[PrecheckIssue], status_code: int
    ) -> None:
        self.blockers = [issue.code for issue in blockers]
        super().__init__(
            f"{summary} " + " ".join(issue.message for issue in blockers), status_code
        )


class CatalogImportBlocked(BlockedByPrecheck):
    def __init__(self, blockers: list[PrecheckIssue]) -> None:
        super().__init__("The migration can't be imported:", blockers, 409)


class SourceAccountNotMigratable(BlockedByPrecheck):
    def __init__(self, blockers: list[PrecheckIssue]) -> None:
        super().__init__("This account can't be migrated:", blockers, 400)


class SourceKeyModeMismatch(MerchantMigrationError):
    def __init__(
        self,
        *,
        expect_live: bool,
        source_platform: MerchantMigrationSourcePlatform,
    ) -> None:
        mode = "live" if expect_live else "test"
        example = (
            f" (e.g. `rk_{mode}_…`)"
            if source_platform == MerchantMigrationSourcePlatform.stripe
            else ""
        )
        super().__init__(
            f"This Polar environment needs a {mode}-mode {source_platform.label} "
            f"API key{example}, so the migration runs against {mode} data.",
            400,
        )


def _ensure_no_active_operation(migration: MerchantMigration) -> None:
    operation = migration.operation
    if operation is not None and operation.is_active:
        raise (
            MigrationOperationInProgress(_STALLED_OPERATION_ERROR)
            if operation.is_stalled()
            else MigrationOperationInProgress()
        )


@dataclass(frozen=True)
class PaymentMethodMappingImport:
    """Customers in the mapping whose cards were skipped. Not migrated ones were
    extracted but left out, like a past buyer when only subscriptions move.
    Unknown ones aren't in the source data at all, like someone who signed up
    after the extraction."""

    not_migrated_customers: int = 0
    unknown_customers: int = 0


@dataclass(frozen=True)
class PaymentMethodMappingCandidate:
    migration: MerchantMigration
    matched_customers: int
    request_id_matches: bool
    request_id_conflicts: bool


@dataclass(frozen=True)
class PaymentMethodMappingMatch:
    customers: int
    cards: int
    request_id: str | None
    candidates: Sequence[PaymentMethodMappingCandidate]


@dataclass(frozen=True)
class _StagedCatalog:
    default_currency: str
    staged: Sequence[MerchantMigrationRecord]
    extra_dependencies: Sequence[MerchantMigrationRecord]
    records: list[CanonicalRecord]
    extra_canonicals: list[CanonicalRecord]
    existing_product_names: set[str]
    existing_customers: dict[str, CustomerStripeIdentity]


class _CardLookup(NamedTuple):
    """What one `link_payment_method` call is decided by, and so what a second
    call with the same values would repeat."""

    customer_id: UUID
    source_method_id: str | None


type ResolvedCards = dict[_CardLookup, PaymentMethod | None]


def _staged_subscription(
    record: MerchantMigrationRecord,
) -> CanonicalSubscription | None:
    """The canonical subscription staged for a record, or None when the record
    isn't a subscription or its blob can't be read."""
    try:
        staged = deserialize(record.type, record.canonical)
    except KeyError, TypeError, ValueError:
        return None
    return staged if isinstance(staged, CanonicalSubscription) else None


def _next_renewal(
    period_end: datetime,
    interval: RecurringInterval,
    interval_count: int,
    anchor_day: int,
    now: datetime,
) -> datetime:
    renewal = period_end
    while renewal <= now:
        renewal = interval.get_next_period(renewal, anchor_day, interval_count)
    return renewal


def _subscription_discount_imported(
    subscription: CanonicalSubscription,
    imported_discount_source_ids: set[str],
    importable_discount_source_ids: set[str],
) -> bool:
    """Whether the coupon this subscription needs is already a Polar discount."""
    if not subscription.has_discount and not subscription.discount_source_ids:
        return True
    kept = kept_discount_source_id(subscription, importable_discount_source_ids)
    return kept is not None and kept in imported_discount_source_ids


def _staged_payment_method(
    record: MerchantMigrationRecord,
) -> CanonicalPaymentMethod | None:
    """What the source subscription was charging, so the right copy is picked
    when a customer has more than one."""
    staged = _staged_subscription(record)
    return staged.payment_method if staged is not None else None


def _count_payment_methods(
    items: Sequence[MerchantMigrationRecordItem],
) -> list[MerchantMigrationPaymentMethodCount]:
    counts = Counter(
        item.payment_method_assessment
        for item in items
        if item.payment_method_assessment is not None
        and item.status == PrecheckRecordStatus.importable
    )
    return [
        MerchantMigrationPaymentMethodCount(
            assessment=assessment, count=counts[assessment]
        )
        for assessment in PaymentMethodAssessment
        if counts[assessment]
    ]


def _summarize_entities(
    items: Sequence[MerchantMigrationRecordItem], entities: Sequence[PrecheckEntity]
) -> list[MerchantMigrationRecordSummaryEntity]:
    """Tally every entity in one pass over the classified rows."""
    tallies = {
        entity: {
            "total": 0,
            "importable": 0,
            "imported": 0,
            "ready": 0,
            "action_required": 0,
            "selectable": 0,
        }
        for entity in entities
    }
    for item in items:
        tally = tallies.get(item.entity)
        if tally is None:
            continue
        tally["total"] += 1
        if item.import_status == MerchantMigrationRecordStatus.imported:
            tally["imported"] += 1
        if (
            item.reason_level == PrecheckReasonLevel.action_required
            and item.import_status != MerchantMigrationRecordStatus.imported
        ):
            tally["action_required"] += 1
        if item.status != PrecheckRecordStatus.importable:
            continue
        tally["importable"] += 1
        if (
            item.entity == PrecheckEntity.subscriptions
            and item.import_status == MerchantMigrationRecordStatus.pending
            and item.dependencies_imported
        ):
            tally["ready"] += 1
        if (
            item.entity == PrecheckEntity.subscriptions
            and item.import_status == MerchantMigrationRecordStatus.pending
            and not item.dependencies_imported
        ):
            tally["selectable"] += 1

    return [
        MerchantMigrationRecordSummaryEntity(
            entity=entity,
            total=tally["total"],
            importable=tally["importable"],
            skipped=tally["total"] - tally["importable"],
            imported=tally["imported"],
            ready=tally["ready"],
            action_required=tally["action_required"],
            selectable=tally["selectable"],
        )
        for entity, tally in tallies.items()
    ]


def _is_live_key(api_key: str) -> bool:
    # `*_live_` keys operate on live Stripe data; everything else is test mode.
    return api_key.startswith(("rk_live_", "sk_live_"))


def _new_migration(
    organization: Organization,
    source_platform: MerchantMigrationSourcePlatform,
) -> MerchantMigration:
    """The id is generated up front: the credentials are encrypted with it as
    context, so they're set before the single INSERT."""
    return MerchantMigration(
        id=MerchantMigration.generate_id(),
        organization=organization,
        source_platform=source_platform,
        step=MerchantMigrationStep.source_setup,
        import_scope=(
            MerchantMigrationImportScope.everything
            if source_platform == MerchantMigrationSourcePlatform.lemon_squeezy
            else MerchantMigrationImportScope.subscriptions
        ),
    )


class MerchantMigrationService:
    async def get(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
    ) -> MerchantMigration | None:
        repository = MerchantMigrationRepository.from_session(session)
        statement = repository.get_readable_statement(auth_subject).where(
            MerchantMigration.id == migration_id
        )
        return await repository.get_one_or_none(statement)

    async def list(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        organization_id: UUID,
        pagination: PaginationParams,
    ) -> tuple[Sequence[MerchantMigration], int]:
        repository = MerchantMigrationRepository.from_session(session)
        statement = (
            repository.get_readable_statement(auth_subject)
            .where(MerchantMigration.organization_id == organization_id)
            .order_by(MerchantMigration.created_at.desc())
        )
        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def create(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        create_schema: MerchantMigrationCreate,
    ) -> MerchantMigration:
        """Validate the source API key's permissions, then create the migration
        with the key stored and its pre-check queued. If the key is invalid or
        missing any required scope, nothing is persisted or queued — the merchant
        fixes the key and retries."""
        await assert_organization_permission(
            session,
            auth_subject,
            create_schema.organization_id,
            OrganizationPermission.organization_manage,
        )
        organization = await OrganizationRepository.from_session(session).get_by_id(
            create_schema.organization_id
        )
        if organization is None:
            raise NotPermitted()
        if organization.status not in RENEWAL_ENABLED_STATUSES:
            raise OrganizationNotOnboarded()
        match create_schema:
            case MerchantMigrationStripeCreate():
                migration = await self._connect_stripe(
                    session, organization, create_schema
                )
            case MerchantMigrationLemonSqueezyCreate():
                migration = await self._connect_lemon_squeezy(
                    session, organization, create_schema
                )
        repository = MerchantMigrationRepository.from_session(session)
        migration = await repository.create(migration, flush=True)
        enqueue_job(
            "merchant_migration.notify_created", merchant_migration_id=migration.id
        )
        return await self._queue_precheck(session, migration)

    async def _connect_stripe(
        self,
        session: AsyncSession,
        organization: Organization,
        create_schema: MerchantMigrationStripeCreate,
    ) -> MerchantMigration:
        # The key's mode must match the Polar environment, so a live switch never
        # runs against Stripe test data (and a sandbox run never touches live data).
        expect_live = settings.is_production()
        if _is_live_key(create_schema.api_key) != expect_live:
            raise SourceKeyModeMismatch(
                expect_live=expect_live,
                source_platform=MerchantMigrationSourcePlatform.stripe,
            )

        adapter = StripeAdapter(create_schema.api_key)
        try:
            missing_scopes = await adapter.verify_scopes()
        except stripe_lib.AuthenticationError as e:
            raise InvalidSourceCredentials() from e
        except stripe_lib.StripeError as e:
            # A non-permission failure (rate limit, network) means we couldn't
            # fully check the key — fail closed rather than store an unvalidated one.
            raise SourceVerificationUnavailable() from e
        if missing_scopes:
            raise MissingStripeScopes(missing_scopes)

        # An account we can never migrate is rejected here rather than at the
        # import, so the merchant hears it while they're still connecting the key.
        source_account = await adapter.get_source_account()
        blockers = account_blockers(source_account)
        if blockers:
            raise SourceAccountNotMigratable(blockers)

        migration = _new_migration(organization, create_schema.source_platform)
        stripe_account_id = await adapter.get_account_id()
        migration.source_credentials = dict(
            await self._build_stripe_credentials(
                migration,
                create_schema.api_key,
                stripe_account_id,
                has_connected_accounts=source_account.has_connected_accounts,
            )
        )
        repository = MerchantMigrationRepository.from_session(session)
        if stripe_account_id is None:
            raise MissingStripeScopes(["Accounts"])
        await repository.lock_source_account(
            MerchantMigrationSourcePlatform.stripe, stripe_account_id
        )
        if await repository.source_account_exists(
            MerchantMigrationSourcePlatform.stripe,
            stripe_account_id,
            exclude_organization_id=create_schema.organization_id,
        ):
            raise SourceAccountAlreadyMigrated()
        return migration

    async def _connect_lemon_squeezy(
        self,
        session: AsyncSession,
        organization: Organization,
        create_schema: MerchantMigrationLemonSqueezyCreate,
    ) -> MerchantMigration:
        adapter = LemonSqueezyAdapter(create_schema.api_key, create_schema.store_id)
        expect_live = settings.is_production()
        try:
            livemode = await adapter.is_live_key()
            if livemode != expect_live:
                raise SourceKeyModeMismatch(
                    expect_live=expect_live,
                    source_platform=MerchantMigrationSourcePlatform.lemon_squeezy,
                )
            store = await adapter.resolve_store()
            source_account = await adapter.get_source_account()
        except httpx2.HTTPStatusError as e:
            if e.response.status_code in (401, 403):
                raise InvalidSourceCredentials() from e
            raise SourceVerificationUnavailable() from e
        except httpx2.HTTPError as e:
            raise SourceVerificationUnavailable() from e
        blockers = account_blockers(source_account)
        if blockers:
            raise SourceAccountNotMigratable(blockers)

        migration = _new_migration(organization, create_schema.source_platform)
        migration.source_credentials = dict(
            LemonSqueezySourceCredentials(
                api_key_encrypted=await self._encrypt_api_key(
                    migration, create_schema.api_key
                ),
                store_id=store["id"],
                store_name=store["attributes"].get("name"),
                livemode=livemode,
            )
        )
        repository = MerchantMigrationRepository.from_session(session)
        await repository.lock_source_account(
            MerchantMigrationSourcePlatform.lemon_squeezy, store["id"]
        )
        if await repository.source_account_exists(
            MerchantMigrationSourcePlatform.lemon_squeezy,
            store["id"],
            exclude_organization_id=create_schema.organization_id,
        ):
            raise SourceAccountAlreadyMigrated()
        return migration

    async def start_precheck(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
    ) -> MerchantMigration:
        """Queue a Stripe read. Returns immediately; poll ``operation`` until it
        finishes. A stalled run is replaced so the merchant can retry with one click.
        """
        migration = await self._get_manageable(
            session, auth_subject, migration_id, for_update=True
        )
        return await self._queue_precheck(session, migration)

    async def _queue_precheck(
        self, session: AsyncSession, migration: MerchantMigration
    ) -> MerchantMigration:
        if self._operation_blocks_new_work(migration):
            raise MigrationOperationInProgress()
        # Fail before enqueueing if the key is gone or the source isn't Stripe.
        await self._build_adapter(migration)

        repository = MerchantMigrationRepository.from_session(session)
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        operation = migration.operation
        preserved_tax = {
            **((operation.subscription_tax_behavior if operation else None) or {}),
            **await record_repository.pending_subscription_tax_behaviors(migration.id),
        }
        await record_repository.delete_pending(migration.id)
        await repository.update(
            migration,
            update_dict={
                "operation": MerchantMigrationOperation(
                    status=MerchantMigrationOperationStatus.pending,
                    kind=MerchantMigrationOperationKind.precheck,
                    last_progress_at=utc_now(),
                    subscription_tax_behavior=preserved_tax or None,
                )
            },
        )
        enqueue_job("merchant_migration.precheck", merchant_migration_id=migration.id)
        return migration

    async def execute_precheck(
        self,
        session: AsyncSession,
        migration_id: UUID,
        snapshot: SnapshotSession | None = None,
    ) -> None:
        migration = await self._load(session, migration_id, snapshot)
        if migration is None:
            return
        operation = migration.operation
        if (
            operation is None
            or not operation.is_active
            or operation.kind not in _PRECHECK_KINDS
        ):
            return
        cursor = operation.cursor
        try:
            organization = await self._get_organization(session, migration)
            adapter = await self._build_adapter(migration)
            page = await adapter.extract_page(cursor)
        except (stripe_lib.StripeError, MerchantMigrationError) as e:
            repository = MerchantMigrationRepository.from_session(session)
            await repository.refresh_for_update(migration)
            current_operation = migration.operation
            if (
                current_operation is None
                or not current_operation.is_active
                or current_operation.kind not in _PRECHECK_KINDS
                or current_operation.cursor != cursor
            ):
                return
            message = (
                e.message
                if isinstance(e, MerchantMigrationError)
                else SourceVerificationUnavailable().message
            )
            await self._fail_operation(session, migration, message)
            return

        repository = MerchantMigrationRepository.from_session(session)
        await repository.refresh_for_update(migration)
        current_operation = migration.operation
        if (
            current_operation is None
            or not current_operation.is_active
            or current_operation.kind not in _PRECHECK_KINDS
            or current_operation.cursor != cursor
        ):
            return
        running_operation = current_operation.model_copy(
            update={
                "status": MerchantMigrationOperationStatus.running,
                "error": None,
                "last_progress_at": utc_now(),
            }
        )
        await repository.update(
            migration,
            update_dict={"operation": running_operation},
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        preserved_tax = current_operation.subscription_tax_behavior
        for record in page.records:
            await record_repository.upsert(
                migration,
                organization,
                record,
                merge_product_prices=True,
                preserved_tax_behavior=preserved_tax,
            )
        if page.next_cursor is not None:
            await repository.update(
                migration,
                update_dict={
                    "operation": running_operation.model_copy(
                        update={
                            "cursor": page.next_cursor,
                            "last_progress_at": utc_now(),
                        }
                    )
                },
            )
            enqueue_job(
                "merchant_migration.precheck", merchant_migration_id=migration.id
            )
            return

        update_dict: dict[str, object] = {
            "operation": self._done_operation(migration).model_copy(
                update={"cursor": None}
            )
        }
        if migration.step == MerchantMigrationStep.source_setup:
            update_dict["step"] = MerchantMigrationStep.pre_check
        await repository.update(
            migration,
            update_dict=update_dict,
        )

    async def run_precheck(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
    ) -> PrecheckReport:
        """Read the connected source, normalize it, and report whether it can be
        imported. Advances the migration from source setup to the precheck step.
        """
        migration = await self._get_manageable(
            session, auth_subject, migration_id, for_update=True
        )
        organization = await self._get_organization(session, migration)
        adapter = await self._build_adapter(migration)
        source_account = await adapter.get_source_account()
        existing_product_names = await ProductRepository.from_session(
            session
        ).get_active_names_by_organization(organization.id)
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        report = await precheck_engine.run(
            self._stage_records(
                record_repository, migration, organization, adapter.extract()
            ),
            organization,
            source_account,
            existing_product_names,
            include_one_time=migration.imports_everything,
        )

        # Re-running the precheck to refresh the ledger must not regress a
        # migration that has already moved on.
        if migration.step == MerchantMigrationStep.source_setup:
            repository = MerchantMigrationRepository.from_session(session)
            await repository.update(
                migration, update_dict={"step": MerchantMigrationStep.pre_check}
            )
        return report

    async def import_catalog(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
        *,
        record_ids: Sequence[UUID] | None = None,
        exclude_record_ids: Sequence[UUID] | None = None,
    ) -> MerchantMigration:
        """Queue catalog import. Returns immediately; poll ``operation`` until it
        finishes. Idempotent: the worker only imports records still pending.
        """
        migration = await self._get_manageable(
            session, auth_subject, migration_id, for_update=True
        )
        if self._operation_blocks_new_work(migration):
            raise MigrationOperationInProgress()
        if migration.step not in IMPORTABLE_STEPS:
            raise CatalogImportNotReady()

        organization = await self._get_organization(session, migration)

        # The pre-check reports blockers but doesn't stop the import, and both the
        # org and the source account can change after it ran. One Stripe read,
        # before the worker starts, so a blocked import never looks in progress.
        adapter = await self._build_adapter(migration)
        blockers = import_blockers(organization, await adapter.get_source_account())
        if blockers:
            raise CatalogImportBlocked(blockers)

        operation = migration.operation
        repository = MerchantMigrationRepository.from_session(session)
        await repository.update(
            migration,
            update_dict={
                "operation": MerchantMigrationOperation(
                    status=MerchantMigrationOperationStatus.pending,
                    kind=MerchantMigrationOperationKind.import_catalog,
                    selection=self._build_selection(record_ids, exclude_record_ids),
                    last_progress_at=utc_now(),
                    subscription_tax_behavior=(
                        operation.subscription_tax_behavior if operation else None
                    ),
                )
            },
        )
        enqueue_job(_IMPORT_TASK, merchant_migration_id=migration.id)
        return migration

    async def execute_import(
        self, session: AsyncSession, migration_id: UUID
    ) -> MerchantMigrationImportReport | None:
        """Import one batch of the catalog, then re-enqueue until the pass is done.

        Each run is its own transaction. A deterministic failure marks the
        operation failed and stays on the review step. An unexpected failure
        rolls the batch back and retries while attempts remain.
        """
        migration = await self._load(session, migration_id)
        if migration is None:
            return None
        repository = MerchantMigrationRepository.from_session(session)
        await repository.refresh_for_update(migration)
        operation = migration.operation
        if (
            operation is None
            or not operation.is_active
            or operation.kind != MerchantMigrationOperationKind.import_catalog
        ):
            return None

        selection = operation.selection
        record_ids = (
            set(selection.record_ids)
            if selection is not None and selection.record_ids is not None
            else None
        )
        exclude_record_ids = (
            set(selection.exclude_record_ids)
            if selection is not None and selection.exclude_record_ids is not None
            else None
        )
        try:
            async with session.begin_nested():
                organization = await self._get_organization(session, migration)
                running = operation.model_copy(
                    update={
                        "status": MerchantMigrationOperationStatus.running,
                        "error": None,
                        "last_progress_at": utc_now(),
                    }
                )
                await repository.update(migration, update_dict={"operation": running})
                importer = CatalogImporter(
                    session,
                    migration,
                    organization,
                    AuthSubject(organization, {Scope.products_write}, None),
                    record_ids=record_ids,
                    exclude_record_ids=exclude_record_ids,
                )
                report = await importer.import_next_batch()
        except PolarError as error:
            log.warning(
                "merchant_migration.import_failed",
                merchant_migration_id=migration_id,
                error_type=type(error).__name__,
            )
            await repository.refresh_for_update(migration)
            await self._fail_operation(session, migration, _IMPORT_FAILURE, flush=True)
            return None
        except Exception as error:
            log.error(
                "merchant_migration.import_failed",
                merchant_migration_id=migration_id,
                **_import_failure_log_fields(error),
            )
            if can_retry():
                raise RuntimeError("merchant_migration.import_failed") from None
            await repository.refresh_for_update(migration)
            await self._fail_operation(session, migration, _IMPORT_FAILURE, flush=True)
            return None

        if report is None:
            await self._bump_operation(session, migration)
            enqueue_job(_IMPORT_TASK, merchant_migration_id=migration.id)
            return None

        update_dict: dict[str, object] = {"operation": self._done_operation(migration)}
        if migration.step == MerchantMigrationStep.pre_check:
            update_dict["step"] = MerchantMigrationStep.create_catalog
            report.step = MerchantMigrationStep.create_catalog
        else:
            report.step = migration.step
        await repository.update(migration, update_dict=update_dict, flush=True)
        return report

    async def get_benefits(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
    ) -> MerchantMigrationBenefits:
        migration = await self._get_manageable(session, auth_subject, migration_id)
        if migration.source_platform != MerchantMigrationSourcePlatform.lemon_squeezy:
            raise BenefitsUnavailable()
        records = await staged_records(session, migration)
        proposals = await list_proposals(
            session,
            migration.organization_id,
            [benefit_source(record) for record in records],
        )
        missing = await missing_files(
            session,
            migration.organization_id,
            proposals,
            {
                record.source_id
                for record in records
                if record.status == MerchantMigrationRecordStatus.failed
            },
        )
        product_ids = {
            product_id for proposal in proposals for product_id in proposal.product_ids
        }
        names = await ProductRepository.from_session(session).get_names_by_ids(
            migration.organization_id, product_ids
        )
        operation = migration.operation
        past_buyers_granted = None
        if (
            operation is not None
            and operation.kind == MerchantMigrationOperationKind.benefits
            and (operation.cursor or {}).get("past_purchases_granted")
        ):
            # Only what the run gave: the merchant can grant these by hand after.
            past_buyers_granted = await BenefitGrantRepository.from_session(
                session
            ).count_customers_granted_manually(
                [proposal.created.id for proposal in proposals if proposal.created],
                granted_before=operation.last_progress_at or utc_now(),
            )
        return MerchantMigrationBenefits(
            past_buyers_granted=past_buyers_granted,
            items=[
                MerchantMigrationBenefit(
                    id=proposal.source.source_id,
                    type=proposal.source.kind,
                    description=proposal.source.description,
                    activation_limit=settings.activation_limit if settings else None,
                    expires_ttl=settings.expires_ttl if settings else None,
                    expires_timeframe=settings.expires_timeframe if settings else None,
                    files=[
                        MerchantMigrationBenefitFile(name=file.name, size=file.size)
                        for file in proposal.source.files
                    ],
                    link_titles=[link.title for link in proposal.source.links],
                    products=[
                        MerchantMigrationBenefitProduct(
                            id=product_id, name=names[product_id]
                        )
                        for product_id in proposal.product_ids
                        if product_id in names
                    ],
                    benefit_id=proposal.created.id if proposal.created else None,
                    missing_files=missing.get(proposal.source.source_id, []),
                    for_one_time=proposal.source.for_one_time,
                )
                for proposal in proposals
                for settings in [proposal.source.license_keys]
            ],
        )

    async def add_missing_file(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
        missing_file_add: MerchantMigrationMissingFileAdd,
    ) -> MerchantMigrationBenefits:
        """Put a file the source refused, uploaded by the merchant, on its
        benefit. Once the benefit lacks none, its record counts as imported."""
        migration = await self._get_manageable(
            session, auth_subject, migration_id, for_update=True
        )
        if migration.source_platform != MerchantMigrationSourcePlatform.lemon_squeezy:
            raise BenefitsUnavailable()
        operation = migration.operation
        if (
            operation is not None
            and operation.is_active
            and operation.kind == MerchantMigrationOperationKind.benefits
        ):
            raise MigrationOperationInProgress()
        records = await staged_records(session, migration)
        record = next((r for r in records if r.source_id == missing_file_add.id), None)
        if record is None or record.status != MerchantMigrationRecordStatus.failed:
            raise MissingFileNotAccepted()
        proposals = [
            proposal
            for proposal in await list_proposals(
                session, migration.organization_id, [benefit_source(r) for r in records]
            )
            if proposal.source.source_id == record.source_id
        ]
        lacking = (
            await missing_files(
                session, migration.organization_id, proposals, {record.source_id}
            )
        ).get(record.source_id, [])
        file = await FileRepository.from_session(session).get_by_id(
            missing_file_add.file_id
        )
        if (
            not proposals
            or file is None
            or file.organization_id != migration.organization_id
            or file.service != FileServiceTypes.downloadable
            or not file.is_uploaded
            or not file.is_enabled
            or file.flagged_malicious_at is not None
            or file.name not in lacking
        ):
            raise MissingFileNotAccepted()

        benefit = await add_missing_file(
            session,
            redis,
            await self._get_organization(session, migration),
            proposals[0],
            file,
        )
        update_dict: dict[str, Any] = {"target_id": benefit.id}
        if lacking == [file.name]:
            update_dict |= {
                "status": MerchantMigrationRecordStatus.imported,
                "error": None,
            }
        await MerchantMigrationRecordRepository.from_session(session).update(
            record, update_dict=update_dict, flush=True
        )
        return await self.get_benefits(session, auth_subject, migration_id)

    async def set_up_benefits(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
        benefits_create: MerchantMigrationBenefitsCreate,
    ) -> MerchantMigration:
        """Queue creating the selected benefits. An empty selection skips the
        step. Safe to repeat: created benefits are found by their source key."""
        migration = await self._get_manageable(
            session, auth_subject, migration_id, for_update=True
        )
        await self._benefits_adapter(migration)
        # A stalled import still counts: once this leaves `create_catalog` the
        # import can't be retried. A set-up run can be replaced only once its
        # job is surely gone: a run copying files reads as stalled long before,
        # and it may also have waited in the queue.
        operation = migration.operation
        if (
            operation is not None
            and operation.is_active
            and (
                operation.kind != MerchantMigrationOperationKind.benefits
                or operation.last_progress_at is None
                or utc_now() - operation.last_progress_at < 2 * BENEFITS_RUN_LIMIT
            )
        ):
            raise MigrationOperationInProgress()
        if migration.step not in (
            MerchantMigrationStep.create_catalog,
            MerchantMigrationStep.set_up_benefits,
        ):
            raise BenefitsNotReady()
        organization = await self._get_organization(session, migration)
        if benefits_create.ids and organization.is_catalog_versioning_enabled:
            raise BenefitsCatalogVersioned()

        # Skipping clears a failed run, so the step reads as done.
        new_operation = (
            MerchantMigrationOperation(
                status=MerchantMigrationOperationStatus.pending,
                kind=MerchantMigrationOperationKind.benefits,
                cursor={
                    "benefit_ids": benefits_create.ids,
                    "grant_past_purchases": benefits_create.grant_past_purchases,
                    "run": str(uuid4()),
                },
                last_progress_at=utc_now(),
            )
            if benefits_create.ids
            else None
        )
        repository = MerchantMigrationRepository.from_session(session)
        await repository.update(
            migration,
            update_dict={
                "step": MerchantMigrationStep.set_up_benefits,
                "operation": new_operation,
            },
        )
        if new_operation is not None:
            enqueue_job(
                _BENEFITS_TASK,
                merchant_migration_id=migration.id,
                run=(new_operation.cursor or {})["run"],
            )
        return migration

    async def execute_benefits(
        self,
        session: AsyncSession,
        redis: Redis,
        migration_id: UUID,
        run: str,
        snapshot: SnapshotSession | None = None,
    ) -> None:
        """Create one benefit per run, then grant past purchases in a last run.
        Re-enqueues until both are done.

        The migration row is locked only at the end: copying a benefit's files
        can take long, and the dashboard reads and writes the row meanwhile.
        ``run`` is the run this job belongs to: a job of a replaced run, or its
        retry, stops."""
        migration = await self._load(session, migration_id, snapshot)
        if migration is None or not self._is_benefits_run(migration, run):
            return
        repository = MerchantMigrationRepository.from_session(session)
        operation = migration.operation
        assert operation is not None

        cursor = dict(operation.cursor or {})
        selected = set(cursor.get("benefit_ids", []))
        try:
            async with session.begin_nested():
                benefits = await self._migration_benefits(session, redis, migration)
                more = await benefits.create_next(selected)
                if not more and cursor.get("grant_past_purchases"):
                    next_page = await benefits.grant_purchases(
                        selected, int(cursor.get("purchases_page", 1))
                    )
                    if next_page is None:
                        cursor["grant_past_purchases"] = False
                        cursor["past_purchases_granted"] = True
                    else:
                        cursor["purchases_page"] = next_page
        except PolarError as error:
            log.warning(
                "merchant_migration.benefits_failed",
                merchant_migration_id=migration_id,
                error_type=type(error).__name__,
            )
            await repository.refresh_for_update(migration)
            if self._is_benefits_run(migration, run):
                await self._fail_operation(
                    session, migration, error.message, flush=True
                )
            return
        except Exception:
            log.exception(
                "merchant_migration.benefits_failed",
                merchant_migration_id=migration_id,
            )
            if can_retry():
                raise RuntimeError("merchant_migration.benefits_failed") from None
            await repository.refresh_for_update(migration)
            if self._is_benefits_run(migration, run):
                await self._fail_operation(
                    session, migration, _BENEFITS_FAILURE, flush=True
                )
            return

        await repository.refresh_for_update(migration)
        # A newer run replaced this one: leave it alone.
        if not self._is_benefits_run(migration, run):
            return
        operation = migration.operation
        assert operation is not None
        if more or cursor.get("grant_past_purchases"):
            await repository.update(
                migration,
                update_dict={
                    "operation": operation.model_copy(
                        update={
                            "status": MerchantMigrationOperationStatus.running,
                            "cursor": cursor,
                            "last_progress_at": utc_now(),
                        }
                    )
                },
            )
            enqueue_job(_BENEFITS_TASK, merchant_migration_id=migration.id, run=run)
            return
        await repository.update(
            migration,
            update_dict={
                "operation": self._done_operation(migration).model_copy(
                    update={"cursor": cursor}
                )
            },
            flush=True,
        )

    def _is_benefits_run(self, migration: MerchantMigration, run: str) -> bool:
        operation = migration.operation
        return (
            operation is not None
            and operation.is_active
            and operation.kind == MerchantMigrationOperationKind.benefits
            and (operation.cursor or {}).get("run") == run
        )

    def _assert_benefits_source(self, migration: MerchantMigration) -> None:
        """Without decrypting the key."""
        if migration.source_platform != MerchantMigrationSourcePlatform.lemon_squeezy:
            raise BenefitsUnavailable()
        if not migration.source_credentials.get("api_key_encrypted"):
            raise SourceNotConnected()

    def queue_past_purchases(self, migration: MerchantMigration) -> None:
        self._assert_benefits_source(migration)
        operation = migration.operation
        if (
            operation is not None
            and operation.is_active
            and operation.kind == MerchantMigrationOperationKind.benefits
        ):
            raise MigrationOperationInProgress()
        enqueue_job(_PAST_PURCHASES_TASK, merchant_migration_id=migration.id, page=1)

    async def execute_past_purchases(
        self,
        session: AsyncSession,
        redis: Redis,
        migration_id: UUID,
        page: int,
        snapshot: SnapshotSession | None = None,
    ) -> None:
        migration = await self._load(session, migration_id, snapshot)
        if migration is None or not migration.source_credentials.get(
            "api_key_encrypted"
        ):
            return
        try:
            benefits = await self._migration_benefits(session, redis, migration)
            next_page = await benefits.grant_purchases(None, page)
        except Exception:
            log.exception(
                "merchant_migration.past_purchases_failed",
                merchant_migration_id=migration.id,
                page=page,
            )
            if can_retry():
                raise
            return
        if next_page is not None:
            enqueue_job(
                _PAST_PURCHASES_TASK, merchant_migration_id=migration.id, page=next_page
            )
            return
        log.info(
            "merchant_migration.past_purchases_granted",
            merchant_migration_id=migration.id,
        )

    async def _migration_benefits(
        self, session: AsyncSession, redis: Redis, migration: MerchantMigration
    ) -> MigrationBenefits:
        return MigrationBenefits(
            session,
            redis,
            migration,
            await self._get_organization(session, migration),
            await self._benefits_adapter(migration),
        )

    async def _benefits_adapter(
        self, migration: MerchantMigration
    ) -> LemonSqueezyAdapter:
        self._assert_benefits_source(migration)
        adapter = await self._build_adapter(migration)
        assert isinstance(adapter, LemonSqueezyAdapter)
        return adapter

    async def get_pan_transfer(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
    ) -> PanTransferChecklist:
        """The card-move checklist. Returns an empty one before it's started, so
        the client can show the method and the destination account up front."""
        migration = await self._get_manageable(session, auth_subject, migration_id)
        steps = [step.model_copy() for step in migration.pan_transfer_steps]
        if steps:
            # Copies only: a GET must not persist, but stored checklists can
            # still be sitting on a key Polar no longer asks anyone to complete.
            self._advance_retired_steps(migration, steps)
        return self._checklist(migration, steps)

    async def stream_imported_customer_source_ids(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
    ) -> AsyncGenerator[str]:
        """Authorize the migration, then return a stream of the customer source
        IDs Stripe Copy still has to move, not only the imported ones despite
        the name: customers behind subscriptions taken over from an earlier
        migration are included, and customers whose cards are already on Polar
        are left out. Auth runs before the generator is returned so 403/404
        cannot land mid-stream."""
        await self._get_manageable(session, auth_subject, migration_id)
        repository = MerchantMigrationRecordRepository.from_session(session)
        return repository.stream_customer_source_ids_to_copy(migration_id)

    async def start_pan_transfer(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
    ) -> PanTransferChecklist:
        """Move the migration onto the card step and lay out its checklist. The
        catalog has to exist first: the checklist verifies cards against imported
        subscriptions, and there's nothing to verify against without them."""
        migration = await self._get_manageable(
            session, auth_subject, migration_id, for_update=True
        )
        if migration.pan_transfer_steps:
            raise PanTransferAlreadyStarted()
        ready_step = (
            MerchantMigrationStep.set_up_benefits
            if migration.source_platform
            == MerchantMigrationSourcePlatform.lemon_squeezy
            else MerchantMigrationStep.create_catalog
        )
        if migration.step != ready_step:
            raise PanTransferNotReady()
        self._ensure_ready_to_leave(migration)
        # The first step tells the merchant which Stripe account to send the cards
        # to. Without it configured we'd mark that step done while showing them
        # nothing, and they'd address the transfer to no one.
        if not settings.MERCHANT_MIGRATION_DESTINATION_STRIPE_ACCOUNT_ID:
            raise PanTransferUnavailable()
        if migration.provider_starts_copy and settings.is_sandbox():
            raise ProviderCopyUnavailableInSandbox()

        steps = pan_transfer.build(
            migration.pan_transfer_method,
            provider_starts_copy=migration.provider_starts_copy,
        )
        step = MerchantMigrationStep.copy_cards
        repository = MerchantMigrationRepository.from_session(session)
        if await self._cards_already_on_polar(session, migration):
            steps = pan_transfer.skip_to(
                migration.pan_transfer_method,
                steps,
                STEP_CUTOVER,
                note=_CARDS_ALREADY_ON_POLAR,
            )
            step = MerchantMigrationStep.activate_subscriptions
        elif (
            migration.provider_starts_copy
            and await repository.stripe_copy_completed_earlier(migration)
        ):
            # Lemon Squeezy copies every customer of a store, and only once: a
            # later migration's cards are already on Polar, and asking for
            # another copy would leave the merchant stuck.
            steps = pan_transfer.skip_to(
                migration.pan_transfer_method,
                steps,
                STEP_VERIFY_CARDS,
                note=_PROVIDER_ALREADY_COPIED,
            )
            enqueue_job(
                _STEP_TASKS[STEP_VERIFY_CARDS], merchant_migration_id=migration.id
            )
        await repository.update(
            migration,
            update_dict={"step": step, "pan_transfer_steps": steps},
        )
        self._enqueue_waiting_for_ops(migration, steps)
        return self._checklist(migration, steps)

    async def finish_without_subscriptions(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
    ) -> MerchantMigration:
        """Complete a migration that only brought benefits over. Card movement
        and the switch exist for subscriptions, so with none to move they'd
        leave the merchant on steps with nothing to do."""
        migration = await self._get_manageable(
            session, auth_subject, migration_id, for_update=True
        )
        if migration.source_platform != MerchantMigrationSourcePlatform.lemon_squeezy:
            raise BenefitsUnavailable()
        if migration.step in _BEFORE_BENEFITS:
            raise BenefitsNotReady()
        if migration.step != MerchantMigrationStep.set_up_benefits:
            raise MigrationNotFinishable()
        self._ensure_ready_to_leave(migration)
        # The same classification the review counts come from, so the button
        # and this check agree on what can still move.
        subscriptions = await self._classify_staged(
            session, migration, [PrecheckEntity.subscriptions]
        )
        if any(
            item.status == PrecheckRecordStatus.importable for item in subscriptions
        ):
            raise MigrationNotFinishable()

        log.info("merchant_migration.completed", merchant_migration_id=migration.id)
        repository = MerchantMigrationRepository.from_session(session)
        await repository.update(
            migration,
            update_dict={
                "step": MerchantMigrationStep.completed,
                "source_credentials": self._without_source_key(migration),
            },
        )
        return migration

    def _ensure_ready_to_leave(self, migration: MerchantMigration) -> None:
        # Stalled counts too: once this leaves `create_catalog` the import can't
        # be retried, and whatever it hadn't prepared would never be switched.
        operation = migration.operation
        if operation is not None and operation.is_active:
            raise MigrationOperationInProgress()
        # Moving on would leave the step, and a failed run with it: it could
        # never be retried. Skipping the step ends the run instead.
        if (
            operation is not None
            and operation.kind == MerchantMigrationOperationKind.benefits
            and operation.status == MerchantMigrationOperationStatus.failed
        ):
            raise BenefitsNotReady()

    async def _cards_already_on_polar(
        self, session: AsyncSession, migration: MerchantMigration
    ) -> bool:
        """Whether every subscription to switch already has the card it charges on
        Polar, typically moved by an earlier migration of the same account. The
        switch moves a subscription without a card, so one missing card keeps
        the checklist."""
        if (
            migration.source_platform != MerchantMigrationSourcePlatform.stripe
            or migration.pan_transfer_method != pan_transfer.PanTransferMethod.pan_copy
        ):
            return False
        return await MerchantMigrationRecordRepository.from_session(
            session
        ).every_switchable_subscription_has_a_card(migration.id, exact=True)

    async def complete_pan_step(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
        key: str,
        *,
        inputs: dict[str, str],
    ) -> PanTransferChecklist:
        """Complete a merchant-owned step. Steps owned by Polar Ops, Stripe or the
        source provider are moved from the backoffice, not here."""
        migration = await self._get_manageable(
            session, auth_subject, migration_id, for_update=True
        )
        return await self._complete_pan_step(
            session, migration, key, actor=PanStepActor.merchant, inputs=inputs
        )

    async def complete_pan_step_as_ops(
        self,
        session: AsyncSession,
        migration: MerchantMigration,
        key: str,
        *,
        inputs: dict[str, str],
    ) -> PanTransferChecklist:
        """Complete a step from the backoffice. Ops move their own steps, and the
        ones we only observe (Stripe, the source provider); they can also complete
        a merchant step to unblock someone who is stuck. Admin-gated by the caller,
        so there is no auth subject to scope on."""
        return await self._complete_pan_step(
            session, migration, key, actor=PanStepActor.ops, inputs=inputs
        )

    async def _complete_pan_step(
        self,
        session: AsyncSession,
        migration: MerchantMigration,
        key: str,
        *,
        actor: PanStepActor,
        inputs: dict[str, str],
    ) -> PanTransferChecklist:
        if not migration.pan_transfer_steps:
            raise PanTransferNotStarted()

        steps = pan_transfer.complete(
            migration.pan_transfer_method,
            list(migration.pan_transfer_steps),
            key,
            actor=actor,
            inputs=inputs,
        )
        await self._advance_checklist(session, migration, steps)
        return self._checklist(migration, steps)

    async def _advance_checklist(
        self,
        session: AsyncSession,
        migration: MerchantMigration,
        steps: Sequence[PanTransferStep],
    ) -> None:
        """Persist progress and start work for the current Polar-managed step."""
        current = pan_transfer.current(steps)
        update_dict: dict[str, object] = {"pan_transfer_steps": steps}
        if current is not None:
            migration_step = _MIGRATION_STEP_BY_PAN_STEP.get(current.key)
            if migration_step is not None:
                update_dict["step"] = migration_step
        repository = MerchantMigrationRepository.from_session(session)
        await repository.update(migration, update_dict=update_dict)

        task = _STEP_TASKS.get(current.key) if current else None
        if task is not None:
            enqueue_job(task, merchant_migration_id=migration.id)
        if current is not None and current.key == STEP_CUTOVER:
            await self._send_switch_ready_email(session, migration)
        self._enqueue_waiting_for_ops(migration, steps)

    def _enqueue_waiting_for_ops(
        self, migration: MerchantMigration, steps: Sequence[PanTransferStep]
    ) -> None:
        step = pan_transfer.current_ops_step(steps)
        if step is not None:
            enqueue_job(
                "merchant_migration.notify_waiting_for_ops",
                merchant_migration_id=migration.id,
                step_key=step.key,
            )

    async def _send_switch_ready_email(
        self, session: AsyncReadSession, migration: MerchantMigration
    ) -> None:
        organization = await OrganizationRepository.from_session(session).get_by_id(
            migration.organization_id
        )
        if organization is None:
            return
        migration_url = settings.generate_frontend_url(
            organization.dashboard_path(f"/settings/migrations/{migration.id}")
        )
        members = await user_organization_service.list_managers(
            session, organization.id
        )
        for member in members:
            enqueue_email_template(
                MerchantMigrationSwitchReadyEmail(
                    props=MerchantMigrationSwitchReadyProps(
                        email=member.user.email,
                        organization_name=organization.display_name,
                        source_platform=migration.source_platform.label,
                        migration_url=migration_url,
                    )
                ),
                to_email_addr=member.user.email,
                subject=f"Ready to switch billing to Polar for {organization.display_name}",
            )

    async def annotate_pan_step(
        self,
        session: AsyncSession,
        migration: MerchantMigration,
        key: str,
        *,
        note: str | None = None,
        expected_at: datetime | None = None,
        clear_expected_at: bool = False,
        in_progress: bool = False,
    ) -> PanTransferChecklist:
        """Say what a step we're waiting on is doing and when it should land, so a
        weeks-long wait reads as progress to the merchant instead of silence."""
        if not migration.pan_transfer_steps:
            raise PanTransferNotStarted()

        steps = pan_transfer.annotate(
            list(migration.pan_transfer_steps),
            key,
            note=note,
            expected_at=expected_at,
            clear_expected_at=clear_expected_at,
            in_progress=in_progress,
        )
        repository = MerchantMigrationRepository.from_session(session)
        await repository.update(migration, update_dict={"pan_transfer_steps": steps})
        return self._checklist(migration, steps)

    async def import_payment_method_mappings(
        self,
        session: AsyncSession,
        migration: MerchantMigration,
        contents: bytes,
    ) -> PaymentMethodMappingImport:
        mapping_file, customer_ids = await self.check_payment_method_mapping(
            session, migration, contents
        )
        bound = await self._bind_copied_stripe_customers(
            session, migration, customer_ids
        )
        payment_methods = await self._link_mapped_payment_methods(
            session, bound, mapping_file.mappings
        )
        await self._rewrite_staged_payment_methods(
            session, migration.id, payment_methods
        )
        skipped = mapping_file.customer_ids - customer_ids.keys()
        not_migrated = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_extracted_copied_stripe_customer_ids(migration.organization_id, skipped)
        return PaymentMethodMappingImport(
            not_migrated_customers=len(not_migrated),
            unknown_customers=len(skipped - not_migrated),
        )

    async def check_payment_method_mapping(
        self,
        session: AsyncReadSession,
        migration: MerchantMigration,
        contents: bytes,
    ) -> tuple[PaymentMethodMappingFile, dict[str, UUID]]:
        mapping_file = parse_payment_method_mapping_csv(contents)
        if not mapping_file.customer_ids:
            raise PaymentMethodMappingCSVError("The mapping has no customers.")
        customer_ids = await self._mapped_customer_ids(
            session, migration, mapping_file.customer_ids
        )
        # Refuse a mapping with none of this merchant's customers: Stripe writes
        # the file, so its customer IDs are the only thing tying it to us, and
        # they are unique across Stripe accounts. Unknown ones alone are fine: a
        # copy can cover customers the merchant left out or will move in a later
        # migration.
        if not customer_ids:
            raise PaymentMethodMappingCSVError(
                f"None of the {len(mapping_file.customer_ids)} customers in this "
                "mapping belong to this organization. Check that it is this "
                "merchant's file."
            )
        return mapping_file, customer_ids

    async def _mapped_customer_ids(
        self,
        session: AsyncReadSession,
        migration: MerchantMigration,
        stripe_customer_ids: frozenset[str],
    ) -> dict[str, UUID]:
        """The Polar customer each copied Stripe customer belongs to. The import
        stages it. Another source's customer may also carry it already as its
        Stripe customer: bound at import before the copy landed, or not
        migrated at all."""
        customer_ids = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_imported_customer_ids_by_copied_stripe_id(
            migration.organization_id, stripe_customer_ids
        )
        if migration.source_platform != MerchantMigrationSourcePlatform.stripe:
            bound = await CustomerRepository.from_session(
                session
            ).get_ids_by_stripe_customer_ids(
                migration.organization_id, stripe_customer_ids - customer_ids.keys()
            )
            customer_ids = {**bound, **customer_ids}
        return customer_ids

    async def _bind_copied_stripe_customers(
        self,
        session: AsyncSession,
        migration: MerchantMigration,
        customer_ids: Mapping[str, UUID],
    ) -> dict[str, Customer]:
        """Move each customer onto its copied Stripe customer, which only exists
        on our account once the copy lands: its cards are there, and renewals
        charge them through it. A customer charged on its own Stripe customer
        while the copy ran keeps it, since moving would break those charges."""
        repository = CustomerRepository.from_session(session)
        customers = {
            customer.id: customer
            for customer in await repository.get_all_by_organization_and_ids(
                migration.organization_id, customer_ids.values()
            )
        }
        charged_ids = await repository.get_stripe_customer_charged_ids(
            [
                customer.id
                for stripe_customer_id, customer_id in customer_ids.items()
                if (customer := customers.get(customer_id)) is not None
                and customer.stripe_customer_id not in (None, stripe_customer_id)
            ]
        )
        bound: dict[str, Customer] = {}
        for stripe_customer_id, customer_id in customer_ids.items():
            customer = customers.get(customer_id)
            if customer is None:
                continue
            if customer.stripe_customer_id != stripe_customer_id:
                if customer.id in charged_ids:
                    log.info(
                        "merchant_migration.copied_stripe_customer_kept_own",
                        merchant_migration_id=migration.id,
                        customer_id=customer.id,
                    )
                    continue
                await repository.update(
                    customer, update_dict={"stripe_customer_id": stripe_customer_id}
                )
            bound[stripe_customer_id] = customer
        return bound

    async def match_payment_method_mapping(
        self, session: AsyncReadSession, contents: bytes, *, filename: str = ""
    ) -> PaymentMethodMappingMatch:
        """The migrations waiting on their Stripe copy that this mapping can
        belong to, best first. Stripe customer IDs are unique across accounts, so
        a migration with any of them is a real candidate, even one still on an
        earlier step because the merchant never entered the copy request. Stripe
        names the file after the copy request, which tells apart migrations
        sharing customers, like a second Lemon Squeezy migration in the same
        organization."""
        mapping_file = parse_payment_method_mapping_csv(contents)
        if not mapping_file.customer_ids:
            raise PaymentMethodMappingCSVError("The mapping has no customers.")
        found = pan_transfer.MIGRATION_REQUEST_ID_SEARCH_PATTERN.search(filename)
        request_id = found.group() if found is not None else None
        repository = MerchantMigrationRepository.from_session(session)
        candidates: list[PaymentMethodMappingCandidate] = []
        for migration in await repository.list_awaiting_stripe_copy():
            steps = migration.pan_transfer_steps
            if not pan_transfer.reaches_stripe_copy(steps):
                continue
            known = await self._mapped_customer_ids(
                session, migration, mapping_file.customer_ids
            )
            if not known:
                continue
            request_id_matches = (
                request_id is not None
                and pan_transfer.matches_migration_request_id(steps, request_id)
            )
            candidates.append(
                PaymentMethodMappingCandidate(
                    migration,
                    len(known),
                    request_id_matches,
                    request_id is not None
                    and not request_id_matches
                    and pan_transfer.stored_migration_request_id(steps) is not None,
                )
            )
        candidates.sort(
            key=lambda candidate: (
                not candidate.request_id_matches,
                -candidate.matched_customers,
            )
        )
        return PaymentMethodMappingMatch(
            len(mapping_file.customer_ids),
            len(mapping_file.mappings),
            request_id,
            candidates,
        )

    async def catch_up_to_stripe_copy(
        self,
        session: AsyncSession,
        migration: MerchantMigration,
        *,
        request_id: str | None,
    ) -> None:
        """Make the Stripe copy current once its mapping is here, settling any
        step the merchant or ops left open before it. Ops-only: the caller
        checks the copy is still ahead with `reaches_stripe_copy`."""
        steps = pan_transfer.catch_up_to_stripe_copy(
            migration.pan_transfer_method,
            list(migration.pan_transfer_steps),
            request_id=request_id,
            note=_MAPPING_ARRIVED_FIRST,
        )
        await self._advance_checklist(session, migration, steps)

    async def start_card_mapping_import(
        self,
        redis: Redis,
        files: Sequence[tuple[card_mapping_import.CardMappingImportFile, bytes]],
    ) -> UUID:
        """Queue one job per mapping file. Checking every card with Stripe takes
        minutes for a large batch, longer than a request may run."""
        import_id = await card_mapping_import.create(redis, files)
        for index in range(len(files)):
            enqueue_job(
                "merchant_migration.import_card_mapping",
                import_id=import_id,
                index=index,
            )
        return import_id

    async def run_card_mapping_import(
        self,
        redis: Redis,
        import_id: UUID,
        index: int,
        *,
        transaction: SnapshotSession,
    ) -> None:
        """Import one queued file in its own transaction, so its progress only
        says imported once the import is committed."""
        file = await card_mapping_import.get_file(redis, import_id, index)
        if file is None or file.status.finished:
            return
        contents = await card_mapping_import.get_contents(redis, import_id, index)
        if contents is None:
            await card_mapping_import.save_file(
                redis,
                import_id,
                index,
                file.with_status(
                    card_mapping_import.CardMappingImportStatus.failed,
                    "The file expired before it was imported. Upload it again.",
                ),
            )
            return
        if not await card_mapping_import.claim_migration(
            redis, file.migration_id, import_id
        ):
            await card_mapping_import.save_file(
                redis,
                import_id,
                index,
                file.with_status(
                    card_mapping_import.CardMappingImportStatus.failed,
                    "Another import of this migration's card mapping is running. "
                    "Check the migration once it finishes.",
                ),
            )
            await card_mapping_import.delete_contents(redis, import_id, index)
            return
        try:
            await self._run_claimed_card_mapping_import(
                redis, import_id, index, file, contents, transaction=transaction
            )
        finally:
            await card_mapping_import.release_migration(redis, file.migration_id)

    async def _run_claimed_card_mapping_import(
        self,
        redis: Redis,
        import_id: UUID,
        index: int,
        file: card_mapping_import.CardMappingImportFile,
        contents: bytes,
        *,
        transaction: SnapshotSession,
    ) -> None:
        await card_mapping_import.save_file(
            redis,
            import_id,
            index,
            file.with_status(card_mapping_import.CardMappingImportStatus.running),
        )
        try:
            async with transaction() as session:
                try:
                    async with session.begin_nested():
                        skipped = await self._import_card_mapping(
                            session, file, contents
                        )
                except (
                    PaymentMethodMappingCSVError,
                    MerchantMigrationError,
                    stripe_lib.StripeError,
                ) as e:
                    outcome = file.with_status(
                        card_mapping_import.CardMappingImportStatus.failed, str(e)
                    )
                else:
                    outcome = file.with_status(
                        card_mapping_import.CardMappingImportStatus.imported,
                        not_migrated_customers=skipped.not_migrated_customers,
                        unknown_customers=skipped.unknown_customers,
                    )
        except BaseException:
            await card_mapping_import.save_file(
                redis,
                import_id,
                index,
                file.with_status(
                    card_mapping_import.CardMappingImportStatus.failed,
                    "The import failed unexpectedly. Try this file again.",
                ),
            )
            raise
        await card_mapping_import.save_file(redis, import_id, index, outcome)
        await card_mapping_import.delete_contents(redis, import_id, index)

    async def _import_card_mapping(
        self,
        session: AsyncSession,
        file: card_mapping_import.CardMappingImportFile,
        contents: bytes,
    ) -> PaymentMethodMappingImport:
        """Check the cards with Stripe before locking the migration: that takes
        minutes for a large file, and the lock would hold back every other
        write to it meanwhile."""
        repository = MerchantMigrationRepository.from_session(session)
        migration = await repository.get_by_id(file.migration_id)
        self._check_awaiting_stripe_copy(migration)
        assert migration is not None
        skipped = await self.import_payment_method_mappings(
            session, migration, contents
        )
        await repository.refresh_for_update(migration)
        self._check_awaiting_stripe_copy(migration)
        current = pan_transfer.current(migration.pan_transfer_steps)
        if current is not None and current.key != pan_transfer.STEP_STRIPE_COPY:
            await self.catch_up_to_stripe_copy(
                session, migration, request_id=file.request_id
            )
        await self.complete_pan_step_as_ops(
            session, migration, pan_transfer.STEP_STRIPE_COPY, inputs={}
        )
        return skipped

    def _check_awaiting_stripe_copy(self, migration: MerchantMigration | None) -> None:
        if (
            migration is None
            or migration.step in MERCHANT_MIGRATION_FINISHED_STEPS
            or not pan_transfer.reaches_stripe_copy(migration.pan_transfer_steps)
        ):
            raise PaymentMethodMappingCSVError(
                "The migration is no longer waiting on its Stripe copy."
            )

    async def _link_mapped_payment_methods(
        self,
        session: AsyncSession,
        customers: Mapping[str, Customer],
        mappings: Sequence[PaymentMethodMapping],
    ) -> MappedPaymentMethods:
        payment_methods: MappedPaymentMethods = {}
        for mapping in mappings:
            customer = customers.get(mapping.customer_id)
            if customer is None:
                continue
            payment_method = await link_mapped_payment_method(
                session,
                customer,
                mapping,
            )
            if payment_method is None:
                continue
            payment_methods[mapping.customer_id, mapping.source_payment_method_id] = (
                payment_method
            )
        return payment_methods

    async def _rewrite_staged_payment_methods(
        self,
        session: AsyncSession,
        migration_id: UUID,
        payment_methods: MappedPaymentMethods,
    ) -> None:
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        async for record in record_repository.stream_imported_subscriptions(
            migration_id
        ):
            staged = _staged_subscription(record)
            if staged is None or staged.payment_method is None:
                continue
            payment_method = payment_methods.get(
                (staged.customer_source_id, staged.payment_method.source_id)
            )
            if payment_method is None:
                continue
            staged.payment_method.source_id = payment_method.processor_id
            await record_repository.update(
                record, update_dict={"canonical": serialize(staged)}
            )

    async def run_card_verification(
        self, session: AsyncSession, migration_id: UUID, *, offset: int = 0
    ) -> None:
        repository = MerchantMigrationRepository.from_session(session)
        migration = await repository.get_by_id(migration_id)
        if migration is None:
            log.warning(
                "merchant_migration.missing", merchant_migration_id=migration_id
            )
            return
        if migration.exact_card_mapping:
            await repository.refresh_for_update(migration)
            await self._complete_step(session, migration, STEP_VERIFY_CARDS)
            return

        record_repository = MerchantMigrationRecordRepository.from_session(session)
        records = await record_repository.list_imported_subscriptions(
            migration.id, offset=offset, limit=CARD_VERIFICATION_BATCH_SIZE
        )
        customer_repository = CustomerRepository.from_session(session)
        resolved: ResolvedCards = {}
        for record in records:
            staged = _staged_subscription(record)
            if staged is None:
                continue
            customer_record = await record_repository.get_imported_customer_dependency(
                migration.organization_id, staged.customer_source_id
            )
            if customer_record is None or customer_record.target_id is None:
                continue
            customer = await customer_repository.get_by_id(customer_record.target_id)
            if customer is None:
                continue
            await self._resolve_card(session, record, customer, resolved)

        if len(records) == CARD_VERIFICATION_BATCH_SIZE:
            enqueue_job(
                "merchant_migration.verify_cards",
                merchant_migration_id=migration.id,
                offset=offset + CARD_VERIFICATION_BATCH_SIZE,
            )
            return

        await repository.refresh_for_update(migration)
        await self._complete_step(session, migration, STEP_VERIFY_CARDS)

    async def _resolve_card(
        self,
        session: AsyncSession,
        record: MerchantMigrationRecord,
        customer: Customer,
        resolved: ResolvedCards,
    ) -> PaymentMethod | None:
        """The method to charge, resolved once per customer and source method
        rather than once per subscription they hold."""
        source_method = _staged_payment_method(record)
        key = _CardLookup(
            customer_id=customer.id,
            source_method_id=source_method.source_id if source_method else None,
        )
        if key not in resolved:
            try:
                resolved[key] = await link_payment_method(
                    session, customer, source_method=source_method
                )
            except AmbiguousCopiedCard as e:
                log.error(
                    "merchant_migration.verify_cards.card_resolution_error",
                    merchant_migration_id=record.merchant_migration_id,
                    record_id=record.id,
                    customer_id=customer.id,
                    error=str(e),
                )
                resolved[key] = None
        return resolved[key]

    async def _complete_step(
        self, session: AsyncSession, migration: MerchantMigration, key: str
    ) -> None:
        """Mark a step Polar performs as done. A no-op when it isn't ours to
        move — the work already finished once, or the merchant restarted."""
        current = pan_transfer.current(migration.pan_transfer_steps)
        if current is None or current.key != key:
            return
        steps = pan_transfer.complete(
            migration.pan_transfer_method,
            list(migration.pan_transfer_steps),
            key,
            actor=PanStepActor.system,
            inputs={},
        )
        await self._advance_checklist(session, migration, steps)

    async def get_cutover_report(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
    ) -> MerchantMigrationCutoverReport:
        migration = await self._get_manageable(session, auth_subject, migration_id)
        return await self._cutover_report(session, migration)

    async def start_cutover(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
        *,
        record_ids: Sequence[UUID] | None = None,
        exclude_record_ids: Sequence[UUID] | None = None,
    ) -> MerchantMigrationCutoverReport:
        """Switch the picked imported subscriptions over to Polar.

        Serves both the first confirmation and every retry: records the
        selection, re-opens skipped/failed rows, and kicks the worker. Only
        reachable once the card checklist has advanced to the switch step.
        """
        migration = await self._get_manageable(
            session, auth_subject, migration_id, for_update=True
        )
        # The switch needs the key, which finishing the migration deletes.
        if (
            migration.step in MERCHANT_MIGRATION_FINISHED_STEPS
            or not migration.source_credentials.get("api_key_encrypted")
        ):
            raise CutoverNotStarted(_FINISHED_CUTOVER_ERROR)
        if migration.pan_transfer_steps:
            steps = list(migration.pan_transfer_steps)
            if self._advance_retired_steps(migration, steps):
                await self._advance_checklist(session, migration, steps)
        if not self._cutover_reachable(migration):
            raise CutoverNotStarted()

        selection = self._build_selection(record_ids, exclude_record_ids)
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        await record_repository.reset_cutover(migration.id, selection)

        repository = MerchantMigrationRepository.from_session(session)
        await repository.update(
            migration,
            update_dict={
                "operation": MerchantMigrationOperation(
                    status=MerchantMigrationOperationStatus.running,
                    kind=MerchantMigrationOperationKind.cutover,
                    selection=selection,
                    last_progress_at=utc_now(),
                )
            },
        )

        current = pan_transfer.current(migration.pan_transfer_steps)
        if current is not None and current.key == STEP_CUTOVER:
            await self._complete_pan_step(
                session,
                migration,
                STEP_CUTOVER,
                actor=PanStepActor.merchant,
                inputs={},
            )
        else:
            enqueue_job(
                "merchant_migration.cutover", merchant_migration_id=migration.id
            )
        return await self._cutover_report(session, migration)

    async def run_cutover(self, session: AsyncSession, migration_id: UUID) -> None:
        """Switch one subscription over, then hand off to the next run.

        One subscription per run, each in its own transaction: the irreversible
        half is a cancellation on the merchant's provider, so a batch that dies
        halfway must not replay cancellations it already committed.
        """
        migration = await self._load(session, migration_id)
        if migration is None:
            return
        operation = migration.operation
        if operation is not None and not operation.is_active:
            return
        if operation is not None and operation.is_stalled():
            # The report already shows a stalled run as stopped, so a late job
            # must not resume switching behind it.
            loaded_progress_at = operation.last_progress_at
            await MerchantMigrationRepository.from_session(session).refresh_for_update(
                migration
            )
            current_operation = migration.operation
            if (
                current_operation is not None
                and current_operation.is_stalled()
                and current_operation.last_progress_at == loaded_progress_at
            ):
                await self._fail_operation(session, migration, _STALLED_CUTOVER_ERROR)
            return
        if not self._cutover_started(migration):
            log.warning(
                "merchant_migration.cutover.not_confirmed",
                merchant_migration_id=migration.id,
            )
            return
        organization = await self._get_organization(session, migration)
        if not organization.can_renew_subscriptions:
            log.warning(
                "merchant_migration.cutover.renewals_disabled",
                merchant_migration_id=migration.id,
                organization_id=organization.id,
            )
            await self._fail_operation(
                session,
                migration,
                "Organization renewals are disabled; subscriptions stay on the source.",
            )
            return

        selection = (
            migration.operation.selection if migration.operation is not None else None
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        record = await record_repository.get_next_cutover_candidate(
            migration.id, selection
        )
        if record is None:
            if await record_repository.has_pending_cutover_candidates(
                migration.id, selection
            ):
                return
            await self._finish_cutover(session, migration)
            return

        outcome = await SubscriptionCutover(
            session, migration, await self._build_adapter(migration)
        ).run(record)
        await record_repository.update(
            record,
            update_dict={
                "cutover_status": outcome.status,
                "cutover_error": outcome.message,
            },
        )
        await self._bump_operation(session, migration)
        enqueue_job("merchant_migration.cutover", merchant_migration_id=migration.id)

    async def _finish_cutover(
        self, session: AsyncSession, migration: MerchantMigration
    ) -> None:
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        selection = (
            migration.operation.selection if migration.operation is not None else None
        )
        counts = await record_repository.count_cutover_statuses(migration.id, selection)
        completed_steps = self._complete_polar_app_step(
            migration, STEP_MOVE_SUBSCRIPTIONS
        )
        update_dict: dict[str, object] = {"operation": self._done_operation(migration)}
        # A switch of a subset must not finish the migration: it would read as
        # done while prepared subscriptions still bill on the source.
        if not await record_repository.has_pending_cutover_candidates(migration.id):
            log.info("merchant_migration.completed", merchant_migration_id=migration.id)
            # The key and the step change together, so a migration only loses its
            # key once nothing is left to switch.
            update_dict["step"] = MerchantMigrationStep.completed
            update_dict["source_credentials"] = self._without_source_key(migration)
        if completed_steps is not None:
            # `annotate` refuses a completed step, so the receipt note goes on
            # the step object directly before the completion is persisted.
            steps = list(completed_steps)
            note = self._cutover_note(counts)
            for step in steps:
                if step.key == STEP_MOVE_SUBSCRIPTIONS:
                    step.note = note
            update_dict["pan_transfer_steps"] = steps
        await MerchantMigrationRepository.from_session(session).update(
            migration, update_dict=update_dict
        )

    async def _fail_operation(
        self,
        session: AsyncSession,
        migration: MerchantMigration,
        error: str,
        *,
        flush: bool = False,
    ) -> None:
        operation = migration.operation
        log.warning(
            "merchant_migration.operation_failed",
            merchant_migration_id=migration.id,
            organization_id=migration.organization_id,
            source_platform=migration.source_platform,
            kind=operation.kind if operation else None,
            phase=(operation.cursor or {}).get("phase") if operation else None,
        )
        await MerchantMigrationRepository.from_session(session).update(
            migration,
            update_dict={"operation": self._failed_operation(migration, error)},
            flush=flush,
        )

    async def close(
        self,
        session: AsyncSession,
        migration_id: UUID,
        *,
        idle_since: datetime | None = None,
    ) -> bool:
        """Take one bounded step towards closing a migration, and return whether
        it changed anything. With ``idle_since``, only a migration with no
        activity since then is closed; without it, Polar staff close it now.

        First delete the records never imported, one batch per call. Then, in a
        single call, delete the stored source key and mark the migration
        closed, so no other step ever sees a migration without its key that
        isn't closed. Call it again, in a new transaction, until it returns
        False. Imported records stay: they map source objects to their Polar
        counterparts. Each call holds the row lock `start_cutover` takes.
        """
        repository = MerchantMigrationRepository.from_session(session)
        migration = await repository.get_by_id(migration_id, for_update=True)
        if (
            migration is None
            or migration.step in MERCHANT_MIGRATION_FINISHED_STEPS
            or (
                idle_since is not None
                and (migration.modified_at or migration.created_at) >= idle_since
            )
            or self._operation_blocks_new_work(migration)
        ):
            return False

        record_repository = MerchantMigrationRecordRepository.from_session(session)
        if await record_repository.delete_pending_batch(
            migration.id, batch_size=CLOSE_DELETE_BATCH_SIZE
        ):
            return True

        log.info(
            "merchant_migration.closed",
            merchant_migration_id=migration.id,
            closed_from=migration.step,
        )
        await repository.update(
            migration,
            update_dict={
                "source_credentials": self._without_source_key(migration),
                "step": MerchantMigrationStep.closed,
            },
        )
        return True

    def _without_source_key(self, migration: MerchantMigration) -> dict[str, Any]:
        return {
            key: value
            for key, value in migration.source_credentials.items()
            if key != "api_key_encrypted"
        }

    def _operation_blocks_new_work(self, migration: MerchantMigration) -> bool:
        operation = migration.operation
        return (
            operation is not None and operation.is_active and not operation.is_stalled()
        )

    def _complete_polar_app_step(
        self,
        migration: MerchantMigration,
        key: str,
        # `Sequence`, not `list`: this class defines a `list` method, which would
        # shadow the builtin in an annotation evaluated in the class body.
    ) -> Sequence[PanTransferStep] | None:
        """Mark a step Polar performs as done, or None when it isn't ours to move
        — the work already finished once, or the merchant restarted."""
        current = pan_transfer.current(migration.pan_transfer_steps)
        if current is None or current.key != key:
            return None
        return pan_transfer.complete(
            migration.pan_transfer_method,
            list(migration.pan_transfer_steps),
            key,
            actor=PanStepActor.system,
            inputs={},
        )

    async def _bump_operation(
        self, session: AsyncSession, migration: MerchantMigration
    ) -> None:
        """Refresh ``last_progress_at`` so a hang past ``STALL_THRESHOLD`` is
        detectable on the next report poll."""
        operation = migration.operation
        if operation is None:
            return
        updated = operation.model_copy(update={"last_progress_at": utc_now()})
        await MerchantMigrationRepository.from_session(session).update(
            migration, update_dict={"operation": updated}
        )

    def _done_operation(
        self, migration: MerchantMigration
    ) -> MerchantMigrationOperation:
        operation = migration.operation
        if operation is None:
            return MerchantMigrationOperation(
                status=MerchantMigrationOperationStatus.done,
                last_progress_at=utc_now(),
            )
        return operation.model_copy(
            update={
                "status": MerchantMigrationOperationStatus.done,
                "last_progress_at": utc_now(),
            }
        )

    def _failed_operation(
        self, migration: MerchantMigration, error: str
    ) -> MerchantMigrationOperation:
        operation = migration.operation
        if operation is None:
            return MerchantMigrationOperation(
                status=MerchantMigrationOperationStatus.failed,
                error=error,
                last_progress_at=utc_now(),
            )
        return operation.model_copy(
            update={
                "status": MerchantMigrationOperationStatus.failed,
                "error": error,
                "last_progress_at": utc_now(),
            }
        )

    def _cutover_note(
        self, counts: dict[MerchantMigrationCutoverStatus | None, int]
    ) -> str:
        moved = counts.get(MerchantMigrationCutoverStatus.moved, 0)
        left = counts.get(MerchantMigrationCutoverStatus.skipped, 0) + counts.get(
            MerchantMigrationCutoverStatus.failed, 0
        )
        note = (
            f"Polar now bills {moved} subscription(s), and stopped them on your source."
        )
        if left:
            note += (
                f" {left} didn't move; open the subscriptions list to "
                "see why, and switch them again once they're sorted."
            )
        return note

    async def _cutover_report(
        self, session: AsyncReadSession, migration: MerchantMigration
    ) -> MerchantMigrationCutoverReport:
        # Catalog-wide counts so the switch table tabs match every imported row,
        # even when the active run only covers a selection. The finish note still
        # scopes to the selection via `_finish_cutover`.
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        counts = await record_repository.count_cutover_statuses(migration.id)
        pending = counts.get(None, 0)
        card_counts = Counter(
            card_status(method_metadata)
            for method_metadata in (
                await record_repository.copied_cards(
                    migration.id, exact=migration.exact_card_mapping, pending_only=True
                )
            ).values()
        )
        card_counts[MerchantMigrationCardStatus.no_card] = pending - sum(
            card_counts.values()
        )
        operation = migration.operation
        if operation is not None and operation.is_stalled():
            operation = self._failed_operation(migration, _STALLED_CUTOVER_ERROR)
        return MerchantMigrationCutoverReport(
            started=self._cutover_started(migration),
            running=operation.is_active if operation is not None else False,
            completed=operation.is_terminal if operation is not None else False,
            total=sum(counts.values()),
            pending=counts.get(None, 0),
            moved=counts.get(MerchantMigrationCutoverStatus.moved, 0),
            skipped=counts.get(MerchantMigrationCutoverStatus.skipped, 0),
            failed=counts.get(MerchantMigrationCutoverStatus.failed, 0),
            card_statuses=[
                MerchantMigrationCardStatusCount(
                    status=status, count=card_counts[status]
                )
                for status in MerchantMigrationCardStatus
                if card_counts[status] > 0
            ],
        )

    def _build_selection(
        self,
        record_ids: Sequence[UUID] | None,
        exclude_record_ids: Sequence[UUID] | None,
    ) -> MerchantMigrationOperationSelection | None:
        if record_ids is not None:
            return MerchantMigrationOperationSelection(record_ids=list(record_ids))
        if exclude_record_ids is not None:
            return MerchantMigrationOperationSelection(
                exclude_record_ids=list(exclude_record_ids)
            )
        return None

    def _advance_retired_steps(
        self,
        migration: MerchantMigration,
        # `Sequence`, not `list`: this class defines a `list` method, which would
        # shadow the builtin in an annotation evaluated in the class body.
        steps: Sequence[PanTransferStep],
    ) -> bool:
        """Walk past keys Polar no longer asks anyone to complete. True if the
        current step moved, so the caller can persist."""
        working = list(steps)
        before = pan_transfer.current(working)
        pan_transfer.advance(migration.pan_transfer_method, working)
        after = pan_transfer.current(working)
        return (before.key if before else None) != (after.key if after else None)

    def _cutover_reachable(self, migration: MerchantMigration) -> bool:
        """The merchant may switch once the card checklist has reached the switch
        step — either it's the one to act on now, or it was confirmed already."""
        current = pan_transfer.current(migration.pan_transfer_steps)
        if current is not None and current.key == STEP_CUTOVER:
            return True
        return self._cutover_started(migration)

    def _cutover_started(self, migration: MerchantMigration) -> bool:
        """The merchant has confirmed the switch step, so Polar is allowed to
        stop subscriptions on their source."""
        return self._step_completed(migration, STEP_CUTOVER)

    def _step_completed(self, migration: MerchantMigration, key: str) -> bool:
        return any(
            step.key == key and step.status == PanStepStatus.completed
            for step in migration.pan_transfer_steps
        )

    async def _load(
        self,
        session: AsyncReadSession,
        migration_id: UUID,
        snapshot: SnapshotSession | None = None,
    ) -> MerchantMigration | None:
        """Load a migration outside a request, for the background work. A
        migration deleted mid-run just stops the run.

        With ``snapshot``, the row is read in its own short transaction, then
        attached to ``session``. A read in ``session`` would hold a lock on the
        table until the job ends, and block a schema change for that long."""
        if snapshot is None:
            migration = await MerchantMigrationRepository.from_session(
                session
            ).get_by_id(migration_id)
        else:
            async with snapshot() as snapshot_session:
                migration = await MerchantMigrationRepository.from_session(
                    snapshot_session
                ).get_by_id(migration_id)
            if migration is not None:
                migration = await session.merge(migration, load=False)
        if migration is None:
            log.warning(
                "merchant_migration.missing", merchant_migration_id=migration_id
            )
        return migration

    def _checklist(
        self,
        migration: MerchantMigration,
        # `Sequence`, not `list`: this class defines a `list` method, which would
        # shadow the builtin in an annotation evaluated in the class body.
        steps: Sequence[PanTransferStep] | None = None,
    ) -> PanTransferChecklist:
        if steps is None:
            steps = migration.pan_transfer_steps
        current = pan_transfer.current(steps)
        return PanTransferChecklist(
            method=migration.pan_transfer_method,
            started=bool(steps),
            current_step_key=current.key if current is not None else None,
            destination_account_id=(
                settings.MERCHANT_MIGRATION_DESTINATION_STRIPE_ACCOUNT_ID or None
            ),
            steps=steps,
        )

    async def _get_manageable(
        self,
        # Widened for the read paths: `AsyncSession` is a `NewType` over
        # `AsyncReadSession`, so the write callers still type-check.
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
        *,
        for_update: bool = False,
    ) -> MerchantMigration:
        repository = MerchantMigrationRepository.from_session(session)
        statement = repository.get_readable_statement(auth_subject).where(
            MerchantMigration.id == migration_id
        )
        if for_update:
            # Serialized so a double-click or retry can't create duplicates.
            statement = statement.with_for_update(of=MerchantMigration)
        migration = await repository.get_one_or_none(statement)
        if migration is None:
            raise MerchantMigrationNotFound()
        await assert_organization_permission(
            session,
            auth_subject,
            migration.organization_id,
            OrganizationPermission.organization_manage,
        )
        return migration

    async def _get_organization(
        self, session: AsyncReadSession, migration: MerchantMigration
    ) -> Organization:
        organization = await OrganizationRepository.from_session(session).get_by_id(
            migration.organization_id
        )
        if organization is None:
            raise MerchantMigrationNotFound()
        return organization

    async def set_tax_behavior(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
        update: MerchantMigrationRecordTaxUpdate,
    ) -> MerchantMigrationTaxBehaviorUpdateResult:
        migration = await self._get_manageable(
            session, auth_subject, migration_id, for_update=True
        )
        # Stalled counts too: a slow switch worker still holds record locks this
        # UPDATE would wait on, and a pre-check re-stages records from tax values
        # it saved before this write.
        _ensure_no_active_operation(migration)
        # Record edits are activity too, so the idle close leaves the migration be.
        migration.set_modified_at()
        updated = await MerchantMigrationRecordRepository.from_session(
            session
        ).set_subscription_tax_behavior(migration.id, update.tax_behavior)
        return MerchantMigrationTaxBehaviorUpdateResult(updated=updated)

    async def update_record(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
        record_id: UUID,
        update: MerchantMigrationRecordUpdate,
    ) -> MerchantMigrationRecordUpdate:
        migration = await self._get_manageable(session, auth_subject, migration_id)
        repository = MerchantMigrationRecordRepository.from_session(session)
        record = await repository.get_by_id(record_id, for_update=True)
        if record is None or record.merchant_migration_id != migration.id:
            raise MerchantMigrationRecordNotFound()
        if record.type != MerchantMigrationRecordType.subscription:
            raise RecordNotSubscription()
        # Record edits are activity too, so the idle close leaves the migration be.
        # The migration row is only written after the record is locked: the
        # cutover takes the same two locks in that order.
        migration.set_modified_at()
        if isinstance(update, MerchantMigrationRecordTaxUpdate):
            if record.cutover_status == MerchantMigrationCutoverStatus.moved:
                raise RecordTaxLocked()
            await repository.update(
                record,
                update_dict={
                    "canonical": {
                        **record.canonical,
                        "tax_behavior": update.tax_behavior.value,
                    }
                },
            )
            return update
        subscription = deserialize(record.type, record.canonical)
        assert isinstance(subscription, CanonicalSubscription)
        customer_record = await repository.get_by_source(
            organization_id=migration.organization_id,
            type=MerchantMigrationRecordType.customer,
            source_id=subscription.customer_source_id,
        )
        if customer_record is None:
            raise MerchantMigrationRecordNotFound()
        customer = deserialize(customer_record.type, customer_record.canonical)
        if not isinstance(customer, CanonicalCustomer):
            raise MerchantMigrationRecordNotFound()
        billing_address = Address.model_validate(
            update.billing_address.model_dump(exclude_none=True)
        )
        await repository.update(
            customer_record,
            update_dict={
                "canonical": serialize(
                    replace(
                        customer,
                        country=billing_address.country.value,
                        country_hint=None,
                        billing_address=billing_address,
                    )
                )
            },
        )
        if customer_record.target_id is not None:
            customer_repository = CustomerRepository.from_session(session)
            polar_customer = await customer_repository.get_by_id(
                customer_record.target_id
            )
            if polar_customer is not None:
                await customer_repository.update(
                    polar_customer, update_dict={"billing_address": billing_address}
                )
        return update

    async def list_records(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
        *,
        entity: PrecheckEntity | None,
        status: PrecheckRecordStatus | None,
        reason_level: PrecheckReasonLevel | None = None,
        import_status: MerchantMigrationRecordStatus | None = None,
        exclude_import_status: MerchantMigrationRecordStatus | None = None,
        cutover_status: MerchantMigrationCutoverStatus | None = None,
        dependencies_imported: bool | None = None,
        pagination: PaginationParams,
    ) -> tuple[Sequence[MerchantMigrationRecordItem], int]:
        """Return staged records classified importable/skipped and paginated in
        memory. ``entity`` scopes to one type; ``None`` returns products, customers
        and subscriptions together. ``status`` filters to importable or skipped;
        ``reason_level`` filters to rows the merchant has to act on
        (`action_required`) or only needs to know about (`info`); the import status
        filters include or exclude a ledger outcome; ``cutover_status`` narrows to
        what the switch did with a subscription; ``dependencies_imported``
        separates subscriptions ready to switch from those still needing
        preparation. Reads what ``run_precheck`` persisted."""
        migration = await self._get_manageable(session, auth_subject, migration_id)
        entities = [entity] if entity is not None else list(_REVIEW_ENTITIES)
        items = await self._classify_staged(session, migration, entities)
        await self._attach_cutover_coverage(session, migration, items)

        if status is not None:
            items = [item for item in items if item.status == status]
        if reason_level is not None:
            items = [item for item in items if item.reason_level == reason_level]
        if import_status is not None:
            items = [item for item in items if item.import_status == import_status]
        if exclude_import_status is not None:
            items = [
                item for item in items if item.import_status != exclude_import_status
            ]
        if cutover_status is not None:
            items = [item for item in items if item.cutover_status == cutover_status]
        if dependencies_imported is not None:
            items = [
                item
                for item in items
                if item.dependencies_imported is dependencies_imported
            ]

        start = (pagination.page - 1) * pagination.limit
        return items[start : start + pagination.limit], len(items)

    async def _attach_cutover_coverage(
        self,
        session: AsyncReadSession,
        migration: MerchantMigration,
        items: Sequence[MerchantMigrationRecordItem],
    ) -> None:
        """Flag which imported subscriptions already have a payment method to
        charge, so the switch table can hint readiness before the merchant picks.
        """
        if not any(item.entity == PrecheckEntity.subscriptions for item in items):
            return
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        cards = await record_repository.copied_cards(
            migration.id, exact=migration.exact_card_mapping
        )
        for item in items:
            if item.entity != PrecheckEntity.subscriptions or item.record_id is None:
                continue
            item.card_status = card_status(cards.get(item.record_id))
            item.has_payment_method = item.card_status not in (
                MerchantMigrationCardStatus.no_card,
                MerchantMigrationCardStatus.india_card,
            )

    async def _classify_staged(
        self,
        session: AsyncReadSession,
        migration: MerchantMigration,
        entities: Sequence[PrecheckEntity],
        # `Sequence`, not `list`: this class's own `list` method shadows it.
    ) -> Sequence[MerchantMigrationRecordItem]:
        """Load the staged catalog once and classify the requested entities
        under the migration's import scope.

        The expensive half of both listing and summarising, shared rather than
        repeated per caller.
        """
        catalog = await self._load_staged(session, migration, entities)
        return self._classify_loaded(catalog, entities, migration.imports_everything)

    async def _load_staged(
        self,
        session: AsyncReadSession,
        migration: MerchantMigration,
        entities: Sequence[PrecheckEntity],
    ) -> _StagedCatalog:
        organization = await self._get_organization(session, migration)

        record_repository = MerchantMigrationRecordRepository.from_session(session)
        staged = await record_repository.list_by_migration(migration.id)
        extra_dependencies: Sequence[MerchantMigrationRecord] = ()
        if (
            PrecheckEntity.subscriptions in entities
            or PrecheckEntity.customers in entities
            or PrecheckEntity.discounts in entities
        ):
            extra_dependencies = (
                await record_repository.list_imported_catalog_dependencies(
                    migration.organization_id, include_skipped=True
                )
            )
        records = [deserialize(record.type, record.canonical) for record in staged]
        staged_identities = {
            (staged_record.type, staged_record.source_id) for staged_record in staged
        }
        extra_canonicals = [
            deserialize(record.type, record.canonical)
            for record in sorted(
                extra_dependencies,
                key=lambda record: (
                    record.status != MerchantMigrationRecordStatus.imported
                ),
            )
            if (record.type, record.source_id) not in staged_identities
        ]
        # Only product classification consults it.
        existing_product_names: set[str] = set()
        if PrecheckEntity.products in entities:
            existing_product_names = await ProductRepository.from_session(
                session
            ).get_active_names_by_organization(migration.organization_id)
        existing_customers: dict[str, CustomerStripeIdentity] = {}
        if (
            PrecheckEntity.subscriptions in entities
            or PrecheckEntity.customers in entities
        ):
            existing_customers = await self._existing_polar_customers(
                session, migration
            )

        return _StagedCatalog(
            default_currency=organization.default_presentment_currency,
            staged=staged,
            extra_dependencies=extra_dependencies,
            records=records,
            extra_canonicals=extra_canonicals,
            existing_product_names=existing_product_names,
            existing_customers=existing_customers,
        )

    def _classify_loaded(
        self,
        catalog: _StagedCatalog,
        entities: Sequence[PrecheckEntity],
        include_one_time: bool,
    ) -> Sequence[MerchantMigrationRecordItem]:
        staged = catalog.staged
        extra_dependencies = catalog.extra_dependencies
        records = catalog.records
        extra_canonicals = catalog.extra_canonicals
        items: list[MerchantMigrationRecordItem] = []
        for entity_type in entities:
            classified_from = records
            if entity_type in {
                PrecheckEntity.customers,
                PrecheckEntity.subscriptions,
                PrecheckEntity.discounts,
            }:
                classified_from = [*extra_canonicals, *records]
            entity_items = classify_records(
                classified_from,
                entity_type,
                catalog.default_currency,
                catalog.existing_product_names,
                catalog.existing_customers,
                include_one_time=include_one_time,
            )
            if entity_type == PrecheckEntity.customers:
                staged_customer_source_ids = {
                    record.source_id
                    for record in staged
                    if record.type == MerchantMigrationRecordType.customer
                }
                entity_items = [
                    item
                    for item in entity_items
                    if item.source_id in staged_customer_source_ids
                ]
            elif entity_type == PrecheckEntity.discounts:
                staged_discount_source_ids = {
                    record.source_id
                    for record in staged
                    if record.type == MerchantMigrationRecordType.discount
                }
                entity_items = [
                    item
                    for item in entity_items
                    if item.source_id in staged_discount_source_ids
                ]
            self._attach_record_ids(
                entity_items, staged, entity_type, extra_dependencies
            )
            items.extend(entity_items)
        return items

    async def _existing_polar_customers(
        self, session: AsyncReadSession, migration: MerchantMigration
    ) -> dict[str, CustomerStripeIdentity]:
        if migration.source_platform not in COPIED_CARD_SOURCES:
            return {}
        return await CustomerRepository.from_session(
            session
        ).get_bound_stripe_identities_by_organization(migration.organization_id)

    async def summarize_records(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
    ) -> MerchantMigrationRecordSummary:
        """Every count the review UI needs, from a single classification pass."""
        migration = await self._get_manageable(session, auth_subject, migration_id)
        entities = list(_ENTITY_RECORD_TYPE)
        catalog = await self._load_staged(session, migration, entities)
        items = self._classify_loaded(catalog, entities, migration.imports_everything)
        # Only products and discounts classify differently under the scope the
        # migration isn't on, so only they run again.
        other_scope = self._classify_loaded(
            catalog,
            [PrecheckEntity.products, PrecheckEntity.discounts],
            not migration.imports_everything,
        )

        return MerchantMigrationRecordSummary(
            entities=_summarize_entities(items, entities),
            action_required=sum(
                1
                for item in items
                if item.reason_level == PrecheckReasonLevel.action_required
            ),
            payment_methods=_count_payment_methods(items),
            import_scopes=self._count_import_scopes(
                migration, catalog, items, other_scope
            ),
        )

    def _count_import_scopes(
        self,
        migration: MerchantMigration,
        catalog: _StagedCatalog,
        items: Sequence[MerchantMigrationRecordItem],
        other: Sequence[MerchantMigrationRecordItem],
    ) -> builtins.list[MerchantMigrationImportScopeCount]:
        """What each import scope would bring, for the merchant to compare."""
        subscriptions_scope, everything_scope = (
            (items, other) if not migration.imports_everything else (other, items)
        )
        subscriptions = [
            item
            for item in items
            if item.entity == PrecheckEntity.subscriptions
            and item.status == PrecheckRecordStatus.importable
        ]
        subscribed_customers = {item.customer_source_id for item in subscriptions}
        staged_by_id = {record.id: record for record in catalog.staged}
        product_record_by_price: dict[str, UUID] = {}
        for record in catalog.staged:
            if record.type != MerchantMigrationRecordType.product:
                continue
            product = deserialize(record.type, record.canonical)
            if isinstance(product, CanonicalProduct):
                for price in product.prices:
                    product_record_by_price.setdefault(price.source_id, record.id)
        subscribed_product_records: set[UUID] = set()
        for item in subscriptions:
            subscription_record = (
                staged_by_id.get(item.record_id) if item.record_id else None
            )
            subscription = (
                _staged_subscription(subscription_record)
                if subscription_record
                else None
            )
            if subscription is None:
                continue
            product_record_id = product_record_by_price.get(
                subscription.price_source_id
            )
            if product_record_id is not None:
                subscribed_product_records.add(product_record_id)

        def importable(
            scoped: Sequence[MerchantMigrationRecordItem],
            entity: PrecheckEntity,
            within: Callable[[MerchantMigrationRecordItem], bool] = lambda _: True,
        ) -> int:
            return sum(
                1
                for item in scoped
                if item.entity == entity
                and item.status == PrecheckRecordStatus.importable
                and within(item)
            )

        return [
            MerchantMigrationImportScopeCount(
                entity=PrecheckEntity.products,
                subscriptions=importable(
                    subscriptions_scope,
                    PrecheckEntity.products,
                    lambda item: item.record_id in subscribed_product_records,
                ),
                everything=importable(everything_scope, PrecheckEntity.products),
            ),
            MerchantMigrationImportScopeCount(
                entity=PrecheckEntity.customers,
                subscriptions=importable(
                    items,
                    PrecheckEntity.customers,
                    lambda item: item.source_id in subscribed_customers,
                ),
                everything=importable(items, PrecheckEntity.customers),
            ),
            MerchantMigrationImportScopeCount(
                entity=PrecheckEntity.discounts,
                subscriptions=importable(subscriptions_scope, PrecheckEntity.discounts),
                everything=importable(everything_scope, PrecheckEntity.discounts),
            ),
        ]

    async def update(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        migration_id: UUID,
        update: MerchantMigrationUpdate,
    ) -> MerchantMigration:
        migration = await self._get_manageable(
            session, auth_subject, migration_id, for_update=True
        )
        if update.import_scope is not MISSING:
            # An import running now has already read the scope it imports with.
            _ensure_no_active_operation(migration)
            if migration.step not in IMPORT_SCOPE_STEPS:
                raise ImportScopeLocked()
        repository = MerchantMigrationRepository.from_session(session)
        return await repository.update(migration, update_dict=update.model_dump())

    def _attach_record_ids(
        self,
        items: Sequence[MerchantMigrationRecordItem],
        staged: Sequence[MerchantMigrationRecord],
        entity: PrecheckEntity,
        extra_dependencies: Sequence[MerchantMigrationRecord] = (),
    ) -> None:
        """Give each item its ledger record id. The 1:1 entities
        (products/customers/subscriptions) map to their staged records in order —
        both derive from the same `staged` fetch. Prices aren't their own record
        (they live in a product), so they keep a null id.
        """
        record_type = _ENTITY_RECORD_TYPE.get(entity)
        if record_type is None:
            return
        staged_of_type = [record for record in staged if record.type == record_type]
        if len(staged_of_type) != len(items):
            return
        imported_customer_source_ids: set[str] = set()
        imported_product_price_source_ids: set[str] = set()
        imported_discount_source_ids: set[str] = set()
        importable_discount_source_ids: set[str] = set()
        if entity == PrecheckEntity.subscriptions:
            imported_rows = [*staged, *extra_dependencies]
            imported_customer_source_ids = {
                record.source_id
                for record in imported_rows
                if record.type == MerchantMigrationRecordType.customer
                and record.status == MerchantMigrationRecordStatus.imported
                and record.target_id is not None
            }
            imported_discount_source_ids = {
                record.source_id
                for record in imported_rows
                if record.type == MerchantMigrationRecordType.discount
                and record.status == MerchantMigrationRecordStatus.imported
                and record.target_id is not None
            }
            importable_discount_source_ids = {
                record.source_id
                for record in imported_rows
                if record.type == MerchantMigrationRecordType.discount
                and record.status
                in (
                    MerchantMigrationRecordStatus.pending,
                    MerchantMigrationRecordStatus.imported,
                )
            }
            for product_record in imported_rows:
                if (
                    product_record.type != MerchantMigrationRecordType.product
                    or product_record.status != MerchantMigrationRecordStatus.imported
                    or product_record.target_id is None
                ):
                    continue
                product = deserialize(product_record.type, product_record.canonical)
                if isinstance(product, CanonicalProduct):
                    imported_product_price_source_ids.update(
                        price.source_id for price in product.prices
                    )
        for item, record in zip(items, staged_of_type, strict=True):
            item.record_id = record.id
            item.import_status = record.status
            if entity == PrecheckEntity.subscriptions:
                item.cutover_status = record.cutover_status
                item.cutover_error = record.cutover_error
                item.renews_at = self._staged_renews_at(
                    record, item.recurring_interval, item.recurring_interval_count
                )
                subscription = _staged_subscription(record)
                item.dependencies_imported = (
                    record.status == MerchantMigrationRecordStatus.imported
                    and record.target_id is not None
                ) or (
                    record.status == MerchantMigrationRecordStatus.pending
                    and subscription is not None
                    and subscription.customer_source_id in imported_customer_source_ids
                    and subscription.price_source_id
                    in imported_product_price_source_ids
                    and _subscription_discount_imported(
                        subscription,
                        imported_discount_source_ids,
                        importable_discount_source_ids,
                    )
                )

    def _staged_renews_at(
        self,
        record: MerchantMigrationRecord,
        recurring_interval: str | None,
        recurring_interval_count: int | None,
    ) -> datetime | None:
        """When the source subscription next renews. The source kept renewing
        after the import, so a staged date that has passed is rolled forward by
        the plan's interval. Best-effort: an unreadable blob leaves it blank."""
        staged = _staged_subscription(record)
        if staged is None or staged.current_period_end is None:
            return None
        if (
            staged.cancel_at_period_end
            or recurring_interval is None
            or recurring_interval not in RecurringInterval
            or recurring_interval_count is None
            or recurring_interval_count < 1
        ):
            return staged.current_period_end
        renewal = _next_renewal(
            staged.current_period_end,
            RecurringInterval(recurring_interval),
            recurring_interval_count,
            staged.anchor_day or staged.current_period_end.day,
            utc_now(),
        )
        if staged.cancel_at is not None and staged.cancel_at <= renewal:
            return staged.current_period_end
        return renewal

    async def _stage_records(
        self,
        record_repository: MerchantMigrationRecordRepository,
        migration: MerchantMigration,
        organization: Organization,
        records: AsyncIterator[CanonicalRecord],
    ) -> AsyncIterator[CanonicalRecord]:
        """Stage each record as it streams past, so we persist the catalog in
        the same single pass the precheck reads (extraction stays incremental)."""
        async for record in records:
            await record_repository.upsert(
                migration,
                organization,
                record,
                merge_product_prices=True,
            )
            yield record

    async def _build_adapter(
        self, migration: MerchantMigration
    ) -> PaginatedSourceAdapter:
        match migration.source_platform:
            case MerchantMigrationSourcePlatform.stripe:
                return StripeAdapter(await self._decrypt_api_key(migration))
            case MerchantMigrationSourcePlatform.lemon_squeezy:
                return LemonSqueezyAdapter(
                    await self._decrypt_api_key(migration),
                    migration.source_credentials.get("store_id"),
                )
            case _:
                raise UnsupportedMigrationSource(migration.source_platform)

    async def _decrypt_api_key(self, migration: MerchantMigration) -> str:
        encrypted = migration.source_credentials.get("api_key_encrypted")
        if not encrypted:
            raise SourceNotConnected()
        return await EncryptedString(
            encrypted, SOURCE_CREDENTIALS_ENCRYPTION_CONTEXT
        ).decrypt(id=str(migration.id))

    async def _encrypt_api_key(self, migration: MerchantMigration, api_key: str) -> str:
        encrypted = await EncryptedString.encrypt(
            api_key,
            context={**SOURCE_CREDENTIALS_ENCRYPTION_CONTEXT, "id": str(migration.id)},
        )
        return encrypted.encrypted_value

    async def _build_stripe_credentials(
        self,
        migration: MerchantMigration,
        api_key: str,
        stripe_account_id: str | None,
        *,
        has_connected_accounts: bool,
    ) -> StripeSourceCredentials:
        return StripeSourceCredentials(
            api_key_encrypted=await self._encrypt_api_key(migration, api_key),
            stripe_user_id=stripe_account_id,
            livemode=_is_live_key(api_key),
            has_connected_accounts=has_connected_accounts,
        )


merchant_migration = MerchantMigrationService()
