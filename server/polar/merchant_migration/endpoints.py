from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, Query
from pydantic import UUID4

from polar.exceptions import NotPermitted, ResourceNotFound, Unauthorized
from polar.kit.csv import CSVStreamingResponse, IterableCSVWriter
from polar.kit.db.postgres import AsyncSession
from polar.kit.pagination import ListResource, PaginationParamsQuery
from polar.models import MerchantMigration
from polar.models.merchant_migration_record import (
    MerchantMigrationCutoverStatus,
    MerchantMigrationRecordStatus,
)
from polar.openapi import APITag
from polar.postgres import AsyncReadSession, get_db_read_session, get_db_session
from polar.redis import Redis, get_redis
from polar.routing import APIRouter

from .adapters.lemon_squeezy import (
    LemonSqueezyStoreNotFound,
    LemonSqueezyStoreRequired,
)
from .auth import MerchantMigrationRead, MerchantMigrationWrite
from .pan_transfer import (
    PanStepNotActionable,
    PanStepNotFound,
    PanStepNotOwned,
    PanTransferAlreadyStarted,
    PanTransferNotReady,
    PanTransferNotStarted,
    PanTransferUnavailable,
    ProviderCopyUnavailableInSandbox,
)
from .schemas import MerchantMigration as MerchantMigrationSchema
from .schemas import (
    MerchantMigrationBenefits,
    MerchantMigrationBenefitsCreate,
    MerchantMigrationCreate,
    MerchantMigrationCutoverReport,
    MerchantMigrationCutoverRequest,
    MerchantMigrationImportRequest,
    MerchantMigrationListParams,
    MerchantMigrationMissingFileAdd,
    MerchantMigrationRecordItem,
    MerchantMigrationRecordSummary,
    MerchantMigrationRecordTaxUpdate,
    MerchantMigrationRecordUpdate,
    MerchantMigrationTaxBehaviorUpdateResult,
    MerchantMigrationUpdate,
    PanTransferChecklist,
    PanTransferStepComplete,
    PrecheckEntity,
    PrecheckReasonLevel,
    PrecheckRecordStatus,
)
from .service import (
    BenefitsNotReady,
    BenefitsUnavailable,
    CatalogImportBlocked,
    CatalogImportNotReady,
    CutoverNotStarted,
    ImportScopeLocked,
    InvalidSourceCredentials,
    MerchantMigrationNotEnabled,
    MerchantMigrationNotFound,
    MerchantMigrationRecordNotFound,
    MigrationNotFinishable,
    MigrationOperationInProgress,
    MissingFileNotAccepted,
    MissingStripeScopes,
    OrganizationNotOnboarded,
    RecordNotSubscription,
    RecordTaxLocked,
    SourceAccountAlreadyMigrated,
    SourceAccountNotMigratable,
    SourceKeyModeMismatch,
    SourceNotConnected,
    SourceVerificationUnavailable,
    UnsupportedMigrationSource,
)
from .service import merchant_migration as merchant_migration_service

router = APIRouter(
    prefix="/merchant-migrations",
    tags=["merchant-migrations", APITag.private],
)


@router.get(
    "/",
    response_model=ListResource[MerchantMigrationSchema],
    summary="List Merchant Migrations",
)
async def list(
    filters: Annotated[MerchantMigrationListParams, Query()],
    auth_subject: MerchantMigrationRead,
    pagination: PaginationParamsQuery,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> ListResource[MerchantMigrationSchema]:
    results, count = await merchant_migration_service.list(
        session,
        auth_subject,
        organization_id=filters.organization_id,
        pagination=pagination,
    )
    return ListResource.from_paginated_results(
        [MerchantMigrationSchema.model_validate(result) for result in results],
        count,
        pagination,
    )


@router.post(
    "/",
    response_model=MerchantMigrationSchema,
    status_code=201,
    summary="Create Merchant Migration",
    responses={
        400: {
            "description": "The API key is invalid, in the wrong mode or missing "
            "permissions, the Lemon Squeezy store needs choosing, or the account "
            "it belongs to can't be migrated.",
            "model": InvalidSourceCredentials.schema()
            | MissingStripeScopes.schema()
            | SourceAccountNotMigratable.schema()
            | SourceKeyModeMismatch.schema()
            | LemonSqueezyStoreRequired.schema()
            | LemonSqueezyStoreNotFound.schema(),
        },
        403: {
            "description": "Not allowed to manage this organization, "
            "migrations aren't enabled for it, or it hasn't finished onboarding.",
            "model": NotPermitted.schema()
            | MerchantMigrationNotEnabled.schema()
            | OrganizationNotOnboarded.schema(),
        },
        409: {
            "description": "The source account is already used by another migration.",
            "model": SourceAccountAlreadyMigrated.schema(),
        },
        502: {
            "description": "Couldn't reach the source provider to validate the key.",
            "model": SourceVerificationUnavailable.schema(),
        },
    },
)
async def create(
    migration_create: MerchantMigrationCreate,
    auth_subject: MerchantMigrationWrite,
    session: AsyncSession = Depends(get_db_session),
) -> MerchantMigration:
    return await merchant_migration_service.create(
        session, auth_subject, migration_create
    )


@router.get(
    "/{id}",
    response_model=MerchantMigrationSchema,
    summary="Get Merchant Migration",
    responses={404: {"description": "Merchant migration not found."}},
)
async def get(
    id: UUID4,
    auth_subject: MerchantMigrationRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> MerchantMigration:
    migration = await merchant_migration_service.get(session, auth_subject, id)
    if migration is None:
        raise ResourceNotFound()
    return migration


@router.patch(
    "/{id}",
    response_model=MerchantMigrationSchema,
    summary="Update Merchant Migration",
    responses={
        403: {
            "description": "Not allowed to manage this organization.",
            "model": NotPermitted.schema(),
        },
        404: {
            "description": "Merchant migration not found.",
            "model": MerchantMigrationNotFound.schema(),
        },
        409: {
            "description": "A job is running, or the catalog import is behind "
            "the migration.",
            "model": MigrationOperationInProgress.schema() | ImportScopeLocked.schema(),
        },
    },
)
async def update(
    id: UUID4,
    migration_update: MerchantMigrationUpdate,
    auth_subject: MerchantMigrationWrite,
    session: AsyncSession = Depends(get_db_session),
) -> MerchantMigration:
    return await merchant_migration_service.update(
        session, auth_subject, id, migration_update
    )


@router.post(
    "/{id}/precheck",
    response_model=MerchantMigrationSchema,
    summary="Run Merchant Migration Pre-check",
    responses={
        400: {
            "description": "The source is not connected or isn't supported.",
            "model": SourceNotConnected.schema() | UnsupportedMigrationSource.schema(),
        },
        403: {
            "description": "Not allowed to manage this organization.",
            "model": NotPermitted.schema(),
        },
        404: {
            "description": "Merchant migration not found.",
            "model": MerchantMigrationNotFound.schema(),
        },
        409: {
            "description": "A pre-check is already running.",
            "model": MigrationOperationInProgress.schema(),
        },
    },
)
async def precheck(
    id: UUID4,
    auth_subject: MerchantMigrationWrite,
    session: AsyncSession = Depends(get_db_session),
) -> MerchantMigration:
    return await merchant_migration_service.start_precheck(session, auth_subject, id)


@router.post(
    "/{id}/import",
    response_model=MerchantMigrationSchema,
    summary="Import Merchant Migration Catalog",
    responses={
        400: {
            "description": "The source is not connected or isn't supported.",
            "model": SourceNotConnected.schema() | UnsupportedMigrationSource.schema(),
        },
        403: {
            "description": "Not allowed to manage this organization.",
            "model": NotPermitted.schema(),
        },
        404: {
            "description": "Merchant migration not found.",
            "model": MerchantMigrationNotFound.schema(),
        },
        409: {
            "description": "The pre-check hasn't run yet, it reports a blocker, "
            "or another job is still running.",
            "model": CatalogImportNotReady.schema()
            | CatalogImportBlocked.schema()
            | MigrationOperationInProgress.schema(),
        },
    },
)
async def import_catalog(
    id: UUID4,
    auth_subject: MerchantMigrationWrite,
    body: MerchantMigrationImportRequest | None = None,
    session: AsyncSession = Depends(get_db_session),
) -> MerchantMigration:
    return await merchant_migration_service.import_catalog(
        session,
        auth_subject,
        id,
        record_ids=body.record_ids if body is not None else None,
        exclude_record_ids=body.exclude_record_ids if body is not None else None,
    )


@router.get(
    "/{id}/customer-ids.csv",
    summary="Export Merchant Migration Customer IDs",
    response_class=CSVStreamingResponse,
    responses={
        401: {
            "description": "Authentication required.",
            "model": Unauthorized.schema(),
        },
        403: {
            "description": "Not allowed to manage this organization.",
            "model": NotPermitted.schema(),
        },
        404: {
            "description": "Merchant migration not found.",
            "model": MerchantMigrationNotFound.schema(),
        },
    },
)
async def export_customer_ids(
    id: UUID4,
    auth_subject: MerchantMigrationWrite,
    # The primary: this CSV is downloaded right after import, and replica lag
    # would omit customer IDs the import receipt already counted.
    session: AsyncSession = Depends(get_db_session),
) -> CSVStreamingResponse:
    """One imported Stripe customer ID per row, no header — for Stripe Copy upload."""
    source_ids = await merchant_migration_service.stream_imported_customer_source_ids(
        session, auth_subject, id
    )

    async def create_csv() -> AsyncGenerator[str]:
        csv_writer = IterableCSVWriter(dialect="excel")
        async for source_id in source_ids:
            yield csv_writer.getrow((source_id,))

    return CSVStreamingResponse(create_csv(), "stripe-customer-ids.csv")


@router.get(
    "/{id}/benefits",
    response_model=MerchantMigrationBenefits,
    summary="List Merchant Migration Benefits",
    responses={
        403: {
            "description": "Not allowed to manage this organization.",
            "model": NotPermitted.schema(),
        },
        404: {
            "description": "Merchant migration not found.",
            "model": MerchantMigrationNotFound.schema(),
        },
        409: {
            "description": "Only Lemon Squeezy migrations bring benefits over.",
            "model": BenefitsUnavailable.schema(),
        },
    },
)
async def benefits(
    id: UUID4,
    auth_subject: MerchantMigrationRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> MerchantMigrationBenefits:
    return await merchant_migration_service.get_benefits(session, auth_subject, id)


@router.post(
    "/{id}/benefits",
    response_model=MerchantMigrationSchema,
    summary="Set Up Merchant Migration Benefits",
    responses={
        400: {
            "description": "The source isn't connected.",
            "model": SourceNotConnected.schema(),
        },
        403: {
            "description": "Not allowed to manage this organization.",
            "model": NotPermitted.schema(),
        },
        404: {
            "description": "Merchant migration not found.",
            "model": MerchantMigrationNotFound.schema(),
        },
        409: {
            "description": "Only Lemon Squeezy migrations bring benefits over, "
            "the catalog isn't imported yet, or another operation is still running.",
            "model": BenefitsUnavailable.schema()
            | BenefitsNotReady.schema()
            | MigrationOperationInProgress.schema(),
        },
    },
)
async def set_up_benefits(
    id: UUID4,
    benefits_create: MerchantMigrationBenefitsCreate,
    auth_subject: MerchantMigrationWrite,
    session: AsyncSession = Depends(get_db_session),
) -> MerchantMigration:
    return await merchant_migration_service.set_up_benefits(
        session, auth_subject, id, benefits_create
    )


@router.post(
    "/{id}/benefits/files",
    response_model=MerchantMigrationBenefits,
    summary="Add Merchant Migration Benefit Missing File",
    responses={
        403: {
            "description": "Not allowed to manage this organization.",
            "model": NotPermitted.schema(),
        },
        404: {
            "description": "Merchant migration not found.",
            "model": MerchantMigrationNotFound.schema(),
        },
        409: {
            "description": "Only Lemon Squeezy migrations bring benefits over, "
            "or benefits are still being set up.",
            "model": BenefitsUnavailable.schema()
            | MigrationOperationInProgress.schema(),
        },
        422: {
            "description": "The file isn't one the benefit is missing.",
            "model": MissingFileNotAccepted.schema(),
        },
    },
)
async def add_missing_file(
    id: UUID4,
    missing_file_add: MerchantMigrationMissingFileAdd,
    auth_subject: MerchantMigrationWrite,
    session: AsyncSession = Depends(get_db_session),
    redis: Redis = Depends(get_redis),
) -> MerchantMigrationBenefits:
    return await merchant_migration_service.add_missing_file(
        session, redis, auth_subject, id, missing_file_add
    )


@router.post(
    "/{id}/finish",
    response_model=MerchantMigrationSchema,
    summary="Finish Merchant Migration Without Subscriptions",
    responses={
        403: {
            "description": "Not allowed to manage this organization.",
            "model": NotPermitted.schema(),
        },
        404: {
            "description": "Merchant migration not found.",
            "model": MerchantMigrationNotFound.schema(),
        },
        409: {
            "description": "Only Lemon Squeezy migrations bring benefits over, "
            "benefits aren't set up yet, another operation is still running, "
            "or there are subscriptions to move.",
            "model": BenefitsUnavailable.schema()
            | BenefitsNotReady.schema()
            | MigrationOperationInProgress.schema()
            | MigrationNotFinishable.schema(),
        },
    },
)
async def finish(
    id: UUID4,
    auth_subject: MerchantMigrationWrite,
    session: AsyncSession = Depends(get_db_session),
) -> MerchantMigration:
    return await merchant_migration_service.finish_without_subscriptions(
        session, auth_subject, id
    )


@router.get(
    "/{id}/pan-transfer",
    response_model=PanTransferChecklist,
    summary="Get Merchant Migration Card Transfer",
    responses={
        403: {
            "description": "Not allowed to manage this organization.",
            "model": NotPermitted.schema(),
        },
        404: {
            "description": "Merchant migration not found.",
            "model": MerchantMigrationNotFound.schema(),
        },
    },
)
async def pan_transfer(
    id: UUID4,
    auth_subject: MerchantMigrationRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> PanTransferChecklist:
    return await merchant_migration_service.get_pan_transfer(session, auth_subject, id)


@router.post(
    "/{id}/pan-transfer",
    response_model=PanTransferChecklist,
    summary="Start Merchant Migration Card Transfer",
    responses={
        403: {
            "description": "Not allowed to manage this organization.",
            "model": NotPermitted.schema(),
        },
        404: {
            "description": "Merchant migration not found.",
            "model": MerchantMigrationNotFound.schema(),
        },
        409: {
            "description": "The catalog isn't imported yet, benefits failed to "
            "set up, the transfer already started, card transfers aren't "
            "configured or unavailable in sandbox, or another operation is still running.",
            "model": PanTransferNotReady.schema()
            | BenefitsNotReady.schema()
            | PanTransferAlreadyStarted.schema()
            | PanTransferUnavailable.schema()
            | ProviderCopyUnavailableInSandbox.schema()
            | MigrationOperationInProgress.schema(),
        },
    },
)
async def start_pan_transfer(
    id: UUID4,
    auth_subject: MerchantMigrationWrite,
    session: AsyncSession = Depends(get_db_session),
) -> PanTransferChecklist:
    return await merchant_migration_service.start_pan_transfer(
        session, auth_subject, id
    )


@router.post(
    "/{id}/pan-transfer/steps/{key}/complete",
    response_model=PanTransferChecklist,
    summary="Complete Merchant Migration Card Transfer Step",
    responses={
        403: {
            "description": "Not allowed to manage this organization, or the step "
            "is completed by someone else.",
            "model": NotPermitted.schema() | PanStepNotOwned.schema(),
        },
        404: {
            "description": "Merchant migration or step not found.",
            "model": MerchantMigrationNotFound.schema() | PanStepNotFound.schema(),
        },
        409: {
            "description": "The card transfer hasn't started, or this isn't the "
            "step to act on.",
            "model": PanTransferNotStarted.schema() | PanStepNotActionable.schema(),
        },
    },
)
async def complete_pan_transfer_step(
    id: UUID4,
    key: str,
    auth_subject: MerchantMigrationWrite,
    body: PanTransferStepComplete | None = None,
    session: AsyncSession = Depends(get_db_session),
) -> PanTransferChecklist:
    return await merchant_migration_service.complete_pan_step(
        session,
        auth_subject,
        id,
        key,
        inputs=body.inputs if body is not None else {},
    )


@router.get(
    "/{id}/cutover",
    response_model=MerchantMigrationCutoverReport,
    summary="Get Merchant Migration Switch",
    responses={
        403: {
            "description": "Not allowed to manage this organization.",
            "model": NotPermitted.schema(),
        },
        404: {
            "description": "Merchant migration not found.",
            "model": MerchantMigrationNotFound.schema(),
        },
    },
)
async def get_cutover(
    id: UUID4,
    auth_subject: MerchantMigrationRead,
    # The primary: the client polls this as the switch runs, and replica lag
    # would report subscriptions as still pending after they've moved.
    session: AsyncSession = Depends(get_db_session),
) -> MerchantMigrationCutoverReport:
    return await merchant_migration_service.get_cutover_report(
        session, auth_subject, id
    )


@router.post(
    "/{id}/cutover",
    response_model=MerchantMigrationCutoverReport,
    summary="Switch Merchant Migration Subscriptions",
    responses={
        403: {
            "description": "Not allowed to manage this organization.",
            "model": NotPermitted.schema(),
        },
        404: {
            "description": "Merchant migration not found.",
            "model": MerchantMigrationNotFound.schema(),
        },
        409: {
            "description": "The card transfer hasn't reached the switch step yet.",
            "model": CutoverNotStarted.schema(),
        },
    },
)
async def start_cutover(
    id: UUID4,
    auth_subject: MerchantMigrationWrite,
    body: MerchantMigrationCutoverRequest | None = None,
    session: AsyncSession = Depends(get_db_session),
) -> MerchantMigrationCutoverReport:
    return await merchant_migration_service.start_cutover(
        session,
        auth_subject,
        id,
        record_ids=body.record_ids if body is not None else None,
        exclude_record_ids=body.exclude_record_ids if body is not None else None,
    )


@router.get(
    "/{id}/records/summary",
    response_model=MerchantMigrationRecordSummary,
    summary="Summarize Merchant Migration Records",
    responses={
        400: {
            "description": "The source is not connected or isn't supported.",
            "model": SourceNotConnected.schema() | UnsupportedMigrationSource.schema(),
        },
        403: {
            "description": "Not allowed to manage this organization.",
            "model": NotPermitted.schema(),
        },
        404: {
            "description": "Merchant migration not found.",
            "model": MerchantMigrationNotFound.schema(),
        },
    },
)
async def records_summary(
    id: UUID4,
    auth_subject: MerchantMigrationRead,
    # The primary, not the replica: the receipt reads these counts back the
    # moment the import commits, so replica lag would report it as having
    # landed nothing.
    session: AsyncSession = Depends(get_db_session),
) -> MerchantMigrationRecordSummary:
    return await merchant_migration_service.summarize_records(session, auth_subject, id)


@router.get(
    "/{id}/records",
    response_model=ListResource[MerchantMigrationRecordItem],
    summary="List Merchant Migration Records",
    responses={
        400: {
            "description": "The source is not connected or isn't supported.",
            "model": SourceNotConnected.schema() | UnsupportedMigrationSource.schema(),
        },
        403: {
            "description": "Not allowed to manage this organization.",
            "model": NotPermitted.schema(),
        },
        404: {
            "description": "Merchant migration not found.",
            "model": MerchantMigrationNotFound.schema(),
        },
    },
)
async def records(
    id: UUID4,
    auth_subject: MerchantMigrationRead,
    pagination: PaginationParamsQuery,
    entity: Annotated[PrecheckEntity | None, Query()] = None,
    status: Annotated[PrecheckRecordStatus | None, Query()] = None,
    reason_level: Annotated[PrecheckReasonLevel | None, Query()] = None,
    import_status: Annotated[MerchantMigrationRecordStatus | None, Query()] = None,
    exclude_import_status: Annotated[
        MerchantMigrationRecordStatus | None, Query()
    ] = None,
    cutover_status: Annotated[MerchantMigrationCutoverStatus | None, Query()] = None,
    dependencies_imported: Annotated[bool | None, Query()] = None,
    # The primary, like the summary above: it supplies the selection ceiling
    # and these rows supply the checkboxes, so a split would let replica lag
    # show a tickable row the count doesn't include.
    session: AsyncSession = Depends(get_db_session),
) -> ListResource[MerchantMigrationRecordItem]:
    items, count = await merchant_migration_service.list_records(
        session,
        auth_subject,
        id,
        entity=entity,
        status=status,
        reason_level=reason_level,
        import_status=import_status,
        exclude_import_status=exclude_import_status,
        cutover_status=cutover_status,
        dependencies_imported=dependencies_imported,
        pagination=pagination,
    )
    return ListResource.from_paginated_results(items, count, pagination)


@router.post(
    "/{id}/records/tax-behavior",
    response_model=MerchantMigrationTaxBehaviorUpdateResult,
    summary="Set Tax Behavior on Merchant Migration Subscriptions",
    responses={
        403: {
            "description": "Not allowed to manage this organization.",
            "model": NotPermitted.schema(),
        },
        404: {
            "description": "Merchant migration not found.",
            "model": MerchantMigrationNotFound.schema(),
        },
        409: {
            "description": "A pre-check, import or switch is running or stalled.",
            "model": MigrationOperationInProgress.schema(),
        },
    },
)
async def set_tax_behavior(
    id: UUID4,
    tax_behavior_update: MerchantMigrationRecordTaxUpdate,
    auth_subject: MerchantMigrationWrite,
    session: AsyncSession = Depends(get_db_session),
) -> MerchantMigrationTaxBehaviorUpdateResult:
    """Set the tax behavior on every subscription that hasn't switched yet."""
    return await merchant_migration_service.set_tax_behavior(
        session, auth_subject, id, tax_behavior_update
    )


@router.patch(
    "/{id}/records/{record_id}",
    response_model=MerchantMigrationRecordUpdate,
    summary="Update Merchant Migration Record",
    responses={
        400: {
            "description": "Only subscription records can be updated.",
            "model": RecordNotSubscription.schema(),
        },
        403: {
            "description": "Not allowed to manage this organization.",
            "model": NotPermitted.schema(),
        },
        404: {
            "description": "Merchant migration or record not found.",
            "model": MerchantMigrationNotFound.schema()
            | MerchantMigrationRecordNotFound.schema(),
        },
        409: {
            "description": "The subscription has already switched to Polar.",
            "model": RecordTaxLocked.schema(),
        },
    },
)
async def update_record(
    id: UUID4,
    record_id: UUID4,
    record_update: MerchantMigrationRecordUpdate,
    auth_subject: MerchantMigrationWrite,
    session: AsyncSession = Depends(get_db_session),
) -> MerchantMigrationRecordUpdate:
    return await merchant_migration_service.update_record(
        session,
        auth_subject,
        id,
        record_id,
        record_update,
    )
