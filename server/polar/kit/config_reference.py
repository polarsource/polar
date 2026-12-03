from typing import Any, Literal

from pydantic import GetJsonSchemaHandler
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema

CONFIG_REFERENCE = "x-polar-config-reference"

type ConfigResource = Literal["products", "benefits", "meters", "custom_fields"]
type ConfigFilterValue = str | bool


class ConfigReference:
    """
    Mark a string as a key of a resource declared in config as code, like a
    product's external ID or a custom field's slug.

    Adds `x-polar-config-reference` to the string's JSON schema, so the SDKs can
    type it with the keys of the user's config. `where` narrows them to entries
    with these properties in the config, like `billing="once"`.

    **Example**

        ```py
        external_meter_id: Annotated[str, ConfigReference("meters")]
        prices: dict[Annotated[str, ConfigReference("products")], list[Price]]
        ```
    """

    def __init__(self, resource: ConfigResource, **where: ConfigFilterValue) -> None:
        self.resource = resource
        self.where = where

    def __get_pydantic_json_schema__(
        self, core_schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        json_schema = handler(core_schema)
        reference: dict[str, Any] = {"resource": self.resource}
        if self.where:
            reference["where"] = self.where
        return {**json_schema, CONFIG_REFERENCE: reference}
