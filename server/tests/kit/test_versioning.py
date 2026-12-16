import dataclasses
from typing import Annotated, Any, Literal, NotRequired, TypedDict

import pytest
from fastapi import Depends, FastAPI, Query, Request
from fastapi.openapi.utils import get_openapi
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from pydantic import (
    MISSING,
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    PlainSerializer,
    Tag,
    TypeAdapter,
    ValidationError,
    computed_field,
)
from pytest_mock import MockerFixture
from starlette.responses import JSONResponse

import polar.openapi
from polar.kit.pagination import PaginationParamsQuery
from polar.kit.schemas import Schema
from polar.kit.versioning import (
    APIVersion,
    DescriptionSuffix,
    IntegerUpTo,
    MutuallyExclusive,
    Omissible,
    QuerySchema,
    RequiredUpTo,
    Version,
    VersionedJsonSchema,
    add_versioned_routers,
    api_version_context,
    prune_version_omitted_schemas,
    routes_for_version,
    version,
)
from polar.openapi import APITag
from polar.routing import APIRouter

CURRENT_VERSION = APIVersion(2026, 4)
NEXT_VERSION = APIVersion(2026, 10)


class VersionedQueryFilters(QuerySchema):
    query: str | None = None
    external_id: Annotated[list[int] | None, Version(starting_from=NEXT_VERSION)] = None


class OtherQueryFilters(QuerySchema):
    enabled: bool = False


@pytest.fixture
def query_client() -> TestClient:
    app = FastAPI()
    router = APIRouter(tags=[APITag.public])

    @router.get("/filters")
    async def filters(
        filters: Annotated[VersionedQueryFilters, Query()],
        other: Annotated[OtherQueryFilters, Query()],
        pagination: PaginationParamsQuery,
    ) -> dict[str, Any]:
        return {
            "external_id": filters.external_id,
            "query": filters.query,
            "enabled": other.enabled,
            "page": pagination.page,
        }

    add_versioned_routers(
        app, router, [], [CURRENT_VERSION, NEXT_VERSION], CURRENT_VERSION
    )
    return TestClient(app)


class TestVersionedQueryModels:
    @pytest.mark.parametrize("api_version", [CURRENT_VERSION, NEXT_VERSION])
    def test_composable_filters(
        self, query_client: TestClient, api_version: APIVersion
    ) -> None:
        response = query_client.get(
            "/filters?external_id=1&external_id=2&query=test&enabled=true&page=2",
            headers={"Polar-Version": str(api_version)},
        )
        assert response.status_code == 200
        assert response.json() == {
            "external_id": [1, 2] if api_version == NEXT_VERSION else None,
            "query": "test",
            "enabled": True,
            "page": 2,
        }

    @pytest.mark.parametrize("api_version", [CURRENT_VERSION, NEXT_VERSION])
    def test_invalid_versioned_filter(
        self, query_client: TestClient, api_version: APIVersion
    ) -> None:
        response = query_client.get(
            "/filters?external_id=invalid",
            headers={"Polar-Version": str(api_version)},
        )
        assert response.status_code == (422 if api_version == NEXT_VERSION else 200)
        if api_version == NEXT_VERSION:
            assert response.json()["detail"][0]["loc"] == ["query", "external_id", 0]
        else:
            assert response.json()["external_id"] is None

    @pytest.mark.parametrize("api_version", [CURRENT_VERSION, NEXT_VERSION])
    def test_openapi_parameters(
        self, query_client: TestClient, api_version: APIVersion
    ) -> None:
        response = query_client.get(f"/{api_version}/openapi.json")
        assert response.status_code == 200
        parameters = response.json()["paths"]["/filters"]["get"]["parameters"]
        names = {parameter["name"] for parameter in parameters}
        assert names == (
            {"query", "enabled", "page", "limit", "external_id"}
            if api_version == NEXT_VERSION
            else {"query", "enabled", "page", "limit"}
        )


class TestOpenAPIEndpoint:
    @pytest.mark.parametrize("api_version", [CURRENT_VERSION, NEXT_VERSION])
    def test_serves_encoded_schema(
        self, query_client: TestClient, mocker: MockerFixture, api_version: APIVersion
    ) -> None:
        get_openapi_spy = mocker.spy(polar.openapi, "get_openapi")

        response = query_client.get(f"/{api_version}/openapi.json")

        assert response.status_code == 200
        assert response.headers["content-type"] == "application/json"
        assert response.content == JSONResponse(get_openapi_spy.spy_return).body

    def test_default_schema_builder_warms_cache(self, mocker: MockerFixture) -> None:
        get_openapi_spy = mocker.spy(polar.openapi, "get_openapi")
        app = FastAPI(openapi_url=None)
        router = APIRouter(tags=[APITag.public])

        @router.get("/items")
        async def items(limit: int) -> list[int]:
            return list(range(limit))

        build_default_schema = add_versioned_routers(
            app, router, [], [CURRENT_VERSION, NEXT_VERSION], CURRENT_VERSION
        )

        schema = build_default_schema()
        client = TestClient(app)

        assert client.get("/openapi.json").content == schema
        assert client.get(f"/{CURRENT_VERSION}/openapi.json").content == schema
        get_openapi_spy.assert_called_once()
        assert get_openapi_spy.call_args.kwargs["version"] == CURRENT_VERSION


class VersionedProduct(BaseModel):
    name: str
    shared_field: Annotated[
        str, Version(starting_from=CURRENT_VERSION, up_to=NEXT_VERSION)
    ]
    current_field: Annotated[str, Version(up_to=CURRENT_VERSION)]
    next_field: Annotated[
        str,
        Version(starting_from=NEXT_VERSION),
        Field(description="Only available in the next API version."),
    ]


class VersionedSubscription(BaseModel):
    product: VersionedProduct


class NextOnlyDiscount(BaseModel):
    code: str


class VersionedOrder(BaseModel):
    discount: Annotated[NextOnlyDiscount | None, Version(starting_from=NEXT_VERSION)]


class Opaque:
    pass


class OutputOnlyCoupon(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    value: Annotated[Opaque, PlainSerializer(lambda _: "opaque", return_type=str)]


class LegacyOrder(BaseModel):
    coupon: Annotated[OutputOnlyCoupon | None, Version(up_to=CURRENT_VERSION)]


class CurrentOnlyPrice(BaseModel):
    kind: Literal["current"] = "current"


class SharedPrice(BaseModel):
    kind: Literal["shared"] = "shared"


VersionedPrice = Annotated[
    Annotated[CurrentOnlyPrice, Tag("current"), Version(up_to=CURRENT_VERSION)]
    | Annotated[SharedPrice, Tag("shared")],
    Discriminator(lambda v: v["kind"] if isinstance(v, dict) else v.kind),
]


class VersionedCatalog(BaseModel):
    prices: list[VersionedPrice]


def test_api_version_is_ordered_hashable_and_immutable() -> None:
    current = APIVersion(2026, 4)
    next = APIVersion(2026, 10)

    assert current < next
    assert len({current, APIVersion(2026, 4)}) == 1
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(current, "month", 7)


def test_version_decorator_only_adds_metadata() -> None:
    api_version = APIVersion(2026, 10)

    def endpoint(value: int) -> int:
        return value + 1

    decorated_endpoint = version(starting_from=api_version)(endpoint)

    assert decorated_endpoint is endpoint
    version_range = getattr(decorated_endpoint, "_api_version_range")
    assert version_range.starting_from == api_version
    assert version_range.up_to is None
    assert decorated_endpoint(1) == 2


def test_versioned_fields_are_serialized_for_requested_version() -> None:
    subscription = VersionedSubscription(
        product=VersionedProduct(
            name="Pro",
            shared_field="shared",
            current_field="current",
            next_field="next",
        )
    )

    with api_version_context(CURRENT_VERSION):
        assert subscription.model_dump() == {
            "product": {
                "name": "Pro",
                "shared_field": "shared",
                "current_field": "current",
            }
        }

    with api_version_context(NEXT_VERSION):
        assert subscription.model_dump() == {
            "product": {
                "name": "Pro",
                "shared_field": "shared",
                "next_field": "next",
            }
        }


def test_versioned_fields_are_included_in_versioned_openapi_schema() -> None:
    with api_version_context(CURRENT_VERSION):
        current_schema = VersionedSubscription.model_json_schema(mode="serialization")
    current_product = current_schema["$defs"]["VersionedProduct"]
    assert set(current_product["properties"]) == {
        "name",
        "shared_field",
        "current_field",
    }
    assert set(current_product["required"]) == {"name", "shared_field", "current_field"}

    with api_version_context(NEXT_VERSION):
        next_schema = VersionedSubscription.model_json_schema(mode="serialization")
    next_product = next_schema["$defs"]["VersionedProduct"]
    assert set(next_product["properties"]) == {"name", "shared_field", "next_field"}
    assert (
        next_product["properties"]["next_field"]["description"]
        == "Only available in the next API version."
    )
    assert set(next_product["required"]) == {"name", "shared_field", "next_field"}


@pytest.mark.parametrize("api_version", [CURRENT_VERSION, NEXT_VERSION])
def test_versioned_field_required_in_response(api_version: APIVersion) -> None:
    class Settings(TypedDict):
        name: str
        period: Annotated[
            NotRequired[int],
            Version(starting_from=NEXT_VERSION, required_in_response=True),
        ]

    class Model(BaseModel):
        settings: Settings

    with api_version_context(api_version):
        validation = Model.model_json_schema(mode="validation")["$defs"]["Settings"]
        serialization = Model.model_json_schema(mode="serialization")["$defs"][
            "Settings"
        ]

    assert validation["required"] == ["name"]
    if api_version == NEXT_VERSION:
        assert "period" in validation["properties"]
        assert serialization["required"] == ["name", "period"]
    else:
        assert "period" not in validation["properties"]
        assert serialization == validation


@pytest.mark.parametrize("api_version", [CURRENT_VERSION, NEXT_VERSION])
def test_versioned_computed_fields_are_required(api_version: APIVersion) -> None:
    next_version = Version(starting_from=NEXT_VERSION)

    class Model(BaseModel):
        @computed_field(exclude_if=next_version.exclude_if)
        def versioned(self) -> Annotated[int, next_version]:
            return 1

        @computed_field(exclude_if=lambda value: value is None)
        def conditional(self) -> int | None:
            return None

    with api_version_context(api_version):
        schema = Model.model_json_schema(mode="serialization")
        data = Model().model_dump()

    assert "conditional" in schema["properties"]
    assert "conditional" not in schema.get("required", [])
    assert "conditional" not in data
    if api_version == NEXT_VERSION:
        assert "versioned" in schema["properties"]
        assert schema["required"] == ["versioned"]
        assert data == {"versioned": 1}
    else:
        assert "versioned" not in schema["properties"]
        assert "versioned" not in schema.get("required", [])
        assert data == {}


@pytest.mark.parametrize(
    ("api_version", "included"), [(CURRENT_VERSION, False), (NEXT_VERSION, True)]
)
def test_prune_version_omitted_schemas(api_version: APIVersion, included: bool) -> None:
    app = FastAPI()

    @app.get("/order")
    def get_order() -> VersionedOrder:
        return VersionedOrder(discount=None)

    with api_version_context(api_version):
        schema = get_openapi(title="Test", version="1", routes=app.routes)
    schema = prune_version_omitted_schemas(schema, api_version)

    assert ("NextOnlyDiscount" in schema["components"]["schemas"]) is included


@pytest.mark.parametrize(
    ("api_version", "included"), [(CURRENT_VERSION, True), (NEXT_VERSION, False)]
)
def test_prune_version_omitted_output_only_schemas(
    api_version: APIVersion, included: bool
) -> None:
    app = FastAPI()

    @app.get("/order")
    def get_order() -> LegacyOrder:
        return LegacyOrder(coupon=None)

    with api_version_context(api_version):
        schema = get_openapi(title="Test", version="1", routes=app.routes)
    schema = prune_version_omitted_schemas(schema, api_version)

    assert ("OutputOnlyCoupon" in schema["components"]["schemas"]) is included


@pytest.mark.parametrize(
    ("api_version", "included"), [(CURRENT_VERSION, True), (NEXT_VERSION, False)]
)
def test_prune_version_omitted_union_members(
    api_version: APIVersion, included: bool
) -> None:
    app = FastAPI()

    @app.get("/catalog")
    def get_catalog() -> VersionedCatalog:
        return VersionedCatalog(prices=[SharedPrice()])

    with api_version_context(api_version):
        schema = get_openapi(title="Test", version="1", routes=app.routes)
    schema = prune_version_omitted_schemas(schema, api_version)

    schemas: dict[str, Any] = schema["components"]["schemas"]
    assert ("CurrentOnlyPrice" in schemas) is included
    assert "SharedPrice" in schemas
    members = schemas["VersionedCatalog"]["properties"]["prices"]["items"]["oneOf"]
    assert len(members) == (2 if included else 1)


def test_versioned_routes() -> None:
    current_version = APIVersion(2026, 4)
    next_version = APIVersion(2026, 10)
    router = APIRouter(tags=["items", APITag.public])

    def dependency() -> str:
        return "original"

    @router.get("/items")
    async def get_items(
        value: Annotated[str, Depends(dependency)],
    ) -> dict[str, str]:
        return {"endpoint": "current", "dependency": value}

    @router.get("/items", name="get_items")
    @version(starting_from=next_version)
    async def get_items_v2026_10(
        value: Annotated[str, Depends(dependency)],
    ) -> dict[str, str]:
        return {"endpoint": "next", "dependency": value}

    @router.get("/next-only")
    @version(starting_from=next_version)
    async def next_only_endpoint() -> str:
        return "next-only"

    @router.get("/version-state")
    async def version_state(request: Request) -> dict[str, bool]:
        return {"api_version_set": request.scope["state"]["api_version_set"]}

    app = FastAPI(openapi_url=None)
    add_versioned_routers(
        app, router, [], [current_version, next_version], current_version
    )
    app.dependency_overrides[dependency] = lambda: "overridden"
    client = TestClient(app)

    response = client.get("/items")
    assert response.json() == {"endpoint": "current", "dependency": "overridden"}
    assert response.headers["Polar-Version"] == "2026-04"

    response = client.get("/items", headers={"Polar-Version": "2026-10"})
    assert response.json() == {"endpoint": "next", "dependency": "overridden"}
    assert response.headers["Polar-Version"] == "2026-10"

    assert client.get("/version-state").json() == {"api_version_set": False}
    assert client.get(
        "/version-state", headers={"Polar-Version": "2026-04"}
    ).json() == {"api_version_set": True}

    assert client.get("/next-only").status_code == 404
    assert (
        client.get("/next-only", headers={"Polar-Version": "2026-10"}).status_code
        == 200
    )

    for api_version in (current_version, next_version):
        schema = get_openapi(
            title="Test",
            version=str(api_version),
            routes=routes_for_version(iter_route_contexts(app.routes), api_version),
        )
        operation = schema["paths"]["/items"]["get"]
        assert operation["operationId"] == "items:get_items"


def test_rejects_overlapping_versioned_routes() -> None:
    next_version = APIVersion(2026, 10)
    router = APIRouter()

    @router.get("/items")
    @version(starting_from=next_version)
    async def first_endpoint() -> str:
        return "first"

    @router.get("/items")
    @version(up_to=next_version)
    async def second_endpoint() -> str:
        return "second"

    with pytest.raises(ValueError, match="Multiple routes match API version 2026-10"):
        add_versioned_routers(
            FastAPI(openapi_url=None),
            router,
            [],
            [next_version],
            next_version,
        )


@pytest.mark.parametrize(
    ("api_version", "expected"),
    [
        (APIVersion(2026, 1), {"type": "string"}),
        (CURRENT_VERSION, {"anyOf": [{"type": "string"}, {"type": "null"}]}),
        (NEXT_VERSION, {"type": "string"}),
    ],
)
def test_versioned_json_schema(
    api_version: APIVersion, expected: dict[str, Any]
) -> None:
    class Resource(BaseModel):
        value: Annotated[
            str,
            VersionedJsonSchema(
                lambda schema: {"anyOf": [schema, {"type": "null"}]},
                starting_from=CURRENT_VERSION,
                up_to=CURRENT_VERSION,
            ),
        ]

    with api_version_context(api_version):
        schema = Resource.model_json_schema(mode="serialization")
        assert schema["required"] == ["value"]
        assert schema["properties"]["value"] == {**expected, "title": "Value"}
        assert Resource(value="present").model_dump() == {"value": "present"}


@pytest.mark.parametrize(
    ("api_version", "required"),
    [
        (APIVersion(2026, 1), ["name", "value"]),
        (CURRENT_VERSION, ["name", "value"]),
        (NEXT_VERSION, ["name"]),
    ],
)
def test_required_up_to(api_version: APIVersion, required: list[str]) -> None:
    class Resource(Schema):
        name: str
        value: Annotated[Omissible[str], RequiredUpTo(up_to=CURRENT_VERSION)] = MISSING

    with api_version_context(api_version):
        schema = Resource.model_json_schema()
        assert schema["required"] == required
        assert Resource(name="present").value is MISSING


class Credits(BaseModel):
    units: Annotated[float, IntegerUpTo(up_to=CURRENT_VERSION)]


@pytest.mark.parametrize(
    ("api_version", "fractional", "whole", "schema_type"),
    [
        (APIVersion(2026, 1), 1499, 2000, "integer"),
        (CURRENT_VERSION, 1499, 2000, "integer"),
        (NEXT_VERSION, 1499.5, 2000, "number"),
    ],
)
def test_integer_up_to(
    api_version: APIVersion, fractional: float, whole: int, schema_type: str
) -> None:
    with api_version_context(api_version):
        fractional_json = Credits(units=1499.5).model_dump(mode="json")["units"]
        whole_json = Credits(units=2000.0).model_dump(mode="json")["units"]
        schema = Credits.model_json_schema(mode="serialization")

    assert (fractional_json, type(fractional_json)) == (fractional, type(fractional))
    assert (whole_json, type(whole_json)) == (whole, int)
    assert schema["properties"]["units"]["type"] == schema_type


def test_integer_up_to_keeps_the_value_without_a_version() -> None:
    assert Credits(units=1499.5).model_dump(mode="json") == {"units": 1499.5}


class CustomerReference(BaseModel):
    customer_id: Annotated[
        str | None,
        DescriptionSuffix(
            "Can't be combined with `external_customer_id`.",
            starting_from=NEXT_VERSION,
        ),
    ] = Field(None, description="The customer.")
    external_customer_id: str | None = None


CustomerReferenceInput = TypeAdapter(
    Annotated[
        CustomerReference,
        MutuallyExclusive(
            ("customer_id",), ("external_customer_id",), starting_from=NEXT_VERSION
        ),
    ]
)


@pytest.mark.parametrize(
    ("api_version", "description"),
    [
        (CURRENT_VERSION, "The customer."),
        (NEXT_VERSION, "The customer. Can't be combined with `external_customer_id`."),
    ],
)
def test_description_suffix(api_version: APIVersion, description: str) -> None:
    with api_version_context(api_version):
        schema = CustomerReference.model_json_schema()
    assert schema["properties"]["customer_id"]["description"] == description


@pytest.mark.parametrize(
    ("api_version", "data", "valid"),
    [
        (CURRENT_VERSION, {"customer_id": "a", "external_customer_id": "b"}, True),
        (NEXT_VERSION, {"customer_id": "a", "external_customer_id": None}, True),
        (NEXT_VERSION, {"customer_id": "a", "external_customer_id": "b"}, False),
    ],
)
def test_mutually_exclusive(
    api_version: APIVersion, data: dict[str, Any], valid: bool
) -> None:
    with api_version_context(api_version):
        if valid:
            CustomerReferenceInput.validate_python(data)
        else:
            with pytest.raises(
                ValidationError,
                match="customer_id and external_customer_id can't be set together",
            ):
                CustomerReferenceInput.validate_python(data)
