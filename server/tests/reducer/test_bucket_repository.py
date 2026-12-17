import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from polar.event.system import SystemEvent
from polar.meter.aggregation import (
    AggregationFunction,
    LastAggregation,
    UniqueAggregation,
    hash_unique_value,
)
from polar.models import Customer, Meter, Organization, ReducerBucket, StagedEvent
from polar.models.event import EventSource
from polar.models.reducer import ReducerKind
from polar.postgres import AsyncSession
from polar.reducer.bucket_repository import ReducerBucketRepository
from polar.reducer.repository import ReducerRepository
from polar.reducer.service import REDUCER_BUCKET_SIZE
from polar.reducer.service import reducer as reducer_service
from polar.reducer.types import UsageSummary
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    METER_TEST_EVENT,
    create_event,
    create_meter,
)

BUCKET_START = datetime(2026, 10, 7, 12, 5, tzinfo=UTC)
BUCKET_END = BUCKET_START + timedelta(minutes=5)


@pytest.mark.anyio
class TestAggregateEvents:
    async def test_credit_reducer_counts_the_meters_credit_events(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter.id, ReducerKind.credit
        )
        assert reducer is not None
        for meter_id, units in ((meter.id, 10), (meter.id, -3), (uuid.uuid4(), 100)):
            await create_event(
                save_fixture,
                organization=organization,
                source=EventSource.system,
                name=SystemEvent.meter_credited,
                timestamp=BUCKET_START,
                customer=customer,
                metadata={"meter_id": str(meter_id), "units": units, "rollover": False},
            )

        summary = await ReducerBucketRepository.from_session(session).aggregate_events(
            reducer, BUCKET_START, BUCKET_END, customer.id, None
        )

        assert summary == UsageSummary(
            count=2,
            total=Decimal(7),
            minimum=Decimal(-3),
            maximum=Decimal(10),
        )

    async def test_usage_reducer_bounds_ingestion_by_the_bucket_start(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter.id, ReducerKind.usage
        )
        assert reducer is not None
        for ingested_at in (
            BUCKET_START - timedelta(seconds=4),
            BUCKET_START - timedelta(seconds=6),
        ):
            await create_event(
                save_fixture,
                organization=organization,
                timestamp=BUCKET_START,
                ingested_at=ingested_at,
                customer=customer,
            )

        summary = await ReducerBucketRepository.from_session(session).aggregate_events(
            reducer, BUCKET_START, BUCKET_END, customer.id, None
        )

        assert summary.count == 1

    async def test_unique_reducer_aggregates_events_and_staged_events(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        unique_meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        reducer = await reducer_service.sync_meter(session, unique_meter)
        in_range = BUCKET_START + timedelta(minutes=1)
        for metadata in (
            {"user_id": "alice"},
            {"user_id": "alice"},
            {"user_id": 1},
            {"user_id": 1.0},
            {},
        ):
            await create_event(
                save_fixture,
                organization=organization,
                timestamp=in_range,
                ingested_at=in_range,
                customer=customer,
                metadata=metadata,  # type: ignore[arg-type]
            )
        await save_fixture(
            StagedEvent(
                name=METER_TEST_EVENT,
                source=EventSource.user,
                timestamp=in_range,
                ingested_at=in_range,
                organization_id=organization.id,
                customer_id=customer.id,
                user_metadata={"user_id": "bob"},
            )
        )

        summary = await ReducerBucketRepository.from_session(session).aggregate_events(
            reducer, BUCKET_START, BUCKET_END, customer.id, None
        )

        expected_hashes = frozenset(
            h
            for h in (
                hash_unique_value("alice"),
                hash_unique_value(1),
                hash_unique_value("bob"),
            )
            if h is not None
        )
        assert summary == UsageSummary(
            count=5,
            total=Decimal(0),
            minimum=None,
            maximum=None,
            unique_hashes=expected_hashes,
        )

    async def test_last_reducer_aggregates_events_and_staged_events(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        last_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=LastAggregation(
                func=AggregationFunction.last, property="seats"
            ),
        )
        reducer = await reducer_service.sync_meter(session, last_meter)
        t1 = BUCKET_START + timedelta(seconds=30)
        t2 = BUCKET_START + timedelta(minutes=2)
        await create_event(
            save_fixture,
            organization=organization,
            timestamp=t1,
            ingested_at=t1,
            customer=customer,
            metadata={"seats": 25},
        )
        await create_event(
            save_fixture,
            organization=organization,
            timestamp=t2,
            ingested_at=t2,
            customer=customer,
            metadata={"seats": 10},
        )
        await create_event(
            save_fixture,
            organization=organization,
            timestamp=t2 + timedelta(seconds=10),
            ingested_at=t2 + timedelta(seconds=10),
            customer=customer,
            metadata={"seats": "ignored"},
        )
        await save_fixture(
            StagedEvent(
                name=METER_TEST_EVENT,
                source=EventSource.user,
                timestamp=t2,
                ingested_at=t2 + timedelta(seconds=5),
                organization_id=organization.id,
                customer_id=customer.id,
                user_metadata={"seats": 0},
            )
        )

        summary = await ReducerBucketRepository.from_session(session).aggregate_events(
            reducer, BUCKET_START, BUCKET_END, customer.id, None
        )

        assert summary == UsageSummary(
            count=3,
            total=Decimal(0),
            minimum=None,
            maximum=None,
            last=0,
            last_at=t2,
        )

        empty_summary = await ReducerBucketRepository.from_session(
            session
        ).aggregate_events(
            reducer,
            BUCKET_END,
            BUCKET_END + timedelta(minutes=5),
            customer.id,
            None,
        )
        assert empty_summary == UsageSummary(
            count=0,
            total=Decimal(0),
            minimum=None,
            maximum=None,
            last=None,
            last_at=None,
        )


@pytest.mark.anyio
class TestAddUniqueContributions:
    async def test_merges_and_deduplicates_hashes(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        unique_meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        reducer = await reducer_service.sync_meter(session, unique_meter)
        h1 = hash_unique_value("alice")
        h2 = hash_unique_value("bob")
        h3 = hash_unique_value("carol")
        assert h1 is not None
        assert h2 is not None
        assert h3 is not None

        bucket = ReducerBucket(
            organization=organization,
            reducer=reducer,
            customer_id=customer.id,
            bucket_start=BUCKET_START,
            bucket_end=BUCKET_END,
            count=2,
            sum=Decimal(0),
            hashes=sorted([h1, h2]),
        )
        await save_fixture(bucket)
        repository = ReducerBucketRepository.from_session(session)

        await repository.add_unique_contributions([(bucket.id, 2, sorted([h2, h3]))])
        await session.refresh(bucket)
        assert bucket.count == 4
        assert bucket.hashes == sorted([h1, h2, h3])

        await repository.add_unique_contributions([(bucket.id, 1, [h1])])
        await session.refresh(bucket)
        assert bucket.count == 5
        assert bucket.hashes == sorted([h1, h2, h3])


@pytest.mark.anyio
class TestGetWindowTotals:
    async def test_unique_reducer_deduplicates_hashes_per_group(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        unique_meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        reducer = await reducer_service.sync_meter(session, unique_meter)
        h1 = hash_unique_value("alice")
        h2 = hash_unique_value("bob")
        h3 = hash_unique_value("carol")
        assert h1 is not None
        assert h2 is not None
        assert h3 is not None

        for bucket_start, hashes in (
            (BUCKET_START, sorted([h1, h2])),
            (BUCKET_END, sorted([h2, h3])),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    customer=customer,
                    bucket_start=bucket_start,
                    bucket_end=bucket_start + timedelta(minutes=5),
                    count=len(hashes),
                    sum=Decimal(0),
                    hashes=hashes,
                )
            )

        totals = await ReducerBucketRepository.from_session(session).get_window_totals(
            reducer,
            [(customer.id, None)],
            [(BUCKET_START, BUCKET_END + timedelta(minutes=5))],
        )
        [bucket_totals] = totals.values()
        assert bucket_totals.summary.count == 4
        assert bucket_totals.summary.unique_hashes == frozenset({h1, h2, h3})

    async def test_unique_reducer_ignores_null_hashes(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        unique_meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        reducer = await reducer_service.sync_meter(session, unique_meter)
        h1 = hash_unique_value("alice")
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducer,
                customer_id=customer.id,
                bucket_start=BUCKET_START,
                bucket_end=BUCKET_END,
                count=2,
                sum=Decimal(0),
                hashes=[h1, None],
            )
        )

        totals = await ReducerBucketRepository.from_session(session).get_window_totals(
            reducer, [(customer.id, None)], [(BUCKET_START, BUCKET_END)]
        )
        [bucket_totals] = totals.values()
        assert bucket_totals.summary.unique_hashes == frozenset({h1})

    async def test_last_reducer_picks_latest_bucket_value(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        last_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=LastAggregation(
                func=AggregationFunction.last, property="seats"
            ),
        )
        reducer = await reducer_service.sync_meter(session, last_meter)
        t1 = BUCKET_START + timedelta(minutes=1)
        t2 = BUCKET_END + timedelta(minutes=1)
        for bucket_start, last, last_at in (
            (BUCKET_START, 50, t1),
            (BUCKET_END, 0, t2),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    customer=customer,
                    bucket_start=bucket_start,
                    bucket_end=bucket_start + timedelta(minutes=5),
                    count=1,
                    sum=Decimal(0),
                    last=last,
                    last_at=last_at,
                )
            )

        totals = await ReducerBucketRepository.from_session(session).get_window_totals(
            reducer,
            [(customer.id, None)],
            [(BUCKET_START, BUCKET_END + timedelta(minutes=5))],
        )
        [bucket_totals] = totals.values()
        assert bucket_totals.summary.count == 2
        assert bucket_totals.summary.last == 0
        assert bucket_totals.summary.last_at == t2


@pytest.mark.anyio
class TestAggregateEventsBatch:
    async def test_returns_stored_and_staged_summaries_per_request(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        customer_second: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter.id, ReducerKind.usage
        )
        assert reducer is not None
        in_range = BUCKET_START + timedelta(minutes=1)
        await create_event(
            save_fixture,
            organization=organization,
            timestamp=in_range,
            ingested_at=in_range,
            customer=customer,
        )
        await save_fixture(
            StagedEvent(
                name=METER_TEST_EVENT,
                source=EventSource.user,
                timestamp=in_range,
                ingested_at=in_range,
                organization_id=organization.id,
                customer_id=customer.id,
                user_metadata={},
            )
        )

        summaries = await ReducerBucketRepository.from_session(
            session
        ).aggregate_events_batch(
            [
                (reducer, BUCKET_START, BUCKET_END, customer.id, None),
                (reducer, BUCKET_START, BUCKET_END, customer_second.id, None),
            ]
        )

        assert summaries == [
            (0, UsageSummary(count=1, total=Decimal(0), minimum=None, maximum=None)),
            (0, UsageSummary(count=1, total=Decimal(0), minimum=None, maximum=None)),
            (1, UsageSummary(count=0, total=Decimal(0), minimum=None, maximum=None)),
            (1, UsageSummary(count=0, total=Decimal(0), minimum=None, maximum=None)),
        ]

    async def test_last_reducer_returns_stored_and_staged_last(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        last_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=LastAggregation(
                func=AggregationFunction.last, property="seats"
            ),
        )
        reducer = await reducer_service.sync_meter(session, last_meter)
        t1 = BUCKET_START + timedelta(minutes=1)
        t2 = BUCKET_START + timedelta(minutes=2)
        await create_event(
            save_fixture,
            organization=organization,
            timestamp=t1,
            ingested_at=t1,
            customer=customer,
            metadata={"seats": 12},
        )
        await save_fixture(
            StagedEvent(
                name=METER_TEST_EVENT,
                source=EventSource.user,
                timestamp=t2,
                ingested_at=t2,
                organization_id=organization.id,
                customer_id=customer.id,
                user_metadata={"seats": 0},
            )
        )

        summaries = await ReducerBucketRepository.from_session(
            session
        ).aggregate_events_batch(
            [(reducer, BUCKET_START, BUCKET_END, customer.id, None)]
        )

        assert summaries == [
            (
                0,
                UsageSummary(
                    count=1,
                    total=Decimal(0),
                    minimum=None,
                    maximum=None,
                    last=12,
                    last_at=t1,
                ),
            ),
            (
                0,
                UsageSummary(
                    count=1,
                    total=Decimal(0),
                    minimum=None,
                    maximum=None,
                    last=0,
                    last_at=t2,
                ),
            ),
        ]


@pytest.mark.anyio
class TestGetIdentitiesWithEvents:
    async def test_events_and_staged_events_in_the_range(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter.id, ReducerKind.usage
        )
        assert reducer is not None
        in_range = BUCKET_START + timedelta(minutes=1)
        await create_event(
            save_fixture,
            organization=organization,
            timestamp=in_range,
            customer=customer,
        )
        for external_customer_id, name, timestamp in (
            ("external", METER_TEST_EVENT, in_range),
            ("external", METER_TEST_EVENT, in_range),
            ("other_event", "other", in_range),
            ("next_bucket", METER_TEST_EVENT, BUCKET_END),
        ):
            await create_event(
                save_fixture,
                organization=organization,
                name=name,
                timestamp=timestamp,
                external_customer_id=external_customer_id,
            )
        for external_customer_id in ("external", "staged"):
            await save_fixture(
                StagedEvent(
                    name=METER_TEST_EVENT,
                    source=EventSource.user,
                    timestamp=in_range,
                    organization_id=organization.id,
                    external_customer_id=external_customer_id,
                    user_metadata={},
                )
            )

        identities = await ReducerBucketRepository.from_session(
            session
        ).get_identities_with_events(reducer, BUCKET_START, BUCKET_END)

        assert sorted(identities, key=str) == sorted(
            [(customer.id, None), (None, "external"), (None, "staged")], key=str
        )


@pytest.mark.anyio
class TestGetUnsealedTotalsByIdentity:
    async def test_leaves_out_a_bucket_pairing_two_customers_identities(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        customer_second: Customer,
        meter: Meter,
    ) -> None:
        reducer = await reducer_service.sync_meter(session, meter)
        for customer_id, external_customer_id, count in (
            (customer.id, "first", 1),
            (customer_second.id, "second", 2),
            (customer.id, "second", 100),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    customer_id=customer_id,
                    external_customer_id=external_customer_id,
                    bucket_start=BUCKET_START,
                    bucket_end=BUCKET_END,
                    count=count,
                    sum=Decimal(count),
                    min=Decimal(1),
                    max=Decimal(1),
                )
            )

        totals = await ReducerBucketRepository.from_session(
            session
        ).get_unsealed_totals_by_identity(
            organization.id,
            {
                (reducer.id, (customer.id, "first")): None,
                (reducer.id, (customer_second.id, "second")): None,
            },
        )

        assert [summary.count for summary in totals.values()] == [1, 2]

    async def test_bounds_a_bucket_pairing_two_customers_identities_by_its_own(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        customer_second: Customer,
        meter: Meter,
    ) -> None:
        reducer = await reducer_service.sync_meter(session, meter)
        for customer_id, external_customer_id, bucket_start in (
            (customer.id, "second", BUCKET_START),
            (customer.id, "second", BUCKET_END),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    customer_id=customer_id,
                    external_customer_id=external_customer_id,
                    bucket_start=bucket_start,
                    bucket_end=bucket_start + timedelta(minutes=5),
                    count=1,
                    sum=Decimal(1),
                    min=Decimal(1),
                    max=Decimal(1),
                )
            )

        totals = await ReducerBucketRepository.from_session(
            session
        ).get_unsealed_totals_by_identity(
            organization.id,
            {
                (reducer.id, (customer.id, "first")): None,
                (reducer.id, (customer_second.id, "second")): None,
                (reducer.id, (customer.id, "second")): BUCKET_END,
            },
        )

        summary = totals[(reducer.id, (customer.id, "second"))]
        assert summary.count == 1

    async def test_mixes_numeric_unique_and_last_reducers_in_one_query(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        numeric_reducer = await reducer_service.sync_meter(session, meter)
        unique_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        unique_reducer = await reducer_service.sync_meter(session, unique_meter)
        last_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=LastAggregation(
                func=AggregationFunction.last, property="seats"
            ),
        )
        last_reducer = await reducer_service.sync_meter(session, last_meter)
        h1 = hash_unique_value("alice")
        h2 = hash_unique_value("bob")
        assert h1 is not None
        assert h2 is not None
        t1 = BUCKET_START + timedelta(minutes=1)
        t2 = BUCKET_END + timedelta(minutes=1)
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=numeric_reducer,
                customer_id=customer.id,
                bucket_start=BUCKET_START,
                bucket_end=BUCKET_END,
                count=3,
                sum=Decimal(15),
                min=Decimal(2),
                max=Decimal(8),
            )
        )
        for bucket_start, hashes in (
            (BUCKET_START, [h1]),
            (BUCKET_END, [h1, h2]),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=unique_reducer,
                    customer_id=customer.id,
                    bucket_start=bucket_start,
                    bucket_end=bucket_start + timedelta(minutes=5),
                    count=len(hashes),
                    sum=Decimal(0),
                    hashes=hashes,
                )
            )
        for bucket_start, last, last_at in (
            (BUCKET_START, 10, t1),
            (BUCKET_END, 0, t2),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=last_reducer,
                    customer=customer,
                    bucket_start=bucket_start,
                    bucket_end=bucket_start + timedelta(minutes=5),
                    count=1,
                    sum=Decimal(0),
                    last=last,
                    last_at=last_at,
                )
            )

        totals = await ReducerBucketRepository.from_session(
            session
        ).get_unsealed_totals_by_identity(
            organization.id,
            {
                (numeric_reducer.id, (customer.id, None)): None,
                (unique_reducer.id, (customer.id, None)): None,
                (last_reducer.id, (customer.id, None)): None,
            },
            aggregations={
                numeric_reducer.id: numeric_reducer.aggregation,
                unique_reducer.id: unique_reducer.aggregation,
                last_reducer.id: last_reducer.aggregation,
            },
        )

        assert totals[(numeric_reducer.id, (customer.id, None))] == UsageSummary(
            count=3, total=Decimal(15), minimum=Decimal(2), maximum=Decimal(8)
        )
        assert totals[(unique_reducer.id, (customer.id, None))] == UsageSummary(
            count=3,
            total=Decimal(0),
            minimum=None,
            maximum=None,
            unique_hashes=frozenset({h1, h2}),
        )
        assert totals[(last_reducer.id, (customer.id, None))] == UsageSummary(
            count=2,
            total=Decimal(0),
            minimum=None,
            maximum=None,
            last=0,
            last_at=t2,
        )


@pytest.mark.anyio
class TestIsCreditBilled:
    async def test_tracks_billed_generation_by_ingestion_time(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter.id, ReducerKind.credit
        )
        assert reducer is not None
        repo = ReducerBucketRepository.from_session(session)

        credit_time = BUCKET_START + timedelta(minutes=1)
        sealed_at = BUCKET_START + timedelta(minutes=2)
        early_credit = await create_event(
            save_fixture,
            organization=organization,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            timestamp=credit_time,
            ingested_at=credit_time,
            customer=customer,
            metadata={"meter_id": str(meter.id), "units": 10, "rollover": False},
        )
        late_credit = await create_event(
            save_fixture,
            organization=organization,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            timestamp=credit_time,
            ingested_at=sealed_at + timedelta(minutes=1),
            customer=customer,
            metadata={"meter_id": str(meter.id), "units": 10, "rollover": False},
        )

        assert (
            await repo.is_credit_billed(
                reducer, customer, early_credit, bucket_size=REDUCER_BUCKET_SIZE
            )
            is False
        )

        for generation, sealed in ((1, sealed_at), (2, None)):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    customer_id=customer.id,
                    bucket_start=BUCKET_START,
                    bucket_end=BUCKET_END,
                    generation=generation,
                    count=1,
                    sum=Decimal(10),
                    min=Decimal(10),
                    max=Decimal(10),
                    sealed_at=sealed,
                    billed_at=sealed,
                )
            )

        assert (
            await repo.is_credit_billed(
                reducer, customer, early_credit, bucket_size=REDUCER_BUCKET_SIZE
            )
            is True
        )
        assert (
            await repo.is_credit_billed(
                reducer, customer, late_credit, bucket_size=REDUCER_BUCKET_SIZE
            )
            is False
        )


@pytest.mark.anyio
class TestMarkIdsAsBilled:
    async def test_more_ids_than_driver_arguments(self, session: AsyncSession) -> None:
        repo = ReducerBucketRepository.from_session(session)

        billed = await repo.mark_ids_as_billed(
            [uuid.uuid4() for _ in range(32_765)],
            uuid.uuid4(),
            billed_at=BUCKET_END,
        )

        assert billed == 0
