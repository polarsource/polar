from enum import StrEnum
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from polar.kit.db.models import RecordModel
from polar.kit.extensions.sqlalchemy.types import StringEnum

if TYPE_CHECKING:
    from polar.models import Order, Payment


class PaymentRetryAlertSkipReason(StrEnum):
    holdout = "holdout"
    not_in_dunning = "not_in_dunning"
    subscription_ended = "subscription_ended"
    payment_in_progress = "payment_in_progress"
    max_attempts_reached = "max_attempts_reached"
    non_recoverable_decline = "non_recoverable_decline"
    payment_method_changed = "payment_method_changed"
    not_charged = "not_charged"
    unmatched = "unmatched"
    too_soon = "too_soon"


class PaymentRetryAlertDecision(RecordModel):
    """What we did with a RETRY_NOW alert. `skip_reason` is null when we retried.

    Added to measure PRA against a holdout group. It may be dropped once the
    experiment is over.
    """

    __tablename__ = "payment_retry_alert_decisions"

    alert_id: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    skip_reason: Mapped[PaymentRetryAlertSkipReason | None] = mapped_column(
        StringEnum(PaymentRetryAlertSkipReason), nullable=True
    )

    declined_payment_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("payments.id", ondelete="restrict"), nullable=True, index=True
    )

    @declared_attr
    def declined_payment(cls) -> Mapped["Payment | None"]:
        return relationship("Payment", lazy="raise")

    order_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("orders.id", ondelete="restrict"), nullable=True, index=True
    )

    @declared_attr
    def order(cls) -> Mapped["Order | None"]:
        return relationship("Order", lazy="raise")
