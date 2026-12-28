import collections.abc
import contextlib
import dataclasses
import math
import random
import typing

import anyio
import anyio.lowlevel

from polar_sdk.logging import get_logger
from polar_sdk.metering.errors import (
    DeliveryFailure,
    DropReason,
    IngestRejectedError,
    IngestRetryableError,
    MeteringDeliveryError,
    MeteringTimeoutError,
    validate_timeout,
)
from polar_sdk.metering.events import EventInput
from polar_sdk.metering.queue import Ingest, OnAck, OnRejected

log = get_logger(__name__)


def _jittered_delay(base: float, jitter: float = 0.1) -> float:
    return base * (1 + random.uniform(-jitter, jitter))


RETRY_AFTER_BUDGET = 300.0


@dataclasses.dataclass
class _QueuedEvent:
    sequence: int
    event: EventInput


@dataclasses.dataclass
class _FailedEvent:
    sequence: int
    failure: DeliveryFailure


@dataclasses.dataclass(eq=False)
class _FlushRequest:
    after: int
    through: int
    active: bool = True
    released: bool = False
    deadline: float = math.inf
    completed: anyio.Event = dataclasses.field(default_factory=anyio.Event)
    error: BaseException | None = None


class MemoryEventQueue:
    """Batch events in memory and deliver them through Polar's HTTP API."""

    def __init__(
        self,
        batch_size: int = 100,
        batch_interval: float = 1.0,
        shutdown_timeout: float = 30.0,
        max_attempts: int = 3,
    ) -> None:
        """Configure event delivery and retries.

        Args:
            batch_size: Maximum events per request. Defaults to 100.
            batch_interval: Batch collection interval in seconds. Defaults to 1.
            shutdown_timeout: Drain deadline in seconds. Defaults to 30.
            max_attempts: Total attempts per batch. Defaults to 3.

        Raises:
            ValueError: batch_size is not positive or shutdown_timeout is invalid.
        """
        if batch_size <= 0:
            raise ValueError("batch_size must be greater than zero")
        validate_timeout(shutdown_timeout)
        self.batch_size = batch_size
        self.batch_interval = batch_interval
        self.shutdown_timeout = shutdown_timeout
        self.max_attempts = max_attempts
        self._send_queue, self._receive_queue = anyio.create_memory_object_stream[
            _QueuedEvent | _FlushRequest
        ](math.inf)
        self._stack = contextlib.AsyncExitStack()
        self._flush_cancel_scope: anyio.CancelScope | None = None
        self._sequence = 0
        self._acknowledged = 0
        self._barriers: set[_FlushRequest] = set()
        self._failures: list[_FailedEvent] = []
        self._pending: dict[int, EventInput] = {}
        self._failure: BaseException | None = None
        self._started = False
        self._finished = False
        self._closed = False

    @contextlib.asynccontextmanager
    async def open(
        self,
        *,
        ingest: Ingest,
        on_ack: OnAck | None = None,
        on_rejected: OnRejected | None = None,
    ) -> collections.abc.AsyncGenerator[typing.Self, None]:
        if self._started:
            raise RuntimeError("Memory queue has already started")
        self._started = True
        try:
            self._worker_task_group = await self._stack.enter_async_context(
                anyio.create_task_group()
            )
            self._flush_cancel_scope = await self._worker_task_group.start(
                self._flush_task, ingest, on_ack, on_rejected
            )
        except BaseException:
            await self._stack.aclose()
            raise
        body_error: BaseException | None = None
        try:
            yield self
        except BaseException as error:
            body_error = error
            raise
        finally:
            await self._close(body_error)

    async def enqueue(
        self,
        event: EventInput,
    ) -> None:
        """Queue an event without waiting for HTTP delivery.

        Args:
            event: Event including its customer identity.
        """
        await anyio.lowlevel.checkpoint()
        self._require_open()
        if self._failure is not None:
            raise self._failure
        self._sequence += 1
        self._send_queue.send_nowait(_QueuedEvent(self._sequence, event))
        self._pending[self._sequence] = event

    async def flush(self, *, timeout: float = 30.0) -> None:
        """Confirm earlier events or raise their unacknowledged delivery failures.

        A newer flush releases the ones still waiting that it outlasts, and reports
        their failures instead: one waiter keeps a serverless function alive, and the
        others return without waiting for Polar. Cancelling the newer flush does not
        resume the ones it released. A timeout or caller cancellation leaves outcomes
        observable by a later flush and does not cancel background delivery.

        Args:
            timeout: Maximum wait in seconds. Defaults to 30.

        Raises:
            MeteringDeliveryError: Earlier events could not be confirmed.
            MeteringTimeoutError: The caller's wait expired.
        """
        validate_timeout(timeout)
        self._require_open()
        request = self._barrier()
        request.deadline = anyio.current_time() + timeout
        try:
            if self._finished:
                self._finish(request)
            else:
                self._send_queue.send_nowait(request)
            for older in self._barriers:
                if older is request or older.deadline > request.deadline:
                    continue
                if not older.completed.is_set():
                    older.released = True
                    older.completed.set()
            with anyio.move_on_after(timeout) as scope:
                await request.completed.wait()
                await anyio.lowlevel.checkpoint_if_cancelled()
            if scope.cancelled_caught:
                raise MeteringTimeoutError(timeout)
            if request.released:
                return
            self._acknowledged = max(self._acknowledged, request.through)
            if request.error is not None:
                raise request.error
        finally:
            self._release(request)

    def _require_open(self) -> None:
        if self._flush_cancel_scope is None or self._closed:
            raise RuntimeError("Use MemoryEventQueue inside an open() context")

    async def _close(self, body_error: BaseException | None) -> None:
        assert self._flush_cancel_scope is not None
        request = self._barrier()
        self._closed = True
        self._worker_task_group.cancel_scope.shield = True
        self._flush_cancel_scope.deadline = anyio.current_time() + self.shutdown_timeout
        self._send_queue.close()
        try:
            await self._stack.aclose()
            self._finish(request)
            self._acknowledged = max(self._acknowledged, request.through)
            if request.error is not None:
                if body_error is not None:
                    raise BaseExceptionGroup(
                        "Metering body and delivery failed", [body_error, request.error]
                    )
                raise request.error
        finally:
            self._release(request)

    def _barrier(self) -> _FlushRequest:
        request = _FlushRequest(self._acknowledged, self._sequence)
        self._barriers.add(request)
        return request

    def _finish(self, request: _FlushRequest) -> None:
        if not request.active or request.completed.is_set():
            return
        failures = [
            item.failure
            for item in self._failures
            if request.after < item.sequence <= request.through
        ]
        request.error = MeteringDeliveryError(failures) if failures else self._failure
        request.completed.set()

    def _release(self, request: _FlushRequest) -> None:
        request.active = False
        self._barriers.discard(request)
        oldest = min(
            (item.after for item in self._barriers), default=self._acknowledged
        )
        self._failures = [item for item in self._failures if item.sequence > oldest]

    async def _flush_task(
        self,
        ingest: Ingest,
        on_ack: OnAck | None,
        on_rejected: OnRejected | None,
        *,
        task_status: anyio.abc.TaskStatus[anyio.CancelScope],
    ) -> None:
        async with self._receive_queue:
            batch: list[_QueuedEvent] = []
            requests: list[_FlushRequest] = []
            failure: BaseException | None = None
            cancel_scope = anyio.CancelScope(shield=True)
            try:
                with cancel_scope:
                    task_status.started(cancel_scope)
                    stream_closed = False
                    while not stream_closed:
                        try:
                            message = await self._receive_queue.receive()
                        except anyio.EndOfStream:
                            break
                        if isinstance(message, _FlushRequest):
                            self._finish(message)
                            continue
                        batch = [message]
                        try:
                            with anyio.move_on_after(self.batch_interval):
                                while len(batch) < self.batch_size:
                                    if requests:
                                        message = self._receive_queue.receive_nowait()
                                    else:
                                        message = await self._receive_queue.receive()
                                    if isinstance(message, _FlushRequest):
                                        if not message.released:
                                            requests.append(message)
                                    else:
                                        batch.append(message)
                        except anyio.WouldBlock:
                            pass
                        except anyio.EndOfStream:
                            stream_closed = True

                        failures = await self._process_batch(ingest, batch)
                        accepted = None
                        if on_ack is not None:
                            failed_sequences = {item.sequence for item in failures}
                            accepted = [
                                item.event
                                for item in batch
                                if item.sequence not in failed_sequences
                            ]
                        rejected = (
                            [
                                item.failure.events[0]
                                for item in failures
                                if item.failure.reason == "permanent_error"
                            ]
                            if on_rejected is not None
                            else None
                        )
                        for item in batch:
                            self._pending.pop(item.sequence)
                        self._failures.extend(failures)
                        batch = []
                        try:
                            if rejected and on_rejected is not None:
                                await on_rejected(rejected, "permanent_error")
                        except Exception as error:  # noqa: BLE001
                            log.warning(
                                "Memory queue rejection hook failed (%s)",
                                type(error).__name__,
                            )
                        try:
                            if accepted and on_ack is not None:
                                await on_ack(accepted)
                        except Exception as error:  # noqa: BLE001
                            log.warning(
                                "Memory queue acknowledgement hook failed (%s)",
                                type(error).__name__,
                            )
                        for request in requests:
                            self._finish(request)
                        requests = []
                if cancel_scope.cancelled_caught:
                    failure = TimeoutError("Memory queue shutdown timed out")
                    if not self._pending:
                        self._failure = MeteringTimeoutError(self.shutdown_timeout)
            except BaseException as error:  # noqa: BLE001
                failure = error
                self._failure = error
            finally:
                self._send_queue.close()
                while True:
                    try:
                        message = self._receive_queue.receive_nowait()
                    except (anyio.EndOfStream, anyio.WouldBlock):
                        break
                    if isinstance(message, _FlushRequest):
                        requests.append(message)
                if failure is not None:
                    reason: DropReason = (
                        "shutdown_timeout"
                        if cancel_scope.cancelled_caught
                        else "worker_error"
                    )
                    pending = list(self._pending.values())
                    for sequence, event in self._pending.items():
                        self._failures.append(
                            _FailedEvent(
                                sequence, DeliveryFailure([event], reason, failure)
                            )
                        )
                    self._pending.clear()
                    if pending:
                        log.warning("Dropping %s events: %s", len(pending), reason)
                self._finished = True
                for request in requests:
                    self._finish(request)

    async def _process_batch(
        self, ingest: Ingest, batch: list[_QueuedEvent]
    ) -> list[_FailedEvent]:
        failures: list[_FailedEvent] = []
        remaining = batch
        attempt = 1
        waited = 0.0
        while remaining:
            try:
                await ingest([item.event for item in remaining])
            except IngestRejectedError as error:
                indexes = error.rejected_indexes
                rejected = [
                    item
                    for index, item in enumerate(remaining)
                    if indexes and index in indexes
                ]
                if rejected:
                    remaining = [
                        item
                        for index, item in enumerate(remaining)
                        if indexes is not None and index not in indexes
                    ]
                else:
                    rejected, remaining = remaining, []
                log.warning("Dropping %s events: permanent_error", len(rejected))
                failures.extend(
                    _FailedEvent(
                        item.sequence,
                        DeliveryFailure([item.event], "permanent_error", error),
                    )
                    for item in rejected
                )
            except IngestRetryableError as error:
                if error.retry_after is not None:
                    delay = error.retry_after
                    waited += delay
                    retry = waited <= RETRY_AFTER_BUDGET
                else:
                    delay = _jittered_delay(2**attempt)
                    retry = attempt < self.max_attempts
                    attempt += 1
                if retry:
                    await anyio.sleep(delay)
                    continue
                log.warning("Dropping %s events: retry_exhausted", len(remaining))
                failures.extend(
                    _FailedEvent(
                        item.sequence,
                        DeliveryFailure([item.event], "retry_exhausted", error),
                    )
                    for item in remaining
                )
                break
            else:
                break
        return failures
