import json
from typing import Any

from opentelemetry.proto.trace.v1.trace_pb2 import Span as SpanProto

from ..decoder import AttributeValue, Span
from .base import Gateway, GatewayRequest

_PREFIX = "vercel.ai_gateway."
_DRAIN_TEST_GENERATION_ID = "test-generation-id"


def map_span(span: Span) -> GatewayRequest | None:
    attributes = span.attributes
    # The provider attempts inside a request are client spans.
    if span.kind != SpanProto.SPAN_KIND_SERVER or not any(
        key.startswith(_PREFIX) for key in attributes
    ):
        return None
    generation_id = attributes.get("vercel.ai_gateway.generation.id")
    if generation_id == _DRAIN_TEST_GENERATION_ID:
        return None

    # The gateway charges nothing for a request made with the merchant's own provider
    # key, so its cost is the provider's list price.
    byok = attributes.get("vercel.ai_gateway.credential.type") == "byok"
    cost, currency = ("market", "market_currency") if byok else ("total", "currency")
    request = GatewayRequest.model_validate(
        {
            "gateway": Gateway.vercel,
            "id": generation_id,
            "timestamp": span.ended_at,
            "external_customer_id": attributes.get("vercel.ai_gateway.user.id"),
            "cost": attributes.get(f"vercel.ai_gateway.cost.{cost}"),
            "cost_currency": attributes.get(
                f"vercel.ai_gateway.cost.{currency}", "usd"
            ),
            "vendor": attributes.get("gen_ai.provider.name"),
            "model": attributes.get("gen_ai.response.model")
            or attributes.get("gen_ai.request.model"),
            "input_tokens": attributes.get("gen_ai.usage.input_tokens", 0),
            "cache_read_input_tokens": attributes.get(
                "gen_ai.usage.cache_read.input_tokens"
            ),
            "cache_write_input_tokens": attributes.get(
                "gen_ai.usage.cache_creation.input_tokens"
            ),
            "output_tokens": attributes.get("gen_ai.usage.output_tokens", 0),
            "reasoning_output_tokens": attributes.get(
                "gen_ai.usage.reasoning.output_tokens"
            ),
            "metadata": _metadata(attributes.get("vercel.ai_gateway.tags")),
        }
    )
    # Vercel counts cached tokens apart from the input, and reasoning tokens apart from
    # the output.
    return request.model_copy(
        update={
            "input_tokens": request.input_tokens
            + (request.cache_read_input_tokens or 0)
            + (request.cache_write_input_tokens or 0),
            "output_tokens": request.output_tokens
            + (request.reasoning_output_tokens or 0),
        }
    )


def _metadata(tags: AttributeValue | None) -> dict[str, AttributeValue]:
    metadata: dict[str, AttributeValue] = {}
    for tag in _parse_tags(tags):
        key, _, value = tag.partition(":")
        metadata.setdefault(key, value or True)
    return metadata


def _parse_tags(value: AttributeValue | None) -> list[str]:
    if not isinstance(value, str):
        return []
    try:
        tags: Any = json.loads(value)
    except RecursionError:
        return []
    except ValueError:
        tags = value.split(",")
    if not isinstance(tags, list):
        return []
    return [tag for tag in tags if isinstance(tag, str)]
