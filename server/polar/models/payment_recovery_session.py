from datetime import datetime
from uuid import UUID

from sqlalchemy import TIMESTAMP, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from polar.kit.db.models import IDModel

PAYMENT_RECOVERY_SESSION_TOKEN_PREFIX = "polar_spr_"


class PaymentRecoverySession(IDModel):
    __tablename__ = "payment_recovery_sessions"

    token: Mapped[str] = mapped_column(String(80), unique=True)
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), index=True)
    proof_nonce: Mapped[str] = mapped_column(String, unique=True)
    proof_expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True))
    payment_method_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("payment_methods.id", ondelete="cascade"), index=True
    )
