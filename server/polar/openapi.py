from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any, NotRequired, TypedDict

from fastapi.openapi.constants import REF_TEMPLATE
from fastapi.openapi.utils import get_openapi as _get_openapi
from fastapi.routing import RouteContext
from pydantic import BaseModel
from starlette.routing import BaseRoute

from polar.auth.exceptions import (
    InvalidRequestedOrganization,
    RequestedOrganizationNotAccessible,
)
from polar.exceptions import NotPermitted, RequestBodyTooLarge, Unauthorized
from polar.kit.metadata import add_metadata_query_schema
from polar.kit.versioning import api_version_context, prune_version_omitted_schemas
from polar.oauth2.exceptions import InsufficientScopeError, InvalidTokenError
from polar.oauth2.schemas import add_oauth2_form_schemas
from polar.version import V2027_01

if TYPE_CHECKING:
    from polar.kit.versioning import APIVersion


class OpenAPIExternalDoc(TypedDict):
    description: NotRequired[str]
    url: str


class OpenAPITag(TypedDict):
    name: str
    description: NotRequired[str]
    externalDocs: NotRequired[dict[str, str]]


class APITag(StrEnum):
    """
    Tags used by our documentation to better organize the endpoints.

    They should be set after the "group" tag, which is used to group the endpoints
    in the generated documentation.

    **Example**

        ```py
        router = APIRouter(prefix="/products", tags=["products", APITag.public])
        ```
    """

    public = "public"
    private = "private"
    mcp = "mcp"
    cli = "cli"

    @classmethod
    def metadata(cls) -> list[OpenAPITag]:
        return [
            {
                "name": cls.public,
                "description": (
                    "Endpoints shown and documented in the Polar API documentation "
                    "and available in our SDKs."
                ),
            },
            {
                "name": cls.private,
                "description": (
                    "Endpoints that should appear in the schema only "
                    "in development to generate our internal JS SDK."
                ),
            },
            {
                "name": cls.mcp,
                "description": "Endpoints supported by Polar's MCP server.",
            },
            {
                "name": cls.cli,
                "description": "Endpoints exposed as commands by Polar's CLI.",
            },
        ]


def cli_preview(*fields: tuple[str, str]) -> dict[str, Any]:
    return {
        "x-polar-cli-preview": {
            "fields": [{"key": key, "label": label} for key, label in fields]
        }
    }


CLI_API_VERSION = "x-polar-cli-api-version"


def cli_api_version(version: "APIVersion") -> dict[str, Any]:
    """
    Run the CLI command for this operation on `version` while it is the Next
    API version, instead of the Current one.

    The CLI takes the operation's flags from that version, so it can expose new
    inputs before the version becomes Current. Remove the marker once it does;
    `tests/test_openapi.py` fails until then.

    The CLI generator refuses a marked operation that drops a flag, newly requires
    one or narrows the values one accepts. It doesn't compare the shape of JSON flags,
    so only mark operations whose JSON inputs are the same in both versions.
    """
    return {CLI_API_VERSION: str(version)}


TOOL_ANNOTATIONS = "x-tool-annotations"
TOOL_DESTRUCTIVE = "x-tool-destructive"
TOOL_DESTRUCTIVE_WHEN = "x-tool-destructive-when"
TOOL_OPEN_WORLD = "x-tool-open-world"

type DestructiveValue = str | bool | int | float | None


def destructive() -> dict[str, Any]:
    """
    Mark an operation as destructive, whatever its input.

    `DELETE` operations already are, so this is only needed for other methods.
    """
    return {TOOL_DESTRUCTIVE: True}


def open_world() -> dict[str, Any]:
    """
    Mark an operation as reaching systems outside the organization, such as
    sending a request to a webhook URL or an email to a customer.
    """
    return {TOOL_OPEN_WORLD: True}


def destructive_when_equals(value: DestructiveValue) -> dict[str, Any]:
    """
    Mark the operation as destructive when this request field or parameter
    is set to `value`.
    """
    return {TOOL_DESTRUCTIVE_WHEN: {"equals": value}}


def destructive_when_one_of(*values: DestructiveValue) -> dict[str, Any]:
    """
    Mark the operation as destructive when this request field or parameter
    is set to one of `values`.
    """
    return {TOOL_DESTRUCTIVE_WHEN: {"one_of": list(values)}}


def _references_destructive_field(
    node: Any, schemas: dict[str, Any], visited: set[str]
) -> bool:
    if isinstance(node, list):
        return any(
            _references_destructive_field(item, schemas, visited) for item in node
        )
    if not isinstance(node, dict):
        return False
    if TOOL_DESTRUCTIVE_WHEN in node:
        return True

    reference = node.get("$ref")
    if isinstance(reference, str) and reference.startswith("#/components/schemas/"):
        name = reference.removeprefix("#/components/schemas/")
        if name not in visited:
            visited.add(name)
            if _references_destructive_field(schemas.get(name), schemas, visited):
                return True

    return any(
        _references_destructive_field(value, schemas, visited)
        for key, value in node.items()
        if key != "$ref"
    )


def add_destructive_tool_annotations(openapi_schema: dict[str, Any]) -> dict[str, Any]:
    """
    Add `destructive` to the `x-tool-annotations` of every MCP or CLI operation
    with a request field or parameter marked by `destructive_when_equals`
    or `destructive_when_one_of`.
    """
    schemas = openapi_schema.get("components", {}).get("schemas", {})
    for path_item in openapi_schema.get("paths", {}).values():
        for operation in path_item.values():
            if not isinstance(operation, dict):
                continue
            if not {APITag.mcp, APITag.cli} & set(operation.get("tags", [])):
                continue

            annotations: list[str] = operation.get(TOOL_ANNOTATIONS, [])
            if "destructive" in annotations:
                continue

            inputs = [operation.get("parameters", []), operation.get("requestBody")]
            if _references_destructive_field(inputs, schemas, set()):
                operation[TOOL_ANNOTATIONS] = ["destructive", *annotations]

    return openapi_schema


AUTHENTICATION_EXTENSION = "x-polar-authentication"


class AuthenticationErrors(TypedDict):
    """
    How the authentication dependencies of an endpoint can reject a request.
    Set by `polar.auth.routing.AuthErrorsAPIRoute`.
    """

    anonymous: bool
    scopes: bool
    organization_header: bool
    web_session: bool


@dataclass(frozen=True)
class CommonErrorResponse:
    status_code: int
    description: str
    models: tuple[type[BaseModel], ...] = ()
    headers: dict[str, Any] = field(default_factory=dict)
    name: str | None = None

    def get_name(self) -> str | None:
        if self.name is not None:
            return self.name
        if len(self.models) == 1:
            return self.models[0].__name__
        return None

    def get_schema(self) -> dict[str, Any] | None:
        variants = [_get_schema_ref(model) for model in self.models]
        if not variants:
            return None
        if len(variants) == 1:
            return variants[0]
        return {"anyOf": variants}

    def get_response(self) -> dict[str, Any]:
        response: dict[str, Any] = {"description": self.description}
        if self.headers:
            response["headers"] = self.headers
        if (schema := self.get_schema()) is not None:
            response["content"] = {"application/json": {"schema": schema}}
        return response


def _get_schema_ref(model: type[BaseModel]) -> dict[str, Any]:
    return {"$ref": REF_TEMPLATE.format(model=model.__name__)}


WWW_AUTHENTICATE_HEADER = {
    "WWW-Authenticate": {
        "description": "The authentication scheme and the reason of the failure.",
        "schema": {"type": "string"},
    }
}

_FORBIDDEN_NAMES: dict[frozenset[str], str] = {
    frozenset({"InsufficientScopeError", "RequestedOrganizationNotAccessible"}): (
        "Forbidden"
    ),
}


def _get_authentication_error_responses(
    authentication: AuthenticationErrors,
) -> list[CommonErrorResponse]:
    responses: list[CommonErrorResponse] = []

    if authentication["organization_header"]:
        responses.append(
            CommonErrorResponse(
                400,
                "The `Polar-Organization` header is malformed.",
                (InvalidRequestedOrganization.schema(),),
            )
        )

    if authentication["anonymous"]:
        responses.append(
            CommonErrorResponse(
                401,
                "The access token is expired, revoked or invalid.",
                (InvalidTokenError.schema(),),
                WWW_AUTHENTICATE_HEADER,
            )
        )
    else:
        responses.append(
            CommonErrorResponse(
                401,
                "No access token was provided, or it is expired, revoked or invalid.",
                (Unauthorized.schema(), InvalidTokenError.schema()),
                WWW_AUTHENTICATE_HEADER,
                name="Unauthorized",
            )
        )

    forbidden: list[type[BaseModel]] = []
    if authentication["scopes"]:
        forbidden.append(InsufficientScopeError.schema())
    if authentication["organization_header"]:
        forbidden.append(RequestedOrganizationNotAccessible.schema())
    if authentication["web_session"]:
        forbidden.append(NotPermitted.schema())
    if forbidden:
        responses.append(
            CommonErrorResponse(
                403,
                "The access token doesn't grant access to this operation.",
                tuple(forbidden),
                WWW_AUTHENTICATE_HEADER if authentication["scopes"] else {},
                name=_FORBIDDEN_NAMES.get(
                    frozenset(model.__name__ for model in forbidden)
                ),
            )
        )

    return responses


REQUEST_BODY_TOO_LARGE_RESPONSE = CommonErrorResponse(
    413,
    "The request body exceeds the maximum allowed size.",
    (RequestBodyTooLarge.schema(),),
)

RATE_LIMIT_EXCEEDED_RESPONSE = CommonErrorResponse(
    429,
    "Too many requests. Wait for the number of seconds in `Retry-After`.",
    headers={
        "Retry-After": {
            "description": "The number of seconds to wait before retrying.",
            "schema": {"type": "integer"},
        }
    },
    name="RateLimitExceeded",
)

RATE_LIMITED_PATH_PREFIX = "/v1/"

COMMON_ERROR_RESPONSES_SINCE = V2027_01


def get_common_error_responses(
    path: str, operation: dict[str, Any]
) -> list[CommonErrorResponse]:
    """
    The error responses an operation can return whatever its endpoint does:
    rejected authentication, oversized request body and rate limiting.
    """
    responses: list[CommonErrorResponse] = []
    authentication: AuthenticationErrors | None = operation.get(
        AUTHENTICATION_EXTENSION
    )
    if authentication is not None:
        responses += _get_authentication_error_responses(authentication)
    if "requestBody" in operation:
        responses.append(REQUEST_BODY_TOO_LARGE_RESPONSE)
    if path.startswith(RATE_LIMITED_PATH_PREFIX):
        responses.append(RATE_LIMIT_EXCEEDED_RESPONSE)
    return responses


def _get_schema_variants(response: dict[str, Any]) -> list[dict[str, Any]]:
    schema = response.get("content", {}).get("application/json", {}).get("schema")
    if not schema:
        return []
    return list(schema.get("anyOf", [schema]))


def _repeats_common_schemas(
    response: dict[str, Any], common: CommonErrorResponse
) -> bool:
    variants = _get_schema_variants(response)
    common_variants = _get_schema_variants(common.get_response())
    return bool(variants) and all(variant in common_variants for variant in variants)


def _merge_error_response(
    response: dict[str, Any], common: CommonErrorResponse
) -> dict[str, Any]:
    response = {
        **response,
        "headers": {**common.headers, **response.get("headers", {})},
    }
    if not response["headers"]:
        del response["headers"]

    common_schema = common.get_schema()
    if common_schema is None:
        return response

    variants = _get_schema_variants(response)
    variants += [
        variant
        for variant in _get_schema_variants(common.get_response())
        if variant not in variants
    ]
    schema = variants[0] if len(variants) == 1 else {"anyOf": variants}
    content = response.get("content", {}).get("application/json", {})
    response["content"] = {"application/json": {**content, "schema": schema}}
    return response


def add_common_error_responses(
    openapi_schema: dict[str, Any], version: "APIVersion | None"
) -> dict[str, Any]:
    """
    Declare on every operation the error responses returned outside its endpoint,
    see `get_common_error_responses`.

    Released versions are frozen, so only `COMMON_ERROR_RESPONSES_SINCE` and later
    versions declare them. Without a version, none are declared.

    A shared response is referenced from `#/components/responses`. When the
    endpoint already declares the status code with a schema, it keeps its own
    description and the shared schemas are added to its own: the response then
    documents both. A declaration whose schemas are all shared is replaced by
    the reference. A declaration without a schema is left as is: the endpoint
    returns a body it doesn't document, which the shared schemas would misdescribe.
    """
    components = openapi_schema.setdefault("components", {})
    component_schemas: dict[str, Any] = components.setdefault("schemas", {})
    component_responses: dict[str, Any] = components.setdefault("responses", {})

    for path, path_item in openapi_schema.get("paths", {}).items():
        for operation in path_item.values():
            if not isinstance(operation, dict) or "responses" not in operation:
                continue

            if version is None or version < COMMON_ERROR_RESPONSES_SINCE:
                operation.pop(AUTHENTICATION_EXTENSION, None)
                continue

            responses: dict[str, Any] = operation["responses"]
            for common in get_common_error_responses(path, operation):
                for model in common.models:
                    component_schemas.setdefault(
                        model.__name__,
                        model.model_json_schema(
                            ref_template=REF_TEMPLATE, mode="serialization"
                        ),
                    )

                status_code = str(common.status_code)
                response = responses.get(status_code)
                if response is not None and "content" not in response:
                    continue
                if response is not None and not _repeats_common_schemas(
                    response, common
                ):
                    responses[status_code] = _merge_error_response(response, common)
                elif (name := common.get_name()) is not None:
                    component_responses.setdefault(name, common.get_response())
                    responses[status_code] = {"$ref": f"#/components/responses/{name}"}
                else:
                    responses[status_code] = common.get_response()

            operation.pop(AUTHENTICATION_EXTENSION, None)
            operation["responses"] = dict(
                sorted(responses.items(), key=lambda item: item[0])
            )

    if not component_responses:
        del components["responses"]
    return openapi_schema


VERSIONING_POLICY_URL = "https://polar.sh/docs/api-reference/versioning"


def get_openapi(
    version: "APIVersion",
    route_contexts: Sequence[RouteContext],
    webhooks: Sequence[BaseRoute],
    *,
    common_error_responses: bool = True,
) -> dict[str, Any]:
    with api_version_context(version):
        openapi_schema = _get_openapi(
            title="Polar API",
            version=str(version),
            summary="Polar HTTP and Webhooks API",
            description=(
                "Read the docs at https://polar.sh/docs/api-reference. "
                f"See {VERSIONING_POLICY_URL} for the API versioning "
                "and deprecation policy."
            ),
            external_docs={
                "description": "API versioning and deprecation policy",
                "url": VERSIONING_POLICY_URL,
            },
            routes=route_contexts,
            webhooks=webhooks,
            tags=APITag.metadata(),  # type: ignore
            servers=[
                {
                    "url": "https://api.polar.sh",
                    "description": "Production environment",
                    "x-polar-environment": "production",
                },
                {
                    "url": "https://sandbox-api.polar.sh",
                    "description": "Sandbox environment",
                    "x-polar-environment": "sandbox",
                },
            ],
        )
    openapi_schema = add_metadata_query_schema(openapi_schema)
    openapi_schema = add_oauth2_form_schemas(openapi_schema)
    openapi_schema = prune_version_omitted_schemas(openapi_schema, version)
    openapi_schema = add_destructive_tool_annotations(openapi_schema)
    openapi_schema = add_common_error_responses(
        openapi_schema,
        version if common_error_responses else None,
    )

    return openapi_schema


__all__ = [
    "APITag",
    "add_common_error_responses",
    "cli_api_version",
    "destructive",
    "destructive_when_equals",
    "destructive_when_one_of",
    "get_openapi",
]
