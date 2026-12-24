from datetime import timedelta

import pytest

from polar.auth.models import AuthSubject
from polar.kit.pagination import PaginationParams
from polar.kit.utils import utc_now
from polar.models import (
    Account,
    Customer,
    Payment,
    Transaction,
    User,
    UserOrganization,
)
from polar.models.transaction import PlatformFeeType, TransactionType
from polar.postgres import AsyncSession
from polar.transaction.service.transaction import transaction as transaction_service
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_dispute,
    create_order,
    create_refund,
)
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

    async def test_refund_and_dispute_not_held(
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

        await create_transaction(
            save_fixture,
            account=account,
            amount=20000,
            account_currency="usd",
            created_at=now - timedelta(days=10),
        )
        await create_transaction(
            save_fixture,
            account=account,
            amount=-10000,
            account_currency="usd",
            created_at=yesterday,
            refund=refund,
        )
        await create_transaction(
            save_fixture,
            account=account,
            amount=500,
            account_currency="usd",
            created_at=yesterday,
            refund=refund,
            platform_fee_type=PlatformFeeType.payment,
        )
        await create_transaction(
            save_fixture,
            account=account,
            amount=-5000,
            account_currency="usd",
            created_at=yesterday,
            dispute=dispute,
        )
        await create_transaction(
            save_fixture,
            account=account,
            amount=1000,
            account_currency="usd",
            created_at=now - timedelta(days=2),
        )
        await create_transaction(
            save_fixture,
            account=account,
            amount=-50,
            account_currency="usd",
            created_at=now - timedelta(days=2),
            platform_fee_type=PlatformFeeType.payment,
        )

        summary = await transaction_service.get_summary(session, account)

        assert summary.available_balance.amount == 20000 - 10000 + 500 - 5000
        assert summary.held_balance.amount == 1000 - 50
        assert summary.held_balance.next_release_amount == 1000 - 50
