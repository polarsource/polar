from datetime import datetime
from typing import Literal

from pydantic import UUID4, Field

from polar.kit.schemas import (
    IDSchema,
    MultipleQueryFilter,
    Schema,
    TimestampedSchema,
)
from polar.kit.versioning import QuerySchema
from polar.organization.schemas import OrganizationID


class CatalogMigrationListParams(QuerySchema):
    organization_id: MultipleQueryFilter[OrganizationID] | None = Field(
        None, title="OrganizationID Filter", description="Filter by organization ID."
    )


class CatalogMigrationCreate(Schema):
    organization_id: OrganizationID | None = Field(
        default=None,
        description=(
            "The organization to migrate. Required unless you use an "
            "organization token."
        ),
    )
    customer_ids: list[UUID4] | None = Field(
        default=None,
        min_length=1,
        max_length=1000,
        description="Only migrate these customers. Defaults to all of them.",
    )
    dry_run: bool = Field(
        default=False,
        description=(
            "Only count what would move, without changing anything or starting "
            "a migration."
        ),
    )


class CatalogMigrationPreviewProduct(Schema):
    """The subscriptions of one product that a migration would move."""

    product_id: UUID4 = Field(
        description="The live version of the product they would switch to."
    )
    external_id: str = Field(description="The key of the product in the config.")
    name: str = Field(description="The name of the live version of the product.")
    subscriptions_count: int = Field(
        description="Subscriptions on an archived version of this product."
    )


class CatalogMigrationPreview(Schema):
    """What a migration would move if it started now."""

    dry_run: Literal[True] = True
    subscriptions_count: int = Field(
        description=(
            "Subscriptions that would switch to the live product version at "
            "their next renewal."
        )
    )
    skipped_subscriptions_count: int = Field(
        description=(
            "Active subscriptions on an archived product version that would stay "
            "on it: they are canceling or have a pending change, such as a move "
            "an earlier migration scheduled."
        )
    )
    products: list[CatalogMigrationPreviewProduct] = Field(
        description=(
            "`subscriptions_count` split by product, the one with the most "
            "subscriptions first."
        )
    )
    customers_count: int = Field(
        description=(
            "Upper bound on the customers whose credits would move right away: "
            "customers with a meter version that has a live version. When it "
            "runs, meters without unused credits, or still used by one of their "
            "subscriptions, are skipped."
        )
    )


class CatalogMigration(IDSchema, TimestampedSchema):
    """Moves customers on archived catalog versions to the live catalog."""

    organization_id: OrganizationID
    catalog_id: UUID4 = Field(description="The live catalog customers move to.")
    customer_ids: list[UUID4] | None = Field(
        description="The customers it migrates. Null for all of them."
    )
    status: Literal["running", "completed"] = Field(
        description="`completed` once every subscription and customer was handled."
    )
    subscriptions_count: int = Field(
        description=(
            "Subscriptions scheduled to switch to the live product version at "
            "their next renewal so far."
        )
    )
    customers_count: int = Field(
        description="Customers without a subscription whose credits moved so far."
    )
    completed_at: datetime | None = Field(
        description="When the migration finished. Null while running."
    )
