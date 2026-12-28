from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from sqlalchemy import (
    TIMESTAMP,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from polar.kit.db.models.base import RecordModel
from polar.kit.encryption import EncryptedString, EncryptedStringType
from polar.kit.external_id import ExternalIDMixin
from polar.kit.versioning import APIVersion, APIVersionType
from polar.version import CURRENT_API_VERSION

WEBHOOK_ENDPOINT_SECRET_CONTEXT = {"table": "webhook_endpoints", "column": "secret"}

if TYPE_CHECKING:
    from .organization import Organization
    from .platform import Platform


class WebhookEventType(StrEnum):
    checkout_created = "checkout.created"
    checkout_updated = "checkout.updated"
    checkout_expired = "checkout.expired"
    customer_created = "customer.created"
    customer_updated = "customer.updated"
    customer_deleted = "customer.deleted"
    customer_state_changed = "customer.state_changed"
    customer_seat_assigned = "customer_seat.assigned"
    customer_seat_claimed = "customer_seat.claimed"
    customer_seat_revoked = "customer_seat.revoked"
    member_created = "member.created"
    member_updated = "member.updated"
    member_deleted = "member.deleted"
    order_created = "order.created"
    order_updated = "order.updated"
    order_paid = "order.paid"
    order_refunded = "order.refunded"
    subscription_created = "subscription.created"
    subscription_updated = "subscription.updated"
    subscription_active = "subscription.active"
    subscription_canceled = "subscription.canceled"
    subscription_uncanceled = "subscription.uncanceled"
    subscription_cycled = "subscription.cycled"
    subscription_revoked = "subscription.revoked"
    subscription_past_due = "subscription.past_due"
    subscription_paused = "subscription.paused"
    subscription_resumed = "subscription.resumed"
    subscription_migrated = "subscription.migrated"
    refund_created = "refund.created"
    refund_updated = "refund.updated"
    dispute_created = "dispute.created"
    dispute_updated = "dispute.updated"
    product_created = "product.created"
    product_updated = "product.updated"
    discount_created = "discount.created"
    discount_updated = "discount.updated"
    discount_deleted = "discount.deleted"
    benefit_created = "benefit.created"
    benefit_updated = "benefit.updated"
    benefit_grant_created = "benefit_grant.created"
    benefit_grant_cycled = "benefit_grant.cycled"
    benefit_grant_updated = "benefit_grant.updated"
    benefit_grant_revoked = "benefit_grant.revoked"
    organization_updated = "organization.updated"


CustomerWebhookEventType = Literal[
    WebhookEventType.customer_created,
    WebhookEventType.customer_updated,
    WebhookEventType.customer_deleted,
    WebhookEventType.customer_state_changed,
]


class WebhookFormat(StrEnum):
    raw = "raw"
    discord = "discord"
    slack = "slack"
    mcp = "mcp"


class WebhookEndpoint(ExternalIDMixin, RecordModel):
    __tablename__ = "webhook_endpoints"
    __table_args__ = (
        CheckConstraint(
            "(organization_id IS NULL) <> (platform_id IS NULL)",
            name="single_owner",
        ),
        Index(
            "ix_webhook_endpoints_platform_id_external_id",
            "platform_id",
            "external_id",
            unique=True,
            postgresql_where=text(
                "deleted_at IS NULL AND external_id IS NOT NULL AND platform_id IS NOT NULL"
            ),
        ),
        Index(
            "ix_webhook_endpoints_organization_id_external_id",
            "organization_id",
            "external_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL AND external_id IS NOT NULL"),
        ),
        Index(
            "ix_webhook_endpoints_mcp_subscription",
            "organization_id",
            "url",
            "events",
            unique=True,
            postgresql_where=text("format = 'mcp' AND deleted_at IS NULL"),
        ),
    )

    url: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    format: Mapped[WebhookFormat] = mapped_column(String, nullable=False)
    secret_encrypted: Mapped[EncryptedString] = mapped_column(
        EncryptedStringType(WEBHOOK_ENDPOINT_SECRET_CONTEXT), nullable=False
    )
    secret_generated_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None
    )
    events: Mapped[list[WebhookEventType]] = mapped_column(
        JSONB, nullable=False, default=[]
    )
    api_version: Mapped[APIVersion] = mapped_column(
        APIVersionType, nullable=False, default=CURRENT_API_VERSION
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    expires_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None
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

    platform_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("platforms.id", ondelete="CASCADE"), nullable=True, index=True
    )

    @declared_attr
    def platform(cls) -> Mapped["Platform | None"]:
        return relationship("Platform", lazy="raise")

    @classmethod
    async def encrypt_secret(cls, id: UUID, secret: str) -> EncryptedString:
        return await EncryptedString.encrypt(
            secret, context={**WEBHOOK_ENDPOINT_SECRET_CONTEXT, "id": str(id)}
        )

    async def get_secret(self) -> str:
        return await self.secret_encrypted.decrypt(id=str(self.id))
