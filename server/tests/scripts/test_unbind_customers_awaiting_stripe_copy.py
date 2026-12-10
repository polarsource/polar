import pytest

from polar.kit.db.postgres import AsyncSession
from polar.merchant_migration.repository import MerchantMigrationRepository
from polar.models import MerchantMigration, Organization
from polar.models.merchant_migration import (
    MerchantMigrationSourcePlatform,
    MerchantMigrationStep,
)
from scripts.unbind_customers_awaiting_stripe_copy import unbind_migration_customers
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_payment_method
from tests.merchant_migration._helpers import awaiting_copy, imported_customer


@pytest.mark.anyio
class TestUnbindCustomersAwaitingStripeCopy:
    @pytest.mark.parametrize("until", ["start_copy", "stripe_copy"])
    async def test_unbinds_customers_bound_before_the_copy(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        until: str,
    ) -> None:
        migration = await awaiting_copy(
            save_fixture,
            organization,
            MerchantMigrationSourcePlatform.lemon_squeezy,
            until=until,
        )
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

        repository = MerchantMigrationRepository.from_session(session)
        assert await repository.list_open_before_stripe_copy() == [migration]

        unbinding = await unbind_migration_customers(session, migration, execute=True)

        assert unbinding is not None
        assert unbinding.unbind == [bound]
        assert unbinding.charged == [charged]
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

        repository = MerchantMigrationRepository.from_session(session)
        assert await repository.list_open_before_stripe_copy() == [migration]

        unbinding = await unbind_migration_customers(session, migration, execute=False)

        assert unbinding is not None
        assert unbinding.unbind == [bound]

    async def test_ignores_migrations_whose_copy_landed(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await awaiting_copy(
            save_fixture,
            organization,
            MerchantMigrationSourcePlatform.lemon_squeezy,
            until="verify_cards",
        )
        await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="ls_1",
            own_stripe_customer_id="cus_ls_1",
            copied_stripe_customer_id="cus_ls_1",
        )

        repository = MerchantMigrationRepository.from_session(session)
        assert await repository.list_open_before_stripe_copy() == []
        assert (
            await unbind_migration_customers(session, migration, execute=True) is None
        )
