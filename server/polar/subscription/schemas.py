import inspect
from datetime import datetime
from typing import Annotated, Any, Literal, Self

from fastapi import Path
from polar_currency import PresentmentCurrency, format_currency
from pydantic import (
    MISSING,
    UUID4,
    AliasChoices,
    AliasPath,
    ConfigDict,
    Discriminator,
    Field,
    FutureDatetime,
    Tag,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from polar.billing_interval.types import BillingIntervalGenerationStatus
from polar.custom_field.data import CustomFieldDataOutputMixin
from polar.customer.schemas.customer import CustomerBase, CustomerID, ExternalCustomerID
from polar.discount.schemas import DiscountID, DiscountMinimal
from polar.enums import (
    ProrationBehaviorSetting,
    SubscriptionPendingUpdateScope,
    SubscriptionProrationBehavior,
    SubscriptionRecurringInterval,
)
from polar.kit.catalog_reference import CatalogReference
from polar.kit.external_id import ExternalID
from polar.kit.metadata import MetadataInputMixin, MetadataOutputMixin
from polar.kit.schemas import (
    CUSTOMER_ID_EXAMPLE,
    METER_ID_EXAMPLE,
    PRODUCT_ID_EXAMPLE,
    IDSchema,
    Int32,
    MergeJSONSchema,
    MultipleQueryFilter,
    Schema,
    SetSchemaReference,
    TimestampedSchema,
)
from polar.kit.versioning import (
    DescriptionSuffix,
    IntegerUpTo,
    MutuallyExclusive,
    Omissible,
    QuerySchema,
    Version,
    VersionedJsonSchema,
)
from polar.meter.schemas import Meter
from polar.models.billing_interval import UsagePolicy
from polar.models.subscription import CustomerCancellationReason, SubscriptionStatus
from polar.openapi import destructive_when_equals
from polar.organization.schemas import OrganizationID
from polar.product.schemas import Product, ProductID, ProductPrice
from polar.version import V2026_10, V2027_01

SubscriptionID = Annotated[UUID4, Path(description="The subscription ID.")]


class SubscriptionCustomer(CustomerBase): ...


class SubscriptionUser(Schema):
    id: UUID4 = Field(
        validation_alias=AliasChoices(
            # Validate from ORM model
            "legacy_user_id",
            # Validate from stored webhook payload
            "id",
        )
    )
    email: str | None = None
    public_name: str = Field(
        validation_alias=AliasChoices(
            # Validate from ORM model
            "legacy_user_public_name",
            # Validate from stored webhook payload
            "public_name",
        )
    )
    avatar_url: str | None = Field(None)
    github_username: str | None = Field(None)


class SubscriptionBase(IDSchema, TimestampedSchema):
    amount: int = Field(description="The amount of the subscription.", examples=[10000])
    currency: str = Field(
        description="The currency of the subscription.", examples=["usd"]
    )
    recurring_interval: SubscriptionRecurringInterval = Field(
        description="The interval at which the subscription recurs.",
        examples=["month"],
    )
    recurring_interval_count: int = Field(
        description=(
            "Number of interval units of the subscription. "
            "If this is set to 1 the charge will happen every interval (e.g. every month), "
            "if set to 2 it will be every other month, and so on."
        )
    )
    status: SubscriptionStatus = Field(
        description="The status of the subscription.", examples=["active"]
    )
    current_period_start: datetime = Field(
        description="The start timestamp of the current billing period."
    )
    current_period_end: datetime = Field(
        description="The end timestamp of the current billing period."
    )
    current_meter_period_start: datetime | None = Field(
        description=(
            "The start timestamp of the current meter period, if the product has a "
            "meter cycle set. Metered credits are granted and overage is settled on "
            "this cadence."
        ),
    )
    current_meter_period_end: datetime | None = Field(
        description=(
            "The end timestamp of the current meter period, if the product has a "
            "meter cycle set. This is when credits next renew."
        ),
    )
    trial_start: datetime | None = Field(
        description="The start timestamp of the trial period, if any."
    )
    trial_end: datetime | None = Field(
        description="The end timestamp of the trial period, if any."
    )
    cancel_at_period_end: bool = Field(
        description=(
            "Whether the subscription will be canceled "
            "at the end of the current period."
        )
    )
    canceled_at: datetime | None = Field(
        description=(
            "The timestamp when the subscription was canceled. "
            "The subscription might still be active if `cancel_at_period_end` is `true`."
        )
    )
    started_at: Annotated[
        datetime,
        VersionedJsonSchema(
            lambda schema: {"anyOf": [schema, {"type": "null"}]},
            up_to=V2026_10,
        ),
    ] = Field(description="The timestamp when the subscription started.")
    ends_at: datetime | None = Field(
        description="The timestamp when the subscription will end."
    )
    ended_at: datetime | None = Field(
        description="The timestamp when the subscription ended."
    )
    past_due_at: datetime | None = Field(
        None,
        description=("The timestamp when the subscription entered `past_due` status."),
    )
    pause_at_period_end: bool = Field(
        description=(
            "Whether the subscription will be paused at the end of the current period."
        )
    )
    paused_at: datetime | None = Field(
        description="The timestamp when the subscription was paused.",
    )
    resumes_at: datetime | None = Field(
        description=(
            "The timestamp when a paused subscription is scheduled to "
            "automatically resume, if set."
        ),
    )

    customer_id: UUID4 = Field(description="The ID of the subscribed customer.")
    product_id: UUID4 = Field(description="The ID of the subscribed product.")
    discount_id: UUID4 | None = Field(
        description="The ID of the applied discount, if any."
    )
    checkout_id: UUID4 | None

    seats: int | None = Field(
        default=None,
        description="The number of seats for seat-based subscriptions. None for non-seat subscriptions.",
    )
    units: int | None = Field(
        description="The number of units for unit-based subscriptions. None for non-unit subscriptions.",
    )

    customer_cancellation_reason: CustomerCancellationReason | None
    customer_cancellation_comment: str | None

    price_id: Annotated[SkipJsonSchema[UUID4], Version(up_to=V2026_10)] = Field(
        deprecated="Use `prices` instead.",
        validation_alias=AliasChoices(
            # Validate from stored webhook payload
            "price_id",
            # Validate from ORM model
            AliasPath("prices", 0, "id"),
        ),
    )

    def get_amount_display(self) -> str:
        if self.amount == 0:
            return "Free"
        return (
            f"{format_currency(self.amount, self.currency)}/{self.recurring_interval}"
        )


SubscriptionDiscount = Annotated[
    DiscountMinimal, MergeJSONSchema({"title": "SubscriptionDiscount"})
]


class SubscriptionMeterBase(IDSchema, TimestampedSchema):
    consumed_units: float = Field(
        description="The number of consumed units so far in this billing period.",
        examples=[25.0],
    )
    credited_units: Annotated[float, IntegerUpTo(up_to=V2026_10)] = Field(
        description="The number of credited units so far in this billing period.",
        examples=[100],
    )
    amount: int = Field(
        description="The amount due in cents so far in this billing period.",
        examples=[0],
    )
    meter_id: UUID4 = Field(
        description="The ID of the meter.", examples=[METER_ID_EXAMPLE]
    )


class SubscriptionMeter(SubscriptionMeterBase):
    """Current consumption and spending for a subscription meter."""

    meter: Meter = Field(
        description="The meter associated with this subscription.",
    )


class PendingSubscriptionUpdate(IDSchema, TimestampedSchema):
    """Pending update to be applied to a subscription at the beginning of the next period."""

    applies_at: datetime = Field(
        description="The date and time when the subscription update will be applied."
    )
    product_id: UUID4 | None = Field(
        description="ID of the new product to apply to the subscription. If `null`, the product won't be changed."
    )
    seats: int | None = Field(
        description="Number of seats to apply to the subscription. If `null`, the number of seats won't be changed."
    )
    units: int | None = Field(
        description="Number of units to apply to the subscription. If `null`, the number of units won't be changed."
    )
    discount_id: Annotated[
        UUID4 | None,
        Version(starting_from=V2027_01),
        Field(
            description=(
                "ID of the new discount to apply to the subscription. "
                "If `null`, the subscription keeps its current discount."
            )
        ),
    ]
    discount_unset: Annotated[
        bool,
        Version(starting_from=V2027_01),
        Field(
            description="Whether the subscription's current discount will be removed."
        ),
    ]
    catalog_migration_id: Annotated[
        UUID4 | None,
        Version(starting_from=V2027_01),
        Field(
            description=(
                "ID of the catalog migration that scheduled this update. "
                "`null` if the update wasn't scheduled by a catalog migration."
            )
        ),
    ]


class Subscription(CustomFieldDataOutputMixin, MetadataOutputMixin, SubscriptionBase):
    customer: SubscriptionCustomer
    user_id: Annotated[SkipJsonSchema[UUID4], Version(up_to=V2026_10)] = Field(
        validation_alias=AliasChoices(
            # Validate from stored webhook payload
            "user_id",
            # Validate from ORM model
            AliasPath("customer", "legacy_user_id"),
        ),
        deprecated="Use `customer_id`.",
    )
    user: Annotated[SkipJsonSchema[SubscriptionUser], Version(up_to=V2026_10)] = Field(
        validation_alias=AliasChoices(
            # Validate from stored webhook payload
            "user",
            # Validate from ORM model
            "customer",
        ),
        deprecated="Use `customer`.",
    )
    product: Product
    discount: SubscriptionDiscount | None

    price: Annotated[SkipJsonSchema[ProductPrice], Version(up_to=V2026_10)] = Field(
        deprecated="Use `prices` instead.",
        validation_alias=AliasChoices(
            # Validate from stored webhook payload
            "price",
            # Validate from ORM model
            AliasPath("prices", 0),
        ),
    )

    prices: list[ProductPrice] = Field(
        description="List of enabled prices for the subscription."
    )
    meters: list[SubscriptionMeter] = Field(
        description="List of meters associated with the subscription."
    )
    pending_update: PendingSubscriptionUpdate | None = Field(
        description=(
            "Pending subscription update that will be applied at the beginning of the next period. "
            "If `null`, there is no pending update."
        )
    )


SubscriptionCreateCurrency = Annotated[
    Omissible[PresentmentCurrency],
    Version(starting_from=V2027_01),
    Field(
        description=(
            "The currency of the subscription. "
            "The product must have a free price in this currency or have a trial "
            "with no upfront payment setup required. "
            "If not set, the organization's default currency is used."
        ),
    ),
]

SubscriptionCreateTrialEnd = Annotated[
    Omissible[FutureDatetime],
    Version(starting_from=V2027_01),
    Field(
        description=(
            "End of the trial, overriding the product's trial length. "
            "The product must have a trial with no upfront payment setup required."
        ),
    ),
]

SubscriptionCreateSeats = Annotated[
    Omissible[Int32],
    Version(starting_from=V2027_01),
    Field(
        ge=1,
        description=(
            "Number of seats for a seat-based product. "
            "Defaults to the price's minimum number of seats."
        ),
    ),
]

SubscriptionCreateUnits = Annotated[
    Omissible[Int32],
    Version(starting_from=V2027_01),
    Field(
        ge=1,
        description=(
            "Number of units for a unit-based product. "
            "Defaults to the price's minimum number of units."
        ),
    ),
]

SubscriptionCreateCustomFieldData = Annotated[
    Omissible[
        dict[
            Annotated[str, CatalogReference("custom_fields")],
            str | int | bool | datetime | None,
        ]
    ],
    Version(starting_from=V2027_01),
    Field(
        description=(
            "Key-value object storing values for the custom fields attached to the product."
        ),
    ),
]

SubscriptionCreateDiscountID = Annotated[
    Omissible[UUID4],
    Version(starting_from=V2027_01),
    Field(
        description=(
            "ID of the discount to apply to the subscription. "
            "It must be applicable to the product and redeemable by the customer. "
            "On a trial, it applies from the first paid cycle."
        ),
    ),
]


class SubscriptionCreateBase(MetadataInputMixin, Schema):
    product_id: Annotated[
        UUID4,
        Field(examples=[PRODUCT_ID_EXAMPLE]),
        VersionedJsonSchema(
            lambda schema: {
                **schema,
                "description": (
                    "The ID of the recurring product to subscribe to. "
                    "Must be a free product or have a trial with no upfront payment setup required. "
                    "Otherwise, the customer should go through a checkout flow."
                ),
            },
            starting_from=V2027_01,
        ),
        VersionedJsonSchema(
            lambda schema: {
                **schema,
                "description": (
                    "The ID of the recurring product to subscribe to. "
                    "Must be a free product, otherwise the customer should go through a checkout flow."
                ),
            },
            up_to=V2026_10,
        ),
    ]
    currency: SubscriptionCreateCurrency = MISSING
    discount_id: SubscriptionCreateDiscountID = MISSING
    trial_end: SubscriptionCreateTrialEnd = MISSING
    seats: SubscriptionCreateSeats = MISSING
    units: SubscriptionCreateUnits = MISSING
    custom_field_data: SubscriptionCreateCustomFieldData = MISSING


class SubscriptionCreateCustomer(SubscriptionCreateBase):
    """
    Create a subscription for an existing customer.
    """

    model_config = ConfigDict(extra="forbid")

    customer_id: Annotated[
        UUID4,
        DescriptionSuffix(
            "Can't be combined with `external_customer_id`.",
            starting_from=V2027_01,
        ),
    ] = Field(
        description="The ID of the customer to create the subscription for.",
        examples=[CUSTOMER_ID_EXAMPLE],
    )


class SubscriptionCreateExternalCustomer(SubscriptionCreateBase):
    """
    Create a subscription for an existing customer identified by an external ID.
    """

    model_config = ConfigDict(extra="forbid")

    external_customer_id: Annotated[
        str,
        DescriptionSuffix(
            "Can't be combined with `customer_id`.", starting_from=V2027_01
        ),
    ] = Field(
        description=(
            "The ID of the customer in your system to create the subscription for. "
            "It must already exist in Polar."
        )
    )


class SubscriptionCreateExternal(MetadataInputMixin, Schema):
    """
    Create a subscription using external IDs for the customer and the product.
    """

    model_config = ConfigDict(extra="forbid")

    external_customer_id: str = Field(
        min_length=1,
        description=(
            "The ID of the customer in your system to create the subscription for. "
            "It must already exist in Polar. Can't be combined with `customer_id`."
        ),
        examples=["usr_1337"],
    )
    external_product_id: Annotated[
        ExternalID,
        CatalogReference("products"),
    ] = Field(
        description=(
            "The ID of the recurring product in your system to subscribe to. "
            "Resolves to the current version of the product. "
            "Must be a free product or have a trial with no upfront payment setup required. "
            "Otherwise, the customer should go through a checkout flow."
        ),
        examples=["ext_1337"],
    )
    organization_id: OrganizationID | None = Field(
        default=None,
        description=(
            "The ID of the organization owning the customer and product. "
            "**Required unless your credential identifies one organization.** "
            "Omit this field when using an organization token."
        ),
    )
    currency: SubscriptionCreateCurrency = MISSING
    discount_id: SubscriptionCreateDiscountID = MISSING
    trial_end: SubscriptionCreateTrialEnd = MISSING
    seats: SubscriptionCreateSeats = MISSING
    units: SubscriptionCreateUnits = MISSING
    custom_field_data: SubscriptionCreateCustomFieldData = MISSING


SubscriptionCreate = SubscriptionCreateCustomer | SubscriptionCreateExternalCustomer


def _subscription_create_discriminator(v: Any) -> str:
    if isinstance(v, dict):
        if "external_product_id" in v:
            return "external"
        return "customer" if "customer_id" in v else "external_customer"
    if isinstance(v, SubscriptionCreateExternal):
        return "external"
    if isinstance(v, SubscriptionCreateCustomer):
        return "customer"
    return "external_customer"


SubscriptionCreateV2027_01 = Annotated[
    Annotated[SubscriptionCreateCustomer, Tag("customer")]
    | Annotated[SubscriptionCreateExternalCustomer, Tag("external_customer")]
    | Annotated[SubscriptionCreateExternal, Tag("external")],
    Discriminator(_subscription_create_discriminator),
    MutuallyExclusive(
        ("customer_id",), ("external_customer_id",), starting_from=V2027_01
    ),
]


def _discount_input(
    discount_id: UUID4 | None, fields_set: set[str]
) -> UUID4 | Literal["unset"] | None:
    if discount_id is not None:
        return discount_id
    if "discount_id" in fields_set:
        return "unset"
    return None


class SubscriptionUpdateBase(MetadataInputMixin, Schema):
    model_config = ConfigDict(extra="forbid")

    product_id: Omissible[UUID4] = Field(
        default=MISSING,
        description="Update subscription to another product.",
        examples=[PRODUCT_ID_EXAMPLE],
    )
    external_product_id: Annotated[
        Omissible[
            Annotated[
                ExternalID,
                CatalogReference("products"),
            ]
        ],
        Version(starting_from=V2027_01),
        Field(
            description=(
                "Update subscription to another product, referenced by its ID "
                "in your system. Resolves to the current version of the product. "
                "Can't be combined with `product_id`."
            ),
            examples=["ext_1337"],
        ),
    ] = MISSING
    proration_behavior: Omissible[ProrationBehaviorSetting] = Field(
        default=MISSING,
        description=(
            "Determine how to handle the proration billing. "
            "If not provided, will use the default organization setting."
        ),
    )
    discount_id: Omissible[UUID4 | None] = Field(
        default=MISSING,
        description=(
            "Update the subscription to apply a new discount. "
            "If set to `null`, the discount will be removed."
            " The change will be applied on the next billing cycle."
        ),
    )
    trial_end: Omissible[FutureDatetime | Literal["now"]] = Field(
        default=MISSING,
        description=(
            "Set or extend the trial period of the subscription. "
            "If set to `now`, the trial will end immediately and the first "
            "billing cycle will be charged synchronously. The subscription "
            "remains trialing if the payment fails."
        ),
    )

    @model_validator(mode="after")
    def _validate_product_reference(self) -> Self:
        if self.product_id is not MISSING and self.external_product_id is not MISSING:
            raise ValueError("product_id and external_product_id can't be set together")
        return self

    @property
    def has_metadata(self) -> bool:
        return "metadata" in self.model_fields_set

    @property
    def changes_product(self) -> bool:
        return self.product_id is not MISSING or self.external_product_id is not MISSING

    @property
    def discount(self) -> UUID4 | Literal["unset"] | None:
        if self.discount_id is MISSING:
            return None
        return "unset" if self.discount_id is None else self.discount_id


class SubscriptionUpdateSeats(Schema):
    model_config = ConfigDict(extra="forbid")

    seats: Int32 = Field(
        description="Update the number of seats for this subscription.",
        ge=1,
    )
    proration_behavior: Omissible[ProrationBehaviorSetting] = Field(
        default=MISSING,
        description=(
            "Determine how to handle the proration billing. "
            "If not provided, will use the default organization setting."
        ),
    )


class SubscriptionUpdateUnits(Schema):
    model_config = ConfigDict(extra="forbid")

    units: Int32 = Field(
        description="Update the number of units for this subscription.",
        ge=1,
    )
    proration_behavior: Omissible[ProrationBehaviorSetting] = Field(
        default=MISSING,
        description=(
            "Determine how to handle the proration billing. "
            "If not provided, will use the default organization setting."
        ),
    )


class SubscriptionUpdateBillingPeriod(Schema):
    model_config = ConfigDict(extra="forbid")

    current_billing_period_end: FutureDatetime = Field(
        description=inspect.cleandoc(
            """
            Set a new date for the end of the current billing period. The subscription will renew on this date. The new date can be earlier or later than the current period end, as long as it's in the future.

            If the subscription is set to cancel at the end of the period, it'll end on this new date instead.

            It is not possible to update the current billing period on a subscription that's already revoked or not active.
            """
        ),
    )


class SubscriptionCancelBase(Schema):
    model_config = ConfigDict(extra="forbid")

    customer_cancellation_reason: CustomerCancellationReason | None = Field(
        None,
        description=inspect.cleandoc(
            """
        Customer reason for cancellation.

        Helpful to monitor reasons behind churn for future improvements.

        Only set this in case your own service is requesting the reason from the
        customer. Or you know based on direct conversations, i.e support, with
        the customer.

        * `too_expensive`: Too expensive for the customer.
        * `missing_features`: Customer is missing certain features.
        * `switched_service`: Customer switched to another service.
        * `unused`: Customer is not using it enough.
        * `customer_service`: Customer is not satisfied with the customer service.
        * `low_quality`: Customer is unhappy with the quality.
        * `too_complex`: Customer considers the service too complicated.
        * `other`: Other reason(s).
        """
        ),
    )
    customer_cancellation_comment: str | None = Field(
        None,
        description=inspect.cleandoc(
            """
            Customer feedback and why they decided to cancel.

            **IMPORTANT:**
            Do not use this to store internal notes! It's intended to be input
            from the customer and is therefore also available in their Polar
            purchases library.

            Only set this in case your own service is requesting the reason from the
            customer. Or you copy a message directly from a customer
            conversation, i.e support.
            """
        ),
    )


class SubscriptionCancel(SubscriptionCancelBase):
    cancel_at_period_end: bool = Field(
        json_schema_extra=destructive_when_equals(True),
        description=inspect.cleandoc(
            """
        Cancel an active subscription once the current period ends.

        Or uncancel a subscription currently set to be revoked at period end.
        """
        ),
    )


class SubscriptionRevoke(SubscriptionCancelBase):
    revoke: Literal[True] = Field(
        description="Cancel and revoke an active subscription immediately",
        json_schema_extra=destructive_when_equals(True),
    )


class SubscriptionPause(Schema):
    model_config = ConfigDict(extra="forbid")

    pause_at_period_end: bool = Field(
        json_schema_extra=destructive_when_equals(True),
        description=inspect.cleandoc(
            """
        Pause an active subscription at the end of the current period.

        Or cancel a scheduled pause on a subscription set to be paused at
        period end.
        """
        ),
    )
    resumes_at: FutureDatetime | None = Field(
        None,
        description=inspect.cleandoc(
            """
        Date at which the paused subscription should automatically resume.

        If not set, the subscription stays paused until it is resumed manually.
        Must be after the current period end.
        """
        ),
    )


class SubscriptionResume(Schema):
    model_config = ConfigDict(extra="forbid")

    resume: Literal[True] = Field(
        description=(
            "Resume a paused subscription immediately, "
            "starting a new billing period and charging the customer."
        ),
        json_schema_extra=destructive_when_equals(True),
    )


class SubscriptionUpdateClear(Schema):
    model_config = ConfigDict(extra="forbid")

    pending_update: None = Field(
        description="Clear the pending subscription update. Set to null to remove scheduled changes."
    )
    scope: Annotated[
        SubscriptionPendingUpdateScope, Version(starting_from=V2027_01)
    ] = Field(
        SubscriptionPendingUpdateScope.all,
        description=inspect.cleandoc(
            """
            Which part of the pending update to clear.

            * `all`: Clear the whole pending update.
            * `migration`: Clear only the product change a catalog migration scheduled. Seat, unit and discount changes stay scheduled.
            * `changes`: Clear the seat, unit and discount changes, and keep the product change a catalog migration scheduled.
            """
        ),
    )


SubscriptionUpdate = Annotated[
    SubscriptionUpdateBase
    | SubscriptionUpdateSeats
    | SubscriptionUpdateUnits
    | SubscriptionUpdateBillingPeriod
    | SubscriptionCancel
    | SubscriptionRevoke
    | SubscriptionPause
    | SubscriptionResume
    | SubscriptionUpdateClear,
    SetSchemaReference("SubscriptionUpdate"),
]


class SubscriptionChargePreviewProration(Schema):
    """A pending proration adjustment to be billed on the next invoice."""

    label: str = Field(description="Human-readable description of the proration.")
    amount: int = Field(
        description=("Signed amount in cents: positive to charge, negative to credit.")
    )


class SubscriptionChargePreview(Schema):
    """Preview of the next charge for a subscription."""

    base_amount: int = Field(
        description="Base subscription amount in cents (sum of product prices)"
    )
    metered_amount: int = Field(
        description=(
            "Metered usage in cents billed on this invoice. Zero when usage is "
            "billed on its own meter cycle, ending before this invoice."
        )
    )
    proration_amount: int = Field(
        description=(
            "Net pending proration adjustments in cents from mid-period changes "
            "(seat or product changes), to be billed on the next invoice."
        )
    )
    prorations: list[SubscriptionChargePreviewProration] = Field(
        description="Itemized pending proration adjustments to be billed on the next invoice."
    )
    subtotal_amount: int = Field(
        description="Subtotal amount in cents (base + metered + prorations, before discount and tax)"
    )
    discount_amount: int = Field(description="Discount amount in cents")
    net_amount: int = Field(description="Net amount in cents before taxes")
    tax_amount: int = Field(description="Tax amount in cents")
    total_amount: int = Field(
        description="Total amount in cents (net + tax, before applying wallet balance)"
    )
    applied_balance_amount: int = Field(
        description=(
            "Wallet balance applied to this charge in cents: negative when the "
            "customer's account credit reduces the amount due, positive when the "
            "charge clears outstanding debt, zero otherwise."
        )
    )
    due_amount: int = Field(
        description=(
            "Amount actually due in cents: total_amount plus the applied wallet "
            "balance, floored at zero. This is the figure charged today."
        )
    )


class SubscriptionChangePreview(SubscriptionChargePreview):
    """Preview of what a subscription change would cost, without applying it."""

    proration_behavior: SubscriptionProrationBehavior = Field(
        description=(
            "How the change would be billed, resolved from the requested "
            "or organization setting."
        )
    )


class SubscriptionBillingIntervalProduct(IDSchema):
    name: str = Field(description="The name of the product.")


class SubscriptionBillingIntervalGeneration(Schema):
    generation: int = Field(description="The generation number.")
    order_id: UUID4 | None = Field(
        description="The order that billed the usage, or `None` if it's not billed."
    )
    units: float = Field(description="The usage.")
    amount: int = Field(
        description="The usage at the interval's price before credits, in cents."
    )
    status: BillingIntervalGenerationStatus = Field(description="The billing status.")


class SubscriptionBillingIntervalUsageGroup(Schema):
    period_start: datetime = Field(description="The start of the usage.")
    period_end: datetime = Field(description="The end of the usage.")
    units: float = Field(description="The usage across the generations.")
    credited_units: float = Field(
        description=(
            "The credits the group's order applied, or the credits pending for "
            "the next order on the latest unbilled group."
        )
    )
    amount: int = Field(
        description="The group's usage at the interval's price before credits, in cents."
    )
    generations: list[SubscriptionBillingIntervalGeneration] = Field(
        description="The usage by generation and order."
    )


class SubscriptionBillingInterval(IDSchema):
    meter: Meter = Field(description="The meter of the interval.")
    period_start: datetime = Field(description="The start of the interval.")
    period_end: datetime | None = Field(
        description="The end of the interval, or `None` if it's ongoing."
    )
    usage_policy: UsagePolicy = Field(description="How the usage is charged.")
    product: SubscriptionBillingIntervalProduct = Field(
        validation_alias=AliasPath("product_price", "product"),
        description="The product of the interval's price.",
    )
    product_price: ProductPrice = Field(description="The price of the interval.")


class SubscriptionBillingIntervalUsage(Schema):
    interval: SubscriptionBillingInterval = Field(description="The billing interval.")
    groups: list[SubscriptionBillingIntervalUsageGroup] = Field(
        description=(
            "The usage in the interval, grouped by the first generation it belongs to."
        )
    )


class SubscriptionMeterChargePreview(Schema):
    """Preview of the metered usage billed at the end of the current meter cycle."""

    metered_amount: int = Field(description="Metered usage amount in cents.")
    subtotal_amount: int = Field(
        description="Subtotal amount in cents, before discount and tax."
    )
    discount_amount: int = Field(description="Discount amount in cents.")
    net_amount: int = Field(description="Net amount in cents, before taxes.")
    tax_amount: int = Field(description="Tax amount in cents.")
    total_amount: int = Field(
        description="Total amount in cents, before applying the wallet balance."
    )


class SubscriptionCancelPreview(Schema):
    """Preview of the effect of cancelling a subscription right now."""

    stops_collection: bool = Field(
        description=(
            "Whether cancelling now also stops collecting the outstanding payment. "
            "True for a past-due subscription whose organization has no benefit "
            "revocation grace period: cancelling voids the pending order and stops "
            "dunning retries."
        )
    )
    outstanding_amount: int | None = Field(
        description=(
            "Amount in cents still due on the pending order that would be voided, "
            "or null when nothing would be dropped."
        )
    )


class SubscriptionChangeProduct(Schema):
    model_config = ConfigDict(extra="forbid")

    product_id: UUID4 = Field(
        description="Preview a change of the subscription to this product.",
        examples=[PRODUCT_ID_EXAMPLE],
    )
    proration_behavior: ProrationBehaviorSetting | None = Field(
        default=None,
        description=(
            "Determine how to handle the proration billing. "
            "If not provided, will use the default organization setting."
        ),
    )
    discount_id: UUID4 | None = Field(
        default=None,
        description=(
            "Preview the change with this discount applied. "
            "If set to `null`, preview it with the current discount removed."
        ),
    )

    @property
    def discount(self) -> UUID4 | Literal["unset"] | None:
        return _discount_input(self.discount_id, self.model_fields_set)


class SubscriptionChangeSeats(Schema):
    model_config = ConfigDict(extra="forbid")

    seats: Int32 = Field(
        description="Preview a change of the subscription to this number of seats.",
        ge=1,
    )
    proration_behavior: ProrationBehaviorSetting | None = Field(
        default=None,
        description=(
            "Determine how to handle the proration billing. "
            "If not provided, will use the default organization setting."
        ),
    )


class SubscriptionChangeUnits(Schema):
    model_config = ConfigDict(extra="forbid")

    units: Int32 = Field(
        description="Preview a change of the subscription to this number of units.",
        ge=1,
    )
    proration_behavior: ProrationBehaviorSetting | None = Field(
        default=None,
        description=(
            "Determine how to handle the proration billing. "
            "If not provided, will use the default organization setting."
        ),
    )


SubscriptionChange = Annotated[
    SubscriptionChangeProduct | SubscriptionChangeSeats | SubscriptionChangeUnits,
    SetSchemaReference("SubscriptionChange"),
]


class SubscriptionListParams(QuerySchema):
    organization_id: MultipleQueryFilter[OrganizationID] | None = Field(
        None, title="OrganizationID Filter", description="Filter by organization ID."
    )
    product_id: MultipleQueryFilter[ProductID] | None = Field(
        None, title="ProductID Filter", description="Filter by product ID."
    )
    external_product_id: Annotated[
        MultipleQueryFilter[Annotated[str, CatalogReference("products")]] | None,
        Version(starting_from=V2027_01),
    ] = Field(
        None,
        title="ExternalProductID Filter",
        description="Filter by product external ID.",
    )
    customer_id: MultipleQueryFilter[CustomerID] | None = Field(
        None, title="CustomerID Filter", description="Filter by customer ID."
    )
    external_customer_id: MultipleQueryFilter[ExternalCustomerID] | None = Field(
        None,
        title="ExternalCustomerID Filter",
        description="Filter by customer external ID.",
    )
    discount_id: MultipleQueryFilter[DiscountID] | None = Field(
        None, title="DiscountID Filter", description="Filter by discount ID."
    )
    active: bool | None = Field(
        None, description="Filter by active or inactive subscription.", deprecated=True
    )
    status: MultipleQueryFilter[SubscriptionStatus] | None = Field(
        None, title="Status Filter", description="Filter by subscription status."
    )
    cancel_at_period_end: bool | None = Field(
        None,
        description="Filter by subscriptions that are set to cancel at period end.",
    )
    customer_cancellation_reason: (
        MultipleQueryFilter[CustomerCancellationReason] | None
    ) = Field(
        None,
        title="CustomerCancellationReason Filter",
        description="Filter by customer cancellation reason.",
    )
    canceled_at_after: datetime | None = Field(
        None, description="Filter by cancellation date (after or equal to)."
    )
    canceled_at_before: datetime | None = Field(
        None, description="Filter by cancellation date (before or equal to)."
    )
    started_after: datetime | None = Field(
        None, description="Only include subscriptions started after this date."
    )
    started_before: datetime | None = Field(
        None, description="Only include subscriptions started before this date."
    )
    query: Annotated[str | None, Version(starting_from=V2027_01)] = Field(
        None,
        description="Filter by customer name, email or external ID, or a subscription or customer ID.",
    )
    catalog_migration_id: Annotated[
        MultipleQueryFilter[UUID4] | None, Version(starting_from=V2027_01)
    ] = Field(
        None,
        title="CatalogMigrationID Filter",
        description=(
            "Filter by the catalog migration that scheduled the subscription's "
            "product change, whether the change is pending or already applied."
        ),
    )
