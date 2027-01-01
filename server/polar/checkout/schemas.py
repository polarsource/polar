from datetime import datetime
from typing import Annotated, Any, Literal, Self

from annotated_types import Ge, MaxLen, MinLen
from polar_currency import PresentmentCurrency
from pydantic import (
    MISSING,
    UUID4,
    AliasChoices,
    Discriminator,
    Field,
    IPvAnyAddress,
    Tag,
    computed_field,
    field_validator,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from polar.custom_field.data import (
    CustomFieldDataInputMixin,
    CustomFieldDataOutputMixin,
)
from polar.custom_field.schemas import AttachedCustomField
from polar.customer.schemas.customer import (
    CustomerBillingNameInput,
    CustomerID,
    CustomerNameInput,
    ExternalCustomerID,
)
from polar.discount.schemas import (
    DiscountFixedBase,
    DiscountOnceForeverDurationBase,
    DiscountPercentageBase,
    DiscountRepeatDurationBase,
)
from polar.enums import PaymentProcessor, TaxBehavior
from polar.kit.address import Address, AddressInput
from polar.kit.catalog_reference import CatalogReference
from polar.kit.email import EmailStrDNS
from polar.kit.external_id import ExternalID
from polar.kit.http import SuccessUrl
from polar.kit.locale import Locale
from polar.kit.metadata import (
    METADATA_DESCRIPTION,
    MetadataField,
    MetadataInputMixin,
    MetadataOutputMixin,
)
from polar.kit.schemas import (
    EmptyStrToNone,
    EmptyStrToNoneValidator,
    HttpUrlToStr,
    IDSchema,
    Int32,
    MultipleQueryFilter,
    Schema,
    SetSchemaReference,
    StripValidator,
    TimestampedSchema,
)
from polar.kit.trial import (
    TrialConfigurationInputMixin,
    TrialConfigurationOutputMixin,
    TrialInterval,
)
from polar.kit.versioning import (
    DescriptionSuffix,
    MutuallyExclusive,
    Omissible,
    QuerySchema,
    Version,
)
from polar.models.checkout import (
    CheckoutBillingAddressFields,
    CheckoutCustomerBillingAddressFields,
    CheckoutStatus,
)
from polar.models.discount import DiscountDuration, DiscountType
from polar.models.organization import OrganizationPaymentUnavailableReason
from polar.organization.schemas import OrganizationID, OrganizationPublicBase
from polar.product.schemas import (
    BenefitPublicList,
    ProductBase,
    ProductID,
    ProductMediaList,
    ProductPrice,
    ProductPriceCreateList,
    ProductPriceList,
    ProductVersionOutputMixin,
)
from polar.ucp.schemas import UCP
from polar.version import V2026_10, V2027_01

Amount = Annotated[
    int,
    Field(
        description=(
            "Amount in cents, before discounts and taxes. "
            "Only useful for custom prices, it'll be ignored for fixed and free prices. "
        )
    ),
    Ge(0),  # Allow 0 for free PWYW
]
CustomerEmail = Annotated[
    EmailStrDNS,
    Field(description="Email address of the customer."),
]
CustomerIPAddress = Annotated[
    IPvAnyAddress,
    Field(
        description="IP address of the customer. Used to detect tax location.",
    ),
]
CustomerBillingAddressInput = Annotated[
    AddressInput, Field(description="Billing address of the customer.")
]
CustomerBillingAddress = Annotated[
    Address, Field(description="Billing address of the customer.")
]
SuccessURL = Annotated[
    SuccessUrl | None,
    Field(
        description=(
            "URL where the customer will be redirected after a successful payment."
            "You can add the `checkout_id={CHECKOUT_ID}` query parameter "
            "to retrieve the checkout session id."
        )
    ),
]
ReturnURL = Annotated[
    HttpUrlToStr | None,
    Field(
        description=(
            "When set, a back button will be shown in the checkout "
            "to return to this URL."
        )
    ),
]
EmbedOrigin = Annotated[
    str | None,
    Field(
        description=(
            "If you plan to embed the checkout session, "
            "set this to the Origin of the embedding page. "
            "It'll allow the Polar iframe to communicate with the parent page."
        ),
    ),
]

_payment_method_type_description = (
    "Payment method type selected by the customer in the checkout form, "
    "e.g. `card`, `apple_pay` or `upi`."
)
PaymentMethodTypeInput = Annotated[
    EmptyStrToNone,
    Field(description=_payment_method_type_description),
]

_external_customer_id_description = (
    "ID of the customer in your system. "
    "If a matching customer exists on Polar, the resulting order "
    "will be linked to this customer. "
    "Otherwise, a new customer will be created with this external ID set."
)
_allow_discount_codes_description = (
    "Whether to allow the customer to apply discount codes. "
    "If you apply a discount through `discount_id`, it'll still be applied, "
    "but the customer won't be able to change it."
)
_require_billing_address_description = (
    "Whether to require the customer to fill their full billing address, instead of "
    "just the country. "
    "Customers in the US will always be required to fill their full address, "
    "regardless of this setting. "
    "If you preset the billing address, this setting will be automatically set to "
    "`true`."
)
_allow_trial_description = (
    "Whether to enable the trial period for the checkout session. "
    "If `false`, the trial period will be disabled, even if the selected product "
    "has a trial configured."
)
_is_business_customer_description = (
    "Whether the customer is a business or an individual. "
    "If `true`, the customer will be required to fill their full billing address "
    "and billing name."
)
_customer_metadata_description = METADATA_DESCRIPTION.format(
    heading=(
        "Key-value object allowing you to store additional information "
        "that'll be copied to the created customer."
    )
)
CheckoutCurrency = Annotated[
    PresentmentCurrency,
    Field(
        description=(
            "Currency code of the checkout. "
            "If set, it must be a supported currency and available on the selected product. "
            "If not set, the currency will be inferred from the customer's location, with "
            "fallback to the organization's default currency."
        ),
        examples=["usd"],
    ),
    MinLen(3),
    MaxLen(3),
]


class CheckoutCreateBase(
    CustomFieldDataInputMixin, MetadataInputMixin, TrialConfigurationInputMixin, Schema
):
    """
    Create a new checkout session.

    Metadata set on the checkout will be copied
    to the resulting order and/or subscription.
    """

    discount_id: UUID4 | None = Field(
        default=None, description="ID of the discount to apply to the checkout."
    )
    allow_discount_codes: bool = Field(
        default=True, description=_allow_discount_codes_description
    )
    require_billing_address: bool = Field(
        default=False, description=_require_billing_address_description
    )
    amount: Amount | None = None
    seats: Int32 | None = Field(
        default=None,
        ge=1,
        le=10000,
        description="Predefined number of seats (works with seat-based pricing only)",
    )
    min_seats: Int32 | None = Field(
        default=None,
        ge=1,
        le=10000,
        description=("Minimum number of seats (works with seat-based pricing only)"),
    )
    max_seats: Int32 | None = Field(
        default=None,
        ge=1,
        le=10000,
        description=("Maximum number of seats (works with seat-based pricing only)"),
    )

    units: Int32 | None = Field(
        default=None,
        ge=1,
        description="Predefined number of units (works with unit-based pricing only)",
    )
    min_units: Int32 | None = Field(
        default=None,
        ge=1,
        description=("Minimum number of units (works with unit-based pricing only)"),
    )
    max_units: Int32 | None = Field(
        default=None,
        ge=1,
        description=("Maximum number of units (works with unit-based pricing only)"),
    )

    @model_validator(mode="after")
    def _validate_seat_constraints(self) -> "CheckoutCreateBase":
        if (
            self.min_seats is not None
            and self.max_seats is not None
            and self.min_seats > self.max_seats
        ):
            raise ValueError("min_seats must be less than or equal to max_seats")
        if (
            self.seats is not None
            and self.min_seats is not None
            and self.seats < self.min_seats
        ):
            raise ValueError("seats must be greater than or equal to min_seats")
        if (
            self.seats is not None
            and self.max_seats is not None
            and self.seats > self.max_seats
        ):
            raise ValueError("seats must be less than or equal to max_seats")
        return self

    @model_validator(mode="after")
    def _validate_unit_constraints(self) -> "CheckoutCreateBase":
        if (
            self.min_units is not None
            and self.max_units is not None
            and self.min_units > self.max_units
        ):
            raise ValueError("min_units must be less than or equal to max_units")
        if (
            self.units is not None
            and self.min_units is not None
            and self.units < self.min_units
        ):
            raise ValueError("units must be greater than or equal to min_units")
        if (
            self.units is not None
            and self.max_units is not None
            and self.units > self.max_units
        ):
            raise ValueError("units must be less than or equal to max_units")
        return self

    allow_trial: bool = Field(default=True, description=_allow_trial_description)
    customer_id: Annotated[
        UUID4 | None,
        DescriptionSuffix(
            "Can't be combined with `external_customer_id`.",
            starting_from=V2027_01,
        ),
    ] = Field(
        default=None,
        description=(
            "ID of an existing customer in the organization. "
            "The customer data will be pre-filled in the checkout form. "
            "The resulting order will be linked to this customer."
        ),
    )
    is_business_customer: bool = Field(
        default=False, description=_is_business_customer_description
    )
    external_customer_id: Annotated[
        str | None,
        DescriptionSuffix(
            "Can't be combined with `customer_id`.", starting_from=V2027_01
        ),
    ] = Field(
        default=None,
        description=_external_customer_id_description,
        validation_alias=AliasChoices("external_customer_id", "customer_external_id"),
    )
    customer_name: CustomerNameInput | None = None
    customer_email: CustomerEmail | None = None
    customer_ip_address: CustomerIPAddress | None = None
    customer_billing_name: CustomerBillingNameInput | None = None
    customer_billing_address: CustomerBillingAddressInput | None = None
    customer_tax_id: Annotated[str | None, EmptyStrToNoneValidator] = None
    customer_metadata: MetadataField = Field(
        default_factory=dict, description=_customer_metadata_description
    )
    subscription_id: UUID4 | None = Field(
        default=None,
        description=(
            "ID of a subscription to upgrade. It must be on a free pricing. "
            "If checkout is successful, metadata set on this checkout "
            "will be copied to the subscription, and existing keys will be overwritten."
        ),
    )
    success_url: SuccessURL = None
    return_url: ReturnURL = None
    embed_origin: EmbedOrigin = None
    locale: Locale | None = None


class CheckoutPriceCreate(CheckoutCreateBase):
    """
    Create a new checkout session from a product price.

    **Deprecated**: Use `CheckoutProductsCreate` instead.

    Metadata set on the checkout will be copied
    to the resulting order and/or subscription.
    """

    product_price_id: UUID4 = Field(description="ID of the product price to checkout.")


class CheckoutProductCreate(CheckoutCreateBase):
    """
    Create a new checkout session from a product.

    **Deprecated**: Use `CheckoutProductsCreate` instead.

    Metadata set on the checkout will be copied
    to the resulting order and/or subscription.
    """

    currency: CheckoutCurrency | None = None
    product_id: UUID4 = Field(
        description=(
            "ID of the product to checkout. First available price will be selected."
        )
    )


CHECKOUT_PRICES_DESCRIPTION = (
    "Optional mapping of product IDs to a list of ad-hoc prices to create for that product. "
    "If not set, catalog prices of the product will be used."
)


class CheckoutProductsCreate(CheckoutCreateBase):
    """
    Create a new checkout session from a list of products.
    Customers will be able to switch between those products.

    Metadata set on the checkout will be copied
    to the resulting order and/or subscription.
    """

    currency: CheckoutCurrency | None = None
    products: list[UUID4] = Field(
        description=(
            "List of product IDs available to select at that checkout. "
            "The first one will be selected by default."
        ),
        min_length=1,
    )

    @field_validator("products")
    @classmethod
    def products_must_be_unique(cls, v: list[UUID4]) -> list[UUID4]:
        if len(v) != len(set(v)):
            raise ValueError("Product IDs must be unique.")
        return v

    prices: dict[UUID4, ProductPriceCreateList] | None = Field(
        default=None, description=CHECKOUT_PRICES_DESCRIPTION
    )


class CheckoutProductsExternalCreate(CheckoutCreateBase):
    """
    Create a new checkout session from a list of products,
    referenced by their external ID.
    Customers will be able to switch between those products.

    Metadata set on the checkout will be copied
    to the resulting order and/or subscription.
    """

    currency: CheckoutCurrency | None = None
    external_products: list[Annotated[str, CatalogReference("products")]] = Field(
        description=(
            "List of product external IDs available to select at that checkout. "
            "The first one will be selected by default."
        ),
        min_length=1,
    )

    @model_validator(mode="before")
    @classmethod
    def _reject_products(cls, data: Any) -> Any:
        if isinstance(data, dict) and "products" in data:
            raise ValueError("products and external_products are mutually exclusive.")
        return data

    @field_validator("external_products")
    @classmethod
    def external_products_must_be_unique(cls, v: list[str]) -> list[str]:
        if len(v) != len(set(v)):
            raise ValueError("Product external IDs must be unique.")
        return v

    prices: (
        dict[
            Annotated[str, CatalogReference("products")],
            ProductPriceCreateList,
        ]
        | None
    ) = Field(
        default=None,
        description=(
            "Optional mapping of product external IDs to a list of ad-hoc prices "
            "to create for that product. "
            "If not set, catalog prices of the product will be used."
        ),
    )


def _checkout_create_discriminator(v: Any) -> str:
    if isinstance(v, dict):
        return "external" if "external_products" in v else "products"
    return "external" if isinstance(v, CheckoutProductsExternalCreate) else "products"


CheckoutCreate = Annotated[
    Annotated[CheckoutProductsCreate, Tag("products")]
    | Annotated[CheckoutProductsExternalCreate, Tag("external")],
    Discriminator(_checkout_create_discriminator),
    MutuallyExclusive(
        ("customer_id",),
        ("external_customer_id", "customer_external_id"),
        starting_from=V2027_01,
    ),
    SetSchemaReference("CheckoutCreate"),
]


class CheckoutUpdateBase(CustomFieldDataInputMixin, Schema):
    product_id: Omissible[UUID4] = Field(
        default=MISSING,
        description=(
            "ID of the product to checkout. "
            "Must be present in the checkout's product list."
        ),
    )
    amount: Omissible[Amount] = MISSING
    seats: Omissible[Int32] = Field(
        default=MISSING,
        ge=1,
        le=10000,
        description="Number of seats for seat-based pricing.",
    )
    units: Omissible[Int32] = Field(
        default=MISSING,
        ge=1,
        description="Number of units for unit-based pricing.",
    )
    is_business_customer: Omissible[bool] = MISSING
    customer_name: Omissible[CustomerNameInput | None] = MISSING
    customer_email: Omissible[CustomerEmail | None] = MISSING
    customer_billing_name: Omissible[CustomerBillingNameInput | None] = MISSING
    customer_billing_address: Omissible[CustomerBillingAddressInput] = MISSING
    customer_tax_id: Annotated[Omissible[str | None], EmptyStrToNoneValidator] = MISSING
    locale: Omissible[Locale | None] = MISSING


class CheckoutUpdate(
    MetadataInputMixin, TrialConfigurationInputMixin, CheckoutUpdateBase
):
    """Update an existing checkout session using an access token."""

    external_product_id: Annotated[
        Omissible[Annotated[ExternalID, CatalogReference("products")]],
        Version(starting_from=V2027_01),
        Field(
            description=(
                "ID in your system of the product to checkout. "
                "Must be present in the checkout's product list. "
                "Can't be combined with `product_id`."
            ),
            examples=["ext_1337"],
        ),
    ] = MISSING
    currency: Omissible[CheckoutCurrency] = MISSING
    discount_id: Omissible[UUID4 | None] = Field(
        default=MISSING, description="ID of the discount to apply to the checkout."
    )
    allow_discount_codes: Omissible[bool] = Field(
        default=MISSING, description=_allow_discount_codes_description
    )
    require_billing_address: Omissible[bool] = Field(
        default=MISSING, description=_require_billing_address_description
    )
    allow_trial: Omissible[bool] = Field(
        default=MISSING, description=_allow_trial_description
    )
    customer_ip_address: Omissible[CustomerIPAddress | None] = MISSING
    customer_metadata: Omissible[MetadataField] = Field(
        default=MISSING, description=_customer_metadata_description
    )
    success_url: Omissible[SuccessURL] = MISSING
    return_url: Omissible[ReturnURL] = MISSING
    embed_origin: Omissible[EmbedOrigin] = MISSING

    @model_validator(mode="after")
    def _validate_product_reference(self) -> Self:
        if self.product_id is not MISSING and self.external_product_id is not MISSING:
            raise ValueError("product_id and external_product_id can't be set together")
        return self


class CheckoutUpdatePublic(CheckoutUpdateBase):
    """Update an existing checkout session using the client secret."""

    payment_method_type: Omissible[PaymentMethodTypeInput] = MISSING
    discount_code: Omissible[Annotated[str, StripValidator] | None] = Field(
        default=MISSING, description="Discount code to apply to the checkout."
    )

    allow_trial: Omissible[Literal[False]] = Field(
        default=MISSING,
        description=(
            "Disable the trial period for the checkout session. "
            "It's mainly useful when the trial is blocked because the customer "
            "already redeemed one."
        ),
    )


class CheckoutConfirmBase(CheckoutUpdatePublic): ...


class CheckoutConfirmStripe(CheckoutConfirmBase):
    """Confirm a checkout session using a Stripe confirmation token."""

    confirmation_token_id: Omissible[str] = Field(
        MISSING,
        description=(
            "ID of the Stripe confirmation token. "
            "Required for fixed prices and custom prices."
        ),
    )


class CheckoutConfirmSharedPaymentToken(CheckoutConfirmBase):
    """
    Confirm a checkout session using a Stripe shared payment token granted by an agent.

    Subscriptions require a recurring token matching the product's interval and
    currency, which is then charged on every renewal. On a trial, the token is
    first charged when the trial ends. Not supported for free checkouts.
    """

    shared_payment_token_id: str = Field(
        pattern=r"^spt_[A-Za-z0-9_]+$",
        description="ID of the Stripe shared payment token (`spt_...`).",
    )
    confirmation_token_id: SkipJsonSchema[None] = None


def get_checkout_confirm_discriminator_value(v: Any) -> str:
    if isinstance(v, dict):
        shared_payment_token_id = v.get("shared_payment_token_id")
    else:
        shared_payment_token_id = getattr(v, "shared_payment_token_id", None)
    return "shared_payment_token" if shared_payment_token_id is not None else "stripe"


CheckoutConfirm = Annotated[
    Annotated[CheckoutConfirmStripe, Tag("stripe")]
    | Annotated[CheckoutConfirmSharedPaymentToken, Tag("shared_payment_token")],
    Discriminator(get_checkout_confirm_discriminator_value),
    SetSchemaReference("CheckoutConfirm"),
]


class CheckoutOpened(Schema):
    """Schema for marking a checkout as opened."""

    distinct_id: str | None = Field(
        default=None,
        description="PostHog distinct ID from the frontend for session reconciliation.",
    )


class CheckoutBase(CustomFieldDataOutputMixin, TimestampedSchema, IDSchema):
    payment_processor: PaymentProcessor = Field(description="Payment processor used.")
    status: CheckoutStatus = Field(
        description="""
        Status of the checkout session.

        - Open: the checkout session was opened.
        - Expired: the checkout session was expired and is no more accessible.
        - Confirmed: the user on the checkout session clicked Pay. This is not indicative of the payment's success status.
        - Failed: the checkout definitely failed for technical reasons and cannot be retried. In most cases, this state is never reached.
        - Succeeded: the payment on the checkout was performed successfully.
        """
    )
    client_secret: str = Field(
        description=(
            "Client secret used to update and complete "
            "the checkout session from the client."
        )
    )
    url: str = Field(
        description="URL where the customer can access the checkout session."
    )
    expires_at: datetime = Field(
        description="Expiration date and time of the checkout session."
    )
    success_url: str = Field(
        description=(
            "URL where the customer will be redirected after a successful payment."
        )
    )
    return_url: str | None = Field(
        description=(
            "When set, a back button will be shown in the checkout "
            "to return to this URL."
        )
    )
    embed_origin: str | None = Field(
        description=(
            "When checkout is embedded, "
            "represents the Origin of the page embedding the checkout. "
            "Used as a security measure to send messages only to the embedding page."
        )
    )
    amount: int = Field(description="Amount in cents, before discounts and taxes.")
    seats: int | None = Field(
        default=None,
        description="Predefined number of seats (works with seat-based pricing only)",
    )
    min_seats: int | None = Field(
        default=None,
        description=("Minimum number of seats (works with seat-based pricing only)"),
    )
    max_seats: int | None = Field(
        default=None,
        description=("Maximum number of seats (works with seat-based pricing only)"),
    )
    units: int | None = Field(
        description="Predefined number of units (works with unit-based pricing only)",
    )
    min_units: int | None = Field(
        description=("Minimum number of units (works with unit-based pricing only)"),
    )
    max_units: int | None = Field(
        description=("Maximum number of units (works with unit-based pricing only)"),
    )
    discount_amount: int = Field(description="Discount amount in cents.")
    net_amount: int = Field(
        description="Amount in cents, after discounts but before taxes."
    )
    tax_amount: int | None = Field(
        description=(
            "Sales tax amount in cents. "
            "If `null`, it means there is no enough information yet to calculate it."
        )
    )
    tax_behavior: TaxBehavior | None = Field(
        description=(
            "Tax behavior of the checkout. "
            "`inclusive` means the price includes tax, "
            "`exclusive` means tax is added on top. "
            "If `null`, tax is not yet calculated."
        )
    )
    total_amount: int = Field(description="Amount in cents, after discounts and taxes.")
    currency: str = Field(description="Currency code of the checkout session.")

    allow_trial: bool | None = Field(description=_allow_trial_description)
    active_trial_interval: TrialInterval | None = Field(
        description=(
            "Interval unit of the trial period, if any. "
            "This value is either set from the checkout, if `trial_interval` is set, "
            "or from the selected product."
        )
    )
    active_trial_interval_count: int | None = Field(
        description=(
            "Number of interval units of the trial period, if any. "
            "This value is either set from the checkout, if `trial_interval_count` "
            "is set, or from the selected product."
        )
    )
    trial_end: datetime | None = Field(
        description="End date and time of the trial period, if any."
    )

    organization_id: UUID4 = Field(
        description="ID of the organization owning the checkout session."
    )
    product_id: UUID4 | None = Field(description="ID of the product to checkout.")
    product_price_id: Annotated[UUID4 | None, Version(up_to=V2026_10)] = Field(
        description="ID of the product price to checkout.", deprecated=True
    )
    discount_id: UUID4 | None = Field(
        description="ID of the discount applied to the checkout."
    )
    allow_discount_codes: bool = Field(description=_allow_discount_codes_description)
    require_billing_address: bool = Field(
        description=_require_billing_address_description
    )
    is_discount_applicable: bool = Field(
        description=(
            "Whether the discount is applicable to the checkout. "
            "Typically, free and custom prices are not discountable."
        )
    )
    is_free_product_price: bool = Field(
        description="Whether the product price is free, regardless of discounts."
    )
    is_payment_required: bool = Field(
        description=(
            "Whether the checkout requires payment, e.g. in case of free products "
            "or discounts that cover the total amount."
        )
    )
    is_payment_setup_required: bool = Field(
        description=(
            "Whether the checkout requires setting up a payment method, "
            "regardless of the amount, e.g. subscriptions that have first free cycles."
        )
    )
    is_payment_form_required: bool = Field(
        description=(
            "Whether the checkout requires a payment form, "
            "whether because of a payment or payment method setup."
        )
    )

    customer_id: UUID4 | None
    is_business_customer: bool = Field(description=_is_business_customer_description)
    customer_name: str | None = Field(description="Name of the customer.")
    customer_email: str | None = Field(description="Email address of the customer.")
    customer_ip_address: CustomerIPAddress | None
    customer_billing_name: str | None
    customer_billing_address: CustomerBillingAddress | None
    customer_tax_id: str | None = Field(
        validation_alias=AliasChoices("customer_tax_id_number", "customer_tax_id")
    )
    locale: str | None = None
    payment_method_type: str | None = Field(
        description=_payment_method_type_description
    )

    payment_processor_metadata: dict[str, str]

    customer_billing_address_fields: Annotated[
        SkipJsonSchema[CheckoutCustomerBillingAddressFields], Version(up_to=V2026_10)
    ] = Field(
        deprecated="Use `billing_address_fields` instead.",
    )
    billing_address_fields: CheckoutBillingAddressFields = Field(
        description=(
            "Determine which billing address fields "
            "should be disabled, optional or required in the checkout form."
        )
    )

    @computed_field(
        exclude_if=Version(up_to=V2026_10).exclude_if, deprecated="Use `net_amount`."
    )
    def subtotal_amount(self) -> SkipJsonSchema[int | None]:
        return self.net_amount


class CheckoutOrganization(OrganizationPublicBase):
    has_hosted_portal: Annotated[bool, Version(starting_from=V2027_01)] = Field(
        description="Whether this organization has a Polar-hosted customer portal."
    )
    checkout_localization_enabled: Annotated[bool, Version(starting_from=V2027_01)] = (
        Field(
            description="Whether this organization has checkout localization enabled."
        )
    )
    payment_ready: Annotated[bool, Version(starting_from=V2027_01)] = Field(
        validation_alias="can_accept_payments",
        description="Whether the organization can accept payments.",
    )
    payment_unavailable_reason: Annotated[
        OrganizationPaymentUnavailableReason | None,
        Version(starting_from=V2027_01),
    ] = Field(description="Why the organization can't accept payments.")


class CheckoutProduct(ProductVersionOutputMixin, ProductBase):
    """Product data for a checkout session."""

    prices: ProductPriceList
    benefits: BenefitPublicList
    medias: ProductMediaList


class CheckoutDiscountBase(IDSchema):
    name: str
    type: DiscountType
    duration: DiscountDuration
    code: str | None


class CheckoutDiscountFixedOnceForeverDuration(
    CheckoutDiscountBase, DiscountFixedBase, DiscountOnceForeverDurationBase
):
    """Schema for a fixed amount discount that is applied once or forever."""


class CheckoutDiscountFixedRepeatDuration(
    CheckoutDiscountBase, DiscountFixedBase, DiscountRepeatDurationBase
):
    """
    Schema for a fixed amount discount that is applied on every invoice
    for a certain number of months.
    """


class CheckoutDiscountPercentageOnceForeverDuration(
    CheckoutDiscountBase, DiscountPercentageBase, DiscountOnceForeverDurationBase
):
    """Schema for a percentage discount that is applied once or forever."""


class CheckoutDiscountPercentageRepeatDuration(
    CheckoutDiscountBase, DiscountPercentageBase, DiscountRepeatDurationBase
):
    """
    Schema for a percentage discount that is applied on every invoice
    for a certain number of months.
    """


def get_discount_discriminator_value(v: Any) -> str:
    if isinstance(v, dict):
        type = v["type"]
        duration = v["duration"]
    else:
        type = getattr(v, "type")
        duration = getattr(v, "duration")
    duration_tag = (
        "once_forever"
        if duration in {DiscountDuration.once, DiscountDuration.forever}
        else "repeat"
    )
    return f"{type}.{duration_tag}"


CheckoutDiscount = Annotated[
    Annotated[CheckoutDiscountFixedOnceForeverDuration, Tag("fixed.once_forever")]
    | Annotated[CheckoutDiscountFixedRepeatDuration, Tag("fixed.repeat")]
    | Annotated[
        CheckoutDiscountPercentageOnceForeverDuration, Tag("percentage.once_forever")
    ]
    | Annotated[CheckoutDiscountPercentageRepeatDuration, Tag("percentage.repeat")],
    Discriminator(get_discount_discriminator_value),
]


class Checkout(MetadataOutputMixin, TrialConfigurationOutputMixin, CheckoutBase):
    """Checkout session data retrieved using an access token."""

    external_customer_id: str | None = Field(
        description=_external_customer_id_description,
        validation_alias=AliasChoices("external_customer_id", "customer_external_id"),
    )
    customer_external_id: Annotated[
        SkipJsonSchema[str | None], Version(up_to=V2026_10)
    ] = Field(
        validation_alias=AliasChoices("external_customer_id", "customer_external_id"),
        deprecated="Use `external_customer_id` instead.",
    )
    products: list[CheckoutProduct] = Field(
        description="List of products available to select."
    )
    product: CheckoutProduct | None = Field(description="Product selected to checkout.")
    product_price: ProductPrice | None = Field(
        description="Price of the selected product.", deprecated=True
    )
    prices: dict[UUID4, ProductPriceList] | None = Field(
        description=("Mapping of product IDs to their list of prices.")
    )
    discount: CheckoutDiscount | None
    subscription_id: UUID4 | None
    attached_custom_fields: list[AttachedCustomField] | None
    customer_metadata: dict[str, str | int | bool]


class CheckoutPublic(CheckoutBase):
    """Checkout session data retrieved using the client secret."""

    products: list[CheckoutProduct] = Field(
        description="List of products available to select."
    )
    product: CheckoutProduct | None = Field(description="Product selected to checkout.")
    product_price: ProductPrice | None = Field(
        description="Price of the selected product.", deprecated=True
    )
    prices: dict[UUID4, ProductPriceList] | None = Field(
        description=("Mapping of product IDs to their list of prices.")
    )
    discount: CheckoutDiscount | None
    organization: CheckoutOrganization
    attached_custom_fields: list[AttachedCustomField] | None
    payment_method_types: Annotated[
        list[str],
        Version(starting_from=V2027_01),
        Field(description="Payment method types to offer in the payment form."),
    ]
    ucp: Annotated[UCP, Version(starting_from=V2027_01)]


class CheckoutPublicConfirmed(CheckoutPublic):
    """
    Checkout session data retrieved using the client secret after confirmation.

    It contains a customer session token to retrieve order information
    right after the checkout.
    """

    status: Literal[CheckoutStatus.confirmed]
    customer_session_token: str | None


class CheckoutEmbedPolicy(Schema):
    """The `frame-ancestors` sources admitting the hosts allowed to embed."""

    frame_ancestors: list[str]


class CheckoutListParams(QuerySchema):
    organization_id: MultipleQueryFilter[OrganizationID] | None = Field(
        None, title="OrganizationID Filter", description="Filter by organization ID."
    )
    product_id: MultipleQueryFilter[ProductID] | None = Field(
        None, title="ProductID Filter", description="Filter by product ID."
    )
    external_product_id: Annotated[
        MultipleQueryFilter[Annotated[str, CatalogReference("products")]] | None,
        Version(starting_from=V2027_01),
    ] = Field(
        None,
        title="ExternalProductID Filter",
        description="Filter by product external ID.",
    )
    customer_id: MultipleQueryFilter[CustomerID] | None = Field(
        None, title="CustomerID Filter", description="Filter by customer ID."
    )
    external_customer_id: MultipleQueryFilter[ExternalCustomerID] | None = Field(
        None,
        title="ExternalCustomerID Filter",
        description="Filter by customer external ID.",
    )
    status: MultipleQueryFilter[CheckoutStatus] | None = Field(
        None,
        title="Status Filter",
        description="Filter by checkout session status.",
    )
    query: str | None = Field(None, description="Filter by customer email.")
    created_after: Annotated[datetime | None, Version(starting_from=V2027_01)] = Field(
        None,
        description="Only include checkout sessions created after this date.",
    )
    created_before: Annotated[datetime | None, Version(starting_from=V2027_01)] = Field(
        None,
        description="Only include checkout sessions created before this date.",
    )
