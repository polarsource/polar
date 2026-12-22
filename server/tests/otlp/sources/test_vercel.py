import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from polar.otlp.mapper import MappedSpans, SkipReason
from tests.otlp.helpers import (
    load,
    map_event,
    map_payload,
    metadata,
    skip_reasons,
    with_attributes,
)

GENERATION_ID = "gen_01M8SVC8MS6ADRV1Y44RSG88HQ"


def request_with(attributes: dict[str, dict[str, Any] | None]) -> Any:
    return with_attributes(load("vercel/user_and_tags.request"), attributes)


class TestMapSpan:
    def test_request(self) -> None:
        event = map_event(load("vercel/user_and_tags.request"))

        assert event.name == "ai_gateway_usage"
        assert event.timestamp == datetime(2026, 12, 1, 22, 25, 4, 689000, UTC)
        assert event.external_id == f"vercel:{GENERATION_ID}"
        assert event.external_customer_id == "customer_123"
        assert event.organization_id is None
        assert metadata(event) == {
            "gateway": "vercel",
            "_cost": {"amount": Decimal("0.000885"), "currency": "usd"},
            "_llm": {
                "vendor": "openai",
                "model": "openai/gpt-5.4-nano",
                "prompt": None,
                "response": None,
                "input_tokens": 13,
                "uncached_input_tokens": 13,
                "cache_read_input_tokens": 0,
                "cache_write_input_tokens": 0,
                "output_tokens": 5,
                "reasoning_output_tokens": 0,
                "total_tokens": 18,
            },
            "feature": "chat",
            "env": "development",
        }

    def test_ignores_attempts(self) -> None:
        payload = load("vercel/user_and_tags.request")
        payload["resourceSpans"] += load("vercel/user_and_tags.attempts")[
            "resourceSpans"
        ]

        assert map_event(payload).external_id == f"vercel:{GENERATION_ID}"

    def test_ignores_the_drain_test_delivery(self) -> None:
        assert map_payload(load("vercel/drain_test_delivery")) == MappedSpans([], [])

    def test_ignores_other_spans(self) -> None:
        payload = load("vercel/user_and_tags.request")
        payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["attributes"] = [
            {"key": "http.route", "value": {"stringValue": "/api/chat"}}
        ]

        assert map_payload(payload) == MappedSpans([], [])

    def test_skips_a_request_without_a_user(self) -> None:
        assert skip_reasons(load("vercel/plain.request")) == [SkipReason.no_customer]

    def test_skips_a_request_without_a_generation_id(self) -> None:
        payload = request_with({"vercel.ai_gateway.generation.id": None})

        assert skip_reasons(payload) == [SkipReason.no_id]

    def test_skips_a_cost_that_is_not_in_usd(self) -> None:
        payload = request_with(
            {"vercel.ai_gateway.cost.currency": {"stringValue": "EUR"}}
        )

        assert skip_reasons(payload) == [SkipReason.unsupported_currency]

    def test_adds_cached_and_reasoning_tokens_to_the_totals(self) -> None:
        event = map_event(
            request_with(
                {
                    "gen_ai.usage.input_tokens": {"intValue": 130},
                    "gen_ai.usage.cache_read.input_tokens": {"intValue": 2688},
                    "gen_ai.usage.cache_creation.input_tokens": {"intValue": 40},
                    "gen_ai.usage.output_tokens": {"intValue": 7},
                    "gen_ai.usage.reasoning.output_tokens": {"intValue": 205},
                }
            )
        )

        llm = metadata(event)["_llm"]
        assert llm["input_tokens"] == 2858
        assert llm["uncached_input_tokens"] == 130
        assert llm["output_tokens"] == 212
        assert llm["reasoning_output_tokens"] == 205
        assert llm["total_tokens"] == 3070

    def test_byok_uses_the_market_cost(self) -> None:
        event = map_event(
            request_with(
                {
                    "vercel.ai_gateway.credential.type": {"stringValue": "byok"},
                    "vercel.ai_gateway.cost.total": {"stringValue": "0"},
                    "vercel.ai_gateway.cost.market": {"stringValue": "0.0125"},
                }
            )
        )

        assert metadata(event)["_cost"]["amount"] == Decimal("1.25")

    @pytest.mark.parametrize(
        ("tags", "expected"),
        [
            pytest.param(
                json.dumps(["feature:search", "url:https://a.b", "untagged"]),
                {"feature": "search", "url": "https://a.b", "untagged": True},
                id="json array",
            ),
            pytest.param(
                "feature:search,plan:pro",
                {"feature": "search", "plan": "pro"},
                id="comma separated",
            ),
            pytest.param('{"feature": "search"}', {}, id="not a list"),
            pytest.param('[1, "plan:pro"]', {"plan": "pro"}, id="not only strings"),
        ],
    )
    def test_tags(self, tags: str, expected: dict[str, Any]) -> None:
        event = map_event(
            request_with({"vercel.ai_gateway.tags": {"stringValue": tags}})
        )

        assert {
            key: value
            for key, value in metadata(event).items()
            if key not in ("gateway", "_cost", "_llm")
        } == expected

    def test_polar_tags(self) -> None:
        tags = ["polar_event_name:chat_message", "polar_external_customer_id:org:42"]
        event = map_event(
            request_with({"vercel.ai_gateway.tags": {"stringValue": json.dumps(tags)}})
        )

        assert event.name == "chat_message"
        assert event.external_customer_id == "org:42"
