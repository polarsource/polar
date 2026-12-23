from dataclasses import replace
from datetime import datetime, timedelta
from uuid import UUID

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.auth.permission import OrganizationPermission
from polar.kit.utils import utc_now
from polar.models import Notification, Organization, User, UserOrganization
from polar.models.user_organization import OrganizationRole
from polar.notifications.notification import NOTIFICATIONS, NotificationType
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.notifications.payloads import PAYLOADS


async def create_notification(
    save_fixture: SaveFixture,
    user: User,
    *,
    organization_id: UUID | None = None,
    type: NotificationType = NotificationType.maintainer_account_credits_granted,
    age: timedelta = timedelta(),
    read_at: datetime | None = None,
) -> Notification:
    notification = Notification(
        user_id=user.id,
        organization_id=organization_id,
        type=type,
        payload=PAYLOADS[type].model_dump(mode="json"),
        created_at=utc_now() - age,
        read_at=read_at,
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


@pytest.fixture
async def membership_second(
    save_fixture: SaveFixture, user: User, organization_second: Organization
) -> UserOrganization:
    membership = UserOrganization(user=user, organization=organization_second)
    await save_fixture(membership)
    return membership


@pytest.mark.anyio
class TestListInbox:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/notifications/inbox")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_row(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user: User,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        notification = await create_notification(
            save_fixture,
            user,
            organization_id=organization.id,
            type=NotificationType.maintainer_new_product_sale,
        )

        response = await client.get("/v1/notifications/inbox")

        assert response.status_code == 200
        assert response.json() == {
            "items": [
                {
                    "id": str(notification.id),
                    "created_at": notification.created_at.isoformat().replace(
                        "+00:00", "Z"
                    ),
                    "read_at": None,
                    "type": "MaintainerNewProductSaleNotification",
                    "category": "sales",
                    "title": "Jane Doe purchased",
                    "subtitle": "My Awesome Digital Product · $5.00",
                    "organization": {
                        "id": str(organization.id),
                        "name": organization.name,
                        "slug": organization.slug,
                        "avatar_url": organization.avatar_url,
                    },
                    "target": {
                        "kind": "order",
                        "id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
                    },
                }
            ],
            "pagination": {"has_next_page": False},
        }

    @pytest.mark.auth
    async def test_cursor_walks_rows_created_at_the_same_time(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user: User,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        rows = [
            await create_notification(
                save_fixture, user, organization_id=organization.id
            )
            for _ in range(5)
        ]
        for row in rows[1:4]:
            row.created_at = rows[0].created_at
            await save_fixture(row)
        newest_first = sorted(
            rows, key=lambda row: (row.created_at, row.id), reverse=True
        )

        pages = []
        params: dict[str, str | int] = {"limit": 2}
        for _ in range(3):
            response = await client.get("/v1/notifications/inbox", params=params)
            json = response.json()
            pages.append(
                (
                    [item["id"] for item in json["items"]],
                    json["pagination"]["has_next_page"],
                )
            )
            params["cursor"] = json["items"][-1]["id"]

        ids = [str(row.id) for row in newest_first]
        assert pages == [(ids[:2], True), (ids[2:4], True), (ids[4:], False)]

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("filter", "expected"),
        [
            ({"organization_id": "second"}, ["second_sale"]),
            ({"category": "account"}, ["read_credits"]),
            ({"unread": True}, ["second_sale", "sale"]),
            ({"unread": False}, ["read_credits"]),
        ],
    )
    async def test_filters(
        self,
        filter: dict[str, str | bool],
        expected: list[str],
        client: AsyncClient,
        save_fixture: SaveFixture,
        user: User,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
        membership_second: UserOrganization,
    ) -> None:
        sale = NotificationType.maintainer_new_product_sale
        rows = {
            "second_sale": await create_notification(
                save_fixture, user, organization_id=organization_second.id, type=sale
            ),
            "read_credits": await create_notification(
                save_fixture,
                user,
                organization_id=organization.id,
                age=timedelta(hours=1),
                read_at=utc_now(),
            ),
            "sale": await create_notification(
                save_fixture,
                user,
                organization_id=organization.id,
                type=sale,
                age=timedelta(hours=2),
            ),
        }
        if "organization_id" in filter:
            filter = {"organization_id": str(organization_second.id)}

        response = await client.get("/v1/notifications/inbox", params=filter)

        assert [item["id"] for item in response.json()["items"]] == [
            str(rows[name].id) for name in expected
        ]

    @pytest.mark.auth
    async def test_hides_rows_the_user_cannot_access(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user: User,
        user_second: User,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await create_notification(
            save_fixture, user, organization_id=organization_second.id
        )
        await create_notification(
            save_fixture, user_second, organization_id=organization.id
        )

        response = await client.get("/v1/notifications/inbox")

        assert response.json()["items"] == []

    @pytest.mark.auth
    async def test_removed_member(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user: User,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await create_notification(save_fixture, user, organization_id=organization.id)
        user_organization.set_deleted_at()
        await save_fixture(user_organization)

        response = await client.get("/v1/notifications/inbox")

        assert response.status_code == 200
        assert response.json()["items"] == []

    @pytest.mark.auth
    async def test_row_without_organization_stays_on_the_legacy_route(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user: User,
    ) -> None:
        notification = await create_notification(save_fixture, user)

        inbox = await client.get("/v1/notifications/inbox")
        legacy = await client.get("/v1/notifications")

        assert inbox.json()["items"] == []
        assert [n["id"] for n in legacy.json()["notifications"]] == [
            str(notification.id)
        ]

    @pytest.mark.auth
    async def test_hides_types_outside_the_catalog(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user: User,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        notification = await create_notification(
            save_fixture, user, organization_id=organization.id
        )
        notification.type = "RetiredNotification"
        await save_fixture(notification)

        response = await client.get("/v1/notifications/inbox")

        assert response.status_code == 200
        assert response.json()["items"] == []


@pytest.mark.anyio
@pytest.mark.auth
class TestGetInboxUnreadCount:
    async def test_counts_unread_rows_the_user_can_see(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user: User,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
        membership_second: UserOrganization,
    ) -> None:
        await create_notification(save_fixture, user)
        await create_notification(save_fixture, user, organization_id=organization.id)
        await create_notification(
            save_fixture, user, organization_id=organization.id, read_at=utc_now()
        )
        await create_notification(
            save_fixture, user, organization_id=organization_second.id
        )

        everywhere = await client.get("/v1/notifications/inbox/unread-count")
        scoped = await client.get(
            "/v1/notifications/inbox/unread-count",
            params={"organization_id": str(organization.id)},
        )

        assert everywhere.json() == {"count": 2}
        assert scoped.json() == {"count": 1}

    async def test_stops_at_100(
        self,
        client: AsyncClient,
        session: AsyncSession,
        user: User,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        type = NotificationType.maintainer_account_credits_granted
        session.add_all(
            Notification(
                user=user,
                organization=organization,
                type=type,
                payload=PAYLOADS[type].model_dump(mode="json"),
            )
            for _ in range(101)
        )
        await session.flush()

        response = await client.get("/v1/notifications/inbox/unread-count")

        assert response.json() == {"count": 100}


@pytest.mark.anyio
@pytest.mark.auth
class TestUpdateInboxNotification:
    async def test_read_then_unread(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        notification = await create_notification(
            save_fixture, user, organization_id=organization.id
        )
        older = await create_notification(
            save_fixture, user, organization_id=organization.id, age=timedelta(hours=1)
        )
        url = f"/v1/notifications/inbox/{notification.id}"

        response = await client.patch(url, json={"read": True})

        assert response.status_code == 200
        json = response.json()
        assert json["id"] == str(notification.id)
        assert json["organization"]["id"] == str(organization.id)
        read_at = await get_read_at_by_id(session)
        assert read_at[older.id] is None
        assert read_at[notification.id] is not None
        assert datetime.fromisoformat(json["read_at"]) == read_at[notification.id]

        response = await client.patch(url, json={"read": False})

        assert response.status_code == 200
        assert response.json()["read_at"] is None
        assert (await get_read_at_by_id(session))[notification.id] is None

    async def test_reading_twice_keeps_the_first_read_at(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user: User,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        read_at = utc_now() - timedelta(days=1)
        notification = await create_notification(
            save_fixture, user, organization_id=organization.id, read_at=read_at
        )

        response = await client.patch(
            f"/v1/notifications/inbox/{notification.id}", json={"read": True}
        )

        assert datetime.fromisoformat(response.json()["read_at"]) == read_at

    async def test_organization_the_user_is_not_a_member_of(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
        organization_second: Organization,
    ) -> None:
        notification = await create_notification(
            save_fixture, user, organization_id=organization_second.id
        )

        response = await client.patch(
            f"/v1/notifications/inbox/{notification.id}", json={"read": True}
        )

        assert response.status_code == 404
        assert await get_read_at_by_id(session) == {notification.id: None}


@pytest.mark.anyio
@pytest.mark.auth
class TestMarkInboxRead:
    async def test_scoped_to_an_organization_then_everywhere(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
        user_second: User,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
        membership_second: UserOrganization,
    ) -> None:
        already_read_at = utc_now() - timedelta(days=1)
        already_read = await create_notification(
            save_fixture, user, organization_id=organization.id, read_at=already_read_at
        )
        first = await create_notification(
            save_fixture, user, organization_id=organization.id
        )
        second = await create_notification(
            save_fixture, user, organization_id=organization_second.id
        )
        other_user = await create_notification(
            save_fixture, user_second, organization_id=organization.id
        )

        response = await client.post(
            "/v1/notifications/inbox/read-all",
            json={"organization_id": str(organization.id)},
        )

        assert response.status_code == 204
        read_at = await get_read_at_by_id(session)
        assert read_at[already_read.id] == already_read_at
        assert read_at[first.id] is not None
        assert read_at[second.id] is None

        response = await client.post("/v1/notifications/inbox/read-all")

        assert response.status_code == 204
        read_at_after = await get_read_at_by_id(session)
        assert read_at_after[first.id] == read_at[first.id]
        assert read_at_after[second.id] is not None
        assert read_at_after[other_user.id] is None

    async def test_skips_organization_the_user_is_not_a_member_of(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
        organization_second: Organization,
    ) -> None:
        notification = await create_notification(
            save_fixture, user, organization_id=organization_second.id
        )

        response = await client.post(
            "/v1/notifications/inbox/read-all",
            json={"organization_id": str(organization_second.id)},
        )

        assert response.status_code == 204
        assert await get_read_at_by_id(session) == {notification.id: None}


@pytest.mark.anyio
@pytest.mark.auth
async def test_inbox_follows_the_role_the_member_has_now(
    mocker: MockerFixture,
    client: AsyncClient,
    session: AsyncSession,
    save_fixture: SaveFixture,
    user: User,
    organization: Organization,
    user_organization: UserOrganization,
) -> None:
    type = NotificationType.maintainer_file_flagged_malicious
    mocker.patch.dict(
        NOTIFICATIONS,
        {
            type: replace(
                NOTIFICATIONS[type], audience=OrganizationPermission.organization_manage
            )
        },
    )
    for_managers = await create_notification(
        save_fixture, user, organization_id=organization.id, type=type
    )
    for_everyone = await create_notification(
        save_fixture, user, organization_id=organization.id, age=timedelta(hours=1)
    )

    async def inbox() -> tuple[list[str], int]:
        rows = await client.get("/v1/notifications/inbox")
        count = await client.get("/v1/notifications/inbox/unread-count")
        return [row["id"] for row in rows.json()["items"]], count.json()["count"]

    assert await inbox() == ([str(for_managers.id), str(for_everyone.id)], 2)

    user_organization.role = OrganizationRole.member
    await save_fixture(user_organization)

    assert await inbox() == ([str(for_everyone.id)], 1)
    response = await client.patch(
        f"/v1/notifications/inbox/{for_managers.id}", json={"read": True}
    )
    assert response.status_code == 404
    await client.post("/v1/notifications/inbox/read-all")
    assert (await get_read_at_by_id(session))[for_managers.id] is None

    user_organization.role = OrganizationRole.admin
    await save_fixture(user_organization)

    assert await inbox() == ([str(for_managers.id), str(for_everyone.id)], 1)
