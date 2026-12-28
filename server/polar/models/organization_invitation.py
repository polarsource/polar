from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import TIMESTAMP, ForeignKey, Index, String, Uuid
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from polar.kit.db.models import RecordModel
from polar.kit.extensions.sqlalchemy.types import StringEnum
from polar.models.user_organization import OrganizationRole

if TYPE_CHECKING:
    from polar.models.organization import Organization
    from polar.models.user import User


class OrganizationInvitation(RecordModel):
    __tablename__ = "organization_invitations"
    __table_args__ = (
        Index(
            "ix_organization_invitations_pending_email",
            "organization_id",
            "email",
            unique=True,
            postgresql_where="accepted_at IS NULL AND deleted_at IS NULL",
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="cascade"),
        nullable=False,
        index=True,
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    role: Mapped[OrganizationRole] = mapped_column(
        StringEnum(OrganizationRole), nullable=False
    )
    inviter_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="cascade"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )
    accepted_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None
    )

    @declared_attr
    def organization(cls) -> Mapped["Organization"]:
        return relationship("Organization", lazy="raise")

    @declared_attr
    def inviter(cls) -> Mapped["User"]:
        return relationship("User", lazy="raise")

    @property
    def inviter_email(self) -> str:
        return self.inviter.email
