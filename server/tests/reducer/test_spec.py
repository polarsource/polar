from decimal import Decimal

import pytest

from polar.meter.aggregation import AggregationFunction
from polar.models import Customer
from polar.models.reducer import ReducerKind
from polar.reducer.spec import (
    REDUCER_SPECS,
    RollupMode,
    get_kinds_by_rollup,
    get_reducer_spec,
)
from polar.reducer.types import CreditBalance, UsageSummary


class TestReducerSpec:
    def test_every_reducer_kind_has_a_spec(self) -> None:
        assert set(REDUCER_SPECS) == set(ReducerKind)
        for kind, spec in REDUCER_SPECS.items():
            assert spec.kind == kind

    def test_kind_lookups_by_rollup(self) -> None:
        assert get_kinds_by_rollup(RollupMode.buffered) == (ReducerKind.usage,)
        assert get_kinds_by_rollup(RollupMode.direct) == (ReducerKind.credit,)

    def test_identities_respect_identity_mode(
        self, customer: Customer, customer_external_id: Customer
    ) -> None:
        usage = get_reducer_spec(ReducerKind.usage)
        credit = get_reducer_spec(ReducerKind.credit)

        assert usage.get_identities(customer) == [(customer.id, None)]
        assert credit.get_identities(customer) == [(customer.id, None)]

        assert usage.get_identities(customer_external_id) == [
            (customer_external_id.id, None),
            (None, customer_external_id.external_id),
            (customer_external_id.id, customer_external_id.external_id),
        ]
        assert credit.get_identities(customer_external_id) == [
            (customer_external_id.id, None)
        ]

    def test_finalize_for_billing_clamps_only_when_configured(self) -> None:
        summary = UsageSummary(
            count=1, total=Decimal(-25), minimum=Decimal(-25), maximum=Decimal(-25)
        )
        assert get_reducer_spec(ReducerKind.usage).finalize_for_billing(
            summary, AggregationFunction.sum
        ) == Decimal(-25)
        assert get_reducer_spec(ReducerKind.credit).finalize_for_billing(
            summary, AggregationFunction.sum
        ) == Decimal(0)


class TestCreditBalance:
    @pytest.mark.parametrize(
        ("non_rollover", "rollover", "overdraft", "consumed", "expected_unused"),
        [
            (
                Decimal(100),
                Decimal(50),
                Decimal(0),
                Decimal(0),
                (Decimal(50), Decimal(100)),
            ),
            (
                Decimal(100),
                Decimal(50),
                Decimal(0),
                Decimal(-20),
                (Decimal(50), Decimal(100)),
            ),
            (
                Decimal(100),
                Decimal(50),
                Decimal(0),
                Decimal(60),
                (Decimal(50), Decimal(40)),
            ),
            (
                Decimal(100),
                Decimal(50),
                Decimal(0),
                Decimal(120),
                (Decimal(30), Decimal(0)),
            ),
            (
                Decimal(100),
                Decimal(50),
                Decimal(0),
                Decimal(200),
                (Decimal(0), Decimal(0)),
            ),
            (
                Decimal(0),
                Decimal(50),
                Decimal(0),
                Decimal(20),
                (Decimal(30), Decimal(0)),
            ),
            (
                Decimal(-10),
                Decimal(50),
                Decimal(0),
                Decimal(10),
                (Decimal(30), Decimal(0)),
            ),
            (
                Decimal(-50),
                Decimal(-10),
                Decimal(0),
                Decimal(0),
                (Decimal(0), Decimal(0)),
            ),
            (
                Decimal(0),
                Decimal(100),
                Decimal(-30),
                Decimal(0),
                (Decimal(70), Decimal(0)),
            ),
            (
                Decimal(2000),
                Decimal(0),
                Decimal("-123.5"),
                Decimal(0),
                (Decimal(0), Decimal("1876.5")),
            ),
            (
                Decimal(0),
                Decimal(10),
                Decimal(-30),
                Decimal(0),
                (Decimal(0), Decimal(0)),
            ),
        ],
    )
    def test_unused_after_draws_non_rollover_first(
        self,
        non_rollover: Decimal,
        rollover: Decimal,
        overdraft: Decimal,
        consumed: Decimal,
        expected_unused: tuple[Decimal, Decimal],
    ) -> None:
        balance = CreditBalance(
            non_rollover=non_rollover, rollover=rollover, overdraft=overdraft
        )
        assert balance.unused_after(consumed) == expected_unused

    @pytest.mark.parametrize(
        ("non_rollover", "rollover", "overdraft", "consumed", "expected_overdraft"),
        [
            (Decimal(100), Decimal(0), Decimal(0), Decimal("123.5"), Decimal("23.5")),
            (Decimal(100), Decimal(0), Decimal(0), Decimal(50), Decimal(0)),
            (Decimal(0), Decimal(0), Decimal("-123.5"), Decimal(0), Decimal("123.5")),
            (Decimal(0), Decimal(0), Decimal("-123.5"), Decimal(10), Decimal("133.5")),
            (Decimal(0), Decimal(10), Decimal(-30), Decimal(0), Decimal(20)),
            (Decimal(0), Decimal(100), Decimal(-30), Decimal(80), Decimal(10)),
        ],
    )
    def test_overdraft_after(
        self,
        non_rollover: Decimal,
        rollover: Decimal,
        overdraft: Decimal,
        consumed: Decimal,
        expected_overdraft: Decimal,
    ) -> None:
        balance = CreditBalance(
            non_rollover=non_rollover, rollover=rollover, overdraft=overdraft
        )
        assert balance.overdraft_after(consumed) == expected_overdraft

    @pytest.mark.parametrize(
        (
            "non_rollover",
            "rollover",
            "overdraft",
            "expected_total",
            "expected_non_rollover",
            "expected_rollover",
        ),
        [
            (
                Decimal(40),
                Decimal(60),
                Decimal(0),
                Decimal(100),
                Decimal(40),
                Decimal(60),
            ),
            (
                Decimal(-20),
                Decimal(50),
                Decimal(0),
                Decimal(30),
                Decimal(0),
                Decimal(30),
            ),
            (
                Decimal(-20),
                Decimal(5),
                Decimal(0),
                Decimal(0),
                Decimal(0),
                Decimal(0),
            ),
            (
                Decimal(0),
                Decimal(0),
                Decimal("-123.5"),
                Decimal("-123.5"),
                Decimal(0),
                Decimal(0),
            ),
            (
                Decimal(2000),
                Decimal(0),
                Decimal("-123.5"),
                Decimal("1876.5"),
                Decimal(2000),
                Decimal(0),
            ),
            (
                Decimal(0),
                Decimal(100),
                Decimal(-30),
                Decimal(70),
                Decimal(0),
                Decimal(100),
            ),
        ],
    )
    def test_total_and_available_for_debit(
        self,
        non_rollover: Decimal,
        rollover: Decimal,
        overdraft: Decimal,
        expected_total: Decimal,
        expected_non_rollover: Decimal,
        expected_rollover: Decimal,
    ) -> None:
        balance = CreditBalance(
            non_rollover=non_rollover, rollover=rollover, overdraft=overdraft
        )
        assert balance.total == expected_total
        assert balance.available_for_debit(rollover=False) == expected_non_rollover
        assert balance.available_for_debit(rollover=True) == expected_rollover
