from typing import Annotated, Literal

from pydantic import UUID4, AfterValidator, AliasChoices, AliasPath, ConfigDict, Field
from pydantic.json_schema import SkipJsonSchema

from polar.enums import PaymentProcessor
from polar.kit.http import get_safe_return_url
from polar.kit.schemas import MultipleQueryFilter, Schema, SetSchemaReference
from polar.kit.versioning import QuerySchema, Version
from polar.models.order import Order, OrderStatus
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
from polar.version import V2026_10, V2027_01

from .organization import CustomerOrganization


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
    payment_method_types: Annotated[
        list[str],
        Version(starting_from=V2027_01),
        Field(description="Payment method types to offer in the payment form."),
    ]


class PaymentRecoveryOrder(Schema):
    """Unpaid order details available with a payment recovery token."""

    type: Literal["payment_recovery_order"]
    due_amount: int
    currency: str
    status: OrderStatus
    payment_processor_metadata: dict[str, str]

    @classmethod
    def from_order(cls, order: Order) -> "PaymentRecoveryOrder":
        return cls(
            type="payment_recovery_order",
            due_amount=order.due_amount,
            currency=order.currency,
            status=order.status,
            payment_processor_metadata={
                key: value
                for key, value in order.payment_processor_metadata.items()
                if key in {"intent_status", "intent_next_action_type"}
            },
        )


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


ReturnURL = Annotated[
    Annotated[str, AfterValidator(get_safe_return_url)] | None,
    Field(
        description=(
            "Where to send the customer back after authorizing the payment "
            "with their bank. Defaults to the order's payment confirmation "
            "page in the customer portal."
        )
    ),
]


class CustomerOrderPayPaymentMethod(CustomerOrderUpdate):
    model_config = ConfigDict(extra="forbid")

    payment_method_id: UUID4
    return_url: ReturnURL = None


class CustomerOrderPayConfirmationToken(CustomerOrderUpdate):
    model_config = ConfigDict(extra="forbid")

    payment_processor: PaymentProcessor
    confirmation_token_id: str
    return_url: ReturnURL = None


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
