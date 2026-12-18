from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Protocol, assert_never
from uuid import UUID

from polar.meter.aggregation import (
    Aggregation,
    AggregationFunction,
    PropertyAggregation,
    UniqueAggregation,
)
from polar.models import Event, ReducerBucket

from .types import UsageSummary

ONE = Decimal(1)


class AggregationMode(StrEnum):
    numeric = "numeric"
    unique = "unique"


class BucketStrategy(Protocol):
    mode: AggregationMode

    def extract(self, aggregation: Aggregation, event: Event) -> Any | None: ...

    def reduce_entries(
        self, entries: Sequence[tuple[datetime, Any]]
    ) -> UsageSummary: ...

    def new_bucket_columns(self, summary: UsageSummary) -> dict[str, Any]: ...

    def merge_into_bucket(
        self, bucket: ReducerBucket, delta: UsageSummary
    ) -> dict[str, Any]: ...

    def finalize(self, summary: UsageSummary) -> Decimal: ...


class NumericStrategy:
    mode = AggregationMode.numeric

    def new_bucket_columns(self, summary: UsageSummary) -> dict[str, Any]:
        return {
            "count": summary.count,
            "sum": summary.total,
            "min": summary.minimum,
            "max": summary.maximum,
            "hashes": None,
        }


class CountStrategy(NumericStrategy):
    def extract(self, aggregation: Aggregation, event: Event) -> Decimal:
        return ONE

    def reduce_entries(self, entries: Sequence[tuple[datetime, Any]]) -> UsageSummary:
        return UsageSummary(count=len(entries))

    def merge_into_bucket(
        self, bucket: ReducerBucket, delta: UsageSummary
    ) -> dict[str, Any]:
        return {"count": bucket.count + delta.count}

    def finalize(self, summary: UsageSummary) -> Decimal:
        return Decimal(summary.count)


class PropertyStrategy(NumericStrategy):
    def extract(self, aggregation: Aggregation, event: Event) -> Decimal | None:
        assert isinstance(aggregation, PropertyAggregation)
        value = aggregation.get_value(event)
        return None if value is None else Decimal(str(value))

    def reduce_entries(self, entries: Sequence[tuple[datetime, Any]]) -> UsageSummary:
        values: list[Decimal] = [value for _, value in entries]
        return UsageSummary(
            count=len(values),
            total=sum(values, Decimal(0)),
            minimum=min(values),
            maximum=max(values),
        )

    def merge_into_bucket(
        self, bucket: ReducerBucket, delta: UsageSummary
    ) -> dict[str, Any]:
        updates: dict[str, Any] = {"count": bucket.count + delta.count}
        if delta.total:
            updates["sum"] = bucket.sum + delta.total
        if delta.minimum is not None and (
            bucket.min is None or delta.minimum < bucket.min
        ):
            updates["min"] = delta.minimum
        if delta.maximum is not None and (
            bucket.max is None or delta.maximum > bucket.max
        ):
            updates["max"] = delta.maximum
        return updates


class SumStrategy(PropertyStrategy):
    def finalize(self, summary: UsageSummary) -> Decimal:
        return summary.total


class AvgStrategy(PropertyStrategy):
    def finalize(self, summary: UsageSummary) -> Decimal:
        return summary.total / summary.count if summary.count else Decimal(0)


class MinStrategy(PropertyStrategy):
    def finalize(self, summary: UsageSummary) -> Decimal:
        return summary.minimum if summary.minimum is not None else Decimal(0)


class MaxStrategy(PropertyStrategy):
    def finalize(self, summary: UsageSummary) -> Decimal:
        return summary.maximum if summary.maximum is not None else Decimal(0)


class UniqueStrategy:
    mode = AggregationMode.unique

    def extract(self, aggregation: Aggregation, event: Event) -> UUID | None:
        assert isinstance(aggregation, UniqueAggregation)
        return aggregation.get_value(event)

    def reduce_entries(self, entries: Sequence[tuple[datetime, Any]]) -> UsageSummary:
        return UsageSummary(
            count=len(entries),
            unique_hashes=frozenset(value for _, value in entries),
        )

    def new_bucket_columns(self, summary: UsageSummary) -> dict[str, Any]:
        return {
            "count": summary.count,
            "sum": Decimal(0),
            "min": None,
            "max": None,
            "hashes": sorted(summary.unique_hashes),
        }

    def merge_into_bucket(
        self, bucket: ReducerBucket, delta: UsageSummary
    ) -> dict[str, Any]:
        updates: dict[str, Any] = {"count": bucket.count + delta.count}
        existing = {h for h in (bucket.hashes or ()) if h is not None}
        if not delta.unique_hashes.issubset(existing):
            updates["hashes"] = sorted(existing | delta.unique_hashes)
        elif bucket.hashes is None:
            updates["hashes"] = []
        return updates

    def finalize(self, summary: UsageSummary) -> Decimal:
        return Decimal(len(summary.unique_hashes))


COUNT_STRATEGY = CountStrategy()
SUM_STRATEGY = SumStrategy()
AVG_STRATEGY = AvgStrategy()
MIN_STRATEGY = MinStrategy()
MAX_STRATEGY = MaxStrategy()
UNIQUE_STRATEGY = UniqueStrategy()


def get_strategy(
    aggregation_or_func: Aggregation | AggregationFunction,
) -> BucketStrategy:
    func = (
        aggregation_or_func
        if isinstance(aggregation_or_func, AggregationFunction)
        else aggregation_or_func.func
    )
    match func:
        case AggregationFunction.cnt:
            return COUNT_STRATEGY
        case AggregationFunction.sum:
            return SUM_STRATEGY
        case AggregationFunction.avg:
            return AVG_STRATEGY
        case AggregationFunction.min:
            return MIN_STRATEGY
        case AggregationFunction.max:
            return MAX_STRATEGY
        case AggregationFunction.unique:
            return UNIQUE_STRATEGY
        case _:
            assert_never(func)
