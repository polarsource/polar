from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from enum import IntEnum, StrEnum
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    Literal,
    NotRequired,
    Self,
    TypedDict,
    cast,
    get_args,
)
from urllib.parse import urlparse
from uuid import UUID

from polar_currency import PresentmentCurrency
from pydantic import Field
from pydantic.json_schema import WithJsonSchema
from sqlalchemy import (
    TIMESTAMP,
    BigInteger,
    Boolean,
    CheckConstraint,
    ColumnElement,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    and_,
    or_,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from polar.config import settings
from polar.enums import (
    AutoProrationBehavior,
    InvoiceNumbering,
    ProrationBehaviorSetting,
    RateLimitGroup,
    SubscriptionProrationBehavior,
    TaxBehaviorOption,
)
from polar.exceptions import PolarError
from polar.kit.db.models import RateLimitGroupMixin, RecordModel
from polar.kit.extensions.sqlalchemy import StringEnum
from polar.kit.versioning import Version
from polar.version import V2027_01

from .account import Account

if TYPE_CHECKING:
    from polar.email.sender import EmailFromReply

    from .organization_agent_review import OrganizationAgentReview
    from .organization_review import OrganizationReview
    from .organization_review_feedback import OrganizationReviewFeedback
    from .payout_account import PayoutAccount
    from .platform import Platform
    from .product import Product


class PayoutAccountNotReady(PolarError):
    def __init__(self, organization: "Organization") -> None:
        self.organization = organization
        message = "Your payout account is not ready yet. Complete the setup to receive payouts."
        super().__init__(message, 403)


class HostedPortalUnavailable(PolarError):
    def __init__(self) -> None:
        super().__init__("This organization has no hosted customer portal.", 403)


class OrganizationSocials(TypedDict):
    platform: str
    url: str


class OrganizationDetails(TypedDict, total=False):
    about: str
    product_description: str
    selling_categories: list[str]
    pricing_models: list[str]
    intended_use: str
    customer_acquisition: list[str]
    future_annual_revenue: int
    switching: bool
    switching_from: str | None
    previous_annual_revenue: int


DEFAULT_TRIAL_ENDED_REACTIVATION_PERIOD = 14


class OrganizationSubscriptionSettings(TypedDict):
    allow_multiple_subscriptions: bool
    proration_behavior: (
        Annotated[
            SubscriptionProrationBehavior,
            WithJsonSchema(
                {
                    "enum": ["invoice", "prorate", "next_period"],
                    "title": "PublicSubscriptionProrationBehavior",
                    "type": "string",
                }
            ),
        ]
        | AutoProrationBehavior
    )
    benefit_revocation_grace_period: int
    trial_ended_reactivation_period: Annotated[
        NotRequired[int],
        Field(ge=0),
        Version(starting_from=V2027_01, required_in_response=True),
    ]
    prevent_trial_abuse: bool
    # Legacy - to be removed separately
    allow_customer_updates: bool


def _default_subscription_settings() -> OrganizationSubscriptionSettings:
    return {
        "allow_multiple_subscriptions": False,
        "allow_customer_updates": True,
        "proration_behavior": SubscriptionProrationBehavior.prorate,
        "benefit_revocation_grace_period": 0,
        "trial_ended_reactivation_period": DEFAULT_TRIAL_ENDED_REACTIVATION_PERIOD,
        "prevent_trial_abuse": False,
    }


class OrganizationOrderSettings(TypedDict):
    invoice_numbering: InvoiceNumbering


def _default_order_settings() -> OrganizationOrderSettings:
    return {
        "invoice_numbering": InvoiceNumbering.customer,
    }


class OrganizationCustomerEmailSettings(TypedDict):
    order_confirmation: bool
    payment_method_expiration_reminder: bool
    subscription_cancellation: bool
    subscription_confirmation: bool
    subscription_cycled: bool
    subscription_cycled_after_trial: bool
    subscription_past_due: bool
    subscription_paused: bool
    subscription_resumed: bool
    subscription_renewal_reminder: bool
    subscription_revoked: bool
    subscription_trial_conversion_reminder: bool
    subscription_uncanceled: bool
    subscription_updated: bool


def _default_customer_email_settings() -> OrganizationCustomerEmailSettings:
    return {
        "order_confirmation": True,
        "payment_method_expiration_reminder": True,
        "subscription_cancellation": True,
        "subscription_confirmation": True,
        "subscription_cycled": True,
        "subscription_cycled_after_trial": True,
        "subscription_past_due": True,
        "subscription_paused": True,
        "subscription_resumed": True,
        "subscription_renewal_reminder": True,
        "subscription_revoked": True,
        "subscription_trial_conversion_reminder": True,
        "subscription_uncanceled": True,
        "subscription_updated": True,
    }


def resolve_default_customer_email_settings(
    stored: Mapping[str, Any],
) -> OrganizationCustomerEmailSettings:
    """Complete stored settings with defaults so reads tolerate keys added after
    an organization's settings were last written (lazy materialization)."""
    defaults = _default_customer_email_settings()
    # Default payment_method_expiration_reminder to the value of
    # subscription_cycled for graceful rollout
    defaults["payment_method_expiration_reminder"] = bool(
        stored.get("subscription_cycled", defaults["subscription_cycled"])
    )
    return cast(OrganizationCustomerEmailSettings, {**defaults, **stored})


class CustomerPortalUsageSettings(TypedDict):
    show: bool


class CustomerPortalSubscriptionSettings(TypedDict):
    update_seats: bool
    update_plan: bool
    update_units: NotRequired[bool]
    pause: NotRequired[bool]


class CustomerPortalCustomerSettings(TypedDict):
    allow_email_change: NotRequired[bool]


class OrganizationCustomerPortalSettings(TypedDict):
    usage: CustomerPortalUsageSettings
    subscription: CustomerPortalSubscriptionSettings
    customer: NotRequired[CustomerPortalCustomerSettings]


def _default_customer_portal_settings() -> OrganizationCustomerPortalSettings:
    return {
        "usage": {"show": True},
        "subscription": {
            "update_seats": True,
            "update_plan": True,
        },
        "customer": {
            "allow_email_change": False,
        },
    }


class OrganizationCheckoutSettings(TypedDict):
    require_3ds: bool


def _default_checkout_settings() -> OrganizationCheckoutSettings:
    return {
        "require_3ds": True,
    }


class OrganizationDisputeSettings(TypedDict):
    """`auto_accept_below_amount` is in Polar's settlement currency (USD)."""

    auto_accept_below_amount: int | None


def _default_dispute_settings() -> OrganizationDisputeSettings:
    return {
        "auto_accept_below_amount": None,
    }


def build_hosted_portal_url(slug: str) -> str:
    return f"{settings.FRONTEND_BASE_URL.rstrip('/')}/{slug}/portal"


def build_email_sender_name(name: str) -> str:
    return f"{name} (via {settings.EMAIL_FROM_NAME})"


def build_sender_email_address(slug: str) -> str:
    return f"{slug}@{settings.EMAIL_FROM_DOMAIN}"


def build_statement_descriptor(slug: str, suffix: str = "") -> str:
    max_length = settings.stripe_descriptor_suffix_max_length
    if suffix:
        return slug[: max_length - len(suffix)] + suffix
    return slug[:max_length]


class OrganizationIndividualLegalEntity(TypedDict):
    type: Literal["individual"]


class OrganizationCompanyLegalEntity(TypedDict):
    type: Literal["company"]
    registered_name: str


OrganizationLegalEntity = (
    OrganizationIndividualLegalEntity | OrganizationCompanyLegalEntity
)


class OrganizationStatus(StrEnum):
    CREATED = "created"
    REVIEW = "review"
    SNOOZED = "snoozed"
    DENIED = "denied"
    ACTIVE = "active"
    BLOCKED = "blocked"
    OFFBOARDING = "offboarding"
    OFFBOARDED = "offboarded"

    def get_display_name(self) -> str:
        return {
            OrganizationStatus.CREATED: "Created",
            OrganizationStatus.REVIEW: "Review",
            OrganizationStatus.SNOOZED: "Snoozed",
            OrganizationStatus.DENIED: "Denied",
            OrganizationStatus.ACTIVE: "Active",
            OrganizationStatus.BLOCKED: "Blocked",
            OrganizationStatus.OFFBOARDING: "Offboarding",
            OrganizationStatus.OFFBOARDED: "Offboarded",
        }[self]

    @classmethod
    def review_statuses(cls) -> set[Self]:
        return {cls.REVIEW, cls.SNOOZED}  # pyright: ignore


class OrganizationPaymentUnavailableReason(StrEnum):
    TEST_MODE = "test_mode"
    DENIED = "denied"
    UNAVAILABLE = "unavailable"


class SnoozeType(StrEnum):
    TIME_BASED = "time_based"
    NEXT_SALE = "next_sale"

    def get_display_name(self) -> str:
        return {
            SnoozeType.TIME_BASED: "Auto re-review after X days",
            SnoozeType.NEXT_SALE: "Re-review on next sale after X days",
        }[self]


class SupportTier(IntEnum):
    """Named support tiers, keyed by the benefit's metadata ``level``."""

    pro = 2
    growth = 3
    scale = 4

    def get_display_name(self) -> str:
        return self.name.capitalize()

    @classmethod
    def from_level(cls, level: int | None) -> "SupportTier | None":
        """Map a benefit's metadata ``level`` to a known tier, or ``None``.

        Only the self-serve tiers are recognized.
        """
        if level is None:
            return None
        try:
            return cls(level)
        except ValueError:
            return None


class OrganizationCapabilities(TypedDict):
    checkout_payments: bool
    subscription_renewals: bool
    payouts: bool
    refunds: bool
    api_access: bool
    dashboard_access: bool


CapabilityName = Literal[
    "checkout_payments",
    "subscription_renewals",
    "payouts",
    "refunds",
    "api_access",
    "dashboard_access",
]

CAPABILITY_NAMES = cast(tuple[CapabilityName, ...], get_args(CapabilityName))


class InvalidStatusTransitionError(PolarError):
    def __init__(
        self, current: "OrganizationStatus", target: "OrganizationStatus"
    ) -> None:
        self.current = current
        self.target = target
        super().__init__(
            f"Cannot transition organization status from "
            f"{current.get_display_name()} to {target.get_display_name()}.",
            400,
        )


STATUS_CAPABILITIES: dict[OrganizationStatus, OrganizationCapabilities] = {
    OrganizationStatus.CREATED: {
        "checkout_payments": False,
        "subscription_renewals": False,
        "payouts": False,
        "refunds": False,
        "api_access": True,
        "dashboard_access": True,
    },
    OrganizationStatus.REVIEW: {
        "checkout_payments": True,
        "subscription_renewals": True,
        # Allowed under review: the request is reserved and held until approval
        # (see PayoutService.create), so `payouts` now means "may request".
        "payouts": True,
        "refunds": True,
        "api_access": True,
        "dashboard_access": True,
    },
    OrganizationStatus.SNOOZED: {
        "checkout_payments": True,
        "subscription_renewals": True,
        "payouts": True,
        "refunds": True,
        "api_access": True,
        "dashboard_access": True,
    },
    OrganizationStatus.ACTIVE: {
        "checkout_payments": True,
        "subscription_renewals": True,
        "payouts": True,
        "refunds": True,
        "api_access": True,
        "dashboard_access": True,
    },
    OrganizationStatus.DENIED: {
        "checkout_payments": False,
        "subscription_renewals": False,
        "payouts": False,
        "refunds": False,
        "api_access": True,
        "dashboard_access": True,
    },
    OrganizationStatus.OFFBOARDING: {
        "checkout_payments": True,
        "subscription_renewals": True,
        "payouts": False,
        "refunds": True,
        "api_access": True,
        "dashboard_access": True,
    },
    # Terminal wind-down: new payments are blocked, but payouts are released so
    # the merchant can withdraw their remaining balance (auto-processed, not held).
    OrganizationStatus.OFFBOARDED: {
        "checkout_payments": False,
        "subscription_renewals": False,
        "payouts": True,
        "refunds": False,
        "api_access": True,
        "dashboard_access": True,
    },
    OrganizationStatus.BLOCKED: {
        "checkout_payments": False,
        "subscription_renewals": False,
        "payouts": False,
        "refunds": False,
        "api_access": False,
        "dashboard_access": False,
    },
}


def transition_capabilities(
    current: OrganizationCapabilities,
    previous_status: OrganizationStatus,
    status: OrganizationStatus,
) -> OrganizationCapabilities:
    """Move capabilities to the defaults of `status`, keeping manual overrides.

    A capability whose value differs from the `previous_status` default was
    explicitly overridden, so it keeps its value across the transition.
    """
    previous_defaults = STATUS_CAPABILITIES[previous_status]
    new_defaults = STATUS_CAPABILITIES[status]
    return cast(
        OrganizationCapabilities,
        {
            name: (
                new_defaults[name]
                if current.get(name, previous_defaults[name]) == previous_defaults[name]
                else current[name]
            )
            for name in CAPABILITY_NAMES
        },
    )


def transition_rate_limit_group(
    current: RateLimitGroup,
    previous_status: OrganizationStatus,
    status: OrganizationStatus,
) -> RateLimitGroup:
    """Move the rate limit group to the default of `status`, keeping manual overrides."""

    def default_group(status: OrganizationStatus) -> RateLimitGroup:
        if status == OrganizationStatus.DENIED:
            return RateLimitGroup.restricted
        return RateLimitGroup.default

    if current != default_group(previous_status):
        return current
    return default_group(status)


CAPABILITY_METADATA: dict[CapabilityName, tuple[str, str]] = {
    "checkout_payments": (
        "Checkout payments",
        "Allow new checkouts and subscriptions.",
    ),
    "subscription_renewals": (
        "Subscription renewals",
        "Allow recurring billing cycles and dunning retries.",
    ),
    "payouts": (
        "Payouts",
        "Allow funds to be paid out to the payout account.",
    ),
    "refunds": (
        "Refunds",
        "Allow refunds to be issued on this organization's orders.",
    ),
    "api_access": (
        "API access",
        "Allow authenticated API access for team members.",
    ),
    "dashboard_access": (
        "Dashboard access",
        "Allow team members to sign in and access the dashboard.",
    ),
}


# DENIED → ACTIVE and BLOCKED → ACTIVE additionally require a reason,
# enforced at the service layer.
ALLOWED_STATUS_TRANSITIONS: dict[OrganizationStatus, frozenset[OrganizationStatus]] = {
    OrganizationStatus.CREATED: frozenset(
        {
            OrganizationStatus.REVIEW,
            OrganizationStatus.ACTIVE,
            OrganizationStatus.DENIED,
            OrganizationStatus.BLOCKED,
        }
    ),
    OrganizationStatus.REVIEW: frozenset(
        {
            OrganizationStatus.CREATED,
            OrganizationStatus.ACTIVE,
            OrganizationStatus.SNOOZED,
            OrganizationStatus.DENIED,
            OrganizationStatus.OFFBOARDING,
            OrganizationStatus.BLOCKED,
        }
    ),
    OrganizationStatus.SNOOZED: frozenset(
        {
            OrganizationStatus.CREATED,
            OrganizationStatus.REVIEW,
            OrganizationStatus.ACTIVE,
            OrganizationStatus.DENIED,
            OrganizationStatus.BLOCKED,
        }
    ),
    OrganizationStatus.ACTIVE: frozenset(
        {
            OrganizationStatus.CREATED,
            OrganizationStatus.REVIEW,
            OrganizationStatus.DENIED,
            OrganizationStatus.BLOCKED,
        }
    ),
    OrganizationStatus.DENIED: frozenset(
        {
            OrganizationStatus.CREATED,
            OrganizationStatus.ACTIVE,
            OrganizationStatus.OFFBOARDING,
            OrganizationStatus.BLOCKED,
        }
    ),
    OrganizationStatus.OFFBOARDING: frozenset(
        {
            OrganizationStatus.REVIEW,
            OrganizationStatus.DENIED,
            OrganizationStatus.BLOCKED,
            OrganizationStatus.OFFBOARDED,
        }
    ),
    # Terminal state: only a block escape hatch remains.
    OrganizationStatus.OFFBOARDED: frozenset(
        {
            OrganizationStatus.BLOCKED,
        }
    ),
    OrganizationStatus.BLOCKED: frozenset(
        {
            OrganizationStatus.CREATED,
            OrganizationStatus.ACTIVE,
        }
    ),
}

# Default `next_review_threshold` (in cents). Used at organization creation,
# as the fallback when reactivating from DENIED/BLOCKED, and as the upper
# bound that qualifies an org as still being in its "first review" cycle
# (alongside `initially_reviewed_at IS NULL` — either condition is enough).
FIRST_REVIEW_THRESHOLD_CENTS = 1000

# How long a deleted organization keeps the slugs it reserved.
SLUG_RESERVATION_AFTER_DELETION = timedelta(days=120)
SLUG_CHANGE_INTERVAL = timedelta(days=180)


class Organization(RateLimitGroupMixin, RecordModel):
    __tablename__ = "organizations"
    __table_args__ = (
        Index(
            "ix_organizations_platform_id_slug",
            "platform_id",
            "slug",
            unique=True,
            postgresql_where=text("slug IS NOT NULL"),
            postgresql_nulls_not_distinct=True,
        ),
        Index(
            "ix_organizations_platform_id_external_id",
            "platform_id",
            "external_id",
            unique=True,
            postgresql_where=text("external_id IS NOT NULL"),
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint(
            "next_review_threshold >= 0", name="next_review_threshold_positive"
        ),
        # Serves the backoffice list default (status/priority) ordering: the
        # column directions match `ORDER BY status DESC, status_updated_at ASC
        # NULLS FIRST` so the planner walks the index and stops at the page
        # limit instead of seq-scanning and sorting the whole table.
        Index(
            "ix_organizations_status_priority",
            text("status DESC"),
            text("status_updated_at ASC NULLS FIRST"),
            postgresql_where=text("deleted_at IS NULL"),
        ),
        # Trigram GIN indexes back the backoffice search's leading-wildcard
        # `ILIKE '%q%'` on name/slug/email, which no btree index can serve.
        Index(
            "ix_organizations_name_trgm",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
        ),
        # `slug` is CITEXT, so `slug ILIKE ...` resolves to citext's operator,
        # which `gin_trgm_ops` (a `text` opclass) doesn't serve. Index the
        # `slug::text` expression; searches must cast the column the same way.
        Index(
            "ix_organizations_slug_trgm",
            text("(slug::text) gin_trgm_ops"),
            postgresql_using="gin",
        ),
        Index(
            "ix_organizations_email_trgm",
            "email",
            postgresql_using="gin",
            postgresql_ops={"email": "gin_trgm_ops"},
        ),
        Index(
            "ix_organizations_slug_history",
            "slug_history",
            postgresql_using="gin",
            postgresql_ops={"slug_history": "jsonb_path_ops"},
        ),
    )

    name: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    slug: Mapped[str | None] = mapped_column(CITEXT, nullable=True)
    slug_history: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    platform_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("platforms.id"), nullable=True
    )
    external_id: Mapped[str | None] = mapped_column(String, nullable=True)

    @declared_attr
    def platform(cls) -> Mapped["Platform | None"]:
        return relationship("Platform", lazy="raise")

    _avatar_url: Mapped[str | None] = mapped_column(
        String, name="avatar_url", nullable=True
    )

    email: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    website: Mapped[str | None] = mapped_column(String, nullable=True, default=None)

    @property
    def avatar_url(self) -> str | None:
        if self._avatar_url:
            return self._avatar_url

        if not self.website or not settings.LOGO_DEV_PUBLISHABLE_KEY:
            return None

        parsed = urlparse(self.website)
        domain = parsed.netloc or parsed.path
        domain = domain.lower().removeprefix("www.")

        return f"https://img.logo.dev/{domain}?size=64&retina=true&token={settings.LOGO_DEV_PUBLISHABLE_KEY}&fallback=404"

    @avatar_url.setter
    def avatar_url(self, value: str | None) -> None:
        self._avatar_url = value

    socials: Mapped[list[OrganizationSocials]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    details: Mapped[OrganizationDetails] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    details_submitted_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True)
    )
    onboarding_resubmission_requested_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True)
    )

    customer_invoice_prefix: Mapped[str] = mapped_column(String, nullable=False)
    customer_invoice_next_number: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1
    )

    status: Mapped[OrganizationStatus] = mapped_column(
        StringEnum(OrganizationStatus),
        nullable=False,
        default=OrganizationStatus.CREATED,
    )
    next_review_threshold: Mapped[int] = mapped_column(
        Integer, nullable=False, default=FIRST_REVIEW_THRESHOLD_CENTS
    )
    status_updated_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    initially_reviewed_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    snooze_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    snoozed_until: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None
    )
    snooze_type: Mapped[SnoozeType | None] = mapped_column(
        StringEnum(SnoozeType), nullable=True, default=None
    )

    # Support priority tier — the benefit's metadata ``level``, denormalized
    # from the active Polar support grant (see SupportTier). NULL = free; only
    # paid tiers are persisted, higher level = higher priority.
    support_tier: Mapped[int | None] = mapped_column(
        Integer, nullable=True, default=None
    )

    total_balance: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True, server_default="0"
    )

    internal_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    account_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("accounts.id", ondelete="restrict"),
        nullable=False,
        unique=True,
    )

    @declared_attr
    def account(cls) -> Mapped[Account]:
        return relationship(Account, lazy="raise", back_populates="organizations")

    payout_account_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("payout_accounts.id", ondelete="set null"),
        default=None,
        nullable=True,
        index=True,
    )

    @declared_attr
    def payout_account(cls) -> Mapped["PayoutAccount | None"]:
        return relationship("PayoutAccount", lazy="raise")

    onboarded_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    ai_onboarding_completed_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None
    )

    capabilities: Mapped[OrganizationCapabilities] = mapped_column(
        JSONB,
        nullable=False,
        default=lambda: {**STATUS_CAPABILITIES[OrganizationStatus.CREATED]},
    )

    country: Mapped[str | None] = mapped_column(String(2), nullable=True, default=None)

    profile_settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )

    subscription_settings: Mapped[OrganizationSubscriptionSettings] = mapped_column(
        JSONB, nullable=False, default=_default_subscription_settings
    )

    order_settings: Mapped[OrganizationOrderSettings] = mapped_column(
        JSONB, nullable=False, default=_default_order_settings
    )

    customer_email_settings: Mapped[OrganizationCustomerEmailSettings] = mapped_column(
        JSONB, nullable=False, default=_default_customer_email_settings
    )

    customer_portal_settings: Mapped[OrganizationCustomerPortalSettings] = (
        mapped_column(JSONB, nullable=False, default=_default_customer_portal_settings)
    )

    checkout_settings: Mapped[OrganizationCheckoutSettings] = mapped_column(
        JSONB, nullable=False, default=_default_checkout_settings
    )

    dispute_settings: Mapped[OrganizationDisputeSettings] = mapped_column(
        JSONB, nullable=False, default=_default_dispute_settings
    )

    embed_hosts: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)

    legal_entity: Mapped[OrganizationLegalEntity | None] = mapped_column(
        JSONB, nullable=True, default=None
    )

    @property
    def allow_customer_updates(self) -> bool:
        return self.customer_portal_settings["subscription"]["update_plan"]

    #
    # Feature Flags
    #

    feature_settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )

    @property
    def is_sso_enabled(self) -> bool:
        return self.feature_settings.get("sso_enabled", False)

    @property
    def is_dispute_auto_accept_enabled(self) -> bool:
        return self.feature_settings.get("dispute_auto_accept_enabled", False)

    @property
    def is_config_as_code_enabled(self) -> bool:
        return self.feature_settings.get("config_as_code_enabled", False)

    @property
    def is_catalog_versioning_enabled(self) -> bool:
        return self.is_config_as_code_enabled or self.feature_settings.get(
            "catalog_versioning_enabled", False
        )

    @property
    def usage_routing_metadata_key(self) -> str | None:
        return self.feature_settings.get("usage_routing_metadata_key")

    @property
    def is_reducer_unique_meters_enabled(self) -> bool:
        return self.feature_settings.get("reducer_unique_meters_enabled", False)

    products_limit: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=settings.ORGANIZATION_DEFAULT_PRODUCTS_LIMIT,
    )
    benefits_limit: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=settings.ORGANIZATION_DEFAULT_BENEFITS_LIMIT,
    )

    sso_enforced: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    #
    # Currency and tax settings
    #
    default_presentment_currency: Mapped[PresentmentCurrency] = mapped_column(
        String(3), nullable=False, default="usd"
    )
    default_tax_behavior: Mapped[TaxBehaviorOption] = mapped_column(
        StringEnum(TaxBehaviorOption),
        nullable=False,
        default=TaxBehaviorOption.location,
    )

    #
    # Fields synced from GitHub
    #

    # Org description or user bio
    bio: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    company: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    blog: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    location: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    twitter_username: Mapped[str | None] = mapped_column(
        String, nullable=True, default=None
    )

    #
    # End: Fields synced from GitHub
    #

    def _capability(self, name: CapabilityName) -> bool:
        return self.capabilities[name]

    @hybrid_property
    def can_authenticate(self) -> bool:
        return not self.is_deleted and self._capability("api_access")

    @can_authenticate.inplace.expression
    @classmethod
    def _can_authenticate_expression(cls) -> ColumnElement[bool]:
        return and_(
            ~cls.is_deleted,
            cls.capabilities["api_access"].as_boolean(),
        )

    @hybrid_property
    def can_access_dashboard(self) -> bool:
        return not self.is_deleted and self._capability("dashboard_access")

    @can_access_dashboard.inplace.expression
    @classmethod
    def _can_access_dashboard_expression(cls) -> ColumnElement[bool]:
        return and_(
            ~cls.is_deleted,
            cls.capabilities["dashboard_access"].as_boolean(),
        )

    @hybrid_property
    def can_accept_payments(self) -> bool:
        return bool(self.slug) and self._capability("checkout_payments")

    @can_accept_payments.inplace.expression
    @classmethod
    def _can_accept_payments_expression(cls) -> ColumnElement[bool]:
        return and_(
            cls.slug.is_not(None),
            cls.slug != "",
            cls.capabilities["checkout_payments"].as_boolean(),
        )

    @property
    def payment_unavailable_reason(
        self,
    ) -> OrganizationPaymentUnavailableReason | None:
        if self.status == OrganizationStatus.DENIED:
            return OrganizationPaymentUnavailableReason.DENIED
        if self.can_accept_payments:
            return None
        if self.status == OrganizationStatus.CREATED:
            return OrganizationPaymentUnavailableReason.TEST_MODE
        return OrganizationPaymentUnavailableReason.UNAVAILABLE

    @hybrid_property
    def can_renew_subscriptions(self) -> bool:
        return self._capability("subscription_renewals")

    @can_renew_subscriptions.inplace.expression
    @classmethod
    def _can_renew_subscriptions_expression(cls) -> ColumnElement[bool]:
        return cls.capabilities["subscription_renewals"].as_boolean()

    @hybrid_property
    def can_payout(self) -> bool:
        return self._capability("payouts")

    @can_payout.inplace.expression
    @classmethod
    def _can_payout_expression(cls) -> ColumnElement[bool]:
        return cls.capabilities["payouts"].as_boolean()

    @hybrid_property
    def can_refund(self) -> bool:
        return self._capability("refunds")

    @can_refund.inplace.expression
    @classmethod
    def _can_refund_expression(cls) -> ColumnElement[bool]:
        return cls.capabilities["refunds"].as_boolean()

    def set_status(self, status: OrganizationStatus) -> None:
        if (
            status != self.status
            and status not in ALLOWED_STATUS_TRANSITIONS[self.status]
        ):
            raise InvalidStatusTransitionError(self.status, status)
        previous_status = self.status
        self.status = status
        self.status_updated_at = datetime.now(UTC)
        self.capabilities = transition_capabilities(
            self.capabilities, previous_status, status
        )
        self.rate_limit_group = transition_rate_limit_group(
            self.rate_limit_group, previous_status, status
        )

    @hybrid_property
    def is_under_review(self) -> bool:
        return self.status in OrganizationStatus.review_statuses()

    @is_under_review.inplace.expression
    @classmethod
    def _is_under_review_expression(cls) -> ColumnElement[bool]:
        return cls.status.in_(OrganizationStatus.review_statuses())

    @hybrid_property
    def is_first_review(self) -> bool:
        return self.status == OrganizationStatus.REVIEW and (
            self.initially_reviewed_at is None
            or self.next_review_threshold <= FIRST_REVIEW_THRESHOLD_CENTS
        )

    @is_first_review.inplace.expression
    @classmethod
    def _is_first_review_expression(cls) -> ColumnElement[bool]:
        return and_(
            cls.status == OrganizationStatus.REVIEW,
            or_(
                cls.initially_reviewed_at.is_(None),
                cls.next_review_threshold <= FIRST_REVIEW_THRESHOLD_CENTS,
            ),
        )

    @property
    def display_name(self) -> str:
        return self.name or self.slug or str(self.id)

    @property
    def dashboard_slug(self) -> str | None:
        return self.slug if self.platform_id is None else None

    def dashboard_path(self, path: str = "") -> str:
        if not self.dashboard_slug:
            return "/dashboard"
        return f"/dashboard/{self.dashboard_slug}{path}"

    @property
    def dashboard_url(self) -> str:
        return settings.generate_frontend_url(self.dashboard_path())

    @property
    def has_hosted_portal(self) -> bool:
        return self.platform_id is None and bool(self.slug)

    @property
    def hosted_portal_url(self) -> str:
        if not self.has_hosted_portal:
            raise HostedPortalUnavailable()
        assert self.slug is not None
        return build_hosted_portal_url(self.slug)

    @property
    def account_url(self) -> str:
        return settings.generate_frontend_url(self.dashboard_path("/finance/account"))

    @property
    def allow_multiple_subscriptions(self) -> bool:
        return self.subscription_settings["allow_multiple_subscriptions"]

    @property
    def proration_behavior(self) -> ProrationBehaviorSetting:
        value = self.subscription_settings["proration_behavior"]
        if value == "auto":
            return "auto"
        return SubscriptionProrationBehavior(value)

    @property
    def benefit_revocation_grace_period(self) -> int:
        return self.subscription_settings["benefit_revocation_grace_period"]

    @property
    def trial_ended_reactivation_period(self) -> int:
        return self.subscription_settings["trial_ended_reactivation_period"]

    @property
    def prevent_trial_abuse(self) -> bool:
        return self.subscription_settings.get("prevent_trial_abuse", False)

    @property
    def invoice_numbering(self) -> InvoiceNumbering:
        return InvoiceNumbering(self.order_settings["invoice_numbering"])

    @property
    def customer_portal_subscription_update_seats(self) -> bool:
        return self.customer_portal_settings.get("subscription", {}).get(
            "update_seats", True
        )

    @property
    def customer_portal_subscription_update_plan(self) -> bool:
        return self.customer_portal_settings.get("subscription", {}).get(
            "update_plan", True
        )

    @property
    def customer_portal_subscription_update_units(self) -> bool:
        return self.customer_portal_settings.get("subscription", {}).get(
            "update_units", False
        )

    @property
    def customer_portal_subscription_pause(self) -> bool:
        return self.customer_portal_settings.get("subscription", {}).get("pause", False)

    @property
    def customer_portal_usage_show(self) -> bool:
        return self.customer_portal_settings.get("usage", {}).get("show", True)

    @property
    def customer_portal_customer_allow_email_change(self) -> bool:
        return self.customer_portal_settings.get("customer", {}).get(
            "allow_email_change", False
        )

    @property
    def checkout_require_3ds(self) -> bool:
        return self.checkout_settings.get("require_3ds", False)

    @property
    def dispute_auto_accept_below_amount(self) -> int | None:
        return self.dispute_settings["auto_accept_below_amount"]

    @property
    def prevention_refund_threshold(self) -> int | None:
        return cast(Mapping[str, Any], self.dispute_settings).get(
            "prevention_refund_threshold"
        )

    @declared_attr
    def all_products(cls) -> Mapped[list["Product"]]:
        return relationship("Product", lazy="raise", back_populates="organization")

    @declared_attr
    def products(cls) -> Mapped[list["Product"]]:
        return relationship(
            "Product",
            lazy="raise",
            primaryjoin=(
                "and_(Product.organization_id == Organization.id, ~Product.is_archived)"
            ),
            viewonly=True,
        )

    @declared_attr
    def review(cls) -> Mapped["OrganizationReview | None"]:
        # The single live review. A partial unique index guarantees at most one
        # row per organization with deleted_at IS NULL, so a soft-deleted prior
        # review (e.g. a reset grandfathered one) never shadows the live one.
        return relationship(
            "OrganizationReview",
            lazy="raise",
            uselist=False,
            viewonly=True,
            primaryjoin=(
                "and_("
                "OrganizationReview.organization_id == Organization.id, "
                "OrganizationReview.deleted_at.is_(None)"
                ")"
            ),
        )

    @declared_attr
    def agent_reviews(cls) -> Mapped[list["OrganizationAgentReview"]]:
        return relationship(
            "OrganizationAgentReview",
            lazy="raise",
            back_populates="organization",
        )

    @declared_attr
    def review_feedbacks(
        cls,
    ) -> Mapped[list["OrganizationReviewFeedback"]]:
        return relationship(
            "OrganizationReviewFeedback",
            lazy="raise",
            back_populates="organization",
        )

    def is_blocked(self) -> bool:
        return self.status == OrganizationStatus.BLOCKED

    def can_change_plan(self) -> bool:
        # Active organizations and organizations under silent review (review or
        # snoozed) may change their plan; all other statuses are blocked.
        return (
            self.status == OrganizationStatus.ACTIVE
            or self.status in OrganizationStatus.review_statuses()
        )

    def reserves_slug(self, slug: str) -> bool:
        if (
            self.deleted_at is not None
            and datetime.now(UTC) - self.deleted_at > SLUG_RESERVATION_AFTER_DELETION
        ):
            return False
        return any(
            entry["slug"] == slug
            and "changed_at" in entry
            and "released_at" not in entry
            for entry in self.slug_history
        )

    @property
    def has_recently_reserved_a_slug(self) -> bool:
        # A change without orders releases the old slug
        # any other change reserved it
        cutoff = datetime.now(UTC) - SLUG_CHANGE_INTERVAL
        return any(
            "changed_at" in entry
            and entry.get("released_at") != entry["changed_at"]
            and datetime.fromisoformat(entry["changed_at"]) > cutoff
            for entry in self.slug_history
        )

    def statement_descriptor(self, suffix: str = "") -> str:
        if not self.slug:
            raise ValueError(
                "A card statement descriptor requires an organization slug."
            )
        return build_statement_descriptor(self.slug, suffix)

    @property
    def statement_descriptor_prefixed(self) -> str:
        # Cannot use *. Setting separator to # instead.
        return f"{settings.STRIPE_STATEMENT_DESCRIPTOR}# {self.statement_descriptor()}"

    @property
    def email_from_reply(self) -> "EmailFromReply":
        if not self.slug:
            raise ValueError("A sender email address requires an organization slug.")
        name = self.name or self.slug
        return {
            "from_name": build_email_sender_name(name),
            "from_email_addr": build_sender_email_address(self.slug),
            "reply_to_name": name,
            "reply_to_email_addr": self.email
            or settings.EMAIL_DEFAULT_REPLY_TO_EMAIL_ADDRESS,
        }

    def get_ready_payout_account(self) -> "PayoutAccount":
        """
        Return the payout account if it's ready to receive payouts.

        Returns:
            The payout account if it exists and is ready to receive payouts.

        Raises:
            PayoutAccountNotReady: If the payout account does not exist or is not ready to receive payouts.
        """

        if self.payout_account is not None and self.payout_account.is_payout_ready:
            return self.payout_account
        raise PayoutAccountNotReady(self)
