import asyncio
import time

import stripe as stripe_lib
import structlog
from fastapi import Depends, Header, HTTPException, Request
from pydantic import ValidationError

from polar.config import settings
from polar.logging import Logger
from polar.postgres import AsyncReadSession, get_db_read_session
from polar.routing import APIRouter

from ..signature import verify_signature
from .schemas import (
    AlertDecisionData,
    AlertDecisionReply,
    OrderLookupReply,
    RealTimeRequest,
)
from .service import AlertAmountUnknown
from .service import chargeback_stop_real_time as real_time_service

log: Logger = structlog.get_logger()

router = APIRouter(
    prefix="/integrations/chargeback-stop",
    tags=["integrations_chargeback_stop"],
    include_in_schema=False,
)

# ChargebackStop allows 1.5 s including the network. Past this, fail fast so it
# applies its own dashboard rules rather than miss the deadline.
DECISION_TIMEOUT_SECONDS = 0.8


@router.post("/real-time", name="integrations.chargeback_stop.real_time")
async def real_time(
    request: Request,
    x_signature: str = Header(),
    session: AsyncReadSession = Depends(get_db_read_session),
) -> AlertDecisionReply | OrderLookupReply:
    raw_body = await request.body()
    verify_signature(raw_body, x_signature, settings.CHARGEBACK_STOP_RTE_SECRETS)
    try:
        event = RealTimeRequest.model_validate_json(raw_body)
    except ValidationError:
        raise HTTPException(400) from None

    if event.type.startswith("lookup.order."):
        return OrderLookupReply(order=None)
    if not event.type.startswith("alert.decision."):
        raise HTTPException(404)

    try:
        data = AlertDecisionData.model_validate(event.data)
    except ValidationError:
        # Not raised as is: its message would carry the card data of the alert.
        raise HTTPException(400) from None
    started_at = time.monotonic()
    try:
        async with asyncio.timeout(DECISION_TIMEOUT_SECONDS):
            decision = await real_time_service.decide_alert(session, data)
    except (TimeoutError, stripe_lib.StripeError, AlertAmountUnknown) as e:
        log.warning(
            "ChargebackStop alert decision failed",
            request_id=event.id,
            alert_network_id=data.alert_network_id,
            error=type(e).__name__,
        )
        raise HTTPException(503) from None

    log.info(
        "ChargebackStop alert decision",
        request_id=event.id,
        event_type=event.type,
        alert_network_id=data.alert_network_id,
        enrolment_id=data.enrolment_id,
        is_test=data.is_test,
        payment_id=decision.payment_id,
        organization_id=decision.organization_id,
        amount=data.transaction_amount_in_cents,
        currency=data.transaction_currency_code,
        amount_in_usd=decision.amount_in_usd,
        action=decision.action,
        duration_ms=round((time.monotonic() - started_at) * 1000),
    )
    return AlertDecisionReply(action=decision.action, note=decision.note)
