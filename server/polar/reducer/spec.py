from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from polar.event.system import SystemEvent
from polar.meter.aggregation import (
    Aggregation,
    AggregationFunction,
    PropertyAggregation,
)
from polar.meter.filter import Filter, FilterClause, FilterConjunction, FilterOperator
from polar.models import Customer, Meter
from polar.models.event import EventSource
from polar.models.reducer import ReducerKind

from .types import (
    CustomerIdentity,
    UsageSummary,
    finalize_quantity,
    get_customer_identities,
)

CREDIT_AGGREGATION = PropertyAggregation(func=AggregationFunction.sum, property="units")


class RollupMode(StrEnum):
    buffered = "buffered"
    direct = "direct"


class IdentityMode(StrEnum):
    customer_and_external_id = "customer_and_external_id"
    customer_id = "customer_id"


def _get_usage_filter(meter: Meter) -> Filter:
    return meter.filter


def _get_usage_aggregation(meter: Meter) -> Aggregation:
    return meter.aggregation


def _get_credit_filter(meter: Meter) -> Filter:
    """Matches the meter's `meter.credited` events."""
    return Filter(
        conjunction=FilterConjunction.and_,
        clauses=[
            FilterClause(
                property="source", operator=FilterOperator.eq, value=EventSource.system
            ),
            FilterClause(
                property="name",
                operator=FilterOperator.eq,
                value=SystemEvent.meter_credited,
            ),
            FilterClause(
                property="meter_id", operator=FilterOperator.eq, value=str(meter.id)
            ),
        ],
    )


def _get_credit_aggregation(_meter: Meter) -> Aggregation:
    return CREDIT_AGGREGATION


@dataclass(frozen=True)
class ReducerSpec:
    kind: ReducerKind
    event_source: EventSource
    rollup: RollupMode
    identity: IdentityMode
    splits_at_boundaries: bool
    non_negative_for_billing: bool
    syncs_with_meter: bool
    get_filter: Callable[[Meter], Filter]
    get_aggregation: Callable[[Meter], Aggregation]

    def get_identities(self, customer: Customer) -> list[CustomerIdentity]:
        if self.identity == IdentityMode.customer_and_external_id:
            return get_customer_identities(customer)
        return [(customer.id, None)]

    def clamp_for_billing(self, value: Decimal) -> Decimal:
        return max(value, Decimal(0)) if self.non_negative_for_billing else value

    def finalize_for_billing(
        self, summary: UsageSummary, function: AggregationFunction
    ) -> Decimal:
        return self.clamp_for_billing(finalize_quantity(summary, function))


REDUCER_SPECS: Mapping[ReducerKind, ReducerSpec] = {
    ReducerKind.usage: ReducerSpec(
        kind=ReducerKind.usage,
        event_source=EventSource.user,
        rollup=RollupMode.buffered,
        identity=IdentityMode.customer_and_external_id,
        splits_at_boundaries=True,
        non_negative_for_billing=False,
        syncs_with_meter=True,
        get_filter=_get_usage_filter,
        get_aggregation=_get_usage_aggregation,
    ),
    ReducerKind.credit: ReducerSpec(
        kind=ReducerKind.credit,
        event_source=EventSource.system,
        rollup=RollupMode.direct,
        identity=IdentityMode.customer_id,
        splits_at_boundaries=False,
        non_negative_for_billing=True,
        syncs_with_meter=False,
        get_filter=_get_credit_filter,
        get_aggregation=_get_credit_aggregation,
    ),
}


def get_reducer_spec(kind: ReducerKind) -> ReducerSpec:
    return REDUCER_SPECS[kind]


def get_kinds_by_rollup(mode: RollupMode) -> tuple[ReducerKind, ...]:
    return tuple(spec.kind for spec in REDUCER_SPECS.values() if spec.rollup == mode)
