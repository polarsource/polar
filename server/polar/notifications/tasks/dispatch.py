from typing import Annotated
from uuid import UUID

from polar.notifications.service import notifications
from polar.observability.task_logging import LoggableField
from polar.worker import SQLAlchemyMiddleware, TaskPriority, actor


@actor(actor_name="notifications.dispatch", priority=TaskPriority.LOW)
async def notifications_dispatch(event_id: Annotated[UUID, LoggableField]) -> None:
    session = SQLAlchemyMiddleware.get()
    await notifications.dispatch(session, event_id)


@actor(actor_name="notifications.dispatched", priority=TaskPriority.LOW)
async def notifications_dispatched(event_id: Annotated[UUID, LoggableField]) -> None:
    session = SQLAlchemyMiddleware.get()
    await notifications.mark_dispatched(session, event_id)
