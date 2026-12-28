from typing import get_args

from polar.dispute.evidence import (
    DisputeEvidenceField,
    DisputeEvidenceKind,
    DisputeEvidenceRequirement,
    DisputeEvidenceSource,
    get_evidence_requirements,
)
from polar.support_case.schemas import DisputeEvidenceFile, DisputeEvidenceText

REASONS = (
    "fraudulent",
    "unrecognized",
    "product_not_received",
    "debit_not_authorized",
    "product_unacceptable",
    "subscription_canceled",
    "credit_not_processed",
    "duplicate",
)


def test_unknown_reason_gets_common_requirements() -> None:
    assert get_evidence_requirements("not_a_reason") == get_evidence_requirements(None)
    assert get_evidence_requirements(None)[-1] == DisputeEvidenceRequirement(
        field=DisputeEvidenceField.uncategorized_file,
        kind=DisputeEvidenceKind.file,
        source=DisputeEvidenceSource.merchant,
    )


def test_reason_requirements_have_no_duplicates() -> None:
    for reason in REASONS:
        fields = [r.field for r in get_evidence_requirements(reason)]
        assert len(fields) > len(get_evidence_requirements(None))
        assert len(fields) == len(set(fields))


def test_access_log_is_asked_for_except_on_duplicates() -> None:
    assert {
        reason
        for reason in REASONS
        if DisputeEvidenceField.access_activity_log
        not in {r.field for r in get_evidence_requirements(reason)}
    } == {"duplicate"}


def test_platform_provides_customer_details() -> None:
    by_field = {r.field: r for r in get_evidence_requirements("fraudulent")}
    assert (
        by_field[DisputeEvidenceField.customer_name].source
        == DisputeEvidenceSource.platform
    )
    assert (
        by_field[DisputeEvidenceField.access_activity_log].kind
        == DisputeEvidenceKind.text
    )


def test_reply_schemas_accept_the_evidence_merchants_provide() -> None:
    requirements = [
        requirement
        for reason in REASONS
        for requirement in get_evidence_requirements(reason)
        if requirement.source == DisputeEvidenceSource.merchant
        and requirement.field != DisputeEvidenceField.uncategorized_text
    ]
    for schema, kind in (
        (DisputeEvidenceText, DisputeEvidenceKind.text),
        (DisputeEvidenceFile, DisputeEvidenceKind.file),
    ):
        assert set(get_args(schema.model_fields["field"].annotation)) == {
            requirement.field
            for requirement in requirements
            if requirement.kind == kind
        }
