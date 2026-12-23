import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from polar.otlp.mapper import MappedSpans
from tests.otlp.helpers import (
    load,
    map_event,
    map_payload,
    metadata,
    with_attributes,
)

GENERATION_ID = "gen-1787971242-AAAAexampleAAAAexamp"
GENERATION = "trace.metadata.openrouter_generation"


def request_with(attributes: dict[str, dict[str, Any] | None]) -> Any:
    return with_attributes(load("openrouter/request"), attributes)


def provider_responses(*is_byok: bool) -> dict[str, Any]:
    return {"stringValue": json.dumps([{"is_byok": value} for value in is_byok])}


class TestMapSpan:
    def test_request(self) -> None:
        event = map_event(load("openrouter/request"))

        assert event.name == "chat_completion"
        assert event.timestamp == datetime(2026, 8, 29, 2, 40, 42, 900000, UTC)
        assert event.external_id == f"openrouter:{GENERATION_ID}"
        assert event.external_customer_id == "cust_ext_123"
        assert event.organization_id is None
        assert metadata(event) == {
            "gateway": "openrouter",
            "_cost": {"amount": Decimal("0.0435"), "currency": "usd"},
            "_llm": {
                "vendor": "openai",
                "model": "openai/gpt-5.4-nano",
                "prompt": None,
                "response": None,
                "input_tokens": 1200,
                "uncached_input_tokens": 200,
                "cache_read_input_tokens": 1000,
                "output_tokens": 300,
                "reasoning_output_tokens": 120,
                "total_tokens": 1500,
            },
            "feature": "support",
        }

    def test_ignores_child_spans(self) -> None:
        payload = load("openrouter/request")
        del payload["resourceSpans"][0]
        assert map_payload(payload) == MappedSpans([], [])

        payload = request_with(
            {"gen_ai.response.id": {"stringValue": f"{GENERATION_ID}:generation"}}
        )
        assert map_payload(payload) == MappedSpans([], [])

    def test_ignores_the_sample_trace(self) -> None:
        payload = request_with({"gen_ai.response.id": None})

        assert map_payload(payload) == MappedSpans([], [])

    def test_ignores_other_services(self) -> None:
        payload = load("openrouter/request")
        payload["resourceSpans"][0]["resource"]["attributes"] = [
            {"key": "service.name", "value": {"stringValue": "my-app"}}
        ]

        assert map_payload(payload) == MappedSpans([], [])

    def test_ignores_openrouter_metadata(self) -> None:
        event = map_event(
            request_with(
                {
                    f"{GENERATION}.request_id": {"stringValue": "req_123"},
                    "trace.metadata.openrouter_cost_allocation.total": {
                        "stringValue": "0.1"
                    },
                    "trace.metadata.step": {"intValue": 3},
                }
            )
        )

        assert metadata(event).keys() == {
            "gateway",
            "_cost",
            "_llm",
            "feature",
            "step",
        }

    def test_cache_writes(self) -> None:
        event = map_event(
            request_with(
                {
                    "gen_ai.usage.input_tokens.cache_write": {"intValue": 150},
                    "gen_ai.usage.input_tokens.cache_write_1h": {"intValue": 100},
                }
            )
        )

        llm = metadata(event)["_llm"]
        assert llm["cache_write_input_tokens"] == 150
        assert llm["cache_write_1h_input_tokens"] == 100
        assert llm["uncached_input_tokens"] == 50

    def test_vendor_and_model_fallbacks(self) -> None:
        event = map_event(
            request_with(
                {
                    "gen_ai.provider.name": {"stringValue": "unknown"},
                    "gen_ai.response.model": None,
                    "gen_ai.request.model": {
                        "stringValue": "anthropic/claude-sonnet-5.6"
                    },
                }
            )
        )

        llm = metadata(event)["_llm"]
        assert llm["vendor"] == "anthropic"
        assert llm["model"] == "anthropic/claude-sonnet-5.6"

    @pytest.mark.parametrize(
        ("attributes", "expected"),
        [
            pytest.param(
                {
                    f"{GENERATION}.is_byok": {"boolValue": True},
                    f"{GENERATION}.usage_upstream": {"doubleValue": 0},
                    f"{GENERATION}.byok_usage_inference": {"doubleValue": 0.02},
                },
                Decimal(2),
                id="byok inference",
            ),
            pytest.param(
                {
                    "trace.metadata.provider_responses": provider_responses(
                        False, True
                    ),
                    "gen_ai.usage.input_cost": {"doubleValue": 0.1},
                    "gen_ai.usage.output_cost": {"doubleValue": 0.2},
                },
                Decimal(30),
                id="input and output cost",
            ),
            pytest.param(
                {"trace.metadata.provider_responses": provider_responses(True, False)},
                Decimal("0.001"),
                id="last attempt not byok",
            ),
            *(
                pytest.param(
                    {"trace.metadata.provider_responses": {"stringValue": value}},
                    Decimal("0.001"),
                    id=f"provider responses {value}",
                )
                for value in ("[{", "[]")
            ),
        ],
    )
    def test_byok_uses_the_upstream_cost(
        self, attributes: dict[str, dict[str, Any] | None], expected: Decimal
    ) -> None:
        payload = request_with(attributes)
        fee = {"doubleValue": 0.00001}

        event = map_event(with_attributes(payload, {"gen_ai.usage.total_cost": fee}))

        assert metadata(event)["_cost"]["amount"] == expected
