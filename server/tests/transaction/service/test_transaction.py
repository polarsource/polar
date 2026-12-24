from datetime import timedelta

import pytest

from polar.auth.models import AuthSubject
from polar.kit.pagination import PaginationParams
from polar.kit.utils import utc_now
from polar.models import Account, Transaction, User, UserOrganization
from polar.models.transaction import PlatformFeeType, TransactionType
from polar.postgres import AsyncSession
from polar.transaction.repository import TransactionRepository
from polar.transaction.service.transaction import transaction as transaction_service
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.transaction.conftest import create_transaction


@pytest.mark.anyio
class TestSearch:
    @pytest.mark.auth(AuthSubjectFixture(subject="user_second"))
    async def test_no_access(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        all_transactions: list[Transaction],
    ) -> None:
        results, count = await transaction_service.search(
            session, auth_subject, pagination=PaginationParams(1, 10)
        )

        assert count == 0
        assert len(results) == 0

    @pytest.mark.auth
    async def test_no_filter(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        readable_user_transactions: list[Transaction],
        all_transactions: list[Transaction],
    ) -> None:
        results, count = await transaction_service.search(
            session, auth_subject, pagination=PaginationParams(1, 10)
        )

        assert count == len(readable_user_transactions)
        assert len(results) == len(readable_user_transactions)

        readable_user_transactions_id = [t.id for t in readable_user_transactions]

        for result in results:
            assert result.id in readable_user_transactions_id
            # Check that relationships are eagerly loaded
            _ = result.issue_reward
            _ = result.order
            if result.order is not None:
                _ = result.order.product

    @pytest.mark.auth
    async def test_filter_type(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        account: Account,
        user_organization: UserOrganization,
        readable_user_transactions: list[Transaction],
        all_transactions: list[Transaction],
    ) -> None:
        # then
        session.expunge_all()

        results, count = await transaction_service.search(
            session,
            auth_subject,
            type=TransactionType.payout,
            pagination=PaginationParams(1, 10),
        )

        payout_transactions_id = [
            t.id for t in readable_user_transactions if t.type == TransactionType.payout
        ]

        assert count == len(payout_transactions_id)
        assert len(results) == len(payout_transactions_id)

        for result in results:
            assert result.id in payout_transactions_id

    @pytest.mark.auth
    async def test_filter_account(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        account: Account,
        user_organization: UserOrganization,
        account_transactions: list[Transaction],
        all_transactions: list[Transaction],
    ) -> None:
        # then
        session.expunge_all()

        results, count = await transaction_service.search(
            session,
            auth_subject,
            account_id=account.id,
            pagination=PaginationParams(1, 10),
        )

        assert count == len(account_transactions)
        assert len(results) == len(account_transactions)

        account_transactions_id = [t.id for t in account_transactions]

        for result in results:
            assert result.id in account_transactions_id


@pytest.mark.anyio
class TestGetSummary:
    @pytest.mark.parametrize("reversed_amount", [400, 1000])
    async def test_reversal_follows_sale_across_payouts(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        account: Account,
        reversed_amount: int,
    ) -> None:
        now = utc_now()
        repository = TransactionRepository.from_session(session)
        aged = await create_transaction(
            save_fixture,
            account=account,
            amount=5000,
            created_at=now - timedelta(days=10),
        )
        sale = await create_transaction(
            save_fixture,
            account=account,
            amount=1000,
            created_at=now - timedelta(days=3),
        )
        reversal = await create_transaction(
            save_fixture, account=account, amount=-reversed_amount
        )
        reversal.balance_reversal_transaction = sale
        await session.flush()

        net = 1000 - reversed_amount
        summary = await transaction_service.get_summary(session, account)
        assert summary.available_balance.amount == 5000
        assert summary.held_balance.amount == net
        assert summary.held_balance.next_release_amount == net
        assert summary.held_balance.next_release_at == (
            now + timedelta(days=4) if net else None
        )

        assert (
            summary.held_balance.fully_available_at
            == summary.held_balance.next_release_at
        )

        first = await create_transaction(
            save_fixture, account=account, type=TransactionType.payout, amount=-5000
        )
        await repository.set_transactions_payout(
            [
                transaction_id
                for transaction_id, _ in (
                    await repository.get_payable_transactions_for_update(account.id)
                )
            ],
            first.id,
        )
        assert [
            row.id
            for row in await repository.get_all_paid_transactions_by_payout(first.id)
        ] == [aged.id]

        account.payout_transaction_delay = timedelta(days=2)
        other = await create_transaction(
            save_fixture,
            account=account,
            amount=2000,
            created_at=now - timedelta(days=8),
        )
        await session.flush()
        summary = await transaction_service.get_summary(session, account)
        assert summary.available_balance.amount == 2000 + net
        assert summary.held_balance.amount == 0

        second = await create_transaction(
            save_fixture,
            account=account,
            type=TransactionType.payout,
            amount=-(2000 + net),
        )
        await repository.set_transactions_payout(
            [
                transaction_id
                for transaction_id, _ in (
                    await repository.get_payable_transactions_for_update(account.id)
                )
            ],
            second.id,
        )
        assert {
            row.id
            for row in await repository.get_all_paid_transactions_by_payout(second.id)
        } == {sale.id, reversal.id, other.id}
        summary = await transaction_service.get_summary(session, account)
        assert summary.available_balance.amount == summary.balance.amount == 0

    async def test_dispute_fee_is_available_while_principal_is_held(
        self, session: AsyncSession, save_fixture: SaveFixture, account: Account
    ) -> None:
        sale = await create_transaction(save_fixture, account=account, amount=1000)
        fee = await create_transaction(
            save_fixture,
            account=account,
            amount=-150,
            platform_fee_type=PlatformFeeType.dispute,
        )
        fee.balance_reversal_transaction = sale
        await session.flush()

        summary = await transaction_service.get_summary(session, account)
        assert summary.available_balance.amount == -150
        assert summary.held_balance.amount == 1000

    async def test_reversal_of_paid_sale_after_delay_increase(
        self, session: AsyncSession, save_fixture: SaveFixture, account: Account
    ) -> None:
        payout = await create_transaction(
            save_fixture, account=account, type=TransactionType.payout, amount=-1000
        )
        sale = await create_transaction(
            save_fixture, account=account, amount=1000, payout_transaction=payout
        )
        reversal = await create_transaction(save_fixture, account=account, amount=-1000)
        reversal.balance_reversal_transaction = sale
        await session.flush()
        summary = await transaction_service.get_summary(session, account)
        assert summary.available_balance.amount == -1000
        assert summary.held_balance.amount == 0

    async def test_no_transaction(
        self, session: AsyncSession, account: Account
    ) -> None:
        summary = await transaction_service.get_summary(session, account)

        assert summary.balance.currency == "usd"
        assert summary.balance.amount == 0

        assert summary.payout.currency == "usd"
        assert summary.payout.amount == 0

        assert summary.held_balance.amount == 0
        assert summary.held_balance.next_release_at is None
        assert summary.held_balance.next_release_amount == 0
        assert summary.held_balance.fully_available_at is None

    async def test_valid(
        self, session: AsyncSession, save_fixture: SaveFixture, account: Account
    ) -> None:
        now = utc_now()

        # Create an old balance transaction (8 days ago - should be available)
        await create_transaction(
            save_fixture,
            type=TransactionType.balance,
            account=account,
            amount=1000,
            currency="usd",
            account_currency="usd",
            created_at=now - timedelta(days=8),
        )

        # Create a recent balance transaction (2 days ago - should NOT be available)
        await create_transaction(
            save_fixture,
            type=TransactionType.balance,
            account=account,
            amount=500,
            currency="usd",
            account_currency="usd",
            created_at=now - timedelta(days=2),
        )

        # Create a payout transaction (2 days ago - should ALWAYS be available)
        await create_transaction(
            save_fixture,
            type=TransactionType.payout,
            account=account,
            amount=-2000,
            currency="usd",
            account_currency="usd",
            created_at=now - timedelta(days=2),
        )

        # Create a payout fee (2 days ago - should ALWAYS be available)
        await create_transaction(
            save_fixture,
            type=TransactionType.balance,
            account=account,
            amount=-100,
            currency="usd",
            account_currency="usd",
            created_at=now - timedelta(days=2),
            platform_fee_type=PlatformFeeType.payout,
        )

        summary = await transaction_service.get_summary(session, account)

        # Total balance should include all transactions
        assert summary.balance.amount == 1000 + 500 - 2000 - 100

        # Available balance should exclude recent non-payout transactions
        # old_balance (1000) + payout (-2000) = -1000
        # recent_balance (500) is excluded because it's only 2 days old (< 7 days)
        assert summary.available_balance.amount == 1000 - 2000 - 100

        # Payout balance should include all payouts
        assert summary.payout.amount == -2000

        assert summary.held_balance.amount == 500
        assert summary.held_balance.next_release_amount == 500
        assert summary.held_balance.next_release_at == now + timedelta(days=5)
        assert summary.held_balance.fully_available_at == now + timedelta(days=5)

    async def test_held_release_schedule(
        self, session: AsyncSession, save_fixture: SaveFixture, account: Account
    ) -> None:
        now = utc_now()

        await create_transaction(
            save_fixture,
            type=TransactionType.balance,
            account=account,
            amount=1000,
            account_currency="usd",
            created_at=now - timedelta(days=10),
        )
        for amount in (300, 200):
            await create_transaction(
                save_fixture,
                type=TransactionType.balance,
                account=account,
                amount=amount,
                account_currency="usd",
                created_at=now - timedelta(days=5),
            )
        await create_transaction(
            save_fixture,
            type=TransactionType.balance,
            account=account,
            amount=-100,
            account_currency="usd",
            created_at=now - timedelta(days=3),
        )

        summary = await transaction_service.get_summary(session, account)

        assert summary.held_balance.amount == 400
        assert summary.held_balance.next_release_amount == 500
        assert summary.held_balance.next_release_at == now + timedelta(days=2)
        assert summary.held_balance.fully_available_at == now + timedelta(days=4)

    async def test_held_negative_release_skipped(
        self, session: AsyncSession, save_fixture: SaveFixture, account: Account
    ) -> None:
        now = utc_now()

        await create_transaction(
            save_fixture,
            type=TransactionType.balance,
            account=account,
            amount=-100,
            account_currency="usd",
            created_at=now - timedelta(days=6),
        )
        await create_transaction(
            save_fixture,
            type=TransactionType.balance,
            account=account,
            amount=500,
            account_currency="usd",
            created_at=now - timedelta(days=2),
        )

        summary = await transaction_service.get_summary(session, account)

        assert summary.held_balance.amount == 400
        assert summary.held_balance.next_release_amount == 500
        assert summary.held_balance.next_release_at == now + timedelta(days=5)
        assert summary.held_balance.fully_available_at == now + timedelta(days=5)

    async def test_held_negative_only(
        self, session: AsyncSession, save_fixture: SaveFixture, account: Account
    ) -> None:
        now = utc_now()

        await create_transaction(
            save_fixture,
            type=TransactionType.balance,
            account=account,
            amount=-100,
            account_currency="usd",
            created_at=now - timedelta(days=2),
        )

        summary = await transaction_service.get_summary(session, account)

        assert summary.held_balance.amount == -100
        assert summary.held_balance.next_release_at is None
        assert summary.held_balance.next_release_amount == 0
        assert summary.held_balance.fully_available_at == now + timedelta(days=5)
