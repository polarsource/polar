from collections import Counter

import anyio.to_thread
import structlog

from polar.auth.models import AuthSubject, Organization
from polar.event.schemas import EventsIngest
from polar.event.service import event as event_service
from polar.exceptions import PolarError, ResourceNotFound
from polar.kit.versioning import all_api_versions
from polar.logging import Logger
from polar.postgres import AsyncSession
from polar.redis import Redis

from .decoder import OTLPEncoding, decode_spans, decompress
from .mapper import MappedSpans, map_spans

log: Logger = structlog.get_logger()


class UnsupportedOTLPEncoding(PolarError):
    def __init__(self) -> None:
        super().__init__(
            "Send the export as application/json or application/x-protobuf, "
            "uncompressed or with gzip.",
            415,
        )


class OTLPIngestionUnavailable(PolarError):
    """OTLP exporters send an export again after a 503, but drop it after a 500."""

    def __init__(self) -> None:
        super().__init__("The export could not be ingested. Send it again later.", 503)


class OTLPService:
    async def ingest_traces(
        self,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        *,
        body: bytes,
        content_type: str | None,
        content_encoding: str | None,
    ) -> OTLPEncoding:
        organization = auth_subject.subject
        if not organization.is_trace_ingestion_enabled:
            raise ResourceNotFound()

        encoding, gzipped = self._get_encoding(content_type, content_encoding)
        try:
            # The endpoint isn't versioned, but the default version would still drop the
            # newer token counts from the events.
            with all_api_versions():
                mapped = await anyio.to_thread.run_sync(
                    self._map_body, body, encoding, gzipped
                )
                if mapped.events:
                    await event_service.ingest(
                        session,
                        auth_subject,
                        EventsIngest(events=[*mapped.events]),
                        redis=redis,
                    )
        except PolarError:
            raise
        except Exception as e:
            raise OTLPIngestionUnavailable() from e

        if mapped.skipped:
            log.info(
                "otlp.requests_skipped",
                organization_id=str(organization.id),
                reasons=Counter(skipped.reason.value for skipped in mapped.skipped),
                span_ids=[skipped.span_id for skipped in mapped.skipped[:10]],
            )
        return encoding

    def _map_body(
        self, body: bytes, encoding: OTLPEncoding, gzipped: bool
    ) -> MappedSpans:
        if gzipped:
            body = decompress(body)
        return map_spans(decode_spans(body, encoding))

    def _get_encoding(
        self, content_type: str | None, content_encoding: str | None
    ) -> tuple[OTLPEncoding, bool]:
        media_type = (content_type or "").partition(";")[0].strip().lower()
        compression = (content_encoding or "identity").strip().lower()
        if media_type not in OTLPEncoding or compression not in ("identity", "gzip"):
            raise UnsupportedOTLPEncoding()
        return OTLPEncoding(media_type), compression == "gzip"


otlp = OTLPService()
