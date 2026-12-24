from datetime import timedelta

import pytest

from polar.kit.utils import utc_now
from polar.models import Account, Transaction
from polar.models.transaction import PlatformFeeType, TransactionType
from polar.postgres import AsyncSession
from polar.transaction.repository import TransactionRepository
from tests.fixtures.database import SaveFixture
from tests.transaction.conftest import create_transaction


async def create_reversal(
    save_fixture: SaveFixture,
    *,
    account: Account,
    original: Transaction,
    amount: int,
    platform_fee_type: PlatformFeeType | None = None,
) -> Transaction:
    reversal = await create_transaction(
        save_fixture,
        account=account,
        amount=amount,
        platform_fee_type=platform_fee_type,
    )
    reversal.balance_reversal_transaction = original
    await save_fixture(reversal)
    return reversal


@pytest.mark.anyio
class TestGetPayableTransactionsForUpdate:
    async def test_reversals_follow_their_sale(
        self, session: AsyncSession, save_fixture: SaveFixture, account: Account
    ) -> None:
        now = utc_now()
        released_sale = await create_transaction(
            save_fixture,
            account=account,
            amount=1000,
            created_at=now - timedelta(days=10),
        )
        released_sale_refund = await create_reversal(
            save_fixture, account=account, original=released_sale, amount=-400
        )
        held_sale = await create_transaction(
            save_fixture,
            account=account,
            amount=1000,
            created_at=now - timedelta(days=1),
        )
        await create_reversal(
            save_fixture,
            account=account,
            original=held_sale,
            amount=-50,
            platform_fee_type=PlatformFeeType.payment,
        )
        await create_reversal(
            save_fixture, account=account, original=held_sale, amount=-1000
        )
        held_sale_dispute_fee = await create_reversal(
            save_fixture,
            account=account,
            original=held_sale,
            amount=-150,
            platform_fee_type=PlatformFeeType.dispute,
        )
        payout_transaction = await create_transaction(
            save_fixture, type=TransactionType.payout, account=account, amount=-500
        )
        await create_transaction(
            save_fixture,
            account=account,
            amount=500,
            created_at=now - timedelta(days=10),
            payout_transaction=payout_transaction,
        )

        repository = TransactionRepository.from_session(session)
        payable_transactions = await repository.get_payable_transactions_for_update(
            account.id
        )

        assert set(payable_transactions) == {
            (released_sale.id, 1000),
            (released_sale_refund.id, -400),
            (held_sale_dispute_fee.id, -150),
        }
