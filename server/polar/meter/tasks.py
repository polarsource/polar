import uuid
from typing import Annotated

from polar.observability.task_logging import LoggableField
from polar.worker import TaskPriority, actor

MAX_AGE_MILLISECONDS = 5 * 60 * 1000  # 5 minutes


# Nothing enqueues these anymore: they only complete the jobs still queued.
@actor(
    actor_name="meter.enqueue_billing",
    priority=TaskPriority.LOW,
    max_age=MAX_AGE_MILLISECONDS,
)
async def meter_enqueue_billing() -> None: ...


@actor(actor_name="meter.billing_entries", priority=TaskPriority.LOW, max_retries=0)
async def meter_billing_entries(
    meter_id: Annotated[uuid.UUID, LoggableField],
) -> None: ...


@actor(actor_name="meter.backfill_events", priority=TaskPriority.LOW)
async def meter_backfill_events(
    meter_id: Annotated[uuid.UUID, LoggableField],
    last_ingested_at: Annotated[str | None, LoggableField] = None,
    last_event_id: Annotated[str | None, LoggableField] = None,
) -> None: ...
