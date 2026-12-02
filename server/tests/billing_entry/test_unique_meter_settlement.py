from collections.abc import AsyncIterator
from datetime import timedelta
from decimal import Decimal

import pytest
import time_machine
from pytest_mock import MockerFixture

from polar.billing_entry.service import billing_entry as billing_entry_service
from polar.billing_interval.repository import BillingIntervalRepository
from polar.billing_interval.service import billing_interval as billing_interval_service
from polar.customer_meter.repository import CustomerMeterRepository
from polar.customer_meter.service import customer_meter as customer_meter_service
from polar.event.repository import EventRepository
from polar.kit.db.postgres import AsyncSessionMaker
from polar.meter.aggregation import CountAggregation, UniqueAggregation
from polar.models import BillingInterval
from polar.models.billing_interval import UsagePolicy
from polar.postgres import AsyncSession
from polar.reducer.service import reducer as reducer_service
from polar.subscription.service import SubscriptionUpdateContext
from polar.subscription.service import subscription as subscription_service
from tests.billing_entry.conftest import DAY, END, START, MeteredCycle
from tests.fixtures.events import stage_event
from tests.fixtures.random_objects import (
    create_meter_cycle_product,
    create_order,
    create_product_price_metered_unit,
)
from tests.reducer.test_service import add_credit, create_reset_event


@pytest.mark.anyio
class TestUniqueMeter:
    async def test_distinct_across_buckets_aliases_and_customer_meter(
        self, cycle: MeteredCycle, mocker: MockerFixture
    ) -> None:
        mocker.patch("polar.customer_meter.service.enqueue_job")
        await cycle.record(seat="A")
        await EventRepository.from_session(cycle.session).move_staged_events(1)
        for seat in ("A", "B"):
            await cycle.record(START + DAY, external=True, seat=seat)

        await customer_meter_service.update_customer(
            cycle.session, cycle.redis, cycle.sub.customer
        )
        assert await cycle.settle() == 400

        await add_credit(
            cycle.save, cycle.session, cycle.sub.customer, cycle.meter, 5, START
        )
        [live] = await reducer_service.get_customer_meter_units(
            cycle.session, cycle.redis, [(cycle.sub.customer, cycle.meter.id)]
        )
        assert live == (None, Decimal(5))

        customer_meter = await CustomerMeterRepository.from_session(
            cycle.session
        ).get_by_customer_and_meter(cycle.sub.customer_id, cycle.meter.id)
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            cycle.session, cycle.redis, [customer_meter]
        )
        assert (
            customer_meter.consumed_units,
            customer_meter.credited_units,
            customer_meter.balance,
        ) == (Decimal(2), 5, Decimal(3))

    @time_machine.travel(END + DAY, tick=False)
    async def test_product_switch_on_meter_cycle(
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

    async def test_product_switch_within_period_deduplicates_per_price_and_period(
        self, cycle: MeteredCycle
    ) -> None:
        price_a = cycle.sub.product.prices[0]
        price_b = await create_product_price_metered_unit(
            cycle.save,
            product=cycle.sub.product,
            meter=cycle.meter,
            unit_amount=Decimal(300),
        )
        [first] = await BillingIntervalRepository.from_session(
            cycle.session
        ).get_by_subscription(cycle.sub.id)
        first.period_end = START + DAY
        await cycle.save(first)
        for price, period_start, period_end in (
            (price_b, START + DAY, START + 2 * DAY),
            (price_a, START + 2 * DAY, None),
        ):
            await cycle.save(
                BillingInterval(
                    organization=cycle.sub.organization,
                    subscription=cycle.sub,
                    customer=cycle.sub.customer,
                    meter=cycle.meter,
                    product_price=price,
                    period_start=period_start,
                    period_end=period_end,
                    usage_policy=UsagePolicy.charge,
                )
            )

        await cycle.record(START, seat="A")
        await cycle.record(START + DAY, seat="A")
        await cycle.record(START + DAY, seat="B")
        await cycle.record(START + 2 * DAY, seat="A")
        await add_credit(
            cycle.save, cycle.session, cycle.sub.customer, cycle.meter, 1, START
        )

        [preview] = (
            await billing_interval_service.get_pending_usage(
                cycle.session, cycle.redis, cycle.sub, period_start=START, cutoff=END
            )
        ).values()
        assert preview.units == Decimal(2)
        assert preview.units_by_price == {
            price_a.id: Decimal(1),
            price_b.id: Decimal(2),
        }

        async with billing_entry_service.create_metered_order_items_from_pending(
            cycle.session, cycle.sub, cutoff=END, period_start=START
        ) as items:
            assert [(item.product_price, item.amount) for item in items] == [
                (price_a, 0),
                (price_b, 600),
            ]
            await create_order(
                cycle.save, customer=cycle.sub.customer, order_items=list(items)
            )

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
        assert await customer_meter_service._get_usage_quantity(
            cycle.session, cycle.sub.customer, cycle.meter, include_staged=True
        ) == Decimal(1)
        assert await cycle.settle(start=reset) == 200

    async def test_preview_mid_slot_start_and_credits(
        self, cycle: MeteredCycle
    ) -> None:
        mid_start = START + timedelta(minutes=2, seconds=17)
        now = START + timedelta(minutes=4)
        [interval] = await BillingIntervalRepository.from_session(
            cycle.session
        ).get_by_subscription(cycle.sub.id)
        interval.period_start = mid_start
        await cycle.save(interval)

        with time_machine.travel(now, tick=False):
            await cycle.record(START + timedelta(minutes=1), seat="before")
            for seat in ("A", "A", "B"):
                await cycle.record(mid_start, seat=seat)
            await add_credit(
                cycle.save,
                cycle.session,
                cycle.sub.customer,
                cycle.meter,
                1,
                mid_start,
            )
            [preview] = (
                await billing_interval_service.get_pending_usage(
                    cycle.session,
                    cycle.redis,
                    cycle.sub,
                    period_start=mid_start,
                    cutoff=now,
                )
            ).values()
            assert (preview.units, preview.credited_units) == (Decimal(2), Decimal(1))
            assert await cycle.settle(start=mid_start, end=now) == 200

            [after_settle] = (
                await billing_interval_service.get_pending_usage(
                    cycle.session,
                    cycle.redis,
                    cycle.sub,
                    period_start=mid_start,
                    cutoff=now,
                )
            ).values()
            assert after_settle.units == Decimal(0)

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
