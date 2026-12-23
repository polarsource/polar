from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    ForeignKey,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.ext.associationproxy import AssociationProxy, association_proxy
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from polar.kit.db.models.base import RecordModel

if TYPE_CHECKING:
    from .customer import Customer
    from .meter import Meter
    from .organization import Organization


class CustomerMeter(RecordModel):
    __tablename__ = "customer_meters"
    __table_args__ = (UniqueConstraint("customer_id", "meter_id"),)

    customer_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="cascade")
    )
    meter_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("meters.id", ondelete="cascade"), index=True
    )

    @declared_attr
    def customer(cls) -> Mapped["Customer"]:
        return relationship("Customer", lazy="raise_on_sql")

    @declared_attr
    def meter(cls) -> Mapped["Meter"]:
        return relationship("Meter", lazy="raise_on_sql")

    @property
    def consumed_units(self) -> Decimal:
        return getattr(self, "_consumed_units", Decimal(0))

    @consumed_units.setter
    def consumed_units(self, value: Decimal) -> None:
        self._consumed_units = value

    @property
    def credited_units(self) -> Decimal:
        return getattr(self, "_credited_units", Decimal(0))

    @credited_units.setter
    def credited_units(self, value: Decimal) -> None:
        self._credited_units = value

    @property
    def balance(self) -> Decimal:
        return self.credited_units - self.consumed_units

    @property
    def external_customer_id(self) -> str | None:
        return self.customer.external_id

    organization: AssociationProxy["Organization"] = association_proxy(
        "customer", "organization"
    )
