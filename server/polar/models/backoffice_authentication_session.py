from typing import Any
from uuid import UUID

from reauth.amr import AuthenticationMethodReference
from sqlalchemy import BigInteger, ForeignKey, SmallInteger, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from polar.kit.db.models import RecordModel


class BackofficeAuthenticationSession(RecordModel):
    __tablename__ = "backoffice_authentication_sessions"

    token_identifier: Mapped[str | None] = mapped_column(Text, unique=True, index=True)
    token_verifier: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    step: Mapped[int] = mapped_column(SmallInteger(), nullable=False)
    authentication_method_references: Mapped[list[AuthenticationMethodReference]] = (
        mapped_column(JSONB, key="amr", nullable=False)
    )
    used_factors: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=True)
    identity_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("backoffice_users.id", ondelete="cascade"),
        nullable=True,
        index=True,
    )
