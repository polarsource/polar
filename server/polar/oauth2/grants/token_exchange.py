import asyncio
import hashlib
import time
import typing
from collections.abc import Sequence
from typing import Any
from uuid import UUID

import httpx2
import jwt
from authlib.oauth2 import OAuth2Error
from authlib.oauth2.rfc6749 import JsonResponse
from authlib.oauth2.rfc6749.errors import (
    InvalidRequestError,
    InvalidScopeError,
)
from authlib.oauth2.rfc6749.grants import BaseGrant, TokenEndpointMixin

from polar.auth.scope import PLATFORM_WEBHOOK_SCOPES
from polar.config import settings
from polar.federation_policy.repository import (
    get_matching_external_organization_policies,
    get_matching_organization_policies,
    get_matching_platform_policies,
)
from polar.kit import jwt as polar_jwt
from polar.kit.http import TLS13_CONTEXT, SSRFBlockedError, SSRFSafeTransport
from polar.models import FederationPolicy, OAuth2Client, Organization, Platform
from polar.oauth2.constants import (
    ACCESS_TOKEN_TYPE,
    CLI_CLIENT_IDS,
    ID_TOKEN_TYPE,
    TOKEN_EXCHANGE_EXPIRES_IN,
    TOKEN_EXCHANGE_GRANT_TYPE,
)
from polar.oauth2.repository import lock_unused_subject_token
from polar.oauth2.sub_type import SubType, SubTypeValue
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


class TokenExchangeGrant(
    BaseGrant[OAuth2Client, SubTypeValue],
    TokenEndpointMixin[OAuth2Client, SubTypeValue],
):
    """Trades a workload's OIDC ID token for an organization access token
    (RFC 8693), when a federation policy of that organization trusts it.
    """

    GRANT_TYPE = TOKEN_EXCHANGE_GRANT_TYPE

    server: "AuthorizationServer"
    scope: str
    nonce: str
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
        target = self._get_target(form.get("resource"))

        policy, sub = self._get_policy(target, subject_token)
        self.nonce, claims = self._verify_subject_token(subject_token, policy)
        self.subject_token_expires_at = claims["exp"] + SUBJECT_TOKEN_LEEWAY
        if not lock_unused_subject_token(self.server.session, self.nonce):
            raise InvalidRequestError("The subject token has already been used.")

        self.scope = self._get_scope(policy, sub[0])
        self.request.client = policy.oauth2_client
        self.request.user = sub

    def create_token_response(self) -> JsonResponse:
        token = self.generate_token(
            user=self.request.user,
            scope=self.resolve_scope(self.scope),
            expires_in=TOKEN_EXCHANGE_EXPIRES_IN,
            include_refresh_token=False,
        )
        self.save_token(
            {
                **token,
                "nonce": self.nonce,
                "subject_token_expires_at": self.subject_token_expires_at,
            }
        )
        return JsonResponse(
            {**token, "issued_token_type": ACCESS_TOKEN_TYPE},
        )

    def _get_target(self, resource: str | None) -> tuple[SubType, UUID, str | None]:
        """The token subject type, resource UUID and optional external ID."""
        if not resource:
            raise InvalidRequestError("Missing 'resource' in request.")
        organizations = settings.generate_external_url("/v1/organizations/")
        platforms = settings.generate_external_url("/v1/platforms/")
        for sub_type, prefix in (
            (SubType.organization, organizations),
            (SubType.platform, platforms),
        ):
            if resource.startswith(prefix):
                target = resource.removeprefix(prefix)
                try:
                    if sub_type == SubType.platform:
                        platform_id, _, external_id = target.partition(
                            "/organizations/external/"
                        )
                        if external_id:
                            return SubType.organization, UUID(platform_id), external_id
                    return sub_type, UUID(target), None
                except ValueError:
                    break
        raise InvalidTargetError(
            description=(
                f"'resource' must be {organizations}{{organization_id}}, "
                f"{platforms}{{platform_id}} or "
                f"{platforms}{{platform_id}}/organizations/external/{{external_id}}."
            )
        )

    def _get_policy(
        self, target: tuple[SubType, UUID, str | None], subject_token: str
    ) -> tuple[FederationPolicy, SubTypeValue]:
        try:
            claims = jwt.decode(subject_token, options={"verify_signature": False})
        except jwt.InvalidTokenError as e:
            raise InvalidRequestError("The subject token is not a JWT.") from e

        issuer, subject, audience = (claims.get(c) for c in ("iss", "sub", "aud"))
        if not isinstance(issuer, str) or not isinstance(subject, str):
            raise InvalidRequestError("The subject token has no issuer or subject.")
        claimed_audiences = audience if isinstance(audience, list) else [audience]
        sub_type, target_id, external_id = target
        audiences = [a for a in claimed_audiences if isinstance(a, str)]
        policies: Sequence[tuple[FederationPolicy, Organization | Platform]]
        if external_id is not None:
            policies = get_matching_external_organization_policies(
                self.server.session,
                platform_id=target_id,
                external_id=external_id,
                issuer=issuer,
                subject=subject,
                audiences=audiences,
            )
        elif sub_type == SubType.platform:
            policies = get_matching_platform_policies(
                self.server.session,
                platform_id=target_id,
                issuer=issuer,
                subject=subject,
                audiences=audiences,
            )
        else:
            policies = get_matching_organization_policies(
                self.server.session,
                organization_id=target_id,
                issuer=issuer,
                subject=subject,
                audiences=audiences,
            )
        # A token with several audiences can match several policies, each with
        # its own scope: refuse to pick one.
        if len(policies) != 1:
            raise InvalidRequestError(
                "No federation policy for this resource matches the subject token."
            )
        policy, sub = policies[0]
        return policy, (sub_type, sub)

    def _verify_subject_token(
        self, subject_token: str, policy: FederationPolicy
    ) -> tuple[str, dict[str, Any]]:
        try:
            if policy.issuer == settings.BASE_URL:
                claims = polar_jwt.decode_sync(
                    token=subject_token,
                    type="user_identity_assertion",
                    issuer=settings.BASE_URL,
                    audience=settings.BASE_URL,
                    require=["exp", "iat", "sub", "jti"],
                )
                if claims["aud"] != settings.BASE_URL or not claims["jti"]:
                    raise ValueError("Invalid CLI identity token")
                return claims["jti"], claims
            if policy.issuer in CLI_CLIENT_IDS:
                raise ValueError(
                    "Cannot exchange assertions from another Polar environment"
                )

            kid = jwt.get_unverified_header(subject_token)["kid"]
            key = _get_signing_key(policy.issuer, kid)
            claims = jwt.decode(
                subject_token,
                key.key,
                algorithms=SUBJECT_TOKEN_ALGORITHMS,
                issuer=policy.issuer,
                audience=policy.audience,
                leeway=SUBJECT_TOKEN_LEEWAY,
                options={"require": ["exp", "iat"]},
            )
            if "jti" in claims:
                nonce = claims["jti"]
                if not isinstance(nonce, str) or not nonce:
                    raise ValueError("Invalid jti")
            else:
                signing_input = subject_token.rsplit(".", 1)[0]
                nonce = hashlib.sha256(signing_input.encode()).hexdigest()
            return nonce, claims
        except (
            jwt.PyJWTError,
            httpx2.HTTPError,
            SSRFBlockedError,
            KeyError,
            ValueError,
        ) as e:
            raise InvalidRequestError("The subject token could not be verified.") from e

    def _get_scope(self, policy: FederationPolicy, sub_type: SubType) -> str:
        allowed = policy.scope.split()
        if sub_type != SubType.platform:
            allowed = [
                scope for scope in allowed if scope not in PLATFORM_WEBHOOK_SCOPES
            ]
        if not allowed:
            raise InvalidScopeError()
        requested: str | None = self.request.payload.scope
        if not requested:
            return " ".join(allowed)
        if not set(requested.split()) <= set(allowed):
            raise InvalidScopeError()
        return requested
