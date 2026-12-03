import uuid
from datetime import UTC, datetime

import pytest

from polar.meter.aggregation import UniqueAggregation
from polar.meter.filter import Filter, FilterConjunction
from polar.models import Reducer
from polar.models.reducer import ReducerKind
from polar.redis import Redis
from polar.reducer.redis_store import (
    UNIQUE_REDUCER_BUCKET_TTL,
    add_to_unique_buckets,
    get_reducer_bucket_key,
    get_unique_bucket_hashes,
)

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

        [(hashes, overflowed)] = await get_unique_bucket_hashes(
            redis, reducer.id, [BUCKET_START], [(None, "external")]
        )
        assert overflowed is False
        assert hashes == {h1, h2, h3}

    async def test_overflow_across_calls_sets_sentinel(self, redis: Redis) -> None:
        reducer = _make_unique_reducer()
        bucket_id = (reducer, BUCKET_START, None, "external")
        h1, h2, h3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

        await add_to_unique_buckets(redis, {bucket_id: [h1, h2]}, max_hashes=2)
        [(hashes, overflowed)] = await get_unique_bucket_hashes(
            redis, reducer.id, [BUCKET_START], [(None, "external")]
        )
        assert overflowed is False
        assert hashes == {h1, h2}

        await add_to_unique_buckets(redis, {bucket_id: [h3]}, max_hashes=2)
        [(hashes, overflowed)] = await get_unique_bucket_hashes(
            redis, reducer.id, [BUCKET_START], [(None, "external")]
        )
        assert overflowed is True
        assert hashes == set()

        await add_to_unique_buckets(redis, {bucket_id: [uuid.uuid4()]}, max_hashes=2)
        [(hashes, overflowed)] = await get_unique_bucket_hashes(
            redis, reducer.id, [BUCKET_START], [(None, "external")]
        )
        assert overflowed is True
        assert hashes == set()

    async def test_overflow_in_single_batch_sets_sentinel(self, redis: Redis) -> None:
        reducer = _make_unique_reducer()
        bucket_id = (reducer, BUCKET_START, None, "external")

        await add_to_unique_buckets(
            redis,
            {bucket_id: [uuid.uuid4(), uuid.uuid4(), uuid.uuid4()]},
            max_hashes=2,
        )
        [(hashes, overflowed)] = await get_unique_bucket_hashes(
            redis, reducer.id, [BUCKET_START], [(None, "external")]
        )
        assert overflowed is True
        assert hashes == set()
