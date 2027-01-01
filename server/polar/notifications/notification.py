from abc import abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Annotated, Literal, Self, TypedDict
from urllib.parse import urlsplit

import pycountry
from polar_currency import format_currency
from pydantic import (
    UUID4,
    BaseModel,
    Discriminator,
    Field,
    computed_field,
    model_validator,
)

from polar.auth.permission import OrganizationPermission
from polar.config import settings
from polar.kit.schemas import Schema
from polar.models.order import OrderBillingReasonInternal
from polar.models.subscription import CustomerCancellationReason

if TYPE_CHECKING:
    from polar.email.schemas import Email


class NotificationType(StrEnum):
    maintainer_new_paid_subscription = "MaintainerNewPaidSubscriptionNotification"
    maintainer_new_trial = "MaintainerNewTrialNotification"
    maintainer_subscription_cancellation = (
        "MaintainerSubscriptionCancellationNotification"
    )
    maintainer_new_product_sale = "MaintainerNewProductSaleNotification"
    maintainer_subscription_renewal = "MaintainerSubscriptionRenewalNotification"
    maintainer_account_credits_granted = "MaintainerAccountCreditsGrantedNotification"
    maintainer_file_flagged_malicious = "MaintainerFileFlaggedMaliciousNotification"
    dispute_opened = "dispute_opened"
    dispute_response_reminder = "dispute_response_reminder"
    dispute_status_changed = "dispute_status_changed"
    dispute_new_message = "dispute_new_message"
    chargeback_prevention_refund = "chargeback_prevention_refund"
    organization_access_token_leaked = "organization_access_token_leaked"
    oauth2_leaked_token = "oauth2_leaked_token"
    webhook_endpoint_disabled = "webhook_endpoint_disabled"
    support_case_organization_new_message = "support_case_organization_new_message"
    organization_offboarded = "organization_offboarded"
    domain_verification_lost = "domain_verification_lost"
    merchant_migration_switch_ready = "merchant_migration_switch_ready"


class NotificationChannel(StrEnum):
    inbox = "inbox"
    email = "email"
    push = "push"


class NotificationCategory(StrEnum):
    sales = "sales"
    disputes = "disputes"
    account = "account"
    security = "security"
    developers = "developers"


class NotificationTargetKind(StrEnum):
    order = "order"
    subscription = "subscription"
    dispute = "dispute"
    webhook_endpoint = "webhook_endpoint"
    support_case = "support_case"
    organization_domain = "organization_domain"
    merchant_migration = "merchant_migration"


class NotificationTarget(Schema):
    kind: NotificationTargetKind = Field(description="The type of the resource.")
    id: str = Field(description="The ID of the resource.")

    @classmethod
    def from_id(cls, kind: NotificationTargetKind, id: str | None) -> Self | None:
        return cls(kind=kind, id=id) if id else None


class EmailOptions(TypedDict, total=False):
    from_email_addr: str
    reply_to_name: str | None
    reply_to_email_addr: str | None


# For the emails answered on the dashboard: with the default reply-to, a reply would
# open a Plain thread disconnected from the case.
NO_REPLY: EmailOptions = {
    "from_email_addr": f"noreply@{settings.EMAIL_FROM_DOMAIN}",
    "reply_to_name": None,
    "reply_to_email_addr": None,
}


class NotificationPayloadBase(BaseModel):
    @abstractmethod
    def subject(self) -> str:
        pass

    def title(self) -> str:
        """One short line for the inbox: who did what."""
        return self.subject()

    def subtitle(self) -> str | None:
        return None

    def target(self) -> NotificationTarget | None:
        """The resource the dashboard opens from this notification."""
        return None

    @classmethod
    @abstractmethod
    def template_name(cls) -> str:
        pass

    def email_options(self) -> EmailOptions:
        """Sender and reply-to of the email, where they differ from the default."""
        return {}

    def to_email(self, recipient: str | None = None) -> Email:
        """`recipient` is required by the templates that print the address."""
        from polar.email.schemas import EmailAdapter

        return EmailAdapter.validate_python(
            {
                "template": self.template_name(),
                "props": {**self.model_dump(), "email": recipient},
            }
        )


class NotificationBase(Schema):
    id: UUID4
    created_at: datetime
    type: NotificationType


class MaintainerNewPaidSubscriptionNotificationPayload(NotificationPayloadBase):
    subscriber_name: str
    subscriber_email: str | None = None
    tier_name: str
    tier_price_amount: int | None
    tier_price_recurring_interval: str
    tier_price_recurring_interval_count: int = 1
    tier_organization_name: str | None
    tier_organization_slug: str | None = None
    subscription_id: str | None = None
    currency: str = "usd"

    @computed_field
    def formatted_price_amount(self) -> str:
        if self.tier_price_amount is None:
            return ""
        return format_currency(self.tier_price_amount, self.currency)

    @computed_field
    def formatted_price_with_interval(self) -> str:
        if self.tier_price_amount is None:
            return "free"
        amount = self.formatted_price_amount
        count = self.tier_price_recurring_interval_count
        if count > 1:
            if 11 <= (count % 100) <= 13:
                suffix = "th"
            else:
                suffix = {1: "st", 2: "nd", 3: "rd"}.get(count % 10, "th")
            return f"{amount}/{count}{suffix} {self.tier_price_recurring_interval}"
        return f"{amount}/{self.tier_price_recurring_interval}"

    def subject(self) -> str:
        return f"You have a new subscriber on {self.tier_name} ({self.formatted_price_with_interval})!"

    def title(self) -> str:
        return f"{self.subscriber_name} subscribed"

    def subtitle(self) -> str | None:
        return f"{self.tier_name} · {self.formatted_price_with_interval}"

    def target(self) -> NotificationTarget | None:
        return NotificationTarget.from_id(
            NotificationTargetKind.subscription, self.subscription_id
        )

    @classmethod
    def template_name(cls) -> str:
        return "notification_new_subscription"


class MaintainerNewPaidSubscriptionNotification(NotificationBase):
    type: Literal[NotificationType.maintainer_new_paid_subscription]
    payload: MaintainerNewPaidSubscriptionNotificationPayload


def _with_end_date(product_name: str, end: datetime | None) -> str:
    if end is None:
        return product_name
    return f"{product_name} · ends {end:%b} {end.day}"


class MaintainerNewTrialNotificationPayload(NotificationPayloadBase):
    subscriber_name: str
    subscriber_email: str | None
    product_name: str
    organization_name: str | None
    organization_slug: str | None
    subscription_id: str | None
    trial_end: datetime | None

    def subject(self) -> str:
        return f"{self.subscriber_name} started a {self.product_name} trial"

    def title(self) -> str:
        return f"{self.subscriber_name} started a trial"

    def subtitle(self) -> str | None:
        return _with_end_date(self.product_name, self.trial_end)

    def target(self) -> NotificationTarget | None:
        return NotificationTarget.from_id(
            NotificationTargetKind.subscription, self.subscription_id
        )

    @classmethod
    def template_name(cls) -> str:
        return "notification_new_trial"


class MaintainerNewTrialNotification(NotificationBase):
    type: Literal[NotificationType.maintainer_new_trial]
    payload: MaintainerNewTrialNotificationPayload


class MaintainerSubscriptionCancellationNotificationPayload(NotificationPayloadBase):
    subscriber_name: str
    subscriber_email: str | None
    product_name: str
    organization_name: str | None
    organization_slug: str | None
    subscription_id: str | None
    cancellation_reason: CustomerCancellationReason | None
    cancellation_comment: str | None
    cancel_at_period_end: bool
    ends_at: datetime | None

    @computed_field
    def formatted_cancellation_reason(self) -> str | None:
        if self.cancellation_reason is None:
            return None
        return self.cancellation_reason.replace("_", " ").capitalize()

    @computed_field
    def subscription_url(self) -> str | None:
        if not self.organization_slug or not self.subscription_id:
            return None
        return f"{settings.FRONTEND_BASE_URL}/dashboard/{self.organization_slug}/sales/subscriptions/{self.subscription_id}"

    def subject(self) -> str:
        return f"{self.subscriber_name} canceled their {self.product_name} subscription"

    def title(self) -> str:
        return f"{self.subscriber_name} canceled"

    def subtitle(self) -> str | None:
        return _with_end_date(self.product_name, self.ends_at)

    def target(self) -> NotificationTarget | None:
        return NotificationTarget.from_id(
            NotificationTargetKind.subscription, self.subscription_id
        )

    @classmethod
    def template_name(cls) -> str:
        return "notification_subscription_cancellation"


class MaintainerSubscriptionCancellationNotification(NotificationBase):
    type: Literal[NotificationType.maintainer_subscription_cancellation]
    payload: MaintainerSubscriptionCancellationNotificationPayload


class MaintainerNewProductSaleNotificationPayload(NotificationPayloadBase):
    product_name: str
    product_price_amount: int
    customer_name: str = ""
    organization_name: str | None

    customer_email: str | None = None
    billing_address_country: str | None = None
    billing_address_city: str | None = None
    billing_address_line1: str | None = None
    product_image_url: str | None = None
    order_id: str | None = None
    order_date: str | None = None
    organization_slug: str | None = None
    billing_reason: OrderBillingReasonInternal | None = None
    currency: str = "usd"

    @model_validator(mode="before")
    @classmethod
    def _read_legacy_payload(cls, data: object) -> object:
        if isinstance(data, dict) and "organization_name" not in data:
            return {**data, "organization_name": ""}
        return data

    @computed_field
    def formatted_price_amount(self) -> str:
        return format_currency(self.product_price_amount, self.currency)

    @computed_field
    def formatted_billing_reason(self) -> str | None:
        if self.billing_reason is None:
            return None
        match self.billing_reason:
            case OrderBillingReasonInternal.purchase:
                return "One-time purchase"
            case OrderBillingReasonInternal.subscription_create:
                return "New subscription"
            case OrderBillingReasonInternal.subscription_cycle:
                return "Subscription renewal"
            case OrderBillingReasonInternal.subscription_cycle_after_trial:
                return "Subscription started after trial"
            case OrderBillingReasonInternal.subscription_cancel:
                return "Subscription cancellation"
            case OrderBillingReasonInternal.subscription_update:
                return "Subscription update"
            case OrderBillingReasonInternal.subscription_meter_cycle:
                return "Usage charge"

    @computed_field
    def formatted_address_country(self) -> str | None:
        if not self.billing_address_country:
            return None
        country = pycountry.countries.get(alpha_2=self.billing_address_country)
        return country.name if country else self.billing_address_country

    @computed_field
    def order_url(self) -> str | None:
        if not self.organization_slug or not self.order_id:
            return None
        return f"{settings.FRONTEND_BASE_URL}/dashboard/{self.organization_slug}/sales/{self.order_id}"

    def subject(self) -> str:
        return f"You've made a new sale ({self.formatted_price_amount})!"

    def title(self) -> str:
        return f"{self.customer_name or self.customer_email or 'A customer'} purchased"

    def subtitle(self) -> str | None:
        return f"{self.product_name} · {self.formatted_price_amount}"

    def target(self) -> NotificationTarget | None:
        return NotificationTarget.from_id(NotificationTargetKind.order, self.order_id)

    @classmethod
    def template_name(cls) -> str:
        return "notification_new_sale"


class MaintainerNewProductSaleNotification(NotificationBase):
    type: Literal[NotificationType.maintainer_new_product_sale]
    payload: MaintainerNewProductSaleNotificationPayload


class MaintainerSubscriptionRenewalNotificationPayload(NotificationPayloadBase):
    product_name: str
    product_price_amount: int
    customer_name: str = ""

    customer_email: str | None = None
    organization_slug: str | None = None
    subscription_id: str | None = None
    recurring_interval: str
    recurring_interval_count: int = 1
    currency: str = "usd"

    @computed_field
    def formatted_price_amount(self) -> str:
        return format_currency(self.product_price_amount, self.currency)

    @computed_field
    def formatted_recurring_interval(self) -> str:
        if self.recurring_interval_count > 1:
            return f"every {self.recurring_interval_count} {self.recurring_interval}s"
        return f"every {self.recurring_interval}"

    def subject(self) -> str:
        return f"You've been paid {self.formatted_price_amount} for a renewal!"

    def title(self) -> str:
        return f"{self.customer_name or self.customer_email or 'A customer'} renewed"

    def subtitle(self) -> str | None:
        return f"{self.product_name} · {self.formatted_price_amount} {self.formatted_recurring_interval}"

    def target(self) -> NotificationTarget | None:
        return NotificationTarget.from_id(
            NotificationTargetKind.subscription, self.subscription_id
        )

    @classmethod
    def template_name(cls) -> str:
        return "notification_subscription_renewal"


class MaintainerSubscriptionRenewalNotification(NotificationBase):
    type: Literal[NotificationType.maintainer_subscription_renewal]
    payload: MaintainerSubscriptionRenewalNotificationPayload


class MaintainerAccountCreditsGrantedNotificationPayload(NotificationPayloadBase):
    organization_name: str | None
    amount: int
    currency: str = "usd"

    @computed_field
    def formatted_amount(self) -> str:
        return format_currency(self.amount, self.currency)

    def subject(self) -> str:
        return f"{self.organization_name or 'Your organization'} has received {self.formatted_amount} in fee credits!"

    def title(self) -> str:
        return "Fee credits granted"

    def subtitle(self) -> str | None:
        return f"{self.formatted_amount}"

    @classmethod
    def template_name(cls) -> str:
        return "notification_credits_granted"


class MaintainerAccountCreditsGrantedNotification(NotificationBase):
    type: Literal[NotificationType.maintainer_account_credits_granted]
    payload: MaintainerAccountCreditsGrantedNotificationPayload


class MaintainerFileFlaggedMaliciousNotificationPayload(NotificationPayloadBase):
    file_name: str
    organization_name: str | None
    organization_slug: str | None = None
    threat_names: list[str] = []

    @computed_field
    def benefits_url(self) -> str | None:
        if not self.organization_slug:
            return None
        return f"{settings.FRONTEND_BASE_URL}/dashboard/{self.organization_slug}/products/benefits"

    def subject(self) -> str:
        return f"Security alert: {self.file_name} was flagged as malicious"

    def title(self) -> str:
        return "File flagged as malicious"

    def subtitle(self) -> str | None:
        return self.file_name

    @classmethod
    def template_name(cls) -> str:
        return "notification_file_flagged_malicious"


class MaintainerFileFlaggedMaliciousNotification(NotificationBase):
    type: Literal[NotificationType.maintainer_file_flagged_malicious]
    payload: MaintainerFileFlaggedMaliciousNotificationPayload


def _format_date(value: str) -> str:
    """Same format and timezone as the emails."""
    date = datetime.fromisoformat(value).astimezone(UTC)
    return f"{date:%B} {date.day}, {date.year}"


class DisputeNotificationPayloadBase(NotificationPayloadBase):
    dispute_id: str
    organization_name: str
    amount: str
    url: str

    def target(self) -> NotificationTarget | None:
        return NotificationTarget.from_id(
            NotificationTargetKind.dispute, self.dispute_id
        )

    def email_options(self) -> EmailOptions:
        return NO_REPLY


class DisputeOpenedNotificationPayload(DisputeNotificationPayloadBase):
    respond_by: str | None
    auto_accept_at: str | None

    def title(self) -> str:
        return "Dispute opened"

    def subtitle(self) -> str | None:
        if self.respond_by is None:
            return self.amount
        return f"{self.amount} · Respond by {_format_date(self.respond_by)}"

    def subject(self) -> str:
        return (
            f"[Action required] A {self.amount} payment was disputed · "
            f"{self.organization_name}"
        )

    @classmethod
    def template_name(cls) -> str:
        return "dispute_opened"


class DisputeResponseReminderNotificationPayload(DisputeNotificationPayloadBase):
    respond_by: str

    def title(self) -> str:
        return "Dispute needs your response"

    def subtitle(self) -> str | None:
        return f"{self.amount} · Respond by {_format_date(self.respond_by)}"

    def subject(self) -> str:
        return (
            f"[Action required] A {self.amount} dispute still needs your response · "
            f"{self.organization_name}"
        )

    @classmethod
    def template_name(cls) -> str:
        return "dispute_response_reminder"


_DISPUTE_UPDATE_SUBJECTS = {
    "under_review": "is under review",
    "won": "was won",
    "lost": "was lost",
    "accepted": "was accepted",
    "accepted_automatically": "was accepted automatically",
}


class DisputeStatusChangedNotificationPayload(DisputeNotificationPayloadBase):
    update: Literal["under_review", "won", "lost", "accepted", "accepted_automatically"]

    def title(self) -> str:
        return f"Dispute {self.update.replace('_', ' ')}"

    def subtitle(self) -> str | None:
        return self.amount

    def subject(self) -> str:
        return (
            f"A {self.amount} dispute {_DISPUTE_UPDATE_SUBJECTS[self.update]} · "
            f"{self.organization_name}"
        )

    @classmethod
    def template_name(cls) -> str:
        return "dispute_status_changed"


class ChargebackPreventionRefundNotificationPayload(NotificationPayloadBase):
    order_id: str
    order_number: str
    customer_name: str
    amount: int
    currency: str
    refund_date: str

    def title(self) -> str:
        return "Chargeback prevented"

    def subtitle(self) -> str | None:
        amount = format_currency(self.amount, self.currency)
        return f"{amount} · Order {self.order_number}"

    def subject(self) -> str:
        return f"Chargeback prevented for order {self.order_number}"

    def target(self) -> NotificationTarget | None:
        return NotificationTarget.from_id(NotificationTargetKind.order, self.order_id)

    @classmethod
    def template_name(cls) -> str:
        return "chargeback_prevention_refund"


class OrganizationAccessTokenLeakedNotificationPayload(NotificationPayloadBase):
    organization_access_token: str
    notifier: str
    url: str

    def title(self) -> str:
        return "Organization access token leaked"

    def subtitle(self) -> str | None:
        return self.organization_access_token

    def subject(self) -> str:
        return "Security Notice - Your Polar Organization Access Token has been leaked"

    @classmethod
    def template_name(cls) -> str:
        return "organization_access_token_leaked"


class OAuth2LeakedTokenNotificationPayload(NotificationPayloadBase):
    client_name: str
    notifier: str
    url: str

    def title(self) -> str:
        return "OAuth token leaked"

    def subtitle(self) -> str | None:
        return self.client_name

    def subject(self) -> str:
        return "Security Notice - Your Polar Access Token has been leaked"

    @classmethod
    def template_name(cls) -> str:
        return "oauth2_leaked_token"


class PayloadOrganization(Schema):
    id: str
    display_name: str


class WebhookEndpointDisabledNotificationPayload(NotificationPayloadBase):
    webhook_endpoint_id: str
    webhook_endpoint_url: str
    # `email.send` reads `organization.id` to file the email under its organization.
    organization: PayloadOrganization
    dashboard_url: str

    def title(self) -> str:
        return "Webhook endpoint disabled"

    def subtitle(self) -> str | None:
        # The path of a Slack or Discord webhook URL is a secret.
        return urlsplit(self.webhook_endpoint_url).hostname

    def subject(self) -> str:
        return f"Webhook endpoint disabled for {self.organization.display_name}"

    def target(self) -> NotificationTarget | None:
        return NotificationTarget.from_id(
            NotificationTargetKind.webhook_endpoint, self.webhook_endpoint_id
        )

    @classmethod
    def template_name(cls) -> str:
        return "webhook_endpoint_disabled"


class SupportCaseOrganizationNewMessageNotificationPayload(NotificationPayloadBase):
    case_id: str
    dispute_id: str | None
    organization_name: str
    case_label: str
    url: str

    def title(self) -> str:
        return "New support message"

    def subtitle(self) -> str | None:
        return self.case_label.capitalize()

    def subject(self) -> str:
        return f"Update on your {self.case_label} · {self.organization_name}"

    def target(self) -> NotificationTarget | None:
        return NotificationTarget.from_id(
            NotificationTargetKind.dispute, self.dispute_id
        ) or NotificationTarget.from_id(
            NotificationTargetKind.support_case, self.case_id
        )

    def email_options(self) -> EmailOptions:
        return NO_REPLY

    @classmethod
    def template_name(cls) -> str:
        return "support_case_organization_new_message"


class DisputeNewMessageNotificationPayload(
    SupportCaseOrganizationNewMessageNotificationPayload
):
    def title(self) -> str:
        return "New dispute message"

    def subtitle(self) -> str | None:
        return None


class OrganizationOffboardedNotificationPayload(NotificationPayloadBase):
    organization_name: str
    account_url: str

    def title(self) -> str:
        return "Organization offboarded"

    def subject(self) -> str:
        return f"{self.organization_name} has been offboarded from Polar"

    @classmethod
    def template_name(cls) -> str:
        return "organization_offboarded"


class DomainVerificationLostNotificationPayload(NotificationPayloadBase):
    organization_domain_id: str
    domain: str
    organization_name: str
    settings_url: str
    record_name: str
    record_value: str

    def title(self) -> str:
        return "Domain no longer verified"

    def subtitle(self) -> str | None:
        return self.domain

    def subject(self) -> str:
        return f"{self.domain} is no longer verified"

    def target(self) -> NotificationTarget | None:
        return NotificationTarget.from_id(
            NotificationTargetKind.organization_domain, self.organization_domain_id
        )

    @classmethod
    def template_name(cls) -> str:
        return "domain_verification_lost"


class MerchantMigrationSwitchReadyNotificationPayload(NotificationPayloadBase):
    merchant_migration_id: str
    organization_name: str
    source_platform: str
    migration_url: str

    def title(self) -> str:
        return "Ready to switch billing to Polar"

    def subtitle(self) -> str | None:
        return f"Migration from {self.source_platform}"

    def subject(self) -> str:
        return f"Ready to switch billing to Polar for {self.organization_name}"

    def target(self) -> NotificationTarget | None:
        return NotificationTarget.from_id(
            NotificationTargetKind.merchant_migration, self.merchant_migration_id
        )

    @classmethod
    def template_name(cls) -> str:
        return "merchant_migration_switch_ready"


NotificationPayload = (
    MaintainerNewPaidSubscriptionNotificationPayload
    | MaintainerNewTrialNotificationPayload
    | MaintainerSubscriptionCancellationNotificationPayload
    | MaintainerNewProductSaleNotificationPayload
    | MaintainerSubscriptionRenewalNotificationPayload
    | MaintainerAccountCreditsGrantedNotificationPayload
    | MaintainerFileFlaggedMaliciousNotificationPayload
)

Notification = Annotated[
    MaintainerNewPaidSubscriptionNotification
    | MaintainerNewTrialNotification
    | MaintainerSubscriptionCancellationNotification
    | MaintainerNewProductSaleNotification
    | MaintainerSubscriptionRenewalNotification
    | MaintainerAccountCreditsGrantedNotification
    | MaintainerFileFlaggedMaliciousNotification,
    Discriminator(discriminator="type"),
]


@dataclass(frozen=True)
class NotificationDefinition:
    payload: type[NotificationPayloadBase]
    type: NotificationType
    category: NotificationCategory
    label: str
    description: str
    audience: OrganizationPermission | None
    default_channels: frozenset[NotificationChannel]
    required_channels: frozenset[NotificationChannel] = frozenset()
    # Served by `GET /v1/notifications`. Installed mobile apps read that route and
    # only know the types of the `Notification` union.
    legacy: bool = False


ALL_CHANNELS = frozenset(NotificationChannel)
INBOX_AND_EMAIL = frozenset({NotificationChannel.inbox, NotificationChannel.email})

NOTIFICATIONS: dict[NotificationType, NotificationDefinition] = {
    definition.type: definition
    for definition in (
        NotificationDefinition(
            type=NotificationType.maintainer_new_product_sale,
            payload=MaintainerNewProductSaleNotificationPayload,
            category=NotificationCategory.sales,
            label="New orders",
            description="A customer buys a one-time product.",
            audience=OrganizationPermission.sales_read,
            default_channels=ALL_CHANNELS,
            legacy=True,
        ),
        NotificationDefinition(
            type=NotificationType.maintainer_subscription_renewal,
            payload=MaintainerSubscriptionRenewalNotificationPayload,
            category=NotificationCategory.sales,
            label="Subscription renewals",
            description="A subscription renews.",
            audience=OrganizationPermission.sales_read,
            default_channels=frozenset(),
            legacy=True,
        ),
        NotificationDefinition(
            type=NotificationType.maintainer_new_paid_subscription,
            payload=MaintainerNewPaidSubscriptionNotificationPayload,
            category=NotificationCategory.sales,
            label="New subscriptions",
            description="A customer starts a subscription.",
            audience=OrganizationPermission.sales_read,
            default_channels=ALL_CHANNELS,
            legacy=True,
        ),
        NotificationDefinition(
            type=NotificationType.maintainer_new_trial,
            payload=MaintainerNewTrialNotificationPayload,
            category=NotificationCategory.sales,
            label="New trials",
            description="A customer starts a trial.",
            audience=OrganizationPermission.sales_read,
            default_channels=ALL_CHANNELS,
            legacy=True,
        ),
        NotificationDefinition(
            type=NotificationType.maintainer_subscription_cancellation,
            payload=MaintainerSubscriptionCancellationNotificationPayload,
            category=NotificationCategory.sales,
            label="Subscription cancellations",
            description="A customer cancels a subscription.",
            audience=OrganizationPermission.sales_read,
            default_channels=frozenset(),
            legacy=True,
        ),
        NotificationDefinition(
            type=NotificationType.maintainer_account_credits_granted,
            payload=MaintainerAccountCreditsGrantedNotificationPayload,
            category=NotificationCategory.account,
            label="Fee credits",
            description="Polar grants fee credits to your organization.",
            audience=None,
            default_channels=ALL_CHANNELS,
            legacy=True,
        ),
        NotificationDefinition(
            type=NotificationType.maintainer_file_flagged_malicious,
            payload=MaintainerFileFlaggedMaliciousNotificationPayload,
            category=NotificationCategory.security,
            label="Flagged files",
            description="A file uploaded to your organization is flagged as malicious.",
            audience=None,
            default_channels=ALL_CHANNELS,
            required_channels=frozenset({NotificationChannel.email}),
            legacy=True,
        ),
        NotificationDefinition(
            type=NotificationType.dispute_opened,
            payload=DisputeOpenedNotificationPayload,
            category=NotificationCategory.disputes,
            label="Disputes opened",
            description="A customer disputes a payment.",
            audience=OrganizationPermission.organization_manage,
            default_channels=INBOX_AND_EMAIL,
            required_channels=frozenset({NotificationChannel.email}),
        ),
        NotificationDefinition(
            type=NotificationType.dispute_response_reminder,
            payload=DisputeResponseReminderNotificationPayload,
            category=NotificationCategory.disputes,
            label="Dispute response reminders",
            description="A dispute still needs your response before its deadline.",
            audience=OrganizationPermission.organization_manage,
            default_channels=INBOX_AND_EMAIL,
            required_channels=frozenset({NotificationChannel.email}),
        ),
        NotificationDefinition(
            type=NotificationType.dispute_status_changed,
            payload=DisputeStatusChangedNotificationPayload,
            category=NotificationCategory.disputes,
            label="Dispute updates",
            description="A dispute is under review, won, lost or accepted.",
            audience=OrganizationPermission.organization_manage,
            default_channels=INBOX_AND_EMAIL,
            required_channels=frozenset({NotificationChannel.email}),
        ),
        NotificationDefinition(
            type=NotificationType.dispute_new_message,
            payload=DisputeNewMessageNotificationPayload,
            category=NotificationCategory.disputes,
            label="Dispute messages",
            description="Polar replies on a dispute case.",
            audience=OrganizationPermission.organization_manage,
            default_channels=INBOX_AND_EMAIL,
            required_channels=frozenset({NotificationChannel.email}),
        ),
        NotificationDefinition(
            type=NotificationType.chargeback_prevention_refund,
            payload=ChargebackPreventionRefundNotificationPayload,
            category=NotificationCategory.disputes,
            label="Chargebacks prevented",
            description="Polar refunds an order to prevent a chargeback.",
            audience=OrganizationPermission.organization_manage,
            default_channels=INBOX_AND_EMAIL,
        ),
        NotificationDefinition(
            type=NotificationType.organization_access_token_leaked,
            payload=OrganizationAccessTokenLeakedNotificationPayload,
            category=NotificationCategory.security,
            label="Leaked organization access tokens",
            description="An organization access token is leaked publicly and revoked.",
            audience=None,
            default_channels=INBOX_AND_EMAIL,
            required_channels=frozenset({NotificationChannel.email}),
        ),
        NotificationDefinition(
            type=NotificationType.oauth2_leaked_token,
            payload=OAuth2LeakedTokenNotificationPayload,
            category=NotificationCategory.security,
            label="Leaked OAuth tokens",
            description="An OAuth access or refresh token is leaked publicly and revoked.",
            audience=None,
            default_channels=INBOX_AND_EMAIL,
            required_channels=frozenset({NotificationChannel.email}),
        ),
        NotificationDefinition(
            type=NotificationType.webhook_endpoint_disabled,
            payload=WebhookEndpointDisabledNotificationPayload,
            category=NotificationCategory.developers,
            label="Webhook endpoints disabled",
            description="Polar disables a webhook endpoint after repeated delivery failures.",
            audience=None,
            default_channels=INBOX_AND_EMAIL,
        ),
        NotificationDefinition(
            type=NotificationType.support_case_organization_new_message,
            payload=SupportCaseOrganizationNewMessageNotificationPayload,
            category=NotificationCategory.account,
            label="Support messages",
            description="Polar replies on one of your support cases.",
            audience=None,
            default_channels=INBOX_AND_EMAIL,
            required_channels=frozenset({NotificationChannel.email}),
        ),
        NotificationDefinition(
            type=NotificationType.organization_offboarded,
            payload=OrganizationOffboardedNotificationPayload,
            category=NotificationCategory.account,
            label="Organization offboarding",
            description="Polar offboards your organization.",
            audience=None,
            default_channels=INBOX_AND_EMAIL,
            required_channels=frozenset({NotificationChannel.email}),
        ),
        NotificationDefinition(
            type=NotificationType.domain_verification_lost,
            payload=DomainVerificationLostNotificationPayload,
            category=NotificationCategory.developers,
            label="Domain verification",
            description="A domain is no longer verified.",
            audience=OrganizationPermission.organization_manage,
            default_channels=INBOX_AND_EMAIL,
        ),
        NotificationDefinition(
            type=NotificationType.merchant_migration_switch_ready,
            payload=MerchantMigrationSwitchReadyNotificationPayload,
            category=NotificationCategory.account,
            label="Migrations",
            description="A migration is ready to switch billing to Polar.",
            audience=OrganizationPermission.organization_manage,
            default_channels=INBOX_AND_EMAIL,
        ),
    )
}

NOTIFICATIONS_BY_PAYLOAD = {
    definition.payload: definition for definition in NOTIFICATIONS.values()
}
