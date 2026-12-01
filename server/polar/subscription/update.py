import calendar
import typing
from datetime import datetime, timedelta

from parse import Decimal

from polar.enums import ProrationBehaviorSetting, SubscriptionProrationBehavior
from polar.kit.utils import utc_now
from polar.models import (
    BillingEntry,
    Discount,
    Product,
    ProductPrice,
    Subscription,
    SubscriptionUpdate,
)
from polar.models.billing_entry import BillingEntryDirection, BillingEntryType
from polar.models.product_price import (
    ProductPriceFixed,
    ProductPriceSeatUnit,
    ProductPriceUnit,
)
from polar.product.guard import (
    is_fixed_price,
    is_recurring_product,
    is_seat_price,
    is_unit_price,
)
from polar.product.price_set import PriceSet


def _calculate_time_proration(
    period_start: datetime, period_end: datetime, now: datetime
) -> Decimal:
    """
    Calculate proration factor for a time period.

    Returns:
        Decimal between 0 and 1 representing percentage of time remaining.
    """
    period_total = (period_end - period_start).total_seconds()
    time_remaining = (period_end - now).total_seconds()

    if time_remaining <= 0:
        return Decimal(0)

    return Decimal(time_remaining) / Decimal(period_total)


def _collect_proratable_amounts(
    prices: list[ProductPrice], *, seats: int | None, units: int | None = None
) -> list[tuple[ProductPrice, int]]:
    """Pair each proratable price with its base amount.

    Only fixed, seat and unit prices with a non-zero amount are prorated; free
    (zero-amount), custom and metered prices are skipped, as they would only
    contribute a meaningless zero proration entry.
    """
    priced_entries: list[tuple[ProductPrice, int]] = []
    for price in prices:
        if price.is_free:
            continue
        if is_fixed_price(price):
            priced_entries.append((price, price.price_amount))
        elif is_seat_price(price) and seats is not None:
            priced_entries.append((price, price.calculate_amount(seats)))
        elif is_unit_price(price) and units is not None:
            priced_entries.append((price, price.calculate_amount(units)))
    return priced_entries


def _generate_current_prices_proration_billing_entries(
    *,
    subscription: Subscription,
    direction: BillingEntryDirection,
    fraction: Decimal,
    start_timestamp: datetime,
    end_timestamp: datetime,
) -> list[BillingEntry]:
    priced_entries = _collect_proratable_amounts(
        PriceSet.from_prices(
            subscription.prices, subscription.currency
        ).get_static_prices(),
        seats=subscription.seats,
        units=subscription.units,
    )

    discount_amounts = [0] * len(priced_entries)
    if subscription.discount:
        discount_amounts = subscription.discount.allocate_discount_amounts(
            [base_amount for _, base_amount in priced_entries], subscription.currency
        )

    billing_entries: list[BillingEntry] = []
    for (price, base_amount), discount_amount in zip(
        priced_entries, discount_amounts, strict=True
    ):
        # Prorations have discounts applied to the `BillingEntry.amount`
        # immediately.
        # This is because we're really applying the discount from "this" cycle
        # whereas the `cycle` and `meter` BillingEntries should use the
        # discount from the _next_ cycle -- the discount that applies to
        # that upcoming order.
        # For example, if you have a flat "$20 off" discount, part of that
        # $20 discount should _not_ apply to the prorations because the
        # prorations are happening "this cycle" and shouldn't take away
        # from next cycle's discount.
        billing_entries.append(
            BillingEntry(
                type=BillingEntryType.proration,
                direction=direction,
                start_timestamp=start_timestamp,
                end_timestamp=end_timestamp,
                amount=round((base_amount - discount_amount) * fraction),
                discount_amount=discount_amount,
                currency=subscription.currency,
                customer=subscription.customer,
                product_price=price,
                subscription=subscription,
            )
        )

    return billing_entries


def _generate_product_credit_proration_billing_entries(
    *,
    subscription: Subscription,
    applies_at: datetime,
    initial_cycle_start: datetime,
    initial_cycle_end: datetime,
) -> list[BillingEntry]:
    return _generate_current_prices_proration_billing_entries(
        subscription=subscription,
        direction=BillingEntryDirection.credit,
        fraction=_calculate_time_proration(
            initial_cycle_start, initial_cycle_end, applies_at
        ),
        start_timestamp=applies_at,
        end_timestamp=initial_cycle_end,
    )


def generate_billing_period_proration_billing_entries(
    subscription: Subscription, *, new_period_end: datetime
) -> list[BillingEntry]:
    """Credit the days removed from the current period, or charge the days
    added to it, at the daily rate of a regular period.

    The rate comes from the regular interval rather than the current period
    length, so moving the date out and back nets to zero.
    """
    period_start = subscription.current_period_start
    old_period_end = subscription.current_period_end
    # A previous move overwrites the anchor, so it only stands in for the start
    # day when that day was clamped to a shorter month.
    _, start_month_days = calendar.monthrange(period_start.year, period_start.month)
    anchor_day = (
        subscription.anchor_day
        if period_start.day == start_month_days
        else period_start.day
    )
    regular_period_end = subscription.recurring_interval.get_next_period(
        period_start,
        max(anchor_day, period_start.day),
        subscription.recurring_interval_count,
    )
    microsecond = timedelta(microseconds=1)
    regular_period = (regular_period_end - period_start) // microsecond
    shift = (new_period_end - old_period_end) // microsecond
    if shift == 0:
        return []

    return _generate_current_prices_proration_billing_entries(
        subscription=subscription,
        direction=BillingEntryDirection.debit
        if shift > 0
        else BillingEntryDirection.credit,
        fraction=Decimal(abs(shift)) / Decimal(regular_period),
        start_timestamp=min(old_period_end, new_period_end),
        end_timestamp=max(old_period_end, new_period_end),
    )


def _generate_product_debit_proration_billing_entries(
    *,
    subscription: Subscription,
    new_product: Product,
    applies_at: datetime,
    new_cycle_start: datetime,
    new_cycle_end: datetime,
    new_discount: Discount | None,
) -> list[BillingEntry]:
    new_cycle_pct_remaining = _calculate_time_proration(
        new_cycle_start, new_cycle_end, applies_at
    )

    priced_entries = _collect_proratable_amounts(
        PriceSet.from_product(new_product, subscription.currency).get_static_prices(),
        seats=subscription.seats,
        units=subscription.units,
    )

    discount_amounts = [0] * len(priced_entries)
    if new_discount:
        discount_amounts = new_discount.allocate_discount_amounts(
            [base_amount for _, base_amount in priced_entries], subscription.currency
        )

    billing_entries: list[BillingEntry] = []
    for (new_price, base_amount), discount_amount in zip(
        priced_entries, discount_amounts, strict=True
    ):
        entry_remaining_time = BillingEntry(
            type=BillingEntryType.proration,
            direction=BillingEntryDirection.debit,
            start_timestamp=applies_at,
            end_timestamp=new_cycle_end,
            amount=round((base_amount - discount_amount) * new_cycle_pct_remaining),
            discount_amount=discount_amount,
            currency=subscription.currency,
            customer=subscription.customer,
            product_price=new_price,
            subscription=subscription,
        )
        billing_entries.append(entry_remaining_time)

    return billing_entries


def next_cycle_bounds(start: datetime, product: Product) -> tuple[datetime, datetime]:
    assert is_recurring_product(product)
    end = product.recurring_interval.get_next_period(
        start, start.day, product.recurring_interval_count
    )
    return start, end


def _static_amount(prices: list[ProductPrice], subscription: Subscription) -> int:
    return sum(
        base_amount
        for _, base_amount in _collect_proratable_amounts(
            prices, seats=subscription.seats, units=subscription.units
        )
    )


def _is_product_upgrade(subscription: Subscription, product: Product) -> bool:
    assert is_recurring_product(product)
    new_prices = PriceSet.from_product(product, subscription.currency)

    if (
        any(is_seat_price(p) for p in new_prices)
        and not any(is_seat_price(p) for p in subscription.prices)
    ) or (
        any(is_unit_price(p) for p in new_prices)
        and not any(is_unit_price(p) for p in subscription.prices)
    ):
        return True

    start = subscription.current_period_start
    current_end = subscription.recurring_interval.get_next_period(
        start, start.day, subscription.recurring_interval_count
    )
    new_end = product.recurring_interval.get_next_period(
        start, start.day, product.recurring_interval_count
    )
    if new_end != current_end:
        return new_end > current_end

    current_amount = _static_amount(
        PriceSet.from_prices(
            subscription.prices, subscription.currency
        ).get_static_prices(),
        subscription,
    )
    new_amount = _static_amount(new_prices.get_static_prices(), subscription)
    return new_amount >= current_amount


def resolve_proration_behavior(
    subscription: Subscription,
    proration_behavior: ProrationBehaviorSetting,
    *,
    product: Product | None = None,
    seats: int | None = None,
    units: int | None = None,
) -> SubscriptionProrationBehavior:
    """Resolve the organization's proration behavior for a change.

    `auto` resolves to `invoice` for upgrades and `next_period` for downgrades.
    A product change is an upgrade when it lengthens the billing interval or, at
    equal interval, doesn't lower the static amount. Switching to seat- or
    unit-based pricing is always an upgrade, since it must apply immediately.
    Trialing subscriptions always resolve to `invoice`: nothing is billed during
    a trial, so every change applies immediately.
    """
    if isinstance(proration_behavior, SubscriptionProrationBehavior):
        return proration_behavior

    if subscription.trialing:
        return SubscriptionProrationBehavior.invoice

    if product is not None:
        is_upgrade = _is_product_upgrade(subscription, product)
    elif seats is not None:
        is_upgrade = seats > (subscription.seats or 1)
    elif units is not None:
        is_upgrade = units > (subscription.units or 1)
    else:
        raise NotImplementedError("Only product, seats and units updates are supported")

    return (
        SubscriptionProrationBehavior.invoice
        if is_upgrade
        else SubscriptionProrationBehavior.next_period
    )


def _generate_product_subscription_update(
    subscription_update: SubscriptionUpdate,
) -> tuple[SubscriptionUpdate, list[BillingEntry]]:
    subscription = subscription_update.subscription

    current_product = subscription.product
    # We are checking for current_product.is_recurring instead of is_recurring_product
    # because legacy products will have is_recurring but not be of type RecurringProduct
    # which is_recurring_product asserts.
    assert current_product.is_recurring

    new_product = subscription_update.product
    assert new_product is not None
    assert is_recurring_product(new_product)
    new_discount = subscription_update.after_update_discount

    if (
        subscription_update.is_interval_changed()
        or subscription_update.proration_behavior == SubscriptionProrationBehavior.reset
    ):
        new_cycle_start, new_cycle_end = next_cycle_bounds(
            subscription_update.applies_at, new_product
        )
    else:
        # Don't change the cycle if we're just changing to a different product with the same interval or if the proration behavior is not reset
        new_cycle_start = subscription.current_period_start
        new_cycle_end = subscription.current_period_end

    subscription_update.new_cycle_start = new_cycle_start
    subscription_update.new_cycle_end = new_cycle_end

    billing_entries: list[BillingEntry] = []

    # Reset mode doesn't generate proration credits, it just invoices the full amount of the new plan immediately.
    if subscription_update.proration_behavior != SubscriptionProrationBehavior.reset:
        billing_entries.extend(
            _generate_product_credit_proration_billing_entries(
                subscription=subscription,
                applies_at=subscription_update.applies_at,
                initial_cycle_start=subscription.current_period_start,
                initial_cycle_end=subscription.current_period_end,
            )
        )

    billing_entries.extend(
        _generate_product_debit_proration_billing_entries(
            subscription=subscription,
            new_product=new_product,
            applies_at=subscription_update.applies_at,
            new_cycle_start=new_cycle_start,
            new_cycle_end=new_cycle_end,
            new_discount=new_discount,
        )
    )

    return subscription_update, billing_entries


def _generate_quantity_subscription_update(
    subscription_update: SubscriptionUpdate,
    *,
    price: ProductPriceSeatUnit | ProductPriceUnit,
    old_quantity: int,
    new_quantity: int,
    increase_type: BillingEntryType,
    decrease_type: BillingEntryType,
) -> tuple[SubscriptionUpdate, list[BillingEntry]]:
    """Shared proration for a declared-quantity change (seats or units): one
    billing entry for the prorated delta between the old and new amounts."""
    subscription = subscription_update.subscription

    old_base_amount = price.calculate_amount(old_quantity)
    new_base_amount = price.calculate_amount(new_quantity)

    # Apply the discount to the old and new effective amounts, not to the delta.
    # Computing the discount on the delta double-counts fixed discounts: a $10
    # fixed discount applies once to the subscription total, not again to every
    # quantity change.
    #
    # When there's also a fixed base fee, the discount is split proportionally
    # between it and the quantity charge, so we allocate across [fixed, quantity]
    # and keep the quantity's share.
    # Like the product prorations, the discount follows the subscription regardless
    # of applicability to the current product, keeping quantity changes symmetric
    # with the recurring charge.
    old_discount_amount = 0
    new_discount_amount = 0
    if subscription.discount:
        fixed_price = subscription.get_price_by_type(ProductPriceFixed)
        fixed_amount = fixed_price.price_amount if fixed_price is not None else None

        def _quantity_slice(quantity_amount: int) -> int:
            assert subscription.discount is not None
            amounts = (
                [fixed_amount, quantity_amount]
                if fixed_amount is not None
                else [quantity_amount]
            )
            return subscription.discount.allocate_discount_amounts(
                amounts, subscription.currency
            )[-1]

        old_discount_amount = _quantity_slice(old_base_amount)
        new_discount_amount = _quantity_slice(new_base_amount)

    start_timestamp = subscription_update.applies_at
    end_timestamp = subscription.current_period_end

    if subscription_update.proration_behavior == SubscriptionProrationBehavior.reset:
        # In reset mode, we don't prorate the amount, we just charge the full amount of the new quantity immediately.
        proration_factor = Decimal(1)
        amount_delta = new_base_amount - new_discount_amount
        entry_discount_amount = new_discount_amount

        # Resets the cycle
        new_cycle_start = subscription_update.applies_at
        new_cycle_end = subscription.recurring_interval.get_next_period(
            new_cycle_start, new_cycle_start.day, subscription.recurring_interval_count
        )
        subscription_update.new_cycle_start = new_cycle_start
        subscription_update.new_cycle_end = end_timestamp = new_cycle_end
    else:
        proration_factor = _calculate_time_proration(
            subscription.current_period_start,
            subscription.current_period_end,
            subscription_update.applies_at,
        )
        old_effective = old_base_amount - old_discount_amount
        new_effective = new_base_amount - new_discount_amount
        amount_delta = new_effective - old_effective
        # The portion of the delta attributable to the discount is how much the
        # discount itself changed between the old and new effective amounts.
        entry_discount_amount = abs(new_discount_amount - old_discount_amount)

    prorated_amount = int(Decimal(amount_delta) * proration_factor)

    if prorated_amount == 0:
        return subscription_update, []

    if prorated_amount > 0:
        direction = BillingEntryDirection.debit
        entry_type = increase_type
    else:
        direction = BillingEntryDirection.credit
        entry_type = decrease_type
        prorated_amount = abs(prorated_amount)

    # Calculate prorated discount amount
    prorated_discount_amount = 0
    if entry_discount_amount > 0:
        prorated_discount_amount = int(
            Decimal(entry_discount_amount) * proration_factor
        )

    billing_entry = BillingEntry(
        start_timestamp=start_timestamp,
        end_timestamp=end_timestamp,
        subscription=subscription,
        customer=subscription.customer,
        product_price=price,
        amount=prorated_amount,
        discount_amount=prorated_discount_amount
        if prorated_discount_amount > 0
        else None,
        currency=subscription.currency,
        direction=direction,
        type=entry_type,
    )

    return subscription_update, [billing_entry]


def _generate_seats_subscription_update(
    subscription_update: SubscriptionUpdate,
) -> tuple[SubscriptionUpdate, list[BillingEntry]]:
    subscription = subscription_update.subscription
    old_seats = subscription.seats
    assert old_seats is not None
    new_seats = subscription_update.seats
    assert new_seats is not None

    seat_price = subscription.get_price_by_type(ProductPriceSeatUnit)
    assert seat_price is not None

    return _generate_quantity_subscription_update(
        subscription_update,
        price=seat_price,
        old_quantity=old_seats,
        new_quantity=new_seats,
        increase_type=BillingEntryType.subscription_seats_increase,
        decrease_type=BillingEntryType.subscription_seats_decrease,
    )


def _generate_units_subscription_update(
    subscription_update: SubscriptionUpdate,
) -> tuple[SubscriptionUpdate, list[BillingEntry]]:
    subscription = subscription_update.subscription
    old_units = subscription.units
    assert old_units is not None
    new_units = subscription_update.units
    assert new_units is not None

    unit_price = subscription.get_price_by_type(ProductPriceUnit)
    assert unit_price is not None

    return _generate_quantity_subscription_update(
        subscription_update,
        price=unit_price,
        old_quantity=old_units,
        new_quantity=new_units,
        increase_type=BillingEntryType.subscription_units_increase,
        decrease_type=BillingEntryType.subscription_units_decrease,
    )


def generate_subscription_update(
    subscription: Subscription,
    proration_behavior: SubscriptionProrationBehavior,
    *,
    product: Product | None = None,
    seats: int | None = None,
    units: int | None = None,
    discount: Discount | typing.Literal["unset"] | None = None,
) -> tuple[SubscriptionUpdate, list[BillingEntry]]:
    match proration_behavior:
        case (
            SubscriptionProrationBehavior.invoice
            | SubscriptionProrationBehavior.reset
            | SubscriptionProrationBehavior.prorate
        ):
            applies_at = utc_now()
        case SubscriptionProrationBehavior.next_period:
            applies_at = subscription.current_period_end

    subscription_update = SubscriptionUpdate(
        proration_behavior=proration_behavior,
        applies_at=applies_at,
        subscription=subscription,
        subscription_id=subscription.id,
        product=product,
        seats=seats,
        units=units,
        discount_unset=discount == "unset",
        discount=discount if discount != "unset" else None,
    )

    if product is not None:
        return _generate_product_subscription_update(subscription_update)

    if seats is not None:
        return _generate_seats_subscription_update(subscription_update)

    if units is not None:
        return _generate_units_subscription_update(subscription_update)

    raise NotImplementedError("Only product, seats and units updates are supported")
