from uuid import UUID

from sqlalchemy import and_, delete, func, select
from sqlalchemy.orm import Session

from polar.enums import PaymentProcessor
from polar.kit.crypto import get_token_hash_candidates
from polar.kit.repository import RepositoryBase, RepositoryTokenHashMixin
from polar.kit.utils import utc_now
from polar.models import (
    Customer,
    PaymentMethod,
    PaymentRecoverySession,
    Subscription,
)
from polar.models.payment_method import SHARED_PAYMENT_TOKEN_TYPE
from polar.models.subscription import SubscriptionStatus


def get_recovery_payment_method_id(
    session: Session, shared_payment_token_id: str
) -> UUID | None:
    statement = (
        select(
            PaymentMethod.id,
            func.bool_or(
                and_(
                    Subscription.ended_at.is_(None),
                    Subscription.status.in_(SubscriptionStatus.billable_statuses()),
                )
            ),
        )
        .join(Subscription, Subscription.payment_method_id == PaymentMethod.id)
        .join(Customer, Customer.id == Subscription.customer_id)
        .where(
            PaymentMethod.processor == PaymentProcessor.stripe,
            PaymentMethod.processor_id == shared_payment_token_id,
            PaymentMethod.type == SHARED_PAYMENT_TOKEN_TYPE,
            PaymentMethod.customer_id == Subscription.customer_id,
            ~PaymentMethod.is_deleted,
            ~Subscription.is_deleted,
            Customer.can_authenticate,
        )
        .group_by(PaymentMethod.id)
        .limit(2)
    )
    rows = session.execute(statement).all()
    # Each customer has a separate payment method for the same Stripe token.
    if len(rows) != 1:
        return None
    payment_method_id, has_billable_subscription = rows[0]
    return payment_method_id if has_billable_subscription else None


class PaymentRecoverySessionRepository(
    RepositoryTokenHashMixin[PaymentRecoverySession],
    RepositoryBase[PaymentRecoverySession],
):
    model = PaymentRecoverySession
    token_hash_attribute = "token"

    async def get_by_token(self, token: str) -> PaymentRecoverySession | None:
        candidates = get_token_hash_candidates(token)
        recovery = await self.get_one_or_none(
            self.get_base_statement().where(
                self.token_hash_clause(candidates),
                PaymentRecoverySession.expires_at > utc_now(),
            )
        )
        if recovery is None:
            return None
        return await self.rehash_token(recovery, candidates)

    async def delete_expired(self) -> None:
        now = utc_now()
        await self.session.execute(
            delete(PaymentRecoverySession).where(
                PaymentRecoverySession.expires_at < now,
                PaymentRecoverySession.proof_expires_at < now,
            )
        )
