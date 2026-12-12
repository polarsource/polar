from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert

from polar.kit.repository import RepositoryBase
from polar.kit.utils import utc_now
from polar.models import BackofficeUserItem
from polar.models.backoffice_user_item import BackofficeUserItemKind


class BackofficeUserItemRepository(RepositoryBase[BackofficeUserItem]):
    model = BackofficeUserItem

    async def upsert(
        self,
        backoffice_user_id: UUID,
        kind: BackofficeUserItemKind,
        key: str,
        data: dict[str, Any],
    ) -> None:
        now = utc_now()
        statement = (
            insert(BackofficeUserItem)
            .values(
                backoffice_user_id=backoffice_user_id,
                kind=kind,
                key=key,
                data=data,
                modified_at=now,
            )
            .on_conflict_do_update(
                index_elements=[
                    BackofficeUserItem.backoffice_user_id,
                    BackofficeUserItem.kind,
                    BackofficeUserItem.key,
                ],
                set_={"data": data, "modified_at": now},
            )
        )
        await self.session.execute(statement)

    async def remove(
        self, backoffice_user_id: UUID, kind: BackofficeUserItemKind, key: str
    ) -> None:
        await self.session.execute(
            delete(BackofficeUserItem).where(
                BackofficeUserItem.backoffice_user_id == backoffice_user_id,
                BackofficeUserItem.kind == kind,
                BackofficeUserItem.key == key,
            )
        )

    async def get_by_key(
        self, backoffice_user_id: UUID, kind: BackofficeUserItemKind, key: str
    ) -> BackofficeUserItem | None:
        statement = self.get_base_statement().where(
            BackofficeUserItem.backoffice_user_id == backoffice_user_id,
            BackofficeUserItem.kind == kind,
            BackofficeUserItem.key == key,
        )
        return await self.get_one_or_none(statement)

    async def list_by_kind(
        self, backoffice_user_id: UUID, kind: BackofficeUserItemKind
    ) -> Sequence[BackofficeUserItem]:
        statement = (
            self.get_base_statement()
            .where(
                BackofficeUserItem.backoffice_user_id == backoffice_user_id,
                BackofficeUserItem.kind == kind,
            )
            .order_by(BackofficeUserItem.created_at)
        )
        return await self.get_all(statement)
