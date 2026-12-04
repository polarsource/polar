import asyncio
import datetime
import itertools
import typing

import pytest
from pytest_codspeed import BenchmarkFixture
from redis import Redis

from polar.metering.events import EventInput
from polar.metering.meter import CustomerMeter
from polar.outpost.client import APPLY_SNAPSHOT_SCRIPT, Outpost
from polar.outpost.reducer import Reducer, unique_values
from tests.benchmarks import (
    COLD_UNTIL,
    UNIQUE_REDUCER,
    UNIQUE_VALUE_COUNTS,
    unique_snapshot,
)

pytestmark = pytest.mark.benchmark


@pytest.fixture(scope="module")
def reducers() -> list[Reducer]:
    return [UNIQUE_REDUCER]


# The test Polar answers every customer with one snapshot: each count has its own Outpost.
@pytest.fixture(scope="module", params=UNIQUE_VALUE_COUNTS)
def snapshot(request: pytest.FixtureRequest) -> dict[str, typing.Any]:
    return unique_snapshot(request.param)


def customer_of(count: int) -> str:
    return f"alice-{count}"


def test_warm_unique_meter_read(
    benchmark: BenchmarkFixture,
    loop: asyncio.AbstractEventLoop,
    outpost: Outpost,
    snapshot: dict[str, typing.Any],
) -> None:
    count = snapshot["count"]
    customer = customer_of(count)

    def read() -> CustomerMeter | None:
        return loop.run_until_complete(
            outpost.meter(meter_id=UNIQUE_REDUCER["id"], external_customer_id=customer)
        )

    loop.run_until_complete(outpost.actor(external_customer_id=customer))
    meter = read()
    assert meter is not None and meter.consumed_units == count
    benchmark(read)


def test_apply_unique_snapshot(
    benchmark: BenchmarkFixture, redis_socket: str, snapshot: dict[str, typing.Any]
) -> None:
    count = snapshot["count"]
    key = f"outpost:v1:state:external:bob:visitors-{count}"
    arguments = [COLD_UNTIL, snapshot["version"], count, 0, "", "", "", ""]
    arguments += ["u", *unique_values(snapshot["unique_hashes"])]
    redis = Redis(unix_socket_path=redis_socket)
    sha = redis.script_load(APPLY_SNAPSHOT_SCRIPT)
    redis.evalsha(sha, 1, key, *arguments)
    # The same snapshot again, as every instance gets each of Polar's: the script compares every
    # value and writes only the version.
    benchmark(redis.evalsha, sha, 1, key, *arguments)
    redis.close()


_ids = itertools.count(1)


def test_ingest_one_unique_event(
    benchmark: BenchmarkFixture,
    loop: asyncio.AbstractEventLoop,
    outpost: Outpost,
    snapshot: dict[str, typing.Any],
) -> None:
    customer = customer_of(snapshot["count"])
    timestamp = datetime.datetime.fromtimestamp(COLD_UNTIL / 1_000_000, datetime.UTC)

    def ingest() -> None:
        # Every call brings a new visitor and its own external_id, as production events do.
        sequence = next(_ids)
        event = {
            "name": "visit",
            "external_customer_id": customer,
            "timestamp": timestamp.isoformat(),
            "external_id": f"event-{sequence}",
            "metadata": {"visitor": f"new-{sequence}"},
        }
        loop.run_until_complete(outpost.track(typing.cast(EventInput, event)))

    benchmark(ingest)
