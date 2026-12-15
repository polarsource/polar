from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from polar.enums import TaxBehavior
from polar.merchant_migration.canonical import (
    CanonicalCollectionMethod,
    CanonicalCustomer,
    CanonicalPaymentMethod,
    CanonicalPaymentMethodType,
    CanonicalPrice,
    CanonicalPricingScheme,
    CanonicalProduct,
    CanonicalSubscription,
    CanonicalSubscriptionStatus,
    serialize,
)
from polar.merchant_migration.repository import (
    MerchantMigrationRecordRepository,
    MerchantMigrationRepository,
)
from polar.models import (
    MerchantMigration,
    MerchantMigrationRecord,
    Organization,
    Product,
)
from polar.models.merchant_migration import (
    MerchantMigrationSourcePlatform,
    MerchantMigrationStep,
)
from polar.models.merchant_migration_record import (
    MerchantMigrationRecordStatus,
    MerchantMigrationRecordType,
)
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_customer, create_payment_method
from tests.merchant_migration._helpers import canonical_discount, canonical_subscription

_OLD_PRICE = CanonicalPrice(
    source_id="price_old",
    currency="usd",
    amount=500,
    pricing_scheme=CanonicalPricingScheme.fixed,
)


def _live_product() -> CanonicalProduct:
    return CanonicalProduct(
        source_id="prod_1:month:1",
        product_source_id="prod_1",
        name="Pro",
        recurring_interval="month",
        recurring_interval_count=1,
        prices=[
            CanonicalPrice(
                source_id="price_new",
                currency="usd",
                amount=1000,
                pricing_scheme=CanonicalPricingScheme.fixed,
            )
        ],
    )


async def _stage_archived_sibling(
    save_fixture: SaveFixture,
    migration: MerchantMigration,
    organization: Organization,
    status: MerchantMigrationRecordStatus,
) -> None:
    await save_fixture(
        MerchantMigrationRecord(
            merchant_migration=migration,
            organization=organization,
            type=MerchantMigrationRecordType.product,
            status=status,
            source_id="prod_1:month:1:archived",
            canonical=serialize(
                replace(
                    _live_product(),
                    source_id="prod_1:month:1:archived",
                    prices=[_OLD_PRICE],
                    archived=True,
                )
            ),
        )
    )


async def _archived_sibling(
    repository: MerchantMigrationRecordRepository, organization: Organization
) -> MerchantMigrationRecord | None:
    return await repository.get_by_source(
        organization_id=organization.id,
        type=MerchantMigrationRecordType.product,
        source_id="prod_1:month:1:archived",
    )


async def _create_migration(
    save_fixture: SaveFixture, organization: Organization
) -> MerchantMigration:
    migration = MerchantMigration(
        organization_id=organization.id,
        source_platform=MerchantMigrationSourcePlatform.stripe,
        step=MerchantMigrationStep.source_setup,
    )
    await save_fixture(migration)
    return migration


async def _stage_ready_subscription(
    save_fixture: SaveFixture,
    organization: Organization,
    product: Product,
    *,
    discount_source_ids: list[str] | None = None,
) -> tuple[MerchantMigration, MerchantMigrationRecord]:
    migration = await _create_migration(save_fixture, organization)
    customer = await create_customer(
        save_fixture, organization=organization, email="ready@example.com"
    )
    await save_fixture(
        MerchantMigrationRecord(
            merchant_migration=migration,
            organization=organization,
            type=MerchantMigrationRecordType.customer,
            status=MerchantMigrationRecordStatus.imported,
            source_id="cus_ready",
            target_id=customer.id,
            canonical={},
        )
    )
    await save_fixture(
        MerchantMigrationRecord(
            merchant_migration=migration,
            organization=organization,
            type=MerchantMigrationRecordType.product,
            status=MerchantMigrationRecordStatus.imported,
            source_id="prod_1:month:1",
            target_id=product.id,
            canonical=serialize(
                CanonicalProduct(
                    source_id="prod_1:month:1",
                    product_source_id="prod_1",
                    name="Product",
                    recurring_interval="month",
                    recurring_interval_count=1,
                    prices=[
                        CanonicalPrice(
                            source_id="price_ready",
                            currency="usd",
                            amount=1000,
                            pricing_scheme=CanonicalPricingScheme.fixed,
                        )
                    ],
                )
            ),
        )
    )
    pending = MerchantMigrationRecord(
        merchant_migration=migration,
        organization=organization,
        type=MerchantMigrationRecordType.subscription,
        status=MerchantMigrationRecordStatus.pending,
        source_id="sub_ready",
        canonical=serialize(
            canonical_subscription(
                source_id="sub_ready",
                customer_source_id="cus_ready",
                price_source_id="price_ready",
                has_discount=bool(discount_source_ids),
                discount_source_ids=discount_source_ids,
            )
        ),
    )
    await save_fixture(pending)
    return migration, pending


@pytest.mark.anyio
class TestUpsert:
    async def test_creates_pending_record_with_canonical(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        repository = MerchantMigrationRecordRepository.from_session(session)

        record = await repository.upsert(
            migration,
            organization,
            CanonicalCustomer(
                source_id="cus_1", email="a@example.com", name="A", country="US"
            ),
        )

        assert record.organization_id == organization.id
        assert record.merchant_migration_id == migration.id
        assert record.type == MerchantMigrationRecordType.customer
        assert record.source_id == "cus_1"
        assert record.status == MerchantMigrationRecordStatus.pending
        assert record.canonical["email"] == "a@example.com"
        assert record.canonical["country"] == "US"

    async def test_stores_subscription_datetimes_through_jsonb(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        repository = MerchantMigrationRecordRepository.from_session(session)

        record = await repository.upsert(
            migration,
            organization,
            CanonicalSubscription(
                source_id="sub_1",
                customer_source_id="cus_1",
                price_source_id="price_1",
                status=CanonicalSubscriptionStatus.active,
                collection_method=CanonicalCollectionMethod.charge_automatically,
                current_period_start=datetime(2026, 1, 1, tzinfo=UTC),
                current_period_end=datetime(2026, 2, 1, tzinfo=UTC),
                trialing=False,
                paused_collection=False,
                line_item_count=1,
                quantity=1,
                payment_method=CanonicalPaymentMethod(
                    source_id="pm_1", type=CanonicalPaymentMethodType.card
                ),
                currency="usd",
            ),
        )
        await session.flush()
        session.expunge(record)

        reloaded = await repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.subscription,
            source_id="sub_1",
        )
        assert reloaded is not None
        # datetimes round-trip through JSONB as ISO strings
        assert reloaded.canonical["current_period_start"] == "2026-01-01T00:00:00+00:00"
        assert reloaded.canonical["payment_method"]["type"] == "card"
        assert reloaded.canonical["currency"] == "usd"

    async def test_preserves_tax_after_pending_delete(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        repository = MerchantMigrationRecordRepository.from_session(session)
        await repository.upsert(
            migration,
            organization,
            canonical_subscription(tax_behavior=TaxBehavior.exclusive),
        )
        refreshed = await repository.upsert(
            migration, organization, canonical_subscription()
        )
        assert refreshed.canonical["tax_behavior"] == "exclusive"
        preserved = await repository.pending_subscription_tax_behaviors(migration.id)
        await repository.delete_pending(migration.id)
        restored = await repository.upsert(
            migration,
            organization,
            canonical_subscription(),
            preserved_tax_behavior=preserved,
        )
        assert restored.canonical["tax_behavior"] == "exclusive"

    async def test_is_idempotent_per_source(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        repository = MerchantMigrationRecordRepository.from_session(session)
        customer = CanonicalCustomer(
            source_id="cus_1", email="a@example.com", name="A", country="US"
        )

        first = await repository.upsert(migration, organization, customer)
        second = await repository.upsert(
            migration,
            organization,
            CanonicalCustomer(
                source_id="cus_1", email="new@example.com", name="A", country="US"
            ),
        )

        assert first.id == second.id
        # a still-pending record gets its snapshot refreshed
        assert second.canonical["email"] == "new@example.com"

        all_records = await repository.get_all(repository.get_base_statement())
        assert len(all_records) == 1

    async def test_leaves_already_imported_record_untouched(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        repository = MerchantMigrationRecordRepository.from_session(session)
        customer = CanonicalCustomer(
            source_id="cus_1", email="a@example.com", name="A", country="US"
        )
        record = await repository.upsert(migration, organization, customer)
        await repository.update(
            record,
            update_dict={"status": MerchantMigrationRecordStatus.imported},
        )

        result = await repository.upsert(
            migration,
            organization,
            CanonicalCustomer(
                source_id="cus_1", email="new@example.com", name="A", country="US"
            ),
        )

        assert result.status == MerchantMigrationRecordStatus.imported
        # the imported snapshot is preserved, not overwritten by a re-run
        assert result.canonical["email"] == "a@example.com"

    async def test_repoints_pending_record_to_the_current_migration(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        first_migration = await _create_migration(save_fixture, organization)
        second_migration = await _create_migration(save_fixture, organization)
        repository = MerchantMigrationRecordRepository.from_session(session)
        customer = CanonicalCustomer(
            source_id="cus_1", email="a@example.com", name="A", country="US"
        )

        await repository.upsert(first_migration, organization, customer)
        reused = await repository.upsert(second_migration, organization, customer)

        # a second migration reusing a still-pending record takes ownership,
        # rather than leaving it linked to the abandoned first migration
        assert reused.merchant_migration_id == second_migration.id
        all_records = await repository.get_all(repository.get_base_statement())
        assert len(all_records) == 1

    async def test_replaces_prices_when_repointing_a_pending_product(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        first_migration = await _create_migration(save_fixture, organization)
        second_migration = await _create_migration(save_fixture, organization)
        repository = MerchantMigrationRecordRepository.from_session(session)
        old_product = CanonicalProduct(
            source_id="prod_1:month:1",
            product_source_id="prod_1",
            name="Pro",
            recurring_interval="month",
            recurring_interval_count=1,
            prices=[
                CanonicalPrice(
                    source_id="price_old",
                    currency="eur",
                    amount=1000,
                    pricing_scheme=CanonicalPricingScheme.fixed,
                )
            ],
        )
        current_product = CanonicalProduct(
            source_id="prod_1:month:1",
            product_source_id="prod_1",
            name="Pro",
            recurring_interval="month",
            recurring_interval_count=1,
            prices=[
                CanonicalPrice(
                    source_id="price_current",
                    currency="usd",
                    amount=1000,
                    pricing_scheme=CanonicalPricingScheme.fixed,
                )
            ],
        )
        await repository.upsert(
            first_migration,
            organization,
            old_product,
            merge_product_prices=True,
        )

        reused = await repository.upsert(
            second_migration,
            organization,
            current_product,
            merge_product_prices=True,
        )

        assert reused.merchant_migration_id == second_migration.id
        assert [price["source_id"] for price in reused.canonical["prices"]] == [
            "price_current"
        ]

    async def test_a_pending_archived_sibling_folds_into_its_product_row(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        await _stage_archived_sibling(
            save_fixture, migration, organization, MerchantMigrationRecordStatus.pending
        )
        repository = MerchantMigrationRecordRepository.from_session(session)

        staged = await repository.upsert(
            migration, organization, _live_product(), merge_product_prices=True
        )

        assert await _archived_sibling(repository, organization) is None
        assert {
            (price["source_id"], price["active"])
            for price in staged.canonical["prices"]
        } == {("price_new", True), ("price_old", False)}

    @pytest.mark.parametrize(
        ("old_price_active", "expected"),
        [(False, ["price_new"]), (True, ["price_new", "price_old"])],
    )
    async def test_an_imported_archived_sibling_keeps_its_inactive_prices(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        old_price_active: bool,
        expected: list[str],
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        await _stage_archived_sibling(
            save_fixture,
            migration,
            organization,
            MerchantMigrationRecordStatus.imported,
        )
        repository = MerchantMigrationRecordRepository.from_session(session)
        product = _live_product()
        product.prices.append(replace(_OLD_PRICE, active=old_price_active))

        staged = await repository.upsert(
            migration, organization, product, merge_product_prices=True
        )

        assert await _archived_sibling(repository, organization) is not None
        assert [price["source_id"] for price in staged.canonical["prices"]] == expected

    @pytest.mark.parametrize("new_price_active", [True, False])
    @pytest.mark.parametrize("sibling_staged", [True, False])
    async def test_an_imported_row_stages_new_prices_on_its_sibling(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        sibling_staged: bool,
        new_price_active: bool,
    ) -> None:
        first_migration = await _create_migration(save_fixture, organization)
        second_migration = await _create_migration(save_fixture, organization)
        imported = MerchantMigrationRecord(
            merchant_migration=first_migration,
            organization=organization,
            type=MerchantMigrationRecordType.product,
            status=MerchantMigrationRecordStatus.imported,
            source_id="prod_1:month:1",
            canonical=serialize(_live_product()),
        )
        await save_fixture(imported)
        if sibling_staged:
            await _stage_archived_sibling(
                save_fixture,
                first_migration,
                organization,
                MerchantMigrationRecordStatus.pending,
            )
        repository = MerchantMigrationRecordRepository.from_session(session)
        product = _live_product()
        product.prices.append(replace(_OLD_PRICE, active=new_price_active))

        staged = await repository.upsert(
            second_migration, organization, product, merge_product_prices=True
        )

        assert staged.id == imported.id
        assert [price["source_id"] for price in staged.canonical["prices"]] == [
            "price_new"
        ]
        sibling = await _archived_sibling(repository, organization)
        assert sibling is not None
        assert sibling.status == MerchantMigrationRecordStatus.pending
        assert sibling.merchant_migration_id == second_migration.id
        assert [price["source_id"] for price in sibling.canonical["prices"]] == [
            "price_old"
        ]

    async def test_stages_past_a_sibling_that_left_pending(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        first_migration = await _create_migration(save_fixture, organization)
        second_migration = await _create_migration(save_fixture, organization)
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=first_migration,
                organization=organization,
                type=MerchantMigrationRecordType.product,
                status=MerchantMigrationRecordStatus.imported,
                source_id="prod_1:month:1",
                canonical=serialize(_live_product()),
            )
        )
        await _stage_archived_sibling(
            save_fixture,
            first_migration,
            organization,
            MerchantMigrationRecordStatus.imported,
        )
        repository = MerchantMigrationRecordRepository.from_session(session)
        product = _live_product()
        product.prices += [
            replace(_OLD_PRICE, active=False),
            replace(_OLD_PRICE, source_id="price_latest", amount=700),
        ]

        await repository.upsert(
            second_migration, organization, product, merge_product_prices=True
        )

        sibling = await _archived_sibling(repository, organization)
        assert sibling is not None
        assert [price["source_id"] for price in sibling.canonical["prices"]] == [
            "price_old"
        ]
        next_sibling = await repository.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.product,
            source_id="prod_1:month:1:archived:2",
        )
        assert next_sibling is not None
        assert next_sibling.status == MerchantMigrationRecordStatus.pending
        assert next_sibling.merchant_migration_id == second_migration.id
        assert next_sibling.canonical["archived"] is True
        assert [price["source_id"] for price in next_sibling.canonical["prices"]] == [
            "price_latest"
        ]

    async def test_merges_promotion_codes_onto_a_pending_coupon(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        repository = MerchantMigrationRecordRepository.from_session(session)
        coupon_ends = datetime(2028, 1, 1, tzinfo=UTC)
        promo_ends = datetime(2027, 1, 1, tzinfo=UTC)
        coupon = canonical_discount(code=None, ends_at=coupon_ends)
        await repository.upsert(migration, organization, coupon)
        merged = await repository.upsert(
            migration,
            organization,
            replace(coupon, code="LAUNCH", ends_at=promo_ends),
        )
        merged = await repository.upsert(
            migration, organization, replace(coupon, code="SAVE", ends_at=coupon_ends)
        )

        assert merged.canonical["code"] == "LAUNCH"
        assert merged.canonical["extra_codes"] == 1
        assert merged.canonical["ends_at"] == promo_ends.isoformat()

    @pytest.mark.parametrize(
        "codes",
        [
            [("OLD", 0), ("NEW", 5), ("OLDER", 0)],
            [("NEW", 5), ("OLD", 0), ("OLDER", 0)],
        ],
    )
    async def test_usable_promotion_code_wins_over_spent_ones(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        codes: list[tuple[str, int]],
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        repository = MerchantMigrationRecordRepository.from_session(session)
        coupon = canonical_discount(code=None, max_redemptions=None)
        merged = await repository.upsert(migration, organization, coupon)
        for code, remaining in codes:
            merged = await repository.upsert(
                migration,
                organization,
                replace(coupon, code=code, max_redemptions=remaining),
            )

        assert merged.canonical["code"] == "NEW"
        assert merged.canonical["max_redemptions"] == 5
        assert merged.canonical["extra_codes"] == 0

    async def test_coupon_reextract_refreshes_terms_and_restarts_codes(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        repository = MerchantMigrationRecordRepository.from_session(session)
        coupon = canonical_discount(code=None, name="Launch", max_redemptions=100)
        await repository.upsert(migration, organization, coupon)
        await repository.upsert(
            migration, organization, replace(coupon, code="NEW", max_redemptions=3)
        )

        refreshed = canonical_discount(
            code=None, name="Launch 20", basis_points=2000, max_redemptions=50
        )
        restarted = await repository.upsert(migration, organization, refreshed)
        assert restarted.canonical["name"] == "Launch 20"
        assert restarted.canonical["basis_points"] == 2000
        assert restarted.canonical["code"] is None
        assert restarted.canonical["max_redemptions"] == 50

        # NEW got spent since the first pass and is listed after a newer code.
        await repository.upsert(
            migration,
            organization,
            replace(refreshed, code="NEWER", max_redemptions=10),
        )
        merged = await repository.upsert(
            migration, organization, replace(refreshed, code="NEW", max_redemptions=0)
        )

        assert merged.canonical["code"] == "NEWER"
        assert merged.canonical["max_redemptions"] == 10
        assert merged.canonical["extra_codes"] == 0


@pytest.mark.anyio
class TestGetOpsStatement:
    async def test_returns_migrations_across_organizations(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        await _create_migration(save_fixture, organization)
        await _create_migration(save_fixture, organization_second)
        repository = MerchantMigrationRepository.from_session(session)

        migrations = await repository.get_all(repository.get_ops_statement())

        assert {migration.organization_id for migration in migrations} == {
            organization.id,
            organization_second.id,
        }
        # The organization is eager-loaded: the ops listing reads `.name` per row.
        assert all(migration.organization is not None for migration in migrations)


@pytest.mark.anyio
class TestGetOpsById:
    async def test_loads_the_organization(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        repository = MerchantMigrationRepository.from_session(session)

        found = await repository.get_ops_by_id(migration.id)

        assert found is not None
        assert found.organization.id == organization.id

    async def test_for_update_skips_the_organization_join(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """`FOR UPDATE` can't cross an outer join, so the locking read drops it."""
        migration = await _create_migration(save_fixture, organization)
        repository = MerchantMigrationRepository.from_session(session)

        found = await repository.get_ops_by_id(migration.id, for_update=True)

        assert found is not None
        assert found.id == migration.id

    async def test_unknown_id_is_none(self, session: AsyncSession) -> None:
        repository = MerchantMigrationRepository.from_session(session)

        assert await repository.get_ops_by_id(MerchantMigration.generate_id()) is None


@pytest.mark.anyio
class TestSwitchableSubscriptions:
    async def test_pending_subscription_with_imported_dependencies_is_switchable(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        customer = await create_customer(
            save_fixture, organization=organization, email="ready@example.com"
        )
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=migration,
                organization=organization,
                type=MerchantMigrationRecordType.customer,
                status=MerchantMigrationRecordStatus.imported,
                source_id="cus_ready",
                target_id=customer.id,
                canonical={},
            )
        )
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=migration,
                organization=organization,
                type=MerchantMigrationRecordType.product,
                status=MerchantMigrationRecordStatus.imported,
                source_id="prod_1:month:1",
                target_id=product.id,
                canonical=serialize(
                    CanonicalProduct(
                        source_id="prod_1:month:1",
                        product_source_id="prod_1",
                        name="Product",
                        recurring_interval="month",
                        recurring_interval_count=1,
                        prices=[
                            CanonicalPrice(
                                source_id="price_ready",
                                currency="usd",
                                amount=1000,
                                pricing_scheme=CanonicalPricingScheme.fixed,
                            )
                        ],
                    )
                ),
            )
        )
        ready = MerchantMigrationRecord(
            merchant_migration=migration,
            organization=organization,
            type=MerchantMigrationRecordType.subscription,
            status=MerchantMigrationRecordStatus.pending,
            source_id="sub_ready",
            canonical=serialize(
                canonical_subscription(
                    source_id="sub_ready",
                    customer_source_id="cus_ready",
                    price_source_id="price_ready",
                )
            ),
        )
        unready = MerchantMigrationRecord(
            merchant_migration=migration,
            organization=organization,
            type=MerchantMigrationRecordType.subscription,
            status=MerchantMigrationRecordStatus.pending,
            source_id="sub_unready",
            canonical=serialize(
                canonical_subscription(
                    source_id="sub_unready",
                    customer_source_id="cus_missing",
                    price_source_id="price_ready",
                )
            ),
        )
        await save_fixture(ready)
        await save_fixture(unready)
        repository = MerchantMigrationRecordRepository.from_session(session)

        records = await repository.list_imported_subscriptions(
            migration.id, offset=0, limit=10
        )

        assert [record.id for record in records] == [ready.id]
        assert await repository.payment_method_coverage(migration.id) == set()
        await create_payment_method(save_fixture, customer, processor_id="pm_ready")
        assert await repository.payment_method_coverage(migration.id) == {ready.id}

    async def test_pending_subscription_sees_dependencies_from_earlier_migration(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        earlier = await _create_migration(save_fixture, organization)
        current = await _create_migration(save_fixture, organization)
        customer = await create_customer(
            save_fixture, organization=organization, email="reused@example.com"
        )
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=earlier,
                organization=organization,
                type=MerchantMigrationRecordType.customer,
                status=MerchantMigrationRecordStatus.imported,
                source_id="cus_ready",
                target_id=customer.id,
                canonical={},
            )
        )
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=earlier,
                organization=organization,
                type=MerchantMigrationRecordType.product,
                status=MerchantMigrationRecordStatus.imported,
                source_id="prod_1:month:1",
                target_id=product.id,
                canonical=serialize(
                    CanonicalProduct(
                        source_id="prod_1:month:1",
                        product_source_id="prod_1",
                        name="Product",
                        recurring_interval="month",
                        recurring_interval_count=1,
                        prices=[
                            CanonicalPrice(
                                source_id="price_ready",
                                currency="usd",
                                amount=1000,
                                pricing_scheme=CanonicalPricingScheme.fixed,
                            )
                        ],
                    )
                ),
            )
        )
        pending = MerchantMigrationRecord(
            merchant_migration=current,
            organization=organization,
            type=MerchantMigrationRecordType.subscription,
            status=MerchantMigrationRecordStatus.pending,
            source_id="sub_ready",
            canonical=serialize(
                canonical_subscription(
                    source_id="sub_ready",
                    customer_source_id="cus_ready",
                    price_source_id="price_ready",
                )
            ),
        )
        await save_fixture(pending)
        repository = MerchantMigrationRecordRepository.from_session(session)

        records = await repository.list_imported_subscriptions(
            current.id, offset=0, limit=10
        )

        assert [record.id for record in records] == [pending.id]
        found = await repository.get_imported_customer_dependency(
            organization.id, "cus_ready"
        )
        assert found is not None
        assert found.merchant_migration_id == earlier.id

    async def test_pending_subscription_needs_the_kept_coupon_imported(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        migration, _pending = await _stage_ready_subscription(
            save_fixture,
            organization,
            product,
            discount_source_ids=["coupon_kept", "coupon_other"],
        )
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=migration,
                organization=organization,
                type=MerchantMigrationRecordType.discount,
                status=MerchantMigrationRecordStatus.pending,
                source_id="coupon_kept",
                canonical={},
            )
        )
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=migration,
                organization=organization,
                type=MerchantMigrationRecordType.discount,
                status=MerchantMigrationRecordStatus.imported,
                source_id="coupon_other",
                target_id=uuid4(),
                canonical={},
            )
        )
        repository = MerchantMigrationRecordRepository.from_session(session)

        records = await repository.list_imported_subscriptions(
            migration.id, offset=0, limit=10
        )

        assert records == []

    async def test_pending_subscription_skips_unimportable_coupon_when_kept_imported(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
    ) -> None:
        migration, pending = await _stage_ready_subscription(
            save_fixture,
            organization,
            product,
            discount_source_ids=["coupon_bad", "coupon_kept"],
        )
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=migration,
                organization=organization,
                type=MerchantMigrationRecordType.discount,
                status=MerchantMigrationRecordStatus.skipped,
                source_id="coupon_bad",
                canonical={},
            )
        )
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=migration,
                organization=organization,
                type=MerchantMigrationRecordType.discount,
                status=MerchantMigrationRecordStatus.imported,
                source_id="coupon_kept",
                target_id=uuid4(),
                canonical={},
            )
        )
        repository = MerchantMigrationRecordRepository.from_session(session)

        records = await repository.list_imported_subscriptions(
            migration.id, offset=0, limit=10
        )

        assert [record.id for record in records] == [pending.id]
