from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import TIMESTAMP, ForeignKey, Index, String, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from polar.kit.db.models import RecordModel
from polar.types import JSONDict

if TYPE_CHECKING:
    from polar.models import NotificationEvent, Organization, User


class Notification(RecordModel):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user_id_created_at", "user_id", "created_at"),
        Index(
            "ix_notifications_event_id_user_id",
            "event_id",
            "user_id",
            unique=True,
            postgresql_where="event_id IS NOT NULL",
        ),
        Index(
            "ix_notifications_user_id_created_at_unread",
            "user_id",
            "created_at",
            postgresql_where="read_at IS NULL",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="cascade"), nullable=False
    )
    type: Mapped[str] = mapped_column(String, nullable=False)
    payload: Mapped[JSONDict] = mapped_column(JSONB, nullable=False, default=dict)
    event_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("notification_events.id", ondelete="cascade"), nullable=True
    )
    organization_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="cascade"), nullable=True
    )
    read_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None
    )

    user: Mapped["User"] = relationship("User", lazy="raise")
    event: Mapped["NotificationEvent | None"] = relationship(
        "NotificationEvent", lazy="raise"
    )
    organization: Mapped["Organization | None"] = relationship(
        "Organization", lazy="raise"
    )
