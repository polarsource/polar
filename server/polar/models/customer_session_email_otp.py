from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from polar.kit.db.models import RecordModel


class CustomerSessionEmailOTP(RecordModel):
    __tablename__ = "customer_session_email_otps"

    code_verifier: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False)

    identity_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("members.id", ondelete="cascade"), nullable=True, index=True
    )

    authentication_session_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("customer_session_authentication_sessions.id", ondelete="cascade"),
        nullable=False,
        index=True,
        unique=True,
    )
