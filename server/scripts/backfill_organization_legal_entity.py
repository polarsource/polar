import typer
from sqlalchemy import (
    ColumnElement,
    Select,
    Update,
    case,
    func,
    literal,
    select,
    type_coerce,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB

from polar.kit.db.postgres import create_async_sessionmaker
from polar.models import Organization, PayoutAccount
from polar.postgres import create_async_engine
from scripts.helper import (
    configure_script_logging,
    limit_bindparam,
    run_batched_update,
    typer_async,
)

cli = typer.Typer()

configure_script_logging()

COMPANY_BUSINESS_TYPES = ("company", "non_profit", "government_entity")
UNCHANGED_MODIFIED_AT = Organization.modified_at


def business_type() -> ColumnElement[str]:
    return PayoutAccount.data["business_type"].astext


def missing_statement() -> Select[Organization]:
    return (
        select(Organization)
        .join(PayoutAccount, Organization.payout_account_id == PayoutAccount.id)
        .where(
            func.coalesce(func.jsonb_typeof(Organization.legal_entity), "null")
            == "null",
            business_type().in_(("individual", *COMPANY_BUSINESS_TYPES)),
        )
    )


def legal_entity() -> ColumnElement[JSONB]:
    registered_name = func.coalesce(
        func.nullif(PayoutAccount.data["company"]["name"].astext, ""),
        Organization.name,
    )
    return case(
        (
            business_type() == "individual",
            type_coerce({"type": "individual"}, JSONB),
        ),
        else_=func.jsonb_build_object(
            literal("type"),
            literal("company"),
            literal("registered_name"),
            registered_name,
        ),
    )


def backfill_statement() -> Update:
    return (
        update(Organization)
        .values(legal_entity=legal_entity(), modified_at=UNCHANGED_MODIFIED_AT)
        .where(
            Organization.payout_account_id == PayoutAccount.id,
            Organization.id.in_(
                missing_statement()
                .with_only_columns(Organization.id)
                .order_by(Organization.id)
                .limit(limit_bindparam())
            ),
        )
    )


@cli.command()
@typer_async
async def backfill_organization_legal_entity(
    execute: bool = typer.Option(
        False, help="Write the legal entities. Without it, only report the count."
    ),
) -> None:
    engine = create_async_engine("script")
    sessionmaker = create_async_sessionmaker(engine)
    try:
        async with sessionmaker() as session:
            missing = await session.scalar(
                missing_statement().with_only_columns(func.count(Organization.id))
            )
            typer.echo(f"Organizations to backfill: {missing}")
    finally:
        await engine.dispose()

    if execute:
        await run_batched_update(backfill_statement())


if __name__ == "__main__":
    cli()
