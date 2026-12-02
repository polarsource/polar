from collections.abc import AsyncIterator
from decimal import Decimal

import pytest
import time_machine
from pytest_mock import MockerFixture

from polar.billing_interval.service import billing_interval as billing_interval_service
from polar.event.repository import EventRepository
from polar.kit.db.postgres import AsyncSessionMaker
from polar.meter.aggregation import CountAggregation, UniqueAggregation
from polar.postgres import AsyncSession
from polar.reducer.service import reducer as reducer_service
from polar.subscription.service import SubscriptionUpdateContext
from polar.subscription.service import subscription as subscription_service
from tests.billing_entry.conftest import DAY, END, START, MeteredCycle
from tests.fixtures.events import stage_event
from tests.fixtures.random_objects import create_meter_cycle_product
from tests.reducer.test_service import add_credit, create_reset_event


@pytest.mark.anyio
class TestUniqueMeter:
    async def test_distinct_across_buckets_and_aliases(
        self, cycle: MeteredCycle
    ) -> None:
        await cycle.record(seat="A")
        await EventRepository.from_session(cycle.session).move_staged_events(1)
        for seat in ("A", "B"):
            await cycle.record(START + DAY, external=True, seat=seat)
        [live] = await reducer_service.get_customer_meter_units(
            cycle.session, cycle.redis, [(cycle.sub.customer, cycle.meter.id)]
        )
        assert live[0] == 2
        assert await cycle.settle() == 400

    @time_machine.travel(END + DAY, tick=False)
    async def test_unique_meter_bills_once_per_price_run_across_product_switch(
        self, cycle: MeteredCycle, mocker: MockerFixture
    ) -> None:
        enqueue = mocker.patch("polar.subscription.service.enqueue_job")
        sub = cycle.sub
        outgoing = sub.product
        incoming = await create_meter_cycle_product(
            cycle.save, cycle.meter, Decimal(300)
        )
        switch = START + DAY
        await cycle.record(seat="A")
        with time_machine.travel(switch, tick=False):
            async with SubscriptionUpdateContext(
                cycle.session, sub, subscription_service
            ) as ctx:
                await subscription_service.update_product(
                    cycle.session, ctx, sub, product_id=incoming.id
                )
        enqueue.assert_any_call(
            "order.create_meter_cycle_order",
            sub.id,
            switch.isoformat(),
            [outgoing.prices[0].id],
            outgoing.id,
            period_start=START.isoformat(),
        )
        await cycle.record(switch, seat="A")
        charges = (
            await cycle.settle(end=switch, product=outgoing),
            await cycle.settle(start=switch),
        )
        assert charges == (200, 300)
        assert charges[0] + charges[1] == 500

    async def test_json_null_counts_once_and_missing_property_is_ignored(
        self, cycle: MeteredCycle
    ) -> None:
        await cycle.record()
        assert await cycle.settle() is None
        await cycle.record(seat=None)
        await cycle.record(seat=None)
        assert await cycle.settle() == 200

    async def test_reset_starts_a_new_count(self, cycle: MeteredCycle) -> None:
        await cycle.record(seat="A")
        reset = START + DAY
        assert await cycle.settle(end=reset) == 200
        await create_reset_event(cycle.save, cycle.sub.customer, cycle.meter, reset)
        await cycle.record(seat="late")
        await cycle.record(reset, seat="A")
        assert await cycle.settle(start=reset) == 200

    async def test_credit_applies_once_to_the_preview_and_invoice(
        self, cycle: MeteredCycle
    ) -> None:
        for seat in ("A", "A", "B"):
            await cycle.record(seat=seat)
        await add_credit(
            cycle.save, cycle.session, cycle.sub.customer, cycle.meter, 1, START
        )
        [preview] = (
            await billing_interval_service.get_pending_usage(
                cycle.session, cycle.redis, cycle.sub, period_start=START, cutoff=END
            )
        ).values()
        assert (preview.units, preview.credited_units) == (Decimal(2), Decimal(1))
        assert await cycle.settle() == 200

    async def test_late_event_after_settlement_without_reset(
        self, cycle: MeteredCycle
    ) -> None:
        assert await cycle.settle() is None
        for _ in range(2):
            await cycle.record(seat="A")
            assert await cycle.settle() == 200
            assert await cycle.settle() is None


@pytest.mark.anyio
class TestInFlightUsage:
    @pytest.fixture
    async def session(
        self, isolated_sessionmaker: AsyncSessionMaker
    ) -> AsyncIterator[AsyncSession]:
        async with isolated_sessionmaker() as session:
            yield session

    @pytest.mark.parametrize(
        ("cycle", "next_amount"),
        [(UniqueAggregation(property="seat"), None), (CountAggregation(), 200)],
        indirect=["cycle"],
        ids=["unique", "count-control"],
    )
    async def test_unique_event_racing_a_seal_is_not_billed_known_gap(
        self,
        cycle: MeteredCycle,
        isolated_sessionmaker: AsyncSessionMaker,
        next_amount: int | None,
    ) -> None:
        await cycle.record(seat="A")
        await cycle.session.commit()
        async with isolated_sessionmaker() as ingest:
            event = await stage_event(
                ingest,
                cycle.sub.organization_id,
                START,
                {"seat": "B"},
                customer_id=cycle.sub.customer_id,
            )
            assert await cycle.settle() == 200
            await cycle.session.commit()
            await reducer_service.rollup(
                ingest, cycle.redis, cycle.sub.organization_id, [event]
            )
            await ingest.commit()
        # The pre-seal ingest timestamp assigns B to the billed generation for unique reads.
        assert await cycle.settle(END, END + DAY) == next_amount
