import uuid
from collections import Counter
from datetime import timedelta
from decimal import Decimal
from typing import Any, Literal
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from pydantic import MISSING, ValidationError
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.auth.models import AuthSubject
from polar.enums import SubscriptionRecurringInterval
from polar.event.repository import EventRepository
from polar.event.service import event as event_service
from polar.event.system import SystemEvent
from polar.exceptions import PolarRequestValidationError
from polar.kit.time_queries import TimeInterval
from polar.kit.utils import utc_now
from polar.meter.aggregation import (
    Aggregation,
    AggregationFunction,
    CountAggregation,
    PropertyAggregation,
    UniqueAggregation,
)
from polar.meter.filter import Filter, FilterClause, FilterConjunction, FilterOperator
from polar.meter.schemas import MeterCreate, MeterUpdate
from polar.meter.service import meter as meter_service
from polar.meter.unit import MeterUnit
from polar.models import (
    Account,
    BillingEntry,
    Catalog,
    Customer,
    Event,
    Meter,
    MeterEvent,
    MeterReducer,
    Organization,
    Product,
    Reducer,
    ReducerBucket,
    Subscription,
    SubscriptionProductPrice,
    User,
    UserOrganization,
)
from polar.models.billing_entry import BillingEntryDirection
from polar.models.catalog import CatalogStatus
from polar.models.customer_seat import SeatStatus
from polar.models.event import EventSource
from polar.models.reducer import ReducerKind
from polar.postgres import AsyncSession
from polar.product.guard import is_metered_price
from polar.subscription.repository import SubscriptionProductPriceRepository
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    METER_TEST_EVENT,
    create_active_subscription,
    create_customer,
    create_customer_seat,
    create_event,
    create_meter,
    create_organization,
    create_product,
    create_subscription_with_seats,
)


@pytest.fixture
def enqueue_job_mock(mocker: MockerFixture) -> AsyncMock:
    return mocker.patch("polar.meter.service.enqueue_job")


@pytest.mark.anyio
class TestCreate:
    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_last_billed_event_set(
        self,
        enqueue_job_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        events = [
            await create_event(
                save_fixture,
                organization=organization,
                name="not_matching",
            ),
            await create_event(
                save_fixture,
                organization=organization,
                name="matching",
            ),
            await create_event(
                save_fixture,
                organization=organization,
                name="not_matching",
            ),
        ]

        meter = await meter_service.create(
            session,
            MeterCreate(
                name="Meter",
                filter=Filter(
                    conjunction=FilterConjunction.and_,
                    clauses=[
                        FilterClause(
                            property="name",
                            operator=FilterOperator.eq,
                            value="matching",
                        ),
                    ],
                ),
                aggregation=CountAggregation(),
            ),
            auth_subject,
        )

        assert meter.last_billed_event == events[1]
        reducer = (
            await session.scalars(
                select(Reducer)
                .join(MeterReducer)
                .where(
                    MeterReducer.meter_id == meter.id,
                    Reducer.kind == ReducerKind.usage,
                )
            )
        ).one()
        assert reducer.organization_id == meter.organization_id
        assert reducer.filter == meter.filter
        assert reducer.aggregation == meter.aggregation
        enqueue_job_mock.assert_any_call("reducer.invalidate_cache", organization.id)

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_default_unit_is_scalar(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        meter = await meter_service.create(
            session,
            MeterCreate(
                name="Meter",
                filter=Filter(
                    conjunction=FilterConjunction.and_,
                    clauses=[
                        FilterClause(
                            property="name",
                            operator=FilterOperator.eq,
                            value="test.event",
                        )
                    ],
                ),
                aggregation=CountAggregation(),
            ),
            auth_subject,
        )

        assert meter.unit == MeterUnit.scalar

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    @pytest.mark.parametrize("unit", [MeterUnit.tokens, MeterUnit.custom])
    async def test_custom_unit(
        self,
        unit: MeterUnit,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        meter = await meter_service.create(
            session,
            MeterCreate(
                name="Meter",
                unit=unit,
                custom_label="gigabyte" if unit == MeterUnit.custom else None,
                filter=Filter(
                    conjunction=FilterConjunction.and_,
                    clauses=[
                        FilterClause(
                            property="name",
                            operator=FilterOperator.eq,
                            value="test.event",
                        )
                    ],
                ),
                aggregation=CountAggregation(),
            ),
            auth_subject,
        )

        assert meter.unit == unit

    @pytest.mark.parametrize("unit", [MeterUnit.scalar, MeterUnit.tokens])
    async def test_custom_fields_rejected_on_non_custom_unit(
        self,
        unit: MeterUnit,
    ) -> None:
        with pytest.raises(ValidationError):
            MeterCreate(
                name="Meter",
                unit=unit,
                custom_label="gigabyte",
                filter=Filter(
                    conjunction=FilterConjunction.and_,
                    clauses=[
                        FilterClause(
                            property="name",
                            operator=FilterOperator.eq,
                            value="test.event",
                        )
                    ],
                ),
                aggregation=CountAggregation(),
            )

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_existing_external_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_meter(
            save_fixture, organization=organization, external_id="ext_1337"
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await meter_service.create(
                session,
                MeterCreate(
                    name="Meter",
                    external_id="ext_1337",
                    filter=Filter(conjunction=FilterConjunction.and_, clauses=[]),
                    aggregation=CountAggregation(),
                ),
                auth_subject,
            )

        assert e.value.errors()[0]["loc"] == ("body", "external_id")

    @pytest.mark.parametrize(
        ("reducer_billing", "unique_meters", "allowed"),
        [
            (False, False, True),
            (True, False, False),
            (True, True, True),
        ],
    )
    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_unique_aggregation(
        self,
        reducer_billing: bool,
        unique_meters: bool,
        allowed: bool,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        organization.feature_settings = {
            "reducer_billing_enabled": reducer_billing,
            "reducer_unique_meters_enabled": unique_meters,
        }
        await save_fixture(organization)
        meter_create = MeterCreate(
            name="Meter",
            filter=Filter(conjunction=FilterConjunction.and_, clauses=[]),
            aggregation=UniqueAggregation(property="user_id"),
        )

        if allowed:
            meter = await meter_service.create(session, meter_create, auth_subject)
            assert meter.aggregation == meter_create.aggregation
            return

        with pytest.raises(PolarRequestValidationError) as e:
            await meter_service.create(session, meter_create, auth_subject)

        assert e.value.errors()[0]["loc"] == ("body", "aggregation")


@pytest.mark.anyio
class TestUpdate:
    @pytest.mark.parametrize(
        "meter_update",
        [
            MeterUpdate(  # pyright: ignore
                filter=Filter(
                    conjunction=FilterConjunction.and_,
                    clauses=[
                        FilterClause(
                            property="name",
                            operator=FilterOperator.eq,
                            value="matching",
                        )
                    ],
                )
            ),
            MeterUpdate(  # pyright: ignore
                aggregation=PropertyAggregation(
                    func=AggregationFunction.sum, property="tokens"
                )
            ),
        ],
    )
    @pytest.mark.auth
    async def test_sensitive_update_forbidden(
        self,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        meter_update: MeterUpdate,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        event = await create_event(
            save_fixture,
            organization=organization,
            name="matching",
        )
        meter = await create_meter(
            save_fixture, organization=organization, last_billed_event=event
        )

        with pytest.raises(PolarRequestValidationError):
            await meter_service.update(session, meter, meter_update, auth_subject)

    @pytest.mark.auth
    async def test_sensitive_update_forbidden_with_reducer_usage(
        self,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
            last_billed_event=None,
        )
        reducer = Reducer(
            organization=organization,
            kind=ReducerKind.usage,
            filter=meter.filter,
            aggregation=meter.aggregation,
        )
        await save_fixture(MeterReducer(meter=meter, reducer=reducer))
        bucket_start = utc_now().replace(minute=0, second=0, microsecond=0)
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducer,
                external_customer_id="external",
                bucket_start=bucket_start,
                bucket_end=bucket_start + timedelta(minutes=5),
                count=1,
                sum=Decimal(20),
            )
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await meter_service.update(
                session,
                meter,
                MeterUpdate(  # pyright: ignore
                    aggregation=PropertyAggregation(
                        func=AggregationFunction.sum, property="bytes"
                    )
                ),
                auth_subject,
            )

        assert e.value.errors()[0]["loc"] == ("body", "aggregation")

    @pytest.mark.auth
    async def test_sensitive_update_allowed_with_empty_reducer_bucket(
        self,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, last_billed_event=None
        )
        reducer = Reducer(
            organization=organization,
            kind=ReducerKind.usage,
            filter=meter.filter,
            aggregation=meter.aggregation,
        )
        await save_fixture(MeterReducer(meter=meter, reducer=reducer))
        bucket_start = utc_now().replace(minute=0, second=0, microsecond=0)
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducer,
                external_customer_id="external",
                bucket_start=bucket_start,
                bucket_end=bucket_start + timedelta(minutes=5),
                count=0,
            )
        )
        aggregation = PropertyAggregation(
            func=AggregationFunction.sum, property="tokens"
        )

        updated_meter = await meter_service.update(
            session,
            meter,
            MeterUpdate(aggregation=aggregation),  # pyright: ignore
            auth_subject,
        )

        assert updated_meter.aggregation == aggregation

    @pytest.mark.parametrize(
        "meter_update",
        [
            MeterUpdate(  # pyright: ignore
                filter=Filter(
                    conjunction=FilterConjunction.and_,
                    clauses=[
                        FilterClause(
                            property="name",
                            operator=FilterOperator.eq,
                            value="matching",
                        )
                    ],
                )
            ),
            MeterUpdate(  # pyright: ignore
                aggregation=PropertyAggregation(
                    func=AggregationFunction.sum, property="tokens"
                )
            ),
        ],
    )
    @pytest.mark.auth
    @pytest.mark.parametrize("has_reducer", [False, True])
    async def test_sensitive_update_allowed(
        self,
        enqueue_job_mock: AsyncMock,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        meter_update: MeterUpdate,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        has_reducer: bool,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, last_billed_event=None
        )
        original_filter = meter.filter
        original_aggregation = meter.aggregation
        original_reducer = None
        if has_reducer:
            original_reducer = Reducer(
                organization=organization,
                kind=ReducerKind.usage,
                filter=meter.filter,
                aggregation=meter.aggregation,
            )
            await save_fixture(MeterReducer(meter=meter, reducer=original_reducer))

        updated_meter = await meter_service.update(
            session, meter, meter_update, auth_subject
        )

        assert updated_meter.filter == (
            original_filter if meter_update.filter is MISSING else meter_update.filter
        )
        assert updated_meter.aggregation == (
            original_aggregation
            if meter_update.aggregation is MISSING
            else meter_update.aggregation
        )
        reducer = (
            await session.scalars(
                select(Reducer)
                .join(MeterReducer)
                .where(
                    MeterReducer.meter_id == meter.id,
                    Reducer.kind == ReducerKind.usage,
                )
            )
        ).one()
        await session.refresh(reducer)
        assert reducer.organization_id == meter.organization_id
        assert reducer.filter == updated_meter.filter
        assert reducer.aggregation == updated_meter.aggregation
        enqueue_job_mock.assert_any_call("reducer.invalidate_cache", organization.id)
        if original_reducer is not None:
            assert reducer.id == original_reducer.id

    @pytest.mark.auth
    async def test_insensitive_update(
        self,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        event = await create_event(
            save_fixture,
            organization=organization,
            name="matching",
        )
        meter = await create_meter(
            save_fixture, organization=organization, last_billed_event=event
        )

        updated_meter = await meter_service.update(
            session,
            meter,
            MeterUpdate(name="New Name"),  # pyright: ignore
            auth_subject=auth_subject,
        )
        assert updated_meter.name == "New Name"

    @pytest.mark.parametrize(
        "unit",
        [MeterUnit.scalar, MeterUnit.tokens, MeterUnit.custom],
    )
    @pytest.mark.auth
    async def test_update_unit(
        self,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        unit: MeterUnit,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)

        updated_meter = await meter_service.update(
            session,
            meter,
            MeterUpdate(unit=unit),  # pyright: ignore
            auth_subject=auth_subject,
        )

        assert updated_meter.unit == unit

    @pytest.mark.auth
    async def test_existing_external_id(
        self,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            external_id="ext_1337",
        )
        meter = await create_meter(save_fixture, organization=organization)

        with pytest.raises(PolarRequestValidationError) as e:
            await meter_service.update(
                session,
                meter,
                MeterUpdate(external_id="ext_1337"),  # pyright: ignore
                auth_subject=auth_subject,
            )

        assert e.value.errors()[0]["loc"] == ("body", "external_id")

    @pytest.mark.parametrize(
        ("reducer_billing", "unique_meters", "allowed"),
        [
            (False, False, True),
            (True, False, False),
            (True, True, True),
        ],
    )
    @pytest.mark.auth
    async def test_unique_aggregation(
        self,
        reducer_billing: bool,
        unique_meters: bool,
        allowed: bool,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {
            "reducer_billing_enabled": reducer_billing,
            "reducer_unique_meters_enabled": unique_meters,
        }
        await save_fixture(organization)
        meter = await create_meter(save_fixture, organization=organization)
        meter_update = MeterUpdate(  # pyright: ignore
            aggregation=UniqueAggregation(property="user_id")
        )

        if allowed:
            meter = await meter_service.update(
                session, meter, meter_update, auth_subject
            )
            assert meter.aggregation == meter_update.aggregation
            return

        with pytest.raises(PolarRequestValidationError) as e:
            await meter_service.update(session, meter, meter_update, auth_subject)

        assert e.value.errors()[0]["loc"] == ("body", "aggregation")

    @pytest.mark.parametrize(
        ("reducer_billing", "unique_meters", "allowed"),
        [
            (False, False, True),
            (True, False, False),
            (True, True, True),
        ],
    )
    @pytest.mark.auth
    async def test_unarchive_unique_aggregation(
        self,
        reducer_billing: bool,
        unique_meters: bool,
        allowed: bool,
        mocker: MockerFixture,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        mocker.patch(
            "polar.meter.service.TinybirdEventRepository.get_meter_customer_ids",
            return_value=([], []),
        )
        organization.feature_settings = {
            "reducer_billing_enabled": reducer_billing,
            "reducer_unique_meters_enabled": unique_meters,
        }
        await save_fixture(organization)
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
            archived_at=utc_now(),
        )
        meter_update = MeterUpdate(is_archived=False)  # pyright: ignore

        if allowed:
            meter = await meter_service.update(
                session, meter, meter_update, auth_subject
            )
            assert meter.archived_at is None
            return

        with pytest.raises(PolarRequestValidationError) as e:
            await meter_service.update(session, meter, meter_update, auth_subject)

        assert e.value.errors()[0]["loc"] == ("body", "is_archived")
        assert meter.archived_at is not None

    @pytest.mark.auth
    async def test_same_external_id(
        self,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, external_id="ext_1337"
        )

        updated_meter = await meter_service.update(
            session,
            meter,
            MeterUpdate(name="Renamed", external_id="ext_1337"),  # pyright: ignore
            auth_subject=auth_subject,
        )

        assert updated_meter.external_id == "ext_1337"


@pytest.mark.anyio
class TestGetQuantities:
    @pytest.mark.parametrize(
        "aggregation",
        [
            CountAggregation(),
            PropertyAggregation(func=AggregationFunction.sum, property="tokens"),
            PropertyAggregation(func=AggregationFunction.max, property="tokens"),
            PropertyAggregation(func=AggregationFunction.min, property="tokens"),
            PropertyAggregation(func=AggregationFunction.avg, property="tokens"),
        ],
    )
    async def test_no_event(
        self,
        aggregation: Aggregation,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        timestamp = utc_now()

        meter = await create_meter(
            save_fixture,
            name="Lite Model Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=aggregation,
            organization=customer.organization,
        )

        result = await meter_service.get_quantities(
            session,
            meter,
            customer_id=[customer.id],
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )

        assert len(result.quantities) == 1
        quantity = result.quantities[0]
        assert quantity.quantity == 0
        assert result.total == 0

    @pytest.mark.parametrize(
        ("aggregation", "expected_value"),
        [
            (CountAggregation(), 4),
            (PropertyAggregation(func=AggregationFunction.sum, property="tokens"), 40),
            (PropertyAggregation(func=AggregationFunction.max, property="tokens"), 20),
            (PropertyAggregation(func=AggregationFunction.min, property="tokens"), 0),
            (PropertyAggregation(func=AggregationFunction.avg, property="tokens"), 10),
        ],
    )
    async def test_basic(
        self,
        aggregation: Aggregation,
        expected_value: Decimal,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        timestamp = utc_now()
        events = [
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 20, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 10, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 10, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 0, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 100, "model": "pro"},
            ),
        ]

        meter = await create_meter(
            save_fixture,
            name="Lite Model Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=aggregation,
            organization=customer.organization,
        )

        result = await meter_service.get_quantities(
            session,
            meter,
            customer_id=[customer.id],
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )

        assert len(result.quantities) == 1
        quantity = result.quantities[0]
        assert quantity.quantity == expected_value
        assert result.total == expected_value

    async def test_interval(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        past_timestamp = utc_now() - timedelta(days=1)
        today_timestamp = utc_now()
        future_timestamp = utc_now() + timedelta(days=1)

        past_events = [
            await create_event(
                save_fixture,
                timestamp=past_timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 10, "model": "lite"},
            )
            for _ in range(10)
        ]

        future_events = [
            await create_event(
                save_fixture,
                timestamp=future_timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 50, "model": "lite"},
            )
            for _ in range(10)
        ]

        meter = await create_meter(
            save_fixture,
            name="Lite Model Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
            organization=customer.organization,
        )

        result = await meter_service.get_quantities(
            session,
            meter,
            customer_id=[customer.id],
            start_timestamp=past_timestamp,
            end_timestamp=future_timestamp,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )

        assert len(result.quantities) == 3

        [yesterday_quantity, today_quantity, tomorrow_quantity] = result.quantities

        assert yesterday_quantity.timestamp.date() == past_timestamp.date()
        assert yesterday_quantity.quantity == 100

        assert today_quantity.timestamp.date() == today_timestamp.date()
        assert today_quantity.quantity == 0

        assert tomorrow_quantity.timestamp.date() == future_timestamp.date()
        assert tomorrow_quantity.quantity == 500

        assert result.total == 600

    @pytest.mark.parametrize(
        ("aggregation_func", "expected_daily_quantities", "expected_total"),
        [
            # For max: total should be max across all days with data (NULLs from empty days are ignored)
            # Day 1: max(10, 20) = 20, Day 2: NULL (no events), Day 3: max(15, 5) = 15
            # Total: max(20, NULL, 15) = 20, NOT sum(20 + 0 + 15) = 35
            pytest.param(
                AggregationFunction.max, [20, 0, 15], 20, id="max aggregation"
            ),
            # For min: total should be min across all days with data (NULLs from empty days are ignored)
            # Day 1: min(10, 20) = 10, Day 2: NULL (no events), Day 3: min(15, 5) = 5
            # Total: min(10, NULL, 5) = 5 (SQL MIN ignores NULLs)
            pytest.param(AggregationFunction.min, [10, 0, 5], 5, id="min aggregation"),
            # For sum: total should be sum across all days (this is summable, so sum is correct)
            pytest.param(
                AggregationFunction.sum, [30, 0, 20], 50, id="sum aggregation"
            ),
            # For avg: total should be the true average across ALL events, not avg of daily avgs
            # Day 1: avg(10, 20) = 15, Day 2: NULL (no events), Day 3: avg(15, 5) = 10
            # True average: (10 + 20 + 15 + 5) / 4 = 12.5
            # Wrong (avg of avgs): (15 + 10) / 2 = 12.5 -- happens to match in this case!
            # Let's verify with the actual events: 4 events total
            pytest.param(
                AggregationFunction.avg, [15, 0, 10], 12.5, id="avg aggregation"
            ),
        ],
    )
    async def test_interval_non_summable_aggregation(
        self,
        aggregation_func: Literal[
            AggregationFunction.sum,
            AggregationFunction.max,
            AggregationFunction.min,
            AggregationFunction.avg,
        ],
        expected_daily_quantities: list[int],
        expected_total: int,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        """Test that total is computed correctly for non-summable aggregations over multiple days.

        Regression test for bug introduced in commit 668ea64 where the total was always
        computed using SUM, even for non-summable aggregations like MAX, MIN, AVG.
        """
        past_timestamp = utc_now() - timedelta(days=1)
        today_timestamp = utc_now()
        future_timestamp = utc_now() + timedelta(days=1)

        # Day 1 (past): two events with values 10 and 20
        await create_event(
            save_fixture,
            timestamp=past_timestamp,
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 10, "model": "lite"},
        )
        await create_event(
            save_fixture,
            timestamp=past_timestamp,
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 20, "model": "lite"},
        )

        # Day 2 (today): no events

        # Day 3 (future): two events with values 15 and 5
        await create_event(
            save_fixture,
            timestamp=future_timestamp,
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 15, "model": "lite"},
        )
        await create_event(
            save_fixture,
            timestamp=future_timestamp,
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 5, "model": "lite"},
        )

        meter = await create_meter(
            save_fixture,
            name="Token Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=PropertyAggregation(func=aggregation_func, property="tokens"),
            organization=customer.organization,
        )

        result = await meter_service.get_quantities(
            session,
            meter,
            customer_id=[customer.id],
            start_timestamp=past_timestamp,
            end_timestamp=future_timestamp,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )

        assert len(result.quantities) == 3

        [yesterday_quantity, today_quantity, tomorrow_quantity] = result.quantities

        assert yesterday_quantity.quantity == expected_daily_quantities[0]
        assert today_quantity.quantity == expected_daily_quantities[1]
        assert tomorrow_quantity.quantity == expected_daily_quantities[2]

        # This is the key assertion - total should use the meter's aggregation,
        # not always SUM
        assert result.total == expected_total

    async def test_avg_aggregation_with_unequal_event_counts(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        """Test that avg total is the true average, not average of daily averages.

        With unequal event counts per day, avg of avgs differs from true avg:
        - Day 1: 3 events [10, 10, 10] → daily avg = 10
        - Day 2: 1 event [50] → daily avg = 50
        - True average: (10 + 10 + 10 + 50) / 4 = 20
        - Wrong (avg of daily avgs): (10 + 50) / 2 = 30
        """
        past_timestamp = utc_now() - timedelta(days=1)
        future_timestamp = utc_now() + timedelta(days=1)

        # Day 1: 3 events with value 10 each
        for _ in range(3):
            await create_event(
                save_fixture,
                timestamp=past_timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 10, "model": "lite"},
            )

        # Day 2: 1 event with value 50
        await create_event(
            save_fixture,
            timestamp=future_timestamp,
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 50, "model": "lite"},
        )

        meter = await create_meter(
            save_fixture,
            name="Token Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.avg, property="tokens"
            ),
            organization=customer.organization,
        )

        result = await meter_service.get_quantities(
            session,
            meter,
            customer_id=[customer.id],
            start_timestamp=past_timestamp,
            end_timestamp=future_timestamp,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )

        assert len(result.quantities) == 3

        [day1, day2, day3] = result.quantities
        assert day1.quantity == 10  # avg(10, 10, 10) = 10
        assert day2.quantity == 0  # no events
        assert day3.quantity == 50  # avg(50) = 50

        # True average: (10 + 10 + 10 + 50) / 4 = 20
        # If we wrongly computed avg of daily avgs: (10 + 50) / 2 = 30
        assert result.total == 20

    async def test_unique_aggregation_across_days(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        """Test that unique total counts distinct values across all days.

        Same value appearing on multiple days should only be counted once:
        - Day 1: user_ids ["a", "b", "c"] → daily unique = 3
        - Day 2: user_ids ["b", "c", "d"] → daily unique = 3
        - True unique across all days: ["a", "b", "c", "d"] = 4
        - Wrong (sum of daily uniques): 3 + 3 = 6
        """
        past_timestamp = utc_now() - timedelta(days=1)
        future_timestamp = utc_now() + timedelta(days=1)

        # Day 1: users a, b, c
        for user_id in ["a", "b", "c"]:
            await create_event(
                save_fixture,
                timestamp=past_timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"user_id": user_id, "model": "lite"},
            )

        # Day 2: users b, c, d (b and c overlap with day 1)
        for user_id in ["b", "c", "d"]:
            await create_event(
                save_fixture,
                timestamp=future_timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"user_id": user_id, "model": "lite"},
            )

        meter = await create_meter(
            save_fixture,
            name="Unique Users",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=UniqueAggregation(property="user_id"),
            organization=customer.organization,
        )

        result = await meter_service.get_quantities(
            session,
            meter,
            customer_id=[customer.id],
            start_timestamp=past_timestamp,
            end_timestamp=future_timestamp,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )

        assert len(result.quantities) == 3

        [day1, day2, day3] = result.quantities
        assert day1.quantity == 3  # unique(a, b, c) = 3
        assert day2.quantity == 0  # no events
        assert day3.quantity == 3  # unique(b, c, d) = 3

        # True unique: count(distinct a, b, c, d) = 4
        # If we wrongly summed daily uniques: 3 + 3 = 6
        assert result.total == 4

    @pytest.mark.parametrize(
        ("aggregation", "in_range_events", "out_of_range_events", "expected_total"),
        [
            pytest.param(
                PropertyAggregation(func=AggregationFunction.avg, property="tokens"),
                [{"tokens": 10, "model": "lite"}, {"tokens": 20, "model": "lite"}],
                [{"tokens": 1000, "model": "lite"}, {"tokens": 2000, "model": "lite"}],
                15,
                id="avg",
            ),
            pytest.param(
                UniqueAggregation(property="user_id"),
                [{"user_id": "a", "model": "lite"}, {"user_id": "b", "model": "lite"}],
                [{"user_id": "c", "model": "lite"}, {"user_id": "d", "model": "lite"}],
                2,
                id="unique",
            ),
        ],
    )
    async def test_total_respects_requested_range_for_non_summable_aggregation(
        self,
        aggregation: Aggregation,
        in_range_events: list[dict[str, Any]],
        out_of_range_events: list[dict[str, Any]],
        expected_total: int,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        in_range_timestamp = utc_now()
        start_timestamp = in_range_timestamp
        end_timestamp = in_range_timestamp

        for metadata in in_range_events:
            await create_event(
                save_fixture,
                timestamp=in_range_timestamp,
                organization=customer.organization,
                customer=customer,
                metadata=metadata,
            )

        for timestamp in (
            in_range_timestamp - timedelta(days=3),
            in_range_timestamp + timedelta(days=3),
        ):
            for metadata in out_of_range_events:
                await create_event(
                    save_fixture,
                    timestamp=timestamp,
                    organization=customer.organization,
                    customer=customer,
                    metadata=metadata,
                )

        meter = await create_meter(
            save_fixture,
            name="Lite Model Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=aggregation,
            organization=customer.organization,
        )

        result = await meter_service.get_quantities(
            session,
            meter,
            customer_id=[customer.id],
            start_timestamp=start_timestamp,
            end_timestamp=end_timestamp,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )

        assert len(result.quantities) == 1
        quantity = result.quantities[0]
        assert quantity.quantity == expected_total
        assert result.total == expected_total

    @pytest.mark.parametrize(
        "property",
        [
            pytest.param("model", id="not a numeric property"),
            pytest.param("tokns", id="non existing property"),
        ],
    )
    async def test_invalid_aggregation_property(
        self,
        property: str,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        timestamp = utc_now()
        await create_event(
            save_fixture,
            timestamp=timestamp,
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 10, "model": "lite"},
        )

        meter = await create_meter(
            save_fixture,
            name="Lite Model Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property=property
            ),
            organization=customer.organization,
        )

        result = await meter_service.get_quantities(
            session,
            meter,
            customer_id=[customer.id],
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )

        assert len(result.quantities) == 1
        quantity = result.quantities[0]
        assert quantity.quantity == 0
        assert result.total == 0

    @pytest.mark.parametrize(
        "filter_clause",
        [
            pytest.param(
                FilterClause(property="model", operator=FilterOperator.eq, value=100),
                id="value not matching metadata property type",
            ),
            pytest.param(
                FilterClause(
                    property="tokens", operator=FilterOperator.like, value="lite"
                ),
                id="operator not matching metadata property type",
            ),
            pytest.param(
                FilterClause(property="name", operator=FilterOperator.eq, value=100),
                id="operator not matching property type",
            ),
        ],
    )
    async def test_filter_value_type_casts(
        self,
        filter_clause: FilterClause,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        timestamp = utc_now()
        await create_event(
            save_fixture,
            timestamp=timestamp,
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 10, "model": "lite"},
        )

        meter = await create_meter(
            save_fixture,
            name="Lite Model Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[filter_clause],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
            organization=customer.organization,
        )

        result = await meter_service.get_quantities(
            session,
            meter,
            customer_id=[customer.id],
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )

        assert len(result.quantities) == 1
        quantity = result.quantities[0]
        assert quantity.quantity == 0
        assert result.total == 0

    async def test_metadata_filter(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        timestamp = utc_now()
        events = [
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 20, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 10, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 10, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 0, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 100, "model": "pro"},
            ),
        ]

        meter = await create_meter(
            save_fixture,
            name="Lite Model Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="name",
                        operator=FilterOperator.eq,
                        value=METER_TEST_EVENT,
                    )
                ],
            ),
            aggregation=CountAggregation(),
            organization=customer.organization,
        )

        result = await meter_service.get_quantities(
            session,
            meter,
            customer_id=[customer.id],
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
            metadata={"model": ["lite"]},
        )

        assert len(result.quantities) == 1
        quantity = result.quantities[0]
        assert quantity.quantity == 4
        assert result.total == 4

    @pytest.mark.parametrize(
        ("customer_aggregation_function", "expected_value"),
        [
            (AggregationFunction.cnt, 2),
            (AggregationFunction.sum, 30),
            (AggregationFunction.max, 20),
            (AggregationFunction.min, 10),
            (AggregationFunction.avg, 15),
            (AggregationFunction.unique, 2),
        ],
    )
    async def test_per_customer_aggregation(
        self,
        customer_aggregation_function: AggregationFunction,
        expected_value: Decimal,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        timestamp = utc_now()
        events = [
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 20, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 10, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer_second,
                metadata={"tokens": 10, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer_second,
                metadata={"tokens": 0, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                customer=customer_second,
                metadata={"tokens": 100, "model": "pro"},
            ),
        ]

        meter = await create_meter(
            save_fixture,
            name="Lite Model Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.max, property="tokens"
            ),
            organization=customer.organization,
        )

        result = await meter_service.get_quantities(
            session,
            meter,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
            customer_aggregation_function=customer_aggregation_function,
        )

        assert len(result.quantities) == 1
        quantity = result.quantities[0]
        assert quantity.quantity == expected_value
        assert result.total == expected_value

    async def test_external_customer_id_filter_without_customer_record(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        timestamp = utc_now()
        external_customer_id = "unresolved-external-customer"
        for _ in range(3):
            await create_event(
                save_fixture,
                timestamp=timestamp,
                organization=customer.organization,
                external_customer_id=external_customer_id,
                metadata={"model": "lite"},
            )

        meter = await create_meter(
            save_fixture,
            name="Lite Model Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=CountAggregation(),
            organization=customer.organization,
        )

        result = await meter_service.get_quantities(
            session,
            meter,
            external_customer_id=[external_customer_id],
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )

        assert len(result.quantities) == 1
        assert result.quantities[0].quantity == 3
        assert result.total == 3

    @pytest.mark.parametrize("use_external_customer_id", [False, True])
    async def test_customer_filter_resolves_both_identifiers(
        self,
        use_external_customer_id: bool,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer_external_id: Customer,
    ) -> None:
        customer = customer_external_id
        assert customer.external_id is not None
        timestamp = utc_now()
        await create_event(
            save_fixture,
            timestamp=timestamp,
            organization=customer.organization,
            customer=customer,
            metadata={"model": "lite"},
        )
        await create_event(
            save_fixture,
            timestamp=timestamp,
            organization=customer.organization,
            external_customer_id=customer.external_id,
            metadata={"model": "lite"},
        )

        meter = await create_meter(
            save_fixture,
            name="Lite Model Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=CountAggregation(),
            organization=customer.organization,
        )

        result = await meter_service.get_quantities(
            session,
            meter,
            customer_id=None if use_external_customer_id else [customer.id],
            external_customer_id=(
                [customer.external_id] if use_external_customer_id else None
            ),
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )

        assert len(result.quantities) == 1
        assert result.quantities[0].quantity == 2
        assert result.total == 2


@pytest.mark.anyio
class TestGetQuantity:
    async def test_excludes_non_numeric_values(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        await create_event(
            save_fixture,
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 20},
        )
        await create_event(
            save_fixture,
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 10},
        )
        await create_event(
            save_fixture,
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": True},
        )
        await create_event(
            save_fixture,
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": "invalid"},
        )

        meter = await create_meter(
            save_fixture,
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
            organization=customer.organization,
        )

        event_repository = EventRepository.from_session(session)
        events_statement = event_repository.get_base_statement().where(
            Event.organization_id == customer.organization_id
        )

        quantity = await meter_service.get_quantity(session, meter, events_statement)

        assert quantity == 30.0

    async def test_sums_exactly(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        for cost in (0.1, 0.2, -0.3):
            await create_event(
                save_fixture,
                organization=customer.organization,
                customer=customer,
                metadata={"cost": cost},
            )
        meter = await create_meter(
            save_fixture,
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="cost"
            ),
            organization=customer.organization,
        )

        quantity = await meter_service.get_quantity(
            session,
            meter,
            EventRepository.from_session(session)
            .get_base_statement()
            .where(Event.organization_id == customer.organization_id),
        )

        assert quantity == 0.0


@pytest.fixture
async def meter(save_fixture: SaveFixture, organization: Organization) -> Meter:
    return await create_meter(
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


@pytest.fixture
async def events(
    save_fixture: SaveFixture, session: AsyncSession, customer: Customer, meter: Meter
) -> list[Event]:
    timestamp = utc_now()
    events = [
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=1),
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 20, "model": "lite"},
        ),
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=2),
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 10, "model": "lite"},
        ),
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=3),
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 10, "model": "lite"},
        ),
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=4),
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 0, "model": "lite"},
        ),
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=5),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 10, "meter_id": str(meter.id)},
        ),
        # Events that should not be considered by the meter
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=6),
            organization=customer.organization,
            customer=customer,
            metadata={"tokens": 100, "model": "pro"},
        ),
        await create_event(
            save_fixture,
            timestamp=timestamp + timedelta(seconds=7),
            organization=customer.organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"units": 10, "meter_id": str(uuid.uuid4())},
        ),
    ]
    await event_service._create_meter_events(session, events)
    return events


@pytest.fixture
async def product_metered_unit(
    save_fixture: SaveFixture, meter: Meter, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[(meter, Decimal(100), None, "usd")],
    )


@pytest.fixture
async def metered_subscription(
    save_fixture: SaveFixture, customer: Customer, product_metered_unit: Product
) -> Subscription:
    return await create_active_subscription(
        save_fixture, customer=customer, product=product_metered_unit
    )


@pytest.mark.anyio
class TestEnqueueBilling:
    async def test_only_meters_with_unbilled_events(
        self,
        enqueue_job_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        events: list[Event],
        meter: Meter,
    ) -> None:
        await create_meter(
            save_fixture, organization=organization, id=uuid.uuid4(), name="Empty"
        )

        await meter_service.enqueue_billing(session)
        assert [call.args[:2] for call in enqueue_job_mock.call_args_list] == [
            ("meter.billing_entries", meter.id)
        ]

        await meter_service.create_billing_entries(session, meter)
        await session.flush()
        enqueue_job_mock.reset_mock()

        await meter_service.enqueue_billing(session)
        enqueue_job_mock.assert_not_called()

    async def test_draft_meters_match_no_events_and_bill_nothing(
        self,
        enqueue_job_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        draft = Catalog(organization=organization, status=CatalogStatus.draft)
        await save_fixture(draft)
        await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            filter=meter.filter,
            aggregation=meter.aggregation,
            is_current=False,
            catalog=draft,
        )
        event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            metadata={"tokens": 20, "model": "lite"},
        )

        await event_service._create_meter_events(session, [event])
        await meter_service.enqueue_billing(session)

        meter_ids = await session.scalars(
            select(MeterEvent.meter_id).where(MeterEvent.event_id == event.id)
        )
        assert list(meter_ids) == [meter.id]
        assert [call.args[:2] for call in enqueue_job_mock.call_args_list] == [
            ("meter.billing_entries", meter.id)
        ]


@pytest.mark.anyio
class TestCreateBillingEntries:
    async def test_no_subscription(
        self,
        enqueue_job_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        events: list[Event],
        meter: Meter,
        product_metered_unit: Product,
    ) -> None:
        entries = await meter_service.create_billing_entries(session, meter)

        assert len(entries) == 0
        assert meter.last_billed_event == events[-3]

        enqueue_job_mock.assert_not_called()

    async def test_no_last_billed_event(
        self,
        enqueue_job_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        events: list[Event],
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        entries = await meter_service.create_billing_entries(session, meter)

        assert len(entries) == 5
        for entry in entries:
            assert entry.event is not None
            assert entry.start_timestamp == entry.event.timestamp
            assert entry.end_timestamp == entry.event.timestamp
            assert entry.direction == BillingEntryDirection.debit
            assert entry.customer == customer
            assert entry.subscription == metered_subscription
            assert entry.product_price == product_metered_unit.prices[0]

        assert meter.last_billed_event == events[-3]

        enqueue_job_mock.assert_called_once_with(
            "subscription.update_meters", metered_subscription.id
        )

    async def test_multiple_customers(
        self,
        enqueue_job_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        meter: Meter,
        organization: Organization,
    ) -> None:
        customer_1 = await create_customer(
            save_fixture, organization=organization, email="customer-1@example.com"
        )
        customer_2 = await create_customer(
            save_fixture, organization=organization, email="customer-2@example.com"
        )
        customer_without_subscription = await create_customer(
            save_fixture, organization=organization, email="none@example.com"
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(100), None, "usd")],
        )
        subscription_1 = await create_active_subscription(
            save_fixture, customer=customer_1, product=product
        )
        subscription_2 = await create_active_subscription(
            save_fixture, customer=customer_2, product=product
        )
        events = [
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer_1,
                metadata={"tokens": 20, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer_2,
                metadata={"tokens": 10, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer_without_subscription,
                metadata={"tokens": 5, "model": "lite"},
            ),
        ]
        await event_service._create_meter_events(session, events)

        entries = await meter_service.create_billing_entries(session, meter)

        assert [
            (entry.event, entry.customer, entry.subscription) for entry in entries
        ] == [
            (events[0], customer_1, subscription_1),
            (events[1], customer_2, subscription_2),
        ]
        assert meter.last_billed_event == events[-1]
        assert enqueue_job_mock.call_count == 2
        enqueue_job_mock.assert_any_call(
            "subscription.update_meters", subscription_1.id
        )
        enqueue_job_mock.assert_any_call(
            "subscription.update_meters", subscription_2.id
        )

    async def test_last_billed_event(
        self,
        enqueue_job_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        events: list[Event],
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        meter.last_billed_event = events[1]
        entries = await meter_service.create_billing_entries(session, meter)

        assert len(entries) == 3
        for entry in entries:
            assert entry.event is not None
            assert entry.start_timestamp == entry.event.timestamp
            assert entry.end_timestamp == entry.event.timestamp
            assert entry.direction == BillingEntryDirection.debit
            assert entry.customer == customer
            assert entry.subscription == metered_subscription
            assert entry.product_price == product_metered_unit.prices[0]

        assert meter.last_billed_event == events[-3]

        enqueue_job_mock.assert_called_once_with(
            "subscription.update_meters", metered_subscription.id
        )

    async def test_external_customer_id_resolved_to_customer(
        self,
        enqueue_job_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Test that events with only external_customer_id are billed when customer exists."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            external_id="ext_customer_123",
        )

        meter = await create_meter(
            save_fixture,
            organization=organization,
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="name",
                        operator=FilterOperator.eq,
                        value=METER_TEST_EVENT,
                    )
                ],
            ),
            aggregation=CountAggregation(),
        )

        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(100), None, "usd")],
        )

        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        await session.refresh(subscription, ["subscription_product_prices"])

        event = await create_event(
            save_fixture,
            organization=organization,
            customer=None,
            external_customer_id="ext_customer_123",
        )

        meter_event = MeterEvent(
            meter_id=meter.id,
            event_id=event.id,
            customer_id=None,
            external_customer_id="ext_customer_123",
            organization_id=organization.id,
            ingested_at=event.ingested_at,
            timestamp=event.timestamp,
        )
        await save_fixture(meter_event)

        entries = await meter_service.create_billing_entries(session, meter)

        assert len(entries) == 1
        assert entries[0].customer == customer
        assert entries[0].subscription == subscription

    async def test_unresolved_external_customers_do_not_expand_page(
        self,
        enqueue_job_mock: AsyncMock,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        metered_subscription: Subscription,
    ) -> None:
        mocker.patch("polar.meter.service._BILLING_ENTRY_BATCH_SIZE", 2)
        events = [
            await create_event(
                save_fixture,
                organization=customer.organization,
                external_customer_id=f"unresolved-{index}",
                metadata={"tokens": 10, "model": "lite"},
            )
            for index in range(2)
        ]
        events.append(
            await create_event(
                save_fixture,
                organization=customer.organization,
                customer=customer,
                metadata={"tokens": 10, "model": "lite"},
            )
        )
        await event_service._create_meter_events(session, events)

        first_page_entries = await meter_service.create_billing_entries(session, meter)

        assert first_page_entries == []
        assert meter.last_billed_event == events[1]
        enqueue_job_mock.assert_called_once_with("meter.billing_entries", meter.id)

        enqueue_job_mock.reset_mock()
        second_page_entries = await meter_service.create_billing_entries(session, meter)

        assert [entry.event for entry in second_page_entries] == [events[2]]
        assert meter.last_billed_event == events[2]
        enqueue_job_mock.assert_called_once_with(
            "subscription.update_meters", metered_subscription.id
        )

    async def test_backlog_across_reenqueued_pages(
        self,
        enqueue_job_mock: AsyncMock,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        meter: Meter,
        organization: Organization,
    ) -> None:
        mocker.patch("polar.meter.service._BILLING_ENTRY_BATCH_SIZE", 2)
        price_lookup_spy = mocker.spy(
            SubscriptionProductPriceRepository, "get_by_customers_and_meter"
        )

        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(100), None, "usd")],
        )

        customers: list[Customer] = []
        subscriptions: list[Subscription] = []
        for i in range(3):
            customer = await create_customer(
                save_fixture,
                organization=organization,
                email=f"batch-customer-{i}@example.com",
            )
            subscription = await create_active_subscription(
                save_fixture, customer=customer, product=product
            )
            customers.append(customer)
            subscriptions.append(subscription)

        customer_without_subscription = await create_customer(
            save_fixture, organization=organization, email="batch-none@example.com"
        )

        # Five events across three task invocations. The last event has no
        # subscription and must not produce an entry, but must still advance the
        # watermark.
        events: list[Event] = []
        for i in range(4):
            events.append(
                await create_event(
                    save_fixture,
                    organization=organization,
                    customer=customers[i % 3],
                    metadata={"tokens": 10, "model": "lite"},
                )
            )
        events.append(
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer_without_subscription,
                metadata={"tokens": 10, "model": "lite"},
            )
        )
        await event_service._create_meter_events(session, events)

        entries: list[BillingEntry] = []
        for expected_watermark in (events[1], events[3], events[4]):
            entries.extend(await meter_service.create_billing_entries(session, meter))
            assert meter.last_billed_event == expected_watermark

        assert [
            (entry.event, entry.customer, entry.subscription) for entry in entries
        ] == [(events[i], customers[i % 3], subscriptions[i % 3]) for i in range(4)]

        assert meter.last_billed_event == events[-1]

        assert price_lookup_spy.call_count == 3

        continuation_jobs = [
            call
            for call in enqueue_job_mock.call_args_list
            if call.args[0] == "meter.billing_entries"
        ]
        assert [call.args for call in continuation_jobs] == [
            ("meter.billing_entries", meter.id),
            ("meter.billing_entries", meter.id),
        ]

        subscription_jobs = [
            call
            for call in enqueue_job_mock.call_args_list
            if call.args[0] == "subscription.update_meters"
        ]
        assert Counter(call.args[1] for call in subscription_jobs) == Counter(
            (
                subscriptions[0].id,
                subscriptions[1].id,
                subscriptions[2].id,
                subscriptions[0].id,
            )
        )


@pytest.fixture
async def meter_versions(
    save_fixture: SaveFixture, organization: Organization, meter: Meter
) -> tuple[Product, Product]:
    """Products billing a meter's previous and current version."""
    products: list[Product] = []
    for is_current in (False, True):
        version = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="lite",
            filter=meter.filter,
            aggregation=meter.aggregation,
            is_current=is_current,
        )
        products.append(
            await create_product(
                save_fixture,
                organization=organization,
                recurring_interval=SubscriptionRecurringInterval.month,
                prices=[(version, Decimal(100), None, "usd")],
            )
        )
    return products[0], products[1]


@pytest.mark.anyio
class TestCreateBillingEntriesAcrossVersions:
    async def test_event_billed_by_an_archived_version_isnt_billed_again(
        self,
        enqueue_job_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter_versions: tuple[Product, Product],
    ) -> None:
        previous_product, current_product = meter_versions
        subscription = await create_active_subscription(
            save_fixture, product=previous_product, customer=customer
        )
        event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            metadata={"tokens": 20, "model": "lite"},
        )
        await event_service._create_meter_events(session, [event])
        [previous_price] = previous_product.prices
        [current_price] = current_product.prices
        assert is_metered_price(previous_price)
        assert is_metered_price(current_price)

        [entry] = await meter_service.create_billing_entries(
            session, previous_price.meter
        )
        await session.delete(subscription.subscription_product_prices[0])
        await save_fixture(
            SubscriptionProductPrice(
                subscription=subscription, product_price=current_price, amount=0
            )
        )
        previous_price.meter.archived_at = utc_now()
        await save_fixture(previous_price.meter)

        assert entry.product_price == previous_price
        assert (
            await meter_service.create_billing_entries(session, current_price.meter)
            == []
        )

    async def test_customer_without_price_on_the_version_bills_on_theirs(
        self,
        enqueue_job_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter_versions: tuple[Product, Product],
    ) -> None:
        previous_product, current_product = meter_versions
        await create_active_subscription(
            save_fixture, product=current_product, customer=customer
        )
        event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            metadata={"tokens": 20, "model": "lite"},
        )
        await event_service._create_meter_events(session, [event])
        [previous_price] = previous_product.prices
        [current_price] = current_product.prices
        assert is_metered_price(previous_price)
        assert is_metered_price(current_price)

        [entry] = await meter_service.create_billing_entries(
            session, previous_price.meter
        )

        assert entry.product_price == current_price
        assert (
            await meter_service.create_billing_entries(session, current_price.meter)
            == []
        )


@pytest.mark.anyio
class TestCreateBillingEntriesWithSeats:
    async def test_seat_holder_overage_charges_billing_manager(
        self,
        enqueue_job_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        account: Account,
    ) -> None:
        seat_org = await create_organization(save_fixture, account)

        meter = await create_meter(
            save_fixture,
            name="Lite Model Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
            organization=seat_org,
        )

        billing_manager = await create_customer(save_fixture, organization=seat_org)

        seat_product = await create_product(
            save_fixture,
            organization=seat_org,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(100), None, "usd"), ("seat", 1000, "usd")],
        )

        billing_manager_subscription = await create_subscription_with_seats(
            save_fixture,
            product=seat_product,
            customer=billing_manager,
            seats=5,
        )
        await session.refresh(
            billing_manager_subscription, ["subscription_product_prices"]
        )

        seat_holder = await create_customer(
            save_fixture,
            organization=seat_org,
            email="seat_holder@example.com",
        )

        seat = await create_customer_seat(
            save_fixture,
            subscription=billing_manager_subscription,
            customer=seat_holder,
            status=SeatStatus.claimed,
            claimed_at=utc_now(),
        )
        await session.refresh(seat, ["subscription", "customer"])
        assert seat.subscription is not None
        await session.refresh(
            seat.subscription, ["product", "customer", "subscription_product_prices"]
        )
        assert seat.subscription is not None
        await session.refresh(seat.subscription.product, ["organization"])

        timestamp = utc_now()
        events = [
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=1),
                organization=seat_org,
                customer=seat_holder,
                metadata={"tokens": 20, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=2),
                organization=seat_org,
                customer=seat_holder,
                metadata={"tokens": 10, "model": "lite"},
            ),
        ]
        await event_service._create_meter_events(session, events)

        entries = await meter_service.create_billing_entries(session, meter)

        assert len(entries) == 2
        for entry in entries:
            assert entry.event is not None
            assert entry.customer == billing_manager
            assert entry.subscription == billing_manager_subscription
            assert entry.product_price == seat_product.prices[0]
            assert entry.direction == BillingEntryDirection.debit

        enqueue_job_mock.assert_called_once_with(
            "subscription.update_meters", billing_manager_subscription.id
        )

    async def test_seat_holder_without_metered_pricing(
        self,
        enqueue_job_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        account: Account,
    ) -> None:
        seat_org = await create_organization(save_fixture, account)

        meter = await create_meter(
            save_fixture,
            name="Lite Model Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
            organization=seat_org,
        )

        billing_manager = await create_customer(save_fixture, organization=seat_org)

        non_metered_product = await create_product(
            save_fixture,
            organization=seat_org,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        billing_manager_subscription = await create_subscription_with_seats(
            save_fixture,
            product=non_metered_product,
            customer=billing_manager,
            seats=5,
        )

        seat_holder = await create_customer(
            save_fixture,
            organization=seat_org,
            email="seat_holder@example.com",
        )

        seat = await create_customer_seat(
            save_fixture,
            subscription=billing_manager_subscription,
            customer=seat_holder,
            status=SeatStatus.claimed,
            claimed_at=utc_now(),
        )
        await session.refresh(seat, ["subscription", "customer"])
        assert seat.subscription is not None
        await session.refresh(
            seat.subscription, ["product", "customer", "subscription_product_prices"]
        )
        assert seat.subscription is not None
        await session.refresh(seat.subscription.product, ["organization"])

        timestamp = utc_now()
        events = [
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=1),
                organization=seat_org,
                customer=seat_holder,
                metadata={"tokens": 20, "model": "lite"},
            ),
        ]
        await event_service._create_meter_events(session, events)

        entries = await meter_service.create_billing_entries(session, meter)

        assert len(entries) == 0
        enqueue_job_mock.assert_not_called()

    async def test_multiple_seat_holders_same_subscription(
        self,
        enqueue_job_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        account: Account,
    ) -> None:
        seat_org = await create_organization(save_fixture, account)

        meter = await create_meter(
            save_fixture,
            name="Lite Model Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
            organization=seat_org,
        )

        billing_manager = await create_customer(save_fixture, organization=seat_org)

        seat_product = await create_product(
            save_fixture,
            organization=seat_org,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(100), None, "usd"), ("seat", 1000, "usd")],
        )

        billing_manager_subscription = await create_subscription_with_seats(
            save_fixture,
            product=seat_product,
            customer=billing_manager,
            seats=5,
        )
        await session.refresh(
            billing_manager_subscription, ["subscription_product_prices"]
        )

        seat_holder_1 = await create_customer(
            save_fixture,
            organization=seat_org,
            email="seat_holder_1@example.com",
        )

        seat_holder_2 = await create_customer(
            save_fixture,
            organization=seat_org,
            email="seat_holder_2@example.com",
        )

        seat1 = await create_customer_seat(
            save_fixture,
            subscription=billing_manager_subscription,
            customer=seat_holder_1,
            status=SeatStatus.claimed,
            claimed_at=utc_now(),
        )
        await session.refresh(seat1, ["subscription", "customer"])
        assert seat1.subscription is not None
        await session.refresh(
            seat1.subscription, ["product", "customer", "subscription_product_prices"]
        )
        assert seat1.subscription is not None
        await session.refresh(seat1.subscription.product, ["organization"])

        seat2 = await create_customer_seat(
            save_fixture,
            subscription=billing_manager_subscription,
            customer=seat_holder_2,
            status=SeatStatus.claimed,
            claimed_at=utc_now(),
        )
        await session.refresh(seat2, ["subscription", "customer"])
        assert seat2.subscription is not None
        await session.refresh(
            seat2.subscription, ["product", "customer", "subscription_product_prices"]
        )
        assert seat2.subscription is not None
        await session.refresh(seat2.subscription.product, ["organization"])

        timestamp = utc_now()
        events = [
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=1),
                organization=seat_org,
                customer=seat_holder_1,
                metadata={"tokens": 20, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=2),
                organization=seat_org,
                customer=seat_holder_2,
                metadata={"tokens": 10, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=3),
                organization=seat_org,
                customer=seat_holder_1,
                metadata={"tokens": 15, "model": "lite"},
            ),
        ]
        await event_service._create_meter_events(session, events)

        entries = await meter_service.create_billing_entries(session, meter)

        assert len(entries) == 3
        for entry in entries:
            assert entry.event is not None
            assert entry.customer == billing_manager
            assert entry.subscription == billing_manager_subscription
            assert entry.product_price == seat_product.prices[0]
            assert entry.direction == BillingEntryDirection.debit

        enqueue_job_mock.assert_called_once_with(
            "subscription.update_meters", billing_manager_subscription.id
        )

    async def test_seat_holders_across_reenqueued_pages(
        self,
        enqueue_job_mock: AsyncMock,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        account: Account,
    ) -> None:
        mocker.patch("polar.meter.service._BILLING_ENTRY_BATCH_SIZE", 2)
        price_lookup_spy = mocker.spy(
            SubscriptionProductPriceRepository, "get_by_customers_and_meter"
        )

        seat_org = await create_organization(save_fixture, account)

        meter = await create_meter(
            save_fixture,
            name="Lite Model Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
            organization=seat_org,
        )

        billing_manager = await create_customer(save_fixture, organization=seat_org)

        seat_product = await create_product(
            save_fixture,
            organization=seat_org,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(100), None, "usd"), ("seat", 1000, "usd")],
        )

        billing_manager_subscription = await create_subscription_with_seats(
            save_fixture,
            product=seat_product,
            customer=billing_manager,
            seats=5,
        )
        await session.refresh(
            billing_manager_subscription, ["subscription_product_prices"]
        )

        seat_holders: list[Customer] = []
        for i in range(3):
            seat_holder = await create_customer(
                save_fixture,
                organization=seat_org,
                email=f"seat_holder_{i}@example.com",
            )
            seat = await create_customer_seat(
                save_fixture,
                subscription=billing_manager_subscription,
                customer=seat_holder,
                status=SeatStatus.claimed,
                claimed_at=utc_now(),
            )
            await session.refresh(seat, ["subscription", "customer"])
            assert seat.subscription is not None
            await session.refresh(
                seat.subscription,
                ["product", "customer", "subscription_product_prices"],
            )
            await session.refresh(seat.subscription.product, ["organization"])
            seat_holders.append(seat_holder)

        timestamp = utc_now()
        events: list[Event] = []
        for i in range(5):
            events.append(
                await create_event(
                    save_fixture,
                    timestamp=timestamp + timedelta(seconds=i + 1),
                    organization=seat_org,
                    customer=seat_holders[i % 3],
                    metadata={"tokens": 10, "model": "lite"},
                )
            )
        await event_service._create_meter_events(session, events)

        entries: list[BillingEntry] = []
        for _ in range(3):
            entries.extend(await meter_service.create_billing_entries(session, meter))

        assert len(entries) == 5
        for entry in entries:
            assert entry.customer == billing_manager
            assert entry.subscription == billing_manager_subscription
            assert entry.product_price == seat_product.prices[0]
            assert entry.direction == BillingEntryDirection.debit

        assert meter.last_billed_event == events[-1]

        assert price_lookup_spy.call_count == 3

        assert (
            sum(
                call.args == ("meter.billing_entries", meter.id)
                for call in enqueue_job_mock.call_args_list
            )
            == 2
        )
        assert (
            sum(
                call.args
                == ("subscription.update_meters", billing_manager_subscription.id)
                for call in enqueue_job_mock.call_args_list
            )
            == 3
        )

    async def test_billing_manager_is_seat_holder(
        self,
        enqueue_job_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        account: Account,
    ) -> None:
        seat_org = await create_organization(save_fixture, account)

        meter = await create_meter(
            save_fixture,
            name="Lite Model Usage",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
            organization=seat_org,
        )

        billing_manager = await create_customer(save_fixture, organization=seat_org)

        seat_product = await create_product(
            save_fixture,
            organization=seat_org,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(100), None, "usd"), ("seat", 1000, "usd")],
        )

        billing_manager_subscription = await create_subscription_with_seats(
            save_fixture,
            product=seat_product,
            customer=billing_manager,
            seats=5,
        )
        await session.refresh(
            billing_manager_subscription, ["subscription_product_prices"]
        )

        seat_holder_2 = await create_customer(
            save_fixture,
            organization=seat_org,
            email="seat_holder_2@example.com",
        )

        seat1 = await create_customer_seat(
            save_fixture,
            subscription=billing_manager_subscription,
            customer=billing_manager,
            status=SeatStatus.claimed,
            claimed_at=utc_now(),
        )
        await session.refresh(seat1, ["subscription", "customer"])
        assert seat1.subscription is not None
        await session.refresh(
            seat1.subscription, ["product", "customer", "subscription_product_prices"]
        )
        assert seat1.subscription is not None
        await session.refresh(seat1.subscription.product, ["organization"])

        seat2 = await create_customer_seat(
            save_fixture,
            subscription=billing_manager_subscription,
            customer=seat_holder_2,
            status=SeatStatus.claimed,
            claimed_at=utc_now(),
        )
        await session.refresh(seat2, ["subscription", "customer"])
        assert seat2.subscription is not None
        await session.refresh(
            seat2.subscription, ["product", "customer", "subscription_product_prices"]
        )
        assert seat2.subscription is not None
        await session.refresh(seat2.subscription.product, ["organization"])

        timestamp = utc_now()
        events = [
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=1),
                organization=seat_org,
                customer=billing_manager,
                metadata={"tokens": 20, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=2),
                organization=seat_org,
                customer=seat_holder_2,
                metadata={"tokens": 10, "model": "lite"},
            ),
            await create_event(
                save_fixture,
                timestamp=timestamp + timedelta(seconds=3),
                organization=seat_org,
                customer=billing_manager,
                metadata={"tokens": 15, "model": "lite"},
            ),
        ]
        await event_service._create_meter_events(session, events)

        entries = await meter_service.create_billing_entries(session, meter)

        assert len(entries) == 3
        for entry in entries:
            assert entry.event is not None
            assert entry.customer == billing_manager
            assert entry.subscription == billing_manager_subscription
            assert entry.product_price == seat_product.prices[0]
            assert entry.direction == BillingEntryDirection.debit

        enqueue_job_mock.assert_called_once_with(
            "subscription.update_meters", billing_manager_subscription.id
        )
