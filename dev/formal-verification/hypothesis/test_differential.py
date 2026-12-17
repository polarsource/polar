"""Differential tests: Polar's Python against the Lean model in `../lean`.

The Lean model carries machine-checked proofs (see `PolarSpec/*.lean`). These
tests check that the real code computes the same thing as the proven model, so
the proofs say something about the code that runs in production.

Build the oracle first: `cd dev/formal-verification/lean && lake build`.
"""

import subprocess
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from polar.models.discount import DiscountFixed, DiscountPercentage
from polar.subscription.update import calculate_time_proration

ORACLE = Path(__file__).parent.parent / "lean" / ".lake" / "build" / "bin" / "oracle"
EPOCH = datetime(2026, 1, 1, tzinfo=UTC)

amounts = st.integers(min_value=0, max_value=10_000_000)


class Oracle:
    def __init__(self) -> None:
        self.process = subprocess.Popen(
            [str(ORACLE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )

    def ask(self, *words: int | str) -> list[int]:
        assert self.process.stdin
        assert self.process.stdout
        self.process.stdin.write(" ".join(map(str, words)) + "\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline().strip()
        return [int(word) for word in line.split()]


@pytest.fixture(scope="module")
def oracle() -> Iterator[Oracle]:
    if not ORACLE.exists():
        pytest.skip(
            "Lean oracle not built: run `lake build` in dev/formal-verification/lean"
        )
    instance = Oracle()
    yield instance
    instance.process.kill()


@given(amount=amounts, bp=st.integers(min_value=0, max_value=10_000))
def test_percentage_discount_matches_lean(oracle: Oracle, amount: int, bp: int) -> None:
    python = DiscountPercentage(basis_points=bp).get_discount_amount(amount, "usd")
    assert [python] == oracle.ask("pct", amount, bp)


@given(fixed=amounts, lines=st.lists(amounts, min_size=1, max_size=8))
@example(fixed=3, lines=[1, 1, 1, 1])
@example(fixed=7, lines=[3, 3, 3])
def test_fixed_allocation_matches_lean(
    oracle: Oracle, fixed: int, lines: list[int]
) -> None:
    python = DiscountFixed(amounts={"usd": fixed}).allocate_discount_amounts(
        lines, "usd"
    )
    assert python == oracle.ask("alloc", fixed, *lines)


def python_proration(net: int, remaining: int, total: int) -> int:
    """The amount expression of `_generate_product_*_proration_billing_entries`."""
    factor = calculate_time_proration(
        EPOCH,
        EPOCH + timedelta(seconds=total),
        EPOCH + timedelta(seconds=total - remaining),
    )
    return round(net * factor)


proration_inputs = st.integers(min_value=1, max_value=400 * 24 * 3600).flatmap(
    lambda total: st.tuples(
        amounts, st.integers(min_value=0, max_value=total), st.just(total)
    )
)


@given(proration_inputs)
def test_proration_within_one_cent_of_lean(
    oracle: Oracle, inputs: tuple[int, int, int]
) -> None:
    net, remaining, total = inputs
    assert (
        abs(python_proration(net, remaining, total) - oracle.ask("prorate", *inputs)[0])
        <= 1
    )


# Exact ties (x.5) are where two roundings can disagree. Random inputs almost
# never hit one, so build them: net * 1 / (2p) = k / 2 with an odd k and a p
# whose 1/(2p) has no finite decimal expansion (p not of the form 2^a 5^b).
exact_ties = st.tuples(
    st.integers(min_value=1, max_value=1000).filter(lambda p: p % 3 == 0 or p % 7 == 0),
    st.integers(min_value=0, max_value=1000).map(lambda j: 2 * j + 1),
).map(lambda pk: (pk[0] * pk[1], 1, 2 * pk[0]))


@pytest.mark.xfail(
    strict=True,
    reason="Finding: remaining/total is rounded to 28 digits before the final round(), "
    "so exact ties round either way: (3, 1, 6) = 0.5 gives 1 instead of 0, and "
    "(12180, 1, 280) = 43.5 gives 43 instead of 44. Off by at most one cent.",
)
@given(exact_ties)
def test_proration_ties_match_lean_exactly(
    oracle: Oracle, inputs: tuple[int, int, int]
) -> None:
    net, remaining, total = inputs
    assert [python_proration(net, remaining, total)] == oracle.ask("prorate", *inputs)
