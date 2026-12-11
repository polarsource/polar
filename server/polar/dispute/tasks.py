import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Annotated
from urllib.parse import urlencode

from polar_currency import format_currency
from sqlalchemy.orm import joinedload

from polar.config import settings
from polar.email.deduplication import dispute_response_reminder_key
from polar.email.schemas import (
    DisputeOpenedEmail,
    DisputeOpenedProps,
    DisputeResponseReminderEmail,
    DisputeResponseReminderProps,
    DisputeStatusChangedEmail,
    DisputeStatusChangedProps,
    DisputeStatusUpdate,
    Email,
    EmailTemplate,
)
from polar.email.sender import enqueue_email_template
from polar.kit.utils import utc_now
from polar.locker import Locker
from polar.models import Dispute, Organization
from polar.models.dispute import DisputeStatus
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
from .evidence_pack import evidence_filename
from .evidence_pack import evidence_pack as evidence_pack_service
from .repository import DisputeRepository
from .service import (
    DISPUTE_AUTO_ACCEPT_DELAY,
    DISPUTE_RESPONSE_REMINDER_LEAD,
    DISPUTE_RESPONSE_REMINDER_MIN_GAP,
    DisputeResponseReminder,
)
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
                and message.created_at + DISPUTE_AUTO_ACCEPT_DELAY > utc_now()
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
                url=_dispute_url(dispute, campaign=EmailTemplate.dispute_opened),
            )
        ),
    )


@actor(
    actor_name="dispute.enqueue_response_reminders",
    cron_trigger=CronTrigger.from_crontab("0 * * * *"),
    priority=TaskPriority.LOW,
)
async def enqueue_response_reminders() -> None:
    """Hand each unanswered dispute due a reminder to its own job."""
    session = SQLAlchemyMiddleware.get()
    repository = DisputeRepository.from_session(session)
    now = utc_now()
    before_deadline_from = now + DISPUTE_RESPONSE_REMINDER_LEAD
    windows: list[
        tuple[DisputeResponseReminder, datetime, datetime, datetime | None]
    ] = [
        (
            DisputeResponseReminder.week_after_opening,
            now - timedelta(days=7),
            before_deadline_from + DISPUTE_RESPONSE_REMINDER_MIN_GAP,
            None,
        ),
        (
            DisputeResponseReminder.before_deadline,
            now - DISPUTE_RESPONSE_REMINDER_MIN_GAP,
            now,
            before_deadline_from,
        ),
    ]
    for reminder, opened_before, merchant_due_after, merchant_due_before in windows:
        async for dispute in repository.stream_response_reminder_candidates(
            reminder,
            opened_before=opened_before,
            merchant_due_after=merchant_due_after,
            merchant_due_before=merchant_due_before,
        ):
            enqueue_job("dispute.send_response_reminder", dispute.id, reminder)


@actor(
    actor_name="dispute.send_response_reminder",
    priority=TaskPriority.LOW,
)
async def send_response_reminder(
    dispute_id: Annotated[uuid.UUID, LoggableField],
    reminder: Annotated[str, LoggableField],
) -> None:
    """Remind the organization's managers of a single unanswered dispute."""
    session = SQLAlchemyMiddleware.get()
    repository = DisputeRepository.from_session(session)
    dispute = await repository.get_by_id(
        dispute_id, options=repository.get_eager_options()
    )
    if dispute is None or dispute.status != DisputeStatus.needs_response:
        return
    respond_by = dispute.merchant_evidence_due_by
    if respond_by is None:
        return

    organization = dispute.order.organization
    amount = format_currency(dispute.amount, dispute.currency)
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
                url=_dispute_url(
                    dispute,
                    campaign=EmailTemplate.dispute_response_reminder,
                    content=reminder,
                ),
            )
        ),
        deduplication_key=dispute_response_reminder_key(dispute.id, reminder),
    )


_STATUS_UPDATE_SUBJECTS: dict[DisputeStatusUpdate, str] = {
    "under_review": "is under review",
    "won": "was won",
    "lost": "was lost",
    "accepted": "was accepted",
    "accepted_automatically": "was accepted automatically",
}


@actor(
    actor_name="dispute.notify_status_changed",
    priority=TaskPriority.LOW,
)
async def notify_status_changed(
    dispute_id: Annotated[uuid.UUID, LoggableField],
    status: Annotated[str, LoggableField],
) -> None:
    """Email the organization's managers the dispute's new status, unless it
    has changed again since."""
    session = SQLAlchemyMiddleware.get()
    repository = DisputeRepository.from_session(session)
    dispute = await repository.get_by_id(
        dispute_id, options=repository.get_eager_options()
    )
    if dispute is None or dispute.status != status:
        return
    update = await _get_status_update(session, dispute)
    if update is None:
        return

    organization = dispute.order.organization
    amount = format_currency(dispute.amount, dispute.currency)
    await _email_managers(
        session,
        organization,
        subject=(
            f"A {amount} dispute {_STATUS_UPDATE_SUBJECTS[update]} · "
            f"{organization.display_name}"
        ),
        build_email=lambda email: DisputeStatusChangedEmail(
            props=DisputeStatusChangedProps(
                email=email,
                organization_name=organization.display_name,
                amount=amount,
                update=update,
                url=_dispute_url(
                    dispute,
                    campaign=EmailTemplate.dispute_status_changed,
                    content=update,
                ),
            )
        ),
    )


async def _get_status_update(
    session: AsyncReadSession, dispute: Dispute
) -> DisputeStatusUpdate | None:
    match dispute.status:
        case DisputeStatus.under_review:
            return "under_review"
        case DisputeStatus.won:
            return "won"
        case DisputeStatus.lost:
            case = await dispute_case_service.get_case(session, dispute)
            if case is None:
                return "lost"
            message_repository = SupportCaseMessageRepository.from_session(session)
            if await message_repository.has_message_type(
                case.id, SupportCaseMessageType.dispute_auto_accepted
            ):
                return "accepted_automatically"
            if await message_repository.has_message_type(
                case.id, SupportCaseMessageType.merchant_accepted
            ):
                return "accepted"
            return "lost"
        case _:
            return None


def _dispute_url(
    dispute: Dispute, *, campaign: EmailTemplate, content: str | None = None
) -> str:
    url = settings.generate_frontend_url(
        dispute.order.organization.dashboard_path(f"/sales/disputes/{dispute.id}")
    )
    query = {"utm_source": "email", "utm_campaign": campaign}
    if content is not None:
        query["utm_content"] = content
    return f"{url}?{urlencode(query)}"


async def _email_managers(
    session: AsyncReadSession,
    organization: Organization,
    *,
    subject: str,
    build_email: Callable[[str], Email],
    deduplication_key: str | None = None,
) -> None:
    members = await user_organization_service.list_managers(session, organization.id)
    for member in members:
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
    await store_case_file(
        session, case, evidence_filename(case.dispute, "receipt"), content
    )


@actor(
    actor_name="dispute.attach_evidence_pack",
    priority=TaskPriority.LOW,
)
async def attach_evidence_pack(case_id: Annotated[uuid.UUID, LoggableField]) -> None:
    """Attach the platform's own records of the disputed purchase and the
    merchant's logs to the case, as the text for the processor's "Access
    activity log" evidence field."""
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

    records = await evidence_pack_service.build(session, case)
    filename = evidence_filename(case.dispute, "access-activity-log", "txt")
    await store_case_file(session, case, filename, records.encode(), "text/plain")
