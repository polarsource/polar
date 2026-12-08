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


def _merchant_message(body: str) -> SupportCaseMessage:
    return SupportCaseMessage(
        id=uuid4(), author_kind=SupportCaseMessageAuthorKind.merchant, body=body
    )


def _section(
    evidence: dict[str, Any],
    messages: list[SupportCaseMessage],
    attachments: list[SupportCaseAttachment] | None = None,
) -> SupportCaseSection:
    return SupportCaseSection(
        Organization(),
        thread=(DisputeSupportCase(evidence=evidence), True, messages),
        attachments=attachments or [],
    )


def _render_merchant_response(section: SupportCaseSection, reason: str) -> str:
    with document() as doc:
        with tag.div():
            section._render_merchant_response(MagicMock(), Dispute(reason=reason))
    return doc.to_html()


class TestRenderMerchantResponse:
    def test_shows_merchant_answers_and_marks_missing_fields(self) -> None:
        message = _merchant_message("They never canceled.")
        file_id = uuid4()
        attachment = SupportCaseAttachment(
            id=uuid4(),
            file_id=file_id,
            message_id=message.id,
            file=File(name="policy.pdf", mime_type="application/pdf", size=2_000_000),
        )
        section = _section(
            {
                "cancellation_rebuttal": {"text": "Still active."},
                "cancellation_policy": {"file_id": str(file_id), "size": 2_000_000},
            },
            [message],
            [attachment],
        )

        html = _render_merchant_response(section, "subscription_canceled")

        assert "Why the subscription was still active" in html
        assert "Still active." in html
        assert html.count("policy.pdf") == 1
        assert "They never canceled." in html
        assert html.count("Missing") == 1
        assert "Field files: 2.0 MB of 4.5 MB" in html

    def test_platform_fields_are_summarized(self) -> None:
        section = _section({}, [_merchant_message("Not fraud.")])

        html = _render_merchant_response(section, "fraudulent")

        assert "IP address at purchase, Customer name, Customer email" in html
        assert "Other supporting files" not in html
        assert html.count("Missing") == 1

    def test_no_response_yet(self) -> None:
        html = _render_merchant_response(_section({}, []), "fraudulent")

        assert "The merchant has not responded yet." in html
        assert "Missing" not in html

    def test_explanation_is_not_repeated_in_the_timeline(self) -> None:
        message = _merchant_message("They never canceled.")
        section = _section({}, [message])

        with document() as doc:
            with tag.div():
                section._render_content(MagicMock(), message, False, False)

        assert "They never canceled." not in doc.to_html()

    def test_every_evidence_field_has_a_label(self) -> None:
        assert set(_EVIDENCE_FIELD_LABELS) == set(DisputeEvidenceField)
