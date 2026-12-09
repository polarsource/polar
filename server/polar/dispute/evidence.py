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
    ),
    "credit_not_processed": (
        DisputeEvidenceField.refund_policy,
        DisputeEvidenceField.refund_policy_disclosure,
        DisputeEvidenceField.refund_refusal_explanation,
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


EVIDENCE_FIELD_LABELS: dict[DisputeEvidenceField, str] = {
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

_REASON_EXPLANATIONS: dict[str, str] = {
    "fraudulent": "The cardholder told their bank they didn't authorize this payment.",
    "unrecognized": (
        "The account owner doesn't recognize the payment on their account statement."
    ),
    "duplicate": (
        "The customer says they were charged more than once for the same purchase."
    ),
    "product_not_received": (
        "The customer says they never received the product or service."
    ),
    "product_unacceptable": (
        "The customer says the product or service wasn't as described or was defective."
    ),
    "subscription_canceled": (
        "The customer says they were charged after canceling their subscription."
    ),
    "credit_not_processed": (
        "The customer says a refund they were owed was never processed."
    ),
}


def get_reason_explanation(reason: str | None) -> str:
    return _REASON_EXPLANATIONS.get(
        reason or "", "The customer disputed this payment with their bank."
    )
