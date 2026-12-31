import json
import time
import typing
import uuid

import structlog
from authlib.oauth2 import AuthorizationServer as _AuthorizationServer
from authlib.oauth2 import OAuth2Error
from authlib.oauth2.claims import BaseClaims, ClaimsOption
from authlib.oauth2.rfc6749 import JsonRequest, OAuth2Request, OAuth2Response
from authlib.oauth2.rfc6749.util import extract_basic_authorization
from authlib.oauth2.rfc6750 import BearerTokenGenerator, InvalidTokenError
from authlib.oauth2.rfc7009 import RevocationEndpoint as _RevocationEndpoint
from authlib.oauth2.rfc7591 import ClientMetadataClaims
from authlib.oauth2.rfc7591 import (
    ClientRegistrationEndpoint as _ClientRegistrationEndpoint,
)
from authlib.oauth2.rfc7592 import (
    ClientConfigurationEndpoint as _ClientConfigurationEndpoint,
)
from authlib.oauth2.rfc7662 import IntrospectionEndpoint as _IntrospectionEndpoint
from authlib.oauth2.rfc9207 import IssuerParameter as _IssuerParameter
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session
from starlette.requests import Request
from starlette.responses import Response

from polar.auth.scope import ENABLED_SCOPES
from polar.kit.crypto import (
    generate_token,
    get_token_hash,
    get_token_hash_candidates,
)
from polar.logging import Logger
from polar.models import OAuth2Client, OAuth2Token, User
from polar.models.oauth2_token_organization import OAuth2TokenOrganization
from polar.oauth2.sub_type import SubTypeValue

from .constants import (
    ACCESS_TOKEN_PREFIX,
    CLIENT_ID_PREFIX,
    CLIENT_REGISTRATION_TOKEN_PREFIX,
    CLIENT_SECRET_PREFIX,
    ISSUER,
    REFRESH_TOKEN_PREFIX,
)
from .grants import CodeChallenge, register_grants
from .metadata import get_server_metadata
from .requests import (
    ClientConfigurationCredential,
    StarletteJsonRequest,
    StarletteOAuth2Request,
)

logger: Logger = structlog.get_logger(__name__)


class IssuerParameter(_IssuerParameter):
    def get_issuer(self) -> str:
        return ISSUER


def _get_server_metadata(
    server: _AuthorizationServer[OAuth2Client, typing.Any],
) -> dict[str, typing.Any]:
    def _dummy_url_for(name: str) -> str:
        return name

    assert isinstance(server, AuthorizationServer)
    return get_server_metadata(server, _dummy_url_for).model_dump(exclude_unset=True)


class IDTokenClientMetadataClaims(BaseClaims):
    REGISTERED_CLAIMS = ["id_token_signed_response_alg"]

    @classmethod
    def get_claims_options(
        cls, metadata: dict[str, typing.Any]
    ) -> dict[str, ClaimsOption]:
        return {
            "id_token_signed_response_alg": {
                "values": metadata["id_token_signing_alg_values_supported"]
            }
        }


class ClientRegistrationEndpoint(_ClientRegistrationEndpoint[OAuth2Client]):
    def generate_client_registration_info(
        self, client: OAuth2Client, request: JsonRequest
    ) -> dict[str, str]:
        assert isinstance(request, StarletteJsonRequest)
        registration_access_token = client.get_registration_access_token_sync()
        assert registration_access_token is not None
        return {
            "registration_client_uri": str(
                request.url_for("oauth2:get_client", client_id=client.client_id)
            ),
            "registration_access_token": registration_access_token,
        }

    def generate_client_id(self, request: JsonRequest) -> str:
        return generate_token(prefix=CLIENT_ID_PREFIX)

    def generate_client_secret(
        self, request: JsonRequest, client_metadata: dict[str, typing.Any] | None = None
    ) -> str | None:
        if client_metadata is not None and not self.needs_client_secret(
            client_metadata
        ):
            return None
        return generate_token(prefix=CLIENT_SECRET_PREFIX)

    def get_server_metadata(self) -> dict[str, typing.Any]:
        return _get_server_metadata(self.server)

    def authenticate_token(self, request: JsonRequest) -> User | str:
        assert isinstance(request, StarletteJsonRequest)
        return request.user if request.user is not None else "dynamic_client"

    def save_client(
        self,
        client_info: dict[str, typing.Any],
        client_metadata: dict[str, typing.Any],
        request: JsonRequest,
    ) -> OAuth2Client:
        assert isinstance(request, StarletteJsonRequest)
        assert isinstance(self.server, AuthorizationServer)
        client_secret = client_info.pop("client_secret", None)
        oauth2_client = OAuth2Client(**client_info)
        oauth2_client.set_client_metadata(client_metadata)

        if request.user is not None:
            oauth2_client.user_id = request.user.id

        # Sync: must run while we hold the plaintext, and authlib can't await.
        if client_secret is not None:
            oauth2_client.set_client_secret_sync(client_secret)
        oauth2_client.set_registration_access_token_sync(
            generate_token(prefix=CLIENT_REGISTRATION_TOKEN_PREFIX)
        )

        self.server.session.add(oauth2_client)
        self.server.session.flush()
        return oauth2_client


class ClientConfigurationEndpoint(_ClientConfigurationEndpoint[OAuth2Client]):
    def generate_client_registration_info(
        self, client: OAuth2Client, request: JsonRequest
    ) -> dict[str, str]:
        assert isinstance(request, StarletteJsonRequest)
        registration_access_token = client.get_registration_access_token_sync()
        assert registration_access_token is not None
        return {
            "registration_client_uri": str(
                request.url_for("oauth2:get_client", client_id=client.client_id)
            ),
            "registration_access_token": registration_access_token,
        }

    def introspect_client(self, client: OAuth2Client) -> dict[str, typing.Any]:
        return {
            **super().introspect_client(client),
            "id_token_signed_response_alg": client.id_token_signed_response_alg,
        }

    def create_configuration_response(self, request: JsonRequest) -> OAuth2Response:
        assert isinstance(request, StarletteJsonRequest)
        if request.user is None:
            return super().create_configuration_response(request)

        # RFC 7592 requires a bearer header. Dashboard sessions authenticate by ownership.
        client = self.authenticate_client(request)
        if client is None or client.user_id != request.user.id:
            raise InvalidTokenError()
        request.client = client
        if request.method == "GET":
            return self.create_read_client_response(client, request)
        if request.method == "DELETE":
            return self.create_delete_client_response(client, request)
        if request.method == "PUT":
            return self.create_update_client_response(client, request)
        return OAuth2Response(405, "", [("Allow", "GET, PUT, DELETE")])

    def authenticate_token(
        self, request: JsonRequest
    ) -> ClientConfigurationCredential | None:
        authorization = request.headers.get("Authorization")
        if authorization is None:
            return None

        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and token != "":
            return ClientConfigurationCredential(token)

        return None

    def authenticate_client(self, request: JsonRequest) -> OAuth2Client | None:
        assert isinstance(request, StarletteJsonRequest)
        return self.server.query_client(request.path_params["client_id"])

    def revoke_access_token(self, token: typing.Any, request: JsonRequest) -> None:
        return None

    def check_permission(self, client: OAuth2Client, request: JsonRequest) -> bool:
        return True

    def delete_client(self, client: OAuth2Client, request: JsonRequest) -> None:
        assert isinstance(self.server, AuthorizationServer)
        client.set_deleted_at()
        now = int(time.time())
        self.server.session.execute(
            update(OAuth2Token)
            .where(
                OAuth2Token.client_id == client.client_id,
                or_(
                    OAuth2Token.access_token_revoked_at == 0,
                    OAuth2Token.refresh_token_revoked_at == 0,
                ),
            )
            .values(access_token_revoked_at=now, refresh_token_revoked_at=now)
        )
        self.server.session.flush()

    def update_client(
        self,
        client: OAuth2Client,
        client_metadata: dict[str, typing.Any],
        request: JsonRequest,
    ) -> OAuth2Client:
        assert isinstance(self.server, AuthorizationServer)
        client.set_client_metadata({**client.client_metadata, **client_metadata})
        self.server.session.add(client)
        self.server.session.flush()
        return client

    def get_server_metadata(self) -> dict[str, typing.Any]:
        return _get_server_metadata(self.server)


class _QueryTokenMixin:
    server: _AuthorizationServer[OAuth2Client, SubTypeValue]

    def query_token(
        self, token_string: str, token_type_hint: str
    ) -> OAuth2Token | None:
        assert isinstance(self.server, AuthorizationServer)
        column = (
            OAuth2Token.refresh_token
            if token_type_hint == "refresh_token"
            else OAuth2Token.access_token
        )
        statement = select(OAuth2Token).where(
            column.in_(get_token_hash_candidates(token_string).values())
        )
        return self.server.session.execute(statement).unique().scalar_one_or_none()


class RevocationEndpoint(
    _QueryTokenMixin, _RevocationEndpoint[OAuth2Client, SubTypeValue, OAuth2Token]
):
    CLIENT_AUTH_METHODS = ["client_secret_basic", "client_secret_post", "none"]

    def authenticate_endpoint_client(
        self, request: OAuth2Request[OAuth2Client, SubTypeValue]
    ) -> OAuth2Client:
        client = self._authenticate_agent_client(request)
        if client is None:
            return super().authenticate_endpoint_client(request)
        request.client = client
        return client

    def _authenticate_agent_client(
        self, request: OAuth2Request[OAuth2Client, SubTypeValue]
    ) -> OAuth2Client | None:
        """Agent clients have no secret, and agents don't know their client ID:
        holding one of their tokens is enough to revoke it."""
        basic_client_id, _ = extract_basic_authorization(request.headers)
        if basic_client_id is not None or request.form.get("client_secret"):
            return None

        token_string = request.form.get("token")
        if not token_string:
            return None
        token = self.search_token(request)
        if token is None:
            return None

        client_id = request.payload.client_id
        if client_id is not None and client_id != token.client_id:
            return None

        client = self.server.query_client(token.client_id)
        if client is None or client.agent_id is None:
            return None
        return client

    def revoke_token(
        self, token: OAuth2Token, request: OAuth2Request[OAuth2Client, SubTypeValue]
    ) -> None:
        now = int(time.time())
        token.access_token_revoked_at = now
        token.refresh_token_revoked_at = now
        assert isinstance(self.server, AuthorizationServer)
        self.server.session.add(token)
        self.server.session.flush()


class IntrospectionEndpoint(
    _QueryTokenMixin, _IntrospectionEndpoint[OAuth2Client, SubTypeValue, OAuth2Token]
):
    CLIENT_AUTH_METHODS = ["client_secret_basic", "client_secret_post"]

    def check_permission(
        self,
        token: OAuth2Token,
        client: OAuth2Client,
        request: OAuth2Request[OAuth2Client, SubTypeValue],
    ) -> bool:
        return token.check_client(client)

    def introspect_token(self, token: OAuth2Token) -> dict[str, typing.Any]:
        return token.get_introspection_data(ISSUER)


class AuthorizationServer(_AuthorizationServer[OAuth2Client, SubTypeValue, Response]):
    def __init__(
        self,
        session: Session,
        *,
        error_uris: list[tuple[str, str]] | None = None,
    ) -> None:
        super().__init__(
            # Allow also reserved scopes for first-party clients
            scopes_supported=[s.value for s in ENABLED_SCOPES],
        )
        self.session = session
        self._error_uris = dict(error_uris) if error_uris is not None else None

        self.register_token_generator("default", self.create_bearer_token_generator())
        self.register_extension(IssuerParameter())

    @classmethod
    def build(
        cls,
        session: Session,
        *,
        error_uris: list[tuple[str, str]] | None = None,
    ) -> typing.Self:
        authorization_server = cls(session, error_uris=error_uris)
        authorization_server.register_endpoint(RevocationEndpoint)
        authorization_server.register_endpoint(IntrospectionEndpoint)
        client_metadata_claims = [ClientMetadataClaims, IDTokenClientMetadataClaims]
        authorization_server.register_endpoint(
            ClientRegistrationEndpoint(claims_classes=client_metadata_claims)
        )
        authorization_server.register_endpoint(
            ClientConfigurationEndpoint(claims_classes=client_metadata_claims)
        )
        register_grants(authorization_server)
        return authorization_server

    def query_client(self, client_id: str) -> OAuth2Client | None:
        statement = select(OAuth2Client).where(
            ~OAuth2Client.is_deleted, OAuth2Client.client_id == client_id
        )
        result = self.session.execute(statement)
        return result.unique().scalar_one_or_none()

    def save_token(
        self,
        token: dict[str, typing.Any],
        request: OAuth2Request[OAuth2Client, SubTypeValue],
    ) -> None:
        access_token = token.get("access_token", None)
        access_token_hash = (
            get_token_hash(access_token) if access_token is not None else None
        )

        refresh_token = token.get("refresh_token", None)
        refresh_token_hash = (
            get_token_hash(refresh_token) if refresh_token is not None else None
        )

        token_data = {
            **token,
            "access_token": access_token_hash,
            "refresh_token": refresh_token_hash,
        }
        sub_type, sub = request.user
        client = request.client
        oauth2_token = OAuth2Token(
            **token_data, client_id=client.client_id, sub_type=sub_type
        )
        if isinstance(parent := request.refresh_token, OAuth2Token):
            parent.refresh_token_family_id = parent.refresh_token_family_id or parent.id
            oauth2_token.refresh_token_family_id = parent.refresh_token_family_id
        oauth2_token.sub = sub

        organization_ids: list[uuid.UUID] = (
            getattr(request, "organization_ids", None) or []
        )
        oauth2_token.organization_scopes = [
            OAuth2TokenOrganization(organization_id=organization_id)
            for organization_id in organization_ids
        ]

        self.session.add(oauth2_token)
        self.session.flush()

    def get_error_uri(self, request: Request, error: OAuth2Error) -> str | None:
        if self._error_uris is None or error.error is None:
            return None
        return self._error_uris.get(error.error)

    def create_oauth2_request(self, request: Request) -> StarletteOAuth2Request:
        return StarletteOAuth2Request(request)

    def create_json_request(self, request: Request) -> StarletteJsonRequest:
        return StarletteJsonRequest(request)

    def send_signal(
        self, name: str, *args: tuple[typing.Any], **kwargs: dict[str, typing.Any]
    ) -> None:
        logger.debug(f"Authlib signal: {name}", *args, **kwargs)

    def handle_response(
        self,
        status: int | None,
        body: dict[str, typing.Any] | str | None,
        headers: list[tuple[str, str]],
    ) -> Response:
        assert status is not None
        if isinstance(body, dict):
            body = json.dumps(body)
        return Response(body, status, dict(headers))

    def create_bearer_token_generator(self) -> BearerTokenGenerator:
        def _access_token_generator(
            client: OAuth2Client,
            grant_type: str,
            user: SubTypeValue,
            scope: str | None,
            expires_in: int,
            request: OAuth2Request | None,
        ) -> str:
            sub_type, _ = user
            return generate_token(prefix=ACCESS_TOKEN_PREFIX[sub_type])

        def _refresh_token_generator(
            client: OAuth2Client,
            grant_type: str,
            user: SubTypeValue,
            scope: str | None,
            request: OAuth2Request | None,
        ) -> str:
            sub_type, _ = user
            return generate_token(prefix=REFRESH_TOKEN_PREFIX[sub_type])

        return BearerTokenGenerator(_access_token_generator, _refresh_token_generator)

    @property
    def response_types_supported(self) -> list[str]:
        response_types: list[str] = []
        for grant, _ in self._authorization_grants:
            try:
                response_types.extend(getattr(grant, "RESPONSE_TYPES"))
            except AttributeError:
                pass
        return response_types

    @property
    def response_modes_supported(self) -> list[str]:
        return ["query"]

    @property
    def grant_types_supported(self) -> list[str]:
        grant_types: set[str] = set()
        for grant, _ in [*self._authorization_grants, *self._token_grants]:
            try:
                grant_types.add(getattr(grant, "GRANT_TYPE"))
            except AttributeError:
                pass
        return list(grant_types)

    @property
    def token_endpoint_auth_methods_supported(self) -> list[str]:
        return ["client_secret_basic", "client_secret_post", "none"]

    @property
    def revocation_endpoint_auth_methods_supported(self) -> list[str]:
        auth_methods: set[str] = set()
        for endpoint in self._endpoints.get(RevocationEndpoint.ENDPOINT_NAME, []):
            auth_methods = auth_methods.union(
                getattr(endpoint, "CLIENT_AUTH_METHODS", [])
            )
        return list(auth_methods)

    @property
    def introspection_endpoint_auth_methods_supported(self) -> list[str]:
        auth_methods: set[str] = set()
        for endpoint in self._endpoints.get(IntrospectionEndpoint.ENDPOINT_NAME, []):
            auth_methods = auth_methods.union(
                getattr(endpoint, "CLIENT_AUTH_METHODS", [])
            )
        return list(auth_methods)

    @property
    def code_challenge_methods_supported(self) -> list[str]:
        code_challenge_methods: set[str] = set()
        for _, extensions in self._authorization_grants:
            for extension in extensions or ():
                if isinstance(extension, CodeChallenge):
                    code_challenge_methods = code_challenge_methods.union(
                        extension.SUPPORTED_CODE_CHALLENGE_METHOD
                    )
        return list(code_challenge_methods)
