from typing import Literal, NotRequired, TypedDict

from polar.config import settings

STRIPE_PAYMENTS_HANDLER_VERSION = "2026-06-25"


class StripePaymentsHandlerConfig(TypedDict):
    environment: Literal["livemode", "testmode"]
    business_profile: str


class StripePaymentsInstrumentConfig(TypedDict):
    business_profile: str


class StripePaymentsInstrument(TypedDict):
    type: Literal["card", "link"]
    config: NotRequired[StripePaymentsInstrumentConfig]


class StripePaymentsHandler(TypedDict):
    id: Literal["stripe_payments"]
    type: Literal["com.stripe.payments"]
    version: str
    spec: str
    schema: str
    available_instruments: list[StripePaymentsInstrument]
    config: StripePaymentsHandlerConfig


def get_stripe_payments_handler() -> StripePaymentsHandler | None:
    business_profile = settings.STRIPE_BUSINESS_PROFILE_ID
    if not business_profile:
        return None
    return {
        "id": "stripe_payments",
        "type": "com.stripe.payments",
        "version": STRIPE_PAYMENTS_HANDLER_VERSION,
        "spec": "https://docs.stripe.com/agentic-commerce/ucp/stripe-payments-handler",
        "schema": f"https://ucp.stripe.com/payments/{STRIPE_PAYMENTS_HANDLER_VERSION}/schema.json",
        "available_instruments": [
            {"type": "card"},
            {"type": "link", "config": {"business_profile": business_profile}},
        ],
        "config": {
            "environment": "livemode" if settings.is_production() else "testmode",
            "business_profile": business_profile,
        },
    }
