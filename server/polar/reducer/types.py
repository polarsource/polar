from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from polar.meter.aggregation import AggregationFunction
from polar.models import Reducer

type CustomerIdentity = tuple[UUID | None, str | None]
type BucketId = tuple[Reducer, datetime, UUID | None, str | None]
type Contributions = dict[BucketId, list[tuple[datetime, Any]]]


@dataclass(frozen=True)
class UsageWindow:
    interval_id: UUID
    source_subscription_id: UUID
    meter_id: UUID
    start: datetime
    end: datetime


@dataclass(frozen=True)
class UsageSummary:
    count: int = 0
    total: Decimal = Decimal(0)
    minimum: Decimal | None = None
    maximum: Decimal | None = None
    unique_hashes: frozenset[UUID] = frozenset()


EMPTY_SUMMARY = UsageSummary()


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
