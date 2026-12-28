"""Turns CanonicalRecords into a PrecheckReport of blockers, warnings and
per-entity import counts (design Appendices A and D), and classifies individual
records for the review drawer.

The per-record classification reuses the same `_check_*` predicates as the
report, so a record's importable/skipped status always matches the summary.
Each reason also carries a level: `action_required` when the merchant has to fix
something, `info` when there is nothing to fix.
"""

from collections import Counter
from collections.abc import AsyncIterable, Container, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from dateutil.relativedelta import relativedelta
from polar_currency import (
    PresentmentCurrency,
    format_currency,
    get_maximum_currency_amount,
    get_minimum_currency_amount,
)
from pydantic import TypeAdapter, ValidationError

from polar.customer.repository import CustomerStripeIdentity
from polar.discount.schemas import BasisPoints, DurationInMonths
from polar.enums import SubscriptionRecurringInterval, TaxBehavior
from polar.invoice.generator import format_date
from polar.kit.address import Address
from polar.kit.math import polar_round
from polar.models import Organization
from polar.models.organization import OrganizationStatus
from polar.product.schemas import PRODUCT_NAME_MAX_LENGTH, PRODUCT_NAME_MIN_LENGTH

from .canonical import (
    CanonicalAccount,
    CanonicalCollectionMethod,
    CanonicalCustomer,
    CanonicalDiscount,
    CanonicalDiscountDuration,
    CanonicalDiscountType,
    CanonicalPaymentMethod,
    CanonicalPaymentMethodType,
    CanonicalPrice,
    CanonicalPricingScheme,
    CanonicalProduct,
    CanonicalRecord,
    CanonicalSubscription,
    CanonicalSubscriptionAddOn,
    CanonicalSubscriptionStatus,
    PaymentMethodAssessment,
    PriceKey,
    SubscriptionDiscountBlock,
    assess_payment_method,
    canonical_price_key,
    customer_country_fallbacks,
    discount_started_at_for,
    polar_discount_amounts,
    polar_product_name,
    subscription_price_key,
    subscription_price_key_values,
)
from .schemas import (
    MerchantMigrationRecordItem,
    PrecheckEntity,
    PrecheckEntitySummary,
    PrecheckIssue,
    PrecheckIssueLevel,
    PrecheckReasonLevel,
    PrecheckRecordStatus,
    PrecheckReport,
)

RENEWAL_ENABLED_STATUSES = {OrganizationStatus.REVIEW, OrganizationStatus.ACTIVE}
SUPPORTED_INTERVALS = {interval.value for interval in SubscriptionRecurringInterval}
MAX_INTERVAL_COUNT = 999
NON_IMPORTABLE_STATUSES = {
    CanonicalSubscriptionStatus.past_due,
    CanonicalSubscriptionStatus.unpaid,
    CanonicalSubscriptionStatus.paused,
}

# Codes whose warning means a record won't import, by entity. Keep in sync with
# the `_check_*` methods so classification matches the report.
PRODUCT_DROP_CODES = {
    "one_time_product",
    "one_time_product_not_for_sale",
    "unsupported_recurring_interval",
    "product_name_too_short",
    "missing_default_currency_price",
}
PRICE_DROP_CODES = {
    "unsupported_pricing_scheme",
    "unsupported_price_amount",
    "unsupported_currency",
    "price_out_of_bounds",
}
SUBSCRIPTION_DROP_CODES = {
    "multiple_line_items",
    "unsupported_add_on_price",
    "unsupported_add_on_quantity",
    "add_on_tax_mismatch",
    "unsupported_quantity",
    "send_invoice_collection",
    "subscription_not_importable",
    "subscription_paused_collection",
    "subscription_managed_payments",
    "subscription_scheduled_end",
    "subscription_scheduled_change",
    "subscription_customer_balance",
    "subscription_pending_invoice_items",
    "subscription_stacked_discounts",
    "subscription_customer_discount",
    "subscription_item_discount",
    "subscription_scheduled_discount",
    "subscription_invoice_item_discount",
}
DISCOUNT_DROP_CODES = {
    "unsupported_percentage",
    "unsupported_fixed_amount",
    "unsupported_repeating_duration",
    "discount_products_not_importable",
    "discount_products_unreadable",
}
# Reasons the merchant has to act on. Every other code is informational: the
# record either imports as-is, or Polar can't take it and there is nothing to do.
ACTION_REQUIRED_CODES = {
    "customer_missing_email",
    "duplicate_customer_email",
    "product_name_too_short",
    "missing_default_currency_price",
    "product_not_sold_in_default_currency",
    "send_invoice_collection",
    "customer_stripe_id_conflict",
    "customer_subscribed_on_polar",
    "customer_tax_id_dropped",
    "customer_tax_exempt",
    "subscription_tax_behavior_unspecified",
    "subscription_customer_balance",
    "subscription_scheduled_change",
}
_DUPLICATE_PRODUCT_NAME_REASON = (
    "Another source product uses this name. Both import and share it in Polar."
)
_EXISTING_PRODUCT_NAME_REASON = (
    "A Polar product already uses this name. Importing adds a second one."
)
_DUPLICATE_CUSTOMER_EMAIL_REASON = (
    "Another source customer uses this email, and a Polar customer can only carry "
    "one source id. Merge them at the source, then run the pre-check again."
)
_CUSTOMER_CREDIT_REASON = (
    "The customer has a credit balance on Stripe that would lower their next "
    "invoice, and Polar can't carry it over. Settle it on Stripe, then run the "
    "pre-check again."
)
_CUSTOMER_DEBT_REASON = (
    "The customer owes a balance on Stripe that would be added to their next "
    "invoice, and Polar can't carry it over. Settle it on Stripe, then run the "
    "pre-check again."
)
_MISSING_EMAIL_REASON = (
    "The source customer has no email, so it can't be imported into Polar."
)
_SUBSCRIPTION_PRODUCT_MISSING_REASON = (
    "This subscription's price wasn't in the catalog Polar read from the "
    "source. "
    "That usually means the product was deleted. It stays on the source."
)
_SUBSCRIPTION_CURRENCY_MISMATCH_REASON = (
    "This subscription pays in {subscription_currency}, but its price is listed "
    "in {price_currency}. Polar can't tell the right amount to charge, so it "
    "stays on the source."
)
_SUBSCRIPTION_CURRENCY_UNKNOWN_REASON = (
    "Polar couldn't read which currency this subscription pays in, so it "
    "can't tell the right amount to charge. It stays on the source."
)
_SUBSCRIPTION_CUSTOMER_REASON = (
    "The customer for this subscription won't be imported, so it stays on the source."
)
_CUSTOMER_SUBSCRIBED_ON_POLAR_REASON = (
    "This customer already has a subscription on Polar. Moving this one too "
    "would bill them twice, so it stays on the source. If it's a duplicate, "
    "cancel it on the source. If they should keep both, contact Polar support."
)
_CUSTOMER_STRIPE_ID_CONFLICT_REASON = (
    "A Polar customer with this email is already tied to a different Stripe "
    "customer that still holds a saved card or an earlier migration's import, "
    "so this one stays on Stripe. Contact Polar support to resolve it."
)
_NO_IMPORTABLE_PRICE_REASON = (
    "None of this product's prices can be imported, so the product is skipped."
)
_INACTIVE_ONE_TIME_PRICE_REASON = (
    "The source no longer sells this one-time price, so it stays there."
)
_UNSOLD_PRICE_REASON = (
    "Polar sells one price per currency. Subscribers on this one keep paying what "
    "they pay today, and new customers get the one Polar sells."
)
_MISSING_COUNTRY_REASON = (
    "No billing or payment-method country was found. The customer will import, "
    "but Polar won't calculate tax until a billing country is added."
)
_TAX_ID_DROPPED_REASON = (
    "This customer had a tax ID or reverse charge on Stripe that can't be "
    "imported. Add a valid tax ID on Polar before the first renewal, or they'll "
    "be charged tax as a consumer."
)
_TAX_EXEMPT_REASON = (
    "This customer is tax-exempt on Stripe. Polar calculates tax as merchant of "
    "record and doesn't carry the exemption over, so they'll be charged tax from "
    "their first renewal on Polar. Let them know before you migrate."
)
_TAX_BEHAVIOR_UNSPECIFIED_REASON = (
    "The source doesn't say whether this price includes tax. Polar will treat "
    "it as tax-inclusive. Check that matches what the customer paid, and "
    "change it here if not."
)
_TRIALING_REASON = "On trial. Billing resumes on Polar when the trial ends."
_PAYMENT_REENTRY_REASON = (
    "The payment method can't be copied. It still moves to Polar, and renews "
    "with another card copied for this customer if there is one. Otherwise its "
    "next renewal fails and goes to dunning unless the customer re-enters their "
    "billing details first."
)
_PAYMENT_METHOD_MISSING_REASON = (
    "The source has no payment method for this subscription. It still moves "
    "to Polar, but its next renewal fails and goes to dunning unless the "
    "customer adds one first."
)
_PAYMENT_INDIA_CARD_REASON = (
    "This looks like an India-issued card. India requires a mandate for "
    "recurring charges, and it doesn't move with the card. The subscription "
    "still moves to Polar, but its next renewal is likely to fail and go to "
    "dunning unless the customer adds another payment method first."
)
_SUBSCRIPTION_DISCOUNT_REASON = (
    "This subscription's coupon isn't one Polar can import, so it stays on the "
    "source rather than renewing at full price."
)
_DISCOUNT_BLOCK_NOTICES = {
    SubscriptionDiscountBlock.stacked: (
        "This subscription stacks discounts Polar can't combine into one coupon, "
        "so the renewal amount wouldn't match. It stays on Stripe."
    ),
    SubscriptionDiscountBlock.customer: (
        "This customer has a coupon that also applies to other purchases, not "
        "just this subscription. Polar can't keep that without changing what "
        "they pay. It stays on Stripe."
    ),
    SubscriptionDiscountBlock.item: (
        "A discount applies to one item of this subscription, and Polar "
        "discounts the whole subscription. Moving it would change the charge, "
        "so it stays on Stripe."
    ),
    SubscriptionDiscountBlock.scheduled: (
        "A future phase of this subscription changes its discount. Polar would "
        "keep today's coupon, so a later invoice wouldn't match. It stays on "
        "Stripe."
    ),
    SubscriptionDiscountBlock.invoice_item: (
        "An invoice item on this subscription has its own discount. Polar "
        "can't apply that to the renewal, so it stays on Stripe."
    ),
}
_SUBSCRIPTION_DISCOUNT_CURRENCY_REASON = (
    "This coupon takes a fixed amount off in a currency Polar can't apply to "
    "this subscription. It stays on Stripe rather than renewing at a different "
    "price."
)
_SUBSCRIPTION_ADD_ON_DISCOUNT_REASON = (
    "This subscription's coupon only discounts some of its items in Stripe, "
    "while Polar would discount the plan and its add-on together. It stays on "
    "Stripe rather than renewing at a different price."
)
_SUBSCRIPTION_ADD_ON_PRICE_MISSING_REASON = (
    "Polar can't bill this subscription's add-on: we couldn't read its price "
    "in the subscription's currency (the product may have been deleted in "
    "Stripe), or the amount is one Polar doesn't support. It stays on Stripe."
)
_SUBSCRIPTION_DISCOUNT_START_REASON = (
    "The source doesn't say when this coupon was applied, so Polar can't "
    "continue its remaining duration. It stays on the source."
)
_MULTIPLE_DISCOUNTS_REASON = (
    "This subscription has more than one coupon. Polar keeps one; the others "
    "are dropped."
)
_EXTRA_PROMO_CODES_REASON = (
    "This coupon has extra promotion codes. Polar imports one checkout code "
    "and drops the rest."
)
_BASIS_POINTS = TypeAdapter(BasisPoints)
_DURATION_IN_MONTHS = TypeAdapter(DurationInMonths)


def _discount_block_issue(
    subscription: CanonicalSubscription,
) -> PrecheckIssue | None:
    if subscription.discount_block is None:
        return None
    try:
        block = SubscriptionDiscountBlock(subscription.discount_block)
    except ValueError:
        return None
    return PrecheckIssue(
        level=PrecheckIssueLevel.warning,
        code=block.value,
        message=_DISCOUNT_BLOCK_NOTICES[block],
        source_id=subscription.source_id,
    )


def _humanize_subscription_status(status: CanonicalSubscriptionStatus) -> str:
    return status.value.replace("_", " ").capitalize()


def _is_valid(adapter: TypeAdapter[Any], value: object) -> bool:
    try:
        adapter.validate_python(value)
        return True
    except ValidationError:
        return False


def _is_supported_currency(currency: str) -> bool:
    try:
        PresentmentCurrency(currency.lower())
        return True
    except ValueError:
        return False


def _importable_fixed_amounts(amounts: dict[str, int]) -> dict[str, int]:
    return {
        currency.value: amount
        for currency, amount in polar_discount_amounts(amounts).items()
    }


class PrecheckEngine:
    async def run(
        self,
        records: AsyncIterable[CanonicalRecord],
        organization: Organization,
        source_account: CanonicalAccount,
        existing_product_names: set[str] | None = None,
        *,
        include_one_time: bool = False,
    ) -> PrecheckReport:
        record_list = _merge_product_parts([record async for record in records])
        default_currency = organization.default_presentment_currency

        issues: list[PrecheckIssue] = list(self._check_organization(organization))
        issues.extend(self._check_account(source_account))

        products: list[CanonicalProduct] = []
        products_by_name: dict[str, set[str]] = {}
        discounts: list[CanonicalDiscount] = []
        email_counts: Counter[str] = Counter()
        customers_without_country = 0
        customers_without_email = 0

        for record in record_list:
            if isinstance(record, CanonicalProduct):
                products.append(record)
                products_by_name.setdefault(polar_product_name(record.name), set()).add(
                    record.product_source_id
                )
                issues.extend(
                    self._check_product(
                        record, default_currency, include_one_time=include_one_time
                    )
                )
            elif isinstance(record, CanonicalCustomer):
                if record.email:
                    email_counts[record.email.lower()] += 1
                else:
                    customers_without_email += 1
                if not record.country:
                    customers_without_country += 1
            elif isinstance(record, CanonicalSubscription):
                issues.extend(self._check_subscription(record))
            elif isinstance(record, CanonicalDiscount):
                discounts.append(record)
                issues.extend(self._check_discount(record))

        issues.extend(
            self._check_discount_product_eligibility(
                discounts, products, default_currency, include_one_time
            )
        )
        issues.extend(
            self._check_default_currency(products, default_currency, include_one_time)
        )
        issues.extend(self._check_duplicate_names(products_by_name))
        issues.extend(
            self._check_existing_products(
                products_by_name, existing_product_names or set()
            )
        )
        issues.extend(self._check_duplicate_emails(email_counts))
        issues.extend(self._check_missing_email(customers_without_email))
        issues.extend(self._check_missing_country(customers_without_country))

        return PrecheckReport(
            issues=issues,
            can_start=not any(
                issue.level == PrecheckIssueLevel.blocker for issue in issues
            ),
            entities=summarize_records(
                record_list, default_currency, include_one_time=include_one_time
            ),
        )

    def _check_organization(
        self, organization: Organization
    ) -> Iterable[PrecheckIssue]:
        if organization.status not in RENEWAL_ENABLED_STATUSES:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.blocker,
                code="organization_not_renewal_enabled",
                message=(
                    "The organization must be in a renewal-enabled status "
                    "(Review or Active) before migrating."
                ),
                source_id=None,
            )
        if organization.is_catalog_versioning_enabled:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.blocker,
                code="catalog_versioning_enabled",
                message="Products can't be imported once catalog versioning is enabled.",
                source_id=None,
            )

    def _check_account(self, account: CanonicalAccount) -> Iterable[PrecheckIssue]:
        if account.country == "IN":
            yield PrecheckIssue(
                level=PrecheckIssueLevel.blocker,
                code="india_account",
                message=(
                    "India (RBI) accounts can't move card data across the border, "
                    "so the card copy can't run."
                ),
                source_id=None,
            )

    def _check_default_currency(
        self,
        products: Sequence[CanonicalProduct],
        default_currency: str,
        include_one_time: bool,
    ) -> Iterable[PrecheckIssue]:
        """A catalog priced entirely in another currency imports nothing: every
        product is dropped for the same reason. Say it once, up front, with the
        two ways out, instead of leaving the merchant to read it off every row.
        """
        plans = plan_product_imports(
            products, default_currency, include_one_time=include_one_time
        )
        skips = [plans[product.source_id].skip for product in products]
        dropped_for_currency = [
            product
            for product, skip in zip(products, skips, strict=True)
            if skip is not None and skip.code == "missing_default_currency_price"
        ]
        if not dropped_for_currency:
            return
        # Some products still import, so their rows carry the reason on their own.
        if any(skip is None for skip in skips):
            return

        # Only the currencies Polar would have taken: naming a price it drops
        # anyway would send the merchant after a currency it can't switch to.
        currencies = sorted(
            {
                currency.upper()
                for product in dropped_for_currency
                for currency in self._importable_price_currencies(product)
            }
        )
        yield PrecheckIssue(
            level=PrecheckIssueLevel.blocker,
            code="no_default_currency_prices",
            message=(
                "No product can be imported. The ones that could be are priced "
                f"in {', '.join(currencies)}, and your organization's default "
                f"currency is {default_currency.upper()}. Change the default "
                "currency in your organization's payment settings, or add "
                f"{default_currency.upper()} prices at the source, then refresh."
            ),
            source_id=None,
        )

    def _check_product(
        self,
        product: CanonicalProduct,
        default_currency: str,
        *,
        include_one_time: bool = False,
    ) -> Iterable[PrecheckIssue]:
        # A product Polar can't represent is skipped along with its subscriptions,
        # rather than blocking the whole migration.
        dropped = False
        if product.recurring_interval is None and not include_one_time:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="one_time_product",
                message=(
                    "One-time products are imported only when you choose to "
                    "import everything, so this one stays on the source."
                ),
                source_id=product.source_id,
            )
            dropped = True
        elif product.recurring_interval is None and (
            product.archived or not any(price.active for price in product.prices)
        ):
            # Nobody is billed on a one-time price, so only what the source still
            # sells is worth bringing. This also leaves out the inactive prices
            # Stripe makes for a single Checkout Session or invoice.
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="one_time_product_not_for_sale",
                message=(
                    f"One-time product '{product.name}' isn't for sale at the "
                    "source (it's archived or has no active price), so it stays "
                    "there."
                ),
                source_id=product.source_id,
            )
            dropped = True
        elif product.recurring_interval is not None and (
            product.recurring_interval not in SUPPORTED_INTERVALS
            or not 1 <= product.recurring_interval_count <= MAX_INTERVAL_COUNT
        ):
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="unsupported_recurring_interval",
                message=(
                    f"Product '{product.name}' recurs every "
                    f"{product.recurring_interval_count} {product.recurring_interval}, "
                    "which Polar can't represent; it and its subscriptions won't "
                    "be imported."
                ),
                source_id=product.source_id,
            )
            dropped = True
        if not dropped and (
            not product.name
            or len(polar_product_name(product.name)) < PRODUCT_NAME_MIN_LENGTH
        ):
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="product_name_too_short",
                message=(
                    f"Product '{product.name or '(empty)'}' has a name shorter than "
                    f"{PRODUCT_NAME_MIN_LENGTH} characters, which Polar can't "
                    "represent; it and its subscriptions won't be imported."
                ),
                source_id=product.source_id,
            )
            dropped = True
        if not dropped and polar_product_name(product.name) != product.name.strip():
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="product_name_too_long",
                message=(
                    f"Product '{product.name}' has a name longer than "
                    f"{PRODUCT_NAME_MAX_LENGTH} characters. It imports with the "
                    f"first {PRODUCT_NAME_MAX_LENGTH} characters; you can rename "
                    "it in Polar afterwards."
                ),
                source_id=product.source_id,
            )
        for price in product.prices:
            yield from self._check_price(product, price)
        # Only worth reporting on a product that would otherwise import.
        if dropped:
            return
        importable_currencies = self._importable_price_currencies(product)
        for currency, count in importable_currencies.items():
            if count > 1:
                yield PrecheckIssue(
                    level=PrecheckIssueLevel.warning,
                    code="multiple_prices_same_currency",
                    message=(
                        f"Product '{product.name}' has {count} prices in "
                        f"{currency.upper()}. Polar sells one of them and keeps "
                        "the others as archived prices, so existing subscribers "
                        "keep paying what they pay today."
                    ),
                    source_id=product.source_id,
                )
        # A Polar product must price in the organization's default currency: it's
        # the fallback for every checkout that has no local price. A product with
        # no importable price at all is reported as such instead.
        if importable_currencies and default_currency not in importable_currencies:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="missing_default_currency_price",
                message=(
                    f"Product '{product.name}' has no price in "
                    f"{default_currency.upper()}, your organization's default "
                    "currency, so it and its subscriptions won't be imported. "
                    f"Add a {default_currency.upper()} price at the source, then "
                    "refresh."
                ),
                source_id=product.source_id,
            )

    def _importable_price_currencies(self, product: CanonicalProduct) -> Counter[str]:
        """How many prices Polar would take, per currency."""
        return Counter(price.currency.lower() for price in _importable_prices(product))

    def _check_price(
        self, product: CanonicalProduct, price: CanonicalPrice
    ) -> Iterable[PrecheckIssue]:
        if price.pricing_scheme != CanonicalPricingScheme.fixed:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="unsupported_pricing_scheme",
                message=(
                    f"Product '{product.name}' has a {price.pricing_scheme.value} "
                    "price (only fixed is supported); that price won't be imported."
                ),
                source_id=price.source_id,
            )
        elif price.amount is None:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="unsupported_price_amount",
                message=(
                    f"Product '{product.name}' has a price with no representable "
                    "amount (e.g. sub-cent); that price won't be imported."
                ),
                source_id=price.source_id,
            )
        if not _is_supported_currency(price.currency):
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="unsupported_currency",
                message=(
                    f"Product '{product.name}' has a price in {price.currency}, "
                    "which Polar doesn't support; that price won't be imported."
                ),
                source_id=price.source_id,
            )
        elif (
            price.amount is not None
            and price.amount != 0
            and not (
                get_minimum_currency_amount(price.currency)
                <= price.amount
                <= get_maximum_currency_amount(price.currency)
            )
        ):
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="price_out_of_bounds",
                message=(
                    f"Product '{product.name}' has a price outside the allowed "
                    f"range for {price.currency}; that price won't be imported."
                ),
                source_id=price.source_id,
            )

    def _check_duplicate_names(
        self, products_by_name: dict[str, set[str]]
    ) -> Iterable[PrecheckIssue]:
        for name, product_source_ids in products_by_name.items():
            if len(product_source_ids) > 1:
                yield PrecheckIssue(
                    level=PrecheckIssueLevel.warning,
                    code="duplicate_product_name",
                    message=(
                        f"Multiple products share the name '{name}'; they all "
                        "import and keep the shared name."
                    ),
                    source_id=None,
                )

    def _check_existing_products(
        self,
        products_by_name: dict[str, set[str]],
        existing_product_names: set[str],
    ) -> Iterable[PrecheckIssue]:
        # Warn, don't block: the product still imports, as a new Polar product next
        # to the existing one. Mapping onto it is a later, merchant-driven step.
        for name in products_by_name:
            if name.lower() in existing_product_names:
                yield PrecheckIssue(
                    level=PrecheckIssueLevel.warning,
                    code="product_exists_in_polar",
                    message=(
                        f"A Polar product named '{name}' already exists; importing "
                        "will create a duplicate."
                    ),
                    source_id=None,
                )

    def _check_duplicate_emails(
        self, email_counts: Counter[str]
    ) -> Iterable[PrecheckIssue]:
        for email, count in email_counts.items():
            if count > 1:
                yield PrecheckIssue(
                    level=PrecheckIssueLevel.warning,
                    code="duplicate_customer_email",
                    message=(
                        f"{count} source customers share the email '{email}'; the "
                        "duplicates and their subscriptions won't be imported."
                    ),
                    source_id=None,
                )

    def _check_missing_email(self, count: int) -> Iterable[PrecheckIssue]:
        if count > 0:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="customer_missing_email",
                message=(
                    f"{count} customers have no email; they and their subscriptions "
                    "won't be imported."
                ),
                source_id=None,
            )

    def _check_missing_country(self, count: int) -> Iterable[PrecheckIssue]:
        if count > 0:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="customer_missing_country",
                message=(
                    f"{count} customers have no billing country on the source. "
                    "Polar "
                    "will use a payment-method country when available; otherwise "
                    "they import without a country and tax isn't calculated."
                ),
                source_id=None,
            )

    def _check_subscription(
        self, subscription: CanonicalSubscription
    ) -> Iterable[PrecheckIssue]:
        source_id = subscription.source_id
        block_issue = _discount_block_issue(subscription)
        if block_issue is not None:
            yield block_issue
        if subscription.add_on is not None:
            yield from self._check_add_on(subscription, subscription.add_on)
        elif subscription.line_item_count > 1:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="multiple_line_items",
                message=(
                    "Subscription has items Polar can't carry as a plan and one "
                    "add-on billed with it; it won't be imported."
                ),
                source_id=source_id,
            )
        if subscription.quantity != 1:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="unsupported_quantity",
                message=(
                    f"Subscription has quantity {subscription.quantity}; Polar "
                    "doesn't support per-subscription quantity, so it won't be "
                    "imported."
                ),
                source_id=source_id,
            )
        if subscription.collection_method == CanonicalCollectionMethod.send_invoice:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="send_invoice_collection",
                message=(
                    "Invoice-collected subscriptions can't be handled; it won't "
                    "be imported."
                ),
                source_id=source_id,
            )
        if subscription.status in NON_IMPORTABLE_STATUSES:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="subscription_not_importable",
                message=(
                    f"This {_humanize_subscription_status(subscription.status).lower()} "
                    "subscription can't be imported yet; it stays with the "
                    "current provider."
                ),
                source_id=source_id,
            )
        if subscription.paused_collection:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="subscription_paused_collection",
                message=(
                    "Subscription has paused collection; it won't be imported and "
                    "stays on the current provider."
                ),
                source_id=source_id,
            )
        if subscription.managed_payments:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="subscription_managed_payments",
                message=(
                    "Sold through Stripe Managed Payments, where Link is the seller "
                    "and holds the card authorization. It stays on Stripe for now."
                ),
                source_id=source_id,
            )
        if subscription.cancel_at is not None and not subscription.cancel_at_period_end:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="subscription_scheduled_end",
                message=(
                    "It's set to end on the source on "
                    f"{format_date(subscription.cancel_at)}. Polar would keep "
                    "renewing it past that date, so it stays on the source until "
                    "it ends."
                ),
                source_id=source_id,
            )
        elif subscription.has_scheduled_changes:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="subscription_scheduled_change",
                message=(
                    "This subscription has a Stripe subscription schedule, which "
                    "can change its price, quantity, or end date later. Polar "
                    "can't run it. Release the schedule on Stripe (the "
                    "subscription stays as it is), then run the pre-check again."
                ),
                source_id=source_id,
            )
        if subscription.customer_balance:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="subscription_customer_balance",
                message=(
                    _CUSTOMER_CREDIT_REASON
                    if subscription.customer_balance < 0
                    else _CUSTOMER_DEBT_REASON
                ),
                source_id=source_id,
            )
        if subscription.has_pending_invoice_items:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="subscription_pending_invoice_items",
                message=(
                    "This subscription has pending charges or credits on Stripe "
                    "that would be lost. It stays on Stripe until they're "
                    "invoiced at the next renewal; run the pre-check again after "
                    "that."
                ),
                source_id=source_id,
            )
        if subscription.trialing:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="subscription_trialing",
                message="Subscription is on trial.",
                source_id=source_id,
            )
        payment_method_note = payment_method_reason(subscription.payment_method)
        if payment_method_note is not None:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code=payment_method_note.code,
                message=payment_method_note.message,
                source_id=source_id,
            )

    def _check_add_on(
        self, subscription: CanonicalSubscription, add_on: CanonicalSubscriptionAddOn
    ) -> Iterable[PrecheckIssue]:
        source_id = subscription.source_id
        if add_on.pricing_scheme != CanonicalPricingScheme.fixed:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="unsupported_add_on_price",
                message=(
                    "The add-on on this subscription isn't a flat price per "
                    "unit, so Polar can't bill it the same way; it won't be "
                    "imported."
                ),
                source_id=source_id,
            )
        if add_on.quantity < 1:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="unsupported_add_on_quantity",
                message=(
                    f"The add-on on this subscription has quantity "
                    f"{add_on.quantity}; Polar bills at least one unit, so it "
                    "won't be imported."
                ),
                source_id=source_id,
            )
        if (
            add_on.tax_rates_differ
            or add_on.price_tax_behavior != subscription.price_tax_behavior
        ):
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="add_on_tax_mismatch",
                message=(
                    "The add-on is taxed differently from the plan on the source, "
                    "and Polar taxes the whole subscription one way; it won't be "
                    "imported."
                ),
                source_id=source_id,
            )

    def _check_discount(self, discount: CanonicalDiscount) -> Iterable[PrecheckIssue]:
        source_id = discount.source_id
        if discount.discount_type == CanonicalDiscountType.percentage:
            if not _is_valid(_BASIS_POINTS, discount.basis_points):
                yield PrecheckIssue(
                    level=PrecheckIssueLevel.warning,
                    code="unsupported_percentage",
                    message=(
                        f"Coupon '{discount.name}' has a percentage Polar can't "
                        "represent, so it and subscriptions using it won't be imported."
                    ),
                    source_id=source_id,
                )
        elif not _importable_fixed_amounts(discount.amounts):
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="unsupported_fixed_amount",
                message=(
                    f"Coupon '{discount.name}' has no fixed amount in a currency "
                    "Polar supports, so it and subscriptions using it won't be imported."
                ),
                source_id=source_id,
            )
        if discount.duration == CanonicalDiscountDuration.repeating and not _is_valid(
            _DURATION_IN_MONTHS, discount.duration_in_months
        ):
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="unsupported_repeating_duration",
                message=(
                    f"Coupon '{discount.name}' repeats for a duration Polar can't "
                    "represent, so it and subscriptions using it won't be imported."
                ),
                source_id=source_id,
            )
        if discount.products_unreadable:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="discount_products_unreadable",
                message=(
                    f"We couldn't read which products coupon '{discount.name}' "
                    "applies to, so it and subscriptions using it won't be "
                    "imported."
                ),
                source_id=source_id,
            )
        if discount.extra_codes:
            yield PrecheckIssue(
                level=PrecheckIssueLevel.warning,
                code="discount_extra_codes",
                message=(
                    f"Coupon '{discount.name}' has extra promotion codes; Polar "
                    "imports one checkout code and drops the rest."
                ),
                source_id=source_id,
            )

    def _check_discount_product_eligibility(
        self,
        discounts: Sequence[CanonicalDiscount],
        products: Sequence[CanonicalProduct],
        default_currency: str,
        include_one_time: bool,
    ) -> Iterable[PrecheckIssue]:
        product_plans = plan_product_imports(
            products, default_currency, include_one_time=include_one_time
        )
        importable_product_source_ids = {
            product.product_source_id
            for product in products
            if product_plans[product.source_id].importable
        }
        for discount in discounts:
            skip = _discount_products_not_importable(
                discount, importable_product_source_ids
            )
            if skip is not None:
                yield PrecheckIssue(
                    level=PrecheckIssueLevel.warning,
                    code=skip.code,
                    message=skip.message,
                    source_id=discount.source_id,
                )


precheck_engine = PrecheckEngine()


def _merge_product_parts(records: Sequence[CanonicalRecord]) -> list[CanonicalRecord]:
    """An adapter yields a product in parts, one per page or price phase, and
    staging merges them into one row. The report does the same, so it judges
    the whole product once."""
    merged: list[CanonicalRecord] = []
    positions: dict[str, int] = {}
    for record in records:
        if isinstance(record, CanonicalProduct) and record.source_id in positions:
            index = positions[record.source_id]
            current = merged[index]
            assert isinstance(current, CanonicalProduct)
            prices = {canonical_price_key(price): price for price in current.prices}
            prices.update(
                {canonical_price_key(price): price for price in record.prices}
            )
            merged[index] = replace(record, prices=list(prices.values()))
            continue
        if isinstance(record, CanonicalProduct):
            positions[record.source_id] = len(merged)
        merged.append(record)
    return merged


def _interval_label(product: CanonicalProduct) -> str:
    if product.recurring_interval is None:
        return "One-time"
    count = product.recurring_interval_count
    if count == 1:
        return f"Every {product.recurring_interval}"
    return f"Every {count} {product.recurring_interval}s"


@dataclass(frozen=True)
class Reason:
    """Why a record is skipped, or what to know about one that isn't."""

    code: str
    message: str
    polar_customer_id: UUID | None = None

    @property
    def level(self) -> PrecheckReasonLevel:
        if self.code in ACTION_REQUIRED_CODES:
            return PrecheckReasonLevel.action_required
        return PrecheckReasonLevel.info


@dataclass(frozen=True)
class PriceDisplay:
    """The price shown on a priced review row."""

    amount: int | None = None
    currency: str | None = None
    recurring_interval: str | None = None
    recurring_interval_count: int | None = None

    @classmethod
    def of(cls, product: CanonicalProduct, price: CanonicalPrice) -> "PriceDisplay":
        return cls(
            price.amount,
            price.currency,
            product.recurring_interval,
            product.recurring_interval_count
            if product.recurring_interval is not None
            else None,
        )


def subscription_import_reason(
    subscription: CanonicalSubscription,
) -> Reason | None:
    """Why a subscription can't be taken on its own terms, ignoring what its
    product and customer do. The cutover re-reads the source weeks later and
    holds it to the same bar as the import did."""
    return _drop_reason(
        precheck_engine._check_subscription(subscription), SUBSCRIPTION_DROP_CODES
    )


def payment_method_reason(
    payment_method: CanonicalPaymentMethod | None,
) -> Reason | None:
    """What to know about the method a subscription will renew with on Polar.

    Never a reason to skip: the switch moves it either way, and a first renewal
    that can't be charged goes to dunning like any other."""
    match assess_payment_method(payment_method):
        case PaymentMethodAssessment.missing:
            return Reason("payment_method_missing", _PAYMENT_METHOD_MISSING_REASON)
        case PaymentMethodAssessment.paypal | PaymentMethodAssessment.not_copyable:
            return Reason("payment_method_requires_reentry", _PAYMENT_REENTRY_REASON)
        case PaymentMethodAssessment.india_card:
            return Reason("payment_method_india_card", _PAYMENT_INDIA_CARD_REASON)
        case PaymentMethodAssessment.copyable:
            return None


def _drop_reason(issues: Iterable[PrecheckIssue], codes: set[str]) -> Reason | None:
    for issue in issues:
        if issue.code in codes:
            return Reason(issue.code, issue.message)
    return None


def _pick_note(*notes: Reason | None) -> Reason | None:
    """The one note to show on an importable row, worth-acting-on first."""
    present = [note for note in notes if note is not None]
    for note in present:
        if note.level == PrecheckReasonLevel.action_required:
            return note
    return present[0] if present else None


def _item(
    entity: PrecheckEntity,
    source_id: str,
    title: str,
    subtitle: str | None,
    *,
    skip: Reason | None,
    note: Reason | None = None,
    price: PriceDisplay | None = None,
    product_name: str | None = None,
    product_source_id: str | None = None,
    customer_email: str | None = None,
    customer_name: str | None = None,
    customer_source_id: str | None = None,
    customer_country: str | None = None,
    customer_country_hint: str | None = None,
    customer_billing_address: Address | None = None,
    renews_at: datetime | None = None,
    automatic_tax: bool | None = None,
    tax_behavior: TaxBehavior | None = None,
    discount_name: str | None = None,
    discount_code: str | None = None,
    discount_duration: CanonicalDiscountDuration | None = None,
    discount_duration_in_months: int | None = None,
    discounted_amount: int | None = None,
    cancels_at_period_end: bool | None = None,
    payment_method_type: CanonicalPaymentMethodType | None = None,
    payment_method_assessment: PaymentMethodAssessment | None = None,
) -> MerchantMigrationRecordItem:
    """One review row. ``skip`` means it won't import; ``note`` only annotates a
    row that will."""
    reason = skip or note
    price = price or PriceDisplay()
    return MerchantMigrationRecordItem(
        # record_id and import_status come from the ledger via
        # `_attach_record_ids`; the classifier itself has none.
        record_id=None,
        import_status=None,
        entity=entity,
        source_id=source_id,
        title=title,
        subtitle=subtitle,
        product_name=product_name,
        product_source_id=product_source_id,
        customer_email=customer_email,
        customer_name=customer_name,
        customer_source_id=customer_source_id,
        customer_country=customer_country,
        customer_country_hint=customer_country_hint,
        customer_billing_address=customer_billing_address,
        amount=price.amount,
        currency=price.currency,
        recurring_interval=price.recurring_interval,
        recurring_interval_count=price.recurring_interval_count,
        status=(
            PrecheckRecordStatus.skipped if skip else PrecheckRecordStatus.importable
        ),
        reason=reason.message if reason else None,
        reason_code=reason.code if reason else None,
        reason_level=reason.level if reason else None,
        conflicting_customer_id=reason.polar_customer_id if reason else None,
        cutover_status=None,
        cutover_error=None,
        renews_at=renews_at,
        automatic_tax=automatic_tax,
        tax_behavior=tax_behavior,
        discount_name=discount_name,
        discount_code=discount_code,
        discount_duration=discount_duration,
        discount_duration_in_months=discount_duration_in_months,
        discounted_amount=discounted_amount,
        card_status=None,
        has_payment_method=None,
        payment_method_type=payment_method_type,
        payment_method_assessment=payment_method_assessment,
        dependencies_imported=None,
        cancels_at_period_end=cancels_at_period_end,
    )


def _price_display_by_key(
    products: Sequence[CanonicalProduct],
) -> dict[PriceKey, PriceDisplay]:
    return {
        canonical_price_key(price): PriceDisplay.of(product, price)
        for product in products
        for price in product.prices
    }


def _representative_price(
    product: CanonicalProduct, importable_prices: set[PriceKey]
) -> PriceDisplay:
    """The price to show on a product row: one that will actually be imported,
    falling back to the first when the product is skipped."""
    price = next(
        (
            price
            for price in product.prices
            if canonical_price_key(price) in importable_prices
        ),
        product.prices[0] if product.prices else None,
    )
    return PriceDisplay.of(product, price) if price else PriceDisplay()


def _duplicate_product_names(products: Sequence[CanonicalProduct]) -> set[str]:
    """A name is a duplicate only when two *distinct* source products share it;
    one product split into several interval rows keeps the same source id and is
    not a duplicate.
    """
    source_ids_by_name: dict[str, set[str]] = {}
    for product in products:
        source_ids_by_name.setdefault(polar_product_name(product.name), set()).add(
            product.product_source_id
        )
    return {name for name, ids in source_ids_by_name.items() if len(ids) > 1}


def _duplicate_customer_source_ids(
    customers: Sequence[CanonicalCustomer],
) -> set[str]:
    email_counts = Counter(c.email.lower() for c in customers if c.email)
    seen: set[str] = set()
    duplicates: set[str] = set()
    for customer in customers:
        key = customer.email.lower() if customer.email else ""
        if key and email_counts[key] > 1 and key in seen:
            duplicates.add(customer.source_id)
        if key:
            seen.add(key)
    return duplicates


def _product_items(
    products: Sequence[CanonicalProduct],
    existing_product_names: set[str],
    default_currency: str,
    include_one_time: bool,
) -> list[MerchantMigrationRecordItem]:
    # Use the importer's plan, so the report can't promise a product it will skip.
    plans = plan_product_imports(
        products, default_currency, include_one_time=include_one_time
    )
    duplicate_names = _duplicate_product_names(products)
    items: list[MerchantMigrationRecordItem] = []
    for product in products:
        plan = plans[product.source_id]
        # Sharing a name is allowed in Polar, so it only earns a note.
        note = _pick_note(
            Reason(
                "product_not_sold_in_default_currency",
                (
                    "The source no longer sells this product in "
                    f"{default_currency.upper()}, your organization's default "
                    "currency, so it imports archived: its subscribers move, but "
                    "new customers can't buy it. To sell it, add an active "
                    f"{default_currency.upper()} price at the source, then refresh."
                ),
            )
            if not product.archived and imports_archived(product, default_currency)
            else None,
            Reason("duplicate_product_name", _DUPLICATE_PRODUCT_NAME_REASON)
            if polar_product_name(product.name) in duplicate_names
            else None,
            Reason("product_exists_in_polar", _EXISTING_PRODUCT_NAME_REASON)
            if polar_product_name(product.name).lower() in existing_product_names
            else None,
        )
        items.append(
            _item(
                PrecheckEntity.products,
                product.product_source_id,
                product.name,
                _interval_label(product),
                skip=plan.skip,
                note=note,
                price=_representative_price(
                    product,
                    plan.importable_prices
                    & _sold_price_keys(product, default_currency),
                ),
                product_name=product.name,
                product_source_id=product.product_source_id,
            )
        )
    return items


def _price_items(
    products: Sequence[CanonicalProduct],
    default_currency: str,
    include_one_time: bool,
) -> list[MerchantMigrationRecordItem]:
    items: list[MerchantMigrationRecordItem] = []
    for product in products:
        # A price under a product that won't import can't import either.
        product_skip = _drop_reason(
            precheck_engine._check_product(
                product, default_currency, include_one_time=include_one_time
            ),
            PRODUCT_DROP_CODES,
        )
        sold = _sold_price_keys(product, default_currency)
        for price in product.prices:
            skip = (
                product_skip
                or _drop_reason(
                    precheck_engine._check_price(product, price), PRICE_DROP_CODES
                )
                or (
                    Reason("inactive_one_time_price", _INACTIVE_ONE_TIME_PRICE_REASON)
                    if product.recurring_interval is None and not price.active
                    else None
                )
            )
            note = (
                Reason("legacy_price", _UNSOLD_PRICE_REASON)
                if canonical_price_key(price) not in sold
                else None
            )
            subtitle = (
                "No amount"
                if price.amount is None
                else format_currency(price.amount, price.currency)
            )
            items.append(
                _item(
                    PrecheckEntity.prices,
                    price.source_id,
                    product.name,
                    subtitle,
                    skip=skip,
                    note=note,
                    price=PriceDisplay.of(product, price),
                    product_name=product.name,
                    product_source_id=product.product_source_id,
                )
            )
    return items


def _customer_items(
    customers: Sequence[CanonicalCustomer],
    subscriptions: Sequence[CanonicalSubscription],
    existing_customers: Mapping[str, CustomerStripeIdentity] | None = None,
) -> list[MerchantMigrationRecordItem]:
    # Use the importer's plan, so the report can't promise a customer it will skip.
    plans = plan_customer_imports(customers, existing_customers)
    hints = customer_country_fallbacks(customers, subscriptions)
    items: list[MerchantMigrationRecordItem] = []
    for customer in customers:
        country_fallback = hints.get(customer.source_id)
        note = _pick_note(
            Reason(
                "customer_country_from_payment_method",
                (
                    f"Billing country {country_fallback} came from a payment "
                    "method. Review it after import."
                ),
            )
            if not customer.country and country_fallback
            else None,
            Reason("customer_missing_country", _MISSING_COUNTRY_REASON)
            if not customer.country and not country_fallback
            else None,
            Reason("customer_tax_id_dropped", _TAX_ID_DROPPED_REASON)
            if customer.tax_id_dropped
            else None,
            Reason("customer_tax_exempt", _TAX_EXEMPT_REASON)
            if customer.tax_exempt
            else None,
        )
        effective_country = customer.country or country_fallback
        items.append(
            _item(
                PrecheckEntity.customers,
                customer.source_id,
                customer.email or customer.name or customer.source_id,
                effective_country or "No billing country",
                skip=plans[customer.source_id],
                note=note,
                customer_email=customer.email or None,
                customer_name=customer.name,
                customer_source_id=customer.source_id,
                customer_country=effective_country,
                customer_country_hint=country_fallback,
                customer_billing_address=customer.billing_address,
            )
        )
    return items


def _subscription_items(
    subscriptions: Sequence[CanonicalSubscription],
    products: Sequence[CanonicalProduct],
    customers: Sequence[CanonicalCustomer],
    discounts: Sequence[CanonicalDiscount],
    default_currency: str,
    existing_customers: Mapping[str, CustomerStripeIdentity] | None = None,
    include_one_time: bool = False,
) -> list[MerchantMigrationRecordItem]:
    # Use the importer's plan; the notes on top are display-only.
    plans = plan_subscription_imports(
        subscriptions,
        products,
        customers,
        default_currency,
        existing_customers,
        discounts,
        include_one_time=include_one_time,
    )
    customer_by_source = {c.source_id: c for c in customers}
    hints = customer_country_fallbacks(customers, subscriptions)
    product_by_price = _product_by_price_key(products)
    product_by_price_id = _product_by_price_source_id(products)
    price_by_key = _price_display_by_key(products)
    discounts_by_source = {discount.source_id: discount for discount in discounts}
    discount_plans = plan_discount_imports(
        discounts, products, default_currency, include_one_time=include_one_time
    )
    importable_discount_ids = _importable_discount_source_ids(discount_plans)
    items: list[MerchantMigrationRecordItem] = []
    for subscription in subscriptions:
        customer = customer_by_source.get(subscription.customer_source_id)
        country_fallback = (
            hints.get(customer.source_id) if customer is not None else None
        )
        note = _pick_note(
            Reason(
                "subscription_tax_behavior_unspecified",
                _TAX_BEHAVIOR_UNSPECIFIED_REASON,
            )
            if subscription.tax_behavior is None
            and subscription.automatic_tax is True
            and subscription.price_tax_behavior is None
            else None,
            Reason(
                "customer_country_from_payment_method",
                (
                    f"Billing country {country_fallback} came from a payment "
                    "method. Review it after import."
                ),
            )
            if customer is not None and not customer.country and country_fallback
            else None,
            Reason("customer_missing_country", _MISSING_COUNTRY_REASON)
            if customer is not None and not customer.country and not country_fallback
            else None,
            Reason("customer_tax_id_dropped", _TAX_ID_DROPPED_REASON)
            if customer is not None and customer.tax_id_dropped
            else None,
            Reason("customer_tax_exempt", _TAX_EXEMPT_REASON)
            if customer is not None and customer.tax_exempt
            else None,
            payment_method_reason(subscription.payment_method),
            Reason("subscription_trialing", _TRIALING_REASON)
            if subscription.trialing
            else None,
            Reason("subscription_multiple_discounts", _MULTIPLE_DISCOUNTS_REASON)
            if len(subscription.discount_source_ids) > 1
            else None,
            _add_on_note(subscription.add_on, product_by_price_id)
            if subscription.add_on is not None
            else None,
        )
        product = _product_for_subscription(
            subscription, product_by_price, product_by_price_id
        )
        title = (
            customer.email or customer.name or customer.source_id
            if customer
            else subscription.customer_source_id
        )
        key = subscription_price_key(subscription)
        kept_id = kept_discount_source_id(subscription, importable_discount_ids)
        kept_discount = discounts_by_source.get(kept_id) if kept_id else None
        price = price_by_key.get(key) if key is not None else None
        items.append(
            _item(
                PrecheckEntity.subscriptions,
                subscription.source_id,
                title,
                _humanize_subscription_status(subscription.status),
                skip=plans[subscription.source_id],
                note=note,
                price=price,
                product_name=product.name if product is not None else None,
                product_source_id=(
                    product.product_source_id if product is not None else None
                ),
                customer_email=customer.email if customer is not None else None,
                customer_name=customer.name if customer is not None else None,
                customer_source_id=subscription.customer_source_id,
                customer_country=(
                    customer.country or country_fallback
                    if customer is not None
                    else None
                ),
                customer_country_hint=country_fallback,
                customer_billing_address=(
                    customer.billing_address if customer is not None else None
                ),
                renews_at=subscription.current_period_end,
                automatic_tax=subscription.automatic_tax,
                tax_behavior=subscription.import_tax_behavior(),
                discount_name=kept_discount.name if kept_discount is not None else None,
                discount_code=kept_discount.code if kept_discount is not None else None,
                discount_duration=(
                    kept_discount.duration if kept_discount is not None else None
                ),
                discount_duration_in_months=(
                    kept_discount.duration_in_months
                    if kept_discount is not None
                    else None
                ),
                discounted_amount=(
                    renewal_amount_after_discount(subscription, kept_discount, price)
                    if kept_discount is not None and price is not None
                    else None
                ),
                cancels_at_period_end=subscription.cancel_at_period_end,
                payment_method_type=(
                    subscription.payment_method.type
                    if subscription.payment_method is not None
                    else None
                ),
                payment_method_assessment=assess_payment_method(
                    subscription.payment_method
                ),
            )
        )
    return items


def _add_on_note(
    add_on: CanonicalSubscriptionAddOn,
    product_by_price_id: dict[str, CanonicalProduct],
) -> Reason:
    product = product_by_price_id.get(add_on.price_source_id)
    add_on_name = f"'{product.name}'" if product is not None else "its add-on"
    return Reason(
        "subscription_add_on",
        (
            f"Moves together with its add-on: {add_on.quantity} × {add_on_name} "
            "keep billing on top of the plan, so the customer pays the same. "
            "Polar puts it on an archived copy of the plan, so your catalog "
            "doesn't change."
        ),
    )


def _product_by_price_key(
    products: Sequence[CanonicalProduct],
) -> dict[PriceKey, CanonicalProduct]:
    return {
        canonical_price_key(price): product
        for product in products
        for price in product.prices
    }


def _product_by_price_source_id(
    products: Sequence[CanonicalProduct],
) -> dict[str, CanonicalProduct]:
    return {
        price.source_id: product for product in products for price in product.prices
    }


def _product_for_subscription(
    subscription: CanonicalSubscription,
    product_by_price: dict[PriceKey, CanonicalProduct],
    product_by_price_id: dict[str, CanonicalProduct],
) -> CanonicalProduct | None:
    key = subscription_price_key(subscription)
    if key is not None and key in product_by_price:
        return product_by_price[key]
    return product_by_price_id.get(subscription.price_source_id)


def _subscription_product_skip_reason(
    subscription: CanonicalSubscription,
    products: Sequence[CanonicalProduct],
    product_plans: dict[str, ProductImportPlan],
    product_by_price: dict[PriceKey, CanonicalProduct],
    product_by_price_id: dict[str, CanonicalProduct],
) -> Reason:
    """Prefer the product or price skip reason when one is known."""
    product = _product_for_subscription(
        subscription, product_by_price, product_by_price_id
    )
    if product is None:
        return Reason(
            "subscription_product_not_importable",
            _SUBSCRIPTION_PRODUCT_MISSING_REASON,
        )
    plan = product_plans[product.source_id]
    if plan.skip is not None:
        return plan.skip
    if subscription.currency is None:
        return Reason(
            "subscription_currency_unknown", _SUBSCRIPTION_CURRENCY_UNKNOWN_REASON
        )
    key = subscription_price_key(subscription)
    for price in product.prices:
        if key is not None and canonical_price_key(price) == key:
            price_skip = _drop_reason(
                precheck_engine._check_price(product, price), PRICE_DROP_CODES
            )
            if price_skip is not None:
                return price_skip
            break
    else:
        other_currency = next(
            (
                price.currency
                for price in product.prices
                if price.source_id == subscription.price_source_id
            ),
            None,
        )
        if other_currency is not None:
            return Reason(
                "subscription_currency_mismatch",
                _SUBSCRIPTION_CURRENCY_MISMATCH_REASON.format(
                    subscription_currency=subscription.currency.upper(),
                    price_currency=other_currency.upper(),
                ),
            )
    return Reason(
        "subscription_product_not_importable",
        _SUBSCRIPTION_PRODUCT_MISSING_REASON,
    )


@dataclass(frozen=True)
class SplitRecords:
    """The staged catalog grouped by entity."""

    products: list[CanonicalProduct]
    customers: list[CanonicalCustomer]
    subscriptions: list[CanonicalSubscription]
    discounts: list[CanonicalDiscount]

    @classmethod
    def of(cls, records: Sequence[CanonicalRecord]) -> "SplitRecords":
        split = cls([], [], [], [])
        for record in records:
            if isinstance(record, CanonicalProduct):
                split.products.append(record)
            elif isinstance(record, CanonicalCustomer):
                split.customers.append(record)
            elif isinstance(record, CanonicalSubscription):
                split.subscriptions.append(record)
            elif isinstance(record, CanonicalDiscount):
                split.discounts.append(record)
        return split


def _blockers(issues: Iterable[PrecheckIssue]) -> list[PrecheckIssue]:
    return [issue for issue in issues if issue.level == PrecheckIssueLevel.blocker]


def account_blockers(source_account: CanonicalAccount) -> list[PrecheckIssue]:
    """Blockers that come from the source account itself rather than its catalog,
    so the caller can reject the source as soon as it's connected instead of at
    the import."""
    return _blockers(precheck_engine._check_account(source_account))


def import_blockers(
    organization: Organization, source_account: CanonicalAccount
) -> list[PrecheckIssue]:
    """Blockers that don't depend on the catalog, so the import can re-check them
    without re-reading the whole source."""
    return [
        *_blockers(precheck_engine._check_organization(organization)),
        *account_blockers(source_account),
    ]


def classify_records(
    records: Sequence[CanonicalRecord],
    entity: PrecheckEntity,
    default_currency: str,
    existing_product_names: set[str] | None = None,
    existing_customers: Mapping[str, CustomerStripeIdentity] | None = None,
    *,
    include_one_time: bool = False,
) -> list[MerchantMigrationRecordItem]:
    """Classify the source catalog into per-record rows of one entity type,
    each marked importable or skipped with a reason."""
    split = SplitRecords.of(records)
    if entity == PrecheckEntity.products:
        return _product_items(
            split.products,
            existing_product_names or set(),
            default_currency,
            include_one_time,
        )
    if entity == PrecheckEntity.prices:
        return _price_items(split.products, default_currency, include_one_time)
    if entity == PrecheckEntity.customers:
        return _customer_items(split.customers, split.subscriptions, existing_customers)
    if entity == PrecheckEntity.discounts:
        return _discount_items(
            split.discounts, split.products, default_currency, include_one_time
        )
    return _subscription_items(
        split.subscriptions,
        split.products,
        split.customers,
        split.discounts,
        default_currency,
        existing_customers,
        include_one_time,
    )


@dataclass
class ProductImportPlan:
    """The importer's decision for one canonical product (keyed by its
    ``source_id``, the ``(product, interval)`` composite). Either a skip with a
    reason, or the set of ``(source_id, currency)`` prices to create.
    """

    skip: Reason | None
    importable_prices: set[PriceKey]

    @property
    def importable(self) -> bool:
        return self.skip is None


def plan_product_imports(
    products: Sequence[CanonicalProduct],
    default_currency: str,
    *,
    include_one_time: bool = False,
) -> dict[str, ProductImportPlan]:
    """What the catalog importer should do with each canonical product, using the
    exact same predicates as the precheck report so imported == report-importable.

    A product is skipped when its own checks fail (one-time outside the
    everything scope, unsupported interval, no price in the organization's
    default currency) or when none of its prices
    can be imported (a product with no price is unsellable). Otherwise it imports
    with the prices that pass. Sharing a name with another product is fine: Polar
    doesn't require unique names.
    """
    plans: dict[str, ProductImportPlan] = {}
    for product in products:
        skip = _drop_reason(
            precheck_engine._check_product(
                product, default_currency, include_one_time=include_one_time
            ),
            PRODUCT_DROP_CODES,
        )
        if skip is not None:
            plans[product.source_id] = ProductImportPlan(skip, set())
            continue
        prices = {canonical_price_key(price) for price in _importable_prices(product)}
        if not prices:
            plans[product.source_id] = ProductImportPlan(
                Reason("no_importable_price", _NO_IMPORTABLE_PRICE_REASON), set()
            )
        else:
            plans[product.source_id] = ProductImportPlan(None, prices)
    return plans


def _importable_prices(product: CanonicalProduct) -> list[CanonicalPrice]:
    return [price for price in product.prices if is_importable_price(product, price)]


def is_importable_price(product: CanonicalProduct, price: CanonicalPrice) -> bool:
    # An inactive one-time price bills nobody, so there's nothing to keep it for.
    return (price.active or product.recurring_interval is not None) and (
        _drop_reason(precheck_engine._check_price(product, price), PRICE_DROP_CODES)
        is None
    )


def _sale_rank(price: CanonicalPrice) -> tuple[bool, bool, datetime]:
    return (
        price.active,
        price.is_default,
        price.created_at or datetime.min.replace(tzinfo=UTC),
    )


def imports_archived(product: CanonicalProduct, default_currency: str) -> bool:
    """An archived source product, or a live one the source no longer sells in
    the organization's default currency, imports as an archived Polar product:
    new customers can't buy it, and its prices still bill their subscribers."""
    return product.archived or not any(
        price.active and price.currency.lower() == default_currency
        for price in _importable_prices(product)
    )


def _sold_prices(
    product: CanonicalProduct, default_currency: str
) -> dict[str, CanonicalPrice]:
    """The price Polar sells in each currency: the source default, else the
    newest. A live product only sells prices the source still sells."""
    sellable_only = not imports_archived(product, default_currency)
    sold: dict[str, CanonicalPrice] = {}
    for price in _importable_prices(product):
        if sellable_only and not price.active:
            continue
        currency = price.currency.lower()
        current = sold.get(currency)
        if current is None or _sale_rank(price) > _sale_rank(current):
            sold[currency] = price
    return sold


def _sold_price_keys(product: CanonicalProduct, default_currency: str) -> set[PriceKey]:
    return {
        canonical_price_key(price)
        for price in _sold_prices(product, default_currency).values()
    }


def archived_price_keys(
    product: CanonicalProduct, default_currency: str
) -> set[PriceKey]:
    """Importable prices that bill another amount than the one Polar sells in
    their currency, or in a currency it doesn't sell. Each amount imports as an
    archived price on the same product, so its subscribers keep paying it. A
    price at the sold amount bills through the sold one."""
    sold = _sold_prices(product, default_currency)
    archived: set[PriceKey] = set()
    for price in _importable_prices(product):
        sold_price = sold.get(price.currency.lower())
        if sold_price is None or price.amount != sold_price.amount:
            archived.add(canonical_price_key(price))
    return archived


def plan_customer_imports(
    customers: Sequence[CanonicalCustomer],
    existing_customers: Mapping[str, CustomerStripeIdentity] | None = None,
) -> dict[str, Reason | None]:
    """Per customer ``source_id``, the skip reason or ``None`` when importable.
    A Polar customer is unique by email and carries a single source id, so of
    several customers sharing an email only the first can be imported; a customer
    with no email can't be imported at all."""
    duplicates = _duplicate_customer_source_ids(customers)
    existing = existing_customers or {}
    plans: dict[str, Reason | None] = {}
    for customer in customers:
        if customer.source_id in duplicates:
            plans[customer.source_id] = Reason(
                "duplicate_customer_email", _DUPLICATE_CUSTOMER_EMAIL_REASON
            )
        elif not customer.email:
            plans[customer.source_id] = Reason(
                "customer_missing_email", _MISSING_EMAIL_REASON
            )
        else:
            polar = existing.get(customer.email.lower())
            stripe_customer_id = customer.copied_stripe_customer_id
            if (
                polar is not None
                and polar.stripe_customer_id is not None
                and stripe_customer_id is not None
                and polar.stripe_customer_id != stripe_customer_id
            ):
                plans[customer.source_id] = stripe_id_conflict_reason(polar)
            else:
                plans[customer.source_id] = None
    return plans


def stripe_id_conflict_reason(polar: CustomerStripeIdentity) -> Reason:
    """Why a source customer can't take over the Polar customer with its email.
    A live Polar subscription is the one case the merchant can settle alone."""
    if polar.subscribed:
        return Reason(
            "customer_subscribed_on_polar",
            _CUSTOMER_SUBSCRIBED_ON_POLAR_REASON,
            polar_customer_id=polar.id,
        )
    return Reason(
        "customer_stripe_id_conflict",
        _CUSTOMER_STRIPE_ID_CONFLICT_REASON,
        polar_customer_id=polar.id,
    )


def _discount_items(
    discounts: Sequence[CanonicalDiscount],
    products: Sequence[CanonicalProduct],
    default_currency: str,
    include_one_time: bool,
) -> list[MerchantMigrationRecordItem]:
    plans = plan_discount_imports(
        discounts, products, default_currency, include_one_time=include_one_time
    )
    items: list[MerchantMigrationRecordItem] = []
    for discount in discounts:
        note = (
            Reason("discount_extra_codes", _EXTRA_PROMO_CODES_REASON)
            if discount.extra_codes
            else None
        )
        subtitle = discount.code or discount.discount_type.value
        items.append(
            _item(
                PrecheckEntity.discounts,
                discount.source_id,
                discount.name,
                subtitle,
                skip=plans[discount.source_id],
                note=note,
            )
        )
    return items


def plan_discount_imports(
    discounts: Sequence[CanonicalDiscount],
    products: Sequence[CanonicalProduct],
    default_currency: str,
    *,
    include_one_time: bool = False,
) -> dict[str, Reason | None]:
    """Per coupon ``source_id``, the skip reason or ``None`` when importable.

    A coupon restricted to source products Polar won't take is skipped rather
    than imported unrestricted (that would apply it to every Polar product).
    """
    product_plans = plan_product_imports(
        products, default_currency, include_one_time=include_one_time
    )
    importable_product_source_ids = {
        product.product_source_id
        for product in products
        if product_plans[product.source_id].importable
    }
    plans: dict[str, Reason | None] = {}
    for discount in discounts:
        skip = _drop_reason(
            precheck_engine._check_discount(discount), DISCOUNT_DROP_CODES
        )
        if skip is None:
            skip = _discount_products_not_importable(
                discount, importable_product_source_ids
            )
        plans[discount.source_id] = skip
    return plans


def _discount_products_not_importable(
    discount: CanonicalDiscount, importable_product_source_ids: set[str]
) -> Reason | None:
    if discount.product_source_ids and not any(
        product_source_id in importable_product_source_ids
        for product_source_id in discount.product_source_ids
    ):
        return Reason(
            "discount_products_not_importable",
            (
                f"Coupon '{discount.name}' only applies to products that "
                "won't be imported, so it stays on the source."
            ),
        )
    return None


def kept_discount_source_id(
    subscription: CanonicalSubscription,
    importable_discount_source_ids: Container[str],
) -> str | None:
    """The first coupon Polar will keep on this subscription, if any."""
    for source_id in subscription.discount_source_ids:
        if source_id in importable_discount_source_ids:
            return source_id
    return None


def renewal_amount_after_discount(
    subscription: CanonicalSubscription,
    discount: CanonicalDiscount,
    price: PriceDisplay,
) -> int | None:
    """What the next renewal costs once Polar applies the kept coupon, rounded
    the way Polar's own discounts round. None when the coupon won't discount
    that renewal, or the amount can't be told from the price alone."""
    if price.amount is None or price.currency is None:
        return None
    started_at = discount_started_at_for(subscription, discount.source_id)
    # A running trial first charges at its end, as the cutover bills it.
    trial_end = subscription.trial_end
    renewal = (
        trial_end
        if trial_end is not None and trial_end > datetime.now(UTC)
        else subscription.current_period_end
    )
    if (
        discount.duration == CanonicalDiscountDuration.repeating
        and discount.duration_in_months is not None
        and started_at is not None
        and renewal is not None
        and started_at + relativedelta(months=discount.duration_in_months) <= renewal
    ):
        return None
    if discount.discount_type == CanonicalDiscountType.percentage:
        if discount.basis_points is None:
            return None
        off = polar_round(Decimal(price.amount) * discount.basis_points / 10_000)
    else:
        # A fixed coupon is shared with the add-on, which this price leaves out.
        if subscription.add_on is not None:
            return None
        try:
            currency = PresentmentCurrency(price.currency.lower())
        except ValueError:
            return None
        fixed = polar_discount_amounts(discount.amounts).get(currency)
        if fixed is None:
            return None
        off = min(fixed, price.amount)
    return price.amount - off


def _importable_discount_source_ids(
    discount_plans: dict[str, Reason | None],
) -> set[str]:
    return {source_id for source_id, skip in discount_plans.items() if skip is None}


def _subscription_discount_skip(
    subscription: CanonicalSubscription,
    discounts_by_source: dict[str, CanonicalDiscount],
    discount_plans: dict[str, Reason | None],
) -> Reason | None:
    if not subscription.has_discount and not subscription.discount_source_ids:
        return None
    kept = kept_discount_source_id(
        subscription, _importable_discount_source_ids(discount_plans)
    )
    if kept is None:
        return Reason(
            "subscription_discount_not_importable", _SUBSCRIPTION_DISCOUNT_REASON
        )
    discount = discounts_by_source.get(kept)
    if discount is None:
        return Reason(
            "subscription_discount_not_importable", _SUBSCRIPTION_DISCOUNT_REASON
        )
    if subscription.add_on is not None and discount.product_source_ids:
        return Reason(
            "subscription_add_on_discount", _SUBSCRIPTION_ADD_ON_DISCOUNT_REASON
        )
    if discount.discount_type == CanonicalDiscountType.fixed:
        amounts = _importable_fixed_amounts(discount.amounts)
        currency = subscription.currency.lower() if subscription.currency else None
        if currency is None or currency not in amounts:
            return Reason(
                "subscription_discount_currency",
                _SUBSCRIPTION_DISCOUNT_CURRENCY_REASON,
            )
    if (
        discount.duration != CanonicalDiscountDuration.forever
        and discount_started_at_for(subscription, kept) is None
    ):
        return Reason(
            "subscription_discount_missing_start", _SUBSCRIPTION_DISCOUNT_START_REASON
        )
    return None


def plan_subscription_imports(
    subscriptions: Sequence[CanonicalSubscription],
    products: Sequence[CanonicalProduct],
    customers: Sequence[CanonicalCustomer],
    default_currency: str,
    existing_customers: Mapping[str, CustomerStripeIdentity] | None = None,
    discounts: Sequence[CanonicalDiscount] = (),
    *,
    include_one_time: bool = False,
) -> dict[str, Reason | None]:
    """Per subscription ``source_id``, the skip reason or ``None`` when
    importable. Mirrors the review drawer's per-subscription classification: a
    subscription can't import if its own checks fail or the product/price,
    customer, or coupon it depends on won't import."""
    product_plans = plan_product_imports(products, default_currency)
    importable_prices = {
        price for plan in product_plans.values() for price in plan.importable_prices
    }
    product_by_price = _product_by_price_key(products)
    product_by_price_id = _product_by_price_source_id(products)
    customer_plans = plan_customer_imports(customers, existing_customers)
    discount_plans = plan_discount_imports(
        discounts, products, default_currency, include_one_time=include_one_time
    )
    discounts_by_source = {discount.source_id: discount for discount in discounts}
    plans: dict[str, Reason | None] = {}
    for subscription in subscriptions:
        skip = subscription_import_reason(subscription)
        if skip is None:
            skip = _subscription_discount_skip(
                subscription, discounts_by_source, discount_plans
            )
        if (
            skip is None
            and subscription_price_key(subscription) not in importable_prices
        ):
            skip = _subscription_product_skip_reason(
                subscription,
                products,
                product_plans,
                product_by_price,
                product_by_price_id,
            )
        elif skip is None:
            customer_skip = customer_plans.get(subscription.customer_source_id)
            if customer_skip is not None:
                skip = customer_skip
            elif subscription.customer_source_id not in customer_plans:
                skip = Reason(
                    "subscription_customer_not_importable",
                    _SUBSCRIPTION_CUSTOMER_REASON,
                )
        if (
            skip is None
            and subscription.add_on is not None
            and add_on_unit_amount(subscription, products) is None
        ):
            skip = Reason(
                "subscription_add_on_price_missing",
                _SUBSCRIPTION_ADD_ON_PRICE_MISSING_REASON,
            )
        plans[subscription.source_id] = skip
    return plans


def add_on_unit_amount(
    subscription: CanonicalSubscription, products: Iterable[CanonicalProduct]
) -> int | None:
    """The add-on's per-unit amount in the subscription's currency, from a
    price the catalog would import."""
    if subscription.add_on is None:
        return None
    key = subscription_price_key_values(
        subscription.add_on.price_source_id, subscription.currency
    )
    if key is None:
        return None
    return next(
        (
            price.amount
            for product in products
            for price in _importable_prices(product)
            if canonical_price_key(price) == key
        ),
        None,
    )


def summarize_records(
    records: Sequence[CanonicalRecord],
    default_currency: str,
    *,
    include_one_time: bool = False,
) -> list[PrecheckEntitySummary]:
    """Per-entity counts of total/importable/skipped, computed from the same
    classification the review drawer shows."""
    summaries: list[PrecheckEntitySummary] = []
    for entity in PrecheckEntity:
        items = classify_records(
            records, entity, default_currency, include_one_time=include_one_time
        )
        importable = sum(
            1 for item in items if item.status == PrecheckRecordStatus.importable
        )
        summaries.append(
            PrecheckEntitySummary(
                entity=entity,
                total=len(items),
                importable=importable,
                skipped=len(items) - importable,
            )
        )
    return summaries
