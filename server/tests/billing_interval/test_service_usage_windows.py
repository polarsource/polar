import dataclasses
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from pytest_mock import MockerFixture
from sqlalchemy import update

from polar.billing_interval.repository import BillingIntervalRepository
from polar.billing_interval.service import (
    BILL_USAGE_LOCK_TIMEOUT,
    ReducerUsageUnavailable,
    get_meter_charge,
    get_usage_period_start,
    split_windows,
)
from polar.billing_interval.service import billing_interval as billing_interval_service
from polar.billing_interval.types import MeterCharge
from polar.meter.aggregation import AggregationFunction, hash_unique_value
from polar.models import Customer, Meter, Organization, Product
from polar.models.subscription import SubscriptionStatus
from polar.postgres import AsyncSession
from polar.reducer.service import reducer as reducer_service
from polar.reducer.types import MeterUsage, UsageSummary, UsageWindow, WindowUsage
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_subscription

EARLIER = datetime(2026, 1, 1, tzinfo=UTC)
LATER = datetime(2026, 1, 5, tzinfo=UTC)
CUTOFF = datetime(2026, 1, 10, tzinfo=UTC)
PERIOD_START = datetime(2026, 1, 2, tzinfo=UTC)
SWITCH = datetime(2026, 1, 4, tzinfo=UTC)
NO_USAGE = UsageSummary(0, Decimal(0), None, None)


@pytest.mark.anyio
class TestGetUsageWindows:
    async def test_soft_deleted_earlier_subscription_owns_the_overlap(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_metered: Product,
        customer: Customer,
        meter: Meter,
    ) -> None:
        subscriptions = []
        for started_at in (EARLIER, LATER):
            subscription = await create_subscription(
                save_fixture,
                product=product_recurring_metered,
                customer=customer,
                status=SubscriptionStatus.active,
                started_at=started_at,
                current_period_start=started_at,
            )
            await billing_interval_service.record_subscription(
                session, subscription, effective_at=started_at
            )
            subscriptions.append(subscription)
        earlier = subscriptions[0]
        earlier.deleted_at = LATER
        await save_fixture(earlier)
        [interval] = await BillingIntervalRepository.from_session(
            session
        ).get_by_subscription(earlier.id)

        windows = await billing_interval_service.get_usage_windows(
            session, customer, meter.id, cutoff=CUTOFF
        )

        assert windows == (
            UsageWindow(interval.id, earlier.id, meter.id, EARLIER, CUTOFF),
        )


@pytest.mark.anyio
class TestBillUsage:
    async def test_bills_only_the_subscriptions_own_windows(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_metered: Product,
        customer: Customer,
        meter: Meter,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product_recurring_metered,
            customer=customer,
            status=SubscriptionStatus.active,
        )
        own, other = (
            UsageWindow(uuid4(), subscription_id, meter.id, EARLIER, CUTOFF)
            for subscription_id in (subscription.id, uuid4())
        )
        mocker.patch.object(
            billing_interval_service, "get_usage_windows", return_value=(own, other)
        )
        bill = mocker.patch.object(
            reducer_service, "bill", return_value={meter.id: (Decimal(3), Decimal(0))}
        )
        order_id = uuid4()

        quantities = await billing_interval_service.bill_usage(
            session,
            subscription,
            [meter.id],
            order_id=order_id,
            cutoff=CUTOFF,
        )

        assert quantities == {meter.id: (Decimal(3), Decimal(0))}
        bill.assert_called_once_with(
            session,
            customer,
            [meter.id],
            order_id=order_id,
            windows=(own,),
            cutoff=CUTOFF,
        )

    async def test_shortens_the_lock_timeout_only_while_billing(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_metered: Product,
        customer: Customer,
        meter: Meter,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product_recurring_metered,
            customer=customer,
            status=SubscriptionStatus.active,
        )
        repository = BillingIntervalRepository.from_session(session)
        lock_timeout = await repository.get_lock_timeout()
        while_billing: list[str] = []

        async def record_lock_timeout(
            *args: object, **kwargs: object
        ) -> dict[object, object]:
            while_billing.append(await repository.get_lock_timeout())
            return {}

        mocker.patch.object(reducer_service, "bill", side_effect=record_lock_timeout)

        await billing_interval_service.bill_usage(
            session,
            subscription,
            [meter.id],
            order_id=uuid4(),
            cutoff=CUTOFF,
        )

        assert while_billing == [BILL_USAGE_LOCK_TIMEOUT]
        assert await repository.get_lock_timeout() == lock_timeout

    @pytest.mark.parametrize("failing", ["get_usage_windows", "bill"])
    async def test_failures_are_rolled_back_and_logged(
        self,
        failing: str,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_metered: Product,
        customer: Customer,
        meter: Meter,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product_recurring_metered,
            customer=customer,
            status=SubscriptionStatus.active,
        )
        original_name = meter.name
        repository = BillingIntervalRepository.from_session(session)
        lock_timeout = await repository.get_lock_timeout()

        async def write_then_fail(*args: object, **kwargs: object) -> None:
            await session.execute(
                update(Meter).where(Meter.id == meter.id).values(name="Written")
            )
            raise RuntimeError

        mocker.patch.object(
            billing_interval_service
            if failing == "get_usage_windows"
            else reducer_service,
            failing,
            side_effect=write_then_fail,
        )
        log = mocker.patch("polar.billing_interval.service.log")

        quantities = await billing_interval_service.bill_usage(
            session,
            subscription,
            [meter.id],
            order_id=uuid4(),
            cutoff=CUTOFF,
        )

        assert quantities == {}
        await session.refresh(meter)
        assert meter.name == original_name
        assert await repository.get_lock_timeout() == lock_timeout
        log.exception.assert_called_once()


@pytest.mark.anyio
class TestSealUsage:
    async def test_raises_for_a_meter_without_a_quantity(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_metered: Product,
        customer: Customer,
        meter: Meter,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product_recurring_metered,
            customer=customer,
            status=SubscriptionStatus.active,
        )
        mocker.patch.object(reducer_service, "seal_usage", return_value=({}, {}))

        with pytest.raises(ReducerUsageUnavailable):
            await billing_interval_service.seal_usage(
                session, subscription, [meter.id], period_start=None, cutoff=CUTOFF
            )


class TestGetMeterCharge:
    def usage(
        self, interval_id: UUID, start: datetime, end: datetime, total: int
    ) -> WindowUsage:
        return WindowUsage(
            UsageWindow(interval_id, uuid4(), uuid4(), start, end),
            UsageSummary(2, Decimal(total), Decimal(1), Decimal(total)),
        )

    def test_groups_usage_by_interval_price(self) -> None:
        old_price_id, new_price_id = uuid4(), uuid4()
        old_interval_id, new_interval_id = uuid4(), uuid4()

        charge = get_meter_charge(
            MeterUsage(
                function=AggregationFunction.sum,
                windows=(
                    self.usage(new_interval_id, SWITCH, CUTOFF, 8),
                    self.usage(old_interval_id, PERIOD_START, SWITCH, 4),
                ),
                credits=Decimal(3),
            ),
            {old_interval_id: old_price_id, new_interval_id: new_price_id},
            period_start=PERIOD_START,
            cutoff=CUTOFF,
        )

        assert charge == MeterCharge(
            units=Decimal(12),
            units_by_price={old_price_id: Decimal(4), new_price_id: Decimal(8)},
            period_shares={old_price_id: Decimal(1), new_price_id: Decimal(1)},
            credited_units=Decimal(3),
        )
        assert list(charge.units_by_price) == [old_price_id, new_price_id]

    def test_average_is_per_price_with_its_share_of_the_period(self) -> None:
        old_price_id, new_price_id = uuid4(), uuid4()
        old_interval_id, new_interval_id = uuid4(), uuid4()

        charge = get_meter_charge(
            MeterUsage(
                function=AggregationFunction.avg,
                windows=(
                    self.usage(old_interval_id, PERIOD_START, SWITCH, 6),
                    self.usage(new_interval_id, SWITCH, CUTOFF, 8),
                ),
                credits=Decimal(0),
            ),
            {old_interval_id: old_price_id, new_interval_id: new_price_id},
            period_start=PERIOD_START,
            cutoff=CUTOFF,
        )

        assert charge.units_by_price == {
            old_price_id: Decimal(3),
            new_price_id: Decimal(4),
        }
        assert charge.period_shares == {
            old_price_id: Decimal("0.25"),
            new_price_id: Decimal("0.75"),
        }

    @pytest.mark.parametrize(
        ("function", "last_reset_at", "expected_units"),
        [
            (AggregationFunction.max, PERIOD_START, Decimal(14)),
            (AggregationFunction.min, PERIOD_START, Decimal(1)),
            (AggregationFunction.avg, PERIOD_START, Decimal(7)),
            (AggregationFunction.max, None, Decimal(14)),
            (AggregationFunction.max, datetime(2026, 1, 3, tzinfo=UTC), Decimal(14)),
        ],
    )
    def test_a_price_without_usage_keeps_the_standing_value(
        self,
        function: AggregationFunction,
        last_reset_at: datetime | None,
        expected_units: Decimal,
    ) -> None:
        old_price_id, new_price_id = uuid4(), uuid4()
        old_interval_id, new_interval_id = uuid4(), uuid4()

        charge = get_meter_charge(
            MeterUsage(
                function=function,
                windows=(
                    self.usage(old_interval_id, PERIOD_START, SWITCH, 14),
                    WindowUsage(
                        UsageWindow(new_interval_id, uuid4(), uuid4(), SWITCH, CUTOFF),
                        NO_USAGE,
                    ),
                ),
                credits=Decimal(10),
            ),
            {old_interval_id: old_price_id, new_interval_id: new_price_id},
            period_start=PERIOD_START,
            last_reset_at=last_reset_at,
            cutoff=CUTOFF,
        )

        assert charge.units == expected_units
        assert charge.units_by_price == {
            old_price_id: expected_units,
            new_price_id: expected_units,
        }
        assert charge.period_shares == {
            old_price_id: Decimal("0.25"),
            new_price_id: Decimal("0.75"),
        }

    @pytest.mark.parametrize(
        ("function", "new_price_summary", "last_reset_at"),
        [
            pytest.param(AggregationFunction.sum, NO_USAGE, None, id="sum"),
            pytest.param(AggregationFunction.cnt, NO_USAGE, None, id="count"),
            pytest.param(
                AggregationFunction.max, NO_USAGE, SWITCH, id="reset-at-the-change"
            ),
            pytest.param(
                AggregationFunction.max,
                UsageSummary(1, Decimal(0), Decimal(0), Decimal(0)),
                None,
                id="usage-of-zero",
            ),
        ],
    )
    def test_a_price_keeps_no_standing_value(
        self,
        function: AggregationFunction,
        new_price_summary: UsageSummary,
        last_reset_at: datetime | None,
    ) -> None:
        old_price_id, new_price_id = uuid4(), uuid4()
        old_interval_id, new_interval_id = uuid4(), uuid4()

        charge = get_meter_charge(
            MeterUsage(
                function=function,
                windows=(
                    self.usage(old_interval_id, PERIOD_START, SWITCH, 14),
                    WindowUsage(
                        UsageWindow(new_interval_id, uuid4(), uuid4(), SWITCH, CUTOFF),
                        new_price_summary,
                    ),
                ),
                credits=Decimal(0),
            ),
            {old_interval_id: old_price_id, new_interval_id: new_price_id},
            period_start=PERIOD_START,
            last_reset_at=last_reset_at,
            cutoff=CUTOFF,
        )

        assert charge.units_by_price[new_price_id] == Decimal(0)

    @pytest.mark.parametrize(
        ("function", "expected_lines"),
        [
            pytest.param(
                AggregationFunction.max,
                [("old", 10, "0.25"), ("new", 14, "0.25"), ("old", 14, "0.5")],
                id="max",
            ),
            pytest.param(
                AggregationFunction.sum, [("old", 10, "1"), ("new", 14, "1")], id="sum"
            ),
        ],
    )
    def test_a_price_the_subscription_returns_to(
        self,
        function: AggregationFunction,
        expected_lines: list[tuple[str, int, str]],
    ) -> None:
        price_ids = {"old": uuid4(), "new": uuid4()}
        first_interval_id, second_interval_id, third_interval_id = (
            uuid4(),
            uuid4(),
            uuid4(),
        )
        returned_at = datetime(2026, 1, 6, tzinfo=UTC)

        charge = get_meter_charge(
            MeterUsage(
                function=function,
                windows=(
                    self.usage(first_interval_id, PERIOD_START, SWITCH, 10),
                    self.usage(second_interval_id, SWITCH, returned_at, 14),
                    WindowUsage(
                        UsageWindow(
                            third_interval_id, uuid4(), uuid4(), returned_at, CUTOFF
                        ),
                        NO_USAGE,
                    ),
                ),
                credits=Decimal(0),
            ),
            {
                first_interval_id: price_ids["old"],
                second_interval_id: price_ids["new"],
                third_interval_id: price_ids["old"],
            },
            period_start=PERIOD_START,
            cutoff=CUTOFF,
        )

        assert [
            (line.product_price_id, line.units, line.period_share)
            for line in charge.lines
        ] == [
            (price_ids[price], Decimal(units), Decimal(share))
            for price, units, share in expected_lines
        ]

    @pytest.mark.parametrize(
        ("new_price_values", "last_reset_at", "expected_new_units"),
        [
            pytest.param((), PERIOD_START, Decimal(2), id="without-usage"),
            pytest.param(("carol",), PERIOD_START, Decimal(3), id="with-usage"),
            pytest.param((), SWITCH, Decimal(0), id="without-usage-after-a-reset"),
            pytest.param(("carol",), SWITCH, Decimal(1), id="with-usage-after-a-reset"),
        ],
    )
    def test_unique_counts_the_values_of_the_periods_earlier_windows(
        self,
        new_price_values: tuple[str, ...],
        last_reset_at: datetime,
        expected_new_units: Decimal,
    ) -> None:
        old_price_id, new_price_id = uuid4(), uuid4()
        old_interval_id, new_interval_id = uuid4(), uuid4()

        def summary(*values: str) -> UsageSummary:
            hashes = [hash_unique_value(value) for value in values]
            return dataclasses.replace(
                NO_USAGE,
                unique_hashes=frozenset(
                    value_hash for value_hash in hashes if value_hash is not None
                ),
            )

        charge = get_meter_charge(
            MeterUsage(
                function=AggregationFunction.unique,
                windows=(
                    WindowUsage(
                        UsageWindow(
                            old_interval_id, uuid4(), uuid4(), PERIOD_START, SWITCH
                        ),
                        summary("alice", "bob"),
                    ),
                    WindowUsage(
                        UsageWindow(new_interval_id, uuid4(), uuid4(), SWITCH, CUTOFF),
                        summary(*new_price_values),
                    ),
                ),
                credits=Decimal(0),
            ),
            {old_interval_id: old_price_id, new_interval_id: new_price_id},
            period_start=PERIOD_START,
            last_reset_at=last_reset_at,
            cutoff=CUTOFF,
        )

        assert charge.units_by_price == {
            old_price_id: Decimal(2),
            new_price_id: expected_new_units,
        }
        assert charge.period_shares == {
            old_price_id: Decimal("0.25"),
            new_price_id: Decimal("0.75"),
        }

    def test_unique_is_deduplicated_across_prices_with_its_share_of_the_period(
        self,
    ) -> None:
        old_price_id, new_price_id = uuid4(), uuid4()
        old_interval_id, new_interval_id = uuid4(), uuid4()
        h_alice = hash_unique_value("alice")
        h_bob = hash_unique_value("bob")
        h_carol = hash_unique_value("carol")
        assert h_alice is not None
        assert h_bob is not None
        assert h_carol is not None

        charge = get_meter_charge(
            MeterUsage(
                function=AggregationFunction.unique,
                windows=(
                    WindowUsage(
                        UsageWindow(
                            old_interval_id, uuid4(), uuid4(), PERIOD_START, SWITCH
                        ),
                        UsageSummary(
                            2,
                            Decimal(0),
                            None,
                            None,
                            unique_hashes=frozenset({h_alice, h_bob}),
                        ),
                    ),
                    WindowUsage(
                        UsageWindow(new_interval_id, uuid4(), uuid4(), SWITCH, CUTOFF),
                        UsageSummary(
                            2,
                            Decimal(0),
                            None,
                            None,
                            unique_hashes=frozenset({h_bob, h_carol}),
                        ),
                    ),
                ),
                credits=Decimal(0),
            ),
            {old_interval_id: old_price_id, new_interval_id: new_price_id},
            period_start=PERIOD_START,
            cutoff=CUTOFF,
        )

        assert charge.units == Decimal(3)
        assert charge.units_by_price == {
            old_price_id: Decimal(2),
            new_price_id: Decimal(3),
        }
        assert charge.period_shares == {
            old_price_id: Decimal("0.25"),
            new_price_id: Decimal("0.75"),
        }

    @pytest.mark.parametrize(
        ("function", "expected_units"),
        [
            (AggregationFunction.max, {}),
            (AggregationFunction.unique, {}),
            (AggregationFunction.sum, {"late": Decimal(5)}),
        ],
    )
    def test_only_sums_and_counts_keep_usage_from_before_the_period(
        self, function: AggregationFunction, expected_units: dict[str, Decimal]
    ) -> None:
        price_id, interval_id = uuid4(), uuid4()

        charge = get_meter_charge(
            MeterUsage(
                function=function,
                windows=(self.usage(interval_id, EARLIER, PERIOD_START, 5),),
                credits=Decimal(0),
            ),
            {interval_id: price_id},
            period_start=PERIOD_START,
            cutoff=CUTOFF,
        )

        assert list(charge.units_by_price.values()) == list(expected_units.values())


class TestGetUsagePeriodStart:
    def window(self, start: datetime) -> UsageWindow:
        return UsageWindow(uuid4(), uuid4(), uuid4(), start, CUTOFF)

    def test_starts_at_the_period_start_when_the_meter_was_reset_then(self) -> None:
        assert (
            get_usage_period_start(PERIOD_START, PERIOD_START, [self.window(EARLIER)])
            == PERIOD_START
        )

    def test_starts_at_the_last_reset_when_the_clock_ran_past_it(self) -> None:
        assert (
            get_usage_period_start(SWITCH, PERIOD_START, [self.window(EARLIER)])
            == PERIOD_START
        )

    def test_ignores_a_reset_after_the_period_start(self) -> None:
        assert (
            get_usage_period_start(PERIOD_START, SWITCH, [self.window(EARLIER)])
            == PERIOD_START
        )

    def test_starts_at_the_first_window_when_never_reset(self) -> None:
        assert (
            get_usage_period_start(SWITCH, None, [self.window(PERIOD_START)])
            == PERIOD_START
        )

    def test_without_a_period_start(self) -> None:
        assert get_usage_period_start(None, EARLIER, []) is None


class TestSplitWindows:
    def test_splits_the_window_its_meters_period_starts_in(self) -> None:
        window = UsageWindow(uuid4(), uuid4(), uuid4(), EARLIER, CUTOFF)
        other = UsageWindow(uuid4(), uuid4(), uuid4(), EARLIER, CUTOFF)

        assert split_windows(
            [window, other], at={window.meter_id: PERIOD_START, other.meter_id: None}
        ) == (
            dataclasses.replace(window, end=PERIOD_START),
            dataclasses.replace(window, start=PERIOD_START),
            other,
        )


@pytest.mark.anyio
class TestRecordSubscription:
    @pytest.mark.parametrize("reducer_billing", [False, True])
    async def test_failure_raises_only_on_reducer_billing(
        self,
        reducer_billing: bool,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product_recurring_metered: Product,
        customer: Customer,
    ) -> None:
        organization.feature_settings = {"reducer_billing_enabled": reducer_billing}
        await save_fixture(organization)
        subscription = await create_subscription(
            save_fixture,
            product=product_recurring_metered,
            customer=customer,
            status=SubscriptionStatus.active,
        )
        mocker.patch.object(
            BillingIntervalRepository, "apply_changes", side_effect=RuntimeError
        )

        if reducer_billing:
            with pytest.raises(RuntimeError):
                await billing_interval_service.record_subscription(
                    session, subscription, effective_at=CUTOFF
                )
        else:
            await billing_interval_service.record_subscription(
                session, subscription, effective_at=CUTOFF
            )
