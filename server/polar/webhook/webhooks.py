import inspect
import json
import typing
from collections.abc import Sequence
from datetime import datetime, timedelta
from inspect import Parameter, Signature
from typing import (
    Annotated,
    Any,
    ClassVar,
    Literal,
    assert_never,
    get_args,
    get_origin,
)
from uuid import UUID

from babel.dates import format_date
from fastapi.routing import APIRoute
from makefun import with_signature
from pydantic import (
    Discriminator,
    Field,
    GetJsonSchemaHandler,
    TypeAdapter,
)
from pydantic.json_schema import JsonSchemaValue, SkipJsonSchema
from pydantic_core import core_schema as cs

from polar.benefit.schemas import Benefit as BenefitSchema
from polar.benefit.schemas import BenefitGrantWebhook
from polar.checkout.schemas import Checkout as CheckoutSchema
from polar.customer.schemas.customer import CustomerBase
from polar.customer.schemas.customer import CustomerResponse as CustomerSchema
from polar.customer.schemas.state import CustomerState as CustomerStateSchema
from polar.customer_seat.schemas import CustomerSeat as CustomerSeatSchema
from polar.discount.schemas import Discount as DiscountSchema
from polar.dispute.schemas import Dispute as DisputeSchema
from polar.exceptions import PolarError
from polar.integrations.discord.webhook import (
    DiscordEmbedField,
    DiscordPayload,
    get_branded_discord_embed,
)
from polar.integrations.slack.payload import (
    SlackPayload,
    SlackText,
    escape_slack_text,
    get_branded_slack_payload,
)
from polar.kit.currency import format_currency
from polar.kit.schemas import IDSchema, Schema
from polar.kit.utils import generate_uuid
from polar.kit.versioning import APIVersion, Version, api_version_context
from polar.member.schemas import Member as MemberSchema
from polar.models import (
    Benefit,
    BenefitGrant,
    Checkout,
    Customer,
    CustomerSeat,
    Discount,
    Dispute,
    Member,
    Order,
    Organization,
    Product,
    Refund,
    Subscription,
    User,
)
from polar.models.order import OrderStatus
from polar.models.subscription import SubscriptionStatus
from polar.models.webhook_endpoint import WebhookEventType, WebhookFormat
from polar.order.schemas import Order as OrderSchema
from polar.organization.schemas import Organization as OrganizationSchema
from polar.product.schemas import Product as ProductSchema
from polar.refund.schemas import Refund as RefundSchema
from polar.subscription.schemas import Subscription as SubscriptionSchema
from polar.version import V2027_01

WebhookTypeObject = (
    tuple[Literal[WebhookEventType.checkout_created], Checkout]
    | tuple[Literal[WebhookEventType.checkout_updated], Checkout]
    | tuple[Literal[WebhookEventType.checkout_expired], Checkout]
    | tuple[Literal[WebhookEventType.customer_created], Customer]
    | tuple[Literal[WebhookEventType.customer_updated], Customer]
    | tuple[Literal[WebhookEventType.customer_deleted], Customer]
    | tuple[Literal[WebhookEventType.customer_state_changed], CustomerStateSchema]
    | tuple[Literal[WebhookEventType.customer_seat_assigned], CustomerSeat]
    | tuple[Literal[WebhookEventType.customer_seat_claimed], CustomerSeat]
    | tuple[Literal[WebhookEventType.customer_seat_revoked], CustomerSeat]
    | tuple[Literal[WebhookEventType.member_created], Member]
    | tuple[Literal[WebhookEventType.member_updated], Member]
    | tuple[Literal[WebhookEventType.member_deleted], Member]
    | tuple[Literal[WebhookEventType.order_created], Order]
    | tuple[Literal[WebhookEventType.order_updated], Order]
    | tuple[Literal[WebhookEventType.order_paid], Order]
    | tuple[Literal[WebhookEventType.order_refunded], Order]
    | tuple[Literal[WebhookEventType.subscription_created], Subscription]
    | tuple[Literal[WebhookEventType.subscription_updated], Subscription]
    | tuple[Literal[WebhookEventType.subscription_active], Subscription]
    | tuple[Literal[WebhookEventType.subscription_canceled], Subscription]
    | tuple[Literal[WebhookEventType.subscription_revoked], Subscription]
    | tuple[Literal[WebhookEventType.subscription_uncanceled], Subscription]
    | tuple[Literal[WebhookEventType.subscription_cycled], Subscription]
    | tuple[Literal[WebhookEventType.subscription_past_due], Subscription]
    | tuple[Literal[WebhookEventType.subscription_migrated], Subscription]
    | tuple[Literal[WebhookEventType.refund_created], Refund]
    | tuple[Literal[WebhookEventType.refund_updated], Refund]
    | tuple[Literal[WebhookEventType.dispute_created], Dispute]
    | tuple[Literal[WebhookEventType.dispute_updated], Dispute]
    | tuple[Literal[WebhookEventType.product_created], Product]
    | tuple[Literal[WebhookEventType.product_updated], Product]
    | tuple[Literal[WebhookEventType.discount_created], Discount]
    | tuple[Literal[WebhookEventType.discount_updated], Discount]
    | tuple[Literal[WebhookEventType.discount_deleted], Discount]
    | tuple[Literal[WebhookEventType.organization_updated], Organization]
    | tuple[Literal[WebhookEventType.benefit_created], Benefit]
    | tuple[Literal[WebhookEventType.benefit_updated], Benefit]
    | tuple[Literal[WebhookEventType.benefit_grant_created], BenefitGrant]
    | tuple[Literal[WebhookEventType.benefit_grant_updated], BenefitGrant]
    | tuple[Literal[WebhookEventType.benefit_grant_cycled], BenefitGrant]
    | tuple[Literal[WebhookEventType.benefit_grant_revoked], BenefitGrant]
)


class UnsupportedTarget(PolarError):
    def __init__(
        self,
        target: User | Organization,
        schema: type["BaseWebhookPayload"],
        format: WebhookFormat,
    ) -> None:
        self.target = target
        self.format = format
        message = f"{schema.__name__} payload does not support target {type(target).__name__} for format {format}"
        super().__init__(message)


class SkipEvent(PolarError):
    def __init__(self, event: WebhookEventType, format: WebhookFormat) -> None:
        self.event = event
        self.format = format
        message = f"Skipping event {event} for format {format}"
        super().__init__(message)


CANCELLATION_COMMENT_MAX_LENGTH = 1000
PENDING_UPDATE_NOTIFICATION_WINDOW = timedelta(minutes=1)


def get_discord_customer_field(customer: CustomerBase) -> DiscordEmbedField:
    lines = [line for line in (customer.name, customer.email) if line]
    return {"name": "Customer", "value": "\n".join(lines) or "Team Customer"}


def get_slack_customer_field(customer: CustomerBase) -> SlackText:
    lines = [
        escape_slack_text(line) for line in (customer.name, customer.email) if line
    ]
    value = "\n".join(lines) or "Team Customer"
    return {"type": "mrkdwn", "text": f"*Customer*\n{value}"}


class BaseWebhookPayload(Schema):
    event_id: Annotated[UUID, Version(starting_from=V2027_01)] = Field(
        default_factory=generate_uuid,
        description="The ID of the event. Use it to discard duplicate deliveries.",
    )
    type: WebhookEventType
    timestamp: datetime
    api_version: APIVersion
    data: IDSchema

    def get_payload(self, format: WebhookFormat, target: User | Organization) -> str:
        match format:
            case WebhookFormat.raw:
                return self.get_raw_payload()
            case WebhookFormat.discord:
                return self.get_discord_payload(target)
            case WebhookFormat.slack:
                return self.get_slack_payload(target)
            case WebhookFormat.mcp:
                return self.get_mcp_payload()
            case _:
                assert_never(format)

    def get_raw_payload(self) -> str:
        with api_version_context(self.api_version):
            return self.model_dump_json()

    def get_mcp_payload(self) -> str:
        with api_version_context(self.api_version):
            data = self.model_dump(mode="json")["data"]
        return json.dumps(
            {
                "eventId": str(self.event_id),
                "name": self.type,
                "timestamp": self.timestamp.isoformat(),
                "data": data,
                "cursor": None,
            }
        )

    def get_discord_payload(self, target: User | Organization) -> str:
        # Generic Discord payload, override in subclasses for more specific payloads
        fields: list[DiscordEmbedField] = [
            {"name": "Object", "value": str(self.data.id)},
        ]
        if isinstance(target, User):
            fields.append({"name": "User", "value": target.email})
        elif isinstance(target, Organization):
            fields.append({"name": "Organization", "value": target.name})

        payload: DiscordPayload = {
            "content": self.type,
            "embeds": [
                get_branded_discord_embed(
                    {
                        "title": self.type,
                        "description": self.type,
                        "fields": fields,
                    }
                )
            ],
        }

        return json.dumps(payload)

    def get_slack_payload(self, target: User | Organization) -> str:
        # Generic Slack payload, override in subclasses for more specific payloads
        fields: list[SlackText] = [
            {"type": "mrkdwn", "text": f"*Object*\n{self.data.id}"},
        ]
        if isinstance(target, User):
            fields.append({"type": "mrkdwn", "text": f"*User*\n{target.email}"})
        elif isinstance(target, Organization):
            fields.append({"type": "mrkdwn", "text": f"*Organization*\n{target.name}"})

        payload: SlackPayload = get_branded_slack_payload(
            {
                "text": self.type,
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": self.type,
                        },
                        "fields": fields,
                    }
                ],
            }
        )

        return json.dumps(payload)

    @classmethod
    def __get_pydantic_json_schema__(
        cls, core_schema: cs.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        json_schema = super().__get_pydantic_json_schema__(core_schema, handler)

        # Force the example of the `type` field to be the event type literal value
        type_field_annotation = cls.model_fields["type"].annotation
        if get_origin(type_field_annotation) is Literal:
            literal_value = get_args(type_field_annotation)[0]
            json_schema["properties"]["type"]["examples"] = [literal_value]

        return json_schema


class WebhookCheckoutCreatedPayload(BaseWebhookPayload):
    """
    Sent when a new checkout is created.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.checkout_created]
    data: CheckoutSchema


class WebhookCheckoutUpdatedPayload(BaseWebhookPayload):
    """
    Sent when a checkout is updated.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.checkout_updated]
    data: CheckoutSchema


class WebhookCheckoutExpiredPayload(BaseWebhookPayload):
    """
    Sent when a checkout expires.

    This event fires when a checkout reaches its expiration time without being completed.
    Developers can use this to send reminder emails or track checkout abandonment.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.checkout_expired]
    data: CheckoutSchema


class WebhookCustomerCreatedPayload(BaseWebhookPayload):
    """
    Sent when a new customer is created.

    A customer can be created:

    * After a successful checkout.
    * Programmatically via the API.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.customer_created]
    data: CustomerSchema


class WebhookCustomerUpdatedPayload(BaseWebhookPayload):
    """
    Sent when a customer is updated.

    This event is fired when the customer details are updated.

    If you want to be notified when a customer subscription or benefit state changes, you should listen to the `customer_state_changed` event.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.customer_updated]
    data: CustomerSchema


class WebhookCustomerDeletedPayload(BaseWebhookPayload):
    """
    Sent when a customer is deleted.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.customer_deleted]
    data: CustomerSchema


class WebhookCustomerStateChangedPayload(BaseWebhookPayload):
    """
    Sent when a customer state has changed.

    It's triggered when:

    * Customer is created, updated or deleted.
    * A subscription is created or updated.
    * A benefit is granted or revoked.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.customer_state_changed]
    data: CustomerStateSchema


class WebhookCustomerSeatAssignedPayload(BaseWebhookPayload):
    """
    Sent when a new customer seat is assigned.

    This event is triggered when a seat is assigned to a customer by the organization.
    The customer will receive an invitation email to claim the seat.

    """

    type: Literal[WebhookEventType.customer_seat_assigned]
    data: CustomerSeatSchema  # type: ignore[assignment]


class WebhookCustomerSeatClaimedPayload(BaseWebhookPayload):
    """
    Sent when a customer seat is claimed.

    This event is triggered when a customer accepts the seat invitation and claims their access.

    """

    type: Literal[WebhookEventType.customer_seat_claimed]
    data: CustomerSeatSchema  # type: ignore[assignment]


class WebhookCustomerSeatRevokedPayload(BaseWebhookPayload):
    """
    Sent when a customer seat is revoked.

    This event is triggered when access to a seat is revoked, either manually by the organization or automatically when a subscription is canceled.
    """

    type: Literal[WebhookEventType.customer_seat_revoked]
    data: CustomerSeatSchema  # type: ignore[assignment]


class WebhookMemberCreatedPayload(BaseWebhookPayload):
    """
    Sent when a new member is created.

    A member represents an individual within a customer (team).
    This event is triggered when a member is added to a customer,
    either programmatically via the API or when an owner is automatically
    created for a new customer.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.member_created]
    data: MemberSchema


class WebhookMemberUpdatedPayload(BaseWebhookPayload):
    """
    Sent when a member is updated.

    This event is triggered when member details are updated,
    such as their name or role within the customer.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.member_updated]
    data: MemberSchema


class WebhookMemberDeletedPayload(BaseWebhookPayload):
    """
    Sent when a member is deleted.

    This event is triggered when a member is removed from a customer.
    Any active seats assigned to the member will be automatically revoked.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.member_deleted]
    data: MemberSchema


class WebhookOrderPayloadBase(BaseWebhookPayload):
    """
    Base class for order payloads.
    """

    type: Literal[
        WebhookEventType.order_created,
        WebhookEventType.order_updated,
        WebhookEventType.order_paid,
    ]
    data: OrderSchema

    def get_discord_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.discord)

        amount_display = self.data.get_amount_display()

        fields: list[DiscordEmbedField] = [
            {"name": "Product", "value": self.data.description},
            {"name": "Amount", "value": amount_display},
            get_discord_customer_field(self.data.customer),
        ]
        if self.data.subscription is not None:
            fields.append({"name": "Subscription", "value": "Yes"})

        payload: DiscordPayload = {
            "content": "New Order",
            "embeds": [
                get_branded_discord_embed(
                    {
                        "title": "New Order",
                        "description": f"New order has been made to {target.name}.",
                        "fields": fields,
                    }
                )
            ],
        }

        return json.dumps(payload)

    def get_slack_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.slack)

        amount_display = self.data.get_amount_display()

        fields: list[SlackText] = [
            {"type": "mrkdwn", "text": f"*Product*\n{self.data.description}"},
            {"type": "mrkdwn", "text": f"*Amount*\n{amount_display}"},
            get_slack_customer_field(self.data.customer),
        ]
        if self.data.subscription is not None:
            fields.append({"type": "mrkdwn", "text": "*Subscription*\nYes"})

        payload: SlackPayload = get_branded_slack_payload(
            {
                "text": "New Order",
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f"New order has been made to {target.name}.",
                        },
                        "fields": fields,
                    }
                ],
            }
        )

        return json.dumps(payload)


class WebhookOrderCreatedPayload(WebhookOrderPayloadBase):
    """
    Sent when a new order is created.

    A new order is created when:

    * A customer purchases a one-time product. In this case, `billing_reason` is set to `purchase`.
    * A customer starts a subscription. In this case, `billing_reason` is set to `subscription_create`.
    * A subscription is renewed. In this case, `billing_reason` is set to `subscription_cycle`.
    * A subscription is upgraded or downgraded with an immediate proration invoice. In this case, `billing_reason` is set to `subscription_update`.

    > [!WARNING]
    > The order might not be paid yet, so the `status` field might be `pending`.

    **Discord & Slack support:** Full
    """

    type: Literal[WebhookEventType.order_created]


class WebhookOrderUpdatedPayload(WebhookOrderPayloadBase):
    """
    Sent when an order is updated.

    An order is updated when:

    * Its status changes, e.g. from `pending` to `paid`.
    * It's refunded, partially or fully.

    **Discord & Slack support:** Full
    """

    type: Literal[WebhookEventType.order_updated]


class WebhookOrderPaidPayload(WebhookOrderPayloadBase):
    """
    Sent when an order is paid.

    When you receive this event, the order is fully processed and payment has been received.

    **Discord & Slack support:** Full
    """

    type: Literal[WebhookEventType.order_paid]


class WebhookOrderRefundedPayload(BaseWebhookPayload):
    """
    Sent when an order is fully or partially refunded.

    **Discord & Slack support:** Full
    """

    type: Literal[WebhookEventType.order_refunded]
    data: OrderSchema

    def get_discord_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.discord)

        amount_display = self.data.get_refunded_amount_display()

        fields: list[DiscordEmbedField] = [
            {"name": "Product", "value": self.data.description},
            {"name": "Refunded", "value": amount_display},
            get_discord_customer_field(self.data.customer),
        ]
        if self.data.subscription is not None:
            fields.append({"name": "Subscription", "value": "Yes"})

        if self.data.status == OrderStatus.refunded:
            fields.append({"name": "Fully Refunded", "value": "Yes"})

        payload: DiscordPayload = {
            "content": "Order Refunded",
            "embeds": [
                get_branded_discord_embed(
                    {
                        "title": "Order Refunded",
                        "description": f"Order refunded for {target.name}.",
                        "fields": fields,
                    }
                )
            ],
        }

        return json.dumps(payload)

    def get_slack_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.slack)

        amount_display = self.data.get_refunded_amount_display()

        fields: list[SlackText] = [
            {"type": "mrkdwn", "text": f"*Product*\n{self.data.description}"},
            {"type": "mrkdwn", "text": f"*Refunded*\n{amount_display}"},
            get_slack_customer_field(self.data.customer),
        ]
        if self.data.subscription is not None:
            fields.append({"type": "mrkdwn", "text": "*Subscription*\nYes"})

        if self.data.status == OrderStatus.refunded:
            fields.append({"type": "mrkdwn", "text": "*Fully Refunded*\nYes"})

        payload: SlackPayload = get_branded_slack_payload(
            {
                "text": "Order Refunded",
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f"Order refunded for {target.name}.",
                        },
                        "fields": fields,
                    }
                ],
            }
        )

        return json.dumps(payload)


class WebhookSubscriptionCreatedPayload(BaseWebhookPayload):
    """
    Sent when a new subscription is created.

    When this event occurs, the subscription `status` might not be `active` yet, as we can still have to wait for the first payment to be processed.

    **Discord & Slack support:** Full
    """

    type: Literal[WebhookEventType.subscription_created]
    data: SubscriptionSchema

    def get_discord_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.discord)

        amount_display = self.data.get_amount_display()

        fields: list[DiscordEmbedField] = [
            {"name": "Product", "value": self.data.product.name},
            {"name": "Amount", "value": amount_display},
            get_discord_customer_field(self.data.customer),
        ]
        payload: DiscordPayload = {
            "content": "New Subscription",
            "embeds": [
                get_branded_discord_embed(
                    {
                        "title": "New Subscription",
                        "description": f"New subscription has been made to {target.name}.",
                        "fields": fields,
                    }
                )
            ],
        }

        return json.dumps(payload)

    def get_slack_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.slack)

        amount_display = self.data.get_amount_display()

        fields: list[SlackText] = [
            {"type": "mrkdwn", "text": f"*Product*\n{self.data.product.name}"},
            {"type": "mrkdwn", "text": f"*Amount*\n{amount_display}"},
            get_slack_customer_field(self.data.customer),
        ]
        payload: SlackPayload = get_branded_slack_payload(
            {
                "text": "New Subscription",
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f"New subscription has been made to {target.name}.",
                        },
                        "fields": fields,
                    }
                ],
            }
        )

        return json.dumps(payload)


class WebhookSubscriptionUpdatedPayloadBase(BaseWebhookPayload):
    """
    Base class for subscription updated payloads.
    """

    type: Literal[
        WebhookEventType.subscription_updated,
        WebhookEventType.subscription_active,
        WebhookEventType.subscription_canceled,
        WebhookEventType.subscription_uncanceled,
        WebhookEventType.subscription_revoked,
        WebhookEventType.subscription_past_due,
        WebhookEventType.subscription_paused,
        WebhookEventType.subscription_resumed,
    ]
    data: SubscriptionSchema

    def _get_paused_discord_payload(self, target: User | Organization) -> str:
        fields = self._get_discord_fields(target)
        if self.data.resumes_at:
            fields.append(
                {
                    "name": "Resumes At",
                    "value": format_date(self.data.resumes_at, locale="en_US"),
                }
            )
        payload: DiscordPayload = {
            "content": "Subscription has been paused.",
            "embeds": [
                get_branded_discord_embed(
                    {
                        "title": "Paused Subscription",
                        "description": "Subscription has been paused.",
                        "fields": fields,
                    }
                )
            ],
        }

        return json.dumps(payload)

    def _get_paused_slack_payload(self, target: User | Organization) -> str:
        fields = self._get_slack_fields(target)
        if self.data.resumes_at:
            fields.append(
                {
                    "type": "mrkdwn",
                    "text": f"*Resumes At*\n{format_date(self.data.resumes_at, locale='en_US')}",
                }
            )
        payload: SlackPayload = get_branded_slack_payload(
            {
                "text": "Subscription has been paused.",
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": "Subscription has been paused.",
                        },
                        "fields": fields,
                    }
                ],
            }
        )

        return json.dumps(payload)

    def _get_resumed_discord_payload(self, target: User | Organization) -> str:
        fields = self._get_discord_fields(target)
        payload: DiscordPayload = {
            "content": "Subscription has resumed.",
            "embeds": [
                get_branded_discord_embed(
                    {
                        "title": "Resumed Subscription",
                        "description": "Subscription has resumed.",
                        "fields": fields,
                    }
                )
            ],
        }

        return json.dumps(payload)

    def _get_resumed_slack_payload(self, target: User | Organization) -> str:
        fields = self._get_slack_fields(target)
        payload: SlackPayload = get_branded_slack_payload(
            {
                "text": "Subscription has resumed.",
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": "Subscription has resumed.",
                        },
                        "fields": fields,
                    }
                ],
            }
        )

        return json.dumps(payload)

    def _get_active_discord_payload(self, target: User | Organization) -> str:
        fields = self._get_discord_fields(target)
        payload: DiscordPayload = {
            "content": "Subscription is now active.",
            "embeds": [
                get_branded_discord_embed(
                    {
                        "title": "Active Subscription",
                        "description": "Subscription is now active.",
                        "fields": fields,
                    }
                )
            ],
        }

        return json.dumps(payload)

    def _get_active_slack_payload(self, target: User | Organization) -> str:
        fields = self._get_slack_fields(target)
        payload: SlackPayload = get_branded_slack_payload(
            {
                "text": "Subscription is now active.",
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": "Subscription is now active.",
                        },
                        "fields": fields,
                    }
                ],
            }
        )

        return json.dumps(payload)

    def _get_canceled_discord_payload(self, target: User | Organization) -> str:
        fields = self._get_discord_fields(target)
        if self.data.ends_at:
            ends_at = format_date(self.data.ends_at, locale="en_US")
        else:
            ends_at = format_date(self.data.ended_at, locale="en_US")
        fields.append({"name": "Ends At", "value": ends_at})
        fields.extend(self._get_discord_cancellation_fields())

        payload: DiscordPayload = {
            "content": "Subscription has been canceled.",
            "embeds": [
                get_branded_discord_embed(
                    {
                        "title": "Canceled Subscription",
                        "description": "Subscription has been canceled.",
                        "fields": fields,
                    }
                )
            ],
        }

        return json.dumps(payload)

    def _get_canceled_slack_payload(self, target: User | Organization) -> str:
        fields = self._get_slack_fields(target)
        if self.data.ends_at:
            ends_at = format_date(self.data.ends_at, locale="en_US")
        else:
            ends_at = format_date(self.data.ended_at, locale="en_US")
        fields.append({"type": "mrkdwn", "text": f"*Ends At*\n{ends_at}"})
        fields.extend(self._get_slack_cancellation_fields())

        payload: SlackPayload = get_branded_slack_payload(
            {
                "text": "Subscription has been canceled.",
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": "Subscription has been canceled.",
                        },
                        "fields": fields,
                    }
                ],
            }
        )

        return json.dumps(payload)

    def _get_uncanceled_discord_payload(self, target: User | Organization) -> str:
        payload: DiscordPayload = {
            "content": "Subscription has been uncanceled.",
            "embeds": [
                get_branded_discord_embed(
                    {
                        "title": "Uncanceled Subscription",
                        "description": "Subscription has been restored.",
                        "fields": self._get_discord_fields(target),
                    }
                )
            ],
        }

        return json.dumps(payload)

    def _get_uncanceled_slack_payload(self, target: User | Organization) -> str:
        payload: SlackPayload = get_branded_slack_payload(
            {
                "text": "Subscription has been uncanceled.",
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": "Subscription has been restored.",
                        },
                        "fields": self._get_slack_fields(target),
                    }
                ],
            }
        )

        return json.dumps(payload)

    def _get_revoked_discord_payload(self, target: User | Organization) -> str:
        payload: DiscordPayload = {
            "content": "Subscription has been revoked.",
            "embeds": [
                get_branded_discord_embed(
                    {
                        "title": "Revoked Subscription",
                        "description": "Subscription has been revoked.",
                        "fields": [
                            *self._get_discord_fields(target),
                            *self._get_discord_cancellation_fields(),
                        ],
                    }
                )
            ],
        }

        return json.dumps(payload)

    def _get_revoked_slack_payload(self, target: User | Organization) -> str:
        payload: SlackPayload = get_branded_slack_payload(
            {
                "text": "Subscription has been revoked.",
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": "Subscription has been revoked.",
                        },
                        "fields": [
                            *self._get_slack_fields(target),
                            *self._get_slack_cancellation_fields(),
                        ],
                    }
                ],
            }
        )

        return json.dumps(payload)

    def _get_past_due_discord_payload(self, target: User | Organization) -> str:
        payload: DiscordPayload = {
            "content": "Subscription payment has failed.",
            "embeds": [
                get_branded_discord_embed(
                    {
                        "title": "Past Due Subscription",
                        "description": "Subscription payment has failed. The customer can still recover by updating their payment method.",
                        "fields": self._get_discord_fields(target),
                    }
                )
            ],
        }

        return json.dumps(payload)

    def _get_past_due_slack_payload(self, target: User | Organization) -> str:
        payload: SlackPayload = get_branded_slack_payload(
            {
                "text": "Subscription payment has failed.",
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": "Subscription payment has failed. The customer can still recover by updating their payment method.",
                        },
                        "fields": self._get_slack_fields(target),
                    }
                ],
            }
        )

        return json.dumps(payload)

    def _get_product_changed_discord_payload(
        self, target: User | Organization, previous_product_name: str
    ) -> str:
        fields: list[DiscordEmbedField] = [
            {"name": "Previous Product", "value": previous_product_name},
            *self._get_discord_fields(target),
        ]
        payload: DiscordPayload = {
            "content": "Subscription plan has changed.",
            "embeds": [
                get_branded_discord_embed(
                    {
                        "title": "Changed Subscription Plan",
                        "description": "Subscription plan has changed.",
                        "fields": fields,
                    }
                )
            ],
        }

        return json.dumps(payload)

    def _get_pending_update_discord_payload(self, target: User | Organization) -> str:
        pending_update = self.data.pending_update
        assert pending_update is not None
        fields = self._get_discord_fields(target)
        if pending_update.product_id is not None:
            fields.append(
                {"name": "New Product ID", "value": str(pending_update.product_id)}
            )
        if pending_update.seats is not None:
            fields.append({"name": "New Seats", "value": str(pending_update.seats)})
        if pending_update.units is not None:
            fields.append({"name": "New Units", "value": str(pending_update.units)})
        applies_at = format_date(pending_update.applies_at, locale="en_US")
        fields.append({"name": "Applies At", "value": applies_at})

        payload: DiscordPayload = {
            "content": "Subscription change has been scheduled.",
            "embeds": [
                get_branded_discord_embed(
                    {
                        "title": "Scheduled Subscription Change",
                        "description": "Subscription change has been scheduled for the next billing period.",
                        "fields": fields,
                    }
                )
            ],
        }

        return json.dumps(payload)

    def _get_product_changed_slack_payload(
        self, target: User | Organization, previous_product_name: str
    ) -> str:
        fields: list[SlackText] = [
            {
                "type": "mrkdwn",
                "text": f"*Previous Product*\n{escape_slack_text(previous_product_name)}",
            },
            *self._get_slack_fields(target),
        ]
        payload: SlackPayload = get_branded_slack_payload(
            {
                "text": "Subscription plan has changed.",
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": "Subscription plan has changed.",
                        },
                        "fields": fields,
                    }
                ],
            }
        )

        return json.dumps(payload)

    def _get_pending_update_slack_payload(self, target: User | Organization) -> str:
        pending_update = self.data.pending_update
        assert pending_update is not None
        fields = self._get_slack_fields(target)
        if pending_update.product_id is not None:
            fields.append(
                {
                    "type": "mrkdwn",
                    "text": f"*New Product ID*\n{pending_update.product_id}",
                }
            )
        if pending_update.seats is not None:
            fields.append(
                {"type": "mrkdwn", "text": f"*New Seats*\n{pending_update.seats}"}
            )
        if pending_update.units is not None:
            fields.append(
                {"type": "mrkdwn", "text": f"*New Units*\n{pending_update.units}"}
            )
        applies_at = format_date(pending_update.applies_at, locale="en_US")
        fields.append({"type": "mrkdwn", "text": f"*Applies At*\n{applies_at}"})

        payload: SlackPayload = get_branded_slack_payload(
            {
                "text": "Subscription change has been scheduled.",
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": "Subscription change has been scheduled for the next billing period.",
                        },
                        "fields": fields,
                    }
                ],
            }
        )

        return json.dumps(payload)

    def _has_new_pending_update(self) -> bool:
        pending_update = self.data.pending_update
        if pending_update is None:
            return False
        recorded_at = pending_update.modified_at or pending_update.created_at
        return self.timestamp - recorded_at < PENDING_UPDATE_NOTIFICATION_WINDOW

    def _get_discord_cancellation_fields(self) -> list[DiscordEmbedField]:
        fields: list[DiscordEmbedField] = []
        if self.data.customer_cancellation_reason is not None:
            reason = self.data.customer_cancellation_reason.replace("_", " ")
            fields.append({"name": "Reason", "value": reason.capitalize()})
        if self.data.customer_cancellation_comment:
            comment = self.data.customer_cancellation_comment
            if len(comment) > CANCELLATION_COMMENT_MAX_LENGTH:
                comment = f"{comment[: CANCELLATION_COMMENT_MAX_LENGTH - 1]}…"
            fields.append({"name": "Comment", "value": comment})
        return fields

    def _get_slack_cancellation_fields(self) -> list[SlackText]:
        fields: list[SlackText] = []
        if self.data.customer_cancellation_reason is not None:
            reason = self.data.customer_cancellation_reason.replace("_", " ")
            fields.append(
                {"type": "mrkdwn", "text": f"*Reason*\n{reason.capitalize()}"}
            )
        if self.data.customer_cancellation_comment:
            comment = self.data.customer_cancellation_comment
            if len(comment) > CANCELLATION_COMMENT_MAX_LENGTH:
                comment = f"{comment[: CANCELLATION_COMMENT_MAX_LENGTH - 1]}…"
            fields.append(
                {"type": "mrkdwn", "text": f"*Comment*\n{escape_slack_text(comment)}"}
            )
        return fields

    def _get_discord_fields(
        self, target: User | Organization
    ) -> list[DiscordEmbedField]:
        amount_display = self.data.get_amount_display()
        fields: list[DiscordEmbedField] = [
            {"name": "Product", "value": self.data.product.name},
            {"name": "Amount", "value": amount_display},
            get_discord_customer_field(self.data.customer),
            {"name": "Status", "value": self.data.status},
        ]
        return fields

    def _get_slack_fields(self, target: User | Organization) -> list[SlackText]:
        amount_display = self.data.get_amount_display()
        fields: list[SlackText] = [
            {"type": "mrkdwn", "text": f"*Product*\n{self.data.product.name}"},
            {"type": "mrkdwn", "text": f"*Amount*\n{amount_display}"},
            get_slack_customer_field(self.data.customer),
            {"type": "mrkdwn", "text": f"*Status*\n{self.data.status}"},
        ]
        return fields


class WebhookSubscriptionUpdatedPayload(WebhookSubscriptionUpdatedPayloadBase):
    """
    Sent when a subscription is updated. This event fires for all changes to the subscription, including renewals.

    If you want more specific events, you can listen to `subscription.active`, `subscription.canceled`, `subscription.past_due`, and `subscription.revoked`.

    To listen specifically for renewals, listen to `subscription.cycled`.

    **Discord & Slack support:** On cancellation, past due, and revocation. Renewals are skipped.
    """

    type: Literal[WebhookEventType.subscription_updated]
    data: SubscriptionSchema
    previous_product_name: SkipJsonSchema[str | None] = Field(
        default=None, exclude=True
    )

    def get_discord_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.discord)

        if SubscriptionStatus.is_revoked(self.data.status):
            return self._get_revoked_discord_payload(target)

        if self.data.status == SubscriptionStatus.past_due:
            return self._get_past_due_discord_payload(target)

        if self.data.ends_at or self.data.ended_at:
            return self._get_canceled_discord_payload(target)

        if self.previous_product_name is not None:
            return self._get_product_changed_discord_payload(
                target, self.previous_product_name
            )

        if self._has_new_pending_update():
            return self._get_pending_update_discord_payload(target)

        # Avoid to send notifications for subscription renewals (not interesting)
        raise SkipEvent(self.type, WebhookFormat.discord)

    def get_slack_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.slack)

        if SubscriptionStatus.is_revoked(self.data.status):
            return self._get_revoked_slack_payload(target)

        if self.data.status == SubscriptionStatus.past_due:
            return self._get_past_due_slack_payload(target)

        if self.data.ends_at or self.data.ended_at:
            return self._get_canceled_slack_payload(target)

        if self.previous_product_name is not None:
            return self._get_product_changed_slack_payload(
                target, self.previous_product_name
            )

        if self._has_new_pending_update():
            return self._get_pending_update_slack_payload(target)

        # Avoid to send notifications for subscription renewals (not interesting)
        raise SkipEvent(self.type, WebhookFormat.slack)


class WebhookSubscriptionActivePayload(WebhookSubscriptionUpdatedPayloadBase):
    """
    Sent when a subscription becomes active,
    whether because it's a new paid subscription or because payment was recovered.

    **Discord & Slack support:** Full
    """

    type: Literal[WebhookEventType.subscription_active]
    data: SubscriptionSchema

    def get_discord_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.discord)

        return self._get_active_discord_payload(target)

    def get_slack_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.slack)

        return self._get_active_slack_payload(target)


class WebhookSubscriptionCanceledPayload(WebhookSubscriptionUpdatedPayloadBase):
    """
    Sent when a subscription is canceled.
    Customers might still have access until the end of the current period.

    **Discord & Slack support:** Full
    """

    type: Literal[WebhookEventType.subscription_canceled]
    data: SubscriptionSchema

    def get_discord_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.discord)

        return self._get_canceled_discord_payload(target)

    def get_slack_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.slack)

        return self._get_canceled_slack_payload(target)


class WebhookSubscriptionUncanceledPayload(WebhookSubscriptionUpdatedPayloadBase):
    """
    Sent when a customer revokes a pending cancellation.

    When a customer cancels with "at period end", they retain access until the
    subscription would renew. During this time, they can change their mind and
    undo the cancellation. This event is triggered when they do so.

    **Discord & Slack support:** Full
    """

    type: Literal[WebhookEventType.subscription_uncanceled]
    data: SubscriptionSchema

    def get_discord_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.discord)

        return self._get_uncanceled_discord_payload(target)

    def get_slack_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.slack)

        return self._get_uncanceled_slack_payload(target)


class WebhookSubscriptionMigratedPayload(BaseWebhookPayload):
    """
    Sent when Polar takes over billing of a subscription migrated from another provider.

    This fires at cutover, once the subscription is live on Polar. `provider`
    and `provider_subscription_id` identify the subscription on the billing
    provider so you can correlate the two.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.subscription_migrated]
    data: SubscriptionSchema
    provider: str = Field(
        description="The billing provider the subscription was migrated from.",
        examples=["stripe"],
    )
    provider_subscription_id: str = Field(
        description="The identifier of the subscription on the billing provider.",
        examples=["sub_1Sabc2Def3Ghi"],
    )


class WebhookSubscriptionCycledPayload(BaseWebhookPayload):
    """
    Sent when a subscription enters a new billing period.

    The payload carries the new `current_period_start` and `current_period_end`.
    It fires when the period rolls over, before the renewal order exists and
    regardless of whether the renewal payment succeeds — listen to `order.paid`
    if you need the payment.

    A trial converting to a paid subscription starts a new period, so it fires
    there too. Read `status` to tell the two apart.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.subscription_cycled]
    data: SubscriptionSchema


class WebhookSubscriptionRevokedPayload(WebhookSubscriptionUpdatedPayloadBase):
    """
    Sent when a subscription is revoked and the user loses access immediately.
    Happens when the subscription is canceled or payment retries are exhausted (status becomes `unpaid`).

    For payment failures that can still be recovered, see `subscription.past_due`.

    **Discord & Slack support:** Full
    """

    type: Literal[WebhookEventType.subscription_revoked]
    data: SubscriptionSchema

    def get_discord_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.discord)

        return self._get_revoked_discord_payload(target)

    def get_slack_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.slack)

        return self._get_revoked_slack_payload(target)


class WebhookSubscriptionPastDuePayload(WebhookSubscriptionUpdatedPayloadBase):
    """
    Sent when a subscription payment fails and the subscription enters `past_due` status.

    This is a recoverable state - the customer can update their payment method to restore the subscription.
    Benefits may be revoked depending on the organization's grace period settings.

    If payment retries are exhausted, a `subscription.revoked` event will be sent.

    **Discord & Slack support:** Full
    """

    type: Literal[WebhookEventType.subscription_past_due]
    data: SubscriptionSchema

    def get_discord_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.discord)

        return self._get_past_due_discord_payload(target)

    def get_slack_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.slack)

        return self._get_past_due_slack_payload(target)


class WebhookSubscriptionPausedPayload(WebhookSubscriptionUpdatedPayloadBase):
    """
    Sent when a subscription is paused and the customer temporarily loses access.

    No order is created while paused. The subscription resumes either on its
    scheduled resume date or when resumed manually, starting a new billing period.

    **Discord & Slack support:** Full
    """

    type: Literal[WebhookEventType.subscription_paused]
    data: SubscriptionSchema

    def get_discord_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.discord)

        return self._get_paused_discord_payload(target)

    def get_slack_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.slack)

        return self._get_paused_slack_payload(target)


class WebhookSubscriptionResumedPayload(WebhookSubscriptionUpdatedPayloadBase):
    """
    Sent when a paused subscription resumes, restoring the customer's access.

    Resuming starts a new billing period and charges the customer immediately.

    **Discord & Slack support:** Full
    """

    type: Literal[WebhookEventType.subscription_resumed]
    data: SubscriptionSchema

    def get_discord_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.discord)

        return self._get_resumed_discord_payload(target)

    def get_slack_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.slack)

        return self._get_resumed_slack_payload(target)


class WebhookRefundBase(BaseWebhookPayload):
    """
    Base Refund
    """

    type: Literal[WebhookEventType.refund_created, WebhookEventType.refund_updated]
    data: RefundSchema

    def _get_discord_fields(
        self, target: User | Organization
    ) -> list[DiscordEmbedField]:
        amount_display = self.data.get_amount_display()
        fields: list[DiscordEmbedField] = [
            {"name": "Amount", "value": amount_display},
            {"name": "Status", "value": self.data.status},
        ]
        return fields

    def _get_slack_fields(self, target: User | Organization) -> list[SlackText]:
        amount_display = self.data.get_amount_display()
        fields: list[SlackText] = [
            {"type": "mrkdwn", "text": f"*Amount*\n{amount_display}"},
            {"type": "mrkdwn", "text": f"*Status*\n{self.data.status}"},
        ]
        return fields


class WebhookRefundCreatedPayload(WebhookRefundBase):
    """
    Sent when a refund is created regardless of status.

    **Discord & Slack support:** Full
    """

    type: Literal[WebhookEventType.refund_created]
    data: RefundSchema

    def get_discord_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.discord)

        payload: DiscordPayload = {
            "content": "Refund Created",
            "embeds": [
                get_branded_discord_embed(
                    {
                        "title": "Refund Created",
                        "description": f"Refund has been created for {target.name}.",
                        "fields": self._get_discord_fields(target),
                    }
                )
            ],
        }
        return json.dumps(payload)

    def get_slack_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.slack)

        payload: SlackPayload = get_branded_slack_payload(
            {
                "text": "Refund Created",
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f"Refund has been created for {target.name}.",
                        },
                        "fields": self._get_slack_fields(target),
                    }
                ],
            }
        )
        return json.dumps(payload)


class WebhookRefundUpdatedPayload(WebhookRefundBase):
    """
    Sent when a refund is updated.

    **Discord & Slack support:** Full
    """

    type: Literal[WebhookEventType.refund_updated]
    data: RefundSchema

    def get_discord_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.discord)

        payload: DiscordPayload = {
            "content": "Refund Updated",
            "embeds": [
                get_branded_discord_embed(
                    {
                        "title": "Refund Updated",
                        "description": f"Refund has been updated for {target.name}.",
                        "fields": self._get_discord_fields(target),
                    }
                )
            ],
        }
        return json.dumps(payload)

    def get_slack_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.slack)

        payload: SlackPayload = get_branded_slack_payload(
            {
                "text": "Refund Updated",
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f"Refund has been updated for {target.name}.",
                        },
                        "fields": self._get_slack_fields(target),
                    }
                ],
            }
        )
        return json.dumps(payload)


class WebhookDisputeBase(BaseWebhookPayload):
    """
    Base Dispute
    """

    type: Literal[WebhookEventType.dispute_created, WebhookEventType.dispute_updated]
    data: DisputeSchema

    _title: ClassVar[str]
    _description: ClassVar[str]

    def _get_fields(self) -> list[tuple[str, str]]:
        fields = [
            (
                "Amount",
                format_currency(
                    self.data.amount + self.data.tax_amount, self.data.currency
                ),
            ),
            ("Status", self.data.status),
        ]
        if self.data.reason is not None:
            fields.append(("Reason", self.data.reason))
        if self.data.evidence_due_by is not None:
            fields.append(
                ("Respond By", format_date(self.data.evidence_due_by, locale="en_US"))
            )
        return fields

    def get_discord_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.discord)

        payload: DiscordPayload = {
            "content": self._title,
            "embeds": [
                get_branded_discord_embed(
                    {
                        "title": self._title,
                        "description": f"{self._description} for {target.name}.",
                        "fields": [
                            {"name": name, "value": value}
                            for name, value in self._get_fields()
                        ],
                    }
                )
            ],
        }
        return json.dumps(payload)

    def get_slack_payload(self, target: User | Organization) -> str:
        if isinstance(target, User):
            raise UnsupportedTarget(target, self.__class__, WebhookFormat.slack)

        payload: SlackPayload = get_branded_slack_payload(
            {
                "text": self._title,
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f"{self._description} for {target.name}.",
                        },
                        "fields": [
                            {
                                "type": "mrkdwn",
                                "text": f"*{name}*\n{escape_slack_text(value)}",
                            }
                            for name, value in self._get_fields()
                        ],
                    }
                ],
            }
        )
        return json.dumps(payload)


class WebhookDisputeCreatedPayload(WebhookDisputeBase):
    """
    Sent when a dispute is opened on a payment.

    **Discord & Slack support:** Full
    """

    type: Literal[WebhookEventType.dispute_created]

    _title: ClassVar[str] = "Dispute Opened"
    _description: ClassVar[str] = "A dispute has been opened"


class WebhookDisputeUpdatedPayload(WebhookDisputeBase):
    """
    Sent when the status of a dispute changes.

    **Discord & Slack support:** Full
    """

    type: Literal[WebhookEventType.dispute_updated]

    _title: ClassVar[str] = "Dispute Updated"
    _description: ClassVar[str] = "A dispute has changed status"


class WebhookProductCreatedPayload(BaseWebhookPayload):
    """
    Sent when a new product is created.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.product_created]
    data: ProductSchema


class WebhookProductUpdatedPayload(BaseWebhookPayload):
    """
    Sent when a product is updated.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.product_updated]
    data: ProductSchema


class WebhookDiscountCreatedPayload(BaseWebhookPayload):
    """
    Sent when a new discount is created.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.discount_created]
    data: DiscountSchema


class WebhookDiscountUpdatedPayload(BaseWebhookPayload):
    """
    Sent when a discount is updated.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.discount_updated]
    data: DiscountSchema


class WebhookDiscountDeletedPayload(BaseWebhookPayload):
    """
    Sent when a discount is deleted.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.discount_deleted]
    data: DiscountSchema


class WebhookOrganizationUpdatedPayload(BaseWebhookPayload):
    """
    Sent when a organization is updated.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.organization_updated]
    data: OrganizationSchema


class WebhookBenefitCreatedPayload(BaseWebhookPayload):
    """
    Sent when a new benefit is created.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.benefit_created]
    data: BenefitSchema


class WebhookBenefitUpdatedPayload(BaseWebhookPayload):
    """
    Sent when a benefit is updated.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.benefit_updated]
    data: BenefitSchema


class WebhookBenefitGrantCreatedPayload(BaseWebhookPayload):
    """
    Sent when a new benefit grant is created.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.benefit_grant_created]
    data: BenefitGrantWebhook


class WebhookBenefitGrantUpdatedPayload(BaseWebhookPayload):
    """
    Sent when a benefit grant is updated.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.benefit_grant_updated]
    data: BenefitGrantWebhook


class WebhookBenefitGrantCycledPayload(BaseWebhookPayload):
    """
    Sent when a benefit grant is cycled,
    meaning the related subscription has been renewed for another period.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.benefit_grant_cycled]
    data: BenefitGrantWebhook


class WebhookBenefitGrantRevokedPayload(BaseWebhookPayload):
    """
    Sent when a benefit grant is revoked.

    **Discord & Slack support:** Basic
    """

    type: Literal[WebhookEventType.benefit_grant_revoked]
    data: BenefitGrantWebhook


WebhookPayload = Annotated[
    WebhookCheckoutCreatedPayload
    | WebhookCheckoutUpdatedPayload
    | WebhookCheckoutExpiredPayload
    | WebhookCustomerCreatedPayload
    | WebhookCustomerUpdatedPayload
    | WebhookCustomerDeletedPayload
    | WebhookCustomerStateChangedPayload
    | WebhookCustomerSeatAssignedPayload
    | WebhookCustomerSeatClaimedPayload
    | WebhookCustomerSeatRevokedPayload
    | WebhookMemberCreatedPayload
    | WebhookMemberUpdatedPayload
    | WebhookMemberDeletedPayload
    | WebhookOrderCreatedPayload
    | WebhookOrderUpdatedPayload
    | WebhookOrderPaidPayload
    | WebhookOrderRefundedPayload
    | WebhookSubscriptionCreatedPayload
    | WebhookSubscriptionUpdatedPayload
    | WebhookSubscriptionActivePayload
    | WebhookSubscriptionCanceledPayload
    | WebhookSubscriptionUncanceledPayload
    | WebhookSubscriptionCycledPayload
    | WebhookSubscriptionRevokedPayload
    | WebhookSubscriptionPastDuePayload
    | WebhookSubscriptionPausedPayload
    | WebhookSubscriptionResumedPayload
    | WebhookSubscriptionMigratedPayload
    | WebhookRefundCreatedPayload
    | WebhookRefundUpdatedPayload
    | WebhookDisputeCreatedPayload
    | WebhookDisputeUpdatedPayload
    | WebhookProductCreatedPayload
    | WebhookProductUpdatedPayload
    | WebhookDiscountCreatedPayload
    | WebhookDiscountUpdatedPayload
    | WebhookDiscountDeletedPayload
    | WebhookOrganizationUpdatedPayload
    | WebhookBenefitCreatedPayload
    | WebhookBenefitUpdatedPayload
    | WebhookBenefitGrantCreatedPayload
    | WebhookBenefitGrantUpdatedPayload
    | WebhookBenefitGrantCycledPayload
    | WebhookBenefitGrantRevokedPayload,
    Discriminator(discriminator="type"),
]
WebhookPayloadTypeAdapter: TypeAdapter[WebhookPayload] = TypeAdapter(WebhookPayload)


class WebhookAPIRoute(APIRoute):
    """
    Since FastAPI documents webhook through API routes with a body field,
    we might be in a situation where it generates `-Input` and `-Output` variants
    of the schemas because it sees them as "input" schemas.

    But we don't want that.

    The trick here is to force the body field to be in "serialization" mode, so we
    prevent Pydantic to generate the `-Input` and `-Output` variants.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.body_field is not None:
            self.body_field.mode = "serialization"


def get_webhook_routes() -> Sequence[WebhookAPIRoute]:
    """
    Returns a list of WebhookAPIRoute for all webhook payloads.

    This is used to generate the OpenAPI schema for the webhook endpoints.
    """

    def _endpoint(body: Any) -> None: ...

    webhooks_schemas: tuple[type[BaseWebhookPayload]] = typing.get_args(
        typing.get_args(WebhookPayload)[0]
    )
    routes: list[WebhookAPIRoute] = []
    for webhook_schema in webhooks_schemas:
        signature = Signature(
            [
                Parameter(
                    name="body",
                    kind=Parameter.POSITIONAL_OR_KEYWORD,
                    annotation=webhook_schema,
                )
            ]
        )

        event_type_annotation = webhook_schema.model_fields["type"].annotation
        event_type: WebhookEventType = get_args(event_type_annotation)[0]

        endpoint = with_signature(signature)(_endpoint)
        routes.append(
            WebhookAPIRoute(
                event_type,
                endpoint,
                methods=["POST"],
                summary=event_type.name,
                description=inspect.getdoc(webhook_schema),
                openapi_extra={
                    "x-mint": {
                        "metadata": {
                            "title": event_type.value,
                            "sidebarTitle": event_type.value,
                        }
                    }
                },
            )
        )

    return routes
