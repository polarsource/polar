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
A migration finished without a copy never gets that customer, so its
customers are unbound too and checkout gives them a new one. A customer whose
Stripe customer is on our account keeps it: the copy can land without its step
being marked done.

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

import dramatiq
import stripe as stripe_lib
import typer
from rich.console import Console

from polar import tasks  # noqa: F401
from polar.customer.repository import CustomerRepository
from polar.kit.db.postgres import AsyncSession, create_async_sessionmaker
from polar.merchant_migration.pan_transfer import stripe_mapping_applied
from polar.merchant_migration.repository import (
    MerchantMigrationRecordRepository,
    MerchantMigrationRepository,
)
from polar.models import Customer, MerchantMigration
from polar.postgres import create_async_engine
from polar.redis import create_redis
from polar.worker import JobQueueManager
from scripts.helper import configure_script_console_logging, typer_async

cli = typer.Typer()
console = Console()

configure_script_console_logging()


@dataclass
class MigrationUnbinding:
    migration_id: UUID
    unbind: list[Customer] = field(default_factory=list)
    charged: list[Customer] = field(default_factory=list)
    on_stripe: list[Customer] = field(default_factory=list)


async def stripe_customer_exists(stripe_customer_id: str) -> bool:
    try:
        stripe_customer = await stripe_lib.Customer.retrieve_async(stripe_customer_id)
    except stripe_lib.InvalidRequestError as e:
        if e.code == "resource_missing":
            return False
        raise
    return not getattr(stripe_customer, "deleted", False)


async def unbind_migration_customers(
    session: AsyncSession, migration: MerchantMigration, *, execute: bool
) -> MigrationUnbinding | None:
    record_repository = MerchantMigrationRecordRepository.from_session(session)
    customer_repository = CustomerRepository.from_session(session)
    copied_ids = await record_repository.get_imported_customer_copied_stripe_ids(
        migration.id
    )

    async def get_bound() -> list[Customer]:
        customers = await customer_repository.get_all_by_organization_and_ids(
            migration.organization_id, copied_ids.keys()
        )
        return [
            customer
            for customer in customers
            if customer.stripe_customer_id == copied_ids[customer.id]
        ]

    # Checked before the lock: one Stripe call per customer.
    on_stripe_ids = {
        customer.id
        for customer in await get_bound()
        if await stripe_customer_exists(copied_ids[customer.id])
    }
    if execute:
        # A mapping import binds this migration's customers under this lock.
        await MerchantMigrationRepository.from_session(session).refresh_for_update(
            migration
        )
        if stripe_mapping_applied(
            migration.pan_transfer_method, migration.pan_transfer_steps
        ):
            return None
    bound = await get_bound()
    if not bound:
        return None
    charged_ids = await customer_repository.get_stripe_customer_charged_ids(
        [customer.id for customer in bound]
    )
    unbinding = MigrationUnbinding(migration.id)
    for customer in bound:
        if customer.id in charged_ids:
            unbinding.charged.append(customer)
        elif customer.id in on_stripe_ids:
            unbinding.on_stripe.append(customer)
        else:
            unbinding.unbind.append(customer)
    if execute:
        for customer in unbinding.unbind:
            await customer_repository.update(
                customer, update_dict={"stripe_customer_id": None}
            )
    return unbinding


@cli.command()
@typer_async
async def unbind_customers_awaiting_stripe_copy(
    execute: bool = typer.Option(False, "--execute", help="Apply the changes"),
) -> None:
    engine = create_async_engine("script")
    sessionmaker = create_async_sessionmaker(engine)
    redis = create_redis("script")
    broker = dramatiq.get_broker()
    try:
        async with sessionmaker() as session:
            async with JobQueueManager.open(broker, redis, session) as manager:
                migrations = await MerchantMigrationRepository.from_session(
                    session
                ).list_before_stripe_copy()
                for migration in migrations:
                    unbinding = await unbind_migration_customers(
                        session, migration, execute=execute
                    )
                    if execute:
                        await manager.flush_to_database(broker, session)
                        await session.commit()
                        await manager.flush(broker, redis, session)
                    if unbinding is None:
                        continue
                    console.print(
                        f"Migration {unbinding.migration_id}: "
                        f"{len(unbinding.unbind)} to unbind, "
                        f"{len(unbinding.charged)} kept (charged), "
                        f"{len(unbinding.on_stripe)} kept (on Stripe)"
                    )
                    for customer in unbinding.charged:
                        console.print(f"  kept {customer.id}")
                    for customer in unbinding.on_stripe:
                        console.print(f"  kept {customer.id} (on Stripe)")
                if not execute:
                    console.print("Dry run: pass --execute to unbind")
    finally:
        await redis.aclose()
        await engine.dispose()


if __name__ == "__main__":
    cli()
