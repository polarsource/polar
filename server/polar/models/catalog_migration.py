from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from sqlalchemy import (
    TIMESTAMP,
    Boolean,
    ColumnElement,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    column,
    func,
    select,
    table,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import (
    Mapped,
    column_property,
    declared_attr,
    mapped_column,
    relationship,
)

from polar.kit.db.models import RecordModel
from polar.models.subscription import SubscriptionStatus

if TYPE_CHECKING:
    from polar.models import Catalog, Organization

_subscription_updates = table(
    "subscription_updates",
    column("subscription_id", Uuid),
    column("catalog_migration_id", Uuid),
    column("applied_at", TIMESTAMP(timezone=True)),
    column("deleted_at", TIMESTAMP(timezone=True)),
)
_subscriptions = table(
    "subscriptions",
    column("id", Uuid),
    column("status", String),
    column("cancel_at_period_end", Boolean),
    column("ends_at", TIMESTAMP(timezone=True)),
)


class OutdatedSubscriptionOutcome(StrEnum):
    """What a migration started now would do with a subscription still on an
    older product version."""

    switch_at_renewal = "switch_at_renewal"
    already_switching = "already_switching"
    canceling = "canceling"
    changing = "changing"
    past_due = "past_due"
    paused = "paused"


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
    def switched_subscriptions_count(cls) -> Mapped[int]:
        return column_property(
            cls._count_updates(_subscription_updates.c.applied_at.is_not(None)),
            deferred=True,
            raiseload=True,
        )

    @declared_attr
    def pending_subscriptions_count(cls) -> Mapped[int]:
        will_renew = (
            select(_subscriptions.c.id)
            .where(
                _subscriptions.c.id == _subscription_updates.c.subscription_id,
                _subscriptions.c.status.in_(SubscriptionStatus.active_statuses()),
                _subscriptions.c.cancel_at_period_end.is_(False),
                _subscriptions.c.ends_at.is_(None),
            )
            .exists()
        )
        return column_property(
            cls._count_updates(
                _subscription_updates.c.applied_at.is_(None), will_renew
            ),
            deferred=True,
            raiseload=True,
        )

    @classmethod
    def _count_updates(cls, *clauses: ColumnElement[bool]) -> ColumnElement[int]:
        return (
            select(func.count())
            .select_from(_subscription_updates)
            .where(
                _subscription_updates.c.catalog_migration_id == cls.id,
                _subscription_updates.c.deleted_at.is_(None),
                *clauses,
            )
            .correlate_except(_subscription_updates)
            .scalar_subquery()
        )

    @declared_attr
    def organization(cls) -> Mapped["Organization"]:
        return relationship("Organization", lazy="raise")

    @declared_attr
    def catalog(cls) -> Mapped["Catalog"]:
        return relationship("Catalog", lazy="raise")
