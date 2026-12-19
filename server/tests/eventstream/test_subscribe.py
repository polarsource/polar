import asyncio
from unittest.mock import AsyncMock

import anyio
import pytest
from pytest_mock import MockerFixture
from sse_starlette.sse import AppStatus
from starlette.types import Message

from polar.eventstream.endpoints import (
    SSE_SHUTDOWN_GRACE_PERIOD,
    subscribe,
    subscribe_response,
)
from polar.redis import Redis


def _make_request(disconnect_after: int) -> AsyncMock:
    """Create a mock request that disconnects after N iterations."""
    request = AsyncMock()
    request.scope = {"path": "/endpoint"}
    request.is_disconnected = AsyncMock(side_effect=[False] * disconnect_after + [True])
    return request


@pytest.mark.anyio
class TestSubscribeOnIteration:
    async def test_on_iteration_called_each_loop(self, redis: Redis) -> None:
        """on_iteration callback is invoked on every loop iteration."""
        channel = "test:on_iter"
        iterations = 3
        callback = AsyncMock()
        request = _make_request(disconnect_after=iterations)

        async for _ in subscribe(redis, [channel], request, on_iteration=callback):
            pass

        assert callback.call_count == iterations

    async def test_on_iteration_none_does_not_error(self, redis: Redis) -> None:
        """subscribe works without an on_iteration callback."""
        channel = "test:no_cb"
        request = _make_request(disconnect_after=1)

        # Should complete without error
        messages = []
        async for msg in subscribe(redis, [channel], request):
            messages.append(msg)

        # No messages expected — just verifying no crash
        assert isinstance(messages, list)

    async def test_yields_published_messages(self, redis: Redis) -> None:
        """Messages published to the channel are yielded by subscribe."""
        channel = "test:msgs"
        callback = AsyncMock()

        # Allow enough iterations to receive messages + disconnect
        request = _make_request(disconnect_after=4)

        async def publish_after_subscribe() -> None:
            # Small delay to let subscribe register
            await asyncio.sleep(0.1)
            await redis.publish(channel, "msg1")
            await asyncio.sleep(0.05)
            await redis.publish(channel, "msg2")

        task = asyncio.create_task(publish_after_subscribe())

        messages = []
        async for msg in subscribe(redis, [channel], request, on_iteration=callback):
            messages.append(msg)

        await task

        # fakeredis returns bytes since decode_responses is not set
        assert b"msg1" in messages or "msg1" in messages
        assert b"msg2" in messages or "msg2" in messages
        assert callback.call_count >= 1

    async def test_on_iteration_called_before_get_message(self, redis: Redis) -> None:
        """on_iteration is called before waiting for messages, not after."""
        channel = "test:order"
        call_order: list[str] = []

        async def track_callback() -> None:
            call_order.append("callback")

        request = _make_request(disconnect_after=1)

        async for _ in subscribe(
            redis, [channel], request, on_iteration=track_callback
        ):
            call_order.append("message")

        # callback should have been called even though no messages arrived
        assert "callback" in call_order


def _make_connected_request() -> AsyncMock:
    request = AsyncMock()
    request.scope = {"path": "/endpoint"}
    request.is_disconnected = AsyncMock(return_value=False)
    return request


@pytest.mark.anyio
class TestSubscribeShutdown:
    async def test_shutdown_event_set_yields_reconnect_and_stops(
        self, redis: Redis
    ) -> None:
        shutdown_event = anyio.Event()
        shutdown_event.set()

        messages = [
            msg
            async for msg in subscribe(
                redis,
                ["test:shutdown"],
                _make_connected_request(),
                shutdown_event=shutdown_event,
            )
        ]

        assert messages == ['{"type": "reconnect"}']

    async def test_shutdown_during_stream_yields_pending_message_then_reconnect(
        self, redis: Redis
    ) -> None:
        channel = "test:shutdown_during"
        shutdown_event = anyio.Event()

        async def publish_then_shutdown() -> None:
            await asyncio.sleep(0.1)
            await redis.publish(channel, "msg1")
            await asyncio.sleep(0.1)
            shutdown_event.set()

        task = asyncio.create_task(publish_then_shutdown())

        messages = [
            msg
            async for msg in subscribe(
                redis,
                [channel],
                _make_connected_request(),
                shutdown_event=shutdown_event,
            )
        ]
        await task

        assert messages[0] in (b"msg1", "msg1")
        assert messages[-1] == '{"type": "reconnect"}'

    async def test_disconnect_without_shutdown_does_not_yield_reconnect(
        self, redis: Redis
    ) -> None:
        messages = [
            msg
            async for msg in subscribe(
                redis,
                ["test:no_shutdown"],
                _make_request(disconnect_after=2),
                shutdown_event=anyio.Event(),
            )
        ]

        assert messages == []

    async def test_max_lifetime_yields_reconnect(
        self, redis: Redis, mocker: MockerFixture
    ) -> None:
        mocker.patch("polar.eventstream.endpoints.MAX_SSE_CONNECTION_LIFETIME", 0)

        messages = [
            msg
            async for msg in subscribe(
                redis,
                ["test:lifetime"],
                _make_connected_request(),
                shutdown_event=anyio.Event(),
            )
        ]

        assert messages == ['{"type": "reconnect"}']


@pytest.mark.anyio
async def test_subscribe_response_completes_on_server_shutdown(
    redis: Redis, mocker: MockerFixture
) -> None:
    mocker.patch.object(AppStatus, "should_exit", True)
    response = subscribe_response(
        redis, ["test:response_shutdown"], _make_connected_request()
    )

    sent: list[Message] = []

    async def send(message: Message) -> None:
        sent.append(message)

    async def receive() -> Message:
        await anyio.sleep_forever()
        raise AssertionError

    scope = {"type": "http", "method": "GET"}
    with anyio.fail_after(SSE_SHUTDOWN_GRACE_PERIOD):
        await response(scope, receive, send)

    bodies = [m for m in sent if m["type"] == "http.response.body"]
    assert b'{"type": "reconnect"}' in bodies[0]["body"]
    assert bodies[-1] == {"type": "http.response.body", "body": b"", "more_body": False}
