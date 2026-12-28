from polar.worker import CronTrigger, SQLAlchemyMiddleware, TaskPriority, actor

from .service import member_session as member_session_service


@actor(
    actor_name="member_session.delete_expired",
    cron_trigger=CronTrigger(hour=0, minute=0),
    priority=TaskPriority.LOW,
    max_retries=0,
)
async def member_session_delete_expired() -> None:
    session = SQLAlchemyMiddleware.get()
    await member_session_service.delete_expired(session)
