"""Moves a subscription to a new team customer of its own.

A customer holding several subscriptions shares its meter balances between them.
The new customer takes the workspace's ID as external ID, read from a metadata
key of the subscription. It shares the Stripe customer and the payment method
the subscription is charged on with the old one, and gets the old customer's
owner as its owner member. The subscription's orders, payment transactions,
refunds, checkouts, benefit grants, billing entries and billing intervals follow
it.

Usage events stay on the old customer. They name their workspace in a metadata
key, so for each meter the script reads what the workspace used since the last
reset and carries it to the new customer as one usage event, with the credits
the subscription was granted. The old customer is credited for the usage that
left.

On a sum meter the shared balance is settled at the move: a workspace's unused
credits cover what the others overdrew, and the others' unused credits cover
what it overdrew. The last billable subscription to leave takes what remains.
A max meter carries the workspace's peak.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, cast

import dramatiq
import typer
from polar_currency import format_currency
from sqlalchemy import ColumnElement, func, or_, select, update
from sqlalchemy.orm import InstrumentedAttribute, joinedload

from polar import tasks  # noqa: F401
from polar.auth.models import AuthSubject
from polar.auth.scope import Scope
from polar.benefit.grant.repository import BenefitGrantRepository
from polar.benefit.strategies.meter_credit.properties import (
    BenefitGrantMeterCreditProperties,
    BenefitMeterCreditProperties,
)
from polar.customer.repository import CustomerRepository
from polar.customer_meter.repository import CustomerMeterRepository
from polar.customer_meter.service import customer_meter as customer_meter_service
from polar.event.repository import EventRepository
from polar.event.schemas import EventCreateExternalCustomer, EventsIngest
from polar.event.service import event as event_service
from polar.event.system import SystemEvent, build_system_event
from polar.kit.db.models import IDModel
from polar.kit.db.postgres import AsyncSession, create_async_sessionmaker
from polar.kit.utils import utc_now
from polar.member.repository import MemberRepository
from polar.member.service import member_service
from polar.meter.aggregation import AggregationFunction, PropertyAggregation
from polar.meter.repository import MeterRepository
from polar.models import (
    Benefit,
    BenefitGrant,
    BillingEntry,
    BillingInterval,
    Checkout,
    Customer,
    CustomerSeat,
    Event,
    Order,
    PaymentMethod,
    Refund,
    StagedEvent,
    Subscription,
    Transaction,
)
from polar.models.benefit import BenefitType
from polar.models.customer import CustomerType
from polar.models.event import EventSource
from polar.models.subscription import SubscriptionStatus
from polar.models.webhook_endpoint import WebhookEventType
from polar.postgres import create_async_engine
from polar.product.guard import is_metered_price
from polar.redis import Redis, create_redis
from polar.subscription.repository import SubscriptionRepository
from polar.worker import JobQueueManager, enqueue_job

from .helper import configure_script_logging, typer_async

cli = typer.Typer()

MOVABLE_BENEFIT_TYPES = {
    BenefitType.meter_credit,
    BenefitType.custom,
    BenefitType.feature_flag,
}


class MoveRefused(Exception):
    pass


def owned_by(model: type[Event | StagedEvent], customer: Customer) -> Any:
    if customer.external_id is None:
        return model.customer_id == customer.id
    return or_(
        model.customer_id == customer.id,
        model.external_customer_id == customer.external_id,
    )


async def carry_meters(
    session: AsyncSession,
    redis: Redis,
    subscription: Subscription,
    source: Customer,
    target: Customer,
    workspace_key: str,
    *,
    last: bool,
) -> None:
    organization = source.organization
    event_repository = EventRepository.from_session(session)
    meter_repository = MeterRepository.from_session(session)
    grants = await BenefitGrantRepository.from_session(
        session
    ).list_granted_meter_credits_by_subscription(subscription.id)

    prices = {
        price.meter_id: price
        for price in subscription.prices
        if is_metered_price(price)
    }
    meters = {meter_id: price.meter for meter_id, price in prices.items()}
    subscription_repository = SubscriptionRepository.from_session(session)
    # The earliest billable subscription pricing a meter bills it for the customer.
    billers = sorted(
        await subscription_repository.list_billable_by_customer(
            source.id, options=subscription_repository.get_eager_options()
        ),
        key=lambda biller: (biller.started_at or biller.created_at, biller.id),
    )
    grants_by_meter: dict[uuid.UUID, list[BenefitGrant]] = {}
    for grant in grants:
        properties = cast(BenefitMeterCreditProperties, grant.benefit.properties)
        if properties["rollover"]:
            # ponytail: rollover credits outlive a reset, so "since the last
            # reset" no longer bounds them. Carry them when a plan needs it.
            raise MoveRefused("the subscription grants rollover credits")
        meter_id = uuid.UUID(properties["meter_id"])
        grants_by_meter.setdefault(meter_id, []).append(grant)
        if meter_id not in meters:
            meter = await meter_repository.get_by_id(meter_id)
            if meter is not None:
                meters[meter_id] = meter

    workspace = Event.user_metadata[workspace_key].as_string()
    for meter in meters.values():
        aggregation = meter.aggregation
        if not (
            isinstance(aggregation, PropertyAggregation)
            and aggregation.func in (AggregationFunction.sum, AggregationFunction.max)
            and aggregation.property not in Event._filterable_fields
            and "." not in aggregation.property
        ):
            # ponytail: sum and max over a top-level metadata key only. Count,
            # unique, min and avg need their own carry rule.
            raise MoveRefused(f"meter {meter.name} has an aggregation it can't carry")
        if aggregation.property == workspace_key:
            raise MoveRefused(f"meter {meter.name} aggregates the workspace key")

        reset = await event_repository.get_latest_meter_reset(source, meter.id)
        since = [Event.timestamp >= reset.timestamp] if reset is not None else []
        usage_filter = [
            Event.organization_id == organization.id,
            owned_by(Event, source),
            Event.source == EventSource.user,
            meter.filter.get_sql_clause(Event),
            aggregation.get_sql_clause(Event),
            *since,
        ]
        rows = await session.execute(
            select(workspace, aggregation.get_sql_column(Event))
            .where(*usage_filter)
            .group_by(workspace)
        )
        usage = {key: Decimal(value) for key, value in rows}
        own = usage.pop(target.external_id, Decimal(0))
        moved = set(
            await session.scalars(
                select(Customer.external_id).where(
                    Customer.organization_id == organization.id,
                    Customer.id != source.id,
                    Customer.external_id.in_([key for key in usage if key is not None]),
                )
            )
        )
        rest = [value for key, value in usage.items() if key not in moved]

        credited = Decimal(0)
        for grant in grants_by_meter.get(meter.id, []):
            grant_properties = cast(BenefitGrantMeterCreditProperties, grant.properties)
            if "last_credited_meter_id" not in grant_properties:
                continue
            credited_at = grant_properties.get("last_credited_at")
            units = (
                0
                if credited_at is None
                or await event_repository.has_meter_reset_ingested_after(
                    source, meter.id, datetime.fromisoformat(credited_at)
                )
                else grant_properties.get("last_credited_units", 0)
            )
            credited += units
            grant.properties = {
                **grant_properties,
                "last_credited_units": units,
                "last_credited_at": utc_now().isoformat(),
            }

        pool_credits = Decimal(
            str(
                await session.scalar(
                    select(
                        func.coalesce(
                            func.sum(Event.user_metadata["units"].as_float()), 0
                        )
                    ).where(
                        Event.customer_id == source.id,
                        Event.is_meter_credit,
                        Event.user_metadata["meter_id"].as_string() == str(meter.id),
                        *since,
                    )
                )
            )
        )
        if aggregation.func == AggregationFunction.sum:
            pool_usage = own + sum(usage.values(), Decimal(0))
            # The old customer's balance once the workspace's share is out of it.
            # Moved workspaces left their usage behind with a matching credit.
            others = pool_credits - credited - sum(usage.values(), Decimal(0))
            unused = credited - own
            if last:
                carried = max(own - others, Decimal(0))
            elif unused > 0 > others:
                carried = own + min(unused, -others)
            elif others > 0 > unused:
                carried = own - min(-unused, others)
            else:
                carried = own
            source_units = carried - credited
        else:
            pool_usage = max([own, *usage.values()])
            carried = own
            freed = (
                max([own, *rest]) - max(rest, default=Decimal(0))
                if meter.id in prices
                else Decimal(0)
            )
            source_units = freed - credited

        for customer, delta in ((source, source_units), (target, credited)):
            if delta == 0:
                continue
            await event_service.create_event(
                session,
                build_system_event(
                    SystemEvent.meter_credited,
                    customer=customer,
                    organization=organization,
                    metadata={
                        "meter_id": str(meter.id),
                        "units": float(delta),
                        "rollover": False,
                        "reason": "manual",
                    },
                ),
            )
        if carried > 0:
            template = (
                await session.scalars(
                    select(Event)
                    .where(*usage_filter)
                    .order_by(
                        (workspace == target.external_id).desc().nulls_last(),
                        Event.timestamp.desc(),
                    )
                    .limit(1)
                )
            ).one()
            assert target.external_id is not None
            metadata: dict[str, Any] = {
                **template.user_metadata,
                workspace_key: target.external_id,
                aggregation.property: (
                    int(carried)
                    if carried == carried.to_integral_value()
                    else float(carried)
                ),
            }
            await event_service.ingest(
                session,
                AuthSubject(organization, {Scope.events_write}, None),
                EventsIngest(
                    events=[
                        EventCreateExternalCustomer.model_validate(
                            {
                                "name": template.name,
                                "external_customer_id": target.external_id,
                                "metadata": metadata,
                            }
                        )
                    ]
                ),
                redis=redis,
            )
        customer_meter_repository = CustomerMeterRepository.from_session(session)
        for customer in (source, target):
            await customer_meter_repository.ensure_exists(customer.id, meter.id)
            await customer_meter_service.refresh_subscription_meters(session, customer)
        typer.echo(
            f"meter {meter.name} ({aggregation.func}): workspace used {own}, "
            f"carried {carried} usage and {credited} credits, "
            f"old customer credited {source_units}"
        )
        if meter.id in prices:
            price = prices[meter.id]
            owners = [
                (biller, biller_price)
                for biller in billers
                for biller_price in biller.prices
                if is_metered_price(biller_price) and biller_price.meter_id == meter.id
            ]
            owner_left = next(
                (
                    biller_price
                    for biller, biller_price in owners
                    if biller.id != subscription.id
                ),
                None,
            )
            before = owners[0][1].get_amount_and_label(float(pool_usage), pool_credits)[
                0
            ]
            old = (
                owner_left.get_amount_and_label(
                    float(pool_usage), pool_credits + source_units
                )[0]
                if owner_left is not None
                else 0
            )
            new = price.get_amount_and_label(float(carried), credited)[0]
            typer.echo(
                f"meter {meter.name} bills "
                f"{format_currency(before, price.price_currency)} before the move, "
                f"{format_currency(old + new, price.price_currency)} after "
                f"(old customer {format_currency(old, price.price_currency)}, "
                f"new customer {format_currency(new, price.price_currency)})"
            )


async def move(
    session: AsyncSession,
    redis: Redis,
    subscription_id: uuid.UUID,
    subscription_key: str,
    workspace_key: str,
    name: str | None,
) -> None:
    subscription = (
        await session.scalars(
            select(Subscription)
            .where(Subscription.id == subscription_id)
            .options(
                joinedload(Subscription.customer).joinedload(Customer.organization),
                joinedload(Subscription.customer).joinedload(
                    Customer.default_payment_method
                ),
                joinedload(Subscription.payment_method),
            )
            .with_for_update(of=Subscription)
        )
    ).one()
    source = subscription.customer
    typer.echo(
        f"subscription {subscription.id}: {subscription.status}, "
        f"renews at {subscription.current_period_end}"
    )
    typer.echo(
        f"old customer {source.id}: {source.type}, external id {source.external_id}, "
        f"Stripe customer {source.stripe_customer_id}"
    )

    external_id = subscription.user_metadata.get(subscription_key)
    if not isinstance(external_id, str):
        raise MoveRefused(
            f"the subscription's metadata has no string {subscription_key}"
        )
    if await CustomerRepository.from_session(
        session
    ).get_all_by_organization_and_ids_or_external_ids(
        source.organization_id, [], [external_id]
    ):
        raise MoveRefused(f"a customer already has {external_id} as external ID")
    if await session.scalar(
        select(func.count())
        .select_from(Subscription)
        .join(Customer, Customer.id == Subscription.customer_id)
        .where(
            Customer.organization_id == source.organization_id,
            Subscription.id != subscription.id,
            Subscription.status.in_(SubscriptionStatus.billable_statuses()),
            Subscription.user_metadata[subscription_key].as_string() == external_id,
        )
    ):
        raise MoveRefused(f"another billable subscription names {external_id}")
    if await session.scalar(
        select(func.count())
        .select_from(CustomerSeat)
        .where(CustomerSeat.subscription_id == subscription.id)
    ):
        raise MoveRefused("the subscription has seats")
    if await session.scalar(
        select(func.count())
        .select_from(StagedEvent)
        .where(
            StagedEvent.organization_id == source.organization_id,
            owned_by(StagedEvent, source),
        )
    ):
        raise MoveRefused("some of the customer's usage is still staged, retry")

    source_owner = await MemberRepository.from_session(
        session
    ).get_owner_by_customer_id(source.id)
    grants = (
        await session.execute(
            select(Benefit.type, BenefitGrant.member_id)
            .join(Benefit, Benefit.id == BenefitGrant.benefit_id)
            .where(BenefitGrant.subscription_id == subscription.id)
        )
    ).all()
    for benefit_type, member_id in grants:
        if benefit_type not in MOVABLE_BENEFIT_TYPES:
            raise MoveRefused(f"the subscription grants a {benefit_type} benefit")
        if member_id is not None and (
            source_owner is None or member_id != source_owner.id
        ):
            raise MoveRefused("a benefit grant belongs to a member who isn't the owner")

    billable_subscriptions_left = await session.scalar(
        select(func.count())
        .select_from(Subscription)
        .where(
            Subscription.customer_id == source.id,
            Subscription.id != subscription.id,
            Subscription.status.in_(SubscriptionStatus.billable_statuses()),
        )
    )
    typer.echo(f"billable subscriptions left on it: {billable_subscriptions_left}")
    async with CustomerRepository.from_session(session).create_context(
        Customer(
            organization_id=source.organization_id,
            type=CustomerType.team,
            external_id=external_id,
            name=name or source.name,
            billing_name=source.billing_name,
            billing_address=source.billing_address,
            tax_id=source.tax_id,
            locale=source.locale,
            stripe_customer_id=source.stripe_customer_id,
        ),
        flush=True,
    ) as target:
        pass

    target_owner = await member_service.create_owner_member(
        session,
        target,
        source.organization,
        owner_email=source_owner.email if source_owner else source.email,
        owner_name=source_owner.name if source_owner else source.name,
        owner_external_id=(
            (source_owner.external_id if source_owner else None) or source.external_id
        ),
    )
    assert target_owner is not None
    typer.echo(
        f"new customer {target.id}: external id {external_id}, "
        f"owner member {target_owner.id}"
    )

    subscription_repository = SubscriptionRepository.from_session(session)
    priced = await subscription_repository.get_by_id(
        subscription.id, options=subscription_repository.get_eager_options()
    )
    assert priced is not None
    await carry_meters(
        session,
        redis,
        priced,
        source,
        target,
        workspace_key,
        last=not billable_subscriptions_left,
    )

    payment_method = subscription.payment_method or source.default_payment_method
    if payment_method is not None:
        copy = PaymentMethod(
            customer_id=target.id,
            processor=payment_method.processor,
            processor_id=payment_method.processor_id,
            type=payment_method.type,
            method_metadata=payment_method.method_metadata.copy(),
        )
        session.add(copy)
        await session.flush()
        if subscription.payment_method_id is not None:
            subscription.payment_method_id = copy.id
        target.default_payment_method_id = copy.id
        typer.echo(
            f"payment method {payment_method.id} copied as {copy.id} "
            f"({copy.type}, {copy.processor_id})"
        )
    else:
        typer.echo("neither the subscription nor the old customer has a payment method")

    order_ids = select(Order.id).where(Order.subscription_id == subscription.id)
    moves: tuple[
        tuple[type[IDModel], InstrumentedAttribute[Any], ColumnElement[bool]], ...
    ] = (
        (Order, Order.customer_id, Order.subscription_id == subscription.id),
        (
            Transaction,
            Transaction.payment_customer_id,
            Transaction.order_id.in_(order_ids),
        ),
        (
            Refund,
            Refund.customer_id,
            or_(
                Refund.subscription_id == subscription.id,
                Refund.order_id.in_(order_ids),
            ),
        ),
        (
            BenefitGrant,
            BenefitGrant.customer_id,
            BenefitGrant.subscription_id == subscription.id,
        ),
        (
            BillingEntry,
            BillingEntry.customer_id,
            BillingEntry.subscription_id == subscription.id,
        ),
        (
            BillingInterval,
            BillingInterval.customer_id,
            BillingInterval.subscription_id == subscription.id,
        ),
    )
    for model, customer_column, condition in moves:
        ids = await session.scalars(
            update(model)
            .where(condition, customer_column == source.id)
            .values({customer_column.key: target.id})
            .returning(model.id)
        )
        typer.echo(f"moved {len(ids.all())} rows of {model.__tablename__}")

    checkout_ids = await session.scalars(
        update(Checkout)
        .where(
            Checkout.customer_id == source.id,
            or_(
                Checkout.id == subscription.checkout_id,
                Checkout.id.in_(
                    select(Order.checkout_id).where(
                        Order.subscription_id == subscription.id
                    )
                ),
            ),
        )
        .values(customer_id=target.id, external_customer_id=external_id)
        .returning(Checkout.id)
    )
    typer.echo(f"moved {len(checkout_ids.all())} rows of {Checkout.__tablename__}")

    await session.execute(
        update(BenefitGrant)
        .where(
            BenefitGrant.subscription_id == subscription.id,
            BenefitGrant.member_id.is_not(None),
        )
        .values(member_id=target_owner.id)
    )
    subscription.customer_id = target.id
    await session.flush()

    for customer_id in (source.id, target.id):
        enqueue_job(
            "customer.webhook", WebhookEventType.customer_state_changed, customer_id
        )
    typer.echo("customer state webhooks queued for both customers")


@cli.command()
@typer_async
async def run(
    subscription_id: uuid.UUID = typer.Option(..., help="Subscription to move."),
    subscription_key: str = typer.Option(
        ..., help="Metadata key of the subscription holding the workspace's ID."
    ),
    workspace_key: str = typer.Option(
        ..., help="Metadata key of usage events holding the workspace's ID."
    ),
    name: str | None = typer.Option(
        None, help="Name of the new customer. Defaults to the old customer's."
    ),
    execute: bool = typer.Option(False, help="Write the move; otherwise roll back."),
) -> None:
    configure_script_logging()
    engine = create_async_engine("script")
    sessionmaker = create_async_sessionmaker(engine)
    redis = create_redis("script")
    broker = dramatiq.get_broker()
    try:
        async with sessionmaker() as session:
            async with JobQueueManager.open(broker, redis, session) as manager:
                try:
                    await move(
                        session,
                        redis,
                        subscription_id,
                        subscription_key,
                        workspace_key,
                        name,
                    )
                except MoveRefused as e:
                    await session.rollback()
                    manager.reset()
                    typer.echo(f"refused: {e}")
                    raise typer.Exit(1)
                if execute:
                    await manager.flush_to_database(broker, session)
                    await session.commit()
                else:
                    await session.rollback()
                    manager.reset()
        typer.echo("committed" if execute else "rolled back: pass --execute to write")
    finally:
        await redis.aclose()
        await engine.dispose()


if __name__ == "__main__":
    cli()
