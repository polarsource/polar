from datetime import datetime
from typing import Any

import stripe as stripe_lib
from stripe import StripeObject
from stripe._expandable_field import ExpandableField


def get_expandable_id(expandable: ExpandableField[StripeObject]) -> str:
    if isinstance(expandable, str):
        return expandable
    if expandable["id"] is None:
        raise ValueError("id is None")
    return expandable["id"]


def get_fingerprint(
    payment_method: stripe_lib.PaymentMethod
    | stripe_lib.ConfirmationToken.PaymentMethodPreview
    | None,
) -> str | None:
    card = getattr(payment_method, "card", None)
    if card is not None:
        return getattr(card, "fingerprint", None)
    return None


def get_next_action_type(
    intent: stripe_lib.PaymentIntent | stripe_lib.SetupIntent,
) -> str | None:
    next_action = getattr(intent, "next_action", None)
    return next_action.type if next_action is not None else None


def get_shared_payment_token_mismatch(
    granted_token: dict[str, Any],
    *,
    currency: str,
    recurring_interval: str,
    recurring_interval_count: int,
    first_charge_at: datetime | None = None,
    first_charge_amount: int | None = None,
) -> str | None:
    """Why the granted token can't pay for this recurring charge."""
    usage_limits = granted_token.get("usage_limits") or {}
    # Not the flat `recurring_interval`: it drops the interval count.
    recurring = usage_limits.get("recurring") or {}
    if (
        recurring.get("interval") != recurring_interval
        or recurring.get("interval_count", 1) != recurring_interval_count
    ):
        return (
            "Shared payment token must allow recurring charges every "
            f"{recurring_interval_count} {recurring_interval}."
        )
    if usage_limits.get("currency") != currency:
        return f"Shared payment token must be granted in {currency}."
    expires_at = usage_limits.get("expires_at")
    if (
        first_charge_at is not None
        and expires_at is not None
        and expires_at <= first_charge_at.timestamp()
    ):
        return "Shared payment token must not expire before the trial ends."
    max_amount = usage_limits.get("max_amount")
    if (
        first_charge_amount is not None
        and max_amount is not None
        and max_amount < first_charge_amount
    ):
        return "Shared payment token `max_amount` must cover the first charge."
    return None
