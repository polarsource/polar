from datetime import UTC, datetime

from polar.models.order import OrderBillingReasonInternal
from polar.models.subscription import CustomerCancellationReason
from polar.notifications.notification import (
    ChargebackPreventionRefundNotificationPayload,
    DisputeOpenedNotificationPayload,
    DisputeResponseReminderNotificationPayload,
    DisputeStatusChangedNotificationPayload,
    MaintainerAccountCreditsGrantedNotificationPayload,
    MaintainerFileFlaggedMaliciousNotificationPayload,
    MaintainerNewPaidSubscriptionNotificationPayload,
    MaintainerNewProductSaleNotificationPayload,
    MaintainerNewTrialNotificationPayload,
    MaintainerSubscriptionCancellationNotificationPayload,
    MaintainerSubscriptionRenewalNotificationPayload,
    NotificationPayload,
    NotificationPayloadBase,
    NotificationType,
    OAuth2LeakedTokenNotificationPayload,
    OrganizationAccessTokenLeakedNotificationPayload,
)

# The types the installed mobile app knows.
PAYLOADS: dict[NotificationType, NotificationPayload] = {
    NotificationType.maintainer_new_paid_subscription: (
        MaintainerNewPaidSubscriptionNotificationPayload(
            subscriber_name="John Doe",
            subscriber_email="john.doe@example.com",
            tier_name="My Paid Tier",
            tier_price_amount=500,
            tier_price_recurring_interval="month",
            tier_organization_name="Acme",
            tier_organization_slug="acme",
            subscription_id="a1b2c3d4-e5f6-7890-abcd-ef1234567890",
        )
    ),
    NotificationType.maintainer_new_trial: MaintainerNewTrialNotificationPayload(
        subscriber_name="John Doe",
        subscriber_email="john.doe@example.com",
        product_name="Pro",
        organization_name="Acme",
        organization_slug="acme",
        subscription_id="7e4b1c3a-0f5d-4d2e-9b8a-1c2d3e4f5a6b",
        trial_end=datetime(2026, 10, 12, tzinfo=UTC),
    ),
    NotificationType.maintainer_subscription_cancellation: (
        MaintainerSubscriptionCancellationNotificationPayload(
            subscriber_name="John Doe",
            subscriber_email="john.doe@example.com",
            product_name="Pro",
            organization_name="Acme",
            organization_slug="acme",
            subscription_id="7e4b1c3a-0f5d-4d2e-9b8a-1c2d3e4f5a6b",
            cancellation_reason=CustomerCancellationReason.too_expensive,
            cancellation_comment="We are cutting costs this quarter.",
            cancel_at_period_end=True,
            ends_at=datetime(2026, 10, 12, tzinfo=UTC),
        )
    ),
    NotificationType.maintainer_new_product_sale: (
        MaintainerNewProductSaleNotificationPayload(
            customer_email="jane.doe@example.com",
            customer_name="Jane Doe",
            billing_address_country="US",
            billing_address_city="San Francisco",
            billing_address_line1="123 Main St",
            product_name="My Awesome Digital Product",
            product_price_amount=500,
            product_image_url=None,
            order_id="a1b2c3d4-e5f6-7890-abcd-ef1234567890",
            order_date="2024-11-05T20:41:00Z",
            organization_name="Acme",
            organization_slug="acme",
            billing_reason=OrderBillingReasonInternal.purchase,
        )
    ),
    NotificationType.maintainer_subscription_renewal: (
        MaintainerSubscriptionRenewalNotificationPayload(
            customer_email="jane.doe@example.com",
            customer_name="Jane Doe",
            product_name="Pro",
            product_price_amount=500,
            organization_slug="acme",
            subscription_id="7e4b1c3a-0f5d-4d2e-9b8a-1c2d3e4f5a6b",
            recurring_interval="month",
        )
    ),
    NotificationType.maintainer_account_credits_granted: (
        MaintainerAccountCreditsGrantedNotificationPayload(
            organization_name="Acme",
            amount=5000,
        )
    ),
    NotificationType.maintainer_file_flagged_malicious: (
        MaintainerFileFlaggedMaliciousNotificationPayload(
            file_name="whitepaper.pdf",
            organization_name="Acme",
            organization_slug="acme",
            threat_names=["EICAR-Test-File (not a virus)"],
        )
    ),
}

_DISPUTE_ID = "3f0c2b1a-7d6e-4c5b-8a9f-0e1d2c3b4a5f"
_DISPUTE_URL = f"https://polar.sh/dashboard/acme/sales/disputes/{_DISPUTE_ID}"

DISPUTE_PAYLOADS: dict[
    NotificationType,
    DisputeOpenedNotificationPayload
    | DisputeResponseReminderNotificationPayload
    | DisputeStatusChangedNotificationPayload
    | ChargebackPreventionRefundNotificationPayload,
] = {
    NotificationType.dispute_opened: DisputeOpenedNotificationPayload(
        dispute_id=_DISPUTE_ID,
        organization_name="Acme",
        amount="$10.00",
        respond_by="2026-12-20T11:53:00+00:00",
        auto_accept_at=None,
        url=_DISPUTE_URL,
    ),
    NotificationType.dispute_response_reminder: (
        DisputeResponseReminderNotificationPayload(
            dispute_id=_DISPUTE_ID,
            organization_name="Acme",
            amount="$10.00",
            respond_by="2026-12-20T11:53:00+00:00",
            url=_DISPUTE_URL,
        )
    ),
    NotificationType.dispute_status_changed: DisputeStatusChangedNotificationPayload(
        dispute_id=_DISPUTE_ID,
        organization_name="Acme",
        amount="$10.00",
        update="won",
        url=_DISPUTE_URL,
    ),
    NotificationType.chargeback_prevention_refund: (
        ChargebackPreventionRefundNotificationPayload(
            order_id="a1b2c3d4-e5f6-7890-abcd-ef1234567890",
            order_number="ACME-0001",
            customer_name="Jane Doe",
            amount=1250,
            currency="usd",
            refund_date="2026-12-20T11:53:00+00:00",
        )
    ),
}

LEAKED_TOKEN_PAYLOADS: dict[
    NotificationType,
    OrganizationAccessTokenLeakedNotificationPayload
    | OAuth2LeakedTokenNotificationPayload,
] = {
    NotificationType.organization_access_token_leaked: (
        OrganizationAccessTokenLeakedNotificationPayload(
            organization_access_token="Production",
            notifier="github",
            url="https://github.com/acme/storefront",
        )
    ),
    NotificationType.oauth2_leaked_token: OAuth2LeakedTokenNotificationPayload(
        client_name="Acme CLI",
        notifier="github",
        url="https://github.com/acme/storefront",
    ),
}

ALL_PAYLOADS: dict[NotificationType, NotificationPayloadBase] = {
    **PAYLOADS,
    **DISPUTE_PAYLOADS,
    **LEAKED_TOKEN_PAYLOADS,
}
