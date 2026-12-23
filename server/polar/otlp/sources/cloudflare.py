from ..decoder import Span
from .base import Gateway, GatewayRequest


def map_span(span: Span) -> GatewayRequest | None:
    if span.name != "cf.aig.request":
        return None
    attributes = span.attributes
    return GatewayRequest.model_validate(
        {
            "gateway": Gateway.cloudflare,
            # The caller can reuse a trace ID across requests.
            "id": f"{span.trace_id}:{span.id}" if span.id else None,
            "timestamp": span.ended_at,
            "external_customer_id": None,
            "cost": attributes.get("gen_ai.usage.cost"),
            "vendor": attributes.get("gen_ai.provider.name")
            or attributes.get("gen_ai.model.provider"),
            "model": attributes.get("gen_ai.request.model"),
            "input_tokens": attributes.get("gen_ai.usage.input_tokens", 0),
            "output_tokens": attributes.get("gen_ai.usage.output_tokens", 0),
            # Caller metadata has no prefix. Prompts and completions are `gen_ai.*`,
            # and Cloudflare adds its own metadata as `cf.*`.
            "metadata": {
                key: value
                for key, value in attributes.items()
                if not key.startswith(("gen_ai.", "cf."))
            },
        }
    )
