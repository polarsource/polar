import json

from fastapi import Depends, Header, Request

from polar.config import settings
from polar.external_event.service import external_event as external_event_service
from polar.models.external_event import ExternalEventSource
from polar.postgres import AsyncSession, get_db_session
from polar.routing import APIRouter

from .signature import verify_signature

router = APIRouter(
    prefix="/integrations/chargeback-stop",
    tags=["integrations_chargeback_stop"],
    include_in_schema=False,
)

WEBHOOK_EVENTS = {
    "alert.created",
    "alert.updated",
}


@router.post("/webhook", status_code=202, name="integrations.chargeback_stop.webhook")
async def webhook(
    request: Request,
    x_signature: str = Header(),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    raw_body = await request.body()
    verify_signature(raw_body, x_signature, [settings.CHARGEBACK_STOP_WEBHOOK_SECRET])

    event = json.loads(raw_body)
    event_type: str = event["type"]
    if event_type in WEBHOOK_EVENTS:
        task_name = f"chargeback_stop.webhook.{event_type}"
        await external_event_service.enqueue(
            session, ExternalEventSource.chargeback_stop, task_name, event["id"], event
        )
