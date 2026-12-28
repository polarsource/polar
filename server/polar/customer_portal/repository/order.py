from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Select
from sqlalchemy.orm import joinedload, selectinload

from polar.auth.models import AuthSubject, Customer, Member
from polar.enums import PaymentProcessor
from polar.kit.repository import (
    Options,
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
)
from polar.models import (
    Order,
    OrderItem,
    PaymentMethod,
    PaymentRecoverySession,
    Product,
    ProductPrice,
    Subscription,
)
from polar.models.order import OrderStatus
from polar.models.payment_method import SHARED_PAYMENT_TOKEN_TYPE
from polar.models.subscription import SubscriptionStatus

from ..utils import get_customer_id

if TYPE_CHECKING:
    from sqlalchemy.orm.strategy_options import _AbstractLoad


class CustomerOrderRepository(
    RepositorySoftDeletionIDMixin[Order, UUID],
    RepositorySoftDeletionMixin[Order],
    RepositoryBase[Order],
):
    model = Order

    def get_readable_statement(
        self, auth_subject: AuthSubject[Customer | Member]
    ) -> Select[Order]:
        return self.get_base_statement().where(
            Order.customer_id == get_customer_id(auth_subject)
        )

    async def get_recoverable_order(
        self, recovery: PaymentRecoverySession, order_id: UUID, *, for_update: bool
    ) -> tuple[Order, str] | None:
        statement = (
            self.get_base_statement()
            .add_columns(PaymentMethod.processor_id)
            .join(Subscription, Order.subscription_id == Subscription.id)
            .join(PaymentMethod, Subscription.payment_method_id == PaymentMethod.id)
            .join(Customer, Order.customer_id == Customer.id)
            .where(
                Order.id == order_id,
                Order.status == OrderStatus.pending,
                Order.due_amount > 0,
                Order.customer_id == Subscription.customer_id,
                Customer.can_authenticate,
                Subscription.payment_method_id == recovery.payment_method_id,
                Subscription.ended_at.is_(None),
                Subscription.status.in_(SubscriptionStatus.billable_statuses()),
                ~Subscription.is_deleted,
                PaymentMethod.customer_id == Order.customer_id,
                PaymentMethod.processor == PaymentProcessor.stripe,
                PaymentMethod.type == SHARED_PAYMENT_TOKEN_TYPE,
                ~PaymentMethod.is_deleted,
            )
        )
        if for_update:
            statement = statement.options(*self.get_eager_options()).with_for_update(
                of=(Order, Subscription, PaymentMethod)
            )
        row = (await self.session.execute(statement)).unique().one_or_none()
        return row.tuple() if row is not None else None

    def get_eager_options(
        self, *, product_load: "_AbstractLoad | None" = None
    ) -> Options:
        if product_load is None:
            product_load = joinedload(Order.product)
        return (
            joinedload(Order.customer),
            joinedload(Order.organization),
            joinedload(Order.discount),
            joinedload(Order.subscription).options(
                joinedload(Subscription.customer),
                joinedload(Subscription.organization),
            ),
            product_load.options(
                selectinload(Product.product_medias),
                joinedload(Product.organization),
            ),
            selectinload(Order.items)
            .joinedload(OrderItem.product_price)
            .joinedload(ProductPrice.product),
        )
