from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from polar.dispute.evidence import (
    DisputeEvidenceField,
    DisputeEvidenceKind,
    DisputeEvidenceSource,
)
from polar.dispute.repository import DisputeRepository
from polar.exceptions import PolarError, PolarRequestValidationError, ValidationError
from polar.models import Dispute, File, Organization, User
from polar.models.support_case import (
    DisputeSupportCase,
    SupportCaseAudience,
    SupportCaseMessage,
    SupportCaseMessageAuthorKind,
    SupportCaseMessageType,
    SupportCaseParticipantKind,
)
from polar.postgres import AsyncReadSession, AsyncSession
from polar.support_case.repository import (
    DisputeSupportCaseRepository,
    SupportCaseMessageRepository,
)
from polar.support_case.schemas import (
    DisputeEvidenceItem,
    DisputeSupportCaseMessageCreate,
)
from polar.support_case.service import support_case as support_case_service
from polar.worker import enqueue_job

DISPUTE_GREETING = (
    "Thanks for submitting your response. The Polar team will review your evidence "
    "and submit it to the card network on your behalf. We'll keep you posted "
    "here as the dispute progresses, or reach out if we need more information."
)
# A small delay so the automated greeting doesn't land instantly after the
# merchant's reply (which looks a bit wonky)
DISPUTE_GREETING_DELAY_MS = 2000

EVIDENCE_FILE_MIME_TYPES = frozenset({"application/pdf", "image/jpeg", "image/png"})
EVIDENCE_FILES_MAX_SIZE = 4_500_000


class DisputeCaseError(PolarError): ...


class CaseAlreadyExistsError(DisputeCaseError):
    def __init__(self, dispute_id: UUID) -> None:
        super().__init__(f"Dispute {dispute_id} already has a support case.", 409)


class CaseClosedError(DisputeCaseError):
    def __init__(self, case_id: UUID) -> None:
        super().__init__(f"Case {case_id} is closed.", 409)


class DisputeCaseService:
    """Wraps the support-case primitive for chargeback disputes.

    The dispute owns its own state; the case owns the merchant ↔ support thread.
    """

    async def open_case(
        self,
        session: AsyncSession,
        dispute: Dispute,
        *,
        organization: Organization,
    ) -> DisputeSupportCase:
        """Open the support case for a dispute that needs a response.

        Opened by the system (a Stripe webhook), not a human; the merchant is
        added as a participant so they can respond.
        """
        if await self.get_case(session, dispute) is not None:
            raise CaseAlreadyExistsError(dispute.id)

        case = await support_case_service.create(
            session,
            DisputeSupportCase(dispute=dispute, organization=organization),
            author_kind=SupportCaseMessageAuthorKind.system,
            audience=[SupportCaseAudience.merchant],
        )
        await support_case_service.add_participant(
            session,
            case,
            SupportCaseParticipantKind.merchant,
            organization=organization,
        )
        return case

    async def get_case(
        self, session: AsyncSession | AsyncReadSession, dispute: Dispute
    ) -> DisputeSupportCase | None:
        repository = DisputeSupportCaseRepository.from_session(session)
        return await repository.get_by_dispute(dispute.id)

    async def is_open(
        self, session: AsyncSession | AsyncReadSession, case: DisputeSupportCase
    ) -> bool:
        repository = SupportCaseMessageRepository.from_session(session)
        return await repository.is_open(case.id)

    async def reopen(
        self, session: AsyncSession, case: DisputeSupportCase
    ) -> SupportCaseMessage:
        """Reopen a closed case when its dispute needs a response again."""
        return await support_case_service.post_message(
            session,
            case,
            type=SupportCaseMessageType.opened,
            author_kind=SupportCaseMessageAuthorKind.system,
            audience=[SupportCaseAudience.merchant],
        )

    async def mark_under_review(
        self, session: AsyncSession, case: DisputeSupportCase
    ) -> SupportCaseMessage:
        """Record that the dispute's evidence is now under review by the bank."""
        return await support_case_service.post_message(
            session,
            case,
            type=SupportCaseMessageType.dispute_under_review,
            author_kind=SupportCaseMessageAuthorKind.system,
            audience=[SupportCaseAudience.merchant],
        )

    async def accept(
        self,
        session: AsyncSession,
        case: DisputeSupportCase,
        *,
        automatic: bool = False,
    ) -> SupportCaseMessage:
        """Record the acceptance (concede) on the thread.

        A ``system`` lifecycle event, like the other ``dispute_*`` events —
        merchant/platform/customer author kinds are reserved for chat.
        """
        await self._assert_open(session, case)
        return await support_case_service.post_message(
            session,
            case,
            type=SupportCaseMessageType.dispute_auto_accepted
            if automatic
            else SupportCaseMessageType.merchant_accepted,
            author_kind=SupportCaseMessageAuthorKind.system,
            audience=[SupportCaseAudience.merchant],
        )

    async def announce_auto_accept(
        self,
        session: AsyncSession,
        case: DisputeSupportCase,
        *,
        deadline: datetime,
    ) -> SupportCaseMessage:
        """Warn that Polar plans to concede this dispute, and when.

        The deadline lives in the body, not in client-side copy: the wait is tunable.
        """
        await self._assert_open(session, case)
        return await support_case_service.post_message(
            session,
            case,
            type=SupportCaseMessageType.dispute_auto_accept_scheduled,
            author_kind=SupportCaseMessageAuthorKind.system,
            body=(
                "This dispute is below the threshold you set, so we plan to "
                f"accept it on your behalf on {deadline:%d %B %Y at %H:%M} UTC. "
                "You lose the disputed amount and the dispute fee, and the "
                "dispute closes. To handle it yourself instead, reply here "
                "before then — any reply stops us, and you can still accept it "
                "later from the dispute page."
            ),
            audience=[SupportCaseAudience.merchant],
        )

    async def cancel_auto_accept(
        self, session: AsyncSession, case: DisputeSupportCase
    ) -> SupportCaseMessage | None:
        """Retract the announcement once the merchant answers."""
        repository = SupportCaseMessageRepository.from_session(session)
        if not await repository.has_message_type(
            case.id, SupportCaseMessageType.dispute_auto_accept_scheduled
        ) or await repository.has_message_type(
            case.id, SupportCaseMessageType.dispute_auto_accept_canceled
        ):
            return None
        return await support_case_service.post_message(
            session,
            case,
            type=SupportCaseMessageType.dispute_auto_accept_canceled,
            author_kind=SupportCaseMessageAuthorKind.system,
            body=(
                "You replied, so this dispute stays with you. We won't accept "
                "it on your behalf."
            ),
            audience=[SupportCaseAudience.merchant],
        )

    async def add_reply(
        self,
        session: AsyncSession,
        case: DisputeSupportCase,
        reply: DisputeSupportCaseMessageCreate,
        *,
        author_kind: SupportCaseMessageAuthorKind,
        author_user: User | None = None,
        files: Sequence[File] = (),
        internal: bool = False,
    ) -> SupportCaseMessage:
        """Post a reply to the dispute thread, optionally carrying files.

        This is the merchant ↔ support conversation channel: the merchant's
        evidence and any back-and-forth live here as ``chat`` messages, which
        support reviews and submits to the processor. ``reply.win_reason``
        records the merchant's stated grounds for contesting, set on their
        counter.
        """
        await self._assert_open(session, case)

        if reply.win_reason is not None:
            case.win_reason = reply.win_reason
            case.win_reason_other = reply.win_reason_other

        if reply.evidence:
            case.evidence = await self._merge_evidence(
                session, case, reply.evidence, files
            )

        message_repository = SupportCaseMessageRepository.from_session(session)
        is_first_merchant_reply = (
            author_kind == SupportCaseMessageAuthorKind.merchant
            and not await message_repository.has_merchant_message(case.id)
        )

        audience = [] if internal else [SupportCaseAudience.merchant]
        message = await support_case_service.post_message(
            session,
            case,
            author_kind=author_kind,
            author_user=author_user,
            body=reply.body,
            audience=audience,
        )
        for file in files:
            await support_case_service.add_attachment(
                session, case, file=file, message=message, audience=audience
            )
        if not internal:
            enqueue_job(
                "support_case.notify_organization_of_new_message",
                message_id=message.id,
            )

        if author_kind == SupportCaseMessageAuthorKind.merchant:
            await self.cancel_auto_accept(session, case)

        if is_first_merchant_reply:
            enqueue_job(
                "dispute.post_dispute_greeting",
                case_id=case.id,
                delay=DISPUTE_GREETING_DELAY_MS,
            )

        return message

    async def _merge_evidence(
        self,
        session: AsyncReadSession,
        case: DisputeSupportCase,
        items: Sequence[DisputeEvidenceItem],
        files: Sequence[File],
    ) -> dict[str, Any]:
        dispute = await DisputeRepository.from_session(session).get_by_id(
            case.dispute_id
        )
        assert dispute is not None
        merchant_kinds: dict[DisputeEvidenceField, DisputeEvidenceKind] = {
            requirement.field: requirement.kind
            for requirement in dispute.evidence_requirements
            if requirement.source == DisputeEvidenceSource.merchant
            and requirement.field != DisputeEvidenceField.uncategorized_text
        }
        files_by_id = {file.id: file for file in files}
        evidence = dict(case.evidence or {})
        errors: list[ValidationError] = []

        for index, item in enumerate(items):
            kind = merchant_kinds.get(item.field)
            file = files_by_id.get(item.file_id) if item.file_id else None
            if kind is None:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "evidence", index, "field"),
                        "msg": "This evidence is not requested for the dispute.",
                        "input": item.field,
                    }
                )
            elif kind == DisputeEvidenceKind.text and item.text is not None:
                evidence[item.field] = {"text": item.text}
            elif kind == DisputeEvidenceKind.text:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "evidence", index, "text"),
                        "msg": "This evidence must be text.",
                        "input": item.text,
                    }
                )
            elif file is None:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "evidence", index, "file_id"),
                        "msg": "This evidence must be a file.",
                        "input": item.file_id,
                    }
                )
            elif file.mime_type not in EVIDENCE_FILE_MIME_TYPES:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "evidence", index, "file_id"),
                        "msg": "Evidence files must be PDF, JPEG or PNG.",
                        "input": item.file_id,
                    }
                )
            else:
                evidence[item.field] = {"file_id": str(file.id), "size": file.size}

        files_size = sum(entry.get("size", 0) for entry in evidence.values())
        if files_size > EVIDENCE_FILES_MAX_SIZE:
            errors.append(
                {
                    "type": "value_error",
                    "loc": ("body", "evidence"),
                    "msg": "Evidence files can't be larger than 4.5 MB combined.",
                    "input": files_size,
                }
            )

        if errors:
            raise PolarRequestValidationError(errors)
        return evidence

    async def resolve(
        self, session: AsyncSession, case: DisputeSupportCase, *, won: bool
    ) -> SupportCaseMessage:
        """Record the dispute outcome, then close the case."""
        await self._assert_open(session, case)
        await support_case_service.post_message(
            session,
            case,
            type=SupportCaseMessageType.dispute_won
            if won
            else SupportCaseMessageType.dispute_lost,
            author_kind=SupportCaseMessageAuthorKind.system,
            audience=[SupportCaseAudience.merchant],
        )
        return await self.close(session, case)

    async def prevent(
        self, session: AsyncSession, case: DisputeSupportCase
    ) -> SupportCaseMessage:
        """Record that the chargeback was prevented (refunded before it went
        through), then close the case — the merchant outcome, kept on the
        timeline instead of a silent close."""
        await self._assert_open(session, case)
        await support_case_service.post_message(
            session,
            case,
            type=SupportCaseMessageType.dispute_prevented,
            author_kind=SupportCaseMessageAuthorKind.system,
            audience=[SupportCaseAudience.merchant],
        )
        return await self.close(session, case)

    async def close(
        self,
        session: AsyncSession,
        case: DisputeSupportCase,
        *,
        body: str | None = None,
    ) -> SupportCaseMessage:
        """Close the case once the dispute is resolved (won/lost/prevented)."""
        await self._assert_open(session, case)
        return await support_case_service.close(
            session,
            case,
            author_kind=SupportCaseMessageAuthorKind.system,
            body=body,
            audience=[SupportCaseAudience.merchant],
        )

    async def _assert_open(
        self, session: AsyncSession, case: DisputeSupportCase
    ) -> None:
        if not await self.is_open(session, case):
            raise CaseClosedError(case.id)


dispute_case = DisputeCaseService()
