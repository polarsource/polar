import asyncio
from datetime import datetime
from typing import Annotated
from uuid import UUID

import structlog
from dramatiq.errors import Retry

from polar.config import settings
from polar.exceptions import PolarTaskError
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.models.merchant_migration import MERCHANT_MIGRATION_FINISHED_STEPS
from polar.observability.task_logging import LoggableField
from polar.worker import (
    AsyncSessionMaker,
    CronTrigger,
    RedisMiddleware,
    TaskPriority,
    actor,
    can_retry,
)

from . import pan_transfer, slack
from .benefits import SOURCES_LOAD_LIMIT, keep_key_state
from .repository import MerchantMigrationRepository
from .service import BENEFITS_RUN_LIMIT
from .service import merchant_migration as merchant_migration_service

log: Logger = structlog.get_logger()


class MerchantMigrationNotClosed(PolarTaskError):
    def __init__(self, merchant_migration_id: UUID) -> None:
        super().__init__(
            f"Merchant migration {merchant_migration_id} is still open, "
            "likely because an operation is running."
        )


@actor(
    actor_name="merchant_migration.precheck",
    priority=TaskPriority.LOW,
    time_limit=600_000,
)
async def merchant_migration_precheck(
    merchant_migration_id: Annotated[UUID, LoggableField],
) -> None:
    async with AsyncSessionMaker() as session:
        await merchant_migration_service.execute_precheck(
            session, merchant_migration_id
        )


@actor(
    actor_name="merchant_migration.import_catalog",
    priority=TaskPriority.LOW,
    time_limit=600_000,
    max_retries=3,
)
async def merchant_migration_import_catalog(
    merchant_migration_id: Annotated[UUID, LoggableField],
) -> None:
    """Create products, discounts, and customers, one batch per run."""
    async with AsyncSessionMaker() as session:
        await merchant_migration_service.execute_import(session, merchant_migration_id)


@actor(
    actor_name="merchant_migration.set_up_benefits",
    priority=TaskPriority.LOW,
    time_limit=int(BENEFITS_RUN_LIMIT.total_seconds() * 1000),
    max_retries=3,
)
async def merchant_migration_set_up_benefits(
    merchant_migration_id: Annotated[UUID, LoggableField],
    run: Annotated[str, LoggableField],
) -> None:
    async with AsyncSessionMaker() as session:
        await merchant_migration_service.execute_benefits(
            session, RedisMiddleware.get(), merchant_migration_id, run
        )


@actor(
    actor_name="merchant_migration.load_benefit_sources",
    priority=TaskPriority.MEDIUM,
    time_limit=int(SOURCES_LOAD_LIMIT.total_seconds() * 1000),
    max_retries=0,
)
async def merchant_migration_load_benefit_sources(
    merchant_migration_id: Annotated[UUID, LoggableField], claim: str
) -> None:
    """Read what the source gives buyers for the benefits page."""
    async with AsyncSessionMaker() as session:
        await merchant_migration_service.load_benefit_sources(
            session, RedisMiddleware.get(), merchant_migration_id, claim
        )


@actor(
    actor_name="merchant_migration.keep_license_key_activations",
    priority=TaskPriority.LOW,
    max_retries=10,
)
async def merchant_migration_keep_license_key_activations(
    benefit_grant_id: Annotated[UUID, LoggableField],
    activations: list[dict[str, str]],
    expires_at: str | None = None,
    keep_expiry: bool = False,
) -> None:
    async with AsyncSessionMaker() as session:
        if await keep_key_state(
            session,
            benefit_grant_id,
            activations,
            datetime.fromisoformat(expires_at) if expires_at else None,
            keep_expiry=keep_expiry,
        ):
            return
    # The grant task hasn't made the key yet.
    if can_retry():
        raise Retry()
    log.warning(
        "merchant_migration.activations_not_kept", benefit_grant_id=benefit_grant_id
    )


@actor(
    actor_name="merchant_migration.verify_cards",
    priority=TaskPriority.LOW,
)
async def merchant_migration_verify_cards(
    merchant_migration_id: Annotated[UUID, LoggableField],
    offset: Annotated[int, LoggableField] = 0,
) -> None:
    """Link the moved cards to the imported subscriptions, one batch per run."""
    async with AsyncSessionMaker() as session:
        await merchant_migration_service.run_card_verification(
            session, merchant_migration_id, offset=offset
        )


@actor(
    actor_name="merchant_migration.cutover",
    priority=TaskPriority.LOW,
)
async def merchant_migration_cutover(
    merchant_migration_id: Annotated[UUID, LoggableField],
) -> None:
    """Switch billing over to Polar, one subscription per run.

    Each run is its own transaction because the run cancels a subscription on the
    merchant's provider: work already done must never be replayed by a retry of
    work that came after it.
    """
    async with AsyncSessionMaker() as session:
        await merchant_migration_service.run_cutover(session, merchant_migration_id)


@actor(
    actor_name="merchant_migration.notify_created",
    priority=TaskPriority.LOW,
)
async def merchant_migration_notify_created(
    merchant_migration_id: Annotated[UUID, LoggableField],
) -> None:
    async with AsyncSessionMaker() as session:
        repository = MerchantMigrationRepository.from_session(session)
        migration = await repository.get_ops_by_id(merchant_migration_id)
        if migration is None:
            log.warning(
                "merchant_migration.missing",
                merchant_migration_id=merchant_migration_id,
            )
            return
        await slack.notify_created(RedisMiddleware.get(), migration)


@actor(
    actor_name="merchant_migration.notify_waiting_for_ops",
    priority=TaskPriority.LOW,
)
async def merchant_migration_notify_waiting_for_ops(
    merchant_migration_id: Annotated[UUID, LoggableField],
    step_key: Annotated[str, LoggableField],
) -> None:
    async with AsyncSessionMaker() as session:
        repository = MerchantMigrationRepository.from_session(session)
        migration = await repository.get_ops_by_id(merchant_migration_id)
        if migration is None:
            log.warning(
                "merchant_migration.missing",
                merchant_migration_id=merchant_migration_id,
            )
            return
        step = pan_transfer.current_ops_step(migration.pan_transfer_steps)
        if step is None or step.key != step_key:
            return
        await slack.notify_waiting_for_ops(RedisMiddleware.get(), migration, step)


@actor(
    actor_name="merchant_migration.notify_switch_ready",
    priority=TaskPriority.LOW,
)
async def merchant_migration_notify_switch_ready(
    merchant_migration_id: Annotated[UUID, LoggableField],
) -> None:
    async with AsyncSessionMaker() as session:
        repository = MerchantMigrationRepository.from_session(session)
        migration = await repository.get_ops_by_id(merchant_migration_id)
        if migration is None:
            log.warning(
                "merchant_migration.missing",
                merchant_migration_id=merchant_migration_id,
            )
            return
        await merchant_migration_service.send_switch_ready_email(session, migration)


async def _close(migration_id: UUID, *, idle_since: datetime | None) -> bool:
    steps = 0
    while True:
        async with AsyncSessionMaker() as session:
            if not await merchant_migration_service.close(
                session, migration_id, idle_since=idle_since
            ):
                break
        steps += 1
        await asyncio.sleep(0.1)
    return steps > 0


@actor(
    actor_name="merchant_migration.close_idle",
    cron_trigger=CronTrigger.from_crontab("0 3 * * *"),
    priority=TaskPriority.LOW,
    max_retries=0,
    time_limit=600_000,
)
async def merchant_migration_close_idle() -> None:
    """Close migrations with no activity for the retention period. A migration
    that fails or is interrupted is retried by the next run."""
    idle_since = utc_now() - settings.MERCHANT_MIGRATION_IDLE_RETENTION_PERIOD
    async with AsyncSessionMaker() as session:
        repository = MerchantMigrationRepository.from_session(session)
        migration_ids = await repository.list_idle_ids(idle_since)

    closed = 0
    for migration_id in migration_ids:
        try:
            if await _close(migration_id, idle_since=idle_since):
                closed += 1
        except Exception:
            log.exception(
                "merchant_migration.close_idle.failed",
                merchant_migration_id=migration_id,
            )

    log.info(
        "merchant_migration.close_idle",
        candidates=len(migration_ids),
        closed=closed,
    )


@actor(
    actor_name="merchant_migration.close",
    priority=TaskPriority.LOW,
    time_limit=600_000,
)
async def merchant_migration_close(
    merchant_migration_id: Annotated[UUID, LoggableField],
) -> None:
    await _close(merchant_migration_id, idle_since=None)
    async with AsyncSessionMaker() as session:
        migration = await MerchantMigrationRepository.from_session(session).get_by_id(
            merchant_migration_id
        )
    # A running precheck or import blocks the close: retry once it's done.
    if (
        migration is not None
        and migration.step not in MERCHANT_MIGRATION_FINISHED_STEPS
    ):
        raise MerchantMigrationNotClosed(merchant_migration_id)
