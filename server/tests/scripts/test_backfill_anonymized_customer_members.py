import pytest

from polar.kit.utils import utc_now
from polar.models import Organization
from polar.postgres import AsyncSession
from scripts.backfill_anonymized_customer_members import anonymize_batch, count_pending
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_customer, create_member


@pytest.mark.anyio
class TestBackfillAnonymizedCustomerMembers:
    async def test_only_members_of_deleted_and_anonymized_customers(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        members = {}
        for key, email, user_metadata, deleted in (
            ("metadata", None, {"__anonymized_at": "2026-01-01"}, True),
            ("legacy", "hash@anonymized.polar.sh", {}, True),
            ("deleted", "deleted@example.com", {}, True),
            ("active", "active@example.com", {}, False),
        ):
            customer = await create_customer(
                save_fixture,
                organization=organization,
                email=email or "metadata@example.com",
                user_metadata=user_metadata,
            )
            if email is None:
                customer.email = None
            if deleted:
                customer.deleted_at = utc_now()
            await save_fixture(customer)
            members[key] = await create_member(
                save_fixture,
                customer=customer,
                organization=organization,
                email=f"{key}-member@example.com",
            )

        assert await count_pending(session) == 2
        assert await anonymize_batch(session, batch_size=1) == 1
        assert await anonymize_batch(session, batch_size=10) == 1
        assert await anonymize_batch(session, batch_size=10) == 0

        for key, member in members.items():
            await session.refresh(member)
            assert member.email.endswith("@anonymized.polar.sh") is (
                key in {"metadata", "legacy"}
            )
