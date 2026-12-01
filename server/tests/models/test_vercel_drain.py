import pytest
from cryptography.exceptions import InvalidTag
from sqlalchemy.exc import IntegrityError

from polar.models import Organization, VercelDrain
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture


async def build_drain(organization: Organization) -> VercelDrain:
    id = VercelDrain.generate_id()
    return VercelDrain(
        id=id,
        organization=organization,
        secret_encrypted=await VercelDrain.encrypt_secret(id, "drain-secret"),
    )


@pytest.mark.anyio
class TestSecret:
    async def test_round_trips(self, organization: Organization) -> None:
        drain = await build_drain(organization)

        assert await drain.get_secret() == "drain-secret"

    async def test_binds_ciphertext_to_row_id(self, organization: Organization) -> None:
        drain = await build_drain(organization)

        with pytest.raises(InvalidTag):
            await drain.secret_encrypted.decrypt(id="not-the-row-id")


@pytest.mark.anyio
class TestOnePerOrganization:
    async def test_rejects_a_second_drain(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await save_fixture(await build_drain(organization))

        with pytest.raises(IntegrityError, match="ix_vercel_drains_organization_id"):
            async with session.begin_nested():
                await save_fixture(await build_drain(organization))

    async def test_allows_a_new_drain_after_deletion(
        self, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        deleted = await build_drain(organization)
        deleted.set_deleted_at()
        await save_fixture(deleted)

        drain = await build_drain(organization)
        await save_fixture(drain)

        assert drain.last_delivery_at is None
