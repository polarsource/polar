from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, Index, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from polar.kit.db.models import RecordModel


class CustomerSessionEmailOTP(RecordModel):
    __tablename__ = "customer_session_email_otps"

    __table_args__ = (
        Index(
            "ix_customer_session_email_otps_session_with_verifier",
            "authentication_session_id",
            unique=True,
            postgresql_where=text("code_verifier IS NOT NULL"),
        ),
    )

    code_verifier: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False)

    identity_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("members.id", ondelete="cascade"), nullable=False, index=True
    )

    authentication_session_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("customer_session_authentication_sessions.id", ondelete="cascade"),
        nullable=False,
        index=True,
    )
