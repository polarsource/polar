from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import TIMESTAMP, ForeignKey, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from polar.kit.db.models.base import RecordModel
from polar.kit.encryption import EncryptedString, EncryptedStringType
from polar.kit.extensions.sqlalchemy.types import StringEnum

REVENUECAT_INTEGRATION_API_KEY_CONTEXT = {
    "table": "revenuecat_integrations",
    "column": "api_key",
}


class RevenueCatIntegrationStatus(StrEnum):
    active = "active"
    invalid_credentials = "invalid_credentials"


class RevenueCatIntegration(RecordModel):
    __tablename__ = "revenuecat_integrations"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="cascade"),
        nullable=False,
        unique=True,
    )
    api_key_encrypted: Mapped[EncryptedString] = mapped_column(
        EncryptedStringType(REVENUECAT_INTEGRATION_API_KEY_CONTEXT), nullable=False
    )
    status: Mapped[RevenueCatIntegrationStatus] = mapped_column(
        StringEnum(RevenueCatIntegrationStatus),
        nullable=False,
        default=RevenueCatIntegrationStatus.active,
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    last_error_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None
    )

    async def get_api_key(self) -> str:
        return await self.api_key_encrypted.decrypt(id=str(self.id))

    @classmethod
    async def encrypt_api_key(cls, id: UUID, api_key: str) -> EncryptedString:
        return await EncryptedString.encrypt(
            api_key,
            context={**REVENUECAT_INTEGRATION_API_KEY_CONTEXT, "id": str(id)},
        )
