import contextlib
import dataclasses
import uuid
from collections.abc import AsyncGenerator, AsyncIterable, Collection, Sequence
from datetime import datetime
from decimal import Decimal
from typing import cast

import structlog
from babel.dates import format_date
from babel.numbers import format_decimal

from polar.billing_interval.service import billing_interval as billing_interval_service
from polar.billing_interval.types import MeterCharge, MeterChargeLine
from polar.event.repository import EventRepository
from polar.exceptions import PolarError
from polar.kit.math import polar_round
from polar.kit.utils import utc_now
from polar.meter.service import meter as meter_service
from polar.models import BillingEntry, OrderItem, Product, Subscription
from polar.models.billing_entry import BillingEntryDirection, BillingEntryType
from polar.models.reducer import ReducerKind
from polar.postgres import AsyncReadSession, AsyncSession
from polar.product.guard import (
    MeteredPrice,
    StaticPrice,
    is_unit_price,
)
from polar.product.repository import ProductPriceRepository, ProductRepository
from polar.redis import Redis
from polar.reducer.bucket_repository import ReducerBucketRepository
from polar.reducer.helpers import get_customer_identities
from polar.reducer.repository import ReducerRepository
from polar.reducer.service import REDUCER_BUCKET_SIZE
from polar.reducer.service import reducer as reducer_service

from .repository import BillingEntryRepository

log = structlog.get_logger(__name__)


@dataclasses.dataclass
class StaticLineItem:
    price: StaticPrice
    start_timestamp: datetime
    end_timestamp: datetime
    amount: int
    currency: str
    label: str
    proration: bool


class ReducerUsageAlreadyBilled(PolarError):
    def __init__(self, subscription: Subscription) -> None:
        self.subscription = subscription
        super().__init__(
            f"Reducer usage of subscription {subscription.id} was billed by "
            "another order while its order was created.",
            409,
        )


async def _no_line_items() -> AsyncGenerator[tuple[StaticLineItem, uuid.UUID]]:
    return
    yield


def _flatten_metered_items(
    items_by_meter: dict[uuid.UUID, list[OrderItem]],
    legacy_items_by_meter: dict[uuid.UUID, dict[uuid.UUID, OrderItem]],
) -> list[OrderItem]:
    return [
        item
        for meter_id, items in items_by_meter.items()
        for item in (*items, *legacy_items_by_meter.get(meter_id, {}).values())
    ]


class BillingEntryService:
    @contextlib.asynccontextmanager
    async def _create_static_order_items(
        self,
        session: AsyncSession,
        subscription: Subscription,
        line_items: AsyncIterable[tuple[StaticLineItem, uuid.UUID]],
    ) -> AsyncGenerator[Sequence[OrderItem]]:
        repository = BillingEntryRepository.from_session(session)
        await repository.lock_pending_by_subscription(subscription.id)

        item_entries_map: dict[OrderItem, uuid.UUID] = {}
        async for line_item, entry_id in line_items:
            item_entries_map[self._get_static_order_item(line_item)] = entry_id

        yield list(item_entries_map.keys())

        for order_item, entry_id in item_entries_map.items():
            await repository.update_order_item_id([entry_id], order_item.id)

    @contextlib.asynccontextmanager
    async def _create_order_items_from_reducers(
        self,
        session: AsyncSession,
        subscription: Subscription,
        static_line_items: AsyncIterable[tuple[StaticLineItem, uuid.UUID]],
        *,
        include_metered: bool = True,
        period_start: datetime | None,
        reducer_cutoff: datetime,
        paid_on_creation: bool = False,
    ) -> AsyncGenerator[Sequence[OrderItem]]:
        """Order items for the static line items, from the pending billing entries,
        and for the metered usage, read from the reducers. The order bills the
        period from `period_start` to `reducer_cutoff`.

        The order bills exactly the buckets it read: usage arriving while it is
        created is left to the next order. Buckets another order billed in the
        meantime roll the order back to be retried, unless it is
        `paid_on_creation`: it is charged before they are marked and the payment
        can't be rolled back, so it is logged instead."""
        # Metered usage and its credits belong to the whole billing period.
        # Settling them mid-period consumes the period's credit early, so the
        # usage stays pending and is billed on the next cycle.
        meter_ids = (
            await billing_interval_service.get_meter_ids(session, subscription)
            if include_metered
            else set()
        )

        async with self._create_static_order_items(
            session, subscription, static_line_items
        ) as static_items:
            usage, bucket_ids_by_meter = (
                await billing_interval_service.seal_usage(
                    session,
                    subscription,
                    meter_ids,
                    period_start=period_start,
                    cutoff=reducer_cutoff,
                )
                if meter_ids
                else ({}, {})
            )
            legacy_cutoff = utc_now()
            items_by_meter, legacy_items_by_meter = await self._get_metered_order_items(
                session,
                subscription,
                usage,
                period_start=period_start,
                legacy_cutoff=legacy_cutoff,
            )
            metered_items = _flatten_metered_items(
                items_by_meter, legacy_items_by_meter
            )

            yield [*static_items, *metered_items]

            bucket_ids = [
                bucket_id
                for meter_id, items in items_by_meter.items()
                if items or meter_id in legacy_items_by_meter
                for bucket_id in bucket_ids_by_meter.get(meter_id, [])
            ]
            if metered_items:
                billed = await reducer_service.mark_as_billed(
                    session, bucket_ids, order_id=metered_items[0].order_id
                )
                if billed != len(bucket_ids):
                    if not paid_on_creation:
                        raise ReducerUsageAlreadyBilled(subscription)
                    log.error(
                        "Reducer usage was billed by another order after the order "
                        "was paid",
                        subscription_id=subscription.id,
                        order_id=metered_items[0].order_id,
                    )

            repository = BillingEntryRepository.from_session(session)
            for legacy_items in legacy_items_by_meter.values():
                for price_id, item in legacy_items.items():
                    assert period_start is not None
                    await repository.link_pending_by_subscription_and_price(
                        subscription.id,
                        price_id,
                        item.id,
                        before=period_start,
                        cutoff=legacy_cutoff,
                    )
            for meter_id, items in items_by_meter.items():
                if items:
                    # The reducer bills all usage from here on: no legacy entry
                    # read above stays pending to be carried over again.
                    await repository.link_pending_by_subscription_and_meter(
                        subscription.id, meter_id, items[0].id, cutoff=legacy_cutoff
                    )

    def _get_static_order_item(self, line_item: StaticLineItem) -> OrderItem:
        return OrderItem(
            id=uuid.uuid4(),
            label=line_item.label,
            amount=line_item.amount,
            net_amount=line_item.amount,
            tax_amount=0,
            proration=line_item.proration,
            start_timestamp=line_item.start_timestamp,
            end_timestamp=line_item.end_timestamp,
            product_price=line_item.price,
        )

    async def _get_metered_order_items(
        self,
        session: AsyncSession,
        subscription: Subscription,
        usage: dict[uuid.UUID, MeterCharge],
        *,
        period_start: datetime | None,
        legacy_cutoff: datetime,
    ) -> tuple[
        dict[uuid.UUID, list[OrderItem]], dict[uuid.UUID, dict[uuid.UUID, OrderItem]]
    ]:
        """The order items of the metered usage by meter, and those of the usage
        legacy billing left pending by meter and by price."""
        legacy_usage = (
            await self._get_legacy_usage(
                session,
                subscription,
                usage,
                before=period_start,
                cutoff=legacy_cutoff,
            )
            if period_start is not None
            else {}
        )
        items_by_meter = {
            meter_id: await self._get_reducer_order_items(session, charge)
            for meter_id, charge in usage.items()
        }
        legacy_items_by_meter = {
            meter_id: await self._get_legacy_order_items(
                session, usage[meter_id], legacy_units
            )
            for meter_id, legacy_units in legacy_usage.items()
        }
        return items_by_meter, legacy_items_by_meter

    async def preview_order_items(
        self,
        session: AsyncSession,
        redis: Redis,
        subscription: Subscription,
        *,
        cutoff: datetime,
        period_start: datetime | None,
        include_static: bool = True,
        include_metered: bool = True,
        exclude_entry_ids: Collection[uuid.UUID] = (),
    ) -> tuple[list[OrderItem], set[uuid.UUID]]:
        """The items `create_order_items_from_pending` (or, without static items,
        `create_metered_order_items_from_pending`) would build for an order
        billing the period from `period_start` to `cutoff`, without locking,
        sealing, marking or linking anything. Also returns the pending billing
        entries the items bill, so a later preview doesn't bill them again."""
        static_items: list[OrderItem] = []
        entry_ids: set[uuid.UUID] = set()
        if include_static:
            async for (
                line_item,
                entry_id,
            ) in self.compute_pending_subscription_line_items(
                session, subscription, cutoff=cutoff
            ):
                if entry_id in exclude_entry_ids:
                    continue
                static_items.append(self._get_static_order_item(line_item))
                entry_ids.add(entry_id)

        metered_items: list[OrderItem] = []
        if include_metered and await billing_interval_service.get_meter_ids(
            session, subscription
        ):
            usage = await billing_interval_service.get_pending_usage(
                session,
                redis,
                subscription,
                period_start=period_start,
                cutoff=cutoff,
            )
            items_by_meter, legacy_items_by_meter = await self._get_metered_order_items(
                session,
                subscription,
                usage,
                period_start=period_start,
                legacy_cutoff=utc_now(),
            )
            metered_items = _flatten_metered_items(
                items_by_meter, legacy_items_by_meter
            )

        return [*static_items, *metered_items], entry_ids

    async def _get_legacy_usage(
        self,
        session: AsyncSession,
        subscription: Subscription,
        usage: dict[uuid.UUID, MeterCharge],
        *,
        before: datetime,
        cutoff: datetime,
    ) -> dict[uuid.UUID, dict[uuid.UUID, Decimal]]:
        """The sums and counts legacy billing left pending before `before`, by
        meter and by price, oldest price first: their billing entries were created
        after the order that marked their buckets as billed. Usage in a bucket no
        order billed is the reducer's to bill. Only counts entries created by
        `cutoff`."""
        repository = BillingEntryRepository.from_session(session)
        event_repository = EventRepository.from_session(session)
        price_repository = ProductPriceRepository.from_session(session)
        reducer_repository = ReducerRepository.from_session(session)
        bucket_repository = ReducerBucketRepository.from_session(session)
        identities = get_customer_identities(subscription.customer)
        legacy_usage: dict[uuid.UUID, dict[uuid.UUID, Decimal]] = {}
        for meter_id in usage:
            reducer = await reducer_repository.get_by_meter_and_kind(
                meter_id, ReducerKind.usage
            )
            assert reducer is not None
            # The buckets this order bills are sealed but not marked yet.
            billed_by_other_order = bucket_repository.get_event_billed_clause(
                reducer, identities, bucket_size=REDUCER_BUCKET_SIZE
            )
            legacy_units: dict[uuid.UUID, Decimal] = {}
            for price_id in await repository.get_pending_metered_price_ids(
                subscription.id, meter_id, before=before
            ):
                price = cast(
                    MeteredPrice,
                    await price_repository.get_by_id(price_id, include_deleted=True),
                )
                if not price.meter.aggregation.is_summable():
                    break
                units = Decimal(
                    str(
                        await meter_service.get_quantity(
                            session,
                            price.meter,
                            event_repository.get_by_pending_meter_entries_statement(
                                subscription.id, meter_id
                            ).where(
                                BillingEntry.product_price_id == price_id,
                                BillingEntry.start_timestamp < before,
                                BillingEntry.created_at <= cutoff,
                                billed_by_other_order,
                            ),
                        )
                    )
                )
                if not units:
                    continue
                log.info(
                    "Billing legacy usage with reducer usage",
                    subscription_id=subscription.id,
                    meter_id=meter_id,
                    product_price_id=price_id,
                    units=str(units),
                )
                legacy_units[price_id] = units
            if legacy_units:
                legacy_usage[meter_id] = legacy_units
        return legacy_usage

    async def _get_legacy_order_items(
        self,
        session: AsyncSession,
        charge: MeterCharge,
        legacy_units: dict[uuid.UUID, Decimal],
    ) -> dict[uuid.UUID, OrderItem]:
        """An item per price of `legacy_units`, for what its usage adds to the
        meter's charge when billed with it, ahead of the charge's own prices."""
        repository = ProductPriceRepository.from_session(session)
        charged_price_ids = {line.product_price_id for line in charge.lines}
        charge = dataclasses.replace(
            charge,
            lines=(
                *(
                    MeterChargeLine(price_id, Decimal(0), Decimal(1))
                    for price_id in legacy_units
                    if price_id not in charged_price_ids
                ),
                *charge.lines,
            ),
        )
        amount = await self.get_reducer_charge_amount(session, charge)
        items: dict[uuid.UUID, OrderItem] = {}
        for price_id, units in legacy_units.items():
            charge = dataclasses.replace(
                charge,
                units=charge.units + units,
                lines=tuple(
                    dataclasses.replace(line, units=line.units + units)
                    if line.product_price_id == price_id
                    else line
                    for line in charge.lines
                ),
            )
            amount_with_legacy = await self.get_reducer_charge_amount(session, charge)
            price = cast(
                MeteredPrice, await repository.get_by_id(price_id, include_deleted=True)
            )
            legacy_amount = amount_with_legacy - amount
            items[price_id] = OrderItem(
                label=(
                    f"{price.meter.name} — "
                    f"({format_decimal(units, locale='en_US')} consumed units "
                    "from the previous period)"
                ),
                amount=legacy_amount,
                net_amount=legacy_amount,
                tax_amount=0,
                proration=False,
                product_price=price,
            )
            amount = amount_with_legacy
        return items

    async def _get_reducer_order_items(
        self, session: AsyncSession, charge: MeterCharge
    ) -> list[OrderItem]:
        return [
            OrderItem(
                label=f"{price.meter.name} — {amount_label}",
                amount=amount,
                net_amount=amount,
                tax_amount=0,
                proration=False,
                product_price=price,
            )
            for price, amount, amount_label in await self._price_reducer_charge(
                session, charge
            )
        ]

    async def get_reducer_charge_amount(
        self, session: AsyncReadSession, charge: MeterCharge
    ) -> int:
        """The amount an order would charge for the meter's usage."""
        return sum(
            amount for _, amount, _ in await self._price_reducer_charge(session, charge)
        )

    async def _price_reducer_charge(
        self, session: AsyncReadSession, charge: MeterCharge
    ) -> list[tuple[MeteredPrice, int, str]]:
        """The amount and label of each line the meter's usage is charged on.
        Credits come off a sum or count at the oldest price first. A max, min or
        average is charged above the credits at every price, for its share of the
        period."""
        repository = ProductPriceRepository.from_session(session)
        priced: list[tuple[MeteredPrice, int, str]] = []
        credited_units = charge.credited_units
        for line in charge.lines:
            if line.units <= 0:
                continue
            price = cast(
                MeteredPrice,
                await repository.get_by_id(line.product_price_id, include_deleted=True),
            )
            amount, amount_label = price.get_amount_and_label(
                float(line.units), credited_units
            )
            if line.period_share < 1:
                amount = polar_round(amount * line.period_share)
                amount_label += f" — {line.period_share:.0%} of the period"
            priced.append((price, amount, amount_label))
            if price.meter.aggregation.is_summable():
                credited_units = max(Decimal(0), credited_units - line.units)
        return priced

    def create_order_items_from_pending(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        include_metered: bool = True,
        cutoff: datetime | None = None,
        reducer_cutoff: datetime | None = None,
        period_start: datetime | None = None,
        paid_on_creation: bool = False,
    ) -> contextlib.AbstractAsyncContextManager[Sequence[OrderItem]]:
        cutoff = cutoff or utc_now()
        return self._create_order_items_from_reducers(
            session,
            subscription,
            self.compute_pending_subscription_line_items(
                session, subscription, cutoff=cutoff
            ),
            include_metered=include_metered,
            period_start=period_start,
            reducer_cutoff=reducer_cutoff or cutoff,
            paid_on_creation=paid_on_creation,
        )

    def create_metered_order_items_from_pending(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        cutoff: datetime | None = None,
        period_start: datetime | None = None,
    ) -> contextlib.AbstractAsyncContextManager[Sequence[OrderItem]]:
        """
        Build order items from the subscription's pending *metered* usage only,
        leaving static/proration entries pending. Used by the meter cycle,
        which settles usage between billing renewals.
        """
        cutoff = cutoff or utc_now()
        return self._create_order_items_from_reducers(
            session,
            subscription,
            _no_line_items(),
            period_start=period_start,
            reducer_cutoff=cutoff,
        )

    async def compute_pending_subscription_line_items(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        cutoff: datetime | None = None,
    ) -> AsyncGenerator[tuple[StaticLineItem, uuid.UUID]]:
        cutoff = cutoff or utc_now()
        repository = BillingEntryRepository.from_session(session)

        products: dict[uuid.UUID, Product] = {}
        async for entry in repository.get_static_pending_by_subscription(
            subscription.id, cutoff=cutoff
        ):
            static_price = cast(StaticPrice, entry.product_price)
            static_line_item = await self._get_static_price_line_item(
                session,
                static_price,
                entry,
                seats=subscription.seats,
                units=subscription.units,
                products=products,
            )
            yield static_line_item, entry.id

    async def _get_static_price_line_item(
        self,
        session: AsyncSession,
        price: StaticPrice,
        entry: BillingEntry,
        *,
        seats: int | None,
        units: int | None = None,
        products: dict[uuid.UUID, Product],
    ) -> StaticLineItem:
        assert entry.amount is not None
        assert entry.currency is not None

        product = products.get(price.product_id)
        if product is None:
            product_repository = ProductRepository.from_session(session)
            product = await product_repository.get_by_id(price.product_id)
            assert product is not None
            products[price.product_id] = product

        start = format_date(entry.start_timestamp.date(), locale="en_US")
        end = format_date(entry.end_timestamp.date(), locale="en_US")
        amount = entry.amount

        is_seat_change = entry.type in (
            BillingEntryType.subscription_seats_increase,
            BillingEntryType.subscription_seats_decrease,
        )
        is_unit_change = entry.type in (
            BillingEntryType.subscription_units_increase,
            BillingEntryType.subscription_units_decrease,
        )

        if is_seat_change:
            old_seats = entry.event.user_metadata.get("old_seats")
            new_seats = entry.event.user_metadata.get("new_seats")

            if old_seats is not None and new_seats is not None:
                seat_transition = f"{old_seats} → {new_seats} seats"
                price_label = f"{product.name} ({seat_transition})"
            else:
                # This shouldn't happen, but if it does, don't include the full
                # seat count if we can't show a delta to avoid confusion
                price_label = OrderItem.format_price_label(product, price, seats=None)
        elif is_unit_change:
            old_units = entry.event.user_metadata.get("old_units")
            new_units = entry.event.user_metadata.get("new_units")

            if old_units is not None and new_units is not None:
                assert is_unit_price(price)
                unit_transition = (
                    f"{old_units} {price.get_unit_noun(old_units)} → "
                    f"{new_units} {price.get_unit_noun(new_units)}"
                )
                price_label = f"{product.name} ({unit_transition})"
            else:
                price_label = OrderItem.format_price_label(
                    product, price, seats=None, units=None
                )
        else:
            price_label = OrderItem.format_price_label(
                product, price, seats=seats, units=units
            )

        match entry.direction:
            case BillingEntryDirection.credit:
                label = f"Remaining time on {price_label} — From {start} to {end}"
                amount = -amount
            case BillingEntryDirection.debit:
                label = f"{price_label} — From {start} to {end}"

        return StaticLineItem(
            price=price,
            start_timestamp=entry.start_timestamp,
            end_timestamp=entry.end_timestamp,
            amount=amount,
            currency=entry.currency,
            label=label,
            proration=entry.type
            in (
                BillingEntryType.proration,
                BillingEntryType.subscription_seats_increase,
                BillingEntryType.subscription_seats_decrease,
                BillingEntryType.subscription_units_increase,
                BillingEntryType.subscription_units_decrease,
            ),
        )


billing_entry = BillingEntryService()
