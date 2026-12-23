import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from pytest_mock import MockerFixture
from redis import RedisError

from polar.auth.models import AuthSubject
from polar.benefit.strategies.meter_credit.service import BenefitMeterCreditService
from polar.customer.service import customer as customer_service
from polar.customer_meter.repository import CustomerMeterRepository
from polar.customer_meter.service import CreditBalance
from polar.customer_meter.service import customer_meter as customer_meter_service
from polar.enums import SubscriptionRecurringInterval
from polar.event.repository import EventRepository
from polar.event.system import SystemEvent
from polar.kit.pagination import PaginationParams
from polar.kit.utils import generate_uuid, utc_now
from polar.meter.aggregation import (
    AggregationFunction,
    CountAggregation,
    LastAggregation,
    PropertyAggregation,
)
from polar.meter.filter import Filter, FilterClause, FilterConjunction, FilterOperator
from polar.models import (
    Customer,
    CustomerMeter,
    Event,
    Meter,
    Organization,
    StagedEvent,
    User,
    UserOrganization,
)
from polar.models.benefit import BenefitType
from polar.models.event import EventSource
from polar.postgres import AsyncSession
from polar.redis import Redis
from polar.reducer.service import reducer as reducer_service
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    METER_TEST_EVENT,
    create_active_subscription,
    create_benefit,
    create_customer,
    create_event,
    create_meter,
    create_product,
)


def lstr(s: str) -> str:
    """Generate a unique string by appending a random suffix."""
    return f"{s}_{uuid.uuid4().hex[:8]}"


@pytest.fixture
async def customer_with_external_id(
    save_fixture: SaveFixture, organization: Organization
) -> Customer:
    """Customer with external_id set - triggers UNION code path."""
    customer = Customer(
        organization=organization,
        email=lstr("customer-external@example.com"),
        external_id=lstr("ext_customer"),
    )
    await save_fixture(customer)
    return customer


@pytest.fixture
async def meter(
    save_fixture: SaveFixture, session: AsyncSession, organization: Organization
) -> Meter:
    meter = await create_meter(
        save_fixture,
        name="Lite Model Usage",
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
    await reducer_service.sync_meter(session, meter)
    return meter


@pytest.fixture
async def events(
    save_fixture: SaveFixture,
    session: AsyncSession,
    redis: Redis,
    customer: Customer,
    meter: Meter,
) -> list[Event]:
    timestamp = utc_now() - timedelta(seconds=10)
    e1 = await create_event(
        save_fixture,
        timestamp=timestamp + timedelta(seconds=1),
        ingested_at=timestamp + timedelta(seconds=1),
        organization=customer.organization,
        customer=customer,
        metadata={"tokens": 20, "model": "lite"},
    )
    await reducer_service.rollup(session, redis, customer.organization_id, [e1])
    r1 = await create_event(
        save_fixture,
        timestamp=timestamp + timedelta(seconds=2),
        ingested_at=timestamp + timedelta(seconds=2),
        organization=customer.organization,
        customer=customer,
        source=EventSource.system,
        name=SystemEvent.meter_reset,
        metadata={"meter_id": str(meter.id)},
    )
    await reducer_service.handle_system_event(session, r1)
    post_reset_usage = [
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=3),
            ingested_at=timestamp + timedelta(seconds=3),
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 10, "model": "lite"},
        ),
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=4),
            ingested_at=timestamp + timedelta(seconds=4),
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 10, "model": "lite"},
        ),
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=5),
            ingested_at=timestamp + timedelta(seconds=5),
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 0, "model": "lite"},
        ),
    ]
    c1 = await create_event(
        save_fixture,
        timestamp=timestamp + timedelta(seconds=6),
        ingested_at=timestamp + timedelta(seconds=6),
        organization=customer.organization,
        customer=customer,
        source=EventSource.system,
        name=SystemEvent.meter_credited,
        metadata={"units": 10, "meter_id": str(meter.id)},
    )
    await reducer_service.handle_system_event(session, c1)
    # Events that should not be considered by the meter
    e_other = await create_event(
        save_fixture,
        timestamp=timestamp + timedelta(seconds=7),
        ingested_at=timestamp + timedelta(seconds=7),
        organization=customer.organization,
        customer=customer,
        metadata={"tokens": 100, "model": "pro"},
    )
    await reducer_service.rollup(
        session, redis, customer.organization_id, [*post_reset_usage, e_other]
    )
    c_other = await create_event(
        save_fixture,
        timestamp=timestamp + timedelta(seconds=8),
        ingested_at=timestamp + timedelta(seconds=8),
        organization=customer.organization,
        customer=customer,
        source=EventSource.system,
        name=SystemEvent.meter_credited,
        metadata={"units": 10, "meter_id": str(uuid.uuid4())},
    )
    await reducer_service.handle_system_event(session, c_other)
    return [e1, r1, *post_reset_usage, c1, e_other, c_other]


@pytest.fixture
async def events_for_external_customer(
    save_fixture: SaveFixture,
    session: AsyncSession,
    redis: Redis,
    customer_with_external_id: Customer,
    meter: Meter,
) -> list[Event]:
    """Events for a customer with external_id."""
    timestamp = utc_now() - timedelta(seconds=10)
    created = [
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=1),
            organization=customer_with_external_id.organization,
            customer=customer_with_external_id,
            metadata={"tokens": 15, "model": "lite"},
        ),
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=2),
            organization=customer_with_external_id.organization,
            customer=customer_with_external_id,
            metadata={"tokens": 25, "model": "lite"},
        ),
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=3),
            organization=customer_with_external_id.organization,
            customer=customer_with_external_id,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 50, "meter_id": str(meter.id)},
        ),
    ]
    await reducer_service.rollup(
        session,
        redis,
        customer_with_external_id.organization_id,
        [e for e in created if e.source == EventSource.user],
    )
    for event in created:
        if event.source == EventSource.system:
            await reducer_service.handle_system_event(session, event)
    return created


@pytest.mark.anyio
class TestUpdateCustomerMeter:
    async def test_no_matching_event_not_existing_customer_meter(
        self, session: AsyncSession, redis: Redis, customer: Customer, meter: Meter
    ) -> None:
        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter
        )

        assert customer_meter is not None
        assert customer_meter.activated_at is None
        assert updated is False

    async def test_no_matching_event_existing_customer_meter(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        meter: Meter,
    ) -> None:
        customer_meter = CustomerMeter(
            customer=customer,
            meter=meter,
            consumed_units=Decimal(0),
            credited_units=0,
            balance=Decimal(0),
        )
        await save_fixture(customer_meter)

        (
            updated_customer_meter,
            updated,
        ) = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter
        )

        assert updated_customer_meter is not None
        assert updated_customer_meter == customer_meter
        assert updated_customer_meter.consumed_units == Decimal(0)
        assert updated_customer_meter.credited_units == Decimal(0)
        assert updated_customer_meter.balance == Decimal(0)

        assert updated is False

    async def test_new_customer_meter(
        self,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        events: list[Event],
        meter: Meter,
    ) -> None:
        before = utc_now()
        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter
        )
        after = utc_now()

        assert customer_meter is not None
        assert customer_meter.customer == customer
        assert customer_meter.meter == meter
        assert customer_meter.activated_at is not None
        assert before <= customer_meter.activated_at <= after
        assert customer_meter.consumed_units == Decimal(20)
        assert customer_meter.credited_units == Decimal(10)
        assert customer_meter.balance == Decimal(-10)
        assert customer_meter.last_balanced_event == events[-3]

        assert updated is True

    async def test_existing_customer_meter_new_event(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        events: list[Event],
        meter: Meter,
    ) -> None:
        customer_meter = CustomerMeter(
            customer=customer,
            meter=meter,
            last_balanced_event=events[2],
            consumed_units=Decimal(10),
            credited_units=0,
            balance=Decimal(-10),
            activated_at=utc_now(),
        )
        await save_fixture(customer_meter)

        (
            updated_customer_meter,
            updated,
        ) = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter
        )

        assert updated_customer_meter is not None
        assert customer_meter.consumed_units == Decimal(20)
        assert customer_meter.credited_units == Decimal(10)
        assert customer_meter.balance == Decimal(-10)
        assert updated_customer_meter.last_balanced_event == events[-3]

        assert updated is True

    async def test_existing_customer_meter_no_new_event(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        events: list[Event],
        meter: Meter,
    ) -> None:
        customer_meter = CustomerMeter(
            customer=customer,
            meter=meter,
            last_balanced_event=events[-3],
            consumed_units=Decimal(20),
            credited_units=10,
            balance=Decimal(-10),
        )
        await save_fixture(customer_meter)

        (
            updated_customer_meter,
            updated,
        ) = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter
        )

        assert updated_customer_meter is not None
        assert customer_meter.consumed_units == Decimal(20)
        assert customer_meter.credited_units == Decimal(10)
        assert customer_meter.balance == Decimal(-10)
        assert updated_customer_meter.last_balanced_event == events[-3]

        assert updated is False

    async def test_event_reset_last(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        meter: Meter,
    ) -> None:
        timestamp = utc_now() - timedelta(seconds=10)
        events = [
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=1),
                ingested_at=timestamp + timedelta(seconds=1),
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 20, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=2),
                ingested_at=timestamp + timedelta(seconds=2),
                organization=customer.organization,
                customer=customer,
                source=EventSource.system,
                name=SystemEvent.meter_reset,
                metadata={"meter_id": str(meter.id)},
            ),
        ]
        await reducer_service.rollup(
            session, redis, customer.organization_id, [events[0]]
        )
        await reducer_service.handle_system_event(session, events[1])
        customer_meter = CustomerMeter(
            customer=customer,
            meter=meter,
            last_balanced_event=events[0],
            consumed_units=Decimal(20),
            credited_units=10,
            balance=Decimal(-10),
            activated_at=utc_now(),
        )
        await save_fixture(customer_meter)

        (
            updated_customer_meter,
            updated,
        ) = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter
        )

        assert updated_customer_meter is not None
        assert customer_meter.consumed_units == Decimal(0)
        assert customer_meter.credited_units == Decimal(0)
        assert customer_meter.balance == Decimal(0)
        assert updated_customer_meter.last_balanced_event == events[-1]

        assert updated is True

    async def test_event_reset_last_ingested_before_timestamp(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        meter: Meter,
    ) -> None:
        timestamp = utc_now() - timedelta(seconds=10)
        events = [
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=1),
                ingested_at=timestamp + timedelta(seconds=1),
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 20, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=2),
                ingested_at=timestamp + timedelta(seconds=2, microseconds=-1),
                organization=customer.organization,
                customer=customer,
                source=EventSource.system,
                name=SystemEvent.meter_reset,
                metadata={"meter_id": str(meter.id)},
            ),
        ]
        await reducer_service.rollup(
            session, redis, customer.organization_id, [events[0]]
        )
        await reducer_service.handle_system_event(session, events[1])
        customer_meter = CustomerMeter(
            customer=customer,
            meter=meter,
            last_balanced_event=events[0],
            consumed_units=Decimal(20),
            credited_units=10,
            balance=Decimal(-10),
            activated_at=utc_now(),
        )
        await save_fixture(customer_meter)

        (
            updated_customer_meter,
            updated,
        ) = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter
        )

        assert updated_customer_meter is not None
        assert customer_meter.consumed_units == Decimal(0)
        assert customer_meter.credited_units == Decimal(0)
        assert customer_meter.balance == Decimal(0)
        assert updated_customer_meter.last_balanced_event == events[-1]

        assert updated is True

    async def test_customer_with_external_id(
        self,
        session: AsyncSession,
        redis: Redis,
        customer_with_external_id: Customer,
        events_for_external_customer: list[Event],
        meter: Meter,
    ) -> None:
        """
        Test that customers with external_id work correctly.
        """
        # Verify the customer has external_id (this is the key condition)
        assert customer_with_external_id.external_id is not None

        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer_with_external_id, meter
        )

        assert customer_meter is not None
        assert customer_meter.customer == customer_with_external_id
        assert customer_meter.meter == meter
        # 15 + 25 = 40 tokens consumed
        assert customer_meter.consumed_units == Decimal(40)
        # 50 units credited
        assert customer_meter.credited_units == Decimal(50)
        # balance = credited - consumed = 50 - 40 = 10
        assert customer_meter.balance == Decimal(10)
        assert customer_meter.last_balanced_event == events_for_external_customer[-1]

        assert updated is True

    async def test_credit_for_different_meter_ignored(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        meter: Meter,
    ) -> None:
        timestamp = utc_now() - timedelta(seconds=10)
        different_meter_id = uuid.uuid4()
        # Usage event
        usage_event = await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=1),
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 30, "model": "lite"},
        )
        await reducer_service.rollup(
            session, redis, customer.organization_id, [usage_event]
        )
        # Credit for our meter
        credit_event = await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=2),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 50, "meter_id": str(meter.id)},
        )
        await reducer_service.handle_system_event(session, credit_event)
        # Credit for different meter - should be ignored
        other_credit = await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=3),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 200, "meter_id": str(different_meter_id)},
        )
        await reducer_service.handle_system_event(session, other_credit)

        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter
        )

        assert customer_meter is not None
        assert customer_meter.consumed_units == Decimal(30)
        assert customer_meter.credited_units == Decimal(50)
        assert customer_meter.balance == Decimal(20)
        assert updated is True

    async def test_credit_for_different_meter_ignored_match_all_meter(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
    ) -> None:
        match_all_meter = await create_meter(
            save_fixture,
            filter=Filter(conjunction=FilterConjunction.and_, clauses=[]),
            aggregation=CountAggregation(),
            organization=customer.organization,
        )
        await reducer_service.sync_meter(session, match_all_meter)
        timestamp = utc_now() - timedelta(seconds=10)
        for offset, units, target_id in (
            (0, 50, match_all_meter.id),
            (1, 200, uuid.uuid4()),
        ):
            event = await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=offset),
                organization=customer.organization,
                customer=customer,
                source=EventSource.system,
                name=SystemEvent.meter_credited,
                metadata={"units": units, "meter_id": str(target_id)},
            )
            await reducer_service.handle_system_event(session, event)

        customer_meter, _ = await customer_meter_service.update_customer_meter(
            session, redis, customer, match_all_meter
        )

        assert customer_meter is not None
        assert customer_meter.credited_units == Decimal(50)

    async def test_multiple_credit_events(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        meter: Meter,
    ) -> None:
        timestamp = utc_now() - timedelta(seconds=10)
        # Multiple credit events should sum correctly
        for offset, units in ((1, 30), (2, 40), (3, 30)):
            event = await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=offset),
                organization=customer.organization,
                customer=customer,
                source=EventSource.system,
                name=SystemEvent.meter_credited,
                metadata={"units": units, "meter_id": str(meter.id)},
            )
            await reducer_service.handle_system_event(session, event)

        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter
        )

        assert customer_meter is not None
        assert customer_meter.consumed_units == Decimal(0)
        assert customer_meter.credited_units == Decimal(100)
        assert customer_meter.balance == Decimal(100)
        assert updated is True

    async def test_overdraft_before_the_grant_is_not_floored(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        meter: Meter,
    ) -> None:
        timestamp = utc_now() - timedelta(seconds=10)
        for units, reason in ((-123.5, "overdraft"), (2000, "benefit")):
            event = await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer,
                source=EventSource.system,
                name=SystemEvent.meter_credited,
                metadata={
                    "units": units,
                    "meter_id": str(meter.id),
                    "rollover": False,
                    "reason": reason,
                },
            )
            await reducer_service.handle_system_event(session, event)

        customer_meter, _ = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter
        )

        assert customer_meter is not None
        assert customer_meter.credited_units == Decimal("1876.5")
        assert customer_meter.balance == Decimal("1876.5")

    async def test_clamped_revoke_preserves_subsequent_credits(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        meter: Meter,
    ) -> None:
        first_benefit = await create_benefit(
            save_fixture,
            organization=customer.organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 100, "rollover": False},
        )
        second_benefit = await create_benefit(
            save_fixture,
            organization=customer.organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 50, "rollover": False},
        )
        benefit_service = BenefitMeterCreditService(session, redis)
        grant_properties = await benefit_service.grant(first_benefit, customer, {})
        await benefit_service.revoke(first_benefit, customer, grant_properties)
        await benefit_service.revoke(first_benefit, customer, grant_properties)
        await benefit_service.grant(second_benefit, customer, {})

        customer_meter = await CustomerMeterRepository.from_session(
            session
        ).get_by_customer_and_meter(customer.id, meter.id)

        assert customer_meter is not None
        assert customer_meter.consumed_units == Decimal(0)
        assert customer_meter.credited_units == Decimal(50)
        assert customer_meter.balance == Decimal(50)

    async def test_zero_token_events_counted(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        meter: Meter,
    ) -> None:
        timestamp = utc_now() - timedelta(seconds=10)
        # Events with tokens=0 should be counted in aggregation (sum is still 0)
        usage_events = [
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=1),
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 0, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=2),
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 0, "model": "lite"},
            ),
        ]
        await reducer_service.rollup(
            session, redis, customer.organization_id, usage_events
        )
        credit_event = await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=3),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 10, "meter_id": str(meter.id)},
        )
        await reducer_service.handle_system_event(session, credit_event)

        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter
        )

        assert customer_meter is not None
        assert customer_meter.consumed_units == Decimal(0)
        assert customer_meter.credited_units == Decimal(10)
        assert customer_meter.balance == Decimal(10)
        assert updated is True

    async def test_multiple_meter_resets(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        meter: Meter,
    ) -> None:
        timestamp = utc_now() - timedelta(seconds=10)
        # First reset
        e1 = await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=1),
            ingested_at=timestamp + timedelta(seconds=1),
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 100, "model": "lite"},
        )
        await reducer_service.rollup(session, redis, customer.organization_id, [e1])
        r1 = await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=2),
            ingested_at=timestamp + timedelta(seconds=2),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_reset,
            metadata={"meter_id": str(meter.id)},
        )
        await reducer_service.handle_system_event(session, r1)
        # Second reset
        e2 = await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=3),
            ingested_at=timestamp + timedelta(seconds=3),
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 50, "model": "lite"},
        )
        await reducer_service.rollup(session, redis, customer.organization_id, [e2])
        r2 = await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=4),
            ingested_at=timestamp + timedelta(seconds=4),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_reset,
            metadata={"meter_id": str(meter.id)},
        )
        await reducer_service.handle_system_event(session, r2)
        # Events after latest reset
        e3 = await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=5),
            ingested_at=timestamp + timedelta(seconds=5),
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 20, "model": "lite"},
        )
        await reducer_service.rollup(session, redis, customer.organization_id, [e3])
        c1 = await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=6),
            ingested_at=timestamp + timedelta(seconds=6),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 30, "meter_id": str(meter.id)},
        )
        await reducer_service.handle_system_event(session, c1)

        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter
        )

        assert customer_meter is not None
        # Only usage after the latest reset should be counted
        assert customer_meter.consumed_units == Decimal(20)
        assert customer_meter.credited_units == Decimal(30)
        assert customer_meter.balance == Decimal(10)
        assert updated is True

    async def test_unique_aggregation_with_external_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer_with_external_id: Customer,
        organization: Organization,
    ) -> None:
        from polar.meter.aggregation import UniqueAggregation

        meter = await create_meter(
            save_fixture,
            name="Unique Users",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="action", operator=FilterOperator.eq, value="login"
                    )
                ],
            ),
            aggregation=UniqueAggregation(property="user_id"),
            organization=organization,
        )
        await reducer_service.sync_meter(session, meter)

        timestamp = utc_now() - timedelta(seconds=10)
        created = [
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=1),
                organization=organization,
                customer=customer_with_external_id,
                metadata={"action": "login", "user_id": "user_a"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=2),
                organization=organization,
                customer=customer_with_external_id,
                metadata={"action": "login", "user_id": "user_b"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=3),
                organization=organization,
                external_customer_id=customer_with_external_id.external_id,
                metadata={"action": "login", "user_id": "user_a"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=4),
                organization=organization,
                external_customer_id=customer_with_external_id.external_id,
                metadata={"action": "login", "user_id": "user_c"},
            ),
        ]
        await reducer_service.rollup(session, redis, organization.id, created)

        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer_with_external_id, meter
        )

        assert customer_meter is not None
        # Should count 3 unique users: user_a, user_b, user_c
        assert customer_meter.consumed_units == Decimal(3)
        assert updated is True

    async def test_max_aggregation_with_external_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer_with_external_id: Customer,
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            name="Max Score",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="type", operator=FilterOperator.eq, value="score"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.max, property="value"
            ),
            organization=organization,
        )
        await reducer_service.sync_meter(session, meter)

        timestamp = utc_now() - timedelta(seconds=10)
        created = [
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=1),
                organization=organization,
                customer=customer_with_external_id,
                metadata={"type": "score", "value": 50},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=2),
                organization=organization,
                customer=customer_with_external_id,
                metadata={"type": "score", "value": 30},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=3),
                organization=organization,
                external_customer_id=customer_with_external_id.external_id,
                metadata={"type": "score", "value": 80},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=4),
                organization=organization,
                external_customer_id=customer_with_external_id.external_id,
                metadata={"type": "score", "value": 20},
            ),
        ]
        await reducer_service.rollup(session, redis, organization.id, created)

        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer_with_external_id, meter
        )

        assert customer_meter is not None
        assert customer_meter.consumed_units == Decimal(80)
        assert updated is True

    async def test_nested_property_aggregation_with_external_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer_with_external_id: Customer,
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            name="Max Tokens",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="type", operator=FilterOperator.eq, value="llm"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.max, property="_llm.total_tokens"
            ),
            organization=organization,
        )
        await reducer_service.sync_meter(session, meter)

        timestamp = utc_now() - timedelta(seconds=10)
        created = [
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=1),
                organization=organization,
                customer=customer_with_external_id,
                metadata={"type": "llm", "_llm": {"total_tokens": 200}},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=2),
                organization=organization,
                external_customer_id=customer_with_external_id.external_id,
                metadata={"type": "llm", "_llm": {"total_tokens": 100}},
            ),
        ]
        await reducer_service.rollup(session, redis, organization.id, created)

        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer_with_external_id, meter
        )

        assert customer_meter is not None
        assert customer_meter.consumed_units == Decimal(200)
        assert updated is True

    async def test_sum_aggregation_with_external_id_is_exact(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer_with_external_id: Customer,
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            name="Cost",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="type", operator=FilterOperator.eq, value="llm"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="cost"
            ),
            organization=organization,
        )
        await reducer_service.sync_meter(session, meter)

        timestamp = utc_now() - timedelta(seconds=10) - timedelta(minutes=15)
        created = [
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=1),
                organization=organization,
                customer=customer_with_external_id,
                metadata={"type": "llm", "cost": 0.1},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=2),
                organization=organization,
                external_customer_id=customer_with_external_id.external_id,
                metadata={"type": "llm", "cost": 0.2},
            ),
        ]
        await reducer_service.rollup(session, redis, organization.id, created)

        customer_meter, _ = await customer_meter_service.update_customer_meter(
            session, redis, customer_with_external_id, meter
        )

        assert customer_meter is not None
        assert customer_meter.consumed_units == Decimal("0.3")


@pytest.mark.anyio
class TestGetRolloverUnits:
    async def test_excludes_usage_at_or_after_cutoff(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
    ) -> None:
        cutoff = utc_now()
        await create_event(
            save_fixture,
            timestamp=cutoff - timedelta(seconds=2),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 100, "meter_id": str(meter.id), "rollover": True},
        )
        await create_event(
            save_fixture,
            timestamp=cutoff - timedelta(seconds=1),
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 20, "model": "lite"},
        )
        await create_event(
            save_fixture,
            timestamp=cutoff,
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 30, "model": "lite"},
        )

        rollover_units = await customer_meter_service.get_rollover_units(
            session, customer, meter, cutoff=cutoff
        )

        assert rollover_units == 80

    @pytest.mark.parametrize(
        ("credits", "usage_tokens", "expected_rollover"),
        [
            pytest.param([], 0, 0, id="no_events"),
            pytest.param(
                [{"units": 100, "rollover": False}],
                0,
                0,
                id="only_non_rollover_credits",
            ),
            pytest.param(
                [{"units": 100, "rollover": True}],
                0,
                100,
                id="only_rollover_credits_no_usage",
            ),
            pytest.param(
                [{"units": 100, "rollover": True}],
                50,
                50,
                id="rollover_partial_usage",
            ),
            pytest.param(
                [{"units": 100, "rollover": True}],
                100,
                0,
                id="rollover_full_usage",
            ),
            pytest.param(
                [{"units": 100, "rollover": True}],
                150,
                0,
                id="usage_exceeds_credits",
            ),
            pytest.param(
                [{"units": 80, "rollover": False}, {"units": 60, "rollover": True}],
                80,
                60,
                id="mixed_credits_exact_non_rollover_consumption",
            ),
            pytest.param(
                [{"units": 80, "rollover": False}, {"units": 60, "rollover": True}],
                100,
                40,
                id="mixed_credits_partial_rollover_consumption",
            ),
            pytest.param(
                [{"units": 80, "rollover": False}, {"units": 60, "rollover": True}],
                150,
                0,
                id="mixed_credits_usage_exceeds_total",
            ),
        ],
    )
    async def test_rollover_calculation(
        self,
        credits: list[dict[str, int | bool]],
        usage_tokens: int,
        expected_rollover: int,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
    ) -> None:
        timestamp = utc_now() - timedelta(seconds=10)
        # Create usage event if needed
        if usage_tokens > 0:
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=1),
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": usage_tokens, "model": "lite"},
            )

        # Create credit events
        for i, credit in enumerate(credits):
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=i + 2),
                organization=customer.organization,
                customer=customer,
                source=EventSource.system,
                name=SystemEvent.meter_credited,
                metadata={
                    "units": credit["units"],
                    "meter_id": str(meter.id),
                    "rollover": credit["rollover"],
                },
            )

        rollover_units = await customer_meter_service.get_rollover_units(
            session, customer, meter
        )

        assert rollover_units == expected_rollover

    async def test_no_events(
        self,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
    ) -> None:
        rollover_units = await customer_meter_service.get_rollover_units(
            session, customer, meter
        )

        assert rollover_units == 0

    async def test_only_usage_events(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
    ) -> None:
        timestamp = utc_now() - timedelta(seconds=10)
        await create_event(
            save_fixture,
            timestamp=timestamp,
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 50, "model": "lite"},
        )

        rollover_units = await customer_meter_service.get_rollover_units(
            session, customer, meter
        )

        assert rollover_units == 0

    async def test_after_meter_reset(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
    ) -> None:
        timestamp = utc_now() - timedelta(seconds=10)
        # Credit before reset - should be ignored
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=1),
            ingested_at=timestamp + timedelta(seconds=1),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 100, "meter_id": str(meter.id), "rollover": True},
        )
        # Reset event
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=2),
            ingested_at=timestamp + timedelta(seconds=2),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_reset,
            metadata={"meter_id": str(meter.id)},
        )
        # Credit after reset - should be counted
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=3),
            ingested_at=timestamp + timedelta(seconds=3),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 50, "meter_id": str(meter.id), "rollover": True},
        )

        rollover_units = await customer_meter_service.get_rollover_units(
            session, customer, meter
        )

        # Only the 50 rollover credit after reset should be counted
        assert rollover_units == 50

    async def test_credit_for_different_meter_ignored(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
    ) -> None:
        timestamp = utc_now() - timedelta(seconds=10)
        different_meter_id = uuid.uuid4()
        # Credit for our meter
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=1),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 50, "meter_id": str(meter.id), "rollover": True},
        )
        # Credit for different meter - should be ignored
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=2),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={
                "units": 200,
                "meter_id": str(different_meter_id),
                "rollover": True,
            },
        )

        rollover_units = await customer_meter_service.get_rollover_units(
            session, customer, meter
        )

        # Only the 50 for our meter should be counted
        assert rollover_units == 50

    async def test_clamped_revoke_preserves_subsequent_rollover_credits(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        meter: Meter,
    ) -> None:
        first_benefit = await create_benefit(
            save_fixture,
            organization=customer.organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 100, "rollover": True},
        )
        second_benefit = await create_benefit(
            save_fixture,
            organization=customer.organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 50, "rollover": True},
        )
        benefit_service = BenefitMeterCreditService(session, redis)
        grant_properties = await benefit_service.grant(first_benefit, customer, {})
        await benefit_service.revoke(first_benefit, customer, grant_properties)
        await benefit_service.revoke(first_benefit, customer, grant_properties)
        await benefit_service.grant(second_benefit, customer, {})

        rollover_units = await customer_meter_service.get_rollover_units(
            session, customer, meter
        )

        assert rollover_units == 50

    async def test_overdraft_eats_the_rollover_credits(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
    ) -> None:
        timestamp = utc_now() - timedelta(seconds=10)
        for units, rollover, reason in (
            (-30, False, "overdraft"),
            (100, True, "benefit"),
        ):
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer,
                source=EventSource.system,
                name=SystemEvent.meter_credited,
                metadata={
                    "units": units,
                    "meter_id": str(meter.id),
                    "rollover": rollover,
                    "reason": reason,
                },
            )

        rollover_units = await customer_meter_service.get_rollover_units(
            session, customer, meter
        )

        assert rollover_units == 70

    async def test_multiple_rollover_credits(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
    ) -> None:
        timestamp = utc_now() - timedelta(seconds=10)
        # Multiple rollover credits should sum
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=1),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 30, "meter_id": str(meter.id), "rollover": True},
        )
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=2),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 40, "meter_id": str(meter.id), "rollover": True},
        )
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=3),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 30, "meter_id": str(meter.id), "rollover": True},
        )

        rollover_units = await customer_meter_service.get_rollover_units(
            session, customer, meter
        )

        assert rollover_units == 100

    async def test_counts_staged_events(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
    ) -> None:

        cutoff = utc_now()
        await create_event(
            save_fixture,
            timestamp=cutoff - timedelta(seconds=3),
            ingested_at=cutoff - timedelta(seconds=3),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 100, "meter_id": str(meter.id), "rollover": True},
        )
        await create_event(
            save_fixture,
            timestamp=cutoff - timedelta(seconds=2),
            ingested_at=cutoff - timedelta(seconds=2),
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 20, "model": "lite"},
        )
        for ts, tokens in ((cutoff - timedelta(seconds=1), 15), (cutoff, 50)):
            await save_fixture(
                StagedEvent(
                    name=METER_TEST_EVENT,
                    source=EventSource.user,
                    timestamp=ts,
                    ingested_at=ts,
                    organization_id=customer.organization_id,
                    customer_id=customer.id,
                    user_metadata={"tokens": tokens, "model": "lite"},
                )
            )

        assert (
            await customer_meter_service.get_rollover_units(
                session, customer, meter, cutoff=cutoff
            )
            == 65
        )

    async def test_counts_staged_events_non_summable_and_external_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer_with_external_id: Customer,
    ) -> None:
        max_meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=PropertyAggregation(
                func=AggregationFunction.max, property="tokens"
            ),
        )
        await reducer_service.sync_meter(session, max_meter)

        now = utc_now()
        await create_event(
            save_fixture,
            timestamp=now - timedelta(seconds=3),
            ingested_at=now - timedelta(seconds=3),
            organization=organization,
            customer=customer_with_external_id,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 100, "meter_id": str(max_meter.id), "rollover": True},
        )
        await create_event(
            save_fixture,
            timestamp=now - timedelta(seconds=2),
            ingested_at=now - timedelta(seconds=2),
            organization=organization,
            customer=customer_with_external_id,
            metadata={"tokens": 30},
        )
        await save_fixture(
            StagedEvent(
                name=METER_TEST_EVENT,
                source=EventSource.user,
                timestamp=now - timedelta(seconds=1),
                ingested_at=now - timedelta(seconds=1),
                organization_id=organization.id,
                external_customer_id=customer_with_external_id.external_id,
                user_metadata={"tokens": 45},
            )
        )

        assert (
            await customer_meter_service.get_rollover_units(
                session, customer_with_external_id, max_meter
            )
            == 55
        )


@pytest.mark.anyio
class TestGetOverdraftUnits:
    async def test_usage_beyond_the_credits(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
    ) -> None:
        timestamp = utc_now() - timedelta(seconds=10)
        await create_event(
            save_fixture,
            timestamp=timestamp,
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 100, "meter_id": str(meter.id), "rollover": False},
        )
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=1),
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 123.5, "model": "lite"},
        )

        overdraft_units = await customer_meter_service.get_overdraft_units(
            session, customer, meter
        )

        assert overdraft_units == Decimal("23.5")

    async def test_credits_left(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await create_event(
            save_fixture,
            timestamp=utc_now(),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 100, "meter_id": str(meter.id), "rollover": False},
        )

        overdraft_units = await customer_meter_service.get_overdraft_units(
            session, customer, meter
        )

        assert overdraft_units == 0


@pytest.mark.anyio
class TestUpdateCustomer:
    async def test_archived_meter_excluded(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        events: list[Event],
        meter: Meter,
    ) -> None:
        """Test that archived meters are excluded from update_customer."""
        # Archive the meter
        meter.archived_at = utc_now()
        await save_fixture(meter)

        # Run update_customer - should not create customer_meter for archived meter
        await customer_meter_service.update_customer(session, redis, customer)

        # Check that no customer meter was created
        from polar.customer_meter.repository import CustomerMeterRepository

        repository = CustomerMeterRepository.from_session(session)
        customer_meter = await repository.get_by_customer_and_meter(
            customer.id, meter.id
        )
        assert customer_meter is None

    async def test_non_archived_meter_included(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        events: list[Event],
        meter: Meter,
    ) -> None:
        """Test that non-archived meters are included in update_customer."""
        # Meter is not archived by default
        assert meter.archived_at is None

        # Run update_customer - should create customer_meter
        await customer_meter_service.update_customer(session, redis, customer)

        # Check that customer meter was created
        from polar.customer_meter.repository import CustomerMeterRepository

        repository = CustomerMeterRepository.from_session(session)
        customer_meter = await repository.get_by_customer_and_meter(
            customer.id, meter.id
        )
        assert customer_meter is not None
        assert customer_meter.consumed_units > 0


@pytest.mark.anyio
class TestBulkEventProcessing:
    async def test_process_50k_events(
        self,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        """Test bulk event processing with 50k events."""
        event_repository = EventRepository.from_session(session)

        timestamp = utc_now() - timedelta(seconds=10)
        event_count = 50_000
        tokens_per_event = 10

        events = [
            {
                "id": generate_uuid(),
                "organization_id": organization.id,
                "customer_id": customer.id,
                "timestamp": timestamp + timedelta(microseconds=i),
                "ingested_at": timestamp + timedelta(microseconds=i),
                "source": EventSource.user,
                "name": METER_TEST_EVENT,
                "user_metadata": {"tokens": tokens_per_event, "model": "lite"},
            }
            for i in range(event_count)
        ]

        inserted_ids, duplicates = await event_repository.insert_batch(events)
        assert len(inserted_ids) == event_count
        assert duplicates == 0
        await reducer_service.rollup(
            session,
            redis,
            organization.id,
            [Event(**event) for event in events],
        )

        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter
        )

        assert customer_meter is not None
        assert updated is True
        assert customer_meter.consumed_units == Decimal(event_count * tokens_per_event)
        assert customer_meter.balance == Decimal(-event_count * tokens_per_event)


@pytest.fixture
async def late_usage(
    mocker: MockerFixture,
    save_fixture: SaveFixture,
    session: AsyncSession,
    redis: Redis,
    organization: Organization,
) -> tuple[Customer, Meter]:
    """A reset 30 minutes ago, 3 tokens timestamped after it, and 5 tokens timestamped
    before it but ingested after it."""
    mocker.patch("polar.reducer.service.enqueue_job")
    meter = await create_meter(
        save_fixture,
        organization=organization,
        aggregation=PropertyAggregation(
            func=AggregationFunction.sum, property="tokens"
        ),
    )
    await reducer_service.sync_meter(session, meter)
    customer = await create_customer(save_fixture, organization=organization)
    now = utc_now()
    reset_at = now - timedelta(minutes=30)
    await create_event(
        save_fixture,
        organization=organization,
        customer=customer,
        source=EventSource.system,
        name=SystemEvent.meter_reset,
        timestamp=reset_at,
        ingested_at=reset_at,
        metadata={"meter_id": str(meter.id)},
    )
    events = [
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            timestamp=timestamp,
            ingested_at=ingested_at,
            metadata={"tokens": tokens},
        )
        for timestamp, ingested_at, tokens in (
            (now - timedelta(minutes=60), now - timedelta(minutes=60), 2),
            (now - timedelta(minutes=10), now - timedelta(minutes=10), 3),
            (now - timedelta(minutes=40), now, 5),
        )
    ]
    await reducer_service.rollup(session, redis, organization.id, events)
    return customer, meter


@pytest.mark.anyio
class TestUpdateCustomerMeterFromReducer:
    async def test_counts_usage_timestamped_since_the_reset(
        self,
        session: AsyncSession,
        redis: Redis,
        late_usage: tuple[Customer, Meter],
    ) -> None:
        customer, meter = late_usage

        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter, activate_meter=True
        )

        assert updated is True
        assert customer_meter is not None
        assert customer_meter.consumed_units == Decimal(3)

    async def test_reads_usage_when_redis_fails(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        late_usage: tuple[Customer, Meter],
    ) -> None:
        customer, meter = late_usage
        mocker.patch(
            "polar.reducer.redis_store.get_many_bucket_totals", side_effect=RedisError
        )

        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter, activate_meter=True
        )

        assert updated is True
        assert customer_meter is not None
        assert customer_meter.consumed_units == Decimal(3)

    async def test_last_meter_updates_from_reducer(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
    ) -> None:
        last_meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=LastAggregation(property="seats"),
        )
        await reducer_service.sync_meter(session, last_meter)
        customer = await create_customer(save_fixture, organization=organization)
        now = utc_now()
        events = [
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                timestamp=now - timedelta(seconds=20),
                ingested_at=now - timedelta(seconds=20),
                metadata={"seats": 10},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                timestamp=now - timedelta(seconds=10),
                ingested_at=now - timedelta(seconds=10),
                metadata={"seats": 4},
            ),
        ]
        await reducer_service.rollup(session, redis, organization.id, events)

        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer, last_meter, activate_meter=True
        )
        assert updated is True
        assert customer_meter is not None
        assert customer_meter.consumed_units == Decimal(4)

    async def test_last_meter_reads_usage_when_redis_fails(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
    ) -> None:
        last_meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=LastAggregation(property="seats"),
        )
        await reducer_service.sync_meter(session, last_meter)
        customer = await create_customer(save_fixture, organization=organization)
        now = utc_now()
        events = [
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                timestamp=now - timedelta(minutes=20),
                ingested_at=now - timedelta(minutes=20),
                metadata={"seats": 10},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                timestamp=now - timedelta(seconds=10),
                ingested_at=now - timedelta(seconds=10),
                metadata={"seats": 6},
            ),
        ]
        await reducer_service.rollup(session, redis, organization.id, events)
        mocker.patch(
            "polar.reducer.redis_store.get_many_bucket_totals", side_effect=RedisError
        )

        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer, last_meter, activate_meter=True
        )
        assert updated is True
        assert customer_meter is not None
        assert customer_meter.consumed_units == Decimal(6)

    async def test_last_meter_rollover_and_overdraft_at_cutoff(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
    ) -> None:
        last_meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=LastAggregation(property="seats"),
        )
        await reducer_service.sync_meter(session, last_meter)
        customer = await create_customer(save_fixture, organization=organization)
        now = utc_now()
        cutoff = now - timedelta(minutes=12)
        credit_event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            timestamp=now - timedelta(minutes=30),
            ingested_at=now - timedelta(minutes=30),
            metadata={"meter_id": str(last_meter.id), "units": 10, "rollover": True},
        )
        await reducer_service.handle_system_event(session, credit_event)
        usage_events = [
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                timestamp=now - timedelta(minutes=25),
                ingested_at=now - timedelta(minutes=25),
                metadata={"seats": 15},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                timestamp=cutoff - timedelta(seconds=30),
                ingested_at=cutoff - timedelta(seconds=30),
                metadata={"seats": 7},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                timestamp=cutoff + timedelta(seconds=30),
                ingested_at=cutoff + timedelta(seconds=30),
                metadata={"seats": 20},
            ),
        ]
        await reducer_service.rollup(session, redis, organization.id, usage_events)

        rollover = await customer_meter_service.get_rollover_units(
            session, customer, last_meter, cutoff=cutoff
        )
        overdraft = await customer_meter_service.get_overdraft_units(
            session, customer, last_meter, cutoff=cutoff
        )
        assert rollover == Decimal(3)
        assert overdraft == Decimal(0)


@pytest.mark.anyio
class TestUpdateCustomerOnReducerBilling:
    async def test_reads_usage_from_the_reducer(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        late_usage: tuple[Customer, Meter],
    ) -> None:
        customer, meter = late_usage

        await customer_meter_service.update_customer(session, redis, customer)

        customer_meter = await CustomerMeterRepository.from_session(
            session
        ).get_by_customer_and_meter(customer.id, meter.id)
        assert customer_meter is not None
        assert customer_meter.consumed_units == Decimal(3)

    async def test_direct_meter_update_refreshes_the_customers_subscription_meters(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        late_usage: tuple[Customer, Meter],
    ) -> None:
        customer, meter = late_usage
        organization = customer.organization
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(100), None, "usd")],
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        enqueue_job = mocker.patch("polar.customer_meter.service.enqueue_job")

        await customer_meter_service.update_customer_meter(
            session, redis, customer, meter, activate_meter=True
        )

        enqueue_job.assert_any_call("subscription.update_meters", subscription.id)

    async def test_refreshes_the_customers_subscription_meters_once(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        late_usage: tuple[Customer, Meter],
    ) -> None:
        customer, meter = late_usage
        organization = customer.organization
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(100), None, "usd")],
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        other_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        await reducer_service.sync_meter(session, other_meter)
        enqueue_job = mocker.patch("polar.customer_meter.service.enqueue_job")

        await customer_meter_service.update_customer(session, redis, customer)

        repository = CustomerMeterRepository.from_session(session)
        for updated_meter in (meter, other_meter):
            customer_meter = await repository.get_by_customer_and_meter(
                customer.id, updated_meter.id
            )
            assert customer_meter is not None
            assert customer_meter.last_balanced_event_id is not None
        assert [
            call
            for call in enqueue_job.call_args_list
            if call.args[0] == "subscription.update_meters"
        ] == [mocker.call("subscription.update_meters", subscription.id)]

    async def test_reads_credits_from_credit_reducer(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        credit_event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"meter_id": str(meter.id), "units": 75, "rollover": False},
        )
        await reducer_service.handle_system_event(session, credit_event)
        get_credit_balance = mocker.patch.object(
            customer_meter_service, "_get_credit_balance"
        )

        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter, activate_meter=True
        )

        assert updated is True
        assert customer_meter is not None
        assert customer_meter.credited_units == 75
        assert customer_meter.balance == Decimal(75)
        get_credit_balance.assert_not_called()

    async def test_update_customer_meter_preserves_negative_overdraft_and_decimals(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        customer: Customer,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        await reducer_service.sync_meter(session, meter)
        overdraft_event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={
                "meter_id": str(meter.id),
                "units": -123.5,
                "rollover": False,
                "reason": "overdraft",
            },
        )
        await reducer_service.handle_system_event(session, overdraft_event)
        get_credit_balance = mocker.patch.object(
            customer_meter_service, "_get_credit_balance"
        )

        customer_meter, updated = await customer_meter_service.update_customer_meter(
            session, redis, customer, meter, activate_meter=True
        )

        assert updated is True
        assert customer_meter is not None
        assert customer_meter.credited_units == Decimal("-123.5")
        assert customer_meter.balance == Decimal("-123.5")
        get_credit_balance.assert_not_called()


@pytest.fixture
async def stale_customer_meter(
    save_fixture: SaveFixture, late_usage: tuple[Customer, Meter]
) -> CustomerMeter:
    customer, meter = late_usage
    customer_meter = CustomerMeter(
        customer=customer,
        meter=meter,
        consumed_units=Decimal(0),
        credited_units=0,
        balance=Decimal(0),
    )
    await save_fixture(customer_meter)
    return customer_meter


@pytest.mark.anyio
class TestGetReducerUnits:
    @pytest.mark.auth
    async def test_reads_the_reducer(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        stale_customer_meter: CustomerMeter,
    ) -> None:
        session.expunge_all()

        customer_meter = await customer_meter_service.get(
            session, redis, auth_subject, stale_customer_meter.id
        )

        assert customer_meter is not None
        assert customer_meter.consumed_units == Decimal(3)
        assert customer_meter.credited_units == 0
        assert customer_meter.balance == Decimal(-3)
        assert customer_meter not in session.dirty

    @pytest.mark.auth
    async def test_falls_back_to_postgres_when_redis_fails(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        stale_customer_meter: CustomerMeter,
    ) -> None:
        session.expunge_all()
        mocker.patch(
            "polar.reducer.redis_store.get_many_bucket_totals", side_effect=RedisError
        )

        results, _ = await customer_meter_service.list(
            session, redis, auth_subject, pagination=PaginationParams(1, 10)
        )

        assert [result.consumed_units for result in results] == [Decimal(3)]


@pytest.mark.anyio
class TestCustomerStateReducerUnits:
    async def test_caches_the_stored_units_and_reads_the_reducer(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        stale_customer_meter: CustomerMeter,
    ) -> None:
        customer = stale_customer_meter.customer

        state = await customer_service.get_state(session, redis, customer)
        cached_state = await customer_service.get_state(session, redis, customer)

        assert [meter.consumed_units for meter in state.active_meters] == [3]
        assert [meter.balance for meter in state.active_meters] == [-3]
        assert [meter.consumed_units for meter in cached_state.active_meters] == [3]
        raw_state = await redis.get(f"polar:customer_state:v11:{customer.id}")
        assert raw_state is not None
        assert b'"consumed_units":0.0' in raw_state

    async def test_falls_back_to_postgres_when_redis_fails(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        stale_customer_meter: CustomerMeter,
    ) -> None:
        customer = stale_customer_meter.customer
        await customer_service.get_state(session, redis, customer)
        mocker.patch(
            "polar.reducer.redis_store.get_many_bucket_totals", side_effect=RedisError
        )

        state = await customer_service.get_state(session, redis, customer)

        assert [meter.consumed_units for meter in state.active_meters] == [3]


class TestCreditBalance:
    @pytest.mark.parametrize(
        ("non_rollover", "rollover", "overdraft", "consumed", "expected_unused"),
        [
            (
                Decimal(100),
                Decimal(50),
                Decimal(0),
                Decimal(0),
                (Decimal(50), Decimal(100)),
            ),
            (
                Decimal(100),
                Decimal(50),
                Decimal(0),
                Decimal(-20),
                (Decimal(50), Decimal(100)),
            ),
            (
                Decimal(100),
                Decimal(50),
                Decimal(0),
                Decimal(60),
                (Decimal(50), Decimal(40)),
            ),
            (
                Decimal(100),
                Decimal(50),
                Decimal(0),
                Decimal(120),
                (Decimal(30), Decimal(0)),
            ),
            (
                Decimal(100),
                Decimal(50),
                Decimal(0),
                Decimal(200),
                (Decimal(0), Decimal(0)),
            ),
            (
                Decimal(-10),
                Decimal(50),
                Decimal(0),
                Decimal(10),
                (Decimal(30), Decimal(0)),
            ),
            (
                Decimal(0),
                Decimal(100),
                Decimal(-30),
                Decimal(0),
                (Decimal(70), Decimal(0)),
            ),
            (
                Decimal(2000),
                Decimal(0),
                Decimal("-123.5"),
                Decimal(0),
                (Decimal(0), Decimal("1876.5")),
            ),
            (
                Decimal(0),
                Decimal(10),
                Decimal(-30),
                Decimal(0),
                (Decimal(0), Decimal(0)),
            ),
        ],
    )
    def test_unused_after_draws_non_rollover_first(
        self,
        non_rollover: Decimal,
        rollover: Decimal,
        overdraft: Decimal,
        consumed: Decimal,
        expected_unused: tuple[Decimal, Decimal],
    ) -> None:
        balance = CreditBalance(
            non_rollover=non_rollover, rollover=rollover, overdraft=overdraft
        )
        assert balance.unused_after(consumed) == expected_unused

    @pytest.mark.parametrize(
        ("non_rollover", "rollover", "overdraft", "consumed", "expected_overdraft"),
        [
            (Decimal(100), Decimal(0), Decimal(0), Decimal("123.5"), Decimal("23.5")),
            (Decimal(100), Decimal(0), Decimal(0), Decimal(50), Decimal(0)),
            (Decimal(0), Decimal(0), Decimal("-123.5"), Decimal(0), Decimal("123.5")),
            (Decimal(0), Decimal(0), Decimal("-123.5"), Decimal(10), Decimal("133.5")),
            (Decimal(0), Decimal(10), Decimal(-30), Decimal(0), Decimal(20)),
            (Decimal(0), Decimal(100), Decimal(-30), Decimal(80), Decimal(10)),
            (Decimal(-20), Decimal(5), Decimal(0), Decimal(0), Decimal(0)),
        ],
    )
    def test_overdraft_after(
        self,
        non_rollover: Decimal,
        rollover: Decimal,
        overdraft: Decimal,
        consumed: Decimal,
        expected_overdraft: Decimal,
    ) -> None:
        balance = CreditBalance(
            non_rollover=non_rollover, rollover=rollover, overdraft=overdraft
        )
        assert balance.overdraft_after(consumed) == expected_overdraft

    @pytest.mark.parametrize(
        (
            "non_rollover",
            "rollover",
            "overdraft",
            "expected_raw_total",
            "expected_total",
            "expected_non_rollover",
            "expected_rollover",
        ),
        [
            (
                Decimal(40),
                Decimal(60),
                Decimal(0),
                Decimal(100),
                Decimal(100),
                Decimal(40),
                Decimal(60),
            ),
            (
                Decimal(-20),
                Decimal(50),
                Decimal(0),
                Decimal(30),
                Decimal(30),
                Decimal(0),
                Decimal(30),
            ),
            (
                Decimal(-20),
                Decimal(5),
                Decimal(0),
                Decimal(-15),
                Decimal(0),
                Decimal(0),
                Decimal(0),
            ),
            (
                Decimal(0),
                Decimal(0),
                Decimal("-123.5"),
                Decimal("-123.5"),
                Decimal("-123.5"),
                Decimal(0),
                Decimal(0),
            ),
            (
                Decimal(2000),
                Decimal(0),
                Decimal("-123.5"),
                Decimal("1876.5"),
                Decimal("1876.5"),
                Decimal(2000),
                Decimal(0),
            ),
        ],
    )
    def test_totals_and_available_for_debit(
        self,
        non_rollover: Decimal,
        rollover: Decimal,
        overdraft: Decimal,
        expected_raw_total: Decimal,
        expected_total: Decimal,
        expected_non_rollover: Decimal,
        expected_rollover: Decimal,
    ) -> None:
        balance = CreditBalance(
            non_rollover=non_rollover, rollover=rollover, overdraft=overdraft
        )
        assert balance.raw_total == expected_raw_total
        assert balance.total == expected_total
        assert balance.available_for_debit(rollover=False) == expected_non_rollover
        assert balance.available_for_debit(rollover=True) == expected_rollover
