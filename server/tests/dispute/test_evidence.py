from polar.dispute.evidence import (
    DisputeEvidenceField,
    DisputeEvidenceKind,
    DisputeEvidenceRequirement,
    DisputeEvidenceSource,
    get_evidence_requirements,
)


def test_unknown_reason_gets_common_requirements() -> None:
    assert get_evidence_requirements("not_a_reason") == get_evidence_requirements(None)
    assert get_evidence_requirements(None)[-1] == DisputeEvidenceRequirement(
        field=DisputeEvidenceField.uncategorized_file,
        kind=DisputeEvidenceKind.file,
        source=DisputeEvidenceSource.merchant,
    )


def test_reason_requirements_have_no_duplicates() -> None:
    for reason in (
        "fraudulent",
        "unrecognized",
        "product_not_received",
        "product_unacceptable",
        "subscription_canceled",
        "credit_not_processed",
        "duplicate",
    ):
        fields = [r.field for r in get_evidence_requirements(reason)]
        assert len(fields) > len(get_evidence_requirements(None))
        assert len(fields) == len(set(fields))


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
