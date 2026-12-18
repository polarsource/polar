from typing import Annotated
from uuid import UUID

from polar.observability.task_logging import LoggableField
from polar.webhook.constants import MCP_WEBHOOK_MAX_DELIVERIES
from polar.worker import SQLAlchemyMiddleware, TaskQueue, actor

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
