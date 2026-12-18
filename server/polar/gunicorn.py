import atexit
import logging
import os
from typing import Any

from gunicorn.arbiter import Arbiter
from uvicorn_worker import UvicornWorker as _UvicornWorker


class UvicornWorker(_UvicornWorker):
    CONFIG_KWARGS = {**_UvicornWorker.CONFIG_KWARGS, "timeout_graceful_shutdown": 30}

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        # The base class points uvicorn's loggers at gunicorn's handlers; keep ours.
        loggers = [
            logging.getLogger(name) for name in ("uvicorn.error", "uvicorn.access")
        ]
        saved = [
            (logger.handlers, logger.level, logger.propagate) for logger in loggers
        ]
        super().__init__(*args, **kwargs)
        for logger, (handlers, level, propagate) in zip(loggers, saved):
            logger.handlers, logger.level, logger.propagate = handlers, level, propagate
        # polar.logging's dictConfig disables loggers that exist when the app is preloaded.
        self.log.error_log.disabled = False

    def run(self) -> None:
        super().run()
        # Tearing down the inherited app heap takes ~5 CPU-s and delays the replacement.
        atexit._run_exitfuncs()
        os._exit(0)


def when_ready(server: Arbiter) -> None:
    # Cached, so each forked worker's lifespan reuses it instead of spending ~3 CPU-s.
    server.app.wsgi().state.build_openapi_schema()
