from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.email.tasks import email_send
from polar.kit.utils import utc_now
from polar.models import (
    EmailLog,
    Notification,
    NotificationEvent,
    Organization,
    User,
    UserOrganization,
)
from polar.notifications.notification import NotificationType
from polar.notifications.service import notifications as notifications_service
from polar.notifications.tasks.dispatch import notifications_dispatch
from polar.notifications.tasks.prune import notifications_prune
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.notifications.payloads import PAYLOADS


@pytest.fixture
def enqueue_job_mock(mocker: MockerFixture) -> MagicMock:
    mock = mocker.patch("polar.notifications.service.enqueue_job")
    mocker.patch("polar.email.sender.enqueue_job", new=mock)
    return mock


def enqueued_jobs(enqueue_job_mock: MagicMock, actor: str) -> list[Mapping[str, Any]]:
    return [
        call.kwargs for call in enqueue_job_mock.call_args_list if call.args == (actor,)
    ]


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
        PAYLOADS[type],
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
        assert event.dispatched_at is not None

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

    async def test_replay_enqueues_nothing_twice(
        self,
        enqueue_job_mock: MagicMock,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
        user_second: User,
    ) -> None:
        await save_fixture(UserOrganization(user=user, organization=organization))
        event = await notify(
            session, organization, NotificationType.maintainer_file_flagged_malicious
        )
        await notifications_dispatch(event_id=event.id)
        enqueue_job_mock.reset_mock()

        await notifications_dispatch(event_id=event.id)
        enqueue_job_mock.assert_not_called()

        # Two deliveries of the job can both read the event before either commits:
        # only a member without a row yet is notified
        event.dispatched_at = None
        await save_fixture(event)
        await save_fixture(
            UserOrganization(user=user_second, organization=organization)
        )
        await notifications_dispatch(event_id=event.id)

        rows = (await session.scalars(select(Notification))).all()
        assert len(rows) == 2
        late_row = next(row for row in rows if row.user_id == user_second.id)
        assert enqueued_jobs(enqueue_job_mock, "notifications.push") == [
            {"notification_id": late_row.id}
        ]
        assert [
            email["to_email_addr"]
            for email in enqueued_jobs(enqueue_job_mock, "email.send")
        ] == [user_second.email]
        assert event.dispatched_at is not None
