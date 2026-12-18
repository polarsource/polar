from dataclasses import dataclass
from uuid import UUID

from polar_currency import format_currency

from polar.config import settings
from polar.enums import PaymentProcessor
from polar.integrations.stripe.service import stripe as stripe_service
from polar.integrations.stripe.utils import get_expandable_id
from polar.models import ChargebackStopAlertDecision, Payment
from polar.models.chargeback_stop_alert_decision import (
    ChargebackStopAlertAction,
    ChargebackStopAlertFallbackReason,
)
from polar.organization.repository import OrganizationRepository
from polar.payment.repository import PaymentRepository
from polar.postgres import AsyncReadSession, AsyncSession
from polar.transaction.repository import PaymentTransactionRepository

from .repository import ChargebackStopAlertDecisionRepository
from .schemas import AlertDecisionData, RealTimeRequest


class AlertAmountUnknown(Exception):
    pass


@dataclass(frozen=True)
class AlertDecision:
    action: ChargebackStopAlertAction
    note: str
    amount_in_usd: int
    payment_id: UUID | None = None
    organization_id: UUID | None = None


class ChargebackStopRealTimeService:
    async def decide_alert(
        self, session: AsyncReadSession, data: AlertDecisionData
    ) -> AlertDecision:
        payment = await self._get_payment(session, data)
        amount_in_usd = await self._get_amount_in_usd(session, data, payment)
        if amount_in_usd is None:
            raise AlertAmountUnknown()

        limit = await self._get_refund_limit(session, payment)
        within = amount_in_usd <= limit
        return AlertDecision(
            action=(
                ChargebackStopAlertAction.refund
                if within
                else ChargebackStopAlertAction.accept_dispute
            ),
            note=(
                f"Polar: {format_currency(amount_in_usd, 'usd')} is "
                f"{'within' if within else 'above'} the "
                f"{format_currency(limit, 'usd')} refund limit"
            ),
            amount_in_usd=amount_in_usd,
            payment_id=payment.id if payment is not None else None,
            organization_id=payment.organization_id if payment is not None else None,
        )

    async def record_decision(
        self,
        session: AsyncSession,
        event: RealTimeRequest,
        data: AlertDecisionData,
        decision: AlertDecision | None,
        fallback_reason: ChargebackStopAlertFallbackReason | None,
    ) -> None:
        repository = ChargebackStopAlertDecisionRepository.from_session(session)
        await repository.create(
            ChargebackStopAlertDecision(
                request_id=event.id,
                event_type=event.type,
                alert_network_id=data.alert_network_id,
                is_test=data.is_test,
                action=decision.action if decision else None,
                fallback_reason=fallback_reason,
                amount_in_usd=decision.amount_in_usd if decision else None,
                transaction_amount=data.transaction_amount_in_cents,
                transaction_currency=data.transaction_currency_code,
                payment_id=decision.payment_id if decision else None,
                organization_id=decision.organization_id if decision else None,
            )
        )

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

    async def _get_refund_limit(
        self, session: AsyncReadSession, payment: Payment | None
    ) -> int:
        if payment is not None:
            repository = OrganizationRepository.from_session(session)
            organization = await repository.get_by_id(
                payment.organization_id, include_blocked=True
            )
            if (
                organization is not None
                and organization.alert_refund_up_to_amount is not None
            ):
                return organization.alert_refund_up_to_amount
        return settings.CHARGEBACK_STOP_ALERT_REFUND_UP_TO

    async def _get_amount_in_usd(
        self,
        session: AsyncReadSession,
        data: AlertDecisionData,
        payment: Payment | None,
    ) -> int | None:
        if payment is not None:
            repository = PaymentTransactionRepository.from_session(session)
            transaction = await repository.get_by_payment_id(payment.id)
            if transaction is not None:
                return transaction.amount + transaction.tax_amount
        if (data.transaction_currency_code or "").lower() == "usd":
            return data.transaction_amount_in_cents
        return None


chargeback_stop_real_time = ChargebackStopRealTimeService()
