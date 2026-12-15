import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pytest_mock import MockerFixture
from redis.exceptions import ResponseError

from polar.meter.aggregation import CountAggregation, UniqueAggregation
from polar.meter.filter import Filter, FilterConjunction
from polar.models import Reducer
from polar.models.reducer import ReducerKind
from polar.redis import Redis
from polar.reducer.redis_store import (
    REDUCER_BUCKET_TTL,
    UNIQUE_REDUCER_BUCKET_TTL,
    add_to_buckets,
    add_to_unique_buckets,
    get_reducer_bucket_key,
    get_unique_bucket_hashes,
)
from polar.reducer.types import BucketId

BUCKET_START = datetime(2026, 10, 7, 12, 5, tzinfo=UTC)


def _make_unique_reducer() -> Reducer:
    return Reducer(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        kind=ReducerKind.usage,
        filter=Filter(conjunction=FilterConjunction.and_, clauses=[]),
        aggregation=UniqueAggregation(property="user_id"),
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
class TestCountBuckets:
    async def test_preserves_ttl_and_counts_across_batches(self, redis: Redis) -> None:
        reducer = Reducer(id=uuid.uuid4(), aggregation=CountAggregation())
        contributions: dict[BucketId, list[Decimal]] = {
            (reducer, BUCKET_START, None, str(i)): [Decimal(1)] * (1 + i % 3)
            for i in range(300)
        }
        keys = [
            get_reducer_bucket_key(reducer.id, BUCKET_START, None, str(i))
            for i in range(300)
        ]
        await add_to_buckets(redis, contributions)
        assert 0 < await redis.ttl(keys[0]) <= REDUCER_BUCKET_TTL.total_seconds()
        await redis.expire(keys[0], 30)
        await add_to_buckets(redis, contributions)
        assert 0 < await redis.ttl(keys[0]) <= 30
        assert [int(value or 0) for value in await redis.mget(keys)] == [
            2 * len(values) for values in contributions.values()
        ]

    async def test_invalid_counter_does_not_skip_other_customers(
        self, redis: Redis
    ) -> None:
        reducer = Reducer(id=uuid.uuid4(), aggregation=CountAggregation())
        broken = get_reducer_bucket_key(reducer.id, BUCKET_START, None, "broken")
        valid = get_reducer_bucket_key(reducer.id, BUCKET_START, None, "valid")
        await redis.set(broken, "invalid")
        with pytest.raises(ResponseError):
            await add_to_buckets(
                redis,
                {
                    (reducer, BUCKET_START, None, "broken"): [Decimal(1)],
                    (reducer, BUCKET_START, None, "valid"): [Decimal(1)],
                },
            )
        assert int(await redis.get(valid) or 0) == 1


@pytest.mark.anyio
class TestUniqueBuckets:
    async def test_adds_deduplicates_and_sets_ttl_once(self, redis: Redis) -> None:
        reducer = _make_unique_reducer()
        bucket_id = (reducer, BUCKET_START, None, "external")
        h1, h2 = uuid.uuid4(), uuid.uuid4()

        await add_to_unique_buckets(redis, {bucket_id: [h1, h1, h2]})
        key = get_reducer_bucket_key(reducer.id, BUCKET_START, None, "external")
        ttl = await redis.ttl(key)
        assert 0 < ttl <= int(UNIQUE_REDUCER_BUCKET_TTL.total_seconds())

        await redis.expire(key, 30)
        h3 = uuid.uuid4()
        await add_to_unique_buckets(redis, {bucket_id: [h2, h3]})
        assert await redis.ttl(key) <= 30

        [hashes] = await get_unique_bucket_hashes(
            redis, reducer.id, [BUCKET_START], [(None, "external")]
        )
        assert hashes == {h1, h2, h3}

    async def test_caps_hashes_across_calls_in_place(
        self, mocker: MockerFixture, redis: Redis
    ) -> None:
        log_warning = mocker.patch("polar.reducer.redis_store.log.warning")
        reducer = _make_unique_reducer()
        bucket_id = (reducer, BUCKET_START, None, "external")
        h1, h2, h3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

        await add_to_unique_buckets(redis, {bucket_id: [h1, h2]}, max_hashes=2)
        [hashes] = await get_unique_bucket_hashes(
            redis, reducer.id, [BUCKET_START], [(None, "external")]
        )
        assert hashes == {h1, h2}
        log_warning.assert_not_called()

        await add_to_unique_buckets(redis, {bucket_id: [h3]}, max_hashes=2)
        [hashes] = await get_unique_bucket_hashes(
            redis, reducer.id, [BUCKET_START], [(None, "external")]
        )
        assert hashes == {h1, h2}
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
        reducer = _make_unique_reducer()
        bucket_id = (reducer, BUCKET_START, None, "external")
        h1, h2, h3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

        await add_to_unique_buckets(
            redis,
            {bucket_id: [h1, h1, h2, h3]},
            max_hashes=2,
        )
        [hashes] = await get_unique_bucket_hashes(
            redis, reducer.id, [BUCKET_START], [(None, "external")]
        )
        assert hashes == {h1, h2}
        log_warning.assert_called_once_with(
            "Unique reducer hot bucket cap reached",
            organization_id=str(reducer.organization_id),
            reducer_id=str(reducer.id),
            max_hashes=2,
        )
