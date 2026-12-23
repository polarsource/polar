from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import MagicMock, call
from uuid import UUID

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.auth.permission import OrganizationPermission
from polar.email.tasks import email_send
from polar.kit.utils import utc_now
from polar.models import (
    EmailLog,
    Notification,
    NotificationEvent,
    NotificationRecipient,
    Organization,
    User,
    UserOrganization,
)
from polar.models.user_organization import (
    OrganizationRole,
)
from polar.notifications.notification import NOTIFICATIONS, NotificationType
from polar.notifications.service import PartialNotification
from polar.notifications.service import notifications as notifications_service
from polar.notifications.tasks.dispatch import (
    notifications_dispatch,
    notifications_dispatched,
)
from polar.notifications.tasks.email import notifications_send
from polar.notifications.tasks.prune import notifications_prune
from polar.notifications.tasks.push import notifications_push
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_user
from tests.notifications.payloads import ALL_PAYLOADS, PAYLOADS


@pytest.fixture
def enqueue_job_mock(mocker: MockerFixture) -> MagicMock:
    mock = mocker.patch("polar.notifications.service.enqueue_job")
    mocker.patch("polar.email.sender.enqueue_job", new=mock)
    return mock


def enqueued_jobs(enqueue_job_mock: MagicMock, actor: str) -> list[Mapping[str, Any]]:
    return [
        call.kwargs for call in enqueue_job_mock.call_args_list if call.args == (actor,)
    ]


async def deliveries(
    session: AsyncSession, enqueue_job_mock: MagicMock, *, from_event: bool
) -> tuple[dict[UUID, Any], set[UUID], dict[str, Any]]:
    """Inbox rows and pushes by user id, emails by address."""
    rows = (
        await session.scalars(
            select(Notification).where(
                Notification.event_id.is_not(None)
                if from_event
                else Notification.event_id.is_(None)
            )
        )
    ).all()
    user_ids = {row.id: row.user_id for row in rows}
    return (
        {row.user_id: (row.organization_id, row.type, row.payload) for row in rows},
        {
            user_ids[job["notification_id"]]
            for job in enqueued_jobs(enqueue_job_mock, "notifications.push")
        },
        {
            email["to_email_addr"]: {**email, "deduplication_key": None}
            for email in enqueued_jobs(enqueue_job_mock, "email.send")
        },
    )


async def notify(
    session: AsyncSession,
    organization: Organization,
    type: NotificationType,
    *,
    is_free_product: bool = False,
) -> NotificationEvent:
    await notifications_service.notify(
        session,
        organization,
        ALL_PAYLOADS[type],
        dedup_key="key-1",
        is_free_product=is_free_product,
    )
    return (await session.scalars(select(NotificationEvent))).one()


async def create_event(
    save_fixture: SaveFixture, organization: Organization, *, created_at: datetime
) -> NotificationEvent:
    event = NotificationEvent(
        organization_id=organization.id,
        type=NotificationType.maintainer_account_credits_granted,
        payload={},
        dedup_key=created_at.isoformat(),
        is_free_product=False,
        created_at=created_at,
    )
    await save_fixture(event)
    return event


async def create_notification(
    save_fixture: SaveFixture,
    user: User,
    *,
    created_at: datetime,
    event: NotificationEvent | None = None,
) -> Notification:
    notification = Notification(
        user_id=user.id,
        event_id=event.id if event else None,
        type=NotificationType.maintainer_account_credits_granted,
        payload={},
        created_at=created_at,
    )
    await save_fixture(notification)
    return notification


@pytest.mark.anyio
class TestNotificationsPrune:
    async def test_deletes_events_past_retention_period(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
        user_second: User,
    ) -> None:
        expired_at = utc_now() - timedelta(days=91)
        retained_at = utc_now() - timedelta(days=89)
        expired = await create_event(save_fixture, organization, created_at=expired_at)
        retained = await create_event(
            save_fixture, organization, created_at=retained_at
        )
        for member in (user, user_second):
            await create_notification(
                save_fixture, member, created_at=expired_at, event=expired
            )
        retained_row = await create_notification(
            save_fixture, user, created_at=retained_at, event=retained
        )
        legacy_row = await create_notification(
            save_fixture, user, created_at=expired_at
        )

        await notifications_prune()

        events = await session.scalars(select(NotificationEvent.id))
        assert set(events) == {retained.id}
        rows = await session.scalars(select(Notification.id))
        assert set(rows) == {retained_row.id, legacy_row.id}


@pytest.mark.anyio
class TestNotificationsDispatch:
    async def test_delivers_to_every_member(
        self,
        enqueue_job_mock: MagicMock,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
        user_second: User,
    ) -> None:
        for member in (user, user_second):
            await save_fixture(UserOrganization(user=member, organization=organization))
        type = NotificationType.maintainer_file_flagged_malicious
        event = await notify(session, organization, type)

        await notifications_dispatch(event_id=event.id)

        rows = (await session.scalars(select(Notification))).all()
        assert {(row.user_id, row.event_id, row.organization_id) for row in rows} == {
            (member.id, event.id, organization.id) for member in (user, user_second)
        }
        for row in rows:
            assert row.type == type
            assert row.payload == PAYLOADS[type].model_dump(mode="json")
        assert enqueue_job_mock.call_args_list[-1] == call(
            "notifications.dispatched", event_id=event.id
        )

        assert {
            job["notification_id"]
            for job in enqueued_jobs(enqueue_job_mock, "notifications.push")
        } == {row.id for row in rows}
        emails = enqueued_jobs(enqueue_job_mock, "email.send")
        assert sorted(email["to_email_addr"] for email in emails) == sorted(
            [user.email, user_second.email]
        )

        await email_send(**emails[0])

        email_log = (await session.scalars(select(EmailLog))).one()
        assert email_log.to_email_addr == emails[0]["to_email_addr"]
        assert email_log.email_template == PAYLOADS[type].template_name()
        assert email_log.subject == PAYLOADS[type].subject()
        assert email_log.deduplication_key == event.dedup_key

    @pytest.mark.auth
    async def test_push_chosen_on_a_type_the_app_cannot_list_reaches_the_device(
        self,
        mocker: MockerFixture,
        enqueue_job_mock: MagicMock,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
    ) -> None:
        type = NotificationType.dispute_opened
        await save_fixture(
            UserOrganization(
                user=user,
                organization=organization,
                role=OrganizationRole.owner,
                notification_preferences={
                    "types": {type: ["email", "inbox", "push"]},
                    "exclude_free_products": False,
                },
            )
        )
        await save_fixture(
            NotificationRecipient(
                user=user, platform="ios", expo_push_token="ExponentPushToken[1]"
            )
        )
        publish_mock = mocker.patch(
            "polar.notifications.tasks.push._push_client.publish"
        )
        event = await notify(session, organization, type)

        await notifications_dispatch(event_id=event.id)
        [push] = enqueued_jobs(enqueue_job_mock, "notifications.push")
        await notifications_push(**push)

        [message] = publish_mock.call_args.args
        assert message.to == "ExponentPushToken[1]"
        assert message.body == ALL_PAYLOADS[type].subject()
        response = await client.get("/v1/notifications")
        assert response.json()["notifications"] == []

    async def test_replay_delivers_again_until_dispatched(
        self,
        enqueue_job_mock: MagicMock,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
    ) -> None:
        await save_fixture(UserOrganization(user=user, organization=organization))
        event = await notify(
            session, organization, NotificationType.maintainer_file_flagged_malicious
        )
        enqueue_job_mock.reset_mock()
        await notifications_dispatch(event_id=event.id)
        jobs = enqueue_job_mock.call_args_list.copy()
        enqueue_job_mock.reset_mock()

        # The jobs of the first delivery may never have reached the queue
        await notifications_dispatch(event_id=event.id)

        assert enqueue_job_mock.call_args_list == jobs
        assert len((await session.scalars(select(Notification))).all()) == 1

        await notifications_dispatched(event_id=event.id)
        enqueue_job_mock.reset_mock()
        await notifications_dispatch(event_id=event.id)

        assert await session.scalar(select(NotificationEvent.dispatched_at))
        enqueue_job_mock.assert_not_called()

    async def test_skips_roles_outside_the_audience(
        self,
        mocker: MockerFixture,
        enqueue_job_mock: MagicMock,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        type = NotificationType.maintainer_account_credits_granted
        definition = replace(
            NOTIFICATIONS[type], audience=OrganizationPermission.finance_read
        )
        mocker.patch.dict(NOTIFICATIONS, {type: definition})
        users = {role: await create_user(save_fixture) for role in OrganizationRole}
        for role, user in users.items():
            await save_fixture(
                UserOrganization(user=user, organization=organization, role=role)
            )
        event = await notify(session, organization, type)

        await notifications_dispatch(event_id=event.id)

        rows = (await session.scalars(select(Notification))).all()
        assert {row.user_id for row in rows} == {
            users[role].id
            for role in (
                OrganizationRole.owner,
                OrganizationRole.admin,
                OrganizationRole.finance,
            )
        }
        assert len(enqueued_jobs(enqueue_job_mock, "email.send")) == 3
        assert len(enqueued_jobs(enqueue_job_mock, "notifications.push")) == 3

    async def test_sends_only_on_the_channels_a_member_chose(
        self,
        enqueue_job_mock: MagicMock,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        type = NotificationType.maintainer_new_product_sale

        async def create_member(channels: list[str]) -> User:
            user = await create_user(save_fixture)
            await save_fixture(
                UserOrganization(
                    user=user,
                    organization=organization,
                    notification_preferences={
                        "types": {type: channels},
                        "exclude_free_products": False,
                    },
                )
            )
            return user

        every_channel = await create_member(["email", "inbox", "push"])
        inbox_and_email = await create_member(["email", "inbox"])
        inbox_and_push = await create_member(["inbox", "push"])
        inbox_only = await create_member(["inbox"])
        await create_member([])
        event = await notify(session, organization, type)

        await notifications_dispatch(event_id=event.id)

        rows = (await session.scalars(select(Notification))).all()
        user_ids = {row.id: row.user_id for row in rows}
        assert set(user_ids.values()) == {
            every_channel.id,
            inbox_and_email.id,
            inbox_and_push.id,
            inbox_only.id,
        }
        assert {
            email["to_email_addr"]
            for email in enqueued_jobs(enqueue_job_mock, "email.send")
        } == {every_channel.email, inbox_and_email.email}
        assert {
            user_ids[push["notification_id"]]
            for push in enqueued_jobs(enqueue_job_mock, "notifications.push")
        } == {every_channel.id, inbox_and_push.id}

    @pytest.mark.parametrize("is_free_product", [False, True])
    @pytest.mark.parametrize("type", PAYLOADS)
    async def test_delivers_what_send_to_org_members_delivers(
        self,
        type: NotificationType,
        is_free_product: bool,
        enqueue_job_mock: MagicMock,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        choices = [["email", "inbox", "push"]]
        if not NOTIFICATIONS[type].required_channels:
            choices.append([])
        members = [
            UserOrganization(
                user=await create_user(save_fixture),
                organization=organization,
                notification_preferences={
                    "types": {type: channels},
                    "exclude_free_products": exclude_free_products,
                },
            )
            for channels in choices
            for exclude_free_products in (False, True)
        ]
        session.add_all(members)
        await session.flush()

        await notifications_service.send_to_org_members(
            session,
            organization.id,
            PartialNotification(type=type, payload=PAYLOADS[type]),
            is_free_product=is_free_product,
        )
        for job in enqueued_jobs(enqueue_job_mock, "notifications.send"):
            await notifications_send(**job)
        expected = await deliveries(session, enqueue_job_mock, from_event=False)
        enqueue_job_mock.reset_mock()

        await notify(session, organization, type, is_free_product=is_free_product)
        await notifications_dispatch(
            **enqueued_jobs(enqueue_job_mock, "notifications.dispatch")[0]
        )

        assert await deliveries(session, enqueue_job_mock, from_event=True) == expected

    async def test_repeated_notify_keeps_the_first_free_product_flag(
        self,
        enqueue_job_mock: MagicMock,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
    ) -> None:
        await save_fixture(
            UserOrganization(
                user=user,
                organization=organization,
                notification_preferences={"types": {}, "exclude_free_products": True},
            )
        )
        type = NotificationType.maintainer_new_product_sale
        await notify(session, organization, type, is_free_product=True)
        await notify(session, organization, type, is_free_product=False)

        await notifications_dispatch(
            **enqueued_jobs(enqueue_job_mock, "notifications.dispatch")[-1]
        )

        assert (await session.scalars(select(Notification))).all() == []
        assert enqueued_jobs(enqueue_job_mock, "email.send") == []
