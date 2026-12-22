import uuid
from typing import Annotated

import structlog
from sqlalchemy.orm import selectinload

from polar.exceptions import PolarTaskError
from polar.logging import Logger
from polar.models import Payout
from polar.models.payout import PayoutStatus
from polar.observability.task_logging import LoggableField
from polar.worker import (
    CronTrigger,
    SQLAlchemyMiddleware,
    TaskPriority,
    TaskQueue,
    actor,
)

from .repository import PayoutRepository
from .service import (
    PayoutAccountInsufficientBalance,
    PayoutAlreadyTriggered,
)
from .service import payout as payout_service

log: Logger = structlog.get_logger()


class PayoutTaskError(PolarTaskError): ...


class PayoutDoesNotExist(PayoutTaskError):
    def __init__(self, payout_id: uuid.UUID) -> None:
        self.payout_id = payout_id
        message = f"The payout with id {payout_id} does not exist."
        super().__init__(message)


@actor(actor_name="payout.created", priority=TaskPriority.LOW)
async def payout_created(payout_id: Annotated[uuid.UUID, LoggableField]) -> None:
    # Event-only hook (fires for held payouts too); the Stripe transfer is the
    # separate `payout.transfer` task.
    session = SQLAlchemyMiddleware.get()
    repository = PayoutRepository(session)
    payout = await repository.get_by_id(payout_id)
    if payout is None:
        raise PayoutDoesNotExist(payout_id)


@actor(actor_name="payout.transfer", priority=TaskPriority.LOW)
async def payout_transfer(payout_id: Annotated[uuid.UUID, LoggableField]) -> None:
    session = SQLAlchemyMiddleware.get()
    repository = PayoutRepository(session)
    # Lock the payout row up front: a queued transfer can race a cancel
    # (deny/block/backoffice) and would otherwise pay out a payout the ledger
    # already reversed. FOR UPDATE serializes with cancel(), which locks the
    # same row.
    payout = await repository.get_by_id(
        payout_id, options=repository.get_eager_options(), for_update=True
    )
    if payout is None:
        raise PayoutDoesNotExist(payout_id)

    await payout_service.transfer(session, payout)


@actor(
    actor_name="payout.trigger_stripe_payouts",
    cron_trigger=CronTrigger(minute=15),
    priority=TaskPriority.LOW,
)
async def trigger_stripe_payouts() -> None:
    session = SQLAlchemyMiddleware.get()
    await payout_service.trigger_stripe_payouts(session)


@actor(
    actor_name="payout.trigger_stripe_payout",
    priority=TaskPriority.LOW,
)
async def trigger_payout(
    payout_id: Annotated[uuid.UUID, LoggableField],
    account_amount: Annotated[int | None, LoggableField] = None,
    previous_attempt_id: Annotated[str | None, LoggableField] = None,
) -> None:
    session = SQLAlchemyMiddleware.get()
    repository = PayoutRepository(session)
    # Read attempts after acquiring the lock so a concurrent worker's commit is visible.
    payout = await repository.get_by_id(
        payout_id,
        options=(*repository.get_eager_options(), selectinload(Payout.attempts)),
        for_update=True,
    )
    if payout is None:
        raise PayoutDoesNotExist(payout_id)

    try:
        await payout_service.trigger_stripe_payout(
            session,
            payout,
            account_amount,
            previous_attempt_id=uuid.UUID(previous_attempt_id)
            if previous_attempt_id
            else None,
        )
    except PayoutAccountInsufficientBalance:
        # Swallow it, since it's likely the money not having arrived in the Stripe account yet.
        # The payout will be triggered again later.
        pass
    except PayoutAlreadyTriggered:
        # Swallow it, since it's likely a task that's being retried
        # while the payout has already been triggered.
        pass


@actor(
    actor_name="payout.invoice",
    priority=TaskPriority.LOW,
    queue_name=TaskQueue.INVOICES_AND_RECEIPTS,
)
async def order_invoice(payout_id: Annotated[uuid.UUID, LoggableField]) -> None:
    session = SQLAlchemyMiddleware.get()
    repository = PayoutRepository(session)
    payout = await repository.get_by_id(
        payout_id, options=repository.get_eager_options()
    )
    if payout is None:
        raise PayoutDoesNotExist(payout_id)

    await payout_service.generate_invoice(session, payout)


@actor(
    actor_name="payout.release_held_payouts",
    priority=TaskPriority.LOW,
)
async def release_held_payouts(account_id: Annotated[uuid.UUID, LoggableField]) -> None:
    """Release held payouts for an account once its org becomes ACTIVE.

    Enqueued by ``confirm_organization_reviewed`` after a REVIEW/SNOOZED org is
    approved. Moves held payouts back to ``pending`` and kicks off the Stripe
    transfer that was held back at request time.
    """
    session = SQLAlchemyMiddleware.get()
    await payout_service.release_held_payouts(session, account_id)


@actor(
    actor_name="payout.cancel_account_payouts",
    priority=TaskPriority.LOW,
)
async def cancel_account_payouts(
    account_id: Annotated[uuid.UUID, LoggableField],
) -> None:
    """Cancel in-flight payouts for an account leaving the review flow.

    Enqueued when an org is denied, blocked or set to offboarding. Cancels both
    ``held`` and ``pending`` payouts and returns the reserved funds (gross plus
    fees) to the available balance.
    """
    session = SQLAlchemyMiddleware.get()
    await payout_service.cancel_account_payouts(session, account_id)


@actor(
    actor_name="payout.cancel_held_payouts",
    priority=TaskPriority.LOW,
)
async def cancel_held_payouts(
    account_id: Annotated[uuid.UUID, LoggableField],
    payout_account_id: Annotated[uuid.UUID | None, LoggableField] = None,
) -> None:
    """Cancel only held payouts for an account.

    On an onboarding reset, every held payout is canceled because the
    organization leaves the review flow. On a payout-account swap, the cancel
    is scoped to the previous payout account so a hold against the new account
    is preserved. Pending payouts are always left alone because their transfer
    may already be in flight.
    """
    session = SQLAlchemyMiddleware.get()
    await payout_service.cancel_account_payouts(
        session,
        account_id,
        statuses=(PayoutStatus.held,),
        payout_account_id=payout_account_id,
    )
