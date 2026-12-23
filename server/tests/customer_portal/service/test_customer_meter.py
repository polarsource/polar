import uuid
from datetime import timedelta
from decimal import Decimal

import pytest

from polar.auth.models import AuthSubject
from polar.customer_portal.service.customer_meter import (
    customer_meter as customer_meter_service,
)
from polar.customer_portal.sorting.customer_meter import (
    CustomerCustomerMeterSortProperty,
)
from polar.enums import SubscriptionRecurringInterval
from polar.kit.db.postgres import AsyncSession
from polar.kit.pagination import PaginationParams
from polar.kit.utils import utc_now
from polar.meter.aggregation import AggregationFunction, PropertyAggregation
from polar.models import (
    Customer,
    CustomerMeter,
    Organization,
    ReducerBucket,
    SubscriptionMeter,
)
from polar.models.reducer import ReducerKind
from polar.redis import Redis
from polar.reducer.repository import ReducerRepository
from polar.reducer.service import REDUCER_BUCKET_SIZE, get_reducer_bucket_start
from polar.reducer.service import reducer as reducer_service
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_meter,
    create_product,
)


@pytest.mark.anyio
class TestList:
    @pytest.mark.auth(AuthSubjectFixture(subject="customer"))
    async def test_query_filters_by_meter_name(
        self,
        auth_subject: AuthSubject[Customer],
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        customer: Customer,
    ) -> None:
        from polar.enums import SubscriptionRecurringInterval
        from tests.fixtures.random_objects import create_product

        # Create meters with different names
        meter_match = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="API Requests Meter",
        )
        meter_no_match = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Storage Usage Meter",
        )

        # Create a product and subscription for the customer
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        # Create SubscriptionMeters to make the meters readable
        subscription_meter_match = SubscriptionMeter(
            subscription_id=subscription.id,
            meter_id=meter_match.id,
        )
        subscription_meter_no_match = SubscriptionMeter(
            subscription_id=subscription.id,
            meter_id=meter_no_match.id,
        )
        await save_fixture(subscription_meter_match)
        await save_fixture(subscription_meter_no_match)

        # Create CustomerMeters
        customer_meter_match = CustomerMeter(
            customer=customer,
            meter=meter_match,
            consumed_units=Decimal(0),
            credited_units=0,
            balance=Decimal(0),
        )
        customer_meter_no_match = CustomerMeter(
            customer=customer,
            meter=meter_no_match,
            consumed_units=Decimal(0),
            credited_units=0,
            balance=Decimal(0),
        )
        await save_fixture(customer_meter_match)
        await save_fixture(customer_meter_no_match)

        results, count = await customer_meter_service.list(
            session,
            redis,
            auth_subject,
            query="API Requests",
            pagination=PaginationParams(1, 10),
        )

        assert count == 1
        assert results[0].meter.name == "API Requests Meter"

    @pytest.mark.auth(AuthSubjectFixture(subject="customer"))
    async def test_query_escapes_percent_character(
        self,
        auth_subject: AuthSubject[Customer],
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        customer: Customer,
    ) -> None:
        """Test that % in query is treated as literal, not wildcard."""
        from polar.enums import SubscriptionRecurringInterval
        from tests.fixtures.random_objects import create_product

        meter_with_percent = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="50% Discount Meter",
        )
        meter_without_percent = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Half Price Meter",
        )

        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        subscription_meter_with = SubscriptionMeter(
            subscription_id=subscription.id,
            meter_id=meter_with_percent.id,
        )
        subscription_meter_without = SubscriptionMeter(
            subscription_id=subscription.id,
            meter_id=meter_without_percent.id,
        )
        await save_fixture(subscription_meter_with)
        await save_fixture(subscription_meter_without)

        customer_meter_with = CustomerMeter(
            customer=customer,
            meter=meter_with_percent,
            consumed_units=Decimal(0),
            credited_units=0,
            balance=Decimal(0),
        )
        customer_meter_without = CustomerMeter(
            customer=customer,
            meter=meter_without_percent,
            consumed_units=Decimal(0),
            credited_units=0,
            balance=Decimal(0),
        )
        await save_fixture(customer_meter_with)
        await save_fixture(customer_meter_without)

        results, count = await customer_meter_service.list(
            session,
            redis,
            auth_subject,
            query="50%",
            pagination=PaginationParams(1, 10),
        )

        assert count == 1
        assert results[0].meter.name == "50% Discount Meter"

    @pytest.mark.auth(AuthSubjectFixture(subject="customer"))
    async def test_query_escapes_underscore_character(
        self,
        auth_subject: AuthSubject[Customer],
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        customer: Customer,
    ) -> None:
        """Test that _ in query is treated as literal, not single-char wildcard."""
        from polar.enums import SubscriptionRecurringInterval
        from tests.fixtures.random_objects import create_product

        meter_with_underscore = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="api_calls",
        )
        meter_without_underscore = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="apiXcalls",
        )

        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        subscription_meter_with = SubscriptionMeter(
            subscription_id=subscription.id,
            meter_id=meter_with_underscore.id,
        )
        subscription_meter_without = SubscriptionMeter(
            subscription_id=subscription.id,
            meter_id=meter_without_underscore.id,
        )
        await save_fixture(subscription_meter_with)
        await save_fixture(subscription_meter_without)

        customer_meter_with = CustomerMeter(
            customer=customer,
            meter=meter_with_underscore,
            consumed_units=Decimal(0),
            credited_units=0,
            balance=Decimal(0),
        )
        customer_meter_without = CustomerMeter(
            customer=customer,
            meter=meter_without_underscore,
            consumed_units=Decimal(0),
            credited_units=0,
            balance=Decimal(0),
        )
        await save_fixture(customer_meter_with)
        await save_fixture(customer_meter_without)

        results, count = await customer_meter_service.list(
            session,
            redis,
            auth_subject,
            query="api_calls",
            pagination=PaginationParams(1, 10),
        )

        assert count == 1
        assert results[0].meter.name == "api_calls"

    @pytest.mark.auth(AuthSubjectFixture(subject="customer"))
    async def test_sorts_by_reducer_units_ignoring_stored_columns(
        self,
        auth_subject: AuthSubject[Customer],
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        customer: Customer,
    ) -> None:
        meter_low = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Low Usage",
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        meter_high = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="High Usage",
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        for meter in (meter_low, meter_high):
            await reducer_service.sync_meter(session, meter)

        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        bucket_start = get_reducer_bucket_start(utc_now() - timedelta(hours=2))
        bucket_end = bucket_start + REDUCER_BUCKET_SIZE
        for meter, stored_consumed, bucket_consumed in [
            (meter_low, Decimal(999), Decimal(10)),
            (meter_high, Decimal(1), Decimal(50)),
        ]:
            await save_fixture(
                SubscriptionMeter(subscription=subscription, meter=meter)
            )
            await save_fixture(
                CustomerMeter(
                    customer=customer,
                    meter=meter,
                    consumed_units=stored_consumed,
                    credited_units=Decimal(0),
                    balance=-stored_consumed,
                )
            )
            usage_reducer = await ReducerRepository.from_session(
                session
            ).get_by_meter_and_kind(meter.id, ReducerKind.usage)
            assert usage_reducer is not None
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=usage_reducer,
                    customer=customer,
                    bucket_start=bucket_start,
                    bucket_end=bucket_end,
                    count=1,
                    sum=bucket_consumed,
                    min=bucket_consumed,
                    max=bucket_consumed,
                )
            )

        results, count = await customer_meter_service.list(
            session,
            redis,
            auth_subject,
            pagination=PaginationParams(1, 10),
            sorting=[(CustomerCustomerMeterSortProperty.consumed_units, True)],
        )

        assert count == 2
        assert [r.meter_id for r in results] == [meter_high.id, meter_low.id]
