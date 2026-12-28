import re
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal, NotRequired, Self

from annotated_types import Len, Predicate
from fastapi import Path
from pydantic import (
    UUID4,
    AfterValidator,
    AliasChoices,
    AwareDatetime,
    Discriminator,
    Field,
    Json,
    WithJsonSchema,
    model_validator,
)
from pydantic.type_adapter import TypeAdapter
from pydantic_core import PydanticCustomError
from pydantic_extra_types.timezone_name import TimeZoneName
from typing_extensions import TypedDict

from polar.customer.schemas.customer import CustomerID
from polar.customer.schemas.customer import CustomerResponse as Customer
from polar.event.system import (
    BalanceCreditOrderMetadata,
    BalanceDisputeMetadata,
    BalanceOrderMetadata,
    BalanceRefundMetadata,
    BenefitGrantMetadata,
    CheckoutCreatedMetadata,
    CustomerCreatedMetadata,
    CustomerDeletedMetadata,
    CustomerUpdatedMetadata,
    MeterCreditedMetadata,
    MeterResetMetadata,
    OrderPaidMetadata,
    OrderRefundedMetadata,
    OrderUnvoidedMetadata,
    OrderVoidedMetadata,
    SubscriptionBillingPeriodUpdatedMetadata,
    SubscriptionCanceledMetadata,
    SubscriptionCreatedMetadata,
    SubscriptionCycledMetadata,
    SubscriptionMigratedMetadata,
    SubscriptionPastDueMetadata,
    SubscriptionPausedMetadata,
    SubscriptionProductUpdatedMetadata,
    SubscriptionReactivatedMetadata,
    SubscriptionReinstatedMetadata,
    SubscriptionResumedMetadata,
    SubscriptionRevokedMetadata,
    SubscriptionSeatsUpdatedMetadata,
    SubscriptionUncanceledMetadata,
    SubscriptionUnitsUpdatedMetadata,
    SubscriptionUpdateClearedMetadata,
    SubscriptionUpdatedMetadata,
)
from polar.event.system import SystemEvent as SystemEventEnum
from polar.event_type.schemas import EventTypeWithStats
from polar.kit.metadata import (
    MAXIMUM_EVENT_NUMERIC_VALUE,
    METADATA_DESCRIPTION,
    EventMetadataValue,
)
from polar.kit.schemas import (
    ClassName,
    IDSchema,
    MultipleQueryFilter,
    Schema,
    SetSchemaReference,
)
from polar.kit.time_queries import TimeInterval
from polar.kit.versioning import (
    DescriptionSuffix,
    MutuallyExclusive,
    QuerySchema,
    Version,
    VersionedJsonSchema,
)
from polar.meter.filter import Filter
from polar.meter.schemas import MeterID
from polar.models.event import EventSource
from polar.organization.schemas import OrganizationID
from polar.version import V2027_01

_NAME_DESCRIPTION = "The name of the event."
_SOURCE_DESCRIPTION = (
    "The source of the event. "
    "`system` events are created by Polar. "
    "`user` events are the one you create through our ingestion API."
)


def default_timestamp_factory() -> datetime:
    return datetime.now(UTC)


# How far the sender's clock may run ahead of ours.
TIMESTAMP_AHEAD_TOLERANCE = timedelta(seconds=5)


def is_past_timestamp(timestamp: datetime) -> datetime:
    # Convert to UTC
    timestamp = timestamp.astimezone(UTC)
    if timestamp > datetime.now(UTC) + TIMESTAMP_AHEAD_TOLERANCE:
        raise ValueError("Timestamp must be in the past.")
    return timestamp


class CostMetadata(TypedDict):
    amount: Annotated[
        Decimal,
        Field(
            description="The amount in cents.",
            max_digits=17,
            decimal_places=12,
        ),
    ]
    currency: Annotated[
        str,
        Field(
            pattern="usd",
            description="The currency. Currently, only `usd` is supported.",
        ),
    ]


class LLMMetadata(TypedDict):
    vendor: Annotated[str, Field(description="The vendor of the event.")]
    model: Annotated[str, Field(description="The model used for the event.")]
    prompt: Annotated[
        str | None,
        Field(default=None, description="The LLM prompt used for the event."),
    ]
    response: Annotated[
        str | None,
        Field(default=None, description="The LLM response used for the event."),
    ]
    input_tokens: Annotated[
        int,
        Field(
            ge=-MAXIMUM_EVENT_NUMERIC_VALUE,
            le=MAXIMUM_EVENT_NUMERIC_VALUE,
            description="The number of LLM input tokens used for the event.",
        ),
    ]
    uncached_input_tokens: Annotated[
        NotRequired[int],
        Version(starting_from=V2027_01),
        Field(
            ge=-MAXIMUM_EVENT_NUMERIC_VALUE,
            le=MAXIMUM_EVENT_NUMERIC_VALUE,
            description=(
                "The number of LLM input tokens neither read from nor written to the cache. "
                "`input_tokens` is the sum of `uncached_input_tokens`, "
                "`cache_read_input_tokens` and `cache_write_input_tokens`."
            ),
        ),
    ]
    cache_read_input_tokens: Annotated[
        NotRequired[int],
        Version(starting_from=V2027_01),
        Field(
            ge=-MAXIMUM_EVENT_NUMERIC_VALUE,
            le=MAXIMUM_EVENT_NUMERIC_VALUE,
            description=(
                "The number of LLM input tokens read from the cache. Part of `input_tokens`. "
                "Replaces the deprecated `cached_input_tokens`."
            ),
        ),
    ]
    cache_write_input_tokens: Annotated[
        NotRequired[int],
        Version(starting_from=V2027_01),
        Field(
            ge=-MAXIMUM_EVENT_NUMERIC_VALUE,
            le=MAXIMUM_EVENT_NUMERIC_VALUE,
            description=(
                "The number of LLM input tokens written to the cache, "
                "with any retention. Part of `input_tokens`."
            ),
        ),
    ]
    cache_write_1h_input_tokens: Annotated[
        NotRequired[int],
        Version(starting_from=V2027_01),
        Field(
            ge=-MAXIMUM_EVENT_NUMERIC_VALUE,
            le=MAXIMUM_EVENT_NUMERIC_VALUE,
            description=(
                "The part of `cache_write_input_tokens` written to the cache "
                "with a 1-hour retention."
            ),
        ),
    ]
    cached_input_tokens: Annotated[
        NotRequired[int],
        VersionedJsonSchema(
            lambda schema: {**schema, "deprecated": True},
            starting_from=V2027_01,
        ),
        Field(
            ge=-MAXIMUM_EVENT_NUMERIC_VALUE,
            le=MAXIMUM_EVENT_NUMERIC_VALUE,
            description="The number of LLM cached tokens that were used for the event.",
        ),
    ]
    output_tokens: Annotated[
        int,
        Field(
            ge=-MAXIMUM_EVENT_NUMERIC_VALUE,
            le=MAXIMUM_EVENT_NUMERIC_VALUE,
            description="The number of LLM output tokens used for the event.",
        ),
    ]
    reasoning_output_tokens: Annotated[
        NotRequired[int],
        Version(starting_from=V2027_01),
        Field(
            ge=-MAXIMUM_EVENT_NUMERIC_VALUE,
            le=MAXIMUM_EVENT_NUMERIC_VALUE,
            description=(
                "The number of LLM reasoning (thinking) tokens used for the event. "
                "Part of `output_tokens`."
            ),
        ),
    ]
    total_tokens: Annotated[
        int,
        Field(
            ge=-MAXIMUM_EVENT_NUMERIC_VALUE,
            le=MAXIMUM_EVENT_NUMERIC_VALUE,
            description="The total number of LLM tokens used for the event.",
        ),
    ]


class EventMetadataInput(  # type: ignore[call-arg]
    TypedDict,
    total=False,
    extra_items=EventMetadataValue,
):
    _cost: CostMetadata
    _llm: LLMMetadata


def metadata_default_factory() -> EventMetadataInput:
    return {}


class EventCreateBase(Schema):
    timestamp: Annotated[
        AwareDatetime,
        AfterValidator(is_past_timestamp),
    ] = Field(
        default_factory=default_timestamp_factory,
        description="The timestamp of the event.",
    )
    name: str = Field(..., max_length=128, description="The name of the event.")
    organization_id: OrganizationID | None = Field(
        default=None,
        description=(
            "The ID of the organization owning the event. "
            "**Required unless you use an organization token.**"
        ),
    )
    external_id: str | None = Field(
        default=None,
        description=(
            "Your unique identifier for this event. "
            "Useful for deduplication and parent-child relationships."
        ),
    )
    parent_id: str | None = Field(
        default=None,
        description=(
            "The ID of the parent event. "
            "Can be either a Polar event ID (UUID) or an external event ID."
        ),
    )
    metadata: EventMetadataInput = Field(
        description=METADATA_DESCRIPTION.format(
            heading=(
                "Key-value object allowing you to store additional information about the event. "
                "Some keys like `_llm` are structured data that are handled specially by Polar."
            )
        ),
        default_factory=metadata_default_factory,
        serialization_alias="user_metadata",
    )


_POLAR_ID_EXCLUSIVE = DescriptionSuffix(
    "Can't be combined with `external_customer_id` or `external_member_id`.",
    starting_from=V2027_01,
)
_EXTERNAL_ID_EXCLUSIVE = DescriptionSuffix(
    "Can't be combined with `customer_id` or `member_id`.",
    starting_from=V2027_01,
)


class EventCreateCustomer(EventCreateBase):
    customer_id: Annotated[UUID4, _POLAR_ID_EXCLUSIVE] = Field(
        description=(
            "ID of the customer in your Polar organization associated with the event."
        )
    )
    member_id: Annotated[UUID4 | None, _POLAR_ID_EXCLUSIVE] = Field(
        default=None,
        description=(
            "ID of the member within the customer's organization "
            "who performed the action. Used for member-level attribution in B2B."
        ),
    )


class EventCreateExternalCustomer(EventCreateBase):
    external_customer_id: Annotated[str, _EXTERNAL_ID_EXCLUSIVE] = Field(
        description="ID of the customer in your system associated with the event."
    )
    external_member_id: Annotated[str | None, _EXTERNAL_ID_EXCLUSIVE] = Field(
        default=None,
        description=(
            "ID of the member in your system within the customer's organization "
            "who performed the action. Used for member-level attribution in B2B."
        ),
    )


EventCreate = EventCreateCustomer | EventCreateExternalCustomer


class EventsIngest(Schema):
    events: list[
        Annotated[
            EventCreate,
            MutuallyExclusive(
                ("customer_id", "member_id"),
                ("external_customer_id", "external_member_id"),
                starting_from=V2027_01,
            ),
        ]
    ] = Field(description="List of events to ingest.")


class EventsIngestResponse(Schema):
    inserted: int = Field(description="Number of events inserted.")
    duplicates: int = Field(
        default=0, description="Number of duplicate events skipped."
    )


class BaseEvent(IDSchema):
    timestamp: datetime = Field(description="The timestamp of the event.")
    organization_id: OrganizationID = Field(
        description="The ID of the organization owning the event."
    )
    customer_id: UUID4 | None = Field(
        description=(
            "ID of the customer in your Polar organization associated with the event."
        )
    )
    customer: Customer | None = Field(
        description="The customer associated with the event."
    )
    external_customer_id: str | None = Field(
        description="ID of the customer in your system associated with the event."
    )
    member_id: UUID4 | None = Field(
        default=None,
        description=(
            "ID of the member within the customer's organization "
            "who performed the action inside B2B."
        ),
    )
    external_member_id: str | None = Field(
        default=None,
        description=(
            "ID of the member in your system within the customer's organization "
            "who performed the action inside B2B."
        ),
    )
    child_count: int = Field(
        default=0, description="Number of direct child events linked to this event."
    )
    parent_id: UUID4 | None = Field(
        default=None,
        description="The ID of the parent event.",
    )
    label: str = Field(description="Human readable label of the event type.")


class SystemEventBase(BaseEvent):
    """An event created by Polar."""

    source: Literal[EventSource.system] = Field(description=_SOURCE_DESCRIPTION)


class MeterCreditEvent(SystemEventBase):
    """An event created by Polar when credits are added to a customer meter."""

    name: Literal[SystemEventEnum.meter_credited] = Field(description=_NAME_DESCRIPTION)
    metadata: MeterCreditedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class MeterResetEvent(SystemEventBase):
    """An event created by Polar when a customer meter is reset."""

    name: Literal[SystemEventEnum.meter_reset] = Field(description=_NAME_DESCRIPTION)
    metadata: MeterResetMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class BenefitGrantedEvent(SystemEventBase):
    """An event created by Polar when a benefit is granted to a customer."""

    name: Literal[SystemEventEnum.benefit_granted] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: BenefitGrantMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class BenefitCycledEvent(SystemEventBase):
    """An event created by Polar when a benefit is cycled."""

    name: Literal[SystemEventEnum.benefit_cycled] = Field(description=_NAME_DESCRIPTION)
    metadata: BenefitGrantMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class BenefitUpdatedEvent(SystemEventBase):
    """An event created by Polar when a benefit is updated."""

    name: Literal[SystemEventEnum.benefit_updated] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: BenefitGrantMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class BenefitRevokedEvent(SystemEventBase):
    """An event created by Polar when a benefit is revoked from a customer."""

    name: Literal[SystemEventEnum.benefit_revoked] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: BenefitGrantMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class BenefitManuallyGrantedEvent(SystemEventBase):
    """An event created by Polar when a benefit grant is created manually."""

    name: Literal[SystemEventEnum.benefit_manually_granted] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: BenefitGrantMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class BenefitManuallyRevokedEvent(SystemEventBase):
    """An event created by Polar when a benefit grant is manually revoked."""

    name: Literal[SystemEventEnum.benefit_manually_revoked] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: BenefitGrantMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class BenefitUnrevokedEvent(SystemEventBase):
    """An event created by Polar when a manual revocation is cleared."""

    name: Literal[SystemEventEnum.benefit_unrevoked] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: BenefitGrantMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionCreatedEvent(SystemEventBase):
    """An event created by Polar when a subscription is created."""

    name: Literal[SystemEventEnum.subscription_created] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionCreatedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionUpdatedEvent(SystemEventBase):
    """An event created by Polar when a subscription is updated."""

    name: Literal[SystemEventEnum.subscription_updated] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionUpdatedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionCycledEvent(SystemEventBase):
    """An event created by Polar when a subscription is cycled."""

    name: Literal[SystemEventEnum.subscription_cycled] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionCycledMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionCanceledEvent(SystemEventBase):
    """An event created by Polar when a subscription is canceled."""

    name: Literal[SystemEventEnum.subscription_canceled] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionCanceledMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionRevokedEvent(SystemEventBase):
    """An event created by Polar when a subscription is revoked from a customer."""

    name: Literal[SystemEventEnum.subscription_revoked] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionRevokedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionUncanceledEvent(SystemEventBase):
    """An event created by Polar when a subscription cancellation is reversed."""

    name: Literal[SystemEventEnum.subscription_uncanceled] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionUncanceledMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionPastDueEvent(SystemEventBase):
    """An event created by Polar when a subscription becomes past due."""

    name: Literal[SystemEventEnum.subscription_past_due] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionPastDueMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionReactivatedEvent(SystemEventBase):
    """An event created by Polar when a past due subscription is recovered."""

    name: Literal[SystemEventEnum.subscription_reactivated] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionReactivatedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionReinstatedEvent(SystemEventBase):
    """An event created by Polar when a canceled subscription is reinstated."""

    name: Literal[SystemEventEnum.subscription_reinstated] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionReinstatedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionPausedEvent(SystemEventBase):
    """An event created by Polar when a subscription is paused."""

    name: Literal[SystemEventEnum.subscription_paused] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionPausedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionResumedEvent(SystemEventBase):
    """An event created by Polar when a paused subscription is resumed."""

    name: Literal[SystemEventEnum.subscription_resumed] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionResumedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionMigratedEvent(SystemEventBase):
    """An event created by Polar when a subscription is migrated to Polar."""

    name: Literal[SystemEventEnum.subscription_migrated] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionMigratedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionProductUpdatedEvent(SystemEventBase):
    """An event created by Polar when a subscription changes the product."""

    name: Literal[SystemEventEnum.subscription_product_updated] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionProductUpdatedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionSeatsUpdatedEvent(SystemEventBase):
    """An event created by Polar when a the seats on a subscription is changed."""

    name: Literal[SystemEventEnum.subscription_seats_updated] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionSeatsUpdatedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionUnitsUpdatedEvent(SystemEventBase):
    """An event created by Polar when the units on a subscription are changed."""

    name: Literal[SystemEventEnum.subscription_units_updated] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionUnitsUpdatedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionUpdateClearedEvent(SystemEventBase):
    """An event created by Polar when a pending subscription update is cleared without being applied."""

    name: Literal[SystemEventEnum.subscription_update_cleared] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionUpdateClearedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class SubscriptionBillingPeriodUpdatedEvent(SystemEventBase):
    """An event created by Polar when a subscription billing period is updated."""

    name: Literal[SystemEventEnum.subscription_billing_period_updated] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: SubscriptionBillingPeriodUpdatedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class OrderPaidEvent(SystemEventBase):
    """An event created by Polar when an order is paid."""

    name: Literal[SystemEventEnum.order_paid] = Field(description=_NAME_DESCRIPTION)
    metadata: OrderPaidMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class CustomerCreatedEvent(SystemEventBase):
    """An event created by Polar when a customer is created."""

    name: Literal[SystemEventEnum.customer_created] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: CustomerCreatedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class OrderRefundedEvent(SystemEventBase):
    """An event created by Polar when an order is refunded."""

    name: Literal[SystemEventEnum.order_refunded] = Field(description=_NAME_DESCRIPTION)
    metadata: OrderRefundedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class OrderVoidedEvent(SystemEventBase):
    """An event created by Polar when an order is voided."""

    name: Literal[SystemEventEnum.order_voided] = Field(description=_NAME_DESCRIPTION)
    metadata: OrderVoidedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class OrderUnvoidedEvent(SystemEventBase):
    """An event created by Polar when an order is unvoided."""

    name: Literal[SystemEventEnum.order_unvoided] = Field(description=_NAME_DESCRIPTION)
    metadata: OrderUnvoidedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class CheckoutCreatedEvent(SystemEventBase):
    """An event created by Polar when a checkout is created."""

    name: Literal[SystemEventEnum.checkout_created] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: CheckoutCreatedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class CustomerUpdatedEvent(SystemEventBase):
    """An event created by Polar when a customer is updated."""

    name: Literal[SystemEventEnum.customer_updated] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: CustomerUpdatedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class CustomerDeletedEvent(SystemEventBase):
    """An event created by Polar when a customer is deleted."""

    name: Literal[SystemEventEnum.customer_deleted] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: CustomerDeletedMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class BalanceOrderEvent(SystemEventBase):
    """An event created by Polar when an order is paid."""

    name: Literal[SystemEventEnum.balance_order] = Field(description=_NAME_DESCRIPTION)
    metadata: BalanceOrderMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class BalanceCreditOrderEvent(SystemEventBase):
    """An event created by Polar when an order is paid via customer balance."""

    name: Literal[SystemEventEnum.balance_credit_order] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: BalanceCreditOrderMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class BalanceRefundEvent(SystemEventBase):
    """An event created by Polar when an order is refunded."""

    name: Literal[SystemEventEnum.balance_refund] = Field(description=_NAME_DESCRIPTION)
    metadata: BalanceRefundMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class BalanceRefundReversalEvent(SystemEventBase):
    """An event created by Polar when a refund is reverted."""

    name: Literal[SystemEventEnum.balance_refund_reversal] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: BalanceRefundMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class BalanceDisputeEvent(SystemEventBase):
    """An event created by Polar when an order is disputed."""

    name: Literal[SystemEventEnum.balance_dispute] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: BalanceDisputeMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


class BalanceDisputeReversalEvent(SystemEventBase):
    """An event created by Polar when a dispute is won and funds are reinstated."""

    name: Literal[SystemEventEnum.balance_dispute_reversal] = Field(
        description=_NAME_DESCRIPTION
    )
    metadata: BalanceDisputeMetadata = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


SystemEvent = Annotated[
    MeterCreditEvent
    | MeterResetEvent
    | BenefitGrantedEvent
    | BenefitCycledEvent
    | BenefitUpdatedEvent
    | BenefitRevokedEvent
    | Annotated[BenefitManuallyGrantedEvent, Version(starting_from=V2027_01)]
    | Annotated[BenefitManuallyRevokedEvent, Version(starting_from=V2027_01)]
    | Annotated[BenefitUnrevokedEvent, Version(starting_from=V2027_01)]
    | SubscriptionCreatedEvent
    | SubscriptionUpdatedEvent
    | SubscriptionCycledEvent
    | SubscriptionCanceledEvent
    | SubscriptionRevokedEvent
    | SubscriptionPastDueEvent
    | SubscriptionReactivatedEvent
    | SubscriptionReinstatedEvent
    | SubscriptionPausedEvent
    | SubscriptionResumedEvent
    | SubscriptionMigratedEvent
    | SubscriptionUncanceledEvent
    | SubscriptionProductUpdatedEvent
    | SubscriptionSeatsUpdatedEvent
    | SubscriptionUnitsUpdatedEvent
    | SubscriptionBillingPeriodUpdatedEvent
    | SubscriptionUpdateClearedEvent
    | OrderPaidEvent
    | OrderRefundedEvent
    | OrderVoidedEvent
    | OrderUnvoidedEvent
    | CheckoutCreatedEvent
    | CustomerCreatedEvent
    | CustomerUpdatedEvent
    | CustomerDeletedEvent
    | BalanceOrderEvent
    | BalanceCreditOrderEvent
    | BalanceRefundEvent
    | BalanceRefundReversalEvent
    | BalanceDisputeEvent
    | BalanceDisputeReversalEvent,
    Discriminator("name"),
    SetSchemaReference("SystemEvent"),
    ClassName("SystemEvent"),
]


class EventMetadataOutput(  # type: ignore[call-arg]
    TypedDict,
    total=False,
    extra_items=str | int | float | bool,
):
    _cost: CostMetadata
    _llm: LLMMetadata


class UserEvent(BaseEvent):
    """An event you created through the ingestion API."""

    name: str = Field(description=_NAME_DESCRIPTION)
    source: Literal[EventSource.user] = Field(description=_SOURCE_DESCRIPTION)
    metadata: EventMetadataOutput = Field(
        validation_alias=AliasChoices("user_metadata", "metadata")
    )


Event = Annotated[
    SystemEvent | UserEvent,
    Discriminator("source"),
    SetSchemaReference("Event"),
    ClassName("Event"),
]

EventTypeAdapter: TypeAdapter[Event] = TypeAdapter(Event)


class EventName(Schema):
    name: str = Field(description="The name of the event.")
    label: str = Field(description="Human readable label of the event.")
    source: EventSource = Field(description=_SOURCE_DESCRIPTION)
    occurrences: int = Field(description="Number of times the event has occurred.")
    first_seen: datetime = Field(description="The first time the event occurred.")
    last_seen: datetime = Field(description="The last time the event occurred.")


class EventStatistics(Schema):
    """Aggregate statistics for events grouped by root event name."""

    name: str = Field(description="The name of the root event.")
    label: str = Field(description="The label of the event type.")
    event_type_id: UUID4 = Field(description="The ID of the event type")
    occurrences: int = Field(
        description="Number of root events with this name (i.e., number of traces)."
    )
    customers: int = Field(
        description="Number of distinct customers associated with events."
    )
    totals: dict[str, Decimal] = Field(
        description="Sum of each field across all events in all hierarchies.",
        default_factory=dict,
    )
    averages: dict[str, Decimal] = Field(
        description="Average of per-hierarchy totals (i.e., average cost per trace).",
        default_factory=dict,
    )
    p10: dict[str, Decimal] = Field(
        description="10th percentile of per-hierarchy totals.",
        default_factory=dict,
    )
    p90: dict[str, Decimal] = Field(
        description="90th percentile of per-hierarchy totals.",
        default_factory=dict,
    )
    p99: dict[str, Decimal] = Field(
        description="99th percentile of per-hierarchy totals.",
        default_factory=dict,
    )


class StatisticsPeriod(Schema):
    """Event statistics for a single time period."""

    timestamp: AwareDatetime = Field(description="Period timestamp")
    period_start: AwareDatetime = Field(description="Period start (inclusive)")
    period_end: AwareDatetime = Field(description="Period end (exclusive)")
    stats: list[EventStatistics] = Field(
        description="Stats grouped by event name for this period"
    )


class ListStatisticsTimeseries(Schema):
    """Event statistics timeseries."""

    periods: list[StatisticsPeriod] = Field(description="Stats for each time period.")
    totals: list[EventStatistics] = Field(
        description="Overall stats across all periods."
    )


class PropertyGroupStat(Schema):
    """Aggregate statistics for events grouped by a metadata property value."""

    value: str = Field(description="The property value.")
    occurrences: int = Field(description="Number of events with this property value.")
    customers: int = Field(
        description="Number of distinct customers associated with these events."
    )
    totals: dict[str, Decimal] = Field(
        description="Sum of each aggregate field across all matching events.",
        default_factory=dict,
    )


class ListPropertyGroupStats(Schema):
    """Event statistics grouped by a metadata property."""

    items: list[PropertyGroupStat] = Field(
        description="Stats grouped by property value, ordered by first aggregate field descending."
    )


class CustomerStat(Schema):
    """Aggregated statistics for a single customer across all their root events."""

    customer_id: UUID4 | None = Field(description="Polar customer ID.")
    external_customer_id: str | None = Field(description="External customer ID.")
    name: str | None = Field(description="Customer name.", default=None)
    email: str | None = Field(description="Customer email.", default=None)
    occurrences: int = Field(description="Number of root events for this customer.")
    totals: dict[str, Decimal] = Field(
        description="Aggregated totals per requested field.",
        default_factory=dict,
    )
    share: Decimal = Field(
        description="This customer's share of the total cost across all customers (0–1).",
        default=Decimal(0),
    )


class ListCustomerStats(Schema):
    """Customer ranking by an aggregate field."""

    items: list[CustomerStat] = Field(
        description="Customers ordered by the primary aggregate field descending."
    )


class VarianceEvent(Schema):
    """A root event whose aggregate value is at or above the p99 for its event name."""

    event_id: UUID4 = Field(description="The root event ID.")
    name: str = Field(description="The event name.")
    customer_id: UUID4 | None = Field(description="Polar customer ID.")
    external_customer_id: str | None = Field(description="External customer ID.")
    timestamp: AwareDatetime = Field(description="Timestamp of the root event.")
    values: dict[str, Decimal] = Field(
        description="Aggregate totals for this trace.",
        default_factory=dict,
    )
    averages: dict[str, Decimal] = Field(
        description="Average per-trace value for this event name.",
        default_factory=dict,
    )
    p99: dict[str, Decimal] = Field(
        description="p99 per-trace value for this event name.",
        default_factory=dict,
    )


class ListVarianceEvents(Schema):
    """Root events with values at or above p99 for their event name."""

    items: list[VarianceEvent] = Field(
        description="Outlier events ordered by value descending."
    )


EventID = Annotated[UUID4, Path(description="The event ID.")]


_aggregate_field_regex = re.compile(r"^[a-zA-Z0-9_.]+$")


def _validate_aggregate_field(value: str) -> bool:
    return _aggregate_field_regex.match(value) is not None


type AggregateField = Annotated[
    str, Len(min_length=1, max_length=255), Predicate(_validate_aggregate_field)
]


# Keep the JSON-encoded query parameter a string in generated clients.
EventQueryFilter = Annotated[Json[Filter], WithJsonSchema({"type": "string"})]


class EventSearchParams(QuerySchema):
    organization_id: MultipleQueryFilter[OrganizationID] | None = Field(
        None, title="OrganizationID Filter", description="Filter by organization ID."
    )
    query: str | None = Field(
        None, min_length=3, title="Query", description="Query to filter events."
    )

    @model_validator(mode="after")
    def validate_search_query(self) -> Self:
        if self.query is None:
            return self
        if self.organization_id is None:
            raise PydanticCustomError(
                "value_error",
                "Query is only supported when organization_id is provided.",
            )
        return self


class EventListParams(EventSearchParams):
    filter: EventQueryFilter | None = Field(
        None,
        description=(
            "Filter events following filter clauses. "
            "JSON string following the same schema a meter filter clause. "
        ),
    )
    start_timestamp: AwareDatetime | None = Field(
        None, description="Filter events after this timestamp."
    )
    end_timestamp: AwareDatetime | None = Field(
        None, description="Filter events before this timestamp."
    )
    customer_id: MultipleQueryFilter[CustomerID] | None = Field(
        None, title="CustomerID Filter", description="Filter by customer ID."
    )
    external_customer_id: MultipleQueryFilter[str] | None = Field(
        None,
        title="ExternalCustomerID Filter",
        description="Filter by external customer ID.",
    )
    meter_id: MeterID | None = Field(
        None, title="MeterID Filter", description="Filter by a meter filter clause."
    )
    name: MultipleQueryFilter[str] | None = Field(
        None, title="Name Filter", description="Filter by event name."
    )
    source: MultipleQueryFilter[EventSource] | None = Field(
        None, title="Source Filter", description="Filter by event source."
    )
    parent_id: EventID | None = Field(
        None,
        description="When combined with depth, use this event as the anchor instead of root events.",
    )
    depth: int | None = Field(
        None,
        ge=0,
        le=5,
        description="Fetch descendants up to this depth. When set: 0=root events only, 1=roots+children, etc. Max 5. When not set, returns all events.",
    )


class EventTypeStatisticsParams(EventSearchParams):
    filter: EventQueryFilter | None = Field(
        None,
        description=(
            "Filter events following filter clauses. "
            "JSON string following the same schema a meter filter clause. "
        ),
    )
    start_timestamp: AwareDatetime | None = Field(
        None, description="Filter events after this timestamp."
    )
    end_timestamp: AwareDatetime | None = Field(
        None, description="Filter events before this timestamp."
    )
    customer_id: MultipleQueryFilter[CustomerID] | None = Field(
        None, title="CustomerID Filter", description="Filter by customer ID."
    )
    external_customer_id: MultipleQueryFilter[str] | None = Field(
        None,
        title="ExternalCustomerID Filter",
        description="Filter by external customer ID.",
    )
    source: MultipleQueryFilter[EventSource] | None = Field(
        None, title="Source Filter", description="Filter by event source."
    )


class EventHistogramParams(EventTypeStatisticsParams):
    start_timestamp: AwareDatetime = Field(
        ..., description="Start of the histogram, inclusive."
    )
    end_timestamp: AwareDatetime = Field(
        ..., description="End of the histogram, exclusive."
    )
    name: MultipleQueryFilter[str] | None = Field(
        None, title="Name Filter", description="Filter by event name."
    )
    meter_id: MeterID | None = Field(
        None, title="MeterID Filter", description="Filter by a meter filter clause."
    )


class EventHistogramBucket(Schema):
    start: AwareDatetime = Field(description="Bucket start (inclusive).")
    end: AwareDatetime = Field(description="Bucket end (exclusive).")
    count: int = Field(description="Number of matching events in the bucket.")


class EventHistogram(Schema):
    interval_seconds: int = Field(description="Length of each bucket in seconds.")
    buckets: Sequence[EventHistogramBucket] = Field(
        description="Consecutive buckets covering the requested range."
    )


class ListEventTypeStatistics(Schema):
    items: Sequence[EventTypeWithStats] = Field(
        description="Event types with the number of matching events, most frequent first."
    )


class EventStatisticsParams(QuerySchema):
    start_date: date = Field(..., description="Start date.")
    end_date: date = Field(..., description="End date.")
    timezone: TimeZoneName = Field(
        default=TimeZoneName("UTC"),
        description="Timezone to use for the dates. Default is UTC.",
    )
    organization_id: MultipleQueryFilter[OrganizationID] | None = Field(
        None, title="OrganizationID Filter", description="Filter by organization ID."
    )
    customer_id: MultipleQueryFilter[CustomerID] | None = Field(
        None, title="CustomerID Filter", description="Filter by customer ID."
    )
    external_customer_id: MultipleQueryFilter[str] | None = Field(
        None,
        title="ExternalCustomerID Filter",
        description="Filter by external customer ID.",
    )
    aggregate_fields: Sequence[AggregateField] = Field(
        default=["_cost.amount"],
        description="Metadata field paths to aggregate.",
    )
    limit: int = Field(default=200, le=1000)


class EventStatisticsByPropertyParams(EventStatisticsParams):
    property: AggregateField = Field(
        ...,
        description="Metadata property path to group by (e.g., _llm.model, _llm.vendor).",
    )


class EventStatisticsByVarianceParams(EventStatisticsParams):
    name: MultipleQueryFilter[str] | None = Field(
        None, title="Name Filter", description="Filter by event name."
    )
    limit: int = Field(default=100, le=1000)


class EventListStatisticsTimeseriesParams(EventSearchParams):
    start_date: date = Field(
        ...,
        description="Start date.",
    )
    end_date: date = Field(..., description="End date.")
    timezone: TimeZoneName = Field(
        default=TimeZoneName("UTC"),
        description="Timezone to use for the dates. Default is UTC.",
    )
    interval: TimeInterval = Field(..., description="Interval between two dates.")
    filter: EventQueryFilter | None = Field(
        None,
        description=(
            "Filter events following filter clauses. "
            "JSON string following the same schema a meter filter clause. "
        ),
    )
    customer_id: MultipleQueryFilter[CustomerID] | None = Field(
        None, title="CustomerID Filter", description="Filter by customer ID."
    )
    external_customer_id: MultipleQueryFilter[str] | None = Field(
        None,
        title="ExternalCustomerID Filter",
        description="Filter by external customer ID.",
    )
    meter_id: MeterID | None = Field(
        None, title="MeterID Filter", description="Filter by a meter filter clause."
    )
    name: MultipleQueryFilter[str] | None = Field(
        None, title="Name Filter", description="Filter by event name."
    )
    source: MultipleQueryFilter[EventSource] | None = Field(
        None, title="Source Filter", description="Filter by event source."
    )
    event_type_id: UUID4 | None = Field(
        None,
        title="Event Type ID Filter",
        description="Filter by event type ID.",
    )
    aggregate_fields: Sequence[AggregateField] = Field(
        default=["_cost.amount"],
        description="Metadata field paths to aggregate (e.g., '_cost.amount', 'duration_ns'). Use dot notation for nested fields.",
    )


class EventListNamesParams(QuerySchema):
    organization_id: MultipleQueryFilter[OrganizationID] | None = Field(
        None, title="OrganizationID Filter", description="Filter by organization ID."
    )
    customer_id: MultipleQueryFilter[CustomerID] | None = Field(
        None, title="CustomerID Filter", description="Filter by customer ID."
    )
    external_customer_id: MultipleQueryFilter[str] | None = Field(
        None,
        title="ExternalCustomerID Filter",
        description="Filter by external customer ID.",
    )
    source: MultipleQueryFilter[EventSource] | None = Field(
        None, title="Source Filter", description="Filter by event source."
    )
    query: str | None = Field(
        None, title="Query", description="Query to filter event names."
    )
