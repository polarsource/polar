import typer
from sqlalchemy import ColumnElement, Select, Update, func, literal, select, update
from sqlalchemy.dialects.postgresql import JSONB

from polar.kit.db.postgres import create_async_sessionmaker
from polar.models import Dispute, Order, Organization
from polar.models.dispute import EVIDENCE_REVIEW_MARGIN, DisputeStatus
from polar.postgres import create_async_engine
from scripts.helper import (
    configure_script_logging,
    limit_bindparam,
    run_batched_update,
    typer_async,
)

cli = typer.Typer()

configure_script_logging()

FLAG = "disputes_enabled"
UNCHANGED_MODIFIED_AT = Organization.modified_at


def disabled() -> ColumnElement[bool]:
    return Organization.feature_settings[FLAG].as_boolean().is_not(True)


def past_due_once_enabled_statement() -> Select[Dispute]:
    return (
        select(Dispute)
        .join(Order, Dispute.order_id == Order.id)
        .join(Organization, Order.organization_id == Organization.id)
        .where(
            disabled(),
            Dispute.status == DisputeStatus.needs_response,
            Dispute.evidence_due_by < func.now() + EVIDENCE_REVIEW_MARGIN,
        )
        .order_by(Dispute.evidence_due_by)
    )


def ready_statement() -> Select[Organization]:
    held_back = (
        past_due_once_enabled_statement()
        .with_only_columns(Order.organization_id)
        .order_by(None)
    )
    return select(Organization).where(disabled(), Organization.id.not_in(held_back))


def enable_statement() -> Update:
    return (
        update(Organization)
        .values(
            feature_settings=Organization.feature_settings.op("||", return_type=JSONB)(
                func.jsonb_build_object(FLAG, literal(True))
            ),
            modified_at=UNCHANGED_MODIFIED_AT,
        )
        .where(
            Organization.id.in_(
                ready_statement()
                .with_only_columns(Organization.id)
                .limit(limit_bindparam())
            )
        )
    )


@cli.command()
@typer_async
async def enable_disputes_flag(
    execute: bool = typer.Option(
        False, help="Enable the flag. Without it, only report what would change."
    ),
    limit: int | None = typer.Option(
        None, help="Enable at most this many organizations. Default: all of them."
    ),
) -> None:
    engine = create_async_engine("script")
    sessionmaker = create_async_sessionmaker(engine)
    try:
        async with sessionmaker() as session:
            ready = await session.scalar(
                ready_statement().with_only_columns(func.count(Organization.id))
            )
            held_back = (await session.scalars(past_due_once_enabled_statement())).all()
            typer.echo(f"Organizations ready to enable: {ready}")
            typer.echo(
                f"Disputes past their merchant deadline once enabled: {len(held_back)}"
                " (their organizations are held back)"
            )
            for dispute in held_back:
                typer.echo(f"  {dispute.id}  due {dispute.evidence_due_by}")

            if execute and limit is not None:
                await session.execute(enable_statement(), {"limit": limit})
                await session.commit()
    finally:
        await engine.dispose()

    if execute and limit is None:
        await run_batched_update(enable_statement())


if __name__ == "__main__":
    cli()
