from dataclasses import dataclass
from enum import StrEnum


class DisputeEvidenceKind(StrEnum):
    text = "text"
    file = "file"


class DisputeEvidenceSource(StrEnum):
    merchant = "merchant"
    platform = "platform"


class DisputeEvidenceField(StrEnum):
    access_activity_log = "access_activity_log"
    cancellation_policy = "cancellation_policy"
    cancellation_policy_disclosure = "cancellation_policy_disclosure"
    cancellation_rebuttal = "cancellation_rebuttal"
    customer_communication = "customer_communication"
    customer_email_address = "customer_email_address"
    customer_name = "customer_name"
    customer_purchase_ip = "customer_purchase_ip"
    duplicate_charge_documentation = "duplicate_charge_documentation"
    duplicate_charge_explanation = "duplicate_charge_explanation"
    product_description = "product_description"
    refund_policy = "refund_policy"
    refund_policy_disclosure = "refund_policy_disclosure"
    refund_refusal_explanation = "refund_refusal_explanation"
    uncategorized_file = "uncategorized_file"
    uncategorized_text = "uncategorized_text"


@dataclass(frozen=True)
class DisputeEvidenceRequirement:
    field: DisputeEvidenceField
    kind: DisputeEvidenceKind
    source: DisputeEvidenceSource


_FILE_FIELDS = frozenset(
    {
        DisputeEvidenceField.cancellation_policy,
        DisputeEvidenceField.customer_communication,
        DisputeEvidenceField.duplicate_charge_documentation,
        DisputeEvidenceField.refund_policy,
        DisputeEvidenceField.uncategorized_file,
    }
)

_PLATFORM_FIELDS = frozenset(
    {
        DisputeEvidenceField.customer_email_address,
        DisputeEvidenceField.customer_name,
        DisputeEvidenceField.customer_purchase_ip,
        DisputeEvidenceField.product_description,
    }
)

_COMMON_FIELDS = (
    DisputeEvidenceField.customer_communication,
    DisputeEvidenceField.uncategorized_text,
    DisputeEvidenceField.uncategorized_file,
)

_PURCHASE_FIELDS = (
    DisputeEvidenceField.customer_purchase_ip,
    DisputeEvidenceField.customer_name,
    DisputeEvidenceField.customer_email_address,
    DisputeEvidenceField.access_activity_log,
)

_REASON_FIELDS: dict[str, tuple[DisputeEvidenceField, ...]] = {
    "fraudulent": _PURCHASE_FIELDS,
    "unrecognized": _PURCHASE_FIELDS,
    "product_not_received": _PURCHASE_FIELDS,
    "debit_not_authorized": _PURCHASE_FIELDS,
    "product_unacceptable": (
        DisputeEvidenceField.product_description,
        DisputeEvidenceField.refund_policy,
        DisputeEvidenceField.refund_policy_disclosure,
        DisputeEvidenceField.access_activity_log,
    ),
    "subscription_canceled": (
        DisputeEvidenceField.cancellation_policy,
        DisputeEvidenceField.cancellation_policy_disclosure,
        DisputeEvidenceField.cancellation_rebuttal,
        DisputeEvidenceField.access_activity_log,
    ),
    "credit_not_processed": (
        DisputeEvidenceField.refund_policy,
        DisputeEvidenceField.refund_policy_disclosure,
        DisputeEvidenceField.refund_refusal_explanation,
        DisputeEvidenceField.access_activity_log,
    ),
    "duplicate": (
        DisputeEvidenceField.duplicate_charge_explanation,
        DisputeEvidenceField.duplicate_charge_documentation,
    ),
}


def get_evidence_requirements(
    reason: str | None,
) -> list[DisputeEvidenceRequirement]:
    return [
        DisputeEvidenceRequirement(
            field=field,
            kind=(
                DisputeEvidenceKind.file
                if field in _FILE_FIELDS
                else DisputeEvidenceKind.text
            ),
            source=(
                DisputeEvidenceSource.platform
                if field in _PLATFORM_FIELDS
                else DisputeEvidenceSource.merchant
            ),
        )
        for field in (*_REASON_FIELDS.get(reason or "", ()), *_COMMON_FIELDS)
    ]
