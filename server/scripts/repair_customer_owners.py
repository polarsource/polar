"""Restore explicitly identified owners of previously restored individual customers."""

from datetime import datetime
from typing import NamedTuple
from uuid import UUID

import typer

from polar.kit.db.postgres import AsyncSession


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
    raise NotImplementedError
