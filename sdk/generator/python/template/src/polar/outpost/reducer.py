import collections.abc
import base64
import dataclasses
import datetime
import decimal
import hashlib
import math
import operator
import typing

import typing_extensions

from {{ module_name }}.outpost.event import Event, PropertyReader, get_property_reader


class FilterClause(typing.TypedDict):
    property: str
    operator: typing.Literal["eq", "ne", "gt", "gte", "lt", "lte", "like", "not_like"]
    value: str | int | float | bool


class Filter(typing.TypedDict):
    conjunction: typing.Literal["and", "or"]
    clauses: list["FilterClause | Filter"]


class CountAggregation(typing.TypedDict):
    func: typing.Literal["count"]


class PropertyAggregation(typing.TypedDict):
    func: typing.Literal["sum", "max", "min", "avg", "last"]
    property: str


class UniqueAggregation(typing.TypedDict):
    func: typing.Literal["unique"]
    property: str


Aggregation: typing.TypeAlias = CountAggregation | PropertyAggregation | UniqueAggregation


# The meter versions sharing an external ID each have their own reducers: one only is current.
class ReducerMeter(typing.TypedDict):
    id: str
    external_id: str | None
    is_current: bool


class Reducer(typing.TypedDict):
    id: str
    kind: typing.Literal["usage", "credit"]
    filter: Filter
    aggregation: Aggregation
    meters: typing.NotRequired[list[ReducerMeter]]


REDUCIBLE = frozenset({"count", "sum", "min", "max", "avg", "unique", "last"})


# Polar aggregates in ways Outpost does not reduce: those meters are unknown to it.
def is_reducible(reducer: Reducer) -> bool:
    return reducer["aggregation"]["func"] in REDUCIBLE


# A unique meter's value as Polar hashes it: a type prefix, then SHA-256 cut to 16 bytes.
def hash_unique_value(value: object) -> bytes | None:
    if isinstance(value, bool):
        canonical = "b:true" if value else "b:false"
    elif isinstance(value, str):
        canonical = f"s:{value}"
    elif isinstance(value, int | float | decimal.Decimal):
        decimal_value = decimal.Decimal(str(value))
        if not decimal_value.is_finite():
            return None
        raw = f"{decimal_value:f}"
        normalized = raw.rstrip("0").rstrip(".") if "." in raw else raw
        canonical = "n:0" if normalized in ("0", "-0") else f"n:{normalized}"
    else:
        return None
    return hashlib.sha256(canonical.encode()).digest()[:16]


EventMatcher: typing.TypeAlias = collections.abc.Callable[[Event], bool]
ReducerMatcher: typing.TypeAlias = tuple["Reducer", EventMatcher, PropertyReader]


@dataclasses.dataclass
class BucketStatistics:
    count: int = 0
    sum: int | float = 0
    min: int | float | None = None
    max: int | float | None = None
    # A last reducer's latest event: its timestamp, in microseconds, and its value. The greatest
    # value counts on a tie, as on Polar: no order of the events decides it.
    last: tuple[int, int | float] | None = None

    def add(self, other: "BucketStatistics") -> None:
        total = self.sum + other.sum
        if isinstance(total, float) and not math.isfinite(total):
            raise ValueError("Aggregation values must be finite")
        self.count += other.count
        self.sum = total
        if other.min is not None:
            self.min = min(self.min, other.min) if self.min is not None else other.min
        if other.max is not None:
            self.max = max(self.max, other.max) if self.max is not None else other.max
        if other.last is not None:
            self.last = max(self.last, other.last) if self.last is not None else other.last

    def add_value(self, value: int | float) -> None:
        total = self.sum + value
        if isinstance(total, float) and not math.isfinite(total):
            raise ValueError("Aggregation values must be finite")
        self.count += 1
        self.sum = total
        self.min = min(self.min, value) if self.min is not None else value
        self.max = max(self.max, value) if self.max is not None else value

    def quantity(self, func: str) -> int | float:
        match func:
            case "count":
                return self.count
            case "sum":
                return self.sum
            case "min":
                return self.min if self.min is not None else 0
            case "max":
                return self.max if self.max is not None else 0
            case "avg":
                return self.sum / self.count if self.count else 0
            case "last":
                return self.last[1] if self.last is not None else 0
            case _:
                raise ValueError(f"Unsupported aggregation: {func}")


BUCKET_SIZE = {{ redis_constants.outpost_bucket_size }}
EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.UTC)
FILTER_OPERATORS = {
    "eq": operator.eq,
    "ne": operator.ne,
    "gt": operator.gt,
    "gte": operator.ge,
    "lt": operator.lt,
    "lte": operator.le,
}


def is_filter_clause(
    clause: Filter | FilterClause,
) -> typing_extensions.TypeIs[FilterClause]:
    return "property" in clause


def get_matcher(clause: Filter | FilterClause) -> EventMatcher:
    if is_filter_clause(clause):
        expected = clause["value"]
        expected_type = type(expected)
        read = get_property_reader(clause["property"])

        if clause["operator"] in ("like", "not_like"):
            # Polar compares strings; a number or boolean on either side matches nothing.
            if not isinstance(expected, str):
                return lambda event: False
            contains = clause["operator"] == "like"

            def contains_matcher(event: Event) -> bool:
                actual = read(event)
                return isinstance(actual, str) and (expected in actual) is contains

            return contains_matcher

        filter_operator = FILTER_OPERATORS[clause["operator"]]
        if filter_operator in (operator.eq, operator.ne):
            # Like Polar, a boolean never equals a number: `True` is not 1. The type
            # is only looked at when the values compare equal.
            if isinstance(expected, bool):
                if filter_operator is operator.eq:
                    return lambda event: read(event) is expected

                def differs_from_boolean(event: Event) -> bool:
                    actual = read(event)
                    return actual is not None and actual is not expected

                return differs_from_boolean

            if filter_operator is operator.eq:

                def equals(event: Event) -> bool:
                    actual = read(event)
                    return actual == expected and type(actual) is not bool

                return equals

            def differs(event: Event) -> bool:
                actual = read(event)
                return actual is not None and (
                    actual != expected or type(actual) is bool
                )

            return differs

        if expected_type in (int, float):
            comparable: tuple[type, ...] = (int, float)
        elif expected_type is str:
            comparable = (str,)
        else:
            return lambda event: False

        def ordering_matcher(event: Event) -> bool:
            actual = read(event)
            return type(actual) in comparable and filter_operator(actual, expected)

        return ordering_matcher

    child_matchers = [get_matcher(child) for child in clause["clauses"]]
    if not child_matchers:
        return lambda event: True
    if len(child_matchers) == 1:
        return child_matchers[0]
    if clause["conjunction"] == "and":

        def all_matcher(event: Event) -> bool:
            for child_matcher in child_matchers:
                if not child_matcher(event):
                    return False
            return True

        return all_matcher

    def any_matcher(event: Event) -> bool:
        for child_matcher in child_matchers:
            if child_matcher(event):
                return True
        return False

    return any_matcher


# Credit reducers count Polar's system events: no local event matches them.
def with_matchers(
    reducers: collections.abc.Iterable[Reducer],
) -> list[ReducerMatcher]:
    return [
        (
            reducer,
            get_matcher(reducer["filter"]),
            (lambda event: 1)
            if reducer["aggregation"]["func"] == "count"
            else get_property_reader(reducer["aggregation"]["property"]),
        )
        for reducer in reducers
        if reducer["kind"] == "usage"
    ]


def _microseconds(timestamp: datetime.datetime) -> int:
    delta = timestamp - EPOCH
    return (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds


def get_bucket_start(timestamp: datetime.datetime) -> int:
    if timestamp.utcoffset() is None:
        raise ValueError("Bucket timestamps must include a timezone")
    epoch = _microseconds(timestamp)
    return epoch - epoch % BUCKET_SIZE


# Polar's snapshot holds a unique reducer's values as their 16-byte hashes, in one base64 string.
def unique_values(hashes: str | None) -> list[str]:
    raw = base64.b64decode(hashes or "")
    return [f"u:{raw[offset : offset + 16].hex()}" for offset in range(0, len(raw), 16)]


def last_entry(at: int, value: int | float) -> str:
    return f"l:{at}:{value}"


def match_event(
    reducers: collections.abc.Sequence[ReducerMatcher], event: Event
) -> list[tuple[str, int | float | str | None]]:
    """The reducers an event counts for, each with the event's value, or None when it
    only counts. A unique reducer's value is `u:` and its hash in hex, a last reducer's is
    `l:`, the event's timestamp and its value."""
    matches: list[tuple[str, int | float | str | None]] = []
    for reducer, matcher, read in reducers:
        if not matcher(event):
            continue
        value = read(event)
        if reducer["aggregation"]["func"] == "unique":
            unique_hash = hash_unique_value(value)
            if unique_hash is not None:
                matches.append((reducer["id"], f"u:{unique_hash.hex()}"))
            continue
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("Aggregation values must be finite")
        if reducer["aggregation"]["func"] == "last":
            entry = last_entry(_microseconds(event.timestamp), value)
            matches.append((reducer["id"], entry))
            continue
        counts = reducer["aggregation"]["func"] == "count"
        matches.append((reducer["id"], None if counts else value))
    return matches
