import pytest
from dramatiq import Retry
from exponent_server_sdk import PushServerError, PushTicket
from pytest_mock import MockerFixture

from polar.models import Notification, User
from polar.notifications.notification import (
    MaintainerNewProductSaleNotificationPayload,
    NotificationType,
)
from polar.notifications.tasks.push import (
    notifications_push,
    notifications_push_device,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_notification_recipient

PHONE_TOKEN = "ExponentPushToken[phone]"
TABLET_TOKEN = "ExponentPushToken[tablet]"

OK_TICKET = PushTicket(
    push_message=None, status="ok", message="", details=None, id="ticket"
)


def error_ticket(error: str) -> PushTicket:
    return PushTicket(
        push_message=None,
        status="error",
        message=f'"{PHONE_TOKEN}" failed',
        details={"error": error},
        id="",
    )


@pytest.fixture
async def notification(save_fixture: SaveFixture, user: User) -> Notification:
    notification = Notification(
        user_id=user.id,
        type=NotificationType.maintainer_new_product_sale,
        payload=MaintainerNewProductSaleNotificationPayload(
            product_name="Acme Pro",
            product_price_amount=1000,
            organization_name="Acme",
        ).model_dump(mode="json"),
    )
    await save_fixture(notification)
    return notification


@pytest.mark.anyio
class TestNotificationsPush:
    async def test_enqueues_one_job_per_device(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        user: User,
        notification: Notification,
    ) -> None:
        phone = await create_notification_recipient(
            save_fixture, user=user, expo_push_token=PHONE_TOKEN
        )
        tablet = await create_notification_recipient(
            save_fixture, user=user, expo_push_token=TABLET_TOKEN
        )
        publish_mock = mocker.patch(
            "polar.notifications.tasks.push._push_client.publish"
        )
        enqueue_job_mock = mocker.patch("polar.notifications.tasks.push.enqueue_job")

        await notifications_push(notification.id)

        publish_mock.assert_not_called()
        assert enqueue_job_mock.call_count == 2
        for recipient in (phone, tablet):
            enqueue_job_mock.assert_any_call(
                "notifications.push_device",
                notification_id=notification.id,
                recipient_id=recipient.id,
            )

    async def test_skips_a_device_without_token(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        user: User,
        notification: Notification,
    ) -> None:
        await create_notification_recipient(save_fixture, user=user, expo_push_token="")
        enqueue_job_mock = mocker.patch("polar.notifications.tasks.push.enqueue_job")

        await notifications_push(notification.id)

        enqueue_job_mock.assert_not_called()


@pytest.mark.anyio
class TestNotificationsPushDevice:
    async def test_ok_ticket(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        user: User,
        notification: Notification,
    ) -> None:
        recipient = await create_notification_recipient(
            save_fixture, user=user, expo_push_token=PHONE_TOKEN
        )
        publish_mock = mocker.patch(
            "polar.notifications.tasks.push._push_client.publish",
            return_value=OK_TICKET,
        )

        await notifications_push_device(notification.id, recipient.id)

        publish_mock.assert_called_once()
        message = publish_mock.call_args.args[0]
        assert message.to == PHONE_TOKEN
        assert message.title == "Polar"
        assert message.body == "You've made a new sale ($10.00)!"
        assert message.data == {"notification_id": str(notification.id)}
        assert recipient.deleted_at is None

    async def test_unregistered_device_is_deleted(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        user: User,
        notification: Notification,
    ) -> None:
        recipient = await create_notification_recipient(
            save_fixture, user=user, expo_push_token=PHONE_TOKEN
        )
        publish_mock = mocker.patch(
            "polar.notifications.tasks.push._push_client.publish",
            return_value=error_ticket("DeviceNotRegistered"),
        )

        await notifications_push_device(notification.id, recipient.id)
        await notifications_push_device(notification.id, recipient.id)

        assert recipient.deleted_at is not None
        publish_mock.assert_called_once()

    async def test_server_error_only_fails_its_own_device(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        user: User,
        notification: Notification,
    ) -> None:
        phone = await create_notification_recipient(
            save_fixture, user=user, expo_push_token=PHONE_TOKEN
        )
        tablet = await create_notification_recipient(
            save_fixture, user=user, expo_push_token=TABLET_TOKEN
        )
        publish_mock = mocker.patch(
            "polar.notifications.tasks.push._push_client.publish",
            side_effect=[OK_TICKET, PushServerError("Request failed", None)],
        )

        await notifications_push_device(notification.id, phone.id)
        with pytest.raises(PushServerError):
            await notifications_push_device(notification.id, tablet.id)

        assert [call.args[0].to for call in publish_mock.call_args_list] == [
            PHONE_TOKEN,
            TABLET_TOKEN,
        ]
        assert tablet.deleted_at is None

    async def test_rate_exceeded_is_retried(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        user: User,
        notification: Notification,
    ) -> None:
        recipient = await create_notification_recipient(
            save_fixture, user=user, expo_push_token=PHONE_TOKEN
        )
        mocker.patch(
            "polar.notifications.tasks.push._push_client.publish",
            return_value=error_ticket("MessageRateExceeded"),
        )

        with pytest.raises(Retry):
            await notifications_push_device(notification.id, recipient.id)

        assert recipient.deleted_at is None

    async def test_other_ticket_error_is_not_retried(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        user: User,
        notification: Notification,
    ) -> None:
        recipient = await create_notification_recipient(
            save_fixture, user=user, expo_push_token=PHONE_TOKEN
        )
        mocker.patch(
            "polar.notifications.tasks.push._push_client.publish",
            return_value=error_ticket("MessageTooBig"),
        )

        await notifications_push_device(notification.id, recipient.id)

        assert recipient.deleted_at is None
