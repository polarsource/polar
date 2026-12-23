from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from fastapi import Request
from starlette.datastructures import FormData, UploadFile
from tagflow import attr, tag, text

from polar.config import settings
from polar.merchant_migration.card_mapping_import import (
    CardMappingImportFile,
    CardMappingImportStatus,
)
from polar.merchant_migration.cards import PaymentMethodMappingCSVError
from polar.merchant_migration.pan_transfer import (
    MIGRATION_REQUEST_ID_SEARCH_PATTERN,
    STEP_STRIPE_COPY,
)
from polar.merchant_migration.service import (
    PaymentMethodMappingCandidate,
    PaymentMethodMappingMatch,
)
from polar.merchant_migration.service import (
    merchant_migration as merchant_migration_service,
)
from polar.postgres import AsyncReadSession

from ..components import alert
from .status import PAN_STEP_LABELS, current_pan_step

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

    def proposal(self) -> UUID | None:
        candidates = self.candidates
        if len(candidates) > 1:
            candidates = [
                candidate for candidate in candidates if candidate.request_id_matches
            ] or [
                candidate
                for candidate in candidates
                if not candidate.request_id_conflicts
            ]
        return candidates[0].migration.id if len(candidates) == 1 else None

    @property
    def cards(self) -> int:
        return self.match.cards if self.match is not None else 0


async def match_uploads(
    session: AsyncReadSession, form: FormData
) -> list[MappingUpload]:
    uploads: list[MappingUpload] = []
    for file in form.getlist(FILES_FIELD):
        if not isinstance(file, UploadFile):
            continue
        filename = file.filename or "mapping.csv"
        try:
            contents = await read_payment_method_mapping(file)
            match = await merchant_migration_service.match_payment_method_mapping(
                session, contents, filename=filename
            )
        except PaymentMethodMappingCSVError as e:
            uploads.append(MappingUpload(filename, error=str(e)))
        else:
            uploads.append(MappingUpload(filename, contents, match))
    return uploads


def proposals(uploads: Sequence[MappingUpload]) -> list[UUID | None]:
    """The migration each file most likely belongs to: its only candidate, or the
    only one its request ID names. When several files claim one migration, the
    one with the most cards wins, since Stripe also exports a copy's mapping
    before the cards are filled in; a tie is left for the operator."""
    proposed = [upload.proposal() for upload in uploads]
    best: dict[UUID, int] = {}
    tied: set[UUID] = set()
    for upload, migration_id in zip(uploads, proposed, strict=True):
        if migration_id is None:
            continue
        if migration_id not in best or upload.cards > best[migration_id]:
            best[migration_id] = upload.cards
            tied.discard(migration_id)
        elif upload.cards == best[migration_id]:
            tied.add(migration_id)
    return [
        migration_id
        if migration_id is not None
        and migration_id not in tied
        and upload.cards == best[migration_id]
        else None
        for upload, migration_id in zip(uploads, proposed, strict=True)
    ]


def selection_field(index: int) -> str:
    return f"migration_{index}"


_STATUS_CLASSES = {
    "info": "text-base-content/60",
    "success": "text-success",
    "warning": "text-warning",
    "error": "text-error",
}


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
    label = (
        f"{migration.organization.name} · {migration.source_platform.label} · "
        f"{candidate.matched_customers}/{customers} customers"
    )
    if candidate.request_id_matches:
        label += " · request ID matches"
    elif candidate.request_id_conflicts:
        label += " · a different request ID is saved"
    current = current_pan_step(migration)
    if current is not None and current.key != STEP_STRIPE_COPY:
        label += f" · still on “{PAN_STEP_LABELS.get(current.key, current.key)}”"
    return label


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
                    with tag.td(classes="max-w-xs"):
                        request_id = MIGRATION_REQUEST_ID_SEARCH_PATTERN.search(
                            upload.filename
                        )
                        if request_id is not None:
                            with tag.div(classes="font-mono text-sm"):
                                text(request_id.group())
                        with tag.div(
                            classes="truncate text-xs text-base-content/60",
                            title=upload.filename,
                        ):
                            text(upload.filename)
                    with tag.td():
                        with tag.span(classes=f"text-sm {_STATUS_CLASSES[variant]}"):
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


PROGRESS_REGION_ID = "card-mapping-import"
PROGRESS_POLL_MAX_ATTEMPTS = 300


def _progress_status(file: CardMappingImportFile) -> tuple[str, str]:
    match file.status:
        case CardMappingImportStatus.queued:
            return "info", "Waiting to import."
        case CardMappingImportStatus.running:
            return "info", "Importing…"
        case CardMappingImportStatus.failed:
            return "error", f"{file.organization_name}: {file.message}"
    message = f"Imported for {file.organization_name}."
    if file.unknown_customers:
        return "warning", (
            f"{message} {file.unknown_customers} customers aren't in its source "
            "data; their cards were skipped."
        )
    return "success", message


def _skipped_note(file: CardMappingImportFile) -> str | None:
    if not file.not_migrated_customers:
        return None
    return (
        f"{file.not_migrated_customers} cards skipped: those customers aren't part "
        "of this migration."
    )


def render_progress(
    request: Request,
    import_id: UUID,
    files: Sequence[CardMappingImportFile],
    *,
    attempts: int,
) -> None:
    done = sum(file.status.finished for file in files)
    timed_out = attempts >= PROGRESS_POLL_MAX_ATTEMPTS
    with tag.div(id=PROGRESS_REGION_ID, classes="flex flex-col gap-2"):
        if done < len(files) and not timed_out:
            attr(
                "hx-get",
                str(
                    request.url_for(
                        "merchant_migrations:card_mapping_import", import_id=import_id
                    ).include_query_params(attempts=attempts)
                ),
            )
            attr("hx-trigger", "every 2s")
            attr("hx-target", "this")
            attr("hx-swap", "outerHTML")
        with tag.p(classes="text-sm"):
            if done == len(files):
                text(f"All {len(files)} files are done.")
            elif timed_out:
                text(
                    f"{done} of {len(files)} files are done. The rest are still "
                    "running: check their migrations."
                )
            else:
                text(f"Importing in the background: {done} of {len(files)} done.")
        with tag.table(classes="table table-sm"):
            with tag.tbody():
                for file in files:
                    variant, message = _progress_status(file)
                    with tag.tr():
                        with tag.td(
                            classes="max-w-xs truncate text-xs", title=file.filename
                        ):
                            text(file.filename)
                        with tag.td(classes="text-sm"):
                            with tag.div(classes=_STATUS_CLASSES[variant]):
                                text(message)
                            note = _skipped_note(file)
                            if note is not None:
                                with tag.div(classes="text-xs text-base-content/60"):
                                    text(note)
        migration_ids = {file.migration_id for file in files}
        if len(migration_ids) == 1:
            href = request.url_for("merchant_migrations:detail", id=migration_ids.pop())
            label = "Back to migration"
        else:
            href = request.url_for("merchant_migrations:list")
            label = "Back to migrations"
        with tag.a(href=str(href), classes="btn btn-sm self-start"):
            text(label)
