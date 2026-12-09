from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import ForeignKey, Text, Uuid
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from polar.kit.db.models import RecordModel

if TYPE_CHECKING:
    from polar.models.backoffice_user import BackofficeUser
    from polar.models.organization import Organization


class OrganizationNote(RecordModel):
    __tablename__ = "organization_notes"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="cascade"),
        nullable=False,
        index=True,
    )
    author_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("backoffice_users.id", ondelete="set null"),
        nullable=True,
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)

    @declared_attr
    def organization(cls) -> Mapped["Organization"]:
        return relationship("Organization", lazy="raise")

    @declared_attr
    def author(cls) -> Mapped["BackofficeUser | None"]:
        return relationship("BackofficeUser", lazy="raise")
