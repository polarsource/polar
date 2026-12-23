import uuid
from collections.abc import Sequence
from typing import Annotated
from urllib.parse import urlencode

from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import UUID4, BaseModel
from sqlalchemy import Select, func, select
from sqlalchemy.orm import joinedload
from tagflow import classes, tag, text

from polar.backoffice.routing import BackofficeRouter
from polar.dispute.dispute_case import dispute_case as dispute_case_service
from polar.dispute.evidence import DisputeEvidenceField
from polar.dispute.repository import DisputeRepository
from polar.file.service import file as file_service
from polar.kit.pagination import (
    PaginationParams,
    PaginationParamsQuery,
    count_subquery,
)
from polar.models import BackofficeUser, Dispute, Organization, User
from polar.models.backoffice_user_session import BackofficeUserSession
from polar.models.dispute import EVIDENCE_REVIEW_MARGIN, DisputeStatus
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

from .. import formatters
from ..components import (
    datatable,
    dispute_status_badge,
    evidence_due_label,
    input,
    support_tier_badge,
    waiting_on,
    waiting_on_label,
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
from .queries import TYPE_LABELS, Row, cases_statement, parse_due_date
from .urls import case_detail_url, is_safe_return_to

router = BackofficeRouter()


ALL_CASE_TYPES = "all"
_CASE_LISTS = {
    SupportCaseType.review_appeal.value: ("Appeals", "support_cases:appeals"),
    SupportCaseType.dispute.value: ("Disputes", "support_cases:disputes"),
}
_ALL_CASES = ("Cases", "support_cases:list")
_CASE_TYPE_BY_ROUTE = {
    route: case_type for case_type, (_, route) in _CASE_LISTS.items()
}


def case_list_url(request: Request, case_type: str, **params: str) -> str:
    """The list of one case type, or of every type for ``ALL_CASE_TYPES``."""
    _, route_name = _CASE_LISTS.get(case_type, _ALL_CASES)
    if case_type not in _CASE_LISTS:
        params = {**params, "type": ALL_CASE_TYPES}
    url = str(request.url_for(route_name))
    return f"{url}?{urlencode(params)}" if params else url


def _case_list(request: Request, case_type: str) -> tuple[str, str, str]:
    """Title, URL and sidebar route of the list a case type belongs to."""
    title, route_name = _CASE_LISTS.get(case_type, _ALL_CASES)
    return title, case_list_url(request, case_type), route_name


def _list_url(request: Request, **params: str) -> str:
    """The list with the current filters, ``params`` replacing some of them.
    Changing a filter drops the current page: the rows it showed have moved."""
    query = {**request.query_params, **params}
    query.pop("page", None)
    route = request.scope.get("route")
    case_type = query.pop("type", None) or _CASE_TYPE_BY_ROUTE.get(
        getattr(route, "name", ""), ALL_CASE_TYPES
    )
    return case_list_url(request, case_type, **query)


def _status_tabs(
    request: Request, status: str, assigned: str, counts: dict[str, int]
) -> list[Tab]:
    # Status (left) filters preserve the current assignment. The assignment
    # filters (right, pushed via ml-auto) toggle: clicking the active one
    # clears back to everyone, so no redundant "all assignees" tab is needed.
    return [
        Tab(
            "Open",
            url=_list_url(request, status="open"),
            active=status == "open",
            count=counts["open"],
            badge_variant="ghost",
        ),
        Tab(
            "Needs action",
            url=_list_url(request, status="needs_action"),
            active=status == "needs_action",
            count=counts["needs_action"],
            badge_variant="neutral" if counts["needs_action"] else "ghost",
        ),
        Tab(
            "Closed", url=_list_url(request, status="closed"), active=status == "closed"
        ),
        Tab("All", url=_list_url(request, status="all"), active=status == "all"),
        Tab(
            "Assigned to me",
            url=_list_url(request, assigned="all" if assigned == "me" else "me"),
            active=assigned == "me",
            extra_classes="ml-auto",
        ),
        Tab(
            "Unassigned",
            url=_list_url(
                request, assigned="all" if assigned == "unassigned" else "unassigned"
            ),
            active=assigned == "unassigned",
        ),
    ]


_DISPUTE_STATUS_OPTIONS = [
    ("Any dispute status", "all"),
    ("Needs response", DisputeStatus.needs_response.value),
    ("Under review", DisputeStatus.under_review.value),
    ("Won", DisputeStatus.won.value),
    ("Lost", DisputeStatus.lost.value),
    ("Prevented", DisputeStatus.prevented.value),
    ("Early warning", DisputeStatus.early_warning.value),
]
_DUE_OPTIONS = [
    ("Any deadline", "all"),
    (f"Due within {EVIDENCE_REVIEW_MARGIN.days} days", "soon"),
    ("Past due", "past_due"),
]
_KEPT_BY_FILTERS = ("status", "assigned", "sort", "type")


def _status_badge(is_open: bool) -> None:
    variant = "badge-success" if is_open else "badge-ghost"
    with tag.div(classes=f"badge {variant} badge-sm"):
        text("Open" if is_open else "Closed")


def _render_filters(
    request: Request,
    *,
    case_type: str,
    dispute_status: str,
    due: str,
    query: str,
) -> None:
    due_options = _DUE_OPTIONS
    if (due_date := parse_due_date(due)) is not None:
        due_options = [*_DUE_OPTIONS, (f"Due {due_date:%a, %b} {due_date.day}", due)]
    dispute_selects = (
        ("dispute_status", dispute_status, _DISPUTE_STATUS_OPTIONS),
        ("due", due, due_options),
    )
    selects = (
        *(dispute_selects if case_type != SupportCaseType.review_appeal else ()),
    )
    with tag.form(
        method="GET",
        action=case_list_url(request, case_type),
        classes="flex flex-wrap items-center gap-2",
    ):
        for name in _KEPT_BY_FILTERS:
            if name in request.query_params:
                with tag.input(
                    type="hidden", name=name, value=request.query_params[name]
                ):
                    pass
        with tag.label(classes="input input-sm w-64"):
            with tag.div(classes="icon-search opacity-50"):
                pass
            with tag.input(
                type="search",
                classes="grow",
                name="q",
                value=query,
                placeholder="Organization or dispute ID",
            ):
                pass
        for name, value, options in selects:
            with input.select(
                options,
                value,
                name=name,
                classes="select-sm w-auto",
                _="on change call my.form.requestSubmit()",
            ):
                pass
        if query or any(value != "all" for _name, value, _options in selects):
            cleared = {
                name: request.query_params[name]
                for name in _KEPT_BY_FILTERS
                if name in request.query_params
            }
            href = case_list_url(request, case_type, **cleared)
            with tag.a(href=href, classes="link link-hover text-sm ml-1"):
                text("Clear filters")


def _sort_header(
    request: Request,
    label: str,
    target_sort: str,
    active: bool,
    *,
    toggle_to: str = "recency",
    active_icon: str = "icon-arrow-down",
    **filters: str,
) -> None:
    """Clickable column header toggling a sort mode: click activates it,
    clicking the active one switches to ``toggle_to``."""
    href = _list_url(request, **filters, sort=toggle_to if active else target_sort)
    with tag.a(
        href=href, classes="inline-flex items-center gap-1 hover:text-foreground"
    ):
        text(label)
        with tag.span(
            classes=active_icon if active else "icon-chevrons-up-down opacity-50"
        ):
            pass


def _case_summary(case: SupportCase, dispute: Dispute | None) -> str:
    label = TYPE_LABELS.get(case.type, case.type.value)
    if dispute is None:
        return label
    parts = [
        label,
        formatters.currency(dispute.amount + dispute.tax_amount, dispute.currency),
    ]
    if dispute.reason is not None:
        parts.append(dispute.reason.replace("_", " ").capitalize())
    return " · ".join(parts)


def render_cases_table(
    request: Request, rows: Sequence[Row], sort: str, **filters: str
) -> None:
    with tag.div(classes="overflow-x-auto"):
        with tag.table(classes="table"):
            with tag.thead():
                with tag.tr():
                    with tag.th():
                        text("Case")
                    with tag.th():
                        _sort_header(request, "Tier", "tier", sort == "tier", **filters)
                    for header in ("Status", "Waiting on"):
                        with tag.th():
                            text(header)
                    with tag.th():
                        _sort_header(
                            request,
                            "Evidence due",
                            "evidence_due",
                            sort == "evidence_due",
                            **filters,
                        )
                    with tag.th():
                        _sort_header(
                            request,
                            "Disputed amount",
                            "amount",
                            sort == "amount",
                            **filters,
                        )
                    with tag.th():
                        text("Assignee")
                    with tag.th():
                        _sort_header(
                            request,
                            "Opened",
                            "recency",
                            sort not in ("tier", "evidence_due", "amount"),
                            toggle_to="recency" if sort == "oldest" else "oldest",
                            active_icon=(
                                "icon-arrow-up"
                                if sort == "oldest"
                                else "icon-arrow-down"
                            ),
                            **filters,
                        )
            with tag.tbody():
                for (
                    case,
                    organization,
                    is_open,
                    assignee_email,
                    awaiting_platform,
                    unread,
                    dispute_status,
                    evidence_due_by,
                    evidence_past_due,
                    _needs_action,
                    dispute,
                ) in rows:
                    case_url = str(
                        request.url_for("support_cases:detail", case_id=case.id)
                    )
                    with tag.tr(classes="hover cursor-pointer", data_row_link=""):
                        with tag.td():
                            with tag.a(
                                href=case_url,
                                classes="flex items-center gap-2 no-underline",
                            ):
                                if unread:
                                    with tag.span(
                                        classes="tooltip text-xs text-info",
                                        data_tip="Unread",
                                    ):
                                        with tag.span(
                                            classes="inline-block size-2 rounded-full bg-info"
                                        ):
                                            pass
                                with tag.span():
                                    classes(
                                        "font-semibold" if unread else "font-medium"
                                    )
                                    text(organization.display_name)
                            with tag.div(classes="text-xs text-base-content/60"):
                                text(_case_summary(case, dispute))
                        with tag.td():
                            support_tier_badge(organization.support_tier)
                        with tag.td():
                            if dispute_status is not None:
                                dispute_status_badge(
                                    dispute_status,
                                    waiting_on=waiting_on(
                                        is_open,
                                        awaiting_platform,
                                        dispute_status,
                                    ),
                                )
                            else:
                                _status_badge(is_open)
                        with tag.td():
                            waiting_on_label(
                                is_open,
                                awaiting_platform,
                                dispute_status,
                            )
                        with tag.td():
                            evidence_due_label(
                                evidence_due_by, evidence_past_due, dispute_status
                            )
                        with tag.td(classes="whitespace-nowrap"):
                            if dispute is not None:
                                text(
                                    formatters.currency(
                                        dispute.amount + dispute.tax_amount,
                                        dispute.currency,
                                    )
                                )
                            else:
                                with tag.span(classes="text-base-content/50"):
                                    text("—")
                        with tag.td():
                            if assignee_email:
                                text(assignee_email)
                            else:
                                with tag.span(classes="text-base-content/40"):
                                    text("Unassigned")
                        with tag.td(classes="text-base-content/60 whitespace-nowrap"):
                            text(case.created_at.strftime("%b %-d, %Y"))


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


@router.post(
    "/{case_id}/close-chat", name="support_cases:close_chat", response_model=None
)
async def close_dispute_chat(
    request: Request,
    case_id: UUID4,
    return_to: Annotated[str | None, Query()] = None,
    session: AsyncSession = Depends(get_db_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> HXRedirectResponse:
    """Stop the merchant from writing on a dispute until staff write again."""
    case = await SupportCaseRepository.from_session(session).get_by_id(case_id)
    if not isinstance(case, DisputeSupportCase):
        raise HTTPException(status_code=404, detail="Support case not found")
    await dispute_case_service.close_chat(session, case, user=user_session.user)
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


class CaseListFilters(BaseModel):
    status: str = "open"
    assigned: str = "all"
    sort: str = "recency"
    dispute_status: str = "all"
    due: str = "all"
    q: str = ""


async def _render_case_list(
    request: Request,
    case_type: str,
    filters: CaseListFilters,
    pagination: PaginationParams,
    session: AsyncSession,
    user_session: BackofficeUserSession,
) -> None:
    query = filters.q.strip()

    def statement_for(status: str) -> Select[Row]:
        return cases_statement(
            status=status,
            assigned=filters.assigned,
            assigned_user_id=user_session.user_id,
            viewer_user_id=user_session.user_id,
            case_type=case_type,
            dispute_status=filters.dispute_status,
            due=filters.due,
            query=query,
            sort=filters.sort,
        )

    async def count_for(status: str) -> int:
        return (
            await session.scalar(
                select(func.count()).select_from(count_subquery(statement_for(status)))
            )
            or 0
        )

    counts = {
        "open": await count_for("open"),
        "needs_action": await count_for("needs_action"),
    }
    count = (
        counts[filters.status]
        if filters.status in counts
        else await count_for(filters.status)
    )
    result = await session.execute(
        statement_for(filters.status)
        .limit(pagination.limit)
        .offset((pagination.page - 1) * pagination.limit)
    )
    rows: Sequence[Row] = result.all()  # type: ignore[assignment]

    list_title, list_url, active_route_name = _case_list(request, case_type)
    with layout(request, [(list_title, list_url)], active_route_name):
        with tag.div(classes="flex flex-col gap-4"):
            with tag.h1(classes="text-4xl"):
                text(list_title)
            with tab_nav(
                _status_tabs(request, filters.status, filters.assigned, counts)
            ):
                pass
            _render_filters(
                request,
                case_type=case_type,
                dispute_status=filters.dispute_status,
                due=filters.due,
                query=query,
            )
            if rows:
                render_cases_table(request, rows, filters.sort)
            else:
                with tag.div(classes="text-center py-12 text-base-content/50"):
                    text("No cases in this view.")
            with datatable.pagination(request, pagination, count):
                pass


@router.get("/appeals", name="support_cases:appeals")
async def list_appeals(
    request: Request,
    filters: Annotated[CaseListFilters, Query()],
    pagination: PaginationParamsQuery,
    session: AsyncSession = Depends(get_db_read_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> None:
    await _render_case_list(
        request,
        SupportCaseType.review_appeal.value,
        filters,
        pagination,
        session,
        user_session,
    )


@router.get("/disputes", name="support_cases:disputes")
async def list_disputes(
    request: Request,
    filters: Annotated[CaseListFilters, Query()],
    pagination: PaginationParamsQuery,
    session: AsyncSession = Depends(get_db_read_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> None:
    await _render_case_list(
        request,
        SupportCaseType.dispute.value,
        filters,
        pagination,
        session,
        user_session,
    )


@router.get("/", name="support_cases:list", response_model=None)
async def list_cases(
    request: Request,
    filters: Annotated[CaseListFilters, Query()],
    pagination: PaginationParamsQuery,
    type: Annotated[str, Query()] = "",
    session: AsyncSession = Depends(get_db_read_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> RedirectResponse | None:
    """Every case type with ``type=all``; otherwise the list of one type,
    appeals by default."""
    if type == ALL_CASE_TYPES:
        await _render_case_list(
            request, ALL_CASE_TYPES, filters, pagination, session, user_session
        )
        return None
    query = {key: value for key, value in request.query_params.items() if key != "type"}
    case_type = (
        SupportCaseType.dispute.value
        if type == SupportCaseType.dispute
        else SupportCaseType.review_appeal.value
    )
    return RedirectResponse(case_list_url(request, case_type, **query))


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
        dispute_repository = DisputeRepository.from_session(session)
        dispute = await dispute_repository.get_by_id(
            case.dispute_id, options=dispute_repository.get_eager_options()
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

    list_title, list_url, active_route_name = _case_list(request, case.type.value)
    with layout(
        request,
        [
            (list_title, list_url),
            (
                organization.display_name,
                case_detail_url(request, case.id, return_to=return_to),
            ),
        ],
        active_route_name,
    ):
        with tag.div(classes="flex flex-col gap-4"):
            if section.return_to is not None:
                with tag.a(
                    href=section.return_to,
                    classes="link text-sm text-base-content/60",
                ):
                    text("← Back to organization")
            with section.render(request):
                pass
