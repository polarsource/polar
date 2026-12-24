from datetime import timedelta

import pytest

from polar.kit.utils import utc_now
from polar.models import Account, Customer, Payment
from polar.models.transaction import PlatformFeeType, TransactionType
from polar.postgres import AsyncSession
from polar.transaction.repository import TransactionRepository
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_dispute,
    create_order,
    create_refund,
)
from tests.transaction.conftest import create_transaction


@pytest.mark.anyio
class TestSetUnpaidTransactionsPayout:
    async def test_released_refunds_and_disputes(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        account: Account,
        customer: Customer,
        payment: Payment,
    ) -> None:
        now = utc_now()
        yesterday = now - timedelta(days=1)
        order = await create_order(save_fixture, customer=customer)
        refund = await create_refund(save_fixture, order, payment)
        dispute = await create_dispute(save_fixture, order, payment)

        released_sale = await create_transaction(
            save_fixture,
            account=account,
            amount=1000,
            created_at=now - timedelta(days=10),
        )
        refund_debit = await create_transaction(
            save_fixture,
            account=account,
            amount=-1000,
            created_at=yesterday,
            refund=refund,
        )
        refund_fee_give_back = await create_transaction(
            save_fixture,
            account=account,
            amount=50,
            created_at=yesterday,
            refund=refund,
            platform_fee_type=PlatformFeeType.payment,
        )
        dispute_debit = await create_transaction(
            save_fixture,
            account=account,
            amount=-1000,
            created_at=yesterday,
            dispute=dispute,
        )
        await create_transaction(
            save_fixture, account=account, amount=1000, created_at=yesterday
        )
        await create_transaction(
            save_fixture,
            account=account,
            amount=-50,
            created_at=yesterday,
            platform_fee_type=PlatformFeeType.payment,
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

        new_payout_transaction = await create_transaction(
            save_fixture, type=TransactionType.payout, account=account, amount=-1050
        )

        repository = TransactionRepository.from_session(session)
        await repository.set_unpaid_transactions_payout(
            account.id, new_payout_transaction.id
        )

        paid_transactions = await repository.get_all_paid_transactions_by_payout(
            new_payout_transaction.id
        )
        assert {transaction.id for transaction in paid_transactions} == {
            released_sale.id,
            refund_debit.id,
            refund_fee_give_back.id,
            dispute_debit.id,
        }
