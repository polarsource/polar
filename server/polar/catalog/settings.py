from collections.abc import Mapping
from typing import Any

from polar.models import Organization
from polar.models.organization import resolve_default_customer_email_settings

PAYMENT_SETTINGS = ("default_presentment_currency", "default_tax_behavior")
SUBSCRIPTION_SETTINGS = (
    "allow_multiple_subscriptions",
    "proration_behavior",
    "benefit_revocation_grace_period",
    "trial_ended_reactivation_period",
    "prevent_trial_abuse",
)
PORTAL_SETTINGS = {
    "customer_portal_usage_show": ("usage", "show"),
    "customer_portal_subscription_update_plan": ("subscription", "update_plan"),
    "customer_portal_subscription_update_seats": ("subscription", "update_seats"),
    "customer_portal_subscription_update_units": ("subscription", "update_units"),
    "customer_portal_subscription_pause": ("subscription", "pause"),
    "customer_portal_customer_allow_email_change": ("customer", "allow_email_change"),
}
EMAIL_SETTINGS = {
    "customer_email_order_confirmation": "order_confirmation",
    "customer_email_subscription_confirmation": "subscription_confirmation",
    "customer_email_subscription_trial_conversion_reminder": "subscription_trial_conversion_reminder",
    "customer_email_subscription_cycled_after_trial": "subscription_cycled_after_trial",
    "customer_email_subscription_renewal_reminder": "subscription_renewal_reminder",
    "customer_email_subscription_cycled": "subscription_cycled",
    "customer_email_payment_method_expiration_reminder": "payment_method_expiration_reminder",
    "customer_email_subscription_past_due": "subscription_past_due",
    "customer_email_subscription_updated": "subscription_updated",
    "customer_email_subscription_paused": "subscription_paused",
    "customer_email_subscription_resumed": "subscription_resumed",
    "customer_email_subscription_cancellation": "subscription_cancellation",
    "customer_email_subscription_uncanceled": "subscription_uncanceled",
    "customer_email_subscription_revoked": "subscription_revoked",
}
CATALOG_SETTINGS = (
    *PAYMENT_SETTINGS,
    *SUBSCRIPTION_SETTINGS,
    *PORTAL_SETTINGS,
    *EMAIL_SETTINGS,
)


def current_settings(organization: Organization) -> dict[str, Any]:
    emails: Mapping[str, Any] = resolve_default_customer_email_settings(
        organization.customer_email_settings
    )
    return {
        name: emails[EMAIL_SETTINGS[name]]
        if name in EMAIL_SETTINGS
        else getattr(organization, name)
        for name in CATALOG_SETTINGS
    }
