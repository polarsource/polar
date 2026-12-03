import dataclasses
from typing import Annotated, Any, Literal

from pydantic import (
    MISSING,
    BaseModel,
    BeforeValidator,
    Field,
    GetJsonSchemaHandler,
    StringConstraints,
)
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from polar.kit.schemas import empty_str_to_none
from polar.kit.versioning import Omissible, Version
from polar.version import V2027_01

ExternalIDColumn = Annotated[
    str | None, mapped_column(String, nullable=True, default=None)
]

ExternalID = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")]

CONFIG_REF = "x-polar-config-ref"
CONFIG_REF_KEYS = "x-polar-config-ref-keys"

type ConfigRefKind = Literal["products", "meters", "benefits", "customFields", "events"]


@dataclasses.dataclass(frozen=True)
class ConfigRef:
    """
    Tag a request value referencing an entity declared in a billing config,
    so the SDKs can type it with the keys of that config.

    With `keys=True`, the tag applies to the keys of a mapping instead.
    """

    kind: ConfigRefKind
    keys: bool = False

    def __get_pydantic_json_schema__(
        self, core_schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        json_schema: dict[str, Any] = handler(core_schema)
        json_schema[CONFIG_REF_KEYS if self.keys else CONFIG_REF] = self.kind
        return json_schema


ExternalProductID = Annotated[ExternalID, ConfigRef("products")]
ExternalBenefitID = Annotated[ExternalID, ConfigRef("benefits")]

ExternalProductReference = Annotated[str, ConfigRef("products")]
ExternalBenefitReference = Annotated[str, ConfigRef("benefits")]
ExternalMeterReference = Annotated[str, ConfigRef("meters")]
_rule = (
    "It must start with a letter or digit and contain only "
    "letters, digits, `_`, `-`, `.` and `:`."
)


class ExternalIDMixin:
    external_id: Mapped[ExternalIDColumn]


_description = (
    "An ID from your own system to reference this resource. "
    "It must be unique within the organization for this type of resource."
)
_input_description = f"{_description} {_rule}"
_example = "ext_1337"


class ExternalIDInputMixin(BaseModel):
    external_id: Annotated[
        Omissible[Annotated[ExternalID, BeforeValidator(empty_str_to_none)]],
        Version(starting_from=V2027_01),
        Field(description=_input_description, examples=[_example]),
    ] = MISSING


class ResettableExternalIDInputMixin(BaseModel):
    external_id: Annotated[
        Omissible[Annotated[ExternalID | None, BeforeValidator(empty_str_to_none)]],
        Version(starting_from=V2027_01),
        Field(description=_input_description, examples=[_example]),
    ] = MISSING


class ExternalIDOutputMixin(BaseModel):
    external_id: Annotated[
        str | None,
        Version(starting_from=V2027_01),
        Field(description=_description, examples=[_example]),
    ]
