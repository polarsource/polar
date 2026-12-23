from dataclasses import replace
from itertools import product
from typing import cast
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
from polar.models.user_organization import (
    OrganizationNotificationSettings,
    OrganizationRole,
)
from polar.notifications.notification import (
    ALL_CHANNELS,
    NOTIFICATIONS,
    MaintainerAccountCreditsGrantedNotificationPayload,
    MaintainerNewPaidSubscriptionNotificationPayload,
    MaintainerNewProductSaleNotificationPayload,
    MaintainerNewTrialNotificationPayload,
    MaintainerSubscriptionCancellationNotificationPayload,
    NotificationChannel,
    NotificationType,
)
from polar.notifications.service import (
    PartialNotification,
    effective_channels,
    preferences_from_legacy,
)
from polar.notifications.service import notifications as notifications_service
from polar.organization.service import organization as organization_service
from polar.postgres import AsyncSession
from polar.user_organization.schemas import (
    UserOrganizationNotificationPreferencesUpdate,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.notifications import EVERY_LEGACY_SETTINGS
from tests.fixtures.random_objects import create_user
from tests.notifications.payloads import ALL_PAYLOADS, PAYLOADS

NEWER_TYPES = [
    type for type, definition in NOTIFICATIONS.items() if not definition.legacy
]


def _new_order_notif() -> PartialNotification:
    return PartialNotification(
        type=NotificationType.maintainer_new_product_sale,
        payload=MaintainerNewProductSaleNotificationPayload(
            product_name="Test product",
            product_price_amount=1000,
            organization_name=None,
        ),
    )


def _new_subscription_notif() -> PartialNotification:
    return PartialNotification(
        type=NotificationType.maintainer_new_paid_subscription,
        payload=MaintainerNewPaidSubscriptionNotificationPayload(
            subscriber_name="Subscriber",
            tier_name="Tier",
            tier_price_amount=1000,
            tier_price_recurring_interval="month",
            tier_organization_name="Test",
        ),
    )


def _new_trial_notif() -> PartialNotification:
    return PartialNotification(
        type=NotificationType.maintainer_new_trial,
        payload=MaintainerNewTrialNotificationPayload(
            subscriber_name="Subscriber",
            subscriber_email=None,
            product_name="Product",
            organization_name="Test",
            organization_slug=None,
            subscription_id=None,
            trial_end=None,
        ),
    )


def _subscription_cancellation_notif() -> PartialNotification:
    return PartialNotification(
        type=NotificationType.maintainer_subscription_cancellation,
        payload=MaintainerSubscriptionCancellationNotificationPayload(
            subscriber_name="Subscriber",
            subscriber_email=None,
            product_name="Product",
            organization_name="Test",
            organization_slug=None,
            subscription_id=None,
            cancellation_reason=None,
            cancellation_comment=None,
            cancel_at_period_end=True,
            ends_at=None,
        ),
    )


def _unmapped_notif() -> PartialNotification:
    # account-credits has no entry in the per-user settings map
    return PartialNotification(
        type=NotificationType.maintainer_account_credits_granted,
        payload=MaintainerAccountCreditsGrantedNotificationPayload(
            organization_name="Test",
            amount=5000,
        ),
    )


@pytest.mark.anyio
class TestSendToOrgMembers:
    async def test_per_user_setting_is_honored(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Only members who enabled the setting are notified."""
        send_to_user_mock = mocker.patch(
            "polar.notifications.service.NotificationsService.send_to_user"
        )

        member_on = await create_user(save_fixture)
        member_off = await create_user(save_fixture)
        await save_fixture(
            UserOrganization(
                user=member_on,
                organization=organization,
                notification_settings={"new_order": True, "new_subscription": True},
            )
        )
        await save_fixture(
            UserOrganization(
                user=member_off,
                organization=organization,
                notification_settings={"new_order": False, "new_subscription": True},
            )
        )

        await notifications_service.send_to_org_members(
            session, org_id=organization.id, notif=_new_order_notif()
        )

        notified = {c.kwargs["user_id"] for c in send_to_user_mock.call_args_list}
        assert notified == {member_on.id}

    async def test_oposite_settings_are_honored(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Sending a new_subscription notif reads the `new_subscription` flag, not
        `new_order`. The two flags are set to opposite values so reading the wrong
        key would notify the wrong member."""
        send_to_user_mock = mocker.patch(
            "polar.notifications.service.NotificationsService.send_to_user"
        )

        member_on = await create_user(save_fixture)
        member_off = await create_user(save_fixture)
        await save_fixture(
            UserOrganization(
                user=member_on,
                organization=organization,
                # new_order off, new_subscription on — proves the keys don't cross
                notification_settings={"new_order": False, "new_subscription": True},
            )
        )
        await save_fixture(
            UserOrganization(
                user=member_off,
                organization=organization,
                notification_settings={"new_order": True, "new_subscription": False},
            )
        )

        await notifications_service.send_to_org_members(
            session, org_id=organization.id, notif=_new_subscription_notif()
        )

        notified = {c.kwargs["user_id"] for c in send_to_user_mock.call_args_list}
        assert notified == {member_on.id}

    async def test_unmapped_notification_goes_to_all_members(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """A notification type with no settings key bypasses the filter entirely,
        preserving today's behavior for e.g. account-credit notifications.
        """
        send_to_user_mock = mocker.patch(
            "polar.notifications.service.NotificationsService.send_to_user"
        )

        member_a = await create_user(save_fixture)
        member_b = await create_user(save_fixture)
        await save_fixture(
            UserOrganization(
                user=member_a,
                organization=organization,
                # everything off — still notified, because the type isn't mapped
                notification_settings={"new_order": False, "new_subscription": False},
            )
        )
        await save_fixture(
            UserOrganization(
                user=member_b,
                organization=organization,
                # default settings — still notified, because the type isn't mapped
            )
        )

        await notifications_service.send_to_org_members(
            session, org_id=organization.id, notif=_unmapped_notif()
        )

        notified = {c.kwargs["user_id"] for c in send_to_user_mock.call_args_list}
        assert notified == {member_a.id, member_b.id}

    async def test_free_product_skips_members_excluding_free_products(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        send_to_user_mock = mocker.patch(
            "polar.notifications.service.NotificationsService.send_to_user"
        )

        member_excluding = await create_user(save_fixture)
        member_including = await create_user(save_fixture)
        await save_fixture(
            UserOrganization(
                user=member_excluding,
                organization=organization,
                notification_settings={
                    "new_order": True,
                    "new_subscription": True,
                    "exclude_free_products": True,
                },
            )
        )
        await save_fixture(
            UserOrganization(
                user=member_including,
                organization=organization,
                notification_settings={"new_order": True, "new_subscription": True},
            )
        )

        await notifications_service.send_to_org_members(
            session,
            org_id=organization.id,
            notif=_new_subscription_notif(),
            is_free_product=True,
        )
        notified = {c.kwargs["user_id"] for c in send_to_user_mock.call_args_list}
        assert notified == {member_including.id}

        send_to_user_mock.reset_mock()
        await notifications_service.send_to_org_members(
            session,
            org_id=organization.id,
            notif=_new_subscription_notif(),
            is_free_product=False,
        )
        notified = {c.kwargs["user_id"] for c in send_to_user_mock.call_args_list}
        assert notified == {member_excluding.id, member_including.id}

    async def test_new_trial_setting_falls_back_to_new_subscription(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        send_to_user_mock = mocker.patch(
            "polar.notifications.service.NotificationsService.send_to_user"
        )

        trial_on = await create_user(save_fixture)
        trial_off = await create_user(save_fixture)
        legacy_subscription_on = await create_user(save_fixture)
        legacy_subscription_off = await create_user(save_fixture)
        for user, settings in (
            (trial_on, {"new_subscription": False, "new_trial": True}),
            (trial_off, {"new_subscription": True, "new_trial": False}),
            (legacy_subscription_on, {"new_subscription": True}),
            (legacy_subscription_off, {"new_subscription": False}),
        ):
            await save_fixture(
                UserOrganization(
                    user=user,
                    organization=organization,
                    notification_settings={"new_order": True, **settings},
                )
            )

        await notifications_service.send_to_org_members(
            session, org_id=organization.id, notif=_new_trial_notif()
        )

        notified = {c.kwargs["user_id"] for c in send_to_user_mock.call_args_list}
        assert notified == {trial_on.id, legacy_subscription_on.id}

    async def test_subscription_cancellation_setting_defaults_to_false(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        send_to_user_mock = mocker.patch(
            "polar.notifications.service.NotificationsService.send_to_user"
        )

        cancellation_on = await create_user(save_fixture)
        cancellation_off = await create_user(save_fixture)
        legacy = await create_user(save_fixture)
        for user, settings in (
            (
                cancellation_on,
                {"new_subscription": False, "subscription_cancellation": True},
            ),
            (
                cancellation_off,
                {"new_subscription": True, "subscription_cancellation": False},
            ),
            (legacy, {"new_subscription": True}),
        ):
            await save_fixture(
                UserOrganization(
                    user=user,
                    organization=organization,
                    notification_settings={"new_order": True, **settings},
                )
            )

        await notifications_service.send_to_org_members(
            session, org_id=organization.id, notif=_subscription_cancellation_notif()
        )

        notified = {c.kwargs["user_id"] for c in send_to_user_mock.call_args_list}
        assert notified == {cancellation_on.id}

    async def test_records_organization(
        self,
        session: AsyncSession,
        organization: Organization,
        user: User,
        user_organization: UserOrganization,
    ) -> None:
        await notifications_service.send_to_org_members(
            session, org_id=organization.id, notif=_unmapped_notif()
        )

        notification = (await session.scalars(select(Notification))).one()
        assert notification.user_id == user.id
        assert notification.organization_id == organization.id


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


def _member(**settings: bool) -> UserOrganization:
    notification_settings: OrganizationNotificationSettings = {
        "new_order": True,
        "new_subscription": True,
        "chargeback_prevention": True,
        "subscription_renewal": True,
    }
    return UserOrganization(notification_settings={**notification_settings, **settings})


class TestEffectiveChannels:
    def test_setting_on_gives_every_channel(self) -> None:
        definition = NOTIFICATIONS[NotificationType.maintainer_subscription_renewal]

        channels = effective_channels(_member(), definition, is_free_product=False)

        assert channels == ALL_CHANNELS

    def test_setting_off_gives_no_channel(self) -> None:
        definition = NOTIFICATIONS[NotificationType.maintainer_new_product_sale]

        channels = effective_channels(
            _member(new_order=False), definition, is_free_product=False
        )

        assert channels == frozenset()

    def test_missing_setting_gives_no_channel(self) -> None:
        definition = NOTIFICATIONS[NotificationType.maintainer_new_product_sale]
        member = UserOrganization(
            notification_settings=cast(OrganizationNotificationSettings, {})
        )

        channels = effective_channels(member, definition, is_free_product=False)

        assert channels == frozenset()

    def test_type_without_setting_uses_default_channels(self) -> None:
        definition = replace(
            NOTIFICATIONS[NotificationType.maintainer_account_credits_granted],
            default_channels=frozenset({NotificationChannel.push}),
        )

        channels = effective_channels(_member(), definition, is_free_product=False)

        assert channels == {NotificationChannel.inbox, NotificationChannel.push}

    def test_required_channel_wins_over_setting_off(self) -> None:
        definition = replace(
            NOTIFICATIONS[NotificationType.maintainer_new_product_sale],
            required_channels=frozenset({NotificationChannel.email}),
        )

        channels = effective_channels(
            _member(new_order=False), definition, is_free_product=False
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
    def test_required_email_is_sent_with_every_setting_off(
        self, type: NotificationType
    ) -> None:
        member = _member(
            new_order=False,
            new_subscription=False,
            new_trial=False,
            subscription_renewal=False,
            subscription_cancellation=False,
            chargeback_prevention=False,
        )

        channels = effective_channels(
            member, NOTIFICATIONS[type], is_free_product=False
        )

        assert channels == {NotificationChannel.inbox, NotificationChannel.email}
        assert NotificationChannel.email in NOTIFICATIONS[type].required_channels

    @pytest.mark.parametrize(
        ("enabled", "expected"),
        [
            (True, {NotificationChannel.inbox, NotificationChannel.email}),
            (False, frozenset()),
        ],
    )
    def test_chargeback_prevention_setting(
        self, enabled: bool, expected: frozenset[NotificationChannel]
    ) -> None:
        channels = effective_channels(
            _member(chargeback_prevention=enabled),
            NOTIFICATIONS[NotificationType.chargeback_prevention_refund],
            is_free_product=False,
        )

        assert channels == expected


class TestEffectiveChannelsWithPreferences:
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
    def test_preferences_win_over_legacy_settings(
        self,
        types: dict[str, list[str]],
        expected: frozenset[NotificationChannel],
    ) -> None:
        member = _member(new_order=False)
        member.notification_preferences = {
            "types": types,
            "exclude_free_products": False,
        }

        channels = effective_channels(
            member,
            NOTIFICATIONS[NotificationType.maintainer_new_product_sale],
            is_free_product=False,
        )

        assert channels == expected

    def test_required_channel_is_added_to_a_type_turned_off(self) -> None:
        member = _member()
        member.notification_preferences = {
            "types": {NotificationType.dispute_opened: []},
            "exclude_free_products": False,
        }

        channels = effective_channels(
            member,
            NOTIFICATIONS[NotificationType.dispute_opened],
            is_free_product=False,
        )

        assert channels == {NotificationChannel.inbox, NotificationChannel.email}

    @pytest.mark.parametrize(
        ("exclude_free_products", "expected"),
        [(True, frozenset()), (False, ALL_CHANNELS)],
    )
    def test_free_product_follows_the_preferences(
        self, exclude_free_products: bool, expected: frozenset[NotificationChannel]
    ) -> None:
        member = _member(exclude_free_products=not exclude_free_products)
        member.notification_preferences = {
            "types": {},
            "exclude_free_products": exclude_free_products,
        }

        channels = effective_channels(
            member,
            NOTIFICATIONS[NotificationType.maintainer_new_product_sale],
            is_free_product=True,
        )

        assert channels == expected


class TestPreferencesFromLegacy:
    @pytest.mark.parametrize("is_free_product", [False, True])
    @pytest.mark.parametrize("type", NotificationType)
    def test_delivers_what_the_legacy_settings_deliver(
        self, type: NotificationType, is_free_product: bool
    ) -> None:
        for settings in EVERY_LEGACY_SETTINGS:
            legacy = UserOrganization(notification_settings=settings)
            converted = UserOrganization(
                notification_preferences=preferences_from_legacy(settings)
            )

            assert effective_channels(
                converted, NOTIFICATIONS[type], is_free_product=is_free_product
            ) == effective_channels(
                legacy, NOTIFICATIONS[type], is_free_product=is_free_product
            ), settings

    @pytest.mark.parametrize("type", NEWER_TYPES)
    def test_newer_type_sends_no_push(self, type: NotificationType) -> None:
        for settings in EVERY_LEGACY_SETTINGS:
            converted = UserOrganization(
                notification_preferences=preferences_from_legacy(settings)
            )

            channels = effective_channels(
                converted, NOTIFICATIONS[type], is_free_product=False
            )

            assert NotificationChannel.push not in channels, settings

    def test_writes_the_entries_that_differ_from_the_defaults(self) -> None:
        preferences = preferences_from_legacy(
            {
                "new_order": False,
                "new_subscription": False,
                "chargeback_prevention": False,
                "subscription_renewal": True,
                "subscription_cancellation": True,
                "exclude_free_products": True,
            }
        )

        assert preferences == {
            "types": {
                NotificationType.maintainer_new_product_sale: [],
                NotificationType.maintainer_new_paid_subscription: [],
                NotificationType.maintainer_new_trial: [],
                NotificationType.maintainer_subscription_renewal: [
                    "email",
                    "inbox",
                    "push",
                ],
                NotificationType.maintainer_subscription_cancellation: [
                    "email",
                    "inbox",
                    "push",
                ],
                NotificationType.chargeback_prevention_refund: [],
            },
            "exclude_free_products": True,
        }


class TestUnsetPreferences:
    def test_read_follows_the_legacy_settings(self) -> None:
        member = _member(new_order=False, exclude_free_products=True)
        member.role = OrganizationRole.owner

        preferences = notifications_service.get_preferences(member)

        channels = {type.type: type.channels for type in preferences.types}
        assert channels[NotificationType.maintainer_new_product_sale] == []
        assert channels[NotificationType.maintainer_subscription_renewal] == [
            "email",
            "inbox",
            "push",
        ]
        assert preferences.exclude_free_products is True
        assert member.notification_preferences is None

    def test_update_starts_from_the_legacy_settings(self) -> None:
        member = _member(new_order=False)
        member.role = OrganizationRole.owner
        trial = NotificationType.maintainer_new_trial

        notifications_service.update_preferences(
            member,
            UserOrganizationNotificationPreferencesUpdate(
                types={trial: [NotificationChannel.inbox]}
            ),
        )

        preferences = notifications_service.get_preferences(member)
        channels = {type.type: type.channels for type in preferences.types}
        assert channels[NotificationType.maintainer_new_product_sale] == []
        assert channels[trial] == ["inbox"]


@pytest.mark.anyio
class TestNewMember:
    async def test_preferences_deliver_what_the_default_settings_deliver(
        self, session: AsyncSession, organization: Organization, user: User
    ) -> None:
        await organization_service.add_user(session, organization, user)

        member = await session.get_one(UserOrganization, (user.id, organization.id))
        assert member.notification_preferences == {
            "types": {},
            "exclude_free_products": False,
        }
        assert member.notification_preferences == preferences_from_legacy(
            member.notification_settings
        )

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
    @pytest.mark.parametrize("backfilled", [False, True])
    def test_delivers_what_the_settings_deliver(self, backfilled: bool) -> None:
        for settings in EVERY_LEGACY_SETTINGS:
            member = _member()
            if backfilled:
                member.notification_preferences = preferences_from_legacy(
                    member.notification_settings
                )

            notifications_service.update_legacy_settings(member, settings)

            assert member.notification_preferences is not None
            legacy = UserOrganization(
                notification_settings=member.notification_settings
            )
            for definition, is_free_product in product(
                NOTIFICATIONS.values(), [False, True]
            ):
                assert effective_channels(
                    member, definition, is_free_product=is_free_product
                ) == effective_channels(
                    legacy, definition, is_free_product=is_free_product
                ), (settings, definition.type)


class TestPreferencesWithoutSettings:
    def test_settings_are_read_from_the_preferences(self) -> None:
        member = UserOrganization(
            role=OrganizationRole.owner,
            notification_settings=None,
            notification_preferences={
                "types": {NotificationType.maintainer_new_product_sale: []},
                "exclude_free_products": True,
            },
        )
        settings: OrganizationNotificationSettings = {
            "new_order": False,
            "new_subscription": True,
            "new_trial": True,
            "chargeback_prevention": True,
            "subscription_renewal": False,
            "subscription_cancellation": False,
            "exclude_free_products": True,
        }
        assert notifications_service.get_legacy_settings(member) == settings

        notifications_service.update_legacy_settings(
            member,
            {
                "new_order": False,
                "new_subscription": True,
                "chargeback_prevention": False,
                "subscription_renewal": False,
            },
        )

        settings["chargeback_prevention"] = False
        assert member.notification_settings == settings
        assert notifications_service.get_legacy_settings(member) == settings

    def test_preferences_update_writes_the_settings(self) -> None:
        member = UserOrganization(
            role=OrganizationRole.owner,
            notification_settings=None,
            notification_preferences={"types": {}, "exclude_free_products": False},
        )

        notifications_service.update_preferences(
            member,
            UserOrganizationNotificationPreferencesUpdate(
                types={NotificationType.maintainer_new_trial: []}
            ),
        )

        assert member.notification_settings["new_trial"] is False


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
