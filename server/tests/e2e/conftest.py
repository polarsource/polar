"""
E2E test configuration — fixture wiring only.

Infrastructure lives in tests/e2e/infra/.
Tests are organized by lifecycle phase:
- purchase/     — buying something (one_time/, subscription/)
- post_purchase/ — actions after order exists (seat claims, benefits)
- lifecycle/     — ongoing subscription events (renewal, retry, cancellation)
"""

import json
import os
from collections.abc import AsyncIterator, Generator, Iterator
from datetime import timedelta
from typing import Any
from unittest.mock import MagicMock

import dramatiq
import fakeredis
import pytest
from pytest_mock import MockerFixture
from sqlalchemy.exc import SQLAlchemyError

from polar.auth.scope import Scope
from polar.config import settings
from polar.kit.db.postgres import AsyncSession
from polar.models import Organization, User, UserOrganization
from polar.redis import Redis
from polar.worker._httpx import HTTPXMiddleware
from polar.worker._redis import RedisMiddleware
from polar.worker._runner import build_registry
from polar.worker._sqlalchemy import SQLAlchemyMiddleware
from tests.e2e.infra import (
    DrainFn,
    EmailCapture,
    SchedulerSimulator,
    StripeSimulator,
    TaskDrain,
)
from tests.e2e.infra.email_capture import create_email_sender_mock
from tests.e2e.infra.external_mocks import *
from tests.e2e.infra.invariants import billing_invariant_violations
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture

# Auth preset covering the scopes needed by most E2E purchase flows.
# Use as: @E2E_AUTH on test methods.
E2E_AUTH = pytest.mark.auth(
    AuthSubjectFixture(
        subject="user",
        scopes={
            Scope.checkouts_read,
            Scope.checkouts_write,
            Scope.orders_read,
            Scope.subscriptions_read,
            Scope.subscriptions_write,
        },
    )
)


@pytest.fixture(scope="session")
def actor_registry() -> dict[str, Any]:
    return build_registry()


@pytest.fixture(autouse=True)
def _isolate_broker_redis() -> Iterator[None]:
    """Give each test its own broker Redis so ``group().run()`` can't leak
    messages or completion barriers between parallel workers or touch real Redis.

    Replacing ``broker.client`` alone is not enough: the broker registers Lua
    scripts (``broker.scripts``) against the original client at init time, and
    the ``GroupCallbacks`` / ``Results`` middlewares hold separate Redis clients.
    """
    broker = dramatiq.get_broker()
    original_client = broker.client  # type: ignore[attr-defined]
    original_scripts = broker.scripts  # type: ignore[attr-defined]
    fake = fakeredis.FakeRedis()
    broker.client = fake  # type: ignore[attr-defined]
    broker.scripts = {  # type: ignore[attr-defined]
        name: fake.register_script(script.script)
        for name, script in original_scripts.items()
    }
    original_middleware_clients: list[tuple[Any, Any]] = []
    for mw in broker.middleware:
        for attr in ("rate_limiter_backend", "backend"):
            backend = getattr(mw, attr, None)
            if backend is not None and hasattr(backend, "client"):
                original_middleware_clients.append((backend, backend.client))
                backend.client = fake
    yield
    broker.client = original_client  # type: ignore[attr-defined]
    broker.scripts = original_scripts  # type: ignore[attr-defined]
    for backend, client in original_middleware_clients:
        backend.client = client


@pytest.fixture(autouse=True)
def _patch_worker_middlewares(
    mocker: MockerFixture,
    session: AsyncSession,
    redis: Redis,
) -> None:
    mocker.patch.object(SQLAlchemyMiddleware, "get_async_session", return_value=session)
    mocker.patch.object(
        SQLAlchemyMiddleware, "get_async_read_session", return_value=session
    )
    mocker.patch.object(RedisMiddleware, "get", return_value=redis)
    mocker.patch.object(HTTPXMiddleware, "get", return_value=MagicMock())


@pytest.fixture(autouse=True)
def _disable_subscription_order_grace_period(mocker: MockerFixture) -> None:
    # The task drain never runs delayed messages, so a deferred order would be lost.
    mocker.patch.object(settings, "SUBSCRIPTION_ORDER_GRACE_PERIOD", timedelta(0))


@pytest.fixture(autouse=True)
async def _link_user_to_org(
    save_fixture: SaveFixture, user: User, organization: Organization
) -> None:
    """Every E2E test gets the default user linked to the default organization."""
    await save_fixture(UserOrganization(user=user, organization=organization))


@pytest.fixture
def email_capture() -> EmailCapture:
    return EmailCapture()


@pytest.fixture(autouse=True)
def mock_email_sender(mocker: MockerFixture, email_capture: EmailCapture) -> MagicMock:
    mock = create_email_sender_mock(email_capture)
    mocker.patch("polar.email.tasks.email_sender", new=mock)
    mocker.patch("polar.email.tasks.render_from_json", return_value="<html></html>")
    return mock


@pytest.fixture
def stripe_sim(mock_stripe_service: MagicMock) -> StripeSimulator:
    return StripeSimulator(mock=mock_stripe_service)


@pytest.fixture
def scheduler_sim(session: AsyncSession) -> SchedulerSimulator:
    """Scheduler simulator for testing subscription job picking."""
    return SchedulerSimulator(session)


@pytest.fixture
async def drain(
    session: AsyncSession, redis: Redis, actor_registry: dict[str, Any]
) -> DrainFn:
    """
    Returns a callable that drains all enqueued background tasks.

    Usage::

        result = await drain()
        assert "order.confirmation_email" in result
    """
    task_drain = TaskDrain(session, redis, actor_registry)
    return task_drain.drain


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    item.stash.setdefault(_reports_key, {})[report.when] = report
    return report


_reports_key = pytest.StashKey[dict[str, pytest.TestReport]]()


@pytest.fixture(autouse=True)
async def _billing_invariants(
    request: pytest.FixtureRequest, session: AsyncSession
) -> AsyncIterator[None]:
    """Fail any E2E test that leaves money in a state no billing flow should
    produce. Set ``BILLING_INVARIANTS_REPORT`` to a file to also record every
    violation, including those of tests that fail or are expected to."""
    yield
    reports = request.node.stash.get(_reports_key, {})
    call = reports.get("call")
    if call is None:
        return
    try:
        violations = await billing_invariant_violations(
            session,
            skip={
                marker.args[0]
                for marker in request.node.iter_markers("billing_invariants_skip")
            },
        )
    except SQLAlchemyError:
        return
    if not violations:
        return
    if report_path := os.environ.get("BILLING_INVARIANTS_REPORT"):
        _append_line(
            report_path,
            json.dumps({"test": request.node.nodeid, "violations": violations}),
        )
    if call.passed and not hasattr(call, "wasxfail"):
        pytest.fail("Billing invariants broken:\n" + "\n".join(violations))


def _append_line(path: str, line: str) -> None:
    with open(path, "a") as file:
        file.write(line + "\n")
