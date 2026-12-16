from dataclasses import dataclass
from uuid import UUID

from polar_currency import format_currency

from polar.config import settings
from polar.enums import PaymentProcessor
from polar.integrations.stripe.service import stripe as stripe_service
from polar.integrations.stripe.utils import get_expandable_id
from polar.kit.math import polar_round
from polar.models import Payment
from polar.payment.repository import PaymentRepository
from polar.postgres import AsyncReadSession
from polar.transaction.repository import PaymentTransactionRepository

from .schemas import AlertAction, AlertDecisionData


@dataclass(frozen=True)
class AlertDecision:
    action: AlertAction
    note: str
    amount_in_usd: int | None
    payment_id: UUID | None = None
    organization_id: UUID | None = None


def decide_by_amount(
    amount_in_usd: int | None,
    *,
    payment: Payment | None = None,
) -> AlertDecision:
    limit = settings.CHARGEBACK_STOP_ALERT_REFUND_UP_TO
    if amount_in_usd is None:
        action = AlertAction.refund
        note = "Polar: amount unknown, refunded"
    elif amount_in_usd <= limit:
        action = AlertAction.refund
        note = (
            f"Polar: {format_currency(amount_in_usd, 'usd')} is within the "
            f"{format_currency(limit, 'usd')} refund limit"
        )
    else:
        action = AlertAction.accept_dispute
        note = (
            f"Polar: {format_currency(amount_in_usd, 'usd')} is above the "
            f"{format_currency(limit, 'usd')} refund limit"
        )
    return AlertDecision(
        action=action,
        note=note,
        amount_in_usd=amount_in_usd,
        payment_id=payment.id if payment is not None else None,
        organization_id=payment.organization_id if payment is not None else None,
    )


class ChargebackStopRealTimeService:
    async def decide_alert(
        self, session: AsyncReadSession, data: AlertDecisionData
    ) -> AlertDecision:
        payment = await self._get_payment(session, data)
        amount_in_usd = await self._get_amount_in_usd(session, data, payment)
        return decide_by_amount(amount_in_usd, payment=payment)

    async def _get_payment(
        self, session: AsyncReadSession, data: AlertDecisionData
    ) -> Payment | None:
        charge_id = data.integration_transaction_id
        if charge_id is None:
            return None
        # ChargebackStop sends the PaymentIntent ID; we store charges as payments.
        if charge_id.startswith("pi_"):
            payment_intent = await stripe_service.get_payment_intent(charge_id)
            if payment_intent.latest_charge is None:
                return None
            charge_id = get_expandable_id(payment_intent.latest_charge)
        repository = PaymentRepository.from_session(session)
        return await repository.get_by_processor_id(PaymentProcessor.stripe, charge_id)

    async def _get_amount_in_usd(
        self,
        session: AsyncReadSession,
        data: AlertDecisionData,
        payment: Payment | None,
    ) -> int | None:
        amount = data.transaction_amount_in_cents
        currency = data.transaction_currency_code
        if amount is None and payment is not None:
            amount, currency = payment.amount, payment.currency
        if amount is None:
            return None
        # Without a settled rate, read the amount as USD, like the dashboard rule.
        if payment is None or currency is None:
            return amount
        currency = currency.lower()
        if currency == "usd" or currency != payment.currency:
            return amount

        transaction_repository = PaymentTransactionRepository.from_session(session)
        transaction = await transaction_repository.get_by_payment_id(payment.id)
        if transaction is None or transaction.exchange_rate is None:
            return amount
        return polar_round(amount * transaction.exchange_rate)


chargeback_stop_real_time = ChargebackStopRealTimeService()
