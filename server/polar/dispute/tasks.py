import uuid
from datetime import datetime
from typing import Annotated

import anyio.to_thread
from polar_currency import format_currency
from sqlalchemy.orm import joinedload

from polar.auth.permission import ROLE_PERMISSIONS, OrganizationPermission
from polar.config import settings
from polar.email.schemas import DisputeOpenedEmail, DisputeOpenedProps
from polar.email.sender import enqueue_email_template
from polar.kit.utils import utc_now
from polar.locker import Locker
from polar.models import Dispute
from polar.models.support_case import (
    DisputeSupportCase,
    SupportCaseAudience,
    SupportCaseMessageAuthorKind,
    SupportCaseMessageType,
)
from polar.observability.task_logging import LoggableField
from polar.order.repository import OrderRepository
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
from .evidence import (
    EVIDENCE_FIELD_LABELS,
    DisputeEvidenceField,
    DisputeEvidenceSource,
    get_reason_explanation,
)
from .evidence_pack import EVIDENCE_PACK_TITLE
from .evidence_pack import evidence_pack as evidence_pack_service
from .repository import DisputeRepository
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


_UNCATEGORIZED_EVIDENCE = frozenset(
    {
        DisputeEvidenceField.uncategorized_file,
        DisputeEvidenceField.uncategorized_text,
    }
)


def _email_date(value: datetime) -> str:
    return f"{value:%d %B %Y at %H:%M} UTC"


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

    order = dispute.order
    organization = order.organization
    customer = order.customer
    customer_name = order.billing_name or customer.name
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

    members = await user_organization_service.list_by_org(session, organization.id)
    for member in members:
        if (
            OrganizationPermission.organization_manage
            not in ROLE_PERMISSIONS[member.role]
        ):
            continue
        enqueue_email_template(
            DisputeOpenedEmail(
                props=DisputeOpenedProps(
                    email=member.user.email,
                    organization_name=organization.display_name,
                    amount=amount,
                    order_number=order.invoice_number or str(order.id),
                    product=order.description,
                    customer=" · ".join(filter(None, [customer_name, customer.email])),
                    reason=get_reason_explanation(dispute.reason),
                    respond_by=_email_date(respond_by) if respond_by else None,
                    evidence=[
                        EVIDENCE_FIELD_LABELS[requirement.field]
                        for requirement in dispute.evidence_requirements
                        if requirement.source == DisputeEvidenceSource.merchant
                        and requirement.field not in _UNCATEGORIZED_EVIDENCE
                    ],
                    auto_accept_at=(
                        _email_date(auto_accept_at) if auto_accept_at else None
                    ),
                    url=settings.generate_frontend_url(
                        organization.dashboard_path(f"/sales/disputes/{dispute.id}")
                    ),
                )
            ),
            to_email_addr=member.user.email,
            subject=f"A {amount} payment was disputed · {organization.display_name}",
            from_email_addr=f"noreply@{settings.EMAIL_FROM_DOMAIN}",
            reply_to_name=None,
            reply_to_email_addr=None,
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
