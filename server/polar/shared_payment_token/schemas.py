from typing import Annotated

from pydantic import AfterValidator, Field

from polar.kit.schemas import IDSchema, Schema
from polar.mcp_event.schemas import validate_secret
from polar.models.order import OrderStatus
from polar.webhook.schemas import EndpointURL

# What Polar reads from the `shared_metadata` of a token.
CALLBACK_URL_KEY = "polar_callback_url"
CALLBACK_SECRET_KEY = "polar_callback_secret"
PUBLIC_KEY_KEY = "polar_public_key"


class SharedPaymentTokenCallback(Schema):
    """Where the agent that issued a shared payment token wants to be notified."""

    url: EndpointURL = Field(validation_alias=CALLBACK_URL_KEY)
    secret: Annotated[str, AfterValidator(validate_secret)] = Field(
        validation_alias=CALLBACK_SECRET_KEY
    )


class SharedPaymentTokenOrderPay(Schema):
    shared_payment_token_id: str = Field(
        pattern=r"^spt_[A-Za-z0-9_]+$",
        description="ID of the new Stripe shared payment token (`spt_...`).",
    )
    proof: str = Field(
        description=(
            "A JWT signed with the key of the token that pays the subscription today. "
            "Its `order_id` and `shared_payment_token_id` claims match this request, "
            "and `exp` is at most 5 minutes after `iat`."
        )
    )


class SharedPaymentTokenOrder(IDSchema):
    status: OrderStatus
    intent_status: str | None = Field(description="Status of the Stripe payment.")
    intent_next_action_type: str | None = Field(
        description=(
            "`shared_payment_token_action` when the card issuer asks the buyer "
            "to authenticate."
        )
    )
