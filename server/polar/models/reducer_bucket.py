from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import (
    TIMESTAMP,
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from polar.kit.db.models import RecordModel
from polar.kit.utils import utc_now

if TYPE_CHECKING:
    from .customer import Customer
    from .order import Order
    from .organization import Organization
    from .reducer import Reducer


class ReducerBucket(RecordModel):
    __tablename__ = "reducer_buckets"
    __table_args__ = (
        Index(
            "ix_reducer_buckets_organization_reducer_bucket_start",
            "organization_id",
            "reducer_id",
            "bucket_start",
        ),
        Index(
            "ix_reducer_buckets_unsealed_identity",
            "organization_id",
            "reducer_id",
            "customer_id",
            "external_customer_id",
            "bucket_end",
            postgresql_where=text("sealed_at IS NULL"),
        ),
        Index(
            "ix_reducer_buckets_identity_bucket_start_totals",
            "organization_id",
            "reducer_id",
            "customer_id",
            "external_customer_id",
            "bucket_start",
            postgresql_include=["count", "sum", "min", "max"],
        ),
        UniqueConstraint(
            "organization_id",
            "reducer_id",
            "customer_id",
            "external_customer_id",
            "bucket_start",
            "generation",
            name="reducer_buckets_identity_generation_key",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint("bucket_end > bucket_start", name="bucket_end_after_start"),
    )

    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, default=utc_now, index=False
    )
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="cascade"), nullable=False
    )
    reducer_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("reducers.id", ondelete="cascade"), nullable=False
    )
    customer_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("customers.id"), nullable=True
    )
    external_customer_id: Mapped[str | None] = mapped_column(String, nullable=True)
    bucket_start: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )
    bucket_end: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )
    count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    sum: Mapped[Decimal] = mapped_column(Numeric, nullable=False, default=Decimal(0))
    min: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    max: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    hashes: Mapped[list[UUID] | None] = mapped_column(ARRAY(Uuid), nullable=True)
    last: Mapped[Any] = mapped_column(JSONB(none_as_null=True), nullable=True)
    last_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    sealed_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    synced_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    billed_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    order_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("orders.id"), nullable=True
    )

    organization: Mapped["Organization"] = relationship(lazy="raise")
    reducer: Mapped["Reducer"] = relationship(lazy="raise")
    customer: Mapped["Customer | None"] = relationship(lazy="raise")
    order: Mapped["Order | None"] = relationship(lazy="raise")

    # Sealing freezes this generation; events ingested after it go to the next,
    # so a bucket's totals combine all its generations.
    generation: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
