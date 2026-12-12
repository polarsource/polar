import uuid
from collections.abc import Generator, Sequence
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol, cast

from sqlalchemy import (
    CTE,
    ColumnElement,
    Numeric,
    Select,
    SQLColumnExpression,
    and_,
    case,
    cte,
    exists,
    func,
    or_,
    select,
    text,
    true,
    union_all,
)
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import aliased
from sqlalchemy.sql.selectable import CompoundSelect

from polar.auth.models import AuthSubject, is_organization, is_platform, is_user
from polar.auth.permission import OrganizationPermission
from polar.authz.repository import select_accessible_org_ids
from polar.config import settings
from polar.enums import SubscriptionRecurringInterval
from polar.kit.time_queries import TimeInterval
from polar.models import (
    Checkout,
    CheckoutProduct,
    Customer,
    CustomerSeat,
    Order,
    Organization,
    Platform,
    Product,
    Subscription,
    Transaction,
    User,
)
from polar.models.product import ProductBillingType
from polar.models.transaction import TransactionType

from .fx import closest_recorded_exchange_rate, recorded_exchange_rate

if TYPE_CHECKING:
    from .metrics import SQLMetric

SeatSource = type[Subscription] | type[Order]


class MetricQuery(StrEnum):
    active_subscriptions = "active_subscriptions"
    checkouts = "checkouts"
    churned_subscriptions = "churned_subscriptions"
    churn_rate = "churn_rate"
    seats = "seats"


def _get_metrics_columns(
    metric_cte: MetricQuery,
    timestamp_column: ColumnElement[datetime],
    interval: TimeInterval,
    metrics: list["type[SQLMetric]"],
    now: datetime,
) -> Generator[ColumnElement[int] | ColumnElement[float]]:
    for metric in metrics:
        if metric.query != metric_cte:
            continue
        try:
            expr = metric.get_sql_expression(timestamp_column, interval, now)
        except NotImplementedError:
            continue
        yield func.coalesce(expr, 0).label(metric.slug)


class QueryCallable(Protocol):
    def __call__(
        self,
        timestamp_series: CTE,
        interval: TimeInterval,
        auth_subject: AuthSubject[Platform | User | Organization],
        metrics: list["type[SQLMetric]"],
        now: datetime,
        *,
        bounds: tuple[datetime, datetime],
        organization_id: Sequence[uuid.UUID] | None = None,
        product_id: Sequence[uuid.UUID] | None = None,
        billing_type: Sequence[ProductBillingType] | None = None,
        customer_id: Sequence[uuid.UUID] | None = None,
    ) -> CTE: ...


def _get_readable_orders_statement(
    auth_subject: AuthSubject[Platform | User | Organization],
    *,
    organization_id: Sequence[uuid.UUID] | None = None,
    product_id: Sequence[uuid.UUID] | None = None,
    billing_type: Sequence[ProductBillingType] | None = None,
    customer_id: Sequence[uuid.UUID] | None = None,
) -> Select[uuid.UUID]:
    statement = select(Order.id)

    if is_platform(auth_subject) or is_user(auth_subject):
        statement = statement.where(
            Order.organization_id.in_(
                select_accessible_org_ids(
                    auth_subject, permission=OrganizationPermission.analytics_read
                )
            )
        )
    elif is_organization(auth_subject):
        statement = statement.where(Order.organization_id == auth_subject.subject.id)

    if organization_id is not None:
        statement = statement.where(Order.organization_id.in_(organization_id))

    if product_id is not None:
        statement = statement.where(Order.product_id.in_(product_id))

    if billing_type is not None:
        statement = statement.join(
            Product, onclause=Order.product_id == Product.id
        ).where(Product.billing_type.in_(billing_type))

    if customer_id is not None:
        statement = statement.join(
            Customer,
            onclause=Order.customer_id == Customer.id,
        ).where(Customer.id.in_(customer_id))

    return statement


def get_active_subscriptions_cte(
    timestamp_series: CTE,
    interval: TimeInterval,
    auth_subject: AuthSubject[Platform | User | Organization],
    metrics: list["type[SQLMetric]"],
    now: datetime,
    *,
    bounds: tuple[datetime, datetime],
    organization_id: Sequence[uuid.UUID] | None = None,
    product_id: Sequence[uuid.UUID] | None = None,
    billing_type: Sequence[ProductBillingType] | None = None,
    customer_id: Sequence[uuid.UUID] | None = None,
) -> CTE:
    start_timestamp, end_timestamp = bounds
    timestamp_column: ColumnElement[datetime] = timestamp_series.c.timestamp

    readable_orders_statement = _get_readable_orders_statement(
        auth_subject,
        organization_id=organization_id,
        product_id=product_id,
        billing_type=billing_type,
        customer_id=customer_id,
    )

    readable_subscriptions_statement = _get_readable_subscriptions_statement(
        auth_subject,
        organization_id=organization_id,
        product_id=product_id,
        billing_type=billing_type,
        customer_id=customer_id,
    )

    fx_day = interval.sql_date_trunc(Order.created_at)
    fx_currency = func.lower(Transaction.presentment_currency)

    bucketed_fx = cte(
        select(
            fx_day.label("timestamp"),
            fx_currency.label("presentment_currency"),
            func.avg(recorded_exchange_rate()).label("avg_exchange_rate"),
        )
        .select_from(Transaction)
        .join(Order, Order.id == Transaction.order_id)
        .where(
            Transaction.type == TransactionType.payment,
            Transaction.presentment_currency.is_not(None),
            Transaction.currency == "usd",
            Transaction.exchange_rate.is_not(None),
            Order.created_at >= start_timestamp,
            Order.created_at <= end_timestamp,
            Transaction.order_id.in_(readable_orders_statement),
        )
        .group_by(fx_day, fx_currency)
    )

    subscription_currencies = cte(
        select(func.lower(Subscription.currency).label("currency"))
        .where(
            Subscription.id.in_(readable_subscriptions_statement),
            func.lower(Subscription.currency) != "usd",
        )
        .distinct()
    )

    closest_global_fx_rate = (
        closest_recorded_exchange_rate(
            subscription_currencies.c.currency, timestamp_column
        )
        .correlate(subscription_currencies, timestamp_series)
        .scalar_subquery()
    )

    fx_rates = cte(
        select(
            timestamp_column.label("timestamp"),
            subscription_currencies.c.currency.label("currency"),
            func.coalesce(
                bucketed_fx.c.avg_exchange_rate, closest_global_fx_rate, 1
            ).label("rate"),
        )
        .select_from(
            timestamp_series.join(subscription_currencies, true()).join(
                bucketed_fx,
                isouter=True,
                onclause=and_(
                    bucketed_fx.c.timestamp == timestamp_column,
                    bucketed_fx.c.presentment_currency
                    == subscription_currencies.c.currency,
                ),
            )
        )
        .distinct()
    )

    # TODO: Change this to look at the organization settlement currency
    # when it can be something else than USD
    converted_amount = case(
        (
            func.lower(Subscription.currency) == "usd",
            Subscription.net_amount,
        ),
        else_=func.round(Subscription.net_amount * func.coalesce(fx_rates.c.rate, 1)),
    )
    monthly_amount = case(
        (
            Subscription.recurring_interval == SubscriptionRecurringInterval.year,
            func.round(converted_amount / (12 * Subscription.recurring_interval_count)),
        ),
        (
            Subscription.recurring_interval == SubscriptionRecurringInterval.month,
            func.round(converted_amount / Subscription.recurring_interval_count),
        ),
        (
            Subscription.recurring_interval == SubscriptionRecurringInterval.week,
            func.round(
                converted_amount * 52 / (12 * Subscription.recurring_interval_count)
            ),
        ),
        (
            Subscription.recurring_interval == SubscriptionRecurringInterval.day,
            func.round(
                converted_amount * 365 / (12 * Subscription.recurring_interval_count)
            ),
        ),
    )

    from_clause = timestamp_series.join(
        Subscription,
        isouter=True,
        onclause=and_(
            interval.sql_date_trunc(Subscription.started_at)
            <= interval.sql_date_trunc(timestamp_column),
            or_(
                func.coalesce(Subscription.ended_at, Subscription.ends_at).is_(None),
                interval.sql_date_trunc(
                    cast(
                        SQLColumnExpression[datetime],
                        func.coalesce(Subscription.ended_at, Subscription.ends_at),
                    )
                )
                > interval.sql_date_trunc(timestamp_column),
            ),
            Subscription.id.in_(readable_subscriptions_statement),
            # Filter to only include subscriptions that overlap with the original bounds
            Subscription.started_at <= end_timestamp,
            or_(
                func.coalesce(Subscription.ended_at, Subscription.ends_at).is_(None),
                func.coalesce(Subscription.ended_at, Subscription.ends_at)
                >= start_timestamp,
            ),
        ),
    ).join(
        fx_rates,
        isouter=True,
        onclause=and_(
            fx_rates.c.timestamp == timestamp_column,
            fx_rates.c.currency == func.lower(Subscription.currency),
        ),
    )

    active_subscription_buckets = cte(
        select(
            timestamp_column.label("timestamp"),
            Subscription.id.label("subscription_id"),
            Subscription.customer_id.label("customer_id"),
            Subscription.trial_end.label("trial_end"),
            func.coalesce(Subscription.ended_at, Subscription.ends_at).label(
                "ended_or_ends_at"
            ),
            monthly_amount.label("monthly_amount"),
        ).select_from(from_clause)
    )

    active_subscriptions_metrics = [
        metric for metric in metrics if metric.query == MetricQuery.active_subscriptions
    ]

    buckets_timestamp = active_subscription_buckets.c.timestamp
    metric_columns = [
        func.coalesce(
            metric.get_sql_expression(buckets_timestamp, interval, now), 0
        ).label(metric.slug)
        for metric in active_subscriptions_metrics
    ]

    return cte(
        select(
            buckets_timestamp.label("timestamp"),
            *metric_columns,
        )
        .select_from(active_subscription_buckets)
        .group_by(buckets_timestamp)
        .order_by(buckets_timestamp.asc())
    )


def _get_readable_subscriptions_statement(
    auth_subject: AuthSubject[Platform | User | Organization],
    *,
    organization_id: Sequence[uuid.UUID] | None = None,
    product_id: Sequence[uuid.UUID] | None = None,
    billing_type: Sequence[ProductBillingType] | None = None,
    customer_id: Sequence[uuid.UUID] | None = None,
) -> Select[uuid.UUID]:
    statement = select(Subscription.id).join(
        Product, onclause=Subscription.product_id == Product.id
    )

    if is_platform(auth_subject) or is_user(auth_subject):
        statement = statement.where(
            Product.organization_id.in_(
                select_accessible_org_ids(
                    auth_subject, permission=OrganizationPermission.analytics_read
                )
            )
        )
    elif is_organization(auth_subject):
        statement = statement.where(Product.organization_id == auth_subject.subject.id)

    if organization_id is not None:
        statement = statement.where(Product.organization_id.in_(organization_id))

    if product_id is not None:
        statement = statement.where(Subscription.product_id.in_(product_id))

    if billing_type is not None:
        statement = statement.where(Product.billing_type.in_(billing_type))

    if customer_id is not None:
        statement = statement.join(
            Customer,
            onclause=Subscription.customer_id == Customer.id,
        ).where(Customer.id.in_(customer_id))

    return statement


# Cutoff date when opened_at tracking was shipped
# Before this date: use created_at for all checkouts (preserve historical data)
# After this date: only count checkouts that have opened_at set
# See: https://github.com/polarsource/polar/pull/9071
CHECKOUT_OPENED_AT_CUTOFF = datetime(2026, 1, 22, 12, 13, 0, tzinfo=UTC)


def get_checkouts_cte(
    timestamp_series: CTE,
    interval: TimeInterval,
    auth_subject: AuthSubject[Platform | User | Organization],
    metrics: list["type[SQLMetric]"],
    now: datetime,
    *,
    bounds: tuple[datetime, datetime],
    organization_id: Sequence[uuid.UUID] | None = None,
    product_id: Sequence[uuid.UUID] | None = None,
    billing_type: Sequence[ProductBillingType] | None = None,
    customer_id: Sequence[uuid.UUID] | None = None,
) -> CTE:
    start_timestamp, end_timestamp = bounds
    timestamp_column: ColumnElement[datetime] = timestamp_series.c.timestamp

    # `opened_at` tracks when the checkout page was first viewed by a customer
    # which excludes premature API checkout sessions that were never visited
    opened_at_column = func.cast(
        Checkout.analytics_metadata["opened_at"].astext, TIMESTAMP(timezone=True)
    )

    # Conditional effective_timestamp based on cutoff date:
    # - Before cutoff: Use COALESCE(opened_at, created_at) for historical data
    # - After cutoff: Use opened_at directly (NULL means not opened, should be excluded)
    effective_timestamp = case(
        (
            Checkout.created_at < CHECKOUT_OPENED_AT_CUTOFF,
            func.coalesce(opened_at_column, Checkout.created_at),
        ),
        else_=opened_at_column,
    )

    readable_checkouts_statement = (
        select(Checkout.id)
        # Performance optimization: filter by created_at (indexed) before JSONB access.
        # Since opened_at >= created_at and opened_at <= expires_at = created_at + TTL:
        # - created_at <= end_timestamp: checkout can't be opened after end if created after end
        # - created_at >= start_timestamp - TTL: checkout can't be opened in range if created
        #   more than TTL before the start (it would have expired)
        # Filtering on `created_at` twice should allow the planner to scan an index
        # versus filering on `expires_at` too (though that would be more correct)
        # (especially if CHECKOUT_TTL_SECONDS were to change)
        .where(
            Checkout.created_at <= end_timestamp,
            Checkout.created_at
            >= start_timestamp - timedelta(seconds=settings.CHECKOUT_TTL_SECONDS),
        )
    )

    if is_platform(auth_subject) or is_user(auth_subject):
        readable_checkouts_statement = readable_checkouts_statement.where(
            Checkout.organization_id.in_(
                select_accessible_org_ids(
                    auth_subject, permission=OrganizationPermission.analytics_read
                )
            )
        )
    elif is_organization(auth_subject):
        readable_checkouts_statement = readable_checkouts_statement.where(
            Checkout.organization_id == auth_subject.subject.id
        )

    if organization_id is not None:
        readable_checkouts_statement = readable_checkouts_statement.where(
            Checkout.organization_id.in_(organization_id)
        )

    # checkout_products has no index on product_id: only join it when filtering
    # by product, so the planner drives the join from the org-scoped checkouts.
    if product_id is not None or billing_type is not None:
        readable_checkouts_statement = readable_checkouts_statement.join(
            CheckoutProduct, CheckoutProduct.checkout_id == Checkout.id
        )

    if product_id is not None:
        readable_checkouts_statement = readable_checkouts_statement.where(
            CheckoutProduct.product_id.in_(product_id)
        )

    if billing_type is not None:
        readable_checkouts_statement = readable_checkouts_statement.join(
            Product, onclause=CheckoutProduct.product_id == Product.id
        ).where(Product.billing_type.in_(billing_type))

    if customer_id is not None:
        readable_checkouts_statement = readable_checkouts_statement.where(
            Checkout.customer_id.in_(customer_id)
        )

    return cte(
        select(
            timestamp_column.label("timestamp"),
            *_get_metrics_columns(
                MetricQuery.checkouts, timestamp_column, interval, metrics, now
            ),
        )
        .select_from(
            timestamp_series.join(
                Checkout,
                isouter=True,
                onclause=and_(
                    or_(
                        Checkout.created_at < CHECKOUT_OPENED_AT_CUTOFF,
                        Checkout.analytics_metadata["opened_at"].isnot(None),
                    ),
                    interval.sql_date_trunc(effective_timestamp)
                    == interval.sql_date_trunc(timestamp_column),
                    Checkout.id.in_(readable_checkouts_statement),
                    effective_timestamp >= start_timestamp,
                    effective_timestamp <= end_timestamp,
                ),
            )
        )
        .group_by(timestamp_column)
        .order_by(timestamp_column.asc())
    )


def get_churned_subscriptions_cte(
    timestamp_series: CTE,
    interval: TimeInterval,
    auth_subject: AuthSubject[Platform | User | Organization],
    metrics: list["type[SQLMetric]"],
    now: datetime,
    *,
    bounds: tuple[datetime, datetime],
    organization_id: Sequence[uuid.UUID] | None = None,
    product_id: Sequence[uuid.UUID] | None = None,
    billing_type: Sequence[ProductBillingType] | None = None,
    customer_id: Sequence[uuid.UUID] | None = None,
) -> CTE:
    start_timestamp, end_timestamp = bounds
    timestamp_column: ColumnElement[datetime] = timestamp_series.c.timestamp

    readable_subscriptions_statement = _get_readable_subscriptions_statement(
        auth_subject,
        organization_id=organization_id,
        product_id=product_id,
        billing_type=billing_type,
        customer_id=customer_id,
    )

    return cte(
        select(
            timestamp_column.label("timestamp"),
            *_get_metrics_columns(
                MetricQuery.churned_subscriptions,
                timestamp_column,
                interval,
                metrics,
                now,
            ),
        )
        .select_from(
            timestamp_series.join(
                Subscription,
                isouter=True,
                onclause=and_(
                    func.coalesce(Subscription.ended_at, Subscription.ends_at).is_not(
                        None
                    ),
                    interval.sql_date_trunc(
                        cast(
                            SQLColumnExpression[datetime],
                            func.coalesce(Subscription.ended_at, Subscription.ends_at),
                        )
                    )
                    == interval.sql_date_trunc(timestamp_column),
                    Subscription.id.in_(readable_subscriptions_statement),
                    func.coalesce(Subscription.ended_at, Subscription.ends_at)
                    >= start_timestamp,
                    func.coalesce(Subscription.ended_at, Subscription.ends_at)
                    <= end_timestamp,
                ),
            )
        )
        .group_by(timestamp_column)
        .order_by(timestamp_column.asc())
    )


def get_churn_rate_cte(
    timestamp_series: CTE,
    interval: TimeInterval,
    auth_subject: AuthSubject[Platform | User | Organization],
    metrics: list["type[SQLMetric]"],
    now: datetime,
    *,
    bounds: tuple[datetime, datetime],
    organization_id: Sequence[uuid.UUID] | None = None,
    product_id: Sequence[uuid.UUID] | None = None,
    billing_type: Sequence[ProductBillingType] | None = None,
    customer_id: Sequence[uuid.UUID] | None = None,
) -> CTE:
    timestamp_column: ColumnElement[datetime] = timestamp_series.c.timestamp

    readable_subscriptions_statement = _get_readable_subscriptions_statement(
        auth_subject,
        organization_id=organization_id,
        product_id=product_id,
        billing_type=billing_type,
        customer_id=customer_id,
    )

    if interval == TimeInterval.year:
        window_start = timestamp_column
        window_end = timestamp_column + interval.sql_interval()
    else:
        window_start = timestamp_column - text("'30 days'::interval")
        window_end = timestamp_column

    canceled_30d = func.count(
        case(
            (
                and_(
                    Subscription.canceled_at.is_not(None),
                    Subscription.canceled_at >= window_start,
                    Subscription.canceled_at < window_end,
                ),
                Subscription.id,
            ),
        )
    )

    active_at_window_start = func.count(
        case(
            (
                and_(
                    Subscription.started_at <= window_start,
                    or_(
                        func.coalesce(Subscription.ended_at, Subscription.ends_at).is_(
                            None
                        ),
                        func.coalesce(Subscription.ended_at, Subscription.ends_at)
                        > window_start,
                    ),
                ),
                Subscription.id,
            ),
        )
    )

    churn_rate = case(
        (
            active_at_window_start > 0,
            func.cast(canceled_30d, Numeric)
            / func.cast(active_at_window_start, Numeric),
        ),
        else_=0,
    )

    from_clause = timestamp_series.join(
        Subscription,
        isouter=True,
        onclause=and_(
            Subscription.id.in_(readable_subscriptions_statement),
            or_(
                and_(
                    Subscription.started_at <= window_start,
                    or_(
                        func.coalesce(Subscription.ended_at, Subscription.ends_at).is_(
                            None
                        ),
                        func.coalesce(Subscription.ended_at, Subscription.ends_at)
                        > window_start,
                    ),
                ),
                and_(
                    Subscription.canceled_at.is_not(None),
                    Subscription.canceled_at >= window_start,
                    Subscription.canceled_at < window_end,
                ),
            ),
        ),
    )

    return cte(
        select(
            timestamp_column.label("timestamp"),
            churn_rate.label("churn_rate"),
        )
        .select_from(from_clause)
        .group_by(timestamp_column)
        .order_by(timestamp_column.asc())
    )


def _get_seat_source_clauses(
    source: SeatSource,
    auth_subject: AuthSubject[Platform | User | Organization],
    *,
    organization_id: Sequence[uuid.UUID] | None = None,
    product_id: Sequence[uuid.UUID] | None = None,
    billing_type: Sequence[ProductBillingType] | None = None,
    customer_id: Sequence[uuid.UUID] | None = None,
) -> list[ColumnElement[bool]]:
    clauses: list[ColumnElement[bool]] = []

    if is_platform(auth_subject) or is_user(auth_subject):
        clauses.append(
            source.organization_id.in_(
                select_accessible_org_ids(
                    auth_subject, permission=OrganizationPermission.analytics_read
                )
            )
        )
    elif is_organization(auth_subject):
        clauses.append(source.organization_id == auth_subject.subject.id)

    if organization_id is not None:
        clauses.append(source.organization_id.in_(organization_id))

    if product_id is not None:
        clauses.append(source.product_id.in_(product_id))

    if billing_type is not None:
        clauses.append(
            source.product_id.in_(
                select(Product.id).where(Product.billing_type.in_(billing_type))
            )
        )

    if customer_id is not None:
        clauses.append(source.customer_id.in_(customer_id))

    return clauses


def _get_readable_seats_statement(
    auth_subject: AuthSubject[Platform | User | Organization],
    *,
    organization_id: Sequence[uuid.UUID] | None = None,
    product_id: Sequence[uuid.UUID] | None = None,
    billing_type: Sequence[ProductBillingType] | None = None,
    customer_id: Sequence[uuid.UUID] | None = None,
) -> CompoundSelect[uuid.UUID]:
    return union_all(
        *(
            select(CustomerSeat.id)
            .join(source, seat_source_id == source.id)
            .where(
                *_get_seat_source_clauses(
                    source,
                    auth_subject,
                    organization_id=organization_id,
                    product_id=product_id,
                    billing_type=billing_type,
                    customer_id=customer_id,
                )
            )
            for source, seat_source_id in (
                (Subscription, CustomerSeat.subscription_id),
                (Order, CustomerSeat.order_id),
            )
        )
    )


def get_seats_cte(
    timestamp_series: CTE,
    interval: TimeInterval,
    auth_subject: AuthSubject[Platform | User | Organization],
    metrics: list["type[SQLMetric]"],
    now: datetime,
    *,
    bounds: tuple[datetime, datetime],
    organization_id: Sequence[uuid.UUID] | None = None,
    product_id: Sequence[uuid.UUID] | None = None,
    billing_type: Sequence[ProductBillingType] | None = None,
    customer_id: Sequence[uuid.UUID] | None = None,
) -> CTE:
    start_timestamp, end_timestamp = bounds
    timestamp_column: ColumnElement[datetime] = timestamp_series.c.timestamp

    readable_seats_statement = _get_readable_seats_statement(
        auth_subject,
        organization_id=organization_id,
        product_id=product_id,
        billing_type=billing_type,
        customer_id=customer_id,
    )

    from_clause = (
        timestamp_series.join(
            CustomerSeat,
            isouter=True,
            onclause=and_(
                interval.sql_date_trunc(
                    cast(SQLColumnExpression[datetime], CustomerSeat.created_at)
                )
                <= interval.sql_date_trunc(timestamp_column),
                or_(
                    CustomerSeat.revoked_at.is_(None),
                    interval.sql_date_trunc(
                        cast(
                            SQLColumnExpression[datetime],
                            CustomerSeat.revoked_at,
                        )
                    )
                    > interval.sql_date_trunc(timestamp_column),
                ),
                CustomerSeat.id.in_(readable_seats_statement),
                CustomerSeat.created_at <= end_timestamp,
                or_(
                    CustomerSeat.revoked_at.is_(None),
                    CustomerSeat.revoked_at >= start_timestamp,
                ),
            ),
        )
        .join(
            Subscription,
            CustomerSeat.subscription_id == Subscription.id,
            isouter=True,
        )
        .join(
            Order,
            CustomerSeat.order_id == Order.id,
            isouter=True,
        )
    )

    slugs_needed = {m.slug for m in metrics if m.query == MetricQuery.seats}
    direct_columns: list[ColumnElement[int]] = []

    if "new_seat_customers" in slugs_needed:
        billing_customer = func.coalesce(
            Subscription.customer_id,
            Order.customer_id,
        )
        cs_e = aliased(CustomerSeat, name="cs_earlier")
        has_earlier_seat = or_(
            *(
                exists(
                    select(1)
                    .select_from(cs_e)
                    .join(source_e, seat_source_id == source_e.id)
                    .where(
                        source_e.customer_id == billing_customer,
                        interval.sql_date_trunc(
                            cast(SQLColumnExpression[datetime], cs_e.created_at)
                        )
                        < interval.sql_date_trunc(timestamp_column),
                        *_get_seat_source_clauses(
                            source_e,
                            auth_subject,
                            organization_id=organization_id,
                            product_id=product_id,
                            billing_type=billing_type,
                            customer_id=customer_id,
                        ),
                    )
                    .correlate(CustomerSeat, Subscription, Order, timestamp_series)
                )
                for source_e, seat_source_id in (
                    (aliased(Subscription, name="sub_earlier"), cs_e.subscription_id),
                    (aliased(Order, name="ord_earlier"), cs_e.order_id),
                )
            )
        )
        direct_columns.append(
            func.coalesce(
                func.count(func.distinct(billing_customer)).filter(
                    interval.sql_date_trunc(
                        cast(
                            SQLColumnExpression[datetime],
                            CustomerSeat.created_at,
                        )
                    )
                    == interval.sql_date_trunc(timestamp_column),
                    ~has_earlier_seat,
                ),
                0,
            ).label("new_seat_customers")
        )

    if "churned_seat_customers" in slugs_needed:
        cs_c = CustomerSeat.__table__.alias("cs_churned")
        sub_c = Subscription.__table__.alias("sub_churned")
        ord_c = Order.__table__.alias("ord_churned")
        churned_sub = (
            select(
                func.coalesce(
                    sub_c.c.customer_id,
                    ord_c.c.customer_id,
                ).label("billing_customer_id")
            )
            .select_from(cs_c)
            .outerjoin(sub_c, cs_c.c.subscription_id == sub_c.c.id)
            .outerjoin(ord_c, cs_c.c.order_id == ord_c.c.id)
            .where(
                cs_c.c.id.in_(readable_seats_statement),
                interval.sql_date_trunc(
                    cast(SQLColumnExpression[datetime], cs_c.c.created_at)
                )
                <= interval.sql_date_trunc(timestamp_column),
            )
            .group_by("billing_customer_id")
            .having(
                func.count(cs_c.c.id) == func.count(cs_c.c.revoked_at),
                interval.sql_date_trunc(
                    cast(
                        SQLColumnExpression[datetime],
                        func.max(cs_c.c.revoked_at),
                    )
                )
                == interval.sql_date_trunc(timestamp_column),
            )
            .correlate(timestamp_series)
        )
        direct_columns.append(
            func.coalesce(
                select(func.count())
                .select_from(churned_sub.subquery())
                .correlate(timestamp_series)
                .scalar_subquery(),
                0,
            ).label("churned_seat_customers")
        )

    return cte(
        select(
            timestamp_column.label("timestamp"),
            *_get_metrics_columns(
                MetricQuery.seats, timestamp_column, interval, metrics, now
            ),
            *direct_columns,
        )
        .select_from(from_clause)
        .group_by(timestamp_column)
        .order_by(timestamp_column.asc())
    )


QUERY_TO_FUNCTION: dict[MetricQuery, QueryCallable] = {
    MetricQuery.active_subscriptions: get_active_subscriptions_cte,
    MetricQuery.checkouts: get_checkouts_cte,
    MetricQuery.churned_subscriptions: get_churned_subscriptions_cte,
    MetricQuery.churn_rate: get_churn_rate_cte,
    MetricQuery.seats: get_seats_cte,
}
