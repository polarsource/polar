import json
from pathlib import Path
from typing import Any

from polar.event.schemas import EventCreateExternalCustomer
from polar.otlp.decoder import OTLPEncoding, decode_spans
from polar.otlp.mapper import MappedSpans, SkipReason, map_spans

TESTDATA = Path(__file__).parent / "testdata"


def load(name: str) -> Any:
    return json.loads((TESTDATA / f"{name}.json").read_text())


def with_attributes(
    payload: Any, attributes: dict[str, dict[str, Any] | None], *, span: int = 0
) -> Any:
    target = payload["resourceSpans"][0]["scopeSpans"][0]["spans"][span]
    target["attributes"] = [
        attribute
        for attribute in target["attributes"]
        if attribute["key"] not in attributes
    ] + [
        {"key": key, "value": value}
        for key, value in attributes.items()
        if value is not None
    ]
    return payload


def map_payload(payload: Any) -> MappedSpans:
    return map_spans(decode_spans(json.dumps(payload).encode(), OTLPEncoding.json))


def map_event(payload: Any) -> EventCreateExternalCustomer:
    result = map_payload(payload)
    assert result.skipped == []
    [event] = result.events
    return event


def metadata(event: EventCreateExternalCustomer) -> dict[str, Any]:
    return dict(event.metadata)


def skip_reasons(payload: Any) -> list[SkipReason]:
    result = map_payload(payload)
    assert result.events == []
    return [skipped.reason for skipped in result.skipped]
