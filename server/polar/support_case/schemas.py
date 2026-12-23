from typing import Annotated, Literal, Self

from fastapi import Path
from pydantic import UUID4, Discriminator, Field, TypeAdapter, model_validator

from polar.dispute.evidence import DisputeEvidenceField
from polar.dispute.schemas import Dispute
from polar.exceptions import ResourceNotFound
from polar.kit.schemas import (
    ClassName,
    IDSchema,
    MultipleQueryFilter,
    Schema,
    SetSchemaReference,
    TimestampedSchema,
)
from polar.kit.versioning import QuerySchema, Version
from polar.models.dispute import DisputeStatus
from polar.models.support_case import (
    DisputeWinReason,
    SupportCaseMessageAuthorKind,
    SupportCaseMessageType,
    SupportCaseType,
)
from polar.organization.schemas import OrganizationID
from polar.version import V2027_01

SupportCaseID = Annotated[UUID4, Path(description="The support case ID.")]
SupportCaseAttachmentID = Annotated[UUID4, Path(description="The attachment ID.")]

SupportCaseNotFound = {
    "description": "Support case not found.",
    "model": ResourceNotFound.schema(),
}


class SupportCaseMessage(IDSchema, TimestampedSchema):
    type: SupportCaseMessageType
    author_kind: SupportCaseMessageAuthorKind
    body: str | None


class SupportCase(IDSchema, TimestampedSchema):
    type: SupportCaseType


class SupportCaseListItemBase(IDSchema, TimestampedSchema): ...


class DisputeSupportCaseListItem(SupportCaseListItemBase):
    type: Literal[SupportCaseType.dispute]
    dispute: Dispute = Field(description="The dispute this case handles.")
    merchant_responded: Annotated[bool, Version(starting_from=V2027_01)] = Field(
        description="Whether the merchant has responded, or the evidence is submitted."
    )


class ReviewAppealSupportCaseListItem(SupportCaseListItemBase):
    type: Literal[SupportCaseType.review_appeal]


SupportCaseListItem = Annotated[
    DisputeSupportCaseListItem | ReviewAppealSupportCaseListItem,
    Discriminator("type"),
    SetSchemaReference("SupportCaseListItem"),
    ClassName("SupportCaseListItem"),
]

SupportCaseListItemAdapter: TypeAdapter[SupportCaseListItem] = TypeAdapter[
    SupportCaseListItem
](SupportCaseListItem)


class SupportCaseAttachmentFile(Schema):
    name: str
    mime_type: str
    size: int


class SupportCaseAttachment(IDSchema, TimestampedSchema):
    # Null only for non-conversational (case-level) attachments; user uploads
    # always carry a message, so today this is always set.
    message_id: UUID4 | None
    file: SupportCaseAttachmentFile


class SupportCaseEvidence(Schema):
    """Evidence the merchant gave for one of a dispute's evidence fields."""

    field: DisputeEvidenceField
    text: str | None
    attachment_id: UUID4 | None


class SupportCaseThread(Schema):
    case: SupportCase
    messages: list[SupportCaseMessage]
    attachments: list[SupportCaseAttachment]
    evidence: list[SupportCaseEvidence]
    is_open: bool
    merchant_responded: Annotated[bool, Version(starting_from=V2027_01)] = Field(
        description="Whether the merchant has responded, or the evidence is submitted."
    )
    chat_open: Annotated[bool, Version(starting_from=V2027_01)] = Field(
        description="Whether the merchant can write in the dispute's chat."
    )


class SupportCaseMessageCreateBase(Schema):
    """A reply: free text, attachments (already uploaded files), or both."""

    body: str | None = Field(default=None, min_length=1, max_length=5000)
    file_ids: list[UUID4] = Field(default_factory=list, max_length=10)

    @property
    def attachment_file_ids(self) -> list[UUID4]:
        return self.file_ids

    @model_validator(mode="after")
    def _require_content(self) -> Self:
        if not self.body and not self.attachment_file_ids:
            raise ValueError("A reply needs a body, an attachment, or both.")
        return self


class ReviewAppealSupportCaseMessageCreate(SupportCaseMessageCreateBase):
    """A reply on a review-appeal case."""

    type: Literal[SupportCaseType.review_appeal]


class DisputeEvidenceText(Schema):
    """Evidence for a dispute given as text."""

    field: Literal[
        DisputeEvidenceField.access_activity_log,
        DisputeEvidenceField.cancellation_policy_disclosure,
        DisputeEvidenceField.cancellation_rebuttal,
        DisputeEvidenceField.duplicate_charge_explanation,
        DisputeEvidenceField.refund_policy_disclosure,
        DisputeEvidenceField.refund_refusal_explanation,
    ]
    text: str = Field(min_length=1, max_length=20_000)


class DisputeEvidenceFile(Schema):
    """Evidence for a dispute given as an uploaded file."""

    field: Literal[
        DisputeEvidenceField.cancellation_policy,
        DisputeEvidenceField.customer_communication,
        DisputeEvidenceField.duplicate_charge_documentation,
        DisputeEvidenceField.refund_policy,
        DisputeEvidenceField.uncategorized_file,
    ]
    file_id: UUID4


DisputeEvidenceItem = Annotated[
    DisputeEvidenceText | DisputeEvidenceFile, Discriminator("field")
]


class DisputeSupportCaseMessageCreate(SupportCaseMessageCreateBase):
    """A reply on a dispute case."""

    type: Literal[SupportCaseType.dispute]
    win_reason: DisputeWinReason | None = Field(
        default=None,
        description=(
            "The merchant's stated grounds for contesting, "
            "set on the counter submission."
        ),
    )
    win_reason_other: str | None = Field(
        default=None,
        min_length=1,
        max_length=500,
        description="Free-text detail when `win_reason` is `other`.",
    )
    evidence: list[DisputeEvidenceItem] = Field(
        default_factory=list,
        max_length=16,
        description=(
            "Evidence for the dispute's `evidence_requirements`, one item per field."
        ),
    )

    @property
    def attachment_file_ids(self) -> list[UUID4]:
        evidence_file_ids = [
            item.file_id
            for item in self.evidence
            if isinstance(item, DisputeEvidenceFile)
        ]
        return list(dict.fromkeys([*self.file_ids, *evidence_file_ids]))

    @model_validator(mode="after")
    def _validate_evidence_fields_unique(self) -> Self:
        fields = [item.field for item in self.evidence]
        if len(fields) != len(set(fields)):
            raise ValueError("Each evidence field can only be given once.")
        return self

    @model_validator(mode="after")
    def _validate_win_reason(self) -> Self:
        if (
            self.win_reason_other is not None
            and self.win_reason != DisputeWinReason.other
        ):
            raise ValueError(
                "win_reason_other is only allowed when win_reason is `other`."
            )
        if self.win_reason == DisputeWinReason.other and not self.win_reason_other:
            raise ValueError("win_reason `other` requires win_reason_other.")
        return self


SupportCaseMessageCreate = Annotated[
    ReviewAppealSupportCaseMessageCreate | DisputeSupportCaseMessageCreate,
    Discriminator("type"),
    SetSchemaReference("SupportCaseMessageCreate"),
]


class HumanReviewRequest(Schema):
    reason: str = Field(min_length=50, max_length=5000)


class SupportCaseListParams(QuerySchema):
    organization_id: MultipleQueryFilter[OrganizationID] | None = Field(
        None, title="OrganizationID Filter", description="Filter by organization ID."
    )
    type: MultipleQueryFilter[SupportCaseType] | None = Field(
        None, title="Type Filter", description="Filter by support case type."
    )
    dispute_status: MultipleQueryFilter[DisputeStatus] | None = Field(
        None,
        title="DisputeStatus Filter",
        description="Filter dispute cases by the linked dispute's status.",
    )
    merchant_responded: Annotated[bool | None, Version(starting_from=V2027_01)] = Field(
        None,
        title="MerchantResponded Filter",
        description="Filter by whether the merchant has responded.",
    )
