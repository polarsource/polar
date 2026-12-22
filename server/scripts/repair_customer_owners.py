"""Restore explicitly identified owners of previously restored individual customers."""

from datetime import datetime
from typing import NamedTuple
from uuid import UUID

import typer

from polar.customer.repository import CustomerRepository
from polar.customer.service import customer as customer_service
from polar.kit.db.postgres import AsyncSession, create_async_sessionmaker
from polar.models import Customer, Member, MemberRole
from polar.models.customer import CustomerType
from polar.models.organization import OrganizationStatus
from polar.postgres import create_async_engine
from scripts.helper import configure_script_console_logging, typer_async

cli = typer.Typer()


class Target(NamedTuple):
    customer_id: UUID
    owner_id: UUID
    deleted_at: datetime

    @classmethod
    def parse(cls, value: str) -> "Target":
        try:
            customer_id, owner_id, deleted_at = value.split(",")
            target = cls(
                UUID(customer_id), UUID(owner_id), datetime.fromisoformat(deleted_at)
            )
        except ValueError as exc:
            raise typer.BadParameter(
                "Expected CUSTOMER_UUID,OWNER_UUID,DELETED_AT"
            ) from exc
        if target.deleted_at.tzinfo is None:
            raise typer.BadParameter("Include a timezone in DELETED_AT.")
        return target


async def repair(session: AsyncSession, targets: list[Target], *, execute: bool) -> int:
    if len({t.customer_id for t in targets}) != len(targets):
        raise typer.BadParameter("Specify each customer only once.")

    repository = CustomerRepository.from_session(session)
    repairs: list[tuple[Customer, Member]] = []
    for target in targets:
        customer = await repository.get_for_owner_repair(
            target.customer_id, for_update=execute
        )
        if (
            customer is None
            or customer.type != CustomerType.individual
            or customer.organization.is_deleted
            or customer.organization.status != OrganizationStatus.ACTIVE
        ):
            raise typer.BadParameter(f"Customer {target.customer_id} is ineligible.")

        owners = [m for m in customer.members if m.role == MemberRole.owner]
        if len(owners) != 1 or owners[0].id != target.owner_id:
            raise typer.BadParameter(
                f"Expected a single matching owner for {customer.id}."
            )
        owner = owners[0]
        if not owner.is_deleted:
            typer.echo(f"Owner {owner.id} is already active.")
            continue
        if (
            owner.deleted_at != target.deleted_at
            or any(not member.is_deleted for member in customer.members)
            or not customer_service.can_restore_owner(customer, owner)
        ):
            raise typer.BadParameter(f"Owner {owner.id} failed the restoration checks.")
        repairs.append((customer, owner))

    if repairs and len(repairs) != len(targets):
        raise typer.BadParameter("Some owners are already active. Review the targets.")
    for customer, owner in repairs:
        typer.echo(
            f"Customer {customer.id} — owner {owner.id} — revoke prior member sessions"
        )
        if execute:
            await customer_service.restore_owner(session, customer, owner)
    return len(repairs)


@cli.command()
@typer_async
async def main(
    target: list[str] = typer.Option(
        ...,
        "--target",
        help="CUSTOMER_UUID,OWNER_UUID,DELETED_AT (ISO 8601). Repeat for each customer.",
    ),
    execute: bool = typer.Option(
        False, "--execute", help="Apply all repairs in one transaction."
    ),
) -> None:
    configure_script_console_logging()
    targets = [Target.parse(value) for value in target]
    engine = create_async_engine("script")
    sessionmaker = create_async_sessionmaker(engine)
    try:
        async with sessionmaker.begin() as session:
            count = await repair(session, targets, execute=execute)
        typer.echo(
            f"Restored {count} owner(s)."
            if execute
            else f"Dry run. Would restore {count} owner(s)."
        )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    cli()
