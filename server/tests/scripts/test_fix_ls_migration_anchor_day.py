from datetime import UTC, datetime

import pytest

from polar.enums import SubscriptionRecurringInterval
from polar.kit.db.postgres import AsyncSession
from polar.models import (
    Customer,
    MerchantMigration,
    Organization,
    Product,
    Subscription,
)
from polar.models.merchant_migration import (
    MerchantMigrationSourcePlatform,
    MerchantMigrationStep,
)
from polar.models.subscription import SubscriptionStatus
from scripts.fix_ls_migration_anchor_day import (
    apply_repair,
    plan_repair,
    plan_repairs,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_subscription
from tests.merchant_migration._helpers import stage_subscription_record

NOW = datetime(2026, 12, 17, 10, tzinfo=UTC)


def _subscription(
    *,
    anchor_day: int,
    current_period_start: datetime,
    current_period_end: datetime,
    recurring_interval: SubscriptionRecurringInterval = (
        SubscriptionRecurringInterval.month
    ),
    cancel_at_period_end: bool = False,
    meter_interval: SubscriptionRecurringInterval | None = None,
) -> Subscription:
    return Subscription(
        anchor_day=anchor_day,
        current_period_start=current_period_start,
        current_period_end=current_period_end,
        recurring_interval=recurring_interval,
        recurring_interval_count=1,
        cancel_at_period_end=cancel_at_period_end,
        meter_interval=meter_interval,
        meter_interval_count=1 if meter_interval else None,
    )


class TestPlanRepair:
    def test_trial_anchor_with_a_future_start(self) -> None:
        repair = plan_repair(
            _subscription(
                anchor_day=29,
                current_period_start=datetime(2026, 12, 29, 10, tzinfo=UTC),
                current_period_end=datetime(2027, 1, 4, 10, tzinfo=UTC),
            ),
            NOW,
        )

        assert repair is not None
        assert repair.anchor_day == 4
        assert repair.current_period_start == datetime(2026, 12, 4, 10, tzinfo=UTC)

    def test_one_day_before_anchor_keeps_a_past_start(self) -> None:
        start = datetime(2026, 2, 4, 10, tzinfo=UTC)
        repair = plan_repair(
            _subscription(
                anchor_day=4,
                current_period_start=start,
                current_period_end=datetime(2027, 2, 3, 10, tzinfo=UTC),
                recurring_interval=SubscriptionRecurringInterval.year,
            ),
            NOW,
        )

        assert repair is not None
        assert repair.anchor_day == 3
        assert repair.current_period_start == start

    def test_month_end_anchor_is_left_alone(self) -> None:
        assert (
            plan_repair(
                _subscription(
                    anchor_day=31,
                    current_period_start=datetime(2026, 1, 31, tzinfo=UTC),
                    current_period_end=datetime(2026, 2, 28, tzinfo=UTC),
                ),
                NOW,
            )
            is None
        )

    def test_cancelling_subscription_with_a_past_start_is_left_alone(self) -> None:
        assert (
            plan_repair(
                _subscription(
                    anchor_day=12,
                    current_period_start=datetime(2026, 11, 12, tzinfo=UTC),
                    current_period_end=datetime(2026, 12, 19, tzinfo=UTC),
                    cancel_at_period_end=True,
                ),
                NOW,
            )
            is None
        )

    def test_cancelling_subscription_with_a_future_start_is_repaired(self) -> None:
        repair = plan_repair(
            _subscription(
                anchor_day=27,
                current_period_start=datetime(2026, 12, 27, 10, tzinfo=UTC),
                current_period_end=datetime(2027, 1, 6, 10, tzinfo=UTC),
                cancel_at_period_end=True,
            ),
            NOW,
        )

        assert repair is not None
        assert repair.anchor_day == 6
        assert repair.current_period_start == datetime(2026, 12, 6, 10, tzinfo=UTC)


class TestApplyRepair:
    def test_meter_clock_follows_the_new_anchor(self) -> None:
        subscription = _subscription(
            anchor_day=4,
            current_period_start=datetime(2026, 2, 4, 10, tzinfo=UTC),
            current_period_end=datetime(2027, 2, 3, 10, tzinfo=UTC),
            recurring_interval=SubscriptionRecurringInterval.year,
            meter_interval=SubscriptionRecurringInterval.month,
        )
        repair = plan_repair(subscription, NOW)
        assert repair is not None

        apply_repair(subscription, repair, NOW)

        assert subscription.anchor_day == 3
        assert subscription.current_meter_period_start == datetime(
            2026, 12, 3, 10, tzinfo=UTC
        )
        assert subscription.current_meter_period_end == datetime(
            2027, 1, 3, 10, tzinfo=UTC
        )


@pytest.mark.anyio
class TestPlanRepairs:
    async def test_only_lemon_squeezy_subscriptions_not_skipped(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscriptions: list[Subscription] = []
        for _ in range(3):
            subscription = await create_subscription(
                save_fixture,
                product=product,
                customer=customer,
                status=SubscriptionStatus.active,
                current_period_start=datetime(2099, 12, 4, tzinfo=UTC),
                current_period_end=datetime(2100, 1, 4, tzinfo=UTC),
            )
            subscription.anchor_day = 29
            await save_fixture(subscription)
            subscriptions.append(subscription)
        lemon_squeezy, skipped, stripe = subscriptions
        for subscription, platform in (
            (lemon_squeezy, MerchantMigrationSourcePlatform.lemon_squeezy),
            (skipped, MerchantMigrationSourcePlatform.lemon_squeezy),
            (stripe, MerchantMigrationSourcePlatform.stripe),
        ):
            migration = MerchantMigration(
                organization_id=organization.id,
                source_platform=platform,
                step=MerchantMigrationStep.completed,
            )
            await save_fixture(migration)
            await stage_subscription_record(
                save_fixture,
                migration,
                organization,
                subscription,
                source_id=str(subscription.id),
            )

        planned = await plan_repairs(session, skip={skipped.id}, lock=True)

        assert [subscription.id for subscription, _ in planned] == [lemon_squeezy.id]
        [(subscription, repair)] = planned
        apply_repair(subscription, repair, NOW)
        await session.flush()
        assert subscription.anchor_day == 4
        assert await plan_repairs(session, skip={skipped.id}, lock=False) == []
