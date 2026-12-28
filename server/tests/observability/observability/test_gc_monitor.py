import gc
import os
from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture
from structlog.testing import capture_logs

from polar.config import settings
from polar.observability import gc_monitor
from polar.observability.gc_monitor import GCMonitor, start_gc_monitor, stop_gc_monitor

WALL_CLOCK_NOW = 1_800_000_000.0


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def collect(
    monitor: GCMonitor, clock: FakeClock, generation: int, duration: float
) -> None:
    monitor.callback("start", {"generation": generation})
    clock.now += duration
    monitor.callback(
        "stop", {"generation": generation, "collected": 7, "uncollectable": 1}
    )


@pytest.fixture
def histogram(mocker: MockerFixture) -> MagicMock:
    return mocker.patch.object(gc_monitor, "GC_COLLECTION_DURATION_SECONDS")


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def monitor(clock: FakeClock) -> GCMonitor:
    return GCMonitor(
        0.1,
        slow_log_interval_seconds=10.0,
        clock=clock,
        wall_clock=lambda: WALL_CLOCK_NOW,
    )


class TestGCMonitor:
    def test_fast_collection(
        self, monitor: GCMonitor, clock: FakeClock, histogram: MagicMock
    ) -> None:
        collect(monitor, clock, 0, 0.002)

        with capture_logs() as logs:
            monitor.flush()

        histogram.labels.assert_called_once_with(generation="0")
        histogram.labels.return_value.observe.assert_called_once_with(
            pytest.approx(0.002)
        )
        assert logs == []

    def test_slow_collection(
        self, monitor: GCMonitor, clock: FakeClock, histogram: MagicMock
    ) -> None:
        collect(monitor, clock, 2, 0.25)

        with capture_logs() as logs:
            monitor.flush()

        histogram.labels.assert_called_once_with(generation="2")
        assert logs == [
            {
                "event": "gc.slow_collection",
                "log_level": "warning",
                "generation": 2,
                "started_at": "2027-01-15T07:59:59.750+00:00",
                "duration_ms": 250.0,
                "collected": 7,
                "uncollectable": 1,
                "pid": os.getpid(),
                "suppressed": 0,
            }
        ]

    def test_slow_collections_rate_capped(
        self, monitor: GCMonitor, clock: FakeClock, histogram: MagicMock
    ) -> None:
        with capture_logs() as logs:
            collect(monitor, clock, 2, 0.2)
            collect(monitor, clock, 2, 0.2)
            collect(monitor, clock, 2, 0.2)
            monitor.flush()
            clock.now += 10.0
            collect(monitor, clock, 2, 0.2)
            monitor.flush()

        assert histogram.labels.return_value.observe.call_count == 4
        assert [log["suppressed"] for log in logs] == [0, 2]

    def test_callback_swallows_errors(
        self, monitor: GCMonitor, histogram: MagicMock
    ) -> None:
        monitor.callback("start", {"generation": 0})
        monitor.callback("stop", {})

        monitor.flush()

        histogram.labels.assert_not_called()


class TestStartStop:
    def test_idempotent(self, mocker: MockerFixture) -> None:
        mocker.patch.object(settings, "GC_MONITOR_ENABLED", True)
        callbacks_before = list(gc.callbacks)

        try:
            assert start_gc_monitor() is True
            assert start_gc_monitor() is True
            assert len(gc.callbacks) == len(callbacks_before) + 1
        finally:
            stop_gc_monitor()
            stop_gc_monitor()

        assert gc.callbacks == callbacks_before

    def test_disabled(self, mocker: MockerFixture) -> None:
        mocker.patch.object(settings, "GC_MONITOR_ENABLED", False)
        callbacks_before = list(gc.callbacks)

        assert start_gc_monitor() is False
        assert gc.callbacks == callbacks_before
