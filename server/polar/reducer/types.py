from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Self
from uuid import UUID

from polar.meter.aggregation import AggregationFunction
from polar.models import Reducer, ReducerBucket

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
    last: Any = None
    last_at: datetime | None = None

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

    @classmethod
    def merge(cls, summaries: Sequence[Self]) -> Self:
        minimums = [s.minimum for s in summaries if s.minimum is not None]
        maximums = [s.maximum for s in summaries if s.maximum is not None]
        last: Any = None
        last_at: datetime | None = None
        for summary in summaries:
            if summary.last_at is not None and (
                last_at is None or summary.last_at >= last_at
            ):
                last = summary.last
                last_at = summary.last_at
        return cls(
            count=sum(s.count for s in summaries),
            total=sum((s.total for s in summaries), Decimal(0)),
            minimum=min(minimums, default=None),
            maximum=max(maximums, default=None),
            unique_hashes=frozenset[UUID]().union(
                *(s.unique_hashes for s in summaries)
            ),
            last=last,
            last_at=last_at,
        )


EMPTY_SUMMARY = UsageSummary()


@dataclass(frozen=True)
class CustomerMeterTotals:
    usage_reducer: Reducer | None = None
    since: datetime | None = None
    cold_summary: UsageSummary = EMPTY_SUMMARY
    unsplit_identities: tuple[CustomerIdentity, ...] = ()
    credited_units: Decimal | None = None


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
