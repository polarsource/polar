import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from uuid import UUID

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from polar.billing_interval.service import (
    BillingIntervalConflict,
    get_meter_charge,
    plan_interval_changes,
    resolve_ownership,
    split_windows,
)
from polar.billing_interval.types import (
    IntervalChangePlan,
    SubscriptionMeterBillingState,
)
from polar.meter.aggregation import AggregationFunction
from polar.models import BillingInterval
from polar.models.billing_interval import UsagePolicy
from polar.reducer.types import MeterUsage, UsageSummary, UsageWindow, WindowUsage

EPOCH = datetime(2026, 1, 1, tzinfo=UTC)
SETTINGS = settings(derandomize=True, deadline=None, max_examples=50)

METER_IDS = tuple(UUID(int=100 + i) for i in range(3))
SUBSCRIPTION_IDS = tuple(UUID(int=200 + i) for i in range(4))
PRICE_IDS = tuple(UUID(int=300 + i) for i in range(3))
POLICIES = (UsagePolicy.charge, UsagePolicy.trial, UsagePolicy.paused)
UNIQUE_HASHES = tuple(UUID(int=400 + i) for i in range(6))


def _ts(hour: int) -> datetime:
    return EPOCH + timedelta(hours=hour)


def _apply_plan(
    intervals: list[BillingInterval],
    plan: IntervalChangePlan,
    subscription_id: UUID,
    next_id: int,
) -> tuple[list[BillingInterval], int]:
    close_ids = set(plan.close_interval_ids)
    updated: list[BillingInterval] = []
    for interval in intervals:
        if interval.id in close_ids:
            updated.append(
                BillingInterval(
                    id=interval.id,
                    subscription_id=interval.subscription_id,
                    meter_id=interval.meter_id,
                    product_price_id=interval.product_price_id,
                    period_start=interval.period_start,
                    period_end=plan.effective_at,
                    usage_policy=interval.usage_policy,
                )
            )
        else:
            updated.append(interval)
    for state in plan.new_interval_states:
        updated.append(
            BillingInterval(
                id=UUID(int=1000 + next_id),
                subscription_id=subscription_id,
                meter_id=state.meter_id,
                product_price_id=state.product_price_id,
                period_start=plan.effective_at,
                period_end=None,
                usage_policy=state.usage_policy,
            )
        )
        next_id += 1
    return updated, next_id


@st.composite
def _desired_states_strategy(
    draw: st.DrawFn,
) -> tuple[SubscriptionMeterBillingState, ...]:
    meters = draw(st.lists(st.sampled_from(METER_IDS), unique=True, max_size=3))
    states = [
        SubscriptionMeterBillingState(
            meter_id=meter_id,
            product_price_id=draw(st.sampled_from(PRICE_IDS)),
            usage_policy=draw(st.sampled_from(POLICIES)),
        )
        for meter_id in sorted(meters)
    ]
    return tuple(states)


@st.composite
def _transition_sequence_strategy(
    draw: st.DrawFn,
) -> list[tuple[datetime, tuple[SubscriptionMeterBillingState, ...]]]:
    hours = draw(
        st.lists(
            st.integers(min_value=0, max_value=200),
            min_size=1,
            max_size=6,
            unique=True,
        )
    )
    hours.sort()
    return [(_ts(hour), draw(_desired_states_strategy())) for hour in hours]


@st.composite
def _multi_subscription_intervals_strategy(
    draw: st.DrawFn,
) -> tuple[list[BillingInterval], dict[UUID, datetime | None], datetime]:
    sub_count = draw(st.integers(min_value=1, max_value=4))
    sub_ids = SUBSCRIPTION_IDS[:sub_count]
    subscription_starts: dict[UUID, datetime | None] = {}
    intervals: list[BillingInterval] = []
    interval_seq = 1

    for sub_id in sub_ids:
        started_hour = draw(st.none() | st.integers(min_value=0, max_value=20))
        subscription_starts[sub_id] = (
            None if started_hour is None else _ts(started_hour)
        )
        for meter_id in draw(
            st.lists(st.sampled_from(METER_IDS), unique=True, min_size=1, max_size=2)
        ):
            points = sorted(
                draw(
                    st.lists(
                        st.integers(min_value=0, max_value=30),
                        min_size=1,
                        max_size=5,
                        unique=True,
                    )
                )
            )
            open_ended = draw(st.booleans())
            pairs: list[tuple[int, int | None]] = []
            idx = 0
            while idx < len(points):
                start = points[idx]
                if idx + 1 < len(points):
                    end = points[idx + 1]
                    pairs.append((start, end))
                    idx += 2 if draw(st.booleans()) else 1
                elif open_ended:
                    pairs.append((start, None))
                    idx += 1
                else:
                    idx += 1
            for start_h, end_h in pairs:
                intervals.append(
                    BillingInterval(
                        id=UUID(int=2000 + interval_seq),
                        subscription_id=sub_id,
                        meter_id=meter_id,
                        product_price_id=draw(st.sampled_from(PRICE_IDS)),
                        period_start=_ts(start_h),
                        period_end=None if end_h is None else _ts(end_h),
                        usage_policy=draw(st.sampled_from(POLICIES)),
                    )
                )
                interval_seq += 1

    cutoff = _ts(draw(st.integers(min_value=1, max_value=35)))
    return intervals, subscription_starts, cutoff


@st.composite
def _disjoint_windows_strategy(
    draw: st.DrawFn,
) -> tuple[tuple[UsageWindow, ...], dict[UUID, datetime | None]]:
    windows: list[UsageWindow] = []
    split_at: dict[UUID, datetime | None] = {}
    seq = 1
    for meter_id in draw(
        st.lists(st.sampled_from(METER_IDS), unique=True, min_size=1, max_size=2)
    ):
        points = sorted(
            draw(
                st.lists(
                    st.integers(min_value=0, max_value=40),
                    min_size=2,
                    max_size=8,
                    unique=True,
                )
            )
        )
        for start, end in pairwise(points):
            if draw(st.booleans()):
                windows.append(
                    UsageWindow(
                        interval_id=UUID(int=3000 + seq),
                        source_subscription_id=SUBSCRIPTION_IDS[0],
                        meter_id=meter_id,
                        start=_ts(start),
                        end=_ts(end),
                    )
                )
                seq += 1
        split_hour = draw(st.none() | st.integers(min_value=0, max_value=40))
        split_at[meter_id] = None if split_hour is None else _ts(split_hour)
    return tuple(windows), split_at


@st.composite
def _usage_summary_strategy(draw: st.DrawFn, func: AggregationFunction) -> UsageSummary:
    if draw(st.booleans()):
        return UsageSummary(0, Decimal(0), None, None)
    if func == AggregationFunction.unique:
        hashes = frozenset(
            draw(st.lists(st.sampled_from(UNIQUE_HASHES), min_size=1, max_size=4))
        )
        return UsageSummary(len(hashes), Decimal(0), None, None, unique_hashes=hashes)
    values = draw(
        st.lists(
            st.integers(min_value=1, max_value=100).map(Decimal),
            min_size=1,
            max_size=4,
        )
    )
    return UsageSummary(
        count=len(values),
        total=sum(values, Decimal(0)),
        minimum=min(values),
        maximum=max(values),
    )


@st.composite
def _meter_charge_inputs_strategy(
    draw: st.DrawFn, func: AggregationFunction
) -> tuple[
    MeterUsage,
    dict[UUID, UUID],
    datetime,
    datetime,
    datetime | None,
]:
    period_start_h = draw(st.integers(min_value=5, max_value=15))
    cutoff_h = draw(st.integers(min_value=period_start_h + 1, max_value=30))
    interior = (
        sorted(
            draw(
                st.lists(
                    st.integers(min_value=period_start_h + 1, max_value=cutoff_h - 1),
                    max_size=4,
                    unique=True,
                )
            )
        )
        if cutoff_h - period_start_h > 1
        else []
    )
    boundaries = [period_start_h, *interior, cutoff_h]

    window_usages: list[WindowUsage] = []
    price_ids: dict[UUID, UUID] = {}
    seq = 1
    for start_h, end_h in pairwise(boundaries):
        interval_id = UUID(int=4000 + seq)
        seq += 1
        price_ids[interval_id] = draw(st.sampled_from(PRICE_IDS))
        window = UsageWindow(
            interval_id=interval_id,
            source_subscription_id=SUBSCRIPTION_IDS[0],
            meter_id=METER_IDS[0],
            start=_ts(start_h),
            end=_ts(end_h),
        )
        summary = draw(_usage_summary_strategy(func))
        window_usages.append(WindowUsage(window, summary))

    credits = Decimal(draw(st.integers(min_value=0, max_value=50)))
    reset_h = draw(st.none() | st.integers(min_value=0, max_value=cutoff_h))
    return (
        MeterUsage(func, tuple(window_usages), credits),
        price_ids,
        _ts(period_start_h),
        _ts(cutoff_h),
        None if reset_h is None else _ts(reset_h),
    )


class TestPlanIntervalChangesProperties:
    @SETTINGS
    @given(transitions=_transition_sequence_strategy())
    def test_preserves_non_overlapping_history_and_matches_desired_state(
        self,
        transitions: list[tuple[datetime, tuple[SubscriptionMeterBillingState, ...]]],
    ) -> None:
        intervals: list[BillingInterval] = []
        next_id = 1
        sub_id = SUBSCRIPTION_IDS[0]

        for effective_at, desired in transitions:
            plan = plan_interval_changes(intervals, desired, effective_at=effective_at)
            intervals, next_id = _apply_plan(intervals, plan, sub_id, next_id)

            # Re-planning the identical desired state at a later time is a no-op.
            noop = plan_interval_changes(
                intervals, desired, effective_at=effective_at + timedelta(seconds=1)
            )
            assert noop == IntervalChangePlan(
                effective_at=effective_at + timedelta(seconds=1)
            )

            # History per meter is strictly non-overlapping with positive durations.
            for meter_id in METER_IDS:
                history = sorted(
                    (i for i in intervals if i.meter_id == meter_id),
                    key=lambda i: i.period_start,
                )
                for interval in history:
                    assert (
                        interval.period_end is None
                        or interval.period_start < interval.period_end
                    )
                for prev, nxt in pairwise(history):
                    assert prev.period_end is not None
                    assert prev.period_end <= nxt.period_start

            # Active intervals at effective_at exactly equal desired states.
            active = tuple(
                sorted(
                    (
                        SubscriptionMeterBillingState(
                            i.meter_id, i.product_price_id, i.usage_policy
                        )
                        for i in intervals
                        if i.period_start <= effective_at
                        and (i.period_end is None or effective_at < i.period_end)
                    ),
                    key=lambda s: s.meter_id,
                )
            )
            assert active == desired

    @SETTINGS
    @given(
        start_hour=st.integers(min_value=1, max_value=20),
        backdate_offset=st.integers(min_value=0, max_value=5),
    )
    def test_rejects_change_at_or_before_committed_start(
        self, start_hour: int, backdate_offset: int
    ) -> None:
        committed = BillingInterval(
            id=UUID(int=1),
            subscription_id=SUBSCRIPTION_IDS[0],
            meter_id=METER_IDS[0],
            product_price_id=PRICE_IDS[0],
            period_start=_ts(start_hour),
            period_end=None,
            usage_policy=UsagePolicy.charge,
        )
        new_state = SubscriptionMeterBillingState(
            METER_IDS[0], PRICE_IDS[1], UsagePolicy.charge
        )

        with pytest.raises(BillingIntervalConflict):
            plan_interval_changes(
                [committed],
                [new_state],
                effective_at=_ts(start_hour - backdate_offset),
            )


class TestResolveOwnershipProperties:
    @SETTINGS
    @given(data=_multi_subscription_intervals_strategy(), rng=st.randoms())
    def test_disjoint_coalesced_order_independent_and_earliest_wins(
        self,
        data: tuple[list[BillingInterval], dict[UUID, datetime | None], datetime],
        rng: random.Random,
    ) -> None:
        intervals, subscription_starts, cutoff = data

        all_windows = resolve_ownership(
            intervals, subscription_starts, cutoff=cutoff, charged_only=False
        )
        charged_windows = resolve_ownership(
            intervals, subscription_starts, cutoff=cutoff, charged_only=True
        )

        # 1. Valid bounds, strictly disjoint, and maximally coalesced per meter.
        for windows in (all_windows, charged_windows):
            for w in windows:
                assert w.start < w.end <= cutoff
            for meter_id in METER_IDS:
                meter_windows = [w for w in windows if w.meter_id == meter_id]
                for prev, nxt in pairwise(meter_windows):
                    assert prev.end <= nxt.start
                    assert not (
                        prev.end == nxt.start and prev.interval_id == nxt.interval_id
                    )

        # 2. charged_only=True is an exact filter of charged_only=False
        #    (trial/paused intervals mask usage rather than falling through).
        interval_by_id = {i.id: i for i in intervals}
        expected_charged = tuple(
            w
            for w in all_windows
            if interval_by_id[w.interval_id].usage_policy == UsagePolicy.charge
        )
        assert charged_windows == expected_charged

        # 3. Order independence: any permutation of input yields identical windows.
        shuffled = list(intervals)
        rng.shuffle(shuffled)
        assert (
            resolve_ownership(
                shuffled,
                subscription_starts,
                cutoff=cutoff,
                charged_only=False,
            )
            == all_windows
        )

        # 4. At every elementary time slice, owner is the earliest-started covering interval.
        def rank(interval: BillingInterval) -> tuple[bool, datetime, UUID]:
            started_at = subscription_starts[interval.subscription_id]
            return (
                started_at is None,
                started_at or datetime.max.replace(tzinfo=UTC),
                interval.subscription_id,
            )

        for meter_id in METER_IDS:
            meter_intervals = [
                i
                for i in intervals
                if i.meter_id == meter_id and i.period_start < cutoff
            ]
            points = sorted(
                {i.period_start for i in meter_intervals}
                | {
                    i.period_end
                    for i in meter_intervals
                    if i.period_end is not None and i.period_end < cutoff
                }
                | {cutoff}
            )
            meter_windows = [w for w in all_windows if w.meter_id == meter_id]
            for start, end in pairwise(points):
                covering = [
                    i
                    for i in meter_intervals
                    if i.period_start <= start
                    and (i.period_end is None or start < i.period_end)
                ]
                matching = [
                    w for w in meter_windows if w.start <= start and end <= w.end
                ]
                if not covering:
                    assert matching == []
                else:
                    assert len(matching) == 1
                    assert matching[0].interval_id == min(covering, key=rank).id


class TestSplitWindowsProperties:
    @SETTINGS
    @given(data=_disjoint_windows_strategy())
    def test_preserves_duration_eliminates_straddling_and_is_idempotent(
        self, data: tuple[tuple[UsageWindow, ...], dict[UUID, datetime | None]]
    ) -> None:
        windows, split_at = data
        result = split_windows(windows, at=split_at)

        for w in result:
            assert w.start < w.end
            at = split_at.get(w.meter_id)
            if at is not None:
                assert not (w.start < at < w.end)

        # Total covered duration per interval is preserved.
        for interval_id in {w.interval_id for w in windows}:
            before = sum(
                (w.end - w.start for w in windows if w.interval_id == interval_id),
                timedelta(0),
            )
            after = sum(
                (w.end - w.start for w in result if w.interval_id == interval_id),
                timedelta(0),
            )
            assert after == before

        # Splitting a second time at the same points is a no-op.
        assert split_windows(result, at=split_at) == result


class TestGetMeterChargeProperties:
    @SETTINGS
    @given(
        func=st.sampled_from((AggregationFunction.cnt, AggregationFunction.sum)),
        data=st.data(),
    )
    def test_summable_conserves_units_with_full_period_share(
        self, func: AggregationFunction, data: st.DataObject
    ) -> None:
        usage, price_ids, period_start, cutoff, last_reset_at = data.draw(
            _meter_charge_inputs_strategy(func)
        )
        charge = get_meter_charge(
            usage,
            price_ids,
            period_start=period_start,
            last_reset_at=last_reset_at,
            cutoff=cutoff,
        )

        assert sum((line.units for line in charge.lines), Decimal(0)) == charge.units
        assert charge.credited_units == usage.credits
        assert all(line.period_share == Decimal(1) for line in charge.lines)
        # Summable functions coalesce into one line per distinct price.
        line_prices = [line.product_price_id for line in charge.lines]
        assert len(line_prices) == len(set(line_prices))

    @SETTINGS
    @given(
        func=st.sampled_from(
            (
                AggregationFunction.max,
                AggregationFunction.min,
                AggregationFunction.avg,
                AggregationFunction.unique,
            )
        ),
        data=st.data(),
    )
    def test_non_summable_period_shares_sum_to_one_and_exclude_late_usage(
        self, func: AggregationFunction, data: st.DataObject
    ) -> None:
        usage, price_ids, period_start, cutoff, last_reset_at = data.draw(
            _meter_charge_inputs_strategy(func)
        )
        charge = get_meter_charge(
            usage,
            price_ids,
            period_start=period_start,
            last_reset_at=last_reset_at,
            cutoff=cutoff,
        )

        # Windows partition [period_start, cutoff) completely, so shares are in (0, 1]
        # and sum to 1 (up to Decimal division precision across at most 5 runs).
        assert all(
            Decimal(0) < line.period_share <= Decimal(1) for line in charge.lines
        )
        total_share = sum((line.period_share for line in charge.lines), Decimal(0))
        assert abs(total_share - Decimal(1)) < Decimal("1e-20")

        # Appending late usage ending at or before period_start does not alter the charge.
        late_interval_id = UUID(int=9999)
        late_window = UsageWindow(
            interval_id=late_interval_id,
            source_subscription_id=SUBSCRIPTION_IDS[0],
            meter_id=METER_IDS[0],
            start=period_start - timedelta(hours=2),
            end=period_start,
        )
        late_summary = UsageSummary(
            count=3,
            total=Decimal(999),
            minimum=Decimal(1),
            maximum=Decimal(999),
            unique_hashes=frozenset(UNIQUE_HASHES),
        )
        usage_with_late = MeterUsage(
            usage.function,
            (WindowUsage(late_window, late_summary), *usage.windows),
            usage.credits,
        )
        charge_with_late = get_meter_charge(
            usage_with_late,
            {**price_ids, late_interval_id: PRICE_IDS[0]},
            period_start=period_start,
            last_reset_at=last_reset_at,
            cutoff=cutoff,
        )
        assert charge_with_late == charge

    @SETTINGS
    @given(data=st.data())
    def test_unique_lines_are_monotonic_when_no_reset_intervenes(
        self, data: st.DataObject
    ) -> None:
        usage, price_ids, period_start, cutoff, _ = data.draw(
            _meter_charge_inputs_strategy(AggregationFunction.unique)
        )
        charge = get_meter_charge(
            usage,
            price_ids,
            period_start=period_start,
            last_reset_at=None,
            cutoff=cutoff,
        )

        # Without a reset, each run inherits all earlier unique values, so line units
        # never decrease and the final line equals total unique units.
        for prev, nxt in pairwise(charge.lines):
            assert prev.units <= nxt.units
        assert charge.lines[-1].units == charge.units
