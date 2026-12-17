import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pytest_mock import MockerFixture

from polar.meter.aggregation import (
    Aggregation,
    AggregationFunction,
    CountAggregation,
    LastAggregation,
    PropertyAggregation,
    UniqueAggregation,
)
from polar.meter.filter import Filter, FilterConjunction
from polar.models import Reducer
from polar.models.reducer import ReducerKind
from polar.redis import Redis
from polar.reducer.redis_store import (
    REDUCER_BUCKET_TTL,
    UNIQUE_REDUCER_BUCKET_TTL,
    add_to_buckets,
    get_bucket_totals,
    get_many_bucket_totals,
    get_reducer_bucket_key,
)

BUCKET_START = datetime(2026, 10, 7, 12, 5, tzinfo=UTC)


def _make_reducer(aggregation: Aggregation) -> Reducer:
    return Reducer(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        kind=ReducerKind.usage,
        filter=Filter(conjunction=FilterConjunction.and_, clauses=[]),
        aggregation=aggregation,
    )


class TestGetReducerBucketKey:
    def test_distinguishes_customer_identities(self) -> None:
        reducer_id = uuid.uuid4()
        customer_id = uuid.uuid4()

        keys = {
            get_reducer_bucket_key(reducer_id, BUCKET_START, customer_id, "external"),
            get_reducer_bucket_key(reducer_id, BUCKET_START, customer_id, None),
            get_reducer_bucket_key(reducer_id, BUCKET_START, None, ""),
            get_reducer_bucket_key(reducer_id, BUCKET_START, None, None),
        }

        assert len(keys) == 4

    def test_hashes_external_customer_id(self) -> None:
        key = get_reducer_bucket_key(
            uuid.uuid4(), BUCKET_START, None, "jane@example.com"
        )

        assert "jane@example.com" not in key


@pytest.mark.anyio
class TestUniqueBuckets:
    async def test_adds_deduplicates_and_sets_ttl_once(self, redis: Redis) -> None:
        reducer = _make_reducer(UniqueAggregation(property="user_id"))
        bucket_id = (reducer, BUCKET_START, None, "external")
        h1, h2 = uuid.uuid4(), uuid.uuid4()

        await add_to_buckets(
            redis,
            {bucket_id: [(BUCKET_START, h1), (BUCKET_START, h1), (BUCKET_START, h2)]},
        )
        key = get_reducer_bucket_key(reducer.id, BUCKET_START, None, "external")
        ttl = await redis.ttl(key)
        assert 0 < ttl <= int(UNIQUE_REDUCER_BUCKET_TTL.total_seconds())

        await redis.expire(key, 30)
        h3 = uuid.uuid4()
        await add_to_buckets(
            redis, {bucket_id: [(BUCKET_START, h2), (BUCKET_START, h3)]}
        )
        assert await redis.ttl(key) <= 30

        [summary] = await get_bucket_totals(
            redis,
            reducer.id,
            AggregationFunction.unique,
            [BUCKET_START],
            [(None, "external")],
        )
        assert summary.unique_hashes == frozenset({h1, h2, h3})

    async def test_caps_hashes_across_calls_in_place(
        self, mocker: MockerFixture, redis: Redis
    ) -> None:
        log_warning = mocker.patch("polar.reducer.redis_store.log.warning")
        reducer = _make_reducer(UniqueAggregation(property="user_id"))
        bucket_id = (reducer, BUCKET_START, None, "external")
        h1, h2, h3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

        await add_to_buckets(
            redis,
            {bucket_id: [(BUCKET_START, h1), (BUCKET_START, h2)]},
            max_unique_hashes=2,
        )
        [summary] = await get_bucket_totals(
            redis,
            reducer.id,
            AggregationFunction.unique,
            [BUCKET_START],
            [(None, "external")],
        )
        assert summary.unique_hashes == frozenset({h1, h2})
        log_warning.assert_not_called()

        await add_to_buckets(
            redis, {bucket_id: [(BUCKET_START, h3)]}, max_unique_hashes=2
        )
        [summary] = await get_bucket_totals(
            redis,
            reducer.id,
            AggregationFunction.unique,
            [BUCKET_START],
            [(None, "external")],
        )
        assert summary.unique_hashes == frozenset({h1, h2})
        log_warning.assert_called_once_with(
            "Unique reducer hot bucket cap reached",
            organization_id=str(reducer.organization_id),
            reducer_id=str(reducer.id),
            max_hashes=2,
        )

    async def test_caps_hashes_within_single_batch(
        self, mocker: MockerFixture, redis: Redis
    ) -> None:
        log_warning = mocker.patch("polar.reducer.redis_store.log.warning")
        reducer = _make_reducer(UniqueAggregation(property="user_id"))
        bucket_id = (reducer, BUCKET_START, None, "external")
        h1, h2, h3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

        await add_to_buckets(
            redis,
            {
                bucket_id: [
                    (BUCKET_START, h1),
                    (BUCKET_START, h1),
                    (BUCKET_START, h2),
                    (BUCKET_START, h3),
                ]
            },
            max_unique_hashes=2,
        )
        [summary] = await get_bucket_totals(
            redis,
            reducer.id,
            AggregationFunction.unique,
            [BUCKET_START],
            [(None, "external")],
        )
        assert summary.unique_hashes == frozenset({h1, h2})
        log_warning.assert_called_once_with(
            "Unique reducer hot bucket cap reached",
            organization_id=str(reducer.organization_id),
            reducer_id=str(reducer.id),
            max_hashes=2,
        )


@pytest.mark.anyio
class TestMixedAggregationBatch:
    async def test_writes_and_reads_all_aggregations_in_one_round_trip(
        self, mocker: MockerFixture, redis: Redis
    ) -> None:
        log_warning = mocker.patch("polar.reducer.redis_store.log.warning")
        cnt = _make_reducer(CountAggregation())
        total = _make_reducer(
            PropertyAggregation(func=AggregationFunction.sum, property="v")
        )
        avg = _make_reducer(
            PropertyAggregation(func=AggregationFunction.avg, property="v")
        )
        minimum = _make_reducer(
            PropertyAggregation(func=AggregationFunction.min, property="v")
        )
        maximum = _make_reducer(
            PropertyAggregation(func=AggregationFunction.max, property="v")
        )
        unique = _make_reducer(UniqueAggregation(property="user_id"))
        last = _make_reducer(
            LastAggregation(func=AggregationFunction.last, property="seats")
        )
        h1, h2, h3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        identity = (None, "external")
        t1 = BUCKET_START + timedelta(seconds=10)
        t2 = BUCKET_START + timedelta(seconds=20)

        await add_to_buckets(
            redis,
            {
                (cnt, BUCKET_START, *identity): [
                    (BUCKET_START, Decimal(1)),
                    (BUCKET_START, Decimal(1)),
                ],
                (total, BUCKET_START, *identity): [
                    (BUCKET_START, Decimal(3)),
                    (BUCKET_START, Decimal(4)),
                ],
                (avg, BUCKET_START, *identity): [
                    (BUCKET_START, Decimal(2)),
                    (BUCKET_START, Decimal(8)),
                ],
                (minimum, BUCKET_START, *identity): [
                    (BUCKET_START, Decimal(5)),
                    (BUCKET_START, Decimal(2)),
                ],
                (maximum, BUCKET_START, *identity): [
                    (BUCKET_START, Decimal(5)),
                    (BUCKET_START, Decimal(9)),
                ],
                (unique, BUCKET_START, *identity): [
                    (BUCKET_START, h1),
                    (BUCKET_START, h2),
                ],
                (last, BUCKET_START, *identity): [
                    (t2, 12),
                    (t1, 99),
                ],
            },
            max_unique_hashes=2,
        )
        log_warning.assert_not_called()

        await add_to_buckets(
            redis,
            {
                (cnt, BUCKET_START, *identity): [(BUCKET_START, Decimal(1))],
                (unique, BUCKET_START, *identity): [(BUCKET_START, h3)],
            },
            max_unique_hashes=2,
        )
        log_warning.assert_called_once_with(
            "Unique reducer hot bucket cap reached",
            organization_id=str(unique.organization_id),
            reducer_id=str(unique.id),
            max_hashes=2,
        )

        results = await get_many_bucket_totals(
            redis,
            [
                (cnt.id, AggregationFunction.cnt, [BUCKET_START], [identity]),
                (total.id, AggregationFunction.sum, [BUCKET_START], [identity]),
                (avg.id, AggregationFunction.avg, [BUCKET_START], [identity]),
                (minimum.id, AggregationFunction.min, [BUCKET_START], [identity]),
                (maximum.id, AggregationFunction.max, [BUCKET_START], [identity]),
                (unique.id, AggregationFunction.unique, [BUCKET_START], [identity]),
                (last.id, AggregationFunction.last, [BUCKET_START], [identity]),
            ],
        )
        assert results[0][0].count == 3
        assert results[1][0].total == Decimal(7)
        assert (results[2][0].count, results[2][0].total) == (2, Decimal(10))
        assert results[3][0].minimum == Decimal(2)
        assert results[4][0].maximum == Decimal(9)
        assert results[5][0].unique_hashes == frozenset({h1, h2})
        assert (results[6][0].last, results[6][0].last_at) == (12, t2)


@pytest.mark.anyio
class TestLastBuckets:
    async def test_out_of_order_tie_breaking_zero_and_microseconds(
        self, redis: Redis
    ) -> None:
        reducer = _make_reducer(
            LastAggregation(func=AggregationFunction.last, property="seats")
        )
        identity = (uuid.uuid4(), None)
        t_early = BUCKET_START + timedelta(seconds=10, microseconds=123456)
        t_late = BUCKET_START + timedelta(seconds=20, microseconds=654321)

        [empty] = await get_bucket_totals(
            redis, reducer.id, AggregationFunction.last, [BUCKET_START], [identity]
        )
        assert (empty.last, empty.last_at) == (None, None)

        await add_to_buckets(
            redis,
            {
                (reducer, BUCKET_START, *identity): [
                    (t_late, 50),
                    (t_early, 100),
                    (t_late, 2.5),
                ]
            },
        )
        await add_to_buckets(
            redis, {(reducer, BUCKET_START, *identity): [(t_early, 999)]}
        )
        [summary] = await get_bucket_totals(
            redis, reducer.id, AggregationFunction.last, [BUCKET_START], [identity]
        )
        assert (summary.last, summary.last_at) == (2.5, t_late)

        await add_to_buckets(redis, {(reducer, BUCKET_START, *identity): [(t_late, 0)]})
        [summary] = await get_bucket_totals(
            redis, reducer.id, AggregationFunction.last, [BUCKET_START], [identity]
        )
        assert (summary.last, summary.last_at) == (0, t_late)

        key = get_reducer_bucket_key(reducer.id, BUCKET_START, *identity)
        assert 0 < await redis.ttl(key) <= int(REDUCER_BUCKET_TTL.total_seconds())
