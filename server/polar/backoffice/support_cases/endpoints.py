import uuid
from collections.abc import Sequence
from typing import Annotated
from urllib.parse import urlencode

from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import UUID4
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload
from tagflow import tag, text

from polar.backoffice.routing import BackofficeRouter
from polar.dispute.evidence import DisputeEvidenceField
from polar.dispute.repository import DisputeRepository
from polar.file.service import file as file_service
from polar.kit.pagination import PaginationParamsQuery, count_subquery
from polar.models import BackofficeUser, Dispute, Organization, User
from polar.models.backoffice_user_session import BackofficeUserSession
from polar.models.support_case import (
    DisputeSupportCase,
    SupportCase,
    SupportCaseAttachment,
    SupportCaseAudience,
    SupportCaseMessageAuthorKind,
    SupportCaseType,
)
from polar.postgres import AsyncSession, get_db_read_session, get_db_session
from polar.support_case.repository import (
    DisputeSupportCaseRepository,
    SupportCaseAttachmentRepository,
    SupportCaseMessageRepository,
    SupportCaseRepository,
)
from polar.support_case.service import support_case as support_case_service
from polar.worker import enqueue_job

from ..components import (
    datatable,
    dispute_status_badge,
    evidence_due_label,
    needs_action_badge,
    support_tier_badge,
)
from ..components._tab_nav import Tab, tab_nav
from ..dependencies import get_admin
from ..layout import layout
from ..organizations_v2.views.sections.support_case_section import (
    CATEGORY_INPUT_PREFIX,
    EVIDENCE_FILE_CATEGORIES,
    SupportCaseSection,
    evidence_category_filename,
    render_prepared_files_region,
)
from ..responses import HXRedirectResponse
from .queries import TYPE_LABELS, Row, cases_statement
from .urls import case_detail_url, is_safe_return_to

router = BackofficeRouter()


def _list_url(
    request: Request,
    *,
    status: str,
    assigned: str,
    sort: str,
    case_type: str,
    self_service: str,
) -> str:
    base = str(request.url_for("support_cases:list"))
    query = urlencode(
        {
            "status": status,
            "assigned": assigned,
            "sort": sort,
            "type": case_type,
            "self_service": self_service,
        }
    )
    return f"{base}?{query}"


def _list_tabs(
    request: Request,
    status: str,
    assigned: str,
    sort: str,
    case_type: str,
    self_service: str,
) -> list[Tab]:
    def url(new_status: str, new_assigned: str) -> str:
        return _list_url(
            request,
            status=new_status,
            assigned=new_assigned,
            sort=sort,
            case_type=case_type,
            self_service=self_service,
        )

    # Status (left) filters preserve the current assignment. The assignment
    # filters (right, pushed via ml-auto) toggle: clicking the active one
    # clears back to everyone, so no redundant "all assignees" tab is needed.
    return [
        Tab("Open", url=url("open", assigned), active=status == "open"),
        Tab(
            "Needs action",
            url=url("needs_action", assigned),
            active=status == "needs_action",
        ),
        Tab("Closed", url=url("closed", assigned), active=status == "closed"),
        Tab("All", url=url("all", assigned), active=status == "all"),
        Tab(
            "Assigned to me",
            url=url(status, "all" if assigned == "me" else "me"),
            active=assigned == "me",
            extra_classes="ml-auto",
        ),
        Tab(
            "Unassigned",
            url=url(status, "all" if assigned == "unassigned" else "unassigned"),
            active=assigned == "unassigned",
        ),
    ]


def _type_tabs(
    request: Request,
    status: str,
    assigned: str,
    sort: str,
    case_type: str,
    self_service: str,
) -> list[Tab]:
    def url(new_type: str) -> str:
        return _list_url(
            request,
            status=status,
            assigned=assigned,
            sort=sort,
            case_type=new_type,
            self_service=self_service,
        )

    return [
        Tab("All types", url=url("all"), active=case_type == "all"),
        Tab(
            "Appeals",
            url=url(SupportCaseType.review_appeal.value),
            active=case_type == SupportCaseType.review_appeal.value,
        ),
        Tab(
            "Disputes",
            url=url(SupportCaseType.dispute.value),
            active=case_type == SupportCaseType.dispute.value,
        ),
    ]


def _self_service_tabs(
    request: Request,
    status: str,
    assigned: str,
    sort: str,
    case_type: str,
    self_service: str,
) -> list[Tab]:
    def url(new_self_service: str) -> str:
        return _list_url(
            request,
            status=status,
            assigned=assigned,
            sort=sort,
            case_type=case_type,
            self_service=new_self_service,
        )

    return [
        Tab(
            "All merchants",
            url=url("all"),
            active=self_service not in ("enabled", "disabled"),
            extra_classes="ml-auto",
        ),
        Tab("Self-service", url=url("enabled"), active=self_service == "enabled"),
        Tab(
            "No self-service",
            url=url("disabled"),
            active=self_service == "disabled",
        ),
    ]


def _status_badge(is_open: bool) -> None:
    variant = "badge-success" if is_open else "badge-ghost"
    with tag.div(classes=f"badge {variant} badge-sm"):
        text("Open" if is_open else "Closed")


def _type_badge(case_type: SupportCaseType) -> None:
    with tag.div(classes="badge badge-outline badge-sm"):
        text(TYPE_LABELS.get(case_type, case_type.value))


def _sort_header(request: Request, label: str, target_sort: str, active: bool) -> None:
    """Clickable column header toggling a sort mode: click activates it,
    clicking the active one returns to the default recency sort. Re-sorting
    drops the current page — the interesting rows move to page 1."""
    params = dict(request.query_params)
    params.pop("page", None)
    params["sort"] = "recency" if active else target_sort
    href = f"{request.url_for('support_cases:list')}?{urlencode(params)}"
    with tag.a(
        href=href, classes="inline-flex items-center gap-1 hover:text-foreground"
    ):
        text(label)
        with tag.span(
            classes="icon-arrow-down" if active else "icon-chevrons-up-down opacity-50"
        ):
            pass


def _render_table(request: Request, rows: Sequence[Row], sort: str) -> None:
    with tag.div(classes="overflow-x-auto"):
        with tag.table(classes="table table-zebra"):
            with tag.thead():
                with tag.tr():
                    with tag.th():
                        text("Organization")
                    with tag.th():
                        _sort_header(request, "Tier", "tier", sort == "tier")
                    for header in ("Type", "Status"):
                        with tag.th():
                            text(header)
                    with tag.th():
                        _sort_header(
                            request,
                            "Evidence due",
                            "evidence_due",
                            sort == "evidence_due",
                        )
                    with tag.th():
                        text("Assignee")
                    with tag.th():
                        # target "recency" on purpose: Opened's sort IS the
                        # default, so both toggle directions lead there.
                        _sort_header(
                            request,
                            "Opened",
                            "recency",
                            sort not in ("tier", "evidence_due"),
                        )
            with tag.tbody():
                for (
                    case,
                    organization,
                    is_open,
                    assignee_email,
                    _awaiting_platform,
                    unread,
                    dispute_status,
                    evidence_due_by,
                    evidence_past_due,
                    needs_action,
                ) in rows:
                    case_url = str(
                        request.url_for("support_cases:detail", case_id=case.id)
                    )
                    with tag.tr(
                        classes="hover cursor-pointer",
                        _=f"on click set window.location to '{case_url}'",
                    ):
                        with tag.td():
                            link_classes = "no-underline"
                            if unread:
                                link_classes += " font-semibold"
                            with tag.a(href=case_url, classes=link_classes):
                                text(organization.display_name)
                        with tag.td():
                            support_tier_badge(organization.support_tier)
                        with tag.td():
                            _type_badge(case.type)
                        with tag.td():
                            with tag.div(classes="flex items-center gap-2"):
                                _status_badge(is_open)
                                if dispute_status is not None:
                                    dispute_status_badge(dispute_status)
                                if needs_action:
                                    needs_action_badge(case.type)
                                if unread:
                                    with tag.span(
                                        classes="tooltip text-warning",
                                        data_tip="Unread",
                                    ):
                                        with tag.span(
                                            classes="inline-block size-2 rounded-full bg-warning"
                                        ):
                                            pass
                        with tag.td(classes="text-base-content/60"):
                            evidence_due_label(
                                evidence_due_by, evidence_past_due, dispute_status
                            )
                        with tag.td():
                            if assignee_email:
                                text(assignee_email)
                            else:
                                with tag.span(classes="text-base-content/40"):
                                    text("Unassigned")
                        with tag.td(classes="text-base-content/60"):
                            text(case.created_at.strftime("%b %-d, %Y %H:%M UTC"))


def _safe_return_to(request: Request, return_to: str | None) -> str:
    """Same-site relative path only, falling back to the case list."""
    if is_safe_return_to(return_to):
        assert return_to is not None
        return return_to
    return str(request.url_for("support_cases:list"))


def _detail_redirect(
    request: Request, case_id: uuid.UUID, return_to: str | None = None
) -> HXRedirectResponse:
    return HXRedirectResponse(
        request, case_detail_url(request, case_id, return_to=return_to), 303
    )


async def _load_case_and_organization(
    session: AsyncSession, case_id: uuid.UUID
) -> tuple[SupportCase, Organization]:
    """Load a case and its organization (incl. soft-deleted/blocked), or raise 404."""
    case = await SupportCaseRepository.from_session(session).get_by_id(
        case_id, options=(joinedload(SupportCase.organization),)
    )
    if case is None:
        raise HTTPException(status_code=404, detail="Support case not found")

    return case, case.organization


@router.post("/{case_id}/take", name="support_cases:take", response_model=None)
async def take_case(
    request: Request,
    case_id: UUID4,
    return_to: Annotated[str | None, Query()] = None,
    session: AsyncSession = Depends(get_db_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> HXRedirectResponse:
    """Assign a case to the acting staff member (advisory; any case type)."""
    case = await SupportCaseRepository.from_session(session).get_by_id(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Support case not found")
    await support_case_service.assign(session, case, assignee=user_session.user)
    return HXRedirectResponse(request, _safe_return_to(request, return_to), 303)


@router.post("/{case_id}/release", name="support_cases:release", response_model=None)
async def release_case(
    request: Request,
    case_id: UUID4,
    return_to: Annotated[str | None, Query()] = None,
    session: AsyncSession = Depends(get_db_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> HXRedirectResponse:
    """Clear a case's assignee."""
    case = await SupportCaseRepository.from_session(session).get_by_id(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Support case not found")
    await support_case_service.unassign(session, case, actor=user_session.user)
    return HXRedirectResponse(request, _safe_return_to(request, return_to), 303)


@router.post("/{case_id}/reply", name="support_cases:reply", response_model=None)
async def reply_case(
    request: Request,
    case_id: UUID4,
    return_to: Annotated[str | None, Query()] = None,
    session: AsyncSession = Depends(get_db_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> HXRedirectResponse:
    """Post a staff reply (or internal note) to any case, then notify the
    organization if it's merchant-visible. Internal notes are allowed on closed
    cases too, so staff can keep following up after a decision."""
    case = await SupportCaseRepository.from_session(session).get_by_id(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Support case not found")

    message_repository = SupportCaseMessageRepository.from_session(session)
    is_open = await message_repository.is_open(case.id)

    form_data = await request.form()
    body = str(form_data.get("body", "")).strip()
    # A closed case is internal-notes-only: a merchant-facing message would
    # email the merchant with no accessible thread to follow up in.
    internal = bool(form_data.get("internal")) or not is_open

    if body:
        audience = [] if internal else [SupportCaseAudience.merchant]
        message = await support_case_service.post_message(
            session,
            case,
            author_kind=SupportCaseMessageAuthorKind.platform,
            author_user=user_session.user,
            body=body,
            audience=audience,
        )
        if not internal:
            enqueue_job(
                "support_case.notify_organization_of_new_message",
                message_id=message.id,
            )

    return _detail_redirect(request, case_id, return_to)


@router.get(
    "/attachments/{attachment_id}/download",
    name="support_cases:attachment_download",
    response_model=None,
)
async def download_attachment(
    attachment_id: UUID4,
    session: AsyncSession = Depends(get_db_read_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> RedirectResponse:
    """Redirect to a presigned download URL for a case attachment."""
    del user_session  # admin gate only
    attachment = await SupportCaseAttachmentRepository.from_session(session).get_by_id(
        attachment_id, options=(joinedload(SupportCaseAttachment.file),)
    )
    if attachment is None:
        raise HTTPException(status_code=404, detail="Attachment not found")
    url, _ = file_service.generate_download_url(attachment.file)
    return RedirectResponse(url)


@router.post(
    "/{case_id}/attachments/prepare",
    name="support_cases:attachments_prepare",
    response_model=None,
)
async def prepare_case_attachments(
    request: Request,
    case_id: UUID4,
    session: AsyncSession = Depends(get_db_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> None:
    """Replace the case's prepared files: enqueue one file per category picked
    for the merchant's files, plus the order's receipt, and respond with the
    region in its pending, self-polling state."""
    del user_session
    case = await DisputeSupportCaseRepository.from_session(session).get_by_id(
        case_id,
        options=(joinedload(DisputeSupportCase.dispute).joinedload(Dispute.order),),
    )
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    repository = SupportCaseAttachmentRepository.from_session(session)
    attachments = await repository.list_by_case(case_id)
    prepared_files = [
        attachment for attachment in attachments if attachment.message_id is None
    ]
    merchant_files = {
        str(attachment.id): attachment
        for attachment in attachments
        if attachment.message_id is not None
    }

    groups: dict[DisputeEvidenceField, list[uuid.UUID]] = {}
    for name, category in (await request.form()).items():
        attachment = merchant_files.get(name.removeprefix(CATEGORY_INPUT_PREFIX))
        if attachment is not None and category in EVIDENCE_FILE_CATEGORIES:
            groups.setdefault(DisputeEvidenceField(category), []).append(attachment.id)

    has_receipt = case.dispute.order.receipt_number is not None
    for attachment in prepared_files:
        await repository.soft_delete(attachment)
    for field, attachment_ids in groups.items():
        enqueue_job(
            "support_case.merge_attachments",
            case_id=case_id,
            attachment_ids=attachment_ids,
            filename=evidence_category_filename(field, case.dispute),
        )
    if has_receipt:
        enqueue_job("dispute.attach_receipt", case_id)
    enqueue_job("dispute.attach_evidence_pack", case_id)
    render_prepared_files_region(
        request, case_id, [], expected=len(groups) + int(has_receipt) + 1
    )


@router.get(
    "/{case_id}/attachments/prepared",
    name="support_cases:attachments_prepared_partial",
    response_model=None,
)
async def prepared_attachments_partial(
    request: Request,
    case_id: UUID4,
    expected: Annotated[int, Query(ge=0)] = 0,
    attempts: Annotated[int, Query(ge=0)] = 0,
    session: AsyncSession = Depends(get_db_read_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> None:
    """The "Prepared for Stripe" region, polled while files are prepared."""
    del user_session
    attachments = await SupportCaseAttachmentRepository.from_session(
        session
    ).list_by_case(case_id)
    render_prepared_files_region(
        request,
        case_id,
        [attachment for attachment in attachments if attachment.message_id is None],
        expected=expected or None,
        attempts=attempts,
    )


@router.get("/{case_id}", name="support_cases:detail")
async def case_detail(
    request: Request,
    case_id: UUID4,
    return_to: Annotated[str | None, Query()] = None,
    session: AsyncSession = Depends(get_db_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> None:
    case, organization = await _load_case_and_organization(session, case_id)

    await support_case_service.mark_read(session, case, user=user_session.user)

    message_repository = SupportCaseMessageRepository.from_session(session)
    is_open = await message_repository.is_open(case.id)
    messages = await message_repository.list_by_case(case.id, visible_to=None)

    author_ids = {
        m.author_user_id
        for m in messages
        if m.author_user_id is not None
        and m.author_kind != SupportCaseMessageAuthorKind.platform
    }
    backoffice_ids = {
        m.backoffice_author_user_id
        for m in messages
        if m.backoffice_author_user_id is not None
    }
    if case.backoffice_assigned_user_id is not None:
        backoffice_ids.add(case.backoffice_assigned_user_id)
    author_emails: dict[uuid.UUID, str] = {}
    if author_ids:
        result = await session.execute(
            select(User.id, User.email).where(User.id.in_(author_ids))
        )
        author_emails.update((row.id, row.email) for row in result)
    if backoffice_ids:
        result = await session.execute(
            select(BackofficeUser.id, BackofficeUser.email).where(
                BackofficeUser.id.in_(backoffice_ids)
            )
        )
        author_emails.update((row.id, row.email) for row in result)

    attachments_by_message: dict[uuid.UUID, list[SupportCaseAttachment]] = {}
    attachments = await SupportCaseAttachmentRepository.from_session(
        session
    ).list_by_case(case.id)
    for attachment in attachments:
        if attachment.message_id is not None:
            attachments_by_message.setdefault(attachment.message_id, []).append(
                attachment
            )

    dispute = None
    if isinstance(case, DisputeSupportCase):
        dispute = await DisputeRepository.from_session(session).get_by_id(
            case.dispute_id, options=(joinedload(Dispute.order),)
        )

    section = SupportCaseSection(
        organization,
        thread=(case, is_open, messages),
        author_emails=author_emails,
        current_user_id=user_session.user_id,
        attachments_by_message=attachments_by_message,
        attachments=attachments,
        dispute=dispute,
        return_to=return_to if is_safe_return_to(return_to) else None,
    )

    came_from_org = is_safe_return_to(return_to)
    assert not came_from_org or return_to is not None
    back_href = (
        return_to if came_from_org else str(request.url_for("support_cases:list"))
    )
    back_label = "← Back to organization" if came_from_org else "← Back to cases"

    with layout(
        request,
        [
            ("Cases", str(request.url_for("support_cases:list"))),
            (
                organization.display_name,
                case_detail_url(request, case.id, return_to=return_to),
            ),
        ],
        "support_cases:list",
    ):
        with tag.div(classes="flex flex-col gap-4"):
            with tag.a(
                href=back_href,
                classes="link text-sm text-base-content/60",
            ):
                text(back_label)
            with section.render(request):
                pass


@router.get("/", name="support_cases:list")
async def list_cases(
    request: Request,
    pagination: PaginationParamsQuery,
    status: Annotated[str, Query()] = "open",
    assigned: Annotated[str, Query()] = "all",
    sort: Annotated[str, Query()] = "recency",
    type: Annotated[str, Query()] = "all",
    self_service: Annotated[str, Query()] = "all",
    session: AsyncSession = Depends(get_db_read_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> None:
    statement = cases_statement(
        status=status,
        assigned=assigned,
        assigned_user_id=user_session.user_id,
        viewer_user_id=user_session.user_id,
        case_type=type,
        self_service=self_service,
        sort=sort,
    )
    count = (
        await session.scalar(
            select(func.count()).select_from(count_subquery(statement))
        )
        or 0
    )
    result = await session.execute(
        statement.limit(pagination.limit).offset(
            (pagination.page - 1) * pagination.limit
        )
    )
    rows: Sequence[Row] = result.all()  # type: ignore[assignment]

    with layout(
        request,
        [("Cases", str(request.url_for("support_cases:list")))],
        "support_cases:list",
    ):
        with tag.div(classes="flex flex-col gap-4"):
            with tag.h1(classes="text-4xl"):
                text("Cases")
            with tab_nav(
                _list_tabs(request, status, assigned, sort, type, self_service)
            ):
                pass
            with tab_nav(
                _type_tabs(request, status, assigned, sort, type, self_service)
                + _self_service_tabs(
                    request, status, assigned, sort, type, self_service
                )
            ):
                pass
            if rows:
                _render_table(request, rows, sort)
            else:
                with tag.div(classes="text-center py-12 text-base-content/50"):
                    text("No cases in this view.")
            with datatable.pagination(request, pagination, count):
                pass
