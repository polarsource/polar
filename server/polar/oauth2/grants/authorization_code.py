import time
import typing
import uuid

import structlog
from authlib.oauth2.rfc6749.errors import (
    InvalidRequestError,
    InvalidScopeError,
)
from authlib.oauth2.rfc6749.grants import (
    AuthorizationCodeGrant as _AuthorizationCodeGrant,
)
from authlib.oauth2.rfc6749.requests import OAuth2Request
from authlib.oauth2.rfc7636 import CodeChallenge as _CodeChallenge
from authlib.oidc.core.grants import OpenIDCode as _OpenIDCode
from authlib.oidc.core.grants import OpenIDToken as _OpenIDToken
from authlib.oidc.core.util import create_half_hash
from sqlalchemy import select
from sqlalchemy.orm import Session

from polar.authz.repository import select_accessible_org_ids
from polar.kit.crypto import (
    generate_token,
    get_token_hash,
    get_token_hash_candidates,
)
from polar.kit.signer import get_signers_by_algorithm, sign_jws
from polar.models import (
    OAuth2AuthorizationCode,
    OAuth2AuthorizationCodeOrganization,
    OAuth2Client,
    OAuth2Grant,
)

from ..constants import (
    AUTHORIZATION_CODE_PREFIX,
    ID_TOKEN_EXPIRES_IN,
    ISSUER,
)
from ..requests import StarletteOAuth2Payload, StarletteOAuth2Request
from ..service.oauth2_grant import oauth2_grant as oauth2_grant_service
from ..sub_type import SubType, SubTypeValue
from ..userinfo import UserInfo, generate_user_info

if typing.TYPE_CHECKING:
    from ..authorization_server import AuthorizationServer

log = structlog.get_logger()


def _exists_nonce(session: Session, nonce: str, request: OAuth2Request) -> bool:
    statement = select(OAuth2AuthorizationCode).where(
        OAuth2AuthorizationCode.client_id == request.payload.client_id,
        OAuth2AuthorizationCode.nonce == nonce,
    )
    result = session.execute(statement)
    return result.unique().scalar_one_or_none() is not None


class AuthorizationCodeGrant(
    _AuthorizationCodeGrant[OAuth2Client, SubTypeValue, OAuth2AuthorizationCode]
):
    server: "AuthorizationServer"
    request: StarletteOAuth2Request
    TOKEN_ENDPOINT_AUTH_METHODS = ["client_secret_basic", "client_secret_post", "none"]
    organization_ids: list[uuid.UUID] | None = None
    consent_grant: OAuth2Grant | None = None

    def __init__(
        self, request: StarletteOAuth2Request, server: "AuthorizationServer"
    ) -> None:
        super().__init__(request, server)
        self.register_authorization_parameters({"sub_type": str})
        # OpenIDCode chooses its hooks from the scope at registration time.
        if request.payload.response_type == "code" and request.payload.scope is None:
            request.payload.data["scope"] = self.query_authorization_client().scope

    def validate_authorization_request_payload(self, redirect_uri: str) -> None:
        super().validate_authorization_request_payload(redirect_uri)
        if not self.request.scope:
            raise InvalidScopeError()

    def validate_consent_request(self) -> str:
        redirect_uri = super().validate_consent_request()
        requested = (
            self.request.payload.data.get("sub_type") or self.client.default_sub_type
        )
        if requested not in (SubType.organization, SubType.user):
            raise InvalidRequestError("Invalid sub_type")
        self.request.requires_single_organization = requested == SubType.organization
        return redirect_uri

    def validate_interactions(self) -> None:
        super().validate_interactions()
        if (
            self.client.first_party
            and not self.request.requires_single_organization
            and "consent" in self.interactions
        ):
            self.interactions.remove("consent")

    def generate_authorization_code(self) -> str:
        return generate_token(prefix=AUTHORIZATION_CODE_PREFIX)

    def save_authorization_code(
        self, code: str, request: OAuth2Request[OAuth2Client, SubTypeValue]
    ) -> OAuth2AuthorizationCode:
        assert isinstance(request, StarletteOAuth2Request)
        payload = request.payload

        nonce = payload.data.get("nonce")
        code_challenge = payload.data.get("code_challenge")
        code_challenge_method = payload.data.get("code_challenge_method")

        assert self.organization_ids is not None
        assert request.scope
        _, user = request.user
        authorization_code = OAuth2AuthorizationCode(
            code=get_token_hash(code),
            client_id=payload.client_id,
            sub_type=SubType.user,
            auth_time=request.auth_time,
            amr=" ".join(request.amr) if request.amr else None,
            acr=request.acr,
            scope=request.scope,
            redirect_uri=payload.redirect_uri,
            nonce=nonce,
            code_challenge=code_challenge,
            code_challenge_method=code_challenge_method,
        )
        authorization_code.sub = user
        authorization_code.organization_scopes = [
            OAuth2AuthorizationCodeOrganization(organization_id=organization_id)
            for organization_id in self.organization_ids
        ]
        if self.consent_grant is None:
            oauth2_grant_service.create_or_update_grant(
                self.server.session,
                sub_type=SubType.user,
                sub_id=user.id,
                client_id=self.client.client_id,
                scope=self.client.scope if self.client.first_party else request.scope,
                organization_ids=self.organization_ids,
            )

        self.server.session.add(authorization_code)
        self.server.session.flush()
        return authorization_code

    def query_authorization_code(
        self, code: str, client: OAuth2Client
    ) -> OAuth2AuthorizationCode | None:
        statement = (
            select(OAuth2AuthorizationCode)
            .where(
                OAuth2AuthorizationCode.code.in_(
                    get_token_hash_candidates(code).values()
                ),
                OAuth2AuthorizationCode.client_id == client.client_id,
                OAuth2AuthorizationCode.deleted_at.is_(None),
            )
            .with_for_update(of=OAuth2AuthorizationCode)
        )
        result = self.server.session.execute(statement)
        authorization_code = result.unique().scalar_one_or_none()
        if authorization_code is not None and not authorization_code.is_expired():
            return authorization_code
        return None

    def delete_authorization_code(
        self, authorization_code: OAuth2AuthorizationCode
    ) -> None:
        self.server.session.delete(authorization_code)
        self.server.session.flush()

    def authenticate_user(
        self, authorization_code: OAuth2AuthorizationCode
    ) -> SubTypeValue | None:
        self.request.organization_ids = [
            scope.organization_id for scope in authorization_code.organization_scopes
        ]
        return authorization_code.get_sub_type_value()


class CodeChallenge(_CodeChallenge):
    pass


class IDTokenSigning(_OpenIDToken[OAuth2Client, SubTypeValue, OAuth2AuthorizationCode]):
    """The claims are a copy of authlib's; only the signing changes (ADR-0010)."""

    def get_client_claims(self, client: OAuth2Client) -> dict[str, typing.Any]:
        return {"iss": ISSUER, "exp": int(time.time()) + ID_TOKEN_EXPIRES_IN}

    def encode_id_token(
        self, token: dict[str, typing.Any], request: OAuth2Request
    ) -> str:
        algorithm = request.client.id_token_signed_response_alg
        signer = get_signers_by_algorithm().get(algorithm)
        if signer is None:
            raise RuntimeError(f"No ID token signer configured for {algorithm}")
        claims = self.get_compatible_claims(request)
        if request.authorization_code:
            claims.pop("auth_time", None)
            claims.update(
                self.get_authorization_code_claims(request.authorization_code)
            )
        if access_token := token.get("access_token"):
            at_hash = create_half_hash(access_token, signer.algorithm)
            if at_hash is not None:
                claims["at_hash"] = at_hash.decode("utf-8")
        claims = {
            **self.generate_user_info(request.user, token["scope"], None),
            **claims,
        }
        return sign_jws(claims, signer)


class OpenIDCode(
    IDTokenSigning, _OpenIDCode[OAuth2Client, SubTypeValue, OAuth2AuthorizationCode]
):
    def __init__(self, session: Session, require_nonce: bool = False):
        super().__init__(require_nonce)
        self._session = session

    def exists_nonce(self, nonce: str, request: OAuth2Request) -> bool:
        return _exists_nonce(self._session, nonce, request)

    def generate_user_info(
        self, user: SubTypeValue, scope: str, claims: dict[str, typing.Any] | None
    ) -> UserInfo:
        return generate_user_info(user, scope)


class ValidateOrganizationScope:
    def __init__(self, session: Session) -> None:
        self._session = session

    def __call__(self, grant: AuthorizationCodeGrant) -> None:
        grant.register_hook(self._validate, before=grant.save_authorization_code)

    def _validate(
        self, grant: AuthorizationCodeGrant, code: str, request: StarletteOAuth2Request
    ) -> None:
        auth_subject = request.auth_subject
        assert auth_subject is not None
        payload = request.payload
        assert isinstance(payload, StarletteOAuth2Payload)

        accessible_organization_ids = set(
            self._session.execute(select_accessible_org_ids(auth_subject))
            .scalars()
            .all()
        )

        if grant.consent_grant is not None:
            selected = {
                scope.organization_id
                for scope in grant.consent_grant.organization_scopes
            }
        else:
            try:
                selected = {
                    uuid.UUID(value)
                    for value in payload.form_datalist.get("organizations", [])
                }
            except ValueError as e:
                raise InvalidRequestError("Invalid 'organizations' UUID") from e

        for organization_id in selected:
            if organization_id not in accessible_organization_ids:
                raise InvalidRequestError(
                    f"Organization {organization_id} is not accessible"
                )

        if selected:
            result = list(selected)
        elif auth_subject.organization_ids is not None:
            # No explicit selection over a scoped session: inherit its down-scope
            # so the token is never broader than the session. An empty set can't
            # be expressed as a down-scope (no rows == unrestricted), so refuse.
            if not accessible_organization_ids:
                raise InvalidRequestError("The session has no accessible organizations")
            result = list(accessible_organization_ids)
        else:
            result = []

        # sub_type=organization must yield exactly one org. The radio UI enforces
        # this client-side; defend it server-side too rather than silently
        # widening (empty) or picking arbitrarily (>1).
        if grant.request.requires_single_organization:
            if not result:
                raise InvalidRequestError(
                    "sub_type=organization requires selecting an organization"
                )
            if len(result) > 1:
                log.warning(
                    "oauth2.organization_sub_type_multiple_orgs",
                    client_id=payload.client_id,
                    user_id=str(auth_subject.subject.id),
                    organization_ids=[str(value) for value in result],
                )
                result = [min(result, key=str)]

        grant.organization_ids = result
