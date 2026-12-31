from datetime import timedelta

import pytest
from pytest_mock import MockerFixture

from polar.customer_meter.service import customer_meter as customer_meter_service
from polar.customer_meter.tasks import CustomerDoesNotExist, update_customer
from polar.models import Customer
from polar.worker import get_message_timestamp
from tests.fixtures.database import SaveFixture


@pytest.mark.anyio
class TestUpdateCustomer:
    @pytest.mark.parametrize(
        "enqueued_after_deletion",
        [
            pytest.param(timedelta(seconds=-1), id="before deletion"),
            pytest.param(timedelta(milliseconds=50), id="by concurrent transaction"),
        ],
    )
    async def test_deleted_customer_race(
        self,
        enqueued_after_deletion: timedelta,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        customer: Customer,
    ) -> None:
        customer.deleted_at = get_message_timestamp() - enqueued_after_deletion
        await save_fixture(customer)
        update_customer_mock = mocker.patch.object(
            customer_meter_service, "update_customer"
        )

        await update_customer(customer.id)

        update_customer_mock.assert_not_called()

    async def test_enqueued_long_after_deletion(
        self,
        save_fixture: SaveFixture,
        customer: Customer,
    ) -> None:
        customer.deleted_at = get_message_timestamp() - timedelta(minutes=5)
        await save_fixture(customer)

        with pytest.raises(CustomerDoesNotExist):
            await update_customer(customer.id)
