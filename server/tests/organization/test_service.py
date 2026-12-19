from datetime import UTC, datetime, timedelta
from typing import cast
from unittest.mock import AsyncMock

import pytest
from pydantic import HttpUrl, ValidationError
from pytest_mock import MockerFixture
from sqlalchemy import update

from polar.auth.models import AuthSubject
from polar.backoffice.notes.repository import BackofficeNoteRepository
from polar.config import settings
from polar.declarative_config.guard import DeclarativeConfigManaged
from polar.dispute.dispute_case import dispute_case as dispute_case_service
from polar.enums import (
    InvoiceNumbering,
    PayoutAccountType,
    SubscriptionProrationBehavior,
    SubscriptionRecurringInterval,
    TaxBehaviorOption,
)
from polar.exceptions import PolarError, PolarRequestValidationError
from polar.integrations.stripe.account_risk import (
    MerchantRiskSignal,
    UnknownAccountRiskEvaluation,
    WebsiteRiskSignal,
)
from polar.kit.http import UrlReachability
from polar.kit.utils import utc_now
from polar.member.service import member_service
from polar.models import (
    Agent,
    Customer,
    Organization,
    OrganizationDomain,
    OrganizationRiskSignal,
    PayoutAccount,
    Platform,
    Product,
    User,
    UserOrganization,
)
from polar.models.account import Account
from polar.models.backoffice_user import BackofficeUser
from polar.models.benefit import BenefitType
from polar.models.discount import Discount, DiscountDuration, DiscountType
from polar.models.member import MemberRole
from polar.models.order import OrderStatus
from polar.models.organization import (
    STATUS_CAPABILITIES,
    InvalidStatusTransitionError,
    OrganizationStatus,
    OrganizationSubscriptionSettings,
    SnoozeType,
    transition_capabilities,
)
from polar.models.organization import (
    OrganizationDetails as OrganizationDetailsDict,
)
from polar.models.organization_access_token import OrganizationAccessToken
from polar.models.organization_review import OrganizationReview
from polar.models.subscription import SubscriptionStatus
from polar.models.user import IdentityVerificationStatus
from polar.models.user_organization import OrganizationRole
from polar.oauth2.service.oauth2_token import oauth2_token as oauth2_token_service
from polar.organization import legacy_schemas
from polar.organization.repository import OrganizationRepository
from polar.organization.schemas import (
    LegacyOrganizationStatus,
    OrganizationCreate,
    OrganizationDetails,
    OrganizationReviewCheck,
    OrganizationReviewCheckKey,
    OrganizationReviewCheckReason,
    OrganizationReviewCheckStatus,
    OrganizationReviewState,
    OrganizationReviewSubCheck,
    OrganizationReviewSubCheckKey,
    OrganizationUpdate,
)
from polar.organization.service import (
    BackofficeActivationResult,
    CannotCreateOrganizationError,
    OrganizationError,
    PayoutAccountAlreadyLinked,
)
from polar.organization.service import organization as organization_service
from polar.organization_email.service import (
    organization_email as organization_email_service,
)
from polar.organization_review.appeal_case import appeal_case as appeal_case_service
from polar.organization_review.repository import (
    OrganizationReviewRepository,
    OrganizationRiskSignalRepository,
)
from polar.organization_review.schemas import ActorType, ReviewContext, ReviewVerdict
from polar.postgres import AsyncSession
from polar.support_case.repository import SupportCaseMessageRepository
from polar.user_organization.service import (
    user_organization as user_organization_service,
)
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_account,
    create_active_subscription,
    create_benefit,
    create_checkout_link,
    create_customer,
    create_discount,
    create_dispute,
    create_member,
    create_order,
    create_organization,
    create_payment,
    create_payout_account,
    create_product,
    create_subscription,
    create_verified_organization_email,
    create_webhook_endpoint,
    set_product_benefits,
)


async def _notes(session: AsyncSession, organization: Organization) -> str:
    await session.flush()
    notes = await BackofficeNoteRepository.from_session(session).list_by_organization(
        organization.id
    )
    return "\n".join(note.body for note in notes)


@pytest.mark.anyio
class TestCreate:
    @pytest.mark.auth
    @pytest.mark.parametrize(
        "slug",
        [
            "",
            "a",
            "ab",
            "Polar Software Inc 🌀",
            "slug/with/slashes",
            *settings.ORGANIZATION_SLUG_RESERVED_KEYWORDS,
        ],
    )
    async def test_slug_validation(
        self, slug: str, auth_subject: AuthSubject[User], session: AsyncSession
    ) -> None:
        with pytest.raises(ValidationError):
            await organization_service.create(
                session,
                OrganizationCreate(name="My New Organization", slug=slug),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_organization_scoped_session_forbidden(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        auth_subject.organization_ids = frozenset({organization.id})
        with pytest.raises(CannotCreateOrganizationError):
            await organization_service.create(
                session,
                OrganizationCreate(
                    name="My New Organization", slug="scoped-session-org"
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_existing_slug(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        assert organization.name is not None
        assert organization.slug is not None
        with pytest.raises(PolarRequestValidationError):
            await organization_service.create(
                session,
                OrganizationCreate(name=organization.name, slug=organization.slug),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_concurrent_slug_creation(
        self,
        mocker: MockerFixture,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """
        Concurrent slug creation (TOCTOU race) is handled as a validation error.

        Simulates the race where slug_exists() returns False for both requests
        but the DB unique constraint catches the duplicate on INSERT.
        """
        # Bypass the pre-check to simulate both requests passing the pre-check
        mocker.patch.object(
            OrganizationRepository, "slug_exists", new=AsyncMock(return_value=False)
        )

        assert organization.name is not None
        assert organization.slug is not None
        with pytest.raises(PolarRequestValidationError) as exc_info:
            await organization_service.create(
                session,
                OrganizationCreate(name=organization.name, slug=organization.slug),
                auth_subject,
            )

    @pytest.mark.auth
    @pytest.mark.parametrize("slug", ["polar-software-inc", "slug-with-dashes"])
    async def test_valid(
        self,
        slug: str,
        mocker: MockerFixture,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        organization = await organization_service.create(
            session,
            OrganizationCreate(name="My New Organization", slug=slug),
            auth_subject,
        )

        assert organization.name == "My New Organization"
        assert organization.slug == slug
        assert organization.feature_settings == {
            "meter_cycling_enabled": True,
            "reducer_billing_enabled": True,
        }

        user_organization = await user_organization_service.get_by_user_and_org(
            session, auth_subject.subject.id, organization.id
        )
        assert user_organization is not None
        assert user_organization.role == OrganizationRole.owner

        enqueue_job_mock.assert_called_once_with(
            "organization.created", organization_id=organization.id
        )

    @pytest.mark.auth
    async def test_subscription_settings_without_trial_ended_reactivation_period(
        self, auth_subject: AuthSubject[User], session: AsyncSession
    ) -> None:
        organization = await organization_service.create(
            session,
            OrganizationCreate(
                name="My New Organization",
                slug="my-new-organization",
                subscription_settings=OrganizationSubscriptionSettings(
                    allow_multiple_subscriptions=True,
                    proration_behavior=SubscriptionProrationBehavior.invoice,
                    benefit_revocation_grace_period=0,
                    prevent_trial_abuse=False,
                    allow_customer_updates=True,
                ),
            ),
            auth_subject,
        )

        assert organization.allow_multiple_subscriptions is True
        assert (
            organization.subscription_settings["trial_ended_reactivation_period"] == 14
        )

    @pytest.mark.auth
    async def test_enqueues_polar_self_customer_with_owner(
        self,
        mocker: MockerFixture,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
    ) -> None:
        create_customer_mock = mocker.patch(
            "polar.organization.service.polar_self_service.enqueue_create_customer"
        )
        add_member_mock = mocker.patch(
            "polar.organization.service.polar_self_service.enqueue_add_member"
        )

        organization = await organization_service.create(
            session,
            OrganizationCreate(name="My New Organization", slug="signup-race-test"),
            auth_subject,
        )

        owner = auth_subject.subject
        create_customer_mock.assert_called_once_with(
            organization_id=organization.id,
            name=organization.name,
            slug=organization.slug,
            owner_external_id=str(owner.id),
            owner_email=owner.email,
            owner_name=owner.full_name or owner.email.split("@", 1)[0],
        )
        add_member_mock.assert_not_called()

    @pytest.mark.auth
    async def test_valid_with_feature_settings(
        self, auth_subject: AuthSubject[User], session: AsyncSession
    ) -> None:
        organization = await organization_service.create(
            session,
            OrganizationCreate.model_validate(
                {
                    "name": "My New Organization",
                    "slug": "my-new-organization",
                    "feature_settings": {
                        "checkout_localization_enabled": True,
                        "off_session_charges_enabled": True,
                    },
                }
            ),
            auth_subject,
        )

        assert organization.name == "My New Organization"

        assert organization.feature_settings == {
            "checkout_localization_enabled": True,
            "meter_cycling_enabled": True,
            "reducer_billing_enabled": True,
        }

    @pytest.mark.auth
    async def test_valid_with_none_subscription_settings(
        self, auth_subject: AuthSubject[User], session: AsyncSession
    ) -> None:
        organization = await organization_service.create(
            session,
            OrganizationCreate(
                name="My New Organization",
                slug="my-new-organization",
                subscription_settings=None,
            ),
            auth_subject,
        )

        assert organization.subscription_settings is not None

    @pytest.mark.auth
    async def test_sandbox_creates_active_organization(
        self,
        mocker: MockerFixture,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
    ) -> None:
        mocker.patch(
            "polar.organization.service.settings.is_sandbox", return_value=True
        )

        organization = await organization_service.create(
            session,
            OrganizationCreate(name="Sandbox Org", slug="sandbox-org"),
            auth_subject,
        )

        assert organization.status == OrganizationStatus.ACTIVE
        assert (
            organization.capabilities == STATUS_CAPABILITIES[OrganizationStatus.ACTIVE]
        )
        assert organization.status_updated_at is not None

    @pytest.mark.auth
    async def test_non_sandbox_creates_organization_with_default_status(
        self,
        mocker: MockerFixture,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
    ) -> None:
        mocker.patch(
            "polar.organization.service.settings.is_sandbox", return_value=False
        )

        organization = await organization_service.create(
            session,
            OrganizationCreate(name="Prod Org", slug="prod-org"),
            auth_subject,
        )

        assert organization.status == OrganizationStatus.CREATED
        assert (
            organization.capabilities == STATUS_CAPABILITIES[OrganizationStatus.CREATED]
        )

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_organization_skips_the_human_owner_steps_until_the_claim(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[Agent],
        session: AsyncSession,
    ) -> None:
        agent = auth_subject.subject
        agent.organization = None
        await save_fixture(agent)
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")
        create_customer_mock = mocker.patch(
            "polar.organization.service.polar_self_service.enqueue_create_customer"
        )
        posthog_mock = mocker.patch("polar.organization.service.posthog")

        organization = await organization_service.create(
            session,
            OrganizationCreate(name="Agent Organization", slug="agent-organization"),
            auth_subject,
        )

        assert agent.organization_id == organization.id
        posthog_mock.agent_event.assert_called_once_with(
            agent,
            "organization",
            "create",
            {
                "organization_id": str(organization.id),
                "organization_slug": "agent-organization",
            },
        )
        posthog_mock.user_event.assert_not_called()
        assert organization.account is not None
        await session.refresh(organization)
        assert not organization.is_config_as_code_enabled
        assert (
            await user_organization_service.get_member_count(session, organization.id)
            == 0
        )
        create_customer_mock.assert_not_called()
        enqueue_job_mock.assert_called_once_with(
            "organization.created", organization_id=organization.id
        )

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_create_fails_when_a_concurrent_create_linked_an_organization_first(
        self,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[Agent],
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """
        A concurrent create links its organization after this request loaded
        the agent, so the early check passes but the conditional update doesn't.
        """
        agent = auth_subject.subject
        agent.organization = None
        await save_fixture(agent)
        await session.execute(
            update(Agent)
            .where(Agent.id == agent.id)
            .values(organization_id=organization.id)
            .execution_options(synchronize_session=False)
        )

        with pytest.raises(CannotCreateOrganizationError):
            await organization_service.create(
                session,
                OrganizationCreate(
                    name="Agent Organization", slug="agent-organization"
                ),
                auth_subject,
            )


@pytest.mark.anyio
class TestUpdateReviewSubmission:
    @pytest.mark.auth
    async def test_update_details_does_not_submit_for_review(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        organization.status = OrganizationStatus.CREATED
        session.add(organization)
        await session.flush()

        result = await organization_service.update(
            session,
            organization,
            OrganizationUpdate(
                details=OrganizationDetails(
                    product_description="Subscription SaaS for software teams.",
                    selling_categories=["Software / SaaS"],
                    pricing_models=["Subscription"],
                    switching=False,
                )
            ),
        )

        assert result.details is not None
        assert (
            result.details["product_description"]
            == "Subscription SaaS for software teams."
        )
        assert result.details["selling_categories"] == ["Software / SaaS"]
        assert result.details["pricing_models"] == ["Subscription"]
        assert result.details["switching"] is False
        assert result.details_submitted_at is None
        enqueue_job_mock.assert_not_called()

    @pytest.mark.auth
    async def test_update_with_submit_for_review(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")
        organization.status = OrganizationStatus.CREATED
        session.add(organization)
        await session.flush()
        await create_verified_organization_email(
            save_fixture, organization, "support@example.com"
        )
        await organization_service.update(
            session,
            organization,
            OrganizationUpdate(
                website=cast(HttpUrl, "https://example.com"),
                email="support@example.com",
                details=OrganizationDetails(
                    product_description="Subscription SaaS for software teams and agencies.",
                    selling_categories=["Software / SaaS"],
                    pricing_models=["Subscription"],
                    switching=False,
                ),
            ),
        )
        result = await organization_service.submit_for_review(session, organization)

        assert result.details_submitted_at is not None
        enqueue_job_mock.assert_any_call(
            "organization_review.run_agent",
            organization_id=organization.id,
            context=ReviewContext.SUBMISSION,
        )

    @pytest.mark.auth
    async def test_submit_clears_resubmission_requirement(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        mocker.patch("polar.organization.service.enqueue_job")
        organization.status = OrganizationStatus.CREATED
        organization.website = "https://example.com"
        await create_verified_organization_email(
            save_fixture, organization, "support@example.com"
        )
        organization.details = {
            "product_description": "Subscription SaaS for software teams and agencies.",
            "selling_categories": ["Software / SaaS"],
            "pricing_models": ["Subscription"],
            "switching": False,
        }
        organization.onboarding_resubmission_requested_at = datetime.now(UTC)

        await organization_service.submit_for_review(session, organization)

        assert organization.onboarding_resubmission_requested_at is None

    @pytest.mark.auth
    async def test_update_with_submit_for_review_requires_relevant_fields(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.CREATED
        session.add(organization)
        await session.flush()
        await organization_service.update(
            session,
            organization,
            OrganizationUpdate(
                details=OrganizationDetails(
                    product_description="Too short",
                    selling_categories=["Software / SaaS"],
                    pricing_models=["Subscription"],
                    switching=False,
                ),
            ),
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await organization_service.submit_for_review(session, organization)

        error_locations = {tuple(error["loc"]) for error in exc_info.value.errors()}
        assert ("body", "website") in error_locations
        assert ("body", "email") in error_locations
        assert ("body", "details", "product_description") in error_locations

    @pytest.mark.auth
    async def test_update_with_submit_for_review_requires_details(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.CREATED
        session.add(organization)
        await session.flush()
        await organization_service.update(
            session,
            organization,
            OrganizationUpdate(
                website=cast(HttpUrl, "https://example.com"),
                email="support@example.com",
            ),
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await organization_service.submit_for_review(session, organization)

        error_locations = {tuple(error["loc"]) for error in exc_info.value.errors()}
        assert ("body", "details", "product_description") in error_locations

    @pytest.mark.auth
    async def test_update_details_allowed_after_initial_status(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        original_details: OrganizationDetailsDict = {
            "product_description": "Original description for the organization.",
            "selling_categories": ["Software / SaaS"],
            "pricing_models": ["Subscription"],
            "switching": False,
        }
        organization.details = original_details
        organization.status = OrganizationStatus.ACTIVE
        session.add(organization)
        await session.flush()

        result = await organization_service.update(
            session,
            organization,
            OrganizationUpdate(
                details=OrganizationDetails(
                    product_description="Updated description after approval.",
                    selling_categories=["Other"],
                    pricing_models=["One-time"],
                    switching=True,
                )
            ),
        )

        assert result.details is not None
        assert result.details["product_description"] == (
            "Updated description after approval."
        )
        assert result.details["selling_categories"] == ["Other"]
        assert result.details["pricing_models"] == ["One-time"]
        assert result.details["switching"] is True


@pytest.mark.anyio
async def test_get_next_invoice_number_organization(
    session: AsyncSession,
    organization: Organization,
    customer: Customer,
) -> None:
    organization.order_settings = {
        **organization.order_settings,
        "invoice_numbering": InvoiceNumbering.organization,
    }
    assert organization.customer_invoice_next_number == 1

    next_invoice_number = await organization_service.get_next_invoice_number(
        session, organization, customer
    )

    assert next_invoice_number == f"{organization.customer_invoice_prefix}-0001"
    assert organization.customer_invoice_next_number == 2

    await session.refresh(customer)
    assert customer.invoice_next_number == 1


@pytest.mark.anyio
async def test_get_next_invoice_number_customer(
    session: AsyncSession,
    save_fixture: SaveFixture,
    organization: Organization,
    customer: Customer,
) -> None:
    organization.order_settings = {
        **organization.order_settings,
        "invoice_numbering": InvoiceNumbering.customer,
    }
    await save_fixture(organization)

    initial_org_counter = organization.customer_invoice_next_number
    assert customer.invoice_next_number == 1

    next_invoice_number = await organization_service.get_next_invoice_number(
        session, organization, customer
    )

    assert (
        next_invoice_number
        == f"{organization.customer_invoice_prefix}-{customer.short_id_str}-0001"
    )
    await session.flush()
    await session.refresh(customer)
    assert customer.invoice_next_number == 2

    await session.refresh(organization)
    assert organization.customer_invoice_next_number == initial_org_counter

    await session.refresh(customer)

    next_invoice_number = await organization_service.get_next_invoice_number(
        session, organization, customer
    )

    assert (
        next_invoice_number
        == f"{organization.customer_invoice_prefix}-{customer.short_id_str}-0002"
    )
    await session.flush()
    await session.refresh(customer)
    assert customer.invoice_next_number == 3


@pytest.mark.anyio
async def test_get_next_invoice_number_multiple_customers(
    session: AsyncSession,
    save_fixture: SaveFixture,
    organization: Organization,
    customer: Customer,
) -> None:
    organization.order_settings = {
        **organization.order_settings,
        "invoice_numbering": InvoiceNumbering.customer,
    }
    await save_fixture(organization)

    customer2 = Customer(
        email="customer2@example.com",
        organization=organization,
        short_id=1,
    )
    session.add(customer2)

    invoice1 = await organization_service.get_next_invoice_number(
        session, organization, customer
    )
    assert (
        invoice1
        == f"{organization.customer_invoice_prefix}-{customer.short_id_str}-0001"
    )
    await session.flush()
    assert (
        invoice1
        == f"{organization.customer_invoice_prefix}-{customer.short_id_str}-0001"
    )

    invoice2 = await organization_service.get_next_invoice_number(
        session, organization, customer2
    )
    assert (
        invoice2
        == f"{organization.customer_invoice_prefix}-{customer2.short_id_str}-0001"
    )
    await session.flush()
    assert (
        invoice2
        == f"{organization.customer_invoice_prefix}-{customer2.short_id_str}-0001"
    )

    invoice3 = await organization_service.get_next_invoice_number(
        session, organization, customer
    )
    assert (
        invoice3
        == f"{organization.customer_invoice_prefix}-{customer.short_id_str}-0002"
    )
    await session.flush()
    assert (
        invoice3
        == f"{organization.customer_invoice_prefix}-{customer.short_id_str}-0002"
    )

    await session.refresh(customer)
    await session.refresh(customer2)
    assert customer.invoice_next_number == 3
    assert customer2.invoice_next_number == 2


@pytest.mark.anyio
class TestUpdateEmbedHosts:
    @pytest.mark.auth
    async def test_registers_new_hosts_under_verified_domain(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.embed_hosts = ["acme.com"]
        await save_fixture(organization)
        await save_fixture(
            OrganizationDomain(
                organization=organization, domain="acme.com", verified_at=utc_now()
            )
        )
        enqueue_job_mock = mocker.patch("polar.organization_domain.service.enqueue_job")

        await organization_service.update(
            session,
            organization,
            legacy_schemas.OrganizationUpdate(
                embed_hosts=["acme.com", "shop.acme.com", "*.acme.com", "other.com"]
            ),
        )

        enqueue_job_mock.assert_called_once_with(
            "organization_domain.register_payment_method_domains",
            domains=["shop.acme.com"],
        )

    @pytest.mark.auth
    async def test_pending_domain_not_registered(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await save_fixture(
            OrganizationDomain(
                organization=organization,
                domain="acme.com",
                verification_record_value="TOKEN",
            )
        )
        enqueue_job_mock = mocker.patch("polar.organization_domain.service.enqueue_job")

        await organization_service.update(
            session,
            organization,
            legacy_schemas.OrganizationUpdate(embed_hosts=["shop.acme.com"]),
        )

        enqueue_job_mock.assert_not_called()

    @pytest.mark.auth
    async def test_unregisters_removed_hosts(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.embed_hosts = ["acme.com", "shop.acme.com"]
        await save_fixture(organization)
        await save_fixture(
            OrganizationDomain(
                organization=organization, domain="acme.com", verified_at=utc_now()
            )
        )
        enqueue_job_mock = mocker.patch("polar.organization_domain.service.enqueue_job")

        await organization_service.update(
            session,
            organization,
            legacy_schemas.OrganizationUpdate(embed_hosts=["acme.com"]),
        )

        enqueue_job_mock.assert_called_once_with(
            "organization_domain.unregister_payment_method_domains",
            domains=["shop.acme.com"],
        )


@pytest.mark.anyio
class TestUpdateWebsite:
    @pytest.mark.auth
    async def test_change_enqueues_payout_account_website_sync(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.update(
            session,
            organization,
            OrganizationUpdate(website=cast(HttpUrl, "https://example.com")),
        )

        enqueue_job_mock.assert_any_call(
            "organization.sync_payout_account_website",
            organization_id=organization.id,
        )

    @pytest.mark.auth
    async def test_unchanged_website_does_not_enqueue_sync(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.website = "https://example.com/"
        await save_fixture(organization)
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.update(
            session,
            organization,
            OrganizationUpdate(website=cast(HttpUrl, "https://example.com")),
        )

        sync_calls = [
            call
            for call in enqueue_job_mock.call_args_list
            if call.args and call.args[0] == "organization.sync_payout_account_website"
        ]
        assert sync_calls == []


@pytest.mark.anyio
class TestUpdateConfigAsCode:
    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_managed_setting_changed(
        self, session: AsyncSession, organization: Organization
    ) -> None:
        tax_behavior = (
            TaxBehaviorOption.inclusive
            if organization.default_tax_behavior != TaxBehaviorOption.inclusive
            else TaxBehaviorOption.exclusive
        )
        with pytest.raises(DeclarativeConfigManaged):
            await organization_service.update(
                session,
                organization,
                OrganizationUpdate(default_tax_behavior=tax_behavior),
            )

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_managed_settings_unchanged(
        self, session: AsyncSession, organization: Organization
    ) -> None:
        result = await organization_service.update(
            session,
            organization,
            OrganizationUpdate(
                name="Renamed",
                subscription_settings=organization.subscription_settings,
                default_tax_behavior=organization.default_tax_behavior,
            ),
        )

        assert result.name == "Renamed"


@pytest.mark.anyio
class TestUpdateEmail:
    @pytest.mark.auth
    async def test_change_records_unverified_email(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.update(
            session, organization, OrganizationUpdate(email="support@acme.com")
        )

        current = await organization_email_service.get_current(session, organization)
        assert current is not None
        assert current.email == "support@acme.com"
        assert current.verified_at is None

    @pytest.mark.auth
    async def test_unchanged_email_records_nothing(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.email = "support@acme.com"
        await save_fixture(organization)
        mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.update(
            session, organization, OrganizationUpdate(email="support@acme.com")
        )

        assert (
            await organization_email_service.get_current(session, organization) is None
        )


@pytest.mark.anyio
class TestUpdateSlug:
    async def test_without_orders_releases_the_old_slug(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
    ) -> None:
        organization.slug = "old-slug"
        await save_fixture(organization)

        await organization_service.update_slug(
            session, organization, "new-slug", user=user
        )

        assert organization.slug == "new-slug"
        assert organization.customer_invoice_prefix == "NEW-SLUG"
        [entry] = organization.slug_history
        assert entry["slug"] == "old-slug"
        assert entry["user_id"] == str(user.id)
        assert "released_at" in entry
        repository = OrganizationRepository.from_session(session)
        assert await repository.slug_exists("old-slug") is False

    async def test_with_a_zero_amount_order_reserves_the_old_slug(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        user: User,
    ) -> None:
        organization.slug = "old-slug"
        await save_fixture(organization)
        await create_order(save_fixture, customer=customer, subtotal_amount=0)

        await organization_service.update_slug(
            session, organization, "new-slug", user=user
        )

        assert organization.slug == "new-slug"
        assert organization.customer_invoice_prefix == "NEW-SLUG"
        [entry] = organization.slug_history
        assert "released_at" not in entry
        repository = OrganizationRepository.from_session(session)
        assert await repository.slug_exists("old-slug") is True

    async def test_with_orders_allows_one_change(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        user: User,
    ) -> None:
        await create_order(save_fixture, customer=customer)
        await organization_service.update_slug(
            session, organization, "new-slug", user=user
        )

        with pytest.raises(PolarError) as e:
            await organization_service.update_slug(
                session, organization, "newer-slug", user=user
            )

        assert e.value.status_code == 403
        assert organization.slug == "new-slug"

    async def test_backoffice_changes_again(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        user: User,
        backoffice_user: BackofficeUser,
    ) -> None:
        await create_order(save_fixture, customer=customer)
        await organization_service.update_slug(
            session, organization, "new-slug", user=user
        )

        await organization_service.update_slug(
            session, organization, "newer-slug", user=backoffice_user
        )

        assert organization.slug == "newer-slug"
        assert organization.slug_history[-1]["backoffice_user_id"] == str(
            backoffice_user.id
        )

    async def test_rejects_a_slug_another_organization_reserves(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        organization_second: Organization,
        user: User,
    ) -> None:
        organization_second.slug_history = [
            {"slug": "reserved-slug", "changed_at": utc_now().isoformat()}
        ]
        await save_fixture(organization_second)

        with pytest.raises(PolarRequestValidationError):
            await organization_service.update_slug(
                session, organization, "reserved-slug", user=user
            )

    async def test_backoffice_takes_back_a_slug_the_organization_reserves(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        user: User,
        backoffice_user: BackofficeUser,
    ) -> None:
        organization.slug = "old-slug"
        await save_fixture(organization)
        await create_order(save_fixture, customer=customer)
        await organization_service.update_slug(
            session, organization, "new-slug", user=user
        )

        await organization_service.update_slug(
            session, organization, "old-slug", user=backoffice_user
        )

        assert organization.slug == "old-slug"

    async def test_ignores_a_reservation_on_another_platform(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        organization_second: Organization,
        user: User,
    ) -> None:
        organization_second.slug_history = [
            {"slug": "reserved-slug", "changed_at": utc_now().isoformat()}
        ]
        await save_fixture(organization_second)
        organization.platform = Platform(name="Partner")
        await save_fixture(organization)

        await organization_service.update_slug(
            session, organization, "reserved-slug", user=user
        )

        assert organization.slug == "reserved-slug"


@pytest.mark.anyio
class TestSubmitForReviewEmail:
    @pytest.mark.auth
    async def test_unverified_email(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        mocker.patch("polar.organization.service.enqueue_job")
        organization.status = OrganizationStatus.CREATED
        organization.website = "https://example.com"
        organization.email = "other@example.com"
        organization.details = {
            "product_description": "Subscription SaaS for software teams and agencies.",
            "selling_categories": ["Software / SaaS"],
            "pricing_models": ["Subscription"],
            "switching": False,
        }

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await organization_service.submit_for_review(session, organization)

        assert [e["loc"] for e in exc_info.value.errors()] == [("body", "email")]

        assert organization.details_submitted_at is None


@pytest.mark.anyio
class TestCheckReviewThreshold:
    async def test_already_under_review_still_updates_total_balance(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given organization already under review
        organization.status = OrganizationStatus.REVIEW
        organization.next_review_threshold = 1000
        organization.total_balance = None

        mocker.patch(
            "polar.organization.service.transaction_service.get_transactions_sum",
            return_value=7500,
        )

        # When
        result = await organization_service.check_review_threshold(
            session, organization
        )

        # Then - status unchanged but total_balance is updated
        assert result.status == OrganizationStatus.REVIEW
        assert result.total_balance == 7500

    async def test_below_review_threshold(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given organization below review threshold
        organization.status = OrganizationStatus.ACTIVE
        organization.next_review_threshold = 10000

        transaction_sum_mock = mocker.patch(
            "polar.organization.service.transaction_service.get_transactions_sum",
            return_value=5000,
        )

        # When
        result = await organization_service.check_review_threshold(
            session, organization
        )

        # Then
        assert result.status == OrganizationStatus.ACTIVE
        assert result.total_balance == 5000
        transaction_sum_mock.assert_called_once()

    async def test_initial_review(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given organization with review threshold set to 0
        organization.status = OrganizationStatus.ACTIVE
        organization.initially_reviewed_at = None
        organization.next_review_threshold = 0

        transaction_sum_mock = mocker.patch(
            "polar.organization.service.transaction_service.get_transactions_sum",
            return_value=5000,
        )

        # When
        result = await organization_service.check_review_threshold(
            session, organization
        )

        # Then
        assert result.status == OrganizationStatus.REVIEW
        assert result.total_balance == 5000
        transaction_sum_mock.assert_called_once()

    async def test_ongoing_review(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given organization above review threshold
        organization.status = OrganizationStatus.ACTIVE
        organization.initially_reviewed_at = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
        organization.next_review_threshold = 1000

        transaction_sum_mock = mocker.patch(
            "polar.organization.service.transaction_service.get_transactions_sum",
            return_value=5000,
        )
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        # When
        result = await organization_service.check_review_threshold(
            session, organization
        )

        # Then
        assert result.status == OrganizationStatus.REVIEW
        assert result.total_balance == 5000
        transaction_sum_mock.assert_called_once()
        enqueue_job_mock.assert_called_once_with(
            "organization.under_review", organization_id=organization.id
        )

    async def test_total_balance_zero(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given organization with no transactions
        organization.status = OrganizationStatus.ACTIVE
        organization.next_review_threshold = 10000
        organization.total_balance = None

        mocker.patch(
            "polar.organization.service.transaction_service.get_transactions_sum",
            return_value=0,
        )

        # When
        result = await organization_service.check_review_threshold(
            session, organization
        )

        # Then
        assert result.status == OrganizationStatus.ACTIVE
        assert result.total_balance == 0

    async def test_snoozed_within_grace_period_stays_snoozed(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given: NEXT_SALE snooze with deadline still in the future
        organization.status = OrganizationStatus.SNOOZED
        organization.status_updated_at = datetime.now(UTC) - timedelta(hours=12)
        organization.snoozed_until = datetime.now(UTC) + timedelta(hours=12)
        organization.snooze_type = SnoozeType.NEXT_SALE
        organization.next_review_threshold = 1000

        mocker.patch(
            "polar.organization.service.transaction_service.get_transactions_sum",
            return_value=5000,
        )

        result = await organization_service.check_review_threshold(
            session, organization
        )

        # Then: stays snoozed, no review triggered
        assert result.status == OrganizationStatus.SNOOZED

    async def test_snoozed_after_grace_period_returns_to_review(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given: NEXT_SALE snooze with deadline already passed
        organization.status = OrganizationStatus.SNOOZED
        organization.status_updated_at = datetime.now(UTC) - timedelta(hours=25)
        organization.snoozed_until = datetime.now(UTC) - timedelta(hours=1)
        organization.snooze_type = SnoozeType.NEXT_SALE
        organization.next_review_threshold = 1000

        mocker.patch(
            "polar.organization.service.transaction_service.get_transactions_sum",
            return_value=5000,
        )
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.check_review_threshold(
            session, organization
        )

        # Then: transitions back to REVIEW and enqueues review job
        assert result.status == OrganizationStatus.REVIEW
        assert result.status_updated_at is not None
        assert result.snoozed_until is None
        assert result.snooze_type is None
        enqueue_job_mock.assert_called_once_with(
            "organization.under_review", organization_id=organization.id
        )

    async def test_time_based_snooze_does_not_trigger_on_sale(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given: TIME_BASED snooze with deadline already passed — sales must
        # NOT pull it back into review (that's the cron task's job).
        organization.status = OrganizationStatus.SNOOZED
        organization.status_updated_at = datetime.now(UTC) - timedelta(hours=25)
        organization.snoozed_until = datetime.now(UTC) - timedelta(hours=1)
        organization.snooze_type = SnoozeType.TIME_BASED
        organization.next_review_threshold = 1000

        mocker.patch(
            "polar.organization.service.transaction_service.get_transactions_sum",
            return_value=5000,
        )

        result = await organization_service.check_review_threshold(
            session, organization
        )

        assert result.status == OrganizationStatus.SNOOZED

    async def test_snoozed_without_deadline_stays_snoozed(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given: a SNOOZED org with no snoozed_until (defensive — the
        # migration backfills this field, but be safe).
        organization.status = OrganizationStatus.SNOOZED
        organization.snoozed_until = None
        organization.snooze_type = SnoozeType.NEXT_SALE
        organization.next_review_threshold = 1000

        mocker.patch(
            "polar.organization.service.transaction_service.get_transactions_sum",
            return_value=5000,
        )

        result = await organization_service.check_review_threshold(
            session, organization
        )

        assert result.status == OrganizationStatus.SNOOZED

    async def test_offboarding_over_threshold_stays_offboarding(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given: offboarding org with threshold 0 and a positive balance.
        # Crossing the review threshold must NEVER pull an offboarding org
        # back into review — only a manual "Set under review" action may do
        # that. check_review_threshold only auto-transitions ACTIVE orgs.
        organization.status = OrganizationStatus.OFFBOARDING
        organization.next_review_threshold = 0

        mocker.patch(
            "polar.organization.service.transaction_service.get_transactions_sum",
            return_value=5000,
        )
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.check_review_threshold(
            session, organization
        )

        # Then: no status mutation, balance still synced, no review enqueued
        assert result.status == OrganizationStatus.OFFBOARDING
        assert result.total_balance == 5000
        enqueue_job_mock.assert_not_called()

    async def test_sandbox_skips_review_transition(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.ACTIVE
        organization.next_review_threshold = 0
        mocker.patch(
            "polar.organization.service.settings.is_sandbox", return_value=True
        )
        mocker.patch(
            "polar.organization.service.transaction_service.get_transactions_sum",
            return_value=5000,
        )
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.check_review_threshold(
            session, organization
        )

        assert result.status == OrganizationStatus.ACTIVE
        assert result.total_balance == 5000
        enqueue_job_mock.assert_not_called()


@pytest.mark.anyio
class TestConfirmOrganizationReviewed:
    async def test_initial_review(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given organization under review
        organization.status = OrganizationStatus.REVIEW

        # When
        result = await organization_service.confirm_organization_reviewed(
            session, organization, 15000
        )

        # Then
        assert result is not None
        assert result.status == OrganizationStatus.ACTIVE
        assert result.initially_reviewed_at is not None
        assert result.next_review_threshold == 15000

    async def test_ongoing_review(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given organization under review
        organization.status = OrganizationStatus.REVIEW
        initially_reviewed_at = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
        organization.initially_reviewed_at = initially_reviewed_at

        # When
        result = await organization_service.confirm_organization_reviewed(
            session, organization, 15000
        )

        # Then
        assert result is not None
        assert result.status == OrganizationStatus.ACTIVE
        assert result.initially_reviewed_at == initially_reviewed_at
        assert result.next_review_threshold == 15000

    async def test_registers_payment_method_domains(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")
        organization.status = OrganizationStatus.REVIEW

        await organization_service.confirm_organization_reviewed(
            session, organization, 15000
        )

        enqueue_job_mock.assert_any_call(
            "organization_domain.register_organization_payment_method_domains",
            organization_id=organization.id,
        )

    @pytest.mark.parametrize(
        "status", [OrganizationStatus.REVIEW, OrganizationStatus.SNOOZED]
    )
    async def test_preserves_capability_overrides(
        self,
        status: OrganizationStatus,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = status
        organization.capabilities = {
            **STATUS_CAPABILITIES[status],
            "checkout_payments": False,
        }
        await save_fixture(organization)

        result = await organization_service.confirm_organization_reviewed(
            session, organization, 15000
        )

        assert result is not None
        assert result.capabilities == {
            **STATUS_CAPABILITIES[OrganizationStatus.ACTIVE],
            "checkout_payments": False,
        }

    async def test_rejects_non_review_status(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.DENIED

        with pytest.raises(OrganizationError, match="REVIEW or SNOOZED"):
            await organization_service.confirm_organization_reviewed(
                session, organization, 15000
            )

    async def test_enqueues_release_held_payouts(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.confirm_organization_reviewed(
            session, organization, 15000
        )

        assert result is not None
        enqueue_job_mock.assert_any_call(
            "payout.release_held_payouts",
            account_id=organization.account_id,
        )

    async def test_race_lost_returns_none(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Simulate another worker winning the confirm race.

        The in-memory snapshot looks REVIEW (the value this worker saw
        before its LLM call), but the DB row was flipped to ACTIVE by a
        concurrent worker. The atomic UPDATE must match zero rows and the
        service must return ``None``.
        """
        # Settle the org in REVIEW so the in-memory object is clean.
        organization.status = OrganizationStatus.REVIEW
        await session.flush()

        # Another worker won: flip the DB row to ACTIVE without touching
        # our session's identity-mapped snapshot.
        await session.execute(
            update(Organization)
            .where(Organization.id == organization.id)
            .values(
                status=OrganizationStatus.ACTIVE,
                capabilities={**STATUS_CAPABILITIES[OrganizationStatus.ACTIVE]},
            )
            .execution_options(synchronize_session=False)
        )

        # Stale on purpose — the assertion guards the test setup, not the
        # service under test.
        assert organization.status == OrganizationStatus.REVIEW

        result = await organization_service.confirm_organization_reviewed(
            session, organization
        )

        assert result is None

    async def test_threshold_doubled_from_db_not_memory(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Doubling must read the current row, not the caller's snapshot.

        Two parallel workers both loaded the org with threshold=50_000.
        Worker A has already bumped the DB to 100_000 but worker B's
        in-memory snapshot still says 50_000. Worker B's doubling must
        compute from the DB (100_000 → 200_000), not from the snapshot
        (50_000 → 100_000), so the doublings don't collapse.
        """
        organization.status = OrganizationStatus.REVIEW
        organization.next_review_threshold = 50_000
        await session.flush()

        # Worker A wins first: bump DB threshold to 100_000 but keep DB
        # status=REVIEW so worker B's UPDATE can still match.
        await session.execute(
            update(Organization)
            .where(Organization.id == organization.id)
            .values(next_review_threshold=100_000)
            .execution_options(synchronize_session=False)
        )

        # Worker B's snapshot is still 50_000.
        assert organization.next_review_threshold == 50_000

        result = await organization_service.confirm_organization_reviewed(
            session, organization
        )

        # Doubling reads the DB row (100_000), not the stale snapshot.
        assert result is not None
        assert result.next_review_threshold == 200_000


@pytest.mark.anyio
class TestHandleOngoingReviewVerdict:
    async def test_auto_approve_on_approve_verdict(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given: org is REVIEW with threshold=$500 (50_000 cents)
        organization.status = OrganizationStatus.REVIEW
        organization.next_review_threshold = 50_000
        organization.initially_reviewed_at = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)

        # When: verdict is APPROVE
        result = await organization_service.handle_ongoing_review_verdict(
            session, organization, ReviewVerdict.APPROVE
        )

        # Then: auto-approved, threshold doubled
        assert result is True
        assert organization.status == OrganizationStatus.ACTIVE
        assert organization.next_review_threshold == 100_000

    async def test_escalate_on_deny_verdict(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given: org is REVIEW with threshold=$500
        organization.status = OrganizationStatus.REVIEW
        organization.next_review_threshold = 50_000
        organization.initially_reviewed_at = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)

        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        # When: verdict is DENY
        result = await organization_service.handle_ongoing_review_verdict(
            session, organization, ReviewVerdict.DENY
        )

        # Then: escalated to backoffice (status unchanged), no auto-approval side effects
        assert result is False
        assert organization.status == OrganizationStatus.REVIEW
        enqueue_job_mock.assert_not_called()

    async def test_auto_approve_low_threshold(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given: org is REVIEW with a low threshold (no min threshold required)
        organization.status = OrganizationStatus.REVIEW
        organization.next_review_threshold = 100
        organization.initially_reviewed_at = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)

        # When: verdict is APPROVE
        result = await organization_service.handle_ongoing_review_verdict(
            session, organization, ReviewVerdict.APPROVE
        )

        # Then: auto-approved regardless of threshold, next threshold floored to $100
        assert result is True
        assert organization.status == OrganizationStatus.ACTIVE
        assert organization.next_review_threshold == 10_000

    async def test_auto_approve_zero_threshold(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given: org is REVIEW with default threshold of $0
        organization.status = OrganizationStatus.REVIEW
        organization.next_review_threshold = 0
        organization.initially_reviewed_at = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)

        # When: verdict is APPROVE
        result = await organization_service.handle_ongoing_review_verdict(
            session, organization, ReviewVerdict.APPROVE
        )

        # Then: auto-approved even with default $0 threshold, next threshold set to $100
        assert result is True
        assert organization.status == OrganizationStatus.ACTIVE
        assert organization.next_review_threshold == 10_000

    async def test_auto_approve_without_initial_review(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given: org is REVIEW without initially_reviewed_at (first-pass review)
        organization.status = OrganizationStatus.REVIEW
        organization.next_review_threshold = 50_000

        # When: verdict is APPROVE
        result = await organization_service.handle_ongoing_review_verdict(
            session, organization, ReviewVerdict.APPROVE
        )

        # Then: auto-approved on first pass
        assert result is True
        assert organization.status == OrganizationStatus.ACTIVE

    async def test_not_eligible_wrong_status(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given: org is ACTIVE with threshold=$500
        organization.status = OrganizationStatus.ACTIVE
        organization.next_review_threshold = 50_000
        organization.initially_reviewed_at = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)

        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        # When: verdict is APPROVE but status is ACTIVE (not REVIEW)
        result = await organization_service.handle_ongoing_review_verdict(
            session, organization, ReviewVerdict.APPROVE
        )

        # Then: not eligible for auto-approval
        assert result is False
        enqueue_job_mock.assert_not_called()


@pytest.mark.anyio
class TestDenyOrganization:
    async def test_deny_organization(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given organization active
        organization.status = OrganizationStatus.ACTIVE

        # When
        result = await organization_service.deny_organization(session, organization)

        # Then
        assert result.status == OrganizationStatus.DENIED

    async def test_enqueues_cancel_pending_payouts(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.deny_organization(session, organization)

        enqueue_job_mock.assert_any_call(
            "payout.cancel_account_payouts",
            account_id=organization.account_id,
        )

    async def test_enqueues_stripe_reject_when_reason_given(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
        stripe_payout_account: PayoutAccount,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.deny_organization(
            session, organization, stripe_reject_reason="terms_of_service"
        )

        enqueue_job_mock.assert_any_call(
            "payout_account.reject_stripe_account",
            payout_account_id=stripe_payout_account.id,
            reason="terms_of_service",
        )

    async def test_does_not_enqueue_stripe_reject_by_default(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
        stripe_payout_account: PayoutAccount,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.deny_organization(session, organization)

        assert not any(
            call.args and call.args[0] == "payout_account.reject_stripe_account"
            for call in enqueue_job_mock.call_args_list
        )

    async def test_enqueues_polar_self_subscription_revocation(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        enqueue_revoke_mock = mocker.patch(
            "polar.organization.service.polar_self_service.enqueue_revoke_subscription"
        )

        await organization_service.deny_organization(session, organization)

        enqueue_revoke_mock.assert_called_once_with(organization_id=organization.id)


@pytest.mark.anyio
class TestBlockOrganization:
    async def test_block_organization(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.ACTIVE

        result = await organization_service.block_organization(session, organization)

        assert result.status == OrganizationStatus.BLOCKED

    async def test_enqueues_cancel_pending_payouts(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.block_organization(session, organization)

        enqueue_job_mock.assert_any_call(
            "payout.cancel_account_payouts",
            account_id=organization.account_id,
        )

    async def test_enqueues_stripe_reject_when_reason_given(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
        stripe_payout_account: PayoutAccount,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.block_organization(
            session, organization, stripe_reject_reason="fraud"
        )

        enqueue_job_mock.assert_any_call(
            "payout_account.reject_stripe_account",
            payout_account_id=stripe_payout_account.id,
            reason="fraud",
        )


@pytest.mark.anyio
class TestResetOnboardingForReview:
    @pytest.mark.parametrize(
        "status",
        [
            OrganizationStatus.ACTIVE,
            OrganizationStatus.REVIEW,
            OrganizationStatus.SNOOZED,
        ],
    )
    async def test_resets_eligible_organization(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
        status: OrganizationStatus,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")
        organization.status = status
        organization.capabilities = {**STATUS_CAPABILITIES[status]}
        organization.details_submitted_at = datetime.now(UTC)
        organization.snoozed_until = datetime.now(UTC) + timedelta(days=1)
        organization.snooze_type = SnoozeType.NEXT_SALE
        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.PASS,
            risk_score=10.0,
            violated_sections=[],
            reason="Previously approved",
            model_used="test",
        )
        session.add(review)
        await session.flush()

        result = await organization_service.reset_onboarding_for_review(
            session,
            organization,
            reset_by="admin@example.com",
        )

        assert result.status == OrganizationStatus.CREATED
        assert result.capabilities == STATUS_CAPABILITIES[OrganizationStatus.CREATED]
        assert result.details_submitted_at is None
        assert result.snoozed_until is None
        assert result.snooze_type is None
        assert result.onboarding_resubmission_requested_at is not None
        assert review.deleted_at is not None
        notes = await _notes(session, result)
        assert f"reset from {status.get_display_name()} to Created" in notes
        assert "admin@example.com" in notes
        enqueue_job_mock.assert_called_once_with(
            "payout.cancel_held_payouts",
            account_id=organization.account_id,
        )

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
    async def test_rejects_ineligible_status(
        self,
        session: AsyncSession,
        organization: Organization,
        status: OrganizationStatus,
    ) -> None:
        organization.status = status
        await session.flush()

        with pytest.raises(OrganizationError) as exc_info:
            await organization_service.reset_onboarding_for_review(
                session,
                organization,
                reset_by="admin@example.com",
            )

        assert exc_info.value.status_code == 409
        assert organization.status == status


@pytest.mark.anyio
class TestMaybeActivate:
    @pytest.mark.parametrize(
        "status",
        [
            OrganizationStatus.REVIEW,
            OrganizationStatus.SNOOZED,
            OrganizationStatus.DENIED,
            OrganizationStatus.BLOCKED,
        ],
    )
    async def test_only_transitions_from_created(
        self,
        session: AsyncSession,
        organization: Organization,
        status: OrganizationStatus,
    ) -> None:
        organization.status = status

        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.PASS,
            risk_score=10.0,
            violated_sections=[],
            reason="Clean",
            model_used="test",
        )
        session.add(review)
        await session.flush()

        result = await organization_service.maybe_activate(session, organization)

        assert result is False
        assert organization.status == status

    async def test_does_not_undo_admin_redeny_after_appeal_approval(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Edge case: appeal approved → admin re-denies → Stripe webhook fires.

        The webhook must not undo the admin's deny, even though the appeal is
        still marked APPROVED on the review record.
        """
        organization.status = OrganizationStatus.DENIED
        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.FAIL,
            risk_score=80.0,
            violated_sections=["tos"],
            reason="Violation",
            model_used="test",
            appeal_submitted_at=datetime(2025, 2, 1, tzinfo=UTC),
            appeal_reason="Please reconsider",
            appeal_decision=OrganizationReview.AppealDecision.APPROVED,
            appeal_reviewed_at=datetime(2025, 2, 2, tzinfo=UTC),
        )
        session.add(review)
        await session.flush()

        result = await organization_service.maybe_activate(session, organization)

        assert result is False
        assert organization.status == OrganizationStatus.DENIED

    async def test_activates_uncertain_verdict_with_approved_appeal(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
    ) -> None:
        await _setup_passing_org(save_fixture, organization, user)
        organization.status = OrganizationStatus.CREATED
        organization.details_submitted_at = datetime.now(UTC)
        await save_fixture(organization)

        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.UNCERTAIN,
            risk_score=50.0,
            violated_sections=[],
            reason="Borderline",
            model_used="test",
            appeal_submitted_at=datetime(2025, 2, 1, tzinfo=UTC),
            appeal_reason="Please reconsider",
            appeal_decision=OrganizationReview.AppealDecision.APPROVED,
            appeal_reviewed_at=datetime(2025, 2, 2, tzinfo=UTC),
        )
        session.add(review)
        await session.flush()

        result = await organization_service.maybe_activate(session, organization)

        assert result is True
        assert organization.status == OrganizationStatus.ACTIVE

    async def test_activates_when_owner_verified_but_payout_admin_unverified(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
        user_second: User,
    ) -> None:
        """Activation keys off the org owner's identity verification, not the
        (static) payout account admin's.

        Scenario: ``user`` (A) created the org and payout account (A is the
        admin) but never completed identity verification. Ownership was
        transferred to ``user_second`` (B), who is verified. Activation must
        succeed because the owner is verified.
        """
        await _setup_passing_org(save_fixture, organization, user)
        organization.status = OrganizationStatus.CREATED
        organization.details_submitted_at = datetime.now(UTC)
        await save_fixture(organization)

        # A (payout account admin) is NOT identity-verified.
        user.identity_verification_status = IdentityVerificationStatus.unverified
        await save_fixture(user)

        # Transfer ownership: demote A, promote verified B to owner.
        owner_uo = await user_organization_service.get_by_user_and_org(
            session, user.id, organization.id
        )
        assert owner_uo is not None
        owner_uo.role = OrganizationRole.admin
        await save_fixture(owner_uo)

        user_second.identity_verification_status = IdentityVerificationStatus.verified
        await save_fixture(user_second)
        await save_fixture(
            UserOrganization(
                user_id=user_second.id,
                organization_id=organization.id,
                role=OrganizationRole.owner,
            )
        )

        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.PASS,
            risk_score=10.0,
            violated_sections=[],
            reason="Clean",
            model_used="test",
        )
        session.add(review)
        await session.flush()

        result = await organization_service.maybe_activate(session, organization)

        assert result is True
        assert organization.status == OrganizationStatus.ACTIVE

    async def test_does_not_activate_when_owner_unverified_but_payout_admin_verified(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
        user_second: User,
    ) -> None:
        """The reverse: a verified payout account admin must not unlock
        activation when the current owner is unverified.
        """
        await _setup_passing_org(save_fixture, organization, user)
        organization.status = OrganizationStatus.CREATED
        organization.details_submitted_at = datetime.now(UTC)
        await save_fixture(organization)

        # A (payout account admin) stays verified, but the new owner B isn't.
        owner_uo = await user_organization_service.get_by_user_and_org(
            session, user.id, organization.id
        )
        assert owner_uo is not None
        owner_uo.role = OrganizationRole.admin
        await save_fixture(owner_uo)

        user_second.identity_verification_status = IdentityVerificationStatus.unverified
        await save_fixture(user_second)
        await save_fixture(
            UserOrganization(
                user_id=user_second.id,
                organization_id=organization.id,
                role=OrganizationRole.owner,
            )
        )

        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.PASS,
            risk_score=10.0,
            violated_sections=[],
            reason="Clean",
            model_used="test",
        )
        session.add(review)
        await session.flush()

        result = await organization_service.maybe_activate(session, organization)

        assert result is False
        assert organization.status == OrganizationStatus.CREATED


@pytest.mark.anyio
class TestGetActivationReadiness:
    async def test_reports_missing_gates(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.CREATED
        organization.details = {}
        organization.details_submitted_at = None

        readiness = await organization_service.get_activation_readiness(
            session, organization
        )

        assert readiness.is_ready is False
        assert readiness.onboarding_ready is False
        missing_labels = {item.label for item in readiness.missing}
        assert missing_labels == {
            "Organization details submitted",
            "Payout account ready",
            "Owner identity verified",
            "Review approved",
        }

    @pytest.mark.parametrize("reviewed", [True, False])
    async def test_review_is_last_gate_after_onboarding(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
        reviewed: bool,
    ) -> None:
        await _setup_passing_org(save_fixture, organization, user)
        organization.status = OrganizationStatus.CREATED
        organization.details_submitted_at = datetime.now(UTC)
        await save_fixture(organization)

        if reviewed:
            session.add(
                OrganizationReview(
                    organization=organization,
                    verdict=OrganizationReview.Verdict.PASS,
                    risk_score=10.0,
                    violated_sections=[],
                    reason="Clean",
                    model_used="test",
                )
            )
            await session.flush()

        readiness = await organization_service.get_activation_readiness(
            session, organization
        )

        assert readiness.onboarding_ready is True
        assert readiness.is_ready is reviewed
        assert [item.missing for item in readiness.missing] == (
            [] if reviewed else ["No organization review has been submitted"]
        )

    @pytest.mark.parametrize(
        "verdict",
        [OrganizationReview.Verdict.FAIL, OrganizationReview.Verdict.UNCERTAIN],
    )
    @pytest.mark.parametrize(
        "appeal_decision", [None, OrganizationReview.AppealDecision.REJECTED]
    )
    async def test_unapproved_review_after_database_reload(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
        verdict: OrganizationReview.Verdict,
        appeal_decision: OrganizationReview.AppealDecision | None,
    ) -> None:
        await _setup_passing_org(save_fixture, organization, user)
        organization.status = OrganizationStatus.CREATED
        organization.details_submitted_at = datetime.now(UTC)
        await save_fixture(organization)

        review = OrganizationReview(
            organization=organization,
            verdict=verdict,
            appeal_decision=appeal_decision,
            risk_score=80.0,
            violated_sections=[],
            reason="Not approved",
            model_used="test",
        )
        session.add(review)
        await session.flush()
        await session.refresh(review)

        assert type(review.verdict) is str
        if appeal_decision is not None:
            assert type(review.appeal_decision) is str

        readiness = await organization_service.get_activation_readiness(
            session, organization
        )

        expected_missing = f"Review verdict is {verdict}"
        if appeal_decision is not None:
            expected_missing += f" (appeal {appeal_decision})"
        assert readiness.onboarding_ready is True
        assert readiness.is_ready is False
        assert [item.missing for item in readiness.missing] == [expected_missing]
        assert await organization_service.maybe_activate(session, organization) is False
        assert organization.status == OrganizationStatus.CREATED


@pytest.mark.anyio
class TestBackofficeSubmitAndMaybeActivate:
    async def test_rejects_non_created(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW

        with pytest.raises(OrganizationError, match="CREATED"):
            await organization_service.backoffice_submit_and_maybe_activate(
                session, organization
            )

    async def test_rejects_incomplete_details(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.CREATED
        organization.details = {}
        organization.details_submitted_at = None

        with pytest.raises(PolarRequestValidationError):
            await organization_service.backoffice_submit_and_maybe_activate(
                session, organization
            )

        assert organization.status == OrganizationStatus.CREATED

    async def test_submits_for_review_without_forcing_active(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        mocker.patch("polar.organization.service.enqueue_job")
        organization.status = OrganizationStatus.CREATED
        organization.website = "https://example.com"
        await create_verified_organization_email(
            save_fixture, organization, "support@example.com"
        )
        organization.details = {
            "product_description": "Subscription SaaS for software teams and agencies.",
            "selling_categories": ["Software / SaaS"],
            "pricing_models": ["Subscription"],
            "switching": False,
        }
        organization.details_submitted_at = None
        organization.payout_account_id = None

        result = await organization_service.backoffice_submit_and_maybe_activate(
            session, organization
        )

        assert result == BackofficeActivationResult.submitted_for_review
        assert organization.status == OrganizationStatus.CREATED
        assert organization.details_submitted_at is not None

    async def test_activates_when_all_gates_pass(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
    ) -> None:
        await _setup_passing_org(save_fixture, organization, user)
        organization.status = OrganizationStatus.CREATED
        organization.details_submitted_at = datetime.now(UTC)
        organization.capabilities = {**STATUS_CAPABILITIES[OrganizationStatus.CREATED]}
        await save_fixture(organization)
        session.add(
            OrganizationReview(
                organization=organization,
                verdict=OrganizationReview.Verdict.PASS,
                risk_score=10.0,
                violated_sections=[],
                reason="Clean",
                model_used="test",
            )
        )
        await session.flush()

        result = await organization_service.backoffice_submit_and_maybe_activate(
            session, organization
        )

        assert result == BackofficeActivationResult.activated
        assert organization.status == OrganizationStatus.ACTIVE
        assert (
            organization.capabilities == STATUS_CAPABILITIES[OrganizationStatus.ACTIVE]
        )


@pytest.mark.anyio
class TestBackofficeApprove:
    async def test_rejects_non_denied_or_blocked(
        self,
        session: AsyncSession,
        organization: Organization,
        backoffice_user: BackofficeUser,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW

        with pytest.raises(OrganizationError, match="DENIED or BLOCKED"):
            await organization_service.backoffice_approve(
                session, organization, reason="Test", staff_user=backoffice_user
            )

    async def test_reverts_to_created_when_not_activation_ready(
        self,
        session: AsyncSession,
        organization: Organization,
        backoffice_user: BackofficeUser,
    ) -> None:
        organization.status = OrganizationStatus.DENIED

        await organization_service.backoffice_approve(
            session,
            organization,
            reason="Support escalation",
            staff_user=backoffice_user,
        )

        assert organization.status == OrganizationStatus.CREATED

    async def test_overrides_rejected_appeal(
        self,
        session: AsyncSession,
        organization: Organization,
        backoffice_user: BackofficeUser,
    ) -> None:
        """Support-contact escalation: AI rejected the appeal, admin overrides."""
        organization.status = OrganizationStatus.DENIED
        organization.initially_reviewed_at = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)

        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.FAIL,
            risk_score=80.0,
            violated_sections=["tos"],
            reason="Violation",
            model_used="test",
            appeal_submitted_at=datetime(2025, 2, 1, tzinfo=UTC),
            appeal_reason="Please reconsider",
            appeal_decision=OrganizationReview.AppealDecision.REJECTED,
            appeal_reviewed_at=datetime(2025, 2, 2, tzinfo=UTC),
        )
        session.add(review)
        await session.flush()

        await organization_service.backoffice_approve(
            session,
            organization,
            15000,
            reason="Appeal re-examined",
            staff_user=backoffice_user,
        )

        assert organization.status == OrganizationStatus.CREATED
        assert review.appeal_decision == OrganizationReview.AppealDecision.APPROVED
        assert review.appeal_reviewed_at is not None
        assert organization.next_review_threshold == 15000


@pytest.mark.anyio
class TestSetOrganizationUnderReview:
    async def test_set_organization_under_review(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
        backoffice_user: BackofficeUser,
    ) -> None:
        # Given organization active
        organization.status = OrganizationStatus.ACTIVE

        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        # When
        result = await organization_service.set_organization_under_review(
            session,
            organization,
            actor_type=ActorType.HUMAN,
            backoffice_reviewer=backoffice_user,
        )

        # Then
        assert result.status == OrganizationStatus.REVIEW
        enqueue_job_mock.assert_called_once_with(
            "organization.under_review", organization_id=organization.id
        )
        await session.flush()
        decision = await OrganizationReviewRepository.from_session(
            session
        ).get_current_decision(organization.id)
        assert decision is not None
        assert decision.actor_type == ActorType.HUMAN
        assert decision.backoffice_reviewer_id == backoffice_user.id

    async def test_set_organization_under_review_from_offboarding(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Given an offboarding organization
        organization.status = OrganizationStatus.OFFBOARDING

        mocker.patch("polar.organization.service.enqueue_job")

        # When reverting it to review
        result = await organization_service.set_organization_under_review(
            session, organization, actor_type=ActorType.HUMAN
        )

        # Then it transitions back into the review flow
        assert result.status == OrganizationStatus.REVIEW


@pytest.mark.anyio
class TestHandleAccountRiskSignal:
    def _merchant(
        self,
        account_id: str,
        level: OrganizationRiskSignal.RiskLevel,
        *,
        description: str | None = "Indicators: disputes",
    ) -> MerchantRiskSignal:
        return MerchantRiskSignal(
            risk_level=level,
            account_id=account_id,
            description=description,
            payload={"account": account_id},
        )

    def _website(
        self,
        evaluation_id: str,
        level: OrganizationRiskSignal.RiskLevel,
        *,
        description: str | None = "Deceptive website",
    ) -> WebsiteRiskSignal:
        return WebsiteRiskSignal(
            risk_level=level,
            evaluation_id=evaluation_id,
            description=description,
            payload={"account_evaluation": evaluation_id},
        )

    async def _signals(
        self, session: AsyncSession, organization: Organization
    ) -> list[OrganizationRiskSignal]:
        repository = OrganizationRiskSignalRepository.from_session(session)
        return await repository.list_by_organization(organization.id)

    async def _pending_website_eval(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        evaluation_id: str,
    ) -> OrganizationRiskSignal:
        signal = OrganizationRiskSignal(
            organization=organization,
            source=OrganizationRiskSignal.Source.STRIPE,
            type=OrganizationRiskSignal.Type.FRAUDULENT_WEBSITE,
            risk_level=OrganizationRiskSignal.RiskLevel.UNKNOWN,
            account_evaluation_id=evaluation_id,
        )
        await save_fixture(signal)
        return signal

    async def test_actionable_merchant_on_active_org(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
    ) -> None:
        organization.status = OrganizationStatus.ACTIVE
        await save_fixture(organization)
        await create_payout_account(
            save_fixture, organization, user, stripe_id="acct_risk"
        )
        mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.handle_account_risk_signal(
            session,
            self._merchant("acct_risk", OrganizationRiskSignal.RiskLevel.ELEVATED),
        )

        assert organization.status == OrganizationStatus.REVIEW
        signals = await self._signals(session, organization)
        assert len(signals) == 1
        assert signals[0].type == OrganizationRiskSignal.Type.FRAUDULENT_MERCHANT
        await session.flush()
        decision = await OrganizationReviewRepository.from_session(
            session
        ).get_current_decision(organization.id)
        assert decision is not None
        assert decision.actor_type == ActorType.STRIPE
        assert decision.backoffice_reviewer_id is None

    async def test_actionable_website_matches_org_by_evaluation_id(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        organization.website = "https://example.com"
        await save_fixture(organization)
        await self._pending_website_eval(save_fixture, organization, "acctevl_456")
        organization_second.website = "https://example.com"
        await save_fixture(organization_second)
        await self._pending_website_eval(
            save_fixture, organization_second, "acctevl_other"
        )
        mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.handle_account_risk_signal(
            session,
            self._website("acctevl_456", OrganizationRiskSignal.RiskLevel.HIGHEST),
        )

        assert organization.status == OrganizationStatus.REVIEW
        signals = await self._signals(session, organization)
        assert len(signals) == 1
        assert signals[0].type == OrganizationRiskSignal.Type.FRAUDULENT_WEBSITE
        pending = await OrganizationRiskSignalRepository.from_session(
            session
        ).get_by_account_evaluation("acctevl_456")
        assert pending is not None
        assert pending.id == signals[0].id
        assert pending.account_evaluation_id == "acctevl_456"

        await session.refresh(organization_second)
        assert organization_second.status == OrganizationStatus.ACTIVE
        assert await self._signals(session, organization_second) == []

    async def test_unknown_evaluation_id_raises(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await self._pending_website_eval(save_fixture, organization, "acctevl_ours")
        mocker.patch("polar.organization.service.enqueue_job")

        with pytest.raises(UnknownAccountRiskEvaluation):
            await organization_service.handle_account_risk_signal(
                session,
                self._website(
                    "acctevl_unknown", OrganizationRiskSignal.RiskLevel.HIGHEST
                ),
            )

        assert organization.status == OrganizationStatus.ACTIVE
        assert await self._signals(session, organization) == []
        pending = await OrganizationRiskSignalRepository.from_session(
            session
        ).get_by_account_evaluation("acctevl_ours")
        assert pending is not None

    async def test_non_actionable_evaluation_drops_pending(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await self._pending_website_eval(save_fixture, organization, "acctevl_456")
        mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.handle_account_risk_signal(
            session,
            self._website("acctevl_456", OrganizationRiskSignal.RiskLevel.LOW),
        )

        assert organization.status == OrganizationStatus.ACTIVE
        assert await self._signals(session, organization) == []
        pending = await OrganizationRiskSignalRepository.from_session(
            session
        ).get_by_account_evaluation("acctevl_456")
        assert pending is None


class TestGetPaymentStatus:
    def test_active_org_is_payment_ready(
        self,
        organization: Organization,
    ) -> None:
        # Default fixture status is ACTIVE → checkout_payments capability is True.
        payment_status = organization_service.get_payment_status(organization)
        assert payment_status.payment_ready is True

    def test_blocked_org_is_not_payment_ready(
        self,
        organization: Organization,
    ) -> None:
        organization.set_status(OrganizationStatus.BLOCKED)

        payment_status = organization_service.get_payment_status(organization)

        assert payment_status.payment_ready is False

    def test_reflects_resubmission_timestamp(
        self,
        organization: Organization,
    ) -> None:
        """The resubmission timestamp from the organization is surfaced so
        the dashboard can distinguish a backoffice reset from initial
        onboarding using fresh DB-backed data."""
        reset_at = datetime(2026, 7, 28, 12, 0, tzinfo=UTC)
        organization.status = OrganizationStatus.CREATED
        organization.onboarding_resubmission_requested_at = reset_at

        payment_status = organization_service.get_payment_status(organization)

        assert payment_status.onboarding_resubmission_requested_at == reset_at

    def test_resubmission_null_when_never_reset(
        self,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.CREATED
        organization.onboarding_resubmission_requested_at = None

        payment_status = organization_service.get_payment_status(organization)

        assert payment_status.onboarding_resubmission_requested_at is None


@pytest.mark.anyio
class TestGetAIReview:
    """Test AI review retrieval in OrganizationService."""

    async def test_get_ai_review_no_review(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Test returns None when no review exists."""
        result = await organization_service.get_ai_review(session, organization)
        assert result is None

    async def test_get_ai_review_existing_review(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Test returns existing review when one exists."""
        # Create a review record
        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.PASS,
            risk_score=10.0,
            violated_sections=[],
            reason="Looks good.",
            timed_out=False,
            organization_details_snapshot={
                "name": organization.name,
                "website": organization.website,
                "details": organization.details,
            },
            model_used="test-model",
        )
        session.add(review)
        await session.flush()

        result = await organization_service.get_ai_review(session, organization)

        assert result is not None
        assert result.id == review.id
        assert result.verdict == OrganizationReview.Verdict.PASS


async def _setup_passing_org(
    save_fixture: SaveFixture,
    organization: Organization,
    user: User,
) -> Product:
    organization.website = "https://example.com"
    organization.details = {
        "product_description": "Subscription SaaS for software teams and agencies."
    }
    await save_fixture(organization)
    await create_verified_organization_email(
        save_fixture, organization, "support@example.com"
    )

    user.identity_verification_status = IdentityVerificationStatus.verified
    await save_fixture(user)

    # `get_owner_user` returns the user holding `owner` on the org.
    await save_fixture(
        UserOrganization(
            user_id=user.id,
            organization_id=organization.id,
            role=OrganizationRole.owner,
        )
    )

    await create_payout_account(save_fixture, organization, user)

    # Product configuration + setup readiness: a product with a license-key
    # benefit reachable through a checkout link satisfies both new checks.
    product = await create_product(
        save_fixture, organization=organization, recurring_interval=None
    )
    benefit = await create_benefit(
        save_fixture, organization=organization, type=BenefitType.license_keys
    )
    await set_product_benefits(save_fixture, product=product, benefits=[benefit])
    await create_checkout_link(save_fixture, products=[product])

    return product


def _step(
    state: OrganizationReviewState, key: OrganizationReviewCheckKey
) -> OrganizationReviewCheck:
    for step in state.preliminary_steps:
        if step.key == key:
            return step
    raise AssertionError(f"step {key} missing from {state}")


def _sub(
    step: OrganizationReviewCheck, key: OrganizationReviewSubCheckKey
) -> OrganizationReviewSubCheck:
    for sub in step.sub_checks:
        if sub.key == key:
            return sub
    raise AssertionError(f"sub_check {key} missing from {step}")


@pytest.mark.anyio
class TestGetReviewState:
    async def test_email_unverified_is_pending(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.email = "support@example.com"
        await save_fixture(organization)

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.IDENTITY_EMAIL)

        assert step.status == OrganizationReviewCheckStatus.PENDING
        assert step.reasons == [OrganizationReviewCheckReason.IDENTITY_EMAIL_UNVERIFIED]
        assert state.can_submit is False

    """Test the merchant self-review checklist."""

    @pytest.fixture(autouse=True)
    def mock_check_url_reachable(self, mocker: MockerFixture) -> AsyncMock:
        # Default to reachable so existing tests don't make outbound requests.
        # Individual tests can re-patch via `mocker.patch(...)` to override.
        return mocker.patch(
            "polar.organization.service.check_url_reachable",
            new=AsyncMock(return_value=UrlReachability(reachable=True, status=200)),
        )

    async def test_empty_org_blocks_submission(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        state = await organization_service.get_review_state(session, organization)

        assert state.can_submit is False
        assert state.submitted_at is None
        assert state.verdict is None
        assert state.appeal is None
        assert all(
            step.status == OrganizationReviewCheckStatus.PENDING
            for step in state.preliminary_steps
        )
        # Aggregate checks carry reasons on sub_checks, not the parent.
        for step in state.preliminary_steps:
            reason_lists = (
                [sub.reasons for sub in step.sub_checks]
                if step.sub_checks
                else [step.reasons]
            )
            assert all(
                OrganizationReviewCheckReason.NOT_STARTED in reasons
                for reasons in reason_lists
            )

    @pytest.mark.auth
    async def test_identity_owner_viewer_sees_not_started(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        state = await organization_service.get_review_state(
            session, organization, auth_subject
        )
        step = _step(state, OrganizationReviewCheckKey.IDENTITY_STRIPE_VERIFICATION)
        assert step.status == OrganizationReviewCheckStatus.PENDING
        assert OrganizationReviewCheckReason.NOT_STARTED in step.reasons

    @pytest.mark.auth(AuthSubjectFixture(subject="user_second"))
    async def test_identity_non_owner_viewer_sees_not_authorized(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        state = await organization_service.get_review_state(
            session, organization, auth_subject
        )
        step = _step(state, OrganizationReviewCheckKey.IDENTITY_STRIPE_VERIFICATION)
        assert step.status == OrganizationReviewCheckStatus.PENDING
        assert step.reasons == [OrganizationReviewCheckReason.NOT_AUTHORIZED]

    async def test_email_set_passes(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        await create_verified_organization_email(
            save_fixture, organization, "support@example.com"
        )

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.IDENTITY_EMAIL)

        assert step.status == OrganizationReviewCheckStatus.PASSED
        assert step.reasons == []

    async def test_email_personal_domain_warns(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Free/personal email — the merchant can still submit, but we surface
        # this as a soft warning so reviewers know the support address isn't
        # tied to a business domain.
        await create_verified_organization_email(
            save_fixture, organization, "founder@gmail.com"
        )

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.IDENTITY_EMAIL)

        assert step.status == OrganizationReviewCheckStatus.WARNING
        assert OrganizationReviewCheckReason.IDENTITY_PERSONAL_EMAIL in step.reasons
        assert state.can_submit is False  # other checks still pending
        # Warnings alone don't block — verified by isolating the failing keys.
        non_email_failing = [
            s
            for s in state.preliminary_steps
            if s.key != OrganizationReviewCheckKey.IDENTITY_EMAIL
            and s.status
            in (
                OrganizationReviewCheckStatus.FAILED,
                OrganizationReviewCheckStatus.PENDING,
            )
        ]
        assert non_email_failing  # something else is blocking, not the warning

    async def test_email_domain_mismatch_warns(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.website = "https://example.com"
        await save_fixture(organization)
        await create_verified_organization_email(
            save_fixture, organization, "support@otherdomain.com"
        )

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.IDENTITY_EMAIL)

        assert step.status == OrganizationReviewCheckStatus.WARNING
        assert OrganizationReviewCheckReason.IDENTITY_DOMAIN_MISMATCH in step.reasons

    async def test_email_matching_website_passes(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.website = "https://www.example.com/products"
        await save_fixture(organization)
        await create_verified_organization_email(
            save_fixture, organization, "support@example.com"
        )

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.IDENTITY_EMAIL)

        assert step.status == OrganizationReviewCheckStatus.PASSED
        assert step.reasons == []

    @pytest.mark.parametrize(
        "website",
        [
            "https://bolt.example.com",
            "https://www.bolt.example.com",
        ],
    )
    async def test_email_matching_website_subdomain_passes(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        website: str,
    ) -> None:
        # The merchant's support email lives on the apex domain while the
        # product is hosted on a subdomain — they still belong to the same
        # organization, so this must not be flagged as a mismatch.
        organization.website = website
        await save_fixture(organization)
        await create_verified_organization_email(
            save_fixture, organization, "support@example.com"
        )

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.IDENTITY_EMAIL)

        assert step.status == OrganizationReviewCheckStatus.PASSED
        assert (
            OrganizationReviewCheckReason.IDENTITY_DOMAIN_MISMATCH not in step.reasons
        )

    async def test_email_subdomain_matching_website_apex_passes(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Reverse relationship: support email on a subdomain, website on the apex.
        organization.website = "https://example.com"
        await save_fixture(organization)
        await create_verified_organization_email(
            save_fixture, organization, "support@mail.example.com"
        )

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.IDENTITY_EMAIL)

        assert step.status == OrganizationReviewCheckStatus.PASSED
        assert (
            OrganizationReviewCheckReason.IDENTITY_DOMAIN_MISMATCH not in step.reasons
        )

    @pytest.mark.parametrize(
        "website",
        [
            "https://framer.com/acme",
            "https://acme.framer.com",
        ],
    )
    async def test_email_skip_domain_mismatch_for_hosted_websites(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        website: str,
    ) -> None:
        organization.website = website
        await save_fixture(organization)
        await create_verified_organization_email(
            save_fixture, organization, "support@acme.com"
        )

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.IDENTITY_EMAIL)

        assert step.status == OrganizationReviewCheckStatus.PASSED
        assert (
            OrganizationReviewCheckReason.IDENTITY_DOMAIN_MISMATCH not in step.reasons
        )

    @pytest.mark.parametrize(
        ("identity_status", "expected_status", "expected_reason"),
        [
            (
                IdentityVerificationStatus.verified,
                OrganizationReviewCheckStatus.PASSED,
                None,
            ),
            (
                IdentityVerificationStatus.pending,
                OrganizationReviewCheckStatus.PENDING,
                OrganizationReviewCheckReason.EXTERNAL_PENDING,
            ),
            (
                IdentityVerificationStatus.failed,
                OrganizationReviewCheckStatus.FAILED,
                OrganizationReviewCheckReason.IDENTITY_REJECTED,
            ),
            (
                IdentityVerificationStatus.unverified,
                OrganizationReviewCheckStatus.PENDING,
                OrganizationReviewCheckReason.NOT_STARTED,
            ),
        ],
    )
    async def test_identity_verification_branches(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
        user_organization: UserOrganization,
        identity_status: IdentityVerificationStatus,
        expected_status: OrganizationReviewCheckStatus,
        expected_reason: OrganizationReviewCheckReason | None,
    ) -> None:
        user.identity_verification_status = identity_status
        await save_fixture(user)

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.IDENTITY_STRIPE_VERIFICATION)

        assert step.status == expected_status
        if expected_reason is None:
            assert step.reasons == []
        else:
            assert expected_reason in step.reasons

    async def test_product_description_missing_is_not_started(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Empty/whitespace-only string is treated the same as missing.
        organization.details = {"product_description": "   "}
        await save_fixture(organization)

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.PRODUCT_DESCRIPTION)

        assert step.status == OrganizationReviewCheckStatus.PENDING
        assert OrganizationReviewCheckReason.NOT_STARTED in step.reasons

    async def test_product_description_too_short_is_in_progress(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Started but not yet meeting the 30-char threshold — action required,
        # not "to do". Distinguishes the merchant who tried from one who
        # never started.
        organization.details = {"product_description": "too short"}
        await save_fixture(organization)

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.PRODUCT_DESCRIPTION)

        assert step.status == OrganizationReviewCheckStatus.FAILED
        assert OrganizationReviewCheckReason.IN_PROGRESS in step.reasons

    async def test_product_description_long_enough(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.details = {
            "product_description": "Subscription SaaS for software teams and agencies."
        }
        await save_fixture(organization)

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.PRODUCT_DESCRIPTION)

        assert step.status == OrganizationReviewCheckStatus.PASSED

    async def test_product_url_missing_is_not_started(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        mock_check_url_reachable: AsyncMock,
    ) -> None:
        assert organization.website is None
        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.PRODUCT_URL)

        assert step.status == OrganizationReviewCheckStatus.PENDING
        assert OrganizationReviewCheckReason.NOT_STARTED in step.reasons
        assert step.value is None
        mock_check_url_reachable.assert_not_called()

    async def test_product_url_reachable_passes_with_value(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.website = "https://example.com"
        await save_fixture(organization)

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.PRODUCT_URL)

        assert step.status == OrganizationReviewCheckStatus.PASSED
        assert step.value == "https://example.com"

    async def test_product_url_unreachable_fails(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.website = "https://example.com"
        await save_fixture(organization)
        mocker.patch(
            "polar.organization.service.check_url_reachable",
            new=AsyncMock(
                return_value=UrlReachability(reachable=False, error="DNS failed")
            ),
        )

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.PRODUCT_URL)

        assert step.status == OrganizationReviewCheckStatus.FAILED
        assert OrganizationReviewCheckReason.PRODUCT_URL_UNREACHABLE in step.reasons
        assert step.value == "https://example.com"
        assert state.can_submit is False

    async def test_payout_account_ready(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
    ) -> None:
        await create_payout_account(save_fixture, organization, user)

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.PAYOUT_ACCOUNT)

        assert step.status == OrganizationReviewCheckStatus.PASSED

    async def test_payout_account_payouts_disabled_when_stripe_blocked(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
    ) -> None:
        # Details + charges submitted, but Stripe explicitly disabled payouts.
        # This is the only case that should surface as PAYOUTS_DISABLED.
        await create_payout_account(
            save_fixture, organization, user, is_payouts_enabled=False
        )

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.PAYOUT_ACCOUNT)

        assert step.status == OrganizationReviewCheckStatus.FAILED
        assert (
            OrganizationReviewCheckReason.PAYOUT_ACCOUNT_PAYOUTS_DISABLED
            in step.reasons
        )

    async def test_payout_account_requirements_due_when_onboarding_incomplete(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
    ) -> None:
        # Merchant created the Stripe Connect account but never finished
        # onboarding. ~4.5k orgs in this state in prod — they should see
        # "complete onboarding", NOT "Stripe disabled your payouts".
        payout = await create_payout_account(
            save_fixture, organization, user, is_payouts_enabled=False
        )
        payout.is_details_submitted = False
        payout.is_charges_enabled = False
        await save_fixture(payout)

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.PAYOUT_ACCOUNT)

        assert step.status == OrganizationReviewCheckStatus.FAILED
        assert (
            OrganizationReviewCheckReason.PAYOUT_ACCOUNT_REQUIREMENTS_DUE
            in step.reasons
        )

    async def test_payout_account_requirements_due_when_no_stripe_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
    ) -> None:
        # is_payouts_enabled=True but stripe_id is None: is_payout_ready returns
        # False via the stripe_id check. Falls through to REQUIREMENTS_DUE.
        await create_payout_account(save_fixture, organization, user, stripe_id=None)

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.PAYOUT_ACCOUNT)

        assert step.status == OrganizationReviewCheckStatus.FAILED
        assert (
            OrganizationReviewCheckReason.PAYOUT_ACCOUNT_REQUIREMENTS_DUE
            in step.reasons
        )

    async def test_product_configuration_missing_is_not_started(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.PRODUCT_CONFIGURATION)

        assert step.status == OrganizationReviewCheckStatus.PENDING
        assert OrganizationReviewCheckReason.NOT_STARTED in step.reasons

    async def test_product_configuration_with_product_passes(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.PRODUCT_CONFIGURATION)

        assert step.status == OrganizationReviewCheckStatus.PASSED

    async def test_setup_readiness_missing_is_not_started(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.SETUP_READINESS)

        assert step.status == OrganizationReviewCheckStatus.PENDING
        assert step.reasons == []
        for sub_key in (
            OrganizationReviewSubCheckKey.SETUP_READINESS_CHECKOUT_LINK,
            OrganizationReviewSubCheckKey.SETUP_READINESS_ACCESS_TOKEN,
            OrganizationReviewSubCheckKey.SETUP_READINESS_WEBHOOK,
        ):
            sub = _sub(step, sub_key)
            assert sub.status == OrganizationReviewCheckStatus.PENDING
            assert OrganizationReviewCheckReason.NOT_STARTED in sub.reasons

    @pytest.mark.parametrize(
        "benefit_type",
        [
            BenefitType.downloadables,
            BenefitType.license_keys,
            BenefitType.github_repository,
            BenefitType.discord,
            BenefitType.slack_shared_channel,
            # `custom` is a free-form note, but the customer still sees it in
            # their portal post-purchase — no API integration required.
            BenefitType.custom,
        ],
    )
    async def test_setup_readiness_checkout_link_with_eligible_benefit_passes(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        benefit_type: BenefitType,
    ) -> None:
        product = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=benefit_type,
        )
        await set_product_benefits(save_fixture, product=product, benefits=[benefit])
        await create_checkout_link(save_fixture, products=[product])

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.SETUP_READINESS)

        assert step.status == OrganizationReviewCheckStatus.PASSED
        assert (
            _sub(
                step, OrganizationReviewSubCheckKey.SETUP_READINESS_CHECKOUT_LINK
            ).status
            == OrganizationReviewCheckStatus.PASSED
        )
        assert (
            _sub(
                step, OrganizationReviewSubCheckKey.SETUP_READINESS_ACCESS_TOKEN
            ).status
            == OrganizationReviewCheckStatus.PENDING
        )

    @pytest.mark.parametrize(
        "benefit_type",
        [
            # Benefits a checkout link can't fulfill on its own — they only mean
            # something once the merchant integrates the API. `feature_flag`:
            # the merchant's app reads the flag. `meter_credit`: the credit is
            # consumed via usage events the merchant ingests.
            BenefitType.feature_flag,
            BenefitType.meter_credit,
        ],
    )
    async def test_setup_readiness_ineligible_benefit_does_not_count(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        benefit_type: BenefitType,
    ) -> None:
        product = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )
        benefit = await create_benefit(
            save_fixture, organization=organization, type=benefit_type
        )
        await set_product_benefits(save_fixture, product=product, benefits=[benefit])
        await create_checkout_link(save_fixture, products=[product])

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.SETUP_READINESS)

        assert step.status == OrganizationReviewCheckStatus.PENDING
        checkout_link_sub = _sub(
            step, OrganizationReviewSubCheckKey.SETUP_READINESS_CHECKOUT_LINK
        )
        assert checkout_link_sub.status == OrganizationReviewCheckStatus.FAILED
        assert (
            OrganizationReviewCheckReason.SETUP_READINESS_CHECKOUT_LINK_NOT_FULFILLABLE
            in checkout_link_sub.reasons
        )

    async def test_setup_readiness_benefit_missing_on_one_product_is_incomplete(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        product_with_benefit = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.downloadables,
        )
        await set_product_benefits(
            save_fixture, product=product_with_benefit, benefits=[benefit]
        )
        product_without_benefit = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )
        await create_checkout_link(
            save_fixture, products=[product_with_benefit, product_without_benefit]
        )

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.SETUP_READINESS)

        assert step.status == OrganizationReviewCheckStatus.PENDING
        checkout_link_sub = _sub(
            step, OrganizationReviewSubCheckKey.SETUP_READINESS_CHECKOUT_LINK
        )
        assert checkout_link_sub.status == OrganizationReviewCheckStatus.FAILED
        assert (
            OrganizationReviewCheckReason.SETUP_READINESS_CHECKOUT_LINK_NOT_FULFILLABLE
            in checkout_link_sub.reasons
        )

    async def test_setup_readiness_unfulfillable_second_link_is_incomplete(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        product_with_benefit = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.downloadables,
        )
        await set_product_benefits(
            save_fixture, product=product_with_benefit, benefits=[benefit]
        )
        product_without_benefit = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )
        await create_checkout_link(save_fixture, products=[product_with_benefit])
        await create_checkout_link(
            save_fixture, products=[product_with_benefit, product_without_benefit]
        )

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.SETUP_READINESS)

        assert step.status == OrganizationReviewCheckStatus.PENDING
        checkout_link_sub = _sub(
            step, OrganizationReviewSubCheckKey.SETUP_READINESS_CHECKOUT_LINK
        )
        assert checkout_link_sub.status == OrganizationReviewCheckStatus.FAILED

    async def test_setup_readiness_success_url_covers_only_its_own_link(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )
        await create_checkout_link(
            save_fixture,
            products=[product],
            success_url="https://example.com/thank-you",
        )
        await create_checkout_link(save_fixture, products=[product])

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.SETUP_READINESS)

        assert step.status == OrganizationReviewCheckStatus.PENDING
        checkout_link_sub = _sub(
            step, OrganizationReviewSubCheckKey.SETUP_READINESS_CHECKOUT_LINK
        )
        assert checkout_link_sub.status == OrganizationReviewCheckStatus.FAILED

    async def test_setup_readiness_checkout_link_with_success_url_passes(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )
        await create_checkout_link(
            save_fixture,
            products=[product],
            success_url="https://example.com/thank-you",
        )

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.SETUP_READINESS)

        assert step.status == OrganizationReviewCheckStatus.PASSED
        assert (
            _sub(
                step, OrganizationReviewSubCheckKey.SETUP_READINESS_CHECKOUT_LINK
            ).status
            == OrganizationReviewCheckStatus.PASSED
        )

    async def test_setup_readiness_checkout_link_without_benefits_or_success_url_is_incomplete(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )
        await create_checkout_link(save_fixture, products=[product])

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.SETUP_READINESS)

        # An unfulfillable link is in-progress (still blocks submit), not an
        # error — no "invalid" reason is surfaced on the parent step.
        assert step.status == OrganizationReviewCheckStatus.PENDING
        assert step.reasons == []
        # The sub-check still records that the link can't fulfill.
        checkout_link_sub = _sub(
            step, OrganizationReviewSubCheckKey.SETUP_READINESS_CHECKOUT_LINK
        )
        assert checkout_link_sub.status == OrganizationReviewCheckStatus.FAILED
        assert (
            OrganizationReviewCheckReason.SETUP_READINESS_CHECKOUT_LINK_NOT_FULFILLABLE
            in checkout_link_sub.reasons
        )

    async def test_setup_readiness_access_token_and_webhook_passes(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        await save_fixture(
            OrganizationAccessToken(
                comment="test",
                token="hash",
                organization=organization,
                scope="openid",
            )
        )
        await create_webhook_endpoint(save_fixture, organization=organization)

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.SETUP_READINESS)

        assert step.status == OrganizationReviewCheckStatus.PASSED
        assert (
            _sub(
                step, OrganizationReviewSubCheckKey.SETUP_READINESS_CHECKOUT_LINK
            ).status
            == OrganizationReviewCheckStatus.PENDING
        )
        assert (
            _sub(
                step, OrganizationReviewSubCheckKey.SETUP_READINESS_ACCESS_TOKEN
            ).status
            == OrganizationReviewCheckStatus.PASSED
        )
        assert (
            _sub(step, OrganizationReviewSubCheckKey.SETUP_READINESS_WEBHOOK).status
            == OrganizationReviewCheckStatus.PASSED
        )

    async def test_setup_readiness_access_token_without_webhook_warns(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        await save_fixture(
            OrganizationAccessToken(
                comment="test",
                token="hash",
                organization=organization,
                scope="openid",
            )
        )

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.SETUP_READINESS)

        assert step.status == OrganizationReviewCheckStatus.WARNING
        assert step.reasons == [
            OrganizationReviewCheckReason.SETUP_READINESS_WEBHOOK_MISSING
        ]
        access_token_sub = _sub(
            step, OrganizationReviewSubCheckKey.SETUP_READINESS_ACCESS_TOKEN
        )
        assert access_token_sub.status == OrganizationReviewCheckStatus.PASSED
        webhook_sub = _sub(step, OrganizationReviewSubCheckKey.SETUP_READINESS_WEBHOOK)
        assert webhook_sub.status == OrganizationReviewCheckStatus.WARNING
        assert (
            OrganizationReviewCheckReason.SETUP_READINESS_WEBHOOK_MISSING
            in webhook_sub.reasons
        )
        # Warnings do not block submission, even when this check is in WARNING.
        non_setup_failing = [
            s
            for s in state.preliminary_steps
            if s.key != OrganizationReviewCheckKey.SETUP_READINESS
            and s.status
            in (
                OrganizationReviewCheckStatus.FAILED,
                OrganizationReviewCheckStatus.PENDING,
            )
        ]
        assert non_setup_failing  # other checks block, not this warning

    async def test_setup_readiness_access_token_warns_despite_unfulfillable_link(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """A merchant who created a no-code link and then switched to the API
        path is warned about the missing webhook, not gated by the link."""
        product = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )
        await create_checkout_link(save_fixture, products=[product])
        await save_fixture(
            OrganizationAccessToken(
                comment="test",
                token="hash",
                organization=organization,
                scope="openid",
            )
        )

        state = await organization_service.get_review_state(session, organization)
        step = _step(state, OrganizationReviewCheckKey.SETUP_READINESS)

        assert step.status == OrganizationReviewCheckStatus.WARNING
        assert step.reasons == [
            OrganizationReviewCheckReason.SETUP_READINESS_WEBHOOK_MISSING
        ]
        assert (
            _sub(
                step, OrganizationReviewSubCheckKey.SETUP_READINESS_CHECKOUT_LINK
            ).status
            == OrganizationReviewCheckStatus.FAILED
        )

    async def test_all_checks_pass_can_submit(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
    ) -> None:
        await _setup_passing_org(save_fixture, organization, user)

        state = await organization_service.get_review_state(session, organization)

        assert state.can_submit is True
        assert all(
            step.status == OrganizationReviewCheckStatus.PASSED
            for step in state.preliminary_steps
        )

    async def test_unfulfillable_checkout_link_blocks_submission(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
    ) -> None:
        product = await _setup_passing_org(save_fixture, organization, user)
        await set_product_benefits(save_fixture, product=product, benefits=[])

        state = await organization_service.get_review_state(session, organization)

        setup_step = _step(state, OrganizationReviewCheckKey.SETUP_READINESS)
        assert setup_step.status == OrganizationReviewCheckStatus.PENDING
        assert state.can_submit is False

    async def test_api_key_unblocks_submission_despite_unfulfillable_link(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
    ) -> None:
        """The webhook is recommended, not required: an API key alone clears
        setup readiness even when an abandoned no-code link can't fulfill."""
        product = await _setup_passing_org(save_fixture, organization, user)
        await set_product_benefits(save_fixture, product=product, benefits=[])
        await save_fixture(
            OrganizationAccessToken(
                comment="test",
                token="hash",
                organization=organization,
                scope="openid",
            )
        )

        state = await organization_service.get_review_state(session, organization)

        setup_step = _step(state, OrganizationReviewCheckKey.SETUP_READINESS)
        assert setup_step.status == OrganizationReviewCheckStatus.WARNING
        assert state.can_submit is True

    async def test_submitted_blocks_resubmission(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
    ) -> None:
        await _setup_passing_org(save_fixture, organization, user)
        organization.details_submitted_at = datetime.now(UTC)
        await save_fixture(organization)

        state = await organization_service.get_review_state(session, organization)

        assert state.submitted_at is not None
        assert state.can_submit is False

    @pytest.mark.parametrize(
        ("verdict", "expected"),
        [
            (OrganizationReview.Verdict.PASS, "pass"),
            (OrganizationReview.Verdict.FAIL, "fail"),
            (OrganizationReview.Verdict.UNCERTAIN, None),
        ],
    )
    async def test_verdict_mapping(
        self,
        session: AsyncSession,
        organization: Organization,
        verdict: OrganizationReview.Verdict,
        expected: str | None,
    ) -> None:
        review = OrganizationReview(
            organization_id=organization.id,
            verdict=verdict,
            risk_score=10.0,
            violated_sections=[],
            reason="test",
            timed_out=False,
            organization_details_snapshot={},
            model_used="test-model",
        )
        session.add(review)
        await session.flush()

        state = await organization_service.get_review_state(session, organization)

        assert state.verdict == expected
        assert state.appeal is None

    async def test_appeal_pending_decision(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        appeal_submitted = datetime.now(UTC)
        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.FAIL,
            risk_score=80.0,
            violated_sections=[],
            reason="High risk",
            timed_out=False,
            organization_details_snapshot={},
            model_used="test-model",
            appeal_submitted_at=appeal_submitted,
            appeal_reason="Please reconsider, here's why...",
        )
        session.add(review)
        await session.flush()

        state = await organization_service.get_review_state(session, organization)

        assert state.appeal is not None
        assert state.appeal.submitted_at == appeal_submitted
        assert state.appeal.reviewed_at is None
        assert state.appeal.decision is None

    async def test_appeal_approved(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        appeal_submitted = datetime.now(UTC)
        appeal_reviewed = datetime.now(UTC) + timedelta(hours=1)
        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.FAIL,
            risk_score=80.0,
            violated_sections=[],
            reason="High risk",
            timed_out=False,
            organization_details_snapshot={},
            model_used="test-model",
            appeal_submitted_at=appeal_submitted,
            appeal_reason="Please reconsider, here's why...",
            appeal_reviewed_at=appeal_reviewed,
            appeal_decision=OrganizationReview.AppealDecision.APPROVED,
        )
        session.add(review)
        await session.flush()

        state = await organization_service.get_review_state(session, organization)

        assert state.appeal is not None
        assert state.appeal.decision == OrganizationReview.AppealDecision.APPROVED
        assert state.appeal.reviewed_at == appeal_reviewed


@pytest.mark.anyio
class TestSubmitAppeal:
    async def test_submit_appeal_success(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.FAIL,
            risk_score=85.0,
            violated_sections=["human_resources"],
            reason="Policy violation detected",
            model_used="test-model",
            organization_details_snapshot={"name": organization.name},
        )
        await save_fixture(review)

        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        appeal_reason = "We selling templates and not consultancy services"
        result = await organization_service.submit_appeal(
            session, organization, appeal_reason
        )

        assert result.appeal_submitted_at is not None
        assert result.appeal_reason == appeal_reason
        enqueue_job_mock.assert_called_once_with(
            "organization_review.appeal_submitted", organization.id
        )

    async def test_submit_appeal_no_review_exists(
        self, session: AsyncSession, organization: Organization
    ) -> None:
        with pytest.raises(ValueError, match="Organization must have a review"):
            await organization_service.submit_appeal(
                session, organization, "Appeal reason"
            )

    async def test_submit_appeal_passed_review(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.PASS,
            risk_score=25.0,
            violated_sections=[],
            reason="No issues found",
            model_used="test-model",
            organization_details_snapshot={"name": organization.name},
        )
        await save_fixture(review)

        with pytest.raises(
            ValueError, match="Cannot submit appeal for a passed review"
        ):
            await organization_service.submit_appeal(
                session, organization, "Appeal reason"
            )

    async def test_submit_appeal_already_submitted(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.FAIL,
            risk_score=85.0,
            violated_sections=["terms_of_service"],
            reason="Policy violation detected",
            model_used="test-model",
            organization_details_snapshot={"name": organization.name},
            appeal_submitted_at=datetime.now(UTC),
            appeal_reason="Previous appeal",
        )
        await save_fixture(review)

        with pytest.raises(
            ValueError, match="Appeal has already been submitted for this organization"
        ):
            await organization_service.submit_appeal(
                session, organization, "New appeal reason"
            )

    async def test_submit_appeal_enqueues_ai_review(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.UNCERTAIN,
            risk_score=50.0,
            violated_sections=[],
            reason="Manual review required",
            model_used="test-model",
            organization_details_snapshot={"name": organization.name},
        )
        await save_fixture(review)

        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.submit_appeal(
            session, organization, "Please review again"
        )

        enqueue_job_mock.assert_called_once_with(
            "organization_review.appeal_submitted", organization.id
        )


@pytest.mark.anyio
class TestApproveAppeal:
    async def test_approve_appeal_activates_when_all_gates_pass(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
    ) -> None:
        organization.status = OrganizationStatus.DENIED
        organization.details_submitted_at = datetime.now(UTC)
        organization.details = {"about": "Test"}
        await save_fixture(organization)

        user.identity_verification_status = IdentityVerificationStatus.verified
        await save_fixture(user)
        await save_fixture(
            UserOrganization(
                user_id=user.id,
                organization_id=organization.id,
                role=OrganizationRole.owner,
            )
        )

        await create_payout_account(save_fixture, organization, user)

        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.FAIL,
            risk_score=85.0,
            violated_sections=["terms_of_service"],
            reason="Policy violation detected",
            model_used="test-model",
            organization_details_snapshot={"name": organization.name},
            appeal_submitted_at=datetime.now(UTC),
            appeal_reason="We have fixed the issues",
        )
        await save_fixture(review)

        result = await organization_service.approve_appeal(session, organization)

        assert organization.status == OrganizationStatus.ACTIVE
        assert result.appeal_decision == OrganizationReview.AppealDecision.APPROVED
        assert result.appeal_reviewed_at is not None

    async def test_approve_appeal_reverts_to_created_when_gates_missing(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.DENIED
        await save_fixture(organization)

        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.FAIL,
            risk_score=85.0,
            violated_sections=["terms_of_service"],
            reason="Policy violation detected",
            model_used="test-model",
            organization_details_snapshot={"name": organization.name},
            appeal_submitted_at=datetime.now(UTC),
            appeal_reason="We have fixed the issues",
        )
        await save_fixture(review)

        result = await organization_service.approve_appeal(session, organization)

        assert organization.status == OrganizationStatus.CREATED
        notes = await _notes(session, organization)
        assert "Appeal approved" in notes
        assert "pending Stripe Identity" in notes
        assert result.appeal_decision == OrganizationReview.AppealDecision.APPROVED
        assert result.appeal_reviewed_at is not None

    async def test_approve_appeal_no_review_exists(
        self, session: AsyncSession, organization: Organization
    ) -> None:
        with pytest.raises(ValueError, match="Organization must have a review"):
            await organization_service.approve_appeal(session, organization)

    async def test_approve_appeal_no_appeal_submitted(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.FAIL,
            risk_score=85.0,
            violated_sections=["terms_of_service"],
            reason="Policy violation detected",
            model_used="test-model",
            organization_details_snapshot={"name": organization.name},
        )
        await save_fixture(review)

        with pytest.raises(
            ValueError, match="No appeal has been submitted for this organization"
        ):
            await organization_service.approve_appeal(session, organization)

    async def test_approve_appeal_already_reviewed(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.FAIL,
            risk_score=85.0,
            violated_sections=["terms_of_service"],
            reason="Policy violation detected",
            model_used="test-model",
            organization_details_snapshot={"name": organization.name},
            appeal_submitted_at=datetime.now(UTC),
            appeal_reason="We have fixed the issues",
            appeal_decision=OrganizationReview.AppealDecision.REJECTED,
            appeal_reviewed_at=datetime.now(UTC),
        )
        await save_fixture(review)

        with pytest.raises(ValueError, match="Appeal has already been reviewed"):
            await organization_service.approve_appeal(session, organization)


@pytest.mark.anyio
class TestDenyAppeal:
    async def test_deny_appeal_success(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.FAIL,
            risk_score=85.0,
            violated_sections=["terms_of_service"],
            reason="Policy violation detected",
            model_used="test-model",
            organization_details_snapshot={"name": organization.name},
            appeal_submitted_at=datetime.now(UTC),
            appeal_reason="We have fixed the issues",
        )
        await save_fixture(review)

        result = await organization_service.deny_appeal(session, organization)

        assert result.appeal_decision == OrganizationReview.AppealDecision.REJECTED
        assert result.appeal_reviewed_at is not None

    async def test_deny_appeal_no_review_exists(
        self, session: AsyncSession, organization: Organization
    ) -> None:
        with pytest.raises(ValueError, match="Organization must have a review"):
            await organization_service.deny_appeal(session, organization)

    async def test_deny_appeal_no_appeal_submitted(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.FAIL,
            risk_score=85.0,
            violated_sections=["terms_of_service"],
            reason="Policy violation detected",
            model_used="test-model",
            organization_details_snapshot={"name": organization.name},
        )
        await save_fixture(review)

        with pytest.raises(
            ValueError, match="No appeal has been submitted for this organization"
        ):
            await organization_service.deny_appeal(session, organization)

    async def test_deny_appeal_already_reviewed(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.FAIL,
            risk_score=85.0,
            violated_sections=["terms_of_service"],
            reason="Policy violation detected",
            model_used="test-model",
            organization_details_snapshot={"name": organization.name},
            appeal_submitted_at=datetime.now(UTC),
            appeal_reason="We have fixed the issues",
            appeal_decision=OrganizationReview.AppealDecision.APPROVED,
            appeal_reviewed_at=datetime.now(UTC),
        )
        await save_fixture(review)

        with pytest.raises(ValueError, match="Appeal has already been reviewed"):
            await organization_service.deny_appeal(session, organization)


@pytest.mark.anyio
class TestCheckCanDelete:
    async def test_can_delete_no_activity(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Organization with no orders and no subscriptions can be deleted."""
        result = await organization_service.check_can_delete(session, organization)

        assert result.can_delete_immediately is True
        assert result.blocked_reasons == []

    async def test_blocked_with_paid_orders(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        """Organization with paid orders cannot be immediately deleted."""
        from tests.fixtures.random_objects import create_order

        await create_order(save_fixture, customer=customer, subtotal_amount=1000)

        result = await organization_service.check_can_delete(session, organization)

        assert result.can_delete_immediately is False
        assert "has_orders" in [r.value for r in result.blocked_reasons]

    async def test_not_blocked_with_zero_amount_orders(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        """Organization with only $0 orders can be deleted."""
        from tests.fixtures.random_objects import create_order

        await create_order(
            save_fixture,
            customer=customer,
            subtotal_amount=0,
            tax_amount=0,
        )

        result = await organization_service.check_can_delete(session, organization)

        assert result.can_delete_immediately is True
        assert result.blocked_reasons == []

    async def test_not_blocked_with_fully_discounted_orders(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        """Organization with only fully discounted $0 orders can be deleted."""
        from tests.fixtures.random_objects import create_order

        await create_order(
            save_fixture,
            customer=customer,
            subtotal_amount=1000,
            discount_amount=1000,
            tax_amount=0,
        )

        result = await organization_service.check_can_delete(session, organization)

        assert result.can_delete_immediately is True
        assert result.blocked_reasons == []

    async def test_not_blocked_with_void_orders(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        """A voided (never-collected) order does not block self-serve deletion.

        Voided orders carry ``total_amount > 0`` but are not paid by any
        definition in the codebase (``OrderStatus.paid_statuses()`` nor
        ``Order.paid``), so they must not be counted as paid orders.
        """
        from tests.fixtures.random_objects import create_order

        await create_order(
            save_fixture,
            customer=customer,
            status=OrderStatus.void,
            subtotal_amount=1000,
        )

        repository = OrganizationRepository.from_session(session)
        count = await repository.count_paid_orders_by_organization(organization.id)
        assert count == 0

        result = await organization_service.check_can_delete(session, organization)

        assert result.can_delete_immediately is True
        assert result.blocked_reasons == []

    async def test_not_blocked_with_draft_orders(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        """A draft (never-finalized) order does not block self-serve deletion."""
        from tests.fixtures.random_objects import create_order

        await create_order(
            save_fixture,
            customer=customer,
            status=OrderStatus.draft,
            subtotal_amount=1000,
        )

        repository = OrganizationRepository.from_session(session)
        count = await repository.count_paid_orders_by_organization(organization.id)
        assert count == 0

        result = await organization_service.check_can_delete(session, organization)

        assert result.can_delete_immediately is True
        assert result.blocked_reasons == []

    async def test_blocked_with_pending_orders(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        """A pending (in-flight) order still blocks self-serve deletion.

        A pending payment can settle to paid later; soft-deleting the org first
        would orphan that payment, so pending orders must remain counted.
        """
        from tests.fixtures.random_objects import create_order

        await create_order(
            save_fixture,
            customer=customer,
            status=OrderStatus.pending,
            subtotal_amount=1000,
        )

        repository = OrganizationRepository.from_session(session)
        count = await repository.count_paid_orders_by_organization(organization.id)
        assert count == 1

        result = await organization_service.check_can_delete(session, organization)

        assert result.can_delete_immediately is False
        assert "has_orders" in [r.value for r in result.blocked_reasons]

    async def test_blocked_with_refunded_orders(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        """A fully refunded order still blocks self-serve deletion.

        A refunded order is a real payment that happened (and can still be
        disputed), so it is conservatively counted, consistent with the broad
        ``Order.paid`` definition.
        """
        from tests.fixtures.random_objects import create_order

        await create_order(
            save_fixture,
            customer=customer,
            status=OrderStatus.refunded,
            subtotal_amount=1000,
        )

        repository = OrganizationRepository.from_session(session)
        count = await repository.count_paid_orders_by_organization(organization.id)
        assert count == 1

        result = await organization_service.check_can_delete(session, organization)

        assert result.can_delete_immediately is False
        assert "has_orders" in [r.value for r in result.blocked_reasons]

    async def test_blocked_with_paid_and_void_orders(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        """A single paid order blocks deletion even when void orders are present."""
        from tests.fixtures.random_objects import create_order

        await create_order(
            save_fixture,
            customer=customer,
            status=OrderStatus.void,
            subtotal_amount=1000,
        )
        await create_order(
            save_fixture,
            customer=customer,
            status=OrderStatus.paid,
            subtotal_amount=1000,
        )

        repository = OrganizationRepository.from_session(session)
        count = await repository.count_paid_orders_by_organization(organization.id)
        assert count == 1

        result = await organization_service.check_can_delete(session, organization)

        assert result.can_delete_immediately is False
        assert "has_orders" in [r.value for r in result.blocked_reasons]

    @pytest.mark.parametrize(
        "discount_type", [None, DiscountType.fixed, DiscountType.percentage]
    )
    async def test_blocked_with_paid_active_subscriptions(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
        discount_type: DiscountType | None,
    ) -> None:
        """Organization with paid active subscriptions cannot be immediately deleted."""
        discount: Discount | None = None
        if discount_type == DiscountType.fixed:
            discount = await create_discount(
                save_fixture,
                organization=organization,
                type=DiscountType.fixed,
                amounts={"usd": 100},
                duration=DiscountDuration.forever,
            )
        elif discount_type == DiscountType.percentage:
            discount = await create_discount(
                save_fixture,
                organization=organization,
                type=DiscountType.percentage,
                basis_points=5000,
                duration=DiscountDuration.forever,
            )
        await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
            discount=discount,
        )

        result = await organization_service.check_can_delete(session, organization)

        assert result.can_delete_immediately is False
        assert "has_active_subscriptions" in [r.value for r in result.blocked_reasons]

    async def test_not_blocked_with_free_active_subscriptions(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        """Organization with only free active subscriptions can be deleted."""
        from polar.models.subscription import SubscriptionStatus
        from tests.fixtures.random_objects import create_product, create_subscription

        free_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(None, "usd")],
        )
        await create_subscription(
            save_fixture,
            product=free_product,
            customer=customer,
            status=SubscriptionStatus.active,
        )

        result = await organization_service.check_can_delete(session, organization)

        assert result.can_delete_immediately is True
        assert result.blocked_reasons == []

    async def test_not_blocked_with_forever_discounted_free_subscriptions(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        """Organization with subscriptions made free by a forever discount can be deleted."""
        from polar.models.discount import DiscountDuration, DiscountType
        from polar.models.subscription import SubscriptionStatus
        from tests.fixtures.random_objects import create_discount, create_subscription

        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=10000,
            duration=DiscountDuration.forever,
            organization=organization,
        )
        await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
            discount=discount,
        )

        result = await organization_service.check_can_delete(session, organization)

        assert result.can_delete_immediately is True
        assert result.blocked_reasons == []

    async def test_blocked_with_non_forever_discounted_free_subscriptions(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        """Subscription with a 100% off once discount still blocks deletion."""
        from polar.models.discount import DiscountDuration, DiscountType
        from polar.models.subscription import SubscriptionStatus
        from tests.fixtures.random_objects import create_discount, create_subscription

        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=10000,
            duration=DiscountDuration.once,
            organization=organization,
        )
        await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
            discount=discount,
        )

        result = await organization_service.check_can_delete(session, organization)

        assert result.can_delete_immediately is False
        assert "has_active_subscriptions" in [r.value for r in result.blocked_reasons]

    async def test_not_blocked_with_canceled_subscriptions(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        """Organization with canceled subscriptions can be deleted."""
        from polar.models.subscription import SubscriptionStatus
        from tests.fixtures.random_objects import create_subscription

        await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.canceled,
        )

        result = await organization_service.check_can_delete(session, organization)

        assert result.can_delete_immediately is True
        assert result.blocked_reasons == []


@pytest.mark.anyio
class TestRequestDeletion:
    @pytest.mark.auth
    async def test_immediate_deletion_no_activity(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
    ) -> None:
        """Organization with no activity is immediately deleted."""
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.request_deletion(
            session, auth_subject, organization
        )

        assert result.can_delete_immediately is True
        assert organization.deleted_at is not None
        # No job should be enqueued for immediate deletion
        enqueue_job_mock.assert_not_called()

    @pytest.mark.auth
    async def test_blocked_creates_support_ticket(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        customer: Customer,
    ) -> None:
        """Organization with orders creates support ticket."""
        await create_order(save_fixture, customer=customer)

        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.request_deletion(
            session, auth_subject, organization
        )

        assert result.can_delete_immediately is False
        assert organization.deleted_at is None
        enqueue_job_mock.assert_called_once_with(
            "organization.deletion_requested",
            organization_id=organization.id,
            user_id=auth_subject.subject.id,
            blocked_reasons=["has_orders"],
        )

    @pytest.mark.auth
    async def test_with_account_deletes_payout_account(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        account: Account,
        user: User,
    ) -> None:
        """Organization with account deletes payout account first."""
        await create_payout_account(
            save_fixture, organization, user, type=PayoutAccountType.stripe
        )
        payout_account_delete_mock = mocker.patch(
            "polar.organization.service.payout_account_service.unlink_and_maybe_delete",
            return_value=None,
        )

        result = await organization_service.request_deletion(
            session, auth_subject, organization
        )

        assert result.can_delete_immediately is True
        assert organization.deleted_at is not None
        payout_account_delete_mock.assert_called_once()

    @pytest.mark.auth
    async def test_payout_account_deletion_failure_creates_ticket(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user: User,
    ) -> None:
        """Payout account deletion failure creates support ticket."""
        await create_payout_account(
            save_fixture, organization, user, type=PayoutAccountType.stripe
        )
        mocker.patch(
            "polar.organization.service.payout_account_service.unlink_and_maybe_delete",
            side_effect=Exception("Stripe API error"),
        )

        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.request_deletion(
            session, auth_subject, organization
        )

        assert result.can_delete_immediately is False
        assert "stripe_account_deletion_failed" in [
            r.value for r in result.blocked_reasons
        ]
        assert organization.deleted_at is None
        enqueue_job_mock.assert_called_once()


@pytest.mark.anyio
class TestSoftDeleteOrganization:
    async def test_enqueues_polar_self_customer_deletion(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        enqueue_delete_customer_mock = mocker.patch(
            "polar.organization.service.polar_self_service.enqueue_delete_customer"
        )

        await organization_service.soft_delete_organization(session, organization)

        enqueue_delete_customer_mock.assert_called_once_with(
            organization_id=organization.id
        )

    async def test_closes_open_appeal_case(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
    ) -> None:
        mocker.patch("polar.organization.service.polar_self_service")
        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.FAIL,
            risk_score=90.0,
            violated_sections=[],
            reason="Automated review denied.",
            model_used="test",
            appeal_submitted_at=datetime.now(UTC),
            appeal_reason="Please reconsider.",
            appeal_reviewed_at=datetime.now(UTC),
            appeal_decision=OrganizationReview.AppealDecision.REJECTED,
        )
        await save_fixture(review)
        case = await appeal_case_service.request_human_review(
            session,
            review,
            reason="Here is the additional context for the review.",
            requested_by_user=user,
            organization=organization,
        )

        await organization_service.soft_delete_organization(session, organization)

        message_repository = SupportCaseMessageRepository.from_session(session)
        assert await message_repository.is_open(case.id) is False

    async def test_leaves_dispute_case_open(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        # Disputes are live financial matters — they must outlive the merchant
        # deleting their account.
        mocker.patch("polar.organization.service.polar_self_service")
        order = await create_order(save_fixture, customer=customer, product=product)
        payment = await create_payment(save_fixture, organization, order=order)
        dispute = await create_dispute(save_fixture, order, payment)
        case = await dispute_case_service.open_case(
            session, dispute, organization=organization
        )
        assert case.organization_id == organization.id

        await organization_service.soft_delete_organization(session, organization)

        message_repository = SupportCaseMessageRepository.from_session(session)
        assert await message_repository.is_open(case.id) is True

    async def test_anonymizes_pii_and_releases_slug(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        original_slug = organization.slug
        organization.name = "Test Organization"
        organization.email = "test@example.com"
        organization.website = "https://test.com"
        organization.bio = "Test bio"
        organization.avatar_url = "https://example.com/avatar.png"
        await save_fixture(organization)

        result = await organization_service.soft_delete_organization(
            session, organization, release_slug=True
        )

        # The live slug should no longer be the original, freeing it for reuse.
        assert result.slug != original_slug

        # The original slug is archived in slug_history.
        assert len(result.slug_history) == 1
        assert result.slug_history[0]["slug"] == original_slug
        assert "deleted_at" in result.slug_history[0]

        # PII should be anonymized
        assert result.name != "Test Organization"
        assert result.email != "test@example.com"
        assert result.website != "https://test.com"
        assert result.bio != "Test bio"

        # Avatar should be set to Polar logo
        assert result.avatar_url is not None
        assert "avatars.githubusercontent.com" in result.avatar_url

        # Should be soft deleted
        assert result.deleted_at is not None

    async def test_releases_slug_for_reuse(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        original_slug = organization.slug
        await organization_service.soft_delete_organization(
            session, organization, release_slug=True
        )
        await session.flush()

        repository = OrganizationRepository.from_session(session)
        # Original slug is now free — slug_exists (which still inspects
        # soft-deleted rows defensively) reports it as available.
        assert original_slug is not None
        assert await repository.slug_exists(original_slug) is False

    async def test_appends_to_existing_slug_history(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        previous_entry = {
            "slug": "previous-slug",
            "deleted_at": "2026-01-01T00:00:00+00:00",
        }
        organization.slug_history = [previous_entry]
        await save_fixture(organization)

        result = await organization_service.soft_delete_organization(
            session, organization, release_slug=True
        )

        assert len(result.slug_history) == 2
        assert result.slug_history[0] == previous_entry
        assert result.slug_history[1]["slug"] != previous_entry["slug"]

    async def test_clears_details_and_socials(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Soft delete clears details and socials."""
        organization.details = {"about": "Test company"}
        organization.socials = [
            {"platform": "twitter", "url": "https://twitter.com/test"}
        ]
        await save_fixture(organization)

        result = await organization_service.soft_delete_organization(
            session, organization
        )

        assert result.details == {}
        assert result.socials == []

    async def test_scrubs_slug_without_releasing(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Backoffice/erasure deletions scrub the slug as PII rather than
        # archiving it for reuse, leaving no recoverable trace of the original.
        mocker.patch("polar.organization.service.polar_self_service")
        original_slug = organization.slug

        result = await organization_service.soft_delete_organization(
            session, organization
        )

        assert result.slug != original_slug
        assert original_slug is not None
        assert result.slug is not None
        assert original_slug not in result.slug
        assert result.slug_history == []

    async def test_releases_verified_domains(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        await save_fixture(
            OrganizationDomain(
                organization=organization, domain="example.com", verified_at=utc_now()
            )
        )

        await organization_service.soft_delete_organization(session, organization)

        await save_fixture(
            OrganizationDomain(
                organization=organization_second,
                domain="example.com",
                verified_at=utc_now(),
            )
        )

    async def test_unregisters_payment_method_domains(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        mocker.patch("polar.organization.service.polar_self_service")
        organization.embed_hosts = ["acme.com"]
        await save_fixture(organization)
        await save_fixture(
            OrganizationDomain(
                organization=organization, domain="acme.com", verified_at=utc_now()
            )
        )
        enqueue_job_mock = mocker.patch("polar.organization_domain.service.enqueue_job")

        await organization_service.soft_delete_organization(session, organization)

        enqueue_job_mock.assert_called_once_with(
            "organization_domain.unregister_payment_method_domains",
            domains=["acme.com"],
        )


@pytest.mark.anyio
class TestUpdateFeatureSettings:
    async def test_non_updatable_flag_ignored(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {}
        await save_fixture(organization)

        result = await organization_service.update(
            session,
            organization,
            OrganizationUpdate.model_validate(
                {"feature_settings": {"off_session_charges_enabled": True}}
            ),
        )

        assert "off_session_charges_enabled" not in result.feature_settings

    async def test_non_updatable_flag_preserved(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {"preview_access_enabled": True}
        await save_fixture(organization)

        result = await organization_service.update(
            session,
            organization,
            OrganizationUpdate.model_validate(
                {
                    "feature_settings": {
                        "preview_access_enabled": False,
                        "checkout_localization_enabled": True,
                    }
                }
            ),
        )

        assert result.feature_settings["preview_access_enabled"] is True
        assert result.feature_settings["checkout_localization_enabled"] is True

    async def test_overview_metrics_updated(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {"checkout_localization_enabled": True}
        await save_fixture(organization)

        result = await organization_service.update(
            session,
            organization,
            OrganizationUpdate.model_validate(
                {"feature_settings": {"overview_metrics": ["revenue", "orders"]}}
            ),
        )

        assert result.feature_settings["overview_metrics"] == ["revenue", "orders"]
        assert result.feature_settings["checkout_localization_enabled"] is True


@pytest.mark.anyio
class TestResetProrationBehavior:
    async def test_cant_set_without_feature_flag(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {
            **organization.feature_settings,
            "reset_proration_behavior_enabled": False,
        }
        await save_fixture(organization)

        with pytest.raises(PolarRequestValidationError):
            await organization_service.update(
                session,
                organization,
                OrganizationUpdate(
                    subscription_settings=OrganizationSubscriptionSettings(
                        allow_multiple_subscriptions=False,
                        proration_behavior=SubscriptionProrationBehavior.reset,
                        benefit_revocation_grace_period=0,
                        prevent_trial_abuse=False,
                        allow_customer_updates=True,
                    ),
                ),
            )

    async def test_can_set_with_feature_flag(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {
            **organization.feature_settings,
            "reset_proration_behavior_enabled": True,
        }
        await save_fixture(organization)

        result = await organization_service.update(
            session,
            organization,
            OrganizationUpdate(
                subscription_settings=OrganizationSubscriptionSettings(
                    allow_multiple_subscriptions=False,
                    proration_behavior=SubscriptionProrationBehavior.reset,
                    benefit_revocation_grace_period=0,
                    prevent_trial_abuse=False,
                    allow_customer_updates=True,
                ),
            ),
        )

        assert (
            result.subscription_settings["proration_behavior"]
            == SubscriptionProrationBehavior.reset
        )


@pytest.mark.anyio
class TestSetOrganizationOffboarding:
    async def test_from_review(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW

        result = await organization_service.set_organization_offboarding(
            session, organization
        )

        assert result.status == OrganizationStatus.OFFBOARDING
        assert result.status_updated_at is not None

    async def test_from_denied(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.DENIED

        result = await organization_service.set_organization_offboarding(
            session, organization
        )

        assert result.status == OrganizationStatus.OFFBOARDING
        assert result.status_updated_at is not None

    @pytest.mark.parametrize(
        "status",
        [
            OrganizationStatus.SNOOZED,
            OrganizationStatus.ACTIVE,
            OrganizationStatus.CREATED,
        ],
    )
    async def test_from_invalid_status_raises(
        self,
        status: OrganizationStatus,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = status

        with pytest.raises(Exception, match="Only organizations under review"):
            await organization_service.set_organization_offboarding(
                session, organization
            )

    async def test_with_reason_appends_internal_notes(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        organization.internal_notes = None

        result = await organization_service.set_organization_offboarding(
            session, organization, reason="Requested by merchant"
        )

        assert result.status == OrganizationStatus.OFFBOARDING
        notes = await _notes(session, result)
        assert "Requested by merchant" in notes

    async def test_enqueues_cancel_pending_payouts(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.set_organization_offboarding(session, organization)

        enqueue_job_mock.assert_any_call(
            "payout.cancel_account_payouts",
            account_id=organization.account_id,
        )


@pytest.mark.anyio
class TestSetOrganizationOffboarded:
    async def test_from_offboarding(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.OFFBOARDING
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.set_organization_offboarded(
            session, organization
        )

        assert result.status == OrganizationStatus.OFFBOARDED
        assert result.status_updated_at is not None
        notes = await _notes(session, result)
        assert "Manually offboarded" in notes
        enqueue_job_mock.assert_called_once_with(
            "organization.offboarded", organization_id=organization.id
        )

    @pytest.mark.parametrize(
        "status",
        [
            OrganizationStatus.REVIEW,
            OrganizationStatus.SNOOZED,
            OrganizationStatus.ACTIVE,
            OrganizationStatus.DENIED,
            OrganizationStatus.CREATED,
            OrganizationStatus.OFFBOARDED,
        ],
    )
    async def test_from_non_offboarding_raises(
        self,
        status: OrganizationStatus,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = status

        with pytest.raises(Exception, match="Only organizations that are offboarding"):
            await organization_service.set_organization_offboarded(
                session, organization
            )


@pytest.mark.anyio
class TestSnoozeOrganization:
    async def test_from_review(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        organization.snooze_count = 0

        result = await organization_service.snooze_organization(
            session, organization, days=7, snooze_type=SnoozeType.NEXT_SALE
        )

        assert result.status == OrganizationStatus.SNOOZED
        assert result.snooze_count == 1
        assert result.status_updated_at is not None
        assert result.snoozed_until is not None
        assert result.snooze_type == SnoozeType.NEXT_SALE

    async def test_time_based_sets_deadline(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        organization.snooze_count = 0

        before = datetime.now(UTC)
        result = await organization_service.snooze_organization(
            session, organization, days=5, snooze_type=SnoozeType.TIME_BASED
        )
        after = datetime.now(UTC)

        assert result.snooze_type == SnoozeType.TIME_BASED
        assert result.snoozed_until is not None
        assert before + timedelta(days=5) <= result.snoozed_until
        assert result.snoozed_until <= after + timedelta(days=5)

    async def test_increments_snooze_count(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        organization.snooze_count = 3

        result = await organization_service.snooze_organization(
            session, organization, days=7, snooze_type=SnoozeType.NEXT_SALE
        )

        assert result.snooze_count == 4

    async def test_from_non_review_raises(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.ACTIVE

        with pytest.raises(Exception, match="Only organizations under review"):
            await organization_service.snooze_organization(
                session, organization, days=7, snooze_type=SnoozeType.NEXT_SALE
            )

    async def test_invalid_days_raises(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW

        with pytest.raises(Exception, match="Snooze duration must be"):
            await organization_service.snooze_organization(
                session, organization, days=0, snooze_type=SnoozeType.NEXT_SALE
            )

    async def test_with_reason_appends_internal_notes(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        organization.snooze_count = 0
        organization.internal_notes = None

        result = await organization_service.snooze_organization(
            session,
            organization,
            days=7,
            snooze_type=SnoozeType.NEXT_SALE,
            reason="Merchant not responding",
        )

        notes = await _notes(session, result)
        assert "Merchant not responding" in notes
        assert "snoozed (#1)" in notes

    async def test_appends_to_existing_notes(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        organization.snooze_count = 0
        organization.internal_notes = "Previous note"

        result = await organization_service.snooze_organization(
            session, organization, days=7, snooze_type=SnoozeType.NEXT_SALE
        )

        notes = await _notes(session, result)
        assert result.internal_notes == "Previous note"
        assert "snoozed (#1)" in notes


@pytest.mark.anyio
class TestUnsnoozeOrganization:
    async def test_from_snoozed(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.SNOOZED
        organization.snoozed_until = datetime.now(UTC) + timedelta(days=7)
        organization.snooze_type = SnoozeType.NEXT_SALE
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.unsnooze_organization(session, organization)

        assert result.status == OrganizationStatus.REVIEW
        assert result.status_updated_at is not None
        assert result.snoozed_until is None
        assert result.snooze_type is None
        enqueue_job_mock.assert_called_once_with(
            "organization.under_review", organization_id=organization.id
        )

    async def test_from_non_snoozed_raises(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW

        with pytest.raises(Exception, match="Only snoozed organizations"):
            await organization_service.unsnooze_organization(session, organization)


@pytest.mark.anyio
class TestUnsnoozeExpiredOrganizations:
    async def test_expired_time_based_transitions(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.SNOOZED
        organization.snoozed_until = datetime.now(UTC) - timedelta(hours=1)
        organization.snooze_type = SnoozeType.TIME_BASED
        await save_fixture(organization)
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.unsnooze_expired_organizations(session)

        assert len(result) == 1
        assert result[0].id == organization.id
        assert result[0].status == OrganizationStatus.REVIEW
        assert result[0].snoozed_until is None
        assert result[0].snooze_type is None
        enqueue_job_mock.assert_called_once_with(
            "organization.under_review", organization_id=organization.id
        )

    async def test_future_deadline_skipped(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.SNOOZED
        organization.snoozed_until = datetime.now(UTC) + timedelta(days=1)
        organization.snooze_type = SnoozeType.TIME_BASED
        await save_fixture(organization)

        result = await organization_service.unsnooze_expired_organizations(session)

        assert result == []
        assert organization.status == OrganizationStatus.SNOOZED

    async def test_next_sale_snooze_skipped(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        # NEXT_SALE snoozes are handled by check_review_threshold, not the cron.
        organization.status = OrganizationStatus.SNOOZED
        organization.snoozed_until = datetime.now(UTC) - timedelta(hours=1)
        organization.snooze_type = SnoozeType.NEXT_SALE
        await save_fixture(organization)

        result = await organization_service.unsnooze_expired_organizations(session)

        assert result == []
        assert organization.status == OrganizationStatus.SNOOZED

    async def test_status_changed_concurrently_is_skipped(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # Simulate the race: the candidate query returns an org whose status
        # has flipped to ACTIVE between SELECT and UPDATE. The guard must
        # skip without raising InvalidStatusTransitionError.
        organization.status = OrganizationStatus.ACTIVE
        mocker.patch.object(
            OrganizationRepository,
            "get_expired_time_based_snoozes",
            return_value=[organization],
        )
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.unsnooze_expired_organizations(session)

        assert result == []
        assert organization.status == OrganizationStatus.ACTIVE
        enqueue_job_mock.assert_not_called()


@pytest.mark.anyio
class TestOffboardExpiredOrganizations:
    async def _make_offboarding(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        *,
        status_updated_days_ago: int,
    ) -> None:
        organization.status = OrganizationStatus.OFFBOARDING
        organization.status_updated_at = datetime.now(UTC) - timedelta(
            days=status_updated_days_ago
        )
        await save_fixture(organization)

    async def test_past_status_floor_enqueues(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        await self._make_offboarding(
            save_fixture, organization, status_updated_days_ago=121
        )
        await create_order(
            save_fixture,
            customer=customer,
            status=OrderStatus.paid,
            created_at=datetime.now(UTC) - timedelta(days=10),
        )
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.offboard_expired_organizations(session)

        assert len(result) == 1
        assert result[0].id == organization.id
        assert result[0].status == OrganizationStatus.OFFBOARDING
        enqueue_job_mock.assert_called_once_with(
            "organization.offboard_expired_one",
            organization_id=organization.id,
        )

    async def test_recent_offboarding_not_enqueued(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        await self._make_offboarding(
            save_fixture, organization, status_updated_days_ago=4
        )
        await create_order(
            save_fixture,
            customer=customer,
            status=OrderStatus.paid,
            created_at=datetime.now(UTC) - timedelta(days=149),
        )
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.offboard_expired_organizations(session)

        assert result == []
        assert organization.status == OrganizationStatus.OFFBOARDING
        enqueue_job_mock.assert_not_called()

    async def test_recent_offboarding_no_orders_not_enqueued(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await self._make_offboarding(
            save_fixture, organization, status_updated_days_ago=10
        )

        result = await organization_service.offboard_expired_organizations(session)

        assert result == []
        assert organization.status == OrganizationStatus.OFFBOARDING


@pytest.mark.anyio
class TestCompleteExpiredOffboarding:
    async def _make_offboarding(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        *,
        status_updated_days_ago: int,
    ) -> None:
        organization.status = OrganizationStatus.OFFBOARDING
        organization.status_updated_at = datetime.now(UTC) - timedelta(
            days=status_updated_days_ago
        )
        await save_fixture(organization)

    async def test_both_anchors_old_transitions(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        await self._make_offboarding(
            save_fixture, organization, status_updated_days_ago=121
        )
        await create_order(
            save_fixture,
            customer=customer,
            status=OrderStatus.paid,
            created_at=datetime.now(UTC) - timedelta(days=121),
        )
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.complete_expired_offboarding(
            session, organization.id
        )

        assert result is not None
        assert result.status == OrganizationStatus.OFFBOARDED
        enqueue_job_mock.assert_called_once_with(
            "organization.offboarded", organization_id=organization.id
        )

    async def test_old_paid_order_but_recent_offboarding_skipped(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        await self._make_offboarding(
            save_fixture, organization, status_updated_days_ago=4
        )
        await create_order(
            save_fixture,
            customer=customer,
            status=OrderStatus.paid,
            created_at=datetime.now(UTC) - timedelta(days=149),
        )

        result = await organization_service.complete_expired_offboarding(
            session, organization.id
        )

        assert result is None
        assert organization.status == OrganizationStatus.OFFBOARDING

    async def test_recent_paid_order_skipped(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        await self._make_offboarding(
            save_fixture, organization, status_updated_days_ago=200
        )
        await create_order(
            save_fixture,
            customer=customer,
            status=OrderStatus.paid,
            created_at=datetime.now(UTC) - timedelta(days=10),
        )

        result = await organization_service.complete_expired_offboarding(
            session, organization.id
        )

        assert result is None
        assert organization.status == OrganizationStatus.OFFBOARDING

    async def test_partially_refunded_recent_order_skipped(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        await self._make_offboarding(
            save_fixture, organization, status_updated_days_ago=200
        )
        await create_order(
            save_fixture,
            customer=customer,
            status=OrderStatus.partially_refunded,
            created_at=datetime.now(UTC) - timedelta(days=10),
        )

        result = await organization_service.complete_expired_offboarding(
            session, organization.id
        )

        assert result is None
        assert organization.status == OrganizationStatus.OFFBOARDING

    async def test_fully_refunded_order_falls_back_to_status_updated_at(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        await self._make_offboarding(
            save_fixture, organization, status_updated_days_ago=121
        )
        await create_order(
            save_fixture,
            customer=customer,
            status=OrderStatus.refunded,
            created_at=datetime.now(UTC) - timedelta(days=1),
        )
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.complete_expired_offboarding(
            session, organization.id
        )

        assert result is not None
        assert result.status == OrganizationStatus.OFFBOARDED
        enqueue_job_mock.assert_called_once_with(
            "organization.offboarded", organization_id=organization.id
        )

    async def test_no_orders_uses_status_updated_at(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await self._make_offboarding(
            save_fixture, organization, status_updated_days_ago=121
        )
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.complete_expired_offboarding(
            session, organization.id
        )

        assert result is not None
        assert result.status == OrganizationStatus.OFFBOARDED
        enqueue_job_mock.assert_called_once_with(
            "organization.offboarded", organization_id=organization.id
        )

    async def test_old_offboarding_recent_paid_order_skipped(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        await self._make_offboarding(
            save_fixture, organization, status_updated_days_ago=200
        )
        await create_order(
            save_fixture,
            customer=customer,
            status=OrderStatus.paid,
            created_at=datetime.now(UTC) - timedelta(days=4),
        )

        result = await organization_service.complete_expired_offboarding(
            session, organization.id
        )

        assert result is None
        assert organization.status == OrganizationStatus.OFFBOARDING

    async def test_not_offboarding_is_noop(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        result = await organization_service.complete_expired_offboarding(
            session, organization.id
        )

        assert result is None
        assert organization.status != OrganizationStatus.OFFBOARDED


@pytest.mark.anyio
class TestSetPayoutAccount:
    @pytest.mark.auth
    async def test_set_payout_account_on_organization(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        user: User,
    ) -> None:
        """Successfully sets the payout account on an organization."""
        payout_account = await create_payout_account(
            save_fixture, organization, user, type=PayoutAccountType.stripe
        )
        # Unlink from org first
        organization.payout_account = None
        await save_fixture(organization)

        updated_org = await organization_service.set_payout_account(
            session, organization, payout_account
        )

        assert updated_org.payout_account_id == payout_account.id

    @pytest.mark.auth
    async def test_rejects_account_linked_to_another_organization(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        user: User,
    ) -> None:
        payout_account = await create_payout_account(
            save_fixture, organization, user, type=PayoutAccountType.stripe
        )

        other_organization = await create_organization(
            save_fixture, await create_account(save_fixture, user)
        )

        with pytest.raises(PayoutAccountAlreadyLinked):
            await organization_service.set_payout_account(
                session, other_organization, payout_account
            )

    @pytest.mark.auth
    async def test_enqueues_website_sync(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        user: User,
    ) -> None:
        payout_account = await create_payout_account(
            save_fixture, organization, user, type=PayoutAccountType.stripe
        )
        organization.payout_account = None
        await save_fixture(organization)

        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.set_payout_account(
            session, organization, payout_account
        )

        enqueue_job_mock.assert_any_call(
            "organization.sync_payout_account_website",
            organization_id=organization.id,
        )

    @pytest.mark.auth
    async def test_activates_when_all_gates_pass(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        user: User,
    ) -> None:
        organization.status = OrganizationStatus.CREATED
        organization.details_submitted_at = datetime(2026, 5, 4, 12, 0, tzinfo=UTC)
        organization.details = {
            "product_description": "Subscription SaaS for software teams."
        }
        await save_fixture(organization)

        user.identity_verification_status = IdentityVerificationStatus.verified
        await save_fixture(user)

        review = OrganizationReview(
            organization_id=organization.id,
            verdict=OrganizationReview.Verdict.PASS,
            risk_score=10.0,
            violated_sections=[],
            reason="Clean",
            model_used="test",
        )
        session.add(review)
        await session.flush()

        payout_account = await create_payout_account(
            save_fixture, organization, user, type=PayoutAccountType.stripe
        )
        organization.payout_account = None
        await save_fixture(organization)

        updated_org = await organization_service.set_payout_account(
            session, organization, payout_account
        )

        assert updated_org.payout_account_id == payout_account.id
        assert updated_org.status == OrganizationStatus.ACTIVE

    @pytest.mark.auth
    async def test_swap_cancels_held_payouts(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        user: User,
    ) -> None:
        old_payout_account = await create_payout_account(
            save_fixture, organization, user, type=PayoutAccountType.stripe
        )
        new_payout_account = await create_payout_account(
            save_fixture, organization, user, type=PayoutAccountType.stripe
        )
        # create_payout_account links the org to whichever account it just
        # created, so pin the "previous" account back to the old one.
        organization.payout_account = old_payout_account
        await save_fixture(organization)

        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.set_payout_account(
            session, organization, new_payout_account
        )

        enqueue_job_mock.assert_any_call(
            "payout.cancel_held_payouts",
            account_id=organization.account_id,
            payout_account_id=old_payout_account.id,
        )

    @pytest.mark.auth
    async def test_no_swap_does_not_cancel(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        user: User,
    ) -> None:
        payout_account = await create_payout_account(
            save_fixture, organization, user, type=PayoutAccountType.stripe
        )
        organization.payout_account = payout_account
        await save_fixture(organization)

        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")

        await organization_service.set_payout_account(
            session, organization, payout_account
        )

        cancel_calls = [
            c
            for c in enqueue_job_mock.call_args_list
            if c.args and c.args[0] == "payout.cancel_held_payouts"
        ]
        assert cancel_calls == []


class TestLegacyOrganizationStatus:
    @pytest.mark.parametrize("status", list(OrganizationStatus))
    def test_from_status_covers_every_status(self, status: OrganizationStatus) -> None:
        # Every status must map to a legacy value — a missing entry would 500
        # when serializing the org through the public schema.
        assert isinstance(
            LegacyOrganizationStatus.from_status(status), LegacyOrganizationStatus
        )

    def test_offboarded_maps_to_denied(self) -> None:
        assert (
            LegacyOrganizationStatus.from_status(OrganizationStatus.OFFBOARDED)
            == LegacyOrganizationStatus.DENIED
        )


@pytest.mark.anyio
class TestStatusTransitions:
    """Tests for the organization status transition rules enforced in
    Organization.set_status()."""

    @pytest.mark.parametrize(
        "current",
        [
            OrganizationStatus.CREATED,
            OrganizationStatus.REVIEW,
            OrganizationStatus.SNOOZED,
            OrganizationStatus.ACTIVE,
            OrganizationStatus.DENIED,
            OrganizationStatus.OFFBOARDING,
            OrganizationStatus.OFFBOARDED,
        ],
    )
    async def test_every_status_can_go_to_blocked(
        self,
        current: OrganizationStatus,
        organization: Organization,
    ) -> None:
        organization.status = current
        organization.set_status(OrganizationStatus.BLOCKED)
        assert organization.status == OrganizationStatus.BLOCKED

    async def test_offboarding_can_go_to_offboarded(
        self,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.OFFBOARDING
        organization.set_status(OrganizationStatus.OFFBOARDED)
        assert organization.status == OrganizationStatus.OFFBOARDED
        assert (
            organization.capabilities
            == STATUS_CAPABILITIES[OrganizationStatus.OFFBOARDED]
        )

    async def test_offboarded_enables_payout_blocks_payments(
        self,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.OFFBOARDING
        organization.set_status(OrganizationStatus.OFFBOARDED)
        assert organization.can_payout is True
        assert organization.can_accept_payments is False
        assert organization.can_renew_subscriptions is False
        assert organization.can_refund is False

    @pytest.mark.parametrize(
        "target",
        [
            OrganizationStatus.ACTIVE,
            OrganizationStatus.REVIEW,
            OrganizationStatus.DENIED,
            OrganizationStatus.OFFBOARDING,
        ],
    )
    async def test_offboarded_is_terminal_except_blocked(
        self,
        target: OrganizationStatus,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.OFFBOARDED
        with pytest.raises(InvalidStatusTransitionError):
            organization.set_status(target)

    async def test_review_can_go_to_offboarding(
        self,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        organization.set_status(OrganizationStatus.OFFBOARDING)
        assert organization.status == OrganizationStatus.OFFBOARDING

    async def test_offboarding_can_go_to_denied(
        self,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.OFFBOARDING
        organization.set_status(OrganizationStatus.DENIED)
        assert organization.status == OrganizationStatus.DENIED

    async def test_offboarding_can_go_to_review(
        self,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.OFFBOARDING
        organization.set_status(OrganizationStatus.REVIEW)
        assert organization.status == OrganizationStatus.REVIEW

    async def test_denied_can_go_to_offboarding(
        self,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.DENIED
        organization.set_status(OrganizationStatus.OFFBOARDING)
        assert organization.status == OrganizationStatus.OFFBOARDING

    @pytest.mark.parametrize(
        "current",
        [
            OrganizationStatus.CREATED,
            OrganizationStatus.SNOOZED,
            OrganizationStatus.ACTIVE,
            OrganizationStatus.BLOCKED,
        ],
    )
    async def test_only_review_or_denied_can_go_to_offboarding(
        self,
        current: OrganizationStatus,
        organization: Organization,
    ) -> None:
        organization.status = current
        with pytest.raises(InvalidStatusTransitionError):
            organization.set_status(OrganizationStatus.OFFBOARDING)

    @pytest.mark.parametrize(
        ("current", "expected_note_fragment"),
        [
            (OrganizationStatus.DENIED, "reactivated from denied"),
            (OrganizationStatus.BLOCKED, "unblocked"),
        ],
    )
    async def test_reactivation_without_gates_reverts_to_created(
        self,
        current: OrganizationStatus,
        expected_note_fragment: str,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
        backoffice_user: BackofficeUser,
    ) -> None:
        organization.status = current
        organization.initially_reviewed_at = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
        mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.backoffice_approve(
            session,
            organization,
            15000,
            reason="Merchant provided additional docs",
            staff_user=backoffice_user,
        )

        assert result.status == OrganizationStatus.CREATED
        notes = await _notes(session, result)
        assert expected_note_fragment in notes
        assert "Merchant provided additional docs" in notes
        assert "pending Stripe Identity" in notes

    async def test_internal_note_overrides_default_note_and_omits_reason(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
        backoffice_user: BackofficeUser,
    ) -> None:
        organization.status = OrganizationStatus.DENIED
        organization.initially_reviewed_at = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
        mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.backoffice_approve(
            session,
            organization,
            reason="Lives on the support case, not the note",
            internal_note="Appeal approved — see support case.",
            staff_user=backoffice_user,
        )

        notes = await _notes(session, result)
        assert "Appeal approved — see support case." in notes
        # The default reactivation wording and the reason are both dropped.
        assert "reactivated from denied" not in notes
        assert "Lives on the support case" not in notes

    @pytest.mark.parametrize(
        "current",
        [OrganizationStatus.DENIED, OrganizationStatus.BLOCKED],
    )
    async def test_reactivation_with_gates_met_activates(
        self,
        current: OrganizationStatus,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
        backoffice_user: BackofficeUser,
    ) -> None:
        organization.status = current
        organization.initially_reviewed_at = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
        organization.details_submitted_at = datetime.now(UTC)
        organization.details = {"about": "Test"}
        await save_fixture(organization)

        user.identity_verification_status = IdentityVerificationStatus.verified
        await save_fixture(user)
        await save_fixture(
            UserOrganization(
                user_id=user.id,
                organization_id=organization.id,
                role=OrganizationRole.owner,
            )
        )

        await create_payout_account(save_fixture, organization, user)

        mocker.patch("polar.organization.service.enqueue_job")

        result = await organization_service.backoffice_approve(
            session,
            organization,
            15000,
            reason="Merchant provided additional docs",
            staff_user=backoffice_user,
        )

        assert result.status == OrganizationStatus.ACTIVE

    async def test_self_transition_is_noop(
        self,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.BLOCKED
        organization.set_status(OrganizationStatus.BLOCKED)
        assert organization.status == OrganizationStatus.BLOCKED

    @pytest.mark.parametrize(
        "target",
        [
            OrganizationStatus.REVIEW,
            OrganizationStatus.SNOOZED,
            OrganizationStatus.DENIED,
            OrganizationStatus.OFFBOARDING,
        ],
    )
    async def test_blocked_only_transitions_to_active_or_created(
        self,
        target: OrganizationStatus,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.BLOCKED
        with pytest.raises(InvalidStatusTransitionError):
            organization.set_status(target)

    @pytest.mark.parametrize(
        "previous_status",
        [OrganizationStatus.DENIED, OrganizationStatus.BLOCKED],
    )
    async def test_reactivation_to_created_is_allowed(
        self,
        previous_status: OrganizationStatus,
        organization: Organization,
    ) -> None:
        organization.status = previous_status
        organization.set_status(OrganizationStatus.CREATED)
        assert organization.status == OrganizationStatus.CREATED


@pytest.mark.anyio
class TestCapabilityOverrides:
    """Capability overrides flip enforcement gates without changing status."""

    async def test_checkout_payments_override_blocks_active_org(
        self,
        organization: Organization,
    ) -> None:
        organization.set_status(OrganizationStatus.ACTIVE)
        assert organization.capabilities is not None
        organization.capabilities = {
            **organization.capabilities,
            "checkout_payments": False,
        }

        assert organization.can_accept_payments is False

    async def test_can_authenticate_follows_api_access_capability(
        self,
        organization: Organization,
    ) -> None:
        organization.set_status(OrganizationStatus.ACTIVE)
        assert organization.can_authenticate is True
        assert organization.capabilities is not None

        organization.capabilities = {
            **organization.capabilities,
            "api_access": False,
        }
        assert organization.can_authenticate is False

    async def test_can_access_dashboard_follows_dashboard_access_capability(
        self,
        organization: Organization,
    ) -> None:
        organization.set_status(OrganizationStatus.ACTIVE)
        assert organization.can_access_dashboard is True
        assert organization.capabilities is not None

        organization.capabilities = {
            **organization.capabilities,
            "dashboard_access": False,
        }
        assert organization.can_access_dashboard is False


@pytest.mark.anyio
class TestSetStatusCapabilities:
    @pytest.mark.parametrize("previous_status", list(OrganizationStatus))
    @pytest.mark.parametrize("status", list(OrganizationStatus))
    async def test_defaults_move_to_new_status_defaults(
        self,
        previous_status: OrganizationStatus,
        status: OrganizationStatus,
    ) -> None:
        assert (
            transition_capabilities(
                {**STATUS_CAPABILITIES[previous_status]}, previous_status, status
            )
            == STATUS_CAPABILITIES[status]
        )

    async def test_set_status_preserves_overrides(
        self,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.SNOOZED
        organization.capabilities = {
            **STATUS_CAPABILITIES[OrganizationStatus.SNOOZED],
            "checkout_payments": False,
        }

        organization.set_status(OrganizationStatus.REVIEW)

        assert organization.capabilities == {
            **STATUS_CAPABILITIES[OrganizationStatus.REVIEW],
            "checkout_payments": False,
        }

    async def test_set_status_moves_non_overridden_capabilities(
        self,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.DENIED
        organization.capabilities = {
            **STATUS_CAPABILITIES[OrganizationStatus.DENIED],
            "dashboard_access": False,
        }

        organization.set_status(OrganizationStatus.ACTIVE)

        assert organization.capabilities == {
            **STATUS_CAPABILITIES[OrganizationStatus.ACTIVE],
            "dashboard_access": False,
        }


@pytest.mark.anyio
class TestSetCapability:
    async def test_flips_value(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.set_status(OrganizationStatus.ACTIVE)
        assert organization.capabilities is not None
        assert organization.capabilities["payouts"] is True

        result = await organization_service.set_capability(
            session,
            organization,
            "payouts",
            False,
            reason="Investigating suspicious withdrawal pattern",
        )

        assert result.capabilities is not None
        assert result.capabilities["payouts"] is False
        assert result.capabilities["checkout_payments"] is True

    @pytest.mark.parametrize(
        ("value", "job"),
        [
            (
                False,
                "organization_domain.unregister_organization_payment_method_domains",
            ),
            (True, "organization_domain.register_organization_payment_method_domains"),
        ],
    )
    async def test_checkout_payments_updates_payment_method_domains(
        self,
        value: bool,
        job: str,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization_domain.service.enqueue_job")
        organization.set_status(OrganizationStatus.ACTIVE)
        organization.capabilities = {
            **organization.capabilities,
            "checkout_payments": not value,
        }

        await organization_service.set_capability(
            session, organization, "checkout_payments", value, reason="Test"
        )

        enqueue_job_mock.assert_called_once_with(job, organization_id=organization.id)

    async def test_appends_internal_note_with_reason(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.set_status(OrganizationStatus.ACTIVE)
        organization.internal_notes = None

        await organization_service.set_capability(
            session,
            organization,
            "payouts",
            False,
            reason="Manual ops hold",
            admin_email="ops@polar.sh",
        )

        notes = await _notes(session, organization)
        assert "Capability 'payouts' disabled by ops@polar.sh" in notes
        assert "Reason: Manual ops hold" in notes

    async def test_noop_when_unchanged(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.set_status(OrganizationStatus.ACTIVE)
        organization.internal_notes = None
        initial = dict(organization.capabilities or {})

        await organization_service.set_capability(
            session,
            organization,
            "payouts",
            True,
            reason="Already enabled, should not change",
        )

        assert organization.capabilities == initial
        assert await _notes(session, organization) == ""

    async def test_status_transition_resets_override(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.set_status(OrganizationStatus.ACTIVE)
        await organization_service.set_capability(
            session,
            organization,
            "payouts",
            False,
            reason="Temporary hold for KYC recheck",
        )
        assert organization.capabilities is not None
        assert organization.capabilities["payouts"] is False

        organization.set_status(OrganizationStatus.REVIEW)
        assert organization.capabilities is not None
        # REVIEW default for payouts is False, and checkout_payments defaults True.
        assert organization.capabilities["checkout_payments"] is True


@pytest.mark.anyio
class TestChangeOwnerRoleSwap:
    """
    `change_owner` swaps `UserOrganization.role`: the previous `owner` is
    demoted to `admin`, and the new owner is promoted to `owner`. The flow
    no longer touches `Account.admin_id`; ownership is driven entirely
    by `UserOrganization.role`.
    """

    async def test_swaps_owner_role_on_owner_change(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
        user_second: User,
    ) -> None:
        previous_owner_uo = UserOrganization(
            user_id=user.id,
            organization_id=organization.id,
            role=OrganizationRole.owner,
        )
        new_owner_uo = UserOrganization(
            user_id=user_second.id,
            organization_id=organization.id,
            role=OrganizationRole.member,
        )
        await save_fixture(previous_owner_uo)
        await save_fixture(new_owner_uo)

        user_second.identity_verification_status = IdentityVerificationStatus.verified
        await save_fixture(user_second)

        await organization_service.change_owner(
            session,
            new_owner_id=user_second.id,
            organization_id=organization.id,
        )

        previous = await user_organization_service.get_by_user_and_org(
            session, user.id, organization.id
        )
        new = await user_organization_service.get_by_user_and_org(
            session, user_second.id, organization.id
        )
        assert previous is not None
        assert new is not None
        assert previous.role == OrganizationRole.admin
        assert new.role == OrganizationRole.owner

    async def test_no_previous_owner_promotes_new_owner(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
        user_second: User,
    ) -> None:
        # Edge case: org has no current `owner` (shouldn't happen in
        # production post-backfill, but the swap should still promote
        # the new owner rather than blow up).
        previous_member_uo = UserOrganization(
            user_id=user.id,
            organization_id=organization.id,
            role=OrganizationRole.member,
        )
        new_owner_uo = UserOrganization(
            user_id=user_second.id,
            organization_id=organization.id,
            role=OrganizationRole.member,
        )
        await save_fixture(previous_member_uo)
        await save_fixture(new_owner_uo)

        user_second.identity_verification_status = IdentityVerificationStatus.verified
        await save_fixture(user_second)

        await organization_service.change_owner(
            session,
            new_owner_id=user_second.id,
            organization_id=organization.id,
        )

        previous = await user_organization_service.get_by_user_and_org(
            session, user.id, organization.id
        )
        new = await user_organization_service.get_by_user_and_org(
            session, user_second.id, organization.id
        )
        assert previous is not None
        assert new is not None
        assert previous.role == OrganizationRole.member
        assert new.role == OrganizationRole.owner

    async def test_polar_self_member_sync_keeps_new_owner(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        organization_second: Organization,
        user: User,
        user_second: User,
    ) -> None:
        mocker.patch.object(settings, "POLAR_ACCESS_TOKEN", "polar_test_token")
        mocker.patch.object(
            settings, "POLAR_ORGANIZATION_ID", str(organization_second.id)
        )
        enqueue_update_member_mock = mocker.patch(
            "polar.user_organization.service.polar_self_service.enqueue_update_member"
        )

        await save_fixture(
            UserOrganization(
                user_id=user.id,
                organization_id=organization.id,
                role=OrganizationRole.owner,
            )
        )
        await save_fixture(
            UserOrganization(
                user_id=user_second.id,
                organization_id=organization.id,
                role=OrganizationRole.member,
            )
        )
        user_second.identity_verification_status = IdentityVerificationStatus.verified
        await save_fixture(user_second)

        customer = await create_customer(
            save_fixture,
            organization=organization_second,
            external_id=str(organization.id),
        )
        await create_member(
            save_fixture,
            customer=customer,
            organization=organization_second,
            role=MemberRole.owner,
            email="owner@example.com",
            external_id=str(user.id),
        )
        new_owner_member = await create_member(
            save_fixture,
            customer=customer,
            organization=organization_second,
            role=MemberRole.member,
            email="new-owner@example.com",
            external_id=str(user_second.id),
        )

        await organization_service.change_owner(
            session,
            new_owner_id=user_second.id,
            organization_id=organization.id,
        )

        enqueue_update_member_mock.assert_called_once()
        enqueued_role = enqueue_update_member_mock.call_args.kwargs["role"]
        updated_member = await member_service.update(
            session,
            new_owner_member,
            role=enqueued_role,
            allow_ownership_transfer=True,
        )
        assert updated_member.role == MemberRole.owner

    @pytest.mark.parametrize(
        ("organization_role", "expected_member_role"),
        [
            (OrganizationRole.owner, MemberRole.billing_manager),
            (OrganizationRole.admin, MemberRole.billing_manager),
            (OrganizationRole.member, MemberRole.member),
        ],
    )
    async def test_mirrors_org_role_to_polar_self_member_role(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
        organization_role: OrganizationRole,
        expected_member_role: MemberRole,
    ) -> None:
        add_member_mock = mocker.patch(
            "polar.organization.service.polar_self_service.enqueue_add_member"
        )

        await organization_service.add_user(
            session, organization, user, role=organization_role
        )

        add_member_mock.assert_called_once_with(
            external_customer_id=str(organization.id),
            email=user.email,
            name=user.full_name or user.email.split("@", 1)[0],
            external_id=str(user.id),
            role=expected_member_role,
            delay=None,
        )


@pytest.mark.anyio
class TestCancelExpiredOrganizationsSubscriptions:
    async def test_enqueues_for_expired_org(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")
        organization.status = OrganizationStatus.DENIED
        organization.status_updated_at = datetime.now(UTC) - timedelta(days=8)
        await save_fixture(organization)
        await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        result = await organization_service.cancel_expired_organizations_subscriptions(
            session
        )

        assert organization.id in {org.id for org in result}
        enqueue_job_mock.assert_called_once_with(
            "subscription.cancel_for_organization",
            organization_id=organization.id,
        )

    async def test_skips_recent_org(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization.service.enqueue_job")
        organization.status = OrganizationStatus.DENIED
        organization.status_updated_at = datetime.now(UTC) - timedelta(days=1)
        await save_fixture(organization)
        await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        result = await organization_service.cancel_expired_organizations_subscriptions(
            session
        )

        assert organization.id not in {org.id for org in result}
        enqueue_job_mock.assert_not_called()


@pytest.mark.anyio
class TestUpdateSSOEnforcement:
    @pytest.mark.auth
    async def test_enabling_revokes_tokens(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        revoke_mock = mocker.patch.object(
            oauth2_token_service, "revoke_for_sso_enforcement"
        )
        organization.sso_enforced = False
        session.add(organization)
        await session.flush()

        await organization_service.update(
            session, organization, OrganizationUpdate(sso_enforced=True)
        )

        revoke_mock.assert_awaited_once_with(session, organization.id)

    @pytest.mark.auth
    async def test_already_enforced_does_not_revoke(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        revoke_mock = mocker.patch.object(
            oauth2_token_service, "revoke_for_sso_enforcement"
        )
        organization.sso_enforced = True
        session.add(organization)
        await session.flush()

        await organization_service.update(
            session, organization, OrganizationUpdate(sso_enforced=True)
        )

        revoke_mock.assert_not_awaited()


@pytest.mark.anyio
class TestSetStatus:
    async def test_notifies_resend(
        self, mocker: MockerFixture, organization: Organization
    ) -> None:
        on_status_changed = mocker.patch(
            "polar.organization.service.resend_service.on_organization_status_changed"
        )

        organization_service.set_status(organization, OrganizationStatus.DENIED)

        assert organization.status == OrganizationStatus.DENIED
        on_status_changed.assert_called_once_with(
            organization.id, OrganizationStatus.ACTIVE, OrganizationStatus.DENIED
        )

    async def test_approval_registers_payment_method_domains(
        self, mocker: MockerFixture, organization: Organization
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization_domain.service.enqueue_job")
        organization.status = OrganizationStatus.REVIEW

        organization_service.set_status(organization, OrganizationStatus.ACTIVE)

        enqueue_job_mock.assert_called_once_with(
            "organization_domain.register_organization_payment_method_domains",
            organization_id=organization.id,
        )

    async def test_leaving_active_unregisters_payment_method_domains(
        self, mocker: MockerFixture, organization: Organization
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization_domain.service.enqueue_job")

        organization_service.set_status(organization, OrganizationStatus.DENIED)

        enqueue_job_mock.assert_called_once_with(
            "organization_domain.unregister_organization_payment_method_domains",
            organization_id=organization.id,
        )
