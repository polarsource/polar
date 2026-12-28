from typing import Annotated
from uuid import UUID

from polar.observability.task_logging import LoggableField
from polar.worker import SQLAlchemyMiddleware, TaskPriority, actor

from .service import resend as resend_service


@actor(actor_name="resend.sync_user", priority=TaskPriority.LOW)
async def sync_user(
    user_id: Annotated[UUID, LoggableField], previous_email: str | None = None
) -> None:
    session = SQLAlchemyMiddleware.get()
    await resend_service.sync_user(session, user_id, previous_email=previous_email)


@actor(actor_name="resend.sync_organization_members", priority=TaskPriority.LOW)
async def sync_organization_members(
    organization_id: Annotated[UUID, LoggableField],
) -> None:
    session = SQLAlchemyMiddleware.get()
    await resend_service.sync_organization_members(session, organization_id)
