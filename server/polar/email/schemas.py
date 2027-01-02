import json
import sys
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from polar_currency import format_currency
from pydantic import (
    AfterValidator,
    BaseModel,
    Discriminator,
    TypeAdapter,
    computed_field,
    model_validator,
)

from polar.benefit.schemas import Benefit
from polar.enums import SubscriptionRecurringInterval, TaxBehavior
from polar.kit.visibility import Visibility
from polar.models.user_organization import OrganizationRole
from polar.notifications.notification import (
    MaintainerAccountCreditsGrantedNotificationPayload,
    MaintainerFileFlaggedMaliciousNotificationPayload,
    MaintainerNewPaidSubscriptionNotificationPayload,
    MaintainerNewProductSaleNotificationPayload,
    MaintainerNewTrialNotificationPayload,
    MaintainerSubscriptionCancellationNotificationPayload,
    MaintainerSubscriptionRenewalNotificationPayload,
)
from polar.order.schemas import OrderBase, OrderItemSchema
from polar.organization.schemas import Organization
from polar.payment_method.schemas import PaymentMethodCard
from polar.product.schemas import BenefitList, ProductBase
from polar.subscription.schemas import SubscriptionBase


class EmailTemplate(StrEnum):
    login_code = "login_code"
    customer_email_changed_notification = "customer_email_changed_notification"
    customer_email_update_verification = "customer_email_update_verification"
    customer_session_code = "customer_session_code"
    email_update = "email_update"
    oauth2_leaked_client = "oauth2_leaked_client"
    oauth2_leaked_token = "oauth2_leaked_token"
    order_confirmation = "order_confirmation"
    organization_access_token_leaked = "organization_access_token_leaked"
    organization_invite = "organization_invite"
    organization_offboarded = "organization_offboarded"
    dispute_opened = "dispute_opened"
    dispute_response_reminder = "dispute_response_reminder"
    dispute_status_changed = "dispute_status_changed"
    support_case_organization_new_message = "support_case_organization_new_message"
    payment_method_expiration_reminder = "payment_method_expiration_reminder"
    personal_access_token_leaked = "personal_access_token_leaked"
    seat_invitation = "seat_invitation"
    subscription_cancellation = "subscription_cancellation"
    subscription_confirmation = "subscription_confirmation"
    subscription_cycled = "subscription_cycled"
    subscription_cycled_after_trial = "subscription_cycled_after_trial"
    subscription_final_invoice = "subscription_final_invoice"
    subscription_past_due = "subscription_past_due"
    subscription_paused = "subscription_paused"
    subscription_resumed = "subscription_resumed"
    subscription_revoked = "subscription_revoked"
    subscription_uncanceled = "subscription_uncanceled"
    subscription_renewal_reminder = "subscription_renewal_reminder"
    subscription_trial_conversion_reminder = "subscription_trial_conversion_reminder"
    subscription_trial_payment_method_required = (
        "subscription_trial_payment_method_required"
    )
    subscription_updated = "subscription_updated"
    subscription_usage_invoice = "subscription_usage_invoice"
    webhook_endpoint_disabled = "webhook_endpoint_disabled"
    notification_new_sale = "notification_new_sale"
    notification_new_subscription = "notification_new_subscription"
    notification_new_trial = "notification_new_trial"
    notification_subscription_cancellation = "notification_subscription_cancellation"
    notification_subscription_renewal = "notification_subscription_renewal"
    notification_credits_granted = "notification_credits_granted"
    notification_file_flagged_malicious = "notification_file_flagged_malicious"
    domain_verification_lost = "domain_verification_lost"
    merchant_migration_switch_ready = "merchant_migration_switch_ready"
    organization_email_verification = "organization_email_verification"
    chargeback_prevention_refund = "chargeback_prevention_refund"
    polar_self_subscription_cancellation = "polar_self_subscription_cancellation"
    polar_self_subscription_confirmation = "polar_self_subscription_confirmation"
    polar_self_subscription_cycled = "polar_self_subscription_cycled"
    polar_self_subscription_past_due = "polar_self_subscription_past_due"
    polar_self_subscription_revoked = "polar_self_subscription_revoked"
    polar_self_startup_program_welcome = "polar_self_startup_program_welcome"


class SubscriptionEmail(SubscriptionBase):
    tax_behavior: TaxBehavior | None


def _filter_email_benefit_list(benefits: list[Benefit]) -> list[Benefit]:
    return [benefit for benefit in benefits if benefit.visibility == Visibility.public]


EmailBenefitList = Annotated[
    BenefitList,
    AfterValidator(_filter_email_benefit_list),
]


EMAIL_MAX_BENEFITS = 10


class ProductEmail(ProductBase):
    benefits: EmailBenefitList
    additional_benefits_count: int = 0

    @model_validator(mode="after")
    def _truncate_benefits(self) -> Self:
        # Keeps the props JSON small: it's passed to the renderer as a single
        # argv argument, which is capped at 128 KB on Linux. One benefit over the
        # limit is shown in full rather than as "+1 more".
        if len(self.benefits) > EMAIL_MAX_BENEFITS + 1:
            self.additional_benefits_count = len(self.benefits) - EMAIL_MAX_BENEFITS
            self.benefits = self.benefits[:EMAIL_MAX_BENEFITS]
        return self


class OrderEmail(OrderBase):
    description: str
    items: list[OrderItemSchema]


class EmailProps(BaseModel):
    email: str


class LoginCodeProps(EmailProps):
    code: str
    code_lifetime_minutes: int
    domain: str


class LoginCodeEmail(BaseModel):
    template: Literal[EmailTemplate.login_code] = EmailTemplate.login_code
    props: LoginCodeProps


class CustomerSessionCodeProps(EmailProps):
    organization: Organization
    code: str
    code_lifetime_minutes: int
    url: str | None
    domain: str


class CustomerSessionCodeEmail(BaseModel):
    template: Literal[EmailTemplate.customer_session_code] = (
        EmailTemplate.customer_session_code
    )
    props: CustomerSessionCodeProps


class EmailUpdateProps(EmailProps):
    token_lifetime_minutes: int
    url: str


class EmailUpdateEmail(BaseModel):
    template: Literal[EmailTemplate.email_update] = EmailTemplate.email_update
    props: EmailUpdateProps


class CustomerEmailUpdateVerificationProps(EmailProps):
    organization_name: str
    token_lifetime_minutes: int
    url: str


class CustomerEmailUpdateVerificationEmail(BaseModel):
    template: Literal[EmailTemplate.customer_email_update_verification] = (
        EmailTemplate.customer_email_update_verification
    )
    props: CustomerEmailUpdateVerificationProps


class CustomerEmailChangedNotificationProps(EmailProps):
    organization_name: str
    new_email: str


class CustomerEmailChangedNotificationEmail(BaseModel):
    template: Literal[EmailTemplate.customer_email_changed_notification] = (
        EmailTemplate.customer_email_changed_notification
    )
    props: CustomerEmailChangedNotificationProps


class OAuth2LeakedClientProps(EmailProps):
    token_type: str
    client_name: str
    notifier: str
    url: str


class OAuth2LeakedClientEmail(BaseModel):
    template: Literal[EmailTemplate.oauth2_leaked_client] = (
        EmailTemplate.oauth2_leaked_client
    )
    props: OAuth2LeakedClientProps


class OAuth2LeakedTokenProps(EmailProps):
    client_name: str
    notifier: str
    url: str


class OAuth2LeakedTokenEmail(BaseModel):
    template: Literal[EmailTemplate.oauth2_leaked_token] = (
        EmailTemplate.oauth2_leaked_token
    )
    props: OAuth2LeakedTokenProps


class OrderConfirmationProps(EmailProps):
    organization: Organization
    product: ProductEmail | None
    order: OrderEmail
    url: str


class OrderConfirmationEmail(BaseModel):
    template: Literal[EmailTemplate.order_confirmation] = (
        EmailTemplate.order_confirmation
    )
    props: OrderConfirmationProps


class OrganizationAccessTokenLeakedProps(EmailProps):
    organization_access_token: str
    notifier: str
    url: str


class OrganizationAccessTokenLeakedEmail(BaseModel):
    template: Literal[EmailTemplate.organization_access_token_leaked] = (
        EmailTemplate.organization_access_token_leaked
    )
    props: OrganizationAccessTokenLeakedProps


class OrganizationInviteProps(EmailProps):
    organization_id: UUID
    organization_name: str
    inviter_email: str
    role: OrganizationRole
    invite_url: str


class OrganizationInviteEmail(BaseModel):
    template: Literal[EmailTemplate.organization_invite] = (
        EmailTemplate.organization_invite
    )
    props: OrganizationInviteProps


class DisputeOpenedProps(EmailProps):
    organization_name: str
    amount: str
    respond_by: str | None
    auto_accept_at: str | None
    url: str


class DisputeOpenedEmail(BaseModel):
    template: Literal[EmailTemplate.dispute_opened] = EmailTemplate.dispute_opened
    props: DisputeOpenedProps


class DisputeResponseReminderProps(EmailProps):
    organization_name: str
    amount: str
    respond_by: str
    url: str


class DisputeResponseReminderEmail(BaseModel):
    template: Literal[EmailTemplate.dispute_response_reminder] = (
        EmailTemplate.dispute_response_reminder
    )
    props: DisputeResponseReminderProps


DisputeStatusUpdate = Literal[
    "under_review", "won", "lost", "accepted", "accepted_automatically"
]


class DisputeStatusChangedProps(EmailProps):
    organization_name: str
    amount: str
    update: DisputeStatusUpdate
    url: str


class DisputeStatusChangedEmail(BaseModel):
    template: Literal[EmailTemplate.dispute_status_changed] = (
        EmailTemplate.dispute_status_changed
    )
    props: DisputeStatusChangedProps


class SupportCaseOrganizationNewMessageProps(EmailProps):
    organization_name: str
    # Recipient-facing label for the case type (e.g. "appeal"), so the copy
    # stays generic across support-case types.
    case_label: str
    url: str


class SupportCaseOrganizationNewMessageEmail(BaseModel):
    template: Literal[EmailTemplate.support_case_organization_new_message] = (
        EmailTemplate.support_case_organization_new_message
    )
    props: SupportCaseOrganizationNewMessageProps


class PersonalAccessTokenLeakedProps(EmailProps):
    personal_access_token: str
    notifier: str
    url: str


class PersonalAccessTokenLeakedEmail(BaseModel):
    template: Literal[EmailTemplate.personal_access_token_leaked] = (
        EmailTemplate.personal_access_token_leaked
    )
    props: PersonalAccessTokenLeakedProps


class SeatInvitationProps(EmailProps):
    organization: Organization
    product_name: str
    billing_manager_email: str
    claim_url: str


class SeatInvitationEmail(BaseModel):
    template: Literal[EmailTemplate.seat_invitation] = EmailTemplate.seat_invitation
    props: SeatInvitationProps


class PaymentMethodExpirationReminderProps(EmailProps):
    organization: Organization
    payment_method: PaymentMethodCard
    product_names: list[str]
    expiration_date: str
    url: str


class PaymentMethodExpirationReminderEmail(BaseModel):
    template: Literal[EmailTemplate.payment_method_expiration_reminder] = (
        EmailTemplate.payment_method_expiration_reminder
    )
    props: PaymentMethodExpirationReminderProps


class UpcomingChargeEmail(BaseModel):
    amount: int
    tax_amount: int
    includes_usage: bool
    recurring_interval: SubscriptionRecurringInterval
    recurring_interval_count: int


class SubscriptionPropsBase(EmailProps):
    organization: Organization
    product: ProductEmail
    subscription: SubscriptionEmail
    url: str
    previous_billing_provider: str | None = None


class SubscriptionCancellationProps(SubscriptionPropsBase): ...


class SubscriptionCancellationEmail(BaseModel):
    template: Literal[EmailTemplate.subscription_cancellation] = (
        EmailTemplate.subscription_cancellation
    )
    props: SubscriptionCancellationProps


class SubscriptionConfirmationProps(SubscriptionPropsBase):
    order: OrderEmail
    regular_amount: int | None = None


class SubscriptionConfirmationEmail(BaseModel):
    template: Literal[EmailTemplate.subscription_confirmation] = (
        EmailTemplate.subscription_confirmation
    )
    props: SubscriptionConfirmationProps


class SubscriptionCycledProps(SubscriptionPropsBase):
    order: OrderEmail


class SubscriptionCycledEmail(BaseModel):
    template: Literal[EmailTemplate.subscription_cycled] = (
        EmailTemplate.subscription_cycled
    )
    props: SubscriptionCycledProps


class SubscriptionCycledAfterTrialProps(SubscriptionPropsBase):
    order: OrderEmail


class SubscriptionCycledAfterTrialEmail(BaseModel):
    template: Literal[EmailTemplate.subscription_cycled_after_trial] = (
        EmailTemplate.subscription_cycled_after_trial
    )
    props: SubscriptionCycledAfterTrialProps


class SubscriptionFinalInvoiceProps(SubscriptionPropsBase):
    order: OrderEmail


class SubscriptionFinalInvoiceEmail(BaseModel):
    template: Literal[EmailTemplate.subscription_final_invoice] = (
        EmailTemplate.subscription_final_invoice
    )
    props: SubscriptionFinalInvoiceProps


class SubscriptionUsageInvoiceProps(SubscriptionPropsBase):
    order: OrderEmail


class SubscriptionUsageInvoiceEmail(BaseModel):
    template: Literal[EmailTemplate.subscription_usage_invoice] = (
        EmailTemplate.subscription_usage_invoice
    )
    props: SubscriptionUsageInvoiceProps


class SubscriptionPastDueProps(SubscriptionPropsBase):
    access_ends_at: str | None = None
    deadline: str | None = None


class SubscriptionPastDueEmail(BaseModel):
    template: Literal[EmailTemplate.subscription_past_due] = (
        EmailTemplate.subscription_past_due
    )
    props: SubscriptionPastDueProps


class SubscriptionRenewalReminderProps(SubscriptionPropsBase):
    renewal_date: str
    upcoming_charge: UpcomingChargeEmail | None = None


class SubscriptionRenewalReminderEmail(BaseModel):
    template: Literal[EmailTemplate.subscription_renewal_reminder] = (
        EmailTemplate.subscription_renewal_reminder
    )
    props: SubscriptionRenewalReminderProps


class SubscriptionTrialConversionReminderProps(SubscriptionPropsBase):
    conversion_date: str
    upcoming_charge: UpcomingChargeEmail | None = None


class SubscriptionTrialConversionReminderEmail(BaseModel):
    template: Literal[EmailTemplate.subscription_trial_conversion_reminder] = (
        EmailTemplate.subscription_trial_conversion_reminder
    )
    props: SubscriptionTrialConversionReminderProps


class SubscriptionTrialPaymentMethodRequiredProps(SubscriptionPropsBase):
    trial_end_date: str
    payment_method_required: bool = True
    billing_address_required: bool = False
    upcoming_charge: UpcomingChargeEmail | None = None


class SubscriptionTrialPaymentMethodRequiredEmail(BaseModel):
    template: Literal[EmailTemplate.subscription_trial_payment_method_required] = (
        EmailTemplate.subscription_trial_payment_method_required
    )
    props: SubscriptionTrialPaymentMethodRequiredProps


class SubscriptionRevokedProps(SubscriptionPropsBase): ...


class SubscriptionRevokedEmail(BaseModel):
    template: Literal[EmailTemplate.subscription_revoked] = (
        EmailTemplate.subscription_revoked
    )
    props: SubscriptionRevokedProps


class SubscriptionUncanceledProps(SubscriptionPropsBase): ...


class SubscriptionUncanceledEmail(BaseModel):
    template: Literal[EmailTemplate.subscription_uncanceled] = (
        EmailTemplate.subscription_uncanceled
    )
    props: SubscriptionUncanceledProps


class SubscriptionPausedProps(SubscriptionPropsBase): ...


class SubscriptionPausedEmail(BaseModel):
    template: Literal[EmailTemplate.subscription_paused] = (
        EmailTemplate.subscription_paused
    )
    props: SubscriptionPausedProps


class SubscriptionResumedProps(SubscriptionPropsBase): ...


class SubscriptionResumedEmail(BaseModel):
    template: Literal[EmailTemplate.subscription_resumed] = (
        EmailTemplate.subscription_resumed
    )
    props: SubscriptionResumedProps


class SubscriptionUpdatedProps(SubscriptionPropsBase):
    order: OrderEmail | None


class SubscriptionUpdatedEmail(BaseModel):
    template: Literal[EmailTemplate.subscription_updated] = (
        EmailTemplate.subscription_updated
    )
    props: SubscriptionUpdatedProps


class WebhookEndpointDisabledProps(EmailProps):
    organization: Organization
    webhook_endpoint_url: str
    dashboard_url: str


class WebhookEndpointDisabledEmail(BaseModel):
    template: Literal[EmailTemplate.webhook_endpoint_disabled] = (
        EmailTemplate.webhook_endpoint_disabled
    )
    props: WebhookEndpointDisabledProps


class NotificationNewSaleEmail(BaseModel):
    template: Literal[EmailTemplate.notification_new_sale] = (
        EmailTemplate.notification_new_sale
    )
    props: MaintainerNewProductSaleNotificationPayload


class NotificationNewSubscriptionEmail(BaseModel):
    template: Literal[EmailTemplate.notification_new_subscription] = (
        EmailTemplate.notification_new_subscription
    )
    props: MaintainerNewPaidSubscriptionNotificationPayload


class NotificationNewTrialEmail(BaseModel):
    template: Literal[EmailTemplate.notification_new_trial] = (
        EmailTemplate.notification_new_trial
    )
    props: MaintainerNewTrialNotificationPayload


class NotificationSubscriptionCancellationEmail(BaseModel):
    template: Literal[EmailTemplate.notification_subscription_cancellation] = (
        EmailTemplate.notification_subscription_cancellation
    )
    props: MaintainerSubscriptionCancellationNotificationPayload


class NotificationSubscriptionRenewalEmail(BaseModel):
    template: Literal[EmailTemplate.notification_subscription_renewal] = (
        EmailTemplate.notification_subscription_renewal
    )
    props: MaintainerSubscriptionRenewalNotificationPayload


class NotificationCreditsGrantedEmail(BaseModel):
    template: Literal[EmailTemplate.notification_credits_granted] = (
        EmailTemplate.notification_credits_granted
    )
    props: MaintainerAccountCreditsGrantedNotificationPayload


class NotificationFileFlaggedMaliciousEmail(BaseModel):
    template: Literal[EmailTemplate.notification_file_flagged_malicious] = (
        EmailTemplate.notification_file_flagged_malicious
    )
    props: MaintainerFileFlaggedMaliciousNotificationPayload


class DomainVerificationLostProps(EmailProps):
    domain: str
    organization_name: str
    settings_url: str
    record_name: str
    record_value: str


class DomainVerificationLostEmail(BaseModel):
    template: Literal[EmailTemplate.domain_verification_lost] = (
        EmailTemplate.domain_verification_lost
    )
    props: DomainVerificationLostProps


class MerchantMigrationSwitchReadyProps(EmailProps):
    organization_name: str
    source_platform: str
    migration_url: str


class MerchantMigrationSwitchReadyEmail(BaseModel):
    template: Literal[EmailTemplate.merchant_migration_switch_ready] = (
        EmailTemplate.merchant_migration_switch_ready
    )
    props: MerchantMigrationSwitchReadyProps


class OrganizationEmailVerificationProps(EmailProps):
    code: str
    code_lifetime_minutes: int
    organization_name: str


class OrganizationEmailVerificationEmail(BaseModel):
    template: Literal[EmailTemplate.organization_email_verification] = (
        EmailTemplate.organization_email_verification
    )
    props: OrganizationEmailVerificationProps


class ChargebackPreventionRefundProps(EmailProps):
    order_number: str
    customer_name: str
    amount: int
    currency: str = "usd"
    refund_date: str

    @computed_field  # type: ignore[prop-decorator]
    @property
    def formatted_amount(self) -> str:
        return format_currency(self.amount, self.currency)


class ChargebackPreventionRefundEmail(BaseModel):
    template: Literal[EmailTemplate.chargeback_prevention_refund] = (
        EmailTemplate.chargeback_prevention_refund
    )
    props: ChargebackPreventionRefundProps


class PolarSelfSubscriptionConfirmationProps(EmailProps):
    product_name: str


class PolarSelfSubscriptionConfirmationEmail(BaseModel):
    template: Literal[EmailTemplate.polar_self_subscription_confirmation] = (
        EmailTemplate.polar_self_subscription_confirmation
    )
    props: PolarSelfSubscriptionConfirmationProps


class PolarSelfSubscriptionCycledProps(EmailProps):
    product_name: str


class PolarSelfSubscriptionCycledEmail(BaseModel):
    template: Literal[EmailTemplate.polar_self_subscription_cycled] = (
        EmailTemplate.polar_self_subscription_cycled
    )
    props: PolarSelfSubscriptionCycledProps


class PolarSelfSubscriptionCancellationProps(EmailProps):
    product_name: str
    ends_at: str | None = None


class PolarSelfSubscriptionCancellationEmail(BaseModel):
    template: Literal[EmailTemplate.polar_self_subscription_cancellation] = (
        EmailTemplate.polar_self_subscription_cancellation
    )
    props: PolarSelfSubscriptionCancellationProps


class PolarSelfSubscriptionPastDueProps(EmailProps):
    product_name: str


class PolarSelfSubscriptionPastDueEmail(BaseModel):
    template: Literal[EmailTemplate.polar_self_subscription_past_due] = (
        EmailTemplate.polar_self_subscription_past_due
    )
    props: PolarSelfSubscriptionPastDueProps


class PolarSelfSubscriptionRevokedProps(EmailProps):
    product_name: str


class PolarSelfSubscriptionRevokedEmail(BaseModel):
    template: Literal[EmailTemplate.polar_self_subscription_revoked] = (
        EmailTemplate.polar_self_subscription_revoked
    )
    props: PolarSelfSubscriptionRevokedProps


class PolarSelfStartupProgramWelcomeProps(EmailProps):
    organization_name: str
    billing_url: str


class PolarSelfStartupProgramWelcomeEmail(BaseModel):
    template: Literal[EmailTemplate.polar_self_startup_program_welcome] = (
        EmailTemplate.polar_self_startup_program_welcome
    )
    props: PolarSelfStartupProgramWelcomeProps


class OrganizationOffboardedProps(EmailProps):
    organization_name: str
    account_url: str


class OrganizationOffboardedEmail(BaseModel):
    template: Literal[EmailTemplate.organization_offboarded] = (
        EmailTemplate.organization_offboarded
    )
    props: OrganizationOffboardedProps


Email = Annotated[
    LoginCodeEmail
    | CustomerEmailChangedNotificationEmail
    | CustomerEmailUpdateVerificationEmail
    | CustomerSessionCodeEmail
    | EmailUpdateEmail
    | OAuth2LeakedClientEmail
    | OAuth2LeakedTokenEmail
    | OrderConfirmationEmail
    | OrganizationAccessTokenLeakedEmail
    | OrganizationInviteEmail
    | OrganizationOffboardedEmail
    | DisputeOpenedEmail
    | DisputeResponseReminderEmail
    | DisputeStatusChangedEmail
    | SupportCaseOrganizationNewMessageEmail
    | PaymentMethodExpirationReminderEmail
    | PersonalAccessTokenLeakedEmail
    | SeatInvitationEmail
    | SubscriptionCancellationEmail
    | SubscriptionConfirmationEmail
    | SubscriptionCycledEmail
    | SubscriptionCycledAfterTrialEmail
    | SubscriptionFinalInvoiceEmail
    | SubscriptionUsageInvoiceEmail
    | SubscriptionPastDueEmail
    | SubscriptionPausedEmail
    | SubscriptionResumedEmail
    | SubscriptionRenewalReminderEmail
    | SubscriptionTrialConversionReminderEmail
    | SubscriptionTrialPaymentMethodRequiredEmail
    | SubscriptionRevokedEmail
    | SubscriptionUncanceledEmail
    | SubscriptionUpdatedEmail
    | WebhookEndpointDisabledEmail
    | NotificationNewSaleEmail
    | NotificationNewSubscriptionEmail
    | NotificationNewTrialEmail
    | NotificationSubscriptionCancellationEmail
    | NotificationSubscriptionRenewalEmail
    | NotificationCreditsGrantedEmail
    | NotificationFileFlaggedMaliciousEmail
    | DomainVerificationLostEmail
    | MerchantMigrationSwitchReadyEmail
    | OrganizationEmailVerificationEmail
    | ChargebackPreventionRefundEmail
    | PolarSelfSubscriptionCancellationEmail
    | PolarSelfSubscriptionConfirmationEmail
    | PolarSelfSubscriptionCycledEmail
    | PolarSelfSubscriptionPastDueEmail
    | PolarSelfSubscriptionRevokedEmail
    | PolarSelfStartupProgramWelcomeEmail,
    Discriminator("template"),
]

EmailAdapter: TypeAdapter[Email] = TypeAdapter(Email)


if __name__ == "__main__":
    openapi_schema = {
        "openapi": "3.1.0",
        "paths": {},
        "components": {
            "schemas": EmailAdapter.json_schema(
                mode="serialization", ref_template="#/components/schemas/{model}"
            )["$defs"]
        },
    }
    sys.stdout.write(json.dumps(openapi_schema, indent=2))
