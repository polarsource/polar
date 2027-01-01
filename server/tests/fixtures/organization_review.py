from datetime import UTC, datetime

from polar.organization_review.report import AgentReportV2, AnyAgentReport
from polar.organization_review.schemas import (
    DataSnapshot,
    DimensionAssessment,
    HistoryData,
    IdentityData,
    OrganizationData,
    PaymentMetrics,
    PayoutAccountData,
    ProductsData,
    ReviewAgentReport,
    ReviewContext,
    ReviewDimension,
    ReviewVerdict,
    RiskLevel,
    UsageInfo,
)


def make_agent_report(
    *,
    review_type: str = "submission",
    verdict: ReviewVerdict = ReviewVerdict.APPROVE,
    risk_level: RiskLevel = RiskLevel.LOW,
    model_used: str = "test-model",
) -> AnyAgentReport:
    """Build a minimal typed agent report for tests."""
    return AgentReportV2(
        review_type=review_type,
        report=ReviewAgentReport(
            verdict=verdict,
            summary="Test summary",
            violated_sections=[],
            dimensions=[
                DimensionAssessment(
                    dimension=ReviewDimension.POLICY_COMPLIANCE,
                    risk_level=risk_level,
                    confidence=0.9,
                    findings=[],
                    recommendation="OK",
                )
            ],
            overall_risk_level=risk_level,
            recommended_action="Approve",
        ),
        data_snapshot=DataSnapshot(
            context=ReviewContext.SUBMISSION,
            organization=OrganizationData(name="Test", slug="test"),
            products=ProductsData(),
            identity=IdentityData(),
            account=PayoutAccountData(),
            metrics=PaymentMetrics(),
            history=HistoryData(),
            collected_at=datetime(2026, 1, 1, tzinfo=UTC),
        ),
        model_used=model_used,
        duration_seconds=1.0,
        usage=UsageInfo(),
    )
