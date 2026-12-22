import base64
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from google.protobuf import json_format
from google.protobuf.message import DecodeError
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)
from opentelemetry.proto.common.v1.common_pb2 import KeyValue

from polar.config import settings
from polar.exceptions import BadRequest, PolarError

type AttributeValue = str | int | float | bool

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class OTLPEncoding(StrEnum):
    json = "application/json"
    protobuf = "application/x-protobuf"

    @property
    def empty_response(self) -> bytes:
        return b"{}" if self == OTLPEncoding.json else b""


class OTLPExportTooLarge(PolarError):
    def __init__(self) -> None:
        limit = settings.API_MAX_REQUEST_BODY_SIZE
        super().__init__(f"The decompressed export exceeds {limit} bytes.", 413)


@dataclass(frozen=True)
class Span:
    trace_id: str
    id: str
    name: str
    kind: int
    service_name: str | None
    ended_at: datetime
    attributes: dict[str, AttributeValue]


def decompress(body: bytes) -> bytes:
    limit = settings.API_MAX_REQUEST_BODY_SIZE
    decompressor = zlib.decompressobj(wbits=zlib.MAX_WBITS | 16)
    try:
        decompressed = decompressor.decompress(body, limit + 1)
    except zlib.error as e:
        raise BadRequest("Invalid gzip body.") from e
    if len(decompressed) > limit:
        raise OTLPExportTooLarge()
    if not decompressor.eof:
        raise BadRequest("Invalid gzip body.")
    return decompressed


def decode_spans(body: bytes, encoding: OTLPEncoding) -> list[Span]:
    request = ExportTraceServiceRequest()
    try:
        if encoding == OTLPEncoding.json:
            json_format.Parse(body, request, ignore_unknown_fields=True)
        else:
            request.ParseFromString(body)
    except (json_format.ParseError, DecodeError, UnicodeDecodeError) as e:
        raise BadRequest("Invalid OTLP trace export request.") from e
    return list(_spans(request, encoding))


def _spans(
    request: ExportTraceServiceRequest, encoding: OTLPEncoding
) -> Iterator[Span]:
    for resource_spans in request.resource_spans:
        resource = _attributes(resource_spans.resource.attributes)
        service_name = resource.get("service.name")
        for scope_spans in resource_spans.scope_spans:
            for span in scope_spans.spans:
                yield Span(
                    trace_id=_hex_id(span.trace_id, encoding),
                    id=_hex_id(span.span_id, encoding),
                    name=span.name,
                    kind=span.kind,
                    service_name=service_name
                    if isinstance(service_name, str)
                    else None,
                    ended_at=_EPOCH
                    + timedelta(microseconds=span.end_time_unix_nano // 1000),
                    attributes=_attributes(span.attributes),
                )


def _hex_id(id: bytes, encoding: OTLPEncoding) -> str:
    # OTLP writes IDs as hex in JSON, but the protobuf parser reads JSON bytes as
    # base64. Encoding them back gives the original hex.
    if encoding == OTLPEncoding.json:
        return base64.b64encode(id).decode()
    return id.hex()


def _attributes(attributes: Iterator[KeyValue]) -> dict[str, AttributeValue]:
    values: dict[str, AttributeValue] = {}
    for attribute in attributes:
        match attribute.value.WhichOneof("value"):
            case "string_value":
                values[attribute.key] = attribute.value.string_value
            case "int_value":
                values[attribute.key] = attribute.value.int_value
            case "double_value":
                values[attribute.key] = attribute.value.double_value
            case "bool_value":
                values[attribute.key] = attribute.value.bool_value
    return values
