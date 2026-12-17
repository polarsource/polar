"""
Realign the billing anchor of subscriptions moved from Lemon Squeezy.

Lemon Squeezy can report a `billing_anchor` that disagrees with the date it
actually renews a subscription on: after a trial it keeps the signup day, and
some subscriptions renew the day before their anchor. Before the importer was
fixed, cutover stored that anchor on the Polar subscription, so every renewal
after the next one drifts to the wrong day. Some also got a period start in
the future.

For each live subscription a Lemon Squeezy migration created whose anchor
disagrees with its period end, the anchor becomes the period end's day, which
is when Lemon Squeezy said it renews. A period start in the future moves back
one interval from the period end. The period end itself never changes, so the
next renewal still happens at the same moment. Subscriptions that cancel at
period end are left alone unless their start is in the future: they never
renew.

No webhook or event is emitted.

Usage:
    cd server

    # Dry-run (default): list what would change
    uv run python -m scripts.fix_ls_migration_anchor_day

    # Apply, refusing if the number of subscriptions isn't the one reviewed
    uv run python -m scripts.fix_ls_migration_anchor_day --execute --expected 34

    # Leave out subscriptions whose anchor is known to be right
    uv run python -m scripts.fix_ls_migration_anchor_day --skip <subscription_id>
"""

import calendar
import dataclasses
from datetime import datetime
from uuid import UUID

import typer
from rich.console import Console
from rich.table import Table
from sqlalchemy import Select, and_, select

from polar.enums import RecurringInterval
from polar.kit.db.postgres import AsyncSession, create_async_sessionmaker
from polar.kit.utils import utc_now
from polar.models import MerchantMigration, MerchantMigrationRecord, Subscription
from polar.models.merchant_migration import MerchantMigrationSourcePlatform
from polar.models.merchant_migration_record import MerchantMigrationRecordType
from polar.models.subscription import SubscriptionStatus
from polar.postgres import create_async_engine
from scripts.helper import configure_script_console_logging, typer_async

cli = typer.Typer()
console = Console()

configure_script_console_logging()


@dataclasses.dataclass(frozen=True)
class Repair:
    subscription_id: UUID
    old_anchor_day: int
    anchor_day: int
    old_current_period_start: datetime
    current_period_start: datetime
    current_period_end: datetime


def migrated_subscriptions_statement() -> Select[Subscription]:
    return (
        select(Subscription)
        .join(
            MerchantMigrationRecord,
            and_(
                MerchantMigrationRecord.target_id == Subscription.id,
                MerchantMigrationRecord.type
                == MerchantMigrationRecordType.subscription,
                MerchantMigrationRecord.deleted_at.is_(None),
            ),
        )
        .join(
            MerchantMigration,
            and_(
                MerchantMigration.id == MerchantMigrationRecord.merchant_migration_id,
                MerchantMigration.source_platform
                == MerchantMigrationSourcePlatform.lemon_squeezy,
            ),
        )
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.ended_at.is_(None),
            Subscription.status.in_(
                [
                    SubscriptionStatus.active,
                    SubscriptionStatus.trialing,
                    SubscriptionStatus.past_due,
                ]
            ),
            Subscription.recurring_interval.in_(
                [RecurringInterval.month, RecurringInterval.year]
            ),
        )
        .order_by(Subscription.current_period_end, Subscription.id)
    )


def plan_repair(subscription: Subscription, now: datetime) -> Repair | None:
    end = subscription.current_period_end
    _, last_day = calendar.monthrange(end.year, end.month)
    if end.day == min(subscription.anchor_day, last_day):
        return None
    start_in_future = subscription.current_period_start > now
    if subscription.cancel_at_period_end and not start_in_future:
        return None
    current_period_start = (
        subscription.recurring_interval.get_next_period(
            end, end.day, -subscription.recurring_interval_count
        )
        if start_in_future
        else subscription.current_period_start
    )
    return Repair(
        subscription_id=subscription.id,
        old_anchor_day=subscription.anchor_day,
        anchor_day=end.day,
        old_current_period_start=subscription.current_period_start,
        current_period_start=current_period_start,
        current_period_end=end,
    )


async def plan_repairs(
    session: AsyncSession, *, skip: set[UUID], lock: bool
) -> list[tuple[Subscription, Repair]]:
    statement = migrated_subscriptions_statement()
    if lock:
        statement = statement.with_for_update(of=Subscription)
    result = await session.execute(statement)
    now = utc_now()
    planned: list[tuple[Subscription, Repair]] = []
    for subscription in result.scalars().unique():
        if subscription.id in skip:
            continue
        repair = plan_repair(subscription, now)
        if repair is not None:
            planned.append((subscription, repair))
    return planned


def apply_repair(subscription: Subscription, repair: Repair) -> None:
    if subscription.current_meter_period_start == subscription.current_period_start:
        subscription.current_meter_period_start = repair.current_period_start
    subscription.anchor_day = repair.anchor_day
    subscription.current_period_start = repair.current_period_start


def _print(repairs: list[Repair]) -> None:
    table = Table("Subscription", "Anchor", "Period start", "Period end")
    for repair in repairs:
        table.add_row(
            str(repair.subscription_id),
            f"{repair.old_anchor_day} → {repair.anchor_day}",
            f"{repair.old_current_period_start.isoformat()} → "
            f"{repair.current_period_start.isoformat()}",
            repair.current_period_end.isoformat(),
        )
    console.print(table)


@cli.command()
@typer_async
async def fix(
    execute: bool = typer.Option(
        False, help="Actually update the subscriptions (default: dry-run)"
    ),
    expected: int | None = typer.Option(
        None, help="Refuse to execute unless exactly this many would change"
    ),
    skip: list[UUID] = typer.Option(
        [], help="Subscription to leave alone; repeat for several"
    ),
) -> None:
    engine = create_async_engine("script")
    sessionmaker = create_async_sessionmaker(engine)

    try:
        async with sessionmaker() as session:
            planned = await plan_repairs(session, skip=set(skip), lock=execute)
            repairs = [repair for _, repair in planned]
            _print(repairs)
            console.print(f"[bold]{len(repairs)}[/bold] subscription(s) to realign.")

            if not execute:
                console.print("[yellow]Dry-run — use --execute to apply.")
                return

            if expected is not None and len(repairs) != expected:
                console.print(
                    f"[red]Expected {expected}, found {len(repairs)}. Nothing changed."
                )
                raise typer.Exit(1)

            for subscription, repair in planned:
                apply_repair(subscription, repair)
            await session.flush()

            remaining = await plan_repairs(session, skip=set(skip), lock=False)
            if remaining:
                await session.rollback()
                console.print(
                    f"[red]{len(remaining)} subscription(s) still off after the "
                    "update. Rolled back."
                )
                raise typer.Exit(1)

            await session.commit()
            console.print(f"[green]Realigned {len(repairs)} subscription(s).")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    cli()
