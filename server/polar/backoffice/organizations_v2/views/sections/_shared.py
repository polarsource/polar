"""Shared constants and helpers for organization review sections."""

from typing import TYPE_CHECKING

from tagflow import classes, tag, text

if TYPE_CHECKING:
    from polar.models import Organization
    from polar.organization_review.schemas import DimensionAssessment

# DaisyUI badge class for each RiskLevel value
RISK_LEVEL_BADGE: dict[str, str] = {
    "LOW": "badge-ghost",
    "MEDIUM": "badge-warning",
    "HIGH": "badge-error",
}

# DaisyUI badge class for each ReviewVerdict value
VERDICT_BADGE: dict[str, str] = {
    "APPROVE": "badge-success",
    "DENY": "badge-error",
    "NEEDS_HUMAN_REVIEW": "badge-warning",
}

# DaisyUI badge class for each DecisionType value
DECISION_BADGE: dict[str, str] = {
    "APPROVE": "badge-success",
    "DENY": "badge-error",
    "ESCALATE": "badge-warning",
    "SNOOZE": "badge-info",
}

# Short label for each ReviewContext value (the review trigger)
REVIEW_CONTEXT_LABELS: dict[str, str] = {
    "submission": "Submission",
    "threshold": "Threshold",
    "manual": "Manual",
    "appeal": "Appeal",
    "product_changed": "Product Changed",
}

# Human-readable explanation of why each review trigger fires
REVIEW_CONTEXT_REASONS: dict[str, str] = {
    "submission": "First automated review, run when the organization submitted its details.",
    "threshold": "Run after the organization crossed a payment volume threshold.",
    "manual": "Triggered manually by a reviewer from the backoffice.",
    "appeal": "Re-review requested through an appeal of a previous denial.",
    "product_changed": (
        "An active organization created or updated a product, "
        "which can change its risk profile."
    ),
}


def review_context_label(review_type: str | None) -> str | None:
    """Short display label for a review trigger context."""
    if not review_type:
        return None
    return REVIEW_CONTEXT_LABELS.get(review_type, review_type.replace("_", " ").title())


def review_context_reason(review_type: str | None) -> str | None:
    """Human-readable explanation of why the review was triggered."""
    if not review_type:
        return None
    return REVIEW_CONTEXT_REASONS.get(review_type)


def render_review_context_badge(review_type: str | None) -> None:
    """Render the review trigger badge with the reason as a hover tooltip."""
    label = review_context_label(review_type)
    if label is None:
        return
    reason = review_context_reason(review_type)
    if reason:
        with tag.div(
            classes="tooltip before:whitespace-pre-line before:text-left before:max-w-xs",
            data_tip=reason,
        ):
            with tag.span(
                classes="badge badge-ghost badge-sm badge-outline gap-1 cursor-help"
            ):
                text(label)
    else:
        with tag.div(classes="badge badge-ghost badge-sm badge-outline gap-1"):
            text(label)


def render_checklist_row(
    label: str,
    is_set: bool,
    value: str | None,
    badge: tuple[str, str, str | None] | None = None,
) -> None:
    """Render a single checklist row with a green/red status dot."""
    with tag.div(classes="flex items-start gap-2 py-2 border-b border-base-200"):
        dot_class = "bg-success" if is_set else "bg-error"
        with tag.span(
            classes=f"mt-1.5 w-2.5 h-2.5 shrink-0 rounded-full {dot_class} inline-block"
        ):
            pass
        with tag.div(classes="min-w-0 flex-1"):
            with tag.div(
                classes="flex flex-wrap items-center justify-between gap-x-2 gap-y-1"
            ):
                with tag.span(classes="text-sm font-medium"):
                    text(label)
                if badge is not None:
                    badge_label, badge_class, badge_tip = badge
                    with tag.div(
                        classes="tooltip" if badge_tip else "", data_tip=badge_tip
                    ):
                        with tag.span(
                            classes=f"badge badge-sm whitespace-nowrap {badge_class}"
                        ):
                            text(badge_label)
                elif not (is_set and value):
                    with tag.span(classes="text-sm"):
                        if not is_set:
                            classes("text-base-content/60")
                        text("Set" if is_set else "Missing")
            if is_set and value:
                with tag.div(classes="text-sm text-base-content/60 break-all"):
                    text(value)


def render_dimension(dim: DimensionAssessment) -> None:
    """Render a single dimension assessment card."""
    name = dim.dimension.value.replace("_", " ").title()

    badge_class = RISK_LEVEL_BADGE.get(dim.risk_level.value, "badge-ghost")

    with tag.div(classes="border border-base-200 rounded p-3"):
        with tag.div(classes="flex items-center justify-between mb-1"):
            with tag.span(classes="text-sm font-medium"):
                text(name)
            with tag.div(classes="flex items-center gap-2"):
                with tag.div(classes=f"badge badge-sm {badge_class}"):
                    text(dim.risk_level.value)
                with tag.span(classes="text-xs text-base-content/60"):
                    text(f"{dim.confidence:.0%} confidence")

        if dim.findings:
            with tag.ul(classes="list-disc list-inside text-xs space-y-0.5 mt-1"):
                for finding in dim.findings:
                    with tag.li():
                        text(finding)


class ChecklistMixin:
    """Mixin providing checklist properties for sections that have self.org."""

    org: Organization

    @property
    def has_email(self) -> bool:
        return bool(self.org.email)

    @property
    def has_website(self) -> bool:
        return bool(self.org.website)

    @property
    def missing_items(self) -> list[str]:
        items = []
        if not self.has_email:
            items.append("Add a support email in your organization settings")
        if not self.has_website:
            items.append("Add your website URL in your organization settings")
        return items
