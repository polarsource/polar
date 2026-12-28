import typing

import pytest

from generator.ir import (
    APIVersion,
    ArrayType,
    CatalogReference,
    Field,
    HTTPMethod,
    MapType,
    Method,
    Model,
    ModelRef,
    NamedUnion,
    PrimitiveType,
    TypeRef,
    UnionRef,
    UnionType,
)
from typescript.references import compute_scope
from typescript.types import convert_type_to_typescript

STRING = PrimitiveType(kind="primitive", type="string")


def _reference(
    resource: typing.Literal["products", "benefits", "meters", "custom_fields"],
) -> PrimitiveType:
    return PrimitiveType(
        kind="primitive",
        type="string",
        catalog_reference=CatalogReference(resource=resource),
    )


def _api(models: list[Model], unions: list[NamedUnion]) -> APIVersion:
    return APIVersion(
        version="2027-01",
        servers=[],
        services=[],
        input_models=models,
        output_models=[],
        webhooks=[],
        enums=[],
        input_unions=unions,
        output_unions=[],
    )


def test_scope_includes_models_and_unions_that_reach_a_reference() -> None:
    external = Model(
        name="CheckoutProductsExternalCreate",
        fields=[
            Field(
                name="external_products",
                type=ArrayType(kind="array", items=_reference("products")),
                required=True,
            )
        ],
    )
    wrapper = Model(
        name="Wrapper",
        fields=[
            Field(
                name="checkout",
                type=ModelRef(kind="model", name=external.name),
                required=True,
            )
        ],
    )
    unrelated = Model(
        name="CustomerCreate",
        fields=[Field(name="external_id", type=STRING, required=False)],
    )
    union = NamedUnion(
        name="CheckoutCreate",
        variants=[
            ModelRef(kind="model", name=external.name),
            ModelRef(kind="model", name=unrelated.name),
        ],
    )

    scope = compute_scope(_api([external, wrapper, unrelated], [union]))

    assert scope.generic == {external.name, wrapper.name, union.name}


def test_scope_includes_unions_with_a_reference_variant() -> None:
    union = NamedUnion(
        name="ExternalProductIDs",
        variants=[
            _reference("products"),
            ArrayType(kind="array", items=_reference("products")),
        ],
    )
    wrapper = Model(
        name="Wrapper",
        fields=[
            Field(
                name="products",
                type=UnionRef(kind="union_ref", name=union.name),
                required=True,
            )
        ],
    )

    scope = compute_scope(_api([wrapper], [union]))

    assert scope.generic == {union.name, wrapper.name}


def test_methods_with_a_reference_in_their_body_are_generic() -> None:
    method = Method(
        name="grant",
        operation_id="benefits:grant",
        http_method=HTTPMethod.POST,
        path="/v1/benefits/grant",
        path_params=[],
        query_params=[],
        response_type="json",
        body=ArrayType(kind="array", items=_reference("benefits")),
    )

    assert compute_scope(_api([], [])).method_is_generic(method)


@pytest.mark.parametrize(
    ("type_ref", "expected"),
    [
        (_reference("products"), 'CatalogReference<R, "products">'),
        (
            UnionType(
                kind="union",
                variants=[
                    _reference("meters"),
                    ArrayType(kind="array", items=_reference("meters")),
                ],
            ),
            'CatalogReference<R, "meters"> | CatalogReference<R, "meters">[]',
        ),
        (
            MapType(kind="map", key_type=_reference("products"), value_type=STRING),
            '{ [Key in CatalogReference<R, "products">]?: string }',
        ),
        (
            MapType(
                kind="map", key_type=_reference("custom_fields"), value_type=STRING
            ),
            "CustomFieldData<R>",
        ),
    ],
)
def test_references_take_the_configs_keys(type_ref: TypeRef, expected: str) -> None:
    assert convert_type_to_typescript(type_ref, references=True) == expected


def test_references_are_plain_strings_without_refs() -> None:
    assert convert_type_to_typescript(_reference("products")) == "string"
