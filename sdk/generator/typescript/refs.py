import dataclasses
import re
import typing

from generator.ir import (
    APIVersion,
    ArrayType,
    Field,
    MapType,
    Method,
    ModelRef,
    NullableType,
    Parameter,
    Service,
    TypeRef,
    UnionRef,
    UnionType,
)

REFS_PARAMETER = "R"

REFERENCE_FIELD = re.compile(r"^external_(product|benefit|meter)(?:_id|s)$")
SECTIONS = {"product": "products", "benefit": "benefits", "meter": "meters"}

CUSTOM_FIELD_DATA = "custom_field_data"

ACTIVE = "{ deprecated: false }"
ACTIVE_RECURRING = '{ billing: "recurring"; deprecated: false }'

# References that buy, grant or switch to a resource. Everything else, like a
# list filter or a license key check, accepts any key the config declares.
FILTERS: dict[tuple[str, str], str] = {
    ("CheckoutProductsExternalCreate", "external_products"): ACTIVE,
    ("CheckoutUpdate", "external_product_id"): ACTIVE,
    ("OrderCreateExternal", "external_product_id"): ACTIVE,
    ("OrderCreateExternalProduct", "external_product_id"): ACTIVE,
    ("BenefitGrantCreateExternal", "external_benefit_id"): ACTIVE,
    ("SubscriptionCreateExternal", "external_product_id"): ACTIVE_RECURRING,
    ("SubscriptionUpdateBase", "external_product_id"): ACTIVE_RECURRING,
}

# Maps keyed by a reference, which the field name can't tell apart from maps
# keyed by a Polar ID.
KEYED_FIELDS: dict[tuple[str, str], tuple[str, str]] = {
    ("CheckoutProductsExternalCreate", "prices"): ("products", ACTIVE),
}


@dataclasses.dataclass(frozen=True)
class RefScope:
    """The request models and unions of an API version that take the config's refs."""

    generic: frozenset[str]

    def is_generic(self, name: str) -> bool:
        return name in self.generic

    def method_is_generic(self, method: Method) -> bool:
        return any(
            self.is_generic(name) for name in _referenced_names(method.body)
        ) or any(_is_reference(param.name) for param in method.query_params)

    def filters_by_reference(self, service: Service) -> bool:
        return any(
            _is_reference(param.name)
            for method in service.methods
            for param in method.query_params
        )

    def service_is_generic(self, service: Service) -> bool:
        return any(self.method_is_generic(method) for method in service.methods) or any(
            self.service_is_generic(sub_service) for sub_service in service.services
        )


def compute_scope(api: APIVersion) -> RefScope:
    models = {model.name: model for model in api.input_models}
    unions = {union.name: union for union in api.input_unions}
    generic = {
        name
        for name, model in models.items()
        if any(_is_field_reference(name, field) for field in model.fields)
    }
    changed = True
    while changed:
        changed = False
        for name, model in models.items():
            if name not in generic and any(
                referenced in generic
                for field in model.fields
                for referenced in _referenced_names(field.type)
            ):
                generic.add(name)
                changed = True
        for name, union in unions.items():
            if name not in generic and any(
                referenced in generic
                for variant in union.variants
                for referenced in _referenced_names(variant)
            ):
                generic.add(name)
                changed = True
    return RefScope(frozenset(generic))


def field_override(model_name: str, field: Field) -> TypeRef | None:
    """The type a field takes instead of its own, when it references the config."""
    match = REFERENCE_FIELD.match(field.name)
    if match:
        section = SECTIONS[match.group(1)]
        key = _key(section, FILTERS.get((model_name, field.name)))
        return _replace_strings(field.type, key)
    if field.name == CUSTOM_FIELD_DATA:
        return _replace_maps(field.type, _raw(f"CustomFieldData<{REFS_PARAMETER}>"))
    keyed = KEYED_FIELDS.get((model_name, field.name))
    if keyed is not None:
        section, filter = keyed
        return _replace_map_keys(field.type, _key(section, filter))
    return None


def parameter_override(param: Parameter) -> TypeRef | None:
    match = REFERENCE_FIELD.match(param.name)
    if match is None:
        return None
    return _replace_strings(param.type, _key(SECTIONS[match.group(1)], None))


class RawType(typing.NamedTuple):
    """A TypeScript type expression, spliced in place of an IR type."""

    expression: str


def _raw(expression: str) -> typing.Any:
    return RawType(expression)


def _key(section: str, filter: str | None) -> typing.Any:
    arguments = [REFS_PARAMETER, f'"{section}"']
    if filter is not None:
        arguments.append(filter)
    return _raw(f"RefKey<{', '.join(arguments)}>")


def _is_reference(name: str) -> bool:
    return REFERENCE_FIELD.match(name) is not None


def _is_field_reference(model_name: str, field: Field) -> bool:
    return (
        _is_reference(field.name)
        or field.name == CUSTOM_FIELD_DATA
        or (model_name, field.name) in KEYED_FIELDS
    )


def _referenced_names(type_ref: TypeRef | None) -> typing.Iterator[str]:
    if isinstance(type_ref, (ModelRef, UnionRef)):
        yield type_ref.name
    elif isinstance(type_ref, NullableType):
        yield from _referenced_names(type_ref.inner)
    elif isinstance(type_ref, ArrayType):
        yield from _referenced_names(type_ref.items)
    elif isinstance(type_ref, MapType):
        yield from _referenced_names(type_ref.value_type)
    elif isinstance(type_ref, UnionType):
        for variant in type_ref.variants:
            yield from _referenced_names(variant)


def _replace_strings(type_ref: typing.Any, replacement: typing.Any) -> typing.Any:
    if getattr(type_ref, "kind", None) == "primitive" and type_ref.type == "string":
        return replacement
    if isinstance(type_ref, NullableType):
        return type_ref.model_copy(
            update={"inner": _replace_strings(type_ref.inner, replacement)}
        )
    if isinstance(type_ref, ArrayType):
        return type_ref.model_copy(
            update={"items": _replace_strings(type_ref.items, replacement)}
        )
    if isinstance(type_ref, UnionType):
        return type_ref.model_copy(
            update={
                "variants": [
                    _replace_strings(variant, replacement)
                    for variant in type_ref.variants
                ]
            }
        )
    return type_ref


def _replace_maps(type_ref: typing.Any, replacement: typing.Any) -> typing.Any:
    if isinstance(type_ref, MapType):
        return replacement
    if isinstance(type_ref, NullableType):
        return type_ref.model_copy(
            update={"inner": _replace_maps(type_ref.inner, replacement)}
        )
    return type_ref


def _replace_map_keys(type_ref: typing.Any, key: typing.Any) -> typing.Any:
    if isinstance(type_ref, MapType):
        return type_ref.model_copy(update={"key_type": key})
    if isinstance(type_ref, NullableType):
        return type_ref.model_copy(
            update={"inner": _replace_map_keys(type_ref.inner, key)}
        )
    return type_ref
