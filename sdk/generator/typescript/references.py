import dataclasses
import typing

from generator.casing import to_camel_case
from generator.ir import (
    APIVersion,
    ArrayType,
    CatalogReference,
    MapType,
    Method,
    Model,
    ModelRef,
    NullableType,
    PrimitiveType,
    Service,
    TypeRef,
    UnionRef,
    UnionType,
)

REFERENCES_PARAMETER = "R"


@dataclasses.dataclass(frozen=True)
class ReferenceScope:
    """The request models and unions of an API version that take the catalog references."""

    generic: frozenset[str]

    def is_generic(self, name: str) -> bool:
        return name in self.generic

    def method_is_generic(self, method: Method) -> bool:
        return (
            has_catalog_reference(method.body)
            or any(self.is_generic(name) for name in _referenced_names(method.body))
            or any(has_catalog_reference(param.type) for param in method.query_params)
        )

    def reference_helpers(self, service: Service) -> list[str]:
        """The helper types a service's own signatures use for catalog references."""
        return sorted(
            {
                helper
                for method in service.methods
                for type_ref in [method.body, *(p.type for p in method.query_params)]
                for helper in _reference_helpers(type_ref)
            }
        )

    def service_is_generic(self, service: Service) -> bool:
        return any(self.method_is_generic(method) for method in service.methods) or any(
            self.service_is_generic(sub_service) for sub_service in service.services
        )


def compute_scope(api: APIVersion) -> ReferenceScope:
    models = {model.name: model for model in api.input_models}
    unions = {union.name: union for union in api.input_unions}
    generic = {
        name
        for name, model in models.items()
        if any(has_catalog_reference(type_ref) for type_ref in _model_types(model))
    } | {
        name
        for name, union in unions.items()
        if any(has_catalog_reference(variant) for variant in union.variants)
    }
    changed = True
    while changed:
        changed = False
        for name, model in models.items():
            if name not in generic and any(
                referenced in generic
                for type_ref in _model_types(model)
                for referenced in _referenced_names(type_ref)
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
    return ReferenceScope(frozenset(generic))


def has_catalog_reference(type_ref: TypeRef | None) -> bool:
    if isinstance(type_ref, PrimitiveType):
        return type_ref.catalog_reference is not None
    if isinstance(type_ref, NullableType):
        return has_catalog_reference(type_ref.inner)
    if isinstance(type_ref, ArrayType):
        return has_catalog_reference(type_ref.items)
    if isinstance(type_ref, MapType):
        return has_catalog_reference(type_ref.key_type) or has_catalog_reference(
            type_ref.value_type
        )
    if isinstance(type_ref, UnionType):
        return any(has_catalog_reference(variant) for variant in type_ref.variants)
    return False


def reference_key(reference: CatalogReference) -> str:
    """The TypeScript type of the config's keys that a reference accepts."""
    return f'CatalogReference<{REFERENCES_PARAMETER}, "{to_camel_case(reference.resource)}">'


def reference_map(reference: CatalogReference, value_type: str) -> str:
    """The TypeScript type of a map keyed by the config's keys."""
    if reference.resource == "custom_fields":
        return f"CustomFieldData<{REFERENCES_PARAMETER}>"
    return f"{{ [Key in {reference_key(reference)}]?: {value_type} }}"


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


def _model_types(model: Model) -> list[TypeRef]:
    return [
        *(field.type for field in model.fields),
        *([model.additional_properties] if model.additional_properties else []),
    ]


def _reference_helpers(type_ref: TypeRef | None) -> typing.Iterator[str]:
    if isinstance(type_ref, PrimitiveType) and type_ref.catalog_reference:
        yield "CatalogReference"
    elif isinstance(type_ref, NullableType):
        yield from _reference_helpers(type_ref.inner)
    elif isinstance(type_ref, ArrayType):
        yield from _reference_helpers(type_ref.items)
    elif isinstance(type_ref, UnionType):
        for variant in type_ref.variants:
            yield from _reference_helpers(variant)
    elif isinstance(type_ref, MapType):
        key = type_ref.key_type
        if isinstance(key, PrimitiveType) and key.catalog_reference:
            if key.catalog_reference.resource == "custom_fields":
                yield "CustomFieldData"
                return
            yield "CatalogReference"
        yield from _reference_helpers(type_ref.value_type)
