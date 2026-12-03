from generator.ir import (
    APIVersion,
    ArrayType,
    EnumRef,
    LiteralType,
    MapType,
    Model,
    ModelRef,
    NullableType,
    PrimitiveType,
    TypeRef,
    UnionRef,
    UnionType,
)
from typescript.refs import REFS_PARAMETER, RawType


def convert_type_to_typescript(
    type_ref: TypeRef,
    ref_suffix: str = "",
    in_union: bool = False,
    generic: frozenset[str] = frozenset(),
) -> str:
    """Convert IR TypeRef to TypeScript type annotation.

    Models and unions named in `generic` take the config's refs as a type argument.
    """

    if isinstance(type_ref, RawType):
        return type_ref.expression

    # Handle nullability - wrap in parentheses if in a union
    if isinstance(type_ref, NullableType):
        inner = convert_type_to_typescript(
            type_ref.inner, ref_suffix, in_union=True, generic=generic
        )
        if in_union:
            return f"({inner} | null)"
        return f"{inner} | null"

    # PrimitiveType -> string, number, boolean, unknown
    if isinstance(type_ref, PrimitiveType):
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

    # ModelRef / UnionRef -> ModelName, with the refs argument when generic
    if isinstance(type_ref, (ModelRef, UnionRef)):
        arguments = f"<{REFS_PARAMETER}>" if type_ref.name in generic else ""
        return f"{type_ref.name}{ref_suffix}{arguments}"

    # UnionType -> inline union (| syntax)
    if isinstance(type_ref, UnionType):
        if len(type_ref.variants) == 0:
            return "unknown"
        variant_strs = dict.fromkeys(
            convert_type_to_typescript(v, ref_suffix, in_union=True, generic=generic)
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
            type_ref.items, ref_suffix, in_union=True, generic=generic
        )
        return f"{items}[]"

    # MapType -> Record<KeyType, ValueType>
    if isinstance(type_ref, MapType):
        value_type = convert_type_to_typescript(
            type_ref.value_type, ref_suffix, in_union=True, generic=generic
        )
        if isinstance(type_ref.key_type, RawType):
            return f"{{ [Key in {type_ref.key_type.expression}]?: {value_type} }}"
        if type_ref.key_type is not None:
            key_type = convert_type_to_typescript(
                type_ref.key_type, ref_suffix, in_union=True, generic=generic
            )
            return f"Record<{key_type}, {value_type}>"
        return f"Record<string, {value_type}>"

    return "unknown"


def convert_additional_properties_to_typescript(model: Model) -> str:
    assert model.additional_properties is not None

    type_refs = [model.additional_properties, *(field.type for field in model.fields)]
    types = dict.fromkeys(
        convert_type_to_typescript(type_ref) for type_ref in type_refs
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
