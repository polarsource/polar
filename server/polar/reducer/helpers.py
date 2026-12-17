from decimal import Decimal

from polar.meter.aggregation import AggregationFunction
from polar.models import Customer
from polar.models.reducer import ReducerKind

from .types import CustomerIdentity, UsageSummary


def get_customer_identities(customer: Customer) -> list[CustomerIdentity]:
    """The (customer_id, external_customer_id) pairs the customer's buckets use."""
    identities: list[CustomerIdentity] = [(customer.id, None)]
    if customer.external_id is not None:
        identities.append((None, customer.external_id))
        identities.append((customer.id, customer.external_id))
    return identities


def get_reducer_identities(
    kind: ReducerKind, customer: Customer
) -> list[CustomerIdentity]:
    """The customer identities a reducer of `kind` stores buckets under."""
    if kind == ReducerKind.credit:
        return [(customer.id, None)]
    return get_customer_identities(customer)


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
        case AggregationFunction.last:
            if (
                summary.last_at is None
                or isinstance(summary.last, bool)
                or not isinstance(summary.last, int | float | Decimal)
            ):
                return Decimal(0)
            value = Decimal(str(summary.last))
            return value if value.is_finite() else Decimal(0)
