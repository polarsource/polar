from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.orm import joinedload

from polar.auth.models import AuthSubject
from polar.benefit.grant.service import benefit_grant as benefit_grant_service
from polar.benefit.strategies.base.service import (
    BenefitPropertiesValidationError,
)
from polar.benefit.strategies.meter_credit.service import BenefitMeterCreditService
from polar.customer_meter.repository import CustomerMeterRepository
from polar.customer_meter.service import customer_meter as customer_meter_service
from polar.enums import SubscriptionProrationBehavior
from polar.event.system import SystemEvent
from polar.kit.utils import utc_now
from polar.meter.aggregation import AggregationFunction, PropertyAggregation
from polar.meter.filter import Filter, FilterClause, FilterConjunction, FilterOperator
from polar.models import (
    Customer,
    CustomerMeter,
    Meter,
    Organization,
    Product,
    Subscription,
    SubscriptionUpdate,
    User,
    UserOrganization,
)
from polar.models.benefit import BenefitType
from polar.models.customer_seat import SeatStatus
from polar.models.event import EventSource
from polar.postgres import AsyncSession
from polar.redis import Redis
from polar.reducer.service import reducer as reducer_service
from polar.subscription.service import subscription as subscription_service
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_benefit,
    create_customer,
    create_customer_seat,
    create_event,
    create_member,
    create_meter,
    create_order,
    create_subscription_with_seats,
)


@pytest.mark.anyio
class TestCycleMeterCredit:
    async def test_cycle_considers_rollover_from_other_benefit(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        subscription: Subscription,
    ) -> None:
        """
        Test that cycling a non-rollover benefit still preserves rollover credits
        granted by another benefit (e.g., a one-time top-up with rollover enabled).
        """
        meter = await create_meter(save_fixture, organization=organization)
        await reducer_service.sync_meter(session, meter)

        subscription_benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 100, "rollover": False},
        )

        topup_benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 50, "rollover": True},
        )

        subscription_grant = await benefit_grant_service.grant_benefit(
            session, redis, customer, subscription_benefit, subscription=subscription
        )

        topup_order = await create_order(
            save_fixture, customer=customer, product=product
        )
        await benefit_grant_service.grant_benefit(
            session, redis, customer, topup_benefit, order=topup_order
        )

        subscription.current_period_start = utc_now()
        await save_fixture(subscription)

        await subscription_service.reset_meters(session, subscription)
        await benefit_grant_service.cycle_benefit_grant(
            session, redis, subscription_grant
        )

        customer_meter_repo = CustomerMeterRepository.from_session(session)
        customer_meter = await customer_meter_repo.get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )

        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        # After cycle: 50 rollover units from top-up + 100 new cycle units = 150
        assert customer_meter.balance == 150

    async def test_cycle_does_not_reset_meter(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        await reducer_service.sync_meter(session, meter)
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 100, "rollover": False},
        )
        owner = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            started_at=utc_now() - timedelta(days=10),
        )
        other = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            started_at=utc_now() - timedelta(days=5),
        )
        await benefit_grant_service.grant_benefit(
            session, redis, customer, benefit, subscription=owner
        )
        other_grant = await benefit_grant_service.grant_benefit(
            session, redis, customer, benefit, subscription=other
        )

        other.current_period_start = utc_now()
        await save_fixture(other)
        await subscription_service.reset_meters(session, other)
        await benefit_grant_service.cycle_benefit_grant(session, redis, other_grant)

        customer_meter = await CustomerMeterRepository.from_session(
            session
        ).get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        # The owner's credits survive the other subscription's renewal.
        assert customer_meter.balance == 300


@pytest.mark.anyio
class TestMeterCreditBenefitIntegration:
    """
    Integration tests for meter credit benefits.

    These tests verify the end-to-end flow of granting meter credit benefits
    and ensuring CustomerMeter records are created correctly.
    """

    async def test_grant_creates_customer_meter(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        subscription: Subscription,
    ) -> None:
        """
        Test that granting a meter credit benefit creates a CustomerMeter immediately.

        This verifies that active_meters will include the meter right after
        subscribing to a product with a meter credit benefit.
        """
        # Create a meter for the organization
        meter = await create_meter(save_fixture, organization=organization)
        await reducer_service.sync_meter(session, meter)

        # Create a meter credit benefit
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={
                "meter_id": str(meter.id),
                "units": 100,
                "rollover": False,
            },
        )

        # Grant the benefit to the customer
        grant = await benefit_grant_service.grant_benefit(
            session, redis, customer, benefit, subscription=subscription
        )

        # Verify the grant was created
        assert grant is not None
        assert grant.is_granted
        assert grant.customer_id == customer.id
        assert grant.benefit_id == benefit.id

        # Verify a CustomerMeter was created
        customer_meter_repo = CustomerMeterRepository.from_session(session)
        customer_meter = await customer_meter_repo.get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )

        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.customer_id == customer.id
        assert customer_meter.meter_id == meter.id
        assert customer_meter.credited_units == 100
        assert customer_meter.consumed_units == 0
        assert customer_meter.balance == 100

    async def test_grant_skips_customer_meter_when_meter_missing(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        subscription: Subscription,
    ) -> None:
        missing_meter_id = uuid4()
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={
                "meter_id": str(missing_meter_id),
                "units": 100,
                "rollover": False,
            },
        )

        grant = await benefit_grant_service.grant_benefit(
            session, redis, customer, benefit, subscription=subscription
        )
        assert grant.is_granted
        customer_meter = await CustomerMeterRepository.from_session(
            session
        ).get_by_customer_and_meter(customer.id, missing_meter_id)
        assert customer_meter is None

    async def test_upgrade_balance_without_meter_reset(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        subscription: Subscription,
    ) -> None:
        """
        Regression test for issue #11427.

        Revoke-then-grant on a product change must land at the new product's
        credit total without relying on a `meter_reset` event. Verifies that
        meter_credit.revoke() emits the matching negative-units event so the
        balance is symmetric across an upgrade.
        """
        meter = await create_meter(save_fixture, organization=organization)
        await reducer_service.sync_meter(session, meter)

        old_benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 100, "rollover": False},
        )
        new_benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 1000, "rollover": False},
        )

        customer_meter_repo = CustomerMeterRepository.from_session(session)

        await benefit_grant_service.grant_benefit(
            session, redis, customer, old_benefit, subscription=subscription
        )
        customer_meter = await customer_meter_repo.get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.balance == 100

        await benefit_grant_service.revoke_benefit(
            session, redis, customer, old_benefit, subscription=subscription
        )
        customer_meter = await customer_meter_repo.get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.balance == 0

        await benefit_grant_service.grant_benefit(
            session, redis, customer, new_benefit, subscription=subscription
        )
        customer_meter = await customer_meter_repo.get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.balance == 1000

    async def test_upgrade_usage_persists_mid_cycle(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        subscription: Subscription,
    ) -> None:
        """
        Regression test for the design intent established by 6e1d2513e (#9037):
        on a mid-cycle subscription update, meter credits AND usage both persist.
        The customer's prior usage counts toward the new product's allowance;
        they don't get a fresh slate.

        Inverse check against commit 311ade8ec: that commit added a meter_reset
        into the benefit pipeline as a side effect of fixing an unrelated
        ordering race. If anything re-introduces a reset on the update path,
        the final balance becomes 1000 instead of 920 and this test fails.
        """
        meter = await create_meter(
            save_fixture,
            organization=organization,
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="name", operator=FilterOperator.eq, value="usage"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        await reducer_service.sync_meter(session, meter)

        old_benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 100, "rollover": False},
        )
        new_benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 1000, "rollover": False},
        )

        customer_meter_repo = CustomerMeterRepository.from_session(session)

        # Customer subscribes to the old plan (100 credits)
        await benefit_grant_service.grant_benefit(
            session, redis, customer, old_benefit, subscription=subscription
        )

        # Customer uses 80 units on the old plan
        usage_event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            name="usage",
            metadata={"tokens": 80},
        )
        await reducer_service.rollup(session, redis, organization.id, [usage_event])

        customer_meter = await customer_meter_repo.get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.credited_units == 100
        assert customer_meter.consumed_units == 80
        assert customer_meter.balance == 20

        # Mid-cycle upgrade: revoke old, grant new (the pipeline ordering)
        await benefit_grant_service.revoke_benefit(
            session, redis, customer, old_benefit, subscription=subscription
        )
        await benefit_grant_service.grant_benefit(
            session, redis, customer, new_benefit, subscription=subscription
        )

        customer_meter = await customer_meter_repo.get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        # credit events [+100, -100, +1000] running sum clamped at 0 → 1000
        assert customer_meter.credited_units == 1000
        # 80 units of pre-upgrade usage carry over against the new allowance
        assert customer_meter.consumed_units == 80
        assert customer_meter.balance == 920


@pytest.mark.anyio
class TestRevokeMeterCredit:
    async def test_revokes_each_purchase_contribution(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        subscription: Subscription,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 100, "rollover": False},
        )
        order = await create_order(save_fixture, product=product, customer=customer)
        order_grant = await benefit_grant_service.grant_benefit(
            session, redis, customer, benefit, order=order
        )
        subscription_grant = await benefit_grant_service.grant_benefit(
            session, redis, customer, benefit, subscription=subscription
        )
        repository = CustomerMeterRepository.from_session(session)
        customer_meter = await repository.get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.credited_units == 200

        await benefit_grant_service.revoke_benefit(
            session, redis, customer, benefit, order=order
        )

        assert order_grant.is_revoked
        assert subscription_grant.is_granted
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.credited_units == 100

        await benefit_grant_service.revoke_benefit(
            session, redis, customer, benefit, subscription=subscription
        )

        assert subscription_grant.is_revoked
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.credited_units == 0

    async def test_keeps_rollover_after_period_reset(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        subscription: Subscription,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="name", operator=FilterOperator.eq, value="usage"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        await reducer_service.sync_meter(session, meter)
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 100, "rollover": True},
        )
        customer_meter_repo = CustomerMeterRepository.from_session(session)

        await benefit_grant_service.grant_benefit(
            session, redis, customer, benefit, subscription=subscription
        )
        old_usage = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            name="usage",
            metadata={"tokens": 80},
        )
        await reducer_service.rollup(session, redis, organization.id, [old_usage])

        # Renewal boundary closes the period, then the payment fails
        reset_event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_reset,
            metadata={"meter_id": str(meter.id)},
        )
        await reducer_service.handle_system_event(session, reset_event)
        rollover_event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"meter_id": str(meter.id), "units": 20, "rollover": True},
        )
        await reducer_service.handle_system_event(session, rollover_event)
        await benefit_grant_service.revoke_benefit(
            session, redis, customer, benefit, subscription=subscription
        )

        # Usage while past_due belongs to the new period
        new_usage = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            name="usage",
            metadata={"tokens": 10},
        )
        await reducer_service.rollup(session, redis, organization.id, [new_usage])
        customer_meter = await customer_meter_repo.get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.credited_units == 20
        assert customer_meter.balance == 10

        await benefit_grant_service.grant_benefit(
            session, redis, customer, benefit, subscription=subscription
        )
        customer_meter = await customer_meter_repo.get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.credited_units == 120
        assert customer_meter.consumed_units == 10
        assert customer_meter.balance == 110

    async def test_skips_after_backdated_reset(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 100, "rollover": False},
        )
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_reset,
            metadata={"meter_id": str(meter.id)},
        )
        service = BenefitMeterCreditService(session, redis)
        grant_properties = await service.grant(benefit, customer, {})

        # Ingested after the credit, but timestamped before the earlier reset
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_reset,
            timestamp=utc_now() - timedelta(days=1),
            metadata={"meter_id": str(meter.id)},
        )

        result = await service.revoke(benefit, customer, grant_properties)

        assert result == grant_properties

    async def test_clamps_clawback_to_available_credits(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        await reducer_service.sync_meter(session, meter)
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 100, "rollover": False},
        )
        service = BenefitMeterCreditService(session, redis)
        grant_properties = await service.grant(benefit, customer, {})

        # Partial reversal reduces available non-rollover credits from 100 to 40
        reversal_event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"meter_id": str(meter.id), "units": -60, "rollover": False},
        )
        await reducer_service.handle_system_event(session, reversal_event)

        revoked_properties = await service.revoke(benefit, customer, grant_properties)
        assert revoked_properties["last_credited_units"] == -40

        customer_meter = await CustomerMeterRepository.from_session(
            session
        ).get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.credited_units == 0

        # A second revoke with zero available credits emits no event
        again = await service.revoke(benefit, customer, grant_properties)
        assert again == grant_properties

    async def test_seat_reassignment_grants_no_extra_credits(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product_recurring_seat_based: Product,
    ) -> None:
        subscription = await create_subscription_with_seats(
            save_fixture, product=product_recurring_seat_based, customer=customer
        )
        meter = await create_meter(
            save_fixture,
            organization=organization,
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="name", operator=FilterOperator.eq, value="usage"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        await reducer_service.sync_meter(session, meter)
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 1000, "rollover": False},
        )
        first_member = await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            email="first@example.com",
        )
        second_member = await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            email="second@example.com",
        )

        await benefit_grant_service.grant_benefit(
            session,
            redis,
            customer,
            benefit,
            member=first_member,
            subscription=subscription,
        )
        usage_event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            name="usage",
            metadata={"tokens": 1000},
        )
        await reducer_service.rollup(session, redis, organization.id, [usage_event])
        await benefit_grant_service.revoke_benefit(
            session,
            redis,
            customer,
            benefit,
            member=first_member,
            subscription=subscription,
        )
        await benefit_grant_service.grant_benefit(
            session,
            redis,
            customer,
            benefit,
            member=second_member,
            subscription=subscription,
        )

        customer_meter = await CustomerMeterRepository.from_session(
            session
        ).get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.credited_units == 1000
        assert customer_meter.consumed_units == 1000
        assert customer_meter.balance == 0

    async def test_clamped_revoke_preserves_subsequent_credits(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
        organization: Organization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        await reducer_service.sync_meter(session, meter)
        first_benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 100, "rollover": False},
        )
        second_benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 50, "rollover": False},
        )
        benefit_service = BenefitMeterCreditService(session, redis)
        grant_properties = await benefit_service.grant(first_benefit, customer, {})
        await benefit_service.revoke(first_benefit, customer, grant_properties)
        await benefit_service.revoke(first_benefit, customer, grant_properties)
        await benefit_service.grant(second_benefit, customer, {})

        customer_meter = await CustomerMeterRepository.from_session(
            session
        ).get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )

        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.consumed_units == Decimal(0)
        assert customer_meter.credited_units == Decimal(50)
        assert customer_meter.balance == Decimal(50)

    async def test_revoke_preserves_carried_overdraft(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        await reducer_service.sync_meter(session, meter)
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 2000, "rollover": False},
        )
        overdraft_event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={
                "meter_id": str(meter.id),
                "units": -123.5,
                "rollover": False,
                "reason": "overdraft",
            },
        )
        await reducer_service.handle_system_event(session, overdraft_event)
        service = BenefitMeterCreditService(session, redis)
        grant_properties = await service.grant(benefit, customer, {})

        revoked_properties = await service.revoke(benefit, customer, grant_properties)
        assert revoked_properties["last_credited_units"] == -2000

        customer_meter = await CustomerMeterRepository.from_session(
            session
        ).get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.credited_units == Decimal("-123.5")


@pytest.mark.anyio
class TestProrateMeterCredit:
    @pytest.mark.parametrize(
        ("prorate", "reset_cycle", "expected_credited_units"),
        [
            pytest.param(True, False, 100 - 50 + 500, id="prorated"),
            pytest.param(False, False, 1000, id="not prorated"),
            pytest.param(True, True, 1000, id="cycle reset"),
        ],
    )
    async def test_plan_change(
        self,
        prorate: bool,
        reset_cycle: bool,
        expected_credited_units: int,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        product_second: Product,
    ) -> None:
        now = utc_now()
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            current_period_start=now - timedelta(days=15),
            current_period_end=now + timedelta(days=15),
        )
        meter = await create_meter(save_fixture, organization=organization)
        await reducer_service.sync_meter(session, meter)
        old_benefit, new_benefit = [
            await create_benefit(
                save_fixture,
                organization=organization,
                type=BenefitType.meter_credit,
                properties={
                    "meter_id": str(meter.id),
                    "units": units,
                    "rollover": False,
                    "prorate": prorate,
                },
            )
            for units in (100, 1000)
        ]
        await benefit_grant_service.grant_benefit(
            session, redis, customer, old_benefit, subscription=subscription
        )

        plan_change = SubscriptionUpdate(
            subscription=subscription,
            product=product_second,
            applies_at=now,
            applied_at=now,
            new_cycle_start=(now if reset_cycle else subscription.current_period_start),
            proration_behavior=SubscriptionProrationBehavior.prorate,
        )
        await save_fixture(plan_change)
        await benefit_grant_service.revoke_benefit(
            session,
            redis,
            customer,
            old_benefit,
            subscription=subscription,
            plan_change_id=plan_change.id,
        )
        await benefit_grant_service.grant_benefit(
            session,
            redis,
            customer,
            new_benefit,
            subscription=subscription,
            plan_change_id=plan_change.id,
        )

        customer_meter = await CustomerMeterRepository.from_session(
            session
        ).get_by_customer_and_meter(
            customer.id, meter.id, options=(joinedload(CustomerMeter.customer),)
        )
        assert customer_meter is not None
        await customer_meter_service.apply_reducer_units(
            session, redis, [customer_meter]
        )
        assert customer_meter.credited_units == expected_credited_units

    async def test_superseded_plan_change_still_prorates(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
        product_second: Product,
    ) -> None:
        now = utc_now()
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            current_period_start=now - timedelta(days=15),
            current_period_end=now + timedelta(days=15),
        )
        first_change, second_change = (
            SubscriptionUpdate(
                subscription=subscription,
                product=new_product,
                applies_at=applies_at,
                applied_at=applies_at,
                new_cycle_start=subscription.current_period_start,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
            for new_product, applies_at in (
                (product_second, now - timedelta(days=5)),
                (product, now),
            )
        )
        await save_fixture(first_change)
        await save_fixture(second_change)
        meter = await create_meter(save_fixture, organization=organization)
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={
                "meter_id": str(meter.id),
                "units": 1000,
                "rollover": False,
                "prorate": True,
            },
        )

        grant = await benefit_grant_service.grant_benefit(
            session,
            redis,
            customer,
            benefit,
            subscription=subscription,
            plan_change_id=first_change.id,
        )

        assert grant.properties.get("last_credited_units") == 667

    async def test_later_seat_gets_and_returns_full_credits(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product_recurring_seat_based: Product,
    ) -> None:
        now = utc_now()
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product_recurring_seat_based,
            customer=customer,
            current_period_start=now - timedelta(days=20),
            current_period_end=now + timedelta(days=10),
        )
        changed_at = now - timedelta(days=15)
        await save_fixture(
            SubscriptionUpdate(
                subscription=subscription,
                product=product_recurring_seat_based,
                applies_at=changed_at,
                applied_at=changed_at,
                new_cycle_start=subscription.current_period_start,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        )
        seat_holder = await create_customer(save_fixture, organization=organization)
        await create_customer_seat(
            save_fixture,
            subscription=subscription,
            customer=seat_holder,
            status=SeatStatus.claimed,
            claimed_at=now,
        )
        meter = await create_meter(save_fixture, organization=organization)
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={
                "meter_id": str(meter.id),
                "units": 1000,
                "rollover": False,
                "prorate": True,
            },
        )

        grant = await benefit_grant_service.grant_benefit(
            session, redis, seat_holder, benefit, subscription=subscription
        )
        assert grant.properties.get("last_credited_units") == 1000

        revoked = await benefit_grant_service.revoke_benefit(
            session, redis, seat_holder, benefit, subscription=subscription
        )
        assert revoked.properties.get("last_credited_units") == -1000


@pytest.mark.anyio
class TestValidateProperties:
    @pytest.mark.auth
    async def test_valid(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        service = BenefitMeterCreditService(session, redis)

        properties = await service.validate_properties(
            auth_subject,
            organization,
            {"meter_id": str(meter.id), "units": 100, "rollover": False},
        )

        assert properties["meter_id"] == str(meter.id)

    @pytest.mark.auth
    async def test_meter_from_other_organization(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        organization_second: Organization,
    ) -> None:
        other_meter = await create_meter(save_fixture, organization=organization_second)
        service = BenefitMeterCreditService(session, redis)

        with pytest.raises(BenefitPropertiesValidationError):
            await service.validate_properties(
                auth_subject,
                organization,
                {"meter_id": str(other_meter.id), "units": 100, "rollover": False},
            )

    @pytest.mark.auth
    async def test_unknown_meter(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        service = BenefitMeterCreditService(session, redis)

        with pytest.raises(BenefitPropertiesValidationError):
            await service.validate_properties(
                auth_subject,
                organization,
                {"meter_id": str(uuid4()), "units": 100, "rollover": False},
            )
