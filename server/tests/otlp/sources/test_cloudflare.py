from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from polar.otlp.mapper import MappedSpans, SkipReason
from tests.otlp.helpers import (
    load,
    map_event,
    map_payload,
    metadata,
    skip_reasons,
    with_attributes,
)

TRACE_ID = "5f0c1d2e3a4b59687786a5b4c3d2e1f0"
SPAN_ID = "1a2b3c4d5e6f7081"


def request_with(attributes: dict[str, dict[str, Any] | None]) -> Any:
    return with_attributes(load("cloudflare/request"), attributes)


class TestMapSpan:
    def test_request(self) -> None:
        event = map_event(load("cloudflare/request"))

        assert event.name == "chat_message"
        assert event.timestamp == datetime(2026, 12, 1, 22, 25, 4, 689000, UTC)
        assert event.external_id == f"cloudflare:{TRACE_ID}:{SPAN_ID}"
        assert event.external_customer_id == "customer_123"
        assert event.organization_id is None
        assert metadata(event) == {
            "gateway": "cloudflare",
            "_cost": {"amount": Decimal("0.0025"), "currency": "usd"},
            "_llm": {
                "vendor": "internal-workers-ai",
                "model": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
                "prompt": None,
                "response": None,
                "input_tokens": 40,
                "uncached_input_tokens": 40,
                "output_tokens": 6,
                "total_tokens": 46,
            },
            "feature": "chat",
        }

    def test_ignores_other_spans(self) -> None:
        payload = load("cloudflare/request")
        payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["name"] = "chat"

        assert map_payload(payload) == MappedSpans([], [])

    def test_skips_a_request_without_a_span_id(self) -> None:
        payload = load("cloudflare/request")
        del payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["spanId"]

        assert skip_reasons(payload) == [SkipReason.no_id]

    def test_documented_attribute_names(self) -> None:
        event = map_event(
            request_with(
                {
                    "gen_ai.provider.name": None,
                    "gen_ai.input.messages": None,
                    "gen_ai.output.messages": None,
                    "gen_ai.model.provider": {"stringValue": "openai"},
                    "gen_ai.prompt_json": {"stringValue": "Name a color."},
                    "gen_ai.completion_json": {"stringValue": "Teal"},
                    "cf.user_id": {"stringValue": "access_user"},
                }
            )
        )

        assert metadata(event)["_llm"]["vendor"] == "openai"
        assert metadata(event).keys() == {"gateway", "_cost", "_llm", "feature"}
