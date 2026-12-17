"""Catalog migrations: subscribers move to the live version at renewal."""

from datetime import datetime

import pytest
import time_machine
from sqlalchemy import update

from polar.auth.scope import Scope
from polar.enums import SubscriptionRecurringInterval
from polar.kit.utils import utc_now
from polar.models import Catalog, Organization, Product
from polar.models.catalog import CatalogStatus
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.random_objects import create_product

from .conftest import known_bug
from .world import World

MIGRATION_AUTH = pytest.mark.auth(
    AuthSubjectFixture(
        subject="user",
        scopes={
            Scope.checkouts_read,
            Scope.checkouts_write,
            Scope.orders_read,
            Scope.subscriptions_read,
            Scope.subscriptions_write,
            Scope.catalogs_read,
            Scope.catalogs_write,
        },
    )
)


def at(value: str) -> datetime:
    return datetime.fromisoformat(f"{value}+00:00")


async def pro_version(world: World, organization: Organization, price: int) -> Product:
    return await create_product(
        world.save_fixture,
        organization=organization,
        name="Pro",
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[(price, "usd")],
        external_id="pro",
        is_tax_applicable=False,
    )


@pytest.mark.anyio
@pytest.mark.usefixtures("config_as_code_enabled")
class TestCatalogMigrationOnAMonthEndAnchor:
    """A subscription renewing on the 31st, migrated to a new version of its
    product. The switch applies at the February renewal."""

    @pytest.mark.parametrize(
        "migrate_on",
        [
            None,
            "2024-02-10T12:00:00",
            pytest.param(
                "2024-03-10T12:00:00",
                marks=known_bug(
                    "A same-interval product change copies the current period start day into anchor_day"
                ),
            ),
        ],
    )
    @MIGRATION_AUTH
    async def test_billing_day_survives_the_migration(
        self, world: World, migrate_on: str | None
    ) -> None:
        v1 = await pro_version(world, world.organization, 1_000)
        bought = await world.subscribe(v1, at=at("2024-01-31T12:00:00"))
        sub = bought["subscription_id"]

        period_ends: list[str] = []
        for renewal in ("2024-02-29", "2024-03-31", "2024-04-30"):
            if migrate_on is not None and migrate_on[:10] < renewal:
                await self.migrate(world, at(migrate_on))
                assert (await world.subscription(sub))["pending_update"] is not None
                migrate_on = None
            await world.run_scheduler(at=at(f"{renewal}T12:00:01"), expected=1)
            period_ends.append(
                (await world.subscription(sub))["current_period_end"][:10]
            )

        assert period_ends == ["2024-03-31", "2024-04-30", "2024-05-31"]

    async def migrate(self, world: World, when: datetime) -> None:
        with time_machine.travel(when, tick=False):
            products = await world.session.execute(
                update(Product)
                .where(Product.external_id == "pro", Product.is_current)
                .values(is_current=False)
                .returning(Product.id)
            )
            assert len(products.all()) == 1
            organization = await world.session.get(Organization, world.organization.id)
            assert organization is not None
            await pro_version(world, organization, 1_500)
            await world.save_fixture(
                Catalog(
                    organization=organization,
                    version_hash="c" * 64,
                    status=CatalogStatus.live,
                    published_at=utc_now(),
                )
            )
            response = await world.client.post(
                "/v1/catalogs/migrations/",
                json={"organization_id": str(world.organization.id)},
            )
            assert response.status_code == 201, response.text
            await world.settle()
