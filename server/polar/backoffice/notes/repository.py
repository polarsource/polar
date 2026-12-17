from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import ColumnElement
from sqlalchemy.orm import joinedload

from polar.kit.repository import RepositoryBase
from polar.models import BackofficeNote


class BackofficeNoteRepository(RepositoryBase[BackofficeNote]):
    model = BackofficeNote

    async def list_by_organization(
        self, organization_id: UUID
    ) -> Sequence[BackofficeNote]:
        return await self._list(BackofficeNote.organization_id == organization_id)

    async def get_organization_note_by_author(
        self, note_id: UUID, organization_id: UUID, author_id: UUID
    ) -> BackofficeNote | None:
        statement = self.get_base_statement().where(
            BackofficeNote.id == note_id,
            BackofficeNote.organization_id == organization_id,
            BackofficeNote.author_id == author_id,
        )
        return await self.get_one_or_none(statement)

    async def list_by_feedback(self, feedback_id: UUID) -> Sequence[BackofficeNote]:
        return await self._list(BackofficeNote.feedback_id == feedback_id)

    async def _list(self, subject: ColumnElement[bool]) -> Sequence[BackofficeNote]:
        statement = (
            self.get_base_statement()
            .where(subject)
            .options(joinedload(BackofficeNote.author))
            .order_by(BackofficeNote.created_at.desc())
        )
        return await self.get_all(statement)
