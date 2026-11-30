from typing import Annotated

from pydantic import UUID4, AliasChoices, AliasPath, ConfigDict, Field, model_validator
from pydantic.json_schema import SkipJsonSchema

from polar.enums import PaymentProcessor, TaxBehavior
from polar.kit.schemas import MultipleQueryFilter, Schema, SetSchemaReference
from polar.kit.versioning import QuerySchema, Version
from polar.models.order import OrderStatus
from polar.models.product import ProductBillingType
from polar.order.schemas import OrderBase, OrderItemSchema, OrderUpdateBase
from polar.product.schemas import (
    BenefitPublicList,
    ProductBase,
    ProductID,
    ProductMediaList,
    ProductPrice,
    ProductPriceList,
)
from polar.subscription.schemas import SubscriptionBase, SubscriptionID
from polar.tax.tax_id import TaxID
from polar.version import V2026_10, V2027_01

from .organization import CustomerOrganization


class CustomerOrderProduct(ProductBase):
    prices: ProductPriceList
    benefits: BenefitPublicList
    medias: ProductMediaList
    organization: CustomerOrganization


class CustomerOrderSubscription(SubscriptionBase): ...


class CustomerOrder(OrderBase):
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
    tax_id: Annotated[TaxID | None, Version(starting_from=V2027_01)]
    user_id: Annotated[SkipJsonSchema[UUID4], Version(up_to=V2026_10)] = Field(
        validation_alias=AliasChoices(
            # Validate from stored webhook payload
            "user_id",
            # Validate from ORM model
            AliasPath("customer", "legacy_user_id"),
        ),
        deprecated="Use `customer_id`.",
    )
    product: CustomerOrderProduct | None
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
    subscription: CustomerOrderSubscription | None
    items: list[OrderItemSchema] = Field(description="Line items composing the order.")
    description: str = Field(
        description="A summary description of the order.", examples=["Pro Plan"]
    )
    is_payment_required: Annotated[bool, Version(starting_from=V2027_01)] = Field(
        description="Whether the order has a positive amount due after discounts, taxes, and applied balance."
    )
    is_payment_setup_required: Annotated[bool, Version(starting_from=V2027_01)] = Field(
        description=(
            "Whether a payment method must be set up for future subscription charges, "
            "even if the order has no amount due."
        )
    )
    payment_processor_metadata: Annotated[
        dict[str, str], Version(starting_from=V2027_01)
    ]


class CustomerOrderInvoice(Schema):
    """Order's invoice data."""

    url: str = Field(..., description="The URL to the invoice.")


class CustomerOrderReceipt(Schema):
    """Order's receipt data."""

    url: str = Field(..., description="The URL to the receipt PDF.")


class CustomerOrderCreate(Schema):
    subscription_id: SubscriptionID = Field(
        description="ID of the subscription whose trial ended."
    )


class CustomerOrderUpdate(OrderUpdateBase):
    """Schema to update an order."""


class CustomerOrderPayPaymentMethod(CustomerOrderUpdate):
    model_config = ConfigDict(extra="forbid")

    payment_method_id: UUID4


class CustomerOrderPayConfirmationToken(CustomerOrderUpdate):
    model_config = ConfigDict(extra="forbid")

    payment_processor: PaymentProcessor
    confirmation_token_id: str


class CustomerOrderPayWithoutCredentials(CustomerOrderUpdate):
    """Pay a zero-due order that needs no payment method for future charges."""

    model_config = ConfigDict(extra="forbid")


CustomerOrderPay = Annotated[
    CustomerOrderPayPaymentMethod
    | CustomerOrderPayConfirmationToken
    | CustomerOrderPayWithoutCredentials,
    SetSchemaReference("CustomerOrderPay"),
]


class CustomerOrderPaymentStatus(Schema):
    """Payment status for an order."""

    status: str = Field(..., description="Current payment status.")
    error: str | None = Field(None, description="Error message if payment failed.")


class CustomerOrderConfirmPayment(Schema):
    """Schema to confirm a retry payment using either a saved payment method or a new confirmation token."""

    confirmation_token_id: str | None = Field(
        None, description="ID of the Stripe confirmation token for new payment methods."
    )
    payment_method_id: UUID4 | None = Field(
        None, description="ID of an existing saved payment method."
    )
    payment_processor: PaymentProcessor = Field(
        PaymentProcessor.stripe, description="Payment processor used."
    )

    @model_validator(mode="after")
    def validate_payment_method(self) -> "CustomerOrderConfirmPayment":
        """Ensure exactly one of confirmation_token_id or payment_method_id is provided."""
        if self.confirmation_token_id is None and self.payment_method_id is None:
            raise ValueError(
                "Either confirmation_token_id or payment_method_id must be provided"
            )
        if (
            self.confirmation_token_id is not None
            and self.payment_method_id is not None
        ):
            raise ValueError(
                "Only one of confirmation_token_id or payment_method_id can be provided"
            )
        return self


class CustomerOrderPaymentConfirmation(Schema):
    """Response after confirming a retry payment."""

    status: str = Field(..., description="Payment status after confirmation.")
    client_secret: str | None = Field(
        None, description="Client secret for handling additional actions."
    )
    error: str | None = Field(None, description="Error message if confirmation failed.")


class CustomerPortalOrderListParams(QuerySchema):
    product_id: MultipleQueryFilter[ProductID] | None = Field(
        None, title="ProductID Filter", description="Filter by product ID."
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
    subscription_id: MultipleQueryFilter[SubscriptionID] | None = Field(
        None, title="SubscriptionID Filter", description="Filter by subscription ID."
    )
    query: str | None = Field(
        None, description="Search by product or organization name."
    )
    status: Annotated[
        MultipleQueryFilter[OrderStatus] | None, Version(starting_from=V2027_01)
    ] = Field(None, title="Status Filter", description="Filter by order status.")
