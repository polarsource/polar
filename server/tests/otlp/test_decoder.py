import json
from datetime import UTC, datetime
from typing import Any

import pytest
from google.protobuf import json_format
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)

from polar.exceptions import BadRequest
from polar.otlp.decoder import OTLPEncoding, Span, decode_spans

TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
SPAN_ID = "a3ce929d0e0e4736"


def payload(**span: Any) -> dict[str, Any]:
    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": "gateway"}}
                    ]
                },
                "scopeSpans": [
                    {
                        "spans": [
                            {
                                "traceId": TRACE_ID,
                                "spanId": SPAN_ID,
                                "name": "request",
                                "kind": 2,
                                "endTimeUnixNano": "1796163904689000000",
                                "attributes": [
                                    {"key": "text", "value": {"stringValue": "a"}},
                                    {"key": "empty", "value": {"stringValue": ""}},
                                    {"key": "number", "value": {"intValue": 13}},
                                    {"key": "digits", "value": {"intValue": "13"}},
                                    {"key": "ratio", "value": {"doubleValue": 8.85e-6}},
                                    {"key": "flag", "value": {"boolValue": False}},
                                    {"key": "list", "value": {"arrayValue": {}}},
                                    {"key": "none", "value": {}},
                                ],
                                **span,
                            }
                        ]
                    }
                ],
            }
        ]
    }


def as_json(payload: Any) -> bytes:
    return json.dumps(payload).encode()


SPAN = Span(
    trace_id=TRACE_ID,
    id=SPAN_ID,
    name="request",
    kind=2,
    service_name="gateway",
    ended_at=datetime(2026, 12, 1, 22, 25, 4, 689000, UTC),
    attributes={
        "text": "a",
        "empty": "",
        "number": 13,
        "digits": 13,
        "ratio": 8.85e-6,
        "flag": False,
    },
)


class TestDecodeSpans:
    def test_json(self) -> None:
        assert decode_spans(as_json(payload()), OTLPEncoding.json) == [SPAN]

    def test_protobuf(self) -> None:
        request = json_format.ParseDict(payload(), ExportTraceServiceRequest())
        [span] = request.resource_spans[0].scope_spans[0].spans
        span.trace_id = bytes.fromhex(TRACE_ID)
        span.span_id = bytes.fromhex(SPAN_ID)

        assert decode_spans(request.SerializeToString(), OTLPEncoding.protobuf) == [
            SPAN
        ]

    @pytest.mark.parametrize("encoding", OTLPEncoding)
    def test_empty_export(self, encoding: OTLPEncoding) -> None:
        body = b"{}" if encoding == OTLPEncoding.json else b""

        assert decode_spans(body, encoding) == []

    def test_ignores_unknown_fields(self) -> None:
        body = as_json(payload(somethingNew={"a": 1}))

        assert decode_spans(body, OTLPEncoding.json) == [SPAN]

    def test_kind_as_a_name(self) -> None:
        [span] = decode_spans(
            as_json(payload(kind="SPAN_KIND_CLIENT")), OTLPEncoding.json
        )

        assert span.kind == 3

    @pytest.mark.parametrize(
        ("body", "encoding"),
        [
            (b"", OTLPEncoding.json),
            (b"not json", OTLPEncoding.json),
            (b"\xff\xfe", OTLPEncoding.json),
            (b"null", OTLPEncoding.json),
            (b"1", OTLPEncoding.json),
            (b'{"resourceSpans": [null]}', OTLPEncoding.json),
            (b'{"resourceSpans": 1}', OTLPEncoding.json),
            (b'{"resourceSpans":' + b"[" * 100_000, OTLPEncoding.json),
            (b"not protobuf", OTLPEncoding.protobuf),
        ],
    )
    def test_rejects_a_malformed_body(
        self, body: bytes, encoding: OTLPEncoding
    ) -> None:
        with pytest.raises(BadRequest):
            decode_spans(body, encoding)
