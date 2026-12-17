from enum import StrEnum
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import BigInteger, Boolean, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from polar.kit.db.models import RecordModel
from polar.kit.extensions.sqlalchemy.types import StringEnum

if TYPE_CHECKING:
    from polar.models import Organization, Payment


class ChargebackStopAlertAction(StrEnum):
    refund = "REFUND"
    accept_dispute = "ACCEPT_DISPUTE"


class ChargebackStopAlertFallbackReason(StrEnum):
    timeout = "timeout"
    stripe_error = "stripe_error"
    unknown_amount = "unknown_amount"
    unsupported_alert_type = "unsupported_alert_type"


class ChargebackStopAlertDecision(RecordModel):
    """How we answered a ChargebackStop real-time alert decision request.

    `action` is null when we let ChargebackStop apply its own rules, and
    `fallback_reason` says why.
    """

    __tablename__ = "chargeback_stop_alert_decisions"

    request_id: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    event_type: Mapped[str] = mapped_column(String, nullable=False)
    alert_network_id: Mapped[str] = mapped_column(String, nullable=False)
    is_test: Mapped[bool] = mapped_column(Boolean, nullable=False)
    action: Mapped[ChargebackStopAlertAction | None] = mapped_column(
        StringEnum(ChargebackStopAlertAction), nullable=True
    )
    fallback_reason: Mapped[ChargebackStopAlertFallbackReason | None] = mapped_column(
        StringEnum(ChargebackStopAlertFallbackReason), nullable=True
    )
    amount_in_usd: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    transaction_amount: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    transaction_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)

    payment_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("payments.id", ondelete="restrict"), nullable=True, index=True
    )

    @declared_attr
    def payment(cls) -> Mapped["Payment | None"]:
        return relationship("Payment", lazy="raise")

    organization_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="restrict"),
        nullable=True,
        index=True,
    )

    @declared_attr
    def organization(cls) -> Mapped["Organization | None"]:
        return relationship("Organization", lazy="raise")
