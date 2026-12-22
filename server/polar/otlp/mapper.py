from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Any

import structlog
from pydantic import TypeAdapter, ValidationError

from polar.event.schemas import EventCreateExternalCustomer
from polar.kit.metadata import EventMetadataValue
from polar.logging import Logger

from .decoder import AttributeValue, Span
from .sources import cloudflare, openrouter, vercel
from .sources.base import GatewayRequest

log: Logger = structlog.get_logger()

DEFAULT_EVENT_NAME = "ai_gateway_usage"
NAME_KEY = "polar_event_name"
EXTERNAL_CUSTOMER_ID_KEY = "polar_external_customer_id"
EXTERNAL_MEMBER_ID_KEY = "polar_external_member_id"

_MAXIMUM_EVENT_NAME_LENGTH = 128
_COST_PRECISION = Decimal("1e-12")
_METADATA_VALUE: TypeAdapter[EventMetadataValue] = TypeAdapter(EventMetadataValue)

_SOURCES: Sequence[Callable[[Span], GatewayRequest | None]] = (
    openrouter.map_span,
    cloudflare.map_span,
    vercel.map_span,
)


class SkipReason(StrEnum):
    no_id = "no_id"
    no_customer = "no_customer"
    no_usage = "no_usage"
    unsupported_currency = "unsupported_currency"
    invalid = "invalid"


@dataclass(frozen=True)
class SkippedRequest:
    reason: SkipReason
    trace_id: str
    span_id: str


@dataclass(frozen=True)
class MappedSpans:
    events: list[EventCreateExternalCustomer]
    skipped: list[SkippedRequest]


def map_spans(spans: Iterable[Span]) -> MappedSpans:
    result = MappedSpans(events=[], skipped=[])
    for span in spans:
        event = _map_span(span)
        if isinstance(event, SkipReason):
            result.skipped.append(SkippedRequest(event, span.trace_id, span.id))
        elif event is not None:
            result.events.append(event)
    return result


def _map_span(span: Span) -> EventCreateExternalCustomer | SkipReason | None:
    try:
        for source in _SOURCES:
            if (request := source(span)) is not None:
                return _event(request)
    except ValidationError, ArithmeticError:
        return SkipReason.invalid
    return None


def _event(request: GatewayRequest) -> EventCreateExternalCustomer | SkipReason:
    if not request.id:
        return SkipReason.no_id
    if not (request.input_tokens or request.output_tokens or request.cost):
        return SkipReason.no_usage
    if request.cost is not None and request.cost_currency.lower() != "usd":
        return SkipReason.unsupported_currency
    external_customer_id = _text(request.metadata.get(EXTERNAL_CUSTOMER_ID_KEY))
    if not external_customer_id:
        return SkipReason.no_customer
    return EventCreateExternalCustomer.model_validate(
        {
            "name": _event_name(request),
            "timestamp": request.timestamp,
            "external_id": f"{request.gateway}:{request.id}",
            "external_customer_id": external_customer_id,
            "external_member_id": _text(request.metadata.get(EXTERNAL_MEMBER_ID_KEY)),
            "metadata": _metadata(request),
        }
    )


def _event_name(request: GatewayRequest) -> str:
    value = request.metadata.get(NAME_KEY)
    if value is None:
        return DEFAULT_EVENT_NAME
    name = _text(value)
    if name is None or len(name) > _MAXIMUM_EVENT_NAME_LENGTH:
        log.warning("otlp.invalid_event_name", gateway=request.gateway, id=request.id)
        return DEFAULT_EVENT_NAME
    return name


def _text(value: AttributeValue | None) -> str | None:
    if isinstance(value, bool) or not isinstance(value, str | int):
        return None
    return str(value).strip() or None


def _metadata(request: GatewayRequest) -> dict[str, Any]:
    metadata: dict[str, Any] = {"gateway": request.gateway.value}
    if request.cost is not None:
        metadata["_cost"] = {
            "amount": (request.cost * 100).quantize(_COST_PRECISION),
            "currency": "usd",
        }
    if (
        request.vendor
        and request.model
        and (request.input_tokens or request.output_tokens)
    ):
        metadata["_llm"] = {
            "vendor": request.vendor,
            "model": request.model,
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
                    "cache_write_1h_input_tokens",
                    "reasoning_output_tokens",
                },
                exclude_none=True,
            ),
        }

    for key, value in request.metadata.items():
        if (
            not key
            or key.startswith("_")
            or key in metadata
            or key in (NAME_KEY, EXTERNAL_CUSTOMER_ID_KEY, EXTERNAL_MEMBER_ID_KEY)
        ):
            continue
        try:
            metadata[key] = _METADATA_VALUE.validate_python(value)
        except ValidationError:
            continue
    return metadata
