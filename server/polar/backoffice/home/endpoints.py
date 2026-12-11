import contextlib
import re
from collections.abc import Generator, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import Depends, Request
from sqlalchemy import Select, func, select
from starlette.datastructures import URL
from tagflow import tag, text

from polar.kit.pagination import count_subquery
from polar.kit.utils import utc_now
from polar.models import BackofficeUserSession, Organization
from polar.models.dispute import EVIDENCE_REVIEW_MARGIN, DisputeStatus
from polar.models.organization import OrganizationStatus
from polar.models.support_case import SupportCaseType
from polar.postgres import AsyncSession, get_db_read_session

from ..components._evidence_due_label import time_left
from ..dependencies import get_admin
from ..layout import layout
from ..organizations_v2.views.list_view import OrganizationListView
from ..routing import BackofficeRouter
from ..support_cases.endpoints import case_summary, render_cases_table
from ..support_cases.queries import Row, cases_statement, dispute_deadlines_statement
from .bufo import get_daily_bufo

router = BackofficeRouter()

LIST_LIMIT = 5
YOUR_WORK_LIMIT = 8
DEADLINE_DAYS = 14


@dataclass
class Overview:
    organizations_in_review: int
    cases_needing_action: int
    disputes_due_soon: int
    dispute_deadlines: Sequence[tuple[date, int]]
    review_ages: Sequence[tuple[str, int]]
    mine: Sequence[Row]
    back_from_snooze: Sequence[Organization]
    appeals: Sequence[Row]
    disputes: Sequence[Row]
    organizations: Sequence[Organization]


def _render_stats(request: Request, overview: Overview | None) -> None:
    organizations_url = request.url_for("organizations:list")
    cases_url = request.url_for("support_cases:list")
    links = (
        (
            "Organizations in review",
            organizations_url.include_query_params(status="review"),
        ),
        (
            "Cases needing action",
            cases_url.include_query_params(status="needs_action"),
        ),
        (
            f"Disputes due in {EVIDENCE_REVIEW_MARGIN.days} days",
            cases_url.include_query_params(due="soon"),
        ),
    )
    counts: Sequence[int | None] = (
        [None] * len(links)
        if overview is None
        else [
            overview.organizations_in_review,
            overview.cases_needing_action,
            overview.disputes_due_soon,
        ]
    )
    with tag.div(classes="flex flex-wrap gap-x-8 gap-y-1"):
        for (label, url), count in zip(links, counts, strict=True):
            with tag.a(
                href=str(url),
                classes="group flex items-baseline gap-1 no-underline",
            ):
                with tag.span(classes="font-semibold"):
                    if count is None:
                        with tag.span(
                            classes="loading loading-spinner loading-xs", role="status"
                        ):
                            pass
                    else:
                        text(f"{count:,}")
                with tag.span(
                    classes="text-sm text-base-content/60 group-hover:underline"
                ):
                    text(label)


@dataclass
class WorkItem:
    icon: str
    kind: str
    name: str
    reason: str
    url: URL
    rank: int
    since: datetime
    tone: str = "text-base-content/60"


def _case_work_item(request: Request, row: Row, now: datetime) -> WorkItem | None:
    (
        case,
        organization,
        _,
        _,
        _,
        unread,
        dispute_status,
        due_by,
        past_due,
        needs_action,
        dispute,
    ) = row
    deadline = due_by if dispute_status == DisputeStatus.needs_response else None
    overdue = deadline is not None and (past_due or deadline < now)
    ours_alone = deadline is not None and deadline - now < EVIDENCE_REVIEW_MARGIN
    if not (needs_action or ours_alone):
        return None
    item = WorkItem(
        icon="icon-message-square",
        kind=case_summary(case, None),
        name=organization.display_name,
        reason="Waiting on us",
        url=request.url_for("support_cases:detail", case_id=case.id),
        rank=2 if unread else 3,
        since=case.created_at,
    )
    if deadline is not None:
        item.since = deadline
        if overdue:
            item.icon = "icon-triangle-alert"
            item.reason = f"Evidence past due since {deadline:%b} {deadline.day}"
            item.tone = "text-error"
            item.rank = 0
        else:
            item.icon = "icon-calendar-clock"
            item.reason = f"Evidence due, {time_left(deadline - now).lower()}"
            item.rank = 1
            if ours_alone:
                item.tone = "text-warning"
    if unread:
        item.reason += " · New activity"
    return item


def _work_items(request: Request, overview: Overview) -> list[WorkItem]:
    now = utc_now()
    items = [
        item
        for row in overview.mine
        if (item := _case_work_item(request, row, now)) is not None
    ]
    for organization in overview.back_from_snooze:
        since = organization.status_updated_at or organization.created_at
        items.append(
            WorkItem(
                icon="icon-alarm-clock",
                kind="Organization review",
                name=organization.display_name,
                reason=f"Back from your snooze since {since:%b} {since.day}",
                url=request.url_for(
                    "organizations:detail", organization_id=organization.id
                ),
                rank=2,
                since=since,
            )
        )
    return sorted(items, key=lambda item: (item.rank, item.since))


def _work_summary(items: Sequence[WorkItem]) -> str:
    if not items:
        return "Nothing needs you right now."
    count = len(items)
    sentences = [f"{count} {'item needs' if count == 1 else 'items need'} you."]
    past_due = sum(item.rank == 0 for item in items)
    next_deadline = next((item for item in items if item.rank == 1), None)
    if past_due:
        sentences.append(f"{past_due} {'is' if past_due == 1 else 'are'} past due.")
    elif next_deadline is not None:
        remaining = time_left(next_deadline.since - utc_now()).lower()
        sentences.append(f"The next evidence deadline has {remaining}.")
    return " ".join(sentences)


def _render_work_row(item: WorkItem) -> None:
    with tag.a(
        href=str(item.url),
        classes="flex items-center gap-3 border-t border-base-300 px-1 py-2 text-sm no-underline hover:bg-muted",
    ):
        with tag.span(classes=f"{item.icon} shrink-0 {item.tone}"):
            pass
        with tag.div(
            classes="flex min-w-0 flex-1 flex-col gap-x-4 sm:flex-row sm:items-center sm:justify-between"
        ):
            with tag.div(classes="truncate"):
                with tag.span(classes="font-medium"):
                    text(item.kind)
                text(f" · {item.name}")
            with tag.div(classes=f"sm:whitespace-nowrap {item.tone}"):
                text(item.reason)


def _render_your_work(request: Request, overview: Overview | None) -> None:
    items = [] if overview is None else _work_items(request, overview)
    with tag.div(classes="flex flex-col"):
        with tag.div(classes="flex items-end justify-between gap-4 pb-3"):
            with tag.div(classes="flex flex-col"):
                with tag.h2(classes="text-lg font-semibold"):
                    text("Your work")
                with tag.p(classes="text-sm text-base-content/60"):
                    if overview is None:
                        with tag.span(
                            classes="loading loading-spinner loading-xs", role="status"
                        ):
                            pass
                    else:
                        text(_work_summary(items))
            if overview is not None and overview.mine:
                with tag.a(
                    href=str(
                        request.url_for("support_cases:list").include_query_params(
                            assigned="me"
                        )
                    ),
                    classes="link text-sm whitespace-nowrap",
                ):
                    text(f"View all {len(overview.mine)} cases")
        for item in items[:YOUR_WORK_LIMIT]:
            _render_work_row(item)
        if items:
            with tag.div(classes="border-t border-base-300"):
                pass


def _render_bar_chart(
    title: str, description: str, bars: Sequence[tuple[str, str, int]]
) -> None:
    peak = max((count for _, _, count in bars), default=0) or 1
    with tag.div(classes="rounded-xl border border-base-300 p-4 min-w-0"):
        with tag.div(classes="text-sm font-medium"):
            text(title)
        with tag.div(classes="text-xs text-base-content/60"):
            text(description)
        with tag.div(classes="mt-4 flex h-32 items-end gap-0.5 border-b"):
            for _, tip, count in bars:
                with tag.div(
                    classes="tooltip flex h-full min-w-0 flex-1 flex-col items-center justify-end gap-1",
                    data_tip=tip,
                ):
                    if count:
                        with tag.span(
                            classes="text-xs tabular-nums text-base-content/60"
                        ):
                            text(f"{count:,}")
                        with tag.div(
                            classes="w-full max-w-6 rounded-t bg-(--chart-2)",
                            style=f"height: calc({count / peak:.3f} * (100% - 1.25rem))",
                        ):
                            pass
        with tag.div(classes="mt-1 flex gap-0.5"):
            for label, _, _ in bars:
                with tag.div(
                    classes="min-w-0 flex-1 whitespace-pre-line text-center text-xs leading-tight text-base-content/60"
                ):
                    text(label)


def _render_charts(overview: Overview) -> None:
    with tag.div(classes="grid grid-cols-1 lg:grid-cols-2 gap-3"):
        _render_bar_chart(
            f"Dispute deadlines, next {DEADLINE_DAYS} days",
            "Disputes awaiting a response, by the processor's deadline (UTC)",
            [
                (
                    f"{day:%a}\n{day.day}",
                    f"{day:%a, %b} {day.day}: {count:,}",
                    count,
                )
                for day, count in overview.dispute_deadlines
            ],
        )
        _render_bar_chart(
            "Review queue by waiting time",
            "Organizations in review, by days since they entered review",
            [
                (label, f"{label}: {count:,}", count)
                for label, count in overview.review_ages
            ],
        )


@contextlib.contextmanager
def _section(title: str, view_all_url: URL) -> Generator[None]:
    with tag.div(classes="flex flex-col gap-3"):
        with tag.div(classes="flex items-center justify-between"):
            with tag.h2(classes="text-lg font-semibold"):
                text(title)
            with tag.a(href=str(view_all_url), classes="link link-hover text-sm"):
                text("View all")
        yield


def _render_empty(message: str) -> None:
    with tag.div(
        classes="rounded-xl border border-base-300 px-4 py-6 text-sm text-base-content/60"
    ):
        text(message)


def _render_organizations(
    request: Request,
    list_view: OrganizationListView,
    organizations: Sequence[Organization],
) -> None:
    with tag.div(classes="overflow-x-auto"):
        with tag.table(classes="table"):
            with tag.thead():
                with tag.tr():
                    with tag.th():
                        text("Organization")
                    with tag.th(classes="text-right"):
                        text("In review")
            with tag.tbody():
                for organization in organizations:
                    url = request.url_for(
                        "organizations:detail", organization_id=organization.id
                    )
                    with tag.tr():
                        with tag.td():
                            with tag.a(
                                href=str(url), classes="font-medium hover:underline"
                            ):
                                text(organization.display_name)
                            with tag.div(
                                classes="text-xs text-base-content/60 font-mono"
                            ):
                                text(organization.slug or "—")
                        with tag.td(classes="text-right whitespace-nowrap"):
                            text(f"{list_view.calculate_days_in_status(organization)}d")


def _render_overview(
    request: Request,
    overview: Overview | None = None,
    list_view: OrganizationListView | None = None,
) -> None:
    lazy_attrs: dict[str, Any] = (
        {
            "hx_get": str(request.url_for("index:overview")),
            "hx_trigger": "load",
            "hx_target": "this",
            "hx_swap": "outerHTML",
        }
        if overview is None
        else {}
    )
    with tag.div(classes="flex flex-col gap-8", **lazy_attrs):
        _render_your_work(request, overview)
        with tag.div(classes="flex flex-col gap-4"):
            with tag.h2(classes="text-lg font-semibold"):
                text("Across the team")
            _render_stats(request, overview)
            if overview is not None:
                _render_charts(overview)
        if overview is None or list_view is None:
            return
        cases_url = request.url_for("support_cases:list").include_query_params(
            status="needs_action"
        )
        with _section(
            "Appeals needing action",
            cases_url.include_query_params(type=SupportCaseType.review_appeal),
        ):
            if overview.appeals:
                render_cases_table(
                    request,
                    overview.appeals,
                    "recency",
                    status="needs_action",
                    type=SupportCaseType.review_appeal,
                )
            else:
                _render_empty("No appeals need action.")
        with _section(
            "Disputes needing action",
            cases_url.include_query_params(
                type=SupportCaseType.dispute, sort="evidence_due"
            ),
        ):
            if overview.disputes:
                render_cases_table(
                    request,
                    overview.disputes,
                    "evidence_due",
                    status="needs_action",
                    type=SupportCaseType.dispute,
                )
            else:
                _render_empty("No disputes need action.")
        with _section(
            "Longest in review",
            request.url_for("organizations:list").include_query_params(status="review"),
        ):
            if overview.organizations:
                _render_organizations(request, list_view, overview.organizations)
            else:
                _render_empty("No organizations are in review.")


GREETING_SCRIPT = (
    "init make a Date called now then set hour to now.getHours() then "
    "if hour >= 5 and hour < 12 put 'Good morning' into me "
    "else if hour >= 12 and hour < 18 put 'Good afternoon' into me "
    "else put 'Good evening' into me end"
)


def _first_name(email: str) -> str:
    return re.split(r"[._+-]", email.split("@")[0])[0].capitalize()


@router.get("/", name="index")
async def index(
    request: Request,
    user_session: BackofficeUserSession = Depends(get_admin),
) -> None:
    with layout(request, [], "index"):
        with tag.div(classes="flex flex-col gap-4"):
            with tag.div(classes="flex min-h-16 items-center justify-between gap-4"):
                with tag.div():
                    with tag.h1(classes="text-4xl"):
                        with tag.span(_=GREETING_SCRIPT):
                            text("Hello")
                        text(f", {_first_name(user_session.user.email)}")
                    with tag.p(classes="mt-1 text-sm text-base-content/60"):
                        text("Here is what needs attention today.")
                with tag.div(
                    hx_get=str(request.url_for("index:bufo")),
                    hx_trigger="load",
                    hx_target="this",
                    hx_swap="outerHTML",
                ):
                    pass
            _render_overview(request)


@router.get("/bufo", name="index:bufo")
async def bufo(request: Request) -> None:
    daily_bufo = await get_daily_bufo(utc_now().date())
    if daily_bufo is None:
        return
    with tag.figure(classes="flex items-center gap-3"):
        with tag.figcaption(classes="text-right"):
            with tag.div(
                classes="text-xs uppercase tracking-wide text-base-content/40"
            ):
                text("Daily bufo")
            with tag.div(classes="text-sm"):
                text(daily_bufo.name)
        with tag.img(src=daily_bufo.image, alt="", classes="size-16 object-contain"):
            pass


@router.get("/overview", name="index:overview")
async def overview(
    request: Request,
    session: AsyncSession = Depends(get_db_read_session),
    user_session: BackofficeUserSession = Depends(get_admin),
) -> None:
    def statement(
        status: str,
        due: str = "all",
        assigned: str = "all",
        case_type: str = "all",
        sort: str = "recency",
    ) -> Select[Row]:
        return cases_statement(
            status=status,
            due=due,
            assigned=assigned,
            assigned_user_id=user_session.user_id,
            viewer_user_id=user_session.user_id,
            case_type=case_type,
            sort=sort,
        )

    async def cases_needing_action(
        case_type: SupportCaseType, sort: str
    ) -> Sequence[Row]:
        result = await session.execute(
            statement("needs_action", case_type=case_type, sort=sort).limit(LIST_LIMIT)
        )
        return result.all()  # type: ignore[return-value]

    async def count_cases(status: str, due: str = "all", assigned: str = "all") -> int:
        return (
            await session.scalar(
                select(func.count()).select_from(
                    count_subquery(statement(status, due, assigned))
                )
            )
            or 0
        )

    deadline_counts = {
        day: count
        for day, count in await session.execute(
            dispute_deadlines_statement(DEADLINE_DAYS)
        )
    }
    today = utc_now().date()
    list_view = OrganizationListView(session)
    organization_counts = await list_view.get_status_counts()
    _render_overview(
        request,
        Overview(
            organizations_in_review=organization_counts.get(
                OrganizationStatus.REVIEW, 0
            ),
            cases_needing_action=await count_cases("needs_action"),
            disputes_due_soon=await count_cases("open", due="soon"),
            dispute_deadlines=[
                (day, deadline_counts.get(day, 0))
                for day in (today + timedelta(days=n) for n in range(DEADLINE_DAYS))
            ],
            review_ages=await list_view.get_review_age_counts(),
            mine=(await session.execute(statement("open", assigned="me"))).all(),  # type: ignore[arg-type]
            back_from_snooze=await list_view.get_back_from_snooze(user_session.user_id),
            appeals=await cases_needing_action(
                SupportCaseType.review_appeal, "recency"
            ),
            disputes=await cases_needing_action(
                SupportCaseType.dispute, "evidence_due"
            ),
            organizations=await list_view.get_longest_in_review(LIST_LIMIT),
        ),
        list_view,
    )
