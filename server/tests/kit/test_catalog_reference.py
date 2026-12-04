from typing import Annotated

from pydantic import BaseModel

from polar.kit.catalog_reference import CATALOG_REFERENCE, CatalogReference
from polar.kit.schemas import MultipleQueryFilter


class Request(BaseModel):
    external_product_id: Annotated[str, CatalogReference("products")]
    external_meter_id: MultipleQueryFilter[Annotated[str, CatalogReference("meters")]]
    custom_field_data: dict[Annotated[str, CatalogReference("custom_fields")], str]


def test_json_schema() -> None:
    properties = Request.model_json_schema()["properties"]

    assert properties["external_product_id"][CATALOG_REFERENCE] == {
        "resource": "products"
    }
    scalar, array = properties["external_meter_id"]["anyOf"]
    assert scalar[CATALOG_REFERENCE] == {"resource": "meters"}
    assert array["items"][CATALOG_REFERENCE] == {"resource": "meters"}
    assert properties["custom_field_data"]["propertyNames"] == {
        CATALOG_REFERENCE: {"resource": "custom_fields"}
    }
