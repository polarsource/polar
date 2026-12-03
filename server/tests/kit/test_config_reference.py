from typing import Annotated

from pydantic import BaseModel

from polar.kit.config_reference import CONFIG_REFERENCE, ConfigReference
from polar.kit.schemas import MultipleQueryFilter


class Request(BaseModel):
    external_product_id: Annotated[
        str, ConfigReference("products", billing="once", deprecated=False)
    ]
    external_meter_id: MultipleQueryFilter[Annotated[str, ConfigReference("meters")]]
    custom_field_data: dict[Annotated[str, ConfigReference("custom_fields")], str]


def test_json_schema() -> None:
    properties = Request.model_json_schema()["properties"]

    assert properties["external_product_id"][CONFIG_REFERENCE] == {
        "resource": "products",
        "where": {"billing": "once", "deprecated": False},
    }
    scalar, array = properties["external_meter_id"]["anyOf"]
    assert scalar[CONFIG_REFERENCE] == {"resource": "meters"}
    assert array["items"][CONFIG_REFERENCE] == {"resource": "meters"}
    assert properties["custom_field_data"]["propertyNames"] == {
        CONFIG_REFERENCE: {"resource": "custom_fields"}
    }
