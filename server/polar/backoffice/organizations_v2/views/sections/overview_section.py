"""Overview section with review, payment, setup/checklist and profile cards."""

import contextlib
import json
from collections.abc import Callable, Generator, Sequence
from datetime import datetime
from urllib.parse import urlparse

from fastapi import Request
from tagflow import tag, text

from polar.enums import PayoutAccountStatus
from polar.models import (
    Organization,
    OrganizationDomain,
    OrganizationEmail,
    OrganizationReviewFeedback,
)
from polar.models.organization_risk_signal import OrganizationRiskSignal
from polar.models.payment import PaymentStatus
from polar.organization_review.collectors.setup import is_on_verified_domain
from polar.organization_review.report import AnyAgentReport
from polar.organization_review.schemas import DimensionAssessment, ReviewVerdict
from polar.organization_review.thresholds import (
    AUTH_RATE,
    CHARGEBACK_RATE,
    DISPUTE_RATE,
    P50_RISK,
    P90_RISK,
    REFUND_RATE,
    thresholds_for_prompt,
)

from ....components import button, card, lazy_card
from ....components._metric_card import Variant
from ._shared import (
    DECISION_BADGE,
    RISK_LEVEL_BADGE,
    ChecklistMixin,
    render_checklist_row,
    render_review_context_badge,
)
from .risk_signals import render_risk_signals_block

AuthOutcome = tuple[PaymentStatus, str | None, int, int]
AUTH_BREAKDOWN_TOP_REASONS = 8

_PAYOUT_STATUS_DOTS = {
    PayoutAccountStatus.ready: "bg-success",
    PayoutAccountStatus.under_review: "bg-warning",
    PayoutAccountStatus.incomplete: "bg-warning",
    PayoutAccountStatus.paused: "bg-error",
}


class OverviewSection(ChecklistMixin):
    """Render the overview section with AI review as the primary content."""

    def __init__(
        self,
        organization: Organization,
        orders_count: int = 0,
        unrefunded_orders_count: int = 0,
        agent_report: AnyAgentReport | None = None,
        agent_reviewed_at: datetime | None = None,
        human_feedback: OrganizationReviewFeedback | None = None,
        has_open_appeal_case: bool = False,
        risk_signals: Sequence[OrganizationRiskSignal] = (),
        shared_organizations: Sequence[Organization] = (),
        organization_domains: Sequence[OrganizationDomain] = (),
        support_email: OrganizationEmail | None = None,
    ) -> None:
        self.org = organization
        self.orders_count = orders_count
        self.unrefunded_orders_count = unrefunded_orders_count
        self.agent_report = agent_report
        self.agent_reviewed_at = agent_reviewed_at
        self.human_feedback = human_feedback
        self.has_open_appeal_case = has_open_appeal_case
        self.risk_signals = risk_signals
        self.shared_organizations = shared_organizations
        self.organization_domains = organization_domains
        self.support_email = support_email

    # ------------------------------------------------------------------
    # Full-width: Organization Review card (primary content)
    # ------------------------------------------------------------------

    @staticmethod
    def _render_dimension_card(dim: DimensionAssessment) -> None:
        """Render a single dimension with risk-level visual accent."""
        name = dim.dimension.value.replace("_", " ").title()
        risk = dim.risk_level.value
        badge_class = RISK_LEVEL_BADGE.get(risk, "badge-ghost")

        # Left border accent: red for HIGH, yellow for MEDIUM, none for LOW
        border_accent = {
            "HIGH": "border-l-4 border-l-error",
            "MEDIUM": "border-l-4 border-l-warning",
            "LOW": "",
        }.get(risk, "")

        with tag.div(classes=f"border border-base-200 rounded p-3 {border_accent}"):
            with tag.div(classes="flex items-center justify-between mb-1"):
                with tag.span(classes="text-sm font-medium"):
                    text(name)
                with tag.div(classes="flex items-center gap-2"):
                    with tag.div(classes=f"badge badge-sm {badge_class}"):
                        text(risk)
                    with tag.span(classes="text-xs text-base-content/60"):
                        text(f"{dim.confidence:.0%}")

            if dim.findings:
                with tag.ul(classes="list-disc list-inside text-xs space-y-0.5 mt-1"):
                    for finding in dim.findings:
                        with tag.li():
                            text(finding)

    @contextlib.contextmanager
    def organization_review_card(self, request: Request) -> Generator[None]:
        """Full-width AI review card — the primary decision content."""

        with card(bordered=True):
            if self.has_open_appeal_case:
                support_case_url = (
                    str(
                        request.url_for(
                            "organizations:detail", organization_id=self.org.id
                        )
                    )
                    + "?section=support_case"
                )
                with tag.a(
                    href=support_case_url,
                    classes="mb-4 flex items-center justify-between gap-3 "
                    "rounded-lg border border-warning/40 bg-warning/5 px-4 py-3 "
                    "hover:bg-warning/10 transition-colors",
                ):
                    with tag.span(classes="flex items-center gap-2.5 min-w-0"):
                        with tag.span(classes="icon-message-square text-warning"):
                            pass
                        with tag.span(
                            classes="text-sm font-medium text-base-content/60"
                        ):
                            text("Human-review support case")
                    with tag.span(
                        classes="flex items-center gap-1 flex-none "
                        "text-sm text-base-content/60"
                    ):
                        text("View case")
                        with tag.span(classes="icon-arrow-right text-xs"):
                            pass

            # --- No agent report: show fallback from org.review ---
            if self.agent_report is None:
                if self.org.review:
                    review = self.org.review

                    # Header with timestamp
                    with tag.div(classes="flex items-center justify-between mb-4"):
                        with tag.h2(classes="text-lg font-bold"):
                            text("Organization Review")
                        if review.validated_at:
                            with tag.span(classes="text-xs text-base-content/60"):
                                text(review.validated_at.strftime("%Y-%m-%d %H:%M UTC"))

                    # Verdict badge + risk score
                    with tag.div(classes="flex items-center gap-4 mb-4"):
                        verdict_str = (
                            review.verdict.value
                            if hasattr(review.verdict, "value")
                            else str(review.verdict or "N/A")
                        )
                        fallback_badge = (
                            "badge-error" if verdict_str == "FAIL" else "badge-neutral"
                        )
                        with tag.div(classes=f"badge {fallback_badge} badge-lg"):
                            text(verdict_str)

                        if review.risk_score is not None:
                            with tag.div(classes="flex items-center gap-1"):
                                with tag.span(classes="text-sm text-base-content/60"):
                                    text("Risk:")
                                with tag.span(classes="text-sm font-semibold"):
                                    text(f"{float(review.risk_score):.0f}/100")

                    # Assessment reason (as summary paragraph)
                    if review.reason:
                        with tag.p(classes="text-sm mb-4"):
                            text(review.reason)

                    # Violated sections (inline comma-separated)
                    if review.violated_sections:
                        with tag.div(classes="mb-4"):
                            with tag.span(
                                classes="text-sm font-medium text-base-content/70"
                            ):
                                text("Violated sections: ")
                            with tag.span(classes="text-sm"):
                                text(", ".join(review.violated_sections))

                    # Appeal information
                    if review.appeal_submitted_at:
                        with tag.div(
                            classes="mt-4 p-3 border-l-4 border-base-300 bg-base-100 rounded"
                        ):
                            with tag.div(classes="font-semibold mb-1"):
                                text("Appeal Submitted")
                            if review.appeal_reason:
                                with tag.div(classes="text-sm text-base-content/70"):
                                    text(review.appeal_reason)
                            if review.appeal_reviewed_at:
                                with tag.div(classes="mt-2 text-sm"):
                                    with tag.span(classes="font-semibold"):
                                        text(f"Decision: {review.appeal_decision}")

                    # Model info
                    if review.model_used:
                        with tag.div(
                            classes="flex flex-wrap gap-3 text-xs text-base-content/60 pt-3 border-t border-base-200"
                        ):
                            with tag.span():
                                text(f"Model: {review.model_used}")

                    # Organization details snapshot (collapsible)
                    if review.organization_details_snapshot:
                        with tag.details(classes="mt-4"):
                            with tag.summary(
                                classes="text-xs text-base-content/60 cursor-pointer hover:text-base-content"
                            ):
                                text("View data snapshot used for this review")
                            with tag.pre(
                                classes="text-xs bg-base-200 p-4 rounded mt-2 overflow-x-auto max-h-96 overflow-y-auto"
                            ):
                                text(
                                    json.dumps(
                                        review.organization_details_snapshot,
                                        indent=2,
                                        default=str,
                                    )
                                )
                else:
                    with tag.div(classes="flex items-center justify-between mb-4"):
                        with tag.h2(classes="text-lg font-bold"):
                            text("Organization Review")
                    with tag.p(classes="text-sm text-base-content/60 mb-4"):
                        text("No agent review yet")

                render_risk_signals_block(self.risk_signals)

                yield
                return

            # --- Agent report present ---
            ar = self.agent_report
            review_report = ar.report
            usage = ar.usage

            # Header with timestamp
            with tag.div(classes="flex items-center justify-between mb-4"):
                with tag.div(classes="flex items-center gap-2"):
                    with tag.h2(classes="text-lg font-bold"):
                        text("Organization Review")
                    render_review_context_badge(ar.review_type)
                if self.agent_reviewed_at:
                    with tag.span(classes="text-xs text-base-content/60"):
                        text(self.agent_reviewed_at.strftime("%Y-%m-%d %H:%M UTC"))

            # Verdict + risk level — prominent inline
            has_missing = bool(self.missing_items)
            with tag.div(classes="flex flex-wrap items-center gap-x-4 gap-y-2 mb-4"):
                verdict = review_report.verdict.value
                if verdict == ReviewVerdict.APPROVE.value and has_missing:
                    badge_class = "badge-neutral"
                    display_verdict = "APPROVE (checklist incomplete)"
                elif verdict == ReviewVerdict.DENY.value:
                    badge_class = "badge-error"
                    display_verdict = verdict
                else:
                    badge_class = "badge-neutral"
                    display_verdict = verdict
                with tag.div(classes="flex items-center gap-1 whitespace-nowrap"):
                    with tag.span(classes="text-sm text-base-content/60"):
                        text("AI Verdict:")
                    with tag.div(classes=f"badge {badge_class} badge-sm"):
                        text(display_verdict)

                risk_level = review_report.overall_risk_level.value
                risk_badge_class = RISK_LEVEL_BADGE.get(risk_level, "badge-ghost")
                with tag.div(classes="flex items-center gap-1 whitespace-nowrap"):
                    with tag.span(classes="text-sm text-base-content/60"):
                        text("AI Risk:")
                    with tag.div(classes=f"badge {risk_badge_class} badge-sm"):
                        text(risk_level)

                if self.human_feedback and self.human_feedback.decision:
                    decision = self.human_feedback.decision.value
                    decision_badge_class = DECISION_BADGE.get(decision, "badge-ghost")
                    with tag.div(classes="flex items-center gap-1 whitespace-nowrap"):
                        with tag.span(classes="text-sm text-base-content/60"):
                            text("Human Decision:")
                        with tag.div(classes=f"badge {decision_badge_class} badge-sm"):
                            text(decision)

            # Summary
            if review_report.summary:
                with tag.p(classes="text-sm mb-4"):
                    text(review_report.summary)

            # Violated sections
            if review_report.violated_sections:
                with tag.div(classes="mb-4"):
                    with tag.span(classes="text-sm font-medium text-base-content/70"):
                        text("Violated sections: ")
                    with tag.span(classes="text-sm"):
                        text(", ".join(review_report.violated_sections))

            # Dimensions — sorted by risk (HIGH first), 1 per row
            if review_report.dimensions:
                risk_order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
                sorted_dims = sorted(
                    review_report.dimensions,
                    key=lambda d: risk_order.get(d.risk_level.value, 3),
                )

                elevated = [
                    d for d in sorted_dims if d.risk_level.value in ("HIGH", "MEDIUM")
                ]
                low = [d for d in sorted_dims if d.risk_level.value == "LOW"]

                with tag.div(classes="mb-4"):
                    with tag.h3(classes="text-sm font-bold mb-3"):
                        text("Dimension Breakdown")

                    if elevated:
                        with tag.div(classes="space-y-3 mb-3"):
                            for dim in elevated:
                                self._render_dimension_card(dim)

                    if low:
                        if elevated:
                            with tag.details():
                                with tag.summary(
                                    classes="text-xs text-base-content/60 cursor-pointer hover:text-base-content mb-2"
                                ):
                                    text(
                                        f"{len(low)} low-risk dimension{'s' if len(low) != 1 else ''}"
                                    )
                                with tag.div(classes="space-y-3"):
                                    for dim in low:
                                        self._render_dimension_card(dim)
                        else:
                            with tag.div(classes="space-y-3"):
                                for dim in low:
                                    self._render_dimension_card(dim)

            render_risk_signals_block(self.risk_signals)

            # Appeal information
            if self.org.review and self.org.review.appeal_submitted_at:
                review = self.org.review
                with tag.div(
                    classes="mt-4 p-3 border-l-4 border-base-300 bg-base-100 rounded"
                ):
                    with tag.div(classes="font-semibold mb-1"):
                        text("Appeal Submitted")
                    if review.appeal_reason:
                        with tag.div(classes="text-sm text-base-content/70"):
                            text(review.appeal_reason)
                    if review.appeal_reviewed_at:
                        with tag.div(classes="mt-2 text-sm"):
                            with tag.span(classes="font-semibold"):
                                text(f"Decision: {review.appeal_decision}")

            # Usage info
            total_tokens = usage.total_tokens
            cost = usage.estimated_cost_usd
            model_used = ar.model_used
            duration = ar.duration_seconds
            if total_tokens or cost or model_used:
                with tag.div(
                    classes="flex flex-wrap gap-3 text-xs text-base-content/60 pt-3 border-t border-base-200"
                ):
                    if model_used:
                        with tag.span():
                            text(f"Model: {model_used}")
                    if total_tokens:
                        with tag.span():
                            text(f"Tokens: {total_tokens:,}")
                    if cost is not None:
                        with tag.span():
                            text(f"Cost: ${cost:.4f}")
                    if duration:
                        with tag.span():
                            text(f"Duration: {duration:.1f}s")

            # Data snapshot (collapsible)
            snapshot_data = ar.data_snapshot.model_dump(mode="json")
            with tag.details(classes="mt-4"):
                with tag.summary(
                    classes="text-xs text-base-content/60 cursor-pointer hover:text-base-content"
                ):
                    text("View data snapshot used for this review")
                with tag.pre(
                    classes="text-xs bg-base-200 p-4 rounded mt-2 overflow-x-auto max-h-96 overflow-y-auto"
                ):
                    text(json.dumps(snapshot_data, indent=2, default=str))

            yield

    # ------------------------------------------------------------------
    # Payment Metrics card
    # ------------------------------------------------------------------

    @staticmethod
    def _to_variant(level: str) -> Variant:
        """Map threshold evaluation result to UI variant."""
        _map: dict[str, Variant] = {"ok": "default", "warn": "warning", "crit": "error"}
        return _map[level]

    @contextlib.contextmanager
    def payment_card(
        self,
        payment_stats: dict[str, int | float] | None = None,
        auth_outcomes: Sequence[AuthOutcome] = (),
    ) -> Generator[None]:
        """Render payment statistics card with health-rate metrics."""

        with card(bordered=True):
            # Header with info tooltip
            with tag.div(classes="flex items-center justify-between mb-4"):
                with tag.h2(classes="text-lg font-bold"):
                    text("Payment Metrics")
                with tag.div(
                    classes="tooltip tooltip-left before:whitespace-pre-line before:text-left before:max-w-xs",
                    data_tip=thresholds_for_prompt(),
                ):
                    with tag.span(
                        classes="badge badge-ghost badge-sm cursor-help text-base-content/40"
                    ):
                        text("thresholds")

            if not payment_stats:
                with tag.p(classes="text-base-content/60"):
                    text("No payment data available.")
            else:
                with tag.div(classes="space-y-0"):
                    # Summary line items
                    self._payment_line(
                        "Total Payments",
                        str(payment_stats.get("payment_count", 0)),
                    )
                    self._payment_line(
                        "Total Amount",
                        f"${payment_stats.get('total_amount', 0) / 100:,.2f}",
                    )
                    self._payment_line(
                        "Total Net Amount",
                        f"${payment_stats.get('total_net_amount', 0) / 100:,.2f}",
                    )
                    self._payment_line(
                        "Current Balance",
                        f"${payment_stats.get('account_balance', 0) / 100:,.2f}",
                    )
                    self._payment_line(
                        "Held Payouts",
                        str(payment_stats.get("held_payout_count", 0)),
                    )
                    self._payment_line(
                        "Held Payouts Amount",
                        f"${payment_stats.get('held_payout_amount', 0) / 100:,.2f}",
                    )
                    next_review_threshold = payment_stats.get("next_review_threshold")
                    if next_review_threshold:
                        self._payment_line(
                            "Next Review",
                            f"${next_review_threshold / 100:,.0f}",
                        )

                    # Divider before rate metrics
                    tag.div(classes="border-b border-base-300 my-1")

                    # Rate metrics
                    auth_rate = payment_stats.get("auth_rate", 100)
                    failed_count = payment_stats.get("failed_count", 0)
                    with tag.details():
                        with tag.summary(classes="cursor-pointer list-none"):
                            self._payment_line(
                                "Auth Rate ▾",
                                f"{auth_rate:.1f}%",
                                variant=self._to_variant(AUTH_RATE.evaluate(auth_rate)),
                                detail=f"{failed_count} failed · by reason",
                            )
                        self._auth_rate_breakdown(auth_outcomes)

                    refund_rate = payment_stats.get("refund_rate", 0)
                    self._payment_line(
                        "Refund Rate",
                        f"{refund_rate:.1f}%",
                        variant=self._to_variant(REFUND_RATE.evaluate(refund_rate)),
                        detail=f"${payment_stats.get('refunds_amount', 0) / 100:,.2f}",
                    )

                    dispute_rate = payment_stats.get("dispute_rate", 0)
                    self._payment_line(
                        "Dispute Rate",
                        f"{dispute_rate:.2f}%",
                        variant=self._to_variant(DISPUTE_RATE.evaluate(dispute_rate)),
                        detail=f"{payment_stats.get('dispute_count', 0)} · ${payment_stats.get('dispute_amount', 0) / 100:,.2f}",
                    )

                    self._payment_line(
                        "ChargebackStop",
                        str(payment_stats.get("chargeback_stop_count", 0)),
                        detail="prevented / early warning",
                    )

                    chargeback_rate = payment_stats.get("chargeback_rate", 0)
                    self._payment_line(
                        "Chargeback Rate",
                        f"{chargeback_rate:.2f}%",
                        variant=self._to_variant(
                            CHARGEBACK_RATE.evaluate(chargeback_rate)
                        ),
                        detail=f"{payment_stats.get('chargeback_count', 0)} lost · ${payment_stats.get('chargeback_amount', 0) / 100:,.2f}",
                    )

                    # Risk scores
                    risk_scores_count = payment_stats.get("risk_scores_count", 0)
                    if risk_scores_count > 0:
                        tag.div(classes="border-b border-base-300 my-1")

                        p50_risk = payment_stats.get("p50_risk", 0)
                        p90_risk = payment_stats.get("p90_risk", 0)
                        self._payment_line(
                            "P50 Risk",
                            f"{p50_risk:.0f}",
                            variant=self._to_variant(P50_RISK.evaluate(p50_risk)),
                            detail=f"median of {risk_scores_count}",
                        )
                        self._payment_line(
                            "P90 Risk",
                            f"{p90_risk:.0f}",
                            variant=self._to_variant(P90_RISK.evaluate(p90_risk)),
                            detail="90th pctl",
                        )

            yield

    @staticmethod
    def _auth_rate_breakdown(outcomes: Sequence[AuthOutcome]) -> None:
        """Share of attempts per outcome, all time and last 30 days."""
        totals = (sum(o[2] for o in outcomes), sum(o[3] for o in outcomes))
        succeeded = [o for o in outcomes if o[0] == PaymentStatus.succeeded]
        rows = [
            ("Succeeded", sum(o[2] for o in succeeded), sum(o[3] for o in succeeded))
        ]
        failed = [
            (reason or "unknown", all_time, recent)
            for status, reason, all_time, recent in outcomes
            if status == PaymentStatus.failed
        ]
        rows += failed[:AUTH_BREAKDOWN_TOP_REASONS]
        rest = failed[AUTH_BREAKDOWN_TOP_REASONS:]
        if rest:
            rows.append(
                (
                    f"other ({len(rest)} reasons)",
                    sum(r[1] for r in rest),
                    sum(r[2] for r in rest),
                )
            )

        def share(count: int, total: int) -> str:
            return f"{count:,} · {count / total * 100:.0f}%" if total else "–"

        with tag.table(classes="table table-xs table-fixed w-full my-1 text-xs"):
            with tag.thead():
                with tag.tr():
                    for heading in ("", "All time", "30 days"):
                        with tag.th(classes="px-1 text-right first:text-left"):
                            text(heading)
            with tag.tbody():
                for label, all_time, recent in rows:
                    with tag.tr():
                        with tag.td(classes="px-1 truncate", title=label):
                            text(label)
                        with tag.td(
                            classes="px-1 font-mono text-right whitespace-nowrap"
                        ):
                            text(share(all_time, totals[0]))
                        with tag.td(
                            classes="px-1 font-mono text-right whitespace-nowrap"
                        ):
                            text(share(recent, totals[1]))

    @staticmethod
    def _payment_line(
        label: str,
        value: str,
        *,
        variant: Variant = "default",
        detail: str | None = None,
    ) -> None:
        """Render a single compact metric line with background tint for alerts."""
        row_bg: dict[Variant, str] = {
            "default": "",
            "success": "",
            "warning": "bg-warning/5",
            "error": "bg-error/10",
            "info": "",
        }

        with tag.div(
            classes=f"flex items-center justify-between py-1.5 px-1 rounded {row_bg[variant]}"
        ):
            # Left: label + detail
            with tag.div(classes="flex items-center gap-2 min-w-0"):
                with tag.span(classes="text-sm truncate"):
                    text(label)
                if detail:
                    with tag.span(classes="text-xs text-base-content/50 truncate"):
                        text(detail)

            # Right: value
            weight = "font-bold" if variant != "default" else "font-semibold"
            with tag.span(classes=f"font-mono text-sm {weight}"):
                text(value)

    # ------------------------------------------------------------------
    # Setup & Checklist card
    # ------------------------------------------------------------------

    @contextlib.contextmanager
    def setup_checklist_card(
        self, request: Request, setup_data: dict[str, int | bool] | None = None
    ) -> Generator[None]:
        """Merged setup status + account checklist + reply template."""
        with card(bordered=True):
            with tag.h2(classes="text-lg font-bold mb-4"):
                text("Setup & Checklist")

            # --- Setup Status section ---
            if not setup_data:
                with tag.p(classes="text-base-content/60 mb-4"):
                    text("Setup metrics not available.")
            else:
                with tag.div(classes="space-y-2"):
                    payment_ready = setup_data.get("payment_ready", False)

                    metrics: list[tuple[str, int | str, str | None]] = [
                        ("Payment Ready", "Yes" if payment_ready else "No", None),
                        (
                            "Checkout Links",
                            setup_data.get("checkout_links_count", 0),
                            None,
                        ),
                        (
                            "Webhooks",
                            setup_data.get("webhooks_count", 0),
                            "webhooks:list",
                        ),
                        ("API Keys", setup_data.get("api_keys_count", 0), None),
                        (
                            "Products",
                            setup_data.get("products_count", 0),
                            "products:list",
                        ),
                        (
                            "Benefits",
                            setup_data.get("benefits_count", 0),
                            "benefits:list",
                        ),
                        (
                            "Enabled Benefits",
                            setup_data.get("enabled_benefits_count", 0),
                            None,
                        ),
                    ]

                    for label, value, route in metrics:
                        with tag.div(
                            classes="flex items-center justify-between py-1.5 border-b border-base-200"
                        ):
                            with tag.span(classes="text-sm"):
                                text(label)
                            if route is None:
                                with tag.span(
                                    classes="font-mono text-sm font-semibold"
                                ):
                                    text(str(value))
                            else:
                                with tag.a(
                                    href=str(
                                        request.url_for(route).include_query_params(
                                            query=str(self.org.id)
                                        )
                                    ),
                                    classes="link font-mono text-sm font-semibold",
                                    title=f"View this organization's {label.lower()}",
                                ):
                                    text(str(value))

            # --- Checklist section ---
            self._render_checklist(request)

            yield

    # ------------------------------------------------------------------
    # Organization Profile card
    # ------------------------------------------------------------------

    @contextlib.contextmanager
    def organization_profile_card(self, request: Request) -> Generator[None]:
        """Org profile: website, details, social links."""
        with card(bordered=True):
            with tag.div(classes="flex items-center justify-between mb-4"):
                with tag.h2(classes="text-lg font-bold"):
                    text("Organization Profile")
                with button(
                    variant="secondary",
                    size="sm",
                    ghost=True,
                    hx_get=str(
                        request.url_for(
                            "organizations:edit_details",
                            organization_id=self.org.id,
                        )
                    ),
                    hx_target="#modal",
                ):
                    text("Edit")

            has_content = False

            # Website
            if self.org.website:
                has_content = True
                with tag.div(classes="mb-4"):
                    with tag.div(classes="text-sm font-semibold mb-2"):
                        text("Website")
                    with tag.div(classes="text-sm text-base-content/80"):
                        with tag.a(
                            href=str(self.org.website),
                            target="_blank",
                            rel="noopener noreferrer",
                            classes="link link-primary",
                        ):
                            text(str(self.org.website))

            # Details: about, product description, intended use
            if hasattr(self.org, "details") and self.org.details:
                details = self.org.details

                if details.get("about"):
                    has_content = True
                    with tag.div(classes="mb-4"):
                        with tag.div(classes="text-sm font-semibold mb-2"):
                            text("About")
                        with tag.div(
                            classes="text-sm text-base-content/80 whitespace-pre-wrap"
                        ):
                            text(details["about"])

                if details.get("product_description"):
                    has_content = True
                    with tag.div(classes="mb-4"):
                        with tag.div(classes="text-sm font-semibold mb-2"):
                            text("Product Description")
                        with tag.div(
                            classes="text-sm text-base-content/80 whitespace-pre-wrap"
                        ):
                            text(details["product_description"])

                if details.get("intended_use"):
                    has_content = True
                    with tag.div(classes="mb-4"):
                        with tag.div(classes="text-sm font-semibold mb-2"):
                            text("Intended Use")
                        with tag.div(
                            classes="text-sm text-base-content/80 whitespace-pre-wrap"
                        ):
                            text(details["intended_use"])

            if not has_content:
                with tag.p(classes="text-sm text-base-content/60"):
                    text("No profile information available.")

            yield

    def _render_checklist(self, request: Request) -> None:
        """Render the account checklist rows."""
        with tag.div(classes="pt-4 mt-4 border-t border-base-200"):
            with tag.h3(classes="text-sm font-bold mb-3"):
                text("Account Checklist")

            with tag.div(classes="space-y-3"):
                render_checklist_row(
                    "Support Email",
                    self.has_email,
                    self.org.email if self.has_email else None,
                    self._support_email_badge() if self.has_email else None,
                )
                if self.has_email and not self._support_email_verified():
                    with tag.div(classes="flex justify-end"):
                        with button(
                            size="xs",
                            outline=True,
                            hx_post=str(
                                request.url_for(
                                    "organizations:verify_support_email",
                                    organization_id=self.org.id,
                                )
                            ),
                            hx_confirm=f"Mark {self.org.email} as verified?",
                        ):
                            text("Verify support email")

                render_checklist_row(
                    "Website URL",
                    self.has_website,
                    self.org.website if self.has_website else None,
                    self._website_domain_badge() if self.has_website else None,
                )

                # Test Sales — dot color based on unrefunded orders
                # Green: no orders, or all refunded
                # Yellow: 1 unrefunded order
                # Red: multiple unrefunded orders
                if self.unrefunded_orders_count == 0:
                    dot_class = "bg-success"
                elif self.unrefunded_orders_count == 1:
                    dot_class = "bg-warning"
                else:
                    dot_class = "bg-error"

                with tag.div(
                    classes="flex items-center justify-between py-2 border-b border-base-200"
                ):
                    with tag.div(classes="flex items-center gap-2"):
                        with tag.span(
                            classes=f"w-2.5 h-2.5 rounded-full {dot_class} inline-block"
                        ):
                            pass
                        with tag.span(classes="text-sm font-medium"):
                            text("Test Sales")
                    with tag.span(classes="text-sm"):
                        text(
                            f"{self.orders_count} order{'s' if self.orders_count != 1 else ''}"
                        )

                if self.unrefunded_orders_count > 0:
                    with tag.div(
                        classes="mt-2 p-3 bg-warning/10 border border-warning/30 rounded text-sm"
                    ):
                        text(
                            f"{self.unrefunded_orders_count} unrefunded order{'s' if self.unrefunded_orders_count != 1 else ''} — should be auto-refunded before approval."
                        )

                self._render_payout_account_row()
                self._render_shared_payout_account_row(request)

    def _support_email_verified(self) -> bool:
        current = self.support_email
        return (
            current is not None
            and current.verified_at is not None
            and current.email == self.org.email
        )

    def _support_email_badge(self) -> tuple[str, str, str | None]:
        if self._support_email_verified():
            return "Verified", "badge-success", None
        return "Not verified", "badge-ghost", None

    def _website_domain_badge(self) -> tuple[str, str, str | None]:
        host = urlparse(self.org.website or "").hostname or ""
        verified = [d.domain for d in self.organization_domains if d.verified_at]
        pending = [d.domain for d in self.organization_domains if not d.verified_at]

        lost_at = max(
            (
                d.verification_lost_at
                for d in self.organization_domains
                if d.verification_lost_at and is_on_verified_domain(host, [d.domain])
            ),
            default=None,
        )

        if is_on_verified_domain(host, verified):
            return "Verified", "badge-success", None
        if lost_at is not None:
            return f"Lost on {lost_at.strftime('%Y-%m-%d')}", "badge-error", None
        if is_on_verified_domain(host, pending):
            return "Pending verification", "badge-warning", None
        if verified:
            return "Other domain verified", "badge-warning", ", ".join(verified)
        return "Not verified", "badge-ghost", None

    def _render_payout_account_row(self) -> None:
        """Payout status with Stripe's raw `disabled_reason`.

        The merchant only ever sees a generic message for the paused reasons, so
        this is the one place the actual reason is readable.
        """
        payout_account = self.org.payout_account

        if payout_account is None:
            render_checklist_row("Payout Account", False, None)
            return

        status = payout_account.status
        dot_class = _PAYOUT_STATUS_DOTS[status]
        requirements = payout_account.data.get("requirements") or {}
        disabled_reason = requirements.get("disabled_reason")

        value = status.value.replace("_", " ").capitalize()
        if disabled_reason:
            value = f"{value} — {disabled_reason}"

        with tag.div(
            classes="flex items-center justify-between py-2 border-b border-base-200"
        ):
            with tag.div(classes="flex items-center gap-2"):
                with tag.span(
                    classes=f"w-2.5 h-2.5 rounded-full {dot_class} inline-block"
                ):
                    pass
                with tag.span(classes="text-sm font-medium"):
                    text("Payout Account")
            with tag.span(classes="text-sm"):
                text(value)

    def _render_shared_payout_account_row(self, request: Request) -> None:
        """Whether the payout account also serves other organizations.

        Stripe requires one connected account per website. Sharing is blocked
        for new organizations, so what is left is history: ask the merchant to
        move to their own account while reviewing them.
        """
        if self.org.payout_account is None:
            return

        shared = self.shared_organizations
        dot_class = "bg-warning" if shared else "bg-success"

        with tag.div(classes="flex items-center justify-between py-2"):
            with tag.div(classes="flex items-center gap-2"):
                with tag.span(
                    classes=f"w-2.5 h-2.5 rounded-full {dot_class} inline-block"
                ):
                    pass
                with tag.span(classes="text-sm font-medium"):
                    text("Dedicated Payout Account")
            with tag.span(classes="text-sm"):
                if shared:
                    text(
                        f"Shared with {len(shared)} "
                        f"organization{'s' if len(shared) != 1 else ''}"
                    )
                else:
                    text("Yes")

        if shared:
            with tag.div(classes="flex flex-wrap gap-2 pb-2 border-b border-base-200"):
                for organization in shared:
                    with tag.a(
                        href=str(
                            request.url_for(
                                "organizations:detail",
                                organization_id=organization.id,
                            )
                        ),
                        classes="badge badge-sm badge-warning",
                    ):
                        text(organization.display_name)

    # ------------------------------------------------------------------
    # Main render: AI review first, then supporting evidence
    # ------------------------------------------------------------------

    @contextlib.contextmanager
    def render(
        self, request: Request, below_review: Callable[[], None] | None = None
    ) -> Generator[None]:
        payment_metrics_url = str(
            request.url_for(
                "organizations:overview_payment_metrics", organization_id=self.org.id
            )
        )
        setup_checklist_url = str(
            request.url_for(
                "organizations:overview_setup_checklist", organization_id=self.org.id
            )
        )

        # Two-column: AI review (primary, wider) + supporting evidence stacked
        with tag.div(classes="flex flex-col lg:flex-row gap-6"):
            # Left: AI Organization Review (~60%)
            with tag.div(classes="lg:w-3/5 min-w-0 space-y-6"):
                with self.organization_review_card(request):
                    pass

                if below_review is not None:
                    below_review()

            # Right: supporting evidence stacked (~40%)
            with tag.div(classes="lg:w-2/5 space-y-6"):
                lazy_card(title="Payment Metrics", url=payment_metrics_url)
                lazy_card(title="Setup & Checklist", url=setup_checklist_url)

                with self.organization_profile_card(request):
                    pass

            yield


__all__ = ["OverviewSection"]
