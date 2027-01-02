"""Enhanced organization list view with tabs and quick actions."""

import contextlib
import json
import uuid
from collections.abc import Generator, Sequence
from datetime import UTC, datetime
from typing import Any, Literal

import pycountry
from fastapi import Request
from sqlalchemy import Select, case, func, select
from tagflow import tag, text

from polar.models import Organization, PayoutAccount, Platform
from polar.models.organization import (
    FIRST_REVIEW_THRESHOLD_CENTS,
    OrganizationStatus,
)
from polar.postgres import AsyncSession

from ... import formatters
from ...components import (
    Tab,
    empty_state,
    input,
    status_badge,
    support_tier_badge,
    tab_nav,
)
from ..priority import Signals

FIRST_REVIEW_THRESHOLD_LABEL = formatters.currency(FIRST_REVIEW_THRESHOLD_CENTS, "usd")

# Shorter searches can't use the trigram indexes backing the name/slug/email
# `ILIKE` filters: pg_trgm extracts no trigram from a one- or two-character
# pattern, leaving a seq scan of the whole organizations table.
MIN_SEARCH_LENGTH = 3

DeletedFilter = Literal["exclude", "include", "only"]


REVIEW_AGE_BUCKETS: tuple[tuple[str, int | None], ...] = (
    ("0–1 days", 1),
    ("2–3 days", 3),
    ("4–7 days", 7),
    ("8–14 days", 14),
    ("15+ days", None),
)


def review_age_filters() -> dict[str, str]:
    filters: dict[str, str] = {}
    lower = 0
    for label, upper in REVIEW_AGE_BUCKETS:
        filters[str(lower) if upper is None else f"{lower}-{upper}"] = label
        lower = (upper or 0) + 1
    return filters


def apply_deleted_filter[*Ts](stmt: Select[*Ts], deleted: DeletedFilter) -> Select[*Ts]:
    if deleted == "only":
        return stmt.where(Organization.deleted_at.is_not(None))
    if deleted == "exclude":
        return stmt.where(Organization.deleted_at.is_(None))
    return stmt


class OrganizationListView:
    """Render the enhanced organization list view."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_status_counts(
        self, deleted: DeletedFilter = "exclude"
    ) -> dict[OrganizationStatus, int]:
        """Get count of organizations by status for tab badges.

        ``count()`` rather than ``count(id)`` so Postgres can answer from the
        partial status index instead of scanning the organizations table.
        """
        stmt = select(
            Organization.status,
            func.count().label("count"),
        ).group_by(Organization.status)
        stmt = apply_deleted_filter(stmt, deleted)
        result = await self.session.execute(stmt)
        return {row.status: row.count for row in result}  # type: ignore[misc]

    async def get_longest_in_review(self, limit: int) -> Sequence[Organization]:
        stmt = (
            select(Organization)
            .where(
                Organization.status == OrganizationStatus.REVIEW,
                Organization.deleted_at.is_(None),
            )
            .order_by(
                func.coalesce(Organization.status_updated_at, Organization.created_at)
            )
            .limit(limit)
        )
        return (await self.session.scalars(stmt)).all()

    async def get_review_age_counts(self) -> list[tuple[str, int]]:
        days = func.extract(
            "day",
            func.now()
            - func.coalesce(Organization.status_updated_at, Organization.created_at),
        )
        bucket = case(
            *(
                (days <= upper, index)
                for index, (_, upper) in enumerate(REVIEW_AGE_BUCKETS[:-1])
            ),
            else_=len(REVIEW_AGE_BUCKETS) - 1,
        ).label("bucket")
        stmt = (
            select(bucket, func.count())
            .where(
                Organization.status == OrganizationStatus.REVIEW,
                Organization.deleted_at.is_(None),
            )
            .group_by("bucket")
        )
        counts = {index: count for index, count in await self.session.execute(stmt)}
        return [
            (label, counts.get(index, 0))
            for index, (label, _) in enumerate(REVIEW_AGE_BUCKETS)
        ]

    async def get_distinct_countries(self) -> list[str]:
        """Get list of distinct countries across payout accounts."""
        stmt = select(PayoutAccount.country).distinct().order_by(PayoutAccount.country)
        result = await self.session.execute(stmt)
        return [row[0] for row in result.all()]

    def calculate_days_in_status(self, org: Organization) -> int:
        """Calculate how many days organization has been in current status."""
        if not org.status_updated_at:
            delta = datetime.now(UTC) - org.created_at
        else:
            delta = datetime.now(UTC) - org.status_updated_at
        return delta.days

    @contextlib.contextmanager
    def sortable_header(
        self,
        request: Request,
        label: str,
        sort_key: str,
        current_sort: str,
        current_direction: str,
        align: str = "left",
        status_param: str | None = None,
    ) -> Generator[None]:
        """Render a sortable table header with direction indicator."""
        is_active = current_sort == sort_key
        # Toggle direction: if currently ASC, next click is DESC
        next_direction = "desc" if (is_active and current_direction == "asc") else "asc"

        # Determine indicator
        if is_active:
            indicator = "arrow-up" if current_direction == "asc" else "arrow-down"
        else:
            indicator = "chevrons-up-down"

        align_class = {
            "left": "",
            "center": "text-center",
            "right": "text-right",
        }.get(align, "")

        # Build hx-vals with status filter if present
        hx_vals_dict = {"sort": sort_key, "direction": next_direction}
        if status_param is not None:
            hx_vals_dict["status"] = status_param

        hx_vals = json.dumps(hx_vals_dict)

        with tag.th(
            classes=f"cursor-pointer hover:text-foreground {align_class}",
            **{
                "hx-get": str(request.url_for("organizations:list")),
                "hx-vals": hx_vals,
                "hx-target": "#org-list",
                "hx-include": "#filter-form",
                "hx-push-url": "true",
            },
        ):
            justify = {
                "left": "justify-start",
                "center": "justify-center",
                "right": "justify-end",
            }.get(align, "justify-start")

            with tag.div(classes=f"flex items-center gap-1 {justify}"):
                text(label)
                indicator_opacity = "opacity-100" if is_active else "opacity-50"
                with tag.span(classes=f"icon-{indicator} {indicator_opacity}"):
                    pass

        yield

    def pagination_controls(
        self,
        request: Request,
        page: int,
        has_more: bool,
        current_sort: str,
        current_direction: str,
        status_param: str | None,
    ) -> None:
        """Render Previous/Next pagination buttons.

        Uses the limit+1 has_more detection so we never pay for a COUNT(*) just
        to render the page controls — works for tables of arbitrary size.
        """
        if page <= 1 and not has_more:
            return

        common_vals: dict[str, str | int] = {
            "sort": current_sort,
            "direction": current_direction,
        }
        if status_param is not None:
            common_vals["status"] = status_param

        def _nav_button(target_page: int, label: str, disabled: bool) -> None:
            def _content() -> None:
                if target_page < page:
                    with tag.span(classes="icon-chevron-left"):
                        pass
                text(label)
                if target_page > page:
                    with tag.span(classes="icon-chevron-right"):
                        pass

            if disabled:
                with tag.button(type="button", classes="btn btn-sm", disabled=True):
                    _content()
                return
            hx_vals = {**common_vals, "page": target_page}
            with tag.button(
                type="button",
                classes="btn btn-sm",
                hx_get=str(request.url_for("organizations:list")),
                hx_vals=json.dumps(hx_vals),
                hx_include="#filter-form",
                hx_target="#org-list",
                hx_push_url="true",
            ):
                _content()

        with tag.div(classes="flex justify-between items-center mt-4"):
            with tag.div(classes="text-sm text-muted-foreground"):
                text(f"Page {page}")
            with tag.div(classes="flex gap-2"):
                _nav_button(page - 1, "Previous", disabled=page <= 1)
                _nav_button(page + 1, "Next", disabled=not has_more)

    @contextlib.contextmanager
    def organization_row(
        self,
        request: Request,
        org: Organization,
        *,
        signals: Signals | None = None,
        has_open_case: bool = False,
        awaiting_reply: bool = False,
        link_to_case: bool = False,
        snoozed_by: str | None = None,
        show_snoozed_by: bool = False,
    ) -> Generator[None]:
        """Render a single organization row in the table.

        When ``signals`` is non-None the Review-tab Priority cell is rendered
        so the column count matches ``_render_org_list``'s Review-only header.
        """
        days_in_status = self.calculate_days_in_status(org)

        detail_url = str(
            request.url_for("organizations:detail", organization_id=org.id)
        )
        # From the Open cases tab, deep-link straight to the case thread.
        if link_to_case:
            detail_url += "?section=support_case"

        with tag.tr(classes="hover:bg-base-100"):
            # Organization name and status
            with tag.td():
                with tag.div(classes="flex flex-col gap-1"):
                    with tag.div(classes="flex items-center gap-2"):
                        with tag.a(
                            href=detail_url,
                            classes="font-medium hover:underline truncate max-w-[200px]",
                            title=org.display_name,
                        ):
                            text(org.display_name)
                        if org.is_first_review:
                            with tag.span(
                                classes="badge badge-warning",
                                title=(
                                    "First review — never reviewed before "
                                    f"or next review threshold is ≤ "
                                    f"{FIRST_REVIEW_THRESHOLD_LABEL}"
                                ),
                                **{"aria-label": "first review status"},
                            ):
                                text("First Review")
                        else:
                            with status_badge(org.status):
                                pass
                        # Appeal indicator
                        if (
                            org.review
                            and org.review.appeal_submitted_at
                            and not org.review.appeal_reviewed_at
                        ):
                            with tag.span(classes="badge badge-info"):
                                text("Appeal Pending")
                        # Open support case(s) — generic, not appeal-specific
                        if has_open_case:
                            with tag.span(classes="badge badge-warning"):
                                text("Open case")
                            if awaiting_reply:
                                with tag.span(
                                    classes="tooltip text-warning",
                                    data_tip="Awaiting reply",
                                ):
                                    with tag.span(
                                        classes="inline-block size-2 rounded-full bg-warning motion-safe:animate-pulse"
                                    ):
                                        pass
                        # Support tier (SLA priority) — paid tiers only
                        support_tier_badge(org.support_tier)
                    with tag.div(
                        classes="text-xs text-base-content/60 font-mono truncate max-w-[200px]",
                        title=org.slug,
                    ):
                        text(org.slug or "—")

            # Priority — Review tab only, sits next to Organization
            if signals is not None:
                tooltip = (
                    f"Aging {signals.aging_pts:.0f} + "
                    f"Risk {signals.risk_pts:.0f} + "
                    f"Payments {signals.payment_pts:.0f} + "
                    f"Fast Mover {signals.fast_mover_pts:.0f} + "
                    f"Held Payouts {signals.held_payout_pts:.0f} + "
                    f"Support Tier {signals.support_tier_pts:.0f}"
                )
                with tag.td(classes="text-sm font-medium text-center"):
                    with tag.span(title=tooltip):
                        text(f"{signals.priority:.0f}")

            # Country
            with tag.td(classes="text-sm"):
                if org.payout_account:
                    text(org.payout_account.country)
                else:
                    with tag.span(classes="text-base-content/40"):
                        text("—")

            # Created
            with tag.td(classes="text-sm"):
                days_old = (datetime.now(UTC) - org.created_at).days
                text(f"{days_old}d ago")

            # Days in status
            with tag.td(classes="text-sm text-center"):
                text(f"{days_in_status}d")

            if show_snoozed_by:
                with tag.td(classes="text-sm"):
                    if snoozed_by:
                        text(snoozed_by)
                    else:
                        with tag.span(classes="text-base-content/40"):
                            text("—")

            # Risk — hidden on Review tab (encoded in Priority breakdown)
            if signals is None:
                with tag.td(classes="text-sm text-center"):
                    if org.review and org.review.risk_score is not None:
                        risk = org.review.risk_score
                        if risk >= 75:
                            color = "text-error"
                        elif risk >= 50:
                            color = "text-warning"
                        else:
                            color = "text-success"
                        with tag.span(classes=f"font-medium {color}"):
                            text(str(risk))
                    else:
                        with tag.span(classes="text-base-content/40"):
                            text("—")

            # Total balance
            with tag.td(classes="text-sm text-right"):
                if org.total_balance is not None:
                    text(f"${org.total_balance / 100:,.2f}")
                else:
                    with tag.span(classes="text-base-content/40"):
                        text("—")

            # Actions
            with tag.td(classes="text-right"):
                with tag.a(
                    href=str(
                        request.url_for("organizations:detail", organization_id=org.id)
                    ),
                    classes="btn btn-ghost btn-sm",
                ):
                    text("View")
                    with tag.span(classes="icon-arrow-right"):
                        pass

        yield

    def render_status_tabs(
        self,
        request: Request,
        status_filter: OrganizationStatus | None,
        status_counts: dict[OrganizationStatus, int] | None,
        selected_open_cases: bool,
        open_cases_count: int,
        lazy_counts_url: str | None = None,
        oob: bool = False,
    ) -> None:
        def count_of(status: OrganizationStatus) -> int | None:
            if status_counts is None:
                return None
            return status_counts.get(status, 0)

        tabs = [
            Tab(
                label="All",
                url=str(request.url_for("organizations:list")),
                active=status_filter is None and not selected_open_cases,
                # Mirror the default list, which hides denied/blocked/offboarded
                # orgs (they have their own tabs) — otherwise the count overstates
                # the rows.
                count=(
                    sum(
                        count
                        for status, count in status_counts.items()
                        if status
                        not in (
                            OrganizationStatus.DENIED,
                            OrganizationStatus.BLOCKED,
                            OrganizationStatus.OFFBOARDED,
                        )
                    )
                    if status_counts is not None
                    else None
                ),
                loading=status_counts is None,
            ),
            Tab(
                label="Active",
                url=str(request.url_for("organizations:list")) + "?status=active",
                active=status_filter == OrganizationStatus.ACTIVE,
                count=count_of(OrganizationStatus.ACTIVE),
                loading=status_counts is None,
                badge_variant="success",
            ),
            Tab(
                label="Review",
                url=str(request.url_for("organizations:list")) + "?status=review",
                active=status_filter == OrganizationStatus.REVIEW,
                count=count_of(OrganizationStatus.REVIEW),
                loading=status_counts is None,
                badge_variant="warning",
            ),
            Tab(
                label="Snoozed",
                url=str(request.url_for("organizations:list")) + "?status=snoozed",
                active=status_filter == OrganizationStatus.SNOOZED,
                count=count_of(OrganizationStatus.SNOOZED),
                loading=status_counts is None,
                badge_variant="warning",
            ),
            Tab(
                label="Offboarding",
                url=str(request.url_for("organizations:list")) + "?status=offboarding",
                active=status_filter == OrganizationStatus.OFFBOARDING,
                count=count_of(OrganizationStatus.OFFBOARDING),
                loading=status_counts is None,
                badge_variant="warning",
            ),
            Tab(
                label="Offboarded",
                url=str(request.url_for("organizations:list")) + "?status=offboarded",
                active=status_filter == OrganizationStatus.OFFBOARDED,
                count=count_of(OrganizationStatus.OFFBOARDED),
                loading=status_counts is None,
                badge_variant="error",
            ),
            Tab(
                label="Denied",
                url=str(request.url_for("organizations:list")) + "?status=denied",
                active=status_filter == OrganizationStatus.DENIED,
                count=count_of(OrganizationStatus.DENIED),
                loading=status_counts is None,
                badge_variant="error",
            ),
            Tab(
                label="Blocked",
                url=str(request.url_for("organizations:list")) + "?status=blocked",
                active=status_filter == OrganizationStatus.BLOCKED,
                count=count_of(OrganizationStatus.BLOCKED),
                loading=status_counts is None,
                badge_variant="error",
            ),
            # Pushed to the right — a separate dimension from the status tabs.
            Tab(
                label="Open cases",
                url=str(request.url_for("organizations:list")) + "?status=open_cases",
                active=selected_open_cases,
                count=open_cases_count,
                badge_variant="warning",
                extra_classes="ml-auto",
            ),
        ]

        attributes: dict[str, Any] = {"id": "org-status-tabs"}
        if oob:
            attributes["hx_swap_oob"] = "true"
        if status_counts is None:
            with tab_nav(
                tabs,
                hx_get=lazy_counts_url,
                hx_trigger="load",
                hx_target="this",
                hx_swap="outerHTML",
                **attributes,
            ):
                pass
        else:
            with tab_nav(tabs, **attributes):
                pass

    @contextlib.contextmanager
    def render(
        self,
        request: Request,
        organizations: list[Organization],
        status_filter: OrganizationStatus | None,
        status_counts: dict[OrganizationStatus, int] | None,
        page: int,
        has_more: bool,
        current_sort: str = "priority",
        current_direction: str = "asc",
        countries: list[str] | None = None,
        selected_country: str | None = None,
        platforms: Sequence[Platform] = (),
        selected_platform_id: uuid.UUID | None = None,
        selected_first_reviews: str | None = None,
        selected_q: str | None = None,
        selected_risk_level: str | None = None,
        selected_days_in_status: str | None = None,
        selected_has_appeal: str | None = None,
        selected_flagged_names: str | None = None,
        selected_held_payouts: str | None = None,
        selected_snoozed_by: str = "",
        snoozed_by_options: list[tuple[str, str]] | None = None,
        snoozed_by_org: dict[uuid.UUID, str] | None = None,
        selected_deleted: DeletedFilter = "exclude",
        signals_by_org: dict[uuid.UUID, Signals] | None = None,
        open_case_org_ids: set[uuid.UUID] | None = None,
        awaiting_reply_org_ids: set[uuid.UUID] | None = None,
        selected_open_cases: bool = False,
        open_cases_count: int = 0,
        search_too_short: bool = False,
        lazy_counts_url: str | None = None,
    ) -> Generator[None]:
        """Render the complete list view."""

        with tag.h1(classes="text-3xl font-bold"):
            text("Organizations")

        self.render_status_tabs(
            request,
            status_filter,
            status_counts,
            selected_open_cases,
            open_cases_count,
            lazy_counts_url=lazy_counts_url,
        )

        # Search and filters section
        with tag.div():
            # Preserve `status` via hx-vals, not a hidden input: with
            # `change from:.filter-select` HTMX may serialize from the
            # select and drop sibling form inputs, leaking Snoozed orgs
            # into the Review tab.
            form_attrs: dict[str, Any] = {
                "id": "filter-form",
                "hx_get": str(request.url_for("organizations:list")),
                "hx_trigger": "submit, change from:.filter-select",
                "hx_target": "#org-list",
                "hx_push_url": "true",
            }
            if status_filter is not None:
                form_attrs["hx_vals"] = json.dumps({"status": status_filter.value})
            elif selected_open_cases:
                form_attrs["hx_vals"] = json.dumps({"status": "open_cases"})

            with tag.form(**form_attrs):
                # Search bar with filter toggle
                with tag.div(classes="flex gap-3"):
                    # Search input
                    with tag.div(classes="flex-1"):
                        search_attrs: dict[str, str] = {
                            "type": "search",
                            "placeholder": ("Search organizations by name or slug..."),
                            "classes": "input input-bordered w-full",
                            "name": "q",
                            "hx-trigger": "keyup changed delay:300ms",
                        }
                        if selected_q:
                            search_attrs["value"] = selected_q
                        with tag.input(**search_attrs):
                            pass

                    if snoozed_by_options:
                        with tag.select(
                            classes="select select-bordered w-48 filter-select",
                            name="snoozed_by",
                            aria_label="Snoozed by",
                        ):
                            for (
                                snoozed_by_value,
                                snoozed_by_label,
                            ) in snoozed_by_options:
                                with tag.option(
                                    value=snoozed_by_value,
                                    selected=selected_snoozed_by == snoozed_by_value,
                                ):
                                    text(f"Snoozed by: {snoozed_by_label}")

                    # Advanced filters toggle button
                    with tag.button(
                        type="button",
                        id="filter-toggle-btn",
                        classes="btn btn-outline gap-2",
                        _="on click toggle .hidden on #advanced-filters",
                    ):
                        with tag.svg(
                            xmlns="http://www.w3.org/2000/svg",
                            classes="h-5 w-5",
                            fill="none",
                            viewBox="0 0 24 24",
                            stroke="currentColor",
                        ):
                            with tag.path(
                                **{
                                    "stroke-linecap": "round",
                                    "stroke-linejoin": "round",
                                    "stroke-width": "2",
                                    "d": "M3 4a1 1 0 011-1h16a1 1 0 011 1v2.586a1 1 0 01-.293.707l-6.414 6.414a1 1 0 00-.293.707V17l-4 4v-6.586a1 1 0 00-.293-.707L3.293 7.293A1 1 0 013 6.586V4z",
                                }
                            ):
                                pass
                        text("Filters")

                    # Clear all button
                    with tag.button(
                        type="button",
                        id="clear-filters-btn",
                        classes="btn btn-ghost",
                        _="on click set value of <input.filter-input/> to '' then set value of <select.filter-select/> to '' then trigger submit on #filter-form",
                    ):
                        text("Clear")

                # Advanced filters (hidden by default)
                with tag.div(
                    id="advanced-filters",
                    classes="hidden mt-4 p-4 bg-base-200 rounded-lg",
                ):
                    with tag.div(classes="space-y-3"):
                        # Row 1: Basic filters
                        with tag.div(classes="grid grid-cols-1 md:grid-cols-3 gap-3"):
                            # Country filter
                            with tag.div():
                                with tag.label(classes="label"):
                                    with tag.span(
                                        classes="label-text text-xs font-semibold"
                                    ):
                                        text("Country")
                                with tag.select(
                                    classes="select select-bordered select-sm w-full filter-select",
                                    name="country",
                                ):
                                    with tag.option(value=""):
                                        text("All Countries")
                                    if countries:
                                        for country_code in countries:
                                            country = pycountry.countries.get(
                                                alpha_2=country_code
                                            )
                                            display_name = (
                                                country.name
                                                if country
                                                else country_code
                                            )
                                            option_attrs = {"value": country_code}
                                            if selected_country == country_code:
                                                option_attrs["selected"] = ""
                                            with tag.option(**option_attrs):
                                                text(f"{country_code} - {display_name}")

                            # Risk filter
                            with tag.div():
                                with tag.label(classes="label"):
                                    with tag.span(
                                        classes="label-text text-xs font-semibold"
                                    ):
                                        text("Risk Level")
                                with tag.select(
                                    classes="select select-bordered select-sm w-full filter-select",
                                    name="risk_level",
                                ):
                                    for opt_value, opt_label in (
                                        ("", "All Risk Levels"),
                                        ("high", "High (≥75)"),
                                        ("medium", "Medium (50-74)"),
                                        ("low", "Low (<50)"),
                                        ("unscored", "Unscored"),
                                    ):
                                        opt_attrs: dict[str, str] = {"value": opt_value}
                                        if (selected_risk_level or "") == opt_value:
                                            opt_attrs["selected"] = ""
                                        with tag.option(**opt_attrs):
                                            text(opt_label)

                            # Days in status
                            with tag.div():
                                with tag.label(classes="label"):
                                    with tag.span(
                                        classes="label-text text-xs font-semibold"
                                    ):
                                        text("Days in Status")
                                with tag.select(
                                    classes="select select-bordered select-sm w-full filter-select",
                                    name="days_in_status",
                                ):
                                    duration_options = {
                                        "": "Any Duration",
                                        "1": ">1 day",
                                        "3": ">3 days",
                                        "7": ">7 days",
                                        "30": ">30 days",
                                    }
                                    selected_review_age = review_age_filters().get(
                                        selected_days_in_status or ""
                                    )
                                    if selected_days_in_status and selected_review_age:
                                        duration_options.setdefault(
                                            selected_days_in_status, selected_review_age
                                        )
                                    for (
                                        opt_value,
                                        opt_label,
                                    ) in duration_options.items():
                                        opt_attrs = {"value": opt_value}
                                        if (selected_days_in_status or "") == opt_value:
                                            opt_attrs["selected"] = ""
                                        with tag.option(**opt_attrs):
                                            text(opt_label)

                        # Row 2: Appeal filter
                        with tag.div(classes="grid grid-cols-1 md:grid-cols-3 gap-3"):
                            # Has appeal
                            with tag.div():
                                with tag.label(classes="label"):
                                    with tag.span(
                                        classes="label-text text-xs font-semibold"
                                    ):
                                        text("Appeal Status")
                                with tag.select(
                                    classes="select select-bordered select-sm w-full filter-select",
                                    name="has_appeal",
                                ):
                                    for opt_value, opt_label in (
                                        ("", "All"),
                                        ("pending", "Pending Appeal"),
                                        ("reviewed", "Reviewed"),
                                        ("none", "No Appeal"),
                                    ):
                                        opt_attrs = {"value": opt_value}
                                        if (selected_has_appeal or "") == opt_value:
                                            opt_attrs["selected"] = ""
                                        with tag.option(**opt_attrs):
                                            text(opt_label)

                            # Deleted
                            with tag.div():
                                with tag.label(classes="label"):
                                    with tag.span(
                                        classes="label-text text-xs font-semibold"
                                    ):
                                        text("Deleted")
                                with tag.select(
                                    classes="select select-bordered select-sm w-full filter-select",
                                    name="deleted",
                                ):
                                    for opt_value, opt_label in (
                                        ("exclude", "Exclude Deleted"),
                                        ("include", "Include Deleted"),
                                        ("only", "Only Deleted"),
                                    ):
                                        opt_attrs = {"value": opt_value}
                                        if selected_deleted == opt_value:
                                            opt_attrs["selected"] = ""
                                        with tag.option(**opt_attrs):
                                            text(opt_label)

                            with tag.div():
                                with tag.label(classes="label"):
                                    with tag.span(
                                        classes="label-text text-xs font-semibold"
                                    ):
                                        text("Flagged Names")
                                with tag.select(
                                    classes="select select-bordered select-sm w-full filter-select",
                                    name="flagged_names",
                                ):
                                    for opt_value, opt_label in (
                                        ("", "All"),
                                        ("true", "Has flagged names"),
                                    ):
                                        opt_attrs = {"value": opt_value}
                                        if (selected_flagged_names or "") == opt_value:
                                            opt_attrs["selected"] = ""
                                        with tag.option(**opt_attrs):
                                            text(opt_label)

                            if platforms:
                                with tag.div():
                                    with tag.label(
                                        classes="label text-xs font-semibold",
                                        **{"for": "platform_id"},
                                    ):
                                        text("Platform")
                                    with input.select(
                                        [(p.name, str(p.id)) for p in platforms],
                                        str(selected_platform_id)
                                        if selected_platform_id
                                        else None,
                                        placeholder="All Platforms",
                                        classes="select-bordered select-sm w-full filter-select",
                                        id="platform_id",
                                        name="platform_id",
                                    ):
                                        pass

                            # Only meaningful on the Review tab
                            if status_filter == OrganizationStatus.REVIEW:
                                with tag.div():
                                    with tag.label(classes="label"):
                                        with tag.span(
                                            classes="label-text text-xs font-semibold"
                                        ):
                                            text("First Reviews")
                                    with tag.select(
                                        classes="select select-bordered select-sm w-full filter-select",
                                        name="first_reviews",
                                    ):
                                        for opt_value, opt_label in (
                                            ("", "All reviews"),
                                            ("true", "Only first reviews"),
                                            ("false", "Exclude first reviews"),
                                        ):
                                            opt_attrs = {"value": opt_value}
                                            if (
                                                selected_first_reviews or ""
                                            ) == opt_value:
                                                opt_attrs["selected"] = ""
                                            with tag.option(**opt_attrs):
                                                text(opt_label)

                            if status_filter in (
                                OrganizationStatus.REVIEW,
                                OrganizationStatus.SNOOZED,
                            ):
                                with tag.div():
                                    with tag.label(classes="label"):
                                        with tag.span(
                                            classes="label-text text-xs font-semibold"
                                        ):
                                            text("Held Payouts")
                                    with tag.select(
                                        classes="select select-bordered select-sm w-full filter-select",
                                        name="held_payouts",
                                    ):
                                        for opt_value, opt_label in (
                                            ("", "All"),
                                            ("true", "Has held payouts"),
                                        ):
                                            opt_attrs = {"value": opt_value}
                                            if (
                                                selected_held_payouts or ""
                                            ) == opt_value:
                                                opt_attrs["selected"] = ""
                                            with tag.option(**opt_attrs):
                                                text(opt_label)

        self._render_org_list(
            request,
            organizations,
            status_filter,
            page,
            has_more,
            current_sort,
            current_direction,
            signals_by_org,
            open_case_org_ids,
            awaiting_reply_org_ids,
            selected_open_cases,
            search_too_short,
            snoozed_by_org,
        )

        yield

    def _render_org_list(
        self,
        request: Request,
        organizations: list[Organization],
        status_filter: OrganizationStatus | None,
        page: int,
        has_more: bool,
        current_sort: str,
        current_direction: str,
        signals_by_org: dict[uuid.UUID, Signals] | None = None,
        open_case_org_ids: set[uuid.UUID] | None = None,
        awaiting_reply_org_ids: set[uuid.UUID] | None = None,
        selected_open_cases: bool = False,
        search_too_short: bool = False,
        snoozed_by_org: dict[uuid.UUID, str] | None = None,
    ) -> None:
        """Render the ``#org-list`` block — table with Review-only columns.

        Shared by ``render`` (full page) and ``render_table_only`` (HTMX
        partial swap), so both paths agree on column count.
        """
        signals_by_org = signals_by_org or {}
        open_case_org_ids = open_case_org_ids or set()
        awaiting_reply_org_ids = awaiting_reply_org_ids or set()
        is_review_tab = status_filter == OrganizationStatus.REVIEW
        is_snoozed_tab = status_filter == OrganizationStatus.SNOOZED
        snoozed_by_org = snoozed_by_org or {}
        # "Open cases" isn't an OrganizationStatus, so carry it as the status
        # query value to preserve the selection across HTMX sort/pagination.
        status_param = (
            status_filter.value
            if status_filter is not None
            else ("open_cases" if selected_open_cases else None)
        )

        with tag.div(id="org-list", classes="overflow-x-auto"):
            if not organizations:
                if search_too_short:
                    with empty_state(
                        "Keep Typing",
                        f"Enter at least {MIN_SEARCH_LENGTH} characters to search.",
                    ):
                        pass
                else:
                    with empty_state(
                        "No Organizations Found",
                        "No organizations match your current filters.",
                    ):
                        pass
            else:
                with tag.table(classes="table table-zebra w-full"):
                    with tag.thead():
                        with tag.tr():
                            with self.sortable_header(
                                request,
                                "Organization",
                                "name",
                                current_sort,
                                current_direction,
                                status_param=status_param,
                            ):
                                pass

                            # Priority sits next to Organization on the Review
                            # tab — primary sort, eye lands here second.
                            if is_review_tab:
                                with self.sortable_header(
                                    request,
                                    "Priority",
                                    "priority",
                                    current_sort,
                                    current_direction,
                                    "center",
                                    status_param=status_param,
                                ):
                                    pass

                            with self.sortable_header(
                                request,
                                "Country",
                                "country",
                                current_sort,
                                current_direction,
                                status_param=status_param,
                            ):
                                pass

                            with self.sortable_header(
                                request,
                                "Created",
                                "created",
                                current_sort,
                                current_direction,
                                status_param=status_param,
                            ):
                                pass

                            with self.sortable_header(
                                request,
                                "In Status",
                                "status_duration",
                                current_sort,
                                current_direction,
                                "center",
                                status_param=status_param,
                            ):
                                pass

                            if is_snoozed_tab:
                                with tag.th():
                                    text("Snoozed By")

                            # Risk hidden on Review tab — it's already
                            # encoded in the Priority breakdown tooltip.
                            if not is_review_tab:
                                with self.sortable_header(
                                    request,
                                    "Risk",
                                    "risk",
                                    current_sort,
                                    current_direction,
                                    "center",
                                    status_param=status_param,
                                ):
                                    pass

                            with self.sortable_header(
                                request,
                                "Balance",
                                "total_balance",
                                current_sort,
                                current_direction,
                                "right",
                                status_param=status_param,
                            ):
                                pass

                            with tag.th(classes="text-right"):
                                text("Actions")

                    with tag.tbody():
                        for org in organizations:
                            with self.organization_row(
                                request,
                                org,
                                signals=signals_by_org.get(org.id),
                                has_open_case=org.id in open_case_org_ids,
                                awaiting_reply=org.id in awaiting_reply_org_ids,
                                link_to_case=selected_open_cases,
                                snoozed_by=snoozed_by_org.get(org.id),
                                show_snoozed_by=is_snoozed_tab,
                            ):
                                pass

                self.pagination_controls(
                    request,
                    page,
                    has_more,
                    current_sort,
                    current_direction,
                    status_param,
                )

    @contextlib.contextmanager
    def render_table_only(
        self,
        request: Request,
        organizations: list[Organization],
        status_filter: OrganizationStatus | None,
        page: int,
        has_more: bool,
        current_sort: str = "priority",
        current_direction: str = "asc",
        *,
        signals_by_org: dict[uuid.UUID, Signals] | None = None,
        open_case_org_ids: set[uuid.UUID] | None = None,
        awaiting_reply_org_ids: set[uuid.UUID] | None = None,
        selected_open_cases: bool = False,
        search_too_short: bool = False,
        snoozed_by_org: dict[uuid.UUID, str] | None = None,
    ) -> Generator[None]:
        """Render only the organization table (for HTMX updates)."""

        self._render_org_list(
            request,
            organizations,
            status_filter,
            page,
            has_more,
            current_sort,
            current_direction,
            signals_by_org,
            open_case_org_ids,
            awaiting_reply_org_ids,
            selected_open_cases,
            search_too_short,
            snoozed_by_org,
        )

        yield


__all__ = ["MIN_SEARCH_LENGTH", "OrganizationListView"]
