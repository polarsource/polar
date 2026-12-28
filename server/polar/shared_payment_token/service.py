import json
from collections.abc import Mapping
from datetime import datetime
from ssl import SSLError
from typing import Any
from uuid import UUID

import httpx2
import jwt
import stripe as stripe_lib
import structlog
from dramatiq import Retry
from dramatiq.common import compute_backoff
from pydantic import ValidationError

from polar.config import Environment, settings
from polar.enums import PaymentProcessor
from polar.exceptions import PolarError
from polar.integrations.stripe.service import stripe as stripe_service
from polar.integrations.stripe.utils import get_shared_payment_token_mismatch
from polar.kit.db.postgres import AsyncSession
from polar.kit.http import SSRFBlockedError
from polar.kit.utils import generate_uuid, utc_now
from polar.logging import Logger
from polar.mcp_event.service import CallbackEndpointError, verify_callback
from polar.payment_method.repository import PaymentMethodRepository
from polar.subscription.repository import SubscriptionRepository
from polar.webhook.constants import MCP_WEBHOOK_MAX_DELIVERIES, WEBHOOK_SECRET_PREFIX
from polar.webhook.tasks import sign_webhook
from polar.worker import HTTPXMiddleware, enqueue_job, get_retries

from .schemas import (
    CALLBACK_EVENT_NAME,
    CALLBACK_SECRET_KEY,
    CALLBACK_URL_KEY,
    PUBLIC_KEY_KEY,
    SharedPaymentTokenCallback,
)

log: Logger = structlog.get_logger()

CALLBACK_DISABLED_KEY = "callback_disabled"


class SharedPaymentTokenGrantError(PolarError):
    def __init__(self, message: str) -> None:
        super().__init__(message, 400)


# The JWK key types an agent can sign with, and the JWT algorithm of each.
SUPPORTED_PUBLIC_KEYS = {("OKP", "Ed25519"): "EdDSA"}


def get_public_key(granted_token: dict[str, Any]) -> jwt.PyJWK | None:
    """The key the agent that issued the token signs its requests with."""
    raw = (granted_token.get("shared_metadata") or {}).get(PUBLIC_KEY_KEY)
    if raw is None:
        return None
    try:
        jwk = json.loads(raw)
        algorithm = SUPPORTED_PUBLIC_KEYS[jwk["kty"], jwk["crv"]]
        if "d" in jwk:
            raise ValueError("Private key")
        return jwt.PyJWK.from_dict(jwk, algorithm=algorithm)
    except (ValueError, KeyError, TypeError, jwt.PyJWTError) as e:
        raise SharedPaymentTokenGrantError(
            f"Shared payment token `{PUBLIC_KEY_KEY}` must be a public Ed25519 key "
            "in JWK format."
        ) from e


class SharedPaymentTokenService:
    async def validate_recurring_grant(
        self,
        granted_token: dict[str, Any],
        *,
        currency: str,
        recurring_interval: str,
        recurring_interval_count: int,
        first_charge_at: datetime | None = None,
        first_charge_amount: int | None = None,
    ) -> None:
        """Check the granted token can pay this subscription, and challenge its callback."""
        mismatch = get_shared_payment_token_mismatch(
            granted_token,
            currency=currency,
            recurring_interval=recurring_interval,
            recurring_interval_count=recurring_interval_count,
            first_charge_at=first_charge_at,
            first_charge_amount=first_charge_amount,
        )
        if mismatch is not None:
            raise SharedPaymentTokenGrantError(mismatch)

        get_public_key(granted_token)

        await self._challenge_callback(granted_token.get("shared_metadata") or {})

    async def _challenge_callback(self, shared_metadata: dict[str, str]) -> None:
        if not {CALLBACK_URL_KEY, CALLBACK_SECRET_KEY} & shared_metadata.keys():
            return
        try:
            callback = SharedPaymentTokenCallback.model_validate(shared_metadata)
        except ValidationError:
            # Not chained: the validation error quotes the secret.
            raise SharedPaymentTokenGrantError(
                "Shared payment token callback must set an HTTPS "
                f"`{CALLBACK_URL_KEY}` and a `{CALLBACK_SECRET_KEY}` made of "
                f"{WEBHOOK_SECRET_PREFIX} followed by 24 to 64 base64-encoded bytes."
            ) from None

        try:
            await verify_callback(str(callback.url), callback.secret, None, utc_now())
        except CallbackEndpointError as e:
            raise SharedPaymentTokenGrantError(
                f"Shared payment token callback could not be verified: {e.message}."
            ) from e

    def notify_token_required(
        self,
        granted_token: dict[str, Any],
        *,
        shared_payment_token_id: str,
        subscription_id: UUID,
        order_id: UUID | None,
        reason: str,
    ) -> None:
        # Only a seller resolves a token, and Polar never does.
        if reason == "resolved":
            return
        if self._get_callback(granted_token) is None:
            return
        enqueue_job(
            "shared_payment_token.callback",
            shared_payment_token_id=shared_payment_token_id,
            event_id=generate_uuid(),
            timestamp=utc_now().isoformat(),
            data={
                "subscription_id": str(subscription_id),
                "order_id": str(order_id) if order_id is not None else None,
                "shared_payment_token_id": shared_payment_token_id,
                "reason": reason,
            },
        )

    async def notify_deactivated(
        self, session: AsyncSession, granted_token: dict[str, Any]
    ) -> None:
        """Notify the agent for each subscription its deactivated token still pays."""
        payment_method_repository = PaymentMethodRepository.from_session(session)
        subscription_repository = SubscriptionRepository.from_session(session)
        for payment_method in await payment_method_repository.get_all_by_processor_id(
            PaymentProcessor.stripe, granted_token["id"]
        ):
            for (
                subscription
            ) in await subscription_repository.list_requiring_payment_method(
                payment_method.id
            ):
                self.notify_token_required(
                    granted_token,
                    shared_payment_token_id=granted_token["id"],
                    subscription_id=subscription.id,
                    order_id=None,
                    reason=granted_token["deactivated_reason"],
                )

    async def send_callback(
        self,
        session: AsyncSession,
        *,
        shared_payment_token_id: str,
        event_id: UUID,
        timestamp: str,
        data: Mapping[str, str | None],
    ) -> None:
        bound_log = log.bind(
            shared_payment_token_id=shared_payment_token_id, event_id=event_id
        )
        repository = PaymentMethodRepository.from_session(session)
        payment_methods = await repository.get_all_by_processor_id(
            PaymentProcessor.stripe, shared_payment_token_id
        )
        if any(pm.method_metadata.get(CALLBACK_DISABLED_KEY) for pm in payment_methods):
            bound_log.info("Shared payment token callback disabled, skipping")
            return

        # Read at each attempt, so the secret never goes through the job queue.
        try:
            granted_token = await stripe_service.get_shared_payment_granted_token(
                shared_payment_token_id
            )
        except stripe_lib.InvalidRequestError:
            bound_log.info("Shared payment token not found, skipping")
            return
        callback = self._get_callback(granted_token)
        if callback is None:
            return

        # In development, don't send callbacks for real
        if settings.ENV == Environment.development:
            return

        payload = json.dumps(
            {
                "eventId": str(event_id),
                "name": CALLBACK_EVENT_NAME,
                "timestamp": timestamp,
                "data": data,
                "cursor": None,
            }
        )
        now = utc_now()
        headers = {
            "user-agent": "polar.sh webhooks",
            "content-type": "application/json",
            "webhook-id": str(event_id),
            "webhook-timestamp": str(int(now.timestamp())),
            "webhook-signature": sign_webhook(
                callback.secret, str(event_id), now, payload, secret_generated_at=now
            ),
        }
        status_code: int | None = None
        try:
            response = await HTTPXMiddleware.get().post(
                httpx2.URL(str(callback.url)),
                content=payload,
                headers=headers,
                timeout=10.0,
                follow_redirects=False,
            )
            status_code = response.status_code
            response.raise_for_status()
        except (httpx2.HTTPError, SSLError, SSRFBlockedError) as e:
            attempt = get_retries() + 1
            bound_log.info(
                "Shared payment token callback failed",
                status_code=status_code,
                attempt=attempt,
                error=str(e),
            )
            if status_code == 410:
                for payment_method in payment_methods:
                    await repository.update(
                        payment_method,
                        update_dict={
                            "method_metadata": {
                                **payment_method.method_metadata,
                                CALLBACK_DISABLED_KEY: True,
                            }
                        },
                    )
            elif status_code != 413 and attempt < MCP_WEBHOOK_MAX_DELIVERIES:
                _, delay = compute_backoff(
                    attempt,
                    factor=settings.WORKER_MIN_BACKOFF_MILLISECONDS,
                    max_backoff=20 * 60_000,
                )
                raise Retry(delay=delay) from e
        else:
            bound_log.info(
                "Shared payment token callback delivered", status_code=status_code
            )

    def _get_callback(
        self, granted_token: dict[str, Any]
    ) -> SharedPaymentTokenCallback | None:
        try:
            return SharedPaymentTokenCallback.model_validate(
                granted_token.get("shared_metadata") or {}
            )
        except ValidationError:
            return None


shared_payment_token = SharedPaymentTokenService()
