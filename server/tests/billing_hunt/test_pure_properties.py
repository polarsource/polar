"""Property-based checks of the pure billing functions.

Each test states a rule that must hold for every input, and Hypothesis looks
for a counter-example. Hypothesis isn't a project dependency yet: install it
in the virtualenv (`uv pip install hypothesis`) to run these.
"""

import calendar
import math
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

pytest.importorskip("hypothesis")

from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

from polar.billing_interval.service import get_period_share
from polar.enums import RecurringInterval
from polar.kit.math import polar_round
from polar.meter.aggregation import AggregationFunction
from polar.models.discount import (
    DiscountDuration,
    DiscountFixed,
    DiscountPercentage,
)
from polar.order.amounts import apply_wallet_balance
from polar.product.tiers import (
    SeatTierType,
    Tier,
    Tiers,
    TierType,
    seat_tiers_to_tiers,
    tiers_to_seat_tiers,
)
from polar.reducer.types import UsageWindow
from polar.subscription.update import calculate_time_proration

SETTINGS = settings(max_examples=2000, deadline=None)

datetimes = st.datetimes(
    min_value=datetime(2000, 1, 1), max_value=datetime(2090, 12, 31)
).map(lambda d: d.replace(tzinfo=UTC))


# ---------------------------------------------------------------- periods


@SETTINGS
@given(
    start=datetimes,
    interval=st.sampled_from([RecurringInterval.month, RecurringInterval.year]),
    count=st.integers(1, 3),
)
@example(
    start=datetime(2024, 1, 31, 12, tzinfo=UTC),
    interval=RecurringInterval.month,
    count=1,
)
@example(
    start=datetime(2024, 2, 29, 12, tzinfo=UTC),
    interval=RecurringInterval.year,
    count=1,
)
def test_periods_keep_their_anchor_day(
    start: datetime, interval: RecurringInterval, count: int
) -> None:
    anchor = start.day
    current = start
    for step in range(1, 40):
        nxt = interval.get_next_period(current, anchor, count)
        assert nxt > current
        assert nxt.time() == start.time()
        months = (
            count * step if interval == RecurringInterval.month else 12 * count * step
        )
        year = start.year + (start.month - 1 + months) // 12
        month = (start.month - 1 + months) % 12 + 1
        expected_day = min(anchor, calendar.monthrange(year, month)[1])
        assert (nxt.year, nxt.month, nxt.day) == (year, month, expected_day), (
            f"step {step}: got {nxt.date()}"
        )
        current = nxt


def _repeating(duration_in_months: int) -> DiscountPercentage:
    return DiscountPercentage(
        basis_points=1000,
        duration=DiscountDuration.repeating,
        duration_in_months=duration_in_months,
    )


@SETTINGS
@given(start=datetimes, months=st.integers(1, 36))
def test_repeating_discount_applies_for_its_number_of_monthly_cycles(
    start: datetime, months: int
) -> None:
    discount = _repeating(months)
    period_start = start
    applied = 0
    for _ in range(months + 3):
        if not discount.is_repetition_expired(start, period_start):
            applied += 1
        period_start = RecurringInterval.month.get_next_period(
            period_start, start.day, 1
        )
    assert applied == months


@SETTINGS
@given(start=datetimes, months=st.integers(1, 36))
def test_repeating_discount_on_a_yearly_plan_covers_its_months(
    start: datetime, months: int
) -> None:
    discount = _repeating(months)
    period_start = start
    applied = 0
    for _ in range(6):
        if not discount.is_repetition_expired(start, period_start):
            applied += 1
        period_start = RecurringInterval.year.get_next_period(
            period_start, start.day, 1
        )
    assert applied == math.ceil(months / 12)


# ---------------------------------------------------------------- tiers


@st.composite
def tier_lists(draw: st.DrawFn) -> Tiers:
    bounds = sorted(draw(st.sets(st.integers(1, 10_000), min_size=0, max_size=5)))
    rates = draw(
        st.lists(
            st.decimals(min_value=0, max_value=10_000, places=4, allow_nan=False),
            min_size=len(bounds) + 1,
            max_size=len(bounds) + 1,
        )
    )
    unbounded = draw(st.booleans())
    tier_bounds: list[int | None] = [*bounds, None] if unbounded else [*bounds]
    if not tier_bounds:
        tier_bounds = [None]
    tiers = [
        Tier(bound=bound, unit_amount=rate)
        for bound, rate in zip(tier_bounds, rates, strict=False)
    ]
    return Tiers(type=draw(st.sampled_from(list(TierType))), tiers=tiers)


def _covered(tiers: Tiers, quantity: Decimal) -> bool:
    last = tiers.tiers[-1].bound
    return last is None or quantity <= last


@SETTINGS
@given(
    tiers=tier_lists(),
    q1=st.decimals(min_value=0, max_value=20_000, places=3),
    q2=st.decimals(min_value=0, max_value=20_000, places=3),
)
def test_graduated_amount_never_decreases_with_usage(
    tiers: Tiers, q1: Decimal, q2: Decimal
) -> None:
    assume(tiers.type == TierType.graduated)
    low, high = sorted((q1, q2))
    assume(_covered(tiers, high))
    assert tiers.calculate(low) <= tiers.calculate(high)


@SETTINGS
@given(
    tiers=tier_lists(), quantity=st.decimals(min_value=0, max_value=20_000, places=3)
)
def test_graduated_amount_is_the_sum_of_each_tier_slice(
    tiers: Tiers, quantity: Decimal
) -> None:
    assume(tiers.type == TierType.graduated)
    assume(_covered(tiers, quantity))
    expected = Decimal(0)
    lower = Decimal(0)
    for tier in tiers.tiers:
        upper = Decimal(tier.bound) if tier.bound is not None else quantity
        expected += max(Decimal(0), min(quantity, upper) - lower) * tier.unit_amount
        lower = upper
    assert tiers.calculate(quantity) == expected


@SETTINGS
@given(
    tiers=tier_lists(), quantity=st.decimals(min_value=0, max_value=20_000, places=3)
)
def test_volume_amount_uses_the_rate_of_the_tier_holding_the_quantity(
    tiers: Tiers, quantity: Decimal
) -> None:
    assume(tiers.type == TierType.volume)
    assume(_covered(tiers, quantity))
    assume(quantity > 0)
    tier = next(t for t in tiers.tiers if t.bound is None or quantity <= t.bound)
    assert tiers.calculate(quantity) == tier.unit_amount * quantity


@st.composite
def seat_tier_payloads(draw: st.DrawFn) -> dict:  # type: ignore[type-arg]
    first = draw(st.integers(1, 5))
    count = draw(st.integers(1, 4))
    tiers = []
    start = first
    for index in range(count):
        last_tier = index == count - 1
        if last_tier and draw(st.booleans()):
            end = None
        else:
            end = start + draw(st.integers(0, 20))
        tiers.append(
            {
                "min_seats": start,
                "max_seats": end,
                "price_per_seat": draw(st.integers(0, 50_000)),
            }
        )
        if end is None:
            break
        start = end + 1
    return {
        "seat_tier_type": draw(st.sampled_from(list(SeatTierType))),
        "tiers": tiers,
    }


@SETTINGS
@given(payload=seat_tier_payloads())
def test_seat_tiers_survive_a_round_trip(payload: dict) -> None:  # type: ignore[type-arg]
    tiers = seat_tiers_to_tiers(payload)  # type: ignore[arg-type]
    first_min = payload["tiers"][0]["min_seats"]
    last_max = payload["tiers"][-1]["max_seats"]
    back = tiers_to_seat_tiers(tiers, first_min, last_max)
    assert back["seat_tier_type"] == payload["seat_tier_type"]
    assert back["tiers"] == payload["tiers"]


@SETTINGS
@given(payload=seat_tier_payloads(), seats=st.integers(1, 200))
def test_seat_price_matches_the_tier_table(payload: dict, seats: int) -> None:  # type: ignore[type-arg]
    tiers = seat_tiers_to_tiers(payload)  # type: ignore[arg-type]
    table = payload["tiers"]
    assume(seats >= table[0]["min_seats"])
    assume(table[-1]["max_seats"] is None or seats <= table[-1]["max_seats"])
    if payload["seat_tier_type"] == SeatTierType.volume:
        tier = next(
            t for t in table if t["max_seats"] is None or seats <= t["max_seats"]
        )
        expected = tier["price_per_seat"] * seats
    else:
        # Graduated: every seat from 1 is priced in the tier that holds it.
        # Seats below the first tier's min_seats fall in the first tier.
        expected = 0
        for seat in range(1, seats + 1):
            tier = next(
                t for t in table if t["max_seats"] is None or seat <= t["max_seats"]
            )
            expected += tier["price_per_seat"]
    assert tiers.calculate(seats) == expected


# ---------------------------------------------------------------- discounts

amount_lists = st.lists(st.integers(0, 1_000_000), min_size=1, max_size=6)


@SETTINGS
@given(amounts=amount_lists, fixed=st.integers(0, 2_000_000))
def test_fixed_discount_allocation_sums_to_the_discount(
    amounts: list[int], fixed: int
) -> None:
    discount = DiscountFixed(amounts={"usd": fixed}, duration=DiscountDuration.once)
    allocations = discount.allocate_discount_amounts(amounts, "usd")
    assert sum(allocations) == discount.get_discount_amount(sum(amounts), "usd")
    for allocation, amount in zip(allocations, amounts, strict=True):
        assert 0 <= allocation <= amount


@SETTINGS
@given(amounts=amount_lists, basis_points=st.integers(0, 10_000))
def test_percentage_discount_never_exceeds_the_amount(
    amounts: list[int], basis_points: int
) -> None:
    discount = DiscountPercentage(
        basis_points=basis_points, duration=DiscountDuration.once
    )
    allocations = discount.allocate_discount_amounts(amounts, "usd")
    for allocation, amount in zip(allocations, amounts, strict=True):
        assert 0 <= allocation <= amount
    total = discount.get_discount_amount(sum(amounts), "usd")
    assert abs(sum(allocations) - total) <= len(amounts) - 1


# ---------------------------------------------------------------- rounding


@SETTINGS
@given(st.decimals(min_value=-(10**12), max_value=10**12, places=6))
def test_polar_round_rounds_half_away_from_zero(value: Decimal) -> None:
    from decimal import ROUND_HALF_UP

    assert polar_round(value) == int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


# ---------------------------------------------------------------- wallet


@SETTINGS
@given(total=st.integers(-(10**9), 10**9), balance=st.integers(-(10**9), 10**9))
def test_wallet_balance_never_flips_the_sign_of_the_order(
    total: int, balance: int
) -> None:
    applied = apply_wallet_balance(total, balance)
    remaining = total + applied
    if total >= 0:
        # Credit is consumed up to the charge; a debt is collected on top of it.
        assert remaining >= 0
        if balance >= 0:
            assert remaining == total - min(total, balance)
        else:
            assert remaining == total - balance
    else:
        # A credit order only pays back an existing debt, never turns into a charge.
        assert total <= remaining <= 0


# ---------------------------------------------------------------- proration


@SETTINGS
@given(
    start=datetimes,
    length=st.timedeltas(min_value=timedelta(hours=1), max_value=timedelta(days=800)),
    elapsed=st.floats(min_value=0, max_value=1),
)
def test_time_proration_is_a_share_of_the_period(
    start: datetime, length: timedelta, elapsed: float
) -> None:
    share = calculate_time_proration(start, start + length, start + length * elapsed)
    assert Decimal(0) <= share <= Decimal(1), share


@st.composite
def usage_windows(draw: st.DrawFn) -> tuple[datetime, datetime, list[UsageWindow]]:
    period_start = draw(datetimes)
    cutoff = period_start + draw(
        st.timedeltas(min_value=timedelta(hours=1), max_value=timedelta(days=60))
    )
    windows = []
    for _ in range(draw(st.integers(1, 4))):
        start = period_start + draw(
            st.timedeltas(
                min_value=timedelta(days=-30), max_value=cutoff - period_start
            )
        )
        end = start + draw(
            st.timedeltas(min_value=timedelta(minutes=1), max_value=timedelta(days=60))
        )
        windows.append(
            UsageWindow(
                interval_id=uuid.uuid4(),
                source_subscription_id=uuid.uuid4(),
                meter_id=uuid.uuid4(),
                start=start,
                end=end,
            )
        )
    return period_start, cutoff, windows


@SETTINGS
@given(
    data=usage_windows(),
    function=st.sampled_from(
        [AggregationFunction.max, AggregationFunction.min, AggregationFunction.avg]
    ),
)
def test_period_share_is_between_zero_and_one(
    data: tuple[datetime, datetime, list[UsageWindow]], function: AggregationFunction
) -> None:
    period_start, cutoff, windows = data
    share = get_period_share(
        function, windows, period_start=period_start, cutoff=cutoff
    )
    assert Decimal(0) <= share <= Decimal(1), share
