import uuid
from typing import Annotated

from polar.observability.task_logging import LoggableField
from polar.worker import CronTrigger, SQLAlchemyMiddleware, TaskPriority, actor

from .service import agent as agent_service


@actor(
    actor_name="agent.delete_expired_unclaimed",
    cron_trigger=CronTrigger(hour=1, minute=0),
    priority=TaskPriority.LOW,
    max_retries=0,
)
async def agent_delete_expired_unclaimed() -> None:
    session = SQLAlchemyMiddleware.get()
    await agent_service.enqueue_delete_expired_unclaimed(session)


@actor(
    actor_name="agent.delete_expired_unclaimed_one",
    priority=TaskPriority.LOW,
)
async def agent_delete_expired_unclaimed_one(
    agent_id: Annotated[uuid.UUID, LoggableField],
) -> None:
    session = SQLAlchemyMiddleware.get()
    await agent_service.delete_expired_unclaimed(session, agent_id)
