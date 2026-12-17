from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from polar.models import Member, PaymentMethod, Subscription
from polar.models.member import MemberRole
from polar.models.payment_method import SHARED_PAYMENT_TOKEN_TYPE


def get_subscription_token_and_owner(
    session: Session, subscription_id: UUID
) -> tuple[str, Member | None] | None:
    """The shared payment token that pays the subscription, and the owner
    member of its customer."""
    statement = (
        select(PaymentMethod.processor_id, Member)
        .select_from(Subscription)
        .join(PaymentMethod, PaymentMethod.id == Subscription.payment_method_id)
        .outerjoin(
            Member,
            and_(
                Member.customer_id == Subscription.customer_id,
                Member.role == MemberRole.owner,
                Member.deleted_at.is_(None),
            ),
        )
        .where(
            Subscription.id == subscription_id,
            Subscription.deleted_at.is_(None),
            PaymentMethod.type == SHARED_PAYMENT_TOKEN_TYPE,
            PaymentMethod.deleted_at.is_(None),
        )
    )
    row = session.execute(statement).one_or_none()
    return None if row is None else row.tuple()
