"""
Backfill `notifications.read_at` from each member's last read notification.

Every unread row as old as the one `user_notifications.last_read_notification_id`
points to, or older, becomes read.

Usage:
    cd server

    # Dry-run (default): count the rows to update
    uv run python -m scripts.backfill_notification_read_at

    # Execute (batched)
    uv run python -m scripts.backfill_notification_read_at --execute
"""

import typer
from sqlalchemy import Update, func, select, update
from sqlalchemy.orm import aliased

from polar.kit.db.postgres import create_async_sessionmaker
from polar.kit.utils import utc_now
from polar.models import Notification, UserNotification
from polar.postgres import create_async_engine
from scripts.helper import (
    configure_script_logging,
    limit_bindparam,
    run_batched_update,
    typer_async,
)

cli = typer.Typer()

configure_script_logging()

LastRead = aliased(Notification)

read_but_unmarked = (
    select(Notification.id)
    .join(UserNotification, UserNotification.user_id == Notification.user_id)
    .join(LastRead, LastRead.id == UserNotification.last_read_notification_id)
    .where(
        LastRead.user_id == Notification.user_id,
        Notification.created_at <= LastRead.created_at,
        Notification.read_at.is_(None),
    )
)


def backfill_statement() -> Update:
    batch = (
        read_but_unmarked.limit(limit_bindparam())
        .with_for_update(of=Notification, skip_locked=True)
        .cte("batch")
    )
    return (
        update(Notification)
        .where(Notification.id == batch.c.id)
        .values(read_at=utc_now(), modified_at=Notification.modified_at)
        .execution_options(synchronize_session=False)
    )


@cli.command()
@typer_async
async def backfill(
    execute: bool = typer.Option(False, help="Actually update (default: dry-run)"),
    batch_size: int = typer.Option(
        1000, min=1, help="Number of rows to process per batch"
    ),
    sleep_seconds: float = typer.Option(0.1, help="Seconds to sleep between batches"),
) -> None:
    if execute:
        await run_batched_update(
            backfill_statement(), batch_size=batch_size, sleep_seconds=sleep_seconds
        )
        return

    engine = create_async_engine("script")
    try:
        async with create_async_sessionmaker(engine)() as session:
            count = await session.scalar(
                select(func.count()).select_from(read_but_unmarked.subquery())
            )
    finally:
        await engine.dispose()
    typer.echo(f"{count} row(s) to update. Use --execute to update them.")


if __name__ == "__main__":
    cli()
