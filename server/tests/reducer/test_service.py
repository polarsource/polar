import json
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import chain
from typing import Any, Literal, cast
from zoneinfo import ZoneInfo

import dramatiq
import pytest
from logfire.testing import CaptureLogfire
from pytest_mock import MockerFixture
from redis.exceptions import RedisError
from sqlalchemy import select

from polar.event.system import SystemEvent
from polar.kit.time_queries import TimeInterval
from polar.kit.utils import utc_now
from polar.meter.aggregation import (
    Aggregation,
    AggregationFunction,
    CountAggregation,
    LastAggregation,
    PropertyAggregation,
    SQLAggregationFunction,
    UniqueAggregation,
    hash_unique_value,
)
from polar.models import (
    Customer,
    Event,
    Meter,
    MeterReducer,
    Order,
    Organization,
    Reducer,
    ReducerBucket,
    StagedEvent,
)
from polar.models.event import EventSource
from polar.models.reducer import ReducerKind
from polar.postgres import AsyncSession
from polar.redis import Redis
from polar.reducer import buckets
from polar.reducer.bucket_repository import ReducerBucketRepository
from polar.reducer.credit_service import credit_reducer as credit_reducer_service
from polar.reducer.helpers import finalize_quantity, get_customer_identities
from polar.reducer.redis_store import (
    add_to_buckets,
    get_bucket_totals,
    get_reducer_bucket_key,
)
from polar.reducer.repository import ReducerRepository
from polar.reducer.service import (
    REDUCER_BUCKET_SIZE,
    get_reducer_bucket_start,
    merge_summaries,
)
from polar.reducer.service import reducer as reducer_service
from polar.reducer.strategies import get_strategy
from polar.reducer.types import MeterUsage, UsageSummary, UsageWindow, WindowUsage
from polar.worker import JobQueueManager
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    METER_TEST_EVENT,
    create_customer,
    create_event,
    create_meter,
    create_order,
    create_reducer,
    create_reducer_bucket,
)

BUCKET_START = datetime(2026, 10, 7, 12, 5, tzinfo=UTC)
NEXT_BUCKET_START = datetime(2026, 10, 7, 12, 10, tzinfo=UTC)


def build_event(
    organization: Organization,
    *,
    timestamp: datetime = BUCKET_START,
    customer_id: uuid.UUID | None = None,
    external_customer_id: str | None = "external",
    metadata: dict[str, Any] | None = None,
) -> Event:
    return Event(
        name=METER_TEST_EVENT,
        timestamp=timestamp,
        organization_id=organization.id,
        customer_id=customer_id,
        external_customer_id=external_customer_id,
        user_metadata=metadata or {},
    )


class TestGetReducerBucketStart:
    @pytest.mark.parametrize(
        ("timestamp", "expected"),
        [
            (BUCKET_START, BUCKET_START),
            (datetime(2026, 10, 7, 12, 9, 59, 999999, tzinfo=UTC), BUCKET_START),
            (NEXT_BUCKET_START, NEXT_BUCKET_START),
        ],
    )
    def test_floors_to_bucket(self, timestamp: datetime, expected: datetime) -> None:
        assert get_reducer_bucket_start(timestamp) == expected


@pytest.mark.anyio
class TestRollup:
    @pytest.fixture(autouse=True)
    def active_now(self, mocker: MockerFixture) -> None:
        mocker.patch(
            "polar.reducer.service.utc_now",
            return_value=BUCKET_START + timedelta(minutes=1),
        )
        mocker.patch("polar.reducer.service.enqueue_job")

    async def test_routes_buckets_by_age(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        previous_start = BUCKET_START - REDUCER_BUCKET_SIZE
        outdated_start = BUCKET_START - 2 * REDUCER_BUCKET_SIZE
        events = [
            build_event(organization, timestamp=start)
            for start in (BUCKET_START, previous_start, outdated_start)
        ]

        await reducer_service.rollup(session, redis, organization.id, events)

        current, previous, outdated = (
            get_reducer_bucket_key(reducer.id, start, None, "external")
            for start in (BUCKET_START, previous_start, outdated_start)
        )
        assert cast(bytes | None, await redis.get(current)) == b"1"
        assert cast(bytes | None, await redis.get(previous)) == b"1"
        assert await redis.exists(outdated) == 0
        assert [
            (bucket.bucket_start, bucket.bucket_end, bucket.count, bucket.generation)
            for bucket in await get_buckets(session)
        ] == [
            (outdated_start, previous_start, 1, 1),
            (previous_start, BUCKET_START, 1, 1),
        ]

    async def test_adds_to_closed_buckets(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        sum_reducer: Reducer,
        redis: Redis,
        organization: Organization,
    ) -> None:
        enqueue_outpost_event = mocker.patch(
            "polar.reducer.buckets.enqueue_outpost_event"
        )
        previous_start = BUCKET_START - REDUCER_BUCKET_SIZE
        for batch in ((0.1, 0.2), (0.3,)):
            await reducer_service.rollup(
                session,
                redis,
                organization.id,
                [
                    build_event(
                        organization,
                        timestamp=previous_start,
                        metadata={"tokens": tokens},
                    )
                    for tokens in batch
                ],
            )

        [bucket] = await get_buckets(session)
        assert (bucket.generation, bucket.count, bucket.sum) == (1, 3, Decimal("0.6"))
        assert (bucket.min, bucket.max) == (Decimal("0.1"), Decimal("0.3"))
        assert bucket.synced_at is None
        enqueue_outpost_event.assert_called_with(
            organization.id,
            {
                "type": "reducer_bucket",
                "reducer_id": sum_reducer.id,
                "customer_id": None,
                "external_customer_id": "external",
            },
        )
        assert enqueue_outpost_event.call_count == 2

    async def test_adds_to_closed_buckets_of_count_reducer(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        await create_reducer(save_fixture, organization=organization, meters=[meter])
        previous_start = BUCKET_START - REDUCER_BUCKET_SIZE
        for _ in range(2):
            await reducer_service.rollup(
                session,
                redis,
                organization.id,
                [build_event(organization, timestamp=previous_start)],
            )

        [bucket] = await get_buckets(session)
        await session.refresh(bucket)
        assert (bucket.count, bucket.min, bucket.max) == (2, None, None)

    async def test_adds_float_values_to_open_bucket(
        self,
        session: AsyncSession,
        sum_reducer: Reducer,
        redis: Redis,
        organization: Organization,
    ) -> None:
        previous_start = BUCKET_START - REDUCER_BUCKET_SIZE
        for tokens in (1.5, 2.5):
            await reducer_service.rollup(
                session,
                redis,
                organization.id,
                [
                    build_event(
                        organization,
                        timestamp=previous_start,
                        metadata={"tokens": tokens},
                    )
                ],
            )

        [bucket] = await get_buckets(session)
        await session.refresh(bucket)
        assert (bucket.count, bucket.sum) == (2, Decimal(4))

    async def test_adds_to_next_generation_once_billed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        sum_reducer: Reducer,
        redis: Redis,
        organization: Organization,
    ) -> None:
        previous_start = BUCKET_START - REDUCER_BUCKET_SIZE
        for tokens in (3, 4):
            await reducer_service.rollup(
                session,
                redis,
                organization.id,
                [
                    build_event(
                        organization,
                        timestamp=previous_start,
                        metadata={"tokens": tokens},
                    )
                ],
            )
            [*_, latest] = await get_buckets(session)
            latest.sealed_at = BILLED_AT
            await save_fixture(latest)

        first, second = await get_buckets(session)
        assert (first.generation, first.sum) == (1, Decimal(3))
        assert (second.generation, second.sum) == (2, Decimal(4))

    async def test_adds_to_several_closed_buckets_at_once(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        sum_reducer: Reducer,
        redis: Redis,
        organization: Organization,
    ) -> None:
        older_start = BUCKET_START - 2 * REDUCER_BUCKET_SIZE
        previous_start = BUCKET_START - REDUCER_BUCKET_SIZE
        await reducer_service.rollup(
            session,
            redis,
            organization.id,
            [
                build_event(
                    organization, timestamp=older_start, metadata={"tokens": 1}
                ),
                build_event(
                    organization, timestamp=previous_start, metadata={"tokens": 2}
                ),
            ],
        )
        older, _ = await get_buckets(session)
        older.sealed_at = BILLED_AT
        await save_fixture(older)

        await reducer_service.rollup(
            session,
            redis,
            organization.id,
            [
                build_event(
                    organization, timestamp=older_start, metadata={"tokens": 3}
                ),
                build_event(
                    organization, timestamp=previous_start, metadata={"tokens": 4}
                ),
                build_event(
                    organization,
                    timestamp=previous_start,
                    external_customer_id="other",
                    metadata={"tokens": 5},
                ),
            ],
        )

        buckets = await get_buckets(session)
        for bucket in buckets:
            await session.refresh(bucket)
        assert sorted(
            (
                bucket.bucket_start,
                bucket.external_customer_id,
                bucket.generation,
                bucket.count,
                bucket.sum,
            )
            for bucket in buckets
        ) == [
            (older_start, "external", 1, 1, Decimal(1)),
            (older_start, "external", 2, 1, Decimal(3)),
            (previous_start, "external", 1, 2, Decimal(6)),
            (previous_start, "other", 1, 1, Decimal(5)),
        ]

    async def test_skips_organizations_without_syncable_reducers(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        await create_reducer(save_fixture, organization=organization, meters=[meter])

        bucket_count = await reducer_service.rollup(
            session, redis, organization.id, [build_event(organization)]
        )

        assert bucket_count == 0
        assert await get_buckets(session) == []

    @pytest.mark.parametrize(
        ("aggregation", "read", "expected"),
        [
            (CountAggregation(), lambda redis, key: redis.get(key), b"6"),
            (
                PropertyAggregation(func=AggregationFunction.sum, property="tokens"),
                lambda redis, key: redis.get(key),
                b"18",
            ),
            (
                PropertyAggregation(func=AggregationFunction.avg, property="tokens"),
                lambda redis, key: redis.hmget(key, ["count", "sum"]),
                [b"6", b"18"],
            ),
            (
                PropertyAggregation(func=AggregationFunction.min, property="tokens"),
                lambda redis, key: redis.zscore(key, "min"),
                1.5,
            ),
            (
                PropertyAggregation(func=AggregationFunction.max, property="tokens"),
                lambda redis, key: redis.zscore(key, "max"),
                5.0,
            ),
        ],
        ids=["count", "sum", "avg", "min", "max"],
    )
    async def test_accumulates_across_calls(
        self,
        aggregation: Aggregation,
        read: Callable[[Redis, str], Awaitable[Any]],
        expected: Any,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, aggregation=aggregation
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )

        for batch in ((1.5, 2, 3), (5, 4.5, 2)):
            events = [
                build_event(organization, metadata={"tokens": tokens})
                for tokens in batch
            ]
            await reducer_service.rollup(session, redis, organization.id, events)

        key = get_reducer_bucket_key(reducer.id, BUCKET_START, None, "external")
        assert await read(redis, key) == expected

    async def test_unique_rollup_active_and_closed_buckets(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        closed_start = BUCKET_START - 2 * REDUCER_BUCKET_SIZE
        closed_ts = closed_start + timedelta(minutes=1)

        await reducer_service.rollup(
            session,
            redis,
            organization.id,
            [
                build_event(organization, metadata={"user_id": "a"}),
                build_event(organization, metadata={"user_id": "a"}),
                build_event(organization, metadata={"user_id": "b"}),
                build_event(organization, metadata={}),
                build_event(
                    organization, timestamp=closed_ts, metadata={"user_id": "c"}
                ),
                build_event(
                    organization, timestamp=closed_ts, metadata={"user_id": "c"}
                ),
            ],
        )

        [hot_summary] = await get_bucket_totals(
            redis,
            reducer.id,
            AggregationFunction.unique,
            [BUCKET_START],
            [(None, "external")],
        )
        assert hot_summary.unique_hashes == frozenset(
            {hash_unique_value("a"), hash_unique_value("b")}
        )

        buckets = await ReducerBucketRepository.from_session(
            session
        ).get_all_starting_within(
            reducer,
            closed_start,
            closed_start + REDUCER_BUCKET_SIZE,
            None,
            "external",
        )
        assert len(buckets) == 1
        assert buckets[0].count == 2
        assert buckets[0].hashes == [hash_unique_value("c")]

        await reducer_service.rollup(
            session,
            redis,
            organization.id,
            [
                build_event(
                    organization, timestamp=closed_ts, metadata={"user_id": "d"}
                ),
            ],
        )
        [bucket] = await ReducerBucketRepository.from_session(
            session
        ).get_all_starting_within(
            reducer,
            closed_start,
            closed_start + REDUCER_BUCKET_SIZE,
            None,
            "external",
        )
        assert bucket.count == 3
        expected_closed = sorted(
            h for h in (hash_unique_value("c"), hash_unique_value("d")) if h is not None
        )
        assert bucket.hashes == expected_closed

    async def test_unique_python_redis_and_sql_sync_produce_identical_hashes(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        customer: Customer,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="value"),
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        raw_values: list[Any] = [
            "alice",
            "1",
            "true",
            'quote"\\slash\nline',
            "héllo🚀",
            1,
            1.0,
            -1.5,
            0,
            -0.0,
            1e-12,
            1e20,
            12345678901234567890123456789,
            True,
            False,
            None,
            {"nested": 1},
            [1, 2],
        ]
        events = [
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                timestamp=BUCKET_START + timedelta(seconds=i),
                ingested_at=BUCKET_START + timedelta(seconds=i),
                metadata={"value": value},
            )
            for i, value in enumerate(raw_values)
        ]

        await reducer_service.rollup(session, redis, organization.id, events)
        [redis_summary] = await get_bucket_totals(
            redis,
            reducer.id,
            AggregationFunction.unique,
            [BUCKET_START],
            [(customer.id, None)],
        )
        redis_hashes = set(redis_summary.unique_hashes)

        await reducer_service.sync_bucket(
            session, reducer.id, BUCKET_START, customer.id, None
        )
        [bucket] = await ReducerBucketRepository.from_session(
            session
        ).get_all_starting_within(
            reducer, BUCKET_START, NEXT_BUCKET_START, customer.id, None
        )

        expected = {
            h for value in raw_values if (h := hash_unique_value(value)) is not None
        }
        assert len(expected) == 13
        assert redis_hashes == expected
        assert bucket.hashes == sorted(expected)
        assert bucket.count == 15

    async def test_unique_sync_and_split_seal(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        mocker: MockerFixture,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        reducer = await reducer_service.sync_meter(session, meter)
        split_at = BUCKET_START + timedelta(minutes=2)
        before_ts = BUCKET_START + timedelta(minutes=1)
        after_ts = BUCKET_START + timedelta(minutes=3)

        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            timestamp=before_ts,
            ingested_at=before_ts,
            metadata={"user_id": "alice"},
        )
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            timestamp=after_ts,
            ingested_at=after_ts,
            metadata={"user_id": "bob"},
        )

        enqueue_job_mock = mocker.patch("polar.reducer.service.enqueue_job")
        await reducer_service.enqueue_bucket_syncs(
            session, at=BUCKET_START + REDUCER_BUCKET_SIZE
        )
        enqueue_job_mock.assert_called_once_with(
            "reducer_bucket.sync",
            reducer.id,
            BUCKET_START.isoformat(),
            customer.id,
            None,
        )

        outpost_mock = mocker.patch("polar.reducer.buckets.enqueue_outpost_event")
        mocker.patch("polar.reducer.redis_store.UNIQUE_BUCKET_MAX_HOT_HASHES", 2)
        log_warning = mocker.patch("polar.reducer.buckets.log.warning")
        await reducer_service.sync_bucket(
            session, reducer.id, BUCKET_START, customer.id, None
        )
        log_warning.assert_called_once_with(
            "High-cardinality unique reducer bucket",
            organization_id=str(organization.id),
            reducer_id=str(reducer.id),
            unique_hash_count=2,
        )
        outpost_mock.assert_called_once_with(
            organization.id,
            {
                "type": "reducer_bucket",
                "reducer_id": reducer.id,
                "customer_id": customer.id,
                "external_customer_id": None,
            },
        )

        repository = ReducerBucketRepository.from_session(session)
        [bucket] = await repository.get_all_starting_within(
            reducer, BUCKET_START, NEXT_BUCKET_START, customer.id, None
        )
        assert bucket.count == 2
        expected_synced = sorted(
            h
            for h in (hash_unique_value("alice"), hash_unique_value("bob"))
            if h is not None
        )
        assert bucket.hashes == expected_synced

        await reducer_service.seal(
            session, customer, meter.id, at=split_at, boundaries=()
        )
        split_buckets = sorted(
            await repository.get_all_starting_within(
                reducer, BUCKET_START, NEXT_BUCKET_START, customer.id, None
            ),
            key=lambda b: b.bucket_start,
        )
        assert [(b.bucket_start, b.bucket_end) for b in split_buckets] == [
            (BUCKET_START, split_at),
            (split_at, NEXT_BUCKET_START),
        ]
        assert split_buckets[0].sealed_at is not None
        assert split_buckets[0].hashes == [hash_unique_value("alice")]
        assert split_buckets[1].sealed_at is None
        assert split_buckets[1].hashes == [hash_unique_value("bob")]

    async def test_sets_ttl_once(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        key = get_reducer_bucket_key(reducer.id, BUCKET_START, None, "external")

        await reducer_service.rollup(
            session, redis, organization.id, [build_event(organization)]
        )
        await redis.expire(key, 10)
        await reducer_service.rollup(
            session, redis, organization.id, [build_event(organization)]
        )

        assert 0 < await redis.ttl(key) <= 10


BILLED_AT = datetime(2026, 10, 7, 12, 16, tzinfo=UTC)
CLOSED = datetime(2026, 10, 7, 12, 6, tzinfo=UTC)


@pytest.fixture
async def sum_reducer(save_fixture: SaveFixture, organization: Organization) -> Reducer:
    meter = await create_meter(
        save_fixture,
        id=uuid.uuid4(),
        organization=organization,
        aggregation=PropertyAggregation(
            func=AggregationFunction.sum, property="tokens"
        ),
    )
    return await create_reducer(save_fixture, organization=organization, meters=[meter])


async def create_tokens_event(
    save_fixture: SaveFixture,
    organization: Organization,
    tokens: int,
    *,
    timestamp: datetime = CLOSED,
    ingested_at: datetime | None = None,
) -> Event:
    return await create_event(
        save_fixture,
        organization=organization,
        timestamp=timestamp,
        ingested_at=ingested_at,
        external_customer_id="external",
        metadata={"tokens": tokens},
    )


async def get_buckets(session: AsyncSession) -> list[ReducerBucket]:
    repository = ReducerBucketRepository.from_session(session)
    return list(
        await repository.get_all(
            repository.get_base_statement().order_by(
                ReducerBucket.bucket_start, ReducerBucket.generation
            )
        )
    )


@pytest.mark.anyio
class TestSyncBucket:
    async def test_skips_inactive_reducers(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        meter.archived_at = BILLED_AT
        await save_fixture(meter)
        await create_tokens_event(save_fixture, organization, 3)

        await reducer_service.sync_bucket(
            session, reducer.id, BUCKET_START, None, "external"
        )

        assert await get_buckets(session) == []

    async def test_writes_buckets(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        sum_reducer: Reducer,
        redis: Redis,
        organization: Organization,
    ) -> None:
        for tokens in (3, 4):
            await create_tokens_event(save_fixture, organization, tokens)
        await create_event(
            save_fixture,
            organization=organization,
            source=EventSource.system,
            timestamp=CLOSED,
            external_customer_id="external",
            metadata={"tokens": 5},
        )
        await create_event(
            save_fixture,
            organization=organization,
            timestamp=CLOSED,
            external_customer_id="other",
            metadata={"tokens": 6},
        )

        enqueue_outpost_event = mocker.patch(
            "polar.reducer.buckets.enqueue_outpost_event"
        )

        await reducer_service.sync_bucket(
            session, sum_reducer.id, BUCKET_START, None, "external"
        )

        enqueue_outpost_event.assert_called_once_with(
            organization.id,
            {
                "type": "reducer_bucket",
                "reducer_id": sum_reducer.id,
                "customer_id": None,
                "external_customer_id": "external",
            },
        )
        [bucket] = await get_buckets(session)
        assert bucket.reducer_id == sum_reducer.id
        assert bucket.bucket_start == BUCKET_START
        assert bucket.bucket_end == BUCKET_START + REDUCER_BUCKET_SIZE
        assert bucket.external_customer_id == "external"
        assert (bucket.count, bucket.sum, bucket.min, bucket.max) == (
            2,
            Decimal(7),
            Decimal(3),
            Decimal(4),
        )
        assert bucket.generation == 1
        assert bucket.sealed_at is None
        assert bucket.synced_at is not None

    async def test_logs_a_change_only_when_the_sync_changes_the_bucket(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        sum_reducer: Reducer,
        organization: Organization,
    ) -> None:
        enqueue_outpost_event = mocker.patch(
            "polar.reducer.buckets.enqueue_outpost_event"
        )
        await create_tokens_event(save_fixture, organization, 3)

        # Each window is synced twice: the second sync mostly finds nothing new.
        for _ in range(2):
            await reducer_service.sync_bucket(
                session, sum_reducer.id, BUCKET_START, None, "external"
            )
        assert enqueue_outpost_event.call_count == 1

        await create_tokens_event(save_fixture, organization, 4)
        await reducer_service.sync_bucket(
            session, sum_reducer.id, BUCKET_START, None, "external"
        )
        assert enqueue_outpost_event.call_count == 2

    async def test_counts_events_waiting_in_staged_events(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        sum_reducer: Reducer,
        organization: Organization,
    ) -> None:
        mocker.patch("polar.reducer.service.enqueue_outpost_event")
        await create_tokens_event(save_fixture, organization, 3)
        for external_customer_id, tokens in (("external", 4), ("other", 5)):
            await save_fixture(
                StagedEvent(
                    name=METER_TEST_EVENT,
                    source=EventSource.user,
                    timestamp=CLOSED,
                    organization_id=organization.id,
                    external_customer_id=external_customer_id,
                    user_metadata={"tokens": tokens},
                )
            )

        await reducer_service.sync_bucket(
            session, sum_reducer.id, BUCKET_START, None, "external"
        )

        [bucket] = await get_buckets(session)
        assert (bucket.count, bucket.sum, bucket.min, bucket.max) == (
            2,
            Decimal(7),
            Decimal(3),
            Decimal(4),
        )

    async def test_marks_closed_bucket_contributions_synced(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        sum_reducer: Reducer,
        organization: Organization,
    ) -> None:
        await create_tokens_event(save_fixture, organization, 3)
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=sum_reducer,
                external_customer_id="external",
                bucket_start=BUCKET_START,
                bucket_end=BUCKET_START + REDUCER_BUCKET_SIZE,
                count=1,
                sum=Decimal(3),
            )
        )

        await reducer_service.sync_bucket(
            session, sum_reducer.id, BUCKET_START, None, "external"
        )

        [bucket] = await get_buckets(session)
        assert bucket.synced_at is not None

    async def test_updates_unbilled_buckets_in_place(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        sum_reducer: Reducer,
        redis: Redis,
        organization: Organization,
    ) -> None:
        for tokens in (3, 4, 5):
            await create_tokens_event(save_fixture, organization, tokens)
            await reducer_service.sync_bucket(
                session, sum_reducer.id, BUCKET_START, None, "external"
            )
        mocker.patch("polar.reducer.buckets.utc_now", return_value=BILLED_AT)

        # Unchanged, but synced again.
        await reducer_service.sync_bucket(
            session, sum_reducer.id, BUCKET_START, None, "external"
        )

        [bucket] = await get_buckets(session)
        assert (bucket.generation, bucket.count, bucket.sum) == (1, 3, Decimal(12))
        assert bucket.synced_at == BILLED_AT
        assert bucket.sealed_at is None

    async def test_events_after_billing_go_to_next_generation(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        sum_reducer: Reducer,
        redis: Redis,
        organization: Organization,
    ) -> None:
        await create_tokens_event(save_fixture, organization, 3, ingested_at=CLOSED)
        await reducer_service.sync_bucket(
            session, sum_reducer.id, BUCKET_START, None, "external"
        )
        [billed] = await get_buckets(session)
        billed.sealed_at = BILLED_AT
        await save_fixture(billed)

        for tokens in (4, 5):
            await create_tokens_event(
                save_fixture,
                organization,
                tokens,
                ingested_at=BILLED_AT + timedelta(minutes=1),
            )
            await reducer_service.sync_bucket(
                session, sum_reducer.id, BUCKET_START, None, "external"
            )

        first, second = await get_buckets(session)
        assert (first.generation, first.count, first.sum) == (1, 1, Decimal(3))
        assert first.sealed_at == BILLED_AT
        assert (second.generation, second.count, second.sum) == (2, 2, Decimal(9))
        assert (second.min, second.max) == (Decimal(4), Decimal(5))
        assert second.sealed_at is None


CUTOFF = datetime(2026, 10, 7, 12, 7, tzinfo=UTC)
START = datetime(2026, 10, 7, 10, tzinfo=UTC)
INGESTED_AT = BILLED_AT - timedelta(minutes=1)


@pytest.fixture
async def max_reducer(save_fixture: SaveFixture, organization: Organization) -> Reducer:
    meter = await create_meter(
        save_fixture,
        id=uuid.uuid4(),
        organization=organization,
        aggregation=PropertyAggregation(
            func=AggregationFunction.max, property="tokens"
        ),
    )
    return await create_reducer(save_fixture, organization=organization, meters=[meter])


@pytest.fixture
async def external_customer(
    save_fixture: SaveFixture, organization: Organization
) -> Customer:
    return await create_customer(
        save_fixture, organization=organization, external_id="external"
    )


async def get_intervals(
    session: AsyncSession,
) -> list[tuple[datetime, datetime, int, int, Decimal | None, bool]]:
    return [
        (
            bucket.bucket_start,
            bucket.bucket_end,
            bucket.generation,
            bucket.count,
            bucket.max,
            bucket.sealed_at is not None,
        )
        for bucket in await get_buckets(session)
        if (bucket.customer_id, bucket.external_customer_id) == (None, "external")
    ]


@pytest.mark.anyio
class TestEnqueueBucketSyncs:
    async def test_enqueues_the_two_latest_closed_windows(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        sum_reducer: Reducer,
        organization: Organization,
    ) -> None:
        enqueue_job = mocker.patch("polar.reducer.service.enqueue_job")
        previous_start = BUCKET_START - REDUCER_BUCKET_SIZE
        older_start = previous_start - REDUCER_BUCKET_SIZE
        for timestamp in (older_start, previous_start, CLOSED, NEXT_BUCKET_START):
            await create_tokens_event(
                save_fixture, organization, 1, timestamp=timestamp
            )

        await reducer_service.enqueue_bucket_syncs(
            session, at=NEXT_BUCKET_START + timedelta(minutes=1)
        )

        assert [call.args for call in enqueue_job.call_args_list] == [
            (
                "reducer_bucket.sync",
                sum_reducer.id,
                start.isoformat(),
                None,
                "external",
            )
            for start in (previous_start, BUCKET_START)
        ]

    async def test_skips_organizations_without_events(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        sum_reducer: Reducer,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        mocker.patch("polar.reducer.service.enqueue_job")
        idle_meter = await create_meter(
            save_fixture, id=uuid.uuid4(), organization=organization_second
        )
        await create_reducer(
            save_fixture, organization=organization_second, meters=[idle_meter]
        )
        await create_tokens_event(save_fixture, organization, 1)
        get_identities_with_events = mocker.spy(
            ReducerBucketRepository, "get_identities_with_events"
        )

        await reducer_service.enqueue_bucket_syncs(
            session, at=NEXT_BUCKET_START + timedelta(minutes=1)
        )

        # Only the window with events of the organization with events is scanned
        assert [
            (call.args[1].id, call.args[2])
            for call in get_identities_with_events.call_args_list
        ] == [(sum_reducer.id, BUCKET_START)]


@pytest.mark.anyio
class TestSealBuckets:
    @pytest.fixture(autouse=True)
    def now(self, mocker: MockerFixture) -> None:
        mocker.patch("polar.reducer.buckets.utc_now", return_value=BILLED_AT)
        mocker.patch("polar.reducer.service.enqueue_job")

    async def test_splits_at_cutoff(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        max_reducer: Reducer,
        external_customer: Customer,
        organization: Organization,
    ) -> None:
        for timestamp, tokens in (
            (CLOSED, 5),
            (CLOSED, 2),
            (CUTOFF - timedelta(microseconds=1), 1),
            (CUTOFF, 3),
        ):
            await create_tokens_event(
                save_fixture,
                organization,
                tokens,
                timestamp=timestamp,
                ingested_at=INGESTED_AT,
            )

        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "external"
        )

        await reducer_service._seal_buckets(
            session,
            [max_reducer],
            external_customer,
            until=CUTOFF,
        )

        assert await get_intervals(session) == [
            (BUCKET_START, CUTOFF, 1, 3, Decimal(5), True),
            (CUTOFF, NEXT_BUCKET_START, 1, 1, Decimal(3), False),
        ]
        assert [
            bucket.synced_at
            for bucket in await get_buckets(session)
            if (bucket.customer_id, bucket.external_customer_id) == (None, "external")
        ] == [
            BILLED_AT,
            BILLED_AT,
        ]

    async def test_splits_at_boundaries_before_sealing(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        max_reducer: Reducer,
        external_customer: Customer,
        organization: Organization,
    ) -> None:
        for timestamp, tokens in ((CLOSED, 5), (CUTOFF, 3)):
            await create_tokens_event(
                save_fixture,
                organization,
                tokens,
                timestamp=timestamp,
                ingested_at=INGESTED_AT,
            )
        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "external"
        )

        await reducer_service._seal_buckets(
            session,
            [max_reducer],
            external_customer,
            until=NEXT_BUCKET_START,
            boundaries=(CUTOFF,),
        )

        assert await get_intervals(session) == [
            (BUCKET_START, CUTOFF, 1, 1, Decimal(5), True),
            (CUTOFF, NEXT_BUCKET_START, 1, 1, Decimal(3), True),
        ]

    async def test_does_not_split_credit_reducers_at_boundaries(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        credit = await create_reducer(
            save_fixture,
            organization=organization,
            meters=[meter],
            kind=ReducerKind.credit,
        )

        await reducer_service._seal_buckets(
            session,
            [credit],
            customer,
            until=NEXT_BUCKET_START,
            boundaries=(CUTOFF,),
        )

        assert await get_buckets(session) == []

    async def test_seals_whole_buckets_up_to_a_boundary(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        max_reducer: Reducer,
        external_customer: Customer,
        organization: Organization,
    ) -> None:
        old = datetime(2026, 10, 7, 11, tzinfo=UTC)
        await create_tokens_event(
            save_fixture, organization, 4, timestamp=old, ingested_at=INGESTED_AT
        )
        await reducer_service.sync_bucket(
            session, max_reducer.id, old, None, "external"
        )
        await create_tokens_event(
            save_fixture, organization, 5, ingested_at=INGESTED_AT
        )
        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "external"
        )
        await create_event(
            save_fixture,
            organization=organization,
            timestamp=CLOSED,
            external_customer_id="other",
            metadata={"tokens": 6},
        )
        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "other"
        )

        await reducer_service._seal_buckets(
            session,
            [max_reducer],
            external_customer,
            until=NEXT_BUCKET_START,
        )

        buckets = sorted(
            await get_buckets(session),
            key=lambda bucket: (bucket.external_customer_id, bucket.bucket_start),
        )
        assert [
            (bucket.external_customer_id, bucket.bucket_start, bucket.max)
            for bucket in buckets
        ] == [
            ("external", old, Decimal(4)),
            ("external", BUCKET_START, Decimal(5)),
            ("other", BUCKET_START, Decimal(6)),
        ]
        assert [bucket.sealed_at for bucket in buckets] == [BILLED_AT, BILLED_AT, None]
        assert {bucket.bucket_end - bucket.bucket_start for bucket in buckets} == {
            REDUCER_BUCKET_SIZE
        }

    async def test_persists_empty_remainder(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        max_reducer: Reducer,
        external_customer: Customer,
        organization: Organization,
    ) -> None:
        await create_tokens_event(
            save_fixture, organization, 5, ingested_at=INGESTED_AT
        )

        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "external"
        )

        await reducer_service._seal_buckets(
            session,
            [max_reducer],
            external_customer,
            until=CUTOFF,
        )

        assert await get_intervals(session) == [
            (BUCKET_START, CUTOFF, 1, 1, Decimal(5), True),
            (CUTOFF, NEXT_BUCKET_START, 1, 0, None, False),
        ]

    async def test_persists_boundary_without_usage(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        max_reducer: Reducer,
        external_customer: Customer,
        organization: Organization,
    ) -> None:
        await reducer_service._seal_buckets(
            session, [max_reducer], external_customer, until=CUTOFF
        )
        await create_tokens_event(
            save_fixture,
            organization,
            5,
            timestamp=CLOSED,
            ingested_at=BILLED_AT + timedelta(minutes=1),
        )
        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "external"
        )

        assert await get_intervals(session) == [
            (BUCKET_START, CUTOFF, 1, 0, None, True),
            (BUCKET_START, CUTOFF, 2, 1, Decimal(5), False),
            (CUTOFF, NEXT_BUCKET_START, 1, 0, None, False),
        ]

    async def test_skips_split_of_sealed_bucket(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        max_reducer: Reducer,
        external_customer: Customer,
        organization: Organization,
    ) -> None:
        await create_tokens_event(
            save_fixture, organization, 5, timestamp=CUTOFF, ingested_at=INGESTED_AT
        )
        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "external"
        )
        await reducer_service._seal_buckets(
            session,
            [max_reducer],
            external_customer,
            until=NEXT_BUCKET_START,
        )

        await reducer_service._seal_buckets(
            session, [max_reducer], external_customer, until=CUTOFF
        )

        assert await get_intervals(session) == [
            (BUCKET_START, NEXT_BUCKET_START, 1, 1, Decimal(5), True),
        ]

    async def test_skips_split_of_bucket_with_sealed_generation(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        max_reducer: Reducer,
        external_customer: Customer,
        organization: Organization,
    ) -> None:
        await create_tokens_event(
            save_fixture, organization, 5, timestamp=CUTOFF, ingested_at=INGESTED_AT
        )
        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "external"
        )
        await reducer_service._seal_buckets(
            session,
            [max_reducer],
            external_customer,
            until=NEXT_BUCKET_START,
        )
        await create_tokens_event(
            save_fixture,
            organization,
            7,
            timestamp=CUTOFF,
            ingested_at=BILLED_AT + timedelta(minutes=1),
        )
        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "external"
        )

        await reducer_service._seal_buckets(
            session, [max_reducer], external_customer, until=CUTOFF
        )

        assert await get_intervals(session) == [
            (BUCKET_START, NEXT_BUCKET_START, 1, 1, Decimal(5), True),
            (BUCKET_START, NEXT_BUCKET_START, 2, 1, Decimal(7), False),
        ]

    async def test_splits_repeatedly(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        max_reducer: Reducer,
        external_customer: Customer,
        organization: Organization,
    ) -> None:
        later_cutoff = CUTOFF + timedelta(minutes=1)
        for timestamp, tokens in ((CLOSED, 5), (CUTOFF, 3), (later_cutoff, 4)):
            await create_tokens_event(
                save_fixture,
                organization,
                tokens,
                timestamp=timestamp,
                ingested_at=INGESTED_AT,
            )

        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "external"
        )

        for cutoff in (CUTOFF, later_cutoff):
            await reducer_service._seal_buckets(
                session,
                [max_reducer],
                external_customer,
                until=cutoff,
            )

        assert await get_intervals(session) == [
            (BUCKET_START, CUTOFF, 1, 1, Decimal(5), True),
            (CUTOFF, later_cutoff, 1, 1, Decimal(3), True),
            (later_cutoff, NEXT_BUCKET_START, 1, 1, Decimal(4), False),
        ]

    async def test_routes_later_events_to_split_intervals(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        max_reducer: Reducer,
        external_customer: Customer,
        organization: Organization,
    ) -> None:
        for timestamp, tokens in ((CLOSED, 5), (CUTOFF, 3)):
            await create_tokens_event(
                save_fixture,
                organization,
                tokens,
                timestamp=timestamp,
                ingested_at=INGESTED_AT,
            )
        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "external"
        )

        await reducer_service._seal_buckets(
            session,
            [max_reducer],
            external_customer,
            until=CUTOFF,
        )

        await reducer_service.rollup(
            session,
            redis,
            organization.id,
            [
                build_event(organization, timestamp=CLOSED, metadata={"tokens": 2}),
                build_event(organization, timestamp=CUTOFF, metadata={"tokens": 6}),
            ],
        )
        await create_tokens_event(
            save_fixture,
            organization,
            7,
            timestamp=CUTOFF,
            ingested_at=BILLED_AT + timedelta(minutes=1),
        )
        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "external"
        )

        assert await get_intervals(session) == [
            (BUCKET_START, CUTOFF, 1, 1, Decimal(5), True),
            (BUCKET_START, CUTOFF, 2, 1, Decimal(2), False),
            (CUTOFF, NEXT_BUCKET_START, 1, 2, Decimal(7), False),
        ]

    async def test_recomputes_unsynced_later_generation_before_sealing(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        max_reducer: Reducer,
        external_customer: Customer,
        organization: Organization,
    ) -> None:
        mocker.patch("polar.reducer.buckets.utc_now", return_value=CUTOFF)
        mocker.patch("polar.reducer.service.utc_now", return_value=CUTOFF)
        await create_tokens_event(
            save_fixture,
            organization,
            10,
            timestamp=CLOSED,
            ingested_at=CUTOFF - timedelta(seconds=5),
        )
        await reducer_service._seal_buckets(
            session,
            [max_reducer],
            external_customer,
            until=CUTOFF,
        )

        active_ingested_at = CUTOFF + timedelta(seconds=5)
        mocker.patch("polar.reducer.service.utc_now", return_value=active_ingested_at)
        await create_tokens_event(
            save_fixture,
            organization,
            5,
            timestamp=CLOSED,
            ingested_at=active_ingested_at,
        )
        await reducer_service.rollup(
            session,
            redis,
            organization.id,
            [build_event(organization, timestamp=CLOSED, metadata={"tokens": 5})],
        )

        late_ingested_at = NEXT_BUCKET_START + timedelta(seconds=5)
        mocker.patch("polar.reducer.service.utc_now", return_value=late_ingested_at)
        await create_tokens_event(
            save_fixture,
            organization,
            3,
            timestamp=CLOSED,
            ingested_at=late_ingested_at,
        )
        await reducer_service.rollup(
            session,
            redis,
            organization.id,
            [build_event(organization, timestamp=CLOSED, metadata={"tokens": 3})],
        )

        second_seal_at = NEXT_BUCKET_START + timedelta(seconds=10)
        mocker.patch("polar.reducer.buckets.utc_now", return_value=second_seal_at)
        await reducer_service._seal_buckets(
            session,
            [max_reducer],
            external_customer,
            until=CUTOFF,
        )

        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "external"
        )

        assert await get_intervals(session) == [
            (BUCKET_START, CUTOFF, 1, 1, Decimal(10), True),
            (BUCKET_START, CUTOFF, 2, 2, Decimal(5), True),
            (CUTOFF, NEXT_BUCKET_START, 1, 0, None, False),
        ]

    @pytest.mark.parametrize(
        "offset",
        [timedelta(0), timedelta(seconds=-1)],
        ids=["same_timestamp", "earlier_ingested_at"],
    )
    async def test_closed_slot_ingest_at_or_before_seal_timestamp_survives_sync(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        max_reducer: Reducer,
        external_customer: Customer,
        organization: Organization,
        offset: timedelta,
    ) -> None:
        mocker.patch("polar.reducer.buckets.utc_now", return_value=NEXT_BUCKET_START)
        mocker.patch("polar.reducer.service.utc_now", return_value=NEXT_BUCKET_START)
        await reducer_service._seal_buckets(
            session,
            [max_reducer],
            external_customer,
            until=CUTOFF,
        )

        event_1 = await create_tokens_event(
            save_fixture,
            organization,
            5,
            timestamp=CLOSED,
            ingested_at=NEXT_BUCKET_START + offset,
        )
        await reducer_service.rollup(session, redis, organization.id, [event_1])

        later = NEXT_BUCKET_START + timedelta(seconds=1)
        mocker.patch("polar.reducer.service.utc_now", return_value=later)
        event_2 = await create_tokens_event(
            save_fixture,
            organization,
            3,
            timestamp=CLOSED,
            ingested_at=later,
        )
        await reducer_service.rollup(session, redis, organization.id, [event_2])

        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "external"
        )

        assert await get_intervals(session) == [
            (BUCKET_START, CUTOFF, 1, 0, None, True),
            (BUCKET_START, CUTOFF, 2, 2, Decimal(5), False),
            (CUTOFF, NEXT_BUCKET_START, 1, 0, None, False),
        ]

    async def test_seal_advances_sealed_at_past_later_event_ingested_at(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        max_reducer: Reducer,
        external_customer: Customer,
        organization: Organization,
    ) -> None:
        mocker.patch("polar.reducer.buckets.utc_now", return_value=NEXT_BUCKET_START)
        mocker.patch("polar.reducer.service.utc_now", return_value=NEXT_BUCKET_START)
        await reducer_service._seal_buckets(
            session,
            [max_reducer],
            external_customer,
            until=CUTOFF,
        )

        # Event arrives with ingested_at <= gen 1 sealed_at -> bumped to +1us.
        event = await create_tokens_event(
            save_fixture,
            organization,
            5,
            timestamp=CLOSED,
            ingested_at=NEXT_BUCKET_START,
        )
        await reducer_service.rollup(session, redis, organization.id, [event])

        # Second seal runs at the same wall-clock timestamp (behind event's bumped ingested_at).
        await reducer_service._seal_buckets(
            session,
            [max_reducer],
            external_customer,
            until=CUTOFF,
        )

        # Subsequent sync must not recount the already-sealed event in generation 3.
        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "external"
        )

        assert await get_intervals(session) == [
            (BUCKET_START, CUTOFF, 1, 0, None, True),
            (BUCKET_START, CUTOFF, 2, 1, Decimal(5), True),
            (CUTOFF, NEXT_BUCKET_START, 1, 0, None, False),
        ]


@pytest.fixture
async def order(save_fixture: SaveFixture, external_customer: Customer) -> Order:
    return await create_order(save_fixture, customer=external_customer)


async def bill_buckets(
    session: AsyncSession,
    reducers: Sequence[Reducer],
    customer: Customer,
    *,
    order_id: uuid.UUID,
    since: datetime,
    until: datetime,
) -> dict[uuid.UUID, Decimal]:
    quantities, bucket_ids = await buckets.get_unbilled(
        session, reducers, customer, since=since, until=until
    )
    await reducer_service.mark_as_billed(session, bucket_ids, order_id=order_id)
    return quantities


async def bill(
    session: AsyncSession,
    customer: Customer,
    meter_ids: Sequence[uuid.UUID],
    *,
    order_id: uuid.UUID,
    windows: Sequence[UsageWindow],
    cutoff: datetime,
) -> dict[uuid.UUID, tuple[Decimal, Decimal]]:
    """The usage and credits per meter of an order billing the windows."""
    usage, bucket_ids = await reducer_service.seal_usage(
        session, customer, meter_ids, windows=windows, cutoff=cutoff
    )
    await reducer_service.mark_as_billed(
        session, list(chain.from_iterable(bucket_ids.values())), order_id=order_id
    )
    return {
        meter_id: (
            finalize_quantity(
                merge_summaries([window.summary for window in meter_usage.windows]),
                meter_usage.function,
            ),
            meter_usage.credits,
        )
        for meter_id, meter_usage in usage.items()
    }


@pytest.mark.anyio
class TestBillBuckets:
    @pytest.fixture(autouse=True)
    def now(self, mocker: MockerFixture) -> None:
        mocker.patch("polar.reducer.buckets.utc_now", return_value=BILLED_AT)
        mocker.patch("polar.reducer.service.utc_now", return_value=BILLED_AT)
        mocker.patch("polar.reducer.service.enqueue_job")

    async def test_marks_sealed_buckets_billed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        max_reducer: Reducer,
        external_customer: Customer,
        organization: Organization,
        order: Order,
    ) -> None:
        old = datetime(2026, 10, 7, 11, tzinfo=UTC)
        for timestamp, tokens in ((old, 4), (CLOSED, 5), (NEXT_BUCKET_START, 6)):
            await create_tokens_event(
                save_fixture,
                organization,
                tokens,
                timestamp=timestamp,
                ingested_at=INGESTED_AT,
            )
            await reducer_service.sync_bucket(
                session,
                max_reducer.id,
                get_reducer_bucket_start(timestamp),
                None,
                "external",
            )
        await reducer_service._seal_buckets(
            session, [max_reducer], external_customer, until=NEXT_BUCKET_START
        )

        quantities = await bill_buckets(
            session,
            [max_reducer],
            external_customer,
            order_id=order.id,
            since=START,
            until=NEXT_BUCKET_START,
        )

        assert quantities == {max_reducer.id: Decimal(5)}
        assert [
            (bucket.bucket_start, bucket.billed_at, bucket.order_id)
            for bucket in await get_buckets(session)
        ] == [
            (old, BILLED_AT, order.id),
            (BUCKET_START, BILLED_AT, order.id),
            (NEXT_BUCKET_START, None, None),
        ]

    async def test_leaves_usage_before_since_unbilled(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        max_reducer: Reducer,
        external_customer: Customer,
        organization: Organization,
        order: Order,
    ) -> None:
        for timestamp, tokens in ((CLOSED, 5), (CUTOFF, 3)):
            await create_tokens_event(
                save_fixture,
                organization,
                tokens,
                timestamp=timestamp,
                ingested_at=INGESTED_AT,
            )
        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "external"
        )
        for at in (CUTOFF, NEXT_BUCKET_START):
            await reducer_service._seal_buckets(
                session, [max_reducer], external_customer, until=at
            )

        quantities = await bill_buckets(
            session,
            [max_reducer],
            external_customer,
            order_id=order.id,
            since=CUTOFF,
            until=NEXT_BUCKET_START,
        )

        assert quantities == {max_reducer.id: Decimal(3)}
        assert [
            bucket.order_id
            for bucket in await get_buckets(session)
            if (bucket.customer_id, bucket.external_customer_id) == (None, "external")
        ] == [
            None,
            order.id,
        ]

    async def test_bills_once(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        max_reducer: Reducer,
        external_customer: Customer,
        organization: Organization,
        order: Order,
    ) -> None:
        await create_tokens_event(
            save_fixture, organization, 5, ingested_at=INGESTED_AT
        )
        await reducer_service.sync_bucket(
            session, max_reducer.id, BUCKET_START, None, "external"
        )
        await reducer_service._seal_buckets(
            session, [max_reducer], external_customer, until=NEXT_BUCKET_START
        )

        quantities = [
            await bill_buckets(
                session,
                [max_reducer],
                external_customer,
                order_id=order.id,
                since=START,
                until=NEXT_BUCKET_START,
            )
            for _ in range(2)
        ]

        assert quantities == [
            {max_reducer.id: Decimal(5)},
            {max_reducer.id: Decimal(0)},
        ]

    @pytest.mark.parametrize(
        ("aggregation", "expected"),
        [
            (CountAggregation(), Decimal(2)),
            (
                PropertyAggregation(func=AggregationFunction.sum, property="tokens"),
                Decimal(6),
            ),
            (
                PropertyAggregation(func=AggregationFunction.avg, property="tokens"),
                Decimal(3),
            ),
            (
                PropertyAggregation(func=AggregationFunction.min, property="tokens"),
                Decimal(2),
            ),
            (
                PropertyAggregation(func=AggregationFunction.max, property="tokens"),
                Decimal(4),
            ),
        ],
        ids=["count", "sum", "avg", "min", "max"],
    )
    async def test_returns_billed_quantity(
        self,
        aggregation: Aggregation,
        expected: Decimal,
        save_fixture: SaveFixture,
        session: AsyncSession,
        external_customer: Customer,
        organization: Organization,
        order: Order,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, aggregation=aggregation
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        for timestamp, tokens in (
            (BUCKET_START - timedelta(minutes=4), 2),
            (CLOSED, 4),
        ):
            await create_tokens_event(
                save_fixture,
                organization,
                tokens,
                timestamp=timestamp,
                ingested_at=INGESTED_AT,
            )
        for bucket_start in (BUCKET_START - REDUCER_BUCKET_SIZE, BUCKET_START):
            await reducer_service.sync_bucket(
                session, reducer.id, bucket_start, None, "external"
            )

        await reducer_service._seal_buckets(
            session, [reducer], external_customer, until=NEXT_BUCKET_START
        )

        quantities = await bill_buckets(
            session,
            [reducer],
            external_customer,
            order_id=order.id,
            since=START,
            until=NEXT_BUCKET_START,
        )

        assert quantities == {reducer.id: expected}
        assert len(await get_buckets(session)) == 2

    async def test_notifies_outpost_of_sealed_reducers(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        external_customer: Customer,
        meter: Meter,
    ) -> None:
        enqueue_outpost_event = mocker.patch(
            "polar.reducer.buckets.enqueue_outpost_event"
        )
        usage = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        credit = await create_reducer(
            save_fixture,
            organization=organization,
            meters=[meter],
            kind=ReducerKind.credit,
        )
        empty = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        for reducer in (usage, credit):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    customer_id=external_customer.id,
                    bucket_start=BUCKET_START,
                    bucket_end=NEXT_BUCKET_START,
                    count=1,
                    sum=Decimal(1),
                )
            )

        await reducer_service._seal_buckets(
            session, [usage, credit, empty], external_customer, until=NEXT_BUCKET_START
        )

        expected = {
            *(
                (usage.id, customer_id, external_customer_id)
                for customer_id, external_customer_id in get_customer_identities(
                    external_customer
                )
            ),
            (credit.id, external_customer.id, None),
        }
        assert enqueue_outpost_event.call_count == len(expected)
        assert {
            (event["reducer_id"], event["customer_id"], event["external_customer_id"])
            for (_, event), _ in enqueue_outpost_event.call_args_list
        } == expected


@pytest.mark.anyio
class TestEnqueueSeal:
    @pytest.mark.parametrize(
        ("now", "delay"),
        [
            (CUTOFF + timedelta(minutes=5), 6 * 60 * 1000),
            (CUTOFF + timedelta(minutes=20), 0),
        ],
    )
    def test_waits_for_the_buckets(
        self,
        now: datetime,
        delay: int,
        mocker: MockerFixture,
        customer: Customer,
        meter: Meter,
    ) -> None:
        mocker.patch("polar.reducer.service.utc_now", return_value=now)
        enqueue_job = mocker.patch("polar.reducer.service.enqueue_job")

        reducer_service.enqueue_seal(customer.id, meter.id, at=CUTOFF)

        enqueue_job.assert_called_once_with(
            "reducer.seal", customer.id, meter.id, CUTOFF.isoformat(), delay=delay
        )


@pytest.mark.anyio
class TestSeal:
    async def test_seals_the_meters_usage_and_credit_reducers(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        usage = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        credit = await create_reducer(
            save_fixture,
            organization=organization,
            meters=[meter],
            kind=ReducerKind.credit,
        )
        seal = mocker.patch.object(reducer_service, "_seal_buckets")

        await reducer_service.seal(
            session, customer, meter.id, at=CUTOFF, boundaries=(START,)
        )

        seal.assert_called_once_with(
            session, [usage, credit], customer, until=CUTOFF, boundaries=(START,)
        )

    async def test_logs_failures_without_raising(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await create_reducer(save_fixture, organization=organization, meters=[meter])
        mocker.patch.object(reducer_service, "_seal_buckets", side_effect=RuntimeError)

        await reducer_service.seal(
            session, customer, meter.id, at=CUTOFF, boundaries=()
        )

        assert await session.get(Meter, meter.id) is not None


RESET = datetime(2026, 10, 7, 11, tzinfo=UTC)


async def create_reset_event(
    save_fixture: SaveFixture, customer: Customer, meter: Meter, timestamp: datetime
) -> None:
    await create_event(
        save_fixture,
        organization=customer.organization,
        customer=customer,
        source=EventSource.system,
        name=SystemEvent.meter_reset,
        timestamp=timestamp,
        metadata={"meter_id": str(meter.id)},
    )


async def add_credit(
    save_fixture: SaveFixture,
    session: AsyncSession,
    customer: Customer,
    meter: Meter,
    units: int,
    timestamp: datetime,
) -> None:
    event = await create_event(
        save_fixture,
        organization=customer.organization,
        customer=customer,
        source=EventSource.system,
        name=SystemEvent.meter_credited,
        timestamp=timestamp,
        metadata={"meter_id": str(meter.id), "units": units, "rollover": False},
    )
    await credit_reducer_service.add_event(session, event)


@pytest.mark.anyio
class TestBill:
    async def test_seals_the_windows_usage_and_the_credits(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        usage = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        credit = await create_reducer(
            save_fixture,
            organization=organization,
            meters=[meter],
            kind=ReducerKind.credit,
        )
        for timestamp in (RESET, CUTOFF):
            await create_reset_event(save_fixture, customer, meter, timestamp)
        window = usage_window(meter, START, CUTOFF)
        window_usage = WindowUsage(window, UsageSummary(3, Decimal(3), None, None))
        seal_windows = mocker.patch.object(
            reducer_service,
            "_seal_windows",
            return_value=([window_usage], defaultdict(list)),
        )
        seal_buckets = mocker.patch("polar.reducer.credit_service.buckets.seal_buckets")
        get_unbilled = mocker.patch(
            "polar.reducer.credit_service.buckets.get_unbilled",
            return_value=({credit.id: Decimal(2)}, []),
        )

        sealed, _ = await reducer_service.seal_usage(
            session, customer, [meter.id], windows=[window], cutoff=CUTOFF
        )

        assert sealed == {
            meter.id: MeterUsage(
                AggregationFunction.cnt, (window_usage,), credits=Decimal(2)
            )
        }
        seal_windows.assert_called_once_with(
            session, customer, {meter.id: usage}, [window]
        )
        seal_buckets.assert_called_once_with(
            session, [credit], customer, since=RESET, until=CUTOFF
        )
        get_unbilled.assert_called_once_with(
            session, [credit], customer, since=RESET, until=CUTOFF
        )

    async def test_bills_the_credits_since_the_latest_reset(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        await create_reset_event(save_fixture, customer, meter, RESET)
        for timestamp, units in (
            (RESET - timedelta(minutes=30), 10),
            (RESET, 4),
            (CUTOFF, 6),
        ):
            await add_credit(save_fixture, session, customer, meter, units, timestamp)
        order = await create_order(save_fixture, customer=customer)

        quantities = await bill(
            session,
            customer,
            [meter.id],
            order_id=order.id,
            windows=(),
            cutoff=CUTOFF,
        )

        assert quantities == {meter.id: (Decimal(0), Decimal(4))}
        assert [
            (bucket.sum, bucket.order_id)
            for bucket in await get_buckets(session)
            if bucket.count
        ] == [(Decimal(10), None), (Decimal(4), order.id), (Decimal(6), None)]

    async def test_floors_credits_at_zero(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        await add_credit(save_fixture, session, customer, meter, -5, RESET)
        order = await create_order(save_fixture, customer=customer)

        quantities = await bill(
            session,
            customer,
            [meter.id],
            order_id=order.id,
            windows=(),
            cutoff=CUTOFF,
        )

        assert quantities == {meter.id: (Decimal(0), Decimal(0))}

    async def test_bills_the_usage_in_the_windows(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        external_customer: Customer,
        organization: Organization,
        order: Order,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=PropertyAggregation(
                func=AggregationFunction.max, property="tokens"
            ),
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        for timestamp, tokens in ((CLOSED, 5), (CUTOFF, 3)):
            await create_tokens_event(
                save_fixture,
                organization,
                tokens,
                timestamp=timestamp,
                ingested_at=INGESTED_AT,
            )
        await reducer_service.sync_bucket(
            session, reducer.id, BUCKET_START, None, "external"
        )

        quantities = await bill(
            session,
            external_customer,
            [meter.id],
            order_id=order.id,
            windows=[usage_window(meter, CUTOFF, NEXT_BUCKET_START)],
            cutoff=NEXT_BUCKET_START,
        )

        assert quantities == {meter.id: (Decimal(3), Decimal(0))}
        assert [
            (bucket.bucket_start, bucket.bucket_end, bucket.order_id)
            for bucket in await get_buckets(session)
            if (bucket.customer_id, bucket.external_customer_id) == (None, "external")
        ] == [
            (BUCKET_START, CUTOFF, None),
            (CUTOFF, NEXT_BUCKET_START, order.id),
        ]

    async def test_marks_as_billed_only_the_buckets_seal_usage_returned(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        external_customer: Customer,
        organization: Organization,
        order: Order,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        await create_tokens_event(
            save_fixture, organization, 3, timestamp=CUTOFF, ingested_at=INGESTED_AT
        )
        await reducer_service.sync_bucket(
            session, reducer.id, BUCKET_START, None, "external"
        )
        windows = [usage_window(meter, CUTOFF, NEXT_BUCKET_START)]

        sealed, bucket_ids = await reducer_service.seal_usage(
            session,
            external_customer,
            [meter.id],
            windows=windows,
            cutoff=NEXT_BUCKET_START,
        )

        assert [usage.summary.count for usage in sealed[meter.id].windows] == [1]
        assert all(bucket.billed_at is None for bucket in await get_buckets(session))

        await reducer_service.rollup(
            session,
            redis,
            organization.id,
            [build_event(organization, timestamp=CUTOFF, metadata={"tokens": 5})],
        )
        await reducer_service.seal_usage(
            session,
            external_customer,
            [meter.id],
            windows=windows,
            cutoff=NEXT_BUCKET_START,
        )
        billed = await reducer_service.mark_as_billed(
            session, bucket_ids[meter.id], order_id=order.id
        )

        assert billed == len(bucket_ids[meter.id])
        assert [
            (bucket.generation, bucket.count, bucket.order_id)
            for bucket in await get_buckets(session)
            if bucket.bucket_start == CUTOFF
            and (bucket.customer_id, bucket.external_customer_id) == (None, "external")
        ] == [(1, 1, order.id), (2, 1, None)]

    async def test_usage_synced_after_seal_usage_is_left_to_the_next_order(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        external_customer: Customer,
        organization: Organization,
        order: Order,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        await create_tokens_event(
            save_fixture, organization, 3, timestamp=CUTOFF, ingested_at=INGESTED_AT
        )
        await reducer_service.sync_bucket(
            session, reducer.id, BUCKET_START, None, "external"
        )
        windows = [usage_window(meter, CUTOFF, NEXT_BUCKET_START)]
        _, bucket_ids = await reducer_service.seal_usage(
            session,
            external_customer,
            [meter.id],
            windows=windows,
            cutoff=NEXT_BUCKET_START,
        )

        await create_tokens_event(
            save_fixture, organization, 4, timestamp=CUTOFF, ingested_at=utc_now()
        )
        await reducer_service.sync_bucket(
            session, reducer.id, BUCKET_START, None, "external"
        )
        await reducer_service.seal_usage(
            session,
            external_customer,
            [meter.id],
            windows=windows,
            cutoff=NEXT_BUCKET_START,
        )
        await reducer_service.mark_as_billed(
            session, bucket_ids[meter.id], order_id=order.id
        )

        assert [
            (bucket.generation, bucket.count, bucket.order_id)
            for bucket in await get_buckets(session)
            if bucket.bucket_start == CUTOFF
            and (bucket.customer_id, bucket.external_customer_id) == (None, "external")
        ] == [(1, 1, order.id), (2, 1, None)]

    @pytest.mark.parametrize(
        ("aggregation", "expected"),
        [
            (PropertyAggregation(func=AggregationFunction.sum, property="tokens"), 23),
            (PropertyAggregation(func=AggregationFunction.max, property="tokens"), 20),
        ],
    )
    async def test_bills_usage_not_synced_yet(
        self,
        aggregation: PropertyAggregation,
        expected: int,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        external_customer: Customer,
        organization: Organization,
        order: Order,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, aggregation=aggregation
        )
        await create_reducer(save_fixture, organization=organization, meters=[meter])
        previous_start = BUCKET_START - REDUCER_BUCKET_SIZE
        for tokens in (20, 3):
            await create_tokens_event(
                save_fixture, organization, tokens, timestamp=previous_start
            )
        await reducer_service.rollup(
            session,
            redis,
            organization.id,
            [
                build_event(
                    organization, timestamp=previous_start, metadata={"tokens": 3}
                )
            ],
        )

        quantities = await bill(
            session,
            external_customer,
            [meter.id],
            order_id=order.id,
            windows=[usage_window(meter, START, BUCKET_START)],
            cutoff=BUCKET_START,
        )

        assert quantities == {meter.id: (Decimal(expected), Decimal(0))}


SUM_TOKENS = PropertyAggregation(func=AggregationFunction.sum, property="tokens")


async def rollup_tokens(
    save_fixture: SaveFixture,
    session: AsyncSession,
    redis: Redis,
    organization: Organization,
    aggregation: Aggregation,
) -> Meter:
    """Rolls up 2, 3 and 4 tokens into the buckets T-2, T-1 and T."""
    meter = await create_meter(
        save_fixture, organization=organization, aggregation=aggregation
    )
    await create_reducer(save_fixture, organization=organization, meters=[meter])
    events = [
        build_event(organization, timestamp=timestamp, metadata={"tokens": tokens})
        for timestamp, tokens in (
            (BUCKET_START - 2 * REDUCER_BUCKET_SIZE, 2),
            (BUCKET_START - REDUCER_BUCKET_SIZE, 3),
            (BUCKET_START, 4),
        )
    ]
    await reducer_service.rollup(session, redis, organization.id, events)
    return meter


@pytest.fixture
async def tokens_meter(save_fixture: SaveFixture, organization: Organization) -> Meter:
    meter = await create_meter(
        save_fixture,
        organization=organization,
        aggregation=PropertyAggregation(
            func=AggregationFunction.max, property="tokens"
        ),
    )
    await create_reducer(save_fixture, organization=organization, meters=[meter])
    return meter


def usage_window(meter: Meter, start: datetime, end: datetime) -> UsageWindow:
    return UsageWindow(uuid.uuid4(), uuid.uuid4(), meter.id, start, end)


@pytest.fixture
async def tokens_events(
    mocker: MockerFixture,
    save_fixture: SaveFixture,
    organization: Organization,
) -> None:
    mocker.patch("polar.reducer.buckets.utc_now", return_value=BILLED_AT)
    for timestamp, tokens in ((CLOSED, 5), (CUTOFF, 3)):
        await create_tokens_event(
            save_fixture,
            organization,
            tokens,
            timestamp=timestamp,
            ingested_at=INGESTED_AT,
        )


@pytest.mark.anyio
@pytest.mark.usefixtures("tokens_events")
class TestBillUsageWindows:
    async def test_records_a_span_per_window(
        self,
        capfire: CaptureLogfire,
        session: AsyncSession,
        external_customer: Customer,
        tokens_meter: Meter,
        order: Order,
    ) -> None:
        await bill(
            session,
            external_customer,
            [tokens_meter.id],
            order_id=order.id,
            windows=[usage_window(tokens_meter, BUCKET_START, CUTOFF)],
            cutoff=CUTOFF,
        )

        [span] = [
            span
            for span in capfire.exporter.exported_spans
            if span.name == "Bill reducer buckets"
            and span.attributes is not None
            and span.attributes.get("logfire.span_type") == "span"
        ]
        assert span.attributes is not None
        assert span.attributes["meter_id"] == str(tokens_meter.id)
        assert span.attributes["quantity"] == "5"

    async def test_billed_usage_is_not_billed_again(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        external_customer: Customer,
        tokens_meter: Meter,
        order: Order,
    ) -> None:
        window = usage_window(tokens_meter, BUCKET_START, CUTOFF)
        second_order = await create_order(save_fixture, customer=external_customer)

        quantities = [
            await bill(
                session,
                external_customer,
                [tokens_meter.id],
                order_id=order_id,
                windows=[window],
                cutoff=CUTOFF,
            )
            for order_id in (order.id, second_order.id)
        ]

        assert quantities == [
            {tokens_meter.id: (Decimal(5), Decimal(0))},
            {tokens_meter.id: (Decimal(0), Decimal(0))},
        ]

    async def test_skips_meters_without_a_billable_usage_reducer(
        self,
        session: AsyncSession,
        external_customer: Customer,
        save_fixture: SaveFixture,
        organization: Organization,
        tokens_meter: Meter,
        order: Order,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )

        quantities = await bill(
            session,
            external_customer,
            [tokens_meter.id, meter.id],
            order_id=order.id,
            windows=[
                usage_window(tokens_meter, BUCKET_START, CUTOFF),
                usage_window(meter, BUCKET_START, CUTOFF),
            ],
            cutoff=CUTOFF,
        )

        assert quantities == {tokens_meter.id: (Decimal(5), Decimal(0))}

    async def test_bills_unique_meter_deduplicating_across_buckets_and_identities(
        self,
        session: AsyncSession,
        external_customer: Customer,
        save_fixture: SaveFixture,
        organization: Organization,
        order: Order,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        h_alice = hash_unique_value("alice")
        h_bob = hash_unique_value("bob")
        h_carol = hash_unique_value("carol")
        assert h_alice is not None
        assert h_bob is not None
        assert h_carol is not None

        for customer_id, external_id, bucket_start, hashes in (
            (external_customer.id, None, BUCKET_START, sorted([h_alice, h_bob])),
            (None, external_customer.external_id, BUCKET_START, [h_bob]),
            (external_customer.id, None, NEXT_BUCKET_START, sorted([h_alice, h_carol])),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    customer_id=customer_id,
                    external_customer_id=external_id,
                    bucket_start=bucket_start,
                    bucket_end=bucket_start + REDUCER_BUCKET_SIZE,
                    count=len(hashes),
                    sum=Decimal(0),
                    hashes=hashes,
                )
            )

        window_end = NEXT_BUCKET_START + REDUCER_BUCKET_SIZE
        usage, bucket_ids = await reducer_service.seal_usage(
            session,
            external_customer,
            [meter.id],
            windows=[usage_window(meter, BUCKET_START, window_end)],
            cutoff=window_end,
        )
        assert len(bucket_ids[meter.id]) == 3
        assert finalize_quantity(
            merge_summaries([w.summary for w in usage[meter.id].windows]),
            AggregationFunction.unique,
        ) == Decimal(3)

        marked = await reducer_service.mark_as_billed(
            session, bucket_ids[meter.id], order_id=order.id
        )
        assert marked == 3

        second_quantities = await bill(
            session,
            external_customer,
            [meter.id],
            order_id=order.id,
            windows=[usage_window(meter, BUCKET_START, window_end)],
            cutoff=window_end,
        )
        assert second_quantities == {meter.id: (Decimal(0), Decimal(0))}

    async def test_bills_unique_meter_splits_at_mid_slot_cutoff(
        self,
        session: AsyncSession,
        external_customer: Customer,
        save_fixture: SaveFixture,
        organization: Organization,
        order: Order,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        for timestamp, user_id in (
            (CLOSED, "alice"),
            (CLOSED, "bob"),
            (CLOSED, "alice"),
            (CUTOFF, "bob"),
            (CUTOFF, "carol"),
        ):
            await create_event(
                save_fixture,
                organization=organization,
                timestamp=timestamp,
                ingested_at=INGESTED_AT,
                external_customer_id="external",
                metadata={"user_id": user_id},
            )

        quantities = await bill(
            session,
            external_customer,
            [meter.id],
            order_id=order.id,
            windows=[usage_window(meter, BUCKET_START, CUTOFF)],
            cutoff=CUTOFF,
        )
        assert quantities == {meter.id: (Decimal(2), Decimal(0))}

        buckets = [
            b
            for b in await get_buckets(session)
            if b.reducer_id == reducer.id and b.count > 0
        ]
        assert [
            (b.bucket_start, b.bucket_end, len(b.hashes or ())) for b in buckets
        ] == [
            (BUCKET_START, CUTOFF, 2),
            (CUTOFF, NEXT_BUCKET_START, 2),
        ]

    async def test_get_pending_usage_unique_merges_cold_and_hot(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        external_customer: Customer,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        now = BUCKET_START + 2 * REDUCER_BUCKET_SIZE + timedelta(minutes=1)
        mocker.patch("polar.reducer.service.utc_now", return_value=now)
        previous_slot = BUCKET_START + REDUCER_BUCKET_SIZE
        current_slot = BUCKET_START + 2 * REDUCER_BUCKET_SIZE

        meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        h_alice = hash_unique_value("alice")
        h_bob = hash_unique_value("bob")
        h_carol = hash_unique_value("carol")
        h_dave = hash_unique_value("dave")
        assert h_alice is not None
        assert h_bob is not None
        assert h_carol is not None
        assert h_dave is not None

        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducer,
                customer_id=external_customer.id,
                bucket_start=BUCKET_START,
                bucket_end=NEXT_BUCKET_START,
                count=2,
                sum=Decimal(0),
                hashes=sorted([h_alice, h_bob]),
            )
        )
        await add_to_buckets(
            redis,
            {
                (reducer, previous_slot, None, external_customer.external_id): [
                    (previous_slot, h_bob),
                    (previous_slot, h_carol),
                ]
            },
        )
        await add_to_buckets(
            redis,
            {
                (reducer, current_slot, external_customer.id, None): [
                    (current_slot, h_dave),
                    (current_slot, h_alice),
                ]
            },
            max_unique_hashes=1,
        )

        pending = await reducer_service.get_pending_usage(
            session,
            redis,
            external_customer,
            [meter.id],
            windows=[
                usage_window(meter, BUCKET_START, current_slot + REDUCER_BUCKET_SIZE)
            ],
        )
        assert finalize_quantity(
            merge_summaries([w.summary for w in pending[meter.id].windows]),
            AggregationFunction.unique,
        ) == Decimal(4)

    async def test_boundary_inside_a_sealed_bucket_bills_nothing(
        self,
        session: AsyncSession,
        external_customer: Customer,
        tokens_meter: Meter,
        order: Order,
    ) -> None:
        reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            tokens_meter.id, ReducerKind.usage
        )
        assert reducer is not None
        await reducer_service.sync_bucket(
            session, reducer.id, BUCKET_START, None, "external"
        )
        await reducer_service.seal(
            session,
            external_customer,
            tokens_meter.id,
            at=NEXT_BUCKET_START,
            boundaries=(),
        )

        quantities = await bill(
            session,
            external_customer,
            [tokens_meter.id],
            order_id=order.id,
            windows=[usage_window(tokens_meter, BUCKET_START, CUTOFF)],
            cutoff=CUTOFF,
        )

        assert quantities == {}
        assert not any(bucket.order_id for bucket in await get_buckets(session))


@pytest.mark.anyio
class TestGetCustomerMeterUnits:
    @pytest.fixture(autouse=True)
    def now(self, mocker: MockerFixture) -> None:
        mocker.patch(
            "polar.reducer.service.utc_now",
            return_value=BUCKET_START + timedelta(minutes=1),
        )
        mocker.patch("polar.reducer.service.enqueue_job")

    @pytest.mark.parametrize(
        ("aggregation", "expected"),
        [
            (CountAggregation(), 3),
            (SUM_TOKENS, 9),
            (PropertyAggregation(func=AggregationFunction.avg, property="tokens"), 3),
            (PropertyAggregation(func=AggregationFunction.min, property="tokens"), 2),
            (PropertyAggregation(func=AggregationFunction.max, property="tokens"), 4),
        ],
    )
    async def test_combines_postgres_and_redis(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        aggregation: Aggregation,
        expected: int,
    ) -> None:
        meter = await rollup_tokens(
            save_fixture, session, redis, organization, aggregation
        )
        customer = await create_customer(
            save_fixture, organization=organization, external_id="external"
        )

        [
            (consumed_units, credited_units)
        ] = await reducer_service.get_customer_meter_units(
            session, redis, [(customer, meter.id)]
        )

        assert consumed_units == expected

    async def test_many_customer_meters(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
    ) -> None:
        meter = await rollup_tokens(
            save_fixture, session, redis, organization, SUM_TOKENS
        )
        meter_without_reducer = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=SUM_TOKENS,
        )
        customer = await create_customer(
            save_fixture, organization=organization, external_id="external"
        )
        other_customer = await create_customer(
            save_fixture,
            organization=organization,
            email="other@example.com",
            external_id="other",
        )

        units = await reducer_service.get_customer_meter_units(
            session,
            redis,
            [
                (customer, meter.id),
                (customer, meter_without_reducer.id),
                (other_customer, meter.id),
            ],
        )

        assert [consumed_units for consumed_units, _ in units] == [9, None, 0]

    async def test_mixed_identities_resets_and_credits(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        customer: Customer,
    ) -> None:
        meter = await rollup_tokens(
            save_fixture, session, redis, organization, SUM_TOKENS
        )
        await reducer_service.rollup(
            session,
            redis,
            organization.id,
            [
                build_event(
                    organization,
                    timestamp=BUCKET_START - 2 * REDUCER_BUCKET_SIZE,
                    customer_id=customer.id,
                    external_customer_id=None,
                    metadata={"tokens": 5},
                )
            ],
        )
        external_customer = await create_customer(
            save_fixture,
            organization=organization,
            email="external@example.com",
            external_id="external",
        )
        await create_event(
            save_fixture,
            organization=organization,
            customer=external_customer,
            source=EventSource.system,
            name=SystemEvent.meter_reset,
            timestamp=BUCKET_START - REDUCER_BUCKET_SIZE,
            metadata={"meter_id": str(meter.id)},
        )
        credit_meter = await create_meter(
            save_fixture, id=uuid.uuid4(), organization=organization
        )
        credit = await create_reducer(
            save_fixture,
            organization=organization,
            meters=[credit_meter],
            kind=ReducerKind.credit,
        )
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=credit,
                customer_id=customer.id,
                bucket_start=BUCKET_START,
                bucket_end=NEXT_BUCKET_START,
                count=1,
                sum=Decimal(10),
            )
        )

        units = await reducer_service.get_customer_meter_units(
            session,
            redis,
            [
                (external_customer, meter.id),
                (customer, meter.id),
                (customer, credit_meter.id),
                (external_customer, credit_meter.id),
            ],
        )

        assert units == [(7, None), (5, None), (None, 10), (None, 0)]

    @pytest.mark.parametrize(
        ("since", "expected"),
        [
            (BUCKET_START - 2 * REDUCER_BUCKET_SIZE, 9),
            (BUCKET_START - 2 * REDUCER_BUCKET_SIZE + timedelta(seconds=1), 7),
            (BUCKET_START - REDUCER_BUCKET_SIZE, 7),
            (BUCKET_START, 4),
            (BUCKET_START + timedelta(seconds=1), 0),
        ],
    )
    async def test_since_latest_reset(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        since: datetime,
        expected: int,
    ) -> None:
        meter = await rollup_tokens(
            save_fixture, session, redis, organization, SUM_TOKENS
        )
        customer = await create_customer(
            save_fixture, organization=organization, external_id="external"
        )
        for timestamp in (since - REDUCER_BUCKET_SIZE, since):
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                source=EventSource.system,
                name=SystemEvent.meter_reset,
                timestamp=timestamp,
                metadata={"meter_id": str(meter.id)},
            )

        [
            (consumed_units, credited_units)
        ] = await reducer_service.get_customer_meter_units(
            session, redis, [(customer, meter.id)]
        )

        assert consumed_units == expected

    @pytest.mark.parametrize(
        ("since", "split", "expected"),
        [
            (BUCKET_START + timedelta(seconds=20), None, 5),
            (BUCKET_START - 2 * REDUCER_BUCKET_SIZE + timedelta(seconds=20), None, 12),
            (
                BUCKET_START - 2 * REDUCER_BUCKET_SIZE + timedelta(seconds=20),
                "event_identity",
                12,
            ),
            (
                BUCKET_START - 2 * REDUCER_BUCKET_SIZE + timedelta(seconds=20),
                "other_identity",
                12,
            ),
            (BUCKET_START - timedelta(hours=1) + timedelta(seconds=20), None, 9),
        ],
    )
    async def test_usage_after_reset_within_its_slot(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        since: datetime,
        split: Literal["event_identity", "other_identity"] | None,
        expected: int,
    ) -> None:
        meter = await rollup_tokens(
            save_fixture, session, redis, organization, SUM_TOKENS
        )
        customer = await create_customer(
            save_fixture, organization=organization, external_id="external"
        )
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_reset,
            timestamp=since,
            metadata={"meter_id": str(meter.id)},
        )
        event = await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="external",
            timestamp=since + timedelta(seconds=10),
            ingested_at=since + timedelta(seconds=10),
            metadata={"tokens": 5},
        )
        await reducer_service.rollup(session, redis, organization.id, [event])
        if split is not None:
            reducer = await ReducerRepository.from_session(
                session
            ).get_by_meter_and_kind(meter.id, ReducerKind.usage)
            assert reducer is not None
            event_identity = split == "event_identity"
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    customer_id=None if event_identity else customer.id,
                    external_customer_id="external" if event_identity else None,
                    bucket_start=since,
                    bucket_end=get_reducer_bucket_start(since) + REDUCER_BUCKET_SIZE,
                    count=1 if event_identity else 0,
                    sum=Decimal(5 if event_identity else 0),
                    min=Decimal(5) if event_identity else None,
                    max=Decimal(5) if event_identity else None,
                )
            )

        [
            (consumed_units, credited_units)
        ] = await reducer_service.get_customer_meter_units(
            session, redis, [(customer, meter.id)]
        )

        assert consumed_units == expected

    async def test_other_customer(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
    ) -> None:
        meter = await rollup_tokens(
            save_fixture, session, redis, organization, SUM_TOKENS
        )
        customer = await create_customer(
            save_fixture, organization=organization, external_id="other"
        )

        [
            (consumed_units, credited_units)
        ] = await reducer_service.get_customer_meter_units(
            session, redis, [(customer, meter.id)]
        )

        assert consumed_units == 0

    async def test_unique_aggregation(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
    ) -> None:
        now = BUCKET_START + 2 * REDUCER_BUCKET_SIZE + timedelta(minutes=1)
        mocker.patch("polar.reducer.service.utc_now", return_value=now)
        previous_slot = BUCKET_START + REDUCER_BUCKET_SIZE
        current_slot = BUCKET_START + 2 * REDUCER_BUCKET_SIZE

        customer = await create_customer(
            save_fixture, organization=organization, external_id="external"
        )
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        h_alice = hash_unique_value("alice")
        h_bob = hash_unique_value("bob")
        h_carol = hash_unique_value("carol")
        h_dave = hash_unique_value("dave")
        assert h_alice is not None
        assert h_bob is not None
        assert h_carol is not None
        assert h_dave is not None

        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducer,
                customer_id=customer.id,
                bucket_start=BUCKET_START,
                bucket_end=NEXT_BUCKET_START,
                count=2,
                sum=Decimal(0),
                hashes=sorted([h_alice, h_bob]),
            )
        )
        await add_to_buckets(
            redis,
            {
                (reducer, previous_slot, None, "external"): [
                    (previous_slot, h_bob),
                    (previous_slot, h_carol),
                ]
            },
        )
        await add_to_buckets(
            redis,
            {
                (reducer, current_slot, customer.id, None): [
                    (current_slot, h_dave),
                    (current_slot, h_alice),
                ]
            },
            max_unique_hashes=1,
        )

        [
            (consumed_units, credited_units)
        ] = await reducer_service.get_customer_meter_units(
            session, redis, [(customer, meter.id)]
        )

        assert consumed_units == Decimal(4)
        assert credited_units is None

    async def test_unique_aggregation_with_credits_and_mid_slot_reset(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        customer: Customer,
    ) -> None:
        reset_at = BUCKET_START + timedelta(minutes=2)
        now = BUCKET_START + timedelta(minutes=6)
        mocker.patch("polar.reducer.service.utc_now", return_value=now)

        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        reducer = await reducer_service.sync_meter(session, meter)
        credit = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter.id, ReducerKind.credit
        )
        assert credit is not None
        h_before = hash_unique_value("before_reset")
        assert h_before is not None
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducer,
                customer_id=customer.id,
                bucket_start=BUCKET_START - REDUCER_BUCKET_SIZE,
                bucket_end=BUCKET_START,
                count=1,
                sum=Decimal(0),
                hashes=[h_before],
            )
        )
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=credit,
                customer_id=customer.id,
                bucket_start=NEXT_BUCKET_START,
                bucket_end=NEXT_BUCKET_START + REDUCER_BUCKET_SIZE,
                count=1,
                sum=Decimal(15),
            )
        )
        await create_event(
            save_fixture,
            organization=organization,
            source=EventSource.system,
            name=SystemEvent.meter_reset,
            customer=customer,
            timestamp=reset_at,
            ingested_at=reset_at,
            metadata={"meter_id": str(meter.id)},
        )
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            timestamp=reset_at + timedelta(seconds=30),
            ingested_at=reset_at + timedelta(seconds=30),
            metadata={"user_id": "after_reset_1"},
        )
        h_after_2 = hash_unique_value("after_reset_2")
        assert h_after_2 is not None
        await add_to_buckets(
            redis,
            {
                (reducer, NEXT_BUCKET_START, customer.id, None): [
                    (NEXT_BUCKET_START, h_after_2)
                ]
            },
        )

        [
            (consumed_units, credited_units)
        ] = await reducer_service.get_customer_meter_units(
            session, redis, [(customer, meter.id)]
        )

        assert consumed_units == Decimal(2)
        assert credited_units == Decimal(15)

    async def test_mixed_numeric_and_unique_batch(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        customer: Customer,
    ) -> None:
        now = BUCKET_START + 2 * REDUCER_BUCKET_SIZE + timedelta(minutes=1)
        mocker.patch("polar.reducer.service.utc_now", return_value=now)
        current_slot = BUCKET_START + 2 * REDUCER_BUCKET_SIZE

        sum_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=SUM_TOKENS,
        )
        unique_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        sum_reducer = await create_reducer(
            save_fixture, organization=organization, meters=[sum_meter]
        )
        unique_reducer = await create_reducer(
            save_fixture, organization=organization, meters=[unique_meter]
        )
        h_alice = hash_unique_value("alice")
        h_bob = hash_unique_value("bob")
        assert h_alice is not None
        assert h_bob is not None

        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=sum_reducer,
                customer_id=customer.id,
                bucket_start=BUCKET_START,
                bucket_end=NEXT_BUCKET_START,
                count=2,
                sum=Decimal(7),
                min=Decimal(3),
                max=Decimal(4),
            )
        )
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=unique_reducer,
                customer_id=customer.id,
                bucket_start=BUCKET_START,
                bucket_end=NEXT_BUCKET_START,
                count=1,
                sum=Decimal(0),
                hashes=[h_alice],
            )
        )
        await add_to_buckets(
            redis,
            {
                (unique_reducer, current_slot, customer.id, None): [
                    (current_slot, h_bob)
                ]
            },
        )

        results = await reducer_service.get_customer_meter_units(
            session, redis, [(customer, sum_meter.id), (customer, unique_meter.id)]
        )

        assert results == [(Decimal(7), None), (Decimal(2), None)]

    async def test_many_meters_with_post_reset_usage_in_slot(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
    ) -> None:
        meter_a = await rollup_tokens(
            save_fixture, session, redis, organization, SUM_TOKENS
        )
        meter_b = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=CountAggregation(),
        )
        await reducer_service.sync_meter(session, meter_b)
        customer = await create_customer(
            save_fixture, organization=organization, external_id="external"
        )
        since = BUCKET_START + timedelta(seconds=20)
        for meter in (meter_a, meter_b):
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                source=EventSource.system,
                name=SystemEvent.meter_reset,
                timestamp=since,
                metadata={"meter_id": str(meter.id)},
            )
        event = await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="external",
            timestamp=since + timedelta(seconds=10),
            ingested_at=since + timedelta(seconds=10),
            metadata={"tokens": 5},
        )
        await reducer_service.rollup(session, redis, organization.id, [event])

        units = await reducer_service.get_customer_meter_units(
            session,
            redis,
            [(customer, meter_b.id), (customer, meter_a.id)],
        )

        assert units == [
            (Decimal(1), Decimal(0)),
            (Decimal(5), None),
        ]

    async def test_credits_since_latest_reset(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        customer: Customer,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        credit = await create_reducer(
            save_fixture,
            organization=organization,
            meters=[meter],
            kind=ReducerKind.credit,
        )
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_reset,
            timestamp=BUCKET_START,
            metadata={"meter_id": str(meter.id)},
        )
        for bucket_start, credited, sealed_at in (
            (BUCKET_START - REDUCER_BUCKET_SIZE, 100, CLOSED),
            (BUCKET_START, 7, CLOSED),
            (NEXT_BUCKET_START, 3, None),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=credit,
                    customer_id=customer.id,
                    bucket_start=bucket_start,
                    bucket_end=bucket_start + REDUCER_BUCKET_SIZE,
                    count=1,
                    sum=Decimal(credited),
                    sealed_at=sealed_at,
                )
            )

        [
            (consumed_units, credited_units)
        ] = await reducer_service.get_customer_meter_units(
            session, redis, [(customer, meter.id)]
        )

        assert consumed_units is None
        assert credited_units == 10

    async def test_preserves_negative_credits(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        await add_credit(save_fixture, session, customer, meter, -25, RESET)

        [
            (consumed_units, credited_units)
        ] = await reducer_service.get_customer_meter_units(
            session, redis, [(customer, meter.id)]
        )

        assert consumed_units == Decimal(0)
        assert credited_units == Decimal(-25)

    async def test_reads_usage_without_redis_up_to_cutoff(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        customer: Customer,
    ) -> None:
        sum_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        last_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=LastAggregation(property="tokens"),
        )
        await reducer_service.sync_meter(session, sum_meter)
        await reducer_service.sync_meter(session, last_meter)

        now = utc_now()
        current_slot = get_reducer_bucket_start(now)
        reset_slot = current_slot - 4 * REDUCER_BUCKET_SIZE
        cold_slot = current_slot - 3 * REDUCER_BUCKET_SIZE
        cutoff_slot = current_slot - 2 * REDUCER_BUCKET_SIZE
        reset_at = reset_slot + timedelta(minutes=2)
        cutoff = cutoff_slot + timedelta(minutes=3)

        for meter in (sum_meter, last_meter):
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
            await add_credit(save_fixture, session, customer, meter, 100, cold_slot)

        events = [
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                timestamp=reset_at - timedelta(seconds=10),
                ingested_at=reset_at - timedelta(seconds=10),
                metadata={"tokens": 50},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                timestamp=reset_at + timedelta(seconds=10),
                ingested_at=reset_at + timedelta(seconds=10),
                metadata={"tokens": 2},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                timestamp=cold_slot + timedelta(minutes=1),
                ingested_at=cold_slot + timedelta(minutes=1),
                metadata={"tokens": 5},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                timestamp=cutoff_slot + timedelta(minutes=1),
                ingested_at=cutoff_slot + timedelta(minutes=1),
                metadata={"tokens": 9},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                timestamp=cutoff + timedelta(seconds=10),
                ingested_at=cutoff + timedelta(seconds=10),
                metadata={"tokens": 40},
            ),
        ]
        await reducer_service.rollup(session, redis, organization.id, events)
        # Seal through cutoff_slot so the cutoff slot has a sealed bucket.
        for meter in (sum_meter, last_meter):
            usage_reducer = await ReducerRepository.from_session(
                session
            ).get_by_meter_and_kind(meter.id, ReducerKind.usage)
            assert usage_reducer is not None
            await reducer_service._seal_buckets(
                session,
                [usage_reducer],
                customer,
                until=cutoff_slot + REDUCER_BUCKET_SIZE,
            )

        results = await reducer_service.get_customer_meter_units(
            session,
            None,
            [(customer, sum_meter.id), (customer, last_meter.id)],
            cutoff=cutoff,
        )

        assert results == [(Decimal(16), None), (Decimal(9), None)]


async def get_meter_reducers(session: AsyncSession, meter: Meter) -> list[Reducer]:
    return list(
        await session.scalars(
            select(Reducer)
            .join(MeterReducer)
            .where(MeterReducer.meter_id == meter.id)
            .order_by(Reducer.kind)
        )
    )


def build_credit_event(meter_id: uuid.UUID, units: int) -> Event:
    return Event(
        name=SystemEvent.meter_credited,
        source=EventSource.system,
        user_metadata={"meter_id": str(meter_id), "units": units, "rollover": False},
    )


@pytest.mark.anyio
class TestSyncMeter:
    async def test_tells_outpost_the_configuration_changed(
        self,
        session: AsyncSession,
        redis: Redis,
        set_job_queue_manager_context: JobQueueManager,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        await set_job_queue_manager_context.flush(dramatiq.get_broker(), redis, None)

        [(_, fields)] = (
            await redis.xrange(f"outpost:changes:{meter.organization_id}") or []
        )

        assert fields is not None
        assert json.loads(fields[b"event"]) == {"type": "configuration"}

    async def test_creates_usage_and_credit_reducers(
        self, session: AsyncSession, meter: Meter
    ) -> None:
        reducer = await reducer_service.sync_meter(session, meter)

        credit, usage = await get_meter_reducers(session, meter)
        assert reducer == usage
        assert usage.kind == ReducerKind.usage
        assert usage.filter == meter.filter
        assert usage.aggregation == meter.aggregation
        assert credit.kind == ReducerKind.credit
        assert isinstance(credit.aggregation, PropertyAggregation)
        assert credit.filter.matches(build_credit_event(meter.id, 10))
        assert get_strategy(credit.aggregation).extract(
            credit.aggregation, build_credit_event(meter.id, 10)
        ) == Decimal(10)
        assert not credit.filter.matches(build_credit_event(uuid.uuid4(), 10))
        assert not credit.filter.matches(build_event(meter.organization))

    async def test_updates_only_the_usage_reducer(
        self, session: AsyncSession, meter: Meter
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        credit_before, _ = await get_meter_reducers(session, meter)
        meter.aggregation = PropertyAggregation(
            func=AggregationFunction.sum, property="tokens"
        )

        await reducer_service.sync_meter(session, meter)

        credit, usage = await get_meter_reducers(session, meter)
        assert credit.id == credit_before.id
        assert credit.aggregation == PropertyAggregation(
            func=AggregationFunction.sum, property="units"
        )
        assert usage.aggregation == meter.aggregation


@pytest.mark.anyio
class TestSyncCredits:
    async def test_rebuilds_the_credits_since_the_latest_reset(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        meter_id = str(meter.id)
        for name, metadata, timestamp in (
            (SystemEvent.meter_credited, {"units": 10}, CUTOFF - timedelta(hours=1)),
            (SystemEvent.meter_reset, {}, CUTOFF),
            (SystemEvent.meter_credited, {"units": 4}, CUTOFF),
            (SystemEvent.meter_credited, {"units": 6}, CUTOFF + timedelta(hours=1)),
        ):
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                source=EventSource.system,
                name=name,
                timestamp=timestamp,
                metadata={"meter_id": meter_id, "rollover": False, **metadata},
            )
        credit = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter.id, ReducerKind.credit
        )
        assert credit is not None

        for _ in range(2):
            await credit_reducer_service.sync(session, customer, meter.id)

            totals = await ReducerBucketRepository.from_session(
                session
            ).get_unsealed_totals_by_identity(
                organization.id, {(credit.id, (customer.id, None)): None}
            )
            summary = totals[(credit.id, (customer.id, None))]
            assert (summary.count, summary.total) == (2, Decimal(10))


class TestFinalizeQuantity:
    @pytest.mark.parametrize(
        ("function", "quantity"),
        [
            (AggregationFunction.cnt, Decimal(3)),
            (AggregationFunction.sum, Decimal(18)),
            (AggregationFunction.avg, Decimal(6)),
            (AggregationFunction.min, Decimal(2)),
            (AggregationFunction.max, Decimal(10)),
            (AggregationFunction.unique, Decimal(3)),
            (AggregationFunction.last, Decimal(7)),
        ],
    )
    def test_merges_summaries_before_finalizing(
        self, function: AggregationFunction, quantity: Decimal
    ) -> None:
        h1, h2, h3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        t1 = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)
        t2 = datetime(2026, 10, 7, 12, 5, tzinfo=UTC)
        summary = merge_summaries(
            [
                UsageSummary(
                    2,
                    Decimal(8),
                    Decimal(2),
                    Decimal(6),
                    unique_hashes=frozenset({h1, h2}),
                    last=4,
                    last_at=t1,
                ),
                UsageSummary(
                    1,
                    Decimal(10),
                    Decimal(10),
                    Decimal(10),
                    unique_hashes=frozenset({h2, h3}),
                    last=7,
                    last_at=t2,
                ),
            ]
        )

        assert finalize_quantity(summary, function) == quantity

    def test_last_finalize_edge_cases(self) -> None:
        t = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)
        assert finalize_quantity(
            UsageSummary(count=1, last=0, last_at=t), AggregationFunction.last
        ) == Decimal(0)
        assert finalize_quantity(
            UsageSummary(count=1, last=True, last_at=t), AggregationFunction.last
        ) == Decimal(0)
        assert finalize_quantity(
            UsageSummary(count=1, last="pro", last_at=t), AggregationFunction.last
        ) == Decimal(0)
        merged = merge_summaries(
            [
                UsageSummary(count=1, last=10, last_at=t),
                UsageSummary(count=1, last=0, last_at=t),
            ]
        )
        assert merged == UsageSummary(count=2, last=10, last_at=t)

    @pytest.mark.parametrize(
        "function",
        [
            AggregationFunction.cnt,
            AggregationFunction.sum,
            AggregationFunction.avg,
            AggregationFunction.min,
            AggregationFunction.max,
            AggregationFunction.unique,
            AggregationFunction.last,
        ],
    )
    def test_no_usage_is_zero(self, function: AggregationFunction) -> None:
        assert finalize_quantity(merge_summaries([]), function) == Decimal(0)


@pytest.mark.anyio
class TestResendBilledVersions:
    async def test_resends_the_snapshots_of_versioned_meters(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer_external_id: Customer,
    ) -> None:
        versions = [
            await create_meter(
                save_fixture,
                organization=organization,
                id=uuid.uuid4(),
                external_id="api_calls",
                is_current=is_current,
            )
            for is_current in (False, True)
        ]
        single = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="storage",
        )
        reducers = [
            await create_reducer(
                save_fixture, organization=organization, meters=[meter], kind=kind
            )
            for meter in (*versions, single)
            for kind in ReducerKind
        ]
        enqueue_outpost_event = mocker.patch(
            "polar.reducer.buckets.enqueue_outpost_event"
        )

        await reducer_service.resend_billed_versions(
            session, customer_external_id, organization
        )

        sent = {
            (
                call.args[1]["reducer_id"],
                call.args[1]["customer_id"],
                call.args[1]["external_customer_id"],
            )
            for call in enqueue_outpost_event.call_args_list
        }
        assert enqueue_outpost_event.call_count == len(sent)
        assert sent == {
            (reducer.id, customer_id, external_customer_id)
            for reducer in reducers[:4]
            for customer_id, external_customer_id in (
                (customer_external_id.id, None),
                (None, customer_external_id.external_id),
                (customer_external_id.id, customer_external_id.external_id),
            )
        }


@pytest.mark.anyio
class TestLastReducerLifecycle:
    async def test_rollup_sync_seal_and_customer_meter_units(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        customer: Customer,
        order: Order,
    ) -> None:
        now = datetime(2026, 10, 7, 12, 32, tzinfo=UTC)
        mocker.patch("polar.reducer.buckets.utc_now", return_value=now)
        mocker.patch("polar.reducer.service.utc_now", return_value=now)
        mocker.patch("polar.reducer.service.enqueue_job")

        last_meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=LastAggregation(property="seats"),
        )
        await reducer_service.sync_meter(session, last_meter)
        reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            last_meter.id, ReducerKind.usage
        )
        assert reducer is not None

        closed_slot = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)
        hot_slot = datetime(2026, 10, 7, 12, 30, tzinfo=UTC)

        # Rollup writes closed slot to Postgres and hot slot to Redis.
        closed_events = [
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                timestamp=closed_slot + timedelta(minutes=1),
                ingested_at=closed_slot + timedelta(minutes=1),
                metadata={"seats": 10},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                timestamp=closed_slot + timedelta(minutes=3),
                ingested_at=closed_slot + timedelta(minutes=3),
                metadata={"seats": 25},
            ),
        ]
        hot_event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            timestamp=hot_slot + timedelta(seconds=30),
            ingested_at=hot_slot + timedelta(seconds=30),
            metadata={"seats": 15},
        )
        await reducer_service.rollup(
            session, redis, organization.id, [*closed_events, hot_event]
        )

        # Customer meter reads cold + hot = 15.
        [(consumed, _)] = await reducer_service.get_customer_meter_units(
            session, redis, [(customer, last_meter.id)]
        )
        assert consumed == Decimal(15)

        # Seal splits the closed slot at mid-slot cutoff (12:02): first window=10, second=25.
        cutoff = closed_slot + timedelta(minutes=2)
        subscription_id = uuid.uuid4()
        window_1 = UsageWindow(
            uuid.uuid4(), subscription_id, last_meter.id, closed_slot, cutoff
        )
        window_2 = UsageWindow(
            uuid.uuid4(),
            subscription_id,
            last_meter.id,
            cutoff,
            closed_slot + REDUCER_BUCKET_SIZE,
        )
        usage, bucket_ids = await reducer_service.seal_usage(
            session,
            customer,
            [last_meter.id],
            windows=[window_1, window_2],
            cutoff=closed_slot + REDUCER_BUCKET_SIZE,
        )
        await reducer_service.mark_as_billed(
            session, bucket_ids[last_meter.id], order_id=order.id
        )
        by_window = {
            w.window.interval_id: finalize_quantity(w.summary, AggregationFunction.last)
            for w in usage[last_meter.id].windows
        }
        assert by_window == {
            window_1.interval_id: Decimal(10),
            window_2.interval_id: Decimal(25),
        }

        # Pending usage includes unbilled hot slot (15).
        hot_window = UsageWindow(
            uuid.uuid4(),
            subscription_id,
            last_meter.id,
            closed_slot,
            hot_slot + REDUCER_BUCKET_SIZE,
        )
        pending = await reducer_service.get_pending_usage(
            session,
            redis,
            customer,
            [last_meter.id],
            windows=[hot_window],
        )
        assert finalize_quantity(
            merge_summaries([w.summary for w in pending[last_meter.id].windows]),
            AggregationFunction.last,
        ) == Decimal(15)

    async def test_tied_timestamps_rollup_matches_recompute(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        customer: Customer,
    ) -> None:
        now = datetime(2026, 10, 7, 12, 32, tzinfo=UTC)
        mocker.patch("polar.reducer.buckets.utc_now", return_value=now)
        mocker.patch("polar.reducer.service.utc_now", return_value=now)
        mocker.patch("polar.reducer.service.enqueue_job")

        last_meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=LastAggregation(property="seats"),
        )
        await reducer_service.sync_meter(session, last_meter)
        reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            last_meter.id, ReducerKind.usage
        )
        assert reducer is not None

        closed_slot = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)
        tied_at = closed_slot + timedelta(minutes=1)
        events = [
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                timestamp=tied_at,
                ingested_at=tied_at + timedelta(seconds=delay),
                metadata={"seats": seats},
            )
            for delay, seats in enumerate((20, 10))
        ]
        for event in events:
            await reducer_service.rollup(session, redis, organization.id, [event])

        bucket = (
            await session.execute(
                select(ReducerBucket).where(ReducerBucket.reducer_id == reducer.id)
            )
        ).scalar_one()
        recomputed = await ReducerBucketRepository.from_session(
            session
        ).aggregate_events(
            reducer,
            closed_slot,
            closed_slot + REDUCER_BUCKET_SIZE,
            customer.id,
            None,
        )
        assert bucket.last == recomputed.last == 20


@pytest.mark.anyio
class TestGetMeterQuantities:
    async def test_no_reducer_and_empty_identities(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, aggregation=CountAggregation()
        )
        day1 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
        day2 = datetime(2026, 1, 2, 12, 0, tzinfo=UTC)

        rows, total = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=day1,
            end_timestamp=day2,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )
        assert [q for _, q in rows] == [Decimal(0), Decimal(0)]
        assert total == Decimal(0)

        await create_reducer(save_fixture, organization=organization, meters=[meter])
        rows, total = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=day1,
            end_timestamp=day2,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
            identities=[],
        )
        assert [q for _, q in rows] == [Decimal(0), Decimal(0)]
        assert total == Decimal(0)

    @pytest.mark.parametrize(
        ("aggregation", "expected_daily", "expected_total"),
        [
            pytest.param(CountAggregation(), [3.0, 0.0, 1.0], 4.0, id="count"),
            pytest.param(
                PropertyAggregation(func=AggregationFunction.sum, property="tokens"),
                [30.0, 0.0, 50.0],
                80.0,
                id="sum",
            ),
            pytest.param(
                PropertyAggregation(func=AggregationFunction.max, property="tokens"),
                [15.0, 0.0, 50.0],
                50.0,
                id="max",
            ),
            pytest.param(
                PropertyAggregation(func=AggregationFunction.min, property="tokens"),
                [5.0, 0.0, 50.0],
                5.0,
                id="min",
            ),
            pytest.param(
                PropertyAggregation(func=AggregationFunction.avg, property="tokens"),
                [10.0, 0.0, 50.0],
                20.0,
                id="avg",
            ),
            pytest.param(
                UniqueAggregation(property="user_id"),
                [3.0, 0.0, 2.0],
                4.0,
                id="unique",
            ),
            pytest.param(
                LastAggregation(property="seats"),
                [10.0, 0.0, 50.0],
                50.0,
                id="last",
            ),
        ],
    )
    async def test_aggregations(
        self,
        aggregation: Aggregation,
        expected_daily: list[float],
        expected_total: float,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=customer.organization, aggregation=aggregation
        )
        reducer = await create_reducer(
            save_fixture, organization=customer.organization, meters=[meter]
        )

        hash_a, hash_b, hash_c, hash_d = (uuid.uuid4() for _ in range(4))

        day1 = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
        day2 = datetime(2026, 1, 2, 10, 0, tzinfo=UTC)
        day3 = datetime(2026, 1, 3, 10, 0, tzinfo=UTC)
        out_of_range = datetime(2026, 1, 10, 10, 0, tzinfo=UTC)
        is_unique = isinstance(aggregation, UniqueAggregation)
        is_last = isinstance(aggregation, LastAggregation)

        # Day 1: two generations in the same slot; gen 1 has later last_at than gen 2.
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer,
            bucket_start=day1,
            generation=1,
            count=2,
            sum=Decimal(15),
            min=Decimal(5),
            max=Decimal(10),
            hashes=[hash_a, hash_b] if is_unique else None,
            last=10 if is_last else None,
            last_at=day1 + timedelta(minutes=2) if is_last else None,
        )
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer,
            bucket_start=day1,
            generation=2,
            count=1,
            sum=Decimal(15),
            min=Decimal(15),
            max=Decimal(15),
            hashes=[hash_b, hash_c] if is_unique else None,
            last=15 if is_last else None,
            last_at=day1 + timedelta(minutes=1) if is_last else None,
        )
        # Day 2: empty bucket (count=0) must be ignored.
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer,
            bucket_start=day2,
            count=0,
            min=Decimal(0),
            max=Decimal(0),
            hashes=[] if is_unique else None,
            last=99 if is_last else None,
            last_at=None,
        )
        # Day 3: overlaps unique hash_c with day 1.
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer,
            bucket_start=day3,
            count=1,
            sum=Decimal(50),
            min=Decimal(50),
            max=Decimal(50),
            hashes=[hash_c, hash_d] if is_unique else None,
            last=50 if is_last else None,
            last_at=day3 + timedelta(minutes=1) if is_last else None,
        )
        # Out-of-range bucket must be excluded.
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer,
            bucket_start=out_of_range,
            count=10,
            sum=Decimal(9999),
            min=Decimal(1),
            max=Decimal(9999),
            hashes=[uuid.uuid4()] if is_unique else None,
            last=9999 if is_last else None,
            last_at=out_of_range + timedelta(minutes=1) if is_last else None,
        )

        rows, total = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=day1,
            end_timestamp=day3,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )
        assert [float(q) for _, q in rows] == expected_daily
        assert float(total) == expected_total

    @pytest.mark.parametrize(
        ("customer_aggregation_function", "expected_daily", "expected_total"),
        [
            pytest.param(AggregationFunction.cnt, [2.0, 2.0], 2.0, id="count"),
            pytest.param(AggregationFunction.sum, [30.0, 45.0], 50.0, id="sum"),
            pytest.param(AggregationFunction.max, [20.0, 30.0], 30.0, id="max"),
            pytest.param(AggregationFunction.min, [10.0, 15.0], 20.0, id="min"),
            pytest.param(AggregationFunction.avg, [15.0, 22.5], 25.0, id="avg"),
            pytest.param(AggregationFunction.unique, [2.0, 2.0], 2.0, id="unique"),
        ],
    )
    async def test_customer_aggregation_function(
        self,
        customer_aggregation_function: SQLAggregationFunction,
        expected_daily: list[float],
        expected_total: float,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer_external_id: Customer,
        customer_second: Customer,
    ) -> None:
        assert customer_external_id.external_id is not None
        meter = await create_meter(
            save_fixture,
            organization=customer_external_id.organization,
            aggregation=PropertyAggregation(
                func=AggregationFunction.max, property="tokens"
            ),
        )
        reducer = await create_reducer(
            save_fixture,
            organization=customer_external_id.organization,
            meters=[meter],
        )

        day1 = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
        day2 = datetime(2026, 1, 2, 10, 0, tzinfo=UTC)

        # Customer 1 split across customer_id and external_customer_id: day1=20, day2=15, range=20
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer_external_id,
            bucket_start=day1,
            sum=Decimal(10),
            min=Decimal(10),
            max=Decimal(10),
        )
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            external_customer_id=customer_external_id.external_id,
            bucket_start=day1 + REDUCER_BUCKET_SIZE,
            sum=Decimal(20),
            min=Decimal(20),
            max=Decimal(20),
        )
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer_external_id,
            bucket_start=day2,
            sum=Decimal(15),
            min=Decimal(15),
            max=Decimal(15),
        )
        # Customer 2: day1=10, day2=30, range=30
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer_second,
            bucket_start=day1,
            sum=Decimal(10),
            min=Decimal(10),
            max=Decimal(10),
        )
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer_second,
            bucket_start=day2,
            sum=Decimal(30),
            min=Decimal(30),
            max=Decimal(30),
        )

        rows, total = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=day1,
            end_timestamp=day2,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
            customer_aggregation_function=customer_aggregation_function,
        )
        assert [float(q) for _, q in rows] == expected_daily
        assert float(total) == expected_total

    async def test_unique_with_customer_aggregation_function(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer_external_id: Customer,
        customer_second: Customer,
    ) -> None:
        assert customer_external_id.external_id is not None
        meter = await create_meter(
            save_fixture,
            organization=customer_external_id.organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        reducer = await create_reducer(
            save_fixture,
            organization=customer_external_id.organization,
            meters=[meter],
        )

        hash_a, hash_b = uuid.uuid4(), uuid.uuid4()
        day1 = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
        day2 = datetime(2026, 1, 2, 10, 0, tzinfo=UTC)

        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer_external_id,
            bucket_start=day1,
            hashes=[hash_a],
        )
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            external_customer_id=customer_external_id.external_id,
            bucket_start=day2,
            hashes=[hash_a, hash_b],
        )
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer_second,
            bucket_start=day1,
            hashes=[hash_a],
        )

        rows, total = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=day1,
            end_timestamp=day2,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
            customer_aggregation_function=AggregationFunction.sum,
        )
        assert [float(q) for _, q in rows] == [2.0, 2.0]
        assert float(total) == 3.0

    async def test_timezone_bucketing(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=customer.organization,
            aggregation=CountAggregation(),
        )
        reducer = await create_reducer(
            save_fixture, organization=customer.organization, meters=[meter]
        )

        # 2026-01-01 23:30 UTC is 2026-01-02 08:30 in Asia/Tokyo (+09:00).
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer,
            bucket_start=datetime(2026, 1, 1, 23, 30, tzinfo=UTC),
            count=7,
        )

        utc_rows, _ = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=datetime(2026, 1, 1, 0, 0, tzinfo=UTC),
            end_timestamp=datetime(2026, 1, 2, 0, 0, tzinfo=UTC),
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )
        assert [float(q) for _, q in utc_rows] == [7.0, 0.0]

        tokyo = ZoneInfo("Asia/Tokyo")
        tokyo_rows, _ = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=datetime(2026, 1, 1, 0, 0, tzinfo=tokyo),
            end_timestamp=datetime(2026, 1, 2, 0, 0, tzinfo=tokyo),
            interval=TimeInterval.day,
            timezone=tokyo,
        )
        assert [float(q) for _, q in tokyo_rows] == [0.0, 7.0]

    async def test_hot_redis_buckets_merged_for_identities(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=customer.organization,
            aggregation=PropertyAggregation(
                func=AggregationFunction.avg, property="tokens"
            ),
        )
        reducer = await create_reducer(
            save_fixture, organization=customer.organization, meters=[meter]
        )

        now = datetime(2026, 1, 2, 12, 3, tzinfo=UTC)
        mocker.patch("polar.reducer.service.utc_now", return_value=now)
        current_start = get_reducer_bucket_start(now)
        previous_start = current_start - REDUCER_BUCKET_SIZE
        cold_start = current_start - timedelta(days=1)

        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer,
            bucket_start=cold_start,
            count=3,
            sum=Decimal(30),
            min=Decimal(10),
            max=Decimal(10),
        )
        # Present in both Postgres and Redis: must not be double-counted when filtered.
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer,
            bucket_start=previous_start,
            count=1,
            sum=Decimal(50),
            min=Decimal(50),
            max=Decimal(50),
        )
        await add_to_buckets(
            redis,
            {
                (reducer, previous_start, customer.id, None): [
                    (previous_start, Decimal(50))
                ],
                (reducer, current_start, customer.id, None): [
                    (current_start, Decimal(70))
                ],
            },
        )

        filtered_rows, filtered_total = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=cold_start,
            end_timestamp=current_start,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
            identities=get_customer_identities(customer),
        )
        assert [float(q) for _, q in filtered_rows] == [10.0, 60.0]
        assert float(filtered_total) == 30.0

        duplicate_rows, duplicate_total = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=cold_start,
            end_timestamp=current_start,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
            identities=get_customer_identities(customer) * 2,
        )
        assert duplicate_rows == filtered_rows
        assert duplicate_total == filtered_total

        unfiltered_rows, unfiltered_total = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=cold_start,
            end_timestamp=current_start,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )
        assert [float(q) for _, q in unfiltered_rows] == [10.0, 60.0]
        assert float(unfiltered_total) == 30.0

    async def test_hot_redis_unique_deduplicates_with_cold_postgres(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=customer.organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        reducer = await create_reducer(
            save_fixture, organization=customer.organization, meters=[meter]
        )

        hash_a, hash_b, hash_c = (uuid.uuid4() for _ in range(3))

        current_start = get_reducer_bucket_start(utc_now())
        cold_start = current_start - timedelta(days=1)

        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer,
            bucket_start=cold_start,
            count=2,
            hashes=[hash_a, hash_b],
        )
        await add_to_buckets(
            redis,
            {
                (reducer, current_start, customer.id, None): [
                    (current_start, hash_b),
                    (current_start, hash_c),
                ],
                (reducer, current_start, customer_second.id, None): [
                    (current_start, hash_a)
                ],
            },
        )

        single_rows, single_total = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=cold_start,
            end_timestamp=current_start,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
            identities=get_customer_identities(customer),
        )
        assert [float(q) for _, q in single_rows] == [2.0, 2.0]
        assert float(single_total) == 3.0

        per_rows, per_total = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=cold_start,
            end_timestamp=current_start,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
            identities=[
                *get_customer_identities(customer),
                *get_customer_identities(customer_second),
            ],
            customer_aggregation_function=AggregationFunction.sum,
        )
        assert [float(q) for _, q in per_rows] == [2.0, 3.0]
        assert float(per_total) == 4.0

    async def test_hot_redis_zero_sum_preserved_for_customer_aggregation(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=customer.organization,
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        reducer = await create_reducer(
            save_fixture, organization=customer.organization, meters=[meter]
        )

        now = datetime(2026, 1, 2, 12, 3, tzinfo=UTC)
        mocker.patch("polar.reducer.service.utc_now", return_value=now)
        current_start = get_reducer_bucket_start(now)

        await add_to_buckets(
            redis,
            {
                (reducer, current_start, customer.id, None): [
                    (current_start, Decimal(0))
                ],
                (reducer, current_start, customer_second.id, None): [
                    (current_start, Decimal(10))
                ],
            },
        )

        rows, total = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=current_start,
            end_timestamp=current_start,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
            identities=[
                *get_customer_identities(customer),
                *get_customer_identities(customer_second),
            ],
            customer_aggregation_function=AggregationFunction.cnt,
        )
        assert [float(q) for _, q in rows] == [2.0]
        assert float(total) == 2.0

    async def test_last_with_customer_aggregation_and_hot_buckets(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer_external_id: Customer,
        customer_second: Customer,
    ) -> None:
        assert customer_external_id.external_id is not None
        meter = await create_meter(
            save_fixture,
            organization=customer_external_id.organization,
            aggregation=LastAggregation(property="seats"),
        )
        reducer = await create_reducer(
            save_fixture,
            organization=customer_external_id.organization,
            meters=[meter],
        )

        now = datetime(2026, 1, 2, 12, 3, tzinfo=UTC)
        mocker.patch("polar.reducer.service.utc_now", return_value=now)
        current_start = get_reducer_bucket_start(now)
        day1 = current_start - timedelta(days=1)
        day2_cold = current_start - timedelta(hours=1)

        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer_external_id,
            bucket_start=day1,
            last=10,
            last_at=day1 + timedelta(minutes=1),
        )
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            external_customer_id=customer_external_id.external_id,
            bucket_start=day1 + REDUCER_BUCKET_SIZE,
            last=15,
            last_at=day1 + REDUCER_BUCKET_SIZE + timedelta(minutes=1),
        )
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer_external_id,
            bucket_start=day2_cold,
            last=20,
            last_at=day2_cold + timedelta(minutes=1),
        )
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer_second,
            bucket_start=day1,
            last=5,
            last_at=day1 + timedelta(minutes=2),
        )
        await add_to_buckets(
            redis,
            {
                (reducer, current_start, customer_external_id.id, None): [
                    (current_start + timedelta(seconds=30), 0)
                ],
                (reducer, current_start, customer_second.id, None): [
                    (current_start + timedelta(seconds=10), 12)
                ],
            },
        )

        both_identities = [
            *get_customer_identities(customer_external_id),
            *get_customer_identities(customer_second),
        ]
        sum_rows, sum_total = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=day1,
            end_timestamp=current_start,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
            identities=both_identities,
            customer_aggregation_function=AggregationFunction.sum,
        )
        assert [float(q) for _, q in sum_rows] == [20.0, 12.0]
        assert float(sum_total) == 12.0

        cnt_rows, cnt_total = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=day1,
            end_timestamp=current_start,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
            identities=both_identities,
            customer_aggregation_function=AggregationFunction.cnt,
        )
        assert [float(q) for _, q in cnt_rows] == [2.0, 2.0]
        assert float(cnt_total) == 2.0

        unfiltered_rows, unfiltered_total = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=day1,
            end_timestamp=current_start,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
            customer_aggregation_function=AggregationFunction.sum,
        )
        assert [float(q) for _, q in unfiltered_rows] == [20.0, 12.0]
        assert float(unfiltered_total) == 12.0

    async def test_redis_error_falls_back_to_events_for_hot_slots(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
    ) -> None:
        now = datetime(2026, 1, 2, 12, 3, tzinfo=UTC)
        mocker.patch("polar.reducer.service.utc_now", return_value=now)
        current_start = get_reducer_bucket_start(now)
        cold_start = current_start - timedelta(days=1)

        meter = await create_meter(
            save_fixture,
            organization=customer.organization,
            aggregation=LastAggregation(property="seats"),
        )
        await reducer_service.sync_meter(session, meter)

        events = [
            await create_event(
                save_fixture,
                organization=customer.organization,
                customer=customer,
                timestamp=cold_start + timedelta(minutes=1),
                ingested_at=cold_start + timedelta(minutes=1),
                metadata={"seats": 10},
            ),
            await create_event(
                save_fixture,
                organization=customer.organization,
                customer=customer,
                timestamp=current_start + timedelta(seconds=30),
                ingested_at=current_start + timedelta(seconds=30),
                metadata={"seats": 25},
            ),
        ]
        await reducer_service.rollup(session, redis, customer.organization_id, events)
        mocker.patch(
            "polar.reducer.redis_store.get_existing_bucket_totals",
            side_effect=RedisError("unavailable"),
        )

        rows, total = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=cold_start,
            end_timestamp=current_start,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
            identities=get_customer_identities(customer),
        )
        assert [float(q) for _, q in rows] == [10.0, 25.0]
        assert float(total) == 25.0

    async def test_unfiltered_hot_buckets_with_customer_aggregation_and_unique(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer_external_id: Customer,
        customer_second: Customer,
    ) -> None:
        assert customer_external_id.external_id is not None
        now = datetime(2026, 1, 2, 12, 3, tzinfo=UTC)
        mocker.patch("polar.reducer.service.utc_now", return_value=now)
        current_start = get_reducer_bucket_start(now)
        cold_same_day = current_start - REDUCER_BUCKET_SIZE

        max_meter = await create_meter(
            save_fixture,
            organization=customer_external_id.organization,
            aggregation=PropertyAggregation(
                func=AggregationFunction.max, property="tokens"
            ),
        )
        max_reducer = await create_reducer(
            save_fixture,
            organization=customer_external_id.organization,
            meters=[max_meter],
        )
        await create_reducer_bucket(
            save_fixture,
            reducer=max_reducer,
            customer=customer_external_id,
            bucket_start=cold_same_day,
            sum=Decimal(10),
            min=Decimal(10),
            max=Decimal(10),
        )
        await create_reducer_bucket(
            save_fixture,
            reducer=max_reducer,
            customer=customer_second,
            bucket_start=cold_same_day,
            sum=Decimal(20),
            min=Decimal(20),
            max=Decimal(20),
        )
        await add_to_buckets(
            redis,
            {
                (max_reducer, current_start, None, customer_external_id.external_id): [
                    (current_start, Decimal(15))
                ],
                (max_reducer, current_start, customer_second.id, None): [
                    (current_start, Decimal(5))
                ],
            },
        )
        max_rows, max_total = await reducer_service.get_meter_quantities(
            session,
            redis,
            max_meter.id,
            start_timestamp=current_start,
            end_timestamp=current_start,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
            customer_aggregation_function=AggregationFunction.sum,
        )
        assert [float(q) for _, q in max_rows] == [35.0]
        assert float(max_total) == 35.0

        unique_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=customer_external_id.organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        unique_reducer = await create_reducer(
            save_fixture,
            organization=customer_external_id.organization,
            meters=[unique_meter],
        )
        hash_a, hash_b, hash_c = (uuid.uuid4() for _ in range(3))
        day1 = current_start - timedelta(days=1)
        await create_reducer_bucket(
            save_fixture,
            reducer=unique_reducer,
            customer=customer_external_id,
            bucket_start=day1,
            count=2,
            hashes=[hash_a, hash_b],
        )
        await add_to_buckets(
            redis,
            {
                (unique_reducer, current_start, customer_external_id.id, None): [
                    (current_start, hash_b),
                    (current_start, hash_c),
                ],
            },
        )
        unique_rows, unique_total = await reducer_service.get_meter_quantities(
            session,
            redis,
            unique_meter.id,
            start_timestamp=day1,
            end_timestamp=current_start,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )
        assert [float(q) for _, q in unique_rows] == [2.0, 2.0]
        assert float(unique_total) == 3.0

    async def test_unfiltered_redis_error_falls_back_to_cold_postgres(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
    ) -> None:
        now = datetime(2026, 1, 2, 12, 3, tzinfo=UTC)
        mocker.patch("polar.reducer.service.utc_now", return_value=now)
        current_start = get_reducer_bucket_start(now)
        cold_start = current_start - timedelta(days=1)

        meter = await create_meter(
            save_fixture,
            organization=customer.organization,
            aggregation=CountAggregation(),
        )
        reducer = await create_reducer(
            save_fixture, organization=customer.organization, meters=[meter]
        )
        await create_reducer_bucket(
            save_fixture,
            reducer=reducer,
            customer=customer,
            bucket_start=cold_start,
            count=4,
        )
        mocker.patch(
            "polar.reducer.redis_store.get_all_existing_bucket_totals",
            side_effect=RedisError("unavailable"),
        )
        aggregate_spy = mocker.spy(ReducerBucketRepository, "aggregate_events_batch")

        rows, total = await reducer_service.get_meter_quantities(
            session,
            redis,
            meter.id,
            start_timestamp=cold_start,
            end_timestamp=current_start,
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )
        assert [float(q) for _, q in rows] == [4.0, 0.0]
        assert float(total) == 4.0
        aggregate_spy.assert_not_called()
