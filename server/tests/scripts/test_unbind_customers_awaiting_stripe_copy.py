import pytest

from polar.kit.db.postgres import AsyncSession
from polar.merchant_migration.pan_transfer import PanTransferMethod
from polar.models import MerchantMigration, Organization
from polar.models.merchant_migration import (
    MerchantMigrationSourcePlatform,
    MerchantMigrationStep,
)
from scripts.unbind_customers_awaiting_stripe_copy import (
    find_customers_bound_before_copy,
    unbind,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_payment_method
from tests.merchant_migration._helpers import imported_customer, pan_steps_until


async def _migration(
    save_fixture: SaveFixture, organization: Organization, *, until: str
) -> MerchantMigration:
    migration = MerchantMigration(
        organization=organization,
        source_platform=MerchantMigrationSourcePlatform.lemon_squeezy,
        step=MerchantMigrationStep.copy_cards,
        pan_transfer_steps=pan_steps_until(PanTransferMethod.pan_copy, until),
    )
    await save_fixture(migration)
    return migration


@pytest.mark.anyio
class TestUnbindCustomersAwaitingStripeCopy:
    async def test_unbinds_customers_bound_before_the_copy(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _migration(save_fixture, organization, until="stripe_copy")
        bound = await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="ls_1",
            own_stripe_customer_id="cus_ls_1",
            copied_stripe_customer_id="cus_ls_1",
        )
        charged = await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="ls_2",
            own_stripe_customer_id="cus_ls_2",
            copied_stripe_customer_id="cus_ls_2",
        )
        await create_payment_method(save_fixture, charged)
        await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="ls_3",
            own_stripe_customer_id="cus_own",
            copied_stripe_customer_id="cus_ls_3",
        )

        [unbinding] = await find_customers_bound_before_copy(session)

        assert unbinding.migration_id == migration.id
        assert unbinding.unbind == [bound]
        assert unbinding.charged == [charged]

        await unbind(session, unbinding.unbind)
        await session.flush()
        await session.refresh(bound)
        assert bound.stripe_customer_id is None

    async def test_includes_migrations_before_the_card_transfer(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = MerchantMigration(
            organization=organization,
            source_platform=MerchantMigrationSourcePlatform.lemon_squeezy,
            step=MerchantMigrationStep.set_up_benefits,
            pan_transfer_steps=[],
        )
        await save_fixture(migration)
        bound = await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="ls_1",
            own_stripe_customer_id="cus_ls_1",
            copied_stripe_customer_id="cus_ls_1",
        )

        [unbinding] = await find_customers_bound_before_copy(session)

        assert unbinding.unbind == [bound]

    async def test_ignores_migrations_whose_copy_landed(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _migration(save_fixture, organization, until="verify_cards")
        await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="ls_1",
            own_stripe_customer_id="cus_ls_1",
            copied_stripe_customer_id="cus_ls_1",
        )

        assert await find_customers_bound_before_copy(session) == []
