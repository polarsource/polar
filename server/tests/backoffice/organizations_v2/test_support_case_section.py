from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

from tagflow import document, tag

from polar.backoffice.organizations_v2.views.sections.support_case_section import (
    _EVIDENCE_FIELD_LABELS,
    SupportCaseSection,
)
from polar.dispute.evidence import DisputeEvidenceField
from polar.models import Dispute, File, Organization
from polar.models.support_case import (
    DisputeSupportCase,
    SupportCaseAttachment,
    SupportCaseMessage,
    SupportCaseMessageAuthorKind,
)


def _render_evidence_fields(
    reason: str,
    evidence: dict[str, Any],
    *,
    attachments: list[SupportCaseAttachment] | None = None,
    messages: list[SupportCaseMessage] | None = None,
) -> str:
    section = SupportCaseSection(
        Organization(),
        thread=(DisputeSupportCase(evidence=evidence), True, messages or []),
        attachments=attachments or [],
    )
    with document() as doc:
        with tag.div():
            section._render_evidence_fields(MagicMock(), Dispute(reason=reason))
    return doc.to_html()


class TestRenderEvidenceFields:
    def test_shows_merchant_answers_and_marks_missing_fields(self) -> None:
        file_id = uuid4()
        attachment = SupportCaseAttachment(
            id=uuid4(),
            file_id=file_id,
            file=File(name="policy.pdf", mime_type="application/pdf", size=2_000_000),
        )
        html = _render_evidence_fields(
            "subscription_canceled",
            {
                "cancellation_rebuttal": {"text": "Still active."},
                "cancellation_policy": {"file_id": str(file_id), "size": 2_000_000},
            },
            attachments=[attachment],
            messages=[
                SupportCaseMessage(
                    author_kind=SupportCaseMessageAuthorKind.merchant,
                    body="They never canceled.",
                )
            ],
        )

        assert "Why the subscription was still active" in html
        assert "Still active." in html
        assert "policy.pdf" in html
        assert "They never canceled." in html
        assert html.count("Missing") == 1
        assert "Field files: 2.0 MB of 4.5 MB" in html

    def test_platform_fields_come_from_the_order(self) -> None:
        html = _render_evidence_fields("fraudulent", {})

        assert html.count("From the order") == 3
        assert "Other supporting files" not in html
        assert html.count("Missing") == 2

    def test_every_evidence_field_has_a_label(self) -> None:
        assert set(_EVIDENCE_FIELD_LABELS) == set(DisputeEvidenceField)
