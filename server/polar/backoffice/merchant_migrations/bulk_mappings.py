from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from starlette.datastructures import FormData, UploadFile
from tagflow import tag, text

from polar.config import settings
from polar.merchant_migration.cards import PaymentMethodMappingCSVError
from polar.merchant_migration.service import (
    PaymentMethodMappingCandidate,
    PaymentMethodMappingMatch,
)
from polar.merchant_migration.service import (
    merchant_migration as merchant_migration_service,
)
from polar.postgres import AsyncSession

from ..components import alert

PAYMENT_METHOD_MAPPING_MAX_BYTES = settings.API_MAX_REQUEST_BODY_SIZE
FILES_FIELD = "payment_method_mappings"


async def read_payment_method_mapping(file: UploadFile) -> bytes:
    contents = await file.read(PAYMENT_METHOD_MAPPING_MAX_BYTES + 1)
    if len(contents) > PAYMENT_METHOD_MAPPING_MAX_BYTES:
        raise PaymentMethodMappingCSVError(
            "The payment method mapping CSV is larger than "
            f"{PAYMENT_METHOD_MAPPING_MAX_BYTES // (1024 * 1024)} MB."
        )
    return contents


@dataclass(frozen=True)
class MappingUpload:
    filename: str
    contents: bytes = b""
    match: PaymentMethodMappingMatch | None = None
    error: str | None = None

    @property
    def candidates(self) -> Sequence[PaymentMethodMappingCandidate]:
        return self.match.candidates if self.match is not None else ()

    def candidate(self, migration_id: UUID) -> PaymentMethodMappingCandidate | None:
        for candidate in self.candidates:
            if candidate.migration.id == migration_id:
                return candidate
        return None


async def match_uploads(session: AsyncSession, form: FormData) -> list[MappingUpload]:
    uploads: list[MappingUpload] = []
    for file in form.getlist(FILES_FIELD):
        if not isinstance(file, UploadFile):
            continue
        filename = file.filename or "mapping.csv"
        try:
            contents = await read_payment_method_mapping(file)
            match = await merchant_migration_service.match_payment_method_mapping(
                session, contents
            )
        except PaymentMethodMappingCSVError as e:
            uploads.append(MappingUpload(filename, error=str(e)))
        else:
            uploads.append(MappingUpload(filename, contents, match))
    return uploads


def proposals(uploads: Sequence[MappingUpload]) -> list[UUID | None]:
    """The migration each file most likely belongs to: its only candidate. Two
    files claiming the same migration are left for the operator to pick."""
    proposed = [
        upload.candidates[0].migration.id if len(upload.candidates) == 1 else None
        for upload in uploads
    ]
    counts = Counter(migration_id for migration_id in proposed if migration_id)
    return [
        migration_id if migration_id is not None and counts[migration_id] == 1 else None
        for migration_id in proposed
    ]


def selection_field(index: int) -> str:
    return f"migration_{index}"


def _status(upload: MappingUpload, proposal: UUID | None) -> tuple[str, str]:
    if upload.error is not None:
        return "error", upload.error
    if not upload.candidates:
        return (
            "error",
            "No migration waiting on its Stripe copy has any of these customers.",
        )
    if proposal is not None:
        return "success", "Matched"
    if len(upload.candidates) == 1:
        return "warning", "Another file matches the same migration. Pick one."
    return "warning", "Several migrations match. Pick one."


def _candidate_label(candidate: PaymentMethodMappingCandidate, customers: int) -> str:
    migration = candidate.migration
    return (
        f"{migration.organization.name} · {migration.source_platform.label} · "
        f"{candidate.matched_customers}/{customers} customers"
    )


def render_preview(uploads: Sequence[MappingUpload]) -> None:
    if not uploads:
        with alert("warning", soft=True):
            text("Choose at least one mapping CSV.")
        return
    with tag.table(classes="table table-sm"):
        with tag.thead():
            with tag.tr():
                for header in ("File", "Status", "Migration"):
                    with tag.th():
                        text(header)
        with tag.tbody():
            for index, (upload, proposal) in enumerate(
                zip(uploads, proposals(uploads), strict=True)
            ):
                variant, message = _status(upload, proposal)
                with tag.tr():
                    with tag.td(classes="font-mono text-xs break-all"):
                        text(upload.filename)
                    with tag.td():
                        with tag.span(classes=f"badge badge-soft badge-{variant}"):
                            text(message)
                    with tag.td():
                        if not upload.candidates:
                            text("—")
                            continue
                        assert upload.match is not None
                        with tag.select(
                            name=selection_field(index),
                            classes="select select-sm w-full",
                        ):
                            with tag.option(value="", selected=proposal is None):
                                text("Skip this file")
                            for candidate in upload.candidates:
                                with tag.option(
                                    value=str(candidate.migration.id),
                                    selected=candidate.migration.id == proposal,
                                ):
                                    text(
                                        _candidate_label(
                                            candidate, upload.match.customers
                                        )
                                    )
