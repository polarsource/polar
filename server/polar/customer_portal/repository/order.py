from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Select
from sqlalchemy.orm import joinedload, selectinload

from polar.auth.models import AuthSubject, Customer, Member
from polar.kit.repository import (
    Options,
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
)
from polar.models import (
    Order,
    OrderItem,
    Product,
    ProductPrice,
    Subscription,
)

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

    async def get_by_id_with_payment_method(
        self, id: UUID, *, for_update: bool = False
    ) -> Order | None:
        statement = (
            self.get_base_statement()
            .where(Order.id == id)
            .options(
                *self.get_eager_options(),
                joinedload(Order.subscription).joinedload(Subscription.payment_method),
            )
        )
        if for_update:
            # Reload what an earlier, unlocked read left in the session.
            statement = statement.with_for_update(of=Order).execution_options(
                populate_existing=True
            )
        return await self.get_one_or_none(statement)

    def get_eager_options(
        self, *, product_load: "_AbstractLoad | None" = None
    ) -> Options:
        if product_load is None:
            product_load = joinedload(Order.product)
        return (
            joinedload(Order.customer),
            joinedload(Order.organization),
            joinedload(Order.discount),
            joinedload(Order.subscription).joinedload(Subscription.customer),
            product_load.options(
                selectinload(Product.product_medias),
                joinedload(Product.organization),
            ),
            selectinload(Order.items)
            .joinedload(OrderItem.product_price)
            .joinedload(ProductPrice.product),
        )
