import json
from decimal import Decimal
from typing import Any

from ..decoder import AttributeValue, Span
from .base import Gateway, GatewayRequest

_METADATA_PREFIX = "trace.metadata."
_GENERATION_PREFIX = f"{_METADATA_PREFIX}openrouter_generation."
_PROVIDER_RESPONSES = "provider_responses"
_RESERVED_PREFIXES = (
    "openrouter.",
    "openrouter_generation.",
    "openrouter_cost_allocation.",
)


def map_span(span: Span) -> GatewayRequest | None:
    attributes = span.attributes
    generation_id = attributes.get("gen_ai.response.id")
    # The spans inside a request add a suffix to its ID, like `gen-…:attempt-0`.
    if (
        span.service_name != "openrouter"
        or not isinstance(generation_id, str)
        or not generation_id.startswith("gen-")
        or ":" in generation_id
    ):
        return None

    model = attributes.get("gen_ai.response.model") or attributes.get(
        "gen_ai.request.model"
    )
    return GatewayRequest.model_validate(
        {
            "gateway": Gateway.openrouter,
            "id": generation_id,
            "timestamp": span.ended_at,
            "external_customer_id": attributes.get("user.id"),
            "cost": _upstream_cost(attributes)
            if _is_byok(attributes)
            else attributes.get("gen_ai.usage.total_cost"),
            "vendor": _vendor(attributes.get("gen_ai.provider.name"), model),
            "model": model,
            "input_tokens": attributes.get("gen_ai.usage.input_tokens", 0),
            "cache_read_input_tokens": attributes.get(
                "gen_ai.usage.input_tokens.cached"
            ),
            "cache_write_input_tokens": attributes.get(
                "gen_ai.usage.input_tokens.cache_write"
            ),
            "cache_write_1h_input_tokens": attributes.get(
                "gen_ai.usage.input_tokens.cache_write_1h"
            ),
            "output_tokens": attributes.get("gen_ai.usage.output_tokens", 0),
            "reasoning_output_tokens": attributes.get(
                "gen_ai.usage.output_tokens.reasoning"
            ),
            "metadata": _metadata(attributes),
        }
    )


def _vendor(
    provider: AttributeValue | None, model: AttributeValue | None
) -> AttributeValue | None:
    if provider and provider != "unknown":
        return provider
    author, separator, _ = str(model).partition("/")
    return author if separator else None


def _is_byok(attributes: dict[str, AttributeValue]) -> bool:
    is_byok = attributes.get(f"{_GENERATION_PREFIX}is_byok")
    if is_byok is not None:
        return is_byok is True
    try:
        responses: Any = json.loads(
            str(attributes.get(f"{_METADATA_PREFIX}{_PROVIDER_RESPONSES}"))
        )
    except ValueError, RecursionError:
        return False
    return (
        isinstance(responses, list)
        and bool(responses)
        and isinstance(responses[-1], dict)
        and responses[-1].get("is_byok") is True
    )


def _upstream_cost(
    attributes: dict[str, AttributeValue],
) -> AttributeValue | Decimal | None:
    """With the merchant's own provider key, the total is only OpenRouter's fee."""
    for key in ("usage_upstream", "byok_usage_inference"):
        cost = attributes.get(f"{_GENERATION_PREFIX}{key}")
        if cost is not None:
            return cost
    costs = [
        Decimal(str(attributes[key]))
        for key in ("gen_ai.usage.input_cost", "gen_ai.usage.output_cost")
        if key in attributes
    ]
    return sum(costs, Decimal()) if costs else None


def _metadata(attributes: dict[str, AttributeValue]) -> dict[str, AttributeValue]:
    return {
        name: value
        for key, value in attributes.items()
        if key.startswith(_METADATA_PREFIX)
        and (name := key.removeprefix(_METADATA_PREFIX)) != _PROVIDER_RESPONSES
        and not name.startswith(_RESERVED_PREFIXES)
    }
