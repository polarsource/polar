from typing import Annotated

from sqlalchemy import text

from polar.observability.task_logging import LoggableField
from polar.worker import RedisMiddleware, SQLAlchemyMiddleware, TaskPriority, actor


@actor(actor_name="dummy", priority=TaskPriority.LOW)
async def dummy_task(
    *, redis_key: str = "dummy", failure: Annotated[bool, LoggableField] = False
) -> None:
    if failure:
        raise RuntimeError("Dummy task failure requested.")

    session = SQLAlchemyMiddleware.get()
    await session.execute(text("SELECT 1"))

    await RedisMiddleware.get().incr(redis_key)
