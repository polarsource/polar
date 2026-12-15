import contextlib
import os
import time
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
import redis.asyncio as async_redis
from httpx2 import ASGITransport, AsyncClient
from pytest_mock import MockerFixture
from redis import RedisError
from sqlalchemy.exc import SQLAlchemyError
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

import polar.worker._health as health_module
from polar.config import Environment, settings
from polar.worker._health import (
    HEALTH_FORK_FUNCTIONS,
    SCHEDULER_FORK_FUNCTION,
    SCHEDULER_HEARTBEAT_STALENESS_SECONDS,
    HealthMiddleware,
    _create_lifespan,
    create_app,
    handle_server_error,
    health,
    is_scheduler_heartbeat_fresh,
    run_health_server,
    run_health_server_without_db,
    set_heartbeat_checker,
    touch_scheduler_heartbeat,
)


@pytest.fixture
def mock_redis() -> AsyncMock:
    mock = AsyncMock()
    mock.ping = AsyncMock()
    return mock


@pytest.fixture
def mock_request(mock_redis: AsyncMock) -> MagicMock:
    req = MagicMock()
    req.state.redis = mock_redis
    req.state.async_sessionmaker = None
    return req


def _sessionmaker_for(session: Any) -> MagicMock:
    @contextlib.asynccontextmanager
    async def maker() -> Any:
        yield session

    return MagicMock(side_effect=maker)


@pytest.mark.anyio
class TestHealth:
    async def test_healthy_without_heartbeat_checker(
        self, mock_request: MagicMock, mock_redis: AsyncMock
    ) -> None:
        original = health_module._heartbeat_checker
        health_module._heartbeat_checker = None
        try:
            response = await health(mock_request)
            assert response.status_code == 200
            mock_redis.ping.assert_called_once()
        finally:
            health_module._heartbeat_checker = original

    async def test_healthy_with_passing_checker(
        self, mock_request: MagicMock, mock_redis: AsyncMock
    ) -> None:
        original = health_module._heartbeat_checker
        health_module._heartbeat_checker = lambda: True
        try:
            response = await health(mock_request)
            assert response.status_code == 200
        finally:
            health_module._heartbeat_checker = original

    async def test_unhealthy_when_checker_fails(
        self, mock_request: MagicMock, mock_redis: AsyncMock
    ) -> None:
        original = health_module._heartbeat_checker
        health_module._heartbeat_checker = lambda: False
        try:
            with pytest.raises(HTTPException) as exc_info:
                await health(mock_request)
            assert exc_info.value.status_code == 503
            assert "heartbeat" in str(exc_info.value.detail).lower()
        finally:
            health_module._heartbeat_checker = original

    async def test_redis_unavailable(
        self, mock_request: MagicMock, mock_redis: AsyncMock
    ) -> None:
        mock_redis.ping.side_effect = RedisError("Connection refused")

        with pytest.raises(HTTPException) as exc_info:
            await health(mock_request)

        assert exc_info.value.status_code == 503
        assert "Redis" in str(exc_info.value.detail)

    async def test_database_accessible_in_db_mode(
        self, mock_request: MagicMock, mock_redis: AsyncMock
    ) -> None:
        session = AsyncMock()
        mock_request.state.async_sessionmaker = _sessionmaker_for(session)

        response = await health(mock_request)

        assert response.status_code == 200
        session.execute.assert_awaited_once()

    async def test_database_unavailable_in_db_mode(
        self, mock_request: MagicMock, mock_redis: AsyncMock
    ) -> None:
        session = AsyncMock()
        session.execute.side_effect = SQLAlchemyError("Connection refused")
        mock_request.state.async_sessionmaker = _sessionmaker_for(session)

        with pytest.raises(HTTPException) as exc_info:
            await health(mock_request)

        assert exc_info.value.status_code == 503
        assert "Database" in str(exc_info.value.detail)

    async def test_database_not_checked_in_db_less_mode(
        self, mock_request: MagicMock, mock_redis: AsyncMock
    ) -> None:
        mock_request.state.async_sessionmaker = None

        response = await health(mock_request)

        assert response.status_code == 200


class TestIsSchedulerHeartbeatFresh:
    def test_not_fresh_without_heartbeat_file(self) -> None:
        assert is_scheduler_heartbeat_fresh() is False

    def test_fresh_with_recent_heartbeat(self) -> None:
        touch_scheduler_heartbeat()

        assert is_scheduler_heartbeat_fresh() is True

    def test_not_fresh_with_old_heartbeat(self, scheduler_heartbeat_path: Path) -> None:
        touch_scheduler_heartbeat()
        old = time.time() - SCHEDULER_HEARTBEAT_STALENESS_SECONDS - 1
        os.utime(scheduler_heartbeat_path, (old, old))

        assert is_scheduler_heartbeat_fresh() is False


class TestRunServer:
    @pytest.fixture
    def server(self, mocker: MockerFixture) -> MagicMock:
        mocker.patch.object(health_module, "configure_logfire")
        mocker.patch.object(health_module, "configure_logging")
        return mocker.patch("polar.worker._health.uvicorn.Server")

    def test_checks_scheduler_heartbeat_with_scheduler_fork(
        self,
        mocker: MockerFixture,
        server: MagicMock,
        scheduler_heartbeat_path: Path,
    ) -> None:
        mocker.patch(
            "polar.worker._health.sys.argv",
            ["dramatiq", "-f", SCHEDULER_FORK_FUNCTION, "polar.worker.run"],
        )

        run_health_server()

        assert health_module._heartbeat_checker is is_scheduler_heartbeat_fresh
        assert scheduler_heartbeat_path.exists()
        server.return_value.run.assert_called_once()

    def test_no_scheduler_heartbeat_without_scheduler_fork(
        self,
        mocker: MockerFixture,
        server: MagicMock,
        scheduler_heartbeat_path: Path,
    ) -> None:
        mocker.patch("polar.worker._health.sys.argv", ["dramatiq", "polar.worker.run"])

        run_health_server()

        assert health_module._heartbeat_checker is None
        assert not scheduler_heartbeat_path.exists()
        server.return_value.run.assert_called_once()


def _create_test_app() -> Starlette:
    mock_redis = AsyncMock()
    mock_redis.ping = AsyncMock()

    async def inject_state(request: Request, call_next: Any) -> JSONResponse:
        request.state.redis = mock_redis
        return await call_next(request)

    routes = [Route("/", health, methods=["GET"])]
    app = Starlette(
        routes=routes,
        exception_handlers={Exception: handle_server_error},
    )
    app.add_middleware(BaseHTTPMiddleware, dispatch=inject_state)
    return app


@pytest.mark.anyio
class TestSchedulerHealthIntegration:
    async def test_healthy_with_passing_checker(self) -> None:
        original = health_module._heartbeat_checker
        health_module._heartbeat_checker = lambda: True
        try:
            app = _create_test_app()
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.get("/")
                assert response.status_code == 200
                assert response.json() == {"status": "ok"}
        finally:
            health_module._heartbeat_checker = original

    async def test_unhealthy_when_checker_fails(self) -> None:
        original = health_module._heartbeat_checker
        health_module._heartbeat_checker = lambda: True
        try:
            app = _create_test_app()
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.get("/")
                assert response.status_code == 200

                health_module._heartbeat_checker = lambda: False

                response = await client.get("/")
                assert response.status_code == 503
                assert "heartbeat" in response.text.lower()
        finally:
            health_module._heartbeat_checker = original

    async def test_unhealthy_when_scheduler_heartbeat_goes_stale(
        self, scheduler_heartbeat_path: Path
    ) -> None:
        app = _create_test_app()
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            touch_scheduler_heartbeat()
            set_heartbeat_checker(is_scheduler_heartbeat_fresh)
            response = await client.get("/")
            assert response.status_code == 200

            old = time.time() - SCHEDULER_HEARTBEAT_STALENESS_SECONDS - 1
            os.utime(scheduler_heartbeat_path, (old, old))

            response = await client.get("/")
            assert response.status_code == 503
            assert "Scheduler heartbeat is stale" in response.text

    async def test_workers_unaffected_without_heartbeat_checker(self) -> None:
        original = health_module._heartbeat_checker
        health_module._heartbeat_checker = None
        try:
            app = _create_test_app()
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.get("/")
                assert response.status_code == 200
        finally:
            health_module._heartbeat_checker = original


class TestHealthMiddlewareForks:
    @pytest.fixture(autouse=True)
    def argv(self, mocker: MockerFixture) -> None:
        mocker.patch("polar.worker._health.sys.argv", ["dramatiq", "polar.worker.run"])

    def test_database_uses_db_health_server(self) -> None:
        assert HealthMiddleware(database=True).forks == [run_health_server]

    def test_no_database_uses_dbless_health_server(self) -> None:
        assert HealthMiddleware(database=False).forks == [run_health_server_without_db]

    def test_defaults_to_database(self) -> None:
        assert HealthMiddleware().forks == [run_health_server]

    @pytest.mark.parametrize("database", [True, False])
    @pytest.mark.parametrize("fork_function", HEALTH_FORK_FUNCTIONS)
    def test_skips_health_server_forked_from_cli(
        self, mocker: MockerFixture, database: bool, fork_function: str
    ) -> None:
        mocker.patch(
            "polar.worker._health.sys.argv",
            ["dramatiq", "polar.worker.run", "-f", fork_function],
        )

        assert HealthMiddleware(database=database).forks == []

    def test_fork_functions_match_health_servers(self) -> None:
        assert HEALTH_FORK_FUNCTIONS == tuple(
            f"{func.__module__}:{func.__name__}"
            for func in (run_health_server, run_health_server_without_db)
        )


class TestCreateApp:
    def test_database_exposes_db_routes(self) -> None:
        paths = {
            route.path
            for route in create_app(database=True).routes
            if isinstance(route, Route)
        }
        assert paths == {"/", "/webhooks", "/unhandled-external-events"}

    def test_no_database_exposes_only_liveness(self) -> None:
        paths = {
            route.path
            for route in create_app(database=False).routes
            if isinstance(route, Route)
        }
        assert paths == {"/"}

    def _get_headers(self, mocker: MockerFixture) -> dict[str, str]:
        mocker.patch.object(
            async_redis.Redis,
            "from_url",
            return_value=MagicMock(ping=AsyncMock(), aclose=AsyncMock()),
        )
        with TestClient(create_app(database=False)) as client:
            return dict(client.get("/").headers)

    def test_hsts_outside_development_and_testing(self, mocker: MockerFixture) -> None:
        mocker.patch.object(settings, "ENV", Environment.production)
        headers = self._get_headers(mocker)
        assert headers["strict-transport-security"] == (
            "max-age=63072000; includeSubDomains"
        )

    def test_no_hsts_in_testing(self, mocker: MockerFixture) -> None:
        assert "strict-transport-security" not in self._get_headers(mocker)


@pytest.mark.anyio
class TestLifespan:
    async def test_no_database_does_not_create_engine(
        self, mocker: MockerFixture
    ) -> None:
        create_engine = mocker.patch.object(health_module, "create_async_engine")
        mocker.patch.object(
            async_redis.Redis,
            "from_url",
            return_value=MagicMock(aclose=AsyncMock()),
        )

        async with _create_lifespan(database=False)(MagicMock()) as state:
            assert "redis" in state
            assert "async_sessionmaker" not in state

        create_engine.assert_not_called()

    async def test_database_creates_engine_and_sessionmaker(
        self, mocker: MockerFixture
    ) -> None:
        engine = MagicMock(dispose=AsyncMock())
        create_engine = mocker.patch.object(
            health_module, "create_async_engine", return_value=engine
        )
        mocker.patch.object(
            health_module, "create_async_sessionmaker", return_value="sessionmaker"
        )
        mocker.patch.object(
            async_redis.Redis,
            "from_url",
            return_value=MagicMock(aclose=AsyncMock()),
        )

        async with _create_lifespan(database=True)(MagicMock()) as state:
            assert state["async_sessionmaker"] == "sessionmaker"

        create_engine.assert_called_once()
        engine.dispose.assert_awaited_once()
