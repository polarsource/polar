from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from polar.models import Member, PaymentMethod, Subscription
from polar.models.member import MemberRole
from polar.models.payment_method import SHARED_PAYMENT_TOKEN_TYPE


def get_token_customer_and_owner(
    session: Session, shared_payment_token_id: str
) -> tuple[UUID, Member | None] | None:
    """The customer whose subscription the shared payment token pays, and the
    owner member of that customer."""
    statement = (
        select(PaymentMethod.customer_id, Member)
        .outerjoin(
            Member,
            and_(
                Member.customer_id == PaymentMethod.customer_id,
                Member.role == MemberRole.owner,
                Member.deleted_at.is_(None),
            ),
        )
        .where(
            PaymentMethod.processor_id == shared_payment_token_id,
            PaymentMethod.type == SHARED_PAYMENT_TOKEN_TYPE,
            PaymentMethod.deleted_at.is_(None),
            select(Subscription.id)
            .where(
                Subscription.payment_method_id == PaymentMethod.id,
                Subscription.deleted_at.is_(None),
            )
            .exists(),
        )
    )
    rows = session.execute(statement).all()
    # `payment_methods` is unique on (processor, processor_id, customer_id): one
    # token can pay for several customers, and nothing in it tells them apart.
    return rows[0].tuple() if len(rows) == 1 else None
