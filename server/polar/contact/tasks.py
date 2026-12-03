from typing import Any

import structlog

from polar.integrations.plain.service import plain as plain_service
from polar.worker import TaskPriority, actor

from .schemas import SalesContact

log = structlog.get_logger(__name__)


@actor(actor_name="contact.create_sales_thread", priority=TaskPriority.LOW)
async def create_sales_thread(sales_contact: dict[str, Any]) -> None:
    if not plain_service.enabled:
        log.warning("contact.sales.plain_disabled")
        return

    await plain_service.create_sales_contact_thread(
        SalesContact.model_validate(sales_contact)
    )
