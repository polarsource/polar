from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    Boolean,
    ColumnElement,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    text,
)
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from polar.kit.db.models.base import RecordModel
from polar.kit.extensions.sqlalchemy.types import StringEnum
from polar.kit.versioning import APIVersion, APIVersionType
from polar.version import CURRENT_API_VERSION

from .webhook_endpoint import WebhookEventType

if TYPE_CHECKING:
    from .organization import Organization
    from .webhook_endpoint import WebhookEndpoint


class WebhookEvent(RecordModel):
    __tablename__ = "webhook_events"
    __table_args__ = (
        Index(
            "ix_webhook_events_endpoint_completed",
            "webhook_endpoint_id",
            text("created_at DESC"),
            postgresql_include=["succeeded"],
            postgresql_where="succeeded IS NOT NULL AND deleted_at IS NULL",
        ),
        Index(
            "ix_webhook_events_created_at_non_archived",
            "created_at",
            postgresql_where="payload IS NOT NULL",
        ),
        Index(
            "ix_webhook_events_created_at_pending",
            "created_at",
            postgresql_include=["id"],
            postgresql_where=(
                "succeeded IS NULL AND deleted_at IS NULL "
                "AND payload IS NOT NULL AND NOT skipped"
            ),
        ),
        {
            "postgresql_with": {
                "autovacuum_vacuum_threshold": 100000,
                "autovacuum_vacuum_scale_factor": 0,
                "autovacuum_vacuum_insert_threshold": 200000,
                "autovacuum_vacuum_insert_scale_factor": 0,
                "autovacuum_analyze_threshold": 250000,
                "autovacuum_analyze_scale_factor": 0,
            }
        },
    )

    organization_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    @declared_attr
    def organization(cls) -> Mapped["Organization | None"]:
        return relationship("Organization", lazy="raise")

    webhook_endpoint_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("webhook_endpoints.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    @declared_attr
    def webhook_endpoint(cls) -> Mapped["WebhookEndpoint"]:
        return relationship("WebhookEndpoint", lazy="raise")

    last_http_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    succeeded: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    skipped: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    type: Mapped[WebhookEventType] = mapped_column(
        StringEnum(WebhookEventType), nullable=False, index=True
    )
    payload: Mapped[str | None] = mapped_column(String, nullable=True)
    api_version: Mapped[APIVersion] = mapped_column(
        APIVersionType, nullable=False, default=CURRENT_API_VERSION
    )

    @hybrid_property
    def is_archived(self) -> bool:
        return self.payload is None

    @is_archived.inplace.expression
    @classmethod
    def _is_archived_expression(cls) -> ColumnElement[bool]:
        return cls.payload.is_(None)
