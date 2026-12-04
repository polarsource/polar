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


class CatalogOutdatedParams(QuerySchema):
    organization_id: OrganizationID | None = Field(
        None,
        description=(
            "The organization to check. Required unless you use an organization token."
        ),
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


class CatalogMigrationPreview(Schema):
    """What a migration would move if it started now."""

    dry_run: Literal[True] = True
    subscriptions_count: int = Field(
        description=(
            "Subscriptions that would switch to the live product version at "
            "their next renewal."
        )
    )
    scheduled_subscriptions_count: int = Field(
        description=(
            "Subscriptions on an archived product version that already switch to "
            "the live version at their next renewal, for example because an "
            "earlier migration scheduled it. Not counted in `subscriptions_count`."
        )
    )
    canceling_subscriptions_count: int = Field(
        description=(
            "Subscriptions on an archived product version that end at their next "
            "renewal. They stay on it."
        )
    )
    changing_subscriptions_count: int = Field(
        description=(
            "Subscriptions on an archived product version with another change "
            "pending, such as a different product or seat count. They stay on it, "
            "and the change applies as scheduled."
        )
    )
    customers_count: int = Field(
        description=(
            "Customers whose unused credits would move right away: credits on a "
            "meter version that has a live version, and that none of their "
            "subscriptions uses. Counted from each meter's balance, which can "
            "trail the latest events by a few seconds."
        )
    )


class CatalogOutdatedSummary(Schema):
    """Customers still on older versions of the live catalog's products and
    meters, counted by what a migration started now would do with them."""

    subscriptions_count: int = Field(
        description=(
            "Subscriptions that would switch to the live product version at "
            "their next renewal."
        )
    )
    scheduled_subscriptions_count: int = Field(
        description=(
            "Subscriptions on an archived product version that already switch to "
            "the live version at their next renewal, for example because an "
            "earlier migration scheduled it. Not counted in `subscriptions_count`."
        )
    )
    canceling_subscriptions_count: int = Field(
        description=(
            "Subscriptions on an archived product version that end at their next "
            "renewal. They stay on it."
        )
    )
    changing_subscriptions_count: int = Field(
        description=(
            "Subscriptions on an archived product version with another change "
            "pending, such as a different product or seat count. They stay on it, "
            "and the change applies as scheduled."
        )
    )
    customers_count: int = Field(
        description=(
            "Customers whose unused credits would move right away: credits on a "
            "meter version that has a live version, and that none of their "
            "subscriptions uses. Counted from each meter's balance, which can "
            "trail the latest events by a few seconds."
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
