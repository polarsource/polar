from logging import Logger

import structlog

from polar.worker import CronTrigger, SQLAlchemyMiddleware, TaskPriority, actor

from .service import email_update as email_update_service

log: Logger = structlog.get_logger()


@actor(
    actor_name="email_update.delete_expired_record",
    cron_trigger=CronTrigger(hour=0, minute=0),
    priority=TaskPriority.LOW,
    max_retries=0,
)
async def email_update_delete_expired_record() -> None:
    session = SQLAlchemyMiddleware.get()
    await email_update_service.delete_expired_record(session)
