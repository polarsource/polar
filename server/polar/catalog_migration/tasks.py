import uuid
from typing import Annotated

from polar.observability.task_logging import LoggableField
from polar.worker import SQLAlchemyMiddleware, TaskPriority, actor, enqueue_job

from .service import catalog_migration as catalog_migration_service


@actor(actor_name="catalog_migration.run", priority=TaskPriority.LOW)
async def catalog_migration_run(
    migration_id: Annotated[uuid.UUID, LoggableField],
) -> None:
    session = SQLAlchemyMiddleware.get()
    has_more = await catalog_migration_service.run_batch(session, migration_id)

    if has_more:
        enqueue_job("catalog_migration.run", migration_id=migration_id)
