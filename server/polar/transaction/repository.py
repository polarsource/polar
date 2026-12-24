from collections.abc import AsyncIterator, Sequence
from datetime import datetime
from itertools import batched
from typing import cast
from uuid import UUID

from sqlalchemy import Select, case, func, or_, select, update
from sqlalchemy.orm import aliased, join, selectinload

from polar.config import settings
from polar.kit.repository import (
    Options,
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
)
from polar.models import Account, Order, Payment, Transaction
from polar.models.transaction import PlatformFeeType, TransactionType

_original_balance = aliased(Transaction, name="_original_balance")
_balances = join(Transaction, Account, Account.id == Transaction.account_id).outerjoin(
    _original_balance,
    _original_balance.id == Transaction.balance_reversal_transaction_id,
)
_payout_release_at = case(
    (
        or_(
            Transaction.type.in_(
                (TransactionType.payout, TransactionType.payout_reversal)
            ),
            Transaction.platform_fee_type.in_(PlatformFeeType.payout_fee_types()),
            Transaction.payout_transaction_id.is_not(None),
            _original_balance.payout_transaction_id.is_not(None),
            Transaction.platform_fee_type == PlatformFeeType.dispute,
        ),
        func.now(),
    ),
    else_=func.coalesce(_original_balance.created_at, Transaction.created_at)
    + Account.payout_transaction_delay,
)
_available = _payout_release_at <= func.now()


class TransactionRepository(
    RepositorySoftDeletionIDMixin[Transaction, UUID],
    RepositorySoftDeletionMixin[Transaction],
    RepositoryBase[Transaction],
):
    model = Transaction

    async def get_balance_totals(self, account_id: UUID) -> tuple[int, int, int]:
        statement = (
            select(
                cast(type[int], func.coalesce(func.sum(Transaction.amount), 0)),
                cast(
                    type[int],
                    func.coalesce(
                        func.sum(Transaction.amount).filter(
                            Transaction.type == TransactionType.payout
                        ),
                        0,
                    ),
                ),
                cast(
                    type[int],
                    func.coalesce(func.sum(Transaction.amount).filter(_available), 0),
                ),
            )
            .select_from(_balances)
            .where(Transaction.account_id == account_id)
        )
        return (await self.session.execute(statement)).one()._tuple()

    async def get_held_releases(
        self, account_id: UUID
    ) -> Sequence[tuple[datetime, int, int]]:
        release_day = func.date_trunc("day", _payout_release_at)
        statement = (
            select(
                cast(type[datetime], func.max(_payout_release_at)),
                cast(type[int], func.sum(Transaction.amount)),
                cast(type[int], func.sum(Transaction.account_amount)),
            )
            .select_from(_balances)
            .where(Transaction.account_id == account_id, ~_available)
            .group_by(release_day)
            .having(func.sum(Transaction.amount) != 0)
            .order_by(release_day)
        )
        return (await self.session.execute(statement)).tuples().all()

    async def stream_with_availability(
        self, statement: Select[Transaction]
    ) -> AsyncIterator[tuple[Transaction, bool]]:
        result = await self.session.stream(
            statement.select_from(_balances).add_columns(_available),
            execution_options={"yield_per": settings.DATABASE_STREAM_YIELD_PER},
        )
        async for transaction, available in result:
            yield transaction, available

    async def set_unpaid_transactions_payout(
        self, account: UUID, payout_transaction_id: UUID
    ) -> None:
        statement = (
            select(Transaction.id)
            .select_from(_balances)
            .where(
                ~Transaction.is_deleted,
                Transaction.account_id == account,
                Transaction.payout_transaction_id.is_(None),
                Transaction.type.in_(
                    (TransactionType.balance, TransactionType.payout_reversal)
                ),
                _available,
            )
            .order_by(Transaction.created_at, Transaction.id)
            # No key changes: allow concurrent foreign-key references.
            .with_for_update(of=Transaction, key_share=True)
        )
        transaction_ids = (await self.session.scalars(statement)).all()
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
