"""Property-based tests (Hypothesis) for Polar's money math.

Each test states a rule that must hold for *every* input, and Hypothesis
searches for a counterexample. Run from `server/`:

    uv run --with hypothesis pytest ../dev/formal-verification/hypothesis -p no:cacheprovider
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from hypothesis import assume, example, given
from hypothesis import strategies as st

from polar.models.discount import DiscountFixed, DiscountPercentage
from polar.subscription.update import calculate_time_proration

EPOCH = datetime(2026, 1, 1, tzinfo=UTC)

amounts = st.integers(min_value=0, max_value=10_000_000)
seconds = st.integers(min_value=0, max_value=400 * 24 * 3600)
basis_points = st.integers(min_value=0, max_value=10_000)


def at(offset: int) -> datetime:
    return EPOCH + timedelta(seconds=offset)


@given(
    start=seconds,
    length=st.integers(min_value=1, max_value=400 * 24 * 3600),
    elapsed=seconds,
)
def test_time_proration_is_a_fraction(start: int, length: int, elapsed: int) -> None:
    assume(elapsed <= length)
    factor = calculate_time_proration(
        at(start), at(start + length), at(start + elapsed)
    )
    assert Decimal(0) <= factor <= Decimal(1)


@pytest.mark.xfail(
    strict=True,
    reason="Finding: the docstring promises a factor between 0 and 1, but "
    "`now` before `period_start` returns 2 and an empty period divides by zero.",
)
@given(start=seconds, end=seconds, now=seconds)
def test_time_proration_without_preconditions(start: int, end: int, now: int) -> None:
    factor = calculate_time_proration(at(start), at(end), at(now))
    assert Decimal(0) <= factor <= Decimal(1)


@given(amount=amounts, bp=basis_points)
def test_percentage_discount_never_exceeds_amount(amount: int, bp: int) -> None:
    discount = DiscountPercentage(basis_points=bp)
    assert 0 <= discount.get_discount_amount(amount, "usd") <= amount


@given(fixed=amounts, lines=st.lists(amounts, max_size=8))
def test_fixed_allocation_sums_to_discount(fixed: int, lines: list[int]) -> None:
    shares = DiscountFixed(amounts={"usd": fixed}).allocate_discount_amounts(
        lines, "usd"
    )
    assert len(shares) == len(lines)
    assert sum(shares) == min(fixed, sum(lines))


@given(fixed=amounts, lines=st.lists(amounts, max_size=8))
@example(fixed=3, lines=[1, 1, 1, 1])
@example(fixed=10, lines=[5, 5, 0])
def test_fixed_allocation_never_exceeds_a_line(fixed: int, lines: list[int]) -> None:
    shares = DiscountFixed(amounts={"usd": fixed}).allocate_discount_amounts(
        lines, "usd"
    )
    assert all(0 <= share <= line for share, line in zip(shares, lines, strict=True))
