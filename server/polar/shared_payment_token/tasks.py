from typing import Annotated
from uuid import UUID

from polar.observability.task_logging import LoggableField
from polar.webhook.constants import MCP_WEBHOOK_MAX_DELIVERIES
from polar.worker import (
    CronTrigger,
    SQLAlchemyMiddleware,
    TaskPriority,
    TaskQueue,
    actor,
)

from .repository import PaymentRecoverySessionRepository
from .service import shared_payment_token as shared_payment_token_service


@actor(
    actor_name="shared_payment_token.callback",
    max_retries=MCP_WEBHOOK_MAX_DELIVERIES,
    queue_name=TaskQueue.WEBHOOKS,
)
async def shared_payment_token_callback(
    shared_payment_token_id: Annotated[str, LoggableField],
    event_id: Annotated[UUID, LoggableField],
    timestamp: str,
    data: dict[str, str | None],
) -> None:
    session = SQLAlchemyMiddleware.get()
    await shared_payment_token_service.send_callback(
        session,
        shared_payment_token_id=shared_payment_token_id,
        event_id=event_id,
        timestamp=timestamp,
        data=data,
    )


@actor(
    actor_name="shared_payment_token.delete_expired_recovery_sessions",
    cron_trigger=CronTrigger(hour=0, minute=0),
    priority=TaskPriority.LOW,
    max_retries=0,
)
async def delete_expired_recovery_sessions() -> None:
    await PaymentRecoverySessionRepository.from_session(
        SQLAlchemyMiddleware.get()
    ).delete_expired()
