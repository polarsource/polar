import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from polar.event.system import SystemEvent
from polar.meter.aggregation import (
    LastAggregation,
    UniqueAggregation,
    hash_unique_value,
)
from polar.models import Customer, Meter, Organization, ReducerBucket, StagedEvent
from polar.models.event import EventSource
from polar.models.reducer import ReducerKind
from polar.postgres import AsyncSession
from polar.reducer import buckets as reducer_buckets
from polar.reducer.bucket_repository import BucketUpdate, ReducerBucketRepository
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
            count=2, total=Decimal(7), minimum=Decimal(-3), maximum=Decimal(10)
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
        assert summary == UsageSummary(count=5, unique_hashes=expected_hashes)


@pytest.mark.anyio
class TestAddToClosedBuckets:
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
        bucket_id = (reducer, BUCKET_START, customer.id, None)

        await reducer_buckets.add_to_closed_buckets(
            session, {bucket_id: [(BUCKET_START, h2), (BUCKET_START, h3)]}
        )
        [updated] = await ReducerBucketRepository.from_session(
            session
        ).get_all_starting_within(reducer, BUCKET_START, BUCKET_END, customer.id, None)
        assert updated.count == 4
        assert updated.hashes == sorted([h1, h2, h3])

        await reducer_buckets.add_to_closed_buckets(
            session, {bucket_id: [(BUCKET_START, h1)]}
        )
        [updated] = await ReducerBucketRepository.from_session(
            session
        ).get_all_starting_within(reducer, BUCKET_START, BUCKET_END, customer.id, None)
        assert updated.count == 5
        assert updated.hashes == sorted([h1, h2, h3])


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
                    customer_id=customer.id,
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

        assert summaries == {0: UsageSummary(count=2)}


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

    async def test_mixes_numeric_and_unique_reducers_in_one_call(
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
        h1 = hash_unique_value("alice")
        h2 = hash_unique_value("bob")
        assert h1 is not None
        assert h2 is not None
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

        totals = await ReducerBucketRepository.from_session(
            session
        ).get_unsealed_totals_by_identity(
            organization.id,
            {
                (numeric_reducer.id, (customer.id, None)): None,
                (unique_reducer.id, (customer.id, None)): None,
            },
            aggregations={
                numeric_reducer.id: numeric_reducer.aggregation,
                unique_reducer.id: unique_reducer.aggregation,
            },
        )

        assert totals[(numeric_reducer.id, (customer.id, None))] == UsageSummary(
            count=3, total=Decimal(15), minimum=Decimal(2), maximum=Decimal(8)
        )
        assert totals[(unique_reducer.id, (customer.id, None))] == UsageSummary(
            count=3, unique_hashes=frozenset({h1, h2})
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


@pytest.mark.anyio
class TestUpdateAll:
    async def test_updates_all_null_and_mixed_columns_in_batch(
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
        existing_hash = hash_unique_value("a")
        new_hash = hash_unique_value("b")
        assert existing_hash is not None
        assert new_hash is not None
        count_bucket = ReducerBucket(
            organization=organization,
            reducer=reducer,
            customer_id=customer.id,
            bucket_start=BUCKET_START,
            bucket_end=BUCKET_END,
            count=1,
            sum=Decimal(0),
        )
        preserved_bucket = ReducerBucket(
            organization=organization,
            reducer=reducer,
            customer_id=customer.id,
            bucket_start=BUCKET_END,
            bucket_end=BUCKET_END + REDUCER_BUCKET_SIZE,
            count=2,
            sum=Decimal(10),
            min=Decimal(3),
            max=Decimal(7),
            hashes=[existing_hash],
            last={"v": 1},
            last_at=BUCKET_START,
        )
        updated_bucket = ReducerBucket(
            organization=organization,
            reducer=reducer,
            customer_id=customer.id,
            bucket_start=BUCKET_END + REDUCER_BUCKET_SIZE,
            bucket_end=BUCKET_END + 2 * REDUCER_BUCKET_SIZE,
            count=1,
            sum=Decimal(5),
            min=Decimal(5),
            max=Decimal(5),
            hashes=[existing_hash],
            last=1,
            last_at=BUCKET_START,
        )
        await save_fixture(count_bucket)
        await save_fixture(preserved_bucket)
        await save_fixture(updated_bucket)

        repo = ReducerBucketRepository.from_session(session)
        # All-NULL nullable columns in one batch (verifies explicit casts).
        await repo.update_all([BucketUpdate.from_merge(count_bucket, {"count": 4})])
        assert count_bucket.count == 4
        assert count_bucket not in session.dirty

        # Mixed update: one preserves hashes/last, one updates both.
        later = BUCKET_START + timedelta(seconds=30)
        await repo.update_all(
            [
                BucketUpdate.from_merge(
                    preserved_bucket,
                    {"count": 5, "sum": Decimal(18), "max": Decimal(9)},
                ),
                BucketUpdate.from_merge(
                    updated_bucket,
                    {
                        "count": 3,
                        "hashes": sorted([existing_hash, new_hash]),
                        "last": 42,
                        "last_at": later,
                    },
                ),
            ]
        )
        assert preserved_bucket not in session.dirty
        assert updated_bucket not in session.dirty

        count_id = count_bucket.id
        preserved_id = preserved_bucket.id
        updated_id = updated_bucket.id
        session.expire_all()
        reloaded_count = await session.get(ReducerBucket, count_id)
        reloaded_preserved = await session.get(ReducerBucket, preserved_id)
        reloaded_updated = await session.get(ReducerBucket, updated_id)
        assert reloaded_count is not None
        assert reloaded_preserved is not None
        assert reloaded_updated is not None
        assert reloaded_count.count == 4
        assert reloaded_count.min is None
        assert reloaded_count.hashes is None
        assert reloaded_count.last is None
        assert reloaded_preserved.count == 5
        assert reloaded_preserved.sum == Decimal(18)
        assert reloaded_preserved.min == Decimal(3)
        assert reloaded_preserved.max == Decimal(9)
        assert reloaded_preserved.hashes == [existing_hash]
        assert reloaded_preserved.last == {"v": 1}
        assert reloaded_preserved.last_at == BUCKET_START
        assert reloaded_updated.count == 3
        assert reloaded_updated.hashes == sorted([existing_hash, new_hash])
        assert reloaded_updated.last == 42
        assert reloaded_updated.last_at == later


@pytest.mark.anyio
class TestLastBuckets:
    async def test_aggregate_events_breaks_ties_and_includes_staged(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=LastAggregation(property="seats"),
        )
        await reducer_service.sync_meter(session, meter)
        reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter.id, ReducerKind.usage
        )
        assert reducer is not None

        t1 = BUCKET_START + timedelta(seconds=10)
        t2 = BUCKET_START + timedelta(seconds=30)
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            timestamp=t1,
            ingested_at=t2,
            metadata={"seats": 99},
        )
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            timestamp=t2,
            ingested_at=t2,
            metadata={"seats": 10},
        )
        # Non-numeric value is ignored.
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            timestamp=t2 + timedelta(seconds=10),
            ingested_at=t2 + timedelta(seconds=10),
            metadata={"seats": "invalid"},
        )
        # StagedEvent at same timestamp t2 with a greater value wins.
        await save_fixture(
            StagedEvent(
                organization_id=organization.id,
                name=METER_TEST_EVENT,
                source=EventSource.user,
                customer_id=customer.id,
                timestamp=t2,
                ingested_at=t2 - timedelta(seconds=5),
                user_metadata={"seats": 12},
            )
        )

        summary = await ReducerBucketRepository.from_session(session).aggregate_events(
            reducer, BUCKET_START, BUCKET_END, customer.id, None
        )
        assert summary == UsageSummary(count=3, last=12, last_at=t2)

    async def test_add_to_closed_buckets_respects_timestamp_and_keeps_greatest_on_tie(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=LastAggregation(property="seats"),
        )
        await reducer_service.sync_meter(session, meter)
        reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter.id, ReducerKind.usage
        )
        assert reducer is not None

        earlier_slot = BUCKET_START - timedelta(minutes=5)
        t0 = earlier_slot + timedelta(seconds=15)
        t1 = BUCKET_START + timedelta(seconds=10)
        t2 = BUCKET_START + timedelta(seconds=30)
        earlier_bucket_id = (reducer, earlier_slot, customer.id, None)
        bucket_id = (reducer, BUCKET_START, customer.id, None)

        await reducer_buckets.add_to_closed_buckets(
            session,
            {
                earlier_bucket_id: [(t0, 50)],
                bucket_id: [(t2, 25), (t1, 10)],
            },
        )
        await reducer_buckets.add_to_closed_buckets(
            session, {bucket_id: [(t1, 99), (t2, 0)]}
        )

        repo = ReducerBucketRepository.from_session(session)
        totals = await repo.get_unsealed_totals_by_identity(
            organization.id,
            {(reducer.id, (customer.id, None)): None},
            aggregations={reducer.id: reducer.aggregation},
        )
        assert totals[(reducer.id, (customer.id, None))] == UsageSummary(
            count=5, last=25, last_at=t2
        )

    async def test_totals_keep_greatest_value_on_tied_buckets(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer_external_id: Customer,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=LastAggregation(property="seats"),
        )
        reducer = await reducer_service.sync_meter(session, meter)
        by_id = (customer_external_id.id, None)
        by_external_id = (None, customer_external_id.external_id)
        tied_at = BUCKET_START + timedelta(seconds=10)
        for (customer_id, external_id), generation, last in (
            (by_id, 1, 12),
            (by_id, 2, 5),
            (by_external_id, 1, 9),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    customer_id=customer_id,
                    external_customer_id=external_id,
                    bucket_start=BUCKET_START,
                    bucket_end=BUCKET_END,
                    generation=generation,
                    count=1,
                    sum=Decimal(0),
                    last=last,
                    last_at=tied_at,
                )
            )

        repo = ReducerBucketRepository.from_session(session)
        for identities, count in (([by_id], 2), ([by_id, by_external_id], 3)):
            assert await repo.get_pending_totals(
                reducer, identities, start=BUCKET_START, end=BUCKET_END
            ) == UsageSummary(count=count, last=12, last_at=tied_at)

        unsealed = await repo.get_unsealed_totals_by_identity(
            organization.id,
            {(reducer.id, by_id): None},
            aggregations={reducer.id: reducer.aggregation},
        )
        assert unsealed[(reducer.id, by_id)] == UsageSummary(
            count=2, last=12, last_at=tied_at
        )

        windows = await repo.get_window_totals(
            reducer, [by_id, by_external_id], [(BUCKET_START, BUCKET_END)]
        )
        assert windows[(0, None, True, 1, None)].summary == UsageSummary(
            count=2, last=12, last_at=tied_at
        )

    async def test_multi_identity_orders_by_last_at_not_bucket_start(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer_external_id: Customer,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=LastAggregation(property="seats"),
        )
        await reducer_service.sync_meter(session, meter)
        reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter.id, ReducerKind.usage
        )
        assert reducer is not None
        assert customer_external_id.external_id is not None

        split = BUCKET_START + timedelta(minutes=2)
        # Identity 1 has a later bucket_start (split), but earlier last_at.
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducer,
                customer_id=customer_external_id.id,
                bucket_start=split,
                bucket_end=BUCKET_END,
                count=1,
                sum=Decimal(0),
                last=5,
                last_at=split + timedelta(seconds=5),
            )
        )
        # Identity 2 has an earlier bucket_start (unsplit), but later last_at.
        latest_at = split + timedelta(seconds=40)
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducer,
                external_customer_id=customer_external_id.external_id,
                bucket_start=BUCKET_START,
                bucket_end=BUCKET_END,
                count=2,
                sum=Decimal(0),
                last=12,
                last_at=latest_at,
            )
        )

        repo = ReducerBucketRepository.from_session(session)
        identities = [
            (customer_external_id.id, None),
            (None, customer_external_id.external_id),
        ]
        summary = await repo.get_pending_totals(
            reducer, identities, start=BUCKET_START, end=BUCKET_END
        )
        assert summary == UsageSummary(count=3, last=12, last_at=latest_at)

    async def test_get_window_totals_aggregates_count_and_latest_per_window(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer_external_id: Customer,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=LastAggregation(property="seats"),
        )
        reducer = await reducer_service.sync_meter(session, meter)
        assert customer_external_id.external_id is not None

        slot_1 = BUCKET_START
        slot_2 = BUCKET_END
        slot_3 = BUCKET_END + timedelta(minutes=5)
        slot_3_end = slot_3 + timedelta(minutes=5)

        t1 = slot_1 + timedelta(minutes=1)
        t2 = slot_2 + timedelta(minutes=1)
        t3 = slot_2 + timedelta(minutes=3)
        t4 = slot_3 + timedelta(minutes=2)

        for bucket_start, customer_id, ext_id, count, last, last_at in (
            (slot_1, customer_external_id.id, None, 2, 10, t1),
            (slot_2, customer_external_id.id, None, 1, 20, t2),
            (slot_2, None, customer_external_id.external_id, 3, 7, t3),
            (slot_3, customer_external_id.id, None, 1, 0, t4),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    customer_id=customer_id,
                    external_customer_id=ext_id,
                    bucket_start=bucket_start,
                    bucket_end=bucket_start + timedelta(minutes=5),
                    count=count,
                    sum=Decimal(0),
                    last=last,
                    last_at=last_at,
                )
            )

        identities = [
            (customer_external_id.id, None),
            (None, customer_external_id.external_id),
        ]
        totals = await ReducerBucketRepository.from_session(session).get_window_totals(
            reducer,
            identities,
            [(slot_1, slot_3), (slot_3, slot_3_end)],
        )

        window_0 = totals[(0, None, True, 1, None)]
        assert window_0.summary == UsageSummary(count=6, last=7, last_at=t3)
        assert window_0.start == slot_1
        assert window_0.end == slot_3
        assert window_0.has_open is True
        assert window_0.has_unbilled is True

        window_1 = totals[(1, None, True, 1, None)]
        assert window_1.summary == UsageSummary(count=1, last=0, last_at=t4)
        assert window_1.start == slot_3
        assert window_1.end == slot_3_end
