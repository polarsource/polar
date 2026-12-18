import hashlib
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Annotated, Any, Literal, assert_never
from uuid import UUID

from pydantic import BaseModel, Discriminator, TypeAdapter
from sqlalchemy import (
    ColumnElement,
    ColumnExpressionArgument,
    Dialect,
    Numeric,
    String,
    TypeDecorator,
    Uuid,
    and_,
    case,
    cast,
    false,
    func,
    literal,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB

from polar.kit.metadata import get_nested_metadata_attr, get_nested_metadata_value
from polar.kit.versioning import Version
from polar.meter.property import PropertyPath
from polar.version import V2027_01

if TYPE_CHECKING:
    from polar.models import Event

UNIQUE_SCALAR_JSONB_TYPES = ("string", "number", "boolean")


def hash_unique_value(value: Any) -> UUID | None:
    if isinstance(value, bool):
        canonical = "b:true" if value else "b:false"
    elif isinstance(value, str):
        canonical = f"s:{value}"
    elif isinstance(value, int | float | Decimal):
        decimal_value = Decimal(str(value))
        if not decimal_value.is_finite():
            return None
        raw = f"{decimal_value:f}"
        normalized = raw.rstrip("0").rstrip(".") if "." in raw else raw
        canonical = "n:0" if normalized in ("0", "-0") else f"n:{normalized}"
    else:
        return None
    return UUID(bytes=hashlib.sha256(canonical.encode("utf-8")).digest()[:16])


def get_unique_hash_sql(attr: Any) -> ColumnElement[UUID]:
    numeric_value = cast(attr, Numeric)
    canonical = case(
        (func.jsonb_typeof(attr) == "string", literal("s:") + attr.astext),
        (func.jsonb_typeof(attr) == "boolean", literal("b:") + attr.astext),
        (
            func.jsonb_typeof(attr) == "number",
            literal("n:")
            + case(
                (numeric_value == 0, literal("0")),
                else_=cast(func.trim_scale(numeric_value), String),
            ),
        ),
    )
    digest = func.substr(func.sha256(func.convert_to(canonical, "UTF8")), 1, 16)
    return cast(func.encode(digest, "hex"), Uuid)


class AggregationFunction(StrEnum):
    cnt = "count"  # `count` is a reserved keyword, so we use `cnt` as key
    sum = "sum"
    max = "max"
    min = "min"
    avg = "avg"
    unique = "unique"
    last = "last"


SQLAggregationFunction = Literal[
    AggregationFunction.cnt,
    AggregationFunction.sum,
    AggregationFunction.max,
    AggregationFunction.min,
    AggregationFunction.avg,
    AggregationFunction.unique,
]


def get_sql_function(function: SQLAggregationFunction, attr: Any) -> Any:
    match function:
        case AggregationFunction.cnt:
            return func.count(attr)
        case AggregationFunction.sum:
            return func.sum(attr)
        case AggregationFunction.max:
            return func.max(attr)
        case AggregationFunction.min:
            return func.min(attr)
        case AggregationFunction.avg:
            return func.avg(attr)
        case AggregationFunction.unique:
            return func.count(func.distinct(attr))
        case _:
            assert_never(function)


class CountAggregation(BaseModel):
    func: Literal[AggregationFunction.cnt] = AggregationFunction.cnt

    def get_sql_column(self, model: type[Any]) -> Any:
        return func.count()

    def get_sql_clause(self, model: type[Any]) -> ColumnExpressionArgument[bool]:
        return true()

    def is_summable(self) -> bool:
        """
        Whether this aggregation can be computed separately across different price groups
        and then summed together. Count aggregations are summable.
        """
        return True

    def matches(self, event: Event) -> bool:
        return True


class PropertyAggregation(BaseModel):
    func: Literal[
        AggregationFunction.sum,
        AggregationFunction.max,
        AggregationFunction.min,
        AggregationFunction.avg,
    ]
    property: PropertyPath

    def get_sql_value(self, model: type[Any]) -> Any:
        if self.property in model._filterable_fields:
            _, attr = model._filterable_fields[self.property]
            return func.cast(attr, Numeric)
        return func.cast(get_nested_metadata_attr(model, self.property), Numeric)

    def get_sql_column(self, model: type[Any]) -> Any:
        return get_sql_function(self.func, self.get_sql_value(model))

    def get_sql_clause(self, model: type[Any]) -> ColumnExpressionArgument[bool]:
        if self.property in model._filterable_fields:
            allowed_type, _ = model._filterable_fields[self.property]
            return true() if allowed_type is int else false()

        return (
            func.jsonb_typeof(get_nested_metadata_attr(model, self.property))
            == "number"
        )

    def is_summable(self) -> bool:
        """
        Whether this aggregation can be computed separately across different groups
        and then summed together. Only SUM is summable; MAX, MIN, AVG are not.
        """
        return self.func == AggregationFunction.sum

    def matches(self, event: Event) -> bool:
        if self.property in ("name", "source", "timestamp"):
            return True
        value = get_nested_metadata_value(event.user_metadata, self.property)
        return isinstance(value, int | float) and not isinstance(value, bool)


class UniqueAggregation(BaseModel):
    func: Literal[AggregationFunction.unique] = AggregationFunction.unique
    property: PropertyPath

    def get_sql_column(self, model: type[Any]) -> Any:
        attr = get_nested_metadata_attr(model, self.property)
        return get_sql_function(self.func, attr)

    def get_sql_clause(self, model: type[Any]) -> ColumnExpressionArgument[bool]:
        return true()

    def get_unique_sql_clause(self, model: type[Any]) -> ColumnExpressionArgument[bool]:
        attr = get_nested_metadata_attr(model, self.property)
        return and_(
            attr.is_not(None),
            func.jsonb_typeof(attr).in_(UNIQUE_SCALAR_JSONB_TYPES),
        )

    def get_sql_hash(self, model: type[Any]) -> ColumnElement[UUID]:
        return get_unique_hash_sql(get_nested_metadata_attr(model, self.property))

    def is_summable(self) -> bool:
        """
        Whether this aggregation can be computed separately across different groups
        and then summed together. Unique count is not summable (same unique value
        could appear in multiple groups).
        """
        return False

    def matches(self, event: Event) -> bool:
        return True

    def get_value(self, event: Event) -> UUID | None:
        return hash_unique_value(
            get_nested_metadata_value(event.user_metadata, self.property)
        )


class LastAggregation(BaseModel):
    func: Literal[AggregationFunction.last] = AggregationFunction.last
    property: PropertyPath

    def get_sql_jsonb_value(self, model: type[Any]) -> Any:
        if self.property in model._filterable_fields:
            _, attr = model._filterable_fields[self.property]
            return func.to_jsonb(attr, type_=JSONB(none_as_null=True))
        return get_nested_metadata_attr(model, self.property)

    def get_sql_clause(self, model: type[Any]) -> ColumnExpressionArgument[bool]:
        if self.property in model._filterable_fields:
            allowed_type, _ = model._filterable_fields[self.property]
            return true() if allowed_type is int else false()

        return (
            func.jsonb_typeof(get_nested_metadata_attr(model, self.property))
            == "number"
        )

    def is_summable(self) -> bool:
        return False


SQLAggregation = CountAggregation | PropertyAggregation | UniqueAggregation
_Aggregation = SQLAggregation | LastAggregation
Aggregation = Annotated[
    CountAggregation
    | PropertyAggregation
    | UniqueAggregation
    | Annotated[LastAggregation, Version(starting_from=V2027_01)],
    Discriminator("func"),
]
AggregationTypeAdapter: TypeAdapter[Aggregation] = TypeAdapter(Aggregation)


class AggregationType(TypeDecorator[Any]):
    impl = JSONB
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Dialect) -> Any:
        if isinstance(value, _Aggregation):
            return value.model_dump()
        return value

    def process_result_value(self, value: str | None, dialect: Dialect) -> Any:
        if value is not None:
            return AggregationTypeAdapter.validate_python(value)
        return value
