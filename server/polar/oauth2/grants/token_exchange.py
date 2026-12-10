import asyncio
import time
import typing
from collections.abc import Iterable
from typing import Any
from uuid import UUID

import httpx2
import jwt
from authlib.oauth2 import OAuth2Error
from authlib.oauth2.rfc6749.errors import (
    InvalidRequestError,
    InvalidScopeError,
)
from authlib.oauth2.rfc6749.grants import BaseGrant, TokenEndpointMixin
from authlib.oauth2.rfc6749.hooks import hooked

from polar.config import settings
from polar.federation_policy.repository import get_matching_federation_policies
from polar.kit.http import TLS13_CONTEXT, SSRFBlockedError, SSRFSafeTransport
from polar.models import FederationPolicy
from polar.oauth2.constants import (
    ACCESS_TOKEN_TYPE,
    ID_TOKEN_TYPE,
    TOKEN_EXCHANGE_EXPIRES_IN,
    TOKEN_EXCHANGE_GRANT_TYPE,
)
from polar.oauth2.repository import lock_unused_subject_token
from polar.oauth2.sub_type import SubType
from polar.sso.schemas import DISCOVERY_PATH

if typing.TYPE_CHECKING:
    from polar.oauth2.authorization_server import AuthorizationServer

# Asymmetric only
SUBJECT_TOKEN_ALGORITHMS = [
    "RS256",
    "RS384",
    "RS512",
    "PS256",
    "PS384",
    "PS512",
    "ES256",
    "ES384",
    "ES512",
    "EdDSA",
]
SUBJECT_TOKEN_LEEWAY = 30
JWKS_TTL = 300
JWKS_MIN_REFRESH = 30
JWKS_TIMEOUT = 5.0

_jwks_cache: dict[str, tuple[float, jwt.PyJWKSet]] = {}


class InvalidTargetError(OAuth2Error):
    """RFC 8693 section 2.2.2."""

    error = "invalid_target"


def _require_https(url: Any) -> str:
    if not isinstance(url, str) or not url.startswith("https://"):
        raise ValueError("Not an HTTPS URL")
    return url


async def _fetch_jwks(issuer: str) -> Any:
    async with httpx2.AsyncClient(
        transport=SSRFSafeTransport(ssl_context=TLS13_CONTEXT),
        timeout=JWKS_TIMEOUT,
        headers={"User-Agent": settings.POLAR_USER_AGENT},
    ) as client:
        response = await client.get(
            f"{_require_https(issuer).rstrip('/')}{DISCOVERY_PATH}"
        )
        discovery = response.raise_for_status().json()
        if not isinstance(discovery, dict) or discovery.get("issuer") != issuer:
            raise ValueError("Discovery document doesn't belong to the issuer")
        response = await client.get(_require_https(discovery.get("jwks_uri")))
        return response.raise_for_status().json()


def _get_jwks(issuer: str, *, max_age: float = JWKS_TTL) -> jwt.PyJWKSet:
    cached = _jwks_cache.get(issuer)
    if cached is not None and time.monotonic() - cached[0] < max_age:
        return cached[1]
    # The grant runs in a worker thread, which has no event loop of its own.
    jwks = jwt.PyJWKSet.from_dict(asyncio.run(_fetch_jwks(issuer)))
    _jwks_cache[issuer] = (time.monotonic(), jwks)
    return jwks


def _get_signing_key(issuer: str, kid: str) -> jwt.PyJWK:
    try:
        return _get_jwks(issuer)[kid]
    except KeyError:
        # The issuer may have rotated its keys since we cached them.
        return _get_jwks(issuer, max_age=JWKS_MIN_REFRESH)[kid]


class TokenExchangeGrant(BaseGrant, TokenEndpointMixin):
    """Trades a workload's OIDC ID token for an organization access token
    (RFC 8693), when a federation policy of that organization trusts it.
    """

    GRANT_TYPE = TOKEN_EXCHANGE_GRANT_TYPE

    server: "AuthorizationServer"
    scope: str
    jti: str
    subject_token_expires_at: int

    def validate_token_request(self) -> None:
        form = self.request.form
        subject_token = form.get("subject_token")
        if not subject_token:
            raise InvalidRequestError("Missing 'subject_token' in request.")
        if form.get("subject_token_type") != ID_TOKEN_TYPE:
            raise InvalidRequestError(f"'subject_token_type' must be {ID_TOKEN_TYPE}.")
        if form.get("requested_token_type") not in (None, ACCESS_TOKEN_TYPE):
            raise InvalidRequestError(
                f"'requested_token_type' must be {ACCESS_TOKEN_TYPE}."
            )
        organization_id = self._get_organization_id(form.get("resource"))

        policy = self._get_policy(organization_id, subject_token)
        claims = self._verify_subject_token(subject_token, policy)
        self.jti = claims["jti"]
        self.subject_token_expires_at = claims["exp"] + SUBJECT_TOKEN_LEEWAY
        if not lock_unused_subject_token(self.server.session, self.jti):
            raise InvalidRequestError("The subject token has already been used.")

        self.scope = self._get_scope(policy)
        self.request.client = policy.oauth2_client
        self.request.user = SubType.organization, policy.organization

    @hooked
    def create_token_response(self) -> tuple[int, Any, Iterable[tuple[str, str]]]:
        token = self.generate_token(
            user=self.request.user,
            scope=self.scope,
            expires_in=TOKEN_EXCHANGE_EXPIRES_IN,
            include_refresh_token=False,
        )
        self.save_token(
            {
                **token,
                "nonce": self.jti,
                "subject_token_expires_at": self.subject_token_expires_at,
            }
        )
        return (
            200,
            {**token, "issued_token_type": ACCESS_TOKEN_TYPE},
            self.TOKEN_RESPONSE_HEADER,
        )

    def _get_organization_id(self, resource: str | None) -> UUID:
        if not resource:
            raise InvalidRequestError("Missing 'resource' in request.")
        prefix = settings.generate_external_url("/v1/organizations/")
        try:
            if not resource.startswith(prefix):
                raise ValueError()
            return UUID(resource.removeprefix(prefix))
        except ValueError as e:
            raise InvalidTargetError(
                description=f"'resource' must be {prefix}{{organization_id}}."
            ) from e

    def _get_policy(
        self, organization_id: UUID, subject_token: str
    ) -> FederationPolicy:
        try:
            claims = jwt.decode(subject_token, options={"verify_signature": False})
        except jwt.InvalidTokenError as e:
            raise InvalidRequestError("The subject token is not a JWT.") from e

        issuer, subject, audience = (claims.get(c) for c in ("iss", "sub", "aud"))
        if not isinstance(issuer, str) or not isinstance(subject, str):
            raise InvalidRequestError("The subject token has no issuer or subject.")
        audiences = audience if isinstance(audience, list) else [audience]
        policies = get_matching_federation_policies(
            self.server.session,
            organization_id=organization_id,
            issuer=issuer,
            subject=subject,
            audiences=[a for a in audiences if isinstance(a, str)],
        )
        # A token with several audiences can match several policies, each with
        # its own scope: refuse to pick one.
        if len(policies) != 1:
            raise InvalidRequestError(
                "No federation policy of this organization matches the subject token."
            )
        return policies[0]

    def _verify_subject_token(
        self, subject_token: str, policy: FederationPolicy
    ) -> dict[str, Any]:
        try:
            kid = jwt.get_unverified_header(subject_token)["kid"]
            key = _get_signing_key(policy.issuer, kid)
            claims = jwt.decode(
                subject_token,
                key.key,
                algorithms=SUBJECT_TOKEN_ALGORITHMS,
                issuer=policy.issuer,
                audience=policy.audience,
                leeway=SUBJECT_TOKEN_LEEWAY,
                options={"require": ["exp", "iat", "jti"]},
            )
            if not isinstance(claims["jti"], str) or not claims["jti"]:
                raise ValueError("Invalid jti")
            return claims
        except (
            jwt.PyJWTError,
            httpx2.HTTPError,
            SSRFBlockedError,
            KeyError,
            ValueError,
        ) as e:
            raise InvalidRequestError("The subject token could not be verified.") from e

    def _get_scope(self, policy: FederationPolicy) -> str:
        requested: str | None = self.request.payload.scope
        if not requested:
            return policy.scope
        if not set(requested.split()) <= set(policy.scope.split()):
            raise InvalidScopeError()
        return requested
