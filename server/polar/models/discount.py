import calendar
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from alembic_utils.pg_function import PGFunction
from alembic_utils.pg_trigger import PGTrigger
from alembic_utils.replaceable_entity import register_entities
from dateutil.relativedelta import relativedelta
from sqlalchemy import (
    TIMESTAMP,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB
from sqlalchemy.ext.associationproxy import AssociationProxy, association_proxy
from sqlalchemy.orm import (
    Mapped,
    declared_attr,
    mapped_column,
    relationship,
)

from polar.enums import RecurringInterval
from polar.kit.db.models import RecordModel
from polar.kit.math import polar_round
from polar.kit.metadata import MetadataMixin

if TYPE_CHECKING:
    from . import DiscountProduct, DiscountRedemption, Organization, Product


class DiscountType(StrEnum):
    fixed = "fixed"
    percentage = "percentage"

    def get_model(self) -> type["Discount"]:
        return {
            DiscountType.fixed: DiscountFixed,
            DiscountType.percentage: DiscountPercentage,
        }[self]


class DiscountDuration(StrEnum):
    once = "once"
    forever = "forever"
    repeating = "repeating"


class Discount(MetadataMixin, RecordModel):
    __tablename__ = "discounts"

    name: Mapped[str] = mapped_column(CITEXT, nullable=False)
    type: Mapped[DiscountType] = mapped_column(String, nullable=False)
    code: Mapped[str | None] = mapped_column(String, nullable=True, index=True)

    starts_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    ends_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    max_redemptions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_redemptions_per_customer: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )

    duration: Mapped[DiscountDuration] = mapped_column(String, nullable=False)
    duration_in_months: Mapped[int | None] = mapped_column(Integer, nullable=True)

    redemptions_count: Mapped[int] = mapped_column(
        "redemptions_count", Integer, nullable=False, default=0
    )

    organization_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="cascade"),
        nullable=False,
        index=True,
    )

    @declared_attr
    def organization(cls) -> Mapped["Organization"]:
        return relationship("Organization", lazy="joined")

    discount_redemptions: Mapped[list["DiscountRedemption"]] = relationship(
        "DiscountRedemption", back_populates="discount", lazy="raise"
    )

    discount_products: Mapped[list["DiscountProduct"]] = relationship(
        "DiscountProduct",
        back_populates="discount",
        cascade="all, delete-orphan",
        # Products are almost always needed, so eager loading makes sense
        lazy="selectin",
    )

    products: AssociationProxy[list["Product"]] = association_proxy(
        "discount_products", "product"
    )

    def get_discount_amount(self, amount: int, currency: str) -> int:
        raise NotImplementedError()

    def allocate_discount_amounts(self, amounts: list[int], currency: str) -> list[int]:
        raise NotImplementedError()

    def is_applicable(self, product: "Product", currency: str) -> bool:
        raise NotImplementedError()

    def applies_to_product(self, product: "Product") -> bool:
        if len(self.products) == 0 or product in self.products:
            return True
        if not self.organization.is_catalog_versioning_enabled:
            return False
        # Restricting a product also covers its other catalog versions
        return product.external_id is not None and product.external_id in {
            p.external_id for p in self.products if p.deleted_at is None
        }

    def is_repetition_expired(
        self,
        discount_applied_at: datetime,
        current_period_start: datetime,
        *,
        recurring_interval: RecurringInterval,
        anchor_day: int,
    ) -> bool:
        """
        Check if a discount's repetition has expired for the current cycle.

        Duration is counted in **calendar months** from when the discount was
        first applied, not in billing cycles — so callers must pass the start
        of the period actually being settled (billing or meter).

        Args:
            discount_applied_at: The timestamp when the discount was first applied
                to a billing cycle. This should be the cycle's start date.
            current_period_start: The start date of the period being checked
                (billing period for billing cycles, meter boundary for meter
                cycles).
            recurring_interval: The billing interval of the subscription.
            anchor_day: The day of the month the subscription renews on. Month and
                year periods starting in a shorter month are clamped to its last
                day, so the expiration is realigned with the anchor day.

        Returns:
            True if the discount should no longer apply to this cycle.
        """
        if self.duration == DiscountDuration.once:
            # "once" discounts only apply to the first billing cycle where applied
            # They're expired if current period is after the period when first applied
            return current_period_start > discount_applied_at
        if self.duration == DiscountDuration.forever:
            return False
        if self.duration_in_months is None:
            return False

        # For repeating discounts, calculate expiration from when discount was first applied
        # -1 because the first month counts as a first repetition
        end_at = discount_applied_at + relativedelta(months=self.duration_in_months - 1)
        if recurring_interval in {RecurringInterval.month, RecurringInterval.year}:
            _, applied_month_days = calendar.monthrange(
                discount_applied_at.year, discount_applied_at.month
            )
            if discount_applied_at.day == applied_month_days < anchor_day:
                _, end_month_days = calendar.monthrange(end_at.year, end_at.month)
                end_at = end_at.replace(day=min(anchor_day, end_month_days))
        return current_period_start > end_at

    __table_args__ = (
        Index(
            "ix_discounts_code_uniqueness",
            "organization_id",
            func.lower(code),
            unique=True,
            postgresql_where="deleted_at IS NULL",
        ),
    )

    __mapper_args__ = {
        "polymorphic_on": "type",
    }


type CurrencyAmountMap = dict[str, int]


class DiscountFixed(Discount):
    type: Mapped[Literal[DiscountType.fixed]] = mapped_column(use_existing_column=True)
    amounts: Mapped[CurrencyAmountMap] = mapped_column(
        JSONB, nullable=True, default=dict
    )

    def is_applicable(self, product: "Product", currency: str) -> bool:
        if currency not in self.amounts:
            return False

        return self.applies_to_product(product)

    def get_discount_amount(self, amount: int, currency: str) -> int:
        return min(self.amounts[currency], amount)

    def allocate_discount_amounts(self, amounts: list[int], currency: str) -> list[int]:
        # Distribute the discount across the amounts proportionally, capped at
        # the combined total. The units lost when flooring each share are handed
        # to the largest remainders, so the parts always sum to the discount on
        # the combined total (i.e. `get_discount_amount` of the sum).
        total = sum(amounts)
        if total == 0:
            return [0] * len(amounts)

        discount = min(self.amounts[currency], total)
        weighted = [discount * amount for amount in amounts]
        allocations = [weight // total for weight in weighted]
        for index in sorted(
            range(len(amounts)), key=lambda i: weighted[i] % total, reverse=True
        )[: discount - sum(allocations)]:
            allocations[index] += 1
        return allocations

    @property
    def amount(self) -> int:
        """Backward compatibility for the amount field."""
        default_currency = self.organization.default_presentment_currency
        return self.amounts.get(
            default_currency, self.amounts[next(iter(self.amounts))]
        )

    @property
    def currency(self) -> str:
        """Backward compatibility for the currency field."""
        default_currency = self.organization.default_presentment_currency
        return (
            default_currency
            if default_currency in self.amounts
            else next(iter(self.amounts))
        )

    __mapper_args__ = {
        "polymorphic_identity": DiscountType.fixed,
        "polymorphic_load": "inline",
    }


class DiscountPercentage(Discount):
    type: Mapped[Literal[DiscountType.percentage]] = mapped_column(
        use_existing_column=True
    )
    basis_points: Mapped[int] = mapped_column(Integer, nullable=True)

    def get_discount_amount(self, amount: int, currency: str) -> int:
        return polar_round(Decimal(amount) * self.basis_points / 10_000)

    def allocate_discount_amounts(self, amounts: list[int], currency: str) -> list[int]:
        # Each amount is discounted independently. Because each share is rounded
        # on its own, the parts can sum to ±(n-1) minor units off the discount on
        # the combined total; this is accepted because prorations are not
        # re-pooled at the order level.
        return [self.get_discount_amount(amount, currency) for amount in amounts]

    def is_applicable(self, product: "Product", currency: str) -> bool:
        return self.applies_to_product(product)

    __mapper_args__ = {
        "polymorphic_identity": DiscountType.percentage,
        "polymorphic_load": "inline",
    }


# Trigger functions to maintain redemptions_count on the discounts table
discount_redemptions_count_increment_function = PGFunction(
    schema="public",
    signature="discount_redemptions_count_increment()",
    definition="""
    RETURNS trigger AS $$
    BEGIN
        UPDATE discounts
        SET redemptions_count = redemptions_count + 1
        WHERE id = NEW.discount_id;
        RETURN NEW;
    END
    $$ LANGUAGE plpgsql;
    """,
)

discount_redemptions_count_decrement_function = PGFunction(
    schema="public",
    signature="discount_redemptions_count_decrement()",
    definition="""
    RETURNS trigger AS $$
    BEGIN
        UPDATE discounts
        SET redemptions_count = redemptions_count - 1
        WHERE id = OLD.discount_id;
        RETURN OLD;
    END
    $$ LANGUAGE plpgsql;
    """,
)

discount_redemptions_count_increment_trigger = PGTrigger(
    schema="public",
    signature="discount_redemptions_count_increment_trigger",
    on_entity="discount_redemptions",
    definition="""
    AFTER INSERT ON discount_redemptions
    FOR EACH ROW EXECUTE FUNCTION discount_redemptions_count_increment();
    """,
)

discount_redemptions_count_decrement_trigger = PGTrigger(
    schema="public",
    signature="discount_redemptions_count_decrement_trigger",
    on_entity="discount_redemptions",
    definition="""
    AFTER DELETE ON discount_redemptions
    FOR EACH ROW EXECUTE FUNCTION discount_redemptions_count_decrement();
    """,
)

register_entities(
    (
        discount_redemptions_count_increment_function,
        discount_redemptions_count_decrement_function,
        discount_redemptions_count_increment_trigger,
        discount_redemptions_count_decrement_trigger,
    )
)
