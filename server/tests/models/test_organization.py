from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from polar.enums import RateLimitGroup
from polar.kit.utils import utc_now
from polar.models import Organization, OrganizationReview
from polar.models.organization import (
    STATUS_CAPABILITIES,
    HostedPortalUnavailable,
    OrganizationStatus,
)
from polar.organization.repository import OrganizationRepository
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture


def test_organization_display_name() -> None:
    organization = Organization(id=uuid4(), name=None, slug=None)
    assert organization.display_name == str(organization.id)
    organization.slug = "acme"
    assert organization.display_name == "acme"
    organization.name = "Acme Inc."
    assert organization.display_name == "Acme Inc."


@pytest.mark.parametrize(
    ("platform_id", "slug", "expected"),
    [
        (None, "acme", "/dashboard/acme/settings"),
        (None, None, "/dashboard"),
        (uuid4(), "acme", "/dashboard"),
    ],
)
def test_dashboard_path(
    platform_id: UUID | None, slug: str | None, expected: str
) -> None:
    organization = Organization(platform_id=platform_id, slug=slug)
    assert organization.dashboard_path("/settings") == expected


class TestHostedPortalURL:
    @pytest.mark.parametrize(
        ("platform_id", "slug"), [(uuid4(), "acme"), (None, None), (uuid4(), None)]
    )
    def test_unavailable(self, platform_id: UUID | None, slug: str | None) -> None:
        organization = Organization(platform_id=platform_id, slug=slug)
        with pytest.raises(HostedPortalUnavailable):
            _ = organization.hosted_portal_url


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("slug", "ready"), [(None, False), ("", False), ("acme", True)]
)
async def test_payment_readiness_requires_slug(
    session: AsyncSession, organization: Organization, slug: str | None, ready: bool
) -> None:
    organization.slug = slug
    await session.flush()
    assert organization.can_accept_payments is ready
    assert (
        await session.scalar(
            select(Organization.can_accept_payments).where(
                Organization.id == organization.id
            )
        )
        is ready
    )


def test_missing_slug_for_statement_and_sender() -> None:
    organization = Organization(slug=None)
    with pytest.raises(ValueError, match="card statement descriptor"):
        organization.statement_descriptor()
    with pytest.raises(ValueError, match="sender email address"):
        _ = organization.email_from_reply


class TestSetStatusRateLimitGroup:
    @pytest.mark.parametrize(
        ("previous_status", "status", "group", "expected"),
        [
            pytest.param(
                OrganizationStatus.ACTIVE,
                OrganizationStatus.DENIED,
                RateLimitGroup.default,
                RateLimitGroup.restricted,
                id="denied-moves-default-to-restricted",
            ),
            pytest.param(
                OrganizationStatus.ACTIVE,
                OrganizationStatus.DENIED,
                RateLimitGroup.elevated,
                RateLimitGroup.elevated,
                id="denied-keeps-manual-group",
            ),
            pytest.param(
                OrganizationStatus.DENIED,
                OrganizationStatus.ACTIVE,
                RateLimitGroup.restricted,
                RateLimitGroup.default,
                id="reactivated-moves-back-to-default",
            ),
            pytest.param(
                OrganizationStatus.DENIED,
                OrganizationStatus.ACTIVE,
                RateLimitGroup.elevated,
                RateLimitGroup.elevated,
                id="reactivated-keeps-manual-group",
            ),
            pytest.param(
                OrganizationStatus.REVIEW,
                OrganizationStatus.ACTIVE,
                RateLimitGroup.restricted,
                RateLimitGroup.restricted,
                id="other-transition-keeps-restricted",
            ),
        ],
    )
    def test_transition(
        self,
        previous_status: OrganizationStatus,
        status: OrganizationStatus,
        group: RateLimitGroup,
        expected: RateLimitGroup,
    ) -> None:
        organization = Organization(
            status=previous_status,
            capabilities={**STATUS_CAPABILITIES[previous_status]},
            rate_limit_group=group,
        )

        organization.set_status(status)

        assert organization.rate_limit_group == expected


class TestCanChangePlan:
    @pytest.mark.parametrize(
        "status",
        [
            OrganizationStatus.ACTIVE,
            OrganizationStatus.REVIEW,
            OrganizationStatus.SNOOZED,
        ],
    )
    def test_allowed_statuses(self, status: OrganizationStatus) -> None:
        organization = Organization(status=status)
        assert organization.can_change_plan() is True

    @pytest.mark.parametrize(
        "status",
        [
            OrganizationStatus.CREATED,
            OrganizationStatus.DENIED,
            OrganizationStatus.BLOCKED,
            OrganizationStatus.OFFBOARDING,
            OrganizationStatus.OFFBOARDED,
        ],
    )
    def test_blocked_statuses(self, status: OrganizationStatus) -> None:
        organization = Organization(status=status)
        assert organization.can_change_plan() is False


@pytest.mark.anyio
class TestReviewRelationship:
    async def test_resolves_to_live_review_when_soft_deleted_exists(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """A soft-deleted prior review (e.g. a reset grandfathered one) must not
        shadow the live one — `organization.review` is the live row only."""
        await save_fixture(
            OrganizationReview(
                organization_id=organization.id,
                verdict=OrganizationReview.Verdict.FAIL,
                risk_score=90.0,
                violated_sections=[],
                reason="superseded",
                model_used="test",
                deleted_at=utc_now(),
            )
        )
        live = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.FAIL,
            risk_score=90.0,
            violated_sections=[],
            reason="live",
            model_used="test",
        )
        await save_fixture(live)

        session.expunge_all()
        repository = OrganizationRepository.from_session(session)
        loaded = await repository.get_by_id(
            organization.id, options=(joinedload(Organization.review),)
        )

        assert loaded is not None
        assert loaded.review is not None
        assert loaded.review.id == live.id
