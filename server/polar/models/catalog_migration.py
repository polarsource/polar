from datetime import datetime
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from sqlalchemy import TIMESTAMP, ForeignKey, Index, Integer, Uuid, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from polar.kit.db.models import RecordModel

if TYPE_CHECKING:
    from polar.models import Catalog, Organization


class CatalogMigration(RecordModel):
    """Moves customers on archived catalog versions to the live catalog.

    Subscriptions change product at their next renewal. Credits left on a meter
    version that a customer no longer uses move to the live version of that meter:
    at the renewal for subscriptions, right away for customers without one.
    """

    __tablename__ = "catalog_migrations"
    __table_args__ = (
        Index(
            "ix_catalog_migrations_organization_id_running",
            "organization_id",
            unique=True,
            postgresql_where=text("completed_at IS NULL AND deleted_at IS NULL"),
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="cascade"),
        nullable=False,
        index=True,
    )
    catalog_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("catalogs.id", ondelete="restrict"),
        nullable=False,
        index=True,
    )
    customer_ids: Mapped[list[UUID] | None] = mapped_column(
        ARRAY(Uuid), nullable=True, default=None
    )
    subscriptions_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    customers_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_subscription_id: Mapped[UUID | None] = mapped_column(
        Uuid, nullable=True, default=None
    )
    subscriptions_completed_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None
    )
    last_customer_id: Mapped[UUID | None] = mapped_column(
        Uuid, nullable=True, default=None
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None
    )

    @property
    def status(self) -> Literal["running", "completed"]:
        return "running" if self.completed_at is None else "completed"

    @declared_attr
    def organization(cls) -> Mapped["Organization"]:
        return relationship("Organization", lazy="raise")

    @declared_attr
    def catalog(cls) -> Mapped["Catalog"]:
        return relationship("Catalog", lazy="raise")
