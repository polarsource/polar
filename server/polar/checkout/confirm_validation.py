from collections.abc import Callable, Sequence

from pydantic import MISSING

from polar.exceptions import ValidationError
from polar.kit.operator import attrgetter
from polar.models import Checkout
from polar.models.organization import OrganizationStatus
from polar.tax.calculation.base import InvalidTaxIDError, TaxCalculationLogicalError

from .guard import has_product_checkout
from .schemas import CheckoutConfirm, CheckoutConfirmStripe

type ConfirmCheck = Callable[[Checkout, CheckoutConfirm], list[ValidationError]]


def tax_calculation_error(error: TaxCalculationLogicalError) -> ValidationError:
    return {
        "type": "value_error",
        "loc": (
            "body",
            "customer_tax_id"
            if isinstance(error, InvalidTaxIDError)
            else "customer_billing_address",
        ),
        "msg": error.message,  # pyright: ignore
        "input": None,
    }


def is_ready_for_payment(checkout: Checkout) -> bool:
    organization = checkout.organization
    if organization.status == OrganizationStatus.DENIED:
        return False
    if organization.can_accept_payments:
        return True
    return not (checkout.is_payment_required or checkout.has_future_charges)


def price_not_archived(
    checkout: Checkout, checkout_confirm: CheckoutConfirm
) -> list[ValidationError]:
    # The price can be archived after the checkout was created
    if has_product_checkout(checkout) and checkout.product_price.is_archived:
        return [
            {
                "type": "value_error",
                "loc": ("body", "product_price_id"),
                "msg": "Price is archived.",
                "input": checkout.product_price_id,
            }
        ]
    return []


def required_confirm_fields(checkout: Checkout) -> set[tuple[str, ...]]:
    fields: set[tuple[str, ...]] = set()
    # Email is not required when the customer is already identified
    if checkout.customer_id is None:
        fields.add(("customer_email",))
    if checkout.is_payment_form_required:
        fields.add(("customer_billing_address",))
        fields.update(
            ("customer_billing_address", address_field)
            for address_field, required in checkout.customer_billing_address_fields.items()
            if required
        )
    if checkout.is_business_customer:
        fields.update({("customer_billing_name",), ("customer_billing_address",)})
    return fields


def required_fields_present(
    checkout: Checkout, checkout_confirm: CheckoutConfirm
) -> list[ValidationError]:
    return [
        {
            "type": "missing",
            "loc": ("body", *field),
            "msg": "Field is required.",
            "input": None,
        }
        for field in required_confirm_fields(checkout)
        if attrgetter(checkout, field) is None
        and attrgetter(checkout_confirm, field) in (None, MISSING)
    ]


def full_billing_address_present(
    checkout: Checkout, checkout_confirm: CheckoutConfirm
) -> list[ValidationError]:
    billing_address = checkout.customer_billing_address
    if checkout.is_billing_address_required and (
        billing_address is None or not billing_address.has_address()
    ):
        return [
            {
                "type": "value_error",
                "loc": ("body", "customer_billing_address"),
                "msg": "Full billing address is required.",
                "input": billing_address,
            }
        ]
    return []


def confirmation_token_present(
    checkout: Checkout, checkout_confirm: CheckoutConfirm
) -> list[ValidationError]:
    if (
        checkout.is_payment_form_required
        and isinstance(checkout_confirm, CheckoutConfirmStripe)
        and checkout_confirm.confirmation_token_id is MISSING
    ):
        return [
            {
                "type": "missing",
                "loc": ("body", "confirmation_token_id"),
                "msg": "Confirmation token is required.",
                "input": None,
            }
        ]
    return []


CONFIRM_CHECKS: Sequence[ConfirmCheck] = (
    price_not_archived,
    required_fields_present,
    full_billing_address_present,
    confirmation_token_present,
)


def validate_confirm(
    checkout: Checkout, checkout_confirm: CheckoutConfirm
) -> list[ValidationError]:
    """Run every confirmation check and collect all their errors."""
    return [
        error for check in CONFIRM_CHECKS for error in check(checkout, checkout_confirm)
    ]
