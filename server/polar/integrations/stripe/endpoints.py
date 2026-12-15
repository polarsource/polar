import json
from typing import NotRequired, TypedDict

import stripe
import structlog
from fastapi import Depends, HTTPException, Query, Request
from pydantic import UUID4
from starlette.responses import RedirectResponse

from polar.auth.dependencies import WebUserOrAnonymous
from polar.auth.models import is_user
from polar.config import settings
from polar.external_event.service import external_event as external_event_service
from polar.kit.http import get_safe_return_url
from polar.models.external_event import ExternalEventSource
from polar.payout_account.repository import PayoutAccountRepository
from polar.payout_account.service import (
    PayoutAccountExternalLinkUnsupported,
    PayoutAccountRejected,
)
from polar.payout_account.service import payout_account as payout_account_service
from polar.postgres import AsyncSession, get_db_session
from polar.routing import APIRouter

from .account_risk import is_account_risk_event
from .service import stripe_risk_client

log = structlog.get_logger()

stripe.api_key = settings.STRIPE_SECRET_KEY

router = APIRouter(
    prefix="/integrations/stripe", tags=["integrations_stripe"], include_in_schema=False
)


DIRECT_IMPLEMENTED_WEBHOOKS = {
    "payment_intent.succeeded",
    "payment_intent.payment_failed",
    "setup_intent.succeeded",
    "setup_intent.setup_failed",
    "charge.pending",
    "charge.failed",
    "charge.succeeded",
    "charge.updated",
    "charge.dispute.created",
    "charge.dispute.updated",
    "charge.dispute.closed",
    "refund.created",
    "refund.updated",
    "refund.failed",
    "payment_method.automatically_updated",
    "payment_method.detached",
    "identity.verification_session.verified",
    "identity.verification_session.processing",
    "identity.verification_session.requires_input",
    "identity.verification_session.canceled",
}
CONNECT_IMPLEMENTED_WEBHOOKS = {
    "account.updated",
    "payout.updated",
    "payout.paid",
    "payout.failed",
}


async def enqueue(session: AsyncSession, event: stripe.Event) -> None:
    event_type: str = event["type"]
    task_name = f"stripe.webhook.{event_type}"
    await external_event_service.enqueue(
        session, ExternalEventSource.stripe, task_name, event.id, event
    )


@router.get("/refresh", name="integrations.stripe.refresh")
async def stripe_connect_refresh(
    auth_subject: WebUserOrAnonymous,
    return_path: str | None = Query(None),
    id: UUID4 | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
) -> RedirectResponse:
    """Mint a replacement Account Link when Stripe reports the current one is stale."""
    if return_path is None:
        raise HTTPException(404)

    dashboard = RedirectResponse(get_safe_return_url(return_path))

    # Links minted before this parameter existed carry no `id`.
    if id is None or not is_user(auth_subject):
        return dashboard

    repository = PayoutAccountRepository.from_session(session)
    payout_account = await repository.get_by_id(id)
    if payout_account is None or payout_account.admin_id != auth_subject.subject.id:
        return dashboard

    try:
        link = await payout_account_service.onboarding_link(payout_account, return_path)
    except (
        PayoutAccountExternalLinkUnsupported,
        PayoutAccountRejected,
        stripe.StripeError,
    ):
        log.warning("stripe.connect.refresh_link_failed", payout_account_id=str(id))
        return dashboard

    return RedirectResponse(link.url)


async def _read_signed_payload(request: Request, secret: str) -> tuple[bytes, str]:
    # An empty secret verifies against an empty key, which anyone can forge.
    # Treat it as a disabled endpoint.
    if not secret:
        raise HTTPException(status_code=404)

    payload = await request.body()
    sig_header = request.headers.get("Stripe-Signature")
    if sig_header is None:
        raise HTTPException(status_code=400)
    return payload, sig_header


class WebhookEventGetter:
    def __init__(self, secret: str) -> None:
        self.secret = secret

    async def __call__(self, request: Request) -> stripe.Event:
        payload, sig_header = await _read_signed_payload(request, self.secret)
        try:
            return stripe.Webhook.construct_event(payload, sig_header, self.secret)
        except ValueError as e:
            raise HTTPException(status_code=400) from e
        except stripe.SignatureVerificationError as e:
            raise HTTPException(status_code=401) from e


class StripeEventNotificationRelatedObject(TypedDict):
    id: str
    type: str
    url: str


class StripeEventNotificationPayload(TypedDict):
    id: str
    type: str
    related_object: NotRequired[StripeEventNotificationRelatedObject | None]


class WebhookEventNotificationGetter:
    """
    Thin (v2) events: `construct_event` only accepts snapshot events.
    """

    def __init__(self, secret: str) -> None:
        self.secret = secret

    async def __call__(self, request: Request) -> StripeEventNotificationPayload:
        payload, sig_header = await _read_signed_payload(request, self.secret)
        try:
            stripe_risk_client.parse_event_notification(
                payload, sig_header, self.secret
            )
        except (ValueError, KeyError, TypeError) as e:
            raise HTTPException(status_code=400) from e
        except stripe.SignatureVerificationError as e:
            raise HTTPException(status_code=401) from e
        return json.loads(payload)


@router.post("/webhook", status_code=202, name="integrations.stripe.webhook")
async def webhook(
    session: AsyncSession = Depends(get_db_session),
    event: stripe.Event = Depends(WebhookEventGetter(settings.STRIPE_WEBHOOK_SECRET)),
) -> None:
    if event["type"] in DIRECT_IMPLEMENTED_WEBHOOKS:
        await enqueue(session, event)


@router.post(
    "/webhook-connect", status_code=202, name="integrations.stripe.webhook_connect"
)
async def webhook_connect(
    session: AsyncSession = Depends(get_db_session),
    event: stripe.Event = Depends(
        WebhookEventGetter(settings.STRIPE_CONNECT_WEBHOOK_SECRET)
    ),
) -> None:
    if event["type"] in CONNECT_IMPLEMENTED_WEBHOOKS:
        return await enqueue(session, event)


@router.post(
    "/webhook-account-risk",
    status_code=202,
    name="integrations.stripe.webhook_account_risk",
)
async def webhook_account_risk(
    session: AsyncSession = Depends(get_db_session),
    event: StripeEventNotificationPayload = Depends(
        WebhookEventNotificationGetter(settings.STRIPE_ACCOUNT_RISK_WEBHOOK_SECRET)
    ),
) -> None:
    if is_account_risk_event(event["type"]):
        await external_event_service.enqueue(
            session,
            ExternalEventSource.stripe,
            "stripe.account_risk_signal",
            event["id"],
            dict(event),
        )
