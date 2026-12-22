from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import UUID4, AwareDatetime, Field

from polar.kit.external_id import ExternalID
from polar.kit.schemas import (
    EmptyStrToNone,
    IDSchema,
    MultipleQueryFilter,
    Schema,
    TimestampedSchema,
)
from polar.kit.versioning import QuerySchema
from polar.models.catalog import CatalogStatus
from polar.organization.schemas import OrganizationID


class CatalogChangeCounts(Schema):
    added_count: int = Field(description="Keys the parent doesn't list.")
    changed_count: int = Field(description="Keys listed with a new version.")
    removed_count: int = Field(
        description="Keys the parent lists but this catalog doesn't."
    )


class CatalogChanges(CatalogChangeCounts):
    """How a catalog differs from its parent, in products, benefits and meters."""

    products: CatalogChangeCounts = Field(description="Changes to products.")
    benefits: CatalogChangeCounts = Field(description="Changes to benefits.")
    meters: CatalogChangeCounts = Field(description="Changes to meters.")


class Catalog(IDSchema, TimestampedSchema):
    """A version of an organization's product catalog."""

    organization_id: OrganizationID
    name: str | None = Field(
        description=(
            "Name given when it was published. Defaults to `v{n}`, n being its "
            "position in the organization's catalog history."
        )
    )
    parent_id: UUID4 | None = Field(
        description="ID of the catalog this version replaced. Null for the first one."
    )
    status: CatalogStatus = Field(
        description=(
            "`live` for the catalog new checkouts use, `archived` for previous "
            "versions, `draft` for unpublished changes."
        )
    )
    published_at: datetime | None = Field(
        description="When the catalog was published. Null for drafts."
    )
    changes: CatalogChanges = Field(
        description=(
            "What changed since the parent catalog. The first one adds everything "
            "it lists."
        )
    )


class CatalogUpdate(Schema):
    name: EmptyStrToNone = Field(
        max_length=255,
        description=(
            "New name of the catalog. A draft's name can be cleared, so it's named "
            "`v{n}` when published. Published catalogs always keep a name."
        ),
    )


class CatalogResource(StrEnum):
    product = "product"
    benefit = "benefit"
    meter = "meter"


class CatalogExternalIDAssignment(Schema):
    resource: Literal[
        CatalogResource.meter,
        CatalogResource.benefit,
        CatalogResource.product,
    ] = Field(description="The type of resource.")
    id: UUID4 = Field(description="The ID of a resource without an `external_id`.")
    external_id: ExternalID = Field(
        description="The `external_id` to give the resource."
    )


class CatalogEnable(Schema):
    organization_id: OrganizationID | None = Field(
        default=None,
        description=(
            "The ID of the organization to get ready for catalog versioning. "
            "**Required unless you use an organization token.**"
        ),
    )
    external_ids: list[CatalogExternalIDAssignment] = Field(
        default_factory=list,
        max_length=1000,
        description=(
            "External IDs to give existing resources that don't have one yet, "
            "so they are part of the first catalog."
        ),
    )


class CatalogPublish(Schema):
    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
        description=(
            "Name to publish the draft under. Defaults to the draft's name, or "
            "`v{n}` if it has none."
        ),
    )


class CatalogProduct(Schema):
    external_id: str = Field(description="Key of the product in the catalog.")
    product_id: UUID4 = Field(description="The product version in this catalog.")


class CatalogBenefit(Schema):
    external_id: str = Field(description="Key of the benefit in the catalog.")
    benefit_id: UUID4 = Field(description="The benefit version in this catalog.")


class CatalogMeter(Schema):
    external_id: str = Field(description="Key of the meter in the catalog.")
    meter_id: UUID4 = Field(description="The meter version in this catalog.")


class CatalogVersion(Catalog):
    """A catalog version with its products, benefits and meters."""

    products: list[CatalogProduct] = Field(
        validation_alias="product_members",
        description="The products in this version, ordered by key.",
    )
    benefits: list[CatalogBenefit] = Field(
        validation_alias="benefit_members",
        description="The benefits in this version, ordered by key.",
    )
    meters: list[CatalogMeter] = Field(
        validation_alias="meter_members",
        description="The meters in this version, ordered by key.",
    )


class RemovedCatalogItemStatus(StrEnum):
    deprecated = "deprecated"
    removed = "removed"


class RemovedCatalogItemVersion(IDSchema):
    name: str | None
    published_at: datetime


class RemovedCatalogItem(Schema):
    """A key that was in a published catalog but isn't in the live one."""

    resource: CatalogResource
    external_id: str = Field(description="Key of the item in the catalogs.")
    name: str = Field(description="Name of the item in its last version.")
    status: RemovedCatalogItemStatus = Field(
        description=(
            "`deprecated` while customers still use it, `removed` once nobody does."
        )
    )
    customers_count: int = Field(
        description=(
            "Customers with a billable subscription on, or a scheduled change to, "
            "the product; customers granted the benefit; customers with a "
            "billable subscription billing the meter."
        )
    )
    last_item_id: UUID4 = Field(
        description=(
            "ID of the product, benefit or meter in the last catalog that listed it."
        )
    )
    first_catalog: RemovedCatalogItemVersion = Field(
        description="First catalog that listed it."
    )
    last_catalog: RemovedCatalogItemVersion = Field(
        description="Last catalog that listed it."
    )
    removed_in_catalog: RemovedCatalogItemVersion = Field(
        description="The catalog published after the last one that listed it."
    )


class RemovedCatalogItemsParams(QuerySchema):
    organization_id: OrganizationID


class CatalogListParams(QuerySchema):
    organization_id: MultipleQueryFilter[OrganizationID] | None = Field(
        None, title="OrganizationID Filter", description="Filter by organization ID."
    )
    status: MultipleQueryFilter[CatalogStatus] | None = Field(
        None, title="Status Filter", description="Filter by catalog status."
    )
    published_after: AwareDatetime | None = Field(
        None,
        description=(
            "Only include catalogs published after this date. "
            "Must include a UTC offset."
        ),
    )
    published_before: AwareDatetime | None = Field(
        None,
        description=(
            "Only include catalogs published before this date. "
            "Must include a UTC offset."
        ),
    )
