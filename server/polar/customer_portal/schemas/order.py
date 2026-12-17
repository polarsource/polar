from typing import Annotated

from pydantic import UUID4, AliasChoices, AliasPath, ConfigDict, Field
from pydantic.json_schema import SkipJsonSchema

from polar.enums import PaymentProcessor, SubscriptionProrationBehavior
from polar.kit.schemas import MultipleQueryFilter, Schema, SetSchemaReference
from polar.kit.versioning import QuerySchema, Version
from polar.models.order import OrderStatus
from polar.models.product import ProductBillingType
from polar.order.schemas import (
    IMMEDIATE_ORDER_DESCRIPTION,
    PRORATION_BEHAVIOR_DESCRIPTION,
    UPCOMING_ORDERS_DESCRIPTION,
    OrderBase,
    OrderItemSchema,
    OrderPreview,
    OrderUpdateBase,
)
from polar.product.schemas import (
    BenefitPublicList,
    ProductBase,
    ProductID,
    ProductMediaList,
    ProductPrice,
    ProductPriceList,
)
from polar.subscription.schemas import SubscriptionBase, SubscriptionID
from polar.version import V2026_10, V2027_01

from .organization import CustomerOrganization
from .subscription import CustomerSubscriptionPreviewChange


class CustomerOrderProduct(ProductBase):
    prices: ProductPriceList
    benefits: BenefitPublicList
    medias: ProductMediaList
    organization: CustomerOrganization


class CustomerOrderSubscription(SubscriptionBase): ...


class CustomerOrder(OrderBase):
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


class CustomerOrderPreviewRequest(Schema):
    """Schema to preview the orders a subscription would bill."""

    subscription_id: UUID4 = Field(description="ID of the subscription to preview.")
    change: CustomerSubscriptionPreviewChange | None = Field(
        None,
        description=(
            "A change to preview, without applying it. "
            "If not set, previews the upcoming orders."
        ),
    )


class CustomerOrderPreviewResponse(Schema):
    """Preview of the orders a subscription would bill, with an optional change."""

    immediate_order: OrderPreview | None = Field(
        description=IMMEDIATE_ORDER_DESCRIPTION
    )
    upcoming_orders: list[OrderPreview] = Field(description=UPCOMING_ORDERS_DESCRIPTION)
    voided_orders: list[CustomerOrder] = Field(
        description=(
            "Pending orders the change would void and stop collecting. "
            "Only set when revoking."
        )
    )
    proration_behavior: SubscriptionProrationBehavior | None = Field(
        description=PRORATION_BEHAVIOR_DESCRIPTION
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


class CustomerOrderPaySharedPaymentToken(CustomerOrderUpdate):
    """Pay an order with a Stripe shared payment token granted by an agent."""

    model_config = ConfigDict(extra="forbid")

    shared_payment_token_id: str = Field(
        pattern=r"^spt_[A-Za-z0-9_]+$",
        description="ID of the Stripe shared payment token (`spt_...`).",
    )


class CustomerOrderPayWithoutCredentials(CustomerOrderUpdate):
    """Pay a zero-due order that needs no payment method for future charges."""

    model_config = ConfigDict(extra="forbid")


CustomerOrderPay = Annotated[
    CustomerOrderPayPaymentMethod
    | CustomerOrderPayConfirmationToken
    | CustomerOrderPaySharedPaymentToken
    | CustomerOrderPayWithoutCredentials,
    SetSchemaReference("CustomerOrderPay"),
]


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
