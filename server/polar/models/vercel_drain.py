from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import TIMESTAMP, ForeignKey, Index, Uuid, text
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from polar.kit.db.models import RecordModel
from polar.kit.encryption import EncryptedString, EncryptedStringType

if TYPE_CHECKING:
    from .organization import Organization

VERCEL_DRAIN_SECRET_CONTEXT = {"table": "vercel_drains", "column": "secret"}


class VercelDrain(RecordModel):
    __tablename__ = "vercel_drains"
    __table_args__ = (
        Index(
            "ix_vercel_drains_organization_id",
            "organization_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    secret_encrypted: Mapped[EncryptedString] = mapped_column(
        EncryptedStringType(VERCEL_DRAIN_SECRET_CONTEXT), nullable=False
    )
    last_delivery_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None
    )
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="cascade"), nullable=False
    )

    @declared_attr
    def organization(cls) -> Mapped["Organization"]:
        return relationship("Organization", lazy="raise")

    @classmethod
    async def encrypt_secret(cls, id: UUID, secret: str) -> EncryptedString:
        return await EncryptedString.encrypt(
            secret, context={**VERCEL_DRAIN_SECRET_CONTEXT, "id": str(id)}
        )

    async def get_secret(self) -> str:
        return await self.secret_encrypted.decrypt(id=str(self.id))
