import asyncio
import json
from decimal import Decimal
from typing import Any, NewType

from sqlalchemy import Engine, event
from sqlalchemy import create_engine as _create_engine
from sqlalchemy.engine import ExceptionContext
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, async_sessionmaker
from sqlalchemy.ext.asyncio import AsyncSession as _AsyncSession
from sqlalchemy.ext.asyncio import (
    create_async_engine as _create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker

from ..extensions.sqlalchemy import sql

AsyncReadSession = NewType("AsyncReadSession", _AsyncSession)
"""
A type alias for read-only database sessions.

This creates a distinct type from AsyncSession that can be used to enforce
read-only operations in the type system. While functionally identical to
AsyncSession, using AsyncReadSession signals intent for read-only database
access and helps prevent accidental writes in read-only contexts.
"""

AsyncSession = NewType("AsyncSession", AsyncReadSession)
"""
A type alias for read-write database sessions.

This creates a distinct type from AsyncReadSession that can be used to enforce
read-write operations in the type system. While functionally identical to
AsyncReadSession, using AsyncSession signals intent for read-write database
access and helps prevent accidental reads in write-only contexts.
"""


def _redact_key_values(message: str) -> str:
    head, separator, rest = message.partition(")=(")
    values, newline, tail = rest.partition("\n")
    if not separator:
        return message
    return f"{head})=([Filtered]){values.rpartition(')')[2]}{newline}{tail}"


@event.listens_for(Engine, "handle_error")
def _redact_integrity_error_values(context: ExceptionContext) -> None:
    # Postgres echoes the conflicting row, `Key (email)=(a@b.c)`, in the message
    # (psycopg) or `detail` (asyncpg) that logs and error reports print.
    if not isinstance(context.sqlalchemy_exception, IntegrityError):
        return
    error = context.original_exception
    exc: Any
    for exc in (context.sqlalchemy_exception, error, getattr(error, "orig", error)):
        exc.args = tuple(
            _redact_key_values(a) if isinstance(a, str) else a for a in exc.args
        )
        if isinstance(getattr(exc, "detail", None), str):
            exc.detail = _redact_key_values(exc.detail)


def _json_obj_serializer(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


def json_serializer(obj: Any) -> str:
    return json.dumps(obj, default=_json_obj_serializer)


async def warm_up_pool(engine: AsyncEngine, size: int) -> None:
    results = await asyncio.gather(
        *(engine.connect() for _ in range(size)), return_exceptions=True
    )
    for result in results:
        if isinstance(result, AsyncConnection):
            await result.close()
    for result in results:
        if isinstance(result, BaseException):
            raise result


def create_async_engine(
    *,
    dsn: str,
    application_name: str | None = None,
    pool_logging_name: str | None = None,
    pool_size: int | None = None,
    pool_timeout: float = 30.0,
    pool_recycle: int | None = None,
    pool_pre_ping: bool = False,
    command_timeout: float | None = None,
    connect_timeout: float | None = None,
    statement_cache_size: int = 100,
    prepared_statement_cache_size: int = 0,
    query_cache_size: int = 128,
    debug: bool = False,
    ssl: str | None = None,
) -> AsyncEngine:
    connect_args: dict[str, Any]
    if dsn.startswith("postgresql+psycopg"):
        connect_args = {"prepare_threshold": None}
        if application_name is not None:
            connect_args["application_name"] = application_name
        if command_timeout is not None:
            connect_args["options"] = (
                f"-c statement_timeout={int(command_timeout * 1000)}"
            )
        if connect_timeout is not None:
            connect_args["connect_timeout"] = int(connect_timeout)
        if ssl is not None:
            connect_args["sslmode"] = ssl
    else:
        connect_args = {
            "statement_cache_size": statement_cache_size,
            "prepared_statement_cache_size": prepared_statement_cache_size,
        }
        if application_name is not None:
            connect_args["server_settings"] = {"application_name": application_name}
        if command_timeout is not None:
            connect_args["command_timeout"] = command_timeout
        if connect_timeout is not None:
            connect_args["timeout"] = connect_timeout
        if ssl is not None:
            connect_args["ssl"] = ssl

    return _create_async_engine(
        dsn,
        echo=debug,
        connect_args=connect_args,
        pool_size=pool_size,
        pool_timeout=pool_timeout,
        pool_recycle=pool_recycle,
        pool_pre_ping=pool_pre_ping,
        pool_logging_name=pool_logging_name,
        json_serializer=json_serializer,
        query_cache_size=query_cache_size,
        hide_parameters=not debug,
    )


def create_sync_engine(
    *,
    dsn: str,
    application_name: str | None = None,
    pool_logging_name: str | None = None,
    pool_size: int | None = None,
    pool_timeout: float = 30.0,
    pool_recycle: int | None = None,
    connect_timeout: float | None = None,
    debug: bool = False,
    sslmode: str | None = None,
) -> Engine:
    connect_args: dict[str, Any] = {"prepare_threshold": None}
    if application_name is not None:
        connect_args["application_name"] = application_name
    if connect_timeout is not None:
        connect_args["connect_timeout"] = int(connect_timeout)
    if sslmode is not None:
        connect_args["sslmode"] = sslmode
    return _create_engine(
        dsn,
        echo=debug,
        connect_args=connect_args,
        pool_size=pool_size,
        pool_timeout=pool_timeout,
        pool_recycle=pool_recycle,
        pool_logging_name=pool_logging_name,
        hide_parameters=not debug,
    )


type AsyncSessionMaker = async_sessionmaker[AsyncSession]
type AsyncReadSessionMaker = async_sessionmaker[AsyncReadSession]


def create_async_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, class_=_AsyncSession)  # type: ignore[return-value]


type SyncSessionMaker = sessionmaker[Session]


def create_sync_sessionmaker(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)


__all__ = [
    "AsyncEngine",
    "AsyncReadSession",
    "AsyncReadSessionMaker",
    "AsyncSession",
    "AsyncSessionMaker",
    "Engine",
    "Session",
    "SyncSessionMaker",
    "create_async_engine",
    "create_async_sessionmaker",
    "create_sync_engine",
    "create_sync_sessionmaker",
    "sql",
]
