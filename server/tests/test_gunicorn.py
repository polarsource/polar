import logging
import os

import pytest
from gunicorn.arbiter import Arbiter
from gunicorn.config import Config
from gunicorn.glogging import Logger
from pytest_mock import MockerFixture
from uvicorn_worker import UvicornWorker as BaseUvicornWorker

from polar.gunicorn import UvicornWorker, when_ready


@pytest.fixture
def worker(mocker: MockerFixture) -> UvicornWorker:
    log = Logger(Config())
    log.error_log.disabled = True
    return UvicornWorker(
        age=1,
        ppid=os.getpid(),
        sockets=[],
        app=mocker.Mock(),
        timeout=30,
        cfg=Config(),
        log=log,
    )


class TestInit:
    def test_keeps_app_logging(self, mocker: MockerFixture) -> None:
        access = logging.getLogger("uvicorn.access")
        error = logging.getLogger("uvicorn.error")
        access_state = (access.handlers, access.level, access.propagate)
        error_state = (error.handlers, error.level, error.propagate)

        worker = UvicornWorker(
            age=1,
            ppid=os.getpid(),
            sockets=[],
            app=mocker.Mock(),
            timeout=30,
            cfg=Config(),
            log=Logger(Config()),
        )

        assert (access.handlers, access.level, access.propagate) == access_state
        assert (error.handlers, error.level, error.propagate) == error_state
        assert worker.config.timeout_graceful_shutdown == 30

    def test_enables_gunicorn_error_log(self, worker: UvicornWorker) -> None:
        assert worker.log.error_log.disabled is False


class TestRun:
    def test_exits_after_exit_hooks(
        self, mocker: MockerFixture, worker: UvicornWorker
    ) -> None:
        mocker.patch.object(BaseUvicornWorker, "run")
        run_exitfuncs = mocker.patch("polar.gunicorn.atexit._run_exitfuncs")
        exit = mocker.patch("polar.gunicorn.os._exit")

        worker.run()

        run_exitfuncs.assert_called_once()
        exit.assert_called_once_with(0)

    def test_boot_error_propagates(
        self, mocker: MockerFixture, worker: UvicornWorker
    ) -> None:
        mocker.patch.object(
            BaseUvicornWorker,
            "run",
            side_effect=SystemExit(Arbiter.WORKER_BOOT_ERROR),
        )
        exit = mocker.patch("polar.gunicorn.os._exit")

        with pytest.raises(SystemExit):
            worker.run()

        exit.assert_not_called()


def test_when_ready_builds_openapi_schema(mocker: MockerFixture) -> None:
    server = mocker.Mock()

    when_ready(server)

    server.app.wsgi.return_value.state.build_openapi_schema.assert_called_once_with()
