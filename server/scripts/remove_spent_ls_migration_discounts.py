"""
Remove used-up discounts from subscriptions moved from Lemon Squeezy.

A Lemon Squeezy `once` discount only covers the first payment. Before the
importer was fixed, cutover carried it over and set it to apply again on the
first Polar renewal.

This removes the discount from each live subscription a Lemon Squeezy migration
moved, when all of these hold:
- it's the `once` discount the migration imported for that subscription, and
- it's still set to start on the next renewal, as cutover left it.

Discounts a merchant added or changed on Polar don't match, and trialing
subscriptions are left alone: their first payment hasn't happened yet.

No webhook or event is emitted.

Usage:
    cd server

    # Dry-run (default): list what would change
    uv run python -m scripts.remove_spent_ls_migration_discounts

    # Apply, refusing if the number of subscriptions isn't the one reviewed
    uv run python -m scripts.remove_spent_ls_migration_discounts --execute --expected <N>

    # Only some organizations, or leave out some subscriptions
    uv run python -m scripts.remove_spent_ls_migration_discounts --organization <organization_id>
    uv run python -m scripts.remove_spent_ls_migration_discounts --skip <subscription_id>
"""

from collections.abc import Sequence
from uuid import UUID

import typer
from rich.console import Console
from rich.table import Table
from sqlalchemy import Select, and_, select
from sqlalchemy.orm import aliased

from polar.kit.db.postgres import AsyncSession, create_async_sessionmaker
from polar.kit.utils import utc_now
from polar.models import (
    Discount,
    MerchantMigration,
    MerchantMigrationRecord,
    Subscription,
)
from polar.models.discount import DiscountDuration
from polar.models.merchant_migration import MerchantMigrationSourcePlatform
from polar.models.merchant_migration_record import (
    MerchantMigrationCutoverStatus,
    MerchantMigrationRecordType,
)
from polar.models.subscription import SubscriptionStatus
from polar.postgres import create_async_engine
from scripts.helper import configure_script_console_logging, typer_async

cli = typer.Typer()
console = Console()

configure_script_console_logging()


def spent_discounts_statement(
    *, organization_ids: Sequence[UUID] = (), skip: Sequence[UUID] = ()
) -> Select[Subscription]:
    subscription_record = aliased(MerchantMigrationRecord)
    discount_record = aliased(MerchantMigrationRecord)
    statement = (
        select(Subscription)
        .join(Discount, Discount.id == Subscription.discount_id)
        .where(
            select(subscription_record.id)
            .join(
                MerchantMigration,
                MerchantMigration.id == subscription_record.merchant_migration_id,
            )
            .join(
                discount_record,
                and_(
                    discount_record.organization_id
                    == subscription_record.organization_id,
                    discount_record.type == MerchantMigrationRecordType.discount,
                    discount_record.target_id == Subscription.discount_id,
                    discount_record.deleted_at.is_(None),
                    subscription_record.canonical["discount_source_ids"].has_key(
                        discount_record.source_id
                    ),
                ),
            )
            .where(
                subscription_record.type == MerchantMigrationRecordType.subscription,
                subscription_record.target_id == Subscription.id,
                subscription_record.cutover_status
                == MerchantMigrationCutoverStatus.moved,
                subscription_record.deleted_at.is_(None),
                MerchantMigration.source_platform
                == MerchantMigrationSourcePlatform.lemon_squeezy,
            )
            .exists(),
            Discount.duration == DiscountDuration.once,
            Subscription.discount_applied_at == Subscription.current_period_end,
            Subscription.current_period_end > utc_now(),
            Subscription.deleted_at.is_(None),
            Subscription.ended_at.is_(None),
            Subscription.status.in_(
                [SubscriptionStatus.active, SubscriptionStatus.past_due]
            ),
        )
        .order_by(Subscription.current_period_end, Subscription.id)
    )
    if organization_ids:
        statement = statement.where(Subscription.organization_id.in_(organization_ids))
    if skip:
        statement = statement.where(Subscription.id.not_in(skip))
    return statement


async def find_subscriptions(
    session: AsyncSession,
    *,
    organization_ids: Sequence[UUID] = (),
    skip: Sequence[UUID] = (),
    lock: bool = False,
) -> Sequence[Subscription]:
    statement = spent_discounts_statement(organization_ids=organization_ids, skip=skip)
    if lock:
        statement = statement.with_for_update(of=Subscription)
    result = await session.execute(statement)
    return result.scalars().unique().all()


def _print(subscriptions: Sequence[Subscription]) -> None:
    table = Table(
        "Subscription", "Organization", "Discount", "Next renewal", "Cancels then"
    )
    for subscription in subscriptions:
        assert subscription.discount is not None
        table.add_row(
            str(subscription.id),
            str(subscription.organization_id),
            subscription.discount.name,
            subscription.current_period_end.isoformat(),
            "yes" if subscription.cancel_at_period_end else "no",
        )
    console.print(table)


@cli.command()
@typer_async
async def remove(
    execute: bool = typer.Option(
        False, help="Actually update the subscriptions (default: dry-run)"
    ),
    expected: int | None = typer.Option(
        None, help="Required with --execute: how many the dry run said would change"
    ),
    organization: list[UUID] = typer.Option(
        [], help="Only this organization; repeat for several"
    ),
    skip: list[UUID] = typer.Option(
        [], help="Subscription to leave alone; repeat for several"
    ),
) -> None:
    engine = create_async_engine("script")
    sessionmaker = create_async_sessionmaker(engine)

    try:
        async with sessionmaker() as session:
            subscriptions = await find_subscriptions(
                session, organization_ids=organization, skip=skip, lock=execute
            )
            _print(subscriptions)
            console.print(
                f"[bold]{len(subscriptions)}[/bold] subscription(s) to update."
            )

            if not execute:
                console.print("[yellow]Dry-run — use --execute to apply.")
                return

            if expected is None or len(subscriptions) != expected:
                console.print(
                    f"[red]Expected {expected}, found {len(subscriptions)}. "
                    "Nothing changed."
                )
                raise typer.Exit(1)

            for subscription in subscriptions:
                subscription.discount = None
            await session.commit()
            console.print(
                f"[green]Removed the discount from {len(subscriptions)} "
                "subscription(s)."
            )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    cli()
