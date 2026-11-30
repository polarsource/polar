import asyncpg.exceptions
import psycopg.errors
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.pool import QueuePool
from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from polar.middlewares import OperationalErrorMiddleware
from polar.operational_errors import handle_operational_error


@pytest.mark.parametrize(
    "driver_error",
    [
        asyncpg.exceptions.LockNotAvailableError("could not obtain lock"),
        asyncpg.exceptions.DeadlockDetectedError("deadlock detected"),
        psycopg.errors.LockNotAvailable("could not obtain lock"),
        psycopg.errors.DeadlockDetected("deadlock detected"),
    ],
)
def test_sql_lock_errors_are_operational(driver_error: Exception) -> None:
    with pytest.raises(DBAPIError) as excinfo:
        raise DBAPIError("SELECT 1", None, driver_error) from driver_error
    assert handle_operational_error(excinfo.value)


def test_other_sql_errors_are_not_operational() -> None:
    driver_error = psycopg.errors.UniqueViolation("duplicate key")
    with pytest.raises(DBAPIError) as excinfo:
        raise DBAPIError("SELECT 1", None, driver_error) from driver_error
    assert not handle_operational_error(excinfo.value)


@pytest.mark.anyio
async def test_local_pool_exhaustion_returns_503_until_connection_is_released() -> None:
    engine = create_engine(
        "sqlite://", poolclass=QueuePool, pool_size=1, max_overflow=0, pool_timeout=0.01
    )

    async def endpoint(scope: Scope, receive: Receive, send: Send) -> None:
        with engine.connect():
            await Response(status_code=204)(scope, receive, send)

    transport = ASGITransport(app=OperationalErrorMiddleware(endpoint))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        with engine.connect():
            response = await client.get("/")
        assert response.status_code == 503
        assert response.json()["error"] == "DatabasePoolTimeout"
        assert (await client.get("/")).status_code == 204
    engine.dispose()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("error", "response_started"),
    [(TimeoutError(), False), (SQLAlchemyTimeoutError(code="3o7r"), True)],
)
async def test_timeout_propagates(error: Exception, response_started: bool) -> None:
    async def endpoint(scope: Scope, receive: Receive, send: Send) -> None:
        if response_started:
            await send({"type": "http.response.start", "status": 200, "headers": []})
        raise error

    transport = ASGITransport(app=OperationalErrorMiddleware(endpoint))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        with pytest.raises(type(error)) as exc_info:
            await client.get("/")
        assert exc_info.value is error
