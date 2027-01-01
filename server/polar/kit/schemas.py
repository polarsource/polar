import dataclasses
import re
from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Annotated, Any, Literal, Self, cast, get_args, overload

from annotated_types import Ge, Le
from pydantic import (
    MISSING,
    UUID4,
    AfterValidator,
    AnyUrl,
    BaseModel,
    ConfigDict,
    Field,
    GetCoreSchemaHandler,
    GetJsonSchemaHandler,
    HttpUrl,
    PlainSerializer,
    UrlConstraints,
    field_validator,
)
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema, core_schema
from slugify import slugify

# PostgreSQL can store neither NUL characters nor lone surrogates.
_UNSTORABLE_CHARACTERS = re.compile("[\x00\ud800-\udfff]")


@dataclasses.dataclass
class _AttributeOverlay:
    _obj: Any
    _extras: dict[str, Any]

    def __getattr__(self, name: str) -> Any:
        if name in self._extras:
            return self._extras[name]
        return getattr(self._obj, name)


class Schema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def model_validate_overlay(cls, obj: Any, **extras: Any) -> Self:
        return cls.model_validate(_AttributeOverlay(obj, extras))

    @classmethod
    def __get_pydantic_json_schema__(
        cls, core_schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        schema = handler.resolve_ref_schema(handler(core_schema))
        # Add a common datetime example to all inherited JSON schemas.
        pending: list[Any] = [schema]
        while pending:
            node = pending.pop()
            if isinstance(node, dict):
                if node.get("format") == "date-time":
                    node.setdefault("examples", ["2026-01-01T00:00:00.000000Z"])
                for key, value in node.items():
                    if key in {"properties", "patternProperties", "$defs"}:
                        pending.extend(value.values())
                    elif key not in {"examples", "example", "default", "enum", "const"}:
                        pending.append(value)
            elif isinstance(node, list):
                pending.extend(node)
        return schema

    @field_validator("*", mode="after")
    @classmethod
    def _reject_unstorable_characters(cls, value: Any) -> Any:
        pending = [value]
        visited: set[int] = set()

        while pending:
            current = pending.pop()
            if isinstance(current, str):
                if _UNSTORABLE_CHARACTERS.search(current):
                    raise ValueError("This value contains invalid characters")
            elif isinstance(current, BaseModel):
                continue
            elif isinstance(current, Mapping):
                if id(current) in visited:
                    continue
                visited.add(id(current))
                pending.extend(current.keys())
                pending.extend(current.values())
            elif isinstance(current, Collection) and not isinstance(
                current, (bytes, bytearray)
            ):
                if id(current) in visited:
                    continue
                visited.add(id(current))
                pending.extend(current)

        return value


class IDSchema(Schema):
    id: UUID4 = Field(..., description="The ID of the object.")

    model_config = ConfigDict(
        # IMPORTANT: this ensures FastAPI doesn't generate `-Input` for output schemas
        json_schema_mode_override="serialization",
    )


class TimestampedSchema(Schema):
    created_at: datetime = Field(description="Creation timestamp of the object.")
    modified_at: datetime | None = Field(
        description="Last modification timestamp of the object."
    )


def empty_str_to_none(value: str | None | MISSING) -> str | None | MISSING:
    if isinstance(value, str):
        stripped_value = value.strip()
        if stripped_value == "":
            return None
        return stripped_value
    return value


EmptyStrToNoneValidator = AfterValidator(empty_str_to_none)
EmptyStrToNone = Annotated[str | None, EmptyStrToNoneValidator]


def _validate_slug(value: str) -> str:
    slugified = slugify(value)
    if slugified != value:
        raise ValueError(
            "The slug can only contain ASCII letters, numbers and hyphens."
        )
    return value


SlugValidator = AfterValidator(_validate_slug)

UUID4ToStr = Annotated[UUID4, PlainSerializer(lambda v: str(v), return_type=str)]
HttpUrlToStr = Annotated[HttpUrl, PlainSerializer(lambda v: str(v), return_type=str)]
HttpsUrl = Annotated[
    AnyUrl,
    UrlConstraints(
        max_length=2083,
        allowed_schemes=["https"],
        host_required=True,
    ),
    PlainSerializer(lambda v: str(v), return_type=str),
]

StripValidator = AfterValidator(lambda v: v.strip())

# Bound to the PostgreSQL `INTEGER` (int32) range so input values that
# would overflow at the database layer are rejected at validation.
Int32 = Annotated[int, Ge(-2147483648), Le(2147483647)]


@dataclasses.dataclass(slots=True)
class ClassName:
    """
    Used as an annotation metadata, it allows us to customize the name generated
    by Pydantic for a type; in particular, a long union.

    It does **nothing** on its own, but it can be used by other classes.

    Currently, it's used by `ListResource` to generate a shorter name for the
    OpenAPI schema, when we list a resource having a long union type.
    """

    name: str

    def __hash__(self) -> int:
        return hash(type(self.name))


@dataclasses.dataclass(slots=True)
class MergeJSONSchema:
    json_schema: JsonSchemaValue
    mode: Literal["validation", "serialization"] | None = None

    def __get_pydantic_json_schema__(
        self, core_schema: core_schema.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        mode = self.mode or handler.mode
        json_schema = handler(core_schema)
        if mode != handler.mode:
            return json_schema
        return {**json_schema, **self.json_schema}

    def __hash__(self) -> int:
        return hash(type(self.mode))


class OmitEnumValues:
    """Leave values out of an enum's JSON schema."""

    def __init__(self, *values: str) -> None:
        self.values = frozenset(values)

    def __get_pydantic_json_schema__(
        self, core_schema: core_schema.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        json_schema = handler(core_schema)
        enum_schema = handler.resolve_ref_schema(json_schema)
        enum_schema["enum"] = [
            value for value in enum_schema["enum"] if value not in self.values
        ]
        return json_schema


@dataclasses.dataclass(slots=True)
class SetSchemaReference:
    ref_name: str

    def __get_pydantic_core_schema__(
        self, source_type: Any, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        schema = handler(source_type)
        schema["ref"] = self.ref_name  # type: ignore
        return schema

    def __hash__(self) -> int:
        return hash(type(self.ref_name))


class MultipleQueryFilter[Q](Sequence[Q]):
    """
    Custom type to handle query filters that can be either
    a single value or a list of values.

    By customizing the schema generation, we can make it accept
    either a scalar or a list of values for the query parameter.

    At runtime, we make sure that the value is always a list.
    """

    def __init__(self, v: Sequence[Q]):
        self.v = v

    @overload
    def __getitem__(self, s: int) -> Q: ...

    @overload
    def __getitem__(self, s: slice) -> Sequence[Q]: ...

    def __getitem__(self, s: int | slice) -> Q | Sequence[Q]:
        return self.v[s]

    def __len__(self) -> int:
        return len(self.v)

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source: Any, handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        args = get_args(source)
        if len(args) == 0:
            raise TypeError("QueryFilter requires at least one type argument")

        generic_type = args[0]
        sequence_schema = handler.generate_schema(Sequence[generic_type])  # type: ignore
        scalar_schema = handler.generate_schema(generic_type)
        union_schema = core_schema.union_schema([scalar_schema, sequence_schema])

        return core_schema.no_info_after_validator_function(
            cls._scalar_to_sequence, handler(union_schema)
        )

    @classmethod
    def _scalar_to_sequence(cls, v: Q | Sequence[Q]) -> Sequence[Q]:
        if isinstance(v, Sequence) and not isinstance(v, str):
            return v
        return [cast(Q, v)]  # type: ignore[redundant-cast]


ORGANIZATION_ID_EXAMPLE = "1dbfc517-0bbf-4301-9ba8-555ca42b9737"
PRODUCT_ID_EXAMPLE = "d8dd2de1-21b7-4a41-8bc3-ce909c0cfe23"
PRICE_ID_EXAMPLE = "196ca717-4d84-4d28-a1b8-777255797dbc"
BENEFIT_ID_EXAMPLE = "397a17aa-15cf-4cb4-9333-18040203cf98"
CUSTOMER_ID_EXAMPLE = "992fae2a-2a17-4b7a-8d9e-e287cf90131b"
SUBSCRIPTION_ID_EXAMPLE = "e5149aae-e521-42b9-b24c-abb3d71eea2e"
BENEFIT_GRANT_ID_EXAMPLE = "d322132c-a9d0-4e0d-b8d3-d81ad021a3a9"
METER_ID_EXAMPLE = "d498a884-e2cd-4d3e-8002-f536468a8b22"
CHECKOUT_ID_EXAMPLE = "e4b478fa-cd25-4253-9f1f-8a41e6370ede"
ORDER_ID_EXAMPLE = "57107b74-8400-4d80-a2fc-54c2b4239cb3"
PAYMENT_ID_EXAMPLE = "42b94870-36b9-4573-96b6-b90b1c99a353"
