from decimal import Decimal

from polar.meter.aggregation import AggregationFunction
from polar.models import Customer
from polar.models.reducer import ReducerKind

from .strategies import get_strategy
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
    return get_strategy(function).finalize(summary)
