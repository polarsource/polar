from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import TIMESTAMP, Boolean, ForeignKey, Index, String, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from polar.kit.db.models import RecordModel
from polar.types import JSONDict

if TYPE_CHECKING:
    from polar.models import Organization


class NotificationEvent(RecordModel):
    __tablename__ = "notification_events"
    __table_args__ = (
        Index(
            "ix_notification_events_organization_id_type_dedup_key",
            "organization_id",
            "type",
            "dedup_key",
            unique=True,
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="cascade"), nullable=False
    )
    type: Mapped[str] = mapped_column(String, nullable=False)
    payload: Mapped[JSONDict] = mapped_column(JSONB, nullable=False)
    dedup_key: Mapped[str] = mapped_column(String, nullable=False)
    is_free_product: Mapped[bool] = mapped_column(Boolean, nullable=False)
    dispatched_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None
    )

    @declared_attr
    def organization(cls) -> Mapped["Organization"]:
        return relationship("Organization", lazy="raise")
