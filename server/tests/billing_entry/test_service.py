import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pytest_mock import MockerFixture

from polar.billing_entry.service import ReducerUsageAlreadyBilled
from polar.billing_entry.service import billing_entry as billing_entry_service
from polar.billing_interval.repository import BillingIntervalRepository
from polar.billing_interval.service import billing_interval as billing_interval_service
from polar.billing_interval.types import MeterCharge, MeterChargeLine
from polar.enums import SubscriptionProrationBehavior, SubscriptionRecurringInterval
from polar.event.system import SystemEvent
from polar.kit.utils import utc_now
from polar.meter.aggregation import (
    AggregationFunction,
    PropertyAggregation,
)
from polar.meter.filter import Filter, FilterConjunction
from polar.models import (
    BillingEntry,
    BillingInterval,
    Customer,
    Meter,
    Order,
    OrderItem,
    Organization,
    Product,
    ProductPrice,
    ProductPriceSeatUnit,
    ReducerBucket,
    Subscription,
)
from polar.models.billing_entry import BillingEntryDirection, BillingEntryType
from polar.models.billing_interval import UsagePolicy
from polar.models.event import EventSource
from polar.models.product_price import (
    ProductPriceMeteredTiers,
    ProductPriceMeteredUnit,
)
from polar.models.reducer import ReducerKind
from polar.postgres import AsyncSession
from polar.product.guard import (
    StaticPrice,
    is_custom_price,
    is_fixed_price,
    is_metered_price,
    is_seat_price,
)
from polar.product.tiers import Tier, Tiers, TierType
from polar.redis import Redis
from polar.reducer.repository import ReducerRepository
from polar.reducer.service import reducer as reducer_service
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_event,
    create_meter,
    create_order,
    create_product,
    create_product_price_fixed,
    create_product_price_metered_tiers,
    create_product_price_metered_unit,
    create_subscription_with_seats,
)


@pytest.fixture
async def meter(save_fixture: SaveFixture, organization: Organization) -> Meter:
    return await create_meter(
        save_fixture,
        filter=Filter(conjunction=FilterConjunction.and_, clauses=[]),
        aggregation=PropertyAggregation(
            func=AggregationFunction.sum, property="tokens"
        ),
        organization=organization,
    )


@pytest.fixture
async def product_metered_unit(
    save_fixture: SaveFixture, meter: Meter, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[(meter, Decimal(100), None, "usd")],
    )


async def create_graduated_metered_product(
    save_fixture: SaveFixture,
    *,
    organization: Organization,
    meter: Meter,
    cap_amount: int | None = None,
) -> Product:
    """20 units at 100, then 50 each."""
    product = await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[],
    )
    price = await create_product_price_metered_tiers(
        save_fixture,
        product=product,
        meter=meter,
        cap_amount=cap_amount,
        tiers=Tiers.model_validate(
            {
                "type": TierType.graduated,
                "tiers": [
                    {"bound": 20, "unit_amount": "100"},
                    {"bound": None, "unit_amount": "50"},
                ],
            }
        ),
    )
    product.prices.append(price)
    product.all_prices.append(price)
    return product


@pytest.fixture
async def metered_subscription(
    save_fixture: SaveFixture, customer: Customer, product_metered_unit: Product
) -> Subscription:
    return await create_active_subscription(
        save_fixture, customer=customer, product=product_metered_unit
    )


@pytest.fixture
async def order(
    save_fixture: SaveFixture,
    customer: Customer,
    product_metered_unit: Product,
    metered_subscription: Subscription,
) -> Order:
    return await create_order(
        save_fixture,
        product=product_metered_unit,
        customer=customer,
        subscription=metered_subscription,
    )


async def create_metered_event_billing_entry(
    save_fixture: SaveFixture,
    *,
    customer: Customer,
    price: ProductPrice,
    subscription: Subscription,
    tokens: int,
    pending: bool = True,
    order: Order | None = None,
    metadata_key: str = "tokens",
) -> BillingEntry:
    event = await create_event(
        save_fixture,
        organization=customer.organization,
        customer=customer,
        metadata={metadata_key: tokens},
    )
    billing_entry = BillingEntry(
        start_timestamp=event.timestamp,
        end_timestamp=event.timestamp,
        type=BillingEntryType.metered,
        direction=BillingEntryDirection.debit,
        customer=customer,
        product_price=price,
        subscription=subscription,
        event=event,
    )
    if not pending:
        assert order is not None, "Order must be provided if not pending"
        order_item = OrderItem(
            label="",
            amount=100,
            net_amount=100,
            tax_amount=0,
            product_price=price,
        )
        order.items.append(order_item)
        await save_fixture(order)
        billing_entry.order_item = order_item

    await save_fixture(billing_entry)
    return billing_entry


async def create_static_price_billing_entry(
    save_fixture: SaveFixture,
    *,
    type: BillingEntryType = BillingEntryType.cycle,
    customer: Customer,
    price: StaticPrice,
    subscription: Subscription,
    pending: bool = True,
    order: Order | None = None,
) -> BillingEntry:
    amount = 0
    if is_fixed_price(price):
        amount = price.price_amount
    elif is_seat_price(price):
        assert subscription.seats is not None
        amount = price.calculate_amount(subscription.seats)
    elif is_custom_price(price):
        raise NotImplementedError()

    event = await create_event(
        save_fixture,
        source=EventSource.system,
        name=SystemEvent.subscription_cycled,
        organization=customer.organization,
        customer=customer,
        metadata={"subscription_id": str(subscription.id)},
    )
    billing_entry = BillingEntry(
        start_timestamp=subscription.current_period_start,
        end_timestamp=subscription.current_period_end,
        type=type,
        direction=BillingEntryDirection.debit,
        customer=customer,
        product_price=price,
        subscription=subscription,
        event=event,
        amount=amount,
        currency=subscription.currency,
    )
    if not pending:
        assert order is not None, "Order must be provided if not pending"
        order_item = OrderItem(
            label="",
            amount=amount,
            net_amount=amount,
            tax_amount=0,
            product_price=price,
        )
        order.items.append(order_item)
        await save_fixture(order)
        billing_entry.order_item = order_item

    await save_fixture(billing_entry)
    return billing_entry


async def create_seat_change_billing_entry(
    save_fixture: SaveFixture,
    *,
    type: BillingEntryType = BillingEntryType.subscription_seats_increase,
    customer: Customer,
    price: ProductPriceSeatUnit,
    subscription: Subscription,
    amount: int,
    new_seats: int = 11,
    pending: bool = True,
    order: Order | None = None,
) -> BillingEntry:
    event = await create_event(
        save_fixture,
        source=EventSource.system,
        name=SystemEvent.subscription_seats_updated,
        organization=customer.organization,
        customer=customer,
        metadata={
            "subscription_id": str(subscription.id),
            "old_seats": subscription.seats,
            "new_seats": new_seats,
            "proration_behavior": SubscriptionProrationBehavior.invoice,
        },
    )
    billing_entry = BillingEntry(
        start_timestamp=subscription.current_period_start,
        end_timestamp=subscription.current_period_end,
        type=type,
        direction=BillingEntryDirection.debit,
        customer=customer,
        product_price=price,
        subscription=subscription,
        event=event,
        amount=amount,
        currency=subscription.currency,
    )
    if not pending:
        assert order is not None, "Order must be provided if not pending"
        order_item = OrderItem(
            label="",
            amount=amount,
            net_amount=amount,
            tax_amount=0,
            product_price=price,
        )
        order.items.append(order_item)
        await save_fixture(order)
        billing_entry.order_item = order_item

    await save_fixture(billing_entry)
    return billing_entry


@pytest.mark.anyio
class TestCreateOrderItemsFromPending:
    @pytest.mark.parametrize(
        ("entry_type", "new_seats", "expected_transition"),
        [
            (BillingEntryType.subscription_seats_increase, 14, "10 → 14 seats"),
            (BillingEntryType.subscription_seats_decrease, 6, "10 → 6 seats"),
        ],
    )
    async def test_proration_seat_items(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        entry_type: BillingEntryType,
        new_seats: int,
        expected_transition: str,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 10_00, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture, product=product, customer=customer, seats=10
        )
        price = product.prices[0]
        assert is_seat_price(price)

        entry = await create_seat_change_billing_entry(
            save_fixture,
            type=entry_type,
            customer=customer,
            price=price,
            subscription=subscription,
            amount=50_00,
            new_seats=new_seats,
        )

        async with billing_entry_service.create_order_items_from_pending(
            session, subscription
        ) as order_items:
            assert len(order_items) == 1

            order_item = order_items[0]
            assert order_item.amount == 50_00
            assert order_item.proration is True
            assert order_item.start_timestamp == entry.start_timestamp
            assert order_item.end_timestamp == entry.end_timestamp

            # Seat-change prorations charge a delta, not the full seat amount.
            # The label shows the seat transition (old → new), read from the
            # event metadata, so the prorated amount is explained rather than a
            # single total seat count that wouldn't reconcile with it.
            assert product.name in order_item.label
            assert expected_transition in order_item.label

            await create_order(
                save_fixture,
                customer=customer,
                order_items=list(order_items),
            )

        await session.refresh(entry)
        assert entry.order_item_id == order_item.id

    async def test_static_price(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        product: Product,
        order: Order,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        price = product.prices[0]
        assert is_fixed_price(price)

        entries = [
            await create_static_price_billing_entry(
                save_fixture,
                customer=customer,
                price=price,
                subscription=subscription,
                pending=False,
                order=order,
            ),
            await create_static_price_billing_entry(
                save_fixture,
                customer=customer,
                price=price,
                subscription=subscription,
                pending=True,
            ),
            await create_static_price_billing_entry(
                save_fixture,
                type=BillingEntryType.proration,
                customer=customer,
                price=price,
                subscription=subscription,
                pending=True,
            ),
        ]

        entries[1].start_timestamp -= timedelta(days=2)
        entries[2].start_timestamp -= timedelta(days=1)
        await save_fixture(entries[1])
        await save_fixture(entries[2])

        async with billing_entry_service.create_order_items_from_pending(
            session, subscription
        ) as order_items:
            assert len(order_items) == 2

            order_item_1 = order_items[0]
            assert product.name in order_item_1.label
            assert order_item_1.proration is False
            assert order_item_1.start_timestamp == entries[1].start_timestamp
            assert order_item_1.end_timestamp == entries[1].end_timestamp

            order_item_2 = order_items[1]
            assert product.name in order_item_2.label
            assert order_item_2.proration is True
            assert order_item_2.start_timestamp == entries[2].start_timestamp
            assert order_item_2.end_timestamp == entries[2].end_timestamp

            # Fixed-only product: no seats qualifier should appear.
            assert "seat" not in order_item_1.label
            assert "seat" not in order_item_2.label

            order = await create_order(
                save_fixture,
                customer=customer,
                order_items=list(order_items),
            )

        await session.refresh(entries[1])
        assert entries[1].order_item_id == order_item_1.id

        await session.refresh(entries[2])
        assert entries[2].order_item_id == order_item_2.id

    async def test_static_entry_created_after_cutoff_is_included(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        product: Product,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        price = product.prices[0]
        assert is_fixed_price(price)
        cutoff = subscription.current_period_start
        entry = await create_static_price_billing_entry(
            save_fixture,
            customer=customer,
            price=price,
            subscription=subscription,
        )
        entry.created_at = cutoff + timedelta(seconds=1)
        await save_fixture(entry)

        async with billing_entry_service.create_order_items_from_pending(
            session, subscription, cutoff=cutoff
        ) as order_items:
            assert len(order_items) == 1
            order_item = order_items[0]
            await create_order(
                save_fixture,
                customer=customer,
                order_items=list(order_items),
            )

        await session.refresh(entry)
        assert entry.order_item_id == order_item.id

    async def test_static_entry_alongside_metered_entries(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        meter: Meter,
    ) -> None:
        # The static line-item query must find the (few) pending static entries
        # even when they are outnumbered by pending metered entries — the
        # high-volume shape that was timing out in production.
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(1000, "usd"), (meter, Decimal(100), None, "usd")],
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        static_price = product.prices[0]
        metered_price = product.prices[1]
        assert is_fixed_price(static_price)
        assert is_metered_price(metered_price)

        for tokens in (20, 30):
            await create_metered_event_billing_entry(
                save_fixture,
                customer=customer,
                price=metered_price,
                subscription=subscription,
                tokens=tokens,
            )
        static_entry = await create_static_price_billing_entry(
            save_fixture,
            customer=customer,
            price=static_price,
            subscription=subscription,
            pending=True,
        )

        async with billing_entry_service.create_order_items_from_pending(
            session, subscription
        ) as order_items:
            [static_item] = order_items
            assert static_item.product_price == static_price
            assert static_item.amount == static_price.price_amount
            assert static_item.proration is False
            assert product.name in static_item.label

            await create_order(
                save_fixture,
                customer=customer,
                order_items=list(order_items),
            )

        await session.refresh(static_entry)
        assert static_entry.order_item_id == static_item.id


REDUCER_CUTOFF = datetime(2026, 10, 7, 12, tzinfo=UTC)


async def create_reducer_usage(
    save_fixture: SaveFixture,
    session: AsyncSession,
    subscription: Subscription,
    price: ProductPrice,
    meter: Meter,
    *,
    tokens: int | Decimal,
) -> ReducerBucket:
    """`tokens` of usage the subscription owns, in a bucket before REDUCER_CUTOFF."""
    organization = subscription.customer.organization
    reducer = await reducer_service.sync_meter(session, meter)
    start = REDUCER_CUTOFF - timedelta(hours=1)
    await save_fixture(
        BillingInterval(
            organization=organization,
            subscription=subscription,
            customer=subscription.customer,
            meter=meter,
            product_price=price,
            period_start=start,
            usage_policy=UsagePolicy.charge,
        )
    )
    bucket = ReducerBucket(
        organization=organization,
        reducer=reducer,
        customer=subscription.customer,
        bucket_start=start,
        bucket_end=start + timedelta(minutes=5),
        count=1,
        sum=Decimal(tokens),
        min=Decimal(tokens),
        max=Decimal(tokens),
    )
    await save_fixture(bucket)
    return bucket


async def create_legacy_usage_billing_entry(
    save_fixture: SaveFixture,
    session: AsyncSession,
    *,
    customer: Customer,
    price: ProductPrice,
    subscription: Subscription,
    timestamp: datetime,
    tokens: int,
    bucket_billed: bool = True,
) -> BillingEntry:
    """A pending legacy entry for an event at `timestamp`, the start of its
    bucket, billed by an earlier order unless `bucket_billed` is False."""
    event = await create_event(
        save_fixture,
        organization=customer.organization,
        customer=customer,
        timestamp=timestamp,
        metadata={"tokens": tokens},
    )
    assert is_metered_price(price)
    reducer = await ReducerRepository.from_session(session).get_by_meter_and_kind(
        price.meter_id, ReducerKind.usage
    )
    billed_at = utc_now() if bucket_billed else None
    await save_fixture(
        ReducerBucket(
            organization=customer.organization,
            reducer=reducer,
            customer=customer,
            bucket_start=timestamp,
            bucket_end=timestamp + timedelta(minutes=5),
            count=1,
            sum=Decimal(tokens),
            min=Decimal(tokens),
            max=Decimal(tokens),
            sealed_at=billed_at,
            billed_at=billed_at,
            order=await create_order(save_fixture, customer=customer)
            if bucket_billed
            else None,
        )
    )
    entry = BillingEntry(
        start_timestamp=timestamp,
        end_timestamp=timestamp,
        type=BillingEntryType.metered,
        direction=BillingEntryDirection.debit,
        customer=customer,
        product_price=price,
        subscription=subscription,
        event=event,
    )
    await save_fixture(entry)
    return entry


@pytest.mark.anyio
class TestCreateOrderItemsFromReducers:
    async def test_bills_reducer_usage_and_static_entries(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        price = product_metered_unit.prices[0]
        bucket = await create_reducer_usage(
            save_fixture, session, metered_subscription, price, meter, tokens=20
        )
        pending_metered_entry = await create_metered_event_billing_entry(
            save_fixture,
            customer=customer,
            price=price,
            subscription=metered_subscription,
            tokens=99,
        )
        static_price = await create_product_price_fixed(
            save_fixture, product=product_metered_unit, amount=10_00
        )
        static_entry = await create_static_price_billing_entry(
            save_fixture,
            customer=customer,
            price=static_price,
            subscription=metered_subscription,
        )

        async with billing_entry_service.create_order_items_from_pending(
            session, metered_subscription, reducer_cutoff=REDUCER_CUTOFF
        ) as order_items:
            static_item, metered_item = order_items
            assert static_item.amount == 10_00
            assert meter.name in metered_item.label
            assert metered_item.amount == 20_00
            assert metered_item.product_price == price

            order = await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

        await session.refresh(bucket)
        assert bucket.order_id == order.id
        assert bucket.billed_at is not None
        await session.refresh(static_entry)
        assert static_entry.order_item_id == static_item.id
        await session.refresh(pending_metered_entry)
        assert pending_metered_entry.order_item_id == metered_item.id

    async def test_bills_legacy_usage_pending_before_the_period_once(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        price = product_metered_unit.prices[0]
        await create_reducer_usage(
            save_fixture, session, metered_subscription, price, meter, tokens=20
        )
        period_start = REDUCER_CUTOFF - timedelta(hours=1)
        legacy_entry = await create_legacy_usage_billing_entry(
            save_fixture,
            session,
            customer=customer,
            price=price,
            subscription=metered_subscription,
            timestamp=period_start - timedelta(minutes=5),
            tokens=3,
        )
        period_entry = await create_legacy_usage_billing_entry(
            save_fixture,
            session,
            customer=customer,
            price=price,
            subscription=metered_subscription,
            timestamp=period_start + timedelta(minutes=10),
            tokens=99,
        )

        async with billing_entry_service.create_order_items_from_pending(
            session,
            metered_subscription,
            reducer_cutoff=REDUCER_CUTOFF,
            period_start=period_start,
        ) as order_items:
            metered_item, legacy_item = order_items
            assert metered_item.amount == 20_00
            assert legacy_item.amount == 3_00
            assert legacy_item.product_price == price
            assert "3 consumed units from the previous period" in legacy_item.label
            await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

        await session.refresh(legacy_entry)
        assert legacy_entry.order_item_id == legacy_item.id
        await session.refresh(period_entry)
        assert period_entry.order_item_id == metered_item.id

        async with billing_entry_service.create_order_items_from_pending(
            session,
            metered_subscription,
            reducer_cutoff=REDUCER_CUTOFF + timedelta(hours=1),
            period_start=REDUCER_CUTOFF,
        ) as order_items:
            assert order_items == []

    async def test_bills_late_usage_in_an_unbilled_bucket_once(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        price = product_metered_unit.prices[0]
        await create_reducer_usage(
            save_fixture, session, metered_subscription, price, meter, tokens=20
        )
        period_start = REDUCER_CUTOFF - timedelta(hours=1)
        (interval,) = await BillingIntervalRepository.from_session(
            session
        ).get_by_subscription(metered_subscription.id)
        interval.period_start = period_start - timedelta(hours=1)
        await save_fixture(interval)
        late_entry = await create_legacy_usage_billing_entry(
            save_fixture,
            session,
            customer=customer,
            price=price,
            subscription=metered_subscription,
            timestamp=period_start - timedelta(minutes=5),
            tokens=3,
            bucket_billed=False,
        )

        async with billing_entry_service.create_order_items_from_pending(
            session,
            metered_subscription,
            reducer_cutoff=REDUCER_CUTOFF,
            period_start=period_start,
        ) as order_items:
            (metered_item,) = order_items
            assert metered_item.amount == 23_00
            await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

        await session.refresh(late_entry)
        assert late_entry.order_item_id == metered_item.id

    async def test_bills_late_and_carried_over_usage_on_the_same_meter(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        price = product_metered_unit.prices[0]
        await create_reducer_usage(
            save_fixture, session, metered_subscription, price, meter, tokens=20
        )
        period_start = REDUCER_CUTOFF - timedelta(hours=1)
        (interval,) = await BillingIntervalRepository.from_session(
            session
        ).get_by_subscription(metered_subscription.id)
        interval.period_start = period_start - timedelta(hours=1)
        await save_fixture(interval)
        carried_over_entry = await create_legacy_usage_billing_entry(
            save_fixture,
            session,
            customer=customer,
            price=price,
            subscription=metered_subscription,
            timestamp=period_start - timedelta(minutes=10),
            tokens=3,
        )
        late_entry = await create_legacy_usage_billing_entry(
            save_fixture,
            session,
            customer=customer,
            price=price,
            subscription=metered_subscription,
            timestamp=period_start - timedelta(minutes=5),
            tokens=4,
            bucket_billed=False,
        )

        async with billing_entry_service.create_order_items_from_pending(
            session,
            metered_subscription,
            reducer_cutoff=REDUCER_CUTOFF,
            period_start=period_start,
        ) as order_items:
            metered_item, legacy_item = order_items
            assert metered_item.amount == 24_00
            assert legacy_item.amount == 3_00
            assert "3 consumed units from the previous period" in legacy_item.label
            await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

        await session.refresh(carried_over_entry)
        assert carried_over_entry.order_item_id == legacy_item.id
        await session.refresh(late_entry)
        assert late_entry.order_item_id is not None

    async def test_charges_legacy_usage_what_it_adds_to_the_charge(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        price = product_metered_unit.prices[0]
        bucket = await create_reducer_usage(
            save_fixture, session, metered_subscription, price, meter, tokens=20
        )
        credit_reducer = await ReducerRepository.from_session(
            session
        ).get_by_meter_and_kind(meter.id, ReducerKind.credit)
        await save_fixture(
            ReducerBucket(
                organization=customer.organization,
                reducer=credit_reducer,
                customer=customer,
                bucket_start=bucket.bucket_start,
                bucket_end=bucket.bucket_end,
                count=1,
                sum=Decimal(22),
                min=Decimal(22),
                max=Decimal(22),
            )
        )
        period_start = REDUCER_CUTOFF - timedelta(hours=1)
        await create_legacy_usage_billing_entry(
            save_fixture,
            session,
            customer=customer,
            price=price,
            subscription=metered_subscription,
            timestamp=period_start - timedelta(minutes=5),
            tokens=3,
        )

        async with billing_entry_service.create_order_items_from_pending(
            session,
            metered_subscription,
            reducer_cutoff=REDUCER_CUTOFF,
            period_start=period_start,
        ) as order_items:
            assert [item.amount for item in order_items] == [0, 1_00]
            await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

    async def test_legacy_usage_reaching_a_cheaper_volume_tier_is_negative(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        price = await create_product_price_metered_tiers(
            save_fixture,
            product=product_metered_unit,
            meter=meter,
            tiers=Tiers.model_validate(
                {
                    "type": TierType.volume,
                    "tiers": [
                        {"bound": 20, "unit_amount": "100"},
                        {"bound": None, "unit_amount": "50"},
                    ],
                }
            ),
        )
        await create_reducer_usage(
            save_fixture, session, metered_subscription, price, meter, tokens=19
        )
        period_start = REDUCER_CUTOFF - timedelta(hours=1)
        await create_legacy_usage_billing_entry(
            save_fixture,
            session,
            customer=customer,
            price=price,
            subscription=metered_subscription,
            timestamp=period_start - timedelta(minutes=5),
            tokens=3,
        )

        async with billing_entry_service.create_order_items_from_pending(
            session,
            metered_subscription,
            reducer_cutoff=REDUCER_CUTOFF,
            period_start=period_start,
        ) as order_items:
            # 19 units at 1.00 alone, 22 units at 0.50 together.
            assert [item.amount for item in order_items] == [19_00, -8_00]
            await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

    async def test_legacy_usage_without_reducer_usage_is_the_only_item(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        price = product_metered_unit.prices[0]
        await create_reducer_usage(
            save_fixture, session, metered_subscription, price, meter, tokens=0
        )
        period_start = REDUCER_CUTOFF - timedelta(hours=1)
        legacy_entry = await create_legacy_usage_billing_entry(
            save_fixture,
            session,
            customer=customer,
            price=price,
            subscription=metered_subscription,
            timestamp=period_start - timedelta(minutes=5),
            tokens=3,
        )
        period_entry = await create_legacy_usage_billing_entry(
            save_fixture,
            session,
            customer=customer,
            price=price,
            subscription=metered_subscription,
            timestamp=period_start + timedelta(minutes=10),
            tokens=0,
        )

        async with billing_entry_service.create_order_items_from_pending(
            session,
            metered_subscription,
            reducer_cutoff=REDUCER_CUTOFF,
            period_start=period_start,
        ) as order_items:
            (legacy_item,) = order_items
            assert legacy_item.amount == 3_00
            await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

        await session.refresh(legacy_entry)
        assert legacy_entry.order_item_id == legacy_item.id
        await session.refresh(period_entry)
        assert period_entry.order_item_id is None

    async def test_charges_legacy_usage_oldest_price_first(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        price = product_metered_unit.prices[0]
        await create_reducer_usage(
            save_fixture, session, metered_subscription, price, meter, tokens=20
        )
        period_start = REDUCER_CUTOFF - timedelta(hours=1)
        legacy_prices = []
        for minutes, unit_amount in ((10, 200), (5, 300)):
            legacy_price = await create_product_price_metered_unit(
                save_fixture,
                product=product_metered_unit,
                meter=meter,
                unit_amount=Decimal(unit_amount),
            )
            await create_legacy_usage_billing_entry(
                save_fixture,
                session,
                customer=customer,
                price=legacy_price,
                subscription=metered_subscription,
                timestamp=period_start - timedelta(minutes=minutes),
                tokens=1,
            )
            legacy_prices.append(legacy_price)

        async with billing_entry_service.create_order_items_from_pending(
            session,
            metered_subscription,
            reducer_cutoff=REDUCER_CUTOFF,
            period_start=period_start,
        ) as order_items:
            assert [(item.product_price, item.amount) for item in order_items] == [
                (price, 20_00),
                (legacy_prices[0], 2_00),
                (legacy_prices[1], 3_00),
            ]
            await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

    async def test_charges_usage_at_the_price_of_its_interval(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        old_price = product_metered_unit.prices[0]
        first_bucket = await create_reducer_usage(
            save_fixture,
            session,
            metered_subscription,
            old_price,
            meter,
            tokens=Decimal("19.5"),
        )
        changed_at = REDUCER_CUTOFF - timedelta(minutes=30)
        (old_interval,) = await BillingIntervalRepository.from_session(
            session
        ).get_by_subscription(metered_subscription.id)
        old_interval.period_end = changed_at
        await save_fixture(old_interval)
        new_price = await create_product_price_metered_unit(
            save_fixture,
            product=product_metered_unit,
            meter=meter,
            unit_amount=Decimal(300),
        )
        await save_fixture(
            BillingInterval(
                organization=customer.organization,
                subscription=metered_subscription,
                customer=customer,
                meter=meter,
                product_price=new_price,
                period_start=changed_at,
                usage_policy=UsagePolicy.charge,
            )
        )
        credit_reducer = await ReducerRepository.from_session(
            session
        ).get_by_meter_and_kind(meter.id, ReducerKind.credit)
        for reducer, bucket_start, units in (
            (first_bucket.reducer, changed_at, 5),
            (credit_reducer, first_bucket.bucket_start, 22),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=customer.organization,
                    reducer=reducer,
                    customer=customer,
                    bucket_start=bucket_start,
                    bucket_end=bucket_start + timedelta(minutes=5),
                    count=1,
                    sum=Decimal(units),
                    min=Decimal(units),
                    max=Decimal(units),
                )
            )

        async with billing_entry_service.create_order_items_from_pending(
            session, metered_subscription, reducer_cutoff=REDUCER_CUTOFF
        ) as order_items:
            assert [(item.product_price, item.amount) for item in order_items] == [
                (old_price, 0),
                (new_price, 7_50),
            ]
            await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

    async def test_bills_a_meter_the_subscription_no_longer_has_a_price_for(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        price = product_metered_unit.prices[0]
        await create_reducer_usage(
            save_fixture, session, metered_subscription, price, meter, tokens=20
        )
        metered_subscription.subscription_product_prices = []
        await save_fixture(metered_subscription)

        async with billing_entry_service.create_order_items_from_pending(
            session, metered_subscription, reducer_cutoff=REDUCER_CUTOFF
        ) as order_items:
            assert [(item.product_price, item.amount) for item in order_items] == [
                (price, 20_00)
            ]
            await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

    @pytest.mark.parametrize(
        ("tokens", "credits", "cap_amount", "expected_amount"),
        [
            pytest.param(50, 0, None, 20 * 100 + 30 * 50, id="graduated"),
            pytest.param(100, 0, 25_00, 25_00, id="capped"),
            pytest.param(50, 20, None, 20 * 100 + 10 * 50, id="credits-first"),
        ],
    )
    async def test_bills_a_tiered_price(
        self,
        tokens: int,
        credits: int,
        cap_amount: int | None,
        expected_amount: int,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        organization: Organization,
    ) -> None:
        product = await create_graduated_metered_product(
            save_fixture, organization=organization, meter=meter, cap_amount=cap_amount
        )
        price = product.prices[0]
        subscription = await create_active_subscription(
            save_fixture, customer=customer, product=product
        )
        bucket = await create_reducer_usage(
            save_fixture, session, subscription, price, meter, tokens=tokens
        )
        credit_reducer = await ReducerRepository.from_session(
            session
        ).get_by_meter_and_kind(meter.id, ReducerKind.credit)
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=credit_reducer,
                customer=customer,
                bucket_start=bucket.bucket_start,
                bucket_end=bucket.bucket_end,
                count=1,
                sum=Decimal(credits),
                min=Decimal(credits),
                max=Decimal(credits),
            )
        )

        async with billing_entry_service.create_order_items_from_pending(
            session, subscription, reducer_cutoff=REDUCER_CUTOFF
        ) as order_items:
            assert [(item.product_price, item.amount) for item in order_items] == [
                (price, expected_amount)
            ]
            await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

    async def test_metered_settles_every_meter_with_intervals(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        price = product_metered_unit.prices[0]
        bucket = await create_reducer_usage(
            save_fixture, session, metered_subscription, price, meter, tokens=20
        )
        other_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            filter=meter.filter,
            aggregation=meter.aggregation,
            organization=customer.organization,
        )
        other_price = await create_product_price_metered_unit(
            save_fixture, product=product_metered_unit, meter=other_meter
        )
        other_bucket = await create_reducer_usage(
            save_fixture,
            session,
            metered_subscription,
            other_price,
            other_meter,
            tokens=7,
        )

        async with billing_entry_service.create_metered_order_items_from_pending(
            session, metered_subscription, cutoff=REDUCER_CUTOFF
        ) as order_items:
            assert {(item.product_price, item.amount) for item in order_items} == {
                (price, 20_00),
                (other_price, 7_00),
            }
            order = await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

        await session.refresh(bucket)
        assert bucket.order_id == order.id
        await session.refresh(other_bucket)
        assert other_bucket.order_id == order.id

    async def test_leaves_the_credits_of_a_meter_without_usage_item(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        bucket = await create_reducer_usage(
            save_fixture,
            session,
            metered_subscription,
            product_metered_unit.prices[0],
            meter,
            tokens=0,
        )
        credit_reducer = await ReducerRepository.from_session(
            session
        ).get_by_meter_and_kind(meter.id, ReducerKind.credit)
        credit_bucket = ReducerBucket(
            organization=customer.organization,
            reducer=credit_reducer,
            customer=customer,
            bucket_start=bucket.bucket_start,
            bucket_end=bucket.bucket_end,
            count=1,
            sum=Decimal(10),
            min=Decimal(10),
            max=Decimal(10),
        )
        await save_fixture(credit_bucket)
        other_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            filter=meter.filter,
            aggregation=meter.aggregation,
            organization=customer.organization,
        )
        other_price = await create_product_price_metered_unit(
            save_fixture, product=product_metered_unit, meter=other_meter
        )
        await create_reducer_usage(
            save_fixture,
            session,
            metered_subscription,
            other_price,
            other_meter,
            tokens=3,
        )

        async with billing_entry_service.create_order_items_from_pending(
            session, metered_subscription, reducer_cutoff=REDUCER_CUTOFF
        ) as order_items:
            assert [(item.product_price, item.amount) for item in order_items] == [
                (other_price, 3_00)
            ]
            await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

        await session.refresh(credit_bucket)
        assert credit_bucket.order_id is None

    async def test_leaves_the_credits_of_a_meter_a_sibling_subscription_owns(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        price = product_metered_unit.prices[0]
        bucket = await create_reducer_usage(
            save_fixture, session, metered_subscription, price, meter, tokens=20
        )
        credit_reducer = await ReducerRepository.from_session(
            session
        ).get_by_meter_and_kind(meter.id, ReducerKind.credit)
        await save_fixture(
            ReducerBucket(
                organization=customer.organization,
                reducer=credit_reducer,
                customer=customer,
                bucket_start=bucket.bucket_start,
                bucket_end=bucket.bucket_end,
                count=1,
                sum=Decimal(10),
                min=Decimal(10),
                max=Decimal(10),
            )
        )
        messages_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            filter=meter.filter,
            aggregation=meter.aggregation,
            organization=customer.organization,
        )
        sibling_product = await create_product(
            save_fixture,
            organization=customer.organization,
            recurring_interval=SubscriptionRecurringInterval.week,
            prices=[
                (meter, Decimal(100), None, "usd"),
                (messages_meter, Decimal(100), None, "usd"),
            ],
        )
        sibling_tokens_price, messages_price = sibling_product.prices
        sibling = await create_active_subscription(
            save_fixture, customer=customer, product=sibling_product
        )
        await save_fixture(
            BillingInterval(
                organization=customer.organization,
                subscription=sibling,
                customer=customer,
                meter=meter,
                product_price=sibling_tokens_price,
                period_start=bucket.bucket_end,
                usage_policy=UsagePolicy.charge,
            )
        )
        await create_reducer_usage(
            save_fixture, session, sibling, messages_price, messages_meter, tokens=3
        )

        async with billing_entry_service.create_order_items_from_pending(
            session, sibling, reducer_cutoff=REDUCER_CUTOFF
        ) as order_items:
            assert [(item.product_price, item.amount) for item in order_items] == [
                (messages_price, 3_00)
            ]
            await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

        async with billing_entry_service.create_order_items_from_pending(
            session, metered_subscription, reducer_cutoff=REDUCER_CUTOFF
        ) as order_items:
            assert [(item.product_price, item.amount) for item in order_items] == [
                (price, 10_00)
            ]

    async def test_no_usage_creates_no_item(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        await create_reducer_usage(
            save_fixture,
            session,
            metered_subscription,
            product_metered_unit.prices[0],
            meter,
            tokens=0,
        )

        async with billing_entry_service.create_order_items_from_pending(
            session, metered_subscription, reducer_cutoff=REDUCER_CUTOFF
        ) as order_items:
            assert order_items == []

    async def test_bills_a_peak_from_before_a_period_start_that_was_never_settled(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        metered_subscription: Subscription,
        product_metered_unit: Product,
    ) -> None:
        peak_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            filter=Filter(conjunction=FilterConjunction.and_, clauses=[]),
            aggregation=PropertyAggregation(
                func=AggregationFunction.max, property="tokens"
            ),
            organization=organization,
        )
        price = await create_product_price_metered_unit(
            save_fixture, product=product_metered_unit, meter=peak_meter
        )
        await create_reducer_usage(
            save_fixture, session, metered_subscription, price, peak_meter, tokens=20
        )

        async with billing_entry_service.create_metered_order_items_from_pending(
            session,
            metered_subscription,
            cutoff=REDUCER_CUTOFF,
            period_start=REDUCER_CUTOFF - timedelta(minutes=10),
        ) as order_items:
            assert [(item.product_price, item.amount) for item in order_items] == [
                (price, 20_00)
            ]
            await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

    @pytest.mark.parametrize(
        ("new_unit_amount", "new_amount"), [(15_00, 39_00), (20_00, 52_00)]
    )
    async def test_charges_a_peak_at_both_prices_of_a_product_change_without_new_usage(
        self,
        new_unit_amount: int,
        new_amount: int,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        organization: Organization,
        metered_subscription: Subscription,
        product_metered_unit: Product,
    ) -> None:
        seats_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            filter=Filter(conjunction=FilterConjunction.and_, clauses=[]),
            aggregation=PropertyAggregation(
                func=AggregationFunction.max, property="seats"
            ),
            organization=organization,
        )
        old_price = await create_product_price_metered_unit(
            save_fixture,
            product=product_metered_unit,
            meter=seats_meter,
            unit_amount=Decimal(15_00),
        )
        seats_bucket = await create_reducer_usage(
            save_fixture,
            session,
            metered_subscription,
            old_price,
            seats_meter,
            tokens=14,
        )
        period_start = seats_bucket.bucket_start
        changed_at = period_start + timedelta(minutes=21)
        (old_interval,) = await BillingIntervalRepository.from_session(
            session
        ).get_by_subscription(metered_subscription.id)
        old_interval.period_end = changed_at
        await save_fixture(old_interval)
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[],
        )
        new_price = await create_product_price_metered_unit(
            save_fixture,
            product=new_product,
            meter=seats_meter,
            unit_amount=Decimal(new_unit_amount),
        )
        await save_fixture(
            BillingInterval(
                organization=organization,
                subscription=metered_subscription,
                customer=customer,
                meter=seats_meter,
                product_price=new_price,
                period_start=changed_at,
                usage_policy=UsagePolicy.charge,
            )
        )
        credit_reducer = await ReducerRepository.from_session(
            session
        ).get_by_meter_and_kind(seats_meter.id, ReducerKind.credit)
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=credit_reducer,
                customer=customer,
                bucket_start=period_start,
                bucket_end=period_start + timedelta(minutes=5),
                count=1,
                sum=Decimal(10),
                min=Decimal(10),
                max=Decimal(10),
            )
        )

        pending = await billing_interval_service.get_pending_usage(
            session,
            redis,
            metered_subscription,
            period_start=period_start,
            cutoff=REDUCER_CUTOFF,
        )
        assert (
            await billing_entry_service.get_reducer_charge_amount(
                session, pending[seats_meter.id]
            )
            == 21_00 + new_amount
        )

        async with billing_entry_service.create_order_items_from_pending(
            session,
            metered_subscription,
            reducer_cutoff=REDUCER_CUTOFF,
            period_start=period_start,
        ) as order_items:
            assert [(item.product_price, item.amount) for item in order_items] == [
                (old_price, 21_00),
                (new_price, new_amount),
            ]
            await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

    async def test_charges_a_peak_on_each_run_of_a_price_the_subscription_returns_to(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        metered_subscription: Subscription,
        product_metered_unit: Product,
    ) -> None:
        seats_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            filter=Filter(conjunction=FilterConjunction.and_, clauses=[]),
            aggregation=PropertyAggregation(
                func=AggregationFunction.max, property="seats"
            ),
            organization=organization,
        )
        old_price, new_price = [
            await create_product_price_metered_unit(
                save_fixture, product=product_metered_unit, meter=seats_meter
            )
            for _ in range(2)
        ]
        first_bucket = await create_reducer_usage(
            save_fixture,
            session,
            metered_subscription,
            old_price,
            seats_meter,
            tokens=10,
        )
        period_start = first_bucket.bucket_start
        changed_at = period_start + timedelta(minutes=15)
        returned_at = period_start + timedelta(minutes=30)
        (first_interval,) = await BillingIntervalRepository.from_session(
            session
        ).get_by_subscription(metered_subscription.id)
        first_interval.period_end = changed_at
        await save_fixture(first_interval)
        for price, start, end in (
            (new_price, changed_at, returned_at),
            (old_price, returned_at, None),
        ):
            await save_fixture(
                BillingInterval(
                    organization=organization,
                    subscription=metered_subscription,
                    customer=customer,
                    meter=seats_meter,
                    product_price=price,
                    period_start=start,
                    period_end=end,
                    usage_policy=UsagePolicy.charge,
                )
            )
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=first_bucket.reducer,
                customer=customer,
                bucket_start=changed_at,
                bucket_end=changed_at + timedelta(minutes=5),
                count=1,
                sum=Decimal(14),
                min=Decimal(14),
                max=Decimal(14),
            )
        )

        async with billing_entry_service.create_order_items_from_pending(
            session,
            metered_subscription,
            reducer_cutoff=REDUCER_CUTOFF,
            period_start=period_start,
        ) as order_items:
            assert [(item.product_price, item.amount) for item in order_items] == [
                (old_price, 2_50),
                (new_price, 3_50),
                (old_price, 7_00),
            ]
            await create_order(
                save_fixture, customer=customer, order_items=list(order_items)
            )

    @pytest.mark.parametrize("paid_on_creation", [False, True])
    async def test_usage_billed_by_another_order_raises_unless_paid(
        self,
        paid_on_creation: bool,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        meter: Meter,
        product_metered_unit: Product,
        metered_subscription: Subscription,
    ) -> None:
        price_id = product_metered_unit.prices[0].id
        mocker.patch(
            "polar.billing_entry.service.billing_interval_service.get_meter_ids",
            return_value={meter.id},
        )
        mocker.patch(
            "polar.billing_entry.service.billing_interval_service.seal_usage",
            return_value=(
                {
                    meter.id: MeterCharge(
                        Decimal(20),
                        (MeterChargeLine(price_id, Decimal(20), Decimal(1)),),
                        Decimal(0),
                    )
                },
                {meter.id: [uuid.uuid4(), uuid.uuid4()]},
            ),
        )
        mocker.patch(
            "polar.billing_entry.service.reducer_service.mark_as_billed",
            return_value=1,
        )

        async def create() -> None:
            async with billing_entry_service.create_order_items_from_pending(
                session, metered_subscription, paid_on_creation=paid_on_creation
            ) as order_items:
                await create_order(
                    save_fixture, customer=customer, order_items=list(order_items)
                )

        if paid_on_creation:
            await create()
        else:
            with pytest.raises(ReducerUsageAlreadyBilled):
                await create()


VOLUME_TIERS = Tiers(
    type=TierType.volume,
    tiers=[
        Tier(bound=100, unit_amount=Decimal(10)),
        Tier(unit_amount=Decimal(5)),
    ],
)
FREE_100_TIERS = Tiers(
    type=TierType.graduated,
    tiers=[
        Tier(bound=100, unit_amount=Decimal(0)),
        Tier(unit_amount=Decimal(10)),
    ],
)


@pytest.mark.anyio
class TestPriceReducerCharge:
    @pytest.mark.parametrize(
        ("old", "new", "units", "credited_units", "expected"),
        [
            pytest.param((100, 20_00), (100, 20_00), (30, 30), 0, (20_00, 0), id="cap"),
            pytest.param(
                (100, 20_00), (100, 20_00), (15, 15), 0, (15_00, 5_00), id="cap-partly"
            ),
            pytest.param(
                (1, None), (10, 20_00), (1000, 200), 0, (10_00, 10_00), id="to-capped"
            ),
            pytest.param(
                (100, 20_00), (100, None), (30, 5), 0, (20_00, 5_00), id="to-uncapped"
            ),
            pytest.param(
                FREE_100_TIERS, FREE_100_TIERS, (80, 80), 0, (0, 6_00), id="free-tier"
            ),
            pytest.param(
                VOLUME_TIERS, VOLUME_TIERS, (100, 10), 0, (5_00, 50), id="volume"
            ),
            pytest.param(
                (1, None), VOLUME_TIERS, (100, 10), 0, (1_00, 50), id="to-volume"
            ),
            pytest.param((10, None), (20, None), (50, 50), 70, (0, 6_00), id="credits"),
        ],
    )
    async def test_plan_change(
        self,
        old: tuple[int, int | None] | Tiers,
        new: tuple[int, int | None] | Tiers,
        units: tuple[int, int],
        credited_units: int,
        expected: tuple[int, int],
        save_fixture: SaveFixture,
        session: AsyncSession,
        meter: Meter,
    ) -> None:
        lines = []
        for pricing, line_units in zip((old, new), units, strict=True):
            product = await create_product(
                save_fixture,
                organization=meter.organization,
                recurring_interval=SubscriptionRecurringInterval.month,
                prices=[],
            )
            price: ProductPriceMeteredTiers | ProductPriceMeteredUnit
            if isinstance(pricing, Tiers):
                price = await create_product_price_metered_tiers(
                    save_fixture, product=product, meter=meter, tiers=pricing
                )
            else:
                unit_amount, cap_amount = pricing
                price = await create_product_price_metered_unit(
                    save_fixture,
                    product=product,
                    meter=meter,
                    unit_amount=Decimal(unit_amount),
                    cap_amount=cap_amount,
                )
            lines.append(MeterChargeLine(price.id, Decimal(line_units), Decimal(1)))

        priced = await billing_entry_service._price_reducer_charge(
            session,
            MeterCharge(Decimal(sum(units)), tuple(lines), Decimal(credited_units)),
        )

        assert tuple(amount for _, amount, _ in priced) == expected
        for (price, amount, label), line in zip(priced, lines, strict=True):
            is_cap_reached = (
                price.cap_amount is not None
                and isinstance(price, ProductPriceMeteredUnit)
                and amount < price.unit_amount * line.units
            )
            assert ("Capped at" in label) == is_cap_reached
