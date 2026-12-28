from datetime import UTC, datetime, timedelta

import pytest

from polar.backoffice.notes.views import time_ago

NOW = datetime(2026, 12, 14, 13, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("age", "expected"),
    [
        (timedelta(seconds=30), "just now"),
        (timedelta(minutes=5), "5m ago"),
        (timedelta(hours=3), "3h ago"),
        (timedelta(days=2), "2d ago"),
        (timedelta(days=45), "Oct 30, 2026"),
    ],
)
def test_time_ago(age: timedelta, expected: str) -> None:
    assert time_ago(NOW - age, NOW) == expected
