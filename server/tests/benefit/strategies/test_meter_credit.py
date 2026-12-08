from datetime import timedelta
from uuid import uuid4

import asyncpg.exceptions
import pytest
from pytest_mock import MockerFixture
from sqlalchemy.exc import DBAPIError

from polar.auth.models import AuthSubject
from polar.benefit.grant.service import benefit_grant as benefit_grant_service
from polar.benefit.strategies.base.service import (
    BenefitPropertiesValidationError,
    BenefitRetriableError,
)
from polar.benefit.strategies.meter_credit.service import BenefitMeterCreditService
from polar.customer_meter.repository import CustomerMeterRepository
from polar.customer_meter.service import customer_meter as customer_meter_service
from polar.event.system import SystemEvent
from polar.kit.utils import utc_now
from polar.meter.aggregation import AggregationFunction, PropertyAggregation
from polar.meter.filter import Filter, FilterClause, FilterConjunction, FilterOperator
from polar.models import (
    Customer,
    Meter,
    Organization,
    Product,
    Subscription,
    User,
    UserOrganization,
)
from polar.models.benefit import BenefitType
from polar.models.event import EventSource
from polar.postgres import AsyncSession
from polar.redis import Redis
from polar.subscription.service import subscription as subscription_service
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_benefit,
    create_event,
    create_meter,
    create_order,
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
            customer.id, meter.id
        )

        assert customer_meter is not None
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
        ).get_by_customer_and_meter(customer.id, meter.id)
        assert customer_meter is not None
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
            customer.id, meter.id
        )

        assert customer_meter is not None
        assert customer_meter.customer_id == customer.id
        assert customer_meter.meter_id == meter.id
        assert customer_meter.credited_units == 100
        assert customer_meter.consumed_units == 0
        assert customer_meter.balance == 100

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
            customer.id, meter.id
        )
        assert customer_meter is not None
        assert customer_meter.balance == 100

        await benefit_grant_service.revoke_benefit(
            session, redis, customer, old_benefit, subscription=subscription
        )
        customer_meter = await customer_meter_repo.get_by_customer_and_meter(
            customer.id, meter.id
        )
        assert customer_meter is not None
        assert customer_meter.balance == 0

        await benefit_grant_service.grant_benefit(
            session, redis, customer, new_benefit, subscription=subscription
        )
        customer_meter = await customer_meter_repo.get_by_customer_and_meter(
            customer.id, meter.id
        )
        assert customer_meter is not None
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
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            name="usage",
            metadata={"tokens": 80},
        )
        await customer_meter_service.update_customer_meter(
            session, redis, customer, meter
        )

        customer_meter = await customer_meter_repo.get_by_customer_and_meter(
            customer.id, meter.id
        )
        assert customer_meter is not None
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
            customer.id, meter.id
        )
        assert customer_meter is not None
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
            customer.id, meter.id
        )
        assert customer_meter is not None
        assert customer_meter.credited_units == 200

        await benefit_grant_service.revoke_benefit(
            session, redis, customer, benefit, order=order
        )

        assert order_grant.is_revoked
        assert subscription_grant.is_granted
        assert customer_meter.credited_units == 100

        await benefit_grant_service.revoke_benefit(
            session, redis, customer, benefit, subscription=subscription
        )

        assert subscription_grant.is_revoked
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
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            name="usage",
            metadata={"tokens": 80},
        )

        # Renewal boundary closes the period, then the payment fails
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_reset,
            metadata={"meter_id": str(meter.id)},
        )
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"meter_id": str(meter.id), "units": 20, "rollover": True},
        )
        await benefit_grant_service.revoke_benefit(
            session, redis, customer, benefit, subscription=subscription
        )

        # Usage while past_due belongs to the new period
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            name="usage",
            metadata={"tokens": 10},
        )
        await customer_meter_service.update_customer_meter(
            session, redis, customer, meter
        )
        customer_meter = await customer_meter_repo.get_by_customer_and_meter(
            customer.id, meter.id
        )
        assert customer_meter is not None
        assert customer_meter.credited_units == 20
        assert customer_meter.balance == 10

        await benefit_grant_service.grant_benefit(
            session, redis, customer, benefit, subscription=subscription
        )
        customer_meter = await customer_meter_repo.get_by_customer_and_meter(
            customer.id, meter.id
        )
        assert customer_meter is not None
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
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 100, "rollover": False},
        )
        service = BenefitMeterCreditService(session, redis)
        grant_properties = await service.grant(benefit, customer, {})

        # Partial reversal reduces available non-rollover credits from 100 to 40
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"meter_id": str(meter.id), "units": -60, "rollover": False},
        )

        revoked_properties = await service.revoke(benefit, customer, grant_properties)
        assert revoked_properties["last_credited_units"] == -40

        customer_meter = await CustomerMeterRepository.from_session(
            session
        ).get_by_customer_and_meter(customer.id, meter.id)
        assert customer_meter is not None
        assert customer_meter.credited_units == 0

        # A second revoke with zero available credits emits no event
        again = await service.revoke(benefit, customer, grant_properties)
        assert again == grant_properties

    async def test_revoke_retries_when_customer_meter_locked(
        self,
        mocker: MockerFixture,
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
        service = BenefitMeterCreditService(session, redis)
        grant_properties = await service.grant(benefit, customer, {})

        lock_error = DBAPIError(
            "SELECT 1",
            None,
            asyncpg.exceptions.LockNotAvailableError("could not obtain lock"),
        )
        mocker.patch.object(
            CustomerMeterRepository, "get_or_create", side_effect=lock_error
        )

        with pytest.raises(BenefitRetriableError):
            await service.revoke(benefit, customer, grant_properties)

    async def test_revoke_uses_snapshotted_rollover_after_benefit_update(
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
        service = BenefitMeterCreditService(session, redis)
        grant_properties = await service.grant(benefit, customer, {})
        assert grant_properties["last_credited_rollover"] is False

        # Merchant flips rollover on the benefit in place after granting
        benefit.properties = {**benefit.properties, "rollover": True}
        await save_fixture(benefit)

        revoked_properties = await service.revoke(benefit, customer, grant_properties)
        assert revoked_properties["last_credited_units"] == -100
        assert revoked_properties["last_credited_rollover"] is False

        customer_meter = await CustomerMeterRepository.from_session(
            session
        ).get_by_customer_and_meter(customer.id, meter.id)
        assert customer_meter is not None
        assert customer_meter.credited_units == 0

    async def test_revoke_legacy_org_clamps_using_running_sum(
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
        # Pre-deploy negative dip before grant: raw SUM is 50, legacy running sum is 100
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={"meter_id": str(meter.id), "units": -50, "rollover": False},
        )
        service = BenefitMeterCreditService(session, redis)
        grant_properties = await service.grant(benefit, customer, {})

        revoked_properties = await service.revoke(benefit, customer, grant_properties)
        assert revoked_properties["last_credited_units"] == -100

        customer_meter = await CustomerMeterRepository.from_session(
            session
        ).get_by_customer_and_meter(customer.id, meter.id)
        assert customer_meter is not None
        assert customer_meter.credited_units == 0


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
