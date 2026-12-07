import typer
from sqlalchemy import select

from polar.benefit.repository import BenefitRepository
from polar.kit.db.postgres import create_async_sessionmaker
from polar.merchant_migration.benefits import benefit_external_id
from polar.merchant_migration.repository import MerchantMigrationRecordRepository
from polar.merchant_migration.service import SourceNotConnected
from polar.merchant_migration.service import merchant_migration as service
from polar.models import MerchantMigration, Organization
from polar.models.merchant_migration import (
    MERCHANT_MIGRATION_FINISHED_STEPS,
    MerchantMigrationSourcePlatform,
    MerchantMigrationStep,
)
from polar.models.merchant_migration_record import MerchantMigrationRecordStatus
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
    precheck read them. A benefit an earlier set-up run created is linked, so it
    reads as imported."""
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

    unstaged: list[str] = []
    try:
        async with sessionmaker() as session:
            migration_ids = (await session.scalars(statement)).all()
        for migration_id in migration_ids:
            async with sessionmaker() as session:
                migration = await session.get_one(MerchantMigration, migration_id)
                organization = await session.get_one(
                    Organization, migration.organization_id
                )
                try:
                    adapter = await service._benefits_adapter(migration)
                    try:
                        sources = await adapter.list_benefits()
                    finally:
                        await adapter.aclose()
                except SourceNotConnected:
                    typer.echo(f"{migration_id}: no key, skipped")
                    unstaged.append(str(migration_id))
                    continue
                except Exception as error:
                    typer.echo(f"{migration_id}: failed to read, {error!r}")
                    unstaged.append(str(migration_id))
                    continue

                try:
                    record_repository = MerchantMigrationRecordRepository.from_session(
                        session
                    )
                    get_benefit = BenefitRepository.from_session(
                        session
                    ).get_by_external_id_and_organization
                    linked = 0
                    for source in sources:
                        benefit = await get_benefit(
                            benefit_external_id(source), organization.id
                        )
                        if benefit is not None:
                            linked += 1
                        if dry_run:
                            continue
                        record = await record_repository.upsert(
                            migration, organization, source
                        )
                        if (
                            benefit is not None
                            and record.status == MerchantMigrationRecordStatus.pending
                        ):
                            await record_repository.update(
                                record,
                                update_dict={
                                    "status": MerchantMigrationRecordStatus.imported,
                                    "target_id": benefit.id,
                                },
                            )
                    if not dry_run:
                        await session.commit()
                except Exception as error:
                    await session.rollback()
                    typer.echo(f"{migration_id}: failed to stage, {error!r}")
                    unstaged.append(str(migration_id))
                    continue
                typer.echo(
                    f"{migration_id}: {len(sources)} benefits, {linked} already created"
                )
    finally:
        await engine.dispose()

    if unstaged:
        typer.echo(f"Not staged: {', '.join(unstaged)}")
        raise typer.Exit(1)


if __name__ == "__main__":
    cli()
