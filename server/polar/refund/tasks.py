import uuid
from typing import Annotated

from sqlalchemy.orm import joinedload

from polar.models import Order, Refund
from polar.notifications.notification import (
    ChargebackPreventionRefundNotificationPayload,
)
from polar.notifications.service import notifications as notifications_service
from polar.observability.task_logging import LoggableField
from polar.worker import SQLAlchemyMiddleware, TaskPriority, actor

from .repository import RefundRepository


@actor(
    actor_name="refund.send_chargeback_prevention_notice",
    priority=TaskPriority.LOW,
)
async def send_chargeback_prevention_notice(
    refund_id: Annotated[uuid.UUID, LoggableField],
) -> None:
    session = SQLAlchemyMiddleware.get()
    repository = RefundRepository.from_session(session)
    refund = await repository.get_by_id(
        refund_id,
        options=(
            joinedload(Refund.order).options(
                joinedload(Order.customer), joinedload(Order.organization)
            ),
        ),
    )
    if refund is None:
        return

    order = refund.order
    if order is None:
        return

    await notifications_service.notify(
        session,
        order.organization,
        ChargebackPreventionRefundNotificationPayload(
            order_id=str(order.id),
            order_number=order.invoice_number or str(order.id),
            customer_name=order.customer.display_name,
            amount=refund.total_amount,
            currency=refund.currency,
            refund_date=refund.created_at.isoformat(),
        ),
        dedup_key=str(refund.id),
    )
