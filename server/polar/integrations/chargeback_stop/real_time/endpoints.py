import asyncio
import time

import stripe as stripe_lib
import structlog
from fastapi import Depends, Header, HTTPException, Request, Response
from pydantic import ValidationError

from polar.config import settings
from polar.logging import Logger
from polar.models.chargeback_stop_alert_decision import (
    ChargebackStopAlertFallbackReason,
)
from polar.postgres import (
    AsyncReadSession,
    AsyncSession,
    get_db_read_session,
    get_db_session,
)
from polar.routing import APIRouter

from ..signature import verify_signature
from .schemas import (
    AlertDecisionData,
    AlertDecisionReply,
    OrderLookupReply,
    RealTimeRequest,
)
from .service import AlertAmountUnknown, AlertDecision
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

# RDR and CDRN keep using ChargebackStop's dashboard rules until we support them.
SUPPORTED_ALERT_TYPES = {"alert.decision.ethoca_alert"}


@router.post(
    "/real-time", name="integrations.chargeback_stop.real_time", response_model=None
)
async def real_time(
    request: Request,
    x_signature: str = Header(),
    session: AsyncSession = Depends(get_db_session),
    read_session: AsyncReadSession = Depends(get_db_read_session),
) -> AlertDecisionReply | OrderLookupReply | Response:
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
    decision: AlertDecision | None = None
    fallback_reason: ChargebackStopAlertFallbackReason | None = None
    if event.type in SUPPORTED_ALERT_TYPES:
        try:
            async with asyncio.timeout(DECISION_TIMEOUT_SECONDS):
                decision = await real_time_service.decide_alert(read_session, data)
        except TimeoutError:
            fallback_reason = ChargebackStopAlertFallbackReason.timeout
        except stripe_lib.StripeError:
            fallback_reason = ChargebackStopAlertFallbackReason.stripe_error
        except AlertAmountUnknown:
            fallback_reason = ChargebackStopAlertFallbackReason.unknown_amount
    else:
        fallback_reason = ChargebackStopAlertFallbackReason.unsupported_alert_type

    await real_time_service.record_decision(
        session, event, data, decision, fallback_reason
    )
    log.info(
        "ChargebackStop alert decision",
        request_id=event.id,
        event_type=event.type,
        alert_network_id=data.alert_network_id,
        enrolment_id=data.enrolment_id,
        is_test=data.is_test,
        action=decision.action if decision else None,
        fallback_reason=fallback_reason,
        duration_ms=round((time.monotonic() - started_at) * 1000),
    )
    if decision is None:
        # Returned, not raised, so the decision row is still committed.
        return Response(status_code=503)
    return AlertDecisionReply(action=decision.action, note=decision.note)
