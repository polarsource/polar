from collections.abc import Callable, Iterable
from enum import StrEnum
from itertools import chain
from typing import TYPE_CHECKING, Annotated, Any

from annotated_types import MaxLen
from pydantic import BaseModel, ConfigDict
from sqlalchemy import (
    ColumnExpressionArgument,
    Dialect,
    TypeDecorator,
    and_,
    case,
    false,
    func,
    or_,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB

from polar.kit.metadata import get_nested_metadata_attr, get_nested_metadata_value
from polar.kit.schemas import Int32
from polar.meter.property import PropertyPath

if TYPE_CHECKING:
    from polar.event.ingestion import IngestedEvent
    from polar.models import Event


# String length limit for filtering values
MAX_STRING_LENGTH = 1000


class FilterOperator(StrEnum):
    eq = "eq"
    ne = "ne"
    gt = "gt"
    gte = "gte"
    lt = "lt"
    lte = "lte"
    like = "like"
    not_like = "not_like"


class FilterClause(BaseModel):
    property: PropertyPath
    operator: FilterOperator
    value: Annotated[str, MaxLen(MAX_STRING_LENGTH)] | Int32 | bool

    def get_sql_clause(self, model: type[Any]) -> ColumnExpressionArgument[bool]:
        if self.property in model._filterable_fields:
            allowed_type, attr = model._filterable_fields[self.property]
            if type(self.value) is not allowed_type:
                return false()
            if (
                self.operator in (FilterOperator.like, FilterOperator.not_like)
                and allowed_type is not str
            ):
                return false()
            return self._get_comparison_clause(attr, self.value)

        attr = get_nested_metadata_attr(model, self.property)

        # LIKE and NOT LIKE compare strings only
        if self.operator in (FilterOperator.like, FilterOperator.not_like):
            if not isinstance(self.value, str):
                return false()
            return and_(
                func.jsonb_typeof(attr) == "string",
                self._get_comparison_clause(attr.as_string(), self.value),
            )

        # Like `matches`, values of different types are never equal.
        type_mismatch = true() if self.operator == FilterOperator.ne else false()
        return case(
            # The property is a string, compare it with the value as a string
            (
                func.jsonb_typeof(attr) == "string",
                self._get_comparison_clause(attr.as_string(), self.value)
                if isinstance(self.value, str)
                # Otherwise it's a type mismatch
                else type_mismatch,
            ),
            # The property is a number
            (
                func.jsonb_typeof(attr) == "number",
                # Compare it with the value if it's a number
                self._get_comparison_clause(attr.as_float(), self.value)
                if isinstance(self.value, int) and not isinstance(self.value, bool)
                # Otherwise it's a type mismatch
                else type_mismatch,
            ),
            # The property is a boolean
            (
                func.jsonb_typeof(attr) == "boolean",
                # Compare it with the value if it's a boolean
                self._get_comparison_clause(attr.as_boolean(), self.value)
                if isinstance(self.value, bool)
                # Otherwise it's a type mismatch
                else type_mismatch,
            ),
            (func.jsonb_typeof(attr).in_(("object", "array")), type_mismatch),
        )

    def _get_comparison_clause(self, attr: Any, value: str | int | bool) -> Any:
        if self.operator == FilterOperator.eq:
            return attr == value
        elif self.operator == FilterOperator.ne:
            return attr != value
        elif self.operator == FilterOperator.gt:
            return attr > value
        elif self.operator == FilterOperator.gte:
            return attr >= value
        elif self.operator == FilterOperator.lt:
            return attr < value
        elif self.operator == FilterOperator.lte:
            return attr <= value
        elif self.operator == FilterOperator.like:
            return attr.contains(value, autoescape=True)
        elif self.operator == FilterOperator.not_like:
            return ~attr.contains(value, autoescape=True)
        raise ValueError(f"Unsupported operator: {self.operator}")

    def matches(self, event: Event | IngestedEvent) -> bool:
        if self.property == "name":
            if not isinstance(self.value, str):
                return False
            actual_value: Any = event.name
        elif self.property == "source":
            if not isinstance(self.value, str):
                return False
            actual_value = event.source
        elif self.property == "timestamp":
            if type(self.value) is not int:
                return False
            actual_value = int(event.timestamp.timestamp())
        else:
            actual_value = get_nested_metadata_value(event.user_metadata, self.property)
            if actual_value is None:
                return False

        return self._compare(actual_value, self.value)

    def _compare(self, actual: Any, expected: str | int | bool) -> bool:
        if isinstance(actual, bool) != isinstance(expected, bool):
            return self.operator == FilterOperator.ne
        try:
            if self.operator == FilterOperator.eq:
                return actual == expected
            elif self.operator == FilterOperator.ne:
                return actual != expected
            elif self.operator == FilterOperator.gt:
                return actual > expected
            elif self.operator == FilterOperator.gte:
                return actual >= expected
            elif self.operator == FilterOperator.lt:
                return actual < expected
            elif self.operator == FilterOperator.lte:
                return actual <= expected
            elif self.operator in (FilterOperator.like, FilterOperator.not_like):
                if not isinstance(actual, str) or not isinstance(expected, str):
                    return False
                return (expected in actual) is (self.operator == FilterOperator.like)
            return False
        except TypeError:
            return False


class FilterConjunction(StrEnum):
    and_ = "and"
    or_ = "or"


class Filter(BaseModel):
    conjunction: FilterConjunction
    clauses: list[FilterClause | Filter]

    model_config = ConfigDict(
        # IMPORTANT: this ensures FastAPI doesn't generate `-Input` for output schemas
        json_schema_mode_override="serialization",
    )

    def get_sql_clause(self, model: type[Any]) -> ColumnExpressionArgument[bool]:
        sql_clauses: list[ColumnExpressionArgument[bool]] = [
            clause.get_sql_clause(model) for clause in self.clauses
        ]
        conjunction = and_ if self.conjunction == FilterConjunction.and_ else or_
        return conjunction(*sql_clauses or (true(),))

    def matches(self, event: Event | IngestedEvent) -> bool:
        if self.conjunction == FilterConjunction.and_:
            for clause in self.clauses:
                if not clause.matches(event):
                    return False
            return True
        for clause in self.clauses:
            if clause.matches(event):
                return True
        return not self.clauses

    def required_event_name(self) -> str | None:
        if self.conjunction == FilterConjunction.or_ and len(self.clauses) != 1:
            return None
        for clause in self.clauses:
            if (
                isinstance(clause, FilterClause)
                and clause.property == "name"
                and clause.operator == FilterOperator.eq
                and isinstance(clause.value, str)
            ):
                return clause.value
        return None


class FilterIndex[T]:
    def __init__(self, items: Iterable[T], get_filter: Callable[[T], Filter]) -> None:
        self.by_name: dict[str, list[T]] = {}
        self.conditional: dict[str | None, list[tuple[T, Filter]]] = {}
        for item in items:
            predicate = get_filter(item)
            name = predicate.required_event_name()
            if name is not None and len(predicate.clauses) == 1:
                self.by_name.setdefault(name, []).append(item)
            else:
                self.conditional.setdefault(name, []).append((item, predicate))

    def matching(self, event: Event | IngestedEvent) -> Iterable[T]:
        exact = self.by_name.get(event.name, ())
        if not self.conditional:
            return exact
        candidates = chain(
            self.conditional.get(None, ()), self.conditional.get(event.name, ())
        )
        return chain(
            exact, (item for item, predicate in candidates if predicate.matches(event))
        )


class FilterType(TypeDecorator[Any]):
    impl = JSONB
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Dialect) -> Any:
        if isinstance(value, Filter):
            return value.model_dump()
        return value

    def process_result_value(self, value: str | None, dialect: Dialect) -> Any:
        if value is not None:
            return Filter.model_validate(value)
        return value
