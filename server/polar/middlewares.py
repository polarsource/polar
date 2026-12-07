import asyncio
import contextlib
import functools
import json
import re
import traceback

import dramatiq
import logfire
import sentry_sdk
import structlog
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from polar.kit.db.postgres import AsyncSessionMaker
from polar.kit.signer import SigningKeys, load_signing_keys, signing_keys_context
from polar.logging import ClientContext, CorrelationID, Logger
from polar.observability import OPERATIONAL_ERROR_TOTAL
from polar.observability.http_telemetry import request_path_template
from polar.operational_errors import handle_operational_error
from polar.worker import JobQueueManager

log: Logger = structlog.get_logger()


class SigningKeysMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":

            async def receive_lifespan() -> Message:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    try:
                        scope["state"]["signing_keys"] = await asyncio.to_thread(
                            load_signing_keys
                        )
                    except Exception:
                        # The router has not received startup yet and cannot report this failure.
                        await send(
                            {
                                "type": "lifespan.startup.failed",
                                "message": traceback.format_exc(),
                            }
                        )
                        raise
                return message

            return await self.app(scope, receive_lifespan, send)

        keys: SigningKeys | None = scope.get("state", {}).get("signing_keys")
        if keys is None:
            return await self.app(scope, receive, send)
        with signing_keys_context(keys):
            await self.app(scope, receive, send)


class LogCorrelationIdMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        correlation_id = CorrelationID.set()
        structlog.contextvars.bind_contextvars(
            correlation_id=correlation_id,
            method=scope["method"],
            path=request_path_template(scope),
        )
        sentry_sdk.set_tag("correlation_id", correlation_id)

        logfire_stack = contextlib.ExitStack()
        logfire_stack.enter_context(logfire.set_baggage(correlation_id=correlation_id))
        # The root span was already created by the OTel ASGI middleware
        # (which runs before this middleware), so baggage won't be picked up
        # automatically. Set the attribute directly on the root span.
        root_span = scope.get("logfire.span")
        if root_span is not None and root_span.is_recording():
            root_span.set_attribute("correlation_id", correlation_id)
            api_version = scope.get("state", {}).get("api_version")
            if api_version is not None:
                root_span.set_attribute("api_version", str(api_version))
                root_span.set_attribute(
                    "api_version_set",
                    scope.get("state", {}).get("api_version_set", False),
                )

        # Capture client identification headers (sent by the mobile app)
        # so we can correlate API traffic to specific client builds for
        # retrocompatibility monitoring.
        headers = Headers(scope=scope)
        client_context = {
            key: value
            for key, value in (
                ("client_version", headers.get("x-polar-client-version")),
                ("client_runtime", headers.get("x-polar-client-runtime")),
                ("client_update", headers.get("x-polar-client-update")),
            )
            if value is not None
        }
        try:
            if client_context:
                ClientContext.set(client_context)
                structlog.contextvars.bind_contextvars(**client_context)
                for key, value in client_context.items():
                    sentry_sdk.set_tag(key, value)
                    if root_span is not None and root_span.is_recording():
                        root_span.set_attribute(key, value)

            await self.app(scope, receive, send)
        finally:
            logfire_stack.close()
            structlog.contextvars.unbind_contextvars(
                "correlation_id", "method", "path", *client_context.keys()
            )
            CorrelationID.clear()
            ClientContext.clear()


class TransactionalMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http",):
            return await self.app(scope, receive, send)

        sessionmaker: AsyncSessionMaker = scope["state"]["async_sessionmaker"]
        async with sessionmaker() as session:
            async with JobQueueManager.open(
                dramatiq.get_broker(), scope["state"]["redis"]
            ) as manager:
                state = scope["state"]
                state["async_session"] = session
                finalized = False

                async def rollback() -> None:
                    nonlocal finalized
                    if finalized:
                        return

                    await session.rollback()
                    manager.reset()
                    log.debug("Rolling back transaction")
                    finalized = True

                async def send_wrapper(message: Message) -> None:
                    nonlocal finalized
                    if message["type"] == "http.response.start" and not finalized:
                        if state.pop("transaction_failed", False):
                            await rollback()
                        else:
                            await session.commit()
                            finalized = True
                            log.debug("Committing transaction")
                    await send(message)

                try:
                    await self.app(scope, receive, send_wrapper)
                except BaseException:
                    await rollback()
                    raise


class RootPathMiddleware:
    """Set the ASGI root_path for requests arriving through a path prefix.

    Route matching strips the root_path, so prefixed paths resolve without
    per-route aliases, and everything derived from the request (url_for,
    request.base_url, redirect Locations) keeps the prefix. Paths already
    rewritten by an alias (/api/v1) are left alone by the matcher.
    """

    def __init__(self, app: ASGIApp, prefix: str) -> None:
        self.app = app
        self.prefix = prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            path = scope["path"]
            if path == self.prefix or path.startswith(f"{self.prefix}/"):
                scope["root_path"] = self.prefix
        await self.app(scope, receive, send)


class PathRewriteMiddleware:
    def __init__(
        self, app: ASGIApp, pattern: str | re.Pattern[str], replacement: str
    ) -> None:
        self.app = app
        self.pattern = pattern
        self.replacement = replacement
        self.logger: Logger = structlog.get_logger()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        scope["path"], replacements = re.subn(
            self.pattern, self.replacement, scope["path"]
        )

        if replacements > 0:
            self.logger.warning(
                "PathRewriteMiddleware",
                pattern=self.pattern,
                replacement=self.replacement,
                path=request_path_template(scope),
            )

        send = functools.partial(self.send, send=send, replacements=replacements)
        await self.app(scope, receive, send)

    async def send(self, message: Message, send: Send, replacements: int) -> None:
        if message["type"] != "http.response.start":
            await send(message)
            return

        message.setdefault("headers", [])
        headers = MutableHeaders(scope=message)
        if replacements > 0:
            headers["X-Polar-Deprecation-Notice"] = (
                "The API root has moved from /api/v1 to /v1. "
                "Please update your integration."
            )

        await send(message)


class SandboxResponseHeaderMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                headers = MutableHeaders(scope=message)
                headers["X-Polar-Sandbox"] = "1"
            await send(message)

        await self.app(scope, receive, send_wrapper)


class CacheControlMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                headers = MutableHeaders(scope=message)
                if "cache-control" not in headers:
                    headers["Cache-Control"] = "private, no-store"
            await send(message)

        await self.app(scope, receive, send_wrapper)


class _RequestBodyTooLarge(Exception):
    pass


class MaxBodySizeMiddleware:
    def __init__(self, app: ASGIApp, limit: int) -> None:
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        content_length = headers.get("content-length")
        if content_length is not None:
            try:
                declared_length = int(content_length)
            except ValueError:
                pass
            else:
                if declared_length > self.limit:
                    await self._send_too_large(send)
                    return
                await self.app(scope, receive, send)
                return

        await self._call_with_streamed_limit(scope, receive, send)

    async def _call_with_streamed_limit(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        received = 0
        exceeded = False
        response_started = False

        async def receive_wrapper() -> Message:
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.limit:
                    exceeded = True
                    raise _RequestBodyTooLarge()
            return message

        async def send_wrapper(message: Message) -> None:
            nonlocal response_started
            if exceeded:
                return
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive_wrapper, send_wrapper)
        except Exception:
            if not exceeded:
                raise

        if exceeded and not response_started:
            await self._send_too_large(send)

    async def _send_too_large(self, send: Send) -> None:
        await self._send_error(
            send,
            status=413,
            error="RequestBodyTooLarge",
            detail=(
                f"Request body exceeded the maximum allowed size of {self.limit} bytes."
            ),
        )

    async def _send_error(
        self, send: Send, *, status: int, error: str, detail: str
    ) -> None:
        body = json.dumps({"error": error, "detail": detail}).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("latin-1")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


class OperationalErrorMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except SQLAlchemyTimeoutError:
            if scope["type"] != "http":
                raise
            log.warning("Database connection pool checkout timed out")
            OPERATIONAL_ERROR_TOTAL.labels(type="sql_pool_timeout").inc()
            if response_started:
                raise
            response = JSONResponse(
                {"error": "DatabasePoolTimeout", "detail": "Service temporarily busy."},
                status_code=503,
            )
            await response(scope, receive, send)
        except Exception as exc:
            handle_operational_error(exc)
            raise
