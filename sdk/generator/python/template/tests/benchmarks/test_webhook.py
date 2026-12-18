import asyncio
import datetime
import json
import pathlib
import typing

import pytest
from pytest_codspeed import BenchmarkFixture

from polar.base import deserialize
from polar.outpost.client import Outpost
from polar.outpost.reducer import Reducer
from polar.{{ ir.versions[-1] | format_version }}.webhooks import WebhookPayload
from tests.benchmarks import CREDIT_REDUCER, REDUCER, SNAPSHOT

pytestmark = pytest.mark.benchmark

STATE_WEBHOOKS = json.loads(
    (pathlib.Path(__file__).parents[1] / "outpost" / "state_webhooks.json").read_text()
)
EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.UTC)


@pytest.fixture(scope="module")
def reducers() -> list[Reducer]:
    return [REDUCER, CREDIT_REDUCER]


@pytest.fixture(scope="module")
def snapshot() -> dict[str, typing.Any]:
    return SNAPSHOT


@pytest.fixture(scope="module")
def apply(
    loop: asyncio.AbstractEventLoop, outpost: Outpost
) -> typing.Callable[[int], None]:
    """Applies the webhook with these credits, each newer than the last: an older one
    stops at the version check."""
    data = STATE_WEBHOOKS["event"]["data"]
    event: typing.Any = deserialize(
        {
            **STATE_WEBHOOKS["event"],
            "data": {
                **data,
                "active_meters": [{**STATE_WEBHOOKS["meter"], "credited_units": 0}],
            },
        },
        WebhookPayload,
    )
    version = SNAPSHOT["version"]

    def apply(credited_units: int) -> None:
        nonlocal version
        version += 1
        timestamp = EPOCH + datetime.timedelta(microseconds=version)
        event.timestamp = timestamp.isoformat().replace("+00:00", "Z")
        event.data.active_meters[0].credited_units = credited_units
        loop.run_until_complete(outpost._apply(event))

    loop.run_until_complete(outpost.actor(external_customer_id="alice"))
    loop.run_until_complete(
        outpost.meter(meter_id="meter", external_customer_id="alice")
    )
    # Polar's credit snapshots carry only the sum, as the webhook does.
    apply(SNAPSHOT["sum"])
    meter = loop.run_until_complete(
        outpost.meter(meter_id="meter", external_customer_id="alice")
    )
    assert meter is not None and meter.credited_units == SNAPSHOT["sum"]
    return apply


def test_apply_a_state_webhook_with_the_same_credits(
    benchmark: BenchmarkFixture, apply: typing.Callable[[int], None]
) -> None:
    benchmark(apply, SNAPSHOT["sum"])


def test_apply_a_state_webhook_with_a_new_credit(
    benchmark: BenchmarkFixture, apply: typing.Callable[[int], None]
) -> None:
    credits = iter(range(SNAPSHOT["sum"] + 1, 2**62))
    benchmark(lambda: apply(next(credits)))
