from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, Index, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from polar.kit.db.models import RecordModel


class EmailOTP(RecordModel):
    __tablename__ = "email_otps"

    __table_args__ = (
        Index(
            "ix_email_otps_session_with_verifier",
            "authentication_session_id",
            unique=True,
            postgresql_where=text("code_verifier IS NOT NULL"),
        ),
    )

    code_verifier: Mapped[str | None] = mapped_column(Text)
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
    )
