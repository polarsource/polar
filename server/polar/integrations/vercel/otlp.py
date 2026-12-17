import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import Field, TypeAdapter, ValidationError, field_validator

from polar.event.schemas import EventCreateExternalCustomer
from polar.kit.metadata import EventMetadataValue
from polar.kit.schemas import Schema

EVENT_NAME = "vercel_ai_gateway_usage"

_SERVICE_NAME = "ai-gateway"
_SERVER_KIND = 2
_DRAIN_TEST_GENERATION_ID = "test-generation-id"
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_COST_PRECISION = Decimal("1e-12")
_TAG_VALUE = TypeAdapter(EventMetadataValue)


class _Value(Schema):
    stringValue: str | None = None
    intValue: int | None = None


class _Attribute(Schema):
    key: str
    value: _Value


def _flatten(attributes: list[_Attribute]) -> dict[str, str | int]:
    return {
        attribute.key: value
        for attribute in attributes
        if (value := attribute.value.stringValue or attribute.value.intValue)
        is not None
    }


class _Span(Schema):
    kind: int = 0
    endTimeUnixNano: int
    attributes: list[_Attribute] = []


class _ScopeSpans(Schema):
    spans: list[_Span] = []


class _Resource(Schema):
    attributes: list[_Attribute] = []


class _ResourceSpans(Schema):
    resource: _Resource = _Resource()
    scopeSpans: list[_ScopeSpans] = []


class _Delivery(Schema):
    resourceSpans: list[_ResourceSpans] = []


_PASSTHROUGH = {
    "operation",
    "requested_model",
    "credential_type",
    "status_code",
    "api_key_name",
    "environment",
}


class _RequestAttributes(Schema):
    generation_id: str | None = Field(None, alias="vercel.ai_gateway.generation.id")
    user_id: str | None = Field(None, alias="vercel.ai_gateway.user.id")
    cost: str | None = Field(None, alias="vercel.ai_gateway.cost.total")
    cost_currency: str | None = Field(None, alias="vercel.ai_gateway.cost.currency")
    market_cost: str | None = Field(None, alias="vercel.ai_gateway.cost.market")
    market_cost_currency: str | None = Field(
        None, alias="vercel.ai_gateway.cost.market_currency"
    )
    vendor: str | None = Field(None, alias="gen_ai.provider.name")
    response_model: str | None = Field(None, alias="gen_ai.response.model")
    input_tokens: int = Field(0, alias="gen_ai.usage.input_tokens")
    output_tokens: int = Field(0, alias="gen_ai.usage.output_tokens")
    cache_read_input_tokens: int | None = Field(
        None, alias="gen_ai.usage.cache_read.input_tokens"
    )
    cache_write_input_tokens: int | None = Field(
        None, alias="gen_ai.usage.cache_creation.input_tokens"
    )
    reasoning_output_tokens: int | None = Field(
        None, alias="gen_ai.usage.reasoning.output_tokens"
    )
    tags: list[str] = Field([], alias="vercel.ai_gateway.tags")

    operation: str | None = Field(None, alias="gen_ai.operation.name")
    requested_model: str | None = Field(None, alias="gen_ai.request.model")
    credential_type: str | None = Field(None, alias="vercel.ai_gateway.credential.type")
    status_code: int | None = Field(None, alias="http.response.status_code")
    api_key_name: str | None = Field(None, alias="vercel.ai_gateway.api_key.name")
    environment: str | None = Field(None, alias="vercel.ai_gateway.environment")

    @field_validator("tags", mode="before")
    @classmethod
    def _parse_tags(cls, value: Any) -> list[Any]:
        if not isinstance(value, str):
            return []
        try:
            tags = json.loads(value)
        except ValueError:
            tags = value.split(",")
        if not isinstance(tags, list):
            return []
        return [tag for tag in tags if isinstance(tag, str)]


class SkipReason(StrEnum):
    no_generation_id = "no_generation_id"
    no_user = "no_user"
    unsupported_currency = "unsupported_currency"
    invalid = "invalid"


@dataclass(frozen=True)
class SkippedRequest:
    reason: SkipReason
    generation_id: str | None


@dataclass(frozen=True)
class MappedTraces:
    events: list[EventCreateExternalCustomer]
    skipped: list[SkippedRequest]


def _metadata(request: _RequestAttributes) -> dict[str, Any] | SkipReason:
    metadata = request.model_dump(include=_PASSTHROUGH, exclude_none=True)

    # The gateway charges nothing for a request made with the merchant's own provider
    # key, so its cost is the provider's list price.
    dollars, currency = (
        (request.market_cost, request.market_cost_currency)
        if request.credential_type == "byok"
        else (request.cost, request.cost_currency)
    )
    if dollars is not None:
        if (currency or "").lower() != "usd":
            return SkipReason.unsupported_currency
        metadata["_cost"] = {
            "amount": (Decimal(dollars) * 100).quantize(_COST_PRECISION),
            "currency": "usd",
        }

    model = request.response_model or request.requested_model
    if request.vendor is not None and model is not None:
        metadata["_llm"] = {
            "vendor": request.vendor,
            "model": model,
            "input_tokens": request.input_tokens,
            "uncached_input_tokens": max(
                0,
                request.input_tokens
                - (request.cache_read_input_tokens or 0)
                - (request.cache_write_input_tokens or 0),
            ),
            "output_tokens": request.output_tokens,
            "total_tokens": request.input_tokens + request.output_tokens,
            **request.model_dump(
                include={
                    "cache_read_input_tokens",
                    "cache_write_input_tokens",
                    "reasoning_output_tokens",
                },
                exclude_none=True,
            ),
        }

    for tag in request.tags:
        key, _, value = tag.partition(":")
        if not key or key.startswith("_") or key in metadata:
            continue
        try:
            metadata[key] = _TAG_VALUE.validate_python(value or True)
        except ValidationError:
            continue

    return metadata


def _event(
    span: _Span, request: _RequestAttributes
) -> EventCreateExternalCustomer | SkipReason:
    if request.generation_id is None:
        return SkipReason.no_generation_id
    if request.user_id is None:
        return SkipReason.no_user
    try:
        metadata = _metadata(request)
        if isinstance(metadata, SkipReason):
            return metadata
        return EventCreateExternalCustomer.model_validate(
            {
                "name": EVENT_NAME,
                "timestamp": _EPOCH
                + timedelta(microseconds=span.endTimeUnixNano // 1000),
                "external_id": f"vercel_ai_gateway:{request.generation_id}",
                "external_customer_id": request.user_id,
                "metadata": metadata,
            }
        )
    except ValidationError, ArithmeticError:
        return SkipReason.invalid


def _request_spans(delivery: _Delivery) -> Iterator[_Span]:
    for resource_spans in delivery.resourceSpans:
        resource = _flatten(resource_spans.resource.attributes)
        if resource.get("service.name") != _SERVICE_NAME:
            continue
        for scope_spans in resource_spans.scopeSpans:
            for span in scope_spans.spans:
                if span.kind == _SERVER_KIND:
                    yield span


def map_traces(payload: Any) -> MappedTraces:
    result = MappedTraces(events=[], skipped=[])
    for span in _request_spans(_Delivery.model_validate(payload)):
        try:
            request = _RequestAttributes.model_validate(_flatten(span.attributes))
        except ValidationError:
            result.skipped.append(SkippedRequest(SkipReason.invalid, None))
            continue
        if request.generation_id == _DRAIN_TEST_GENERATION_ID:
            continue
        event = _event(span, request)
        if isinstance(event, SkipReason):
            result.skipped.append(SkippedRequest(event, request.generation_id))
        else:
            result.events.append(event)
    return result
