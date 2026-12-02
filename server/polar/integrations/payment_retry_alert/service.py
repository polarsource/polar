import hashlib
from collections.abc import Mapping
from datetime import timedelta
from uuid import UUID

import stripe as stripe_lib
import structlog

from polar.config import settings
from polar.exceptions import PolarTaskError
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.models import Order, Payment, PaymentRetryAlertDecision
from polar.models.order import OrderStatus
from polar.models.payment import PaymentStatus, PaymentTrigger
from polar.models.payment_retry_alert_decision import (
    PaymentRetryAlertSkipReason as SkipReason,
)
from polar.order.repository import OrderRepository
from polar.order.service import PaymentAlreadyInProgress, PaymentFailed
from polar.order.service import order as order_service
from polar.payment.repository import PaymentRepository
from polar.payment_method.repository import PaymentMethodRepository
from polar.postgres import AsyncSession
from polar.worker import enqueue_job

from .repository import PaymentRetryAlertDecisionRepository
from .types import RETRY_NOW_NOTIFICATION_TYPE, PaymentRetryAlert, RetryOutcome

log: Logger = structlog.get_logger()

STRIPE_METADATA_PAYMENT_RETRY_ALERT_ID = "payment_retry_alert_id"

# Mastercard watches a declined card for up to 30 days.
MATCHING_WINDOW = timedelta(days=31)


class PaymentRetryAlertError(PolarTaskError): ...


class MissingNetworkTransactionId(PaymentRetryAlertError):
    def __init__(self, alert_id: str) -> None:
        self.alert_id = alert_id
        super().__init__(
            f"Payment retry alert {alert_id} has no network transaction ID."
        )


class DeclinedPaymentNotFound(PaymentRetryAlertError):
    def __init__(self, alert_id: str, matched_orders: int) -> None:
        self.alert_id = alert_id
        self.matched_orders = matched_orders
        super().__init__(
            f"Payment retry alert {alert_id} matches declined payments "
            f"of {matched_orders} orders instead of one."
        )


def _is_in_holdout(order_id: UUID) -> bool:
    # Hashing the order ID keeps every alert of an order in the same group.
    bucket = int.from_bytes(hashlib.sha256(order_id.bytes).digest()[:8]) / 2**64
    return bucket < settings.PAYMENT_RETRY_ALERT_HOLDOUT_RATE


def _is_same_network_transaction(
    payment_network_transaction_id: str | None, alert_network_transaction_id: str
) -> bool:
    if payment_network_transaction_id is None:
        return False
    if payment_network_transaction_id == alert_network_transaction_id:
        return True
    # Stripe reports the Mastercard Trace ID: a 3-character network code, the
    # Banknet reference and the MMDD settlement date. Alerts may carry the
    # Banknet reference alone.
    return (
        len(payment_network_transaction_id) == len(alert_network_transaction_id) + 7
        and payment_network_transaction_id[3:-4] == alert_network_transaction_id
    )


class PaymentRetryAlertService:
    async def handle_alert(
        self, session: AsyncSession, alert: PaymentRetryAlert
    ) -> None:
        if alert["notification_type"] != RETRY_NOW_NOTIFICATION_TYPE:
            return

        decision_repository = PaymentRetryAlertDecisionRepository.from_session(session)
        if await decision_repository.get_by_alert_id(alert["id"]) is not None:
            return

        declined_payment = await self._match_declined_payment(session, alert)
        order = await self._get_order(session, declined_payment)
        skip_reason = await self._retry_declined_payment(
            session, alert, declined_payment, order
        )
        await decision_repository.create(
            PaymentRetryAlertDecision(
                alert_id=alert["id"],
                skip_reason=skip_reason,
                declined_payment=declined_payment,
                order=order,
            )
        )
        if skip_reason is None:
            return

        log.info(
            "Payment retry alert not attempted",
            alert_id=alert["id"],
            reason=skip_reason,
        )
        self._enqueue_report(alert["id"], RetryOutcome.not_attempted)

    def enqueue_outcome_report(
        self, stripe_metadata: Mapping[str, str] | None, payment: Payment
    ) -> None:
        if stripe_metadata is None:
            return
        alert_id = stripe_metadata.get(STRIPE_METADATA_PAYMENT_RETRY_ALERT_ID)
        if alert_id is None:
            return

        match payment.status:
            case PaymentStatus.succeeded:
                outcome = RetryOutcome.succeeded
            case PaymentStatus.failed:
                outcome = RetryOutcome.failed
            case PaymentStatus.pending:
                return

        self._enqueue_report(alert_id, outcome)

    def _enqueue_report(self, alert_id: str, outcome: RetryOutcome) -> None:
        enqueue_job(
            "payment_retry_alert.report_outcome", alert_id=alert_id, outcome=outcome
        )

    async def _get_order(
        self, session: AsyncSession, declined_payment: Payment
    ) -> Order | None:
        if declined_payment.order_id is None:
            return None
        order_repository = OrderRepository.from_session(session)
        return await order_repository.get_by_id(
            declined_payment.order_id,
            options=order_repository.get_eager_options(),
        )

    async def _retry_declined_payment(
        self,
        session: AsyncSession,
        alert: PaymentRetryAlert,
        declined_payment: Payment,
        order: Order | None,
    ) -> SkipReason | None:
        if (
            order is None
            or order.status != OrderStatus.pending
            or order.next_payment_attempt_at is None
        ):
            return SkipReason.not_in_dunning

        subscription = order.subscription
        if subscription is None or subscription.ended_at is not None:
            return SkipReason.subscription_ended

        payment_repository = PaymentRepository.from_session(session)
        attempts = await payment_repository.count_payments_for_order_by_trigger(
            order.id, PaymentTrigger.retry_payment_alert
        )
        if attempts >= settings.PAYMENT_RETRY_ALERT_MAX_ATTEMPTS:
            return SkipReason.max_attempts_reached

        latest_payment = await payment_repository.get_latest_for_order(order.id)
        if latest_payment is not None and latest_payment.is_non_recoverable:
            return SkipReason.non_recoverable_decline

        payment_method = None
        if subscription.payment_method_id is not None:
            payment_method = await PaymentMethodRepository.from_session(
                session
            ).get_by_id_and_customer(subscription.payment_method_id, order.customer_id)
        declined_fingerprint = declined_payment.method_metadata.get("fingerprint")
        if (
            payment_method is None
            or declined_fingerprint is None
            or payment_method.fingerprint != declined_fingerprint
        ):
            return SkipReason.payment_method_changed

        # Checked after every eligibility check, so both groups hold only orders
        # we would have retried. Compare them as assigned: a retry can still end
        # as payment_in_progress or not_charged.
        if _is_in_holdout(order.id):
            return SkipReason.holdout

        log.info(
            "Retrying payment from payment retry alert",
            alert_id=alert["id"],
            order_id=order.id,
            attempt=attempts + 1,
        )
        try:
            payment_intent = await order_service.trigger_payment(
                session,
                order,
                payment_method,
                payment_trigger=PaymentTrigger.retry_payment_alert,
                extra_metadata={STRIPE_METADATA_PAYMENT_RETRY_ALERT_ID: alert["id"]},
                idempotency_key=f"payment_retry_alert:{alert['id']}",
            )
        except PaymentAlreadyInProgress:
            return SkipReason.payment_in_progress
        except PaymentFailed as e:
            # Declines are reported by the Stripe failure webhook. Other
            # rejections create no charge, so no webhook carries the alert ID.
            if not isinstance(e.__cause__, stripe_lib.CardError):
                self._enqueue_report(alert["id"], RetryOutcome.failed)
            return None

        if payment_intent is None:
            return SkipReason.not_charged
        return None

    async def _match_declined_payment(
        self, session: AsyncSession, alert: PaymentRetryAlert
    ) -> Payment:
        network_transaction_id = alert["network_transaction_id"]
        if not network_transaction_id:
            raise MissingNetworkTransactionId(alert["id"])

        repository = PaymentRepository.from_session(session)
        candidates = (
            await repository.get_failed_card_payments_by_network_transaction_id(
                network_transaction_id, since=utc_now() - MATCHING_WINDOW
            )
        )
        matches = [
            candidate
            for candidate in candidates
            if _is_same_network_transaction(
                candidate.method_metadata.get("network_transaction_id"),
                network_transaction_id,
            )
        ]
        matched_orders = len({payment.order_id for payment in matches})
        if matched_orders != 1:
            raise DeclinedPaymentNotFound(alert["id"], matched_orders)
        return matches[0]


payment_retry_alert = PaymentRetryAlertService()
