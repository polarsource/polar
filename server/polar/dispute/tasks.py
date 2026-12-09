import uuid
from collections.abc import Callable
from typing import Annotated

import anyio.to_thread
from polar_currency import format_currency
from sqlalchemy.orm import joinedload

from polar.auth.permission import ROLE_PERMISSIONS, OrganizationPermission
from polar.config import settings
from polar.email.deduplication import dispute_response_reminder_key
from polar.email.schemas import (
    DisputeOpenedEmail,
    DisputeOpenedProps,
    DisputeResponseReminderEmail,
    DisputeResponseReminderProps,
    Email,
)
from polar.email.sender import enqueue_email_template
from polar.kit.utils import utc_now
from polar.locker import Locker
from polar.models import Dispute, Organization
from polar.models.support_case import (
    DisputeSupportCase,
    SupportCaseAudience,
    SupportCaseMessageAuthorKind,
    SupportCaseMessageType,
)
from polar.observability.task_logging import LoggableField
from polar.order.repository import OrderRepository
from polar.postgres import AsyncReadSession
from polar.receipt.service import receipt as receipt_service
from polar.support_case.pdf import merge_attachments
from polar.support_case.repository import (
    DisputeSupportCaseRepository,
    SupportCaseMessageRepository,
    SupportCaseRepository,
)
from polar.support_case.service import support_case as support_case_service
from polar.support_case.tasks import SupportCaseDoesNotExist, store_case_file
from polar.user_organization.service import (
    user_organization as user_organization_service,
)
from polar.worker import (
    CronTrigger,
    RedisMiddleware,
    SQLAlchemyMiddleware,
    TaskPriority,
    actor,
    enqueue_job,
)

from .dispute_case import DISPUTE_GREETING
from .dispute_case import dispute_case as dispute_case_service
from .evidence_pack import EVIDENCE_PACK_TITLE
from .evidence_pack import evidence_pack as evidence_pack_service
from .repository import DisputeRepository, DisputeResponseReminder
from .service import DISPUTE_AUTO_ACCEPT_DELAY
from .service import dispute as dispute_service


@actor(
    actor_name="dispute.post_dispute_greeting",
    priority=TaskPriority.LOW,
)
async def post_dispute_greeting(case_id: Annotated[uuid.UUID, LoggableField]) -> None:
    """Post the automated greeting after the merchant's first dispute reply."""
    session = SQLAlchemyMiddleware.get()
    case = await SupportCaseRepository.from_session(session).get_by_id(case_id)
    if case is None:
        return

    message_repository = SupportCaseMessageRepository.from_session(session)
    if not await message_repository.is_open(case_id):
        return

    existing = await message_repository.list_by_case(case_id, visible_to=None)
    if any(message.body == DISPUTE_GREETING for message in existing):
        return

    await support_case_service.post_message(
        session,
        case,
        author_kind=SupportCaseMessageAuthorKind.system,
        body=DISPUTE_GREETING,
        audience=[SupportCaseAudience.merchant],
    )


@actor(
    actor_name="dispute.enqueue_auto_accepts",
    cron_trigger=CronTrigger.from_crontab("30 * * * *"),
    priority=TaskPriority.LOW,
)
async def enqueue_auto_accepts() -> None:
    """Hand each dispute past the delay to its own job."""
    session = SQLAlchemyMiddleware.get()
    repository = DisputeRepository.from_session(session)
    before = utc_now() - DISPUTE_AUTO_ACCEPT_DELAY
    async for dispute in repository.stream_auto_accept_candidates(before=before):
        enqueue_job("dispute.auto_accept", dispute.id)


@actor(
    actor_name="dispute.auto_accept",
    priority=TaskPriority.LOW,
)
async def auto_accept(dispute_id: Annotated[uuid.UUID, LoggableField]) -> None:
    """Concede a single dispute. The sweep only narrows, so re-check first."""
    session = SQLAlchemyMiddleware.get()
    repository = DisputeRepository.from_session(session)
    dispute = await repository.get_by_id(
        dispute_id, options=repository.get_eager_options(), for_update=True
    )
    if dispute is None:
        return

    if not await dispute_service.auto_accept_applies(session, dispute):
        return

    await dispute_service.accept(session, dispute, automatic=True)


@actor(
    actor_name="dispute.notify_opened",
    priority=TaskPriority.LOW,
)
async def notify_opened(dispute_id: Annotated[uuid.UUID, LoggableField]) -> None:
    """Email the organization's managers that a dispute needs their response."""
    session = SQLAlchemyMiddleware.get()
    repository = DisputeRepository.from_session(session)
    dispute = await repository.get_by_id(
        dispute_id, options=repository.get_eager_options()
    )
    if dispute is None:
        return

    organization = dispute.order.organization
    amount = format_currency(dispute.amount, dispute.currency)
    respond_by = dispute.merchant_evidence_due_by

    auto_accept_at = None
    case = await dispute_case_service.get_case(session, dispute)
    if case is not None:
        messages = await SupportCaseMessageRepository.from_session(
            session
        ).list_by_case(case.id, visible_to=None)
        auto_accept_at = next(
            (
                message.created_at + DISPUTE_AUTO_ACCEPT_DELAY
                for message in messages
                if message.type == SupportCaseMessageType.dispute_auto_accept_scheduled
            ),
            None,
        )

    await _email_managers(
        session,
        organization,
        subject=(
            f"[Action required] A {amount} payment was disputed · "
            f"{organization.display_name}"
        ),
        build_email=lambda email: DisputeOpenedEmail(
            props=DisputeOpenedProps(
                email=email,
                organization_name=organization.display_name,
                amount=amount,
                respond_by=respond_by.isoformat() if respond_by else None,
                auto_accept_at=(auto_accept_at.isoformat() if auto_accept_at else None),
                url=_dispute_url(dispute),
            )
        ),
    )


@actor(
    actor_name="dispute.send_response_reminders",
    cron_trigger=CronTrigger.from_crontab("0 * * * *"),
    priority=TaskPriority.LOW,
)
async def send_response_reminders() -> None:
    """Remind managers of each unanswered dispute, once per reminder."""
    session = SQLAlchemyMiddleware.get()
    repository = DisputeRepository.from_session(session)
    now = utc_now()
    for reminder in DisputeResponseReminder:
        disputes = await repository.get_needing_response_reminder(reminder, now=now)
        for dispute in disputes:
            await _send_response_reminder(session, dispute, reminder)


async def _send_response_reminder(
    session: AsyncReadSession, dispute: Dispute, reminder: DisputeResponseReminder
) -> None:
    organization = dispute.order.organization
    amount = format_currency(dispute.amount, dispute.currency)
    respond_by = dispute.merchant_evidence_due_by
    assert respond_by is not None
    await _email_managers(
        session,
        organization,
        subject=(
            f"[Action required] A {amount} dispute still needs your response · "
            f"{organization.display_name}"
        ),
        build_email=lambda email: DisputeResponseReminderEmail(
            props=DisputeResponseReminderProps(
                email=email,
                organization_name=organization.display_name,
                amount=amount,
                respond_by=respond_by.isoformat(),
                url=_dispute_url(dispute),
            )
        ),
        deduplication_key=dispute_response_reminder_key(dispute.id, reminder),
    )


def _dispute_url(dispute: Dispute) -> str:
    return settings.generate_frontend_url(
        dispute.order.organization.dashboard_path(f"/sales/disputes/{dispute.id}")
    )


async def _email_managers(
    session: AsyncReadSession,
    organization: Organization,
    *,
    subject: str,
    build_email: Callable[[str], Email],
    deduplication_key: str | None = None,
) -> None:
    members = await user_organization_service.list_by_org(session, organization.id)
    for member in members:
        if (
            OrganizationPermission.organization_manage
            not in ROLE_PERMISSIONS[member.role]
        ):
            continue
        enqueue_email_template(
            build_email(member.user.email),
            to_email_addr=member.user.email,
            subject=subject,
            from_email_addr=f"noreply@{settings.EMAIL_FROM_DOMAIN}",
            reply_to_name=None,
            reply_to_email_addr=None,
            deduplication_key=deduplication_key,
        )


@actor(
    actor_name="dispute.attach_receipt",
    priority=TaskPriority.LOW,
    time_limit=180_000,
)
async def attach_receipt(case_id: Annotated[uuid.UUID, LoggableField]) -> None:
    """Attach the disputed order's receipt to the case, as its own file for
    the processor's "Receipt" evidence category."""
    session = SQLAlchemyMiddleware.get()
    case = await DisputeSupportCaseRepository.from_session(session).get_by_id(
        case_id,
        options=(
            joinedload(DisputeSupportCase.organization),
            joinedload(DisputeSupportCase.dispute),
        ),
    )
    if case is None:
        raise SupportCaseDoesNotExist(case_id)

    order_repository = OrderRepository.from_session(session)
    order = await order_repository.get_by_id(
        case.dispute.order_id, options=order_repository.get_eager_options()
    )
    if order is None or order.receipt_number is None:
        return

    if order.receipt_path is None:
        order = await receipt_service.generate_order_receipt(
            session, Locker(RedisMiddleware.get()), order
        )

    content = await receipt_service.download_pdf(order)
    await store_case_file(session, case, "receipt.pdf", content)


@actor(
    actor_name="dispute.attach_evidence_pack",
    priority=TaskPriority.LOW,
)
async def attach_evidence_pack(case_id: Annotated[uuid.UUID, LoggableField]) -> None:
    """Attach the platform's own records of the disputed purchase to the case,
    as the file for the processor's "Service documentation" evidence category."""
    session = SQLAlchemyMiddleware.get()
    case = await DisputeSupportCaseRepository.from_session(session).get_by_id(
        case_id,
        options=(
            joinedload(DisputeSupportCase.organization),
            joinedload(DisputeSupportCase.dispute).joinedload(Dispute.payment),
        ),
    )
    if case is None:
        raise SupportCaseDoesNotExist(case_id)

    records = await evidence_pack_service.build(session, case.dispute)
    pdf = await anyio.to_thread.run_sync(
        merge_attachments, [(EVIDENCE_PACK_TITLE, "text/plain", records.encode())]
    )
    await store_case_file(session, case, "service-documentation.pdf", pdf)
