from datetime import datetime
from uuid import UUID

from sqlalchemy import TIMESTAMP, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from polar.kit.db.models.base import RecordModel


class RevenueCatSubscription(RecordModel):
    """The last state of a subscription reported to RevenueCat.

    RevenueCat matches an update to a period by its exact boundaries, so they have
    to be replayed as they were first sent.
    """

    __tablename__ = "revenuecat_subscriptions"

    integration_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("revenuecat_integrations.id", ondelete="cascade"),
        nullable=False,
        index=True,
    )
    subscription_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("subscriptions.id", ondelete="cascade"),
        nullable=False,
        unique=True,
    )
    app_user_id: Mapped[str] = mapped_column(String, nullable=False)
    product_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    source_period_start: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )
    """Start of the Polar period. Differs from `period_start` after a product change,
    which opens a new RevenueCat period in the middle of the Polar one."""
    period_start: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )
    period_end: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    auto_renewal_status: Mapped[str] = mapped_column(String(32), nullable=False)
    reported_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )
