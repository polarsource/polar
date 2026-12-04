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
from polar.kit.versioning import QuerySchema
from polar.models.dispute import DisputeStatus
from polar.models.support_case import (
    DisputeWinReason,
    SupportCaseMessageAuthorKind,
    SupportCaseMessageType,
    SupportCaseType,
)
from polar.organization.schemas import OrganizationID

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


class SupportCaseThread(Schema):
    case: SupportCase
    messages: list[SupportCaseMessage]
    attachments: list[SupportCaseAttachment]
    is_open: bool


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


class DisputeEvidenceItem(Schema):
    """One piece of evidence for a dispute: text, or an uploaded file."""

    field: DisputeEvidenceField
    text: str | None = Field(default=None, min_length=1, max_length=20_000)
    file_id: UUID4 | None = None

    @model_validator(mode="after")
    def _require_text_or_file(self) -> Self:
        if (self.text is None) == (self.file_id is None):
            raise ValueError("Evidence needs either text or a file, not both.")
        return self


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
            item.file_id for item in self.evidence if item.file_id is not None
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
