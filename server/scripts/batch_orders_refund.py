#!/usr/bin/env python3

import asyncio
import logging.config
from functools import wraps
from typing import Any

import dramatiq
import structlog
import typer
from pydantic import UUID4
from rich.progress import Progress
from sqlalchemy import func, select

from polar import tasks  # noqa: F401
from polar.kit.db.postgres import create_async_sessionmaker  # lint-skip: dry-run
from polar.models import Customer, Order
from polar.models.refund import RefundReason
from polar.order.repository import OrderRepository
from polar.organization.repository import OrganizationRepository
from polar.postgres import create_async_engine
from polar.redis import create_redis
from polar.refund.service import RefundDisputedPayment, RefundedAlready
from polar.refund.service import refund as refund_service
from polar.worker import JobQueueManager

cli = typer.Typer()


def drop_all(*args: Any, **kwargs: Any) -> Any:
    raise structlog.DropEvent


structlog.configure(processors=[drop_all])
logging.config.dictConfig(
    {
        "version": 1,
        "disable_existing_loggers": True,
    }
)


def typer_async(f):  # type: ignore
    # From https://github.com/tiangolo/typer/issues/85
    @wraps(f)
    def wrapper(*args, **kwargs):  # type: ignore
        return asyncio.run(f(*args, **kwargs))

    return wrapper


@cli.command()
@typer_async
async def batch_orders_refund(
    organization_id: UUID4 = typer.Argument(
        ..., help="Organization ID to cancel subscriptions for"
    ),
) -> None:
    """Refund all paid orders for the specified organization ID."""
    engine = create_async_engine("script")
    sessionmaker = create_async_sessionmaker(engine)
    broker = dramatiq.get_broker()
    redis = create_redis("app")

    async with sessionmaker() as session:
        async with JobQueueManager.open(broker, redis, session) as job_queue_manager:
            organization_repository = OrganizationRepository.from_session(session)
            organization = await organization_repository.get_by_id(organization_id)

            if organization is None:
                typer.echo(
                    f"Error: Organization with ID {organization} not found", err=True
                )
                raise typer.Exit(1)

            with Progress() as progress:
                order_repository = OrderRepository.from_session(session)
                order_statement = (
                    select(Order)
                    .join(Order.customer)
                    .where(
                        Customer.organization_id == organization_id,
                        Order.paid,
                    )
                    .options(*order_repository.get_eager_options())
                )

                total_statement = order_statement.with_only_columns(
                    func.count()
                ).order_by(None)
                total_result = await session.execute(total_statement)
                total = total_result.scalar_one()

                task = progress.add_task("[cyan]Refunding orders...", total=total)

                orders = await order_repository.get_all(order_statement)
                for order in orders:
                    try:
                        if not order.refunded and order.refundable_amount > 0:
                            await refund_service.create(
                                session,
                                order,
                                amount=order.refundable_amount,
                                tax_amount=order.calculate_refunded_tax_from_subtotal(
                                    order.refundable_amount
                                ),
                                reason=RefundReason.other,
                            )
                            # Commit and flush now since Stripe refund is now processed
                            await job_queue_manager.flush_to_database(broker, session)
                            await session.commit()
                            await job_queue_manager.flush(broker, redis, session)
                    except RefundedAlready, RefundDisputedPayment:
                        pass
                    progress.advance(task)
                progress.remove_task(task)

            await job_queue_manager.flush_to_database(broker, session)
            await session.commit()
            await job_queue_manager.flush(broker, redis, session)


if __name__ == "__main__":
    cli()
