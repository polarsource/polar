import asyncio
import typing

import pytest
from pytest_codspeed import BenchmarkFixture

from polar.outpost.client import Outpost
from polar.outpost.reducer import Reducer
from tests.benchmarks import GRANTS, REDUCER

pytestmark = pytest.mark.benchmark


@pytest.fixture(scope="module")
def reducers() -> list[Reducer]:
    return [REDUCER]


@pytest.fixture(scope="module")
def grants() -> dict[str, typing.Any]:
    return GRANTS


def test_warm_benefit_check(
    benchmark: BenchmarkFixture, loop: asyncio.AbstractEventLoop, outpost: Outpost
) -> None:
    def check() -> bool:
        return loop.run_until_complete(
            outpost.check(external_customer_id="alice", benefit_id="pro")
        )

    assert check()
    benchmark(check)
