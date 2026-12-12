import contextlib
import re
from collections.abc import Generator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from fastapi import Depends, Request
from sqlalchemy import Select, func, select
from starlette.datastructures import URL
from tagflow import classes, tag, text

from polar.kit.pagination import count_subquery
from polar.kit.utils import utc_now
from polar.models import BackofficeUserSession, Organization
from polar.models.dispute import EVIDENCE_REVIEW_MARGIN, DisputeStatus
from polar.models.organization import OrganizationStatus
from polar.models.support_case import SupportCaseType
from polar.postgres import AsyncSession, get_db_read_session

from ..dependencies import get_admin
from ..layout import layout
from ..organizations_v2.views.list_view import (
    REVIEW_WAIT_DAYS,
    OrganizationListView,
    review_age_filters,
)
from ..routing import BackofficeRouter
from ..support_cases.endpoints import render_cases_table
from ..support_cases.queries import Row, cases_statement, dispute_deadlines_statement
from .bufo import get_daily_bufo

router = BackofficeRouter()

LIST_LIMIT = 5
DEADLINE_DAYS = 14
APPEAL_WAIT_DAYS = 2
APPEAL_FILTERS = {
    "status": "needs_action",
    "type": SupportCaseType.review_appeal.value,
    "waiting": str(APPEAL_WAIT_DAYS),
}
DISPUTE_FILTERS = {"due": "soon"}


@dataclass
class Overview:
    organizations_in_review: int
    appeals_needing_action: int
    appeals_waiting: int
    disputes_awaiting_response: int
    disputes_due_soon: int
    dispute_deadlines: Sequence[tuple[date, int]]
    review_ages: Sequence[tuple[str, int]]
    appeals: Sequence[Row]
    disputes: Sequence[Row]
    organizations: Sequence[Organization]


def _reviews_url(request: Request) -> URL:
    return request.url_for("organizations:list").include_query_params(
        status="review", days_in_status=REVIEW_WAIT_DAYS
    )


def _appeals_url(request: Request) -> URL:
    return request.url_for("support_cases:list").include_query_params(
        **APPEAL_FILTERS, sort="oldest"
    )


def _disputes_url(request: Request) -> URL:
    return request.url_for("support_cases:list").include_query_params(
        **DISPUTE_FILTERS, sort="evidence_due"
    )


def _render_stats(request: Request, overview: Overview | None) -> None:
    labels = (
        f"reviews waiting {REVIEW_WAIT_DAYS}+ days",
        f"appeals waiting {APPEAL_WAIT_DAYS}+ days",
        f"disputes due within {EVIDENCE_REVIEW_MARGIN.days} days",
    )
    figures: Sequence[tuple[int, int] | None] = (
        [None] * len(labels)
        if overview is None
        else [
            (
                sum(count for _, count in overview.review_ages[1:]),
                overview.organizations_in_review,
            ),
            (overview.appeals_waiting, overview.appeals_needing_action),
            (overview.disputes_due_soon, overview.disputes_awaiting_response),
        ]
    )
    urls = (_reviews_url(request), _appeals_url(request), _disputes_url(request))
    with tag.div(classes="flex flex-wrap gap-x-8 gap-y-1"):
        for label, figure, url in zip(labels, figures, urls, strict=True):
            with tag.a(
                href=str(url), classes="group flex items-baseline gap-2 no-underline"
            ):
                with tag.span(classes="font-semibold"):
                    if figure is None:
                        with tag.span(
                            classes="loading loading-spinner loading-xs", role="status"
                        ):
                            pass
                    else:
                        text(f"{figure[0]:,}")
                with tag.span(
                    classes="text-sm text-base-content/60 group-hover:underline"
                ):
                    text(label if figure is None else f"of {figure[1]:,} {label}")


def _render_bar_chart(
    title: str, description: str, bars: Sequence[tuple[str, str, int, URL | None]]
) -> None:
    peak = max((count for _, _, count, _ in bars), default=0) or 1
    with tag.div(classes="rounded-xl border border-base-300 p-4 min-w-0"):
        with tag.div(classes="text-sm font-medium"):
            text(title)
        with tag.div(classes="text-xs text-base-content/60"):
            text(description)
        with tag.div(classes="mt-4 flex h-32 items-end gap-0.5 border-b"):
            for _, tip, count, url in bars:
                link: dict[str, Any] = {"href": str(url)} if url and count else {}
                with (tag.a if link else tag.div)(
                    classes="tooltip flex h-full min-w-0 flex-1 flex-col items-center justify-end gap-1",
                    data_tip=tip,
                    **link,
                ):
                    if link:
                        classes("group")
                    if count:
                        with tag.span(
                            classes="text-xs tabular-nums text-base-content/60"
                        ):
                            text(f"{count:,}")
                        with tag.div(
                            classes="w-full max-w-6 rounded-t bg-(--chart-2) group-hover:opacity-70",
                            style=f"height: calc({count / peak:.3f} * (100% - 1.25rem))",
                        ):
                            pass
        with tag.div(classes="mt-1 flex gap-0.5"):
            for label, _, _, _ in bars:
                with tag.div(
                    classes="min-w-0 flex-1 whitespace-pre-line text-center text-xs leading-tight text-base-content/60"
                ):
                    text(label)


def _render_charts(request: Request, overview: Overview) -> None:
    cases_url = request.url_for("support_cases:list")
    organizations_in_review_url = request.url_for(
        "organizations:list"
    ).include_query_params(status="review")
    with tag.div(classes="grid grid-cols-1 lg:grid-cols-2 gap-3"):
        _render_bar_chart(
            f"Dispute deadlines, next {DEADLINE_DAYS} days",
            "Disputes awaiting a response, by the processor's deadline (UTC)",
            [
                (
                    f"{day:%a}\n{day.day}",
                    f"{day:%a, %b} {day.day}: {count:,}",
                    count,
                    cases_url.include_query_params(
                        due=day.isoformat(), sort="evidence_due"
                    ),
                )
                for day, count in overview.dispute_deadlines
            ],
        )
        _render_bar_chart(
            "Review queue by waiting time",
            "Organizations in review, by days since they entered review",
            [
                (
                    label,
                    f"{label}: {count:,}",
                    count,
                    organizations_in_review_url.include_query_params(
                        days_in_status=days_in_status
                    ),
                )
                for days_in_status, (label, count) in zip(
                    review_age_filters(), overview.review_ages, strict=True
                )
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
        _render_stats(request, overview)
        if overview is None or list_view is None:
            return
        _render_charts(request, overview)
        with _section(
            f"Reviews waiting {REVIEW_WAIT_DAYS}+ days", _reviews_url(request)
        ):
            if overview.organizations:
                _render_organizations(request, list_view, overview.organizations)
            else:
                _render_empty(
                    f"No organization has been in review for {REVIEW_WAIT_DAYS} days."
                )
        with _section(
            f"Appeals waiting {APPEAL_WAIT_DAYS}+ days", _appeals_url(request)
        ):
            if overview.appeals:
                render_cases_table(
                    request, overview.appeals, "oldest", **APPEAL_FILTERS
                )
            else:
                _render_empty(
                    f"No appeal has waited {APPEAL_WAIT_DAYS} days for a reply."
                )
        with _section(
            f"Disputes due within {EVIDENCE_REVIEW_MARGIN.days} days",
            _disputes_url(request),
        ):
            if overview.disputes:
                render_cases_table(
                    request, overview.disputes, "evidence_due", **DISPUTE_FILTERS
                )
            else:
                _render_empty(
                    f"No dispute is due within {EVIDENCE_REVIEW_MARGIN.days} days."
                )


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
    def statement(status: str, sort: str = "recency", **filters: str) -> Select[Row]:
        return cases_statement(
            status=status,
            viewer_user_id=user_session.user_id,
            case_type=filters.get("type", "all"),
            dispute_status=filters.get("dispute_status", "all"),
            due=filters.get("due", "all"),
            waiting=filters.get("waiting", "all"),
            sort=sort,
        )

    async def rows(status: str, sort: str, **filters: str) -> Sequence[Row]:
        result = await session.execute(
            statement(status, sort, **filters).limit(LIST_LIMIT)
        )
        return result.all()  # type: ignore[return-value]

    async def count_cases(status: str, **filters: str) -> int:
        return (
            await session.scalar(
                select(func.count()).select_from(
                    count_subquery(statement(status, **filters))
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
            appeals_needing_action=await count_cases(
                "needs_action", type=SupportCaseType.review_appeal
            ),
            appeals_waiting=await count_cases(**APPEAL_FILTERS),
            disputes_awaiting_response=await count_cases(
                "open", dispute_status=DisputeStatus.needs_response
            ),
            disputes_due_soon=await count_cases("open", **DISPUTE_FILTERS),
            dispute_deadlines=[
                (day, deadline_counts.get(day, 0))
                for day in (today + timedelta(days=n) for n in range(DEADLINE_DAYS))
            ],
            review_ages=await list_view.get_review_age_counts(),
            appeals=await rows(sort="oldest", **APPEAL_FILTERS),
            disputes=await rows("open", "evidence_due", **DISPUTE_FILTERS),
            organizations=await list_view.get_longest_in_review(
                REVIEW_WAIT_DAYS, LIST_LIMIT
            ),
        ),
        list_view,
    )
