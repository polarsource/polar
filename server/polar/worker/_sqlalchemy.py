import contextlib
import sys
from collections.abc import AsyncIterator
from contextvars import ContextVar

import dramatiq
import structlog
from dramatiq.asyncio import get_event_loop_thread
from sqlalchemy import Connection, event

from polar.config import settings
from polar.kit.db.postgres import AsyncSessionMaker as AsyncSessionMakerType
from polar.kit.db.postgres import create_async_sessionmaker
from polar.logfire import instrument_sqlalchemy
from polar.logging import Logger
from polar.postgres import (
    AsyncEngine,
    AsyncReadSession,
    AsyncSession,
    create_async_engine,
    create_async_read_engine,
)

log: Logger = structlog.get_logger()


def _get_worker_pool_name() -> str:
    """Get pool name from --queues CLI arg, e.g. 'worker-webhooks' or 'worker-high_priority'."""
    try:
        idx = sys.argv.index("--queues")
        queues = sys.argv[idx + 1].split(",")
        return f"worker-{'-'.join(sorted(queues))}"
    except ValueError, IndexError:
        return "worker"


_sqlalchemy_engine: AsyncEngine | None = None
_sqlalchemy_read_engine: AsyncEngine | None = None
_sqlalchemy_async_sessionmaker: AsyncSessionMakerType | None = None
_sqlalchemy_async_read_sessionmaker: AsyncSessionMakerType | None = None
_current_session: ContextVar[AsyncSession] = ContextVar("worker_sqlalchemy_session")


async def dispose_sqlalchemy_engine() -> None:
    global _sqlalchemy_engine, _sqlalchemy_read_engine
    if _sqlalchemy_engine is not None:
        await _sqlalchemy_engine.dispose()
        log.info("Disposed SQLAlchemy engine")
        _sqlalchemy_engine = None
    if _sqlalchemy_read_engine is not None:
        await _sqlalchemy_read_engine.dispose()
        log.info("Disposed SQLAlchemy read engine")
        _sqlalchemy_read_engine = None


def setup_sqlalchemy(
    pool_name: str | None = None,
    *,
    pool_pre_ping: bool = False,
    idle_in_transaction_session_timeout_seconds: int | None = None,
) -> None:
    global \
        _sqlalchemy_engine, \
        _sqlalchemy_read_engine, \
        _sqlalchemy_async_sessionmaker, \
        _sqlalchemy_async_read_sessionmaker
    pool_name = pool_name or _get_worker_pool_name()
    _sqlalchemy_engine = create_async_engine(
        "worker", pool_logging_name=pool_name, pool_pre_ping=pool_pre_ping
    )
    _sqlalchemy_async_sessionmaker = create_async_sessionmaker(_sqlalchemy_engine)

    instrument_engines = [_sqlalchemy_engine.sync_engine]

    if settings.is_read_replica_configured():
        _sqlalchemy_read_engine = create_async_read_engine(
            "worker", pool_pre_ping=pool_pre_ping
        )
        _sqlalchemy_async_read_sessionmaker = create_async_sessionmaker(
            _sqlalchemy_read_engine
        )
        instrument_engines.append(_sqlalchemy_read_engine.sync_engine)
    else:
        _sqlalchemy_async_read_sessionmaker = _sqlalchemy_async_sessionmaker

    if idle_in_transaction_session_timeout_seconds is not None:

        def set_idle_transaction_timeout(connection: Connection) -> None:
            connection.exec_driver_sql(
                "SET LOCAL idle_in_transaction_session_timeout = "
                f"'{idle_in_transaction_session_timeout_seconds}s'"
            )

        for engine in instrument_engines:
            event.listen(engine, "begin", set_idle_transaction_timeout)

    instrument_sqlalchemy(instrument_engines)
    log.info("Created database engine", pool_name=pool_name)


class SQLAlchemyMiddleware(dramatiq.Middleware):
    """
    Middleware managing the database engine and task sessions.
    """

    @classmethod
    def get(cls) -> AsyncSession:
        return _current_session.get()

    @classmethod
    @contextlib.asynccontextmanager
    async def open(cls) -> AsyncIterator[None]:
        async with cls.transaction() as session:
            token = _current_session.set(session)
            try:
                yield
            finally:
                _current_session.reset(token)

    @classmethod
    @contextlib.asynccontextmanager
    async def transaction(cls) -> AsyncIterator[AsyncSession]:
        """Open an independent transaction without replacing the task session."""
        async with cls.get_async_session() as session:
            try:
                yield session
                # Task transaction boundary.
                await session.commit()  # lint-skip: session-commit
            except BaseException:
                await session.rollback()
                raise

    @classmethod
    def get_async_session(cls) -> contextlib.AbstractAsyncContextManager[AsyncSession]:
        if _sqlalchemy_async_sessionmaker is None:
            raise RuntimeError("SQLAlchemy not initialized")
        return _sqlalchemy_async_sessionmaker()

    @classmethod
    def get_async_read_session(
        cls,
    ) -> contextlib.AbstractAsyncContextManager[AsyncReadSession]:
        if _sqlalchemy_async_read_sessionmaker is None:
            raise RuntimeError("SQLAlchemy not initialized")
        return _sqlalchemy_async_read_sessionmaker()

    def before_worker_boot(
        self, broker: dramatiq.Broker, worker: dramatiq.Worker
    ) -> None:
        setup_sqlalchemy()

    def after_worker_shutdown(
        self, broker: dramatiq.Broker, worker: dramatiq.Worker
    ) -> None:
        event_loop_thread = get_event_loop_thread()
        assert event_loop_thread is not None
        event_loop_thread.run_coroutine(dispose_sqlalchemy_engine())


@contextlib.asynccontextmanager
async def AsyncReadSessionMaker() -> AsyncIterator[AsyncReadSession]:
    """
    Context manager for read-only database sessions.

    Uses the read replica when configured, otherwise falls back to the primary.
    """
    async with SQLAlchemyMiddleware.get_async_read_session() as session:
        yield session
