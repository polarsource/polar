from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from polar.exceptions import PolarError, PolarRequestValidationError, ValidationError
from polar.models import BackofficeUser, Dispute, File, Organization, User
from polar.models.support_case import (
    DisputeSupportCase,
    SupportCaseAttachment,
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
    DisputeEvidenceText,
    DisputeSupportCaseMessageCreate,
)
from polar.support_case.service import support_case as support_case_service
from polar.worker import enqueue_job

EVIDENCE_FILE_MIME_TYPES = frozenset({"application/pdf", "image/jpeg", "image/png"})
EVIDENCE_FILES_MAX_SIZE = 4_500_000


class DisputeCaseError(PolarError): ...


class CaseAlreadyExistsError(DisputeCaseError):
    def __init__(self, dispute_id: UUID) -> None:
        super().__init__(f"Dispute {dispute_id} already has a support case.", 409)


class CaseClosedError(DisputeCaseError):
    def __init__(self, case_id: UUID) -> None:
        super().__init__(f"Case {case_id} is closed.", 409)


class AlreadyRespondedError(DisputeCaseError):
    def __init__(self, case_id: UUID) -> None:
        super().__init__(f"Case {case_id} already has the merchant's response.", 409)


class ChatClosedError(DisputeCaseError):
    def __init__(self, case_id: UUID) -> None:
        super().__init__(f"The chat on case {case_id} is closed.", 409)


def is_chat_open(messages: Sequence[SupportCaseMessage]) -> bool:
    """Whether the merchant can write in the dispute's chat.

    Polar opens it by writing to the merchant, and closes it again with a
    ``dispute_chat_closed`` event. ``messages`` are oldest first.
    """
    for message in reversed(messages):
        if message.type in {
            SupportCaseMessageType.dispute_chat_closed,
            SupportCaseMessageType.opened,
        }:
            return False
        if (
            message.type == SupportCaseMessageType.chat
            and message.author_kind == SupportCaseMessageAuthorKind.platform
            and SupportCaseAudience.merchant in message.audience
        ):
            return True
    return False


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

    async def close_chat(
        self, session: AsyncSession, case: DisputeSupportCase, *, user: BackofficeUser
    ) -> None:
        """End the conversation with the merchant. The case itself stays open."""
        repository = SupportCaseMessageRepository.from_session(session)
        if not await self.is_open(session, case):
            return
        if not is_chat_open(await repository.list_by_case(case.id)):
            return
        await support_case_service.post_message(
            session,
            case,
            type=SupportCaseMessageType.dispute_chat_closed,
            author_kind=SupportCaseMessageAuthorKind.platform,
            author_user=user,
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
                "dispute closes. To handle it yourself instead, counter the "
                "dispute before then."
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
                "You responded, so this dispute stays with you. We won't accept "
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

        The merchant's first reply is their one response, with the evidence and
        explanation that support reviews and submits to the processor.
        ``reply.win_reason`` records their stated grounds for contesting. After
        that they can only write while Polar has the chat open.
        """
        await self._assert_open(session, case)

        message_repository = SupportCaseMessageRepository.from_session(session)
        if (
            author_kind == SupportCaseMessageAuthorKind.merchant
            and await message_repository.has_merchant_responded(case.id)
        ):
            if reply.win_reason is not None or reply.evidence:
                raise AlreadyRespondedError(case.id)
            if not is_chat_open(await message_repository.list_by_case(case.id)):
                raise ChatClosedError(case.id)

        if reply.win_reason is not None:
            case.win_reason = reply.win_reason
            case.win_reason_other = reply.win_reason_other

        if reply.evidence:
            case.evidence = self._merge_evidence(case, reply.evidence, files)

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

        return message

    def list_evidence(
        self, case: DisputeSupportCase, attachments: Sequence[SupportCaseAttachment]
    ) -> list[dict[str, Any]]:
        attachment_ids = {
            str(attachment.file_id): attachment.id for attachment in attachments
        }
        return [
            {
                "field": field,
                "text": entry.get("text"),
                "attachment_id": attachment_ids.get(entry.get("file_id")),
            }
            for field, entry in (case.evidence or {}).items()
        ]

    def _merge_evidence(
        self,
        case: DisputeSupportCase,
        items: Sequence[DisputeEvidenceItem],
        files: Sequence[File],
    ) -> dict[str, Any]:
        requested = {
            requirement.field for requirement in case.dispute.evidence_requirements
        }
        files_by_id = {file.id: file for file in files}
        evidence = dict(case.evidence or {})
        errors: list[ValidationError] = []

        for index, item in enumerate(items):
            if item.field not in requested:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "evidence", index, "field"),
                        "msg": "This evidence is not requested for the dispute.",
                        "input": item.field,
                    }
                )
                continue
            if isinstance(item, DisputeEvidenceText):
                evidence[item.field] = {"text": item.text}
                continue
            file = files_by_id[item.file_id]
            if file.mime_type not in EVIDENCE_FILE_MIME_TYPES:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "evidence", index, "file_id"),
                        "msg": "Evidence files must be PDF, JPEG or PNG.",
                        "input": item.file_id,
                    }
                )
                continue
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
