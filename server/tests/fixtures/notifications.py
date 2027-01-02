from collections.abc import Awaitable, Callable, Mapping
from typing import Any

import pytest
from pytest_mock import MockerFixture

from polar.models import Organization, User, UserOrganization
from polar.models.user_organization import OrganizationRole
from polar.notifications.tasks.dispatch import (
    notifications_dispatch,
    notifications_dispatched,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_user

type DeliverEmails = Callable[[], Awaitable[list[Mapping[str, Any]]]]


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
                notification_settings={
                    "new_order": False,
                    "new_subscription": False,
                    "new_trial": False,
                    "subscription_renewal": False,
                    "subscription_cancellation": False,
                    "chargeback_prevention": False,
                    "exclude_free_products": True,
                },
            )
        )
    return members
