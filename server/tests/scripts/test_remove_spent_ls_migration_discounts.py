import pytest

from polar.kit.db.postgres import AsyncSession
from polar.models import (
    Customer,
    Discount,
    MerchantMigration,
    MerchantMigrationRecord,
    Organization,
    Product,
    Subscription,
)
from polar.models.discount import DiscountDuration, DiscountType
from polar.models.merchant_migration import (
    MerchantMigrationSourcePlatform,
    MerchantMigrationStep,
)
from polar.models.merchant_migration_record import (
    MerchantMigrationCutoverStatus,
    MerchantMigrationRecordStatus,
    MerchantMigrationRecordType,
)
from polar.models.subscription import SubscriptionStatus
from scripts.remove_spent_ls_migration_discounts import find_subscriptions
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_discount, create_subscription
from tests.merchant_migration._helpers import stage_subscription_record


@pytest.mark.anyio
class TestFindSubscriptions:
    @pytest.fixture
    async def discount(
        self, save_fixture: SaveFixture, organization: Organization
    ) -> Discount:
        return await self._discount(save_fixture, organization, "IMPORTED")

    async def test_finds_the_discount_cutover_left_for_the_next_renewal(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        product: Product,
        customer: Customer,
        discount: Discount,
    ) -> None:
        subscription = await self._moved(
            save_fixture, organization, product, customer, discount
        )
        full_price = subscription.amount

        [found] = await find_subscriptions(session, lock=True)

        assert found.id == subscription.id
        assert await find_subscriptions(session, skip=[found.id]) == []
        assert (
            await find_subscriptions(session, organization_ids=[organization_second.id])
            == []
        )

        found.discount = None
        await session.flush()
        assert found.discount_applied_at is None
        assert found.amount > full_price
        assert await find_subscriptions(session) == []

    async def test_ignores_stripe_migrations(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
        discount: Discount,
    ) -> None:
        await self._moved(
            save_fixture,
            organization,
            product,
            customer,
            discount,
            platform=MerchantMigrationSourcePlatform.stripe,
        )

        assert await find_subscriptions(session) == []

    async def test_ignores_a_trial(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
        discount: Discount,
    ) -> None:
        await self._moved(
            save_fixture,
            organization,
            product,
            customer,
            discount,
            status=SubscriptionStatus.trialing,
        )

        assert await find_subscriptions(session) == []

    async def test_ignores_a_discount_already_applied_on_polar(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
        discount: Discount,
    ) -> None:
        subscription = await self._moved(
            save_fixture, organization, product, customer, discount
        )
        subscription.discount_applied_at = subscription.current_period_start
        await save_fixture(subscription)

        assert await find_subscriptions(session) == []

    async def test_ignores_a_discount_the_merchant_chose_on_polar(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
        discount: Discount,
    ) -> None:
        subscription = await self._moved(
            save_fixture, organization, product, customer, discount
        )
        subscription.discount = await self._discount(
            save_fixture, organization, "CHOSEN"
        )
        subscription.discount_applied_at = subscription.current_period_end
        await save_fixture(subscription)

        assert await find_subscriptions(session) == []

    async def _discount(
        self, save_fixture: SaveFixture, organization: Organization, code: str
    ) -> Discount:
        return await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=5000,
            duration=DiscountDuration.once,
            organization=organization,
            name=code,
            code=code,
        )

    async def _moved(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
        discount: Discount,
        *,
        platform: MerchantMigrationSourcePlatform = (
            MerchantMigrationSourcePlatform.lemon_squeezy
        ),
        status: SubscriptionStatus = SubscriptionStatus.active,
    ) -> Subscription:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=status,
            discount=discount,
        )
        subscription.discount_applied_at = subscription.current_period_end
        await save_fixture(subscription)
        migration = MerchantMigration(
            organization_id=organization.id,
            source_platform=platform,
            step=MerchantMigrationStep.completed,
        )
        await save_fixture(migration)
        record = await stage_subscription_record(
            save_fixture,
            migration,
            organization,
            subscription,
            cutover_status=MerchantMigrationCutoverStatus.moved,
        )
        record.canonical = {**record.canonical, "discount_source_ids": ["30"]}
        await save_fixture(record)
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=migration,
                organization=organization,
                type=MerchantMigrationRecordType.discount,
                status=MerchantMigrationRecordStatus.imported,
                source_id="30",
                target_id=discount.id,
                canonical={},
            )
        )
        return subscription
