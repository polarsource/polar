"""Support case section: a support-case thread (appeal or dispute) and staff
actions. Appeals carry an approve/deny decision; disputes are bank-decided and
read-only beyond the staff ↔ merchant conversation, with a facts panel for the
chargeback itself (amount, reason, evidence deadline)."""

import contextlib
from collections.abc import Generator, Sequence
from datetime import timedelta
from typing import Any
from urllib.parse import urlencode
from uuid import UUID

from fastapi import Request
from tagflow import attr, classes, tag, text

from polar.dispute.dispute_case import EVIDENCE_FILES_MAX_SIZE, is_chat_open
from polar.dispute.evidence import (
    DisputeEvidenceField,
    DisputeEvidenceKind,
    DisputeEvidenceSource,
)
from polar.dispute.evidence_pack import evidence_filename
from polar.enums import PaymentProcessor
from polar.kit.utils import utc_now
from polar.models import Dispute, File, Organization
from polar.models.dispute import EVIDENCE_REVIEW_MARGIN, DisputeStatus
from polar.models.support_case import (
    DisputeSupportCase,
    DisputeWinReason,
    SupportCase,
    SupportCaseAttachment,
    SupportCaseMessage,
    SupportCaseMessageAuthorKind,
    SupportCaseMessageType,
    SupportCaseType,
)
from polar.support_case.pdf import is_mergeable

from .... import formatters
from ....components import (
    button,
    card,
    dispute_status_badge,
    evidence_due_label,
    linked_text,
    waiting_on,
    waiting_on_label,
)
from ....components._evidence_due_label import time_left
from ....support_cases.urls import append_return_to

_AUTHOR_LABELS: dict[SupportCaseMessageAuthorKind, str] = {
    SupportCaseMessageAuthorKind.platform: "Support",
    SupportCaseMessageAuthorKind.merchant: "Merchant",
    SupportCaseMessageAuthorKind.customer: "Customer",
    SupportCaseMessageAuthorKind.system: "System",
}

_CASE_TITLES: dict[SupportCaseType, str] = {
    SupportCaseType.review_appeal: "Appeal Support Case",
    SupportCaseType.dispute: "Dispute Support Case",
}

_WIN_REASON_LABELS: dict[DisputeWinReason, str] = {
    DisputeWinReason.cardholder_withdrew: "The cardholder withdrew the dispute",
    DisputeWinReason.cardholder_refunded: "The cardholder was refunded",
    DisputeWinReason.rightful_cardholder: (
        "The purchase was made by the rightful cardholder"
    ),
    DisputeWinReason.other: "Other",
}

_EVIDENCE_FIELD_LABELS: dict[DisputeEvidenceField, str] = {
    DisputeEvidenceField.access_activity_log: "Access and usage logs",
    DisputeEvidenceField.cancellation_policy: "Cancellation policy",
    DisputeEvidenceField.cancellation_policy_disclosure: (
        "How the customer saw the cancellation policy"
    ),
    DisputeEvidenceField.cancellation_rebuttal: (
        "Why the subscription was still active"
    ),
    DisputeEvidenceField.customer_communication: "Communication with the customer",
    DisputeEvidenceField.customer_email_address: "Customer email",
    DisputeEvidenceField.customer_name: "Customer name",
    DisputeEvidenceField.customer_purchase_ip: "IP address at purchase",
    DisputeEvidenceField.duplicate_charge_documentation: "Proof of the other payment",
    DisputeEvidenceField.duplicate_charge_explanation: "How the two payments differ",
    DisputeEvidenceField.product_description: "Product description",
    DisputeEvidenceField.refund_policy: "Refund policy",
    DisputeEvidenceField.refund_policy_disclosure: (
        "How the customer saw the refund policy"
    ),
    DisputeEvidenceField.refund_refusal_explanation: (
        "Why the customer isn't owed a refund"
    ),
    DisputeEvidenceField.uncategorized_file: "Other supporting files",
    DisputeEvidenceField.uncategorized_text: "Merchant's explanation",
}

_EVIDENCE_IN_OTHER_FILES = frozenset(
    {
        DisputeEvidenceField.customer_communication,
        DisputeEvidenceField.uncategorized_file,
    }
)

_LONG_TEXT_LENGTH = 400

EVIDENCE_FILE_CATEGORIES: dict[DisputeEvidenceField, str] = {
    DisputeEvidenceField.cancellation_policy: "Cancellation policy",
    DisputeEvidenceField.customer_communication: "Customer communication",
    DisputeEvidenceField.duplicate_charge_documentation: (
        "Duplicate charge documentation"
    ),
    DisputeEvidenceField.refund_policy: "Refund policy",
    DisputeEvidenceField.uncategorized_file: "Other evidence",
}

CATEGORY_INPUT_PREFIX = "category:"


def _is_other_evidence(field: DisputeEvidenceField) -> bool:
    return field == DisputeEvidenceField.uncategorized_file


def _category_slug(field: DisputeEvidenceField) -> str:
    return EVIDENCE_FILE_CATEGORIES[field].lower().replace(" ", "-")


def evidence_category_filename(field: DisputeEvidenceField, dispute: Dispute) -> str:
    return evidence_filename(dispute, _category_slug(field))


_OTHER_EVIDENCE_FILE_PREFIX = _category_slug(DisputeEvidenceField.uncategorized_file)


# The "opened" milestone reads differently per case type (a merchant-requested
# appeal vs. a system-opened dispute).
_OPENED_TITLES: dict[SupportCaseType, str] = {
    SupportCaseType.review_appeal: "Human review requested",
    SupportCaseType.dispute: "Dispute opened",
}

# Outcome milestones surfaced as header badges: (badge classes, icon, label).
_OUTCOMES: dict[SupportCaseMessageType, tuple[str, str, str]] = {
    SupportCaseMessageType.appeal_approved: (
        "badge-success",
        "icon-check",
        "Appeal approved",
    ),
    SupportCaseMessageType.appeal_denied: ("badge-error", "icon-x", "Appeal denied"),
    SupportCaseMessageType.dispute_won: ("badge-success", "icon-check", "Dispute won"),
    SupportCaseMessageType.dispute_lost: ("badge-error", "icon-x", "Dispute lost"),
    SupportCaseMessageType.dispute_prevented: (
        "badge-success",
        "icon-shield-check",
        "Dispute prevented",
    ),
}

# Milestone events: title + (lucide icon, node circle classes). These render as
# timeline milestones, visually distinct from conversation messages.
_EVENT_TITLES: dict[SupportCaseMessageType, str] = {
    SupportCaseMessageType.opened: "Case opened",
    SupportCaseMessageType.closed: "Case closed",
    SupportCaseMessageType.appeal_approved: "Appeal approved",
    SupportCaseMessageType.appeal_denied: "Appeal denied",
    SupportCaseMessageType.info_requested: "Information requested",
    SupportCaseMessageType.dispute_under_review: "Dispute under review",
    SupportCaseMessageType.dispute_won: "Dispute won",
    SupportCaseMessageType.dispute_lost: "Dispute lost",
    SupportCaseMessageType.dispute_prevented: "Dispute prevented",
    SupportCaseMessageType.dispute_chat_closed: "Chat closed",
    SupportCaseMessageType.merchant_accepted: "Merchant accepted the dispute",
    SupportCaseMessageType.dispute_auto_accept_scheduled: "Auto-accept scheduled",
    SupportCaseMessageType.dispute_auto_accept_canceled: "Auto-accept canceled",
    SupportCaseMessageType.dispute_auto_accepted: "Auto-accepted the dispute",
    SupportCaseMessageType.assigned: "Case assigned",
    SupportCaseMessageType.released: "Case unassigned",
}

_DARK_NODE = "bg-neutral text-neutral-content"
_MUTED_NODE = "bg-base-200 text-base-content/70"
_EVENT_NODES: dict[SupportCaseMessageType, tuple[str, str]] = {
    SupportCaseMessageType.opened: ("icon-circle-dot", _DARK_NODE),
    SupportCaseMessageType.closed: ("icon-square", _DARK_NODE),
    SupportCaseMessageType.appeal_approved: (
        "icon-check",
        "bg-success text-success-content",
    ),
    SupportCaseMessageType.appeal_denied: ("icon-x", "bg-error text-error-content"),
    SupportCaseMessageType.info_requested: (
        "icon-message-square-text",
        "bg-info text-info-content",
    ),
    SupportCaseMessageType.dispute_under_review: (
        "icon-gavel",
        "bg-info text-info-content",
    ),
    SupportCaseMessageType.dispute_won: (
        "icon-check",
        "bg-success text-success-content",
    ),
    SupportCaseMessageType.dispute_lost: ("icon-x", "bg-error text-error-content"),
    SupportCaseMessageType.dispute_prevented: (
        "icon-shield-check",
        "bg-success text-success-content",
    ),
    SupportCaseMessageType.dispute_chat_closed: ("icon-square", _MUTED_NODE),
    SupportCaseMessageType.merchant_accepted: ("icon-x", _MUTED_NODE),
    SupportCaseMessageType.dispute_auto_accept_scheduled: ("icon-clock", _MUTED_NODE),
    SupportCaseMessageType.dispute_auto_accept_canceled: ("icon-undo-2", _MUTED_NODE),
    SupportCaseMessageType.dispute_auto_accepted: ("icon-x", _MUTED_NODE),
    SupportCaseMessageType.assigned: ("icon-user-check", _MUTED_NODE),
    SupportCaseMessageType.released: ("icon-user-x", _MUTED_NODE),
}

Thread = tuple[SupportCase, bool, Sequence[SupportCaseMessage]]

PREPARED_FILES_REGION_ID = "prepared-files"
PREPARE_POLL_MAX_ATTEMPTS = 60


def render_attachment_pill(request: Request, attachment: SupportCaseAttachment) -> None:
    file = attachment.file
    url = str(
        request.url_for(
            "support_cases:attachment_download", attachment_id=attachment.id
        )
    )
    with tag.a(
        href=url,
        target="_blank",
        classes="flex items-center gap-3 min-w-0 max-w-md rounded-lg border "
        "border-base-300 bg-base-100 px-3 py-2 hover:bg-base-200",
    ):
        _render_thumbnail(url, file)
        with tag.div(classes="min-w-0"):
            with tag.div(classes="text-sm font-medium truncate"):
                text(file.name)
            with tag.div(classes="text-xs text-base-content/50"):
                text(_format_size(file.size))


def _render_thumbnail(url: str, file: File) -> None:
    if file.mime_type.startswith("image/"):
        with tag.img(
            src=url,
            alt=file.name,
            loading="lazy",
            classes="h-12 w-12 flex-none rounded-md object-cover bg-base-200",
        ):
            pass
    else:
        with tag.div(
            classes="flex h-12 w-12 flex-none items-center "
            "justify-center rounded-md bg-base-200 "
            "text-base-content/40"
        ):
            with tag.span(classes="icon-paperclip"):
                pass


def render_prepared_files_region(
    request: Request,
    case_id: UUID,
    prepared_files: Sequence[SupportCaseAttachment],
    *,
    expected: int | None = None,
    attempts: int = 0,
) -> None:
    """The "Prepared for Stripe" block below the file list.

    While fewer files than ``expected`` exist, the region polls itself until
    they all appear, giving up after ``PREPARE_POLL_MAX_ATTEMPTS``."""
    pending = expected is not None and len(prepared_files) < expected
    timed_out = pending and attempts >= PREPARE_POLL_MAX_ATTEMPTS
    with tag.div(id=PREPARED_FILES_REGION_ID, classes="flex flex-col gap-2"):
        if pending and not timed_out:
            partial_url = request.url_for(
                "support_cases:attachments_prepared_partial", case_id=case_id
            ).include_query_params(expected=expected, attempts=attempts + 1)
            attr("hx-get", str(partial_url))
            attr("hx-trigger", "every 2s")
            attr("hx-swap", "outerHTML")
        if prepared_files or pending:
            with tag.div(
                classes="mt-3 text-xs uppercase tracking-wide text-base-content/40"
            ):
                text(f"Prepared for Stripe ({len(prepared_files)})")
        for attachment in sorted(
            prepared_files,
            key=lambda attachment: attachment.file.name.startswith(
                _OTHER_EVIDENCE_FILE_PREFIX
            ),
        ):
            with tag.div(classes="flex"):
                render_attachment_pill(request, attachment)
        size = sum(attachment.file.size for attachment in prepared_files)
        if size > EVIDENCE_FILES_MAX_SIZE:
            with tag.div(classes="text-sm text-error"):
                text(
                    f"These files are {_format_size(size - EVIDENCE_FILES_MAX_SIZE)} "
                    f"over the {EVIDENCE_FILES_MAX_SIZE / 1_000_000:.1f} MB that "
                    "Stripe accepts for all files together."
                )
        if timed_out:
            with tag.div(classes="text-sm text-error"):
                text(
                    "The files were not all prepared. Reload the page to "
                    "check, or try again."
                )
        elif pending:
            with tag.div(
                classes="flex items-center gap-2 text-sm text-base-content/60"
            ):
                with tag.span(classes="loading loading-spinner loading-xs"):
                    pass
                text("Preparing files…")


def _format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


class SupportCaseSection:
    """Render a support case: status header, timeline and actions."""

    def __init__(
        self,
        organization: Organization,
        thread: Thread | None = None,
        author_emails: dict[UUID, str] | None = None,
        current_user_id: UUID | None = None,
        attachments_by_message: dict[UUID, list[SupportCaseAttachment]] | None = None,
        attachments: Sequence[SupportCaseAttachment] | None = None,
        dispute: Dispute | None = None,
        return_to: str | None = None,
    ) -> None:
        self.org = organization
        self.thread = thread
        self.author_emails = author_emails or {}
        self.current_user_id = current_user_id
        self.attachments_by_message = attachments_by_message or {}
        self.attachments = attachments or []
        # The dispute behind a dispute case, surfaced as a read-only facts panel.
        self.dispute = dispute
        # Origin to come back to after an action (e.g. the org page), threaded
        # through every action URL so the flow stays anchored to it.
        self.return_to = return_to
        # Set from the thread's case at render time; drives type-aware labels.
        self._case_type: SupportCaseType = SupportCaseType.review_appeal

    def _with_return_to(self, url: str) -> str:
        return append_return_to(url, self.return_to)

    @contextlib.contextmanager
    def render(self, request: Request) -> Generator[None]:
        with tag.div(classes="space-y-6"):
            if self.thread is None:
                with card(bordered=True):
                    with tag.h2(classes="text-lg font-semibold mb-1"):
                        text("Support Case")
                    with tag.p(classes="text-sm text-base-content/50"):
                        text("No support case for this organization.")
                yield
                return

            case, is_open, messages = self.thread
            self._case_type = case.type
            with tag.div():
                self._render_header(request, case, is_open, messages)
                if self.dispute is None:
                    self._render_conversation(request, case, is_open, messages)
                else:
                    with tag.div(
                        classes="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_18rem] "
                        "gap-6 items-start"
                    ):
                        with tag.div(classes="flex flex-col gap-6"):
                            self._render_dispute_summary(self.dispute)
                            self._render_dispute_details(request, self.dispute)
                        with tag.div(classes="min-w-0 lg:order-first"):
                            self._render_merchant_response(request, self.dispute)
                            self._render_conversation(request, case, is_open, messages)
            yield

    # -- Header -------------------------------------------------------------

    def _outcome(
        self, messages: Sequence[SupportCaseMessage]
    ) -> SupportCaseMessageType | None:
        for message in messages:
            if message.type in _OUTCOMES:
                return message.type
        return None

    @staticmethod
    def _awaiting_platform(messages: Sequence[SupportCaseMessage]) -> bool:
        """Mirrors ``SupportCaseMessageRepository.awaiting_platform_expression``
        for a thread already in memory."""
        visible = [
            message
            for message in messages
            if message.audience
            and message.author_kind != SupportCaseMessageAuthorKind.system
        ]
        if not visible:
            return False
        if visible[-1].type == SupportCaseMessageType.dispute_chat_closed:
            opened_at = max(
                message.created_at
                for message in messages
                if message.type == SupportCaseMessageType.opened
            )
            return any(
                message.author_kind == SupportCaseMessageAuthorKind.merchant
                and message.created_at > opened_at
                for message in messages
            )
        return visible[-1].author_kind != SupportCaseMessageAuthorKind.platform

    def _case_title(self) -> str:
        if self.dispute is None:
            return _CASE_TITLES.get(self._case_type, "Support Case")
        amount = formatters.currency(
            self.dispute.amount + self.dispute.tax_amount, self.dispute.currency
        )
        return f"{amount} dispute"

    def _render_header(
        self,
        request: Request,
        case: SupportCase,
        is_open: bool,
        messages: Sequence[SupportCaseMessage],
    ) -> None:
        outcome = self._outcome(messages)
        is_appeal = self._case_type == SupportCaseType.review_appeal
        with tag.div(classes="flex items-start justify-between gap-4 mb-6"):
            with tag.div(classes="flex flex-col gap-3"):
                with tag.h1(classes="text-4xl"):
                    text(self._case_title())
                with tag.div(classes="flex flex-wrap items-center gap-2"):
                    if self.dispute is not None:
                        party = waiting_on(
                            is_open,
                            self._awaiting_platform(messages),
                            self.dispute.status,
                        )
                        dispute_status_badge(self.dispute.status, waiting_on=party)
                        if not is_open:
                            with tag.div(classes="badge badge-ghost badge-sm"):
                                text("Closed")
                        if party != "Merchant":
                            waiting_on_label(
                                is_open,
                                self._awaiting_platform(messages),
                                self.dispute.status,
                                prefix="Waiting on ",
                            )
                    else:
                        status = "badge-success" if is_open else "badge-neutral"
                        with tag.div(classes=f"badge {status} badge-sm"):
                            text("Open" if is_open else "Closed")
                        if outcome is not None:
                            badge, icon, label = _OUTCOMES[outcome]
                            with tag.div(classes=f"badge {badge} badge-sm gap-1"):
                                with tag.span(classes=icon):
                                    pass
                                text(label)
                        elif is_open and is_appeal:
                            with tag.div(classes="badge badge-ghost badge-sm"):
                                text("Awaiting decision")
                    if is_open:
                        self._render_assignment_chip(case)
            # Right-side controls: a link to the organization plus the actions
            # while the case is open. Assignment is advisory on any open case;
            # the approve/deny decision is appeal-only (disputes are
            # bank-decided).
            with tag.div(classes="flex-none flex items-center gap-2"):
                self._render_org_link(request)
                if is_open:
                    self._render_assignment_button(request, case)
                    if is_appeal:
                        self._render_appeal_decision_buttons(request)

    def _render_assignment_chip(self, case: SupportCase) -> None:
        assignee_id = case.backoffice_assigned_user_id
        if assignee_id is None:
            icon, label = "icon-user", "Unassigned"
        elif assignee_id == self.current_user_id:
            icon, label = "icon-user-check", "Assigned to you"
        else:
            email = self.author_emails.get(assignee_id, "another agent")
            icon, label = "icon-user-check", f"Assigned to {email}"
        with tag.div(classes="badge badge-ghost badge-sm gap-1"):
            with tag.span(classes=icon):
                pass
            text(label)

    def _assignment_urls(self, request: Request, case: SupportCase) -> tuple[str, str]:
        # Assignment is advisory and generic to any case type, so it posts to
        # the case-keyed support_cases endpoints and returns to the case detail
        # page afterwards — keeping the original origin so the back link holds.
        detail_path = append_return_to(
            request.url_for("support_cases:detail", case_id=case.id).path,
            self.return_to,
        )
        take_url = f"{request.url_for('support_cases:take', case_id=case.id)}?{urlencode({'return_to': detail_path})}"
        release_url = f"{request.url_for('support_cases:release', case_id=case.id)}?{urlencode({'return_to': detail_path})}"
        return take_url, release_url

    def _render_org_link(self, request: Request) -> None:
        url = str(request.url_for("organizations:detail", organization_id=self.org.id))
        with tag.a(href=url, classes="btn btn-sm btn-outline gap-1"):
            attr("target", "_blank")
            attr("rel", "noopener noreferrer")
            text("View organization")
            with tag.div(classes="icon-external-link"):
                pass

    def _render_assignment_button(self, request: Request, case: SupportCase) -> None:
        take_url, release_url = self._assignment_urls(request, case)
        if case.backoffice_assigned_user_id == self.current_user_id:
            with button(size="sm", outline=True, hx_post=release_url):
                with tag.span(classes="icon-user-minus"):
                    pass
                text("Release")
        else:
            label = (
                "Take over"
                if case.backoffice_assigned_user_id is not None
                else "Take case"
            )
            with button(variant="neutral", size="sm", hx_post=take_url):
                with tag.span(classes="icon-user-plus"):
                    pass
                text(label)

    def _render_appeal_decision_buttons(self, request: Request) -> None:
        approve_url = self._with_return_to(
            str(
                request.url_for(
                    "organizations:appeal_case_approve_dialog",
                    organization_id=self.org.id,
                )
            )
        )
        deny_url = self._with_return_to(
            str(
                request.url_for(
                    "organizations:appeal_case_deny_dialog",
                    organization_id=self.org.id,
                )
            )
        )
        with button(
            variant="error",
            size="sm",
            outline=True,
            hx_get=deny_url,
            hx_target="#modal",
        ):
            with tag.span(classes="icon-x"):
                pass
            text("Deny appeal")
        with button(
            variant="primary", size="sm", hx_get=approve_url, hx_target="#modal"
        ):
            with tag.span(classes="icon-check"):
                pass
            text("Approve appeal")

    # -- Dispute details ----------------------------------------------------

    def _render_dispute_summary(self, dispute: Dispute) -> None:
        """The chargeback at a glance: what is owed, why, by when, and whether
        it has gone to the processor."""
        with tag.div(classes="rounded-xl border border-base-300"):
            self._panel_header("icon-gavel", "Dispute")
            with tag.div(classes="flex flex-col gap-4 px-4 py-4"):
                with self._fact("Amount at risk", "icon-banknote"):
                    with tag.span(classes="font-medium"):
                        text(
                            formatters.currency(
                                dispute.amount + dispute.tax_amount, dispute.currency
                            )
                        )
                with self._fact("Reason", "icon-circle-question-mark"):
                    text(self._dispute_reason(dispute))
                self._render_evidence_due(dispute)
                with self._fact("Sent to the processor", "icon-send"):
                    if dispute.has_evidence:
                        text(f"Submitted ({dispute.submission_count})")
                    else:
                        with tag.span(classes="text-base-content/50"):
                            text("Not submitted")

    def _render_evidence_due(self, dispute: Dispute) -> None:
        due_by = dispute.evidence_due_by
        if dispute.status != DisputeStatus.needs_response or due_by is None:
            with self._fact("Evidence due", "icon-calendar-clock"):
                evidence_due_label(due_by, dispute.past_due, dispute.status)
            return
        now = utc_now()
        merchant_due_by = dispute.merchant_evidence_due_by
        if merchant_due_by is None or merchant_due_by == due_by:
            deadlines = [("Evidence due", "icon-calendar-clock", due_by)]
        else:
            deadlines = [
                ("Evidence due from us", "icon-calendar-clock", due_by),
                ("Evidence due from merchant", "icon-store", merchant_due_by),
            ]
        for label, icon, deadline in deadlines:
            ours = deadline is due_by
            remaining = deadline - now
            with self._fact(label, icon):
                with tag.div(classes="flex flex-col leading-tight"):
                    with tag.span(classes="font-medium"):
                        if remaining < timedelta(0) or (ours and dispute.past_due):
                            classes("text-error" if ours else "text-base-content/50")
                            text("Past due" if ours else "Passed")
                        else:
                            if ours and remaining < EVIDENCE_REVIEW_MARGIN:
                                classes("text-warning")
                            text(time_left(remaining, with_hours=True))
                    with tag.span(classes="text-xs text-base-content/50"):
                        text(deadline.strftime("%b %-d, %Y %H:%M UTC"))

    def _panel_header(self, icon: str, title: str) -> None:
        with tag.div(
            classes="flex items-center gap-2 px-4 py-3 border-b border-base-300"
        ):
            with tag.span(classes=f"{icon} text-base-content/60"):
                pass
            with tag.span(classes="text-sm font-medium"):
                text(title)

    def _render_dispute_details(self, request: Request, dispute: Dispute) -> None:
        """Where to look the chargeback up: its customer, order and processor."""
        order_url = str(request.url_for("orders:get", id=dispute.order_id))
        customer = dispute.customer
        customer_url = str(request.url_for("customers:get", id=customer.id))
        with tag.div(classes="rounded-xl border border-base-300"):
            self._panel_header("icon-info", "Details")
            with tag.div(classes="flex flex-col gap-4 px-4 py-4"):
                with self._fact("Customer", "icon-user"):
                    with tag.a(href=customer_url, classes="link break-all"):
                        text(customer.email or customer.display_name)
                    if customer.email and customer.name:
                        with tag.div(classes="text-xs text-base-content/60"):
                            text(customer.name)
                with self._fact("Order", "icon-receipt"):
                    with tag.a(href=order_url, classes="link"):
                        text("View order")
                if dispute.payment_processor_id:
                    with self._fact("Processor dispute ID", "icon-hash"):
                        self._render_processor_id(dispute)

    def _render_win_reason(self, case: DisputeSupportCase) -> None:
        if case.win_reason is None:
            with tag.span(classes="text-base-content/50"):
                text("Not provided")
            return
        label = _WIN_REASON_LABELS.get(case.win_reason, case.win_reason.value)
        if case.win_reason == DisputeWinReason.other and case.win_reason_other:
            text(f"{label} — {case.win_reason_other}")
        else:
            text(label)

    def _explanation_message(self) -> SupportCaseMessage | None:
        """The merchant's first message, which carries the explanation from
        their counter and is shown in the response panel instead of the
        timeline."""
        if self.thread is None:
            return None
        case, _is_open, messages = self.thread
        if not isinstance(case, DisputeSupportCase):
            return None
        if DisputeEvidenceField.uncategorized_text in (case.evidence or {}):
            return None
        return next(
            (
                message
                for message in messages
                if message.author_kind == SupportCaseMessageAuthorKind.merchant
                and message.body
            ),
            None,
        )

    def _merchant_attachments(self) -> list[SupportCaseAttachment]:
        """Attachments carried by merchant-authored messages — internal
        case-level files must not appear in the merchant's response."""
        if self.thread is None:
            return []
        _case, _is_open, messages = self.thread
        merchant_message_ids = {
            message.id
            for message in messages
            if message.author_kind == SupportCaseMessageAuthorKind.merchant
        }
        return [
            attachment
            for attachment in self.attachments
            if attachment.message_id in merchant_message_ids
        ]

    def _render_merchant_response(self, request: Request, dispute: Dispute) -> None:
        """What the merchant gave to contest the dispute: their reason to win,
        one row per evidence field the processor expects, and their files, each
        with the category it is prepared under."""
        if self.thread is None:
            return
        case, _is_open, messages = self.thread
        if not isinstance(case, DisputeSupportCase):
            return
        prepare_url = str(
            request.url_for("support_cases:attachments_prepare", case_id=case.id)
        )
        with tag.form(
            method="post",
            action=prepare_url,
            hx_post=prepare_url,
            hx_target=f"#{PREPARED_FILES_REGION_ID}",
            hx_swap="outerHTML",
            classes="mb-8 rounded-xl border border-base-300",
        ):
            self._panel_header("icon-store", "Merchant's response")
            if not any(
                message.author_kind == SupportCaseMessageAuthorKind.merchant
                for message in messages
            ):
                with tag.div(classes="px-4 py-4 text-sm text-base-content/50"):
                    text("The merchant has not responded yet.")
                return
            self._render_evidence(request, dispute, case)

    def _render_evidence(
        self, request: Request, dispute: Dispute, case: DisputeSupportCase
    ) -> None:
        """Written answers on the left, files on the right."""
        evidence = case.evidence or {}
        attachments = {
            str(attachment.file_id): attachment for attachment in self.attachments
        }
        explanation = self._explanation_message()
        text_rows: list[tuple[str, str | None]] = []
        missing_files: list[str] = []
        from_the_order: list[str] = []
        for requirement in dispute.evidence_requirements:
            label = _EVIDENCE_FIELD_LABELS[requirement.field]
            entry: dict[str, Any] = evidence.get(requirement.field, {})
            text_value = entry.get("text")
            if (
                requirement.field == DisputeEvidenceField.uncategorized_text
                and explanation is not None
            ):
                text_value = explanation.body
            attachment = attachments.get(entry.get("file_id", ""))
            if text_value is None and attachment is None:
                if requirement.source == DisputeEvidenceSource.platform:
                    from_the_order.append(label)
                    continue
                if requirement.field in _EVIDENCE_IN_OTHER_FILES:
                    continue
            if attachment is not None:
                continue
            if text_value is None and requirement.kind == DisputeEvidenceKind.file:
                missing_files.append(EVIDENCE_FILE_CATEGORIES[requirement.field])
            else:
                text_rows.append((label, text_value))
        categories = sorted(
            (
                requirement.field
                for requirement in dispute.evidence_requirements
                if requirement.kind == DisputeEvidenceKind.file
            ),
            key=_is_other_evidence,
        )
        uploaded_for = {
            entry["file_id"]: DisputeEvidenceField(field)
            for field, entry in evidence.items()
            if "file_id" in entry
        }
        has_receipt = dispute.order.receipt_number is not None
        file_rows = [
            (
                attachment,
                uploaded_for.get(
                    str(attachment.file_id), DisputeEvidenceField.uncategorized_file
                ),
            )
            for attachment in self._merchant_attachments()
        ]

        with tag.div(
            classes="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-5 px-4 py-4"
        ):
            with tag.div(classes="flex flex-col gap-5 min-w-0"):
                with self._fact("Why they should win"):
                    self._render_win_reason(case)
                for label, text_value in text_rows:
                    with self._fact(label):
                        if text_value:
                            self._render_long_text(text_value)
                        else:
                            self._render_missing()
                if from_the_order:
                    with self._fact("Filled in from the order"):
                        with tag.span(classes="text-base-content/50"):
                            text(", ".join(from_the_order))
            with self._fact("Files"):
                with tag.div(
                    classes="mt-1 flex flex-col divide-y divide-base-300 "
                    "overflow-hidden rounded-lg border border-base-300"
                ):
                    if has_receipt:
                        self._render_placeholder_row(
                            "icon-receipt", "Receipt", "Added from the order"
                        )
                    self._render_placeholder_row(
                        "icon-file-text",
                        "Access activity log",
                        "Our records and the merchant's logs, as text",
                    )
                    for label in missing_files:
                        self._render_placeholder_row("icon-file-x", label)
                    for attachment, category in sorted(
                        file_rows, key=lambda row: _is_other_evidence(row[1])
                    ):
                        self._render_file_row(request, attachment, category, categories)
                    with tag.div(classes="flex justify-end bg-base-200/50 px-3 py-2"):
                        with button(size="sm", outline=True, type="submit"):
                            with tag.span(classes="icon-file-text"):
                                pass
                            text("Prepare for Stripe")
                render_prepared_files_region(
                    request,
                    case.id,
                    [
                        attachment
                        for attachment in self.attachments
                        if attachment.message_id is None
                    ],
                )

    def _render_missing(self) -> None:
        with tag.span(classes="badge badge-warning badge-sm"):
            text("Missing")

    def _render_long_text(self, value: str) -> None:
        is_long = len(value) > _LONG_TEXT_LENGTH
        with tag.div(classes="whitespace-pre-wrap break-words leading-relaxed"):
            if is_long:
                classes("line-clamp-4")
            linked_text(value)
        if is_long:
            with tag.button(
                type="button",
                classes="link text-xs text-base-content/60 mt-1",
                _="on click toggle .line-clamp-4 on previous <div/> "
                "then toggle .hidden on <span/> in me",
            ):
                with tag.span():
                    text("Show more")
                with tag.span(classes="hidden"):
                    text("Show less")

    def _render_file_row(
        self,
        request: Request,
        attachment: SupportCaseAttachment,
        category: DisputeEvidenceField,
        categories: Sequence[DisputeEvidenceField],
    ) -> None:
        """One of the merchant's files, with the category it is prepared
        under."""
        file = attachment.file
        url = str(
            request.url_for(
                "support_cases:attachment_download", attachment_id=attachment.id
            )
        )
        with tag.div(classes="flex items-center gap-3 px-3 py-2.5"):
            with tag.a(href=url, target="_blank", classes="flex-none"):
                _render_thumbnail(url, file)
            with tag.div(classes="min-w-0 flex-1"):
                with tag.div(classes="flex items-baseline gap-2"):
                    with tag.a(
                        href=url,
                        target="_blank",
                        classes="truncate text-sm font-medium hover:underline",
                    ):
                        text(file.name)
                    with tag.span(classes="flex-none text-xs text-base-content/60"):
                        text(_format_size(file.size))
                if not is_mergeable(file.mime_type):
                    with tag.div(classes="mt-1 text-xs text-base-content/50"):
                        text("Can't be added to a PDF")
                    return
                with tag.select(
                    name=f"{CATEGORY_INPUT_PREFIX}{attachment.id}",
                    classes="select select-xs mt-1.5 w-full",
                ):
                    for field in categories:
                        with tag.option(value=field, selected=field == category):
                            text(EVIDENCE_FILE_CATEGORIES[field])
                    with tag.option(value=""):
                        text("Leave out")

    def _render_placeholder_row(
        self, icon: str, title: str, note: str | None = None
    ) -> None:
        """A row for a file that is not one of the merchant's: the receipt,
        or a requested file they did not provide."""
        with tag.div(classes="flex items-center gap-3 px-3 py-2.5"):
            with tag.div(
                classes="flex h-12 w-12 flex-none items-center justify-center "
                "rounded-md border border-dashed border-base-300 "
                "text-base-content/30"
            ):
                with tag.span(classes=icon):
                    pass
            with tag.div(classes="min-w-0 flex-1"):
                with tag.div(classes="truncate text-sm font-medium"):
                    text(title)
                if note is not None:
                    with tag.div(classes="text-xs text-base-content/60"):
                        text(note)
            if note is None:
                self._render_missing()

    @contextlib.contextmanager
    def _fact(self, label: str, icon: str | None = None) -> Generator[None]:
        with tag.div(classes="flex flex-col gap-1 min-w-0"):
            with tag.div(
                classes="flex items-center gap-1.5 text-xs uppercase tracking-wide "
                "text-base-content/40"
            ):
                if icon is not None:
                    with tag.span(classes=icon):
                        pass
                text(label)
            with tag.div(classes="text-sm"):
                yield

    def _render_processor_id(self, dispute: Dispute) -> None:
        processor_id = dispute.payment_processor_id
        assert processor_id is not None
        if dispute.payment_processor == PaymentProcessor.stripe:
            with tag.a(
                href=f"https://dashboard.stripe.com/disputes/{processor_id}",
                classes="link inline-flex items-center gap-1 font-mono text-xs "
                "break-all",
            ):
                attr("target", "_blank")
                attr("rel", "noopener noreferrer")
                text(processor_id)
                with tag.div(classes="icon-external-link flex-none not-italic"):
                    pass
        else:
            with tag.span(classes="font-mono text-xs break-all"):
                text(processor_id)

    @staticmethod
    def _dispute_reason(dispute: Dispute) -> str:
        if dispute.reason is None:
            return "—"
        label = dispute.reason.replace("_", " ").capitalize()
        if dispute.network_reason_code:
            return f"{label} ({dispute.network_reason_code})"
        return label

    # -- Timeline -----------------------------------------------------------

    def _render_conversation(
        self,
        request: Request,
        case: SupportCase,
        is_open: bool,
        messages: Sequence[SupportCaseMessage],
    ) -> None:
        with tag.div(classes="rounded-xl border border-base-300"):
            self._panel_header("icon-messages-square", "Conversation")
            with tag.div(classes="px-4 py-6"):
                self._render_timeline(request, messages)
                if is_open and self.dispute is not None:
                    self._render_chat_state(request, case, is_chat_open(messages))
            self._render_composer(request, case, is_open)

    def _render_chat_state(
        self, request: Request, case: SupportCase, chat_open: bool
    ) -> None:
        with tag.div(
            classes="flex items-center justify-between gap-4 mt-10 "
            "text-sm text-base-content/60"
        ):
            if not chat_open:
                text("Sending a message opens the chat for the merchant.")
                return
            text("The chat is open.")
            close_url = self._with_return_to(
                str(request.url_for("support_cases:close_chat", case_id=case.id))
            )
            with button(size="sm", outline=True, hx_post=close_url):
                text("Close chat")

    def _render_timeline(
        self, request: Request, messages: Sequence[SupportCaseMessage]
    ) -> None:
        with tag.div(classes="relative"):
            # The rail line, centered under the icon nodes (w-9 → center 18px).
            with tag.div(
                classes="absolute left-[18px] top-5 bottom-5 w-px bg-base-300"
            ):
                pass
            with tag.div(
                classes="grid grid-cols-[minmax(0,15rem)_minmax(0,1fr)] gap-x-6 gap-y-10"
            ):
                for message in messages:
                    self._render_entry(request, message)

    def _render_entry(self, request: Request, message: SupportCaseMessage) -> None:
        is_event = message.type != SupportCaseMessageType.chat
        internal = not message.audience

        # Left cell: icon node + title + muted metadata.
        with tag.div(classes="flex gap-3"):
            icon, node = self._node(message, internal)
            # Opaque base hides the rail line behind translucent node tints.
            with tag.div(
                classes="relative z-10 flex-none w-9 h-9 rounded-full bg-base-100"
            ):
                with tag.div(
                    classes="w-full h-full rounded-full "
                    f"flex items-center justify-center {node}"
                ):
                    with tag.span(classes=f"{icon} text-base"):
                        pass
            with tag.div(classes="min-w-0 pt-1"):
                with tag.div(classes="text-sm font-medium leading-tight"):
                    text(self._title(message, internal))
                for line in self._meta_lines(message, is_event, internal):
                    with tag.div(classes="text-xs text-base-content/40 mt-0.5"):
                        text(line)

        # Right cell: conversation content (empty for pure milestones).
        self._render_content(request, message, is_event, internal)

    def _node(self, message: SupportCaseMessage, internal: bool) -> tuple[str, str]:
        if message.type != SupportCaseMessageType.chat:
            return _EVENT_NODES[message.type]
        if internal:
            return "icon-lock", "bg-warning/20 text-warning"
        if message.author_kind == SupportCaseMessageAuthorKind.merchant:
            return "icon-store", "bg-base-200 text-base-content/70"
        return "icon-headset", "bg-info/15 text-info"

    def _title(self, message: SupportCaseMessage, internal: bool) -> str:
        if message.type == SupportCaseMessageType.opened:
            return _OPENED_TITLES.get(self._case_type, "Case opened")
        if message.type != SupportCaseMessageType.chat:
            return _EVENT_TITLES[message.type]
        if internal:
            return "Internal note"
        return _AUTHOR_LABELS.get(message.author_kind, str(message.author_kind))

    def _meta_lines(
        self, message: SupportCaseMessage, is_event: bool, internal: bool
    ) -> list[str]:
        when = message.created_at.strftime("%b %-d, %H:%M UTC")
        author_id = (
            message.backoffice_author_user_id
            if message.author_kind == SupportCaseMessageAuthorKind.platform
            else message.author_user_id
        )
        email = self.author_emails.get(author_id) if author_id is not None else None
        # The title carries the role for chat; events/notes name the actor. The
        # email is the concrete identity. One piece of metadata per line.
        if is_event or internal:
            who = email or _AUTHOR_LABELS.get(
                message.author_kind, str(message.author_kind)
            )
            return [f"by {who}", when]
        return [email, when] if email else [when]

    def _render_content(
        self,
        request: Request,
        message: SupportCaseMessage,
        is_event: bool,
        internal: bool,
    ) -> None:
        if message is self._explanation_message():
            with tag.div(classes="text-sm text-base-content/50 pt-1"):
                text("Shown in the merchant's response above.")
            return

        attachments = self.attachments_by_message.get(message.id, [])
        if not message.body and not attachments:
            # Milestone with no body still occupies its grid cell.
            with tag.div():
                pass
            return

        merchant = message.author_kind == SupportCaseMessageAuthorKind.merchant
        justify = "justify-end" if merchant else "justify-start"
        with tag.div(classes="flex flex-col gap-2"):
            if message.body:
                with tag.div(classes=f"flex {justify}"):
                    with tag.div(
                        classes=f"max-w-md text-sm leading-relaxed whitespace-pre-wrap wrap-anywhere p-3 rounded-s {self._bubble(message, internal)}"
                    ):
                        linked_text(message.body)
            for attachment in attachments:
                with tag.div(classes=f"flex {justify}"):
                    render_attachment_pill(request, attachment)

    def _bubble(self, message: SupportCaseMessage, internal: bool) -> str:
        if internal:
            return (
                "bg-warning/10 border-l-2 border-warning rounded-2xl px-5 py-3.5 "
                "text-base-content/80"
            )
        if message.type == SupportCaseMessageType.appeal_approved:
            return "bg-success/10 rounded-2xl px-5 py-3.5"
        if message.type == SupportCaseMessageType.appeal_denied:
            return "bg-error/10 rounded-2xl px-5 py-3.5"
        if message.author_kind == SupportCaseMessageAuthorKind.merchant:
            return "bg-info/10 rounded-2xl px-5 py-3.5"
        return "bg-base-200 rounded-2xl px-5 py-3.5"

    # -- Composer -----------------------------------------------------------

    def _render_composer(
        self, request: Request, case: SupportCase, is_open: bool
    ) -> None:
        reply_url = self._with_return_to(
            str(request.url_for("support_cases:reply", case_id=case.id))
        )
        # A closed case only takes internal follow-ups after the decision.
        internal_only = not is_open
        with tag.div(
            classes="rounded-b-xl border-t border-base-300 bg-base-200/50 px-4 py-4"
        ):
            if not is_open:
                with tag.div(
                    classes="flex items-center gap-2 mb-3 text-sm text-base-content/60"
                ):
                    with tag.span(classes="icon-square"):
                        pass
                    text("This case is closed — only internal notes can be added.")
            with tag.form(hx_post=reply_url, classes="flex flex-col gap-3"):
                with tag.textarea(
                    name="body",
                    classes="textarea textarea-bordered w-full rounded-lg bg-base-100",
                    placeholder="Add an internal note…"
                    if internal_only
                    else "Write a reply to the merchant…",
                    rows="3",
                    required=True,
                ):
                    pass
                with tag.div(classes="flex items-center justify-between"):
                    if internal_only:
                        with tag.span(
                            classes="flex items-center gap-2 text-sm "
                            "text-base-content/60"
                        ):
                            with tag.span(classes="icon-lock"):
                                pass
                            text("Internal note — not visible to the merchant")
                    else:
                        with tag.label(
                            classes="flex items-center gap-2 cursor-pointer "
                            "text-sm text-base-content/60"
                        ):
                            with tag.input(
                                type="checkbox",
                                name="internal",
                                value="1",
                                classes="checkbox checkbox-sm",
                            ):
                                pass
                            text("Internal note — not visible to the merchant")
                    with button(variant="primary", size="sm", type="submit"):
                        with tag.span(
                            classes="icon-lock" if internal_only else "icon-send"
                        ):
                            pass
                        text("Add note" if internal_only else "Send")


__all__ = ["SupportCaseSection"]
