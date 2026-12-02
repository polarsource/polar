from typing import Annotated

from pydantic import AfterValidator, Field

from polar.kit.schemas import Schema
from polar.mcp_event.schemas import validate_secret
from polar.webhook.schemas import EndpointURL

# What Polar reads from the `shared_metadata` of a token.
CALLBACK_URL_KEY = "polar_callback_url"
CALLBACK_SECRET_KEY = "polar_callback_secret"
PUBLIC_KEY_KEY = "polar_public_key"

CALLBACK_EVENT_NAME = "subscription.shared_payment_token_required"


class SharedPaymentTokenCallback(Schema):
    """Where the agent that issued a shared payment token wants to be notified."""

    url: EndpointURL = Field(validation_alias=CALLBACK_URL_KEY)
    secret: Annotated[str, AfterValidator(validate_secret)] = Field(
        validation_alias=CALLBACK_SECRET_KEY
    )
