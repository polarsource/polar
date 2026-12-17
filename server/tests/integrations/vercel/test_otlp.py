import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from polar.event.schemas import EventCreateExternalCustomer
from polar.integrations.vercel.otlp import (
    MappedTraces,
    SkippedRequest,
    SkipReason,
    map_traces,
)

TESTDATA = Path(__file__).parent / "testdata"
GENERATION_ID = "gen_01M8SVC8MS6ADRV1Y44RSG88HQ"


def load(name: str) -> Any:
    return json.loads((TESTDATA / f"{name}.json").read_text())


def request_with(attributes: dict[str, dict[str, Any] | None]) -> Any:
    payload = load("user_and_tags.request")
    span = payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    span["attributes"] = [
        attribute
        for attribute in span["attributes"]
        if attribute["key"] not in attributes
    ] + [
        {"key": key, "value": value}
        for key, value in attributes.items()
        if value is not None
    ]
    return payload


def metadata(event: EventCreateExternalCustomer) -> dict[str, Any]:
    return dict(event.metadata)


def skipped(reason: SkipReason) -> MappedTraces:
    return MappedTraces(events=[], skipped=[SkippedRequest(reason, GENERATION_ID)])


class TestMapTraces:
    def test_maps_a_request(self) -> None:
        result = map_traces(load("user_and_tags.request"))

        assert result.skipped == []
        [event] = result.events
        assert event.name == "vercel_ai_gateway_usage"
        assert event.timestamp == datetime(2026, 12, 1, 22, 25, 4, 689000, UTC)
        assert event.external_id == f"vercel_ai_gateway:{GENERATION_ID}"
        assert event.external_customer_id == "customer_123"
        assert event.organization_id is None
        assert metadata(event) == {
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
            "operation": "chat",
            "requested_model": "openai/gpt-5.4-nano",
            "credential_type": "system",
            "status_code": 200,
            "api_key_name": "example-key",
            "environment": "production",
            "feature": "chat",
            "env": "development",
        }

    def test_one_event_per_request_next_to_its_attempts(self) -> None:
        payload = load("user_and_tags.request")
        payload["resourceSpans"] += load("user_and_tags.attempts")["resourceSpans"]

        result = map_traces(payload)

        assert result.skipped == []
        assert [event.external_id for event in result.events] == [
            f"vercel_ai_gateway:{GENERATION_ID}"
        ]

    def test_ignores_attempt_spans(self) -> None:
        assert map_traces(load("user_and_tags.attempts")) == MappedTraces([], [])

    def test_ignores_the_drain_test_delivery(self) -> None:
        assert map_traces(load("drain_test_delivery")) == MappedTraces([], [])

    def test_maps_every_request_in_a_delivery(self) -> None:
        payload = load("user_and_tags.request")
        payload["resourceSpans"] += load("plain.request")["resourceSpans"]
        payload["resourceSpans"] += request_with(
            {
                "vercel.ai_gateway.generation.id": {
                    "stringValue": "gen_01M8SVCBBNYX9P3W234JGW7RMA"
                }
            }
        )["resourceSpans"]

        result = map_traces(payload)

        assert [event.external_id for event in result.events] == [
            f"vercel_ai_gateway:{GENERATION_ID}",
            "vercel_ai_gateway:gen_01M8SVCBBNYX9P3W234JGW7RMA",
        ]
        assert result.skipped == [
            SkippedRequest(SkipReason.no_user, "gen_01M8SVC75R316A3X2X8XRC5TA5")
        ]

    def test_skips_a_request_without_a_user(self) -> None:
        assert map_traces(request_with({"vercel.ai_gateway.user.id": None})) == skipped(
            SkipReason.no_user
        )

    def test_skips_a_request_without_a_generation_id(self) -> None:
        result = map_traces(request_with({"vercel.ai_gateway.generation.id": None}))

        assert result == MappedTraces(
            [], [SkippedRequest(SkipReason.no_generation_id, None)]
        )

    def test_skips_a_cost_that_is_not_in_usd(self) -> None:
        assert map_traces(
            request_with({"vercel.ai_gateway.cost.currency": {"stringValue": "EUR"}})
        ) == skipped(SkipReason.unsupported_currency)

    @pytest.mark.parametrize("cost", ["not a number", "NaN", "1000", "1e400"])
    def test_skips_a_cost_polar_cannot_store(self, cost: str) -> None:
        assert map_traces(
            request_with({"vercel.ai_gateway.cost.total": {"stringValue": cost}})
        ) == skipped(SkipReason.invalid)

    def test_skips_an_attribute_of_the_wrong_type(self) -> None:
        result = map_traces(
            request_with({"gen_ai.usage.input_tokens": {"stringValue": "many"}})
        )

        assert result == MappedTraces([], [SkippedRequest(SkipReason.invalid, None)])

    def test_maps_a_request_without_a_cost(self) -> None:
        [event] = map_traces(
            request_with({"vercel.ai_gateway.cost.total": None})
        ).events

        assert "_cost" not in metadata(event)

    def test_byok_uses_the_market_cost(self) -> None:
        [event] = map_traces(
            request_with(
                {
                    "vercel.ai_gateway.credential.type": {"stringValue": "byok"},
                    "vercel.ai_gateway.cost.total": {"stringValue": "0"},
                    "vercel.ai_gateway.cost.market": {"stringValue": "0.0125"},
                }
            )
        ).events

        assert metadata(event)["_cost"] == {
            "amount": Decimal("1.25"),
            "currency": "usd",
        }

    def test_a_tag_cannot_replace_a_field(self) -> None:
        tags = ["status_code:500", "_cost:0", "_llm:none", ":empty", "plan:pro"]
        [event] = map_traces(
            request_with({"vercel.ai_gateway.tags": {"stringValue": json.dumps(tags)}})
        ).events

        assert metadata(event)["status_code"] == 200
        assert metadata(event)["_cost"]["amount"] == Decimal("0.000885")
        assert metadata(event)["_llm"]["vendor"] == "openai"
        assert metadata(event)["plan"] == "pro"

    def test_reads_comma_separated_tags(self) -> None:
        [event] = map_traces(
            request_with(
                {
                    "vercel.ai_gateway.tags": {
                        "stringValue": "feature:search,plan:pro,untagged"
                    }
                }
            )
        ).events

        assert metadata(event)["feature"] == "search"
        assert metadata(event)["plan"] == "pro"
        assert metadata(event)["untagged"] is True

    def test_drops_a_tag_polar_cannot_store(self) -> None:
        tags = [f"note:{'x' * 501}", "plan:pro"]
        [event] = map_traces(
            request_with({"vercel.ai_gateway.tags": {"stringValue": json.dumps(tags)}})
        ).events

        assert "note" not in metadata(event)
        assert metadata(event)["plan"] == "pro"

    def test_reads_integers_sent_as_strings(self) -> None:
        [event] = map_traces(
            request_with({"gen_ai.usage.input_tokens": {"intValue": "1200"}})
        ).events

        assert metadata(event)["_llm"]["input_tokens"] == 1200
        assert metadata(event)["_llm"]["total_tokens"] == 1205

    def test_splits_input_tokens_by_cache_use(self) -> None:
        [event] = map_traces(
            request_with(
                {
                    "gen_ai.usage.input_tokens": {"intValue": 100},
                    "gen_ai.usage.cache_read.input_tokens": {"intValue": 60},
                    "gen_ai.usage.cache_creation.input_tokens": {"intValue": 10},
                }
            )
        ).events

        llm = metadata(event)["_llm"]
        assert llm["uncached_input_tokens"] == 30
        assert llm["cache_read_input_tokens"] == 60
        assert llm["cache_write_input_tokens"] == 10

    def test_leaves_out_token_counts_vercel_does_not_report(self) -> None:
        [event] = map_traces(
            request_with(
                {
                    "gen_ai.usage.cache_read.input_tokens": None,
                    "gen_ai.usage.cache_creation.input_tokens": None,
                    "gen_ai.usage.reasoning.output_tokens": None,
                }
            )
        ).events

        llm = metadata(event)["_llm"]
        assert llm["uncached_input_tokens"] == 13
        assert "cache_read_input_tokens" not in llm
        assert "cache_write_input_tokens" not in llm
        assert "reasoning_output_tokens" not in llm

    def test_maps_a_request_without_a_provider(self) -> None:
        [event] = map_traces(request_with({"gen_ai.provider.name": None})).events

        assert "_llm" not in metadata(event)

    def test_ignores_spans_from_other_services(self) -> None:
        payload = load("user_and_tags.request")
        payload["resourceSpans"][0]["resource"]["attributes"][0]["value"] = {
            "stringValue": "vercel.serverless-runtime"
        }

        assert map_traces(payload) == MappedTraces([], [])

    def test_maps_an_empty_delivery(self) -> None:
        assert map_traces({}) == MappedTraces([], [])

    @pytest.mark.parametrize(
        "payload",
        [
            None,
            [],
            "{}",
            {"resourceSpans": None},
            {"resourceSpans": [None]},
            {"resourceSpans": [{"scopeSpans": [{"spans": [{"kind": 2}]}]}]},
            {
                "resourceSpans": [
                    {"resource": {"attributes": [{"key": "service.name"}]}}
                ]
            },
        ],
    )
    def test_rejects_a_malformed_delivery(self, payload: Any) -> None:
        with pytest.raises(ValidationError):
            map_traces(payload)
