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
