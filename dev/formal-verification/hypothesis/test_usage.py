"""Usage-based billing: tiers, credits, caps, multi-price periods, credit proration.

Properties run against the real Python code. Differential tests compare it with the
Lean model in `../lean/PolarSpec/Tiers.lean`, whose theorems are proved for every input.
"""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from conftest import Oracle
from hypothesis import example, given
from hypothesis import strategies as st

from polar.benefit.strategies.meter_credit.service import _prorate
from polar.billing_entry.service import billing_entry as billing_entry_service
from polar.billing_interval.types import MeterCharge, MeterChargeLine
from polar.models.product_price import ProductPriceMeteredTiers, ProductPriceMeteredUnit
from polar.product.tiers import Tier, Tiers, TierType
from polar.subscription.update import calculate_time_proration

SCALE = 10**12
EPOCH = datetime(2026, 1, 1, tzinfo=UTC)

rates = st.decimals(
    min_value=0, max_value=1000, places=12, allow_nan=False, allow_infinity=False
)
usage = st.decimals(
    min_value=0, max_value=20_000, places=6, allow_nan=False, allow_infinity=False
)
whole_usage = st.integers(min_value=0, max_value=20_000)
caps = st.none() | st.integers(min_value=0, max_value=10_000_000)


@st.composite
def tier_lists(
    draw: st.DrawFn, decreasing: bool = False, rate: st.SearchStrategy[Decimal] = rates
) -> list[Tier]:
    """Sorted bounds and an unbounded last tier, as the API requires for metered
    prices. `decreasing` gives the usual volume discount: each tier is cheaper."""
    bounds = [*sorted(draw(st.sets(st.integers(1, 10_000), max_size=4))), None]
    amounts = [draw(rate) for _ in bounds]
    if decreasing:
        amounts.sort(reverse=True)
    return [
        Tier(bound=bound, unit_amount=amount)
        for bound, amount in zip(bounds, amounts, strict=True)
    ]


cent_rates = st.decimals(min_value=0, max_value=1000, places=2)
discount_tiers = tier_lists(decreasing=True, rate=cent_rates)


def tiers_of(kind: TierType, tiers: list[Tier]) -> Tiers:
    return Tiers(type=kind, tiers=tiers)


def metered_tiers(
    kind: TierType, tiers: list[Tier], cap: int | None
) -> ProductPriceMeteredTiers:
    return ProductPriceMeteredTiers(
        tiers=tiers_of(kind, tiers), cap_amount=cap, price_currency="usd"
    )


def tier_words(tiers: list[Tier]) -> list[str | int]:
    words: list[str | int] = []
    for tier in tiers:
        words += [
            "inf" if tier.bound is None else tier.bound,
            int(tier.unit_amount * SCALE),
        ]
    return words


# ---------------------------------------------------------------- tiers


@given(tiers=tier_lists(), q1=usage, q2=usage)
def test_graduated_more_usage_never_costs_less(
    tiers: list[Tier], q1: Decimal, q2: Decimal
) -> None:
    low, high = sorted((q1, q2))
    prices = tiers_of(TierType.graduated, tiers)
    assert prices.calculate(low) <= prices.calculate(high)


@pytest.mark.xfail(
    strict=True,
    reason="By design: volume pricing charges every unit at "
    "the rate of the tier the total lands in, so crossing a bound lowers the bill.",
)
@given(tiers=discount_tiers, q1=usage, q2=usage)
def test_volume_more_usage_never_costs_less(
    tiers: list[Tier], q1: Decimal, q2: Decimal
) -> None:
    low, high = sorted((q1, q2))
    prices = tiers_of(TierType.volume, tiers)
    assert prices.calculate(low) <= prices.calculate(high)


@given(kind=st.sampled_from(TierType), tiers=tier_lists(), q=whole_usage)
def test_tiers_match_lean(
    oracle: Oracle, kind: TierType, tiers: list[Tier], q: int
) -> None:
    python = tiers_of(kind, tiers).calculate(q) * SCALE
    assert python == python.to_integral_value()
    assert [int(python)] == oracle.ask("tiers", kind.value, q, *tier_words(tiers))


# ------------------------------------------------- metered price: credits and cap


@given(
    kind=st.sampled_from(TierType),
    tiers=tier_lists(),
    cap=caps,
    units=usage,
    credits=usage,
)
def test_metered_charge_is_capped(
    kind: TierType, tiers: list[Tier], cap: int | None, units: Decimal, credits: Decimal
) -> None:
    amount, _ = metered_tiers(kind, tiers, cap).get_amount_and_label(
        float(units), credits
    )
    assert amount >= 0
    assert cap is None or amount <= cap


@given(tiers=tier_lists(), cap=caps, units=usage, c1=usage, c2=usage)
def test_graduated_credits_never_raise_the_charge(
    tiers: list[Tier], cap: int | None, units: Decimal, c1: Decimal, c2: Decimal
) -> None:
    fewer, more = sorted((c1, c2))
    price = metered_tiers(TierType.graduated, tiers, cap)
    assert (
        price.get_amount_and_label(float(units), more)[0]
        <= price.get_amount_and_label(float(units), fewer)[0]
    )


@given(rate=rates, cap=caps, units=usage, c1=usage, c2=usage)
def test_unit_price_credits_never_raise_the_charge(
    rate: Decimal, cap: int | None, units: Decimal, c1: Decimal, c2: Decimal
) -> None:
    fewer, more = sorted((c1, c2))
    price = ProductPriceMeteredUnit(
        unit_amount=rate, cap_amount=cap, price_currency="usd"
    )
    assert (
        price.get_amount_and_label(float(units), more)[0]
        <= price.get_amount_and_label(float(units), fewer)[0]
    )


@pytest.mark.xfail(
    strict=True,
    reason="Finding: on a metered *volume* price, a credit can "
    "raise the charge, e.g. tiers ≤10 @ $1 / then $0.50: 11 units cost $5.50, "
    "but 11 units with 1 credited unit are billed as 10 units = $10.",
)
@given(tiers=discount_tiers, cap=caps, units=usage, c1=usage, c2=usage)
# The counterexample of the Lean theorem `volume_credit_can_raise_charge`: random search
# rarely lands on it, the proof attempt points straight at it.
@example(
    tiers=[
        Tier(bound=10, unit_amount=Decimal(100)),
        Tier(bound=None, unit_amount=Decimal(50)),
    ],
    cap=None,
    units=Decimal(11),
    c1=Decimal(0),
    c2=Decimal(1),
)
def test_volume_credits_never_raise_the_charge(
    tiers: list[Tier], cap: int | None, units: Decimal, c1: Decimal, c2: Decimal
) -> None:
    fewer, more = sorted((c1, c2))
    price = metered_tiers(TierType.volume, tiers, cap)
    assert (
        price.get_amount_and_label(float(units), more)[0]
        <= price.get_amount_and_label(float(units), fewer)[0]
    )


@given(
    kind=st.sampled_from(TierType),
    tiers=tier_lists(),
    cap=caps,
    units=whole_usage,
    credits=whole_usage,
)
def test_metered_charge_matches_lean(
    oracle: Oracle,
    kind: TierType,
    tiers: list[Tier],
    cap: int | None,
    units: int,
    credits: int,
) -> None:
    python, _ = metered_tiers(kind, tiers, cap).get_amount_and_label(
        float(units), credits
    )
    lean = oracle.ask(
        "metered",
        kind.value,
        "none" if cap is None else cap,
        units,
        credits,
        *tier_words(tiers),
    )
    assert [python] == lean


# ------------------------------------------- usage split across prices in a period


def price_charge(
    lines: list[tuple[Decimal, Decimal]], credited: Decimal, summable: bool = True
) -> list[int]:
    """Run the real `_price_reducer_charge` on unit-priced lines (units, unit rate)."""
    prices: dict[uuid.UUID, Any] = {}
    charge_lines = []
    for units, rate in lines:
        price = ProductPriceMeteredUnit(
            unit_amount=rate, cap_amount=None, price_currency="usd"
        )
        price_id = uuid.uuid4()
        prices[price_id] = SimpleNamespace(
            get_amount_and_label=price.get_amount_and_label,
            meter=SimpleNamespace(
                name="meter", aggregation=SimpleNamespace(is_summable=lambda: summable)
            ),
        )
        charge_lines.append(
            MeterChargeLine(
                product_price_id=price_id, units=units, period_share=Decimal(1)
            )
        )

    async def get_by_id(price_id: uuid.UUID, **_: Any) -> Any:
        return prices[price_id]

    repository = SimpleNamespace(get_by_id=get_by_id)
    charge = MeterCharge(
        units=sum((u for u, _ in lines), Decimal(0)),
        lines=tuple(charge_lines),
        credited_units=credited,
    )
    with patch(
        "polar.billing_entry.service.ProductPriceRepository.from_session",
        return_value=repository,
    ):
        priced = asyncio.run(billing_entry_service._price_reducer_charge(None, charge))  # type: ignore[arg-type]
    return [amount for _, amount, _ in priced]


line_usage = st.decimals(min_value=Decimal("0.000001"), max_value=100_000, places=6)


@given(parts=st.lists(line_usage, min_size=1, max_size=4), rate=rates, credited=usage)
def test_price_version_change_at_same_rate_costs_the_same(
    parts: list[Decimal], rate: Decimal, credited: Decimal
) -> None:
    """A mid-period switch to a new price version with the same rate splits the usage
    into lines. The customer pays what one line would cost, give or take rounding."""
    split = sum(price_charge([(units, rate) for units in parts], credited))
    whole = sum(price_charge([(sum(parts, Decimal(0)), rate)], credited))
    assert abs(split - whole) <= len(parts) - 1


@given(
    lines=st.lists(st.tuples(line_usage, rates), min_size=1, max_size=4),
    c1=usage,
    c2=usage,
)
def test_credits_never_raise_a_multi_price_charge(
    lines: list[tuple[Decimal, Decimal]], c1: Decimal, c2: Decimal
) -> None:
    fewer, more = sorted((c1, c2))
    assert sum(price_charge(lines, more)) <= sum(price_charge(lines, fewer))


# ------------------------------------------------- meter credits on a plan change


@given(
    units=st.integers(0, 10_000_000), total=st.integers(1, 400 * 86_400), data=st.data()
)
def test_prorated_credits_never_exceed_the_grant(
    units: int, total: int, data: st.DataObject
) -> None:
    remaining = data.draw(st.integers(0, total))
    factor = calculate_time_proration(
        EPOCH,
        EPOCH + timedelta(seconds=total),
        EPOCH + timedelta(seconds=total - remaining),
    )
    assert 0 <= _prorate(units, factor) <= units


@given(
    units=st.integers(0, 10_000_000), total=st.integers(1, 400 * 86_400), data=st.data()
)
def test_prorated_credits_within_one_unit_of_lean(
    oracle: Oracle, units: int, total: int, data: st.DataObject
) -> None:
    remaining = data.draw(st.integers(0, total))
    factor = calculate_time_proration(
        EPOCH,
        EPOCH + timedelta(seconds=total),
        EPOCH + timedelta(seconds=total - remaining),
    )
    assert (
        abs(_prorate(units, factor) - oracle.ask("credits", units, remaining, total)[0])
        <= 1
    )
