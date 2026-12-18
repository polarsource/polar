"""Backfill webhook event origins before enabling platform-owned endpoints."""

import typer
from sqlalchemy import select, update

from polar.models import WebhookEndpoint, WebhookEvent
from scripts.helper import (  # lint-skip: dry-run
    configure_script_logging,
    limit_bindparam,
    run_batched_update,
    typer_async,
)

cli = typer.Typer()


@cli.command()
@typer_async
async def backfill_webhook_event_organization_id(
    batch_size: int = typer.Option(5000, min=1),
    sleep_seconds: float = typer.Option(0.1, min=0),
) -> None:
    batch = (
        select(WebhookEvent.id)
        .where(WebhookEvent.organization_id.is_(None))
        .limit(limit_bindparam())
        .correlate(None)
    )
    await run_batched_update(
        update(WebhookEvent)
        .where(
            WebhookEvent.id.in_(batch),
            WebhookEvent.organization_id.is_(None),
            WebhookEvent.webhook_endpoint_id == WebhookEndpoint.id,
            WebhookEndpoint.organization_id.is_not(None),
        )
        .values(
            organization_id=WebhookEndpoint.organization_id,
            modified_at=WebhookEvent.modified_at,
        )
        .execution_options(synchronize_session=False),
        batch_size=batch_size,
        sleep_seconds=sleep_seconds,
    )


if __name__ == "__main__":
    configure_script_logging()
    cli()
