import pytest
from sqlalchemy.exc import IntegrityError

from polar.models import FederationPolicy, Organization
from tests.fixtures.database import SaveFixture


def _build(organization: Organization) -> FederationPolicy:
    return FederationPolicy(
        issuer="https://token.actions.githubusercontent.com",
        audience="polar",
        subject="repo:acme/app:ref:refs/heads/main",
        scope="products:read orders:read",
        organization=organization,
    )


@pytest.mark.anyio
class TestFederationPolicy:
    async def test_duplicate_rejected(
        self, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        await save_fixture(_build(organization))

        with pytest.raises(IntegrityError):
            await save_fixture(_build(organization))

    async def test_duplicate_allowed_after_deletion(
        self, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        deleted = _build(organization)
        deleted.set_deleted_at()
        await save_fixture(deleted)

        await save_fixture(_build(organization))
