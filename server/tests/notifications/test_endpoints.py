from datetime import datetime, timedelta
from uuid import UUID

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select

from polar.kit.utils import utc_now
from polar.models import Notification, Organization, User, UserOrganization
from polar.notifications.notification import (
    MaintainerAccountCreditsGrantedNotificationPayload,
    NotificationType,
)
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture


async def create_notification(
    save_fixture: SaveFixture,
    user: User,
    *,
    organization_id: UUID | None = None,
    age: timedelta = timedelta(),
) -> Notification:
    notification = Notification(
        user_id=user.id,
        organization_id=organization_id,
        type=NotificationType.maintainer_account_credits_granted,
        payload=MaintainerAccountCreditsGrantedNotificationPayload(
            organization_name="Acme", amount=5000
        ).model_dump(mode="json"),
        created_at=utc_now() - age,
    )
    await save_fixture(notification)
    return notification


async def get_read_at_by_id(session: AsyncSession) -> dict[UUID, datetime | None]:
    result = await session.execute(select(Notification.id, Notification.read_at))
    return {id: read_at for id, read_at in result.tuples()}


@pytest.mark.anyio
@pytest.mark.auth
async def test_get(client: AsyncClient) -> None:
    response = await client.get("/v1/notifications")

    assert response.status_code == 200


@pytest.mark.anyio
@pytest.mark.auth
async def test_get_hides_organization_after_member_removal(
    client: AsyncClient,
    save_fixture: SaveFixture,
    user: User,
    organization: Organization,
    organization_second: Organization,
    user_organization: UserOrganization,
) -> None:
    removed_membership = UserOrganization(user=user, organization=organization_second)
    removed_membership.set_deleted_at()
    await save_fixture(removed_membership)

    without_organization = await create_notification(
        save_fixture, user, age=timedelta(hours=1)
    )
    accessible = await create_notification(
        save_fixture, user, organization_id=organization.id
    )
    await create_notification(
        save_fixture, user, organization_id=organization_second.id
    )

    response = await client.get("/v1/notifications")

    assert response.status_code == 200
    assert [n["id"] for n in response.json()["notifications"]] == [
        str(accessible.id),
        str(without_organization.id),
    ]


@pytest.mark.anyio
@pytest.mark.auth
async def test_mark_read_sets_read_at_on_target_and_older(
    client: AsyncClient, session: AsyncSession, save_fixture: SaveFixture, user: User
) -> None:
    already_read_at = utc_now() - timedelta(days=1)
    already_read = await create_notification(save_fixture, user, age=timedelta(hours=3))
    already_read.read_at = already_read_at
    await save_fixture(already_read)
    older = await create_notification(save_fixture, user, age=timedelta(hours=2))
    target = await create_notification(save_fixture, user, age=timedelta(hours=1))
    newer = await create_notification(save_fixture, user)

    response = await client.post(
        "/v1/notifications/read", json={"notification_id": str(target.id)}
    )

    assert response.status_code == 200
    read_at = await get_read_at_by_id(session)
    assert read_at[already_read.id] == already_read_at
    assert read_at[older.id] is not None
    assert read_at[target.id] is not None
    assert read_at[newer.id] is None

    response = await client.get("/v1/notifications")
    assert response.json()["last_read_notification_id"] == str(target.id)


@pytest.mark.anyio
@pytest.mark.auth
async def test_mark_read_ignores_notification_of_another_user(
    client: AsyncClient,
    session: AsyncSession,
    save_fixture: SaveFixture,
    user: User,
    user_second: User,
) -> None:
    own = await create_notification(save_fixture, user, age=timedelta(hours=1))
    other = await create_notification(save_fixture, user_second)

    response = await client.post(
        "/v1/notifications/read", json={"notification_id": str(other.id)}
    )

    assert response.status_code == 200
    assert await get_read_at_by_id(session) == {own.id: None, other.id: None}
