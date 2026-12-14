import math
import uuid
from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from typing import Literal, Protocol, TypedDict, overload

from polar.enums import TaxBehavior
from polar.exceptions import PolarError
from polar.kit.address import Address

from ..tax_id import TaxID


class TaxError(PolarError): ...


class TaxCalculationError(TaxError): ...


class TaxCalculationTechnicalError(TaxCalculationError):
    def __init__(
        self,
        message: str = "A technical error occurred while calculating tax.",
    ) -> None:
        super().__init__(message)


class TaxCalculationLogicalError(TaxError):
    def __init__(
        self,
        message: str = "A logical error occurred while calculating tax.",
    ) -> None:
        super().__init__(message)


class InvalidAddressError(TaxCalculationLogicalError):
    def __init__(self, message: str = "The provided address is invalid.") -> None:
        super().__init__(message)


class InvalidTaxIDError(TaxCalculationLogicalError):
    def __init__(self) -> None:
        message = "The provided tax ID is invalid."
        super().__init__(message)


class TaxRecordError(TaxError):
    def __init__(
        self, message: str = "An error occurred while recording the tax calculation."
    ) -> None:

        super().__init__(message)


class CalculationExpiredError(TaxRecordError):
    def __init__(self) -> None:
        message = "The tax calculation has expired and cannot be recorded."
        super().__init__(message)


class UnsupportedCountryError(TaxRecordError):
    def __init__(self, country: str) -> None:
        super().__init__(f"Tax recording is not supported for country {country}.")


class TaxRevertError(TaxError):
    def __init__(
        self, message: str = "An error occurred while reverting the tax record."
    ) -> None:
        super().__init__(message)


class AlreadyRevertedError(TaxRevertError):
    def __init__(self) -> None:
        message = "The tax record has already been reverted."
        super().__init__(message)


class TaxCode(StrEnum):
    general_electronically_supplied_services = (
        "general_electronically_supplied_services"
    )
    live_online_seminar = "live_online_seminar"

    def to_stripe(self) -> str:
        match self:
            case TaxCode.general_electronically_supplied_services:
                return "txcd_10000000"
            case TaxCode.live_online_seminar:
                return "txcd_20060045"

    def to_numeral(self) -> str:
        match self:
            case TaxCode.general_electronically_supplied_services:
                return "SAAS_GENERAL"
            case TaxCode.live_online_seminar:
                return "WEB_BASED_SEMINAR"


class TaxabilityReason(StrEnum):
    standard_rated = "standard_rated"
    """Purchases that are subject to the standard rate of tax."""

    not_collecting = "not_collecting"
    """Purchases for countries where we don't collect tax."""

    product_exempt = "product_exempt"
    """Purchases for products that are exempt from tax."""

    reverse_charge = "reverse_charge"
    """Purchases where the customer is responsible for paying tax, e.g. B2B transactions with provided tax ID."""

    not_subject_to_tax = "not_subject_to_tax"
    """Purchases where the customer provided a tax ID, but on countries where we don't collect tax."""

    not_supported = "not_supported"
    """Purchases from countries where we don't support tax."""

    customer_exempt = "customer_exempt"
    """Purchases where the customer is exempt from tax, e.g. if the subscription was created before our tax registration."""

    @classmethod
    def from_stripe(
        cls, stripe_reason: str | None, tax_amount: int
    ) -> "TaxabilityReason | None":
        if stripe_reason is None or stripe_reason == "not_available":
            # Stripe sometimes returns `None` or `not_available` even if taxes are collected.
            if tax_amount != 0:
                return TaxabilityReason.standard_rated
            return None

        return cls(stripe_reason)

    @classmethod
    def from_numeral(cls, note: str, customer_exempt: bool) -> "TaxabilityReason":
        note = note.lower().replace(" ", "_")
        if customer_exempt or note == "no_collection_exempt_customer":
            return TaxabilityReason.customer_exempt
        elif "reverse_charge" in note:
            return TaxabilityReason.reverse_charge
        elif "no_collection" in note:
            return TaxabilityReason.not_collecting

        return TaxabilityReason.standard_rated


class TaxBreakdownItem(TypedDict):
    rate_type: Literal["percentage", "fixed"]
    rate: float | None
    display_name: str
    country: str | None
    state: str | None
    subdivision: str | None
    amount: float
    taxability_reason: TaxabilityReason


def allocate_tax_amounts(amounts: Sequence[float], total: int) -> list[int]:
    floors = [math.floor(amount) for amount in amounts]
    remainder = total - sum(floors)
    if not 0 <= remainder <= len(amounts):
        return [math.floor(amount + 0.5) for amount in amounts]

    by_fraction = sorted(
        range(len(amounts)), key=lambda i: amounts[i] - floors[i], reverse=True
    )
    for i in by_fraction[:remainder]:
        floors[i] += 1
    return floors


def round_tax_breakdown(
    tax_breakdown: Sequence[TaxBreakdownItem], tax_amount: int
) -> list[TaxBreakdownItem]:
    """Round standard-rated breakdown amounts to whole units summing to tax_amount."""
    standard_rated_indices = [
        i
        for i, item in enumerate(tax_breakdown)
        if item["taxability_reason"] == TaxabilityReason.standard_rated
    ]
    amounts = allocate_tax_amounts(
        [tax_breakdown[i]["amount"] for i in standard_rated_indices], tax_amount
    )
    rounded = list(tax_breakdown)
    for i, amount in zip(standard_rated_indices, amounts, strict=True):
        rounded[i] = {**rounded[i], "amount": amount}
    return rounded


class TaxCalculation(TypedDict):
    processor_id: str | None
    amount: int
    currency: str
    tax_behavior: TaxBehavior
    tax_breakdown: list[TaxBreakdownItem]


class TaxServiceProtocol(Protocol):
    async def calculate(
        self,
        identifier: uuid.UUID | str,
        currency: str,
        amount: int,
        tax_behavior: TaxBehavior,
        tax_code: TaxCode,
        address: Address,
        tax_ids: list[TaxID],
        customer_exempt: bool,
    ) -> TaxCalculation: ...

    async def record(self, calculation_id: str, reference: str) -> str: ...

    async def reinstate(self, refund_id: str) -> bool:
        """Return whether the processor reinstated the refunded tax."""
        ...

    @overload
    async def revert(
        self,
        transaction_id: str,
        reference: str,
        reverted_amount: int,
        reverted_tax_amount: int,
    ) -> str: ...

    @overload
    async def revert(self, transaction_id: str, reference: str) -> str: ...

    async def revert(
        self,
        transaction_id: str,
        reference: str,
        reverted_amount: int | None = None,
        reverted_tax_amount: int | None = None,
    ) -> str: ...

    async def backfill(
        self,
        amount: int,
        tax_amount: int,
        currency: str,
        address: Address,
        tax_code: TaxCode,
        reference: str,
        transaction_date: datetime,
    ) -> str: ...
