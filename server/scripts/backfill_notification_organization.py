"""
Backfill `notifications.organization_id` from the payload.

The organization comes from the subscription, else the order, else the slug the
payload names. Two organizations can have held the same slug at different times,
so a slug only matches an organization the recipient is or was a member of and
that existed when the notification was written. Rows that match nothing stay
NULL, and no batch selects them.

Usage:
    cd server

    # Dry-run (default): count the rows to update and the rows left NULL
    uv run python -m scripts.backfill_notification_organization

    # Execute (batched)
    uv run python -m scripts.backfill_notification_organization --execute
"""

import typer
from sqlalchemy import Update, Uuid, func, or_, select, update

from polar.kit.db.postgres import create_async_sessionmaker
from polar.models import (
    Notification,
    Order,
    Organization,
    Subscription,
    UserOrganization,
)
from polar.postgres import create_async_engine
from scripts.helper import (
    configure_script_logging,
    limit_bindparam,
    run_batched_update,
    typer_async,
)

cli = typer.Typer()

configure_script_logging()

payload = Notification.payload
slug = func.coalesce(
    payload["organization_slug"].astext, payload["tier_organization_slug"].astext
)
resolved_organization_id = func.coalesce(
    select(Subscription.organization_id)
    .where(Subscription.id == payload["subscription_id"].astext.cast(Uuid))
    .scalar_subquery(),
    select(Order.organization_id)
    .where(Order.id == payload["order_id"].astext.cast(Uuid))
    .scalar_subquery(),
    select(Organization.id)
    .join(UserOrganization, UserOrganization.organization_id == Organization.id)
    .where(
        UserOrganization.user_id == Notification.user_id,
        Organization.created_at <= Notification.created_at,
        or_(
            Organization.slug == slug,
            Organization.slug_history.contains(
                func.jsonb_build_array(func.jsonb_build_object("slug", slug))
            ),
        ),
    )
    .order_by((Organization.slug == slug).desc(), Organization.id)
    .limit(1)
    .scalar_subquery(),
)


def backfill_statement() -> Update:
    batch = (
        select(Notification.id, resolved_organization_id.label("organization_id"))
        .where(
            Notification.organization_id.is_(None),
            resolved_organization_id.is_not(None),
        )
        .limit(limit_bindparam())
        .with_for_update(of=Notification, skip_locked=True)
        .cte("batch")
    )
    return (
        update(Notification)
        .where(Notification.id == batch.c.id)
        .values(
            organization_id=batch.c.organization_id,
            modified_at=Notification.modified_at,
        )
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
            result = await session.execute(
                select(func.count(), func.count(resolved_organization_id))
                .select_from(Notification)
                .where(Notification.organization_id.is_(None))
            )
            missing, resolved = result.one()
    finally:
        await engine.dispose()
    typer.echo(
        f"{resolved} row(s) to update, {missing - resolved} row(s) left NULL. "
        "Use --execute to update them."
    )


if __name__ == "__main__":
    cli()
