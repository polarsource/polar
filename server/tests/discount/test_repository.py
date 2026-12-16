import pytest
from sqlalchemy import func, select

from polar.discount.repository import DiscountRepository
from polar.models import Organization
from polar.models.discount import DiscountDuration, DiscountType
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_discount


@pytest.mark.anyio
class TestLockForRedemption:
    async def test_restores_previous_lock_timeout(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=1000,
            duration=DiscountDuration.once,
            organization=organization,
            max_redemptions=10,
        )
        await session.execute(select(func.set_config("lock_timeout", "3s", True)))

        repository = DiscountRepository.from_session(session)
        await repository.lock_for_redemption(discount.id, "10s")

        result = await session.execute(select(func.current_setting("lock_timeout")))
        assert result.scalar_one() == "3s"
