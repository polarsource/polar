from typing import Any, Literal

from pydantic import Field

from polar.config import settings
from polar.kit.schemas import Schema

UCP_VERSION = "2026-08-25"
STRIPE_PAYMENTS_HANDLER = "com.stripe.payments"
STRIPE_PAYMENTS_HANDLER_VERSION = "2026-06-25"


class UCPStripeBusinessProfile(Schema):
    business_profile: str = Field(description="ID of the Stripe business profile.")


class UCPStripePaymentHandlerConfig(UCPStripeBusinessProfile):
    environment: Literal["testmode", "livemode"]


class UCPCardInstrument(Schema):
    type: Literal["card"] = "card"


class UCPLinkInstrument(Schema):
    type: Literal["link"] = "link"
    config: UCPStripeBusinessProfile


class UCPPaymentHandler(Schema):
    """A payment handler, as defined by the Universal Commerce Protocol."""

    id: str
    version: str
    spec: str
    schema_: str = Field(alias="schema")
    available_instruments: list[UCPCardInstrument | UCPLinkInstrument]
    config: UCPStripePaymentHandlerConfig


UCPPaymentHandlers = dict[str, list[UCPPaymentHandler]]


class UCP(Schema):
    """Universal Commerce Protocol metadata."""

    version: str = Field(description="Version of the Universal Commerce Protocol.")
    payment_handlers: UCPPaymentHandlers = Field(
        description="Payment handlers an agent can pay with, keyed by handler name."
    )


class UCPBusinessProfile(UCP):
    services: dict[str, list[Any]]


class UCPProfile(Schema):
    """The profile a business publishes at `/.well-known/ucp`."""

    ucp: UCPBusinessProfile


def get_payment_handlers() -> UCPPaymentHandlers:
    business_profile = settings.STRIPE_BUSINESS_PROFILE_ID
    if not business_profile:
        return {}
    return {
        STRIPE_PAYMENTS_HANDLER: [
            UCPPaymentHandler(
                id="stripe_payments",
                version=STRIPE_PAYMENTS_HANDLER_VERSION,
                spec="https://docs.stripe.com/agentic-commerce/protocols/ucp/stripe-payments-handler",
                schema=f"https://ucp.stripe.com/payments/{STRIPE_PAYMENTS_HANDLER_VERSION}/schema.json",
                available_instruments=[
                    UCPCardInstrument(),
                    UCPLinkInstrument(
                        config=UCPStripeBusinessProfile(
                            business_profile=business_profile
                        )
                    ),
                ],
                config=UCPStripePaymentHandlerConfig(
                    environment="livemode" if settings.is_production() else "testmode",
                    business_profile=business_profile,
                ),
            )
        ]
    }
