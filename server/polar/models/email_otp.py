from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from polar.kit.db.models import RecordModel


class EmailOTP(RecordModel):
    __tablename__ = "email_otps"

    code_verifier: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False)

    identity_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="cascade"), nullable=True, index=True
    )

    authentication_session_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("authentication_sessions.id", ondelete="cascade"),
        nullable=False,
        index=True,
        unique=True,
    )
