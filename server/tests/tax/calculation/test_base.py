import pytest

from polar.tax.calculation.base import (
    TaxabilityReason,
    TaxBreakdownItem,
    allocate_tax_amounts,
    round_tax_breakdown,
)


@pytest.mark.parametrize(
    ("amounts", "total", "expected"),
    [
        pytest.param([18_00], 18_00, [18_00], id="whole-units"),
        pytest.param([112.5], 113, [113], id="half-rounded-up-by-processor"),
        pytest.param([112.5], 112, [112], id="half-rounded-down-by-processor"),
        pytest.param([33.4, 33.3, 33.3], 100, [34, 33, 33], id="largest-remainder"),
        pytest.param(
            [-100.4, -100.3, -99.3], -300, [-101, -100, -99], id="negative-credit"
        ),
        pytest.param([50.0, 0.0], 100, [50, 0], id="mismatch-falls-back-to-rounding"),
        pytest.param([], 0, [], id="empty"),
    ],
)
def test_allocate_tax_amounts(
    amounts: list[float], total: int, expected: list[int]
) -> None:
    assert allocate_tax_amounts(amounts, total) == expected


def _item(amount: float, taxability_reason: TaxabilityReason) -> TaxBreakdownItem:
    return {
        "rate_type": "percentage",
        "rate": 0.2,
        "display_name": "VAT",
        "country": "FR",
        "state": None,
        "subdivision": None,
        "amount": amount,
        "taxability_reason": taxability_reason,
    }


def test_round_tax_breakdown_only_rounds_standard_rated() -> None:
    breakdown = [
        _item(0, TaxabilityReason.reverse_charge),
        _item(56.25, TaxabilityReason.standard_rated),
        _item(56.25, TaxabilityReason.standard_rated),
    ]

    rounded = round_tax_breakdown(breakdown, 113)

    assert [item["amount"] for item in rounded] == [0, 57, 56]
    assert [item["taxability_reason"] for item in rounded] == [
        item["taxability_reason"] for item in breakdown
    ]
    assert breakdown[1]["amount"] == 56.25
