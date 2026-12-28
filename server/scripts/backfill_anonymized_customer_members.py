"""
Anonymize the members of customers that were deleted and anonymized before
anonymization covered member records.

Irreversible.

Usage:
    cd server

    # Dry-run (default): report how many members would be anonymized
    uv run python -m scripts.backfill_anonymized_customer_members

    # Anonymize them, in batches
    uv run python -m scripts.backfill_anonymized_customer_members --execute
"""

import asyncio

import typer
from sqlalchemy import Select, or_, select

from polar.kit.anonymization import ANONYMIZED_EMAIL_DOMAIN
from polar.kit.db.postgres import AsyncSession, create_async_sessionmaker
from polar.member.repository import MemberRepository
from polar.models import Customer, Member
from polar.postgres import create_async_engine
from scripts.helper import configure_script_logging, typer_async

cli = typer.Typer()

configure_script_logging()


def get_pending_statement() -> Select[Member]:
    return (
        select(Member)
        .join(Customer, Customer.id == Member.customer_id)
        .where(
            Customer.is_deleted,
            or_(
                Customer.user_metadata.has_key("__anonymized_at"),
                Customer.email.endswith(f"@{ANONYMIZED_EMAIL_DOMAIN}"),
            ),
            ~Member.email.endswith(f"@{ANONYMIZED_EMAIL_DOMAIN}"),
        )
    )


async def count_pending(session: AsyncSession) -> int:
    return await MemberRepository.from_session(session).count(get_pending_statement())


async def anonymize_batch(session: AsyncSession, *, batch_size: int) -> int:
    repository = MemberRepository.from_session(session)
    members = await repository.get_all(
        get_pending_statement()
        .order_by(Member.id)
        .limit(batch_size)
        .with_for_update(of=Member)
    )
    for member in members:
        await repository.anonymize(member)
    await session.flush()
    return len(members)


@cli.command()
@typer_async
async def backfill(
    batch_size: int = typer.Option(
        1000, min=1, help="Number of members to anonymize per batch"
    ),
    sleep_seconds: float = typer.Option(0.1, help="Seconds to sleep between batches"),
    execute: bool = typer.Option(False, "--execute", help="Apply the changes"),
) -> None:
    engine = create_async_engine("script")
    sessionmaker = create_async_sessionmaker(engine)
    anonymized = 0

    try:
        async with sessionmaker() as session:
            pending = await count_pending(session)

        if not execute:
            typer.echo(f"Dry run: {pending} member(s) would be anonymized")
            return

        while True:
            async with sessionmaker() as session:
                batch = await anonymize_batch(session, batch_size=batch_size)
                await session.commit()
            if batch == 0:
                break
            anonymized += batch
            typer.echo(f"  {anonymized}/{pending} anonymized")
            await asyncio.sleep(sleep_seconds)
    finally:
        await engine.dispose()

    typer.echo(f"Done: {anonymized} member(s) anonymized")


if __name__ == "__main__":
    cli()
