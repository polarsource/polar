from datetime import timedelta

import pytest

from polar.dispute.evidence_pack import RECORDS_DIVIDER
from polar.dispute.evidence_pack import evidence_pack as evidence_pack_service
from polar.kit.utils import utc_now
from polar.models import Customer, Organization, Product
from polar.models.order import OrderStatus
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_benefit,
    create_benefit_grant,
    create_dispute_case,
    create_order,
)


@pytest.mark.anyio
class TestBuild:
    async def test_reports_purchase_access_and_earlier_orders(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        await create_order(
            save_fixture,
            customer=customer,
            product=product,
            status=OrderStatus.partially_refunded,
            created_at=utc_now() - timedelta(days=30),
        )
        case = await create_dispute_case(save_fixture, organization, customer, product)
        payment = case.dispute.payment
        payment.method_metadata = {"brand": "visa", "last4": "4242"}
        await save_fixture(payment)
        benefit = await create_benefit(
            save_fixture, organization=organization, description="Pro access"
        )
        await create_benefit_grant(
            save_fixture, customer, benefit, granted=False, order=case.dispute.order
        )

        case.evidence = {"access_activity_log": {"text": "Signed in on 2026-12-01"}}
        await save_fixture(case)

        records = await evidence_pack_service.build(session, case)

        polar_records, merchant_records = records.split(RECORDS_DIVIDER)
        assert polar_records.startswith("RECORDS FROM POLAR\n")
        assert f"<{customer.email}>" in polar_records
        assert "$10.00 by Visa ending in 4242" in polar_records
        assert "Access granted: Pro access (Custom), revoked" in polar_records
        assert "Earlier paid orders that were not disputed: 1" in polar_records
        assert f"RECORDS FROM {organization.display_name.upper()}\n" in merchant_records
        assert merchant_records.endswith("Signed in on 2026-12-01\n")
