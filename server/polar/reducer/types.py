from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from polar.meter.aggregation import AggregationFunction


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
    unique_count: int | None = None


type MarginalUsage = tuple[UsageSummary, int]
"""Usage a summary lacks, with the unique values only that usage has."""


@dataclass(frozen=True)
class BucketTotals:
    summary: UsageSummary
    start: datetime
    end: datetime
    has_open: bool
    has_unbilled: bool
    bucket_ids: tuple[UUID, ...] = ()


@dataclass(frozen=True)
class WindowUsage:
    window: UsageWindow
    summary: UsageSummary


@dataclass(frozen=True)
class MeterUsage:
    function: AggregationFunction
    windows: tuple[WindowUsage, ...]
    credits: Decimal
