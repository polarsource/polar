import uuid

import pytest

from polar.customer_meter.repository import CustomerMeterRepository
from polar.meter.aggregation import (
    AggregationFunction,
    PropertyAggregation,
)
from polar.meter.filter import Filter, FilterClause, FilterConjunction, FilterOperator
from polar.models import Customer, Meter, Organization
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_meter


@pytest.fixture
async def meter(save_fixture: SaveFixture, organization: Organization) -> Meter:
    return await create_meter(
        save_fixture,
        name=f"Usage {uuid.uuid4().hex[:8]}",
        filter=Filter(
            conjunction=FilterConjunction.and_,
            clauses=[
                FilterClause(property="model", operator=FilterOperator.eq, value="lite")
            ],
        ),
        aggregation=PropertyAggregation(
            func=AggregationFunction.sum, property="tokens"
        ),
        organization=organization,
    )


@pytest.mark.anyio
class TestEnsureExists:
    async def test_creates_when_missing_and_is_idempotent(
        self, session: AsyncSession, customer: Customer, meter: Meter
    ) -> None:
        repository = CustomerMeterRepository.from_session(session)

        await repository.ensure_exists(customer.id, meter.id)
        first = await repository.get_by_customer_and_meter(customer.id, meter.id)
        assert first is not None

        await repository.ensure_exists(customer.id, meter.id)
        second = await repository.get_by_customer_and_meter(customer.id, meter.id)
        assert second is not None
        assert second.id == first.id

    async def test_ensure_exists_multiple(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        other_meter = await create_meter(
            save_fixture, organization=organization, id=uuid.uuid4()
        )
        repository = CustomerMeterRepository.from_session(session)

        await repository.ensure_exists(customer.id, meter.id, other_meter.id)
        await repository.ensure_exists(customer.id, meter.id, other_meter.id)

        all_meters = await repository.get_all_by_customer(customer.id)
        assert {cm.meter_id for cm in all_meters} == {meter.id, other_meter.id}
