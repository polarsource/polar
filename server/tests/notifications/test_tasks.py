from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from polar.kit.utils import utc_now
from polar.models import Notification, NotificationEvent, Organization, User
from polar.notifications.notification import NotificationType
from polar.notifications.tasks.prune import notifications_prune
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture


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
