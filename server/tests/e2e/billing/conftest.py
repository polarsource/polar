import pytest
from httpx2 import AsyncClient

from polar.auth.scope import Scope
from polar.kit.db.postgres import AsyncSession
from polar.models import Organization
from polar.redis import Redis
from tests.e2e.infra import DrainFn, SchedulerSimulator, StripeSimulator
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture

from .world import World


def known_bug(reason: str) -> pytest.MarkDecorator:
    """A reproduced billing bug: the test turns red once the bug is fixed, so
    the mark gets removed with the fix."""
    return pytest.mark.xfail(strict=True, reason=reason)


BILLING_AUTH = pytest.mark.auth(
    AuthSubjectFixture(
        subject="user",
        scopes={
            Scope.checkouts_read,
            Scope.checkouts_write,
            Scope.orders_read,
            Scope.subscriptions_read,
            Scope.subscriptions_write,
            Scope.events_write,
            Scope.customers_read,
            Scope.customers_write,
            Scope.customer_meters_read,
            Scope.orders_write,
            Scope.discounts_read,
            Scope.discounts_write,
        },
    )
)


@pytest.fixture
def world(
    client: AsyncClient,
    session: AsyncSession,
    stripe_sim: StripeSimulator,
    drain: DrainFn,
    scheduler_sim: SchedulerSimulator,
    organization: Organization,
    save_fixture: SaveFixture,
    redis: Redis,
) -> World:
    return World(
        client,
        session,
        stripe_sim,
        drain,
        scheduler_sim,
        organization,
        save_fixture,
        redis,
    )
