from collections.abc import Sequence
from itertools import batched
from uuid import UUID

from sqlalchemy import Select, and_, case, func, or_, select, update
from sqlalchemy.orm import aliased, selectinload

from polar.kit.repository import (
    Options,
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
)
from polar.models import Account, Order, Payment, Transaction
from polar.models.transaction import PlatformFeeType, TransactionType

original_balance = aliased(Transaction, name="original_balance")
payout_release_at = case(
    (
        or_(
            Transaction.payout_transaction_id.is_not(None),
            original_balance.payout_transaction_id.is_not(None),
            Transaction.platform_fee_type == PlatformFeeType.dispute,
        ),
        func.now(),
    ),
    else_=func.coalesce(original_balance.created_at, Transaction.created_at)
    + Account.payout_transaction_delay,
)


class TransactionRepository(
    RepositorySoftDeletionIDMixin[Transaction, UUID],
    RepositorySoftDeletionMixin[Transaction],
    RepositoryBase[Transaction],
):
    model = Transaction

    async def get_payable_transactions_for_update(
        self, account: UUID
    ) -> Sequence[tuple[UUID, int]]:
        statement = (
            select(Transaction.id, Transaction.amount)
            .join(Account, Account.id == Transaction.account_id)
            .outerjoin(
                original_balance,
                original_balance.id == Transaction.balance_reversal_transaction_id,
            )
            .where(
                ~Transaction.is_deleted,
                Transaction.account_id == account,
                Transaction.payout_transaction_id.is_(None),
                or_(
                    # Balance transactions that are either :
                    # * Ready to be paid out (after the payout delay)
                    # * Payout fees we just incurred (we need to pay them out immediately)
                    and_(
                        Transaction.type == TransactionType.balance,
                        or_(
                            payout_release_at <= func.now(),
                            Transaction.platform_fee_type.in_(
                                PlatformFeeType.payout_fee_types()
                            ),
                        ),
                    ),
                    # Payout reversal transactions should always be included
                    Transaction.type == TransactionType.payout_reversal,
                ),
            )
            .order_by(Transaction.created_at, Transaction.id)
            # No key changes: allow concurrent foreign-key references.
            .with_for_update(of=Transaction, key_share=True)
        )
        result = await self.session.execute(statement)
        return result.tuples().all()

    async def set_transactions_payout(
        self, transaction_ids: Sequence[UUID], payout_transaction_id: UUID
    ) -> None:
        for batch in batched(transaction_ids, 500):
            update_statement = (
                update(Transaction)
                .where(Transaction.id.in_(batch))
                .values(payout_transaction_id=payout_transaction_id)
                .execution_options(synchronize_session=False)
            )
            await self.session.execute(update_statement)

    async def get_all_paid_transactions_by_payout(
        self, payout_transaction_id: UUID
    ) -> Sequence[Transaction]:
        statement = self.get_paid_transactions_statement(payout_transaction_id)
        return await self.get_all(statement)

    def get_paid_transactions_statement(
        self, payout_transaction_id: UUID
    ) -> Select[Transaction]:
        return (
            self.get_base_statement()
            .where(
                Transaction.payout_transaction_id == payout_transaction_id,
            )
            .order_by(Transaction.created_at)
            .options(
                # Order
                selectinload(Transaction.order).joinedload(Order.product),
                # Pledge
                selectinload(Transaction.pledge),
            )
        )

    async def get_paid_transactions_sum(
        self, payout_transaction_id: UUID
    ) -> tuple[int, str | None]:
        """
        Get the sum of all paid transactions for a given payout transaction ID, with the currency.

        Args:
            payout_transaction_id: The ID of the payout transaction.

        Returns:
            A tuple containing the sum of the amounts and the currency.
        """
        statement = (
            select(func.sum(Transaction.amount), Transaction.currency)
            .where(Transaction.payout_transaction_id == payout_transaction_id)
            .group_by(Transaction.currency)
        )
        result = await self.session.execute(statement)
        row = result.one_or_none()
        if row is None:
            return 0, None
        return row._tuple()


class PaymentTransactionRepository(TransactionRepository):
    async def get_by_payment_id(
        self, payment_id: UUID, *, options: Options = ()
    ) -> Transaction | None:
        statement = (
            self.get_base_statement()
            .join(Payment, onclause=Transaction.charge_id == Payment.processor_id)
            .where(Payment.id == payment_id)
            .options(*options)
        )
        return await self.get_one_or_none(statement)

    def get_base_statement(
        self, *, include_deleted: bool = False
    ) -> Select[Transaction]:
        return (
            super()
            .get_base_statement(include_deleted=include_deleted)
            .where(Transaction.type == TransactionType.payment)
        )


class BalanceTransactionRepository(TransactionRepository):
    async def reset_payout_transaction_id(self, payout_transaction_id: UUID) -> None:
        statement = (
            update(Transaction)
            .where(Transaction.payout_transaction_id == payout_transaction_id)
            .values(payout_transaction_id=None)
        )
        await self.session.execute(statement)

    def get_base_statement(
        self, *, include_deleted: bool = False
    ) -> Select[Transaction]:
        return (
            super()
            .get_base_statement(include_deleted=include_deleted)
            .where(Transaction.type == TransactionType.balance)
        )


class RefundTransactionRepository(TransactionRepository):
    async def get_by_refund_id(self, refund: UUID) -> Transaction | None:
        statement = self.get_base_statement().where(Transaction.refund_id == refund)
        return await self.get_one_or_none(statement)

    def get_base_statement(
        self, *, include_deleted: bool = False
    ) -> Select[Transaction]:
        return (
            super()
            .get_base_statement(include_deleted=include_deleted)
            .where(Transaction.type == TransactionType.refund)
        )


class DisputeTransactionRepository(TransactionRepository):
    async def get_by_dispute_id(self, dispute_id: UUID) -> Transaction | None:
        statement = self.get_base_statement().where(
            Transaction.dispute_id == dispute_id
        )
        return await self.get_one_or_none(statement)

    def get_base_statement(
        self, *, include_deleted: bool = False
    ) -> Select[Transaction]:
        return (
            super()
            .get_base_statement(include_deleted=include_deleted)
            .where(Transaction.type == TransactionType.dispute)
        )


class PayoutTransactionRepository(TransactionRepository):
    async def get_by_payout_id(self, payout_id: UUID) -> Transaction | None:
        statement = self.get_base_statement().where(Transaction.payout_id == payout_id)
        return await self.get_one_or_none(statement)

    def get_base_statement(
        self, *, include_deleted: bool = False
    ) -> Select[Transaction]:
        return (
            super()
            .get_base_statement(include_deleted=include_deleted)
            .where(Transaction.type == TransactionType.payout)
        )


class PayoutReversalTransactionRepository(TransactionRepository):
    async def get_by_payout_id(self, payout_id: UUID) -> Transaction | None:
        statement = self.get_base_statement().where(Transaction.payout_id == payout_id)
        return await self.get_one_or_none(statement)

    def get_base_statement(
        self, *, include_deleted: bool = False
    ) -> Select[Transaction]:
        return (
            super()
            .get_base_statement(include_deleted=include_deleted)
            .where(Transaction.type == TransactionType.payout_reversal)
        )
