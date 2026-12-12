from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from polar.authz.types import AccessibleOrganizationID
from polar.enums import PaymentProcessor
from polar.kit.repository import (
    Options,
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
    RepositorySortingMixin,
    SortingClause,
)
from polar.models import Order, Payment, Transaction
from polar.models.payment import (
    DUNNING_COUNTING_TRIGGERS,
    PaymentStatus,
    PaymentTrigger,
)
from polar.models.transaction import TransactionType

from .sorting import PaymentSortProperty


class PaymentRepository(
    RepositorySortingMixin[Payment, PaymentSortProperty],
    RepositorySoftDeletionIDMixin[Payment, UUID],
    RepositorySoftDeletionMixin[Payment],
    RepositoryBase[Payment],
):
    model = Payment

    async def get_succeeded_without_transaction_ids(
        self, since: datetime, older_than: datetime, *, limit: int
    ) -> Sequence[UUID]:
        statement = (
            select(Payment.id)
            .where(
                Payment.status == PaymentStatus.succeeded,
                Payment.created_at > since,
                Payment.created_at < older_than,
                ~select(Transaction.id)
                .where(
                    Transaction.type == TransactionType.payment,
                    Transaction.charge_id == Payment.processor_id,
                )
                .exists(),
            )
            .order_by(Payment.created_at.asc(), Payment.id.asc())
            .limit(limit)
        )
        result = await self.session.execute(statement)
        return result.scalars().all()

    async def get_all_by_customer(
        self, customer_id: UUID, *, status: PaymentStatus | None = None
    ) -> Sequence[Payment]:
        statement = (
            self.get_base_statement()
            .join(Order, Payment.order_id == Order.id)
            .where(~Order.is_deleted, Order.customer_id == customer_id)
        )
        if status is not None:
            statement = statement.where(Payment.status == status)
        return await self.get_all(statement)

    async def get_succeeded_by_order(
        self, order_id: UUID, *, options: Options = ()
    ) -> Payment | None:
        statement = (
            self.get_base_statement()
            .where(
                Payment.order_id == order_id,
                Payment.status == PaymentStatus.succeeded,
            )
            .options(*options)
        )
        return await self.get_one_or_none(statement)

    async def get_by_processor_id(
        self, processor: PaymentProcessor, processor_id: str, *, options: Options = ()
    ) -> Payment | None:
        statement = (
            self.get_base_statement()
            .where(Payment.processor == processor, Payment.processor_id == processor_id)
            .options(*options)
        )
        return await self.get_one_or_none(statement)

    async def insert_on_conflict_do_nothing(
        self,
        *,
        processor: PaymentProcessor,
        processor_id: str,
        status: PaymentStatus,
        amount: int,
        currency: str,
        method: str,
        organization_id: UUID,
    ) -> None:
        statement = (
            pg_insert(Payment)
            .values(
                processor=processor,
                processor_id=processor_id,
                status=status,
                amount=amount,
                currency=currency,
                method=method,
                organization_id=organization_id,
            )
            .on_conflict_do_nothing(index_elements=["processor_id"])
        )
        await self.session.execute(statement)

    def get_statement_by_org_ids(
        self, org_ids: set[AccessibleOrganizationID]
    ) -> Select[Payment]:
        statement = self.get_base_statement()
        statement = statement.where(Payment.organization_id.in_(org_ids))
        return statement

    def get_sorting_clause(self, property: PaymentSortProperty) -> SortingClause:
        match property:
            case PaymentSortProperty.created_at:
                return Payment.created_at
            case PaymentSortProperty.status:
                return Payment.status
            case PaymentSortProperty.amount:
                return Payment.amount
            case PaymentSortProperty.method:
                return Payment.method

    async def count_failed_payments_for_order(self, order_id: UUID) -> int:
        """Count failed payments that count toward the dunning ceiling.

        See :data:`polar.models.payment.DUNNING_COUNTING_TRIGGERS` for the
        set of triggers included. Legacy rows with ``trigger IS NULL`` are
        excluded — the safer default for customers on historical data.
        """
        statement = select(func.count(Payment.id)).where(
            Payment.order_id == order_id,
            Payment.status == PaymentStatus.failed,
            Payment.trigger.in_(DUNNING_COUNTING_TRIGGERS),
        )
        result = await self.session.execute(statement)
        return result.scalar() or 0

    async def count_customer_retry_payments_for_order(self, order_id: UUID) -> int:
        """Count all payments triggered by manual customer retry for an order.

        Counts payments of *any* status (pending, failed, succeeded) with
        ``trigger = retry_customer`` to enforce a per-order ceiling on manual
        retry attempts — separate from the dunning ceiling.
        """
        return await self.count_payments_for_order_by_trigger(
            order_id, PaymentTrigger.retry_customer
        )

    async def count_payments_for_order_by_trigger(
        self, order_id: UUID, trigger: PaymentTrigger
    ) -> int:
        statement = select(func.count(Payment.id)).where(
            Payment.order_id == order_id,
            Payment.trigger == trigger,
        )
        result = await self.session.execute(statement)
        return result.scalar() or 0

    async def get_failed_card_payments_by_network_transaction_id(
        self, network_transaction_id: str, *, since: datetime
    ) -> Sequence[Payment]:
        statement = (
            self.get_base_statement()
            .where(
                Payment.status == PaymentStatus.failed,
                Payment.method == "card",
                Payment.created_at >= since,
                Payment.method_metadata["network_transaction_id"].astext.contains(
                    network_transaction_id, autoescape=True
                ),
            )
            .order_by(Payment.created_at.desc())
        )
        return await self.get_all(statement)

    async def get_failed_payments_by_amount_and_time(
        self, amount: int, currency: str, *, start: datetime, end: datetime
    ) -> Sequence[Payment]:
        statement = self.get_base_statement().where(
            Payment.status == PaymentStatus.failed,
            Payment.amount == amount,
            Payment.currency == currency,
            Payment.created_at >= start,
            Payment.created_at <= end,
        )
        return await self.get_all(statement)

    async def has_pending_sepa_debit_for_order(self, order_id: UUID) -> bool:
        statement = select(
            self.get_base_statement()
            .where(
                Payment.order_id == order_id,
                Payment.status == PaymentStatus.pending,
                Payment.method == "sepa_debit",
            )
            .exists()
        )
        return bool(await self.session.scalar(statement))

    async def get_latest_for_order(self, order_id: UUID) -> Payment | None:
        """Get the latest payment for a specific order."""
        statement = (
            select(Payment)
            .where(Payment.order_id == order_id)
            .order_by(Payment.created_at.desc())
            .limit(1)
        )
        return await self.get_one_or_none(statement)

    async def get_all_by_order(
        self, order_id: UUID, *, options: Options = ()
    ) -> Sequence[Payment]:
        """Get all payments for a specific order."""
        statement = (
            self.get_base_statement()
            .where(Payment.order_id == order_id)
            .order_by(Payment.created_at.desc())
            .options(*options)
        )
        return await self.get_all(statement)
