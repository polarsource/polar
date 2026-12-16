import ipaddress
from typing import Annotated, Any, Literal

from fastapi.openapi.constants import REF_TEMPLATE
from pydantic import (
    UUID4,
    AfterValidator,
    AnyUrl,
    BeforeValidator,
    Discriminator,
    EmailStr,
    Field,
    GetJsonSchemaHandler,
    HttpUrl,
    TypeAdapter,
)
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema

from polar.auth.scope import (
    DEFAULT_CLIENT_SCOPES,
    SCOPES_SUPPORTED_DISPLAY_NAMES,
    Scope,
    scope_to_list,
)
from polar.kit.schemas import Schema, TimestampedSchema
from polar.kit.signer import ES256, RS256
from polar.kit.versioning import _ACTIVE_API_VERSION, Version
from polar.organization.schemas import OrganizationIdentifier
from polar.version import V2026_10, V2027_01

from .sub_type import SubType


def _is_localhost(host: str) -> bool:
    try:
        return ipaddress.IPv4Address(host).is_loopback
    except ValueError:
        return host == "localhost" or host.endswith(".localhost")


def _is_https_or_localhost(value: HttpUrl) -> HttpUrl:
    if value.scheme == "http" and (value.host is None or not _is_localhost(value.host)):
        raise ValueError("An HTTPS URL is required.")
    return value


URIOrLocalhost = Annotated[AnyUrl, AfterValidator(_is_https_or_localhost)]
Scopes = Annotated[list[Scope], BeforeValidator(scope_to_list)]


class OAuth2ClientConfiguration(Schema):
    redirect_uris: list[URIOrLocalhost]
    token_endpoint_auth_method: Literal[
        "client_secret_basic", "client_secret_post", "none"
    ] = "client_secret_post"
    grant_types: list[Literal["authorization_code", "refresh_token"]] = [
        "authorization_code",
        "refresh_token",
    ]
    response_types: list[Literal["code"]] = ["code"]
    id_token_signed_response_alg: str = Field(
        default_factory=lambda: RS256,
        description="Signing algorithm for ID tokens. Defaults to RS256.",
        json_schema_extra={"enum": [RS256, ES256]},
    )
    scope: str = " ".join(DEFAULT_CLIENT_SCOPES)
    client_name: str
    client_uri: str | None = None
    logo_uri: HttpUrl | None = None
    tos_uri: HttpUrl | None = None
    policy_uri: HttpUrl | None = None
    default_sub_type: SubType = SubType.user


class OAuth2ClientConfigurationUpdate(OAuth2ClientConfiguration):
    client_id: str


class OAuth2Client(TimestampedSchema, OAuth2ClientConfiguration):
    client_id: str
    client_id_issued_at: int
    client_secret_expires_at: int
    id_token_signed_response_alg: Literal["RS256", "ES256"] = Field(
        description="Signing algorithm for ID tokens."
    )


class OAuth2ClientPublic(TimestampedSchema):
    client_id: str
    client_name: str | None
    client_uri: str | None
    logo_uri: str | None
    tos_uri: str | None
    policy_uri: str | None


class AuthorizeUser(Schema):
    id: UUID4
    email: EmailStr
    avatar_url: str | None


class AuthorizeOrganization(Schema):
    display_name: Annotated[str, Version(starting_from=V2027_01)] = Field(
        description="Organization name for display, falling back to the slug and then the ID."
    )
    id: UUID4
    slug: OrganizationIdentifier
    name: OrganizationIdentifier
    avatar_url: str | None


class AuthorizeResponseBase(Schema):
    client: OAuth2ClientPublic
    sub_type: SubType
    sub: AuthorizeUser | AuthorizeOrganization | None
    scopes: Scopes
    organizations: list[AuthorizeOrganization]
    # Whether the resolved request (param or client default) is for an
    # organization, so the consent screen forces a single-org selection.
    requires_single_organization: bool = False
    scope_display_names: dict[str, str] = Field(
        default={s.value: name for s, name in SCOPES_SUPPORTED_DISPLAY_NAMES.items()}
    )


class AuthorizeResponseUser(AuthorizeResponseBase):
    sub_type: Literal[SubType.user]
    sub: AuthorizeUser | None


class AuthorizeResponseOrganization(AuthorizeResponseBase):
    sub_type: Literal[SubType.organization]
    sub: AuthorizeOrganization | None


AuthorizeResponse = Annotated[
    AuthorizeResponseUser | AuthorizeResponseOrganization,
    Discriminator(discriminator="sub_type"),
]

authorize_response_adapter: TypeAdapter[AuthorizeResponse] = TypeAdapter(
    AuthorizeResponse
)


class TokenRequestBase(Schema):
    grant_type: Literal["authorization_code", "refresh_token", "web"]
    client_id: str
    client_secret: str


class AuthorizationCodeTokenRequest(TokenRequestBase):
    grant_type: Literal["authorization_code"]
    code: str
    redirect_uri: HttpUrl


class RefreshTokenRequest(TokenRequestBase):
    grant_type: Literal["refresh_token"]

    refresh_token: str


class WebTokenRequest(TokenRequestBase):
    grant_type: Literal["web"]
    session_token: str
    sub_type: Literal["user", "organization"] = Field(default="user")
    sub: UUID4 | None = None
    scope: str | None = Field(default=None)


class TokenResponse(Schema):
    access_token: str
    token_type: Literal["Bearer"]
    expires_in: int
    refresh_token: str | None = None
    scope: str
    id_token: str | None = None


class RevokeTokenRequest(Schema):
    token: str
    token_type_hint: Literal["access_token", "refresh_token"] | None = None
    client_id: str | None = Field(
        None,
        description="Required unless the token belongs to an agent.",
    )
    client_secret: str | None = Field(
        None,
        description="Required for confidential clients. Public clients omit it.",
    )

    @classmethod
    def __get_pydantic_json_schema__(
        cls, core_schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        json_schema = handler.resolve_ref_schema(handler(core_schema))
        version = _ACTIVE_API_VERSION.get()
        if version is not None and version <= V2026_10:
            for name in ("client_id", "client_secret"):
                json_schema["properties"][name] = {
                    "title": name.replace("_", " ").title(),
                    "type": "string",
                }
            json_schema["required"] = ["token", "client_id", "client_secret"]
        return json_schema


class RevokeTokenResponse(Schema): ...


class IntrospectTokenRequest(Schema):
    token: str
    token_type_hint: Literal["access_token", "refresh_token"] | None = None
    client_id: str
    client_secret: str


class IntrospectTokenResponse(Schema):
    active: bool
    client_id: str
    token_type: Literal["access_token", "refresh_token"]
    scope: str
    sub_type: SubType
    sub: str
    organizations: list[str]
    aud: str
    iss: str
    exp: int
    iat: int


class UserInfoUser(Schema):
    sub: str
    name: str | None = None
    email: str | None = None
    email_verified: bool | None = None


class UserInfoOrganization(Schema):
    sub: str
    name: str | None = None


UserInfo = UserInfoUser | UserInfoOrganization


def add_oauth2_form_schemas(openapi_schema: dict[str, Any]) -> dict[str, Any]:
    openapi_schema["components"]["schemas"]["AuthorizationCodeTokenRequest"] = (
        AuthorizationCodeTokenRequest.model_json_schema(ref_template=REF_TEMPLATE)
    )
    openapi_schema["components"]["schemas"]["RefreshTokenRequest"] = (
        RefreshTokenRequest.model_json_schema(ref_template=REF_TEMPLATE)
    )
    openapi_schema["components"]["schemas"]["WebTokenRequest"] = (
        WebTokenRequest.model_json_schema(ref_template=REF_TEMPLATE)
    )
    openapi_schema["components"]["schemas"]["RevokeTokenRequest"] = (
        RevokeTokenRequest.model_json_schema(ref_template=REF_TEMPLATE)
    )
    openapi_schema["components"]["schemas"]["IntrospectTokenRequest"] = (
        IntrospectTokenRequest.model_json_schema(ref_template=REF_TEMPLATE)
    )
    return openapi_schema
