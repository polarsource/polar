import html
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from pytest_mock import MockerFixture

from polar.backoffice.app import app as backoffice_app
from polar.backoffice.dependencies import get_admin
from polar.backoffice.notes.repository import BackofficeNoteRepository
from polar.backoffice.organizations_v2.endpoints import _stripe_reject_reason_for_aup
from polar.enums import PayoutAccountType
from polar.kit.utils import utc_now
from polar.models import (
    BackofficeNote,
    BackofficeUser,
    OrganizationDomain,
    OrganizationEmail,
    PayoutAccount,
    Platform,
    UserOrganization,
)
from polar.models.backoffice_user_session import BackofficeUserSession
from polar.models.organization import Organization, OrganizationStatus
from polar.models.organization_risk_signal import OrganizationRiskSignal
from polar.models.payout import PayoutStatus
from polar.models.user import User
from polar.organization.repository import OrganizationRepository
from polar.organization_review.repository import OrganizationReviewRepository
from polar.organization_review.schemas import AUPSection, DecisionType
from polar.payout_account.repository import PayoutAccountRepository
from polar.postgres import AsyncSession, get_db_session
from tests.fixtures.database import SaveFixture
from tests.fixtures.organization_review import make_agent_report
from tests.fixtures.random_objects import (
    create_account,
    create_organization,
    create_organization_review,
    create_payout,
    create_payout_account,
)


async def _notes(session: AsyncSession, organization: Organization) -> str:
    await session.flush()
    notes = await BackofficeNoteRepository.from_session(session).list_by_organization(
        organization.id
    )
    return "\n".join(note.body for note in notes)


@pytest.fixture
async def backoffice_client(
    session: AsyncSession, backoffice_user_session: BackofficeUserSession
) -> AsyncGenerator[httpx2.AsyncClient]:
    backoffice_app.dependency_overrides[get_db_session] = lambda: session
    backoffice_app.dependency_overrides[get_admin] = lambda: backoffice_user_session
    try:
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=backoffice_app),
            base_url="http://test",
        ) as client:
            yield client
    finally:
        backoffice_app.dependency_overrides.pop(get_db_session, None)
        backoffice_app.dependency_overrides.pop(get_admin, None)


class TestStripeRejectReasonForAup:
    @pytest.mark.parametrize(
        "section",
        [
            AUPSection.VIRUSES_SPYWARE,
            AUPSection.FAKE_TESTIMONIALS_REVIEWS,
            AUPSection.INTELLECTUAL_PROPERTY_INFRINGEMENT,
            AUPSection.GET_RICH_SCHEMES,
            AUPSection.RESELLING_SOFTWARE_LICENSES,
        ],
    )
    def test_fraud_sections(self, section: AUPSection) -> None:
        assert _stripe_reject_reason_for_aup(section) == "fraud_other"

    @pytest.mark.parametrize(
        "section",
        [
            AUPSection.ADULT_CONTENT,
            AUPSection.GAMBLING_BETTING,
            AUPSection.MEDICAL_HEALTH_ADVICE,
            AUPSection.PHYSICAL_PRODUCTS,
            AUPSection.OTHER,
        ],
    )
    def test_terms_of_service_sections(self, section: AUPSection) -> None:
        assert _stripe_reject_reason_for_aup(section) == "terms_of_service"

    def test_every_section_maps_to_fraud_or_terms_of_service(self) -> None:
        # An AUP violation never implies "other" (risk of delinquency).
        for section in AUPSection:
            assert _stripe_reject_reason_for_aup(section) in {
                "fraud_other",
                "terms_of_service",
            }


@pytest.mark.anyio
class TestDenyDialog:
    @pytest.mark.parametrize(
        ("section", "label", "reason"),
        [
            (
                AUPSection.TRADING_FINANCIAL,
                "19. Trading and Financial Services",
                "Crypto trading bot",
            ),
            (
                AUPSection.AI_IMAGE_VIDEO_GENERATION,
                "37. AI image and video generation",
                "AI image and video generation platform",
            ),
        ],
    )
    async def test_stores_violated_aup_section(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        organization: Organization,
        section: AUPSection,
        label: str,
        reason: str,
    ) -> None:
        response = await backoffice_client.get(
            f"/organizations/{organization.id}/deny-dialog"
        )

        assert response.status_code == 200
        assert f'value="{section.value}"' in response.text
        assert label in response.text

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/deny-dialog",
            data={
                "override_reason": reason,
                "violated_aup_section": section.value,
            },
        )

        assert response.status_code == 303

        current = await OrganizationReviewRepository.from_session(
            session
        ).get_current_decision(organization.id)
        assert current is not None
        await session.refresh(current)
        assert current.violated_aup_section == section

    async def test_missing_aup_section_does_not_deny(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        response = await backoffice_client.post(
            f"/organizations/{organization.id}/deny-dialog",
            data={"override_reason": "Crypto trading bot"},
        )

        assert response.status_code == 200
        assert "An AUP section is required" in response.text

        current = await OrganizationReviewRepository.from_session(
            session
        ).get_current_decision(organization.id)
        assert current is None

    async def test_invalid_aup_section_does_not_deny(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        response = await backoffice_client.post(
            f"/organizations/{organization.id}/deny-dialog",
            data={
                "override_reason": "Crypto trading bot",
                "violated_aup_section": "not_a_section",
            },
        )

        assert response.status_code == 200
        assert "Invalid AUP section." in response.text

        current = await OrganizationReviewRepository.from_session(
            session
        ).get_current_decision(organization.id)
        assert current is None

    async def test_disables_stripe_account_when_opted_in(
        self,
        mocker: MockerFixture,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        organization: Organization,
        stripe_payout_account: PayoutAccount,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/deny-dialog",
            data={
                "override_reason": "Crypto trading bot",
                "violated_aup_section": "trading_financial",
                "disable_stripe_account": "on",
                "stripe_reject_reason": "fraud_other",
            },
        )

        assert response.status_code == 303
        enqueue_job_mock.assert_any_call(
            "payout_account.reject_stripe_account",
            payout_account_id=stripe_payout_account.id,
            reason="fraud_other",
        )

        current = await OrganizationReviewRepository.from_session(
            session
        ).get_current_decision(organization.id)
        assert current is not None
        assert current.violated_aup_section == AUPSection.TRADING_FINANCIAL

    async def test_invalid_stripe_reject_reason_does_not_deny(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        response = await backoffice_client.post(
            f"/organizations/{organization.id}/deny-dialog",
            data={
                "override_reason": "Crypto trading bot",
                "violated_aup_section": "trading_financial",
                "disable_stripe_account": "on",
                "stripe_reject_reason": "not_valid",
            },
        )

        assert response.status_code == 200
        assert "Select a valid Stripe reject reason." in response.text

        current = await OrganizationReviewRepository.from_session(
            session
        ).get_current_decision(organization.id)
        assert current is None


@pytest.mark.anyio
class TestBlockDialog:
    async def test_disables_stripe_account_when_opted_in(
        self,
        mocker: MockerFixture,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        organization: Organization,
        stripe_payout_account: PayoutAccount,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/block-dialog",
            data={
                "disable_stripe_account": "on",
                "stripe_reject_reason": "terms_of_service",
            },
        )

        assert response.status_code == 303
        enqueue_job_mock.assert_any_call(
            "payout_account.reject_stripe_account",
            payout_account_id=stripe_payout_account.id,
            reason="terms_of_service",
        )

        assert organization.status == OrganizationStatus.BLOCKED

    async def test_invalid_stripe_reject_reason_does_not_block(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        previous_status = organization.status

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/block-dialog",
            data={
                "disable_stripe_account": "on",
                "stripe_reject_reason": "nope",
            },
        )

        assert response.status_code == 200
        assert "Select a valid Stripe reject reason." in response.text
        assert organization.status == previous_status


@pytest.mark.anyio
class TestAddNote:
    async def test_shows_the_note_with_its_author_and_links(
        self,
        backoffice_client: httpx2.AsyncClient,
        organization: Organization,
        backoffice_user: BackofficeUser,
    ) -> None:
        organization.internal_notes = "Earlier note"

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/add-note",
            data={
                "note": "See https://example.com/ticket_(1) (https://example.com/ticket)."
            },
        )
        assert response.status_code == 303

        page = await backoffice_client.get(f"/organizations/{organization.id}")
        assert backoffice_user.email in page.text
        assert 'href="https://example.com/ticket_(1)"' in page.text
        assert 'href="https://example.com/ticket"' in page.text
        assert "Earlier note" in page.text


@pytest.mark.anyio
class TestEditNote:
    async def test_author_can_edit_their_note(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        backoffice_user: BackofficeUser,
    ) -> None:
        note = BackofficeNote(
            organization=organization, author=backoffice_user, body="Typo here"
        )
        await save_fixture(note)

        page = await backoffice_client.get(f"/organizations/{organization.id}")
        assert f"/organizations/{organization.id}/notes/{note.id}/edit" in page.text

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/notes/{note.id}/edit",
            data={"note": "Fixed"},
        )
        assert response.status_code == 303
        assert await _notes(session, organization) == "Fixed"

        page = await backoffice_client.get(f"/organizations/{organization.id}")
        assert "edited" in page.text

    @pytest.mark.parametrize("author", ["someone_else", "system"])
    async def test_cannot_edit_other_notes(
        self,
        author: str,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        other = BackofficeUser(email=f"{uuid.uuid4()}@example.com")
        await save_fixture(other)
        note = BackofficeNote(
            organization=organization,
            author=other if author == "someone_else" else None,
            body="Not yours",
        )
        await save_fixture(note)

        page = await backoffice_client.get(f"/organizations/{organization.id}")
        assert f"/notes/{note.id}/edit" not in page.text

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/notes/{note.id}/edit",
            data={"note": "Changed"},
        )
        assert response.status_code == 404
        assert await _notes(session, organization) == "Not yours"


@pytest.mark.anyio
class TestResetOnboardingDialog:
    async def test_warns_that_held_payouts_are_canceled(
        self,
        backoffice_client: httpx2.AsyncClient,
        organization: Organization,
    ) -> None:
        response = await backoffice_client.get(
            f"/organizations/{organization.id}/reset-onboarding-dialog"
        )

        assert response.status_code == 200
        assert "Cancel pending-review payouts" in response.text
        assert "return their reserved funds" in response.text

    async def test_resets_organization(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        organization: Organization,
        backoffice_user: BackofficeUser,
    ) -> None:
        organization.status = OrganizationStatus.ACTIVE
        organization.details_submitted_at = datetime.now(UTC)
        await session.flush()

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/reset-onboarding-dialog"
        )

        assert response.status_code == 303
        assert organization.status == OrganizationStatus.CREATED
        assert organization.details_submitted_at is None
        assert organization.onboarding_resubmission_requested_at is not None
        notes = await _notes(session, organization)
        assert backoffice_user.email in notes

    async def test_shows_error_when_organization_was_already_reset(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.CREATED
        await session.flush()

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/reset-onboarding-dialog"
        )

        assert response.status_code == 200
        assert (
            "Only active, review, or snoozed organizations can be reset "
            "for onboarding review."
        ) in response.text


@pytest.mark.anyio
class TestOffboardDialog:
    async def test_missing_aup_section_does_not_offboard(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        previous_status = organization.status

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/offboard-dialog",
            data={"reason": "Policy violation"},
        )

        assert response.status_code == 200
        assert "An AUP section is required" in response.text

        current = await OrganizationReviewRepository.from_session(
            session
        ).get_current_decision(organization.id)
        assert current is None
        assert organization.status == previous_status


@pytest.mark.anyio
class TestSetupManualAccount:
    async def test_switch_from_stripe(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
        user_organization: UserOrganization,
    ) -> None:
        stripe_account = await create_payout_account(
            save_fixture, organization, user, country="FR", currency="eur"
        )
        account_page = f"/organizations/{organization.id}?section=account"
        response = await backoffice_client.get(account_page)
        assert response.status_code == 200
        assert "Switch to Manual Payouts" in response.text

        url = f"/organizations/{organization.id}/setup-account"
        response = await backoffice_client.get(url)
        assert response.status_code == 200
        assert "Switch to Manual Payouts" in response.text
        assert 'value="FR"' in response.text
        assert str(stripe_account.id) in response.text

        response = await backoffice_client.post(url, data={"country": "FR"})
        assert response.status_code == 409

        data = {"previous_payout_account_id": str(stripe_account.id), "country": "FR"}
        response = await backoffice_client.post(url, data=data)
        assert response.status_code == 303
        await session.refresh(organization, ["payout_account"])
        manual = organization.payout_account
        assert manual is not None
        assert manual.type == PayoutAccountType.manual
        assert (manual.country, manual.currency) == ("FR", "usd")
        assert manual.admin_id == user.id
        await session.refresh(stripe_account)
        assert stripe_account.type == PayoutAccountType.stripe
        assert stripe_account.deleted_at is None

        response = await backoffice_client.post(url, data=data)
        assert response.status_code == 409

        response = await backoffice_client.get(account_page)
        assert response.status_code == 200
        assert "Switch to Manual Payouts" not in response.text


@pytest.mark.anyio
class TestDeletePayoutAccount:
    async def test_soft_deleted_organization_can_open_delete_modal(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        stripe_payout_account: PayoutAccount,
    ) -> None:
        organization.deleted_at = datetime.now(UTC)
        await save_fixture(organization)

        response = await backoffice_client.get(
            f"/organizations/{organization.id}/delete-payout-account"
        )

        assert response.status_code == 200
        assert "Delete Payout Account" in response.text

    async def test_shared_account_only_unlinks_this_organization(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        organization: Organization,
        organization_second: Organization,
        user: User,
    ) -> None:
        """Deleting the payout account from one organization's page must not
        destroy an account another organization still shares."""
        payout_account = await create_payout_account(
            save_fixture, organization, user, stripe_id="acct_shared"
        )
        organization_second.payout_account = payout_account
        await save_fixture(organization_second)

        stripe_mock = mocker.patch("polar.payout_account.service.stripe")
        stripe_mock.delete_account = mocker.AsyncMock(return_value=None)

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/delete-payout-account",
            data={"reason": "Merchant request"},
        )

        assert response.status_code in (200, 303)
        stripe_mock.delete_account.assert_not_awaited()

        await session.refresh(organization)
        await session.refresh(organization_second)
        assert organization.payout_account_id is None
        assert organization_second.payout_account_id == payout_account.id

        repository = PayoutAccountRepository.from_session(session)
        persisted = await repository.get_by_id(payout_account.id, include_deleted=True)
        assert persisted is not None
        assert persisted.deleted_at is None


@pytest.mark.anyio
class TestFlaggedProductNames:
    async def _create_signal(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        product_id: uuid.UUID,
        type: OrganizationRiskSignal.Type = (
            OrganizationRiskSignal.Type.FLAGGED_PRODUCT_NAME_RENAMED
        ),
    ) -> None:
        await save_fixture(
            OrganizationRiskSignal(
                organization=organization,
                source=OrganizationRiskSignal.Source.POLAR,
                type=type,
                risk_level=OrganizationRiskSignal.RiskLevel.UNKNOWN,
                payload={
                    "attempts": [
                        {
                            "name": "Coaching Package",
                            "category": "human services",
                            "phrase": None,
                            "flagged_at": "2026-11-02T14:51:02Z",
                        },
                        {
                            "name": "Casino Night",
                            "category": "gambling",
                            "phrase": "Casino",
                            "flagged_at": "2026-11-02T14:51:18Z",
                        },
                    ],
                    "product_id": str(product_id),
                    "product_name": "Night Games",
                },
            )
        )

    async def test_reviews_section_shows_the_timeline(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        product_id = uuid.uuid4()
        await self._create_signal(save_fixture, organization, product_id)

        response = await backoffice_client.get(
            f"/organizations/{organization.id}?section=reviews"
        )

        assert response.status_code == 200
        page = html.unescape(response.text)
        assert f"/products/{product_id}" in page
        timeline = [
            "2026-11-02 14:51:02 UTC",
            'Tried "Coaching Package"',
            "2026-11-02 14:51:18 UTC",
            'Tried "Casino Night"',
            'Created as "Night Games"',
        ]
        positions = [page.index(entry) for entry in timeline]
        assert positions == sorted(positions)

    @pytest.mark.parametrize(
        "type",
        [
            OrganizationRiskSignal.Type.FLAGGED_PRODUCT_NAME_RENAMED,
            OrganizationRiskSignal.Type.FLAGGED_PRODUCT_NAME_KEPT,
        ],
    )
    async def test_list_filter(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        type: OrganizationRiskSignal.Type,
    ) -> None:
        await self._create_signal(save_fixture, organization, uuid.uuid4(), type)

        response = await backoffice_client.get("/organizations/?flagged_names=true")

        assert response.status_code == 200
        assert organization.display_name in response.text
        assert organization_second.display_name not in response.text


@pytest.mark.anyio
class TestDetailReviews:
    async def test_paginates_the_review_history(
        self,
        mocker: MockerFixture,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        mocker.patch("polar.backoffice.organizations_v2.endpoints.REVIEWS_PAGE_SIZE", 2)
        repository = OrganizationReviewRepository.from_session(session)
        for day in (1, 2, 3):
            await repository.save_agent_review(
                organization_id=organization.id,
                report=make_agent_report(model_used=f"model-{day}"),
                reviewed_at=datetime(2024, 1, day, tzinfo=UTC),
            )

        url = f"/organizations/{organization.id}?section=reviews"
        first_page = await backoffice_client.get(url)
        second_page = await backoffice_client.get(f"{url}&page=2")

        assert first_page.status_code == 200
        assert "3 review(s)" in first_page.text
        assert "model-3" in first_page.text
        assert "model-2" in first_page.text
        assert "model-1" not in first_page.text
        assert "section=reviews&page=2" in html.unescape(first_page.text)
        assert second_page.status_code == 200
        assert "model-1" in second_page.text
        assert "model-2" not in second_page.text

        past_the_end = await backoffice_client.get(f"{url}&page=3")
        assert past_the_end.status_code == 200
        assert "No reviews to show" in past_the_end.text


@pytest.mark.anyio
class TestDetailMetadata:
    async def test_shows_the_customer_portal_link(
        self,
        backoffice_client: httpx2.AsyncClient,
        organization: Organization,
    ) -> None:
        response = await backoffice_client.get(f"/organizations/{organization.id}")

        assert response.status_code == 200
        assert f'href="{organization.hosted_portal_url}"' in response.text


@pytest.mark.anyio
class TestDetailRiskSignals:
    async def _create_signal(
        self, save_fixture: SaveFixture, organization: Organization
    ) -> OrganizationRiskSignal:
        signal = OrganizationRiskSignal(
            organization=organization,
            source=OrganizationRiskSignal.Source.STRIPE,
            type=OrganizationRiskSignal.Type.FRAUDULENT_WEBSITE,
            risk_level="elevated",
            description="Indicators: suspicious_content",
            payload={"risk_level": "elevated"},
        )
        await save_fixture(signal)
        return signal

    # Semantic marker class of the tab "needs attention" dot (tab_nav component).
    TAB_DOT = "tab-dot"

    async def test_reviews_section_shows_signals(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await self._create_signal(save_fixture, organization)

        response = await backoffice_client.get(
            f"/organizations/{organization.id}?section=reviews"
        )

        assert response.status_code == 200
        assert "Risk Signals" in response.text
        assert "Fraudulent Website" in response.text
        assert "elevated" in response.text
        assert "Indicators: suspicious_content" in response.text
        assert self.TAB_DOT in response.text

    async def test_overview_section_shows_signals(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await self._create_signal(save_fixture, organization)

        response = await backoffice_client.get(
            f"/organizations/{organization.id}?section=overview"
        )

        assert response.status_code == 200
        assert "Risk Signals" in response.text
        assert "Fraudulent Website" in response.text

    async def test_reviews_section_without_signals(
        self,
        backoffice_client: httpx2.AsyncClient,
        organization: Organization,
    ) -> None:
        response = await backoffice_client.get(
            f"/organizations/{organization.id}?section=reviews"
        )

        assert response.status_code == 200
        assert "Risk Signals" not in response.text
        assert self.TAB_DOT not in response.text


@pytest.mark.anyio
class TestEditFeatures:
    async def test_disabling_sso_lifts_enforcement(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {"sso_enabled": True}
        organization.sso_enforced = True
        await save_fixture(organization)

        # Unchecked boxes are absent from the form, so an empty body disables
        # every flag.
        response = await backoffice_client.post(
            f"/organizations/{organization.id}/edit-features", data={}
        )

        assert response.status_code == 303
        assert organization.feature_settings["sso_enabled"] is False
        assert organization.sso_enforced is False

    async def test_keeps_enforcement_while_sso_enabled(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {"sso_enabled": True}
        organization.sso_enforced = True
        await save_fixture(organization)

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/edit-features",
            data={"sso_enabled": "on"},
        )

        assert response.status_code == 303
        assert organization.feature_settings["sso_enabled"] is True
        assert organization.sso_enforced is True


@pytest.mark.anyio
class TestEditOrganization:
    async def test_syncs_customer_slug_when_slug_changes(
        self,
        mocker: MockerFixture,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.slug = "existing-org-slug"
        await save_fixture(organization)

        enqueue_update_customer_slug_mock = mocker.patch(
            "polar.organization.service.polar_self_service.enqueue_update_customer_slug"
        )

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/edit",
            data={
                "name": organization.name,
                "slug": "new-org-slug",
                "customer_invoice_prefix": organization.customer_invoice_prefix,
            },
        )

        assert response.status_code == 303
        assert organization.slug == "new-org-slug"
        enqueue_update_customer_slug_mock.assert_called_once_with(
            organization_id=organization.id, slug="new-org-slug"
        )

    async def test_does_not_sync_customer_slug_when_slug_unchanged(
        self,
        mocker: MockerFixture,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.slug = "existing-org-slug"
        await save_fixture(organization)

        enqueue_update_customer_slug_mock = mocker.patch(
            "polar.organization.service.polar_self_service.enqueue_update_customer_slug"
        )

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/edit",
            data={
                "name": "A New Organization Name",
                "slug": organization.slug,
                "customer_invoice_prefix": organization.customer_invoice_prefix,
            },
        )

        assert response.status_code == 303
        assert organization.name == "A New Organization Name"
        enqueue_update_customer_slug_mock.assert_not_called()

    async def test_keeps_a_slug_that_no_longer_validates(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.slug = "123"
        await save_fixture(organization)

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/edit",
            data={
                "name": "A New Organization Name",
                "slug": organization.slug,
                "customer_invoice_prefix": organization.customer_invoice_prefix,
            },
        )

        assert response.status_code == 303
        assert organization.name == "A New Organization Name"

    async def test_invoice_prefix_follows_the_slug(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.slug = "old-slug"
        organization.customer_invoice_prefix = "OLD-SLUG"
        await save_fixture(organization)

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/edit",
            data={
                "name": organization.name,
                "slug": "new-slug",
                "customer_invoice_prefix": "OLD-SLUG",
            },
        )

        assert response.status_code == 303
        assert organization.customer_invoice_prefix == "NEW-SLUG"

    async def test_rejects_a_slug_another_organization_has(
        self,
        backoffice_client: httpx2.AsyncClient,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        response = await backoffice_client.post(
            f"/organizations/{organization.id}/edit",
            data={
                "name": organization.name,
                "slug": organization_second.slug,
                "customer_invoice_prefix": organization.customer_invoice_prefix,
            },
        )

        assert response.status_code == 200
        assert "An organization with this slug already exists." in response.text
        assert organization.slug != organization_second.slug


@pytest.mark.anyio
class TestReleaseSlug:
    async def test_releases_a_reserved_slug(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.slug_history = [
            {"slug": "old-slug", "changed_at": utc_now().isoformat()}
        ]
        await save_fixture(organization)

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/release-slug",
            data={"slug": "old-slug"},
        )

        assert response.status_code == 303
        [entry] = organization.slug_history
        assert "released_at" in entry
        repository = OrganizationRepository.from_session(session)
        assert await repository.slug_exists("old-slug") is False

    async def test_releases_a_slug_a_deleted_organization_reserves(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.slug_history = [
            {"slug": "old-slug", "changed_at": utc_now().isoformat()}
        ]
        organization.deleted_at = utc_now()
        await save_fixture(organization)

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/release-slug",
            data={"slug": "old-slug"},
        )

        assert response.status_code == 303
        [entry] = organization.slug_history
        assert "released_at" in entry


@pytest.mark.anyio
class TestOverviewLazyCards:
    async def test_overview_defers_slow_cards(
        self,
        backoffice_client: httpx2.AsyncClient,
        organization: Organization,
    ) -> None:
        response = await backoffice_client.get(
            f"/organizations/{organization.id}?section=overview"
        )

        assert response.status_code == 200
        assert 'hx-trigger="load"' in response.text
        assert 'hx-target="this"' in response.text
        assert (
            f"/organizations/{organization.id}/overview/payment-metrics"
            in response.text
        )
        assert (
            f"/organizations/{organization.id}/overview/setup-checklist"
            in response.text
        )
        assert "Total Payments" not in response.text
        assert "Checkout Links" not in response.text

    async def test_payment_metrics_fragment(
        self,
        backoffice_client: httpx2.AsyncClient,
        organization: Organization,
    ) -> None:
        response = await backoffice_client.get(
            f"/organizations/{organization.id}/overview/payment-metrics"
        )

        assert response.status_code == 200
        assert "Payment Metrics" in response.text
        assert "Total Payments" in response.text
        assert "<html" not in response.text

    async def test_setup_checklist_fragment(
        self,
        backoffice_client: httpx2.AsyncClient,
        organization: Organization,
    ) -> None:
        response = await backoffice_client.get(
            f"/organizations/{organization.id}/overview/setup-checklist"
        )

        assert response.status_code == 200
        assert "Setup &amp; Checklist" in response.text
        assert "Checkout Links" in response.text
        assert "Payout Account" in response.text
        assert "<html" not in response.text

    async def test_setup_checklist_support_email_not_verified(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.email = "support@acme.com"
        await save_fixture(organization)

        response = await backoffice_client.get(
            f"/organizations/{organization.id}/overview/setup-checklist"
        )

        assert "Not verified" in response.text

    async def test_setup_checklist_support_email_verified(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.email = "support@acme.com"
        await save_fixture(organization)
        await save_fixture(
            OrganizationEmail(
                organization=organization,
                email="support@acme.com",
                verified_at=utc_now(),
            )
        )

        response = await backoffice_client.get(
            f"/organizations/{organization.id}/overview/setup-checklist"
        )

        assert "Verified" in response.text
        assert "Not verified" not in response.text

    async def test_setup_checklist_website_domain_not_verified(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.website = "https://www.acme.com"
        await save_fixture(organization)

        response = await backoffice_client.get(
            f"/organizations/{organization.id}/overview/setup-checklist"
        )

        assert "Not verified" in response.text

    async def test_setup_checklist_website_domain_verified(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.website = "https://www.acme.com"
        await save_fixture(organization)
        await save_fixture(
            OrganizationDomain(
                organization=organization, domain="acme.com", verified_at=utc_now()
            )
        )

        response = await backoffice_client.get(
            f"/organizations/{organization.id}/overview/setup-checklist"
        )

        assert "Verified" in response.text
        assert "Not verified" not in response.text

    async def test_setup_checklist_website_domain_other_verified(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.website = "https://www.acme.com"
        await save_fixture(organization)
        await save_fixture(
            OrganizationDomain(
                organization=organization, domain="other.com", verified_at=utc_now()
            )
        )

        response = await backoffice_client.get(
            f"/organizations/{organization.id}/overview/setup-checklist"
        )

        assert "Other domain verified" in response.text
        assert "other.com" in response.text

    async def test_setup_checklist_website_domain_pending(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.website = "https://www.acme.com"
        await save_fixture(organization)
        await save_fixture(
            OrganizationDomain(
                organization=organization,
                domain="acme.com",
                verification_record_value="TOKEN",
            )
        )

        response = await backoffice_client.get(
            f"/organizations/{organization.id}/overview/setup-checklist"
        )

        assert "Pending verification" in response.text

    async def test_setup_checklist_website_domain_lost(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.website = "https://www.acme.com"
        await save_fixture(organization)
        await save_fixture(
            OrganizationDomain(
                organization=organization,
                domain="acme.com",
                verification_record_value="TOKEN",
                verification_lost_at=datetime(2026, 10, 1, tzinfo=UTC),
            )
        )

        response = await backoffice_client.get(
            f"/organizations/{organization.id}/overview/setup-checklist"
        )

        assert "Lost on 2026-10-01" in response.text


@pytest.mark.anyio
class TestListPlatform:
    async def test_filter_and_clear(
        self,
        backoffice_client: httpx2.AsyncClient,
        platform: Platform,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        response = await backoffice_client.get(
            "/organizations/", params={"platform_id": str(platform.id)}
        )
        assert response.status_code == 200
        filters = response.text.split('id="advanced-filters"', 1)[1].split(
            "</form>", 1
        )[0]
        assert 'name="platform_id"' in filters
        assert f'value="{platform.id}" selected' in filters
        assert organization.display_name in response.text
        assert organization_second.display_name not in response.text

        cleared = await backoffice_client.get(
            "/organizations/",
            params={"platform_id": ""},
            headers={"HX-Target": "org-list"},
        )
        assert cleared.status_code == 200
        assert organization.display_name in cleared.text
        assert organization_second.display_name in cleared.text

    @pytest.mark.parametrize("sort", ["priority", "risk"])
    async def test_unscored_keeps_platform_filter(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        platform: Platform,
        organization: Organization,
        organization_second: Organization,
        user: User,
        sort: str,
    ) -> None:
        scored = await create_organization(
            save_fixture, await create_account(save_fixture, user), platform=platform
        )
        await create_organization_review(save_fixture, scored)
        session.expire(organization, ["payout_account"])

        response = await backoffice_client.get(
            "/organizations/",
            params={
                "platform_id": str(platform.id),
                "risk_level": "unscored",
                "sort": sort,
            },
            headers={"HX-Target": "org-list"},
        )

        assert response.status_code == 200
        assert organization.display_name in response.text
        assert organization_second.display_name not in response.text
        assert scored.display_name not in response.text


@pytest.mark.anyio
class TestListDaysInStatus:
    async def test_range_keeps_only_organizations_inside_it(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        organization.status_updated_at = datetime.now(UTC) - timedelta(days=2, hours=12)
        await save_fixture(organization)
        organization_second.status_updated_at = datetime.now(UTC) - timedelta(days=5)
        await save_fixture(organization_second)

        response = await backoffice_client.get(
            "/organizations/", params={"days_in_status": "2-3"}
        )

        assert response.status_code == 200
        assert organization.display_name in response.text
        assert organization_second.display_name not in response.text
        assert ">2–3 days<" in response.text


@pytest.mark.anyio
class TestListHeldPayouts:
    @pytest.mark.parametrize(
        "status", [OrganizationStatus.REVIEW, OrganizationStatus.SNOOZED]
    )
    async def test_list_filter(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        user: User,
        status: OrganizationStatus,
    ) -> None:
        for org, payout_status in (
            (organization, PayoutStatus.held),
            (organization_second, PayoutStatus.pending),
        ):
            org.status = status
            await save_fixture(org)
            await create_payout(
                save_fixture,
                account=org.account,
                payout_account=await create_payout_account(save_fixture, org, user),
                status=payout_status,
            )

        response = await backoffice_client.get(
            "/organizations/",
            params={"status": status.value, "held_payouts": "true"},
        )

        assert response.status_code == 200
        assert organization.display_name in response.text
        assert organization_second.display_name not in response.text


@pytest.mark.anyio
class TestSnoozeDialog:
    async def test_note_is_attributed_to_the_staff_member(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        backoffice_user: BackofficeUser,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        await save_fixture(organization)

        response = await backoffice_client.post(
            f"/organizations/{organization.id}/snooze-dialog",
            data={"snooze_type": "time_based", "days": "3"},
        )

        assert response.status_code == 303
        notes = await BackofficeNoteRepository.from_session(
            session
        ).list_by_organization(organization.id)
        assert [note.author_id for note in notes] == [backoffice_user.id]


@pytest.mark.anyio
class TestListSnoozedBy:
    async def _snooze(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        reviewer: BackofficeUser | None,
    ) -> None:
        organization.status = OrganizationStatus.SNOOZED
        await save_fixture(organization)
        if reviewer is not None:
            await OrganizationReviewRepository(session).record_human_decision(
                organization_id=organization.id,
                backoffice_reviewer=reviewer,
                decision=DecisionType.SNOOZE,
            )

    async def test_filters_and_labels_by_who_snoozed(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        backoffice_user: BackofficeUser,
        organization: Organization,
        organization_second: Organization,
        user: User,
    ) -> None:
        colleague = BackofficeUser(email="colleague@example.com")
        await save_fixture(colleague)
        unattributed = await create_organization(
            save_fixture, await create_account(save_fixture, user)
        )
        await self._snooze(session, save_fixture, organization, backoffice_user)
        await self._snooze(session, save_fixture, organization_second, colleague)
        await self._snooze(session, save_fixture, unattributed, None)

        everyone = await backoffice_client.get(
            "/organizations/", params={"status": "snoozed"}
        )
        mine = await backoffice_client.get(
            "/organizations/", params={"status": "snoozed", "snoozed_by": "me"}
        )
        theirs = await backoffice_client.get(
            "/organizations/",
            params={"status": "snoozed", "snoozed_by": str(colleague.id)},
        )

        assert all(
            org.display_name in everyone.text
            for org in (organization, organization_second, unattributed)
        )
        assert ">Snoozed By<" in everyone.text
        assert ">colleague<" in everyone.text
        assert f'value="{colleague.id}"' in everyone.text
        assert "Snoozed by: Me" in everyone.text

        assert organization.display_name in mine.text
        assert organization_second.display_name not in mine.text
        assert unattributed.display_name not in mine.text

        assert organization_second.display_name in theirs.text
        assert organization.display_name not in theirs.text

    async def test_snoozed_tab_count_follows_the_filter(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        backoffice_user: BackofficeUser,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        colleague = BackofficeUser(email="colleague@example.com")
        await save_fixture(colleague)
        await self._snooze(session, save_fixture, organization, backoffice_user)
        await self._snooze(session, save_fixture, organization_second, colleague)

        everyone = await backoffice_client.get(
            "/organizations/status-counts", params={"status": "snoozed"}
        )
        mine = await backoffice_client.get(
            "/organizations/status-counts",
            params={"status": "snoozed", "snoozed_by": "me"},
        )

        assert 'Snoozed<span class="badge badge-warning ml-2">2<' in everyone.text
        assert 'Snoozed<span class="badge badge-warning ml-2">1<' in mine.text

        filtered_table = await backoffice_client.get(
            "/organizations/",
            params={"status": "snoozed", "snoozed_by": "me"},
            headers={"HX-Request": "true", "HX-Target": "org-list"},
        )
        assert 'id="org-status-tabs"' in filtered_table.text
        assert 'hx-swap-oob="true"' in filtered_table.text
        assert "snoozed_by=me" in filtered_table.text

    async def test_options_follow_the_deleted_filter(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        colleague = BackofficeUser(email="colleague@example.com")
        await save_fixture(colleague)
        organization.deleted_at = utc_now()
        await self._snooze(session, save_fixture, organization, colleague)

        default = await backoffice_client.get(
            "/organizations/", params={"status": "snoozed"}
        )
        with_deleted = await backoffice_client.get(
            "/organizations/", params={"status": "snoozed", "deleted": "include"}
        )

        assert f'value="{colleague.id}"' not in default.text
        assert f'value="{colleague.id}"' in with_deleted.text

    async def test_ignored_outside_the_snoozed_tab(
        self,
        backoffice_client: httpx2.AsyncClient,
        organization: Organization,
    ) -> None:
        response = await backoffice_client.get(
            "/organizations/", params={"snoozed_by": "me"}
        )

        assert response.status_code == 200
        assert organization.display_name in response.text
        assert ">Snoozed By<" not in response.text


@pytest.mark.anyio
class TestListSearch:
    async def test_matches_slug_case_insensitively(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.slug = "acme-industries"
        await save_fixture(organization)

        response = await backoffice_client.get(
            "/organizations/", params={"q": "ME-INDUST"}
        )

        assert response.status_code == 200
        assert organization.display_name in response.text

    async def test_search_shorter_than_minimum_matches_nothing(
        self,
        backoffice_client: httpx2.AsyncClient,
        organization: Organization,
    ) -> None:
        response = await backoffice_client.get(
            "/organizations/", params={"q": organization.display_name[:2]}
        )

        assert response.status_code == 200
        assert "Enter at least 3 characters to search." in response.text
        assert organization.display_name not in response.text

    async def test_ranks_exact_then_prefix_then_substring(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        user: User,
    ) -> None:
        # Ordered so the default sort (status, then oldest in status) would
        # return them relevance-last without the ranking.
        organizations = [
            ("Substring Org", "the-acme-group", datetime(2025, 1, 1, tzinfo=UTC)),
            ("Prefix Org", "acme-industries", datetime(2025, 1, 2, tzinfo=UTC)),
            ("Exact Org", "acme", datetime(2025, 1, 3, tzinfo=UTC)),
        ]
        for name, slug, status_updated_at in organizations:
            account = await create_account(save_fixture, user)
            organization = await create_organization(save_fixture, account)
            organization.name = name
            organization.slug = slug
            organization.status_updated_at = status_updated_at
            await save_fixture(organization)

        response = await backoffice_client.get("/organizations/", params={"q": "acme"})

        assert response.status_code == 200
        positions = [
            response.text.index(name)
            for name in ("Exact Org", "Prefix Org", "Substring Org")
        ]
        assert positions == sorted(positions)


@pytest.mark.anyio
class TestStatusCounts:
    async def test_whitespace_only_search_excludes_deleted(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.set_deleted_at()
        await save_fixture(organization)

        response = await backoffice_client.get(
            "/organizations/status-counts", params={"q": "  "}
        )

        assert response.status_code == 200
        # Active tab badge: the list treats a blank search as no search and
        # hides deleted organizations, so the counts must agree.
        assert 'badge badge-success ml-2">0<' in response.text


@pytest.mark.anyio
class TestEditCatalogLimits:
    async def test_update(
        self,
        backoffice_client: httpx2.AsyncClient,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        url = f"/organizations/{organization.id}/edit-catalog-limits"
        response = await backoffice_client.get(url)
        assert response.status_code == 200
        assert 'name="products_limit"' in response.text
        assert 'name="benefits_limit"' in response.text

        response = await backoffice_client.post(
            url, data={"products_limit": "25", "benefits_limit": "0"}
        )
        assert response.status_code == 303
        await session.refresh(organization)
        assert organization.products_limit == 25
        assert organization.benefits_limit == 0

        response = await backoffice_client.post(
            url, data={"products_limit": "-1", "benefits_limit": "2147483648"}
        )
        assert response.status_code == 200
        await session.refresh(organization)
        assert organization.products_limit == 25
        assert organization.benefits_limit == 0
