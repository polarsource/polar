from typing import Annotated, Any, Literal

from pydantic import (
    MISSING,
    UUID4,
    AfterValidator,
    BeforeValidator,
    Discriminator,
    Field,
    StringConstraints,
    TypeAdapter,
)

from polar.kit.metadata import (
    MetadataInputMixin,
    MetadataOutputMixin,
)
from polar.kit.schemas import (
    ClassName,
    IDSchema,
    MergeJSONSchema,
    MultipleQueryFilter,
    Schema,
    SetSchemaReference,
    TimestampedSchema,
)
from polar.kit.versioning import Omissible, QuerySchema, Version
from polar.models.catalog import CatalogStatus
from polar.models.custom_field import (
    CustomFieldCheckboxProperties,
    CustomFieldDateProperties,
    CustomFieldNumberProperties,
    CustomFieldSelectProperties,
    CustomFieldTextProperties,
    CustomFieldType,
)
from polar.organization.schemas import OrganizationID
from polar.version import V2027_01

Slug = Annotated[
    str,
    StringConstraints(to_lower=True, min_length=1, pattern=r"^[a-z0-9-_]+$"),
    Field(
        description=(
            "Identifier of the custom field. "
            "It'll be used as key when storing the value. "
            "Must be unique across the organization."
            "It can only contain ASCII letters, numbers and hyphens."
        ),
        min_length=1,
    ),
]
Name = Annotated[str, Field(description="Name of the custom field.", min_length=1)]


def _drop_unset_properties(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: item for key, item in value.items() if item not in (None, "")}
    return value


def _validate_length_bounds(
    value: CustomFieldTextProperties,
) -> CustomFieldTextProperties:
    min_length = value.get("min_length")
    max_length = value.get("max_length")
    if min_length is not None and max_length is not None and min_length > max_length:
        raise ValueError(
            "The maximum length must be greater than or equal to the minimum length."
        )
    return value


StripUnsetProperties = BeforeValidator(_drop_unset_properties)
TextPropertiesInput = Annotated[
    CustomFieldTextProperties,
    StripUnsetProperties,
    AfterValidator(_validate_length_bounds),
]
NumberPropertiesInput = Annotated[CustomFieldNumberProperties, StripUnsetProperties]
DatePropertiesInput = Annotated[CustomFieldDateProperties, StripUnsetProperties]
CheckboxPropertiesInput = Annotated[CustomFieldCheckboxProperties, StripUnsetProperties]
SelectPropertiesInput = Annotated[CustomFieldSelectProperties, StripUnsetProperties]


class CustomFieldCreateBase(MetadataInputMixin, Schema):
    """Schema to create a new custom field."""

    type: CustomFieldType = Field(description="Data type of the custom field.")
    slug: Slug
    name: Name
    organization_id: OrganizationID | None = Field(
        default=None,
        description=(
            "The ID of the organization owning the custom field. "
            "**Required unless you use an organization token.**"
        ),
    )


class CustomFieldCreateText(CustomFieldCreateBase):
    """Schema to create a custom field of type text."""

    type: Literal[CustomFieldType.text]
    properties: TextPropertiesInput


class CustomFieldCreateNumber(CustomFieldCreateBase):
    """Schema to create a custom field of type number."""

    type: Literal[CustomFieldType.number]
    properties: NumberPropertiesInput


class CustomFieldCreateDate(CustomFieldCreateBase):
    """Schema to create a custom field of type date."""

    type: Literal[CustomFieldType.date]
    properties: DatePropertiesInput


class CustomFieldCreateCheckbox(CustomFieldCreateBase):
    """Schema to create a custom field of type checkbox."""

    type: Literal[CustomFieldType.checkbox]
    properties: CheckboxPropertiesInput


class CustomFieldCreateSelect(CustomFieldCreateBase):
    """Schema to create a custom field of type select."""

    type: Literal[CustomFieldType.select]
    properties: SelectPropertiesInput


CustomFieldCreate = Annotated[
    CustomFieldCreateText
    | CustomFieldCreateNumber
    | CustomFieldCreateDate
    | CustomFieldCreateCheckbox
    | CustomFieldCreateSelect,
    Discriminator("type"),
    SetSchemaReference("CustomFieldCreate"),
]


class CustomFieldUpdateBase(MetadataInputMixin, Schema):
    """Schema to update an existing custom field."""

    name: Omissible[Name] = MISSING
    slug: Omissible[Slug] = MISSING


class CustomFieldUpdateText(CustomFieldUpdateBase):
    """Schema to update a custom field of type text."""

    type: Literal[CustomFieldType.text]
    properties: Omissible[TextPropertiesInput] = MISSING


class CustomFieldUpdateNumber(CustomFieldUpdateBase):
    """Schema to update a custom field of type number."""

    type: Literal[CustomFieldType.number]
    properties: Omissible[NumberPropertiesInput] = MISSING


class CustomFieldUpdateDate(CustomFieldUpdateBase):
    """Schema to update a custom field of type date."""

    type: Literal[CustomFieldType.date]
    properties: Omissible[DatePropertiesInput] = MISSING


class CustomFieldUpdateCheckbox(CustomFieldUpdateBase):
    """Schema to update a custom field of type checkbox."""

    type: Literal[CustomFieldType.checkbox]
    properties: Omissible[CheckboxPropertiesInput] = MISSING


class CustomFieldUpdateSelect(CustomFieldUpdateBase):
    """Schema to update a custom field of type select."""

    type: Literal[CustomFieldType.select]
    properties: Omissible[SelectPropertiesInput] = MISSING


CustomFieldUpdate = Annotated[
    CustomFieldUpdateText
    | CustomFieldUpdateNumber
    | CustomFieldUpdateDate
    | CustomFieldUpdateCheckbox
    | CustomFieldUpdateSelect,
    Discriminator("type"),
    SetSchemaReference("CustomFieldUpdate"),
]


class CustomFieldBase(MetadataOutputMixin, IDSchema, TimestampedSchema):
    """Schema for a custom field."""

    type: CustomFieldType = Field(description="Data type of the custom field.")
    slug: str = Field(
        description="Identifier of the custom field. "
        "It'll be used as key when storing the value."
    )
    name: str = Field(description="Name of the custom field.")
    organization_id: OrganizationID = Field(
        description="The ID of the organization owning the custom field."
    )
    catalog_id: Annotated[
        UUID4 | None,
        Version(starting_from=V2027_01),
        Field(
            description=(
                "ID of the catalog that introduced this version of the custom "
                "field. None for custom fields not managed by declarative config."
            )
        ),
    ]
    is_current: Annotated[
        bool,
        Version(starting_from=V2027_01),
        Field(description="Whether this is the current version of the custom field."),
    ]


class CustomFieldText(CustomFieldBase):
    """Schema for a custom field of type text."""

    type: Literal[CustomFieldType.text]
    properties: CustomFieldTextProperties


class CustomFieldNumber(CustomFieldBase):
    """Schema for a custom field of type number."""

    type: Literal[CustomFieldType.number]
    properties: CustomFieldNumberProperties


class CustomFieldDate(CustomFieldBase):
    """Schema for a custom field of type date."""

    type: Literal[CustomFieldType.date]
    properties: CustomFieldDateProperties


class CustomFieldCheckbox(CustomFieldBase):
    """Schema for a custom field of type checkbox."""

    type: Literal[CustomFieldType.checkbox]
    properties: CustomFieldCheckboxProperties


class CustomFieldSelect(CustomFieldBase):
    """Schema for a custom field of type select."""

    type: Literal[CustomFieldType.select]
    properties: CustomFieldSelectProperties


CustomField = Annotated[
    CustomFieldText
    | CustomFieldNumber
    | CustomFieldDate
    | CustomFieldCheckbox
    | CustomFieldSelect,
    Discriminator("type"),
    SetSchemaReference("CustomField"),
    MergeJSONSchema({"title": "CustomField"}),
    ClassName("CustomField"),
]

CustomFieldAdapter: TypeAdapter[CustomField] = TypeAdapter(CustomField)


class AttachedCustomField(Schema):
    """Schema of a custom field attached to a resource."""

    custom_field_id: UUID4 = Field(description="ID of the custom field.")
    custom_field: CustomField
    order: int = Field(description="Order of the custom field in the resource.")
    required: bool = Field(
        description="Whether the value is required for this custom field."
    )


class AttachedCustomFieldCreate(Schema):
    """Schema to attach a custom field to a resource."""

    custom_field_id: UUID4 = Field(description="ID of the custom field to attach.")
    required: bool = Field(
        description="Whether the value is required for this custom field."
    )


AttachedCustomFieldListCreate = Annotated[
    list[AttachedCustomFieldCreate],
    Field(description="List of custom fields to attach."),
]


class CustomFieldListParams(QuerySchema):
    organization_id: MultipleQueryFilter[OrganizationID] | None = Field(
        None, title="OrganizationID Filter", description="Filter by organization ID."
    )
    query: str | None = Field(None, description="Filter by custom field name or slug.")
    type: MultipleQueryFilter[CustomFieldType] | None = Field(
        None, title="CustomFieldType Filter", description="Filter by custom field type."
    )
    catalog_id: Annotated[
        MultipleQueryFilter[UUID4] | None, Version(starting_from=V2027_01)
    ] = Field(None, title="CatalogID Filter", description="Filter by catalog ID.")
    catalog_status: Annotated[
        MultipleQueryFilter[CatalogStatus] | None, Version(starting_from=V2027_01)
    ] = Field(
        None,
        title="CatalogStatus Filter",
        description="Filter by catalog status.",
    )
