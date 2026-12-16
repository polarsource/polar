import contextlib
import contextvars
import dataclasses
import functools
import json
import re
import types
import typing
from collections.abc import (
    Awaitable,
    Callable,
    Generator,
    Iterable,
    Sequence,
)

from fastapi import APIRouter, FastAPI
from fastapi._compat import ModelField
from fastapi.dependencies import utils as fastapi_dependencies
from fastapi.openapi import utils as fastapi_openapi
from fastapi.routing import APIRoute, RouteContext, iter_route_contexts
from pydantic import (
    MISSING,
    BaseModel,
    Field,
    GetCoreSchemaHandler,
    GetJsonSchemaHandler,
    TypeAdapter,
    ValidationError,
    ValidatorFunctionWrapHandler,
    model_validator,
)
from pydantic.fields import FieldInfo
from pydantic.json_schema import GenerateJsonSchema, JsonSchemaValue
from pydantic_core import CoreSchema, PydanticOmit, core_schema
from sqlalchemy import CHAR, Dialect, TypeDecorator
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse, Response
from starlette.routing import BaseRoute, Match
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from starlette.websockets import WebSocketClose
from typing_extensions import TypeForm

from polar.kit.schemas import Schema

_API_VERSION_PATTERN = re.compile(r"^(\d{4})-(\d{2})$")


@dataclasses.dataclass(frozen=True, order=True, slots=True)
class APIVersion:
    """
    Represents an API version in the format "YYYY-MM".
    """

    year: int
    month: int

    def __str__(self) -> str:
        return f"{self.year}-{self.month:02d}"

    @classmethod
    def parse(cls, version_str: str) -> typing.Self:
        match = re.fullmatch(_API_VERSION_PATTERN, version_str)
        if not match:
            raise ValueError(f"Invalid version string: {version_str}")
        year_str, month_str = match.groups()
        return cls(year=int(year_str), month=int(month_str))

    @typing.overload
    @classmethod
    def from_scope(cls, scope: Scope) -> typing.Self | None: ...

    @typing.overload
    @classmethod
    def from_scope(cls, scope: Scope, default: typing.Self) -> typing.Self: ...

    @classmethod
    def from_scope(
        cls, scope: Scope, default: typing.Self | None = None
    ) -> typing.Self | None:
        headers = Headers(scope=scope)
        raw_version = headers.get(VERSION_HEADER)
        return cls.parse(raw_version) if raw_version else default

    @classmethod
    def __get_pydantic_core_schema__(
        cls,
        _source_type: typing.Any,
        _handler: GetCoreSchemaHandler,
    ) -> CoreSchema:
        from_string_schema = core_schema.no_info_after_validator_function(
            cls.parse,
            core_schema.str_schema(),
        )
        return core_schema.json_or_python_schema(
            json_schema=from_string_schema,
            python_schema=core_schema.union_schema(
                [
                    core_schema.is_instance_schema(cls),
                    from_string_schema,
                ]
            ),
            serialization=core_schema.to_string_ser_schema(),
        )


class APIVersionType(TypeDecorator[typing.Any]):
    impl = CHAR(length=7)
    cache_ok = True

    def process_bind_param(self, value: typing.Any, dialect: Dialect) -> str:
        if isinstance(value, APIVersion):
            return str(value)
        return value

    def process_result_value(
        self, value: str | None, dialect: Dialect
    ) -> APIVersion | None:
        if value is not None:
            return APIVersion.parse(value)
        return value


_ACTIVE_API_VERSION = contextvars.ContextVar[APIVersion | None](
    "active_api_version", default=None
)


@contextlib.contextmanager
def api_version_context(version: APIVersion) -> Generator[None]:
    token = _ACTIVE_API_VERSION.set(version)
    try:
        yield
    finally:
        _ACTIVE_API_VERSION.reset(token)


@contextlib.contextmanager
def all_api_versions() -> Generator[None]:
    token = _ACTIVE_API_VERSION.set(None)
    try:
        yield
    finally:
        _ACTIVE_API_VERSION.reset(token)


@dataclasses.dataclass(frozen=True, slots=True)
class _VersionRange:
    starting_from: APIVersion | None = None
    up_to: APIVersion | None = None
    required_in_response: bool = False

    def __post_init__(self) -> None:
        if self.starting_from is None and self.up_to is None:
            raise ValueError("At least one API version bound is required")
        if (
            self.starting_from is not None
            and self.up_to is not None
            and self.starting_from > self.up_to
        ):
            raise ValueError("starting_from must be earlier than or equal to up_to")

    def includes(self, version: APIVersion) -> bool:
        return (self.starting_from is None or version >= self.starting_from) and (
            self.up_to is None or version <= self.up_to
        )

    def __call__(self, _: typing.Any) -> bool:
        version = _ACTIVE_API_VERSION.get()
        return version is not None and not self.includes(version)

    def __get_pydantic_json_schema__(
        self, core_schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        version = _ACTIVE_API_VERSION.get()
        if version is not None and not self.includes(version):
            raise PydanticOmit
        return handler(core_schema)


_original_field_is_required = GenerateJsonSchema.field_is_required
_original_name_required_computed_fields = (
    GenerateJsonSchema._name_required_computed_fields
)


def _versioned_field_is_required(
    self: GenerateJsonSchema,
    field: core_schema.ModelField
    | core_schema.DataclassField
    | core_schema.TypedDictField,
    total: bool,
) -> bool:
    version_range = field.get("serialization_exclude_if")
    if isinstance(version_range, _VersionRange):
        if version_range.required_in_response and self.mode == "serialization":
            return True
        field = field.copy()
        field.pop("serialization_exclude_if")
    if _is_required_up_to_active_version(field):
        return True
    return _original_field_is_required(self, field, total)


def _is_required_up_to_active_version(
    field: core_schema.ModelField
    | core_schema.DataclassField
    | core_schema.TypedDictField,
) -> bool:
    version = _ACTIVE_API_VERSION.get()
    if version is None:
        return False
    schema: CoreSchema | None = field["schema"]
    # Defaults and validators wrap the annotated type, so the marker can sit
    # a few levels down; a nested model is a boundary.
    while schema is not None and schema["type"] != "model":
        version_range = schema.get("metadata", {}).get(_REQUIRED_UP_TO_METADATA_KEY)
        if isinstance(version_range, _VersionRange):
            return version_range.includes(version)
        schema = typing.cast(CoreSchema | None, schema.get("schema"))
    return False


def _versioned_name_required_computed_fields(
    computed_fields: list[core_schema.ComputedField],
) -> list[tuple[str, bool, core_schema.ComputedField]]:
    return [
        (
            name,
            required
            or isinstance(field.get("serialization_exclude_if"), _VersionRange),
            field,
        )
        for name, required, field in _original_name_required_computed_fields(
            computed_fields
        )
    ]


# Version availability determines presence, not requiredness within that version.
GenerateJsonSchema.field_is_required = _versioned_field_is_required  # type: ignore[method-assign]
GenerateJsonSchema._name_required_computed_fields = staticmethod(  # type: ignore[method-assign]
    _versioned_name_required_computed_fields
)


def Version(
    *,
    starting_from: APIVersion | None = None,
    up_to: APIVersion | None = None,
    required_in_response: bool = False,
) -> FieldInfo:
    """Limit a field to a range of API versions.

    `required_in_response` marks an optional input field as always present in
    responses, so the response schema lists it as required.
    """
    version_range = _VersionRange(
        starting_from=starting_from,
        up_to=up_to,
        required_in_response=required_in_response,
    )

    field_info = Field(exclude_if=version_range)
    field_info.metadata.append(version_range)
    return field_info


class VersionedJsonSchema:
    def __init__(
        self,
        override: Callable[[JsonSchemaValue], JsonSchemaValue],
        *,
        starting_from: APIVersion | None = None,
        up_to: APIVersion | None = None,
    ) -> None:
        self.override = override
        self.version_range = _VersionRange(starting_from=starting_from, up_to=up_to)

    def __get_pydantic_json_schema__(
        self, core_schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        schema = handler(core_schema)
        version = _ACTIVE_API_VERSION.get()
        if version is not None and self.version_range.includes(version):
            return self.override(schema)
        return schema


_REQUIRED_UP_TO_METADATA_KEY = "polar_required_up_to"


class RequiredUpTo:
    """List an optional field as required in the JSON schema, up to an API version.

    Only the schema changes: validation keeps the field optional in every version.
    """

    def __init__(self, *, up_to: APIVersion) -> None:
        self.version_range = _VersionRange(up_to=up_to)

    def __get_pydantic_core_schema__(
        self, source_type: typing.Any, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        schema = handler(source_type)
        metadata = {
            **schema.get("metadata", {}),
            _REQUIRED_UP_TO_METADATA_KEY: self.version_range,
        }
        return typing.cast(CoreSchema, {**schema, "metadata": metadata})


class IntegerUpTo:
    """A number serialized as an integer, truncated, up to an API version.

    A whole number is an integer in every version.
    """

    def __init__(self, *, up_to: APIVersion) -> None:
        self.version_range = _VersionRange(up_to=up_to)

    def __get_pydantic_core_schema__(
        self, source_type: typing.Any, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        serialization = core_schema.plain_serializer_function_ser_schema(
            self._serialize
        )
        return typing.cast(
            CoreSchema, {**handler(source_type), "serialization": serialization}
        )

    def __get_pydantic_json_schema__(
        self, schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        json_schema = handler(schema)
        if self._is_integer_version():
            return {**json_schema, "type": "integer"}
        return json_schema

    def _serialize(self, value: float) -> float | int:
        if value.is_integer() or self._is_integer_version():
            return int(value)
        return value

    def _is_integer_version(self) -> bool:
        version = _ACTIVE_API_VERSION.get()
        return version is not None and self.version_range.includes(version)


class _Omissible(VersionedJsonSchema):
    def __get_pydantic_core_schema__(
        self, source_type: typing.Any, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        return core_schema.no_info_wrap_validator_function(
            self._null_to_missing, handler(source_type)
        )

    def _null_to_missing(
        self, value: typing.Any, handler: ValidatorFunctionWrapHandler
    ) -> typing.Any:
        version = _ACTIVE_API_VERSION.get()
        if (
            value is None
            and version is not None
            and self.version_range.includes(version)
        ):
            try:
                return handler(value)
            except ValidationError:
                return MISSING
        return handler(value)


def _add_legacy_null(schema: JsonSchemaValue) -> JsonSchemaValue:
    null_schema = {"type": "null"}
    if null_schema in schema.get("anyOf", []):
        return schema
    return {"anyOf": [schema, null_schema]}


_omissible = _Omissible(
    _add_legacy_null,
    up_to=APIVersion(2026, 10),
)

_OmissibleValue = typing.TypeVar("_OmissibleValue")
# An implicit alias keeps fields inline in OpenAPI.
Omissible: typing.TypeAlias = typing.Annotated[_OmissibleValue | MISSING, _omissible]  # noqa: UP040


class MutuallyExclusive:
    """Reject input setting fields from more than one group, from an API version.

    Each group lists the fields referencing entities the same way, e.g. by Polar
    ID or by external ID. Fields set to `None` count as unset.
    """

    def __init__(self, *groups: tuple[str, ...], starting_from: APIVersion) -> None:
        self.groups = groups
        self.version_range = _VersionRange(starting_from=starting_from)

    def __get_pydantic_core_schema__(
        self, source_type: typing.Any, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        return core_schema.no_info_before_validator_function(
            self._validate, handler(source_type)
        )

    def _validate(self, value: typing.Any) -> typing.Any:
        version = _ACTIVE_API_VERSION.get()
        if (
            version is None
            or not self.version_range.includes(version)
            or not isinstance(value, dict)
        ):
            return value
        set_fields = [
            next(key for key in group if value.get(key) is not None)
            for group in self.groups
            if any(value.get(key) is not None for key in group)
        ]
        if len(set_fields) > 1:
            raise ValueError(f"{' and '.join(set_fields)} can't be set together")
        return value


def DescriptionSuffix(suffix: str, *, starting_from: APIVersion) -> FieldInfo:
    """Append a sentence to a field description, from an API version."""
    version_range = _VersionRange(starting_from=starting_from)

    def append_suffix(schema: dict[str, typing.Any]) -> None:
        version = _ACTIVE_API_VERSION.get()
        if version is not None and version_range.includes(version):
            schema["description"] = f"{schema['description']} {suffix}"

    return Field(json_schema_extra=append_suffix)


def _iter_model_classes(
    cls: type[BaseModel] = BaseModel,
) -> Generator[type[BaseModel]]:
    for subclass in cls.__subclasses__():
        yield subclass
        yield from _iter_model_classes(subclass)


def _is_omitted(metadata: Iterable[typing.Any], version: APIVersion) -> bool:
    return any(
        isinstance(item, _VersionRange) and not item.includes(version)
        for value in metadata
        for item in (value.metadata if isinstance(value, FieldInfo) else [value])
    )


_original_flat_fields_from_params = fastapi_dependencies._get_flat_fields_from_params


def _versioned_flat_fields_from_params(
    fields: Sequence[ModelField],
) -> list[ModelField]:
    flat_fields = _original_flat_fields_from_params(fields)
    version = _ACTIVE_API_VERSION.get()
    if version is None:
        return flat_fields
    return [
        field
        for field in flat_fields
        if not _is_omitted(field.field_info.metadata, version)
    ]


# Filter flattened parameters before FastAPI generates their standalone schemas.
fastapi_dependencies._get_flat_fields_from_params = _versioned_flat_fields_from_params
fastapi_openapi._get_flat_fields_from_params = _versioned_flat_fields_from_params  # type: ignore[attr-defined]


class QuerySchema(Schema):
    @model_validator(mode="before")
    @classmethod
    def _omit_unavailable_fields(cls, data: typing.Any) -> typing.Any:
        version = _ACTIVE_API_VERSION.get()
        if version is None or not isinstance(data, dict):
            return data
        omitted = {
            key
            for name, field in cls.model_fields.items()
            if _is_omitted(field.metadata, version)
            for key in (name, field.alias, field.validation_alias)
            if isinstance(key, str)
        }
        return {key: value for key, value in data.items() if key not in omitted}


def _iter_omitted_union_members(
    annotation: typing.Any, version: APIVersion
) -> Generator[typing.Any]:
    if typing.get_origin(annotation) is typing.Annotated:
        member, *metadata = typing.get_args(annotation)
        if _is_omitted(metadata, version):
            yield member
            return
        annotation = member
    for arg in typing.get_args(annotation):
        yield from _iter_omitted_union_members(arg, version)


def _get_omitted_schema_names(version: APIVersion) -> set[str]:
    omitted: list[typing.Any] = []
    for model in _iter_model_classes():
        for field in model.__pydantic_fields__.values():
            if _is_omitted(field.metadata, version):
                omitted.append(field.annotation)
            else:
                omitted.extend(_iter_omitted_union_members(field.annotation, version))

    names: set[str] = set()
    for annotation in omitted:
        schema = TypeAdapter(
            typing.cast(TypeForm[typing.Any], types.GenericAlias(list, (annotation,)))
        ).json_schema(mode="serialization")
        names.update(schema.get("$defs", {}))
    return names


def _get_schema_refs(value: typing.Any) -> set[str]:
    return set(re.findall(r'"#/components/schemas/([^"]+)"', json.dumps(value)))


def prune_version_omitted_schemas(
    openapi_schema: dict[str, typing.Any], version: APIVersion
) -> dict[str, typing.Any]:
    """
    Remove component schemas only reachable through fields omitted in this version.

    FastAPI emits every model reachable through type annotations as a component,
    including the ones behind fields that `Version` omits from this version.
    """
    schemas: dict[str, typing.Any] = openapi_schema["components"]["schemas"]
    reachable: set[str] = set()
    components = {
        key: value
        for key, value in openapi_schema["components"].items()
        if key != "schemas"
    }
    pending = _get_schema_refs({**openapi_schema, "components": components})
    while pending:
        name = pending.pop()
        if name in reachable or name not in schemas:
            continue
        reachable.add(name)
        pending |= _get_schema_refs(schemas[name])

    for name in _get_omitted_schema_names(version) - reachable:
        schemas.pop(name, None)
    return openapi_schema


def version[**P, R](
    *,
    starting_from: APIVersion | None = None,
    up_to: APIVersion | None = None,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """
    Decorator to specify the API version range supported by an endpoint.
    """
    version_range = _VersionRange(starting_from=starting_from, up_to=up_to)

    def decorator(endpoint: Callable[P, R]) -> Callable[P, R]:
        setattr(endpoint, "_api_version_range", version_range)
        return endpoint

    return decorator


VERSION_HEADER = "Polar-Version"


class APIVersionMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        versions: Iterable[APIVersion],
        default_version: APIVersion,
    ) -> None:
        self.app = app
        self.versions = frozenset(versions)
        self.default_version = default_version
        if default_version not in self.versions:
            raise ValueError(f"Default API version {default_version} is not supported")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        api_version_set = Headers(scope=scope).get(VERSION_HEADER) is not None
        try:
            api_version = APIVersion.from_scope(scope, default=self.default_version)
        except ValueError:
            api_version = None

        if api_version not in self.versions:
            if scope["type"] == "http":
                await JSONResponse({"detail": "Not Found"}, status_code=404)(
                    scope, receive, send
                )
            else:
                await WebSocketClose()(scope, receive, send)
            return

        scope.setdefault("state", {})["api_version"] = api_version
        scope["state"]["api_version_set"] = api_version_set

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers[VERSION_HEADER] = str(api_version)
            await send(message)

        with api_version_context(api_version):
            await self.app(scope, receive, send_wrapper)


class VersionedAPIRoute(APIRoute):
    api_version_range: _VersionRange | None
    overridden_versions: frozenset[APIVersion]

    def __init__(
        self, path: str, endpoint: Callable[..., typing.Any], **kwargs: typing.Any
    ) -> None:
        self.api_version_range = getattr(endpoint, "_api_version_range", None)
        self.overridden_versions = frozenset()
        super().__init__(path, endpoint, **kwargs)

    def is_available_in(self, version: APIVersion) -> bool:
        if self.api_version_range is not None:
            return self.api_version_range.includes(version)
        return version not in self.overridden_versions

    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        match, child_scope = super().matches(scope)
        if match is Match.NONE:
            return match, child_scope

        api_version: APIVersion = scope["state"]["api_version"]
        if not self.is_available_in(api_version):
            return Match.NONE, {}

        return match, child_scope


type _RouteKey = tuple[str, frozenset[str]]


def _get_route_key(route_context: RouteContext) -> _RouteKey:
    assert route_context.path is not None
    return route_context.path, frozenset(route_context.methods or ())


def finalize_versioned_routes(
    route_contexts: Iterable[RouteContext], versions: Iterable[APIVersion]
) -> None:
    supported_versions = tuple(sorted(set(versions)))
    route_versions_map: dict[_RouteKey, list[VersionedAPIRoute]] = {}

    for route_context in route_contexts:
        route = route_context.original_route
        if isinstance(route, VersionedAPIRoute):
            route_versions_map.setdefault(_get_route_key(route_context), []).append(
                route
            )

    for route_key, route_versions in route_versions_map.items():
        versioned_routes = [
            route for route in route_versions if route.api_version_range is not None
        ]
        if not versioned_routes:
            continue

        fallback_routes = [
            route for route in route_versions if route.api_version_range is None
        ]
        if len(fallback_routes) > 1:
            path, methods = route_key
            route_names = ", ".join(route.name for route in fallback_routes)
            raise ValueError(
                f"Multiple fallback routes match {'/'.join(sorted(methods))} {path}: "
                f"{route_names}"
            )

        routes_by_version: dict[APIVersion, VersionedAPIRoute] = {}
        for route in versioned_routes:
            assert route.api_version_range is not None
            unsupported_bounds = {
                version
                for version in (
                    route.api_version_range.starting_from,
                    route.api_version_range.up_to,
                )
                if version is not None and version not in supported_versions
            }
            if unsupported_bounds:
                raise ValueError(
                    f"Route {route.name} targets unsupported API versions: "
                    f"{', '.join(map(str, sorted(unsupported_bounds)))}"
                )

            for api_version in supported_versions:
                if not route.is_available_in(api_version):
                    continue
                conflicting_route = routes_by_version.get(api_version)
                if conflicting_route is not None:
                    path, methods = route_key
                    raise ValueError(
                        f"Multiple routes match API version {api_version} for "
                        f"{'/'.join(sorted(methods))} {path}: "
                        f"{conflicting_route.name}, {route.name}"
                    )
                routes_by_version[api_version] = route

        overridden_versions = frozenset(routes_by_version)
        for route in fallback_routes:
            route.overridden_versions = overridden_versions


def routes_for_version(
    route_contexts: Iterable[RouteContext], version: APIVersion
) -> list[RouteContext]:
    return [
        route_context
        for route_context in route_contexts
        if not isinstance(route_context.original_route, VersionedAPIRoute)
        or route_context.original_route.is_available_in(version)
    ]


def _create_openapi_endpoint(
    version: APIVersion,
    route_contexts: Sequence[RouteContext],
    webhooks: Sequence[BaseRoute],
) -> tuple[Callable[[], bytes], Callable[[], Awaitable[Response]]]:
    @functools.cache
    def get_schema() -> bytes:
        from polar.openapi import get_openapi

        return bytes(
            JSONResponse(
                get_openapi(
                    version=version, route_contexts=route_contexts, webhooks=webhooks
                )
            ).body
        )

    async def openapi() -> Response:
        return Response(get_schema(), media_type="application/json")

    return get_schema, openapi


def add_versioned_routers(
    app: FastAPI,
    api_router: APIRouter,
    webhooks: Sequence[BaseRoute],
    versions: Iterable[APIVersion],
    default_version: APIVersion,
) -> Callable[[], bytes]:
    supported_versions = tuple(sorted(set(versions)))
    if default_version not in supported_versions:
        raise ValueError(f"Default API version {default_version} is not supported")
    app.add_middleware(
        APIVersionMiddleware,
        versions=supported_versions,
        default_version=default_version,
    )

    first_route_index = len(app.router.routes)
    app.include_router(api_router)
    api_route_contexts = tuple(
        iter_route_contexts(app.router.routes[first_route_index:])
    )
    finalize_versioned_routes(api_route_contexts, supported_versions)

    schema_builders: dict[APIVersion, Callable[[], bytes]] = {}
    for version in supported_versions:
        version_route_contexts = routes_for_version(api_route_contexts, version)
        schema_builders[version], openapi_endpoint = _create_openapi_endpoint(
            version, version_route_contexts, webhooks
        )
        app.add_api_route(
            f"/{version}/openapi.json",
            openapi_endpoint,
            methods=["GET"],
            include_in_schema=False,
            name=f"openapi:{version}",
        )
        if version == default_version:
            app.add_api_route(
                "/openapi.json",
                openapi_endpoint,
                methods=["GET"],
                include_in_schema=False,
                name="openapi",
            )

    return schema_builders[default_version]
