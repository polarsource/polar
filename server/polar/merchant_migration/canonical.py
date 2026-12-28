"""Provider-agnostic records the adapters normalize into, so the precheck
engine and importer don't need to know which billing provider data came from."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from fastapi.encoders import jsonable_encoder
from polar_currency import PresentmentCurrency
from pydantic import TypeAdapter, ValidationError

from polar.discount.schemas import Amount, _code_validator
from polar.enums import TaxBehavior
from polar.kit.address import Address
from polar.models.merchant_migration_record import MerchantMigrationRecordType
from polar.product.schemas import PRODUCT_NAME_MAX_LENGTH
from polar.tax.tax_id import TaxID, TaxIDFormat


class CanonicalPricingScheme(StrEnum):
    fixed = "fixed"
    tiered = "tiered"
    metered = "metered"
    package = "package"


class CanonicalSubscriptionStatus(StrEnum):
    active = "active"
    trialing = "trialing"
    past_due = "past_due"
    unpaid = "unpaid"
    paused = "paused"
    canceled = "canceled"
    other = "other"


class CanonicalCollectionMethod(StrEnum):
    charge_automatically = "charge_automatically"
    send_invoice = "send_invoice"


class CanonicalPaymentMethodType(StrEnum):
    card = "card"
    kr_card = "kr_card"
    us_bank_account = "us_bank_account"
    sepa_debit = "sepa_debit"
    bacs_debit = "bacs_debit"
    link = "link"
    paypal = "paypal"
    other = "other"

    @property
    def requires_reentry(self) -> bool:
        return self in {
            CanonicalPaymentMethodType.kr_card,
            CanonicalPaymentMethodType.us_bank_account,
            CanonicalPaymentMethodType.sepa_debit,
            CanonicalPaymentMethodType.bacs_debit,
            CanonicalPaymentMethodType.link,
            CanonicalPaymentMethodType.paypal,
            CanonicalPaymentMethodType.other,
        }


@dataclass
class CanonicalPaymentMethod:
    source_id: str
    type: CanonicalPaymentMethodType
    # What a copy preserves, and so all there is to re-identify it by.
    last4: str | None = None
    brand: str | None = None
    exp_month: int | None = None
    exp_year: int | None = None
    # Cardholder billing country from `billing_details.address`. Hint only.
    billing_country: str | None = None
    # Card issuer country (`card.country`). Weaker than billing_country; hint only.
    card_country: str | None = None


class PaymentMethodAssessment(StrEnum):
    """What the source says about charging a subscription's method on Polar,
    before any card has been copied."""

    copyable = "copyable"
    # India requires an issuer mandate for recurring charges, and it stays
    # with the source account: the card copies but its renewals decline.
    india_card = "india_card"
    paypal = "paypal"
    not_copyable = "not_copyable"
    missing = "missing"


def assess_payment_method(
    payment_method: CanonicalPaymentMethod | None,
) -> PaymentMethodAssessment:
    if payment_method is None:
        return PaymentMethodAssessment.missing
    if payment_method.type == CanonicalPaymentMethodType.paypal:
        return PaymentMethodAssessment.paypal
    if payment_method.type.requires_reentry:
        return PaymentMethodAssessment.not_copyable
    # The issuer country decides; sources that don't expose it leave the
    # cardholder's country as the closest signal.
    if (payment_method.card_country or payment_method.billing_country) == "IN":
        return PaymentMethodAssessment.india_card
    return PaymentMethodAssessment.copyable


@dataclass
class CanonicalPrice:
    source_id: str
    currency: str
    # None when the source has no representable integer amount (e.g. a sub-cent
    # decimal price); such prices can't be imported.
    amount: int | None
    pricing_scheme: CanonicalPricingScheme
    # Picks the price Polar sells when a product has several in one currency.
    is_default: bool = False
    created_at: datetime | None = None
    # False when the source stopped selling it. It still bills its subscribers.
    active: bool = True


@dataclass
class CanonicalProduct:
    # In Polar the recurring interval lives on the product and a product holds
    # several prices (one per currency), so a source product is grouped per
    # interval: one CanonicalProduct = one Polar product = (source product,
    # interval), carrying all its prices, inactive ones included.
    source_id: str
    product_source_id: str
    name: str
    recurring_interval: str | None
    recurring_interval_count: int
    prices: list[CanonicalPrice]
    archived: bool = False

    type = MerchantMigrationRecordType.product


@dataclass
class CanonicalCustomer:
    source_id: str
    email: str
    name: str | None
    # From the source customer's own address.
    country: str | None
    # Card / payment-method fallback when `country` is missing. The importer
    # writes it to Polar billing_address, while retaining this field so the
    # review UI can disclose its provenance.
    country_hint: str | None = None
    billing_address: Address | None = None
    tax_id: TaxID | None = None
    tax_id_dropped: bool = False
    tax_exempt: bool = False
    # The Stripe customer holding the source's saved cards. A card copy keeps
    # this id, so the Polar customer takes it to reach the copied cards.
    stripe_customer_id: str | None = None

    type = MerchantMigrationRecordType.customer

    @property
    def copied_stripe_customer_id(self) -> str | None:
        """Stripe records staged before `stripe_customer_id` existed carry it as
        their source id."""
        if self.stripe_customer_id is not None:
            return self.stripe_customer_id
        if self.source_id.startswith("cus_"):
            return self.source_id
        return None


@dataclass
class CanonicalSubscriptionAddOn:
    """A second item billed per unit on top of the plan, like extra project
    slots. It moves as a unit-based price next to the plan's fixed price.

    Its amount comes from the staged catalog, like the plan's: a subscription
    item's price carries no ``currency_options``."""

    price_source_id: str
    quantity: int
    pricing_scheme: CanonicalPricingScheme
    price_tax_behavior: TaxBehavior | None = None
    tax_rates_differ: bool = False


@dataclass
class CanonicalSubscription:
    source_id: str
    customer_source_id: str
    price_source_id: str
    status: CanonicalSubscriptionStatus
    collection_method: CanonicalCollectionMethod
    # End may be None: the importer derives it from current_period_start + interval.
    current_period_start: datetime | None
    current_period_end: datetime | None
    trialing: bool
    paused_collection: bool
    line_item_count: int
    quantity: int
    payment_method: CanonicalPaymentMethod | None
    # True when the source subscription has any coupon. Kept so already-staged
    # rows still skip until a re-precheck fills ``discount_source_ids``.
    has_discount: bool = False
    # Coupon ids on the source, first one Polar will keep. Empty means none, or
    # the discounts array couldn't be expanded.
    discount_source_ids: list[str] = field(default_factory=list)
    # When the first coupon was applied. Prefer ``discount_starts`` for the
    # coupon Polar actually keeps.
    discount_started_at: datetime | None = None
    # Per-coupon apply times, so a later kept coupon doesn't inherit the first
    # (discarded) coupon's start.
    discount_starts: dict[str, datetime] = field(default_factory=dict)
    # Coupon on the Stripe customer. It bills this subscription only when the
    # subscription has no discounts of its own. Resolved before the row is stored.
    customer_discount_source_id: str | None = None
    customer_discount_started_at: datetime | None = None
    # Set when the source discount would change the charge if Polar kept one
    # coupon. The subscription stays on Stripe.
    discount_block: str | None = None
    # The customer already asked to stop. A selected cutover takes it over and
    # keeps this end instead of renewing it.
    cancel_at_period_end: bool = False
    # The stop comment recorded this flag. A retry must trust it over the import
    # snapshot, which can be stale in either direction.
    cancel_at_period_end_known: bool = False
    # A fixed date the source stops it on. Stripe also fills it in for
    # ``cancel_at_period_end``, so only a date without that flag is its own end.
    cancel_at: datetime | None = None
    # A source schedule is attached. It can change or end it later, which Polar
    # can't carry.
    has_scheduled_changes: bool = False
    # When and why the customer asked for that end, while it's still pending.
    canceled_at: datetime | None = None
    cancellation_reason: str | None = None
    # When the source trial ends, so the cutover can keep the subscription
    # trialing on Polar until then instead of billing it early.
    trial_end: datetime | None = None
    # This migration already stopped it on the source. Set when re-reading at
    # cutover, so a retry after a crash finishes the move instead of reading its
    # own cancellation as the customer having churned.
    stopped_for_migration: bool = False
    # The source still has to collect its latest invoice, like a renewal it
    # drafts and charges an hour later. Stopping it now could drop that payment.
    # Only read at cutover.
    latest_invoice_unpaid: bool = False
    # The renewal day before any month-end clamping. A period boundary can't be
    # trusted for it: a 31st anchor reads as Feb 28 in a February period.
    anchor_day: int | None = None
    currency: str | None = None
    # Whether the source computed tax on this subscription. None when the source
    # doesn't say. Polar always computes its own, so a subscription that billed
    # tax-free on the source will start being taxed after the switch.
    automatic_tax: bool | None = None
    # Stripe Price.tax_behavior when it is inclusive/exclusive. None if missing
    # or unspecified — that must not be guessed as exclusive.
    price_tax_behavior: TaxBehavior | None = None
    # Legacy Stripe TaxRate lists on the subscription or its first item.
    has_tax_rates: bool = False
    # How those tax rates apply: each rate says whether it's inclusive, and that,
    # not the price, sets what the customer pays. None when the rates disagree.
    tax_rate_behavior: TaxBehavior | None = None
    # Merchant pin at review. None means compute from the source fields above.
    tax_behavior: TaxBehavior | None = None
    # Stripe customer balance in minor units; negative is a credit. The source
    # applies it to the next invoice and Polar has nowhere to carry it. None when
    # the customer wasn't expanded.
    customer_balance: int | None = None
    # Charges or credits queued for the next invoice, like a mid-cycle
    # proration. The switch stops the source without invoicing them, and Polar
    # doesn't carry them over.
    has_pending_invoice_items: bool = False
    # Sold through Stripe Managed Payments: Link is the seller and holds the card
    # authorization, so the merchant can't hand it to Polar.
    managed_payments: bool = False
    # Set on a two-item subscription when the second item reads as an add-on.
    # ``price_source_id`` and the fields above then describe the plan.
    add_on: CanonicalSubscriptionAddOn | None = None
    # Lemon Squeezy: the order item that started it, which its license key
    # belongs to. The key itself is read at cutover, never staged.
    order_item_source_id: str | None = None

    type = MerchantMigrationRecordType.subscription

    def import_tax_behavior(self) -> TaxBehavior:
        if self.tax_behavior is not None:
            return self.tax_behavior
        if self.automatic_tax is True and self.price_tax_behavior is not None:
            return self.price_tax_behavior
        if self.tax_rate_behavior is not None:
            return self.tax_rate_behavior
        if self.has_tax_rates and self.price_tax_behavior is not None:
            return self.price_tax_behavior
        return TaxBehavior.inclusive


class CanonicalDiscountType(StrEnum):
    fixed = "fixed"
    percentage = "percentage"


class CanonicalDiscountDuration(StrEnum):
    once = "once"
    forever = "forever"
    repeating = "repeating"


class SubscriptionDiscountBlock(StrEnum):
    """Why a source discount can't be copied onto a Polar subscription."""

    stacked = "subscription_stacked_discounts"
    customer = "subscription_customer_discount"
    item = "subscription_item_discount"
    scheduled = "subscription_scheduled_discount"
    invoice_item = "subscription_invoice_item_discount"


@dataclass
class CanonicalDiscount:
    """A source coupon. Polar stores one discount per coupon; extra promotion
    codes are counted on ``extra_codes`` and dropped."""

    source_id: str
    name: str
    discount_type: CanonicalDiscountType
    duration: CanonicalDiscountDuration
    duration_in_months: int | None = None
    basis_points: int | None = None
    amounts: dict[str, int] = field(default_factory=dict)
    code: str | None = None
    extra_codes: int = 0
    ends_at: datetime | None = None
    # Remaining redemptions (source max minus already redeemed). None when the
    # source has no cap; 0 when the cap is already spent.
    max_redemptions: int | None = None
    product_source_ids: list[str] = field(default_factory=list)
    # The coupon is limited to some products, but the source wouldn't say which.
    products_unreadable: bool = False

    type = MerchantMigrationRecordType.discount


CanonicalBenefitType = Literal["license_keys", "downloadables", "custom"]


@dataclass
class CanonicalBenefitFile:
    source_id: str
    name: str
    size: int


@dataclass
class CanonicalBenefitLink:
    title: str
    url: str


@dataclass
class CanonicalLicenseKeySettings:
    activation_limit: int | None
    # Both None when keys never expire.
    expires_ttl: int | None
    expires_timeframe: Literal["day", "month", "year"] | None


@dataclass
class CanonicalBenefit:
    """Access a source product gives, offered to become a Polar benefit.

    Staged at precheck, so setting benefits up never reads the source again.
    ``source_id`` is stable across reads, so a retry finds the benefit it
    already created."""

    source_id: str
    kind: CanonicalBenefitType
    description: str
    product_source_ids: list[str]
    license_keys: CanonicalLicenseKeySettings | None = None
    files: list[CanonicalBenefitFile] = field(default_factory=list)
    links: list[CanonicalBenefitLink] = field(default_factory=list)
    # Buyers of a one-time product have it on the source.
    for_one_time: bool = False

    type = MerchantMigrationRecordType.benefit


@dataclass
class CanonicalLicenseKeyActivation:
    """A device the key is activated on. Its id is a UUID4, so Polar keeps it
    and the device's saved id validates on Polar as is."""

    id: str
    label: str


@dataclass
class CanonicalLicenseKey:
    key: str
    activations: list[CanonicalLicenseKeyActivation] = field(default_factory=list)
    expires_at: datetime | None = None


@dataclass
class CanonicalPurchase:
    """A paid one-time purchase whose buyer keeps the product's benefits."""

    source_id: str
    product_source_id: str
    email: str
    name: str | None
    license_key: CanonicalLicenseKey | None
    # Lemon Squeezy product of the variant, which outlives a deleted variant.
    source_product_id: str | None = None
    # The buyer's key was disabled or has expired: they don't get one on Polar.
    license_key_disabled: bool = False


@dataclass
class CanonicalAccount:
    """Source-account-level facts the precheck needs but that aren't per-record."""

    country: str | None
    # The source is a Connect platform *and* has connected accounts, whose data
    # can't be copied. A platform with none has nothing to leave behind.
    has_connected_accounts: bool


CanonicalRecord = (
    CanonicalProduct
    | CanonicalCustomer
    | CanonicalSubscription
    | CanonicalDiscount
    | CanonicalBenefit
)
PriceKey = tuple[str, str]


def customer_country_fallbacks(
    customers: Sequence[CanonicalCustomer],
    subscriptions: Sequence[CanonicalSubscription],
) -> dict[str, str]:
    payment_methods: dict[str, list[CanonicalPaymentMethod]] = {}
    for subscription in subscriptions:
        if subscription.payment_method is not None:
            payment_methods.setdefault(subscription.customer_source_id, []).append(
                subscription.payment_method
            )
    fallbacks: dict[str, str] = {}
    for customer in customers:
        if customer.country:
            continue
        if customer.country_hint:
            fallbacks[customer.source_id] = customer.country_hint
            continue
        methods = payment_methods.get(customer.source_id, [])
        fallback = next(
            (method.billing_country for method in methods if method.billing_country),
            None,
        ) or next(
            (method.card_country for method in methods if method.card_country),
            None,
        )
        if fallback:
            fallbacks[customer.source_id] = fallback
    return fallbacks


def price_key(source_id: str, currency: str) -> PriceKey:
    return source_id, currency.lower()


def canonical_price_key(price: CanonicalPrice) -> PriceKey:
    return price_key(price.source_id, price.currency)


def subscription_price_key(subscription: CanonicalSubscription) -> PriceKey | None:
    return subscription_price_key_values(
        subscription.price_source_id, subscription.currency
    )


def subscription_price_key_values(
    source_id: str,
    currency: str | None,
) -> PriceKey | None:
    if currency is None:
        return None
    return price_key(source_id, currency)


_AMOUNT = TypeAdapter(Amount)


def customer_discount_action(
    subscription_product_id: str | None,
    applies_to_product_ids: list[str] | None,
) -> Literal["apply", "ignore", "block"]:
    """Whether a customer coupon can stand in for one subscription coupon.

    Stripe puts a customer coupon on every recurring invoice. Polar can only
    attach it to this subscription, so that matches only when the coupon is
    limited to this product. An unrestricted coupon, or one that also lists
    other products, would discount purchases this subscription doesn't cover.
    A coupon that doesn't list this product doesn't change this charge.
    """
    if not applies_to_product_ids or subscription_product_id is None:
        return "block"
    if subscription_product_id not in applies_to_product_ids:
        return "ignore"
    if any(
        product_id != subscription_product_id for product_id in applies_to_product_ids
    ):
        return "block"
    return "apply"


def apply_customer_discount(
    subscription: CanonicalSubscription,
    subscription_product_id: str | None,
    applies_to_product_ids: list[str] | None,
) -> CanonicalSubscription:
    """Fold a customer coupon into ``discount_source_ids``, or block the import."""
    coupon_id = subscription.customer_discount_source_id
    if (
        coupon_id is None
        or subscription.discount_block is not None
        or subscription.discount_source_ids
    ):
        return subscription
    action = customer_discount_action(subscription_product_id, applies_to_product_ids)
    if action == "ignore":
        return replace(
            subscription,
            has_discount=False,
            customer_discount_source_id=None,
            customer_discount_started_at=None,
        )
    if action == "block":
        return replace(
            subscription,
            has_discount=True,
            discount_block=SubscriptionDiscountBlock.customer,
        )
    started_at = subscription.customer_discount_started_at
    starts = dict(subscription.discount_starts)
    if started_at is not None:
        starts[coupon_id] = started_at
    return replace(
        subscription,
        has_discount=True,
        discount_source_ids=[coupon_id],
        discount_started_at=started_at,
        discount_starts=starts,
        customer_discount_source_id=None,
        customer_discount_started_at=None,
    )


def discount_started_at_for(
    subscription: CanonicalSubscription, source_id: str
) -> datetime | None:
    """When ``source_id`` was applied. Falls back to the first coupon's start
    for staged rows extracted before per-coupon timestamps were stored."""
    if source_id in subscription.discount_starts:
        return subscription.discount_starts[source_id]
    if subscription.discount_source_ids[:1] == [source_id]:
        return subscription.discount_started_at
    return None


def polar_product_name(name: str) -> str:
    return name.strip()[:PRODUCT_NAME_MAX_LENGTH].rstrip()


def polar_discount_code(raw: str | None) -> str | None:
    """Stripe promotion codes may include dashes; Polar codes are alphanumeric."""
    if raw is None:
        return None
    cleaned = "".join(character for character in raw if character.isalnum())
    try:
        return _code_validator(cleaned)
    except ValueError:
        return None


def polar_discount_amounts(amounts: dict[str, int]) -> dict[PresentmentCurrency, int]:
    polar_amounts: dict[PresentmentCurrency, int] = {}
    for currency, amount in amounts.items():
        try:
            key = PresentmentCurrency(currency.lower())
        except ValueError:
            continue
        try:
            polar_amounts[key] = _AMOUNT.validate_python(amount)
        except ValidationError:
            continue
    return polar_amounts


def tighter_cap(*caps: int | None) -> int | None:
    defined = [cap for cap in caps if cap is not None]
    return min(defined) if defined else None


def earlier_datetime(*values: datetime | None) -> datetime | None:
    defined = [value for value in values if value is not None]
    return min(defined) if defined else None


def serialize(record: CanonicalRecord) -> dict[str, Any]:
    """JSON-safe dict for the ``canonical`` column; the DB serializer can't
    encode the ``CanonicalSubscription`` datetimes on its own."""
    return jsonable_encoder(record)


def parse_datetime(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def parse_tax_behavior(value: object | None) -> TaxBehavior | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return TaxBehavior(value)
    except ValueError:
        return None


def deserialize(
    type: MerchantMigrationRecordType, data: dict[str, Any]
) -> CanonicalRecord:
    """Rebuild a canonical record from a stored ``canonical`` dict, the inverse
    of ``serialize``. Lets consumers work off the staged ledger instead of
    re-reading the source."""
    match type:
        case MerchantMigrationRecordType.product:
            return CanonicalProduct(
                source_id=data["source_id"],
                product_source_id=data["product_source_id"],
                name=data["name"],
                recurring_interval=data["recurring_interval"],
                recurring_interval_count=data["recurring_interval_count"],
                prices=[
                    CanonicalPrice(
                        source_id=price["source_id"],
                        currency=price["currency"],
                        amount=price["amount"],
                        pricing_scheme=CanonicalPricingScheme(price["pricing_scheme"]),
                        is_default=price.get("is_default", False),
                        created_at=parse_datetime(price.get("created_at")),
                        active=price.get("active", True),
                    )
                    for price in data["prices"]
                ],
                archived=data.get("archived", False),
            )
        case MerchantMigrationRecordType.customer:
            billing_address = data.get("billing_address")
            tax_id_data = data.get("tax_id")
            return CanonicalCustomer(
                source_id=data["source_id"],
                email=data["email"],
                name=data["name"],
                country=data["country"],
                country_hint=data.get("country_hint"),
                billing_address=(
                    Address.model_validate(billing_address)
                    if billing_address is not None
                    else None
                ),
                tax_id=(
                    (tax_id_data[0], TaxIDFormat(tax_id_data[1]))
                    if tax_id_data
                    else None
                ),
                tax_id_dropped=data.get("tax_id_dropped", False),
                tax_exempt=data.get("tax_exempt", False),
                stripe_customer_id=data.get("stripe_customer_id"),
            )
        case MerchantMigrationRecordType.subscription:
            payment_method = data["payment_method"]
            add_on = data.get("add_on")
            return CanonicalSubscription(
                source_id=data["source_id"],
                customer_source_id=data["customer_source_id"],
                price_source_id=data["price_source_id"],
                status=CanonicalSubscriptionStatus(data["status"]),
                collection_method=CanonicalCollectionMethod(data["collection_method"]),
                current_period_start=parse_datetime(data["current_period_start"]),
                current_period_end=parse_datetime(data["current_period_end"]),
                trialing=data["trialing"],
                paused_collection=data["paused_collection"],
                line_item_count=data["line_item_count"],
                quantity=data["quantity"],
                payment_method=CanonicalPaymentMethod(
                    source_id=payment_method["source_id"],
                    type=CanonicalPaymentMethodType(payment_method["type"]),
                    last4=payment_method.get("last4"),
                    brand=payment_method.get("brand"),
                    exp_month=payment_method.get("exp_month"),
                    exp_year=payment_method.get("exp_year"),
                    billing_country=payment_method.get("billing_country"),
                    card_country=payment_method.get("card_country"),
                )
                if payment_method is not None
                else None,
                has_discount=data.get("has_discount", False)
                or bool(data.get("discount_source_ids")),
                discount_source_ids=list(data.get("discount_source_ids") or []),
                discount_started_at=parse_datetime(data.get("discount_started_at")),
                discount_starts={
                    source_id: started_at
                    for source_id, raw in (data.get("discount_starts") or {}).items()
                    if (started_at := parse_datetime(raw)) is not None
                },
                customer_discount_source_id=data.get("customer_discount_source_id"),
                customer_discount_started_at=parse_datetime(
                    data.get("customer_discount_started_at")
                ),
                discount_block=data.get("discount_block"),
                cancel_at_period_end=data.get("cancel_at_period_end", False),
                cancel_at_period_end_known=data.get(
                    "cancel_at_period_end_known", False
                ),
                cancel_at=parse_datetime(data.get("cancel_at")),
                has_scheduled_changes=data.get("has_scheduled_changes", False),
                canceled_at=parse_datetime(data.get("canceled_at")),
                cancellation_reason=data.get("cancellation_reason"),
                trial_end=parse_datetime(data.get("trial_end")),
                stopped_for_migration=data.get("stopped_for_migration", False),
                latest_invoice_unpaid=data.get("latest_invoice_unpaid", False),
                anchor_day=data.get("anchor_day"),
                currency=data.get("currency"),
                automatic_tax=data.get("automatic_tax"),
                price_tax_behavior=parse_tax_behavior(data.get("price_tax_behavior")),
                has_tax_rates=bool(data.get("has_tax_rates", False)),
                tax_rate_behavior=parse_tax_behavior(data.get("tax_rate_behavior")),
                tax_behavior=parse_tax_behavior(data.get("tax_behavior")),
                customer_balance=data.get("customer_balance"),
                has_pending_invoice_items=data.get("has_pending_invoice_items", False),
                managed_payments=data.get("managed_payments", False),
                add_on=CanonicalSubscriptionAddOn(
                    price_source_id=add_on["price_source_id"],
                    quantity=add_on["quantity"],
                    pricing_scheme=CanonicalPricingScheme(add_on["pricing_scheme"]),
                    price_tax_behavior=parse_tax_behavior(
                        add_on.get("price_tax_behavior")
                    ),
                    tax_rates_differ=bool(add_on.get("tax_rates_differ", False)),
                )
                if add_on is not None
                else None,
                order_item_source_id=data.get("order_item_source_id"),
            )
        case MerchantMigrationRecordType.discount:
            return CanonicalDiscount(
                source_id=data["source_id"],
                name=data["name"],
                discount_type=CanonicalDiscountType(data["discount_type"]),
                duration=CanonicalDiscountDuration(data["duration"]),
                duration_in_months=data["duration_in_months"],
                basis_points=data["basis_points"],
                amounts=dict(data["amounts"]),
                code=data["code"],
                extra_codes=data["extra_codes"],
                ends_at=parse_datetime(data["ends_at"]),
                max_redemptions=data["max_redemptions"],
                product_source_ids=list(data["product_source_ids"]),
                products_unreadable=data.get("products_unreadable", False),
            )
        case MerchantMigrationRecordType.benefit:
            license_keys = data.get("license_keys")
            return CanonicalBenefit(
                source_id=data["source_id"],
                kind=data["kind"],
                description=data["description"],
                product_source_ids=list(data["product_source_ids"]),
                license_keys=CanonicalLicenseKeySettings(**license_keys)
                if license_keys is not None
                else None,
                files=[CanonicalBenefitFile(**file) for file in data["files"]],
                links=[CanonicalBenefitLink(**link) for link in data["links"]],
                for_one_time=data["for_one_time"],
            )
        case _:
            raise ValueError(f"Cannot deserialize record of type {type}")
