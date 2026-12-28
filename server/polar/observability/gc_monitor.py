"""
Measure cyclic garbage collector pauses in the API process.

The `gc.callbacks` hook can run on any allocation, including while another
piece of code in the same thread holds the prometheus_client or exporter
locks, which aren't reentrant. The callback therefore only reads a timer and
appends to a deque; a background thread records the histogram and logs slow
collections.
"""

import collections
import contextlib
import gc
import os
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, NamedTuple

import structlog

from polar.config import settings

# Setup multiprocess prometheus directory before importing prometheus_client
# This enables metrics to be shared across API server processes
prometheus_dir = settings.WORKER_PROMETHEUS_DIR
prometheus_dir.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("PROMETHEUS_MULTIPROC_DIR", str(prometheus_dir))

from prometheus_client import Histogram

log = structlog.get_logger()

GC_COLLECTION_DURATION_SECONDS = Histogram(
    "polar_gc_collection_duration_seconds",
    "Duration of cyclic garbage collector collections in seconds",
    ["generation"],
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

FLUSH_INTERVAL_SECONDS = 5.0
SLOW_LOG_INTERVAL_SECONDS = 10.0
MAX_PENDING_COLLECTIONS = 10_000


class Collection(NamedTuple):
    generation: int
    duration: float
    collected: int
    uncollectable: int
    ended_at: float


class GCMonitor:
    def __init__(
        self,
        slow_threshold_seconds: float,
        *,
        slow_log_interval_seconds: float = SLOW_LOG_INTERVAL_SECONDS,
        clock: Callable[[], float] = time.perf_counter,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        self.slow_threshold_seconds = slow_threshold_seconds
        self.slow_log_interval_seconds = slow_log_interval_seconds
        self.clock = clock
        self.wall_clock = wall_clock
        self._started_at: float | None = None
        self._pending: collections.deque[Collection] = collections.deque(
            maxlen=MAX_PENDING_COLLECTIONS
        )
        self._last_slow_log_at: float | None = None
        self._suppressed_slow_collections = 0

    def callback(self, phase: str, info: dict[str, Any]) -> None:
        with contextlib.suppress(Exception):
            if phase == "start":
                self._started_at = self.clock()
            elif phase == "stop" and self._started_at is not None:
                duration = self.clock() - self._started_at
                self._started_at = None
                self._pending.append(
                    Collection(
                        info["generation"],
                        duration,
                        info["collected"],
                        info["uncollectable"],
                        self.wall_clock(),
                    )
                )

    def flush(self) -> None:
        while True:
            try:
                collection = self._pending.popleft()
            except IndexError:
                return
            GC_COLLECTION_DURATION_SECONDS.labels(
                generation=str(collection.generation)
            ).observe(collection.duration)
            if collection.duration >= self.slow_threshold_seconds:
                self._log_slow_collection(collection)

    def _log_slow_collection(self, collection: Collection) -> None:
        now = self.clock()
        if (
            self._last_slow_log_at is not None
            and now - self._last_slow_log_at < self.slow_log_interval_seconds
        ):
            self._suppressed_slow_collections += 1
            return
        log.warning(
            "gc.slow_collection",
            generation=collection.generation,
            started_at=datetime.fromtimestamp(
                collection.ended_at - collection.duration, UTC
            ).isoformat(timespec="milliseconds"),
            duration_ms=round(collection.duration * 1000, 1),
            collected=collection.collected,
            uncollectable=collection.uncollectable,
            pid=os.getpid(),
            suppressed=self._suppressed_slow_collections,
        )
        self._last_slow_log_at = now
        self._suppressed_slow_collections = 0


def _run_flush_loop(monitor: GCMonitor, shutdown_event: threading.Event) -> None:
    while not shutdown_event.wait(FLUSH_INTERVAL_SECONDS):
        try:
            monitor.flush()
        except Exception:
            log.exception("gc_monitor_flush_failed")
    monitor.flush()


_monitor: GCMonitor | None = None
_flush_thread: threading.Thread | None = None
_shutdown_event: threading.Event | None = None
_start_lock = threading.Lock()


def start_gc_monitor() -> bool:
    global _monitor, _flush_thread, _shutdown_event

    with _start_lock:
        if _monitor is not None:
            return True

        if not settings.GC_MONITOR_ENABLED:
            return False

        _monitor = GCMonitor(settings.GC_MONITOR_SLOW_THRESHOLD_MS / 1000)
        _shutdown_event = threading.Event()
        _flush_thread = threading.Thread(
            target=_run_flush_loop,
            args=(_monitor, _shutdown_event),
            daemon=True,
            name="gc-monitor",
        )
        _flush_thread.start()
        gc.callbacks.append(_monitor.callback)
        return True


def stop_gc_monitor(timeout: float = 5.0) -> None:
    global _monitor, _flush_thread, _shutdown_event

    with _start_lock:
        if _monitor is None:
            return

        if _monitor.callback in gc.callbacks:
            gc.callbacks.remove(_monitor.callback)
        if _shutdown_event is not None:
            _shutdown_event.set()
        if _flush_thread is not None:
            _flush_thread.join(timeout=timeout)

        _monitor = None
        _flush_thread = None
        _shutdown_event = None
