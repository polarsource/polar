import typing
import uuid

from authlib.oauth2.rfc6749 import JsonResponse
from authlib.oauth2.rfc6749.errors import (
    InvalidGrantError,
    InvalidRequestError,
    InvalidScopeError,
    UnauthorizedClientError,
)
from authlib.oauth2.rfc6749.grants import BaseGrant, TokenEndpointMixin
from sqlalchemy import select

from polar.auth.models import AuthSubject
from polar.authz.repository import select_accessible_org_ids
from polar.kit.crypto import get_current_secret_id, get_token_hash_candidates
from polar.kit.utils import utc_now
from polar.models import OAuth2Client, User, UserSession

from ..requests import StarletteOAuth2Request
from ..sub_type import SubType, SubTypeValue

if typing.TYPE_CHECKING:
    from ..authorization_server import AuthorizationServer


class WebGrant(
    BaseGrant[OAuth2Client, SubTypeValue],
    TokenEndpointMixin[OAuth2Client, SubTypeValue],
):
    server: "AuthorizationServer"
    request: StarletteOAuth2Request
    GRANT_TYPE = "web"
    TOKEN_ENDPOINT_AUTH_METHODS = ["client_secret_basic", "client_secret_post"]

    def validate_token_request(self) -> None:
        client = self._validate_request_client()
        self.request.client = client
        sub_type_value = self._validate_request_token(client)
        self.request.user = sub_type_value

    def create_token_response(self) -> JsonResponse:
        client = self.request.client
        sub_type_value = self.request.user
        scope = self.resolve_scope(self.request.payload.scope or client.scope)
        if not scope:
            raise InvalidScopeError()

        token = self.generate_token(
            user=sub_type_value, scope=scope, include_refresh_token=False
        )
        self.save_token(token)

        return JsonResponse(token)

    def _validate_request_client(self) -> OAuth2Client:
        client = self.authenticate_token_endpoint_client()

        if not client.check_grant_type(self.GRANT_TYPE):
            raise UnauthorizedClientError(
                f"The client is not authorized to use 'grant_type={self.GRANT_TYPE}'"
            )

        return client

    def _validate_request_token(self, client: OAuth2Client) -> SubTypeValue:
        payload = self.request.payload
        if payload is None:
            raise InvalidRequestError("Missing request payload.")

        data = payload.data
        token = data.get("session_token")
        if token is None:
            raise InvalidRequestError("Missing 'session_token' in request.")

        sub_type: str | None = data.get("sub_type")
        try:
            sub_type = SubType(sub_type) if sub_type else SubType.user
        except ValueError as e:
            raise InvalidRequestError("Invalid sub_type") from e
        if sub_type in (SubType.agent, SubType.platform):
            raise InvalidRequestError("Invalid sub_type")

        sub: str | None = data.get("sub")
        if sub_type == SubType.organization and sub is None:
            raise InvalidRequestError("Missing 'sub' for organization sub_type")
        elif sub_type == SubType.user and sub is not None:
            raise InvalidRequestError("Can't specify 'sub' for user sub_type")

        scope = data.get("scope", "")
        if scope:
            self.server.validate_requested_scope(scope)

        candidates = get_token_hash_candidates(token)
        statement = select(UserSession).where(
            UserSession.token.in_(candidates.values()),
            UserSession.expires_at > utc_now(),
        )
        result = self.server.session.execute(statement)
        user_session: UserSession | None = result.unique().scalar_one_or_none()
        if user_session is None:
            raise InvalidGrantError()

        current = candidates[get_current_secret_id()]
        if user_session.token != current:
            user_session.token = current

        user = user_session.user
        session_organization_ids = [
            scope.organization_id for scope in user_session.organization_scopes
        ]
        # ``AuthSubject`` uses ``None`` for an unrestricted session (an empty set
        # would mean "scoped to nothing"); an empty list stays unrestricted below.
        auth_subject: AuthSubject[User] = AuthSubject(
            user, set(), user_session, frozenset(session_organization_ids) or None
        )

        if sub_type == SubType.organization:
            assert sub is not None
            try:
                sub_uuid = uuid.UUID(sub)
            except ValueError as e:
                raise InvalidRequestError("Invalid 'sub' UUID") from e
            # The OAuth server only issues user tokens now; sub_type=organization
            # mints a user token down-scoped to the single requested org. It must
            # be one the session can access (membership, its down-scope, and SSO
            # enforcement), so the token can never be broader than its session.
            accessible_organization_ids = set(
                self.server.session.execute(select_accessible_org_ids(auth_subject))
                .scalars()
                .all()
            )
            if sub_uuid not in accessible_organization_ids:
                raise InvalidGrantError()
            self.request.organization_ids = [sub_uuid]
        else:
            # Inherit the session's down-scope so the token can't be broader
            # than the session it's exchanged from (empty == unrestricted).
            self.request.organization_ids = session_organization_ids

        return SubType.user, user
