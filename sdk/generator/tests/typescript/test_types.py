import openapi_pydantic as op

from generator.ir import (
    ArrayType,
    Field,
    MapType,
    Model,
    ModelRef,
    PrimitiveType,
    UnionType,
    generate_ir,
)
from typescript.types import (
    collect_resources_generics,
    convert_additional_properties_to_typescript,
    convert_type_to_typescript,
    uses_resources,
)


def test_convert_type_to_typescript_deduplicates_union_members() -> None:
    type_ref = UnionType(
        kind="union",
        variants=[
            PrimitiveType(kind="primitive", type="integer"),
            PrimitiveType(kind="primitive", type="number"),
        ],
    )

    assert convert_type_to_typescript(type_ref) == "number"


def test_convert_additional_properties_to_typescript_includes_field_types() -> None:
    model = Model(
        name="EventMetadataInput",
        fields=[
            Field(
                name="_cost",
                type=ModelRef(kind="model", name="CostMetadataInput"),
                required=False,
            ),
            Field(
                name="_llm",
                type=ModelRef(kind="model", name="LLMMetadata"),
                required=False,
            ),
        ],
        additional_properties=UnionType(
            kind="union",
            variants=[
                PrimitiveType(kind="primitive", type="string"),
                PrimitiveType(kind="primitive", type="integer"),
                PrimitiveType(kind="primitive", type="number"),
                PrimitiveType(kind="primitive", type="boolean"),
            ],
        ),
    )

    assert convert_additional_properties_to_typescript(model) == (
        "string | number | boolean | CostMetadataInput | LLMMetadata | undefined"
    )


def test_convert_type_to_typescript_types_config_refs_with_resources() -> None:
    product_key = PrimitiveType(kind="primitive", type="string", config_ref="products")

    assert (
        convert_type_to_typescript(ArrayType(kind="array", items=product_key))
        == "ProductKey<R>[]"
    )
    assert (
        convert_type_to_typescript(
            MapType(
                kind="map",
                value_type=PrimitiveType(kind="primitive", type="integer"),
                key_config_ref="products",
            )
        )
        == "Partial<Record<ProductKey<R>, number>>"
    )
    assert (
        convert_type_to_typescript(
            ModelRef(kind="model", name="CheckoutCreate"), generics={"CheckoutCreate"}
        )
        == "CheckoutCreate<R>"
    )


def test_resources_generics_follow_references(config_refs_spec: op.OpenAPI) -> None:
    api = generate_ir(config_refs_spec).versions[0]

    generics = collect_resources_generics(api)

    assert generics == {"CheckoutCreate", "CheckoutExternalCreate"}
    services = {service.name: service for service in api.services}
    assert uses_resources(services["Checkouts"], generics)
    assert not uses_resources(services["Health"], generics)
    methods = {method.name: method for method in services["Checkouts"].methods}
    assert uses_resources(methods["list"], generics)
    assert uses_resources(methods["create"], generics)
