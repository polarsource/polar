from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, String, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from polar.kit.db.models import RecordModel


class OAuth2State(RecordModel):
    __tablename__ = "oauth2_states"

    token_identifier: Mapped[str | None] = mapped_column(Text, unique=True, index=True)
    token_verifier: Mapped[str | None] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(), nullable=False)
    code_verifier: Mapped[str | None] = mapped_column(String(), nullable=True)
    nonce: Mapped[str | None] = mapped_column(String(), nullable=True)
    redirect_uri: Mapped[str] = mapped_column(String(), nullable=False)
    scope: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    expires_at: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=True)

    identity_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="cascade"), nullable=True, index=True
    )
