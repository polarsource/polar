"""Reading the moved cards back onto the imported customers.

A copy lands them under the source's `cus_…` id but with fresh `pm_…` ids, so
they stay invisible to Polar until stored as payment methods of our own.
"""

import csv
import io
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

import stripe as stripe_lib

from polar.customer.repository import CustomerRepository
from polar.integrations.stripe.service import stripe as stripe_service
from polar.integrations.stripe.utils import get_expandable_id
from polar.models import Customer, PaymentMethod
from polar.payment_method.service import payment_method as payment_method_service
from polar.postgres import AsyncSession

from .canonical import CanonicalPaymentMethod
from .errors import MerchantMigrationError
from .repository import MerchantMigrationRecordRepository

CARD_TYPE = "card"
PAYMENT_METHOD_MAPPING_HEADERS = (
    "customer_id_old",
    "source_id_old",
    "customer_id_new",
    "source_id_new",
)


class AmbiguousCopiedCard(MerchantMigrationError):
    """Deliberately unhandled at the top: charging the wrong card is worse than
    not charging, and there is nothing sensible to guess. Pages so a human can
    look at the account."""

    def __init__(self, customer_id: UUID, matches: int) -> None:
        self.customer_id = customer_id
        super().__init__(
            f"{matches} copied methods look like the one the source was charging "
            f"for customer {customer_id}; can't tell which is which."
        )


class PaymentMethodMappingCSVError(MerchantMigrationError):
    def __init__(self, message: str) -> None:
        super().__init__(message, 400)


@dataclass(frozen=True)
class PaymentMethodMapping:
    customer_id: str
    source_payment_method_id: str
    destination_payment_method_id: str


@dataclass(frozen=True)
class PaymentMethodMappingFile:
    customer_ids: frozenset[str]
    mappings: list[PaymentMethodMapping]


def parse_payment_method_mapping_csv(contents: bytes) -> PaymentMethodMappingFile:
    try:
        decoded = contents.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise PaymentMethodMappingCSVError(
            "The mapping must be a UTF-8 CSV file."
        ) from e

    reader = csv.DictReader(io.StringIO(decoded))
    if tuple(reader.fieldnames or ()) != PAYMENT_METHOD_MAPPING_HEADERS:
        raise PaymentMethodMappingCSVError(
            "The CSV headers must be: "
            + ", ".join(PAYMENT_METHOD_MAPPING_HEADERS)
            + "."
        )

    customer_ids: set[str] = set()
    by_source: dict[str, PaymentMethodMapping] = {}
    by_destination: dict[str, PaymentMethodMapping] = {}
    for line_number, row in enumerate(reader, start=2):
        if None in row:
            raise PaymentMethodMappingCSVError(
                f"Line {line_number} has more than four values."
            )
        values = {
            header: (row.get(header) or "").strip()
            for header in PAYMENT_METHOD_MAPPING_HEADERS
        }
        if not values["customer_id_old"] or not values["customer_id_new"]:
            raise PaymentMethodMappingCSVError(
                f"Line {line_number} has an empty customer ID."
            )
        if values["customer_id_old"] != values["customer_id_new"]:
            raise PaymentMethodMappingCSVError(
                f"Line {line_number} changes the Stripe customer ID."
            )
        customer_ids.add(values["customer_id_old"])
        # Stripe lists every copied customer, including those with no card, and
        # a row missing either side has no card we can map.
        if not values["source_id_old"] or not values["source_id_new"]:
            continue
        mapping = PaymentMethodMapping(
            customer_id=values["customer_id_old"],
            source_payment_method_id=values["source_id_old"],
            destination_payment_method_id=values["source_id_new"],
        )
        existing = by_source.get(mapping.source_payment_method_id)
        if existing is not None and existing != mapping:
            raise PaymentMethodMappingCSVError(
                f"Source payment method {mapping.source_payment_method_id} has "
                "conflicting mappings."
            )
        destination_existing = by_destination.get(mapping.destination_payment_method_id)
        if destination_existing is not None and destination_existing != mapping:
            raise PaymentMethodMappingCSVError(
                f"Destination payment method {mapping.destination_payment_method_id} "
                "is mapped more than once."
            )
        by_source[mapping.source_payment_method_id] = mapping
        by_destination[mapping.destination_payment_method_id] = mapping

    return PaymentMethodMappingFile(
        customer_ids=frozenset(customer_ids), mappings=list(by_source.values())
    )


async def link_payment_method(
    session: AsyncSession,
    customer: Customer,
    *,
    source_method: CanonicalPaymentMethod | None = None,
) -> PaymentMethod | None:
    """The method to charge, or None while nothing has landed for this customer.

    ``source_method`` is what the source subscription was charging; its copy
    wins. Idempotent, so it can run again as more cards arrive.
    """
    stripe_customer_id = customer.stripe_customer_id
    if stripe_customer_id is None:
        stripe_customer_id = await _staged_copied_stripe_customer_id(session, customer)
    if stripe_customer_id is None:
        return None
    try:
        stripe_payment_methods = [
            stripe_payment_method
            async for stripe_payment_method in stripe_service.list_payment_methods(
                stripe_customer_id
            )
        ]
    except stripe_lib.InvalidRequestError:
        # No such customer on our account: the copy hasn't reached them.
        return None
    if customer.stripe_customer_id is None:
        if not any(
            stripe_payment_method.type == CARD_TYPE
            for stripe_payment_method in stripe_payment_methods
        ):
            return None
        await CustomerRepository.from_session(session).update(
            customer, update_dict={"stripe_customer_id": stripe_customer_id}
        )

    # Only cards: like Link, a copied bank debit isn't charged on Polar, and
    # the customer enters their billing details again.
    payment_methods = [
        await payment_method_service.upsert_from_stripe(
            session, customer, stripe_payment_method, flush=True
        )
        for stripe_payment_method in stripe_payment_methods
        if stripe_payment_method.type == CARD_TYPE
    ]
    if not payment_methods:
        return None

    preferred = _preferred(payment_methods, customer, source_method)
    # What the renewal charges when a subscription has no method of its own.
    if customer.default_payment_method_id is None:
        await CustomerRepository.from_session(session).update(
            customer, update_dict={"default_payment_method_id": preferred.id}
        )
    return preferred


async def _staged_copied_stripe_customer_id(
    session: AsyncSession, customer: Customer
) -> str | None:
    """The copied Stripe customer of a customer no mapping bound, like one of a
    Lemon Squeezy store copied by an earlier migration. Bound only once its
    cards are found there: a customer added after that copy has none."""
    copied_ids = await MerchantMigrationRecordRepository.from_session(
        session
    ).get_staged_copied_stripe_customer_ids(customer.id)
    if len(copied_ids) != 1:
        return None
    return next(iter(copied_ids))


async def link_mapped_payment_method(
    session: AsyncSession,
    customer: Customer,
    mapping: PaymentMethodMapping,
) -> PaymentMethod | None:
    """The mapped copy, or None when it isn't a card and so isn't used."""
    try:
        stripe_payment_method = await stripe_service.get_payment_method(
            mapping.destination_payment_method_id
        )
    except stripe_lib.InvalidRequestError as e:
        raise PaymentMethodMappingCSVError(
            f"Copied payment method {mapping.destination_payment_method_id} "
            "does not exist on Polar's Stripe account."
        ) from e
    stripe_customer = stripe_payment_method.customer
    if (
        stripe_customer is None
        or get_expandable_id(stripe_customer) != mapping.customer_id
    ):
        raise PaymentMethodMappingCSVError(
            f"Copied payment method {mapping.destination_payment_method_id} does not "
            "belong to the customer in Stripe's mapping."
        )
    if stripe_payment_method.type != CARD_TYPE:
        return None
    return await payment_method_service.upsert_from_stripe(
        session, customer, stripe_payment_method, flush=True
    )


def _preferred(
    payment_methods: Sequence[PaymentMethod],
    customer: Customer,
    source_method: CanonicalPaymentMethod | None,
) -> PaymentMethod:
    """Prefer the source method's copy, else the customer's default, else the first card."""
    if source_method is not None:
        copies = [
            payment_method
            for payment_method in payment_methods
            if _is_copy_of(payment_method, source_method)
        ]
        if len(copies) > 1:
            return _pick_duplicate_copy(copies, customer)
        if copies:
            return copies[0]
    return _customer_default(payment_methods, customer) or payment_methods[0]


def _pick_duplicate_copy(
    copies: Sequence[PaymentMethod], customer: Customer
) -> PaymentMethod:
    """A card copied more than once lands as several methods with one fingerprint
    on our account. Any of them charges the same card, so pick a stable one:
    the customer's default, else the lowest Stripe id."""
    fingerprints = {payment_method.fingerprint for payment_method in copies}
    if len(fingerprints) != 1 or None in fingerprints:
        raise AmbiguousCopiedCard(customer.id, len(copies))
    return _customer_default(copies, customer) or min(
        copies, key=lambda payment_method: payment_method.processor_id
    )


def _customer_default(
    payment_methods: Sequence[PaymentMethod], customer: Customer
) -> PaymentMethod | None:
    return next(
        (
            payment_method
            for payment_method in payment_methods
            if payment_method.id == customer.default_payment_method_id
        ),
        None,
    )


def _is_copy_of(
    payment_method: PaymentMethod, source_method: CanonicalPaymentMethod
) -> bool:
    """A copy keeps the card but not its id, and not its fingerprint either —
    that is per-account. Brand, last4 and expiry are what is left."""
    details = {
        "last4": source_method.last4,
        "brand": source_method.brand,
        "exp_month": source_method.exp_month,
        "exp_year": source_method.exp_year,
    }
    known = {key: value for key, value in details.items() if value is not None}
    if not known or payment_method.type != source_method.type.value:
        return False
    return all(
        payment_method.method_metadata.get(key) == value for key, value in known.items()
    )
