from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Text, Uuid
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from polar.kit.db.models import RecordModel

if TYPE_CHECKING:
    from polar.models.backoffice_user import BackofficeUser
    from polar.models.feedback import Feedback
    from polar.models.organization import Organization


class BackofficeNote(RecordModel):
    __tablename__ = "backoffice_notes"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(organization_id, feedback_id) = 1", name="single_subject"
        ),
    )

    organization_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="cascade"),
        nullable=True,
        index=True,
    )
    feedback_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("feedbacks.id", ondelete="cascade"),
        nullable=True,
        index=True,
    )
    author_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("backoffice_users.id", ondelete="set null"),
        nullable=True,
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)

    @declared_attr
    def organization(cls) -> Mapped["Organization | None"]:
        return relationship("Organization", lazy="raise")

    @declared_attr
    def feedback(cls) -> Mapped["Feedback | None"]:
        return relationship("Feedback", lazy="raise")

    @declared_attr
    def author(cls) -> Mapped["BackofficeUser | None"]:
        return relationship("BackofficeUser", lazy="raise")
