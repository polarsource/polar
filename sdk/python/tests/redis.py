import collections
import collections.abc
import typing

import pytest
import redis.asyncio.connection as redis_connection_module
from fakeredis import FakeAsyncRedis, FakeAsyncRedisConnection, FakeServer
from redis.asyncio import BlockingConnectionPool, Redis
from redis.exceptions import ReadOnlyError, ResponseError


def _fake_redis_pool(
    server: FakeServer, **kwargs: typing.Any
) -> BlockingConnectionPool:
    return BlockingConnectionPool(
        connection_class=FakeAsyncRedisConnection,
        server=server,
        connected=True,
        version=(7,),
        server_type="redis",
        lua_modules=None,
        client_class=Redis,
        **kwargs,
    )


@pytest.fixture
async def redis_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> collections.abc.AsyncIterator[tuple[str, Redis]]:
    server = FakeServer()
    monkeypatch.setattr(
        BlockingConnectionPool,
        "from_url",
        lambda url, **kwargs: _fake_redis_pool(server, **kwargs),
    )
    async with FakeAsyncRedis(server=server) as redis:
        yield "redis://localhost:6379", redis


# The errors a write gets from a replica: before Redis 7, a script wraps its own.
READ_ONLY_ERRORS = [
    ReadOnlyError("You can't write against a read only replica."),
    ResponseError(
        "Error running script (call to f_0a9f): @user_script:1: @user_script: 1: "
        "-READONLY You can't write against a read only replica."
    ),
]


def fail_over(redis: Redis, error: ResponseError) -> None:
    """The primary turns into a replica and keeps its connections open: only new ones reach
    the promoted server."""
    for connection in redis.connection_pool._available_connections:
        disconnect = connection.disconnect

        async def send(*args: typing.Any, **kwargs: typing.Any) -> None:
            pass

        async def read_response(*args: typing.Any, **kwargs: typing.Any) -> typing.Any:
            raise error

        async def reconnect(
            *args: typing.Any,
            connection: typing.Any = connection,
            disconnect: typing.Any = disconnect,
            **kwargs: typing.Any,
        ) -> None:
            for method in ("send_packed_command", "read_response", "disconnect"):
                connection.__dict__.pop(method, None)
            await disconnect(*args, **kwargs)

        connection.send_packed_command = send
        connection.read_response = read_response
        connection.disconnect = reconnect


# The commands the SDK sent Redis, as Redis Cloud counts its ops: a script once, whatever it runs.
@pytest.fixture
def redis_commands(monkeypatch: pytest.MonkeyPatch) -> collections.Counter[str]:
    sent: collections.Counter[str] = collections.Counter()
    pack_command = redis_connection_module.AbstractConnection.pack_command

    def counting(self: typing.Any, *args: typing.Any) -> typing.Any:
        sent[str(args[0]).lower()] += 1
        return pack_command(self, *args)

    monkeypatch.setattr(
        redis_connection_module.AbstractConnection, "pack_command", counting
    )
    return sent


async def _cost(
    redis_commands: collections.Counter[str],
    run: collections.abc.Callable[[], collections.abc.Awaitable[typing.Any]],
) -> dict[str, int]:
    redis_commands.clear()
    await run()
    return dict(redis_commands)
