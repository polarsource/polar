from collections.abc import Mapping
from typing import Annotated, Any, Literal

from fastapi import Path
from pydantic import (
    UUID4,
    Field,
    TypeAdapter,
    ValidationInfo,
    field_validator,
    model_validator,
)

from polar.customer.schemas.customer import CustomerID
from polar.enums import PaymentProcessor
from polar.kit.schemas import (
    CHECKOUT_ID_EXAMPLE,
    ORGANIZATION_ID_EXAMPLE,
    ClassName,
    IDSchema,
    MultipleQueryFilter,
    Schema,
    SetSchemaReference,
    TimestampedSchema,
)
from polar.kit.versioning import QuerySchema, Version
from polar.models.payment import PaymentStatus, PaymentTrigger
from polar.organization.schemas import OrganizationID
from polar.version import V2027_01

PaymentID = Annotated[UUID4, Path(description="The payment ID.")]


class PaymentBase(IDSchema, TimestampedSchema):
    processor: PaymentProcessor = Field(
        description="The payment processor.", examples=[PaymentProcessor.stripe]
    )
    status: PaymentStatus = Field(
        description="The payment status.", examples=[PaymentStatus.succeeded]
    )
    amount: int = Field(description="The payment amount in cents.", examples=[1000])
    currency: str = Field(
        description="The payment currency",
        examples=["usd"],
    )
    method: str = Field(description="The payment method used.", examples=["card"])
    trigger: PaymentTrigger | None = Field(
        description=(
            "What initiated this payment attempt, e.g. initial purchase, "
            "subscription renewal, or an automated dunning retry."
        ),
        examples=[PaymentTrigger.subscription_cycle],
    )
    decline_reason: str | None = Field(
        description="Error code, if the payment was declined.",
        examples=["insufficient_funds"],
    )
    decline_message: str | None = Field(
        description="Human-readable error message, if the payment was declined.",
        examples=["Your card has insufficient funds."],
    )
    organization_id: UUID4 = Field(
        description="The ID of the organization that owns the payment.",
        examples=[ORGANIZATION_ID_EXAMPLE],
    )
    checkout_id: UUID4 | None = Field(
        description="The ID of the checkout session associated with this payment.",
        examples=[CHECKOUT_ID_EXAMPLE],
    )
    order_id: UUID4 | None = Field(
        description="The ID of the order associated with this payment.",
        examples=[CHECKOUT_ID_EXAMPLE],
    )
    processor_metadata: dict[str, Any] = Field(
        description="Additional metadata from the payment processor for internal use.",
        default_factory=dict,
    )

    @field_validator("decline_message")
    @classmethod
    def override_misleading_decline_message(
        cls, v: str | None, info: ValidationInfo
    ) -> str | None:
        decline_reason = info.data.get("decline_reason")
        # Radar rules are Polar's, not the merchant's, so Stripe's "One of your rules…"
        # is misleading.
        if decline_reason == "rule":
            return "Polar blocked this payment because of suspicious activity."
        # Stripe uses this reason for its own retry blocks too; only the message tells
        # them apart.
        if (
            decline_reason == "previously_declined_do_not_retry"
            and v is not None
            and "block future attempts" in v
        ):
            return (
                "The customer's bank asked to block further attempts on this card "
                "when it declined an earlier payment."
            )
        return v


class GenericPayment(PaymentBase):
    """Schema of a payment with a generic payment method."""


class CardPaymentMetadata(Schema):
    """Additional metadata for a card payment method."""

    brand: str = Field(
        description="The brand of the card used for the payment.",
        examples=["visa", "amex"],
    )
    last4: str = Field(
        description="The last 4 digits of the card number.", examples=["4242"]
    )
    wallet: Annotated[str | None, Version(starting_from=V2027_01)] = Field(
        description=(
            "The digital wallet the card was paid through, if any, "
            "e.g. Apple Pay or Google Pay."
        ),
        examples=["apple_pay", "google_pay"],
    )

    @model_validator(mode="before")
    @classmethod
    def read_wallet_type(cls, data: Any) -> Any:
        if not isinstance(data, Mapping):
            return data
        wallet = data.get("wallet")
        wallet_type = wallet.get("type") if isinstance(wallet, Mapping) else None
        return {**data, "wallet": wallet_type}


class CardPayment(PaymentBase):
    """Schema of a payment with a card payment method."""

    method: Literal["card"] = Field(
        description="The payment method used.", examples=["card"]
    )
    method_metadata: CardPaymentMetadata = Field(
        description="Additional metadata for the card payment method."
    )


class KrCardPaymentMetadata(Schema):
    """Additional metadata for a South Korean card payment method."""

    brand: str | None = Field(
        description="The local South Korean card brand used for the payment.",
        examples=["kookmin", "shinhan"],
    )
    last4: str | None = Field(
        description="The last 4 digits of the card number.", examples=["4242"]
    )


class KrCardPayment(PaymentBase):
    """Schema of a payment with a South Korean card payment method."""

    method: Literal["kr_card"] = Field(
        description="The payment method used.", examples=["kr_card"]
    )
    method_metadata: KrCardPaymentMetadata = Field(
        description="Additional metadata for the South Korean card payment method."
    )


Payment = Annotated[
    CardPayment | KrCardPayment | GenericPayment,
    SetSchemaReference("Payment"),
    ClassName("Payment"),
]

PaymentAdapter: TypeAdapter[Payment] = TypeAdapter(Payment)


class PaymentListParams(QuerySchema):
    organization_id: MultipleQueryFilter[OrganizationID] | None = Field(
        None, title="OrganizationID Filter", description="Filter by organization ID."
    )
    checkout_id: MultipleQueryFilter[UUID4] | None = Field(
        None, title="CheckoutID Filter", description="Filter by checkout ID."
    )
    order_id: MultipleQueryFilter[UUID4] | None = Field(
        None, title="OrderID Filter", description="Filter by order ID."
    )
    customer_id: MultipleQueryFilter[CustomerID] | None = Field(
        None, title="CustomerID Filter", description="Filter by customer ID."
    )
    status: MultipleQueryFilter[PaymentStatus] | None = Field(
        None, title="Status Filter", description="Filter by payment status."
    )
    method: MultipleQueryFilter[str] | None = Field(
        None, title="Method Filter", description="Filter by payment method."
    )
    customer_email: MultipleQueryFilter[str] | None = Field(
        None, title="CustomerEmail Filter", description="Filter by customer email."
    )
