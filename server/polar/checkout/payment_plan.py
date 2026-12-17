import typing
from dataclasses import dataclass

import stripe as stripe_lib
from pydantic import MISSING

from polar.config import settings
from polar.integrations.stripe.service import (
    STRIPE_METADATA_SHARED_PAYMENT_TOKEN,
)
from polar.integrations.stripe.service import stripe as stripe_service
from polar.integrations.stripe.utils import get_next_action_type
from polar.models import Checkout

from .schemas import (
    CheckoutConfirm,
    CheckoutConfirmSharedPaymentToken,
    CheckoutConfirmStripe,
)

if typing.TYPE_CHECKING:
    from stripe.params._payment_intent_create_params import (
        PaymentIntentCreateParams,
        PaymentIntentCreateParamsPaymentMethodOptions,
    )
    from stripe.params._setup_intent_create_params import SetupIntentCreateParams


@dataclass(frozen=True)
class CreatePaymentIntent:
    params: "PaymentIntentCreateParams"


@dataclass(frozen=True)
class CreatePaymentIntentFromSharedPaymentToken:
    shared_payment_token_id: str
    params: "PaymentIntentCreateParams"


@dataclass(frozen=True)
class CreateSetupIntent:
    params: "SetupIntentCreateParams"


type PaymentPlan = (
    CreatePaymentIntent | CreatePaymentIntentFromSharedPaymentToken | CreateSetupIntent
)

type Intent = stripe_lib.PaymentIntent | stripe_lib.SetupIntent


@dataclass(frozen=True)
class IntentCreated:
    intent: Intent


@dataclass(frozen=True)
class IntentFailed:
    error_type: str | None
    message: str | None


type IntentResult = IntentCreated | IntentFailed


def _intent_metadata(checkout: Checkout) -> dict[str, str]:
    billing_address = checkout.customer_billing_address
    assert billing_address is not None
    metadata = {
        "organization_id": str(checkout.organization_id),
        "checkout_id": str(checkout.id),
        "type": "product",
        "tax_amount": str(checkout.tax_amount),
        "tax_country": billing_address.country,
    }
    if (state := billing_address.get_unprefixed_state()) is not None:
        metadata["tax_state"] = state
    return metadata


def _return_url(checkout: Checkout) -> str:
    return settings.generate_frontend_url(
        f"/checkout/{checkout.client_secret}/confirmation"
    )


def _payment_method_options(
    checkout: Checkout,
) -> "PaymentIntentCreateParamsPaymentMethodOptions":
    options: PaymentIntentCreateParamsPaymentMethodOptions = {}
    if checkout.organization.checkout_require_3ds:
        options["card"] = {"request_three_d_secure": "any"}
    if checkout.payment_method_type == "wechat_pay":
        options["wechat_pay"] = {"client": "web"}
    return options


def _payment_intent_plan(
    checkout: Checkout,
    checkout_confirm: CheckoutConfirm,
    stripe_customer_id: str,
    metadata: dict[str, str],
) -> CreatePaymentIntent | CreatePaymentIntentFromSharedPaymentToken:
    params: PaymentIntentCreateParams = {
        "amount": checkout.total_amount,
        "currency": checkout.currency,
        "confirm": True,
        "customer": stripe_customer_id,
        "statement_descriptor_suffix": checkout.organization.statement_descriptor(),
        "description": checkout.description,
        "metadata": metadata,
        "return_url": _return_url(checkout),
        "expand": ["payment_method"],
    }
    if payment_method_options := _payment_method_options(checkout):
        params["payment_method_options"] = payment_method_options

    if isinstance(checkout_confirm, CheckoutConfirmSharedPaymentToken):
        token_id = checkout_confirm.shared_payment_token_id
        params["automatic_payment_methods"] = {"enabled": True}
        # Stripe rejects setup_future_usage on SPTs: renewals
        # charge the token itself, not a saved PaymentMethod.
        if checkout.should_save_payment_method:
            params["metadata"] = {
                **metadata,
                STRIPE_METADATA_SHARED_PAYMENT_TOKEN: token_id,
            }
        return CreatePaymentIntentFromSharedPaymentToken(token_id, params)

    assert checkout_confirm.confirmation_token_id is not MISSING
    params["allowed_payment_method_types"] = checkout.payment_method_types
    if checkout.should_save_payment_method:
        params["setup_future_usage"] = "off_session"
    params["confirmation_token"] = checkout_confirm.confirmation_token_id
    return CreatePaymentIntent(params)


def _setup_intent_plan(
    checkout: Checkout,
    checkout_confirm: CheckoutConfirm,
    stripe_customer_id: str,
    metadata: dict[str, str],
) -> CreateSetupIntent:
    assert isinstance(checkout_confirm, CheckoutConfirmStripe)
    assert checkout_confirm.confirmation_token_id is not MISSING
    params: SetupIntentCreateParams = {
        "allowed_payment_method_types": checkout.payment_method_types,
        "confirm": True,
        "confirmation_token": checkout_confirm.confirmation_token_id,
        "customer": stripe_customer_id,
        "description": checkout.description,
        "metadata": metadata,
        "return_url": _return_url(checkout),
        "expand": ["payment_method"],
    }
    if checkout.organization.checkout_require_3ds:
        params["payment_method_options"] = {"card": {"request_three_d_secure": "any"}}
    return CreateSetupIntent(params)


def plan_payment(
    checkout: Checkout,
    checkout_confirm: CheckoutConfirm,
    stripe_customer_id: str,
) -> PaymentPlan | None:
    """Decide which Stripe intent a confirmed checkout needs, without calling Stripe."""
    if not checkout.is_payment_form_required:
        return None
    metadata = _intent_metadata(checkout)
    if checkout.is_payment_required:
        return _payment_intent_plan(
            checkout, checkout_confirm, stripe_customer_id, metadata
        )
    return _setup_intent_plan(checkout, checkout_confirm, stripe_customer_id, metadata)


async def execute_payment_plan(plan: PaymentPlan) -> IntentResult:
    intent: Intent
    try:
        match plan:
            case CreatePaymentIntent(params=params):
                intent = await stripe_service.create_payment_intent(**params)
            case CreatePaymentIntentFromSharedPaymentToken(
                shared_payment_token_id=token_id, params=params
            ):
                intent = await stripe_service.create_payment_intent_from_shared_payment_token(
                    token_id, **params
                )
            case CreateSetupIntent(params=params):
                intent = await stripe_service.create_setup_intent(**params)
            case _:
                typing.assert_never(plan)
    except stripe_lib.StripeError as e:
        error = e.error
        return IntentFailed(
            error_type=error.type if error is not None else None,
            message=error.message if error is not None else None,
        )
    return IntentCreated(intent)


def intent_processor_metadata(
    processor_metadata: dict[str, str], intent: Intent
) -> dict[str, str]:
    metadata = {
        **processor_metadata,
        "intent_id": intent.id,
        "intent_client_secret": typing.cast(str, intent.client_secret),
        "intent_status": intent.status,
    }
    if (next_action_type := get_next_action_type(intent)) is not None:
        metadata["intent_next_action_type"] = next_action_type
    return metadata
