from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Self
from uuid import UUID

from polar.meter.aggregation import (
    Aggregation,
    AggregationFunction,
    UniqueAggregation,
)
from polar.models import Reducer, ReducerBucket
from polar.models.reducer import ReducerKind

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
    count: int
    total: Decimal
    minimum: Decimal | None
    maximum: Decimal | None
    unique_hashes: frozenset[UUID] = frozenset()
    last: Any = None
    last_at: datetime | None = None
    last_tiebreaker: tuple[datetime, UUID] | None = field(default=None, compare=False)

    def to_bucket_columns(self, aggregation: Aggregation) -> dict[str, Any]:
        return {
            "count": self.count,
            "sum": self.total,
            "min": self.minimum,
            "max": self.maximum,
            "hashes": (
                sorted(self.unique_hashes)
                if isinstance(aggregation, UniqueAggregation)
                else None
            ),
            "last": self.last,
            "last_at": self.last_at,
        }

    @classmethod
    def from_bucket(cls, bucket: ReducerBucket) -> Self:
        return cls(
            count=bucket.count,
            total=bucket.sum,
            minimum=bucket.min,
            maximum=bucket.max,
            unique_hashes=frozenset(h for h in (bucket.hashes or ()) if h is not None),
            last=bucket.last,
            last_at=bucket.last_at,
        )


@dataclass(frozen=True)
class CustomerMeterTotal:
    reducer_id: UUID
    kind: ReducerKind
    aggregation: Aggregation
    since: datetime | None
    customer_id: UUID | None
    external_customer_id: str | None
    split_at_reset: bool
    summary: UsageSummary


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
