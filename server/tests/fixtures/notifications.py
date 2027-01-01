import json
from collections.abc import Awaitable, Callable, Iterable, Mapping
from itertools import product
from typing import Any, cast
from unittest.mock import ANY

import pytest
from pytest_mock import MockerFixture

from polar.config import settings
from polar.models import Organization, User, UserOrganization
from polar.models.user_organization import (
    OrganizationNotificationSettings,
    OrganizationRole,
)
from polar.notifications.notification import NotificationType
from polar.notifications.tasks.dispatch import (
    notifications_dispatch,
    notifications_dispatched,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_user

SETTING_TYPES = (
    NotificationType.maintainer_new_product_sale,
    NotificationType.maintainer_new_paid_subscription,
    NotificationType.maintainer_new_trial,
    NotificationType.maintainer_subscription_renewal,
    NotificationType.maintainer_subscription_cancellation,
    NotificationType.chargeback_prevention_refund,
)

OPTIONAL_SETTINGS = ("new_trial", "subscription_cancellation", "exclude_free_products")

EVERY_LEGACY_SETTINGS = [
    cast(
        OrganizationNotificationSettings,
        {
            "new_order": new_order,
            "new_subscription": new_subscription,
            "subscription_renewal": subscription_renewal,
            "chargeback_prevention": chargeback_prevention,
            **{
                key: value
                for key, value in zip(OPTIONAL_SETTINGS, optional)
                if value is not None
            },
        },
    )
    for (
        new_order,
        new_subscription,
        subscription_renewal,
        chargeback_prevention,
    ) in product([True, False], repeat=4)
    for optional in product([None, True, False], repeat=3)
]

type DeliverEmails = Callable[[], Awaitable[list[Mapping[str, Any]]]]


def assert_default_sender_emails(
    emails: Iterable[Mapping[str, Any]],
    recipients: Iterable[User],
    *,
    template: str,
    subject: str,
    props: Mapping[str, Any],
    options: Mapping[str, Any] = {},
) -> None:
    """
    Each recipient gets one email, from the default sender, printing their address.

    `options` are the `email.send` arguments that differ from the default.
    """
    actual = sorted(
        ({**email, "props_json": json.loads(email["props_json"])} for email in emails),
        key=lambda email: email["to_email_addr"],
    )
    assert actual == [
        {
            "to_email_addr": address,
            "subject": subject,
            "html_content": None,
            "template": template,
            "props_json": {**props, "email": address},
            "from_name": settings.EMAIL_FROM_NAME,
            "from_email_addr": (
                f"{settings.EMAIL_FROM_LOCAL}@{settings.EMAIL_FROM_DOMAIN}"
            ),
            "email_headers": None,
            "reply_to_name": settings.EMAIL_DEFAULT_REPLY_TO_NAME,
            "reply_to_email_addr": settings.EMAIL_DEFAULT_REPLY_TO_EMAIL_ADDRESS,
            "attachments": None,
            "deduplication_key": ANY,
            "unsuppress": False,
            **options,
        }
        for address in sorted(user.email for user in recipients)
    ]


@pytest.fixture
def deliver_emails(mocker: MockerFixture) -> DeliverEmails:
    """
    Dispatches the notifications enqueued since the last call and returns the
    `email.send` jobs enqueued meanwhile.
    """
    enqueue_job_mock = mocker.patch("polar.email.sender.enqueue_job")
    mocker.patch("polar.notifications.service.enqueue_job", new=enqueue_job_mock)

    async def deliver() -> list[Mapping[str, Any]]:
        for job in list(enqueue_job_mock.call_args_list):
            if job.args == ("notifications.dispatch",):
                await notifications_dispatch(**job.kwargs)
        for job in list(enqueue_job_mock.call_args_list):
            if job.args == ("notifications.dispatched",):
                await notifications_dispatched(**job.kwargs)
        emails = [
            job.kwargs
            for job in enqueue_job_mock.call_args_list
            if job.args == ("email.send",)
        ]
        enqueue_job_mock.reset_mock()
        return emails

    return deliver


@pytest.fixture
async def member_by_role_settings_off(
    save_fixture: SaveFixture, organization: Organization
) -> dict[OrganizationRole, User]:
    """One member per role, with every notification setting turned off."""
    members = {role: await create_user(save_fixture) for role in OrganizationRole}
    for role, user in members.items():
        await save_fixture(
            UserOrganization(
                user=user,
                organization=organization,
                role=role,
                notification_preferences={
                    "types": {type: [] for type in SETTING_TYPES},
                    "exclude_free_products": True,
                },
            )
        )
    return members
