from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from polar.kit.db.models import RecordModel


class BackofficeAuthenticationSession(RecordModel):
    __tablename__ = "backoffice_authentication_sessions"

    token_identifier: Mapped[str] = mapped_column(Text, unique=True, index=True)
    token_verifier: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    verified_factors: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))
    pending_factors: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=True)
    identity_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("backoffice_users.id", ondelete="cascade"),
        nullable=True,
        index=True,
    )
