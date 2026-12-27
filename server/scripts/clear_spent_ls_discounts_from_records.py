"""
Clear used-up discounts from subscriptions already read from Lemon Squeezy.

A Lemon Squeezy `once` discount only covers the first payment. The importer now
drops it, but subscriptions it read before that still list it, so the migration
page shows a discounted price for the next renewal.

This removes the `once` discounts from those migration records, whether or not
the subscription was switched. It only changes the records, never a
subscription on Polar. Records whose trial is still running are left alone:
their first payment hasn't happened yet.

Usage:
    cd server

    # Dry-run (default): list what would change
    uv run python -m scripts.clear_spent_ls_discounts_from_records

    # Apply, refusing if the number of records isn't the one reviewed
    uv run python -m scripts.clear_spent_ls_discounts_from_records --execute --expected <N>
"""

from collections import defaultdict
from collections.abc import Sequence
from typing import Any
from uuid import UUID

import typer
from sqlalchemy import select

from polar.kit.db.postgres import AsyncSession, create_async_sessionmaker
from polar.kit.utils import utc_now
from polar.merchant_migration.canonical import (
    CanonicalDiscountDuration,
    parse_datetime,
)
from polar.models import MerchantMigration, MerchantMigrationRecord
from polar.models.merchant_migration import MerchantMigrationSourcePlatform
from polar.models.merchant_migration_record import MerchantMigrationRecordType
from polar.postgres import create_async_engine
from scripts.helper import configure_script_console_logging, typer_async

cli = typer.Typer()

configure_script_console_logging()


async def find_records(
    session: AsyncSession, *, lock: bool = False
) -> list[tuple[MerchantMigrationRecord, set[str]]]:
    """The subscription records to change, each with its used-up discounts."""
    once_discounts: defaultdict[UUID, set[str]] = defaultdict(set)
    for organization_id, source_id in await session.execute(
        select(
            MerchantMigrationRecord.organization_id, MerchantMigrationRecord.source_id
        )
        .join(MerchantMigrationRecord.merchant_migration)
        .where(
            MerchantMigration.source_platform
            == MerchantMigrationSourcePlatform.lemon_squeezy,
            MerchantMigrationRecord.type == MerchantMigrationRecordType.discount,
            MerchantMigrationRecord.canonical["duration"].astext
            == CanonicalDiscountDuration.once,
            MerchantMigrationRecord.deleted_at.is_(None),
        )
    ):
        once_discounts[organization_id].add(source_id)

    statement = (
        select(MerchantMigrationRecord)
        .join(MerchantMigrationRecord.merchant_migration)
        .where(
            MerchantMigration.source_platform
            == MerchantMigrationSourcePlatform.lemon_squeezy,
            MerchantMigrationRecord.type == MerchantMigrationRecordType.subscription,
            MerchantMigrationRecord.organization_id.in_(once_discounts),
            MerchantMigrationRecord.canonical["has_discount"].astext == "true",
            MerchantMigrationRecord.deleted_at.is_(None),
        )
        .order_by(MerchantMigrationRecord.organization_id, MerchantMigrationRecord.id)
    )
    if lock:
        statement = statement.with_for_update(of=MerchantMigrationRecord)

    now = utc_now()
    found: list[tuple[MerchantMigrationRecord, set[str]]] = []
    for record in (await session.execute(statement)).scalars():
        trial_end = parse_datetime(record.canonical.get("trial_end"))
        if trial_end is not None and trial_end > now:
            continue
        spent = once_discounts[record.organization_id].intersection(
            record.canonical.get("discount_source_ids") or []
        )
        if spent:
            found.append((record, spent))
    return found


def without_discounts(canonical: dict[str, Any], spent: set[str]) -> dict[str, Any]:
    kept = [
        source_id
        for source_id in canonical["discount_source_ids"]
        if source_id not in spent
    ]
    starts = {
        source_id: start
        for source_id, start in (canonical.get("discount_starts") or {}).items()
        if source_id not in spent
    }
    return {
        **canonical,
        "has_discount": bool(kept),
        "discount_source_ids": kept,
        "discount_starts": starts,
        "discount_started_at": starts.get(kept[0]) if kept else None,
    }


def _print(records: Sequence[tuple[MerchantMigrationRecord, set[str]]]) -> None:
    # One plain line each: these are the only record of what was cleared.
    for record, spent in records:
        typer.echo(
            f"record={record.id} "
            f"organization={record.organization_id} "
            f"source_subscription={record.source_id} "
            f"discounts={','.join(sorted(spent))} "
            f"started_at={record.canonical.get('discount_started_at')} "
            f"switch={record.cutover_status or 'not started'}"
        )


@cli.command()
@typer_async
async def clear(
    execute: bool = typer.Option(
        False, help="Actually update the records (default: dry-run)"
    ),
    expected: int | None = typer.Option(
        None, help="Required with --execute: how many the dry run said would change"
    ),
) -> None:
    engine = create_async_engine("script")
    sessionmaker = create_async_sessionmaker(engine)

    try:
        async with sessionmaker() as session:
            records = await find_records(session, lock=execute)
            _print(records)
            typer.echo(f"{len(records)} record(s) to update.")

            if not execute:
                typer.echo("Dry-run, use --execute to apply.")
                return

            if expected is None or len(records) != expected:
                typer.echo(
                    f"Expected {expected}, found {len(records)}. Nothing changed."
                )
                raise typer.Exit(1)

            for record, spent in records:
                record.canonical = without_discounts(record.canonical, spent)
            await session.commit()
            typer.echo(f"Cleared used-up discounts from {len(records)} record(s).")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    cli()
