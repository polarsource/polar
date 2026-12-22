import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import time_machine
from pytest_mock import MockerFixture
from redis import RedisError
from sqlalchemy.orm import joinedload

from polar.auth.models import AuthSubject
from polar.benefit.strategies.meter_credit.service import BenefitMeterCreditService
from polar.customer.service import customer as customer_service
from polar.customer_meter.repository import CustomerMeterRepository
from polar.customer_meter.service import CreditBalance
from polar.customer_meter.service import customer_meter as customer_meter_service
from polar.enums import SubscriptionRecurringInterval
from polar.event.system import SystemEvent
from polar.kit.pagination import PaginationParams
from polar.kit.utils import utc_now
from polar.meter.aggregation import (
    AggregationFunction,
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
from polar.reducer import cache as reducer_cache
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
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        events: list[Event],
        meter: Meter,
    ) -> None:
        """Test that non-archived meters are included in update_customer."""
        assert meter.archived_at is None

        await customer_meter_service.update_customer(session, redis, customer)

        repository = CustomerMeterRepository.from_session(session)
        customer_meter = await repository.get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.consumed_units == Decimal(20)
        assert customer_meter.credited_units == Decimal(10)
        assert customer_meter.balance == Decimal(-10)

    async def test_meter_without_activity_excluded(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        meter: Meter,
    ) -> None:
        enqueue_job = mocker.patch("polar.customer_meter.service.enqueue_job")

        await customer_meter_service.update_customer(session, redis, customer)

        repository = CustomerMeterRepository.from_session(session)
        customer_meter = await repository.get_by_customer_and_meter(
            customer.id, meter.id
        )
        assert customer_meter is None
        enqueue_job.assert_not_called()

    async def test_only_active_meter_created_when_org_has_inactive_meters(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        events: list[Event],
        meter: Meter,
    ) -> None:
        inactive_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            name="Inactive Meter",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="never"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
            organization=customer.organization,
        )
        await reducer_service.sync_meter(session, inactive_meter)

        await customer_meter_service.update_customer(session, redis, customer)

        repository = CustomerMeterRepository.from_session(session)
        assert (
            await repository.get_by_customer_and_meter(customer.id, meter.id)
            is not None
        )
        assert (
            await repository.get_by_customer_and_meter(customer.id, inactive_meter.id)
            is None
        )

    async def test_customer_with_external_id(
        self,
        session: AsyncSession,
        redis: Redis,
        customer_with_external_id: Customer,
        events_for_external_customer: list[Event],
        meter: Meter,
    ) -> None:
        await customer_meter_service.update_customer(
            session, redis, customer_with_external_id
        )

        repository = CustomerMeterRepository.from_session(session)
        customer_meter = await repository.get_by_customer_and_meter(
            customer_with_external_id.id,
            meter.id,
            options=(joinedload(CustomerMeter.customer),),
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.consumed_units == Decimal(40)
        assert customer_meter.credited_units == Decimal(50)
        assert customer_meter.balance == Decimal(10)

    async def test_hot_redis_usage_creates_shell_and_falls_back_on_redis_error(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        meter: Meter,
    ) -> None:
        event = await create_event(
            save_fixture,
            timestamp=utc_now(),
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 12, "model": "lite"},
        )
        await reducer_service.rollup(session, redis, customer.organization_id, [event])

        await customer_meter_service.update_customer(session, redis, customer)

        repository = CustomerMeterRepository.from_session(session)
        customer_meter = await repository.get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.consumed_units == Decimal(12)

        other_customer = await create_customer(
            save_fixture, organization=customer.organization
        )
        other_event = await create_event(
            save_fixture,
            timestamp=utc_now(),
            organization=customer.organization,
            customer=other_customer,
            metadata={"tokens": 7, "model": "lite"},
        )
        await reducer_service.rollup(
            session, redis, customer.organization_id, [other_event]
        )
        mocker.patch(
            "polar.reducer.redis_store.get_many_bucket_totals", side_effect=RedisError
        )

        await customer_meter_service.update_customer(session, redis, other_customer)

        other_meter = await repository.get_by_customer_and_meter(
            other_customer.id, meter.id
        )
        assert other_meter is not None

    async def test_future_timestamped_hot_redis_event_within_tolerance(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        meter: Meter,
    ) -> None:
        now = datetime(2026, 1, 1, 12, 4, 58, tzinfo=UTC)
        future_ts = datetime(2026, 1, 1, 12, 5, 1, tzinfo=UTC)
        with time_machine.travel(now, tick=False):
            event = await create_event(
                save_fixture,
                timestamp=future_ts,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 5, "model": "lite"},
            )
            await reducer_service.rollup(
                session, redis, customer.organization_id, [event]
            )
            await customer_meter_service.update_customer(session, redis, customer)

        repository = CustomerMeterRepository.from_session(session)
        assert (
            await repository.get_by_customer_and_meter(customer.id, meter.id)
            is not None
        )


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
        session: AsyncSession,
        redis: Redis,
        late_usage: tuple[Customer, Meter],
    ) -> None:
        customer, meter = late_usage

        await customer_meter_service.update_customer(session, redis, customer)

        customer_meter = await CustomerMeterRepository.from_session(
            session
        ).get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.consumed_units == Decimal(3)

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
        await reducer_cache.invalidate(redis, organization.id)
        other_event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            timestamp=utc_now() - timedelta(minutes=10),
            metadata={"tokens": 5},
        )
        await reducer_service.rollup(session, redis, organization.id, [other_event])
        enqueue_job = mocker.patch("polar.customer_meter.service.enqueue_job")

        await customer_meter_service.update_customer(session, redis, customer)

        repository = CustomerMeterRepository.from_session(session)
        for updated_meter in (meter, other_meter):
            customer_meter = await repository.get_by_customer_and_meter(
                customer.id, updated_meter.id
            )
            assert customer_meter is not None
        assert enqueue_job.call_args_list == [
            mocker.call("customer.state_changed", customer.id),
            mocker.call("subscription.update_meters", subscription.id),
        ]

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

        await customer_meter_service.update_customer(session, redis, customer)

        customer_meter = await CustomerMeterRepository.from_session(
            session
        ).get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.credited_units == 75
        assert customer_meter.balance == Decimal(75)
        get_credit_balance.assert_not_called()

    async def test_preserves_negative_overdraft_and_decimals(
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

        await customer_meter_service.update_customer(session, redis, customer)

        customer_meter = await CustomerMeterRepository.from_session(
            session
        ).get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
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
                Decimal(40),
                Decimal(60),
            ),
            (
                Decimal(-20),
                Decimal(50),
                Decimal(0),
                Decimal(30),
                Decimal(0),
                Decimal(30),
            ),
            (
                Decimal(-20),
                Decimal(5),
                Decimal(0),
                Decimal(0),
                Decimal(0),
                Decimal(0),
            ),
            (
                Decimal(0),
                Decimal(0),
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
        expected_total: Decimal,
        expected_non_rollover: Decimal,
        expected_rollover: Decimal,
    ) -> None:
        balance = CreditBalance(
            non_rollover=non_rollover, rollover=rollover, overdraft=overdraft
        )
        assert balance.total == expected_total
        assert balance.available_for_debit(rollover=False) == expected_non_rollover
        assert balance.available_for_debit(rollover=True) == expected_rollover
