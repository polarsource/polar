"""
`GET /v1/notifications` as the installed mobile app reads it.

The app parses `notifications[].{id, created_at, type, payload}` and
`last_read_notification_id`. A change to this JSON breaks app versions that never
update, so the expected payloads are frozen in `testdata/legacy_notifications.json`.
"""

import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.kit.utils import utc_now
from polar.models import (
    Notification,
    NotificationEvent,
    Organization,
    User,
    UserNotification,
    UserOrganization,
)
from polar.notifications.notification import NOTIFICATIONS, NotificationType
from polar.notifications.service import PartialNotification, preferences_from_legacy
from polar.notifications.service import notifications as notifications_service
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.notifications.payloads import ALL_PAYLOADS, PAYLOADS

FROZEN_PAYLOADS: dict[str, dict[str, Any]] = json.loads(
    (Path(__file__).parent / "testdata" / "legacy_notifications.json").read_text()
)


@pytest.fixture
async def member(
    save_fixture: SaveFixture, user_organization: UserOrganization
) -> UserOrganization:
    user_organization.notification_settings = {
        "new_order": True,
        "new_subscription": True,
        "new_trial": True,
        "chargeback_prevention": True,
        "subscription_renewal": True,
        "subscription_cancellation": True,
    }
    user_organization.notification_preferences = preferences_from_legacy(
        user_organization.notification_settings
    )
    await save_fixture(user_organization)
    return user_organization


async def _write_with_old_path(
    session: AsyncSession, organization: Organization, type: NotificationType
) -> Notification:
    await notifications_service.send_to_org_members(
        session,
        organization.id,
        PartialNotification(type=type, payload=PAYLOADS[type]),
    )
    statement = select(Notification).where(
        Notification.type == type, Notification.event_id.is_(None)
    )
    return (await session.scalars(statement)).one()


async def _write_with_new_path(
    session: AsyncSession, organization: Organization, type: NotificationType
) -> Notification:
    await notifications_service.notify(
        session, organization, ALL_PAYLOADS[type], dedup_key="key-1"
    )
    event_id = (await session.scalars(select(NotificationEvent.id))).one()
    await notifications_service.dispatch(session, event_id)
    statement = select(Notification).where(Notification.event_id == event_id)
    return (await session.scalars(statement)).one()


@pytest.mark.anyio
@pytest.mark.auth
class TestGet:
    @pytest.mark.parametrize("type", PAYLOADS)
    async def test_serves_frozen_json_whichever_path_wrote_the_row(
        self,
        type: NotificationType,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        member: UserOrganization,
    ) -> None:
        old = await _write_with_old_path(session, organization, type)
        new = await _write_with_new_path(session, organization, type)

        response = await client.get("/v1/notifications")

        assert response.status_code == 200
        assert response.json() == {
            "notifications": [
                {
                    "id": str(row.id),
                    "created_at": row.created_at.isoformat().replace("+00:00", "Z"),
                    "type": type.value,
                    "payload": FROZEN_PAYLOADS[type],
                }
                for row in (new, old)
            ],
            "last_read_notification_id": None,
        }

    async def test_serves_the_100_newest_first(
        self, client: AsyncClient, session: AsyncSession, user: User
    ) -> None:
        type = NotificationType.maintainer_account_credits_granted
        rows = [
            Notification(
                user_id=user.id,
                type=type,
                payload=FROZEN_PAYLOADS[type],
                created_at=utc_now() - timedelta(minutes=age),
            )
            for age in range(101)
        ]
        session.add_all(rows)
        await session.flush()

        response = await client.get("/v1/notifications")

        assert [n["id"] for n in response.json()["notifications"]] == [
            str(row.id) for row in rows[:100]
        ]

    async def test_hides_types_the_installed_app_cannot_parse(
        self,
        mocker: MockerFixture,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        member: UserOrganization,
    ) -> None:
        hidden = NotificationType.maintainer_file_flagged_malicious
        mocker.patch.dict(
            NOTIFICATIONS, {hidden: replace(NOTIFICATIONS[hidden], legacy=False)}
        )
        await _write_with_old_path(session, organization, hidden)
        served = await _write_with_old_path(
            session, organization, NotificationType.maintainer_account_credits_granted
        )

        response = await client.get("/v1/notifications")

        assert [n["id"] for n in response.json()["notifications"]] == [str(served.id)]

    async def test_member_with_only_newer_types_has_an_empty_list(
        self,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        member: UserOrganization,
    ) -> None:
        newer = await _write_with_new_path(
            session, organization, NotificationType.dispute_opened
        )

        response = await client.get("/v1/notifications")

        assert response.status_code == 200
        assert response.json() == {
            "notifications": [],
            "last_read_notification_id": None,
        }

        response = await client.post(
            "/v1/notifications/read", json={"notification_id": str(newer.id)}
        )

        assert response.status_code == 200
        assert (await client.get("/v1/notifications")).json()["notifications"] == []
        assert await session.scalar(select(Notification.read_at)) is None

    async def test_last_read_is_the_newest_of_read_rows_and_stored_cursor(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
    ) -> None:
        type = NotificationType.maintainer_account_credits_granted
        newest, middle, oldest = rows = [
            Notification(
                user=user,
                type=type,
                payload=FROZEN_PAYLOADS[type],
                created_at=utc_now() - timedelta(minutes=age),
            )
            for age in range(3)
        ]
        session.add_all(rows)
        await session.flush()
        await save_fixture(
            UserNotification(user_id=user.id, last_read_notification_id=middle.id)
        )

        oldest.read_at = utc_now()
        await save_fixture(oldest)
        response = await client.get("/v1/notifications")
        assert response.json()["last_read_notification_id"] == str(middle.id)

        newest.read_at = utc_now()
        await save_fixture(newest)
        response = await client.get("/v1/notifications")
        assert response.json()["last_read_notification_id"] == str(newest.id)

    async def test_last_read_stops_before_an_older_unread_row(
        self,
        client: AsyncClient,
        session: AsyncSession,
        user: User,
    ) -> None:
        type = NotificationType.maintainer_account_credits_granted
        newest, _, oldest = rows = [
            Notification(
                user=user,
                type=type,
                payload=FROZEN_PAYLOADS[type],
                created_at=utc_now() - timedelta(minutes=age),
            )
            for age in range(3)
        ]
        newest.read_at = oldest.read_at = utc_now()
        session.add_all(rows)
        await session.flush()

        response = await client.get("/v1/notifications")

        assert response.json()["last_read_notification_id"] == str(oldest.id)


@pytest.mark.anyio
@pytest.mark.auth
async def test_mark_read_leaves_types_the_installed_app_cannot_see(
    mocker: MockerFixture,
    client: AsyncClient,
    session: AsyncSession,
    organization: Organization,
    member: UserOrganization,
) -> None:
    hidden_type = NotificationType.maintainer_file_flagged_malicious
    mocker.patch.dict(
        NOTIFICATIONS, {hidden_type: replace(NOTIFICATIONS[hidden_type], legacy=False)}
    )
    hidden = await _write_with_old_path(session, organization, hidden_type)
    served = await _write_with_old_path(
        session, organization, NotificationType.maintainer_account_credits_granted
    )

    response = await client.post(
        "/v1/notifications/read", json={"notification_id": str(served.id)}
    )

    assert response.status_code == 200
    read = await session.scalars(
        select(Notification.id).where(Notification.read_at.is_not(None))
    )
    assert read.all() == [served.id]
    assert hidden.id != served.id
