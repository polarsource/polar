from typing import Literal

from pydantic import GetJsonSchemaHandler
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema

CATALOG_REFERENCE = "x-polar-catalog-reference"

type CatalogReferenceResource = Literal[
    "products", "benefits", "meters", "custom_fields"
]


class CatalogReference:
    """
    Mark a string as the key of a catalog resource, like a product's external ID
    or a custom field's slug.

    Adds `x-polar-catalog-reference` to the string's JSON schema, so the SDKs can
    type it with the keys of the user's config.

    **Example**

        ```py
        external_meter_id: Annotated[str, CatalogReference("meters")]
        prices: dict[Annotated[str, CatalogReference("products")], list[Price]]
        ```
    """

    def __init__(self, resource: CatalogReferenceResource) -> None:
        self.resource = resource

    def __get_pydantic_json_schema__(
        self, core_schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        json_schema = handler(core_schema)
        return {**json_schema, CATALOG_REFERENCE: {"resource": self.resource}}
