import typer
from sqlalchemy import select

from polar.kit.db.postgres import create_async_sessionmaker
from polar.merchant_migration.adapters import LemonSqueezyAdapter
from polar.merchant_migration.repository import MerchantMigrationRecordRepository
from polar.merchant_migration.service import merchant_migration as service
from polar.models import MerchantMigration, Organization
from polar.models.merchant_migration import (
    MERCHANT_MIGRATION_FINISHED_STEPS,
    MerchantMigrationSourcePlatform,
    MerchantMigrationStep,
)
from polar.postgres import create_async_engine

from .helper import configure_script_logging, typer_async

cli = typer.Typer()

configure_script_logging()


@cli.command()
@typer_async
async def stage_merchant_migration_benefits(
    dry_run: bool = typer.Option(True, help="Read the benefits without staging them"),
) -> None:
    """Stage the benefits of Lemon Squeezy migrations whose precheck ran before
    precheck read them, so their benefits page has something to show."""
    engine = create_async_engine("script")
    sessionmaker = create_async_sessionmaker(engine)
    statement = (
        select(MerchantMigration.id)
        .where(
            MerchantMigration.deleted_at.is_(None),
            MerchantMigration.source_platform
            == MerchantMigrationSourcePlatform.lemon_squeezy,
            MerchantMigration.step.not_in(
                (MerchantMigrationStep.source_setup, *MERCHANT_MIGRATION_FINISHED_STEPS)
            ),
        )
        .order_by(MerchantMigration.created_at)
    )

    try:
        async with sessionmaker() as session:
            migration_ids = (await session.scalars(statement)).all()
        for migration_id in migration_ids:
            async with sessionmaker() as session:
                migration = await session.get_one(MerchantMigration, migration_id)
                organization = await session.get_one(
                    Organization, migration.organization_id
                )
                if not migration.source_credentials.get("api_key_encrypted"):
                    typer.echo(f"{migration_id}: no key, skipped")
                    continue
                try:
                    adapter = await service._build_adapter(migration)
                    assert isinstance(adapter, LemonSqueezyAdapter)
                    benefits = await adapter.list_benefits()
                except Exception as error:
                    typer.echo(f"{migration_id}: failed to read, {error!r}")
                    continue
                typer.echo(f"{migration_id}: {len(benefits)} benefits")
                if dry_run:
                    continue
                repository = MerchantMigrationRecordRepository.from_session(session)
                for benefit in benefits:
                    await repository.upsert(migration, organization, benefit)
                await session.commit()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    cli()
