from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from pytest_mock import MockerFixture

from polar.event.schemas import EventCreateExternalCustomer
from polar.otlp.decoder import Span
from polar.otlp.mapper import (
    DEFAULT_EVENT_NAME,
    MappedSpans,
    SkippedRequest,
    SkipReason,
    map_spans,
)
from polar.otlp.sources.base import Gateway, GatewayRequest
from tests.otlp.helpers import load, map_payload, metadata, with_attributes

SPAN = Span(
    trace_id="4bf92f3577b34da6a3ce929d0e0e4736",
    id="a3ce929d0e0e4736",
    name="request",
    kind=2,
    service_name="gateway",
    ended_at=datetime(2026, 12, 1, tzinfo=UTC),
    attributes={},
)


@pytest.fixture
def map_request(mocker: MockerFixture) -> Any:
    def map_request(**kwargs: Any) -> MappedSpans:
        request: dict[str, Any] = {
            "gateway": Gateway.vercel,
            "id": "request_id",
            "timestamp": SPAN.ended_at,
            "external_customer_id": "customer_123",
            "cost": "0.01",
            "vendor": "openai",
            "model": "gpt",
            "input_tokens": 100,
            "output_tokens": 20,
            **kwargs,
        }
        mocker.patch(
            "polar.otlp.mapper._SOURCES",
            (lambda span: None, lambda span: GatewayRequest.model_validate(request)),
        )
        return map_spans([SPAN])

    return map_request


def one(result: MappedSpans) -> EventCreateExternalCustomer:
    assert result.skipped == []
    [event] = result.events
    return event


def skipped(reason: SkipReason) -> MappedSpans:
    return MappedSpans([], [SkippedRequest(reason, SPAN.trace_id, SPAN.id)])


class TestMapSpans:
    def test_ignores_an_unknown_source(self) -> None:
        assert map_spans([SPAN]) == MappedSpans([], [])

    def test_maps_the_other_requests_next_to_a_skipped_one(self) -> None:
        payload = with_attributes(
            load("vercel/user_and_tags.request"), {"vercel.ai_gateway.user.id": None}
        )
        payload["resourceSpans"] += with_attributes(
            load("vercel/user_and_tags.request"),
            {"gen_ai.usage.input_tokens": {"stringValue": "many"}},
        )["resourceSpans"]
        payload["resourceSpans"] += load("vercel/user_and_tags.request")[
            "resourceSpans"
        ]

        result = map_payload(payload)

        assert len(result.events) == 1
        assert [skipped.reason for skipped in result.skipped] == [
            SkipReason.no_customer,
            SkipReason.invalid,
        ]

    @pytest.mark.parametrize("cost", [None, "0"])
    def test_skips_a_request_without_usage(self, cost: Any, map_request: Any) -> None:
        result = map_request(input_tokens=0, output_tokens=0, cost=cost)

        assert result == skipped(SkipReason.no_usage)

    def test_keeps_a_request_with_only_a_cost(self, map_request: Any) -> None:
        event = one(map_request(input_tokens=0, output_tokens=0))

        assert metadata(event)["_cost"]["amount"] == Decimal(1)
        assert "_llm" not in metadata(event)

    def test_keeps_a_request_without_a_cost(self, map_request: Any) -> None:
        event = one(map_request(cost=None, cost_currency="EUR"))

        assert "_cost" not in metadata(event)
        assert metadata(event)["_llm"]["total_tokens"] == 120

    @pytest.mark.parametrize(
        "cost", ["not a number", "NaN", "Infinity", "1000", "1e400", "-0.01"]
    )
    def test_skips_a_cost_polar_cannot_store(self, cost: str, map_request: Any) -> None:
        assert map_request(cost=cost) == skipped(SkipReason.invalid)

    @pytest.mark.parametrize("cost", ["8.85e-06", 8.85e-06])
    def test_reads_a_cost_as_text_or_as_a_number(
        self, cost: Any, map_request: Any
    ) -> None:
        assert metadata(one(map_request(cost=cost)))["_cost"]["amount"] == Decimal(
            "0.000885"
        )

    def test_splits_input_tokens_by_cache_use(self, map_request: Any) -> None:
        event = one(
            map_request(
                cache_read_input_tokens=60,
                cache_write_input_tokens=10,
                cache_write_1h_input_tokens=4,
            )
        )

        llm = metadata(event)["_llm"]
        assert llm["input_tokens"] == 100
        assert llm["uncached_input_tokens"] == 30
        assert llm["cache_read_input_tokens"] == 60
        assert llm["cache_write_input_tokens"] == 10
        assert llm["cache_write_1h_input_tokens"] == 4

    def test_leaves_out_token_counts_that_are_not_reported(
        self, map_request: Any
    ) -> None:
        assert metadata(one(map_request()))["_llm"].keys() == {
            "vendor",
            "model",
            "prompt",
            "response",
            "input_tokens",
            "uncached_input_tokens",
            "output_tokens",
            "total_tokens",
        }

    def test_custom_metadata_cannot_replace_a_field(self, map_request: Any) -> None:
        event = one(
            map_request(
                metadata={
                    "gateway": "other",
                    "_cost": 0,
                    "_llm": "none",
                    "": "empty",
                    "note": "x" * 501,
                    "plan": "pro",
                    "seats": 3,
                    "beta": True,
                    "polar_other": "kept",
                }
            )
        )

        assert metadata(event)["gateway"] == "vercel"
        assert metadata(event)["_cost"]["amount"] == Decimal(1)
        assert metadata(event)["_llm"]["vendor"] == "openai"
        assert {
            key: value
            for key, value in metadata(event).items()
            if key not in ("gateway", "_cost", "_llm")
        } == {"plan": "pro", "seats": 3, "beta": True, "polar_other": "kept"}

    def test_polar_keys(self, map_request: Any) -> None:
        event = one(
            map_request(
                metadata={"polar_event_name": "chat", "polar_external_customer_id": 42}
            )
        )

        assert event.name == "chat"
        assert event.external_customer_id == "42"
        assert event.external_id == "vercel:request_id"
        assert not [key for key in metadata(event) if key.startswith("polar_")]

    @pytest.mark.parametrize("name", ["", "  ", "x" * 129, True, 1.5])
    def test_invalid_name(self, name: Any, map_request: Any) -> None:
        event = one(map_request(metadata={"polar_event_name": name}))

        assert event.name == DEFAULT_EVENT_NAME
        assert "polar_event_name" not in metadata(event)

    @pytest.mark.parametrize("customer", [42, " 42 "])
    def test_reads_the_gateway_customer_as_text(
        self, customer: Any, map_request: Any
    ) -> None:
        event = one(map_request(external_customer_id=customer))

        assert event.external_customer_id == "42"

    @pytest.mark.parametrize("customer", ["", "  ", True])
    def test_invalid_customer(self, customer: Any, map_request: Any) -> None:
        metadata = {"polar_external_customer_id": customer}

        event = one(map_request(metadata=metadata))
        assert event.external_customer_id == "customer_123"

        for gateway_customer in (None, customer):
            result = map_request(
                metadata=metadata, external_customer_id=gateway_customer
            )
            assert result == skipped(SkipReason.no_customer)
