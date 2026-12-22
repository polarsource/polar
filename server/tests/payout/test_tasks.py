from types import SimpleNamespace

import pytest
from pytest_mock import MockerFixture

from polar.models import Account, Organization, User
from polar.models.payout import PayoutStatus
from polar.payout.tasks import trigger_payout
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_payout, create_payout_account


@pytest.mark.anyio
class TestTriggerPayout:
    async def test_replayed_job(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        organization: Organization,
        account: Account,
        user: User,
    ) -> None:
        payout_account = await create_payout_account(save_fixture, organization, user)
        payout = await create_payout(
            save_fixture,
            account=account,
            payout_account=payout_account,
            status=PayoutStatus.pending,
        )
        mocker.patch(
            "polar.payout.service.stripe_service.retrieve_balance",
            return_value=("usd", 2000),
        )
        create = mocker.patch(
            "stripe.Payout.create_async", return_value=SimpleNamespace(id="po_test")
        )

        await trigger_payout(payout.id)
        await trigger_payout(payout.id)

        create.assert_awaited_once()
        assert (
            create.call_args.kwargs["idempotency_key"]
            == f"polar:payout:{payout.id}:initial"
        )
