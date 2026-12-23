from datetime import timedelta
from uuid import UUID

import pytest
from httpx2 import AsyncClient

from polar.kit.utils import utc_now
from polar.models import Notification, Organization, User, UserOrganization
from polar.notifications.notification import (
    MaintainerAccountCreditsGrantedNotificationPayload,
    NotificationType,
)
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
