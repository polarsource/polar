"""
Delete the notifications past the retention period that have no event.

The `notifications.prune` cron deletes events and their notifications. It never
reaches the notifications written without an event.

Usage:
    cd server

    # Dry-run (default): count the rows to delete
    uv run python -m scripts.prune_legacy_notifications

    # Execute (batched)
    uv run python -m scripts.prune_legacy_notifications --execute
"""

import asyncio

import typer
from sqlalchemy import delete, func, select

from polar.config import settings
from polar.kit.db.postgres import create_async_sessionmaker
from polar.kit.utils import utc_now
from polar.models import Notification
from polar.postgres import create_async_engine
from scripts.helper import configure_script_logging, limit_bindparam, typer_async

cli = typer.Typer()

configure_script_logging()


@cli.command()
@typer_async
async def prune(
    execute: bool = typer.Option(False, help="Actually delete (default: dry-run)"),
    batch_size: int = typer.Option(
        1000, min=1, help="Number of rows to process per batch"
    ),
    sleep_seconds: float = typer.Option(0.1, help="Seconds to sleep between batches"),
) -> None:
    expired = (
        Notification.event_id.is_(None),
        Notification.created_at < utc_now() - settings.NOTIFICATION_RETENTION_PERIOD,
    )
    batch = (
        select(Notification.id)
        .where(*expired)
        .order_by(Notification.created_at)
        .limit(limit_bindparam())
        .with_for_update(skip_locked=True)
        .cte("batch")
    )
    statement = (
        delete(Notification)
        .where(Notification.id.in_(select(batch.c.id)))
        .returning(Notification.id)
        .execution_options(synchronize_session=False)
    )

    engine = create_async_engine("script")
    sessionmaker = create_async_sessionmaker(engine)
    try:
        if not execute:
            async with sessionmaker() as session:
                count = await session.scalar(
                    select(func.count()).select_from(Notification).where(*expired)
                )
            typer.echo(f"{count} row(s) to delete. Use --execute to delete them.")
            return

        total = 0
        while True:
            async with sessionmaker() as session:
                result = await session.scalars(statement, {"limit": batch_size})
                deleted = len(result.all())
                await session.commit()
            if deleted == 0:
                break
            total += deleted
            typer.echo(f"{total} row(s) deleted")
            await asyncio.sleep(sleep_seconds)
        typer.echo(f"Done: {total} row(s) deleted")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    cli()
