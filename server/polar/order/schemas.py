from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Self

from fastapi import Path
from polar_currency import format_currency
from pydantic import (
    MISSING,
    UUID4,
    AliasChoices,
    AliasPath,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    Tag,
    computed_field,
    field_serializer,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from polar.custom_field.data import (
    CustomFieldDataInputMixin,
    CustomFieldDataOutputMixin,
)
from polar.customer.schemas.customer import CustomerBase, CustomerID, ExternalCustomerID
from polar.discount.schemas import DiscountMinimal
from polar.enums import SubscriptionProrationBehavior, TaxBehavior
from polar.exceptions import ResourceNotFound
from polar.kit.address import Address, AddressInput
from polar.kit.catalog_reference import CatalogReference
from polar.kit.external_id import ExternalID
from polar.kit.metadata import MetadataInputMixin, MetadataOutputMixin
from polar.kit.schemas import (
    EmptyStrToNoneValidator,
    IDSchema,
    Int32,
    MergeJSONSchema,
    MultipleQueryFilter,
    Schema,
    TimestampedSchema,
    empty_str_to_none,
)
from polar.kit.versioning import Omissible, QuerySchema, Version
from polar.models import Order as OrderModel
from polar.models import OrderItem
from polar.models.order import (
    OrderBillingReason,
    OrderBillingReasonInternal,
    OrderStatus,
)
from polar.models.product import ProductBillingType
from polar.organization.schemas import OrganizationID
from polar.product.guard import is_metered_price
from polar.product.schemas import (
    ProductBase,
    ProductID,
    ProductPrice,
    ProductVersionOutputMixin,
)
from polar.subscription.schemas import (
    SubscriptionBase,
    SubscriptionID,
    SubscriptionPreviewChange,
)
from polar.tax.tax_id import TaxID
from polar.version import V2026_10, V2027_01

OrderID = Annotated[UUID4, Path(description="The order ID.")]

OrderNotFound = {
    "description": "Order not found.",
    "model": ResourceNotFound.schema(),
}


class OrderBase(TimestampedSchema, IDSchema):
    status: OrderStatus = Field(examples=["paid"])
    paid: bool = Field(
        description="Whether the order has been paid for.", examples=[True]
    )
    subtotal_amount: int = Field(
        description="Amount in cents, before discounts and taxes.", examples=[10000]
    )
    discount_amount: int = Field(
        description="Discount amount in cents.", examples=[1000]
    )
    net_amount: int = Field(
        description="Amount in cents, after discounts but before taxes.",
        examples=[9000],
    )

    tax_amount: int = Field(description="Sales tax amount in cents.", examples=[720])
    tax_behavior: Annotated[TaxBehavior | None, Version(starting_from=V2027_01)] = (
        Field(
            description=(
                "Tax behavior of the order. "
                "`inclusive` means the price includes tax, "
                "`exclusive` means tax is added on top. "
                "`null` if tax was not calculated."
            )
        )
    )
    total_amount: int = Field(
        description="Amount in cents, after discounts and taxes.", examples=[9720]
    )

    applied_balance_amount: int = Field(
        description=(
            "Customer's balance amount applied to this invoice. "
            "Can increase the total amount paid, if the customer has a negative balance, "
            " or decrease it, if the customer has a positive balance."
            "Amount in cents."
        ),
        examples=[0],
    )
    due_amount: int = Field(
        description="Amount in cents that is due for this order.", examples=[0]
    )
    refunded_amount: int = Field(description="Amount refunded in cents.", examples=[0])
    refunded_tax_amount: int = Field(
        description="Sales tax refunded in cents.", examples=[0]
    )
    currency: str = Field(examples=["usd"])
    billing_reason: OrderBillingReasonInternal
    billing_name: str | None = Field(
        description="The name of the customer that should appear on the invoice. "
    )
    billing_address: Address | None
    tax_id: Annotated[TaxID | None, Version(starting_from=V2027_01)]

    @field_serializer("billing_reason")
    def serialize_billing_reason(
        self, value: OrderBillingReasonInternal
    ) -> OrderBillingReason:
        return OrderBillingReasonInternal.to_public(value)

    invoice_number: str | None = Field(
        description=(
            "The invoice number associated with this order. "
            "`null` while the order is in `draft` status; assigned at finalize."
        )
    )
    is_invoice_generated: bool = Field(
        description="Whether an invoice has been generated for this order."
    )

    receipt_number: str | None = Field(
        description=(
            "The receipt number for this order. "
            "Set once the order is paid for organizations with receipts enabled. "
            "When set, a downloadable receipt PDF can be obtained via the receipt endpoint."
        ),
    )

    seats: int | None = Field(
        None, description="Number of seats purchased (for seat-based one-time orders)."
    )
    units: int | None = Field(
        description="Number of units purchased (for unit-based pricing)."
    )

    customer_id: UUID4
    product_id: UUID4 | None
    product_price_id: Annotated[
        SkipJsonSchema[UUID4 | None], Version(up_to=V2026_10)
    ] = Field(
        deprecated="Use `items` instead.",
        validation_alias=AliasChoices(
            # Validate from stored webhook payload
            "product_price_id",
            # Validate from ORM model
            "legacy_product_price_id",
        ),
    )
    discount_id: UUID4 | None
    subscription_id: UUID4 | None
    checkout_id: UUID4 | None
    next_payment_attempt_at: datetime | None = Field(
        None,
        description=(
            "When the next automatic payment retry is scheduled. "
            "`null` if the order is not in dunning or all retries have been exhausted."
        ),
    )

    @computed_field(
        exclude_if=Version(up_to=V2026_10).exclude_if,
        description="Amount in cents, after discounts but before taxes.",
        deprecated=(
            "Use `net_amount`. "
            "It has the same value and meaning, but the name is more descriptive."
        ),
    )
    def amount(self) -> SkipJsonSchema[int]:
        return self.net_amount

    @computed_field(
        exclude_if=Version(up_to=V2026_10).exclude_if,
        deprecated="Use `applied_balance_amount`.",
    )
    def from_balance_amount(self) -> SkipJsonSchema[int]:
        return self.applied_balance_amount

    @computed_field(
        description=(
            "Amount in cents that can still be refunded (net, before taxes). "
            "Accounts for any applied customer balance and previous refunds."
        ),
        examples=[9000],
    )
    def refundable_amount(self) -> int:
        return max(
            0, self.net_amount + self.applied_balance_amount - self.refunded_amount
        )

    @computed_field(
        description=(
            "Sales tax in cents that would be refunded if the full refundable "
            "amount is refunded."
        ),
        examples=[720],
    )
    def refundable_tax_amount(self) -> int:
        return max(0, self.tax_amount - self.refunded_tax_amount)

    def get_amount_display(self) -> str:
        return format_currency(self.net_amount, self.currency)

    def get_refunded_amount_display(self) -> str:
        return format_currency(self.refunded_amount, self.currency)


class OrderCustomer(CustomerBase): ...


class OrderUser(Schema):
    id: UUID4 = Field(
        validation_alias=AliasChoices(
            # Validate from ORM model
            "legacy_user_id",
            # Validate from stored webhook payload
            "id",
        )
    )
    email: str | None = None
    public_name: str = Field(
        validation_alias=AliasChoices(
            # Validate from ORM model
            "legacy_user_public_name",
            # Validate from stored webhook payload
            "public_name",
        )
    )
    avatar_url: str | None = Field(None)
    github_username: str | None = Field(None)


class OrderProduct(ProductVersionOutputMixin, ProductBase, MetadataOutputMixin): ...


OrderDiscount = Annotated[DiscountMinimal, MergeJSONSchema({"title": "OrderDiscount"})]


class OrderSubscription(SubscriptionBase, MetadataOutputMixin):
    user_id: Annotated[SkipJsonSchema[UUID4], Version(up_to=V2026_10)] = Field(
        validation_alias=AliasChoices(
            # Validate from stored webhook payload
            "user_id",
            # Validate from ORM model
            AliasPath("customer", "legacy_user_id"),
        ),
        deprecated="Use `customer_id`.",
    )


class OrderItemSchema(IDSchema, TimestampedSchema):
    """
    An order line item.
    """

    label: str = Field(
        description="Description of the line item charge.", examples=["Pro Plan"]
    )
    amount: int = Field(
        description="Amount in cents, before discounts and taxes.", examples=[10000]
    )
    tax_amount: int = Field(description="Sales tax amount in cents.", examples=[720])
    proration: bool = Field(
        description="Whether this charge is due to a proration.", examples=[False]
    )
    product_price_id: UUID4 | None = Field(description="Associated price ID, if any.")
    start_timestamp: datetime | None = Field(
        description="Start of the period covered by this line item, if any."
    )
    end_timestamp: datetime | None = Field(
        description="End of the period covered by this line item, if any."
    )


class Order(CustomFieldDataOutputMixin, MetadataOutputMixin, OrderBase):
    platform_fee_amount: int = Field(
        description="Platform fee amount in cents.", examples=[500]
    )
    platform_fee_currency: str | None = Field(
        description="Currency of the platform fee.", examples=["usd"]
    )
    customer: OrderCustomer
    user_id: Annotated[SkipJsonSchema[UUID4], Version(up_to=V2026_10)] = Field(
        validation_alias=AliasChoices(
            # Validate from stored webhook payload
            "user_id",
            # Validate from ORM model
            AliasPath("customer", "legacy_user_id"),
        ),
        deprecated="Use `customer_id`.",
    )
    user: Annotated[SkipJsonSchema[OrderUser], Version(up_to=V2026_10)] = Field(
        validation_alias=AliasChoices(
            # Validate from stored webhook payload
            "user",
            # Validate from ORM model
            "customer",
        ),
        deprecated="Use `customer`.",
    )
    product: OrderProduct | None
    product_price: Annotated[
        SkipJsonSchema[ProductPrice | None], Version(up_to=V2026_10)
    ] = Field(
        deprecated="Use `items` instead.",
        validation_alias=AliasChoices(
            # Validate from stored webhook payload
            "product_price",
            # Validate from ORM model
            "legacy_product_price",
        ),
    )
    discount: OrderDiscount | None
    subscription: OrderSubscription | None
    items: list[OrderItemSchema] = Field(description="Line items composing the order.")
    description: str = Field(
        description="A summary description of the order.", examples=["Pro Plan"]
    )


class OrderPreviewItemType(StrEnum):
    recurring = "recurring"
    metered = "metered"
    proration = "proration"


class OrderPreviewItem(Schema):
    """A line item of an order preview."""

    label: str = Field(
        description="Description of the line item charge.", examples=["Pro Plan"]
    )
    amount: int = Field(
        description="Amount in cents, before discounts and taxes.", examples=[10000]
    )
    tax_amount: int = Field(description="Sales tax amount in cents.", examples=[0])
    proration: bool = Field(
        description="Whether this charge is due to a proration.", examples=[False]
    )
    type: OrderPreviewItemType = Field(
        description=(
            "Kind of charge: `proration` for a proration, `metered` for metered "
            "usage, `recurring` for any other charge."
        )
    )
    product_price_id: UUID4 | None = Field(description="Associated price ID, if any.")
    start_timestamp: datetime | None = Field(
        description="Start of the period covered by this line item, if any."
    )
    end_timestamp: datetime | None = Field(
        description="End of the period covered by this line item, if any."
    )

    @classmethod
    def from_order_item(cls, item: OrderItem) -> Self:
        price = item.product_price
        if item.proration:
            item_type = OrderPreviewItemType.proration
        elif price is not None and is_metered_price(price):
            item_type = OrderPreviewItemType.metered
        else:
            item_type = OrderPreviewItemType.recurring
        return cls(
            label=item.label,
            amount=item.amount,
            tax_amount=item.tax_amount,
            proration=item.proration,
            type=item_type,
            product_price_id=price.id if price is not None else None,
            start_timestamp=item.start_timestamp,
            end_timestamp=item.end_timestamp,
        )


class OrderPreview(Schema):
    """An order that would be created, without being saved."""

    billing_reason: OrderBillingReasonInternal
    billed_at: datetime = Field(description="When the order would be created.")
    currency: str = Field(examples=["usd"])
    subtotal_amount: int = Field(
        description="Amount in cents, before discounts and taxes.", examples=[10000]
    )
    discount_amount: int = Field(
        description="Discount amount in cents.", examples=[1000]
    )
    net_amount: int = Field(
        description="Amount in cents, after discounts but before taxes.",
        examples=[9000],
    )
    tax_amount: int = Field(description="Sales tax amount in cents.", examples=[720])
    total_amount: int = Field(
        description="Amount in cents, after discounts and taxes.", examples=[9720]
    )
    applied_balance_amount: int = Field(
        description=(
            "Customer's balance amount applied to this order. "
            "Can increase the total amount paid, if the customer has a negative "
            "balance, or decrease it, if the customer has a positive balance. "
            "Amount in cents."
        ),
        examples=[0],
    )
    due_amount: int = Field(
        description="Amount in cents that would be due for this order.", examples=[0]
    )
    customer_id: UUID4
    subscription_id: UUID4
    product_id: UUID4 | None
    discount_id: UUID4 | None
    items: list[OrderPreviewItem] = Field(description="Line items composing the order.")

    @field_serializer("billing_reason")
    def serialize_billing_reason(
        self, value: OrderBillingReasonInternal
    ) -> OrderBillingReason:
        return OrderBillingReasonInternal.to_public(value)

    @classmethod
    def from_order(cls, order: OrderModel, *, billed_at: datetime) -> Self:
        """Read an unsaved subscription order, whose foreign keys aren't set."""
        assert order.subscription is not None
        return cls(
            billing_reason=order.billing_reason,
            billed_at=billed_at,
            currency=order.currency,
            subtotal_amount=order.subtotal_amount,
            discount_amount=order.discount_amount,
            net_amount=order.net_amount,
            tax_amount=order.tax_amount,
            total_amount=order.total_amount,
            applied_balance_amount=order.applied_balance_amount,
            due_amount=order.due_amount,
            customer_id=order.customer.id,
            subscription_id=order.subscription.id,
            product_id=order.product.id if order.product is not None else None,
            discount_id=order.discount.id if order.discount is not None else None,
            items=[OrderPreviewItem.from_order_item(item) for item in order.items],
        )


IMMEDIATE_ORDER_DESCRIPTION = (
    "The order billed right away: the invoice of a change billed now, "
    "the first charge of a trial ended by a change, or the usage billed when "
    "revoking. Its totals are those of the real order, so they're negative "
    "when the change credits the customer. `null` if nothing is billed now."
)
UPCOMING_ORDERS_DESCRIPTION = (
    "The next scheduled orders, sorted by billing date, on the subscription "
    "as it would be after the change: the usage settled at the end of the meter "
    "cycle, and the renewal. Usage keeps accruing until then, so their metered "
    "items only reflect the usage so far."
)
PRORATION_BEHAVIOR_DESCRIPTION = (
    "How the change would be billed, resolved from the requested or organization "
    "setting. `null` if there's no product, seats or units change."
)


class OrderPreviewResponse(Schema):
    """Preview of the orders a subscription would bill, with an optional change."""

    immediate_order: OrderPreview | None = Field(
        description=IMMEDIATE_ORDER_DESCRIPTION
    )
    upcoming_orders: list[OrderPreview] = Field(description=UPCOMING_ORDERS_DESCRIPTION)
    voided_orders: list[Order] = Field(
        description=(
            "Pending orders the change would void and stop collecting. "
            "Only set when revoking."
        )
    )
    proration_behavior: SubscriptionProrationBehavior | None = Field(
        description=PRORATION_BEHAVIOR_DESCRIPTION
    )


class OrderPreviewRequest(Schema):
    """Schema to preview the orders a subscription would bill."""

    subscription_id: UUID4 = Field(description="ID of the subscription to preview.")
    change: SubscriptionPreviewChange | None = Field(
        None,
        description=(
            "A change to preview, without applying it. "
            "If not set, previews the upcoming orders."
        ),
    )


class OrderCreateBase(MetadataInputMixin, CustomFieldDataInputMixin):
    organization_id: OrganizationID | None = Field(
        default=None,
        description=(
            "The ID of the organization the order belongs to. "
            "**Required unless you use an organization token.** "
            "The customer and product must belong to this organization."
        ),
    )
    currency: str | None = Field(
        None,
        description=(
            "The currency to charge in (ISO 4217, lowercase, e.g. `usd`). "
            "Defaults to the organization's default currency; specify it to "
            "force a different one, or when the product isn't priced in the "
            "organization's default currency."
        ),
    )
    amount: int | None = Field(
        None,
        ge=0,
        description=(
            "A custom amount to charge, in the smallest currency unit. Overrides "
            "the product's price; defaults to the product's configured price "
            "(0 for free products). A positive amount must be at least the "
            "currency's minimum. Can't be combined with `units`."
        ),
    )
    units: Int32 | None = Field(
        None,
        ge=1,
        description=(
            "The number of units to charge for. Required when the product has "
            "unit-based pricing, and rejected otherwise. The amount comes from "
            "the price's tiers. Can't be combined with `amount`."
        ),
    )
    # `BeforeValidator` runs the strip/empty→None normalization *before* the
    # `max_length` constraint, so a long whitespace-only value is treated as
    # empty instead of rejected; non-strings fall through to type validation.
    description: Annotated[str | None, BeforeValidator(empty_str_to_none)] = Field(
        None,
        max_length=500,
        description=(
            "A custom description for the order's line item, shown on the "
            "invoice and receipt (e.g. `5,000 tokens`). Defaults to the "
            "product name."
        ),
    )

    @model_validator(mode="after")
    def _validate_amount_and_units(self) -> Self:
        if self.amount is not None and self.units is not None:
            raise ValueError("amount and units can't be set together")
        return self


class OrderCustomerIDReference(Schema):
    customer_id: UUID4 = Field(
        description="The ID of the customer the order is for. "
        "Must belong to the order's organization."
    )


class OrderExternalCustomerIDReference(Schema):
    external_customer_id: str = Field(
        min_length=1,
        description="The ID of the customer in your system the order is for. "
        "Must belong to the order's organization.",
        examples=["usr_1337"],
    )


class OrderProductIDReference(Schema):
    product_id: UUID4 = Field(
        description="The ID of the one-time product to charge for. "
        "Must belong to the order's organization. "
        "Only fixed-price, free and unit-based products are supported."
    )


class OrderExternalProductIDReference(Schema):
    external_product_id: Annotated[ExternalID, CatalogReference("products")] = Field(
        description="The ID of the one-time product in your system to charge for. "
        "Resolves to the current version of the product. "
        "Must belong to the order's organization. "
        "Only fixed-price, free and unit-based products are supported.",
        examples=["ext_1337"],
    )


class OrderCreate(OrderProductIDReference, OrderCustomerIDReference, OrderCreateBase):
    """Schema to create a draft order for an off-session charge."""


class OrderCreateExternalCustomer(
    OrderProductIDReference, OrderExternalCustomerIDReference, OrderCreateBase
):
    """
    Schema to create a draft order for an off-session charge,
    referencing the customer by its external ID.
    """

    model_config = ConfigDict(extra="forbid")


class OrderCreateExternalProduct(
    OrderExternalProductIDReference, OrderCustomerIDReference, OrderCreateBase
):
    """
    Schema to create a draft order for an off-session charge,
    referencing the product by its external ID.
    """

    model_config = ConfigDict(extra="forbid")


class OrderCreateExternal(
    OrderExternalProductIDReference, OrderExternalCustomerIDReference, OrderCreateBase
):
    """
    Schema to create a draft order for an off-session charge,
    referencing the customer and product by their external IDs.
    """

    model_config = ConfigDict(extra="forbid")


def _order_create_discriminator(v: Any) -> str:
    if isinstance(v, dict):
        customer = "external" if "external_customer_id" in v else "polar"
        product = "external" if "external_product_id" in v else "polar"
        return f"{customer}_customer_{product}_product"
    customer = (
        "external" if isinstance(v, OrderExternalCustomerIDReference) else "polar"
    )
    product = "external" if isinstance(v, OrderExternalProductIDReference) else "polar"
    return f"{customer}_customer_{product}_product"


OrderCreateV2027_01 = Annotated[
    Annotated[OrderCreate, Tag("polar_customer_polar_product")]
    | Annotated[OrderCreateExternalCustomer, Tag("external_customer_polar_product")]
    | Annotated[OrderCreateExternalProduct, Tag("polar_customer_external_product")]
    | Annotated[OrderCreateExternal, Tag("external_customer_external_product")],
    Discriminator(_order_create_discriminator),
]


class OrderUpdateBase(Schema):
    billing_name: str | None = Field(
        None, description="The name of the customer that should appear on the invoice."
    )
    billing_address: Omissible[AddressInput] = Field(
        MISSING,
        description=(
            "The address of the customer that should appear on the invoice. "
            "Address fields used for tax calculation can only be updated on draft orders."
        ),
    )
    tax_id: Annotated[
        Omissible[str | None],
        EmptyStrToNoneValidator,
        Version(starting_from=V2027_01),
    ] = Field(
        MISSING,
        description="Tax ID for the billing address on a draft order. Set to null to remove it.",
    )
    discount_code: Annotated[
        Omissible[str | None], EmptyStrToNoneValidator, Version(starting_from=V2027_01)
    ] = Field(
        MISSING,
        description="Discount code to apply to the draft order. Set to null to remove it.",
    )


class OrderUpdate(OrderUpdateBase):
    """Schema to update an order."""


class OrderFinalize(Schema):
    """Schema to finalize a draft order and trigger an off-session charge."""

    payment_method_id: UUID4 | None = Field(
        None,
        description=(
            "ID of the payment method to charge. Must belong to the order's "
            "customer. Falls back to the customer's default payment method "
            "when unset."
        ),
    )


class OrderInvoice(Schema):
    """Order's invoice data."""

    url: str = Field(..., description="The URL to the invoice.")


class OrderReceipt(Schema):
    """Order's receipt data."""

    url: str = Field(..., description="The URL to the receipt PDF.")


class OrderListParams(QuerySchema):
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
    product_billing_type: MultipleQueryFilter[ProductBillingType] | None = Field(
        None,
        title="ProductBillingType Filter",
        description=(
            "Filter by product billing type. "
            "`recurring` will filter data corresponding "
            "to subscriptions creations or renewals. "
            "`one_time` will filter data corresponding to one-time purchases."
        ),
    )
    discount_id: MultipleQueryFilter[UUID4] | None = Field(
        None, title="DiscountID Filter", description="Filter by discount ID."
    )
    customer_id: MultipleQueryFilter[CustomerID] | None = Field(
        None, title="CustomerID Filter", description="Filter by customer ID."
    )
    external_customer_id: MultipleQueryFilter[ExternalCustomerID] | None = Field(
        None,
        title="ExternalCustomerID Filter",
        description="Filter by customer external ID.",
    )
    checkout_id: MultipleQueryFilter[UUID4] | None = Field(
        None, title="CheckoutID Filter", description="Filter by checkout ID."
    )
    subscription_id: MultipleQueryFilter[SubscriptionID] | None = Field(
        None, title="SubscriptionID Filter", description="Filter by subscription ID."
    )
    status: MultipleQueryFilter[OrderStatus] | None = Field(
        None, title="Status Filter", description="Filter by order status."
    )
    query: Annotated[str | None, Version(starting_from=V2027_01)] = Field(
        None,
        description="Filter by customer name, email or external ID, invoice number, or an order, customer, subscription or checkout ID.",
    )
    created_after: datetime | None = Field(
        None,
        description="Only include orders created after this date",
    )
    created_before: datetime | None = Field(
        None,
        description="Only include orders created before this date",
    )
