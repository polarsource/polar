import ipaddress
from datetime import datetime
from typing import Annotated, Literal

import idna
from pydantic import (
    MISSING,
    UUID4,
    AfterValidator,
    AnyUrl,
    AwareDatetime,
    BeforeValidator,
    ConfigDict,
    Field,
    GetCoreSchemaHandler,
    GetJsonSchemaHandler,
    computed_field,
)
from pydantic.json_schema import JsonSchemaValue, SkipJsonSchema
from pydantic_core import core_schema

from polar.kit.external_id import ExternalIDOutputMixin
from polar.kit.schemas import (
    HttpsUrl,
    IDSchema,
    MultipleQueryFilter,
    Schema,
    TimestampedSchema,
)
from polar.kit.versioning import (
    _ACTIVE_API_VERSION,
    APIVersion,
    Omissible,
    QuerySchema,
    Version,
)
from polar.models.webhook_endpoint import WebhookEventType, WebhookFormat
from polar.openapi import destructive_when_equals
from polar.organization.schemas import OrganizationID
from polar.version import CURRENT_API_VERSION, V2026_10, V2027_01, VERSIONS
from polar.webhook.constants import (
    uses_standard_webhook_signature as secret_uses_standard_webhook_signature,
)

LOCALHOST_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "[::1]"}


def _is_blocked_webhook_host(host: str) -> bool:
    if host.lower() in LOCALHOST_HOSTS:
        return True
    clean = host.strip("[]")
    try:
        return not ipaddress.ip_address(clean).is_global
    except ValueError:
        return False


def _is_valid_webhook_hostname(host: str) -> bool:
    clean = host.strip("[]")
    try:
        ipaddress.ip_address(clean)
        return True
    except ValueError:
        pass
    try:
        idna.encode(host)
    except idna.IDNAError:
        return False
    return True


def validate_hostname(url: AnyUrl) -> AnyUrl:
    if not url.host:
        return url
    if not _is_valid_webhook_hostname(url.host):
        raise ValueError(
            "Invalid webhook URL: the hostname contains characters not allowed in domain names."
        )
    if _is_blocked_webhook_host(url.host):
        raise ValueError(
            "Webhook URLs cannot point to localhost or private IP addresses."
        )
    return url


ENDPOINT_URL_DESCRIPTION = "The URL where the webhook events will be sent."
ENDPOINT_URL_EXAMPLES = ["https://webhook.site/cb791d80-f26e-4f8c-be88-6e56054192b0"]

EndpointURL = Annotated[
    HttpsUrl,
    Field(description=ENDPOINT_URL_DESCRIPTION, examples=ENDPOINT_URL_EXAMPLES),
    BeforeValidator(lambda v: v.strip() if isinstance(v, str) else v),
    AfterValidator(validate_hostname),
]
EndpointFormat = Annotated[
    WebhookFormat,
    Field(description="The format of the webhook payload."),
]


CreatableEndpointFormat = Annotated[
    Literal[WebhookFormat.raw, WebhookFormat.discord, WebhookFormat.slack],
    Field(description="The format of the webhook payload."),
]


EndpointSecret = Annotated[
    str,
    Field(
        description="The secret used to sign the webhook events.",
        examples=["whsec_ovyN6cPrTv56AApvzCaJno08SSmGJmgbWilb33N2JuK"],
    ),
]
EndpointEvents = Annotated[
    list[WebhookEventType],
    Field(description="The events that will trigger the webhook."),
]


def _is_available_version(api_version: APIVersion) -> APIVersion:
    if api_version not in VERSIONS:
        raise ValueError(f"Invalid API version: {api_version}")
    return api_version


class _AvailableAPIVersion:
    def __get_pydantic_core_schema__(
        self, source_type: object, handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        return core_schema.no_info_after_validator_function(
            _is_available_version, handler(source_type)
        )

    def __get_pydantic_json_schema__(
        self, schema: core_schema.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        json_schema = handler.resolve_ref_schema(handler(schema))
        active_version = _ACTIVE_API_VERSION.get()
        if active_version is None:
            active_version = CURRENT_API_VERSION
        json_schema["enum"] = [
            str(version)
            for version in sorted(v for v in VERSIONS if v <= active_version)
        ]
        return json_schema


AvailableAPIVersion = Annotated[APIVersion, _AvailableAPIVersion()]


class WebhookEndpoint(IDSchema, TimestampedSchema, ExternalIDOutputMixin):
    """
    A webhook endpoint.
    """

    url: str = Field(
        description=ENDPOINT_URL_DESCRIPTION, examples=ENDPOINT_URL_EXAMPLES
    )
    name: str | None = Field(
        default=None,
        description="An optional name for the webhook endpoint to help organize and identify it.",
    )
    api_version: APIVersion = Field(
        description="The API version that'll be used in event payloads."
    )
    format: EndpointFormat
    secret: Annotated[EndpointSecret, Version(up_to=V2026_10)]
    organization_id: UUID4 = Field(
        description="The organization ID associated with the webhook endpoint."
    )
    events: EndpointEvents
    enabled: bool = Field(
        description="Whether the webhook endpoint is enabled and will receive events."
    )
    secret_generated_at: SkipJsonSchema[datetime | None] = Field(
        default=None, exclude=True
    )

    @computed_field(  # type: ignore[prop-decorator]
        description=(
            "Whether Polar signs deliveries to this endpoint with Standard Webhooks. "
            "False means Polar's original HMAC over the UTF-8 bytes of the full secret."
        ),
    )
    @property
    def uses_standard_webhook_signature(self) -> bool:
        return secret_uses_standard_webhook_signature(self.secret_generated_at)


class WebhookEndpointWithSecret(WebhookEndpoint):
    """A webhook endpoint with its newly issued signing secret."""

    secret: EndpointSecret


class WebhookEndpointCreate(Schema):
    """
    Schema to create a webhook endpoint.
    """

    url: EndpointURL
    name: str | None = Field(
        default=None,
        description="An optional name for the webhook endpoint to help organize and identify it.",
    )
    api_version: AvailableAPIVersion = Field(
        default=str(CURRENT_API_VERSION),  # type: ignore
        description="The API version that'll be used in event payloads.",
    )
    format: CreatableEndpointFormat
    events: EndpointEvents
    organization_id: OrganizationID | None = Field(
        None,
        description=(
            "The organization ID associated with the webhook endpoint. "
            "**Required unless you use an organization token.**"
        ),
    )


class DeprecatedWebhookEndpointCreateWithSecret(WebhookEndpointCreate):
    secret: SkipJsonSchema[EndpointSecret | None] = Field(
        default=None,
        deprecated="The secret is now generated on the backend.",
        min_length=32,
    )


class WebhookEndpointUpdate(Schema):
    """
    Schema to update a webhook endpoint.
    """

    url: Omissible[EndpointURL] = MISSING
    name: Omissible[str | None] = Field(
        default=MISSING,
        description="An optional name for the webhook endpoint. Set to `null` to clear it.",
    )
    api_version: Omissible[AvailableAPIVersion] = Field(
        default=MISSING,
        description="The API version that'll be used in event payloads.",
    )
    format: Omissible[CreatableEndpointFormat] = MISSING
    events: Omissible[EndpointEvents] = MISSING
    enabled: Omissible[bool] = Field(
        default=MISSING,
        description="Whether the webhook endpoint is enabled.",
        json_schema_extra=destructive_when_equals(False),
    )


class DeprecatedWebhookEndpointUpdateWithSecret(WebhookEndpointUpdate):
    secret: SkipJsonSchema[
        Omissible[Annotated[EndpointSecret, Field(min_length=32)]]
    ] = Field(
        default=MISSING,
        deprecated="The secret should is now generated on the backend.",
    )


PlatformEndpointURL = Annotated[
    EndpointURL, Field(examples=["https://example.com/webhooks"])
]


class PlatformWebhookEndpoint(IDSchema, TimestampedSchema):
    platform_id: UUID4 = Field(description="The platform that owns the endpoint.")
    url: str = Field(
        description=ENDPOINT_URL_DESCRIPTION, examples=["https://example.com/webhooks"]
    )
    name: str | None = Field(description="The name of the endpoint.")
    api_version: APIVersion = Field(
        description="The API version used for event payloads."
    )
    format: Literal[WebhookFormat.raw]
    events: EndpointEvents
    enabled: bool = Field(description="Whether the endpoint receives events.")


class PlatformWebhookEndpointWithSecret(PlatformWebhookEndpoint):
    secret: EndpointSecret


class PlatformWebhookEndpointCreate(Schema):
    model_config = ConfigDict(extra="forbid")

    url: PlatformEndpointURL
    name: str | None = Field(None, description="A name for the endpoint.")
    format: Literal[WebhookFormat.raw] = WebhookFormat.raw
    events: EndpointEvents


class PlatformWebhookEndpointUpdate(Schema):
    model_config = ConfigDict(extra="forbid")

    url: Omissible[PlatformEndpointURL] = MISSING
    name: Omissible[str | None] = Field(
        default=MISSING, description="Set to null to clear the name."
    )
    events: Omissible[EndpointEvents] = MISSING
    enabled: Omissible[bool] = Field(
        default=MISSING,
        description="Whether the endpoint receives events.",
        json_schema_extra=destructive_when_equals(False),
    )


class WebhookEvent(IDSchema, TimestampedSchema):
    """
    A webhook event.

    An event represent something that happened in the system
    that should be sent to the webhook endpoint.

    It can be delivered multiple times until it's marked as succeeded,
    each one creating a new delivery.
    """

    last_http_code: int | None = Field(
        None,
        description="Last HTTP code returned by the URL. "
        "`null` if no delviery has been attempted or if the endpoint was unreachable.",
    )
    succeeded: bool | None = Field(
        None,
        description=(
            "Whether this event was successfully delivered."
            " `null` if no delivery has been attempted."
        ),
    )
    skipped: bool = Field(
        description="Whether this event was skipped because the webhook endpoint was disabled."
    )
    api_version: APIVersion = Field(
        description="The API version used in the payload of this event."
    )
    payload: str | None = Field(description="The payload of the webhook event.")
    type: WebhookEventType = Field(description="The type of the webhook event.")
    is_archived: bool = Field(
        description=(
            "Whether this event is archived. "
            "Archived events can't be redelivered, "
            "and the payload is not accessible anymore."
        ),
    )


class WebhookDelivery(IDSchema, TimestampedSchema):
    """
    A webhook delivery for a webhook event.
    """

    succeeded: bool = Field(description="Whether the delivery was successful.")
    http_code: int | None = Field(
        description="The HTTP code returned by the URL."
        " `null` if the endpoint was unreachable.",
    )
    response: str | None = Field(
        description=(
            "The response body returned by the URL, "
            "or the error message if the endpoint was unreachable."
        ),
    )
    webhook_event: WebhookEvent = Field(
        description="The webhook event sent by this delivery."
    )


class WebhookEndpointListParams(QuerySchema):
    organization_id: MultipleQueryFilter[OrganizationID] | None = Field(
        None, description="Filter by organization ID."
    )
    format: Annotated[
        MultipleQueryFilter[WebhookFormat] | None, Version(starting_from=V2027_01)
    ] = Field(None, description="Filter by webhook payload format.")


class WebhookDeliveryListParams(QuerySchema):
    endpoint_id: MultipleQueryFilter[UUID4] | None = Field(
        None, description="Filter by webhook endpoint ID."
    )
    start_timestamp: AwareDatetime | None = Field(
        None, description="Filter deliveries after this timestamp."
    )
    end_timestamp: AwareDatetime | None = Field(
        None, description="Filter deliveries before this timestamp."
    )
    succeeded: bool | None = Field(
        None, description="Filter by delivery success status."
    )
    query: str | None = Field(
        None,
        description="Query to filter webhook deliveries.",
    )
    http_code_class: Literal["2xx", "3xx", "4xx", "5xx"] | None = Field(
        None, description="Filter by HTTP response code class (2xx, 3xx, 4xx, 5xx)."
    )
    event_type: MultipleQueryFilter[WebhookEventType] | None = Field(
        None, description="Filter by webhook event type."
    )
