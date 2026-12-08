from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from polar.meter.aggregation import AggregationFunction
from polar.models import Customer

type CustomerIdentity = tuple[UUID | None, str | None]


def get_customer_identities(customer: Customer) -> list[CustomerIdentity]:
    """The (customer_id, external_customer_id) pairs the customer's buckets use."""
    identities: list[CustomerIdentity] = [(customer.id, None)]
    if customer.external_id is not None:
        identities.append((None, customer.external_id))
        identities.append((customer.id, customer.external_id))
    return identities


@dataclass(frozen=True)
class UsageWindow:
    interval_id: UUID
    source_subscription_id: UUID
    meter_id: UUID
    start: datetime
    end: datetime


@dataclass(frozen=True)
class UsageSummary:
    count: int
    total: Decimal
    minimum: Decimal | None
    maximum: Decimal | None
    unique_hashes: frozenset[UUID] = frozenset()


@dataclass(frozen=True)
class BucketTotals:
    summary: UsageSummary
    start: datetime
    end: datetime
    has_open: bool
    has_unbilled: bool


@dataclass(frozen=True)
class WindowUsage:
    window: UsageWindow
    summary: UsageSummary


@dataclass(frozen=True)
class MeterUsage:
    function: AggregationFunction
    windows: tuple[WindowUsage, ...]
    credits: Decimal


@dataclass(frozen=True)
class CreditBalance:
    non_rollover: Decimal
    rollover: Decimal
    overdraft: Decimal = Decimal(0)

    @property
    def total(self) -> Decimal:
        return max(self.non_rollover + self.rollover, Decimal(0)) + self.overdraft

    def balance_after(self, consumed: Decimal) -> Decimal:
        return self.total - max(consumed, Decimal(0))

    def unused_after(self, consumed: Decimal) -> tuple[Decimal, Decimal]:
        """Remaining `(rollover, non_rollover)` units; usage draws non-rollover first."""
        remaining = max(self.balance_after(consumed), Decimal(0))
        unused_rollover = min(max(self.rollover, Decimal(0)), remaining)
        unused_non_rollover = max(remaining - unused_rollover, Decimal(0))
        return unused_rollover, unused_non_rollover

    def overdraft_after(self, consumed: Decimal) -> Decimal:
        """Units owed beyond the credits, including carried overdraft."""
        return max(Decimal(0), -self.balance_after(consumed))

    def available_for_debit(self, *, rollover: bool) -> Decimal:
        pool = self.rollover if rollover else self.non_rollover
        non_overdraft_total = max(self.non_rollover + self.rollover, Decimal(0))
        return min(max(pool, Decimal(0)), non_overdraft_total)


def finalize_quantity(summary: UsageSummary, function: AggregationFunction) -> Decimal:
    match function:
        case AggregationFunction.cnt:
            return Decimal(summary.count)
        case AggregationFunction.sum:
            return summary.total
        case AggregationFunction.avg:
            return summary.total / summary.count if summary.count else Decimal(0)
        case AggregationFunction.min:
            return summary.minimum if summary.minimum is not None else Decimal(0)
        case AggregationFunction.max:
            return summary.maximum if summary.maximum is not None else Decimal(0)
        case AggregationFunction.unique:
            return Decimal(len(summary.unique_hashes))
