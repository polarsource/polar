from dataclasses import replace
from unittest.mock import call
from uuid import uuid4

import pytest
from pytest_mock import MockerFixture
from sqlalchemy import select, text

from polar.kit.utils import utc_now
from polar.models import (
    Notification,
    NotificationEvent,
    Organization,
    User,
    UserOrganization,
)
from polar.notifications.notification import (
    ALL_CHANNELS,
    NOTIFICATIONS,
    NotificationChannel,
    NotificationType,
)
from polar.notifications.service import (
    effective_channels,
    legacy_from_preferences,
)
from polar.notifications.service import notifications as notifications_service
from polar.organization.service import organization as organization_service
from polar.postgres import AsyncSession
from tests.fixtures.notifications import EVERY_LEGACY_SETTINGS, SETTING_TYPES
from tests.notifications.payloads import ALL_PAYLOADS, PAYLOADS

NEWER_TYPES = [
    type for type, definition in NOTIFICATIONS.items() if not definition.legacy
]


@pytest.mark.anyio
class TestNotify:
    async def test_same_key_records_one_event(
        self, mocker: MockerFixture, session: AsyncSession, organization: Organization
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.notifications.service.enqueue_job")
        payload = PAYLOADS[NotificationType.maintainer_new_product_sale]

        for _ in range(2):
            await notifications_service.notify(
                session,
                organization,
                payload,
                dedup_key="order-1",
                is_free_product=True,
            )

        event = (await session.scalars(select(NotificationEvent))).one()
        assert event.organization_id == organization.id
        assert event.type == NotificationType.maintainer_new_product_sale
        assert event.payload == payload.model_dump(mode="json")
        assert event.dedup_key == "order-1"
        assert event.is_free_product is True
        assert event.dispatched_at is None
        # The caller's retry enqueues again: its first job may never have reached Redis.
        assert (
            enqueue_job_mock.call_args_list
            == [call("notifications.dispatch", event_id=event.id)] * 2
        )

    async def test_dispatched_event_is_not_enqueued_again(
        self, mocker: MockerFixture, session: AsyncSession, organization: Organization
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.notifications.service.enqueue_job")
        payload = PAYLOADS[NotificationType.maintainer_new_product_sale]

        await notifications_service.notify(
            session, organization, payload, dedup_key="order-1"
        )
        event = (await session.scalars(select(NotificationEvent))).one()
        event.dispatched_at = utc_now()
        await session.flush()
        await notifications_service.notify(
            session, organization, payload, dedup_key="order-1"
        )

        enqueue_job_mock.assert_called_once()


def _member(
    types: dict[str, list[str]] | None = None, *, exclude_free_products: bool = False
) -> UserOrganization:
    return UserOrganization(
        notification_preferences={
            "types": types or {},
            "exclude_free_products": exclude_free_products,
        }
    )


class TestEffectiveChannels:
    def test_type_without_choice_uses_default_channels(self) -> None:
        definition = replace(
            NOTIFICATIONS[NotificationType.maintainer_account_credits_granted],
            default_channels=frozenset({NotificationChannel.push}),
        )

        channels = effective_channels(_member(), definition, is_free_product=False)

        assert channels == {NotificationChannel.inbox, NotificationChannel.push}

    def test_required_channel_wins_over_type_turned_off(self) -> None:
        definition = replace(
            NOTIFICATIONS[NotificationType.maintainer_new_product_sale],
            required_channels=frozenset({NotificationChannel.email}),
        )

        channels = effective_channels(
            _member({definition.type: []}), definition, is_free_product=False
        )

        assert channels == {NotificationChannel.inbox, NotificationChannel.email}

    @pytest.mark.parametrize(
        ("is_free_product", "expected"), [(True, frozenset()), (False, ALL_CHANNELS)]
    )
    def test_free_product_gives_no_channel_to_member_excluding_them(
        self, is_free_product: bool, expected: frozenset[NotificationChannel]
    ) -> None:
        definition = NOTIFICATIONS[NotificationType.maintainer_new_product_sale]

        channels = effective_channels(
            _member(exclude_free_products=True),
            definition,
            is_free_product=is_free_product,
        )

        assert channels == expected

    @pytest.mark.parametrize(
        "type",
        [
            NotificationType.dispute_opened,
            NotificationType.dispute_response_reminder,
            NotificationType.dispute_status_changed,
            NotificationType.dispute_new_message,
            NotificationType.organization_access_token_leaked,
            NotificationType.oauth2_leaked_token,
            NotificationType.support_case_organization_new_message,
            NotificationType.organization_offboarded,
        ],
    )
    def test_required_email_is_sent_when_turned_off(
        self, type: NotificationType
    ) -> None:
        channels = effective_channels(
            _member({type: []}), NOTIFICATIONS[type], is_free_product=False
        )

        assert channels == {NotificationChannel.inbox, NotificationChannel.email}
        assert NotificationChannel.email in NOTIFICATIONS[type].required_channels

    @pytest.mark.parametrize(
        ("types", "expected"),
        [
            ({}, ALL_CHANNELS),
            (
                {NotificationType.maintainer_new_product_sale: ["inbox"]},
                {NotificationChannel.inbox},
            ),
            (
                {NotificationType.maintainer_new_product_sale: ["push"]},
                {NotificationChannel.inbox, NotificationChannel.push},
            ),
            ({NotificationType.maintainer_new_product_sale: []}, frozenset()),
        ],
        ids=["absent: defaults", "chosen", "any channel implies inbox", "off"],
    )
    def test_choice_decides_the_channels(
        self,
        types: dict[str, list[str]],
        expected: frozenset[NotificationChannel],
    ) -> None:
        channels = effective_channels(
            _member(types),
            NOTIFICATIONS[NotificationType.maintainer_new_product_sale],
            is_free_product=False,
        )

        assert channels == expected


@pytest.mark.anyio
class TestNewMember:
    async def test_preferences_follow_the_defaults(
        self, session: AsyncSession, organization: Organization, user: User
    ) -> None:
        await organization_service.add_user(session, organization, user)

        member = await session.get_one(UserOrganization, (user.id, organization.id))
        assert member.notification_preferences == {
            "types": {},
            "exclude_free_products": False,
        }

    async def test_legacy_settings_column_is_left_empty(
        self, session: AsyncSession, organization: Organization, user: User
    ) -> None:
        await organization_service.add_user(session, organization, user)

        settings = await session.execute(
            text("SELECT notification_settings FROM user_organizations")
        )
        assert settings.scalars().all() == [None]

    @pytest.mark.parametrize("type", NEWER_TYPES)
    async def test_newer_type_sends_no_push(
        self,
        type: NotificationType,
        session: AsyncSession,
        organization: Organization,
        user: User,
    ) -> None:
        await organization_service.add_user(session, organization, user)

        member = await session.get_one(UserOrganization, (user.id, organization.id))
        channels = effective_channels(
            member, NOTIFICATIONS[type], is_free_product=False
        )
        assert channels == {NotificationChannel.inbox, NotificationChannel.email}


class TestUpdateLegacySettings:
    def test_settings_read_back_as_written(self) -> None:
        for settings in EVERY_LEGACY_SETTINGS:
            member = _member()
            before = legacy_from_preferences(member.notification_preferences)

            notifications_service.update_legacy_settings(member, settings)

            assert legacy_from_preferences(member.notification_preferences) == {
                **before,
                **settings,
            }

    def test_setting_turned_on_gives_the_legacy_channels(self) -> None:
        settings = legacy_from_preferences(_member().notification_preferences)
        for definition in NOTIFICATIONS.values():
            member = _member({definition.type: []})

            notifications_service.update_legacy_settings(
                member,
                {
                    **settings,
                    "subscription_renewal": True,
                    "subscription_cancellation": True,
                },
            )

            chosen = member.notification_preferences["types"][definition.type]
            if definition.type == NotificationType.chargeback_prevention_refund:
                assert chosen == ["email", "inbox"]
            elif definition.type in SETTING_TYPES:
                assert chosen == ["email", "inbox", "push"]
            else:
                assert chosen == []


@pytest.mark.parametrize("type", NotificationType)
def test_parse_payload_reads_every_type(type: NotificationType) -> None:
    payload = ALL_PAYLOADS[type]
    notification = Notification(
        id=uuid4(),
        created_at=utc_now(),
        type=type,
        payload=payload.model_dump(mode="json"),
    )

    assert notifications_service.parse_payload(notification) == payload
