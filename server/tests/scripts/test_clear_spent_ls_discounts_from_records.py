from datetime import timedelta
from typing import Any

import pytest

from polar.kit.db.postgres import AsyncSession
from polar.kit.utils import utc_now
from polar.merchant_migration.canonical import CanonicalDiscountDuration, serialize
from polar.models import (
    Customer,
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
from scripts.clear_spent_ls_discounts_from_records import (
    find_records,
    without_discounts,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_active_subscription
from tests.merchant_migration._helpers import (
    canonical_discount,
    stage_subscription_record,
)

ONCE = "30"
FOREVER = "31"


@pytest.mark.anyio
class TestFindRecords:
    @pytest.mark.parametrize(
        ("platform", "discount", "trial_days", "found"),
        [
            pytest.param("lemon_squeezy", ONCE, None, True, id="once"),
            pytest.param("lemon_squeezy", ONCE, -1, True, id="trial ended"),
            pytest.param("lemon_squeezy", ONCE, 1, False, id="trial running"),
            pytest.param("lemon_squeezy", FOREVER, None, False, id="forever"),
            pytest.param("stripe", ONCE, None, False, id="stripe"),
        ],
    )
    async def test_finds_only_used_up_discounts(
        self,
        platform: str,
        discount: str,
        trial_days: int | None,
        found: bool,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        migration = MerchantMigration(
            organization=organization,
            source_platform=MerchantMigrationSourcePlatform(platform),
            step=MerchantMigrationStep.completed,
        )
        await save_fixture(migration)
        for source_id, duration in (
            (ONCE, CanonicalDiscountDuration.once),
            (FOREVER, CanonicalDiscountDuration.forever),
        ):
            await save_fixture(
                MerchantMigrationRecord(
                    merchant_migration=migration,
                    organization=organization,
                    type=MerchantMigrationRecordType.discount,
                    status=MerchantMigrationRecordStatus.imported,
                    source_id=source_id,
                    canonical=serialize(
                        canonical_discount(source_id=source_id, duration=duration)
                    ),
                )
            )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        record = await stage_subscription_record(
            save_fixture,
            migration,
            organization,
            subscription,
            discount_source_ids=[discount],
        )
        trial_end = (
            (utc_now() + timedelta(days=trial_days)).isoformat()
            if trial_days is not None
            else None
        )
        record.canonical = {
            **record.canonical,
            "has_discount": True,
            "trial_end": trial_end,
        }
        await save_fixture(record)

        records = await find_records(session, lock=True)

        assert records == ([(record, {ONCE})] if found else [])

        for matched, spent in records:
            matched.canonical = without_discounts(matched.canonical, spent)
        await session.flush()
        assert await find_records(session) == []


class TestWithoutDiscounts:
    def test_only_discount(self) -> None:
        canonical: dict[str, Any] = {
            "source_id": "1",
            "has_discount": True,
            "discount_source_ids": [ONCE],
            "discount_starts": {ONCE: "2026-10-13T00:00:00Z"},
            "discount_started_at": "2026-10-13T00:00:00Z",
        }

        assert without_discounts(canonical, {ONCE}) == {
            "source_id": "1",
            "has_discount": False,
            "discount_source_ids": [],
            "discount_starts": {},
            "discount_started_at": None,
        }

    def test_keeps_the_other_discount_and_its_start(self) -> None:
        canonical: dict[str, Any] = {
            "has_discount": True,
            "discount_source_ids": [ONCE, FOREVER],
            "discount_starts": {
                ONCE: "2026-10-13T00:00:00Z",
                FOREVER: "2026-11-01T00:00:00Z",
            },
            "discount_started_at": "2026-10-13T00:00:00Z",
        }

        assert without_discounts(canonical, {ONCE}) == {
            "has_discount": True,
            "discount_source_ids": [FOREVER],
            "discount_starts": {FOREVER: "2026-11-01T00:00:00Z"},
            "discount_started_at": "2026-11-01T00:00:00Z",
        }
