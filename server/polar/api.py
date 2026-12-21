from fastapi import APIRouter

from polar.account.endpoints import router as accounts_router
from polar.agent.endpoints import router as agent_router
from polar.auth.endpoints import router as auth_router
from polar.benefit.endpoints import router as benefits_router
from polar.benefit.grant.endpoints import router as benefit_grants_router
from polar.benefit.strategies.slack_shared_channel.endpoints import (
    router as slack_shared_channel_benefit_router,
)
from polar.catalog.endpoints import router as catalog_router
from polar.catalog_migration.endpoints import router as catalog_migration_router
from polar.checkout.endpoints import router as checkout_router
from polar.checkout_link.endpoints import router as checkout_link_router
from polar.cli.endpoints import router as cli_router
from polar.custom_field.endpoints import router as custom_field_router
from polar.customer.endpoints import router as customer_router
from polar.customer_meter.endpoints import router as customer_meter_router
from polar.customer_portal.endpoints import router as customer_portal_router
from polar.customer_seat.endpoints import router as customer_seat_router
from polar.customer_session.endpoints import router as customer_session_router
from polar.declarative_config.endpoints import router as declarative_config_router
from polar.discount.endpoints import router as discount_router
from polar.dispute.endpoints import router as dispute_router
from polar.email_update.endpoints import router as email_update_router
from polar.event.endpoints import ingest_router as event_ingest_router
from polar.event.endpoints import router as event_router
from polar.event_type.endpoints import router as event_type_router
from polar.eventstream.endpoints import router as stream_router
from polar.federation_policy.endpoints import router as federation_policy_router
from polar.feedback.endpoints import router as feedback_router
from polar.file.endpoints import router as files_router
from polar.integrations.chargeback_stop.endpoints import (
    router as chargeback_stop_router,
)
from polar.integrations.chargeback_stop.real_time.endpoints import (
    router as chargeback_stop_real_time_router,
)
from polar.integrations.discord.endpoints import router as discord_router
from polar.integrations.github.endpoints import router as github_router
from polar.integrations.github_repository_benefit.endpoints import (
    router as github_repository_benefit_router,
)
from polar.integrations.payment_retry_alert.endpoints import (
    router as payment_retry_alert_router,
)
from polar.integrations.plain.endpoints import router as plain_router
from polar.integrations.polar.endpoints import router as polar_self_router
from polar.integrations.resend.endpoints import router as resend_router
from polar.integrations.revenuecat.endpoints import router as revenuecat_router
from polar.integrations.slack.endpoints import router as slack_router
from polar.integrations.stripe.endpoints import router as stripe_router
from polar.license_key.endpoints import router as license_key_router
from polar.mcp_event.endpoints import router as mcp_event_router
from polar.member.endpoints import customer_members_router
from polar.member.endpoints import router as member_router
from polar.merchant_migration.endpoints import router as merchant_migration_router
from polar.meter.endpoints import router as meter_router
from polar.metrics.endpoints import router as metrics_router
from polar.notifications.endpoints import router as notifications_router
from polar.oauth2.endpoints.oauth2 import router as oauth2_router
from polar.order.endpoints import router as order_router
from polar.organization.endpoints import router as organization_router
from polar.organization_access_token.endpoints import (
    router as organization_access_token_router,
)
from polar.organization_domain.endpoints import router as organization_domain_router
from polar.organization_email.endpoints import router as organization_email_router
from polar.organization_invitation.endpoints import (
    organization_router as organization_invitation_organization_router,
)
from polar.organization_invitation.endpoints import (
    router as organization_invitation_router,
)
from polar.outpost.endpoints import router as outpost_router
from polar.payment.endpoints import router as payment_router
from polar.payout.endpoints import router as payout_router
from polar.payout_account.endpoints import router as payout_account_router
from polar.personal_access_token.endpoints import router as pat_router
from polar.product.endpoints import router as product_router
from polar.refund.endpoints import router as refund_router
from polar.search.endpoints import router as search_router
from polar.sso.endpoints import router as sso_router
from polar.subscription.endpoints import router as subscription_router
from polar.support_case.endpoints import router as support_case_router
from polar.tax.endpoints import router as tax_router
from polar.transaction.endpoints import router as transaction_router
from polar.user.endpoints import router as user_router
from polar.wallet.endpoints import router as wallet_router
from polar.webhook.endpoints import router as webhook_router
from polar.webhook.platform_endpoints import router as platform_webhook_router

router = APIRouter(prefix="/v1")

# /events
router.include_router(event_router)
router.include_router(event_ingest_router)
# /customer-portal
router.include_router(customer_portal_router)
# /customers
router.include_router(customer_router)
# /checkouts
router.include_router(checkout_router)
# /subscriptions
router.include_router(subscription_router)
# /products
router.include_router(product_router)
# /users
router.include_router(user_router)
# /license-keys
router.include_router(license_key_router)
# /orders
router.include_router(order_router)
# /organizations
router.include_router(organization_router)
# /customer-meters
router.include_router(customer_meter_router)
# /metrics
router.include_router(metrics_router)
# /discounts
router.include_router(discount_router)
# /oauth2
router.include_router(oauth2_router)
# /meters
router.include_router(meter_router)
# /integrations/stripe
router.include_router(stripe_router)
# /benefits
router.include_router(benefits_router)
# /notifications
router.include_router(notifications_router)
# /payments
router.include_router(payment_router)
# /disputes
router.include_router(dispute_router)
# /refunds
router.include_router(refund_router)
# /webhooks
router.include_router(webhook_router)
router.include_router(platform_webhook_router)
# /mcp/events
router.include_router(mcp_event_router)
# /stream
router.include_router(stream_router)
# /benefit-grants
router.include_router(benefit_grants_router)
# /checkout-links
router.include_router(checkout_link_router)
# /payouts
router.include_router(payout_router)
# /transactions
router.include_router(transaction_router)
# /auth
router.include_router(auth_router)
# /support-cases
router.include_router(support_case_router)
# /customer-sessions
router.include_router(customer_session_router)
# /payout-accounts
router.include_router(payout_account_router)
# /files
router.include_router(files_router)
# /members
router.include_router(member_router)
# /seats
router.include_router(customer_seat_router)
# /organizations/{id}/domains
router.include_router(organization_domain_router)
# /custom-fields
router.include_router(custom_field_router)
# /organization-access-tokens
router.include_router(organization_access_token_router)
router.include_router(organization_email_router)
# /organization-invitations
router.include_router(organization_invitation_router)
# /organizations/{id}/invitations
router.include_router(organization_invitation_organization_router)
# /wallets
router.include_router(wallet_router)
# /event-types
router.include_router(event_type_router)
# /customers/{id}/members (nested member CRUD; defined in the member module)
router.include_router(customer_members_router)
# /integrations/plain
router.include_router(plain_router)
# /taxes
router.include_router(tax_router)
# /integrations/resend
router.include_router(resend_router)
# /merchant-migrations
router.include_router(merchant_migration_router)
# /search
router.include_router(search_router)
# /personal_access_tokens
router.include_router(pat_router)
# /cli
router.include_router(cli_router)
# /integrations/github_repository_benefit
router.include_router(github_repository_benefit_router)
# /accounts
router.include_router(accounts_router)
# /integrations/polar
router.include_router(polar_self_router)
# /integrations/chargeback-stop
router.include_router(chargeback_stop_router)
router.include_router(chargeback_stop_real_time_router)
# /integrations/payment-retry-alert
router.include_router(payment_retry_alert_router)
# /integrations/discord
router.include_router(discord_router)
# /feedbacks
router.include_router(feedback_router)
# /update-email
router.include_router(email_update_router)
# /catalogs
router.include_router(catalog_migration_router)
router.include_router(catalog_router)
# /config
router.include_router(declarative_config_router)
# /agent
router.include_router(agent_router)
# /organizations/{id}/revenuecat
router.include_router(revenuecat_router)
# /integrations/slack
router.include_router(slack_router)
# /organizations/{id}/sso-connections
router.include_router(sso_router)
# /organizations/{id}/federation-policies
router.include_router(federation_policy_router)
# /integrations/github
router.include_router(github_router)
# /outpost
router.include_router(outpost_router)
# /benefits/slack
router.include_router(slack_shared_channel_benefit_router)
