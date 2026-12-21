from datetime import datetime
from typing import Annotated
from uuid import UUID

from dramatiq import Retry

from polar.observability.task_logging import LoggableField
from polar.worker import SQLAlchemyMiddleware, TaskPriority, actor

from .client import RevenueCatUnavailable
from .service import revenuecat as revenuecat_service


def _get_retry(error: RevenueCatUnavailable) -> Retry:
    delay = None if error.retry_after is None else int(error.retry_after * 1000)
    return Retry(error.message, delay=delay)


@actor(actor_name="revenuecat.sync_subscription", priority=TaskPriority.MEDIUM)
async def sync_subscription(subscription_id: Annotated[UUID, LoggableField]) -> None:
    session = SQLAlchemyMiddleware.get()
    try:
        await revenuecat_service.sync_subscription(session, subscription_id)
    except RevenueCatUnavailable as e:
        raise _get_retry(e) from e


@actor(actor_name="revenuecat.sync_order", priority=TaskPriority.MEDIUM)
async def sync_order(
    order_id: Annotated[UUID, LoggableField], paid_at: Annotated[str, LoggableField]
) -> None:
    session = SQLAlchemyMiddleware.get()
    try:
        await revenuecat_service.sync_order(
            session, order_id, datetime.fromisoformat(paid_at)
        )
    except RevenueCatUnavailable as e:
        raise _get_retry(e) from e


@actor(actor_name="revenuecat.sync_refund", priority=TaskPriority.MEDIUM)
async def sync_refund(refund_id: Annotated[UUID, LoggableField]) -> None:
    session = SQLAlchemyMiddleware.get()
    try:
        await revenuecat_service.sync_refund(session, refund_id)
    except RevenueCatUnavailable as e:
        raise _get_retry(e) from e
