import time
import typing
import uuid

import structlog
from authlib.oauth2.rfc6749.errors import (
    AccessDeniedError,
    InvalidRequestError,
    InvalidScopeError,
    OAuth2Error,
)
from authlib.oauth2.rfc6749.grants import (
    AuthorizationCodeGrant as _AuthorizationCodeGrant,
)
from authlib.oauth2.rfc6749.hooks import hooked
from authlib.oauth2.rfc6749.requests import OAuth2Request
from authlib.oauth2.rfc7636 import CodeChallenge as _CodeChallenge
from authlib.oidc.core.errors import ConsentRequiredError, LoginRequiredError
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
    Organization,
    User,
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


def _exists_nonce(
    session: Session, nonce: str, request: StarletteOAuth2Request
) -> bool:
    statement = select(OAuth2AuthorizationCode).where(
        OAuth2AuthorizationCode.client_id == request.client_id,
        OAuth2AuthorizationCode.nonce == nonce,
    )
    result = session.execute(statement)
    return result.unique().scalar_one_or_none() is not None


class SubTypeGrantMixin:
    sub_type: SubType | None = None
    sub: User | Organization | None = None
    # The OAuth server only issues user tokens now. ``sub_type=organization``
    # is kept as a hint that forces the token to a single org down-scope.
    requires_single_organization: bool = False


class OrganizationScopeGrantMixin:
    consent_grant: OAuth2Grant | None = None
    organization_ids: list[uuid.UUID] | None = None


class AuthorizationCodeGrant(
    SubTypeGrantMixin, OrganizationScopeGrantMixin, _AuthorizationCodeGrant
):
    server: "AuthorizationServer"
    TOKEN_ENDPOINT_AUTH_METHODS = ["client_secret_basic", "client_secret_post", "none"]

    def __init__(self, request: OAuth2Request, server: "AuthorizationServer") -> None:
        super().__init__(request, server)
        self._hooks["before_create_authorization_response"] = set()
        self._hooks["before_validate_authorization_request_payload"] = {
            self.before_validate_authorization_request_payload
        }
        self._hooks["after_validate_authorization_request_payload"] = {
            self.after_validate_authorization_request_payload
        }

    @staticmethod
    def validate_authorization_redirect_uri(
        request: OAuth2Request, client: OAuth2Client
    ) -> str:
        """
        Authlib echoes the unsupported URI in the error description, which raises
        a `ValueError` if it contains characters forbidden by RFC 6749.
        """
        redirect_uri = request.payload.redirect_uri
        if redirect_uri and not client.check_redirect_uri(redirect_uri):
            raise InvalidRequestError("Redirect URI is not supported by client.")
        return _AuthorizationCodeGrant.validate_authorization_redirect_uri(
            request, client
        )

    def before_validate_authorization_request_payload(
        self, grant: "typing.Self", redirect_uri: str
    ) -> None:
        """
        If no scope is provided in the authorization request,
        default to the client's scope.
        """
        payload = self.request.payload
        scope: str | None = payload.data.get("scope")
        if scope is None:
            self.request.payload.data["scope"] = self.request.client.scope

    def after_validate_authorization_request_payload(
        self, grant: "typing.Self", result: None
    ) -> None:
        """
        Reject requests whose scope resolves to nothing once filtered
        by the client's allowed scope: authlib only rejects `None`.
        """
        if not self.request.scope:
            raise InvalidScopeError()

    def create_authorization_response(
        self, redirect_uri: str, grant_user: User | None
    ) -> tuple[int, str | dict[str, typing.Any], list[tuple[str, str]]]:
        payload = self.request.payload
        assert payload is not None

        if not grant_user:
            raise AccessDeniedError(state=payload.state, redirect_uri=redirect_uri)

        self.request.user = grant_user  # pyright: ignore

        self.execute_hook(
            "before_create_authorization_response", redirect_uri, grant_user
        )
        return super().create_authorization_response(redirect_uri, grant_user)  # pyright: ignore

    def generate_authorization_code(self) -> str:
        return generate_token(prefix=AUTHORIZATION_CODE_PREFIX)

    @hooked
    def save_authorization_code(
        self, code: str, request: StarletteOAuth2Request
    ) -> OAuth2AuthorizationCode:
        payload = request.payload
        assert isinstance(payload, StarletteOAuth2Payload)

        nonce = payload.data.get("nonce")
        code_challenge = payload.data.get("code_challenge")
        code_challenge_method = payload.data.get("code_challenge_method")

        assert self.sub_type is not None
        assert self.sub is not None

        authorization_code = OAuth2AuthorizationCode(
            code=get_token_hash(code),
            client_id=payload.client_id,
            sub_type=self.sub_type,
            scope=request.scope,
            redirect_uri=payload.redirect_uri,
            nonce=nonce,
            code_challenge=code_challenge,
            code_challenge_method=code_challenge_method,
        )
        authorization_code.sub = self.sub

        if self.sub_type == SubType.user:
            assert self.organization_ids is not None
            authorization_code.organization_scopes = [
                OAuth2AuthorizationCodeOrganization(organization_id=organization_id)
                for organization_id in self.organization_ids
            ]

        self.server.session.add(authorization_code)
        self.server.session.flush()
        return authorization_code

    def query_authorization_code(
        self, code: str, client: OAuth2Client
    ) -> OAuth2AuthorizationCode | None:
        statement = select(OAuth2AuthorizationCode).where(
            OAuth2AuthorizationCode.code.in_(get_token_hash_candidates(code).values()),
            OAuth2AuthorizationCode.client_id == client.client_id,
            OAuth2AuthorizationCode.deleted_at.is_(None),
        )
        result = self.server.session.execute(statement)
        authorization_code = result.unique().scalar_one_or_none()
        if authorization_code is not None and not typing.cast(
            bool, authorization_code.is_expired()
        ):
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


class IDTokenSigning(_OpenIDToken):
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
            claims.update(
                self.get_authorization_code_claims(request.authorization_code)
            )
        if access_token := token.get("access_token"):
            at_hash = create_half_hash(access_token, signer.algorithm)
            if at_hash is not None:
                claims["at_hash"] = at_hash.decode("utf-8")
        claims.update(self.generate_user_info(request.user, token["scope"]))
        return sign_jws(claims, signer)


class OpenIDCode(IDTokenSigning, _OpenIDCode):
    def __init__(self, session: Session, require_nonce: bool = False):
        super().__init__(require_nonce)
        self._session = session

    def exists_nonce(self, nonce: str, request: StarletteOAuth2Request) -> bool:
        return _exists_nonce(self._session, nonce, request)

    def generate_user_info(self, user: SubTypeValue, scope: str) -> UserInfo:
        return generate_user_info(user, scope)


class InvalidSubError(OAuth2Error):
    error = "invalid_sub"


class ValidateSubAndPrompt:
    def __init__(self, session: Session) -> None:
        self._session = session

    def __call__(self, grant: AuthorizationCodeGrant) -> None:
        grant.register_hook("after_validate_consent_request", self._validate)
        grant.register_hook(
            "before_create_authorization_response", self._validate_resolved_sub
        )

    def _validate(
        self,
        grant: AuthorizationCodeGrant,
        redirect_uri: str,
        redirect_fragment: bool = False,
    ) -> None:
        self._validate_sub(grant, redirect_uri, redirect_fragment)
        self._validate_scope_consent(grant, redirect_uri, redirect_fragment)

    def _validate_sub(
        self,
        grant: AuthorizationCodeGrant,
        redirect_uri: str,
        redirect_fragment: bool = False,
    ) -> None:
        payload = grant.request.payload
        assert payload is not None

        sub_type: str | None = payload.data.get("sub_type")
        if sub_type:
            try:
                requested_sub_type = SubType(sub_type)
            except ValueError as e:
                raise InvalidRequestError("Invalid sub_type") from e
            if requested_sub_type in (SubType.agent, SubType.platform):
                raise InvalidRequestError("Invalid sub_type")
        else:
            client: OAuth2Client = typing.cast(OAuth2Client, grant.client)
            requested_sub_type = client.default_sub_type

        # The OAuth server only issues user tokens now; sub_type=organization
        # just forces a single-org down-scope (resolved from `organizations` at
        # consent). The legacy `sub` param is ignored.
        grant.requires_single_organization = requested_sub_type == SubType.organization
        grant.sub_type = SubType.user
        grant.sub = grant.request.user

    def _validate_scope_consent(
        self,
        grant: AuthorizationCodeGrant,
        redirect_uri: str,
        redirect_fragment: bool = False,
    ) -> None:
        # First party clients always skip consent
        client = grant.client
        assert client is not None
        first_party: bool = client.first_party
        if first_party and grant.sub_type is not None and grant.sub is not None:
            grant.prompt = "none"
            # Implicitly save the grant to all the scopes
            oauth2_grant_service.create_or_update_grant(
                self._session,
                sub_type=grant.sub_type,
                sub_id=grant.sub.id,
                client_id=grant.client.client_id,
                scope=client.scope,
                organization_ids=[],
            )
            return

        payload = grant.request.payload
        assert payload is not None

        prompt = payload.data.get("prompt")

        # Check if the sub has granted the requested scope or a subset of it
        has_granted_scope = False
        if grant.sub is not None:
            assert grant.client is not None
            assert grant.sub_type is not None
            has_granted_scope = oauth2_grant_service.has_granted_scope(
                self._session,
                sub_type=grant.sub_type,
                sub_id=grant.sub.id,
                client_id=grant.client.client_id,
                scope=grant.request.scope,
                requires_single_organization=grant.requires_single_organization,
            )

        # If the prompt is "none", the sub must be authenticated and have granted the requested scope
        if prompt == "none":
            if grant.sub is None:
                raise LoginRequiredError(
                    redirect_uri=redirect_uri, redirect_fragment=redirect_fragment
                )
            if not has_granted_scope:
                raise ConsentRequiredError(
                    redirect_uri=redirect_uri, redirect_fragment=redirect_fragment
                )

        if prompt in (None, "none") and has_granted_scope:
            grant.prompt = "none"

    def _validate_resolved_sub(
        self,
        grant: AuthorizationCodeGrant,
        redirect_uri: str,
        redirect_fragment: bool = False,
    ) -> None:
        self._validate_sub(grant, redirect_uri, redirect_fragment)
        if grant.sub is None:
            raise InvalidSubError()


class ValidateOrganizationScope:
    def __init__(self, session: Session) -> None:
        self._session = session

    def __call__(self, grant: AuthorizationCodeGrant) -> None:
        grant.register_hook("before_save_authorization_code", self._validate)

    def _validate(
        self, grant: AuthorizationCodeGrant, code: str, request: StarletteOAuth2Request
    ) -> None:
        if grant.sub_type != SubType.user:
            return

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
        if grant.requires_single_organization:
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
