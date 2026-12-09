import json
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

import jwt
import stripe as stripe_lib
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from polar.customer_portal.repository.order import CustomerOrderRepository
from polar.enums import PaymentProcessor
from polar.exceptions import PolarError, ResourceNotFound
from polar.integrations.stripe.service import stripe as stripe_service
from polar.integrations.stripe.utils import get_shared_payment_token_mismatch
from polar.kit.utils import generate_uuid, utc_now
from polar.mcp_event.service import CallbackEndpointError, verify_callback
from polar.models import Order, Organization, PaymentMethod, WebhookEndpoint
from polar.models.webhook_endpoint import WebhookEventType, WebhookFormat
from polar.payment_method.repository import PaymentMethodRepository
from polar.postgres import AsyncSession
from polar.subscription.repository import SubscriptionRepository
from polar.webhook.constants import WEBHOOK_SECRET_PREFIX
from polar.webhook.repository import WebhookEndpointRepository
from polar.webhook.service import webhook as webhook_service

from .schemas import (
    CALLBACK_SECRET_KEY,
    CALLBACK_URL_KEY,
    PUBLIC_KEY_KEY,
    SharedPaymentTokenCallback,
    SharedPaymentTokenOrderPay,
)

CALLBACK_EVENT = WebhookEventType.subscription_shared_payment_token_required
PROOF_MAX_LIFETIME = timedelta(minutes=5)
PROOF_LEEWAY = timedelta(seconds=30)


class SharedPaymentTokenGrantError(PolarError):
    def __init__(self, message: str) -> None:
        super().__init__(message, 400)


class InvalidSharedPaymentTokenProof(PolarError):
    def __init__(self) -> None:
        super().__init__("Invalid proof.", 401)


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


def _get_shared_payment_token(order: Order | None) -> PaymentMethod | None:
    """The token that pays the order's subscription, if one does."""
    if order is None or order.subscription is None:
        return None
    payment_method = order.subscription.payment_method
    if (
        payment_method is None
        or payment_method.deleted_at is not None
        or not payment_method.is_shared_payment_token
    ):
        return None
    return payment_method


class SharedPaymentTokenService:
    async def validate_recurring_grant(
        self,
        session: AsyncSession,
        organization: Organization,
        granted_token: dict[str, Any],
        *,
        currency: str,
        recurring_interval: str,
        recurring_interval_count: int,
        first_charge_at: datetime | None = None,
        first_charge_amount: int | None = None,
    ) -> None:
        """Check the granted token can pay this subscription, and register its callback."""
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

        await self.subscribe_callback(
            session, organization, granted_token.get("shared_metadata") or {}
        )

    async def subscribe_callback(
        self,
        session: AsyncSession,
        organization: Organization,
        shared_metadata: dict[str, str],
    ) -> None:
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

        url = str(callback.url)
        repository = WebhookEndpointRepository.from_session(session)
        endpoint = await repository.get_mcp_subscription(
            organization.id, url, CALLBACK_EVENT
        )
        # The buyer supplies the URL: a secret we don't know yet is challenged,
        # so it can't replace the one another token registered for this URL.
        if endpoint is not None and await endpoint.get_secret() == callback.secret:
            return

        now = utc_now()
        endpoint_id = endpoint.id if endpoint is not None else generate_uuid()
        try:
            await verify_callback(url, callback.secret, endpoint_id, now)
        except CallbackEndpointError as e:
            raise SharedPaymentTokenGrantError(
                f"Shared payment token callback could not be verified: {e.message}."
            ) from e

        update_dict = {
            "secret_encrypted": await WebhookEndpoint.encrypt_secret(
                endpoint_id, callback.secret
            ),
            "secret_generated_at": now,
        }
        if endpoint is not None:
            await repository.update(endpoint, update_dict=update_dict)
            return
        try:
            async with session.begin_nested():
                await repository.create(
                    WebhookEndpoint(
                        id=endpoint_id,
                        format=WebhookFormat.mcp,
                        events=[CALLBACK_EVENT],
                        url=url,
                        organization=organization,
                        **update_dict,
                    ),
                    flush=True,
                )
        except IntegrityError:
            # A concurrent token registered this URL first: go through its endpoint.
            await self.subscribe_callback(session, organization, shared_metadata)

    async def notify_token_required(
        self,
        session: AsyncSession,
        organization: Organization,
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
        try:
            callback = SharedPaymentTokenCallback.model_validate(
                granted_token.get("shared_metadata") or {}
            )
        except ValidationError:
            return
        repository = WebhookEndpointRepository.from_session(session)
        endpoint = await repository.get_mcp_subscription(
            organization.id, str(callback.url), CALLBACK_EVENT
        )
        if endpoint is None:
            return
        await webhook_service.send_to_endpoint(
            session,
            endpoint,
            CALLBACK_EVENT,
            {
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
            subscriptions = await subscription_repository.list_requiring_payment_method(
                payment_method.id, options=subscription_repository.get_eager_options()
            )
            for subscription in subscriptions:
                await self.notify_token_required(
                    session,
                    subscription.organization,
                    granted_token,
                    shared_payment_token_id=granted_token["id"],
                    subscription_id=subscription.id,
                    order_id=None,
                    reason=granted_token["deactivated_reason"],
                )

    async def get_order_by_proof(
        self,
        session: AsyncSession,
        order_id: UUID,
        order_pay: SharedPaymentTokenOrderPay,
    ) -> Order:
        """The order, locked for update, once the proof shows the caller issued
        the token that pays its subscription."""
        repository = CustomerOrderRepository.from_session(session)
        order = await repository.get_by_id_with_payment_method(order_id)
        payment_method = _get_shared_payment_token(order)
        if payment_method is None:
            raise ResourceNotFound()

        # One Stripe read per attempt, before the signature is checked: the rate
        # limit bounds it.
        try:
            public_key = get_public_key(
                await stripe_service.get_shared_payment_granted_token(
                    payment_method.processor_id
                )
            )
        except (stripe_lib.InvalidRequestError, SharedPaymentTokenGrantError) as e:
            raise ResourceNotFound() from e
        if public_key is None:
            raise ResourceNotFound()

        # No replay store: a proof is bound to its order and its new token, and
        # lives 5 minutes at most.
        try:
            claims = jwt.decode(
                order_pay.proof,
                public_key.key,
                algorithms=[public_key.algorithm_name],
                options={"require": ["exp", "iat"]},
                leeway=PROOF_LEEWAY,
            )
        except jwt.InvalidTokenError as e:
            raise InvalidSharedPaymentTokenProof() from e
        issued_at, expires_at = claims["iat"], claims["exp"]
        if (
            not isinstance(issued_at, int | float)
            or not isinstance(expires_at, int | float)
            or expires_at - issued_at > PROOF_MAX_LIFETIME.total_seconds()
            or claims.get("order_id") != str(order_id)
            or claims.get("shared_payment_token_id")
            != order_pay.shared_payment_token_id
        ):
            raise InvalidSharedPaymentTokenProof()

        # The lock comes after the proof, so a caller without the key can't hold
        # the row during the Stripe read.
        order = await repository.get_by_id_with_payment_method(
            order_id, for_update=True
        )
        if order is None or _get_shared_payment_token(order) != payment_method:
            raise ResourceNotFound()
        return order


shared_payment_token = SharedPaymentTokenService()
