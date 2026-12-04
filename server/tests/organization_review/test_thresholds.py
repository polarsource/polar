import pytest

from polar.organization_review.schemas import PaymentMetrics
from polar.organization_review.thresholds import (
    REFUND_RATE,
    auth_rate_flag,
)


class TestAuthRateFlag:
    @pytest.mark.parametrize(
        ("metrics", "flagged"),
        [
            pytest.param(
                PaymentMetrics(first_attempts=100, first_attempt_radar_blocks=8),
                True,
                id="radar_at_8_percent",
            ),
            pytest.param(
                PaymentMetrics(first_attempts=100, first_attempt_radar_blocks=7),
                False,
                id="radar_below_8_percent",
            ),
            pytest.param(
                PaymentMetrics(first_attempts=9, first_attempt_radar_blocks=9),
                False,
                id="radar_under_10_attempts",
            ),
            pytest.param(
                PaymentMetrics(first_attempts=20, first_attempt_3ds_failures=10),
                True,
                id="3ds_at_50_percent",
            ),
            pytest.param(
                PaymentMetrics(first_attempts=20, first_attempt_3ds_failures=9),
                False,
                id="3ds_below_50_percent",
            ),
            pytest.param(
                PaymentMetrics(total_payments=50, succeeded_payments=10),
                True,
                id="overall_below_25_percent",
            ),
            pytest.param(
                PaymentMetrics(total_payments=40, succeeded_payments=10),
                False,
                id="overall_at_25_percent",
            ),
            pytest.param(
                PaymentMetrics(total_payments=100, succeeded_payments=9),
                False,
                id="overall_under_10_succeeded",
            ),
        ],
    )
    def test_flag(self, metrics: PaymentMetrics, flagged: bool) -> None:
        assert (auth_rate_flag(metrics) is not None) is flagged


class TestPromptDescription:
    def test_includes_warn_and_crit(self) -> None:
        assert REFUND_RATE.prompt_description() == (
            "Refund Rate: > 10% warning, > 15% critical"
        )
