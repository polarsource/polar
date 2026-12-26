import hashlib
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Literal, TypedDict
from uuid import UUID

from sqlalchemy import (
    TIMESTAMP,
    BigInteger,
    Boolean,
    ColumnElement,
    Connection,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    event,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.associationproxy import AssociationProxy, association_proxy
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, Mapper, declared_attr, mapped_column, relationship

from polar.checkout.payment_methods import get_payment_method_types, get_payment_mode
from polar.config import settings
from polar.custom_field.data import CustomFieldDataMixin
from polar.enums import PaymentProcessor, TaxBehavior, TaxProcessor
from polar.kit.address import (
    CITY_REQUIRED_COUNTRIES,
    POSTAL_CODE_REQUIRED_COUNTRIES,
    STATE_REQUIRED_COUNTRIES,
    Address,
    AddressType,
)
from polar.kit.db.models import OrganizationCreatedAtIndexMixin, RecordModel
from polar.kit.extensions.sqlalchemy.types import StringEnum
from polar.kit.metadata import MetadataColumn, MetadataMixin
from polar.kit.trial import TrialConfigurationMixin, TrialInterval
from polar.kit.utils import utc_now
from polar.models.email_lookup import email_lookup_index
from polar.product.guard import (
    has_future_charges,
    is_discount_applicable,
    is_metered_price,
)
from polar.tax.calculation import TaxBreakdownItem
from polar.tax.tax_id import TaxID, TaxIDType
from polar.ucp.schemas import UCP, UCP_VERSION, get_payment_handlers

from .customer import Customer
from .discount import Discount
from .organization import Organization
from .product import Product
from .product_price import ProductPrice
from .subscription import Subscription

if TYPE_CHECKING:
    from polar.custom_field.attachment import AttachedCustomFieldMixin

    from .checkout_product import CheckoutProduct


def get_expires_at() -> datetime:
    return utc_now() + timedelta(seconds=settings.CHECKOUT_TTL_SECONDS)


class CheckoutStatus(StrEnum):
    open = "open"
    expired = "expired"
    confirmed = "confirmed"
    succeeded = "succeeded"
    failed = "failed"


class CheckoutCustomerBillingAddressFields(TypedDict):
    """
    Deprecated: Use CheckoutBillingAddressFields instead.
    """

    country: bool
    state: bool
    city: bool
    postal_code: bool
    line1: bool
    line2: bool


class BillingAddressFieldMode(StrEnum):
    required = "required"
    optional = "optional"
    disabled = "disabled"


class CheckoutBillingAddressFields(TypedDict):
    country: BillingAddressFieldMode
    state: BillingAddressFieldMode
    city: BillingAddressFieldMode
    postal_code: BillingAddressFieldMode
    line1: BillingAddressFieldMode
    line2: BillingAddressFieldMode


CheckoutAgentChannel = Literal["shared_payment_token"]


class CheckoutAnalyticsMetadata(TypedDict, total=False):
    opened_at: str
    distinct_id: str | None
    agent_channel: CheckoutAgentChannel


US_SHORT_BILLING_ADDRESS_EXPERIMENT = "checkout_us_short_billing_address"


# Payment methods for which the processor requires a full billing address
# to process the payment, regardless of the customer's country.
FULL_BILLING_ADDRESS_PAYMENT_METHODS: frozenset[str] = frozenset({"upi"})
# Countries where checkout shows the full billing address form. Elsewhere,
# only the fields the country requires are shown.
FULL_BILLING_ADDRESS_FORM_COUNTRIES: frozenset[str] = frozenset({"US", "BR"})


def _get_billing_address_field_mode(
    *, required: bool, displayed: bool
) -> BillingAddressFieldMode:
    if required:
        return BillingAddressFieldMode.required
    if displayed:
        return BillingAddressFieldMode.optional
    return BillingAddressFieldMode.disabled


class Checkout(
    TrialConfigurationMixin,
    CustomFieldDataMixin,
    MetadataMixin,
    OrganizationCreatedAtIndexMixin,
    RecordModel,
):
    __tablename__ = "checkouts"
    __table_args__ = (
        email_lookup_index("ix_checkouts_customer_email_lookup", "customer_email"),
        Index(
            "ix_checkouts_created_at_pending_anonymization",
            "created_at",
            postgresql_where="anonymized_at IS NULL AND status = 'expired'",
        ),
        Index(
            "ix_checkouts_customer_id",
            "customer_id",
            postgresql_where="customer_id IS NOT NULL",
        ),
        Index(
            "ix_checkouts_product_id",
            "product_id",
            postgresql_where="product_id IS NOT NULL",
        ),
        {
            "postgresql_with": {
                "autovacuum_vacuum_threshold": 1000,
                "autovacuum_vacuum_scale_factor": 0.01,
                "autovacuum_vacuum_insert_threshold": 1000,
                "autovacuum_vacuum_insert_scale_factor": 0.01,
                "autovacuum_analyze_threshold": 1000,
                "autovacuum_analyze_scale_factor": 0.02,
            }
        },
    )

    payment_processor: Mapped[PaymentProcessor] = mapped_column(
        String, nullable=False, default=PaymentProcessor.stripe, index=True
    )
    status: Mapped[CheckoutStatus] = mapped_column(
        String, nullable=False, default=CheckoutStatus.open, index=True
    )
    client_secret: Mapped[str] = mapped_column(
        String, index=True, nullable=False, unique=True
    )
    expires_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), index=True, nullable=False, default=get_expires_at
    )
    payment_processor_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    payment_method_type: Mapped[str | None] = mapped_column(
        String, nullable=True, default=None
    )
    return_url: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    _success_url: Mapped[str | None] = mapped_column(
        "success_url", String, nullable=True, default=None
    )
    embed_origin: Mapped[str | None] = mapped_column(String, nullable=True)
    locale: Mapped[str | None] = mapped_column(String, nullable=True)

    analytics_metadata: Mapped[CheckoutAnalyticsMetadata | None] = mapped_column(
        JSONB, nullable=True, default=None
    )

    customer_signals: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True, default=None
    )

    allow_discount_codes: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    require_billing_address: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )

    amount: Mapped[int] = mapped_column("amount_v2", BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    seats: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    min_seats: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    max_seats: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)

    units: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    min_units: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    max_units: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)

    net_amount: Mapped[int] = mapped_column("net_amount_v2", BigInteger, nullable=False)
    tax_amount: Mapped[int | None] = mapped_column(
        "tax_amount_v2", BigInteger, nullable=True, default=None
    )
    tax_processor: Mapped[TaxProcessor | None] = mapped_column(
        StringEnum(TaxProcessor), default=None, nullable=True
    )
    tax_breakdown: Mapped[list[TaxBreakdownItem] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True, default=None
    )
    tax_behavior: Mapped[TaxBehavior | None] = mapped_column(
        StringEnum(TaxBehavior), nullable=True, default=None
    )
    tax_processor_id: Mapped[str | None] = mapped_column(
        String, nullable=True, default=None
    )

    # TODO: proper data migration to make it non-nullable
    allow_trial: Mapped[bool | None] = mapped_column(
        Boolean, nullable=True, default=True
    )
    trial_end: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None
    )

    organization_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="cascade"),
        nullable=False,
        index=True,
    )

    @declared_attr
    def organization(cls) -> Mapped["Organization"]:
        return relationship("Organization", lazy="raise")

    product_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("products.id", ondelete="cascade"), nullable=True
    )

    @declared_attr
    def product(cls) -> Mapped[Product | None]:
        return relationship(Product, lazy="raise")

    product_price_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("product_prices.id", ondelete="cascade"), nullable=True
    )

    @declared_attr
    def product_price(cls) -> Mapped[ProductPrice | None]:
        return relationship(ProductPrice, lazy="raise")

    checkout_products: Mapped[list["CheckoutProduct"]] = relationship(
        "CheckoutProduct",
        back_populates="checkout",
        cascade="all, delete-orphan",
        order_by="CheckoutProduct.order",
        lazy="raise",
    )

    products: AssociationProxy[list["Product"]] = association_proxy(
        "checkout_products", "product"
    )

    discount_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("discounts.id", ondelete="set null"), nullable=True
    )

    @declared_attr
    def discount(cls) -> Mapped[Discount | None]:
        return relationship(Discount, lazy="raise")

    customer_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="set null"), nullable=True
    )

    @declared_attr
    def customer(cls) -> Mapped[Customer | None]:
        return relationship(Customer, lazy="raise")

    authorized_customer_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)

    @declared_attr
    def authorized_customer(cls) -> Mapped[Customer | None]:
        return relationship(
            Customer,
            lazy="raise",
            primaryjoin="foreign(Checkout.authorized_customer_id) == Customer.id",
        )

    is_business_customer: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    external_customer_id: Mapped[str | None] = mapped_column(
        String, nullable=True, default=None
    )
    customer_name: Mapped[str | None] = mapped_column(
        String, nullable=True, default=None
    )
    customer_email: Mapped[str | None] = mapped_column(
        String, nullable=True, default=None
    )
    _customer_ip_address: Mapped[str | None] = mapped_column(
        "customer_ip_address", String, nullable=True, default=None
    )
    customer_billing_name: Mapped[str | None] = mapped_column(
        String, nullable=True, default=None
    )
    customer_billing_address: Mapped[Address | None] = mapped_column(
        AddressType, nullable=True, default=None
    )
    customer_tax_id: Mapped[TaxID | None] = mapped_column(
        TaxIDType, nullable=True, default=None
    )
    customer_metadata: Mapped[MetadataColumn]
    anonymized_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None
    )

    # Only set when a checkout is attached to an existing subscription (free-to-paid upgrades).
    # For subscriptions created by the checkout itself, see `Subscription.checkout_id`.
    subscription_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("subscriptions.id", ondelete="set null"),
        nullable=True,
        index=True,
    )

    @declared_attr
    def subscription(cls) -> Mapped[Subscription | None]:
        return relationship(
            Subscription,
            lazy="raise",
            foreign_keys=[cls.subscription_id],  # type: ignore
        )

    @hybrid_property
    def is_expired(self) -> bool:
        return self.expires_at < utc_now()

    @is_expired.inplace.expression
    @classmethod
    def _is_expired_expression(cls) -> ColumnElement[bool]:
        return cls.expires_at < utc_now()

    @hybrid_property
    def customer_ip_address(self) -> str | None:
        return self._customer_ip_address

    @customer_ip_address.inplace.setter
    def _customer_ip_address_setter(self, value: Any | None) -> None:
        self._customer_ip_address = str(value) if value is not None else None

    @property
    def success_url(self) -> str:
        if self._success_url is None:
            return settings.generate_frontend_url(
                f"/checkout/{self.client_secret}/confirmation"
            )
        try:
            return self._success_url.replace("{CHECKOUT_ID}", str(self.id))
        except KeyError, ValueError:
            return self._success_url

    @success_url.setter
    def success_url(self, value: str | None) -> None:
        self._success_url = str(value) if value is not None else None

    @property
    def customer_tax_id_number(self) -> str | None:
        return self.customer_tax_id[0] if self.customer_tax_id is not None else None

    @property
    def discount_amount(self) -> int:
        return (
            self.discount.get_discount_amount(self.amount, self.currency)
            if self.discount
            else 0
        )

    @property
    def total_amount(self) -> int:
        return self.net_amount + (self.tax_amount or 0)

    @property
    def is_discount_applicable(self) -> bool:
        if self.product_prices_currency is None:
            return False
        return any(
            is_discount_applicable(price) for price in self.product_prices_currency
        )

    @property
    def is_free_product_price(self) -> bool:
        if self.product_prices_currency is None:
            return False
        return bool(self.product_prices_currency) and all(
            price.is_free for price in self.product_prices_currency
        )

    @property
    def has_metered_prices(self) -> bool:
        if self.product_prices_currency is None:
            return False
        return any(is_metered_price(price) for price in self.product_prices_currency)

    @property
    def is_payment_required(self) -> bool:
        return self.total_amount > 0 and self.trial_end is None

    @property
    def has_future_charges(self) -> bool:
        if self.product is None or not self.product.is_recurring:
            return False
        return has_future_charges(
            self.product_prices_currency or [], self.amount, self.discount
        )

    @property
    def has_trial_charge(self) -> bool:
        return self.trial_end is not None and self.has_future_charges

    @property
    def is_payment_setup_required(self) -> bool:
        if self.product is None or not self.has_future_charges:
            return False
        if self.trial_end is None:
            return True
        if self.trial_payment_setup_required is not None:
            return self.trial_payment_setup_required
        return self.product.trial_payment_setup_required

    @property
    def should_save_payment_method(self) -> bool:
        return self.product is not None and self.product.is_recurring

    @property
    def ucp(self) -> UCP:
        return UCP(
            version=UCP_VERSION,
            payment_handlers=get_payment_handlers()
            if self.is_payment_required or self.has_trial_charge
            else {},
        )

    @property
    def is_payment_form_required(self) -> bool:
        return self.is_payment_required or self.is_payment_setup_required

    @property
    def payment_method_types(self) -> list[str]:
        return get_payment_method_types(
            mode=get_payment_mode(
                is_payment_required=self.is_payment_required,
                is_payment_setup_required=self.is_payment_setup_required,
            ),
            country=self.customer_billing_address.country
            if self.customer_billing_address
            else None,
            currency=self.currency,
            amount=self.total_amount,
        )

    @property
    def url(self) -> str:
        return settings.generate_frontend_url(f"/checkout/{self.client_secret}")

    @property
    def is_customer_authorized(self) -> bool:
        return (
            self.customer_id is not None
            and self.authorized_customer_id == self.customer_id
        )

    @property
    def customer_session_token(self) -> str | None:
        return getattr(self, "_customer_session_token", None)

    @customer_session_token.setter
    def customer_session_token(self, value: str | None) -> None:
        self._customer_session_token = value

    attached_custom_fields: AssociationProxy[
        Sequence["AttachedCustomFieldMixin"] | None
    ] = association_proxy("product", "attached_custom_fields")

    @property
    def is_billing_address_required(self) -> bool:
        return (
            self.require_billing_address
            or self.is_business_customer
            or self.payment_method_type in FULL_BILLING_ADDRESS_PAYMENT_METHODS
        )

    @property
    def _billing_address_country(self) -> str | None:
        address = self.customer_billing_address
        return address.country if address else None

    @property
    def us_short_billing_address_variant(
        self,
    ) -> Literal["control", "treatment"] | None:
        address = self.customer_billing_address
        is_eligible = (
            settings.is_production()
            and address is not None
            and address.country == "US"
            and address.line1 is None
            and address.city is None
            and not self.is_billing_address_required
        )
        if not is_eligible:
            return None
        key = f"{US_SHORT_BILLING_ADDRESS_EXPERIMENT}:{self.id}".encode()
        return "treatment" if hashlib.sha256(key).digest()[0] % 2 else "control"

    @property
    def _has_short_us_billing_address(self) -> bool:
        return self.us_short_billing_address_variant == "treatment"

    @property
    def customer_billing_address_fields(self) -> CheckoutCustomerBillingAddressFields:
        country = self._billing_address_country
        is_us_with_full_address = (
            country == "US" and not self._has_short_us_billing_address
        )
        require_billing_address = (
            self.is_billing_address_required or is_us_with_full_address
        )
        return {
            "country": True,
            "state": country in STATE_REQUIRED_COUNTRIES,
            "line1": require_billing_address,
            "line2": False,
            "city": require_billing_address or country in CITY_REQUIRED_COUNTRIES,
            "postal_code": require_billing_address
            or country in POSTAL_CODE_REQUIRED_COUNTRIES,
        }

    @property
    def billing_address_fields(self) -> CheckoutBillingAddressFields:
        country = self._billing_address_country
        required_fields = self.customer_billing_address_fields
        is_full_form_country = (
            country in FULL_BILLING_ADDRESS_FORM_COUNTRIES
            and not self._has_short_us_billing_address
        )
        displayed = self.is_billing_address_required or is_full_form_country
        return {
            "country": BillingAddressFieldMode.required,
            "state": _get_billing_address_field_mode(
                required=required_fields["state"], displayed=displayed
            ),
            "line1": _get_billing_address_field_mode(
                required=required_fields["line1"], displayed=displayed
            ),
            "line2": _get_billing_address_field_mode(
                required=False, displayed=displayed
            ),
            "city": _get_billing_address_field_mode(
                required=required_fields["city"], displayed=displayed
            ),
            "postal_code": _get_billing_address_field_mode(
                required=required_fields["postal_code"], displayed=displayed
            ),
        }

    @property
    def active_trial_interval(self) -> TrialInterval | None:
        if not self.allow_trial:
            return None
        if self.product is None or not self.product.is_recurring:
            return None
        return self.trial_interval or self.product.trial_interval

    @property
    def active_trial_interval_count(self) -> int | None:
        if not self.allow_trial:
            return None
        if self.product is None or not self.product.is_recurring:
            return None
        return self.trial_interval_count or self.product.trial_interval_count

    @property
    def description(self) -> str:
        if self.product is not None:
            return f"{self.organization.display_name} — {self.product.name}"
        raise NotImplementedError()

    @property
    def prices(self) -> dict[uuid.UUID, list[ProductPrice]]:
        prices: dict[uuid.UUID, list[ProductPrice]] = {}
        for checkout_product in self.checkout_products:
            if checkout_product.ad_hoc_prices:
                prices[checkout_product.product_id] = checkout_product.ad_hoc_prices
            else:
                prices[checkout_product.product_id] = checkout_product.product.prices
        return prices

    @property
    def product_prices_currency(self) -> list[ProductPrice] | None:
        if self.product_id is None:
            return None
        return [
            price
            for price in self.prices[self.product_id]
            if price.price_currency == self.currency
        ]


@event.listens_for(Checkout, "before_update")
def check_expiration(
    mapper: Mapper[Any], connection: Connection, target: Checkout
) -> None:
    if target.expires_at < utc_now() and target.status == CheckoutStatus.open:
        target.status = CheckoutStatus.expired
