from collections.abc import Iterable
from enum import StrEnum

from pydantic import GetJsonSchemaHandler
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import core_schema as cs

from polar.exceptions import PolarRequestValidationError


class Scope(StrEnum):
    openid = "openid"
    profile = "profile"
    email = "email"
    user_read = "user:read"
    user_write = "user:write"
    identity_tokens_write = "identity_tokens:write"

    organizations_read = "organizations:read"
    organizations_write = "organizations:write"

    custom_fields_read = "custom_fields:read"
    custom_fields_write = "custom_fields:write"

    discounts_read = "discounts:read"
    discounts_write = "discounts:write"

    checkout_links_read = "checkout_links:read"
    checkout_links_write = "checkout_links:write"

    checkouts_read = "checkouts:read"
    checkouts_write = "checkouts:write"

    transactions_read = "transactions:read"
    transactions_write = "transactions:write"

    payouts_read = "payouts:read"
    payouts_write = "payouts:write"

    products_read = "products:read"
    products_write = "products:write"

    benefits_read = "benefits:read"
    benefits_write = "benefits:write"

    catalogs_read = "catalogs:read"
    catalogs_write = "catalogs:write"

    events_read = "events:read"
    events_write = "events:write"

    meters_read = "meters:read"
    meters_write = "meters:write"

    files_read = "files:read"
    files_write = "files:write"

    subscriptions_read = "subscriptions:read"
    subscriptions_write = "subscriptions:write"

    customers_read = "customers:read"
    customers_write = "customers:write"

    members_read = "members:read"
    members_write = "members:write"

    wallets_read = "wallets:read"
    wallets_write = "wallets:write"

    disputes_read = "disputes:read"
    disputes_write = "disputes:write"

    customer_meters_read = "customer_meters:read"

    customer_sessions_write = "customer_sessions:write"
    member_sessions_write = "member_sessions:write"

    customer_seats_read = "customer_seats:read"
    customer_seats_write = "customer_seats:write"

    orders_read = "orders:read"
    orders_write = "orders:write"

    refunds_read = "refunds:read"
    refunds_write = "refunds:write"
    payments_read = "payments:read"

    metrics_read = "metrics:read"
    metrics_write = "metrics:write"

    webhooks_read = "webhooks:read"
    webhooks_write = "webhooks:write"
    platform_webhooks_read = "platform:webhooks:read"
    platform_webhooks_write = "platform:webhooks:write"

    license_keys_read = "license_keys:read"
    license_keys_write = "license_keys:write"

    customer_portal_read = "customer_portal:read"
    customer_portal_write = "customer_portal:write"
    payment_recovery = "payment_recovery"

    notifications_read = "notifications:read"
    notifications_write = "notifications:write"

    notification_recipients_read = "notification_recipients:read"
    notification_recipients_write = "notification_recipients:write"

    organization_access_tokens_read = "organization_access_tokens:read"
    organization_access_tokens_write = "organization_access_tokens:write"

    @classmethod
    def __get_pydantic_json_schema__(
        cls, core_schema: cs.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        json_schema = handler(core_schema)
        json_schema = handler.resolve_ref_schema(json_schema)
        json_schema["enum"] = ENABLED_SCOPES
        json_schema["enumNames"] = SCOPES_SUPPORTED_DISPLAY_NAMES
        return json_schema


READ_ONLY_SCOPES: set[Scope] = {
    Scope.openid,
    Scope.profile,
    Scope.email,
    Scope.user_read,
    Scope.organizations_read,
    Scope.custom_fields_read,
    Scope.discounts_read,
    Scope.checkout_links_read,
    Scope.checkouts_read,
    Scope.transactions_read,
    Scope.payouts_read,
    Scope.products_read,
    Scope.benefits_read,
    Scope.catalogs_read,
    Scope.events_read,
    Scope.meters_read,
    Scope.files_read,
    Scope.subscriptions_read,
    Scope.customers_read,
    Scope.members_read,
    Scope.wallets_read,
    Scope.disputes_read,
    Scope.customer_meters_read,
    Scope.customer_seats_read,
    Scope.orders_read,
    Scope.refunds_read,
    Scope.payments_read,
    Scope.metrics_read,
    Scope.webhooks_read,
    Scope.license_keys_read,
    Scope.customer_portal_read,
    Scope.notifications_read,
    Scope.notification_recipients_read,
    Scope.organization_access_tokens_read,
}

# What an unclaimed agent's tokens carry: the resources it may set up before the
# claim (ADR-0014). Declarative config is covered by its sections' scopes, minus
# webhooks. It can publish its catalog so people can try Polar end to end; an
# unclaimed organization can't take payments.
UNCLAIMED_AGENT_SCOPES: set[Scope] = {
    Scope.catalogs_read,
    Scope.catalogs_write,
    Scope.organizations_read,
    Scope.organizations_write,
    Scope.products_read,
    Scope.products_write,
    Scope.benefits_read,
    Scope.benefits_write,
    Scope.discounts_read,
    Scope.discounts_write,
    Scope.files_read,
    Scope.files_write,
    Scope.checkouts_read,
    Scope.checkouts_write,
    Scope.checkout_links_read,
    Scope.checkout_links_write,
    Scope.events_read,
    Scope.events_write,
    Scope.meters_read,
    Scope.meters_write,
    Scope.custom_fields_read,
    Scope.custom_fields_write,
}

PLATFORM_WEBHOOK_SCOPES = {Scope.platform_webhooks_read, Scope.platform_webhooks_write}
ENABLED_SCOPES = [
    s for s in Scope if s not in PLATFORM_WEBHOOK_SCOPES and s != Scope.payment_recovery
]

SCOPES_SUPPORTED = [
    s.value
    for s in ENABLED_SCOPES
    if s
    not in {
        Scope.identity_tokens_write,
        Scope.organization_access_tokens_read,
        Scope.organization_access_tokens_write,
    }
]

WORKLOAD_SCOPES = {Scope(s) for s in SCOPES_SUPPORTED} - {
    Scope.openid,
    Scope.profile,
    Scope.email,
    Scope.user_read,
    Scope.user_write,
}

PLATFORM_WORKLOAD_SCOPES = WORKLOAD_SCOPES | PLATFORM_WEBHOOK_SCOPES

# Publishing catalogs is granted to a token deliberately, so it's left out of
# OAuth clients' default scope and of claimed agents' tokens, which carry that
# default (ADR-0014).
DEFAULT_CLIENT_SCOPES = [s for s in SCOPES_SUPPORTED if s != Scope.catalogs_write]

CLAIMED_AGENT_SCOPES: set[Scope] = {Scope(scope) for scope in DEFAULT_CLIENT_SCOPES}

SCOPES_SUPPORTED_DISPLAY_NAMES: dict[Scope, str] = {
    Scope.openid: "OpenID",
    Scope.profile: "Read your profile",
    Scope.email: "Read your email address",
    Scope.user_read: "Read your user account",
    Scope.user_write: "Manage your user account",
    Scope.identity_tokens_write: "Issue short-lived CLI identity tokens",
    Scope.organizations_read: "Read your organizations",
    Scope.organizations_write: "Create or modify organizations",
    Scope.custom_fields_read: "Read custom fields",
    Scope.custom_fields_write: "Create or modify custom fields",
    Scope.discounts_read: "Read discounts",
    Scope.discounts_write: "Create or modify discounts",
    Scope.checkout_links_read: "Read checkout links",
    Scope.checkout_links_write: "Create or modify checkout links",
    Scope.checkouts_read: "Read checkout sessions",
    Scope.checkouts_write: "Create or modify checkout sessions",
    Scope.transactions_read: "Read transactions",
    Scope.transactions_write: "Create or modify transactions",
    Scope.payouts_read: "Read payouts",
    Scope.payouts_write: "Create or modify payouts",
    Scope.products_read: "Read products",
    Scope.products_write: "Create or modify products",
    Scope.benefits_read: "Read benefits",
    Scope.benefits_write: "Create or modify benefits",
    Scope.catalogs_read: "Read catalogs",
    Scope.catalogs_write: "Publish catalog changes",
    Scope.events_read: "Read events",
    Scope.events_write: "Create events",
    Scope.meters_read: "Read meters",
    Scope.meters_write: "Create or modify meters",
    Scope.files_read: "Read file uploads",
    Scope.files_write: "Create or modify file uploads",
    Scope.subscriptions_read: "Read subscriptions made on your organizations",
    Scope.subscriptions_write: (
        "Create or modify subscriptions made on your organizations"
    ),
    Scope.customers_read: "Read customers",
    Scope.customers_write: "Create or modify customers",
    Scope.members_read: "Read members",
    Scope.members_write: "Create or modify members",
    Scope.wallets_read: "Read wallets",
    Scope.wallets_write: "Create or modify wallets",
    Scope.disputes_read: "Read disputes",
    Scope.disputes_write: "Create or modify disputes",
    Scope.customer_meters_read: "Read customer meters",
    Scope.customer_sessions_write: "Create or modify customer sessions",
    Scope.member_sessions_write: "Create or modify member sessions",
    Scope.customer_seats_read: "Read customer seats",
    Scope.customer_seats_write: "Create or modify customer seats",
    Scope.orders_read: "Read orders made on your organizations",
    Scope.orders_write: "Modify orders made on your organizations",
    Scope.refunds_read: "Read refunds made on your organizations",
    Scope.refunds_write: "Create or modify refunds",
    Scope.payments_read: "Read payments made on your organizations",
    Scope.metrics_read: "Read metrics",
    Scope.metrics_write: "Create or modify metric definitions",
    Scope.webhooks_read: "Read webhooks",
    Scope.webhooks_write: "Create or modify webhooks",
    Scope.license_keys_read: "Read license keys",
    Scope.license_keys_write: "Modify license keys",
    Scope.customer_portal_read: "Read your orders, subscriptions and benefits",
    Scope.customer_portal_write: "Create or modify your orders, subscriptions and benefits",
    Scope.notifications_read: "Read notifications",
    Scope.notifications_write: "Mark notifications as read",
    Scope.notification_recipients_read: "Read notification recipients",
    Scope.notification_recipients_write: "Create or modify notification recipients",
    Scope.organization_access_tokens_read: "Read organization access tokens",
    Scope.organization_access_tokens_write: "Create or modify organization access tokens",
}


def scope_to_set(scope: str) -> set[Scope]:
    return {Scope(x) for x in scope.strip().split()}


def scope_to_list(scope: str) -> list[Scope]:
    return list(scope_to_set(scope))


def validate_scopes_within_caller(
    caller_scopes: set[Scope], requested_scopes: Iterable[str]
) -> None:
    excess = {Scope(s) for s in requested_scopes} - caller_scopes
    if excess:
        raise PolarRequestValidationError(
            [
                {
                    "type": "value_error",
                    "loc": ("body", "scopes"),
                    "msg": "Requested scopes exceed the caller's own scopes.",
                    "input": sorted(s.value for s in excess),
                }
            ]
        )
