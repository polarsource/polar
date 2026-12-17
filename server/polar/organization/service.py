import asyncio
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any, assert_never, cast
from urllib.parse import urlparse
from uuid import UUID

import email_validator
import stripe as stripe_lib
import structlog
from polar_currency import PresentmentCurrency
from pydantic import MISSING, BaseModel, Field, TypeAdapter
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.exc import IntegrityError

from polar.account.service import account as account_service
from polar.agent.repository import AgentRepository
from polar.auth.models import AuthSubject, is_agent, is_platform, is_user
from polar.authz.service import get_accessible_org_ids
from polar.catalog.service import catalog as catalog_service
from polar.checkout_link.repository import CheckoutLinkRepository
from polar.config import settings
from polar.customer.repository import CustomerRepository
from polar.declarative_config.guard import DeclarativeConfigManaged
from polar.enums import InvoiceNumbering, SubscriptionProrationBehavior
from polar.exceptions import (
    PolarError,
    PolarRequestValidationError,
    ValidationError,
)
from polar.integrations.polar.service import billing_member_role
from polar.integrations.polar.service import polar_self as polar_self_service
from polar.integrations.resend.service import resend as resend_service
from polar.integrations.stripe.account_risk import (
    ACTIONABLE_RISK_LEVELS,
    AccountRiskSignal,
    MerchantRiskSignal,
    UnknownAccountRiskEvaluation,
    WebsiteRiskSignal,
)
from polar.integrations.stripe.service import StripeAccountRejectReason
from polar.integrations.stripe.service import stripe as stripe_service
from polar.kit.anonymization import anonymize_email_for_deletion, anonymize_for_deletion
from polar.kit.http import check_url_reachable
from polar.kit.pagination import PaginationParams
from polar.kit.repository import Options
from polar.kit.sorting import Sorting
from polar.member.repository import MemberRepository
from polar.member.service import member_service
from polar.models import (
    Agent,
    BackofficeNote,
    BackofficeUser,
    Customer,
    Organization,
    OrganizationRiskSignal,
    PayoutAccount,
    Platform,
    User,
    UserOrganization,
)
from polar.models.benefit import BenefitType
from polar.models.member import MemberRole
from polar.models.organization import (
    DEFAULT_TRIAL_ENDED_REACTIVATION_PERIOD,
    FIRST_REVIEW_THRESHOLD_CENTS,
    STATUS_CAPABILITIES,
    CapabilityName,
    OrganizationCapabilities,
    OrganizationCustomerPortalSettings,
    OrganizationDetails,
    OrganizationDisputeSettings,
    OrganizationStatus,
    SnoozeType,
    build_email_sender_name,
    build_hosted_portal_url,
    build_sender_email_address,
    build_statement_descriptor,
)
from polar.models.organization_review import OrganizationReview
from polar.models.transaction import TransactionType
from polar.models.user import IdentityVerificationStatus
from polar.models.user_organization import OrganizationRole
from polar.models.webhook_endpoint import WebhookEventType
from polar.oauth2.service.oauth2_token import (
    oauth2_token as oauth2_token_service,
)
from polar.organization_access_token.repository import (
    OrganizationAccessTokenRepository,
)
from polar.organization_domain.repository import OrganizationDomainRepository
from polar.organization_domain.service import (
    organization_domain as organization_domain_service,
)
from polar.organization_email.service import (
    organization_email as organization_email_service,
)
from polar.organization_review.appeal_case import (
    appeal_case as appeal_case_service,
)
from polar.organization_review.repository import (
    OrganizationReviewRepository as AgentReviewRepository,
)
from polar.organization_review.repository import (
    OrganizationRiskSignalRepository,
)
from polar.organization_review.risk_signal import risk_signal as risk_signal_service
from polar.organization_review.schemas import (
    ActorType,
    DecisionType,
    ReviewContext,
    ReviewVerdict,
)
from polar.payout_account.repository import PayoutAccountRepository
from polar.payout_account.service import payout_account as payout_account_service
from polar.postgres import AsyncReadSession, AsyncSession, sql
from polar.posthog import posthog
from polar.product.repository import ProductRepository
from polar.transaction.service.transaction import transaction as transaction_service
from polar.user_organization.service import (
    user_organization as user_organization_service,
)
from polar.webhook.repository import WebhookEndpointRepository
from polar.webhook.service import webhook as webhook_service
from polar.worker import enqueue_job

from .repository import (
    OFFBOARD_EXPIRED_BATCH_SIZE,
    OrganizationRepository,
    OrganizationReviewRepository,
)
from .schemas import (
    OrganizationCreate,
    OrganizationDeletionBlockedReason,
    OrganizationReviewAppeal,
    OrganizationReviewCheck,
    OrganizationReviewCheckKey,
    OrganizationReviewCheckReason,
    OrganizationReviewCheckStatus,
    OrganizationReviewState,
    OrganizationReviewSubCheck,
    OrganizationReviewSubCheckKey,
    OrganizationReviewSubmissionBody,
    OrganizationReviewVerdict,
    OrganizationSlugAvailability,
    OrganizationSlugChange,
    OrganizationSlugPreview,
    OrganizationSlugState,
    OrganizationUpdate,
    SlugInput,
)
from .sorting import OrganizationSortProperty

log = structlog.get_logger()

_slug_input_adapter: TypeAdapter[str] = TypeAdapter(SlugInput)


def _build_slug_preview(slug: str, name: str) -> OrganizationSlugPreview:
    display_name = name.strip() or slug
    descriptor = build_statement_descriptor(slug)
    return OrganizationSlugPreview(
        customer_portal_url=build_hosted_portal_url(slug),
        statement_descriptor=(
            f"{settings.STRIPE_STATEMENT_DESCRIPTOR}* {descriptor}".upper()
        ),
        invoice_prefix=slug.upper(),
        invoice_sender_name=f"{display_name} via {settings.INVOICES_NAME}",
        email_sender_name=build_email_sender_name(display_name),
        email_sender_address=build_sender_email_address(slug),
    )


_MIN_REVIEW_THRESHOLD = 10_000
SNOOZE_MIN_DAYS = 1
SNOOZE_MAX_DAYS = 7

# Benefit types that deliver nothing to the customer without a merchant API
# integration: `feature_flag` (the merchant's app has to read the flag via the
# API) and `meter_credit` (the credit is only meaningful once the merchant
# ingests usage events via the API).
_CHECKOUT_API_ONLY_BENEFITS: frozenset[BenefitType] = frozenset(
    {BenefitType.feature_flag, BenefitType.meter_credit}
)

# Every other benefit delivers something on
# its own — Polar grants it automatically (downloadables, license_keys,
# github_repository, discord, slack_shared_channel) or the customer sees it in
# their portal (custom note).
_CHECKOUT_FULFILLABLE_BENEFITS: frozenset[BenefitType] = (
    frozenset(BenefitType) - _CHECKOUT_API_ONLY_BENEFITS
)

# Hosting domains where it's unreasonable to expect the organization's support email to
# match the website domain — e.g. a user whose product is hosted at `x.framer.com`
# won't have `@framer.com` email.
_HOSTED_WEBSITE_DOMAINS: frozenset[str] = frozenset(
    {
        "chromewebstore.google.com",
        "figma.com",
        "github.com",
        "framer.com",
    }
)


def _website_domain(website: str | None) -> str | None:
    if not website:
        return None
    host = urlparse(website).hostname
    return host.removeprefix("www.") if host else None


def _is_hosted_website_domain(website_domain: str) -> bool:
    return any(
        website_domain == d or website_domain.endswith(f".{d}")
        for d in _HOSTED_WEBSITE_DOMAINS
    )


def _email_domain_matches_website(email_domain: str, website_domain: str) -> bool:
    """Whether the support email domain belongs to the website's domain.

    A subdomain relationship in either direction counts as a match, so a
    `support@example.com` email is accepted for a website hosted on a subdomain
    like `app.example.com`, and vice versa.
    """
    if email_domain == website_domain:
        return True
    return website_domain.endswith(f".{email_domain}") or email_domain.endswith(
        f".{website_domain}"
    )


def _append_internal_note(
    session: AsyncSession,
    organization: Organization,
    message: str,
    *,
    reason: str | None = None,
    author: BackofficeUser | None = None,
) -> None:
    body = f"{message}\nReason: {reason}" if reason else message
    session.add(BackofficeNote(organization=organization, author=author, body=body))


def _payout_account_missing(payout_account: PayoutAccount | None) -> str | None:
    if payout_account is None:
        return "No payout account is connected"
    if not payout_account.is_payout_ready:
        return f"Payout account is not ready ({payout_account.status.value})"
    return None


def _owner_identity_missing(owner_user: User | None) -> str | None:
    if owner_user is None:
        return "Organization has no owner"
    if not owner_user.identity_verified:
        return (
            "Owner identity is "
            f"{owner_user.identity_verification_status.get_display_name()}"
        )
    return None


def _review_missing(review: OrganizationReview | None) -> str | None:
    if review is None:
        return "No organization review has been submitted"
    if review.is_approved:
        return None
    missing = f"Review verdict is {review.verdict}"
    if review.appeal_decision is not None:
        missing += f" (appeal {review.appeal_decision})"
    return missing


def _merge_customer_portal_settings(
    stored: OrganizationCustomerPortalSettings,
    update: OrganizationCustomerPortalSettings,
) -> OrganizationCustomerPortalSettings:
    merged: dict[str, Any] = {**stored}
    for key, value in update.items():
        current = merged.get(key)
        merged[key] = (
            {**current, **value}
            if isinstance(current, dict) and isinstance(value, dict)
            else value
        )
    return cast(OrganizationCustomerPortalSettings, merged)


class PaymentStatusResponse(BaseModel):
    """Service-level response for payment status."""

    payment_ready: bool = Field(
        description="Whether the organization is ready to accept payments"
    )
    organization_status: OrganizationStatus = Field(
        description="Current organization status"
    )
    onboarding_resubmission_requested_at: datetime | None = Field(
        description=(
            "When Polar requested that the organization review and resubmit "
            "its onboarding information, if applicable."
        ),
    )


class OrganizationDeletionCheckResult(BaseModel):
    """Result of checking if an organization can be deleted."""

    can_delete_immediately: bool = Field(
        description="Whether the organization can be deleted immediately"
    )
    blocked_reasons: list[OrganizationDeletionBlockedReason] = Field(
        default_factory=list,
        description="Reasons why immediate deletion is blocked",
    )


class OrganizationError(PolarError): ...


class ActivationGate(StrEnum):
    details = "Organization details submitted"
    payout_account = "Payout account ready"
    owner_identity = "Owner identity verified"
    review = "Review approved"


@dataclass(frozen=True)
class ActivationRequirement:
    gate: ActivationGate
    missing: str | None = None

    @property
    def label(self) -> str:
        return self.gate.value

    @property
    def ready(self) -> bool:
        return self.missing is None


@dataclass(frozen=True)
class ActivationReadiness:
    requirements: tuple[ActivationRequirement, ...]

    @property
    def onboarding_ready(self) -> bool:
        return all(
            requirement.ready
            for requirement in self.requirements
            if requirement.gate is not ActivationGate.review
        )

    @property
    def is_ready(self) -> bool:
        return all(requirement.ready for requirement in self.requirements)

    @property
    def missing(self) -> list[ActivationRequirement]:
        return [
            requirement for requirement in self.requirements if not requirement.ready
        ]


class BackofficeActivationResult(StrEnum):
    activated = "activated"
    submitted_for_review = "submitted_for_review"
    still_incomplete = "still_incomplete"


class CannotChangeOwnerError(OrganizationError):
    def __init__(self, reason: str) -> None:
        super().__init__(f"Cannot change organization owner: {reason}")


_AGENT_ONE_ORGANIZATION_MESSAGE = "An agent can only create one organization."


def _organization_exists_error(
    field: str, value: str | None
) -> PolarRequestValidationError:
    return PolarRequestValidationError(
        [
            {
                "loc": ("body", field),
                "msg": f"An organization with this {field} already exists.",
                "type": "value_error",
                "input": value,
            }
        ]
    )


class CannotCreateOrganizationError(OrganizationError):
    def __init__(
        self,
        message: str = (
            "You cannot create an organization from a session restricted to a "
            "specific organization."
        ),
    ) -> None:
        super().__init__(message, 403)


class DisputeAutoAcceptNotEnabled(OrganizationError):
    def __init__(self) -> None:
        super().__init__(
            "Dispute auto-accept is not enabled for this organization.",
            403,
        )


class SSOEnforcementRequiresConnection(OrganizationError):
    def __init__(self) -> None:
        super().__init__(
            "This organization must have an enabled SSO connection before SSO "
            "can be enforced.",
            409,
        )


class SlugChangeLimitReached(OrganizationError):
    def __init__(self) -> None:
        super().__init__(
            "You already changed your slug. "
            "You can only change your slug once every 180 days.",
            403,
        )


class PayoutAccountAlreadyLinked(OrganizationError):
    def __init__(self) -> None:
        super().__init__(
            "This payout account already belongs to another organization. "
            "Each organization needs its own payout account.",
            409,
        )


class OrganizationService:
    async def list(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        *,
        slug: str | None = None,
        external_id: Sequence[str] | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[OrganizationSortProperty]] = (
            (OrganizationSortProperty.created_at, False),
        ),
    ) -> tuple[Sequence[Organization], int]:
        repository = OrganizationRepository.from_session(session)
        org_ids = await get_accessible_org_ids(session, auth_subject)
        statement = repository.get_statement_by_org_ids(
            org_ids, include_blocked=is_platform(auth_subject)
        )

        if slug is not None:
            statement = statement.where(
                Organization.platform_id.is_(None), Organization.slug == slug
            )
        if external_id is not None:
            statement = statement.where(Organization.external_id.in_(external_id))

        statement = repository.apply_sorting(statement, sorting)

        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def get(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        id: uuid.UUID,
        *,
        options: Options = (),
    ) -> Organization | None:
        repository = OrganizationRepository.from_session(session)
        org_ids = await get_accessible_org_ids(session, auth_subject)
        statement = (
            repository.get_statement_by_org_ids(
                org_ids, include_blocked=is_platform(auth_subject)
            )
            .where(Organization.id == id)
            .options(*options)
        )
        return await repository.get_one_or_none(statement)

    async def get_anonymous(
        self,
        session: AsyncReadSession,
        id: uuid.UUID,
        *,
        options: Options = (),
    ) -> Organization | None:
        """Use it with precaution! Get organization by ID for anonymous users."""
        repository = OrganizationRepository.from_session(session)
        statement = (
            repository.get_base_statement()
            .where(Organization.status != OrganizationStatus.BLOCKED)
            .where(Organization.id == id)
            .options(*options)
        )

        return await repository.get_one_or_none(statement)

    async def check_slug_availability(
        self, session: AsyncReadSession, slug: str, name: str
    ) -> OrganizationSlugAvailability:
        """Check whether a slug is valid and available for a new organization.

        Runs the slug through `SlugInput` (the same validator used when
        creating an organization) and reports invalid slugs as unavailable
        rather than as a 422.
        """
        try:
            normalized = _slug_input_adapter.validate_python(slug)
        except PydanticValidationError:
            return OrganizationSlugAvailability(available=False, preview=None)

        repository = OrganizationRepository.from_session(session)
        return OrganizationSlugAvailability(
            available=not await repository.slug_exists(normalized),
            preview=_build_slug_preview(normalized, name),
        )

    async def create(
        self,
        session: AsyncSession,
        create_schema: OrganizationCreate,
        auth_subject: AuthSubject[Platform | User | Agent],
    ) -> Organization:
        if auth_subject.organization_ids is not None:
            raise CannotCreateOrganizationError()
        if is_agent(auth_subject) and auth_subject.subject.organization_id is not None:
            raise CannotCreateOrganizationError(_AGENT_ONE_ORGANIZATION_MESSAGE)

        platform = auth_subject.subject if is_platform(auth_subject) else None
        platform_id = platform.id if platform is not None else None
        slug = create_schema.slug
        if platform is None:
            self._check_non_platform_create(create_schema)

        repository = OrganizationRepository.from_session(session)
        if slug is not None and await repository.slug_exists(
            slug, platform_id=platform_id
        ):
            raise _organization_exists_error("slug", slug)
        external_id = create_schema.external_id
        if (
            platform_id is not None
            and external_id is not None
            and await repository.external_id_exists(platform_id, external_id)
        ):
            raise _organization_exists_error("external_id", external_id)

        create_data = create_schema.model_dump(
            exclude_unset=True,
            exclude_none=True,
            exclude={"socials", "customer_invoice_prefix"},
        )
        create_data["feature_settings"] = {
            **create_data.get("feature_settings", {}),
            # Meter cycling is GA, but API versions up to 2026-10 still expose the
            # flag. Drop this once those versions no longer read it.
            "meter_cycling_enabled": True,
            "reducer_billing_enabled": True,
        }
        if "subscription_settings" in create_data:
            create_data["subscription_settings"] = {
                "trial_ended_reactivation_period": (
                    DEFAULT_TRIAL_ENDED_REACTIVATION_PERIOD
                ),
                **create_data["subscription_settings"],
            }
        # Platform organizations go through the usual review for now.
        # To confirm: whether platforms skip it.
        if settings.is_sandbox():
            create_data["status"] = OrganizationStatus.ACTIVE
            create_data["capabilities"] = {
                **STATUS_CAPABILITIES[OrganizationStatus.ACTIVE]
            }
            create_data["status_updated_at"] = datetime.now(UTC)

        organization_id = Organization.generate_id()
        customer_invoice_prefix = create_schema.customer_invoice_prefix
        if customer_invoice_prefix is MISSING:
            customer_invoice_prefix = (
                slug.upper() if slug is not None else str(organization_id)[:8].upper()
            )
        try:
            async with session.begin_nested():
                organization = await repository.create(
                    Organization(
                        **create_data,
                        id=organization_id,
                        platform=platform,
                        customer_invoice_prefix=customer_invoice_prefix,
                    )
                )
                organization.account = await account_service.create(session)
                await session.flush()
        except IntegrityError as e:
            if "external_id" in str(e.orig):
                raise _organization_exists_error("external_id", external_id) from e
            raise _organization_exists_error("slug", slug) from e

        enqueue_job("organization.created", organization_id=organization.id)

        if platform is not None:
            return organization

        if is_agent(auth_subject):
            agent_repository = AgentRepository.from_session(session)
            agent = await agent_repository.set_organization(
                auth_subject.subject, organization
            )
            if agent is None:
                raise CannotCreateOrganizationError(_AGENT_ONE_ORGANIZATION_MESSAGE)
            posthog.agent_event(
                agent,
                "organization",
                "create",
                {
                    "organization_id": str(organization.id),
                    "organization_slug": organization.slug,
                },
            )
            return organization

        assert is_user(auth_subject)
        await self.set_up_for_owner(session, organization, auth_subject.subject)
        return organization

    def _check_non_platform_create(self, create_schema: OrganizationCreate) -> None:
        errors: list[ValidationError] = []
        if create_schema.slug is None:
            errors.append(
                {
                    "loc": ("body", "slug"),
                    "msg": "A slug is required.",
                    "type": "missing",
                    "input": None,
                }
            )
        platform_fields = {
            "external_id": create_schema.external_id,
            "customer_invoice_prefix": create_schema.customer_invoice_prefix,
        }
        for field, value in platform_fields.items():
            if value is not None and value is not MISSING:
                errors.append(
                    {
                        "loc": ("body", field),
                        "msg": "Only a platform can set this field.",
                        "type": "value_error",
                        "input": value,
                    }
                )
        if errors:
            raise PolarRequestValidationError(errors)

    async def set_up_for_owner(
        self, session: AsyncSession, organization: Organization, owner: User
    ) -> None:
        """Make `owner` the owner of a new organization and run its setup."""
        polar_self_service.enqueue_create_customer(
            organization_id=organization.id,
            name=organization.display_name,
            slug=organization.slug,
            owner_external_id=str(owner.id),
            owner_email=owner.email,
            owner_name=owner.full_name or owner.email.split("@", 1)[0],
        )
        await self.add_user(
            session,
            organization,
            owner,
            role=OrganizationRole.owner,
            enqueue_polar_self_member=False,
        )

        posthog.user_event(
            owner,
            "organizations",
            "create",
            "done",
            {
                "id": organization.id,
                "name": organization.name,
                "slug": organization.slug,
            },
        )

    async def _validate_currency_change(
        self,
        session: AsyncSession,
        organization: Organization,
        new_currency: PresentmentCurrency,
    ) -> None:
        """Validate that all active products have the target currency."""
        if new_currency == organization.default_presentment_currency:
            return

        product_repo = ProductRepository.from_session(session)
        products_without_currency = await product_repo.get_products_without_currency(
            organization.id, new_currency
        )

        if products_without_currency:
            raise PolarRequestValidationError(
                [
                    {
                        "loc": ("body", "default_presentment_currency"),
                        "msg": (
                            "All active products must have prices in the new currency."
                        ),
                        "type": "value_error",
                        "input": new_currency,
                    }
                ]
            )

    async def update(
        self,
        session: AsyncSession,
        organization: Organization,
        update_schema: OrganizationUpdate,
    ) -> Organization:
        repository = OrganizationRepository.from_session(session)
        config_settings = None
        if organization.is_config_as_code_enabled:
            await session.refresh(organization, with_for_update=True)
            config_settings = catalog_service.get_settings(organization, None)

        if organization.onboarded_at is None:
            organization.onboarded_at = datetime.now(UTC)

        if update_schema.feature_settings is not MISSING:
            organization.feature_settings = {
                **organization.feature_settings,
                **update_schema.feature_settings.model_dump(
                    mode="json", exclude_unset=True
                ),
            }

        if update_schema.subscription_settings is not MISSING:
            if (
                update_schema.subscription_settings.get("proration_behavior")
                == SubscriptionProrationBehavior.reset
                and not organization.feature_settings.get(
                    "reset_proration_behavior_enabled"
                )
            ):
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": (
                                "body",
                                "subscription_settings",
                                "proration_behavior",
                            ),
                            "msg": "The 'reset' proration behavior is not enabled for this organization.",
                            "input": update_schema.subscription_settings[
                                "proration_behavior"
                            ],
                        }
                    ]
                )
            organization.subscription_settings = {
                "trial_ended_reactivation_period": (
                    organization.trial_ended_reactivation_period
                ),
                **update_schema.subscription_settings,
            }

        if update_schema.dispute_settings is not MISSING:
            if (
                update_schema.dispute_settings.auto_accept_below_amount is not None
                and not organization.is_dispute_auto_accept_enabled
            ):
                raise DisputeAutoAcceptNotEnabled()
            organization.dispute_settings = cast(
                OrganizationDisputeSettings,
                {
                    **organization.dispute_settings,
                    **update_schema.dispute_settings.model_dump(
                        mode="json", exclude_unset=True
                    ),
                },
            )

        if update_schema.customer_portal_settings is not MISSING:
            organization.customer_portal_settings = _merge_customer_portal_settings(
                organization.customer_portal_settings,
                update_schema.customer_portal_settings,
            )

        if update_schema.default_presentment_currency is not MISSING:
            await self._validate_currency_change(
                session, organization, update_schema.default_presentment_currency
            )

        sso_newly_enforced = (
            update_schema.sso_enforced is True and not organization.sso_enforced
        )

        update_dict = update_schema.model_dump(
            by_alias=True,
            exclude_unset=True,
            exclude={
                "profile_settings",
                "feature_settings",
                "subscription_settings",
                "dispute_settings",
                "customer_portal_settings",
                "details",
                "socials",
            },
        )

        if update_schema.details is not MISSING:
            organization.details = cast(
                OrganizationDetails, update_schema.details.model_dump()
            )

        previous_website = organization.website
        previous_email = organization.email
        previous_embed_hosts = organization.embed_hosts

        organization = await repository.update(organization, update_dict=update_dict)

        if config_settings is not None and config_settings != (
            catalog_service.get_settings(organization, None)
        ):
            raise DeclarativeConfigManaged()

        if organization.email != previous_email:
            await organization_email_service.track_change(session, organization)

        await self._sync_payment_method_domains(
            session, organization, previous_embed_hosts
        )

        if organization.website != previous_website:
            enqueue_job(
                "organization.sync_payout_account_website",
                organization_id=organization.id,
            )

        if sso_newly_enforced:
            await oauth2_token_service.revoke_for_sso_enforcement(
                session, organization.id
            )

        await self._after_update(session, organization)
        return organization

    async def get_slug_state(
        self, session: AsyncReadSession, organization: Organization
    ) -> OrganizationSlugState:
        repository = OrganizationRepository.from_session(session)
        editable = not (
            organization.has_recently_reserved_a_slug
            and await repository.has_orders(organization.id)
        )
        return OrganizationSlugState(
            slug=organization.slug,
            editable=editable,
            history=[
                OrganizationSlugChange(
                    slug=entry["slug"],
                    changed_at=entry["changed_at"],
                    released_at=entry.get("released_at"),
                )
                for entry in organization.slug_history
                if "changed_at" in entry
            ],
        )

    async def update_slug(
        self,
        session: AsyncSession,
        organization: Organization,
        slug: str,
        *,
        user: User | BackofficeUser,
    ) -> Organization:
        if slug == organization.slug:
            return organization

        repository = OrganizationRepository.from_session(session)
        has_orders = await repository.has_orders(organization.id)
        if (
            isinstance(user, User)
            and has_orders
            and organization.has_recently_reserved_a_slug
        ):
            raise SlugChangeLimitReached()

        existing = await repository.get_by_slug(
            slug, include_deleted=True, platform_id=organization.platform_id
        )
        reserving = await repository.get_all_reserving_slug(
            slug, platform_id=organization.platform_id
        )
        if (existing is not None and existing.id != organization.id) or any(
            reserving_organization.id != organization.id
            for reserving_organization in reserving
        ):
            raise PolarRequestValidationError(
                [
                    {
                        "loc": ("body", "slug"),
                        "msg": "An organization with this slug already exists.",
                        "type": "value_error",
                        "input": slug,
                    }
                ]
            )

        slug_history = organization.slug_history
        if organization.slug is not None:
            now = datetime.now(UTC).isoformat()
            entry: dict[str, Any] = {
                "slug": organization.slug,
                "changed_at": now,
                "backoffice_user_id"
                if isinstance(user, BackofficeUser)
                else "user_id": str(user.id),
            }
            # Without orders, no customer holds a link with the old slug.
            if not has_orders:
                entry["released_at"] = now
            slug_history = [*slug_history, entry]

        organization = await repository.update(
            organization,
            update_dict={
                "slug": slug,
                "slug_history": slug_history,
                "customer_invoice_prefix": slug.upper(),
            },
        )
        # The organization slug is its Polar-for-Polar billing customer's slug.
        polar_self_service.enqueue_update_customer_slug(
            organization_id=organization.id, slug=slug
        )
        return organization

    async def release_slug(
        self, session: AsyncSession, organization: Organization, slug: str
    ) -> Organization:
        released_at = datetime.now(UTC).isoformat()
        slug_history = [
            {**entry, "released_at": released_at}
            if entry["slug"] == slug
            and "changed_at" in entry
            and "released_at" not in entry
            else entry
            for entry in organization.slug_history
        ]
        repository = OrganizationRepository.from_session(session)
        return await repository.update(
            organization, update_dict={"slug_history": slug_history}
        )

    async def add_embed_hosts(
        self, session: AsyncSession, organization: Organization, hosts: Sequence[str]
    ) -> Organization:
        await session.refresh(organization, with_for_update=True)
        return await self._set_embed_hosts(
            session,
            organization,
            [
                *organization.embed_hosts,
                *(host for host in hosts if host not in organization.embed_hosts),
            ],
        )

    async def remove_embed_host(
        self, session: AsyncSession, organization: Organization, host: str
    ) -> Organization:
        await session.refresh(organization, with_for_update=True)
        return await self._set_embed_hosts(
            session,
            organization,
            [entry for entry in organization.embed_hosts if entry != host],
        )

    async def _set_embed_hosts(
        self,
        session: AsyncSession,
        organization: Organization,
        embed_hosts: Sequence[str],
    ) -> Organization:
        previous_embed_hosts = organization.embed_hosts
        if embed_hosts == previous_embed_hosts:
            return organization
        repository = OrganizationRepository.from_session(session)
        organization = await repository.update(
            organization, update_dict={"embed_hosts": embed_hosts}
        )
        await self._sync_payment_method_domains(
            session, organization, previous_embed_hosts
        )
        await self._after_update(session, organization)
        return organization

    async def _sync_payment_method_domains(
        self,
        session: AsyncSession,
        organization: Organization,
        previous_embed_hosts: Sequence[str],
    ) -> None:
        new_embed_hosts = [
            host
            for host in organization.embed_hosts
            if host not in previous_embed_hosts
        ]
        if new_embed_hosts:
            await organization_domain_service.register_payment_method_domains(
                session, organization, new_embed_hosts
            )

        removed_embed_hosts = [
            host
            for host in previous_embed_hosts
            if host not in organization.embed_hosts
        ]
        if removed_embed_hosts:
            await organization_domain_service.unregister_payment_method_domains(
                session, organization, removed_embed_hosts
            )

    async def submit_for_review(
        self, session: AsyncSession, organization: Organization
    ) -> Organization:
        try:
            OrganizationReviewSubmissionBody.model_validate({"body": organization})
        except PydanticValidationError as e:
            raise PolarRequestValidationError(
                cast(Sequence[ValidationError], e.errors())
            ) from e

        if not await organization_email_service.is_verified(session, organization):
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "email"),
                        "msg": "The support email must be verified.",
                        "input": organization.email,
                    }
                ]
            )

        if organization.details_submitted_at is None:
            organization.details_submitted_at = datetime.now(UTC)
            organization.onboarding_resubmission_requested_at = None
            enqueue_job(
                "organization_review.run_agent",
                organization_id=organization.id,
                context=ReviewContext.SUBMISSION,
            )

        session.add(organization)

        await self._after_update(session, organization)
        return organization

    def set_status(
        self, organization: Organization, status: OrganizationStatus
    ) -> None:
        previous_status = organization.status
        organization.set_status(status)
        resend_service.on_organization_status_changed(
            organization.id, previous_status, status
        )
        organization_domain_service.on_organization_status_changed(
            organization.id, previous_status, status
        )

    async def reset_onboarding_for_review(
        self,
        session: AsyncSession,
        organization: Organization,
        *,
        reset_by: str,
        author: BackofficeUser | None = None,
    ) -> Organization:
        await session.refresh(organization, with_for_update=True)

        if organization.status not in {
            OrganizationStatus.ACTIVE,
            OrganizationStatus.REVIEW,
            OrganizationStatus.SNOOZED,
        }:
            raise OrganizationError(
                "Only active, review, or snoozed organizations can be reset "
                "for onboarding review.",
                409,
            )

        previous_status = organization.status
        self.set_status(organization, OrganizationStatus.CREATED)
        organization.details_submitted_at = None
        organization.snoozed_until = None
        organization.snooze_type = None
        organization.onboarding_resubmission_requested_at = datetime.now(UTC)

        enqueue_job(
            "payout.cancel_held_payouts",
            account_id=organization.account_id,
        )

        review_repository = OrganizationReviewRepository.from_session(session)
        review = await review_repository.get_by_organization(organization.id)
        if review is not None:
            await AgentReviewRepository.from_session(session).soft_delete(review)

        await AgentReviewRepository.from_session(session).deactivate_current_decisions(
            organization.id
        )

        _append_internal_note(
            session,
            organization,
            "Onboarding reset from "
            f"{previous_status.get_display_name()} to Created by {reset_by}. "
            "The organization must review and resubmit its information.",
            author=author,
        )
        session.add(organization)
        log.info(
            "organization.onboarding_reset",
            organization_id=str(organization.id),
            slug=organization.slug,
            previous_status=previous_status.value,
            reset_by=reset_by,
        )
        return organization

    async def check_can_delete(
        self,
        session: AsyncReadSession,
        organization: Organization,
    ) -> OrganizationDeletionCheckResult:
        """Check if an organization can be deleted immediately.

        An organization can be deleted immediately if it has:
        - No paid or pending orders (excludes $0 orders from free/discounted
          products, and void/draft orders that never collected money)
        - No paid active subscriptions (excludes inherently free or
          permanently discounted subscriptions)

        If it has an account but no orders/subscriptions, we'll attempt to
        delete the Stripe account first.
        """
        blocked_reasons: list[OrganizationDeletionBlockedReason] = []
        repository = OrganizationRepository.from_session(session)

        # Check for paid orders (excludes $0 orders)
        order_count = await repository.count_paid_orders_by_organization(
            organization.id
        )
        if order_count > 0:
            blocked_reasons.append(OrganizationDeletionBlockedReason.HAS_ORDERS)

        # Check for paid active subscriptions (excludes free subscriptions)
        active_subscription_count = (
            await repository.count_paid_active_subscriptions_by_organization(
                organization.id
            )
        )
        if active_subscription_count > 0:
            blocked_reasons.append(
                OrganizationDeletionBlockedReason.HAS_ACTIVE_SUBSCRIPTIONS
            )

        return OrganizationDeletionCheckResult(
            can_delete_immediately=len(blocked_reasons) == 0,
            blocked_reasons=blocked_reasons,
        )

    async def request_deletion(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
    ) -> OrganizationDeletionCheckResult:
        """Request deletion of an organization.

        Authorization is handled by the AuthorizeOrgDelete policy dependency
        at the endpoint level.

        Flow:
        1. Check for orders/subscriptions -> if blocked, create support ticket
        2. If has account -> try to delete Stripe account
        3. If Stripe deletion fails -> create support ticket
        4. Soft delete organization
        """
        check_result = await self.check_can_delete(session, organization)

        if not check_result.can_delete_immediately:
            # Organization has orders or active subscriptions
            enqueue_job(
                "organization.deletion_requested",
                organization_id=organization.id,
                user_id=auth_subject.subject.id,
                blocked_reasons=[r.value for r in check_result.blocked_reasons],
            )
            return check_result

        try:
            await payout_account_service.unlink_and_maybe_delete(session, organization)
        except Exception as e:
            log.error(
                "organization.deletion.stripe_account_deletion_failed",
                organization_id=organization.id,
                error=str(e),
            )
            # Stripe deletion failed, create support ticket
            check_result = OrganizationDeletionCheckResult(
                can_delete_immediately=False,
                blocked_reasons=[
                    OrganizationDeletionBlockedReason.STRIPE_ACCOUNT_DELETION_FAILED
                ],
            )
            enqueue_job(
                "organization.deletion_requested",
                organization_id=organization.id,
                user_id=auth_subject.subject.id,
                blocked_reasons=[r.value for r in check_result.blocked_reasons],
            )
            return check_result

        # Soft delete the organization, releasing its slug for reuse
        await self.soft_delete_organization(session, organization, release_slug=True)

        return OrganizationDeletionCheckResult(
            can_delete_immediately=True,
            blocked_reasons=[],
        )

    async def soft_delete_organization(
        self,
        session: AsyncSession,
        organization: Organization,
        *,
        release_slug: bool = False,
    ) -> Organization:
        """Soft-delete an organization, anonymizing its PII.

        When ``release_slug`` is set, the previous slug is archived to
        ``slug_history`` and the live slug is rewritten to a tombstone so a new
        organization can claim the original. Otherwise the slug is scrubbed like
        any other PII field, leaving no recoverable trace.
        """
        repository = OrganizationRepository.from_session(session)

        update_dict: dict[str, Any] = {}
        pii_fields = ["name", "website", "customer_invoice_prefix"]

        if release_slug and organization.slug:
            now = datetime.now(UTC)
            update_dict["slug_history"] = [
                *organization.slug_history,
                {"slug": organization.slug, "deleted_at": now.isoformat()},
            ]
            update_dict["slug"] = f"__deleted__-{organization.slug}-{organization.id}"
        else:
            pii_fields = ["name", "slug", "website", "customer_invoice_prefix"]

        github_fields = ["bio", "company", "blog", "location", "twitter_username"]
        for pii_field in pii_fields + github_fields:
            value = getattr(organization, pii_field)
            if value:
                update_dict[pii_field] = anonymize_for_deletion(
                    value, organization.created_at
                )

        if organization.email:
            update_dict["email"] = anonymize_email_for_deletion(
                organization.email, organization.created_at
            )

        if organization._avatar_url:
            # Anonymize by setting to Polar logo
            update_dict["avatar_url"] = (
                "https://avatars.githubusercontent.com/u/105373340?s=48&v=4"
            )

        if organization.details:
            update_dict["details"] = {}

        if organization.socials:
            update_dict["socials"] = []

        await organization_domain_service.unregister_payment_method_domains(
            session, organization
        )
        organization = await repository.update(organization, update_dict=update_dict)
        await repository.soft_delete(organization)
        await OrganizationDomainRepository.from_session(
            session
        ).soft_delete_by_organization(organization.id)

        # Close an open *appeal* support case — it's moot once the org is gone.
        # Only appeals: dispute and refund cases are deliberately left open, as
        # they're financial matters (chargebacks, refunds) that outlive the
        # merchant deleting their account.
        review_repository = OrganizationReviewRepository.from_session(session)
        review = await review_repository.get_by_organization(organization.id)
        if review is not None:
            await appeal_case_service.close_for_organization_deletion(session, review)

        polar_self_service.enqueue_delete_customer(organization_id=organization.id)
        resend_service.enqueue_sync_organization_members(organization.id)

        log.info(
            "organization.deleted",
            organization_id=organization.id,
            slug=organization.slug,
        )

        return organization

    async def set_payout_account(
        self,
        session: AsyncSession,
        organization: Organization,
        payout_account: PayoutAccount,
    ) -> Organization:
        organization_repository = OrganizationRepository.from_session(session)

        # Stripe requires one connected account per website, so a payout account
        # serves a single organization.
        linked_organizations = await organization_repository.get_all_by_payout_account(
            payout_account.id
        )
        if any(linked.id != organization.id for linked in linked_organizations):
            raise PayoutAccountAlreadyLinked()

        previous_payout_account_id = organization.payout_account_id

        await organization_repository.update(
            organization,
            update_dict={"payout_account_id": payout_account.id},
            flush=True,
        )

        # A held payout pins the payout account it was created against, so a
        # rebind would release to a stale account. Cancel held payouts on swap
        # (they refund their fees, so re-requesting is safe); leave pending ones,
        # whose transfer may already be in flight. Scope the cancel to the
        # previous payout account so a held payout already created against the
        # new account isn't swept up. Emitted as an event to keep the payout
        # layer out of this service.
        account_changed = (
            previous_payout_account_id is not None
            and previous_payout_account_id != payout_account.id
        )
        if account_changed and organization.account_id is not None:
            enqueue_job(
                "payout.cancel_held_payouts",
                account_id=organization.account_id,
                payout_account_id=previous_payout_account_id,
            )

        enqueue_job(
            "organization.sync_payout_account_website",
            organization_id=organization.id,
        )

        # Reusing an already-ready payout account doesn't fire a Stripe
        # `account.updated` webhook, so attempt activation here too.
        await self.maybe_activate(session, organization)
        return organization

    async def add_user(
        self,
        session: AsyncSession,
        organization: Organization,
        user: User,
        *,
        role: OrganizationRole = OrganizationRole.member,
        polar_self_member_delay: int | None = None,
        enqueue_polar_self_member: bool = True,
    ) -> None:
        try:
            async with session.begin_nested():
                relation = UserOrganization(
                    user_id=user.id, organization_id=organization.id, role=role
                )
                session.add(relation)
                await session.flush()
                log.info(
                    "organization.member.added",
                    user_id=user.id,
                    organization_id=organization.id,
                    role=role,
                )
        except IntegrityError:
            # TODO: Currently, we treat this as success since the connection
            # exists. However, once we use status to distinguish active/inactive
            # installations we need to change this.
            log.info(
                "organization.member.re_added",
                organization_id=organization.id,
                user_id=user.id,
                role=role,
            )
            # Update
            stmt = (
                sql.Update(UserOrganization)
                .where(
                    UserOrganization.user_id == user.id,
                    UserOrganization.organization_id == organization.id,
                )
                .values(
                    deleted_at=None,  # un-delete user if exists
                    role=role,
                )
            )
            await session.execute(stmt)
            await session.flush()
        finally:
            if enqueue_polar_self_member:
                polar_self_service.enqueue_add_member(
                    external_customer_id=str(organization.id),
                    email=user.email,
                    name=user.full_name or user.email.split("@", 1)[0],
                    external_id=str(user.id),
                    role=billing_member_role(role),
                    delay=polar_self_member_delay,
                )
            resend_service.enqueue_sync_user(user.id)

    async def change_owner(
        self,
        session: AsyncSession,
        *,
        new_owner_id: uuid.UUID,
        organization_id: uuid.UUID,
    ) -> None:
        new_owner_user = await user_organization_service.transfer_ownership(
            session,
            new_owner_user_id=new_owner_id,
            organization_id=organization_id,
        )

        await self._sync_polar_self_customer_owner(
            session,
            organization_id=organization_id,
            new_owner_user=new_owner_user,
        )

    async def _sync_polar_self_customer_owner(
        self,
        session: AsyncSession,
        *,
        organization_id: uuid.UUID,
        new_owner_user: User,
    ) -> None:
        if not settings.POLAR_SELF_ENABLED:
            return

        polar_organization_id = uuid.UUID(settings.POLAR_ORGANIZATION_ID)
        if organization_id == polar_organization_id:
            return

        customer_repository = CustomerRepository.from_session(session)
        customer = await customer_repository.get_by_external_id_and_organization(
            str(organization_id), polar_organization_id
        )
        if customer is None:
            raise CannotChangeOwnerError(
                f"Polar self customer not found for organization {organization_id}"
            )

        member_repository = MemberRepository.from_session(session)
        target_member = await member_repository.get_by_customer_id_and_external_id(
            customer.id, str(new_owner_user.id)
        )
        if target_member is None:
            raise CannotChangeOwnerError(
                f"Polar self member not found for user {new_owner_user.id}"
            )

        if target_member.role != MemberRole.owner:
            await member_service.update(
                session,
                target_member,
                role=MemberRole.owner,
                allow_ownership_transfer=True,
            )

    async def get_next_invoice_number(
        self,
        session: AsyncSession,
        organization: Organization,
        customer: "Customer",
    ) -> str:
        match organization.invoice_numbering:
            case InvoiceNumbering.customer:
                customer_repository = CustomerRepository.from_session(session)
                invoice_number = (
                    await customer_repository.increment_invoice_next_number(customer.id)
                )
                return f"{organization.customer_invoice_prefix}-{customer.short_id_str}-{invoice_number:04d}"

            case InvoiceNumbering.organization:
                repository = OrganizationRepository.from_session(session)
                invoice_number = (
                    await repository.increment_customer_invoice_next_number(
                        organization.id
                    )
                )
                return f"{organization.customer_invoice_prefix}-{invoice_number:04d}"

    async def _after_update(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        await webhook_service.send(
            session, organization, WebhookEventType.organization_updated, organization
        )

    async def check_review_threshold(
        self, session: AsyncSession, organization: Organization
    ) -> Organization:
        transfers_sum = await transaction_service.get_transactions_sum(
            session, organization.account_id, type=TransactionType.balance
        )

        # Always keep total_balance in sync
        organization.total_balance = transfers_sum
        session.add(organization)

        if settings.is_sandbox():
            return organization

        # Time-based snoozes are handled exclusively by
        # ``organization.unsnooze_expired``; only next-sale snoozes
        # transition here when their deadline has passed.
        if (
            organization.status == OrganizationStatus.SNOOZED
            and organization.snooze_type == SnoozeType.NEXT_SALE
            and organization.snoozed_until is not None
            and datetime.now(UTC) >= organization.snoozed_until
        ):
            await self._exit_snooze_to_review(session, organization)
            return organization

        # Only ACTIVE orgs are auto-pulled into review when they cross the
        # threshold. Other statuses — notably OFFBOARDING — must never flip
        # to review automatically; they can only return via a manual
        # "Set under review" action (set_organization_under_review).
        if organization.status != OrganizationStatus.ACTIVE:
            return organization

        if (
            organization.next_review_threshold >= 0
            and transfers_sum >= organization.next_review_threshold
        ):
            self.set_status(organization, OrganizationStatus.REVIEW)
            session.add(organization)

            enqueue_job("organization.under_review", organization_id=organization.id)

        return organization

    def _enqueue_cancel_pending_payouts(self, organization: Organization) -> None:
        """Cancel in-flight (held/pending) payouts when an org leaves the
        review flow to a terminal state (denied, blocked, offboarding)."""
        if organization.account_id is not None:
            enqueue_job(
                "payout.cancel_account_payouts",
                account_id=organization.account_id,
            )

    def _enqueue_reject_stripe_account(
        self, organization: Organization, reason: StripeAccountRejectReason
    ) -> None:
        """Reject the org's Stripe connected account when a human reviewer opts
        in from the backoffice. Rejection is permanent on Stripe's side."""
        if organization.payout_account_id is not None:
            enqueue_job(
                "payout_account.reject_stripe_account",
                payout_account_id=organization.payout_account_id,
                reason=reason,
            )

    async def block_organization(
        self,
        session: AsyncSession,
        organization: Organization,
        *,
        stripe_reject_reason: StripeAccountRejectReason | None = None,
    ) -> Organization:
        """Block an organization by setting status to BLOCKED."""
        self.set_status(organization, OrganizationStatus.BLOCKED)
        session.add(organization)
        self._enqueue_cancel_pending_payouts(organization)
        if stripe_reject_reason is not None:
            self._enqueue_reject_stripe_account(organization, stripe_reject_reason)
        return organization

    async def confirm_organization_reviewed(
        self,
        session: AsyncSession,
        organization: Organization,
        next_review_threshold: int | None = None,
    ) -> Organization | None:
        """Atomically transition a REVIEW or SNOOZED organization to ACTIVE.

        Returns the (refreshed) organization, or ``None`` if the transition
        did not happen — typically because another worker already confirmed
        the org first. Callers in the auto-approve path should treat
        ``None`` as "race lost, the other worker is canonical".

        The threshold doubling is computed server-side so that concurrent
        confirms cannot collapse onto each other's stale in-memory snapshot
        (workers that loaded the org before a 30s LLM call would otherwise
        all double from the same value).

        For DENIED/BLOCKED reactivation, use ``backoffice_approve``. For
        post-appeal-approval transitions, use ``approve_appeal``.
        """
        if organization.status not in (
            OrganizationStatus.REVIEW,
            OrganizationStatus.SNOOZED,
        ):
            raise OrganizationError(
                f"Cannot confirm organization {organization.id}: requires "
                f"REVIEW or SNOOZED status, got "
                f"{organization.status.get_display_name()}.",
                409,
            )

        repository = OrganizationRepository.from_session(session)
        confirmed = await repository.confirm_review_atomic(
            organization.id,
            next_review_threshold=next_review_threshold,
            min_threshold=_MIN_REVIEW_THRESHOLD,
            now=datetime.now(UTC),
        )

        # Only the worker that actually flipped the org to ACTIVE releases its
        # held payouts; a lost race returns None and does nothing.
        if confirmed is not None and confirmed.account_id is not None:
            enqueue_job(
                "payout.release_held_payouts",
                account_id=confirmed.account_id,
            )
        if confirmed is not None:
            enqueue_job(
                "organization_domain.register_organization_payment_method_domains",
                organization_id=confirmed.id,
            )

        return confirmed

    async def get_activation_readiness(
        self, session: AsyncReadSession, organization: Organization
    ) -> ActivationReadiness:
        """Checklist of gates that must pass for CREATED → ACTIVE.

        Used by automated activation (`maybe_activate`) and the backoffice
        Activate dialog. Review approval is listed separately from onboarding
        (details, payout account, owner identity).
        """
        payout_account: PayoutAccount | None = None
        if organization.payout_account_id is not None:
            payout_account_repository = PayoutAccountRepository.from_session(session)
            payout_account = await payout_account_repository.get_by_id(
                organization.payout_account_id,
            )

        organization_repository = OrganizationRepository.from_session(session)
        owner_user = await organization_repository.get_owner_user(organization)

        review_repository = OrganizationReviewRepository.from_session(session)
        review = await review_repository.get_by_organization(organization.id)

        return ActivationReadiness(
            requirements=(
                ActivationRequirement(
                    ActivationGate.details,
                    None
                    if organization.details_submitted_at and organization.details
                    else "Organization details have not been submitted",
                ),
                ActivationRequirement(
                    ActivationGate.payout_account,
                    _payout_account_missing(payout_account),
                ),
                ActivationRequirement(
                    ActivationGate.owner_identity, _owner_identity_missing(owner_user)
                ),
                ActivationRequirement(ActivationGate.review, _review_missing(review)),
            ),
        )

    async def maybe_activate(
        self, session: AsyncSession, organization: Organization
    ) -> bool:
        """Transition CREATED → ACTIVE when every onboarding gate passes.

        Gates: status is CREATED and every `get_activation_readiness`
        requirement passes (details submitted, payout account ready, owner
        identity verified, review approved).

        Idempotent — safe to call from automated triggers (AI review, Stripe
        ``account.updated``, identity verification). Returns True iff the org
        was transitioned.

        Re-activation from DENIED/BLOCKED is synchronous and explicit, via
        `approve_appeal` (post-appeal-approval) or `backoffice_approve`
        (admin override). Webhooks never transition out of DENIED — the org's
        current status is the sole source of truth for what's authorized.
        """
        if organization.status != OrganizationStatus.CREATED:
            return False

        readiness = await self.get_activation_readiness(session, organization)
        if not readiness.is_ready:
            return False

        self.set_status(organization, OrganizationStatus.ACTIVE)
        if organization.initially_reviewed_at is None:
            # First activation: keep the small default threshold so the next
            # review fires quickly once the merchant starts taking payments.
            organization.initially_reviewed_at = datetime.now(UTC)
        else:
            organization.next_review_threshold = max(
                organization.next_review_threshold * 2, _MIN_REVIEW_THRESHOLD
            )
        session.add(organization)
        log.info(
            "organization.maybe_activate.activated",
            organization_id=str(organization.id),
            slug=organization.slug,
        )
        return True

    async def backoffice_submit_and_maybe_activate(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> BackofficeActivationResult:
        """Complete review submission from backoffice, then try `maybe_activate`.

        Does not force ``CREATED → ACTIVE``. If onboarding or review is still
        incomplete after submission, the org stays ``CREATED`` until a later
        `maybe_activate` (review agent, payout account, identity webhook).
        """
        if organization.status != OrganizationStatus.CREATED:
            raise OrganizationError(
                f"Cannot activate organization {organization.id}: requires "
                f"CREATED status, got {organization.status.get_display_name()}.",
                409,
            )

        submitted_for_review = organization.details_submitted_at is None
        if submitted_for_review:
            await self.submit_for_review(session, organization)

        if await self.maybe_activate(session, organization):
            return BackofficeActivationResult.activated
        if submitted_for_review:
            return BackofficeActivationResult.submitted_for_review
        return BackofficeActivationResult.still_incomplete

    async def _reactivate_organization(
        self,
        session: AsyncSession,
        organization: Organization,
        *,
        note: str,
        reason: str | None,
        next_review_threshold: int | None = None,
        author: BackofficeUser | None = None,
    ) -> OrganizationStatus:
        """Synchronously transition a DENIED/BLOCKED org to ACTIVE or CREATED.

        Goes to ACTIVE if every onboarding gate passes; otherwise to CREATED so
        the merchant can finish Stripe onboarding (a later `maybe_activate`
        then promotes them to ACTIVE).
        """
        if next_review_threshold is None:
            next_review_threshold = FIRST_REVIEW_THRESHOLD_CENTS

        readiness = await self.get_activation_readiness(session, organization)
        is_ready = readiness.onboarding_ready
        target_status = (
            OrganizationStatus.ACTIVE if is_ready else OrganizationStatus.CREATED
        )

        full_note = note
        if not is_ready:
            full_note += (
                " Status reverted to created — pending Stripe Identity and "
                "Stripe Connect Express completion before activation."
            )

        self.set_status(organization, target_status)
        organization.next_review_threshold = next_review_threshold
        _append_internal_note(
            session, organization, full_note, reason=reason, author=author
        )

        if organization.initially_reviewed_at is None:
            organization.initially_reviewed_at = datetime.now(UTC)

        session.add(organization)
        return target_status

    async def backoffice_approve(
        self,
        session: AsyncSession,
        organization: Organization,
        next_review_threshold: int | None = None,
        *,
        reason: str | None = None,
        internal_note: str | None = None,
        staff_user: BackofficeUser,
    ) -> Organization:
        """Backoffice override to re-activate a DENIED or BLOCKED organization.

        Use for support-contact escalations where an admin overrides a denial
        without going through the appeal flow (or after the AI auto-rejected
        an appeal). Synchronously transitions to ACTIVE if onboarding is
        complete, otherwise to CREATED.

        If a review with a submitted appeal exists, the appeal is recorded
        as APPROVED so the merchant's frontend reflects it, and any open appeal
        support case is closed as approved

        ``internal_note`` overrides the default reactivation note (and omits the
        reason line) so callers can record a context-specific note instead — the
        appeal flow points to the support case rather than repeating its reason.

        ``reason`` is optional and, when set, becomes the merchant-facing body of
        the appeal decision message on the support case. The appeal flow keeps it
        optional (the staff-facing override reason is recorded separately); the
        org-level reactivation passes its required override reason through here.
        """
        notes = {
            OrganizationStatus.DENIED: "Organization reactivated from denied.",
            OrganizationStatus.BLOCKED: "Organization unblocked.",
        }
        if organization.status not in notes:
            raise OrganizationError(
                "backoffice_approve requires DENIED or BLOCKED status, got "
                f"{organization.status.get_display_name()}.",
                400,
            )

        review_repository = OrganizationReviewRepository.from_session(session)
        review = await review_repository.get_by_organization(organization.id)
        if review is not None:
            if (
                review.appeal_submitted_at
                and review.appeal_decision != OrganizationReview.AppealDecision.APPROVED
            ):
                review.appeal_decision = OrganizationReview.AppealDecision.APPROVED
                review.appeal_reviewed_at = datetime.now(UTC)
                session.add(review)
            await appeal_case_service.approve_open_case(
                session, review, staff_user=staff_user, reason=reason
            )

        note = (
            internal_note if internal_note is not None else notes[organization.status]
        )
        target_status = await self._reactivate_organization(
            session,
            organization,
            note=note,
            reason=None if internal_note is not None else reason,
            next_review_threshold=next_review_threshold,
            author=staff_user,
        )
        log.info(
            "organization.backoffice_approve.activated"
            if target_status == OrganizationStatus.ACTIVE
            else "organization.backoffice_approve.reverted_to_created",
            organization_id=str(organization.id),
            slug=organization.slug,
        )
        return organization

    async def add_internal_note(
        self,
        session: AsyncSession,
        organization: Organization,
        message: str,
        *,
        author: BackofficeUser | None = None,
    ) -> None:
        """Append a timestamped, admin-only internal note (append-only)."""
        _append_internal_note(session, organization, message, author=author)
        session.add(organization)

    async def handle_ongoing_review_verdict(
        self,
        session: AsyncSession,
        organization: Organization,
        verdict: ReviewVerdict,
    ) -> bool:
        """Handle AI agent verdict for an ongoing threshold review.

        Returns True if THIS worker auto-approved (won the race). Returns
        False otherwise — either the verdict was not APPROVE, the org was
        not in REVIEW, or another concurrent worker already confirmed it.
        Only the winner should record the agent decision and side-effects.
        """
        is_eligible = (
            organization.status == OrganizationStatus.REVIEW
            and verdict == ReviewVerdict.APPROVE
        )
        if not is_eligible:
            return False

        confirmed = await self.confirm_organization_reviewed(session, organization)
        return confirmed is not None

    async def deny_organization(
        self,
        session: AsyncSession,
        organization: Organization,
        *,
        stripe_reject_reason: StripeAccountRejectReason | None = None,
    ) -> Organization:
        self.set_status(organization, OrganizationStatus.DENIED)
        session.add(organization)

        self._enqueue_cancel_pending_payouts(organization)
        polar_self_service.enqueue_revoke_subscription(organization_id=organization.id)
        if stripe_reject_reason is not None:
            self._enqueue_reject_stripe_account(organization, stripe_reject_reason)

        # If there's a pending appeal, mark it as rejected
        review_repository = OrganizationReviewRepository.from_session(session)
        review = await review_repository.get_by_organization(organization.id)
        if review and review.appeal_submitted_at and review.appeal_decision is None:
            review.appeal_decision = OrganizationReview.AppealDecision.REJECTED
            review.appeal_reviewed_at = datetime.now(UTC)
            session.add(review)

        return organization

    async def snooze_organization(
        self,
        session: AsyncSession,
        organization: Organization,
        *,
        days: int,
        snooze_type: SnoozeType,
        reason: str | None = None,
        author: BackofficeUser | None = None,
    ) -> Organization:
        """Snooze an organization under review for ``days`` days.

        Two modes are supported via ``snooze_type``:

        * ``TIME_BASED``: the org returns to REVIEW automatically once the
          deadline passes (handled by the ``organization.unsnooze_expired``
          periodic task).
        * ``NEXT_SALE``: the org stays snoozed past the deadline until the
          next sale arrives, which triggers re-review via
          ``check_review_threshold``.
        """
        if organization.status != OrganizationStatus.REVIEW:
            raise OrganizationError(
                "Only organizations under review can be snoozed.", 403
            )

        if not SNOOZE_MIN_DAYS <= days <= SNOOZE_MAX_DAYS:
            raise OrganizationError(
                f"Snooze duration must be between {SNOOZE_MIN_DAYS} and "
                f"{SNOOZE_MAX_DAYS} days.",
                400,
            )

        self.set_status(organization, OrganizationStatus.SNOOZED)
        organization.snooze_count += 1
        organization.snoozed_until = datetime.now(UTC) + timedelta(days=days)
        organization.snooze_type = snooze_type

        trigger = (
            "auto re-review afterwards"
            if snooze_type == SnoozeType.TIME_BASED
            else "re-review on next sale afterwards"
        )
        _append_internal_note(
            session,
            organization,
            f"Organization snoozed (#{organization.snooze_count}) "
            f"for {days} day(s) — {trigger}.",
            reason=reason,
            author=author,
        )
        session.add(organization)
        return organization

    async def unsnooze_organization(
        self,
        session: AsyncSession,
        organization: Organization,
    ) -> Organization:
        """Manually move a snoozed organization back to review."""
        if organization.status != OrganizationStatus.SNOOZED:
            raise OrganizationError("Only snoozed organizations can be unsnoozed.", 403)

        await self._exit_snooze_to_review(session, organization)
        return organization

    async def unsnooze_expired_organizations(
        self, session: AsyncSession
    ) -> Sequence[Organization]:
        """Auto-unsnooze TIME_BASED snoozes whose deadline has passed.

        Run periodically by a worker. Returns the orgs transitioned.
        """
        repository = OrganizationRepository.from_session(session)
        candidates = await repository.get_expired_time_based_snoozes(datetime.now(UTC))
        transitioned: list[Organization] = []
        for organization in candidates:
            # Skip if a concurrent admin action already moved the org out of
            # SNOOZED — set_status would raise InvalidStatusTransitionError
            # and abort the whole batch otherwise.
            if organization.status != OrganizationStatus.SNOOZED:
                continue
            await self._exit_snooze_to_review(session, organization)
            transitioned.append(organization)
        return transitioned

    async def offboard_expired_organizations(
        self, session: AsyncSession
    ) -> Sequence[Organization]:
        """Enqueue a per-org job for each offboarding org past the wind-down floor.

        The cron only filters on when the org entered offboarding. Each
        follow-up job re-checks the last paid order so a payment still inside
        the chargeback window blocks the terminal transition. Returns the
        organizations enqueued.
        """
        repository = OrganizationRepository.from_session(session)
        cutoff = datetime.now(UTC) - settings.ORGANIZATION_OFFBOARDING_PERIOD
        candidates = await repository.get_offboarding_past_period(cutoff)
        log.info(
            "offboard_expired.candidates",
            count=len(candidates),
            cutoff=cutoff.isoformat(),
        )
        # Orgs blocked by a recent payment stay in the candidate set until their
        # chargeback window closes, so a saturated batch could keep newly
        # eligible orgs waiting behind them.
        if len(candidates) == OFFBOARD_EXPIRED_BATCH_SIZE:
            log.warning(
                "offboard_expired.batch_saturated",
                limit=OFFBOARD_EXPIRED_BATCH_SIZE,
            )
        for organization in candidates:
            enqueue_job(
                "organization.offboard_expired_one",
                organization_id=organization.id,
            )
        return candidates

    async def complete_expired_offboarding(
        self, session: AsyncSession, organization_id: UUID
    ) -> Organization | None:
        """Transition one offboarding org to offboarded if both gates have elapsed.

        Locks the org row. Skips if status changed, or if the later of last
        paid (not fully refunded) order and offboarding-entry is still inside
        the offboarding period.
        """
        repository = OrganizationRepository.from_session(session)
        organization = await repository.get_by_id(organization_id, for_update=True)
        if (
            organization is None
            or organization.status != OrganizationStatus.OFFBOARDING
        ):
            return None

        cutoff = datetime.now(UTC) - settings.ORGANIZATION_OFFBOARDING_PERIOD
        last_paid_order_at = await repository.get_last_paid_order_at(organization.id)
        status_entered_at = organization.status_updated_at or organization.created_at
        anchor = (
            max(last_paid_order_at, status_entered_at)
            if last_paid_order_at is not None
            else status_entered_at
        )
        if anchor > cutoff:
            log.info(
                "offboard_expired.skipped_recent_order",
                organization_id=str(organization.id),
                last_paid_order_at=(
                    last_paid_order_at.isoformat() if last_paid_order_at else None
                ),
            )
            return None

        self._transition_to_offboarded(
            session,
            organization,
            "Automatically offboarded after the offboarding period elapsed.",
        )
        return organization

    async def cancel_expired_organizations_subscriptions(
        self, session: AsyncSession
    ) -> Sequence[Organization]:
        """Enqueue a per-org cancellation job for each organization denied,
        blocked, or offboarded past the cancellation delay that still has
        billable or paused subscriptions. Returns the organizations enqueued.
        """
        repository = OrganizationRepository.from_session(session)
        cutoff = (
            datetime.now(UTC) - settings.ORGANIZATION_SUBSCRIPTION_CANCELLATION_DELAY
        )
        organizations = await repository.get_status_cancellation_expired(cutoff)
        for organization in organizations:
            enqueue_job(
                "subscription.cancel_for_organization",
                organization_id=organization.id,
            )
        return organizations

    async def set_organization_offboarded(
        self,
        session: AsyncSession,
        organization: Organization,
        *,
        author: BackofficeUser | None = None,
    ) -> Organization:
        """Manually transition an offboarding org to the terminal offboarded state.

        Same effect as the auto-offboard cron, but triggered from the
        backoffice — used to complete offboarding before the wind-down period
        has fully elapsed.
        """
        if organization.status != OrganizationStatus.OFFBOARDING:
            raise OrganizationError(
                "Only organizations that are offboarding can be set to offboarded.",
                403,
            )
        self._transition_to_offboarded(
            session,
            organization,
            "Manually offboarded from the backoffice.",
            author=author,
        )
        return organization

    def _transition_to_offboarded(
        self,
        session: AsyncSession,
        organization: Organization,
        note: str,
        *,
        author: BackofficeUser | None = None,
    ) -> None:
        self.set_status(organization, OrganizationStatus.OFFBOARDED)
        _append_internal_note(session, organization, note, author=author)
        session.add(organization)
        enqueue_job("organization.offboarded", organization_id=organization.id)

    async def _exit_snooze_to_review(
        self, session: AsyncSession, organization: Organization
    ) -> None:
        self.set_status(organization, OrganizationStatus.REVIEW)
        organization.snoozed_until = None
        organization.snooze_type = None
        session.add(organization)
        enqueue_job("organization.under_review", organization_id=organization.id)

    async def set_organization_under_review(
        self,
        session: AsyncSession,
        organization: Organization,
        *,
        actor_type: ActorType,
        backoffice_reviewer: BackofficeUser | None = None,
        enqueue_review: bool = True,
    ) -> Organization:
        self.set_status(organization, OrganizationStatus.REVIEW)
        # Drop stale snooze metadata when coming from SNOOZED.
        organization.snoozed_until = None
        organization.snooze_type = None
        session.add(organization)

        # Record a manual ESCALATE decision so the agent knows not to auto-act
        review_repository = AgentReviewRepository.from_session(session)
        await review_repository.deactivate_current_decisions(organization.id)
        await review_repository.save_review_decision(
            organization_id=organization.id,
            actor_type=actor_type,
            backoffice_reviewer=backoffice_reviewer,
            decision=DecisionType.ESCALATE,
            review_context=ReviewContext.MANUAL,
        )

        if enqueue_review:
            enqueue_job("organization.under_review", organization_id=organization.id)
        return organization

    async def sync_payout_account_website(
        self,
        session: AsyncSession,
        organization: Organization,
        payout_account_id: uuid.UUID | None = None,
    ) -> str | None:
        """Put the organization's website on a Stripe connected account.

        Stripe requires one connected account per website, and reads that
        website from the account itself. Defaults to the account the
        organization currently uses. Returns the Stripe account id the website
        was pushed to.
        """
        payout_account_id = payout_account_id or organization.payout_account_id
        if payout_account_id is None:
            log.info(
                "organization.sync_payout_account_website.skipped",
                reason="no_payout_account",
                organization_id=str(organization.id),
            )
            return None

        website = organization.website.strip() if organization.website else ""
        if not website:
            log.info(
                "organization.sync_payout_account_website.skipped",
                reason="no_website",
                organization_id=str(organization.id),
            )
            return None

        payout_account_repository = PayoutAccountRepository.from_session(session)
        payout_account = await payout_account_repository.get_by_id(payout_account_id)
        if payout_account is None or payout_account.stripe_id is None:
            log.info(
                "organization.sync_payout_account_website.skipped",
                reason="no_stripe_account",
                organization_id=str(organization.id),
            )
            return None

        # InvalidRequestError is a deterministic rejection (a URL Stripe won't
        # accept, an account missing required fields): retrying can't succeed,
        # so log instead of raising.
        try:
            await stripe_service.update_account_website(
                payout_account.stripe_id, website
            )
        except stripe_lib.InvalidRequestError as e:
            log.warning(
                "organization.sync_payout_account_website.rejected",
                organization_id=str(organization.id),
                stripe_account_id=payout_account.stripe_id,
                error=str(e),
            )
            return None

        return payout_account.stripe_id

    async def evaluate_website_risk(
        self,
        session: AsyncSession,
        organization: Organization,
        *,
        idempotency_key: str,
    ) -> None:
        # Gate the whole feature on the receiving side being configured.
        if not settings.STRIPE_ACCOUNT_RISK_WEBHOOK_SECRET:
            log.info(
                "organization.evaluate_website_risk.skipped",
                reason="webhook_secret_not_configured",
                organization_id=str(organization.id),
            )
            return

        website = organization.website.strip() if organization.website else ""
        if not website:
            log.info(
                "organization.evaluate_website_risk.skipped",
                reason="no_website",
                organization_id=str(organization.id),
            )
            return

        try:
            result = await stripe_service.create_website_risk_evaluation(
                website, idempotency_key=idempotency_key
            )
        except stripe_lib.InvalidRequestError as e:
            log.warning(
                "organization.evaluate_website_risk.rejected",
                step="create_evaluation",
                organization_id=str(organization.id),
                website=website,
                error=str(e),
            )
            return

        evaluation_id = result.get("id")
        if not isinstance(evaluation_id, str) or not evaluation_id:
            log.warning(
                "organization.evaluate_website_risk.missing_id",
                organization_id=str(organization.id),
                website=website,
            )
            return

        await risk_signal_service.record(
            session,
            organization,
            source=OrganizationRiskSignal.Source.STRIPE,
            type=OrganizationRiskSignal.Type.FRAUDULENT_WEBSITE,
            risk_level=OrganizationRiskSignal.RiskLevel.UNKNOWN,
            account_evaluation_id=evaluation_id,
        )

    async def handle_account_risk_signal(
        self,
        session: AsyncSession,
        signal: AccountRiskSignal,
    ) -> None:
        """Store an actionable Stripe risk signal and flag the org for a human.

        Only elevated/highest signals are stored. Until we build signal triage,
        we also pull a live org into review, so a high-risk signal isn't sitting
        in a table nobody reads yet. We never auto-block.
        """
        if isinstance(signal, WebsiteRiskSignal):
            await self._handle_website_risk_signal(session, signal)
            return

        await self._handle_merchant_risk_signal(session, signal)

    async def _handle_website_risk_signal(
        self,
        session: AsyncSession,
        signal: WebsiteRiskSignal,
    ) -> None:
        risk_signal_repository = OrganizationRiskSignalRepository.from_session(session)
        pending = await risk_signal_repository.get_by_account_evaluation(
            signal.evaluation_id
        )
        if pending is None:
            log.warning(
                "Risk signal for unknown website evaluation",
                evaluation_id=signal.evaluation_id,
            )
            raise UnknownAccountRiskEvaluation(signal.evaluation_id)

        if signal.risk_level not in ACTIONABLE_RISK_LEVELS:
            await risk_signal_repository.soft_delete(pending)
            return

        repository = OrganizationRepository.from_session(session)
        organization = await repository.get_by_id(
            pending.organization_id, include_blocked=True
        )
        if organization is None:
            return
        await risk_signal_repository.update(
            pending,
            update_dict={
                "risk_level": signal.risk_level,
                "description": signal.description,
                "payload": signal.payload,
            },
        )
        if organization.status == OrganizationStatus.ACTIVE:
            await self.set_organization_under_review(
                session,
                organization,
                actor_type=ActorType.STRIPE,
                enqueue_review=False,
            )

    async def _handle_merchant_risk_signal(
        self,
        session: AsyncSession,
        signal: MerchantRiskSignal,
    ) -> None:
        if signal.risk_level not in ACTIONABLE_RISK_LEVELS:
            return

        payout_account_repository = PayoutAccountRepository.from_session(session)
        payout_account = await payout_account_repository.get_by_stripe_id(
            signal.account_id
        )
        if payout_account is None:
            log.warning(
                "Risk signal for unknown organization",
                stripe_account_id=signal.account_id,
            )
            return

        repository = OrganizationRepository.from_session(session)
        organizations = await repository.get_all_by_payout_account(payout_account.id)
        for organization in organizations:
            await risk_signal_service.record(
                session,
                organization,
                source=OrganizationRiskSignal.Source.STRIPE,
                type=OrganizationRiskSignal.Type.FRAUDULENT_MERCHANT,
                risk_level=signal.risk_level,
                description=signal.description,
                payload=signal.payload,
            )
            if organization.status == OrganizationStatus.ACTIVE:
                await self.set_organization_under_review(
                    session,
                    organization,
                    actor_type=ActorType.STRIPE,
                    enqueue_review=False,
                )

    async def set_organization_offboarding(
        self,
        session: AsyncSession,
        organization: Organization,
        *,
        reason: str | None = None,
        author: BackofficeUser | None = None,
    ) -> Organization:
        if organization.status not in (
            OrganizationStatus.REVIEW,
            OrganizationStatus.DENIED,
        ):
            raise OrganizationError(
                "Only organizations under review or denied can be set to offboarding.",
                403,
            )
        self.set_status(organization, OrganizationStatus.OFFBOARDING)
        _append_internal_note(
            session,
            organization,
            "Organization set to offboarding.",
            reason=reason,
            author=author,
        )
        session.add(organization)
        self._enqueue_cancel_pending_payouts(organization)
        return organization

    def get_payment_status(self, organization: Organization) -> PaymentStatusResponse:
        """Get payment status and onboarding steps for an organization."""
        return PaymentStatusResponse(
            payment_ready=organization.can_accept_payments,
            organization_status=organization.status,
            onboarding_resubmission_requested_at=organization.onboarding_resubmission_requested_at,
        )

    async def get_ai_review(
        self, session: AsyncSession, organization: Organization
    ) -> OrganizationReview | None:
        """Get the existing AI review for an organization, if any.

        The actual AI review is triggered asynchronously via a background
        task when organization details are submitted for review.
        """
        repository = OrganizationReviewRepository.from_session(session)
        return await repository.get_by_organization(organization.id)

    async def get_review_state(
        self,
        session: AsyncReadSession,
        organization: Organization,
        auth_subject: AuthSubject[Platform | User | Organization] | None = None,
    ) -> OrganizationReviewState:
        """Build the merchant self-review checklist state.

        Pre-submission, the response surfaces gating checks that block
        submission until resolved. Once submitted, ``submitted_at`` is set
        and the response also carries the AI verdict and any appeal state.
        """
        payout_account: PayoutAccount | None = None
        if organization.payout_account_id is not None:
            payout_account_repository = PayoutAccountRepository.from_session(session)
            payout_account = await payout_account_repository.get_by_id(
                organization.payout_account_id
            )

        organization_repository = OrganizationRepository.from_session(session)
        owner_user = await organization_repository.get_owner_user(organization)

        # Identity verification is the owner's to complete. When a non-owner
        # member is viewing, surface that they can't action it
        current_user = (
            auth_subject.subject
            if auth_subject is not None and is_user(auth_subject)
            else None
        )
        identity_restricted = current_user is not None and not (
            owner_user is not None and current_user.id == owner_user.id
        )

        review_repository = OrganizationReviewRepository.from_session(session)
        review = await review_repository.get_by_organization(organization.id)

        # Run the HTTP-bound product-URL check concurrently with the DB-bound
        # builders so the outbound fetch overlaps with the rest of the work.
        product_url_task = asyncio.create_task(
            self._build_product_url_check(organization)
        )
        product_configuration_check = await self._build_product_configuration_check(
            session, organization
        )
        setup_readiness_check = await self._build_setup_readiness_check(
            session, organization
        )

        preliminary_steps = [
            product_configuration_check,
            setup_readiness_check,
            self._build_identity_verification_check(
                owner_user, restricted=identity_restricted
            ),
            self._build_payout_account_check(payout_account),
            self._build_product_description_check(organization),
            await product_url_task,
            await self._build_email_check(session, organization),
        ]

        submitted_at = organization.details_submitted_at
        is_blocked = any(
            step.status
            in (
                OrganizationReviewCheckStatus.FAILED,
                OrganizationReviewCheckStatus.PENDING,
            )
            for step in preliminary_steps
        )
        can_submit = submitted_at is None and not is_blocked

        verdict: OrganizationReviewVerdict | None = None
        appeal: OrganizationReviewAppeal | None = None
        if review is not None:
            if review.verdict == OrganizationReview.Verdict.PASS:
                verdict = "pass"
            elif review.verdict == OrganizationReview.Verdict.FAIL:
                verdict = "fail"
            if review.appeal_submitted_at is not None:
                appeal = OrganizationReviewAppeal(
                    submitted_at=review.appeal_submitted_at,
                    reviewed_at=review.appeal_reviewed_at,
                    decision=review.appeal_decision,
                )

        return OrganizationReviewState(
            can_submit=can_submit,
            submitted_at=submitted_at,
            verdict=verdict,
            appeal=appeal,
            preliminary_steps=preliminary_steps,
        )

    @staticmethod
    def _not_started_check(
        key: OrganizationReviewCheckKey,
    ) -> OrganizationReviewCheck:
        return OrganizationReviewCheck(
            key=key,
            status=OrganizationReviewCheckStatus.PENDING,
            reasons=[OrganizationReviewCheckReason.NOT_STARTED],
        )

    @staticmethod
    def _passed_check(key: OrganizationReviewCheckKey) -> OrganizationReviewCheck:
        return OrganizationReviewCheck(
            key=key, status=OrganizationReviewCheckStatus.PASSED
        )

    async def _build_email_check(
        self, session: AsyncReadSession, organization: Organization
    ) -> OrganizationReviewCheck:
        key = OrganizationReviewCheckKey.IDENTITY_EMAIL
        if not organization.email:
            return self._not_started_check(key)

        reasons: list[OrganizationReviewCheckReason] = []
        if not await organization_email_service.is_verified(session, organization):
            reasons.append(OrganizationReviewCheckReason.IDENTITY_EMAIL_UNVERIFIED)

        try:
            email_domain = email_validator.validate_email(
                organization.email, check_deliverability=False
            ).domain
        except email_validator.EmailNotValidError:
            email_domain = None

        if email_domain:
            website_domain = _website_domain(organization.website)
            if email_domain in settings.PERSONAL_EMAIL_DOMAINS:
                reasons.append(OrganizationReviewCheckReason.IDENTITY_PERSONAL_EMAIL)
            if (
                website_domain
                and not _email_domain_matches_website(email_domain, website_domain)
                and not _is_hosted_website_domain(website_domain)
            ):
                reasons.append(OrganizationReviewCheckReason.IDENTITY_DOMAIN_MISMATCH)

        if not reasons:
            return self._passed_check(key)
        status = (
            OrganizationReviewCheckStatus.PENDING
            if OrganizationReviewCheckReason.IDENTITY_EMAIL_UNVERIFIED in reasons
            else OrganizationReviewCheckStatus.WARNING
        )
        return OrganizationReviewCheck(key=key, status=status, reasons=reasons)

    async def _build_product_url_check(
        self, organization: Organization
    ) -> OrganizationReviewCheck:
        key = OrganizationReviewCheckKey.PRODUCT_URL
        if not organization.website:
            return self._not_started_check(key)

        result = await check_url_reachable(organization.website)
        if not result.reachable:
            return OrganizationReviewCheck(
                key=key,
                status=OrganizationReviewCheckStatus.FAILED,
                reasons=[OrganizationReviewCheckReason.PRODUCT_URL_UNREACHABLE],
                value=organization.website,
            )

        return OrganizationReviewCheck(
            key=key,
            status=OrganizationReviewCheckStatus.PASSED,
            value=organization.website,
        )

    def _build_identity_verification_check(
        self, owner_user: User | None, *, restricted: bool = False
    ) -> OrganizationReviewCheck:
        key = OrganizationReviewCheckKey.IDENTITY_STRIPE_VERIFICATION
        check = self._owner_identity_check(owner_user, key)
        if restricted and check.status != OrganizationReviewCheckStatus.PASSED:
            return OrganizationReviewCheck(
                key=key,
                status=check.status,
                reasons=[OrganizationReviewCheckReason.NOT_AUTHORIZED],
            )
        return check

    def _owner_identity_check(
        self, owner_user: User | None, key: OrganizationReviewCheckKey
    ) -> OrganizationReviewCheck:
        if owner_user is None:
            return self._not_started_check(key)

        status = owner_user.identity_verification_status
        match status:
            case IdentityVerificationStatus.verified:
                return self._passed_check(key)
            case IdentityVerificationStatus.pending:
                return OrganizationReviewCheck(
                    key=key,
                    status=OrganizationReviewCheckStatus.PENDING,
                    reasons=[OrganizationReviewCheckReason.EXTERNAL_PENDING],
                )
            case IdentityVerificationStatus.failed:
                return OrganizationReviewCheck(
                    key=key,
                    status=OrganizationReviewCheckStatus.FAILED,
                    reasons=[OrganizationReviewCheckReason.IDENTITY_REJECTED],
                )
            case IdentityVerificationStatus.unverified:
                return self._not_started_check(key)
            case _:
                assert_never(status)

    def _build_product_description_check(
        self, organization: Organization
    ) -> OrganizationReviewCheck:
        key = OrganizationReviewCheckKey.PRODUCT_DESCRIPTION
        description = organization.details.get("product_description")
        # ``details`` is JSONB — defend against non-string values written by
        # legacy migrations or backoffice tooling.
        if not isinstance(description, str) or not description.strip():
            return self._not_started_check(key)
        # Mirrors OrganizationReviewSubmissionDetails: min_length=30 after strip.
        if len(description.strip()) < 30:
            return OrganizationReviewCheck(
                key=key,
                status=OrganizationReviewCheckStatus.FAILED,
                reasons=[OrganizationReviewCheckReason.IN_PROGRESS],
            )
        return self._passed_check(key)

    def _build_payout_account_check(
        self, payout_account: PayoutAccount | None
    ) -> OrganizationReviewCheck:
        key = OrganizationReviewCheckKey.PAYOUT_ACCOUNT
        if payout_account is None:
            return self._not_started_check(key)
        if payout_account.is_payout_ready:
            return self._passed_check(key)
        # Reserve PAYOUTS_DISABLED for the case where Stripe explicitly blocked
        # payouts on an otherwise-complete account; everything else (incomplete
        # onboarding, charges off, missing details) is a requirements gap that
        # the merchant can resolve by finishing Stripe Connect.
        stripe_blocked_payouts = (
            payout_account.is_details_submitted
            and payout_account.is_charges_enabled
            and not payout_account.is_payouts_enabled
        )
        reason = (
            OrganizationReviewCheckReason.PAYOUT_ACCOUNT_PAYOUTS_DISABLED
            if stripe_blocked_payouts
            else OrganizationReviewCheckReason.PAYOUT_ACCOUNT_REQUIREMENTS_DUE
        )
        return OrganizationReviewCheck(
            key=key,
            status=OrganizationReviewCheckStatus.FAILED,
            reasons=[reason],
        )

    async def _build_product_configuration_check(
        self, session: AsyncReadSession, organization: Organization
    ) -> OrganizationReviewCheck:
        key = OrganizationReviewCheckKey.PRODUCT_CONFIGURATION
        product_repository = ProductRepository.from_session(session)
        product_count = await product_repository.count_by_organization_id(
            organization.id, is_archived=False
        )
        if product_count == 0:
            return self._not_started_check(key)
        return self._passed_check(key)

    async def _build_setup_readiness_check(
        self, session: AsyncReadSession, organization: Organization
    ) -> OrganizationReviewCheck:
        """Setup readiness passes when the merchant has at least one
        checkout link and every live checkout link is auto-fulfillable
        (it sets a success_url so the merchant handles fulfillment via
        redirect, or every product on it sells a Polar-fulfilled benefit),
        or has both an organization access token and a webhook endpoint.

        Every live link is a purchasable surface, so a single link where
        some product has neither a benefit nor a success_url covering it
        means a customer can pay without receiving anything. That's treated
        as in-progress (PENDING) rather than an error: the merchant simply
        hasn't finished setting up delivery. It still blocks submission
        (PENDING gates like FAILED), but the onboarding UI guides the
        merchant to add a benefit or a success_url instead of surfacing a
        scary "invalid" state. The underlying `checkout_link` sub-check
        stays FAILED so internal review can still see a link isn't
        fulfillable.

        An access token without a webhook is a non-blocking warning rather
        than a failure: the merchant can still fulfill via success_url +
        API calls, we just can't observe state changes (refunds,
        cancellations) without webhooks during review. That warning wins
        over an unfulfillable checkout link, so a merchant who started the
        no-code path and then switched to the API isn't gated on a webhook
        we only recommend. Aggregate checks expose per-component state via
        `sub_checks`; the parent `status` remains the source of truth for
        gating.
        """
        key = OrganizationReviewCheckKey.SETUP_READINESS

        checkout_link_repository = CheckoutLinkRepository.from_session(session)
        access_token_repository = OrganizationAccessTokenRepository.from_session(
            session
        )
        webhook_repository = WebhookEndpointRepository.from_session(session)

        has_any_checkout_link = await checkout_link_repository.has_any(organization.id)
        has_unfulfillable_checkout_link = (
            await checkout_link_repository.has_unfulfillable(
                organization.id, _CHECKOUT_FULFILLABLE_BENEFITS
            )
        )
        all_checkout_links_fulfillable = (
            has_any_checkout_link and not has_unfulfillable_checkout_link
        )
        has_access_token = await access_token_repository.has_by_organization_id(
            organization.id
        )
        has_webhook = await webhook_repository.has_by_organization_id(organization.id)

        def _sub(
            sub_key: OrganizationReviewSubCheckKey, ok: bool
        ) -> OrganizationReviewSubCheck:
            return OrganizationReviewSubCheck(
                key=sub_key,
                status=OrganizationReviewCheckStatus.PASSED
                if ok
                else OrganizationReviewCheckStatus.PENDING,
                reasons=[] if ok else [OrganizationReviewCheckReason.NOT_STARTED],
            )

        if all_checkout_links_fulfillable:
            checkout_link_sub = _sub(
                OrganizationReviewSubCheckKey.SETUP_READINESS_CHECKOUT_LINK,
                True,
            )
        elif has_any_checkout_link:
            # The merchant has a checkout link that can't deliver on every
            # product: no success_url, and at least one product sells no
            # fulfillable benefit. Treat as a hard failure so the row
            # surfaces it clearly; the parent rollup still falls back to
            # PASSED if the API path is fully configured.
            checkout_link_sub = OrganizationReviewSubCheck(
                key=OrganizationReviewSubCheckKey.SETUP_READINESS_CHECKOUT_LINK,
                status=OrganizationReviewCheckStatus.FAILED,
                reasons=[
                    OrganizationReviewCheckReason.SETUP_READINESS_CHECKOUT_LINK_NOT_FULFILLABLE
                ],
            )
        else:
            checkout_link_sub = _sub(
                OrganizationReviewSubCheckKey.SETUP_READINESS_CHECKOUT_LINK,
                False,
            )
        access_token_sub = _sub(
            OrganizationReviewSubCheckKey.SETUP_READINESS_ACCESS_TOKEN,
            has_access_token,
        )

        # Webhook escalates to WARNING (not just PENDING) when the merchant
        # has chosen the API path: at that point we expect a webhook for
        # observability, and its absence is a non-blocking flag rather than
        # a "not started yet" state.
        if has_access_token and not has_webhook:
            webhook_sub = OrganizationReviewSubCheck(
                key=OrganizationReviewSubCheckKey.SETUP_READINESS_WEBHOOK,
                status=OrganizationReviewCheckStatus.WARNING,
                reasons=[OrganizationReviewCheckReason.SETUP_READINESS_WEBHOOK_MISSING],
            )
        else:
            webhook_sub = _sub(
                OrganizationReviewSubCheckKey.SETUP_READINESS_WEBHOOK, has_webhook
            )

        api_path_passed = (
            access_token_sub.status == OrganizationReviewCheckStatus.PASSED
            and webhook_sub.status == OrganizationReviewCheckStatus.PASSED
        )

        if (
            checkout_link_sub.status == OrganizationReviewCheckStatus.PASSED
            or api_path_passed
        ):
            parent_status = OrganizationReviewCheckStatus.PASSED
        elif access_token_sub.status == OrganizationReviewCheckStatus.PASSED:
            # API path partially configured — token present, webhook missing.
            # Evaluated before the checkout-link failure so a leftover no-code
            # link the merchant abandoned can't turn the recommended webhook
            # into a hard gate on the API path.
            parent_status = OrganizationReviewCheckStatus.WARNING
        elif checkout_link_sub.status == OrganizationReviewCheckStatus.FAILED:
            # No-code path attempted but the link can't fulfill yet. Treat as
            # in-progress: still blocks submission (PENDING gates like FAILED),
            # but the UI guides the merchant to finish setting up delivery
            # rather than surfacing it as an error.
            parent_status = OrganizationReviewCheckStatus.PENDING
        else:
            parent_status = OrganizationReviewCheckStatus.PENDING

        # Propagate warning-level reasons from sub-checks to the parent so the
        # row header can surface a single, actionable hint without the
        # frontend re-deriving which sub-check produced it. The checkout-link
        # "not fulfillable" state is deliberately NOT propagated: it's guided
        # in-product (add a benefit or a success_url), not shown as an error.
        sub_checks = [checkout_link_sub, access_token_sub, webhook_sub]
        parent_reasons: list[OrganizationReviewCheckReason] = []
        if parent_status != OrganizationReviewCheckStatus.PASSED:
            propagated_statuses = {
                OrganizationReviewCheckStatus.WARNING,
            }
            seen: set[OrganizationReviewCheckReason] = set()
            for sub in sub_checks:
                if sub.status not in propagated_statuses:
                    continue
                for reason in sub.reasons:
                    if reason in seen:
                        continue
                    seen.add(reason)
                    parent_reasons.append(reason)

        return OrganizationReviewCheck(
            key=key,
            status=parent_status,
            reasons=parent_reasons,
            sub_checks=sub_checks,
        )

    async def submit_appeal(
        self, session: AsyncSession, organization: Organization, appeal_reason: str
    ) -> OrganizationReview:
        """Submit an appeal and enqueue the AI agent to decide it.

        The appeal is decisive: the agent either approves the org or rejects
        the appeal with a "contact support" message. No Plain ticket is
        created automatically.
        """

        repository = OrganizationReviewRepository.from_session(session)
        review = await repository.get_by_organization(organization.id)

        if review is None:
            raise ValueError("Organization must have a review before submitting appeal")

        if review.verdict == OrganizationReview.Verdict.PASS:
            raise ValueError("Cannot submit appeal for a passed review")

        if review.appeal_submitted_at is not None:
            raise ValueError("Appeal has already been submitted for this organization")

        review.appeal_submitted_at = datetime.now(UTC)
        review.appeal_reason = appeal_reason

        session.add(review)

        enqueue_job("organization_review.appeal_submitted", organization.id)

        return review

    async def approve_appeal(
        self, session: AsyncSession, organization: Organization
    ) -> OrganizationReview:
        """Approve an appeal and synchronously transition the organization.

        Sets ``review.appeal_decision = APPROVED`` and immediately moves the
        org out of DENIED — to ACTIVE if every onboarding gate passes,
        otherwise to CREATED so the merchant can finish Stripe onboarding. A
        later `maybe_activate` then promotes a CREATED org to ACTIVE.
        """

        repository = OrganizationReviewRepository.from_session(session)
        review = await repository.get_by_organization(organization.id)

        if review is None:
            raise ValueError("Organization must have a review before approving appeal")

        if review.appeal_submitted_at is None:
            raise ValueError("No appeal has been submitted for this organization")

        if review.appeal_decision is not None:
            raise ValueError("Appeal has already been reviewed")

        review.appeal_decision = OrganizationReview.AppealDecision.APPROVED
        review.appeal_reviewed_at = datetime.now(UTC)
        session.add(review)

        if organization.status == OrganizationStatus.DENIED:
            target_status = await self._reactivate_organization(
                session,
                organization,
                note="Appeal approved.",
                reason=review.appeal_reason,
            )
            log.info(
                "organization.approve_appeal.activated"
                if target_status == OrganizationStatus.ACTIVE
                else "organization.approve_appeal.reverted_to_created",
                organization_id=str(organization.id),
                slug=organization.slug,
            )

        return review

    async def deny_appeal(
        self,
        session: AsyncSession,
        organization: Organization,
        *,
        staff_user: BackofficeUser | None = None,
        reason: str | None = None,
    ) -> OrganizationReview:
        """Deny an organization's appeal and keep payment access blocked.

        With ``staff_user`` (the backoffice deny dialog), any open appeal
        support case is also closed as denied — the denial twin of
        ``backoffice_approve``, so no deny path resolves the appeal while
        leaving the case open. The automated AI appeal task calls this without
        a ``staff_user`` (no human actor, and no case exists at that point).
        """

        repository = OrganizationReviewRepository.from_session(session)
        review = await repository.get_by_organization(organization.id)

        if review is None:
            raise ValueError("Organization must have a review before denying appeal")

        if review.appeal_submitted_at is None:
            raise ValueError("No appeal has been submitted for this organization")

        if review.appeal_decision is not None:
            raise ValueError("Appeal has already been reviewed")

        review.appeal_decision = OrganizationReview.AppealDecision.REJECTED
        review.appeal_reviewed_at = datetime.now(UTC)

        session.add(review)

        if staff_user is not None:
            await appeal_case_service.deny_open_case(
                session, review, staff_user=staff_user, reason=reason
            )

        return review

    async def enable_preview_access(
        self, session: AsyncSession, organization: Organization
    ) -> Organization:
        """Enable preview access to in-preview features for this organization.

        Mirrors the paid-plan benefit webhook
        (`PolarSelfService._apply_preview_access`) by flipping on every
        `PREVIEW_ACCESS_FEATURE_FLAGS` flag, so Sandbox testing matches the real
        paid-plan behavior. Intended for Sandbox only: the endpoint guards on
        `settings.is_sandbox()`.
        """
        repository = OrganizationRepository.from_session(session)
        organization = await repository.update(
            organization,
            update_dict={
                "feature_settings": {
                    **organization.feature_settings,
                    **{
                        flag: True
                        for flag in polar_self_service.PREVIEW_ACCESS_FEATURE_FLAGS
                    },
                }
            },
        )
        return organization

    async def set_capability(
        self,
        session: AsyncSession,
        organization: Organization,
        capability: CapabilityName,
        value: bool,
        *,
        reason: str,
        admin_email: str | None = None,
        author: BackofficeUser | None = None,
    ) -> Organization:
        """Override a single capability on an organization.

        The override persists across status transitions: `set_status` only
        moves capabilities that still match the previous status default.
        """
        current: OrganizationCapabilities = dict(  # type: ignore[assignment]
            organization.capabilities
        )
        if current[capability] == value:
            return organization

        current[capability] = value
        organization.capabilities = current

        action = "enabled" if value else "disabled"
        by = f" by {admin_email}" if admin_email else ""
        _append_internal_note(
            session,
            organization,
            f"Capability '{capability}' {action}{by}",
            reason=reason,
            author=author,
        )
        if capability == "checkout_payments":
            organization_domain_service.on_organization_checkout_payments_changed(
                organization.id, value
            )

        session.add(organization)
        return organization


organization = OrganizationService()
