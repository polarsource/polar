import uuid
from datetime import datetime
from typing import Annotated

from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.orm import joinedload

from polar.billing_interval.service import billing_interval as billing_interval_service
from polar.customer.repository import CustomerRepository
from polar.exceptions import PolarTaskError
from polar.models import Customer
from polar.observability.task_logging import LoggableField
from polar.organization.repository import OrganizationRepository
from polar.subscription.repository import SubscriptionRepository
from polar.worker import (
    RedisMiddleware,
    SQLAlchemyMiddleware,
    TaskPriority,
    actor,
    enqueue_job,
    get_message_timestamp,
)

from . import cache
from .service import reducer as reducer_service


class CustomerDoesNotExist(PolarTaskError):
    def __init__(self, customer_id: uuid.UUID) -> None:
        self.customer_id = customer_id
        super().__init__(f"The customer with id {customer_id} does not exist.")


@actor(actor_name="reducer.invalidate_cache", priority=TaskPriority.HIGH)
async def invalidate_cache(
    organization_id: Annotated[uuid.UUID, LoggableField],
) -> None:
    await cache.invalidate(RedisMiddleware.get(), organization_id)


@actor(actor_name="reducer.seal", priority=TaskPriority.LOW)
async def seal(
    customer_id: Annotated[uuid.UUID, LoggableField],
    meter_id: Annotated[uuid.UUID, LoggableField],
    at: Annotated[str, LoggableField],
) -> None:
    session = SQLAlchemyMiddleware.get()
    customer = await CustomerRepository.from_session(session).get_by_id(
        customer_id, include_deleted=True
    )
    if customer is None:
        raise CustomerDoesNotExist(customer_id)
    seal_at = datetime.fromisoformat(at)
    boundaries = await billing_interval_service.get_boundaries(
        session, customer, meter_id, until=seal_at
    )
    await reducer_service.seal(
        session, customer, meter_id, at=seal_at, boundaries=boundaries
    )
    # Pending usage only counts the slot `seal_at` falls in once the seal split it
    if await OrganizationRepository.from_session(session).get_ids_with_feature(
        {customer.organization_id}, "reducer_billing_enabled"
    ):
        for subscription_id in await SubscriptionRepository.from_session(
            session
        ).get_metered_ids_by_customer(customer.id):
            enqueue_job("subscription.update_meters", subscription_id)


@actor(actor_name="reducer.resend_billed_versions", priority=TaskPriority.MEDIUM)
async def resend_billed_versions(
    customer_id: Annotated[uuid.UUID, LoggableField],
) -> None:
    session = SQLAlchemyMiddleware.get()
    customer = await CustomerRepository.from_session(session).get_by_id(
        customer_id,
        include_deleted=True,
        options=(joinedload(Customer.organization),),
    )
    if customer is None:
        raise CustomerDoesNotExist(customer_id)
    await reducer_service.resend_billed_versions(
        session, customer, customer.organization
    )


@actor(actor_name="reducer_bucket.sync", priority=TaskPriority.LOW)
async def sync(
    reducer_id: Annotated[uuid.UUID, LoggableField],
    bucket_start: Annotated[str, LoggableField],
    customer_id: Annotated[uuid.UUID | None, LoggableField],
    external_customer_id: str | None,
) -> None:
    session = SQLAlchemyMiddleware.get()
    await reducer_service.sync_bucket(
        session,
        reducer_id,
        datetime.fromisoformat(bucket_start),
        customer_id,
        external_customer_id,
    )


@actor(
    actor_name="reducer_bucket.enqueue_syncs",
    # A minute after each window closes, once the requests writing to it committed
    cron_trigger=CronTrigger.from_crontab("1-59/5 * * * *"),
    priority=TaskPriority.LOW,
    # Retried within the window: its buckets must reach Postgres before live
    # reads stop looking for them in Redis.
    max_retries=4,
    min_backoff=5_000,
    max_backoff=60_000,
)
async def enqueue_syncs() -> None:
    session = SQLAlchemyMiddleware.get()
    # The scheduled time, so a run delayed behind a backlog still syncs its windows
    await reducer_service.enqueue_bucket_syncs(session, at=get_message_timestamp())
