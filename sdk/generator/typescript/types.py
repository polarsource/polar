import collections.abc

from generator.ir import (
    APIVersion,
    ArrayType,
    ConfigRefKind,
    EnumRef,
    LiteralType,
    MapType,
    Method,
    Model,
    ModelRef,
    NamedUnion,
    NullableType,
    PrimitiveType,
    Service,
    TypeRef,
    UnionRef,
    UnionType,
)

RESOURCES_TYPE_PARAMETER = "R"
RESOURCES_TYPE_PARAMETERS = (
    f"<{RESOURCES_TYPE_PARAMETER} extends Resources = RegisteredResources>"
)

CONFIG_REF_TYPES: dict[ConfigRefKind, str] = {
    "products": "ProductKey",
    "meters": "MeterKey",
    "benefits": "BenefitKey",
    "customFields": "CustomFieldKey",
    "events": "EventName",
}


def config_ref_type(kind: ConfigRefKind) -> str:
    return f"{CONFIG_REF_TYPES[kind]}<{RESOURCES_TYPE_PARAMETER}>"


def convert_type_to_typescript(
    type_ref: TypeRef,
    ref_suffix: str = "",
    in_union: bool = False,
    generics: collections.abc.Set[str] = frozenset(),
) -> str:
    """
    Convert IR TypeRef to TypeScript type annotation.

    Models and unions named in generics take the resources type parameter.
    """

    # Handle nullability - wrap in parentheses if in a union
    if isinstance(type_ref, NullableType):
        inner = convert_type_to_typescript(
            type_ref.inner, ref_suffix, in_union=True, generics=generics
        )
        if in_union:
            return f"({inner} | null)"
        return f"{inner} | null"

    # PrimitiveType -> string, number, boolean, unknown
    if isinstance(type_ref, PrimitiveType):
        if type_ref.config_ref is not None:
            return config_ref_type(type_ref.config_ref)
        type_map = {
            "string": "string",
            "integer": "number",
            "number": "number",
            "boolean": "boolean",
            "unknown": "unknown",
        }
        return type_map.get(type_ref.type, "unknown")

    # LiteralType -> literal value
    if isinstance(type_ref, LiteralType):
        if type_ref.value is None:
            return "null"
        if type_ref.value is True:
            return "true"
        if type_ref.value is False:
            return "false"
        if isinstance(type_ref.value, str):
            return f'"{type_ref.value}"'
        return str(type_ref.value)

    # EnumRef -> enum name
    if isinstance(type_ref, EnumRef):
        return f"{type_ref.name}{ref_suffix}"

    # ModelRef / UnionRef -> name, with the resources type argument if generic
    if isinstance(type_ref, (ModelRef, UnionRef)):
        if type_ref.name in generics:
            return f"{type_ref.name}{ref_suffix}<{RESOURCES_TYPE_PARAMETER}>"
        return f"{type_ref.name}{ref_suffix}"

    # UnionType -> inline union (| syntax)
    if isinstance(type_ref, UnionType):
        if len(type_ref.variants) == 0:
            return "unknown"
        variant_strs = dict.fromkeys(
            convert_type_to_typescript(v, ref_suffix, in_union=True, generics=generics)
            for v in type_ref.variants
        )
        # Join with |, wrapping nullable types in parens if needed
        union = " | ".join(variant_strs)
        if in_union:
            return f"({union})"
        return union

    # ArrayType -> Type[]
    if isinstance(type_ref, ArrayType):
        items = convert_type_to_typescript(
            type_ref.items, ref_suffix, in_union=True, generics=generics
        )
        return f"{items}[]"

    # MapType -> Record<KeyType, ValueType>
    if isinstance(type_ref, MapType):
        value_type = convert_type_to_typescript(
            type_ref.value_type, ref_suffix, in_union=True, generics=generics
        )
        if type_ref.key_config_ref is not None:
            key_type = config_ref_type(type_ref.key_config_ref)
            return f"Partial<Record<{key_type}, {value_type}>>"
        if type_ref.key_type is not None:
            key_type = convert_type_to_typescript(
                type_ref.key_type, ref_suffix, in_union=True, generics=generics
            )
            return f"Record<{key_type}, {value_type}>"
        return f"Record<string, {value_type}>"

    return "unknown"


def convert_additional_properties_to_typescript(
    model: Model, generics: collections.abc.Set[str] = frozenset()
) -> str:
    assert model.additional_properties is not None

    type_refs = [model.additional_properties, *(field.type for field in model.fields)]
    types = dict.fromkeys(
        convert_type_to_typescript(type_ref, generics=generics)
        for type_ref in type_refs
    )
    if any(not field.required for field in model.fields):
        types["undefined"] = None
    return " | ".join(types)


def collect_type_imports(type_ref: TypeRef | None, api: APIVersion) -> set[str]:
    """Collect all model and union names from a TypeRef."""
    if type_ref is None:
        return set()

    names: set[str] = set()

    if isinstance(type_ref, (ModelRef, UnionRef)):
        names.add(type_ref.name)
    elif isinstance(type_ref, NullableType):
        names.update(collect_type_imports(type_ref.inner, api))
    elif isinstance(type_ref, ArrayType):
        names.update(collect_type_imports(type_ref.items, api))
    elif isinstance(type_ref, MapType):
        names.update(collect_type_imports(type_ref.value_type, api))
        if type_ref.key_type is not None:
            names.update(collect_type_imports(type_ref.key_type, api))
    elif isinstance(type_ref, UnionType):
        for variant in type_ref.variants:
            names.update(collect_type_imports(variant, api))

    return names


def collect_enum_names(type_ref: object | None, api: APIVersion) -> set[str]:
    """Collect all enum names from a TypeRef."""

    if type_ref is None:
        return set()

    enum_imports: set[str] = set()

    if isinstance(type_ref, EnumRef):
        enum_imports.add(type_ref.name)
    elif isinstance(type_ref, NullableType):
        enum_imports.update(collect_enum_names(type_ref.inner, api))
    elif isinstance(type_ref, ArrayType):
        enum_imports.update(collect_enum_names(type_ref.items, api))
    elif isinstance(type_ref, MapType):
        enum_imports.update(collect_enum_names(type_ref.value_type, api))
        if type_ref.key_type is not None:
            enum_imports.update(collect_enum_names(type_ref.key_type, api))
    elif isinstance(type_ref, UnionType):
        for variant in type_ref.variants:
            enum_imports.update(collect_enum_names(variant, api))
    elif isinstance(type_ref, UnionRef):
        for union in api.input_unions + api.output_unions:
            if union.name == type_ref.name:
                for variant in union.variants:
                    enum_imports.update(collect_enum_names(variant, api))
                break

    return enum_imports


def collect_union_imports(type_ref: TypeRef | None, api: APIVersion) -> set[str]:
    """Collect all union type imports from a TypeRef."""
    if type_ref is None:
        return set()

    names: set[str] = set()

    if isinstance(type_ref, UnionRef):
        names.add(type_ref.name)
    elif isinstance(type_ref, NullableType):
        names.update(collect_union_imports(type_ref.inner, api))
    elif isinstance(type_ref, ArrayType):
        names.update(collect_union_imports(type_ref.items, api))
    elif isinstance(type_ref, MapType):
        names.update(collect_union_imports(type_ref.value_type, api))
        if type_ref.key_type is not None:
            names.update(collect_union_imports(type_ref.key_type, api))
    elif isinstance(type_ref, UnionType):
        for variant in type_ref.variants:
            names.update(collect_union_imports(variant, api))

    return names


def _child_type_refs(type_ref: TypeRef) -> list[TypeRef]:
    if isinstance(type_ref, NullableType):
        return [type_ref.inner]
    if isinstance(type_ref, ArrayType):
        return [type_ref.items]
    if isinstance(type_ref, MapType):
        return [type_ref.value_type, *filter(None, [type_ref.key_type])]
    if isinstance(type_ref, UnionType):
        return list(type_ref.variants)
    return []


def collect_config_ref_types(type_ref: TypeRef | None) -> set[str]:
    """Collect the config key types, such as ProductKey, a TypeRef uses directly."""
    if type_ref is None:
        return set()

    names: set[str] = set()
    if isinstance(type_ref, PrimitiveType) and type_ref.config_ref is not None:
        names.add(CONFIG_REF_TYPES[type_ref.config_ref])
    if isinstance(type_ref, MapType) and type_ref.key_config_ref is not None:
        names.add(CONFIG_REF_TYPES[type_ref.key_config_ref])
    for child in _child_type_refs(type_ref):
        names.update(collect_config_ref_types(child))
    return names


def _references_resources(
    type_ref: TypeRef, generics: collections.abc.Set[str]
) -> bool:
    if isinstance(type_ref, PrimitiveType):
        return type_ref.config_ref is not None
    if isinstance(type_ref, MapType) and type_ref.key_config_ref is not None:
        return True
    if isinstance(type_ref, (ModelRef, UnionRef)):
        return type_ref.name in generics
    return any(
        _references_resources(child, generics) for child in _child_type_refs(type_ref)
    )


def _type_refs_of(definition: Model | NamedUnion) -> list[TypeRef]:
    if isinstance(definition, NamedUnion):
        return list(definition.variants)
    return [
        *(field.type for field in definition.fields),
        *filter(None, [definition.additional_properties]),
    ]


def collect_resources_generics(api: APIVersion) -> set[str]:
    """
    Name the models and unions that take the resources type parameter:
    those that reference a billing config key, directly or through another one.
    """
    definitions: list[Model | NamedUnion] = [*api.all_models, *api.all_unions]
    generics: set[str] = set()
    changed = True
    while changed:
        changed = False
        for definition in definitions:
            if definition.name in generics:
                continue
            if any(
                _references_resources(type_ref, generics)
                for type_ref in _type_refs_of(definition)
            ):
                generics.add(definition.name)
                changed = True
    return generics


def collect_models_config_ref_types(
    definitions: collections.abc.Iterable[Model | NamedUnion],
) -> set[str]:
    """Collect the config key types the given models and unions use."""
    names: set[str] = set()
    for definition in definitions:
        for type_ref in _type_refs_of(definition):
            names.update(collect_config_ref_types(type_ref))
    return names


def uses_resources(
    definition: Method | Service, generics: collections.abc.Set[str]
) -> bool:
    """
    Tell whether an operation, or a service through its operations and
    sub-services, takes the resources type parameter.
    """
    if isinstance(definition, Service):
        return any(
            uses_resources(child, generics)
            for child in [*definition.methods, *definition.services]
        )
    type_refs = [
        definition.body,
        *(param.type for param in definition.path_params + definition.query_params),
    ]
    return any(
        _references_resources(type_ref, generics)
        for type_ref in type_refs
        if type_ref is not None
    )
