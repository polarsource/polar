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
    SLOT_IDENTITIES_TTL,
    UNIQUE_REDUCER_BUCKET_TTL,
    add_to_buckets,
    get_all_existing_bucket_totals,
    get_bucket_totals,
    get_existing_bucket_totals,
    get_reducer_bucket_key,
    get_reducer_slot_identities_key,
)
from polar.reducer.types import UsageSummary

BUCKET_START = datetime(2026, 10, 7, 12, 5, tzinfo=UTC)


def _make_reducer(
    aggregation: Aggregation,
) -> Reducer:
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
class TestNumericBuckets:
    async def test_adds_and_reads_numeric_aggregations(self, redis: Redis) -> None:
        sum_reducer = _make_reducer(
            PropertyAggregation(func=AggregationFunction.sum, property="tokens")
        )
        avg_reducer = _make_reducer(
            PropertyAggregation(func=AggregationFunction.avg, property="tokens")
        )
        min_reducer = _make_reducer(
            PropertyAggregation(func=AggregationFunction.min, property="tokens")
        )
        max_reducer = _make_reducer(
            PropertyAggregation(func=AggregationFunction.max, property="tokens")
        )
        cnt_reducer = _make_reducer(CountAggregation())

        await add_to_buckets(
            redis,
            {
                (cnt_reducer, BUCKET_START, None, "ext"): [
                    (BUCKET_START, Decimal(1)),
                    (BUCKET_START, Decimal(1)),
                ],
                (sum_reducer, BUCKET_START, None, "ext"): [
                    (BUCKET_START, Decimal(3)),
                    (BUCKET_START, Decimal(7)),
                ],
                (avg_reducer, BUCKET_START, None, "ext"): [
                    (BUCKET_START, Decimal(2)),
                    (BUCKET_START, Decimal(8)),
                ],
                (min_reducer, BUCKET_START, None, "ext"): [
                    (BUCKET_START, Decimal(5)),
                    (BUCKET_START, Decimal(2)),
                ],
                (max_reducer, BUCKET_START, None, "ext"): [
                    (BUCKET_START, Decimal(5)),
                    (BUCKET_START, Decimal(9)),
                ],
            },
        )

        assert await get_bucket_totals(
            redis,
            cnt_reducer.id,
            AggregationFunction.cnt,
            [BUCKET_START],
            [(None, "ext")],
        ) == [UsageSummary(count=2)]
        assert await get_bucket_totals(
            redis,
            sum_reducer.id,
            AggregationFunction.sum,
            [BUCKET_START],
            [(None, "ext")],
        ) == [UsageSummary(total=Decimal(10))]
        assert await get_bucket_totals(
            redis,
            avg_reducer.id,
            AggregationFunction.avg,
            [BUCKET_START],
            [(None, "ext")],
        ) == [UsageSummary(count=2, total=Decimal(10))]
        assert await get_bucket_totals(
            redis,
            min_reducer.id,
            AggregationFunction.min,
            [BUCKET_START],
            [(None, "ext")],
        ) == [UsageSummary(minimum=Decimal(2))]
        assert await get_bucket_totals(
            redis,
            max_reducer.id,
            AggregationFunction.max,
            [BUCKET_START],
            [(None, "ext")],
        ) == [UsageSummary(maximum=Decimal(9))]


@pytest.mark.anyio
class TestUniqueBuckets:
    async def test_adds_deduplicates_and_sets_ttl_once(self, redis: Redis) -> None:
        reducer = _make_reducer(UniqueAggregation(property="user_id"))
        bucket_id = (reducer, BUCKET_START, None, "external")
        h1, h2 = uuid.uuid4(), uuid.uuid4()

        await add_to_buckets(
            redis,
            {
                bucket_id: [
                    (BUCKET_START, h1),
                    (BUCKET_START, h1),
                    (BUCKET_START, h2),
                ]
            },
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
class TestLastBuckets:
    async def test_keeps_latest_value_and_overwrites_on_tie(self, redis: Redis) -> None:
        reducer = _make_reducer(LastAggregation(property="seats"))
        bucket_id = (reducer, BUCKET_START, None, "external")
        t1 = BUCKET_START + timedelta(seconds=10)
        t2 = BUCKET_START + timedelta(seconds=30)

        await add_to_buckets(redis, {bucket_id: [(t2, 20), (t1, 10)]})
        [summary] = await get_bucket_totals(
            redis,
            reducer.id,
            AggregationFunction.last,
            [BUCKET_START],
            [(None, "external")],
        )
        assert summary == UsageSummary(count=2, last=20, last_at=t2)

        # Older event ignored; equal timestamp keeps the greatest value.
        await add_to_buckets(redis, {bucket_id: [(t1, 99), (t2, 0)]})
        await add_to_buckets(redis, {bucket_id: [(t2, 100), (t2, 30)]})
        [summary] = await get_bucket_totals(
            redis,
            reducer.id,
            AggregationFunction.last,
            [BUCKET_START],
            [(None, "external")],
        )
        assert summary == UsageSummary(count=6, last=100, last_at=t2)

        t3 = BUCKET_START + timedelta(seconds=40)
        await add_to_buckets(redis, {bucket_id: [(t3, 0)]})
        [summary] = await get_bucket_totals(
            redis,
            reducer.id,
            AggregationFunction.last,
            [BUCKET_START],
            [(None, "external")],
        )
        assert summary == UsageSummary(count=7, last=0, last_at=t3)

    async def test_stores_arbitrary_jsonb_values(self, redis: Redis) -> None:
        reducer = _make_reducer(LastAggregation(property="state"))
        bucket_id = (reducer, BUCKET_START, None, "external")
        t1 = BUCKET_START + timedelta(seconds=5)
        t2 = BUCKET_START + timedelta(seconds=15)

        await add_to_buckets(
            redis, {bucket_id: [(t1, "pending"), (t2, {"tier": "pro"})]}
        )
        [summary] = await get_bucket_totals(
            redis,
            reducer.id,
            AggregationFunction.last,
            [BUCKET_START],
            [(None, "external")],
        )
        assert summary == UsageSummary(count=2, last={"tier": "pro"}, last_at=t2)

    async def test_does_not_collide_with_previous_aggregation_key(
        self, redis: Redis
    ) -> None:
        reducer = _make_reducer(
            PropertyAggregation(func=AggregationFunction.sum, property="seats")
        )
        bucket_id = (reducer, BUCKET_START, None, "external")
        t1 = BUCKET_START + timedelta(seconds=5)
        t2 = BUCKET_START + timedelta(seconds=15)

        await add_to_buckets(redis, {bucket_id: [(t1, Decimal(10))]})
        reducer.aggregation = LastAggregation(property="seats")
        await add_to_buckets(redis, {bucket_id: [(t2, 7)]})

        [summary] = await get_bucket_totals(
            redis,
            reducer.id,
            AggregationFunction.last,
            [BUCKET_START],
            [(None, "external")],
        )
        assert summary == UsageSummary(count=1, last=7, last_at=t2)


@pytest.mark.anyio
class TestGetExistingBucketTotals:
    async def test_omits_absent_and_preserves_zero_values(self, redis: Redis) -> None:
        sum_reducer = _make_reducer(
            PropertyAggregation(func=AggregationFunction.sum, property="tokens")
        )
        last_reducer = _make_reducer(LastAggregation(property="seats"))
        present = (uuid.uuid4(), None)
        absent = (uuid.uuid4(), None)
        t1 = BUCKET_START + timedelta(seconds=10)

        await add_to_buckets(
            redis,
            {
                (sum_reducer, BUCKET_START, *present): [(t1, Decimal(0))],
                (last_reducer, BUCKET_START, *present): [(t1, 0)],
            },
        )

        sum_entries = await get_existing_bucket_totals(
            redis,
            sum_reducer.id,
            AggregationFunction.sum,
            [BUCKET_START],
            [present, absent],
        )
        assert sum_entries == [(BUCKET_START, *present, UsageSummary(total=Decimal(0)))]

        last_entries = await get_existing_bucket_totals(
            redis,
            last_reducer.id,
            AggregationFunction.last,
            [BUCKET_START],
            [present, absent],
        )
        assert last_entries == [
            (BUCKET_START, *present, UsageSummary(count=1, last=0, last_at=t1))
        ]


@pytest.mark.anyio
class TestGetAllExistingBucketTotals:
    async def test_records_and_reads_active_identities(self, redis: Redis) -> None:
        reducer = _make_reducer(
            PropertyAggregation(func=AggregationFunction.sum, property="tokens")
        )
        slot_2 = BUCKET_START + timedelta(minutes=5)
        id_1 = (uuid.uuid4(), None)
        id_2 = (None, "ext:with:colons")
        id_3 = (uuid.uuid4(), "ext")
        t1 = BUCKET_START + timedelta(seconds=10)
        t2 = slot_2 + timedelta(seconds=10)

        assert await get_all_existing_bucket_totals(
            redis, reducer.id, AggregationFunction.sum, [BUCKET_START, slot_2]
        ) == ([], None)

        await add_to_buckets(
            redis,
            {
                (reducer, BUCKET_START, *id_1): [(t1, Decimal(5))],
                (reducer, BUCKET_START, *id_2): [(t1, Decimal(7))],
                (reducer, slot_2, *id_3): [(t2, Decimal(11))],
            },
        )
        await add_to_buckets(
            redis,
            {(reducer, BUCKET_START, *id_1): [(t1, Decimal(3))]},
        )

        key_1 = get_reducer_slot_identities_key(reducer.id, BUCKET_START)
        ttl = await redis.ttl(key_1)
        assert 0 < ttl <= int(SLOT_IDENTITIES_TTL.total_seconds())
        assert await redis.scard(key_1) == 2

        entries, earliest_slot = await get_all_existing_bucket_totals(
            redis, reducer.id, AggregationFunction.sum, [BUCKET_START, slot_2]
        )
        assert earliest_slot == BUCKET_START
        assert set(entries) == {
            (BUCKET_START, *id_1, UsageSummary(total=Decimal(8))),
            (BUCKET_START, *id_2, UsageSummary(total=Decimal(7))),
            (slot_2, *id_3, UsageSummary(total=Decimal(11))),
        }
