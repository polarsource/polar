import typing
from collections.abc import Iterable
from datetime import timedelta
from typing import Any
from uuid import UUID

import jwt
import stripe as stripe_lib
import structlog
from authlib.oauth2.rfc6749 import OAuth2Request
from authlib.oauth2.rfc6749.errors import InvalidRequestError
from authlib.oauth2.rfc6749.grants import BaseGrant, TokenEndpointMixin
from authlib.oauth2.rfc6749.hooks import hooked

from polar.config import settings
from polar.integrations.stripe.service import stripe as stripe_service
from polar.kit.crypto import generate_token_hash_pair
from polar.logging import Logger
from polar.models import Member, MemberSession
from polar.models.member_session import MEMBER_SESSION_TOKEN_PREFIX
from polar.oauth2.constants import (
    ACCESS_TOKEN_TYPE,
    JWT_TOKEN_TYPE,
    TOKEN_EXCHANGE_GRANT_TYPE,
)
from polar.shared_payment_token.repository import get_subscription_token_and_owner
from polar.shared_payment_token.service import (
    SharedPaymentTokenGrantError,
    get_public_key,
)

from .token_exchange import InvalidTargetError

if typing.TYPE_CHECKING:
    from polar.oauth2.authorization_server import AuthorizationServer

log: Logger = structlog.get_logger()

PROOF_MAX_LIFETIME = timedelta(minutes=5)
PROOF_LEEWAY = timedelta(seconds=30)


class SharedPaymentTokenProofGrant(BaseGrant, TokenEndpointMixin):
    """Trades a proof, signed with the key of the shared payment token that pays
    a subscription, for a session of the customer's owner member (RFC 8693).
    """

    GRANT_TYPE = TOKEN_EXCHANGE_GRANT_TYPE

    server: "AuthorizationServer"
    member: Member

    @classmethod
    def check_token_endpoint(cls, request: OAuth2Request) -> bool:
        return (
            super().check_token_endpoint(request)
            and request.form.get("subject_token_type") == JWT_TOKEN_TYPE
        )

    def validate_token_request(self) -> None:
        form = self.request.form
        subject_token = form.get("subject_token")
        if not subject_token:
            raise InvalidRequestError("Missing 'subject_token' in request.")
        if form.get("requested_token_type") not in (None, ACCESS_TOKEN_TYPE):
            raise InvalidRequestError(
                f"'requested_token_type' must be {ACCESS_TOKEN_TYPE}."
            )
        subscription_id = self._get_subscription_id(form.get("resource"))

        member = self._get_member(subscription_id, subject_token)
        # One answer for every failure: it must not tell whether the
        # subscription exists.
        if member is None:
            raise InvalidRequestError("The subject token could not be verified.")
        self.member = member

    @hooked
    def create_token_response(self) -> tuple[int, Any, Iterable[tuple[str, str]]]:
        token, token_hash = generate_token_hash_pair(prefix=MEMBER_SESSION_TOKEN_PREFIX)
        self.server.session.add(MemberSession(token=token_hash, member=self.member))
        self.server.session.flush()
        return (
            200,
            {
                "access_token": token,
                "token_type": "Bearer",
                "expires_in": int(settings.CUSTOMER_SESSION_TTL.total_seconds()),
                "issued_token_type": ACCESS_TOKEN_TYPE,
            },
            self.TOKEN_RESPONSE_HEADER,
        )

    def _get_subscription_id(self, resource: str | None) -> UUID:
        prefix = settings.generate_external_url("/v1/customer-portal/subscriptions/")
        try:
            if resource is None or not resource.startswith(prefix):
                raise ValueError()
            return UUID(resource.removeprefix(prefix))
        except ValueError as e:
            raise InvalidTargetError(
                description=f"'resource' must be {prefix}{{subscription_id}}."
            ) from e

    def _get_member(self, subscription_id: UUID, subject_token: str) -> Member | None:
        token_and_owner = get_subscription_token_and_owner(
            self.server.session, subscription_id
        )
        if token_and_owner is None:
            return None
        shared_payment_token_id, owner = token_and_owner

        # The key lives on Stripe, so each attempt costs a Stripe read before
        # the proof can be checked. Nothing limits the rate of attempts.
        try:
            public_key = get_public_key(
                stripe_service.get_shared_payment_granted_token_sync(
                    shared_payment_token_id
                )
            )
        except stripe_lib.InvalidRequestError, SharedPaymentTokenGrantError:
            return None
        if public_key is None:
            return None

        try:
            claims = jwt.decode(
                subject_token,
                public_key.key,
                algorithms=[public_key.algorithm_name],
                audience=settings.BASE_URL,
                options={"require": ["exp", "iat", "aud"]},
                leeway=PROOF_LEEWAY,
            )
        except jwt.InvalidTokenError:
            return None
        issued_at, expires_at = claims["iat"], claims["exp"]
        if (
            not isinstance(issued_at, int | float)
            or not isinstance(expires_at, int | float)
            or expires_at - issued_at > PROOF_MAX_LIFETIME.total_seconds()
        ):
            return None

        if owner is None:
            log.warning(
                "oauth2.shared_payment_token_proof.customer_without_owner",
                subscription_id=subscription_id,
            )
        return owner
