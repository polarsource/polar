from datetime import datetime
from typing import Literal

from pydantic import UUID4, Field

from polar.customer.schemas.customer import CustomerResponse
from polar.kit.pagination import ListResource
from polar.kit.schemas import (
    IDSchema,
    MultipleQueryFilter,
    Schema,
    TimestampedSchema,
)
from polar.kit.versioning import QuerySchema
from polar.models.catalog_migration import CatalogOutdatedOutcome
from polar.organization.schemas import OrganizationID
from polar.subscription.schemas import Subscription as SubscriptionSchema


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
    outcome: CatalogOutdatedOutcome = Field(
        CatalogOutdatedOutcome.switch_at_renewal,
        description="List the subscriptions or customers with this outcome.",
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
            "meter version that has a live version. A customer whose "
            "subscription moves to the live version keeps them until its "
            "renewal switches it. Counted from each meter's balance, which can "
            "trail the latest events by a few seconds."
        )
    )


class CatalogOutdatedCounts(Schema):
    """Subscriptions and customers still on older versions of the live catalog,
    counted by what a migration started now would do with them."""

    switch_at_renewal: int = Field(
        description=(
            "Subscriptions that would switch to the live product version at "
            "their next renewal."
        )
    )
    move_credits: int = Field(
        description=(
            "Customers whose credits on an older meter version would move to the "
            "live version right away, because no subscription that switches "
            "carries them. Counted from each meter's balance, which can trail "
            "the latest events by a few seconds."
        )
    )
    already_switching: int = Field(
        description=(
            "Subscriptions already switching to the live product version at "
            "their next renewal, for example because an earlier migration "
            "scheduled it."
        )
    )
    canceling: int = Field(
        description="Subscriptions that end at their next renewal. They stay as is."
    )
    changing: int = Field(
        description=(
            "Subscriptions with another change pending, such as a different "
            "product or seat count. They stay as is, and the change applies as "
            "scheduled."
        )
    )


class CatalogOutdatedItem(Schema):
    outcome: CatalogOutdatedOutcome
    customer: CustomerResponse
    subscription: SubscriptionSchema | None = Field(
        description="Null for `move_credits`, which moves a customer's credits."
    )


class CatalogOutdatedList(ListResource[CatalogOutdatedItem]):
    """The subscriptions or customers with the requested outcome, and the
    counts for every outcome."""

    counts: CatalogOutdatedCounts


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
    switched_subscriptions_count: int = Field(
        description=(
            "Subscriptions it scheduled that already switched to the live "
            "product version."
        )
    )
    pending_subscriptions_count: int = Field(
        description=(
            "Subscriptions it scheduled that switch at their next renewal. "
            "Subscriptions set to cancel are not counted: they won't switch."
        )
    )
    customers_count: int = Field(
        description="Customers without a subscription whose credits moved so far."
    )
    completed_at: datetime | None = Field(
        description="When the migration finished. Null while running."
    )
