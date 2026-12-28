import pytest
from sqlalchemy.exc import IntegrityError

from polar.models import Organization
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_federation_policy


@pytest.mark.anyio
class TestFederationPolicy:
    async def test_duplicate_rejected(
        self, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        await create_federation_policy(save_fixture, organization=organization)

        with pytest.raises(IntegrityError):
            await create_federation_policy(save_fixture, organization=organization)

    async def test_duplicate_allowed_after_deletion(
        self, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        deleted = await create_federation_policy(
            save_fixture, organization=organization
        )
        deleted.set_deleted_at()
        await save_fixture(deleted)

        await create_federation_policy(save_fixture, organization=organization)
