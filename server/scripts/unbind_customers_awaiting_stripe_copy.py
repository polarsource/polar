"""
Unbind migrated customers from a Stripe customer that isn't copied yet.

The importer used to set each imported customer's `stripe_customer_id` to the
merchant's Stripe customer at catalog import, but Stripe only creates that
customer on our account when the card copy lands. Until then every Stripe call
for the customer fails, starting with checkout. The importer no longer does
this: customers move onto their copied Stripe customer when the payment method
mapping is imported, or once their cards are found when no mapping comes. This
clears the early binding on migrations whose copy hasn't completed, including
those that haven't started their card transfer, so they follow the same path.

A customer with a saved card or an active subscription keeps its Stripe
customer: those only exist once Stripe accepted it, and they are reported.

Usage:
    cd server

    # Dry-run (default) — list what would be unbound:
    uv run python -m scripts.unbind_customers_awaiting_stripe_copy

    # Unbind:
    uv run python -m scripts.unbind_customers_awaiting_stripe_copy --execute
"""

from dataclasses import dataclass, field
from uuid import UUID

import typer
from rich.console import Console

from polar.customer.repository import CustomerRepository
from polar.kit.db.postgres import AsyncSession, create_async_sessionmaker
from polar.merchant_migration.repository import (
    MerchantMigrationRecordRepository,
    MerchantMigrationRepository,
)
from polar.models import Customer
from polar.postgres import create_async_engine
from scripts.helper import configure_script_console_logging, typer_async

cli = typer.Typer()
console = Console()

configure_script_console_logging()


@dataclass
class MigrationUnbinding:
    migration_id: UUID
    unbind: list[Customer] = field(default_factory=list)
    charged: list[Customer] = field(default_factory=list)


async def find_customers_bound_before_copy(
    session: AsyncSession,
) -> list[MigrationUnbinding]:
    migrations = await MerchantMigrationRepository.from_session(
        session
    ).list_open_before_stripe_copy()
    record_repository = MerchantMigrationRecordRepository.from_session(session)
    customer_repository = CustomerRepository.from_session(session)
    unbindings: list[MigrationUnbinding] = []
    for migration in migrations:
        copied_ids = await record_repository.get_imported_customer_copied_stripe_ids(
            migration.id
        )
        customers = (
            await customer_repository.get_all_by_organization_and_ids_or_external_ids(
                migration.organization_id, copied_ids.keys(), []
            )
        )
        bound = [
            customer
            for customer in customers
            if customer.stripe_customer_id == copied_ids[customer.id]
        ]
        if not bound:
            continue
        charged_ids = await customer_repository.get_stripe_customer_charged_ids(
            [customer.id for customer in bound]
        )
        unbinding = MigrationUnbinding(migration.id)
        for customer in bound:
            if customer.id in charged_ids:
                unbinding.charged.append(customer)
            else:
                unbinding.unbind.append(customer)
        unbindings.append(unbinding)
    return unbindings


async def unbind(session: AsyncSession, customers: list[Customer]) -> None:
    repository = CustomerRepository.from_session(session)
    for customer in customers:
        await repository.update(customer, update_dict={"stripe_customer_id": None})


@cli.command()
@typer_async
async def unbind_customers_awaiting_stripe_copy(
    execute: bool = typer.Option(False, "--execute", help="Apply the changes"),
) -> None:
    engine = create_async_engine("script")
    sessionmaker = create_async_sessionmaker(engine)
    try:
        async with sessionmaker() as session:
            unbindings = await find_customers_bound_before_copy(session)
            for unbinding in unbindings:
                console.print(
                    f"Migration {unbinding.migration_id}: "
                    f"{len(unbinding.unbind)} to unbind, "
                    f"{len(unbinding.charged)} kept (charged)"
                )
                for customer in unbinding.charged:
                    console.print(f"  kept {customer.id}")
                if execute:
                    await unbind(session, unbinding.unbind)
                    await session.commit()
            if not execute:
                console.print("Dry run: pass --execute to unbind")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    cli()
