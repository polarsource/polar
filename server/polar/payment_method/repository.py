from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, and_, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import joinedload

from polar.email.deduplication import payment_method_expiration_reminder_key_sql
from polar.enums import PaymentProcessor
from polar.kit.repository import (
    Options,
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
)
from polar.models import Customer, Organization, PaymentMethod, Subscription
from polar.models.email_log import EmailLog
from polar.models.payment_method import SHARED_PAYMENT_TOKEN_TYPE, card_expiration


def expiring_periods(now: datetime, window_end: datetime) -> list[tuple[int, int]]:
    """(year, month) pairs whose expiration falls within (now, window_end]."""
    periods: list[tuple[int, int]] = []
    year, month = now.year, now.month
    while card_expiration(year, month) <= window_end:
        periods.append((year, month))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return periods


class PaymentMethodRepository(
    RepositorySoftDeletionIDMixin[PaymentMethod, UUID],
    RepositorySoftDeletionMixin[PaymentMethod],
    RepositoryBase[PaymentMethod],
):
    model = PaymentMethod

    async def get_by_id_and_customer(
        self,
        id: UUID,
        customer: UUID,
        *,
        options: Options = (),
    ) -> PaymentMethod | None:
        statement = (
            self.get_base_statement()
            .where(
                PaymentMethod.id == id,
                PaymentMethod.customer_id == customer,
            )
            .options(*options)
        )
        return await self.get_one_or_none(statement)

    async def get_by_customer_and_processor_id(
        self,
        customer: UUID,
        processor: PaymentProcessor,
        processor_id: str,
        *,
        options: Options = (),
        include_deleted: bool = False,
    ) -> PaymentMethod | None:
        statement = (
            self.get_base_statement(include_deleted=include_deleted)
            .where(
                PaymentMethod.customer_id == customer,
                PaymentMethod.processor == processor,
                PaymentMethod.processor_id == processor_id,
            )
            .options(*options)
        )
        return await self.get_one_or_none(statement)

    async def insert_on_conflict_do_nothing(
        self,
        *,
        customer_id: UUID,
        processor: PaymentProcessor,
        processor_id: str,
        type: str,
        method_metadata: dict[str, Any],
    ) -> None:
        """
        Atomically insert a payment method, ignoring it if it already exists.

        Closes the race between SELECT and INSERT when the same payment method
        is saved concurrently (e.g. duplicate confirm calls, or confirm racing
        with a webhook).
        """
        statement = (
            pg_insert(PaymentMethod)
            .values(
                customer_id=customer_id,
                processor=processor,
                processor_id=processor_id,
                type=type,
                method_metadata=method_metadata,
            )
            .on_conflict_do_nothing(
                index_elements=["processor", "processor_id", "customer_id"]
            )
        )
        await self.session.execute(statement)

    def get_by_customer_statement(self, customer_id: UUID) -> Select[PaymentMethod]:
        """Shared payment tokens are internal to their subscription: never listed."""
        return self.get_base_statement().where(
            PaymentMethod.customer_id == customer_id,
            PaymentMethod.type != SHARED_PAYMENT_TOKEN_TYPE,
        )

    async def get_all_by_processor_id(
        self,
        processor: PaymentProcessor,
        processor_id: str,
        *,
        options: Options = (),
    ) -> Sequence[PaymentMethod]:
        statement = (
            self.get_base_statement()
            .where(
                PaymentMethod.processor == processor,
                PaymentMethod.processor_id == processor_id,
            )
            .options(*options)
        )
        return await self.get_all(statement)

    async def list_by_customer(
        self,
        customer_id: UUID,
        *,
        exclude_id: UUID | None = None,
        exclude_shared_payment_tokens: bool = False,
        options: Options = (),
    ) -> Sequence[PaymentMethod]:
        statement = self.get_base_statement().where(
            PaymentMethod.customer_id == customer_id
        )
        if exclude_id is not None:
            statement = statement.where(PaymentMethod.id != exclude_id)
        if exclude_shared_payment_tokens:
            statement = statement.where(PaymentMethod.type != SHARED_PAYMENT_TOKEN_TYPE)
        statement = statement.options(*options)
        return await self.get_all(statement)

    async def get_cards_needing_expiration_reminder(
        self,
        now: datetime,
        window_end: datetime,
        *,
        options: Options = (),
    ) -> Sequence[PaymentMethod]:
        """
        Find card payment methods expiring within the window that back a subscription
        still needing one, and have no sent `payment_method_expiration_reminder` email
        logged for that expiration.
        """
        periods = expiring_periods(now, window_end)
        if not periods:
            return []

        exp_year = PaymentMethod.method_metadata["exp_year"].as_integer()
        exp_month = PaymentMethod.method_metadata["exp_month"].as_integer()
        expiring_condition = or_(
            *(and_(exp_year == year, exp_month == month) for year, month in periods)
        )

        requiring_subscription_subquery = (
            select(Subscription.id)
            .where(
                Subscription.payment_method_id == PaymentMethod.id,
                Subscription.requires_payment_method,
                Subscription.deleted_at.is_(None),
            )
            .correlate(PaymentMethod)
            .exists()
        )

        already_sent_subquery = (
            select(EmailLog.id)
            .where(
                EmailLog.email_template == "payment_method_expiration_reminder",
                EmailLog.deduplication_key
                == payment_method_expiration_reminder_key_sql(
                    PaymentMethod.id, exp_year, exp_month
                ),
            )
            .correlate(PaymentMethod)
            .exists()
        )

        statement = (
            self.get_base_statement()
            .join(Customer, Customer.id == PaymentMethod.customer_id)
            .join(Organization, Organization.id == Customer.organization_id)
            .where(
                ~Organization.is_deleted,
                PaymentMethod.type == "card",
                expiring_condition,
                requiring_subscription_subquery,
                ~already_sent_subquery,
            )
            .options(*options)
        )
        return await self.get_all(statement)

    async def soft_delete(
        self, object: PaymentMethod, *, flush: bool = False
    ) -> PaymentMethod:
        # Unlink the payment method from the customer and subscriptions
        await self.session.execute(
            update(Customer)
            .values(default_payment_method_id=None)
            .where(Customer.default_payment_method_id == object.id)
        )
        await self.session.execute(
            update(Subscription)
            .values(payment_method_id=None)
            .where(Subscription.payment_method_id == object.id)
        )

        return await super().soft_delete(object, flush=flush)

    def get_eager_options(self) -> Options:
        return (joinedload(PaymentMethod.customer),)
