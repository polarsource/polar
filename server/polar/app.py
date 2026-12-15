import asyncio
import contextlib
import functools
import gc
from collections.abc import AsyncIterator
from typing import TypedDict

import structlog
from fastapi import APIRouter, FastAPI
from sqlalchemy.orm import configure_mappers

from polar import worker  # noqa
from polar.agent.endpoints import auth_md_router
from polar.api import router
from polar.auth.exception_handlers import (
    PolarAuthRedirectionError,
    SSORequired,
    auth_redirection_error_exception_handler,
    sso_required_exception_handler,
)
from polar.auth.middlewares import AuthSubjectMiddleware
from polar.auth.models import ORGANIZATION_HEADER
from polar.backoffice.app import app as backoffice_app
from polar.checkout import ip_geolocation
from polar.checkout_link.app import app as checkout_link_redirect_app
from polar.config import Environment, settings
from polar.exception_handlers import add_exception_handlers
from polar.health.endpoints import router as health_router
from polar.kit.auth_tokens import get_verifier
from polar.kit.cors import CORSConfig, CORSMatcherMiddleware, Scope
from polar.kit.db.postgres import (
    AsyncEngine,
    AsyncSessionMaker,
    Engine,
    SyncSessionMaker,
    create_async_sessionmaker,
    create_sync_sessionmaker,
)
from polar.kit.http import HSTSMiddleware
from polar.kit.versioning import VERSION_HEADER, add_versioned_routers
from polar.logfire import (
    configure_logfire,
    instrument_fastapi,
    instrument_httpx,
    instrument_redis,
    instrument_sqlalchemy,
)
from polar.logging import Logger
from polar.logging import configure as configure_logging
from polar.middlewares import (
    CacheControlMiddleware,
    LogCorrelationIdMiddleware,
    MaxBodySizeMiddleware,
    OperationalErrorMiddleware,
    PathRewriteMiddleware,
    RootPathMiddleware,
    SandboxResponseHeaderMiddleware,
    SigningKeysMiddleware,
    TransactionalMiddleware,
)
from polar.oauth2.endpoints.well_known import router as well_known_router
from polar.oauth2.exception_handlers import OAuth2Error, oauth2_error_exception_handler
from polar.observability.gc_monitor import start_gc_monitor, stop_gc_monitor
from polar.observability.http_middleware import HttpMetricsMiddleware
from polar.observability.memory_profile import (
    start_memory_profiler,
    stop_memory_profiler,
)
from polar.observability.remote_write import (
    start_remote_write_pusher,
    stop_remote_write_pusher,
)
from polar.observability.slo import start_slo_metrics, stop_slo_metrics
from polar.postgres import (
    AsyncDriver,
    create_async_engine,
    create_async_read_engine,
    create_sync_engine,
)
from polar.posthog import configure_posthog
from polar.redis import Redis, create_redis
from polar.sentry import configure_sentry
from polar.ucp.endpoints import router as ucp_router
from polar.version import CURRENT_API_VERSION, VERSIONS
from polar.webhook.webhooks import get_webhook_routes

from . import rate_limit

log: Logger = structlog.get_logger()


def configure_cors(app: FastAPI) -> None:
    configs: list[CORSConfig] = []

    # Polar frontend CORS configuration
    if settings.CORS_ORIGINS:

        def polar_frontend_matcher(origin: str, scope: Scope) -> bool:
            return origin in settings.CORS_ORIGINS

        polar_frontend_config = CORSConfig(
            polar_frontend_matcher,
            allow_origins=[str(origin) for origin in settings.CORS_ORIGINS],
            allow_credentials=True,  # Cookies are allowed, but only there!
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["Content-Disposition", "Retry-After"],
        )
        configs.append(polar_frontend_config)

    # External API calls CORS configuration
    api_config = CORSConfig(
        lambda origin, scope: True,
        allow_origins=["*"],
        allow_credentials=False,  # No cookies allowed
        allow_methods=["*"],
        allow_headers=["Authorization", VERSION_HEADER, ORGANIZATION_HEADER],
        expose_headers=[VERSION_HEADER],
    )
    configs.append(api_config)

    app.add_middleware(CORSMatcherMiddleware, configs=configs)


class State(TypedDict):
    async_engine: AsyncEngine
    async_sessionmaker: AsyncSessionMaker
    async_read_engine: AsyncEngine
    async_read_sessionmaker: AsyncSessionMaker
    sync_engine: Engine
    sync_sessionmaker: SyncSessionMaker

    redis: Redis
    ip_geolocation_client: ip_geolocation.IPGeolocationClient | None


async def open_pool_connections(engine: AsyncEngine) -> None:
    connections = await asyncio.gather(
        *(engine.connect().start() for _ in range(settings.DATABASE_POOL_SIZE)),
        return_exceptions=True,
    )
    errors = [c for c in connections if isinstance(c, BaseException)]
    if errors:
        log.warning(
            "database_pool_warm_up_failed", failed=len(errors), error=str(errors[0])
        )
    for connection in connections:
        if not isinstance(connection, BaseException):
            await connection.close()


@contextlib.asynccontextmanager
async def lifespan(
    app: FastAPI, *, database_driver: AsyncDriver = "asyncpg"
) -> AsyncIterator[State]:
    log.info("Starting Polar API")

    # Fail the deploy on a misconfigured secret
    verifier = get_verifier("email_otp")
    log.info("hash_secrets_loaded", current_secret_id=verifier.current_key_id)

    # Start memory profiler (if configured)
    profiler_enabled = start_memory_profiler()
    if profiler_enabled:
        log.info("memory_profile_enabled")

    # Start HTTP metrics pusher (if configured)
    # Use include_queue_metrics=False since queue metrics are worker-specific
    metrics_enabled = start_remote_write_pusher(include_queue_metrics=False)
    if metrics_enabled:
        log.info("prometheus_remote_write_enabled")

    # Initialize SLO target metrics for critical endpoints (refreshed every 5 minutes)
    start_slo_metrics()

    async_engine = async_read_engine = create_async_engine(
        "app", driver=database_driver
    )
    async_sessionmaker = async_read_sessionmaker = create_async_sessionmaker(
        async_engine
    )
    instrument_engines = [async_engine.sync_engine]

    if settings.is_read_replica_configured():
        async_read_engine = create_async_read_engine("app", driver=database_driver)
        async_read_sessionmaker = create_async_sessionmaker(async_read_engine)
        instrument_engines.append(async_read_engine.sync_engine)

    sync_engine = create_sync_engine("app")
    sync_sessionmaker = create_sync_sessionmaker(sync_engine)
    instrument_engines.append(sync_engine)
    redis = create_redis("app")
    if not settings.LOGFIRE_ROOT_SPANS_ONLY:
        instrument_sqlalchemy(instrument_engines)
        instrument_redis(redis)

    try:
        ip_geolocation_client = ip_geolocation.get_client()
    except FileNotFoundError:
        log.info(
            "IP geolocation database not found. "
            "Checkout won't automatically geolocate IPs."
        )
        ip_geolocation_client = None

    app.state.build_openapi_schema()
    configure_mappers()
    await open_pool_connections(async_engine)
    if async_read_engine is not async_engine:
        await open_pool_connections(async_read_engine)

    log.info("Polar API started")

    if settings.is_sandbox():
        gc.collect()
        gc.freeze()

    if settings.is_environment({Environment.sandbox}):
        gc.set_threshold(2000, 10, 100)

    if start_gc_monitor():
        log.info("gc_monitor_enabled")

    yield {
        "async_engine": async_engine,
        "async_sessionmaker": async_sessionmaker,
        "async_read_engine": async_read_engine,
        "async_read_sessionmaker": async_read_sessionmaker,
        "sync_engine": sync_engine,
        "sync_sessionmaker": sync_sessionmaker,
        "redis": redis,
        "ip_geolocation_client": ip_geolocation_client,
    }

    # Stop background threads
    stop_memory_profiler()
    stop_gc_monitor()
    stop_slo_metrics()
    stop_remote_write_pusher()

    await redis.aclose(True)
    rate_limit_redis = getattr(app.state, "rate_limit_redis", None)
    if rate_limit_redis is not None:
        await rate_limit_redis.aclose(True)
    await async_engine.dispose()
    if async_read_engine is not async_engine:
        await async_read_engine.dispose()
    sync_engine.dispose()
    if ip_geolocation_client is not None:
        ip_geolocation_client.close()

    log.info("Polar API stopped")


def create_app(
    api_router: APIRouter = router, database_driver: AsyncDriver = "asyncpg"
) -> FastAPI:
    app = FastAPI(
        lifespan=functools.partial(lifespan, database_driver=database_driver),
        openapi_url=None,
    )

    if not settings.is_testing():
        rate_limit_redis = create_redis("rate-limit")
        app.state.rate_limit_redis = rate_limit_redis
        app.add_middleware(rate_limit.get_middleware, redis=rate_limit_redis)
        app.add_middleware(AuthSubjectMiddleware)
        app.add_middleware(TransactionalMiddleware)
        app.add_middleware(
            rate_limit.get_authentication_middleware, redis=rate_limit_redis
        )
        app.add_middleware(rate_limit.get_ip_middleware, redis=rate_limit_redis)
    app.add_middleware(OperationalErrorMiddleware)
    if settings.is_sandbox():
        app.add_middleware(SandboxResponseHeaderMiddleware)
    if not settings.is_development() and not settings.is_testing():
        app.add_middleware(HSTSMiddleware)
    app.add_middleware(CacheControlMiddleware)
    app.add_middleware(PathRewriteMiddleware, pattern=r"^/api/v1", replacement="/v1")
    app.add_middleware(SigningKeysMiddleware)
    if settings.is_vercel():
        # The app origin mounts the API at /api (api.* hosts serve it
        # unprefixed), so prefixed requests must generate prefixed URLs.
        app.add_middleware(RootPathMiddleware, prefix="/api")
    app.add_middleware(LogCorrelationIdMiddleware)
    app.add_middleware(MaxBodySizeMiddleware, limit=settings.API_MAX_REQUEST_BODY_SIZE)
    if not settings.is_testing():
        app.add_middleware(HttpMetricsMiddleware)

    add_exception_handlers(app)
    app.add_exception_handler(OAuth2Error, oauth2_error_exception_handler)
    app.add_exception_handler(
        PolarAuthRedirectionError, auth_redirection_error_exception_handler
    )
    app.add_exception_handler(SSORequired, sso_required_exception_handler)

    # /.well-known
    app.include_router(well_known_router)
    app.include_router(ucp_router)

    # /auth.md
    app.include_router(auth_md_router)

    # /healthz
    app.include_router(health_router)

    if settings.BACKOFFICE_ENABLED:
        if settings.BACKOFFICE_HOST is None:
            app.mount("/backoffice", backoffice_app)
        else:
            app.host(settings.BACKOFFICE_HOST, backoffice_app)

    if settings.CHECKOUT_LINK_HOST is not None:
        app.host(settings.CHECKOUT_LINK_HOST, checkout_link_redirect_app)

    app.state.build_openapi_schema = add_versioned_routers(
        app,
        api_router,
        get_webhook_routes(),
        VERSIONS,
        CURRENT_API_VERSION,
    )
    configure_cors(app)

    return app


if not settings.is_testing():
    configure_sentry()
    configure_logfire("server")
    configure_logging(logfire=True, process="api")
    configure_posthog()
else:
    configure_logging(logfire=False)

app = create_app()
if not settings.is_testing():
    instrument_fastapi(app)
    instrument_httpx()
