from polar.config import settings
from polar.kit.utils import utc_now
from polar.notifications.repository import NotificationEventRepository
from polar.worker import CronTrigger, SQLAlchemyMiddleware, TaskPriority, actor


@actor(
    actor_name="notifications.prune",
    cron_trigger=CronTrigger(hour=0, minute=0),
    priority=TaskPriority.LOW,
    max_retries=0,
)
async def notifications_prune() -> None:
    session = SQLAlchemyMiddleware.get()
    repository = NotificationEventRepository.from_session(session)
    await repository.delete_before(utc_now() - settings.NOTIFICATION_RETENTION_PERIOD)
