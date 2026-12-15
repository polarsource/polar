import contextvars
import logging.config
import logging.handlers
import typing
import uuid
from pathlib import Path
from typing import Any

import structlog
from logfire.integrations.structlog import LogfireProcessor

from polar.config import settings
from polar.observability.task_logging import TaskLogFilter

Logger = structlog.stdlib.BoundLogger


DEVELOPMENT_LOG_DIR = Path(__file__).parent.parent / ".logs"


def _map_critical_to_fatal(
    logger: logging.Logger, method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Map 'critical' log level to 'fatal' for logfire compatibility.

    Logfire expects 'fatal' instead of Python's standard 'critical' level.
    """
    if event_dict.get("level") == "critical":
        event_dict["level"] = "fatal"
    return event_dict


class Logging[RendererType]:
    """Hubben logging configurator of `structlog` and `logging`.

    Customized implementation inspired by the following documentation:
    https://www.structlog.org/en/stable/standard-library.html#rendering-using-structlog-based-formatters-within-logging

    """

    timestamper = structlog.processors.TimeStamper(fmt="iso")

    @classmethod
    def get_level(cls) -> str:
        return settings.LOG_LEVEL

    @classmethod
    def get_processors(cls, *, logfire: bool) -> list[Any]:
        return [
            structlog.stdlib.filter_by_level,
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.PositionalArgumentsFormatter(),
            cls.timestamper,
            structlog.processors.UnicodeDecoder(),
            structlog.processors.StackInfoRenderer(),
            *([_map_critical_to_fatal, LogfireProcessor()] if logfire else []),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ]

    @classmethod
    def get_renderer(cls) -> RendererType:
        raise NotImplementedError()

    @classmethod
    def configure_stdlib(cls, *, logfire: bool) -> None:
        level = cls.get_level()
        logging.config.dictConfig(
            {
                "version": 1,
                "disable_existing_loggers": True,
                "filters": {"task_message": {"()": TaskLogFilter}},
                "formatters": {
                    "polar": {
                        "()": structlog.stdlib.ProcessorFormatter,
                        "processors": [
                            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                            cls.get_renderer(),
                        ],
                        "foreign_pre_chain": [
                            structlog.contextvars.merge_contextvars,
                            structlog.stdlib.add_log_level,
                            structlog.stdlib.add_logger_name,
                            structlog.stdlib.PositionalArgumentsFormatter(),
                            structlog.stdlib.ExtraAdder(),
                            cls.timestamper,
                            structlog.processors.UnicodeDecoder(),
                            structlog.processors.StackInfoRenderer(),
                            *(
                                [_map_critical_to_fatal, LogfireProcessor()]
                                if logfire
                                else []
                            ),
                        ],
                    },
                },
                "handlers": {
                    "default": {
                        "level": level,
                        "class": "logging.StreamHandler",
                        "formatter": "polar",
                        "filters": ["task_message"],
                    },
                },
                "loggers": {
                    "": {
                        "handlers": ["default"],
                        "level": level,
                        "propagate": False,
                    },
                    # Propagate third-party loggers to the root one
                    **{
                        logger: {
                            "handlers": [],
                            "propagate": True,
                        }
                        for logger in [
                            "uvicorn",
                            "sqlalchemy",
                            "dramatiq",
                            "authlib",
                            "logfire",
                            "apscheduler",
                            "reauth",
                        ]
                    },
                    # Access messages contain raw request targets; use HTTP spans.
                    "uvicorn.access": {
                        "level": "WARNING",
                        "handlers": [],
                        "propagate": False,
                    },
                },
            }
        )

    @classmethod
    def configure_structlog(cls, *, logfire: bool = False) -> None:
        structlog.configure_once(
            processors=cls.get_processors(logfire=logfire),
            logger_factory=structlog.stdlib.LoggerFactory(),
            wrapper_class=structlog.stdlib.BoundLogger,
            cache_logger_on_first_use=True,
        )

    @classmethod
    def configure(cls, *, logfire: bool = False) -> None:
        cls.configure_stdlib(logfire=logfire)
        cls.configure_structlog(logfire=logfire)


class Development(Logging[structlog.dev.ConsoleRenderer]):
    @classmethod
    def get_renderer(cls) -> structlog.dev.ConsoleRenderer:
        # Local variables in a traceback include the whole app and request scope. Printing
        # them takes about a minute and blocks the single dev worker.
        return structlog.dev.ConsoleRenderer(
            colors=True,
            exception_formatter=structlog.dev.RichTracebackFormatter(show_locals=False),
        )

    @classmethod
    def add_file_handler(cls, log_file: Path) -> None:
        """Also write every record to `log_file`, one JSON object per line, for `dev logs`."""
        log_file.parent.mkdir(exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            log_file, maxBytes=20_000_000, backupCount=1
        )
        handler.setLevel(cls.get_level())
        handler.addFilter(TaskLogFilter())
        handler.setFormatter(
            structlog.stdlib.ProcessorFormatter(
                processors=[
                    structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                    structlog.processors.ExceptionRenderer(
                        structlog.tracebacks.ExceptionDictTransformer(show_locals=False)
                    ),
                    structlog.processors.JSONRenderer(),
                ],
                foreign_pre_chain=[
                    structlog.contextvars.merge_contextvars,
                    structlog.stdlib.add_log_level,
                    structlog.stdlib.add_logger_name,
                    structlog.stdlib.PositionalArgumentsFormatter(),
                    structlog.stdlib.ExtraAdder(),
                    cls.timestamper,
                    structlog.processors.UnicodeDecoder(),
                    structlog.processors.StackInfoRenderer(),
                ],
            )
        )
        logging.getLogger().addHandler(handler)


class Production(Logging[structlog.processors.JSONRenderer]):
    @classmethod
    def get_renderer(cls) -> structlog.processors.JSONRenderer:
        return structlog.processors.JSONRenderer()


def configure(*, logfire: bool = False, process: str | None = None) -> None:
    if settings.is_testing():
        Development.configure(logfire=False)
    elif settings.is_development():
        Development.configure(logfire=logfire)
        if process is not None:
            Development.add_file_handler(DEVELOPMENT_LOG_DIR / f"{process}.log")
    else:
        Production.configure(logfire=logfire)


class CorrelationID:
    _correlation_id: typing.ClassVar[contextvars.ContextVar[str | None]] = (
        contextvars.ContextVar("polar.correlation_id", default=None)
    )

    @classmethod
    def set(cls) -> str:
        correlation_id = str(uuid.uuid4())
        cls._correlation_id.set(correlation_id)
        return correlation_id

    @classmethod
    def get(cls) -> str | None:
        return cls._correlation_id.get()

    @classmethod
    def clear(cls) -> None:
        cls._correlation_id.set(None)


class ClientContext:
    """Mobile client identification headers for the current request,
    so they can be attached to events emitted outside the logging
    path — notably PostHog. Empty outside an HTTP request (e.g. workers)."""

    _client_context: typing.ClassVar[contextvars.ContextVar[dict[str, str] | None]] = (
        contextvars.ContextVar("polar.client_context", default=None)
    )

    @classmethod
    def set(cls, context: dict[str, str]) -> None:
        cls._client_context.set(context)

    @classmethod
    def get(cls) -> dict[str, str]:
        return cls._client_context.get() or {}

    @classmethod
    def clear(cls) -> None:
        cls._client_context.set(None)
