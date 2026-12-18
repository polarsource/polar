import pytest

from polar.models.dispute import DisputeStatus


@pytest.mark.parametrize(
    ("stripe_status", "expected"),
    [
        ("warning_needs_response", DisputeStatus.needs_response),
        ("warning_under_review", DisputeStatus.under_review),
        ("warning_closed", DisputeStatus.prevented),
        ("needs_response", DisputeStatus.needs_response),
        ("under_review", DisputeStatus.under_review),
        ("appeal_needs_response", DisputeStatus.needs_response),
        ("appeal_under_review", DisputeStatus.under_review),
        ("won", DisputeStatus.won),
        ("lost", DisputeStatus.lost),
        ("prevented", DisputeStatus.prevented),
    ],
)
def test_dispute_status_from_stripe(
    stripe_status: str, expected: DisputeStatus
) -> None:
    assert DisputeStatus.from_stripe(stripe_status) == expected


def test_dispute_status_from_stripe_unknown() -> None:
    with pytest.raises(ValueError, match="Unknown Stripe dispute status"):
        DisputeStatus.from_stripe("unknown_status")
