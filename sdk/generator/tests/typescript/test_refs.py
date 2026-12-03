from generator.ir import (
    APIVersion,
    ArrayType,
    Field,
    MapType,
    Model,
    ModelRef,
    NamedUnion,
    NullableType,
    PrimitiveType,
    UnionType,
)
from typescript.refs import compute_scope, field_override
from typescript.types import convert_type_to_typescript

STRING = PrimitiveType(kind="primitive", type="string")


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


def _field_type(model: str, field: Field) -> str:
    override = field_override(model, field)
    assert override is not None
    return convert_type_to_typescript(override)


def test_scope_includes_models_and_unions_that_reach_a_reference() -> None:
    external = Model(
        name="CheckoutProductsExternalCreate",
        fields=[
            Field(
                name="external_products",
                type=ArrayType(kind="array", items=STRING),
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


def test_reference_fields_take_the_configs_keys() -> None:
    assert (
        _field_type(
            "SubscriptionCreateExternal",
            Field(name="external_product_id", type=STRING, required=True),
        )
        == 'RefKey<R, "products", { billing: "recurring"; deprecated: false }>'
    )
    assert (
        _field_type(
            "LicenseKeyValidate",
            Field(
                name="external_benefit_id",
                type=NullableType(kind="nullable", inner=STRING),
                required=False,
            ),
        )
        == 'RefKey<R, "benefits"> | null'
    )
    assert (
        _field_type(
            "CustomerMeterCreditsExternalIDCreate",
            Field(name="external_meter_id", type=STRING, required=True),
        )
        == 'RefKey<R, "meters">'
    )


def test_custom_field_data_is_keyed_by_the_configs_fields() -> None:
    answers = MapType(
        kind="map",
        value_type=UnionType(
            kind="union",
            variants=[STRING, PrimitiveType(kind="primitive", type="boolean")],
        ),
    )
    assert (
        _field_type(
            "OrderCreate", Field(name="custom_field_data", type=answers, required=False)
        )
        == "CustomFieldData<R>"
    )


def test_only_known_maps_are_keyed_by_a_reference() -> None:
    prices = NullableType(kind="nullable", inner=MapType(kind="map", value_type=STRING))
    assert (
        _field_type(
            "CheckoutProductsExternalCreate",
            Field(name="prices", type=prices, required=False),
        )
        == '{ [Key in RefKey<R, "products", { deprecated: false }>]?: string } | null'
    )
    assert (
        field_override(
            "CheckoutProductsCreate", Field(name="prices", type=prices, required=False)
        )
        is None
    )


def test_other_external_ids_are_left_alone() -> None:
    for name in ("external_id", "external_customer_id", "external_member_id"):
        assert (
            field_override("OrderCreate", Field(name=name, type=STRING, required=True))
            is None
        )
