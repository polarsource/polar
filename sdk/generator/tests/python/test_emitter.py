import ast
import pathlib

import openapi_pydantic as op
import pytest

from generator.emitter import load_redis_scripts
from generator.ir import (
    APIIR,
    APIVersion,
    Enum,
    EnumRef,
    EnumValue,
    Field,
    LiteralType,
    Model,
    ModelRef,
    NamedUnion,
    PrimitiveType,
    UnionDiscriminator,
    UnionType,
    generate_ir,
)
from python.emitter import PythonEmitter


def test_emit_input_model_with_fields_and_additional_properties(
    tmp_path: pathlib.Path,
) -> None:
    model = Model(
        name="EventMetadataInput",
        fields=[
            Field(
                name="_cost",
                type=ModelRef(kind="model", name="CostMetadataInput"),
                required=False,
            )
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
    api = APIVersion(
        version="2026-04",
        servers=[],
        services=[],
        input_models=[model],
        output_models=[],
        webhooks=[],
        enums=[],
        input_unions=[],
        output_unions=[],
    )

    PythonEmitter(APIIR(versions=[api]), "2026-10").emit(tmp_path)

    for module in ("__init__", "events", "meter", "errors"):
        assert (tmp_path / "src" / "polar" / "metering" / f"{module}.py").is_file()
    assert (tmp_path / "src" / "polar" / "metering" / "queue" / "memory.py").is_file()
    assert not (tmp_path / "src" / "polar" / "metering" / "alias.py").exists()
    assert (tmp_path / "tests" / "conftest.py").is_file()
    assert not (tmp_path / "tests" / "metering" / "test_metering.py").exists()
    for module in ("test_memory", "test_redis"):
        assert (tmp_path / "tests" / "metering" / "queue" / f"{module}.py").is_file()
    client_tests = (tmp_path / "tests" / "test_base.py").read_text()
    assert "from polar.v2026_04 import Polar, PolarAsync" in client_tests
    assert "from polar.v2026_10 import" not in client_tests
    assert (tmp_path / "src" / "polar" / "outpost" / "reducer.py").is_file()
    assert (tmp_path / "src" / "polar" / "outpost" / "client.py").is_file()
    scripts = load_redis_scripts()
    for group, name, module in (
        ("common", "backoff", "_redis.py"),
        ("queue", "queue_backlog", "metering/queue/redis.py"),
        ("outpost", "write_bucket", "outpost/client.py"),
    ):
        assert scripts[group][name] in (tmp_path / "src" / "polar" / module).read_text()
    for module in ("client", "event", "reducer"):
        assert (tmp_path / "tests" / "outpost" / f"test_{module}.py").is_file()

    inputs = (tmp_path / "src" / "polar" / "v2026_04" / "inputs.py").read_text()
    assert "import typing_extensions" in inputs
    assert (
        "class EventMetadataInput(typing_extensions.TypedDict, "
        "extra_items=str | int | float | bool):"
    ) in inputs


def test_emit_output_model_with_fields_and_additional_properties(
    tmp_path: pathlib.Path,
) -> None:
    model = Model(
        name="EventMetadataOutput",
        fields=[
            Field(
                name="_cost",
                type=ModelRef(kind="model", name="CostMetadataOutput"),
                required=False,
            )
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
    api = APIVersion(
        version="2026-04",
        servers=[],
        services=[],
        input_models=[],
        output_models=[model],
        webhooks=[],
        enums=[],
        input_unions=[],
        output_unions=[],
    )

    PythonEmitter(APIIR(versions=[api]), "2026-10").emit(tmp_path)

    outputs = (tmp_path / "src" / "polar" / "v2026_04" / "outputs.py").read_text()
    assert "import typing_extensions" in outputs
    assert "from polar.base import _register_extra_items_typed_dict" in outputs
    assert (
        "class EventMetadataOutput(\n"
        "    typing_extensions.TypedDict,\n"
        "    extra_items=str | int | float | bool,\n"
        "):"
    ) in outputs
    assert "_cost: typing.NotRequired[CostMetadataOutput]" in outputs
    assert (
        "_register_extra_items_typed_dict(\n"
        "    EventMetadataOutput,\n"
        "    str | int | float | bool,\n"
        ")"
    ) in outputs


@pytest.mark.parametrize("inline", [False, True])
def test_emit_open_string_enums_for_responses(
    tmp_path: pathlib.Path, inline: bool
) -> None:
    status = EnumRef(kind="enum", name="OrderStatus")
    variants = [ModelRef(kind="model", name="Order")]
    discriminator = UnionDiscriminator(property_name="kind", mapping={})
    model = Model(
        name="Order",
        fields=[
            Field(name="status", type=status, required=True),
            Field(
                name="kind",
                type=EnumRef(kind="enum", name="OrderKind"),
                required=True,
            ),
            Field(
                name="type",
                type=LiteralType(kind="literal", value="order"),
                required=True,
            ),
        ],
    )
    api = APIVersion(
        version="2026-04",
        servers=[],
        services=[],
        input_models=[model],
        output_models=[
            model,
            *(
                [
                    Model(
                        name="Envelope",
                        fields=[
                            Field(
                                name="event",
                                type=UnionType(
                                    kind="union",
                                    variants=variants,
                                    discriminator=discriminator,
                                ),
                                required=True,
                            )
                        ],
                    )
                ]
                if inline
                else []
            ),
        ],
        webhooks=[],
        enums=[
            Enum(
                name="OrderStatus",
                type="string",
                values=[EnumValue(name="PAID", value="paid")],
            ),
            Enum(
                name="OrderKind",
                type="string",
                values=[EnumValue(name="ORDER", value="order")],
            ),
        ],
        input_unions=[],
        output_unions=[]
        if inline
        else [
            NamedUnion(
                name="OrderEvent",
                variants=variants,
                discriminator=discriminator,
            ),
        ],
    )

    PythonEmitter(APIIR(versions=[api]), "1.1.0").emit(tmp_path)

    version = tmp_path / "src" / "polar" / "v2026_04"
    literals = (version / "literals.py").read_text()
    assert (
        "OrderStatus: typing.TypeAlias = typing.Annotated[typing.Literal[" in literals
    )
    assert "OrderKind: typing.TypeAlias = typing.Literal[" in literals
    assert ", _OPEN_ENUM]" in literals
    assert "status: OrderStatus" in (version / "inputs.py").read_text()
    outputs = (version / "outputs.py").read_text()
    assert "status: OrderStatus" in outputs
    assert "kind: OrderKind" in outputs
    assert "type: typing.Literal['order']" in outputs
    assert (
        "typing.Annotated[Order, _Discriminator('kind', (('Order', Order),))]"
        in outputs
    )


def test_emit_discriminators_for_models_and_webhooks(tmp_path: pathlib.Path) -> None:
    models = [
        Model(
            name=name,
            fields=[
                Field(
                    name="type",
                    type=LiteralType(kind="literal", value=tag),
                    required=True,
                )
            ],
        )
        for name, tag in [("Created", "object.created"), ("Deleted", "object.deleted")]
    ]
    variants = [ModelRef(kind="model", name=model.name) for model in models]
    discriminator = UnionDiscriminator(
        property_name="type",
        mapping={"object.created": "Created", "object.deleted": "Deleted"},
    )
    envelope = Model(
        name="Envelope",
        fields=[
            Field(
                name="event",
                type=UnionType(
                    kind="union", variants=variants, discriminator=discriminator
                ),
                required=True,
            )
        ],
    )
    union = NamedUnion(name="Event", variants=variants, discriminator=discriminator)
    api = APIVersion(
        version="2027-01",
        servers=[],
        services=[],
        enums=[],
        input_models=[*models, envelope],
        output_models=[*models, envelope],
        input_unions=[union],
        output_unions=[union],
        webhooks=models,
    )
    PythonEmitter(APIIR(versions=[api]), "1.2.0").emit(tmp_path)
    annotation = "typing.Annotated[Created | Deleted, _Discriminator('type', (('object.created', Created),('object.deleted', Deleted),))]"
    for module in ("inputs", "outputs"):
        source = (tmp_path / "src" / "polar" / "v2027_01" / f"{module}.py").read_text()
        assert f"Event: typing.TypeAlias = {annotation}" in source
        assert f"event: {annotation}" in source
    source = (tmp_path / "src" / "polar" / "v2027_01" / "webhooks.py").read_text()
    assert f"WebhookPayload: typing.TypeAlias = {annotation}" in source


def test_internal_sdk_owns_its_import_namespace(
    tmp_path: pathlib.Path, code_samples_spec: op.OpenAPI
) -> None:
    PythonEmitter(generate_ir(code_samples_spec), "1.4.0", internal=True).emit(tmp_path)

    package = tmp_path / "src" / "polar_sdk"
    assert (package / "py.typed").is_file()
    assert not (tmp_path / "src" / "polar").exists()
    for path in package.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] != "polar", path
            elif isinstance(node, ast.Import):
                assert all(
                    alias.name.split(".")[0] != "polar" for alias in node.names
                ), path
