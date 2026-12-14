from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import ANY

import pytest
from pytest_mock import MockerFixture

from polar.billing_interval.service import billing_interval as billing_interval_service
from polar.enums import SubscriptionRecurringInterval
from polar.models import Customer, Meter, Organization
from polar.reducer.service import reducer as reducer_service
from polar.reducer.tasks import seal
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_active_subscription, create_product


@pytest.mark.anyio
class TestSeal:
    async def test_splits_at_interval_boundaries_up_to_the_reset(
        self, mocker: MockerFixture, customer: Customer, meter: Meter
    ) -> None:
        seal_at = datetime(2026, 10, 7, 12, tzinfo=UTC)
        boundaries = (datetime(2026, 10, 7, 11, 30, tzinfo=UTC),)
        get_boundaries = mocker.patch.object(
            billing_interval_service, "get_boundaries", return_value=boundaries
        )
        reducer_seal = mocker.patch.object(reducer_service, "seal")

        await seal(customer.id, meter.id, seal_at.isoformat())

        get_boundaries.assert_awaited_once_with(ANY, customer, meter.id, until=seal_at)
        reducer_seal.assert_awaited_once_with(
            ANY, customer, meter.id, at=seal_at, boundaries=boundaries
        )

    async def test_deleted_customer(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        customer: Customer,
        meter: Meter,
    ) -> None:
        customer.set_deleted_at()
        await save_fixture(customer)
        seal_at = datetime(2026, 10, 7, 12, tzinfo=UTC)
        mocker.patch.object(billing_interval_service, "get_boundaries", return_value=())
        reducer_seal = mocker.patch.object(reducer_service, "seal")

        await seal(customer.id, meter.id, seal_at.isoformat())

        reducer_seal.assert_awaited_once_with(
            ANY, customer, meter.id, at=seal_at, boundaries=()
        )

    @pytest.mark.parametrize("reducer_billing", [True, False])
    async def test_refreshes_subscription_meters_on_reducer_billing(
        self,
        reducer_billing: bool,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        organization.feature_settings = {"reducer_billing_enabled": reducer_billing}
        await save_fixture(organization)
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(100), None, "usd")],
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        mocker.patch.object(reducer_service, "seal")
        enqueue_job = mocker.patch("polar.reducer.tasks.enqueue_job")

        await seal(
            customer.id, meter.id, datetime(2026, 10, 7, 12, tzinfo=UTC).isoformat()
        )

        if reducer_billing:
            enqueue_job.assert_called_once_with(
                "subscription.update_meters", subscription.id
            )
        else:
            enqueue_job.assert_not_called()
