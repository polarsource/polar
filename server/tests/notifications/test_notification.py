import pytest

from polar.auth.permission import roles_with_permission
from polar.email.react import render_email_template
from polar.models.user_organization import OrganizationRole
from polar.notifications.notification import (
    NOTIFICATIONS,
    NotificationDefinition,
    NotificationType,
)
from tests.notifications.payloads import (
    ALL_PAYLOADS,
    DISPUTE_PAYLOADS,
    LEAKED_TOKEN_PAYLOADS,
    MANAGER_PAYLOADS,
    MEMBER_PAYLOADS,
    PAYLOADS,
)


def test_every_type_has_one_definition_and_payload_class() -> None:
    assert set(NOTIFICATIONS) == set(NotificationType)
    assert {t for t, d in NOTIFICATIONS.items() if d.legacy} == set(PAYLOADS)
    assert len({d.payload for d in NOTIFICATIONS.values()}) == len(NotificationType)


@pytest.mark.anyio
@pytest.mark.parametrize("definition", NOTIFICATIONS.values(), ids=lambda d: d.type)
async def test_email_template_renders(definition: NotificationDefinition) -> None:
    payload = ALL_PAYLOADS[definition.type]
    assert type(payload) is definition.payload

    assert await render_email_template(payload.to_email("ada@example.com"))


@pytest.mark.parametrize("role", OrganizationRole)
@pytest.mark.parametrize("type", [*PAYLOADS, *LEAKED_TOKEN_PAYLOADS, *MEMBER_PAYLOADS])
def test_audience_keeps_every_role_notified_today(
    type: NotificationType, role: OrganizationRole
) -> None:
    audience = NOTIFICATIONS[type].audience

    assert audience is None or role in roles_with_permission(audience)


@pytest.mark.parametrize("role", OrganizationRole)
@pytest.mark.parametrize("type", [*DISPUTE_PAYLOADS, *MANAGER_PAYLOADS])
def test_manager_audience_is_owner_and_admin(
    type: NotificationType, role: OrganizationRole
) -> None:
    audience = NOTIFICATIONS[type].audience

    assert audience is not None
    assert (role in roles_with_permission(audience)) == (
        role in {OrganizationRole.owner, OrganizationRole.admin}
    )


def test_target_is_the_resource_the_dashboard_opens() -> None:
    kinds = {
        type: target.kind if (target := payload.target()) else None
        for type, payload in ALL_PAYLOADS.items()
    }

    assert kinds == {
        NotificationType.maintainer_new_product_sale: "order",
        NotificationType.maintainer_new_paid_subscription: "subscription",
        NotificationType.maintainer_new_trial: "subscription",
        NotificationType.maintainer_subscription_cancellation: "subscription",
        NotificationType.maintainer_subscription_renewal: "subscription",
        NotificationType.maintainer_account_credits_granted: None,
        NotificationType.maintainer_file_flagged_malicious: None,
        NotificationType.dispute_opened: "dispute",
        NotificationType.dispute_response_reminder: "dispute",
        NotificationType.dispute_status_changed: "dispute",
        NotificationType.chargeback_prevention_refund: "order",
        NotificationType.organization_access_token_leaked: None,
        NotificationType.oauth2_leaked_token: None,
        NotificationType.webhook_endpoint_disabled: "webhook_endpoint",
        NotificationType.support_case_organization_new_message: "support_case",
        NotificationType.organization_offboarded: None,
        NotificationType.domain_verification_lost: "organization_domain",
        NotificationType.merchant_migration_switch_ready: "merchant_migration",
    }


def test_message_on_a_dispute_opens_the_dispute() -> None:
    payload = ALL_PAYLOADS[NotificationType.support_case_organization_new_message]

    target = payload.model_copy(update={"dispute_id": "dispute"}).target()

    assert target is not None
    assert (target.kind, target.id) == ("dispute", "dispute")


def test_dispute_inbox_title_and_subtitle() -> None:
    texts = {
        type: (payload.title(), payload.subtitle())
        for type, payload in DISPUTE_PAYLOADS.items()
    }

    assert texts == {
        NotificationType.dispute_opened: (
            "Dispute opened",
            "$10.00 · Respond by December 20, 2026",
        ),
        NotificationType.dispute_response_reminder: (
            "Dispute needs your response",
            "$10.00 · Respond by December 20, 2026",
        ),
        NotificationType.dispute_status_changed: ("Dispute won", "$10.00"),
        NotificationType.chargeback_prevention_refund: (
            "Chargeback prevented",
            "$12.50 · Order ACME-0001",
        ),
    }


def test_leaked_token_inbox_title_and_subtitle() -> None:
    texts = {
        type: (payload.title(), payload.subtitle())
        for type, payload in LEAKED_TOKEN_PAYLOADS.items()
    }

    assert texts == {
        NotificationType.organization_access_token_leaked: (
            "Organization access token leaked",
            "Production",
        ),
        NotificationType.oauth2_leaked_token: ("OAuth token leaked", "Acme CLI"),
    }


def test_account_and_developers_inbox_title_and_subtitle() -> None:
    texts = {
        type: (payload.title(), payload.subtitle())
        for type, payload in (MEMBER_PAYLOADS | MANAGER_PAYLOADS).items()
    }

    assert texts == {
        NotificationType.webhook_endpoint_disabled: (
            "Webhook endpoint disabled",
            "https://example.com/webhooks",
        ),
        NotificationType.support_case_organization_new_message: (
            "New support message",
            "Appeal",
        ),
        NotificationType.organization_offboarded: ("Organization offboarded", None),
        NotificationType.domain_verification_lost: (
            "Domain no longer verified",
            "example.com",
        ),
        NotificationType.merchant_migration_switch_ready: (
            "Ready to switch billing to Polar",
            "Migration from Stripe",
        ),
    }


def test_inbox_line_says_who_did_what() -> None:
    lines = {
        type: (payload.title(), payload.subtitle())
        for type, payload in PAYLOADS.items()
    }

    assert lines == {
        NotificationType.maintainer_new_product_sale: (
            "Jane Doe purchased",
            "My Awesome Digital Product · $5.00",
        ),
        NotificationType.maintainer_new_paid_subscription: (
            "John Doe subscribed",
            "My Paid Tier · $5.00/month",
        ),
        NotificationType.maintainer_new_trial: (
            "John Doe started a trial",
            "Pro · ends Oct 12",
        ),
        NotificationType.maintainer_subscription_cancellation: (
            "John Doe canceled",
            "Pro · ends Oct 12",
        ),
        NotificationType.maintainer_subscription_renewal: (
            "Jane Doe renewed",
            "Pro · $5.00 every month",
        ),
        NotificationType.maintainer_account_credits_granted: (
            "Fee credits granted",
            "$50.00",
        ),
        NotificationType.maintainer_file_flagged_malicious: (
            "File flagged as malicious",
            "whitepaper.pdf",
        ),
    }
    trial = PAYLOADS[NotificationType.maintainer_new_trial]
    assert trial.model_copy(update={"trial_end": None}).subtitle() == "Pro"
