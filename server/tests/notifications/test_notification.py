import pytest

from polar.auth.permission import roles_with_permission
from polar.email.react import render_email_template
from polar.models.user_organization import OrganizationRole
from polar.notifications.notification import (
    NOTIFICATIONS,
    NotificationDefinition,
    NotificationType,
)
from tests.notifications.payloads import PAYLOADS


def test_every_type_has_one_definition_and_payload_class() -> None:
    assert set(NOTIFICATIONS) == set(NotificationType)
    assert len({d.payload for d in NOTIFICATIONS.values()}) == len(NotificationType)


@pytest.mark.anyio
@pytest.mark.parametrize("definition", NOTIFICATIONS.values(), ids=lambda d: d.type)
async def test_email_template_renders(definition: NotificationDefinition) -> None:
    payload = PAYLOADS[definition.type]
    assert type(payload) is definition.payload

    assert await render_email_template(payload.to_email())


@pytest.mark.parametrize("role", OrganizationRole)
@pytest.mark.parametrize("type", NotificationType)
def test_audience_keeps_every_role_notified_today(
    type: NotificationType, role: OrganizationRole
) -> None:
    audience = NOTIFICATIONS[type].audience

    assert audience is None or role in roles_with_permission(audience)


def test_target_is_the_resource_the_dashboard_opens() -> None:
    kinds = {
        type: target.kind if (target := payload.target()) else None
        for type, payload in PAYLOADS.items()
    }

    assert kinds == {
        NotificationType.maintainer_new_product_sale: "order",
        NotificationType.maintainer_new_paid_subscription: "subscription",
        NotificationType.maintainer_new_trial: "subscription",
        NotificationType.maintainer_subscription_cancellation: "subscription",
        NotificationType.maintainer_subscription_renewal: "subscription",
        NotificationType.maintainer_account_credits_granted: None,
        NotificationType.maintainer_file_flagged_malicious: None,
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
