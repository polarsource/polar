import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal, Self
from urllib.parse import urlparse

from polar_currency import PresentmentCurrency
from pydantic import (
    MISSING,
    UUID4,
    AfterValidator,
    BeforeValidator,
    Field,
    PlainSerializer,
    StringConstraints,
    computed_field,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema
from pydantic.networks import HttpUrl

from polar.auth.permission import ROLE_PERMISSIONS, OrganizationPermission
from polar.config import settings
from polar.enums import ProrationBehaviorSetting, TaxBehaviorOption
from polar.kit.address import CountryAlpha2, CountryAlpha2Input
from polar.kit.email import EmailStrDNS
from polar.kit.schemas import (
    ORGANIZATION_ID_EXAMPLE,
    HttpUrlToStr,
    IDSchema,
    MergeJSONSchema,
    MultipleQueryFilter,
    Schema,
    SlugValidator,
    TimestampedSchema,
)
from polar.kit.versioning import (
    _ACTIVE_API_VERSION,
    Omissible,
    OmitEnumValues,
    QuerySchema,
    Version,
    VersionedJsonSchema,
)
from polar.models.organization import (
    OrganizationCustomerEmailSettings,
    OrganizationCustomerPortalSettings,
    OrganizationDisputeSettings,
    OrganizationStatus,
    OrganizationSubscriptionSettings,
    resolve_default_customer_email_settings,
)
from polar.models.organization_review import OrganizationReview
from polar.models.support_case import ReviewAppealSupportCase
from polar.models.user_organization import (
    OrganizationNotificationSettings,
    OrganizationRole,
)
from polar.organization.embed_hosts import InvalidEmbedHost, validate_host_pattern
from polar.version import V2026_10, V2027_01

OrganizationID = Annotated[
    UUID4,
    MergeJSONSchema({"description": "The organization ID."}),
    Field(examples=[ORGANIZATION_ID_EXAMPLE]),
]


def validate_blocked_words(value: str) -> str:
    pattern = re.compile(
        r"\b("
        + "|".join(re.escape(w) for w in settings.ORGANIZATION_BLOCKED_WORDS)
        + r")\b",
        re.IGNORECASE,
    )
    if pattern.search(value):
        raise ValueError("This name is not allowed.")
    return value


# Every code point with the Unicode Emoji property, except digits, #, *, ©, ® and ™.
# U+FE0F and U+20E3 catch those when they are turned into emoji, like keycaps.
_EMOJI_PATTERN = re.compile(
    "[\U0001f000-\U0001faff\u2600-\u27bf\u203c\u2049\u2139\u2194-\u2199\u21a9\u21aa"
    "\u231a\u231b\u2328\u23cf\u23e9-\u23fa\u24c2\u25aa\u25ab\u25b6\u25c0"
    "\u25fb-\u25fe\u2934\u2935\u2b05-\u2b07\u2b1b\u2b1c\u2b50\u2b55\u3030\u303d"
    "\u3297\u3299\ufe0f\u20e3]"
)


def validate_no_emoji(value: str) -> str:
    if _EMOJI_PATTERN.search(value):
        raise ValueError("Emojis are not allowed in the name.")
    return value


# Every code point Unicode defines as a font variant of another character, like 𝔍 or ℝ,
# except Hebrew presentation forms, plus circled letters like Ⓐ. These are symbols, not
# letters of any language.
_STYLED_LETTER_PATTERN = re.compile(
    "[\U0001d400-\U0001d7ff\U0001ccd6-\U0001ccf9\U0001ee00-\U0001eeff\U0001fbf0-\U0001fbf9"
    "\u2102\u210a-\u2113\u2115\u2119-\u211d\u2124\u2128\u212c\u212d"
    "\u212f-\u2131\u2133\u2134\u2139\u213c-\u2140\u2145-\u2149\u24b6-\u24e9]"
)


def validate_no_styled_letters(value: str) -> str:
    if _STYLED_LETTER_PATTERN.search(value):
        raise ValueError("Stylized letters are not allowed in the name.")
    return value


NameInput = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=3),
    AfterValidator(validate_blocked_words),
    AfterValidator(validate_no_emoji),
    AfterValidator(validate_no_styled_letters),
]


def validate_embed_hosts(value: list[str]) -> list[str]:
    hosts: list[str] = []
    for entry in value:
        try:
            host = validate_host_pattern(entry)
        except InvalidEmbedHost as e:
            raise ValueError(str(e)) from e
        if host not in hosts:
            hosts.append(host)
    return hosts


_embed_hosts_description = (
    "Hosts allowed to embed this organization's checkout. "
    "An entry is a host and an optional port, without a scheme: HTTPS is always "
    "allowed, and HTTP too for local hosts — `localhost`, any `.localhost` or "
    "`.local` name, and loopback or private addresses. "
    "`*.example.com` matches any subdomain, but not `example.com` itself. "
    "An app origin such as `chrome-extension://abcdef` carries its scheme, "
    "having no host to match on."
)

EmbedHostsInput = Annotated[
    list[str],
    AfterValidator(validate_embed_hosts),
    Field(
        description=_embed_hosts_description,
        examples=[["example.com", "*.example.com", "localhost:3000"]],
    ),
]


def validate_reserved_keywords(value: str) -> str:
    if (
        value in settings.ORGANIZATION_SLUG_RESERVED_KEYWORDS
        or value == settings.EMAIL_FROM_LOCAL
    ):
        raise ValueError("This slug is reserved.")
    return value


def validate_statement_descriptor_letter(value: str) -> str:
    length = settings.stripe_descriptor_suffix_max_length
    if not re.search(r"[a-z]", value[:length]):
        raise ValueError(
            f"The slug must contain a letter in its first {length} characters."
        )
    return value


SLUG_MAX_LENGTH = 64


SlugInput = Annotated[
    str,
    StringConstraints(to_lower=True, min_length=3, max_length=SLUG_MAX_LENGTH),
    SlugValidator,
    AfterValidator(validate_statement_descriptor_letter),
    AfterValidator(validate_reserved_keywords),
    AfterValidator(validate_blocked_words),
]

CustomerInvoicePrefix = Annotated[
    str,
    StringConstraints(
        to_upper=True, min_length=3, pattern=r"^[a-zA-Z0-9\-]+[a-zA-Z0-9]$"
    ),
]


class OrganizationSlugCheck(Schema):
    slug: str = Field(description="The slug to check availability for.")
    name: str = Field(description="The organization name to preview the slug with.")


class OrganizationSlugPreview(Schema):
    customer_portal_url: str = Field(description="URL of the hosted customer portal.")
    statement_descriptor: str = Field(
        description="Descriptor shown on customers' card statements."
    )
    invoice_prefix: str = Field(description="Prefix of customer invoice numbers.")
    invoice_sender_name: str = Field(
        description="Sender shown on customer invoices and receipts."
    )
    email_sender_name: str = Field(description="Sender name of emails to customers.")
    email_sender_address: str = Field(
        description="Address that emails to customers are sent from."
    )


class OrganizationSlugAvailability(Schema):
    available: bool = Field(
        description="Whether the slug is available for a new organization."
    )
    preview: OrganizationSlugPreview | None = Field(
        description="Where the slug appears to customers. Null if the slug is invalid.",
    )


def _discard_logo_dev_url(url: HttpUrl) -> HttpUrl | None:
    if url.host and url.host.endswith("logo.dev"):
        return None
    return url


AvatarUrl = Annotated[HttpUrlToStr, AfterValidator(_discard_logo_dev_url)]


class OrganizationCapabilities(Schema):
    checkout_payments: bool = Field(
        description="Whether the organization can accept new checkout payments."
    )
    subscription_renewals: bool = Field(
        description="Whether the organization can process subscription renewals."
    )
    payouts: bool = Field(
        description="Whether the organization can withdraw its balance."
    )
    refunds: bool = Field(description="Whether the organization can issue refunds.")
    api_access: bool = Field(description="Whether the organization can access the API.")
    dashboard_access: bool = Field(
        description="Whether the organization can access the dashboard."
    )


def _coerce_overview_metrics(value: Any) -> Any:
    if isinstance(value, bool):
        return None
    return value


OverviewMetrics = Annotated[list[str] | None, BeforeValidator(_coerce_overview_metrics)]


class OrganizationFeatureSettings(Schema):
    issue_funding_enabled: bool = Field(
        False, description="If this organization has issue funding enabled"
    )
    wallets_enabled: Annotated[
        bool,
        Version(up_to=V2026_10),
        Field(False, description="If this organization has Wallets enabled"),
    ] = False
    member_model_enabled: Annotated[
        bool,
        Version(up_to=V2026_10),
        Field(False, description="If this organization has the Member model enabled"),
    ] = False
    checkout_localization_enabled: bool = Field(
        False,
        description="If this organization has checkout localization enabled",
    )
    overview_metrics: OverviewMetrics = Field(
        None,
        description="Ordered list of metric slugs shown on the dashboard overview.",
    )
    reset_proration_behavior_enabled: bool = Field(
        False,
        description="If this organization has access to reset proration behavior.",
    )
    off_session_charges_enabled: bool = Field(
        False,
        description=(
            "If this organization can create and finalize draft orders via the API "
            "(off-session charges against a saved payment method)."
        ),
    )
    meter_cycling_enabled: Annotated[
        bool,
        Version(up_to=V2026_10),
        Field(
            False,
            description=(
                "If this organization can set a separate meter cycle on recurring "
                "products (a meter interval independent of the billing interval)."
            ),
        ),
    ] = False
    slack_benefit_enabled: bool = Field(
        False, description="Enables the slack shared channel benefit"
    )
    preview_access_enabled: bool = Field(
        False,
        description="If this organization has preview access to new features enabled",
    )
    disputes_enabled: Annotated[
        bool,
        Version(up_to=V2026_10),
        Field(
            False,
            description="If this organization has the disputes dashboard enabled",
        ),
    ] = False
    sso_enabled: bool = Field(
        False,
        description="If this organization has single sign-on configuration enabled",
    )
    dispute_auto_accept_enabled: Annotated[
        bool,
        VersionedJsonSchema(
            lambda schema: {
                **schema,
                "description": (
                    "If this organization can set a threshold below which Polar "
                    "concedes disputes on its behalf."
                ),
            },
            starting_from=V2027_01,
        ),
        VersionedJsonSchema(
            lambda schema: {
                **schema,
                "description": (
                    "If this organization can set a threshold below which Polar "
                    "concedes disputes on its behalf. Requires `disputes_enabled`."
                ),
            },
            up_to=V2026_10,
        ),
    ] = False
    compass_enabled: Annotated[
        bool,
        Version(up_to=V2026_10),
        Field(
            description=(
                "If this organization has the split product navigation "
                "(Billing / Compass / Customers) enabled in the dashboard"
            ),
        ),
    ] = False
    merchant_migration_enabled: bool = Field(
        False,
        description=(
            "If this organization can migrate its billing from another "
            "provider (e.g. Stripe) to Polar."
        ),
    )
    config_as_code_enabled: Annotated[
        bool,
        Version(starting_from=V2027_01),
        Field(
            description=(
                "If this organization can manage its configuration from a "
                "declarative config document."
            ),
        ),
    ] = False
    catalog_versioning_enabled: Annotated[
        bool,
        Version(starting_from=V2027_01),
        Field(
            description=(
                "If changes to this organization's products, benefits and "
                "meters create new versions, published as catalogs. "
                "Config as code implies it."
            ),
        ),
    ] = False
    reducer_unique_meters_enabled: Annotated[
        bool,
        Version(starting_from=V2027_01),
        Field(
            description=(
                "If this organization can use unique aggregation meters "
                "with reducer billing."
            ),
        ),
    ] = False


class OrganizationFeatureSettingsUpdate(Schema):
    """Feature settings that organizations can update themselves.

    Other feature settings are managed by Polar staff: they're ignored if
    provided and keep their current value.
    """

    member_model_enabled: Annotated[
        bool,
        Version(up_to=V2026_10),
        Field(False, description="If this organization has the Member model enabled"),
    ] = False
    checkout_localization_enabled: bool = Field(
        False,
        description="If this organization has checkout localization enabled",
    )
    overview_metrics: Omissible[list[str]] = Field(
        MISSING,
        description="Ordered list of metric slugs shown on the dashboard overview.",
    )


DISPUTE_AUTO_ACCEPT_MAX_AMOUNT = 10_000


class OrganizationDisputeSettingsUpdate(Schema):
    auto_accept_below_amount: int | None = Field(
        None,
        ge=1,
        le=DISPUTE_AUTO_ACCEPT_MAX_AMOUNT,
        description=(
            "Concede disputes below this amount, in USD cents, without asking "
            "the organization. A dispute charged in another currency converts "
            "at the rate its payment settled at. `null` turns it off. The "
            "disputed amount and the processor's dispute fee are still deducted."
        ),
    )


class OrganizationDetailsInput(Schema):
    product_description: str | None = Field(
        None, description="Description of digital products being sold."
    )
    selling_categories: list[str] = Field(
        default_factory=list, description="Categories of products being sold."
    )
    pricing_models: list[str] = Field(
        default_factory=list, description="Pricing models used by the organization."
    )
    switching: bool = Field(False, description="Switching from another platform?")
    switching_from: (
        Literal["paddle", "lemon_squeezy", "gumroad", "stripe", "other"] | None
    ) = Field(None, description="Which platform the organization is migrating from.")


class OrganizationDetails(OrganizationDetailsInput):
    about: Annotated[str | None, Version(up_to=V2026_10)] = Field(
        None,
        deprecated=True,
        description="Brief information about you and your business.",
    )
    intended_use: Annotated[str | None, Version(up_to=V2026_10)] = Field(
        None,
        deprecated=True,
        description="How the organization will integrate and use Polar.",
    )
    customer_acquisition: Annotated[list[str], Version(up_to=V2026_10)] = Field(
        default_factory=list,
        deprecated=True,
        description="Main customer acquisition channels.",
    )
    future_annual_revenue: Annotated[int | None, Version(up_to=V2026_10)] = Field(
        None,
        ge=0,
        deprecated=True,
        description="Estimated revenue in the next 12 months",
    )
    previous_annual_revenue: Annotated[int | None, Version(up_to=V2026_10)] = Field(
        None,
        ge=0,
        deprecated=True,
        description="Revenue from last year if applicable.",
    )


class OrganizationSocialPlatforms(StrEnum):
    x = "x"
    github = "github"
    facebook = "facebook"
    instagram = "instagram"
    youtube = "youtube"
    tiktok = "tiktok"
    linkedin = "linkedin"
    threads = "threads"
    discord = "discord"
    other = "other"


PLATFORM_DOMAINS = {
    "x": ["twitter.com", "x.com"],
    "github": ["github.com"],
    "facebook": ["facebook.com", "fb.com"],
    "instagram": ["instagram.com"],
    "youtube": ["youtube.com", "youtu.be"],
    "tiktok": ["tiktok.com"],
    "linkedin": ["linkedin.com"],
    "threads": ["threads.net"],
    "discord": ["discord.gg", "discord.com"],
}

# Reverse mapping: domain -> platform for auto-detection
DOMAIN_TO_PLATFORM: dict[str, str] = {}
for _platform, _domains in PLATFORM_DOMAINS.items():
    for _domain in _domains:
        DOMAIN_TO_PLATFORM[_domain] = _platform


def detect_platform_from_url(url: str) -> str | None:
    """Detect the social platform from a URL's hostname."""
    try:
        parsed = urlparse(url.lower())
        hostname = parsed.hostname or ""
        hostname = hostname.removeprefix("www.")
        return DOMAIN_TO_PLATFORM.get(hostname)
    except Exception:
        return None


class OrganizationSocialLink(Schema):
    platform: OrganizationSocialPlatforms = Field(
        ..., description="The social platform of the URL"
    )
    url: HttpUrlToStr = Field(..., description="The URL to the organization profile")

    @model_validator(mode="before")
    @classmethod
    def validate_url(cls, data: dict[str, Any]) -> dict[str, Any]:
        url = data.get("url", "")
        if not url or not isinstance(url, str):
            return data
        url = url.lower()

        # Auto-detect platform from URL domain, fallback to "other"
        detected = detect_platform_from_url(url)
        data["platform"] = detected or "other"

        return data


def _merge_customer_email_settings_defaults(value: Any) -> Any:
    if isinstance(value, dict):
        return resolve_default_customer_email_settings(value)
    return value


CustomerEmailSettings = Annotated[
    OrganizationCustomerEmailSettings,
    BeforeValidator(_merge_customer_email_settings_defaults),
]


def _serialize_organization_identifier(value: str | None) -> str | None:
    version = _ACTIVE_API_VERSION.get()
    if value is None and version is not None and version <= V2026_10:
        return ""
    return value


OrganizationIdentifier = Annotated[
    str | None,
    PlainSerializer(_serialize_organization_identifier),
    VersionedJsonSchema(lambda _: {"type": "string"}, up_to=V2026_10),
]


class OrganizationBase(IDSchema, TimestampedSchema):
    display_name: Annotated[str, Version(starting_from=V2027_01)] = Field(
        description="Organization name for display, falling back to the slug and then the ID."
    )
    name: OrganizationIdentifier = Field(
        description="Organization name shown in checkout, customer portal, emails etc.",
    )
    slug: Annotated[
        OrganizationIdentifier,
        VersionedJsonSchema(
            lambda schema: {
                **schema,
                "description": "Organization slug used in checkout, the customer portal and card statements.",
            },
            starting_from=V2027_01,
        ),
        VersionedJsonSchema(
            lambda schema: {
                **schema,
                "description": "Unique organization slug in checkout, customer portal and credit card statements.",
            },
            up_to=V2026_10,
        ),
    ]
    avatar_url: str | None = Field(
        description="Avatar URL shown in checkout, customer portal, emails etc."
    )
    proration_behavior: ProrationBehaviorSetting = Field(
        description="Proration behavior applied when customer updates their subscription from the portal.",
    )
    allow_customer_updates: bool = Field(
        description="Whether customers can update their subscriptions from the customer portal.",
    )

    # Deprecated attributes
    bio: Annotated[SkipJsonSchema[str | None], Version(up_to=V2026_10)] = Field(
        ..., deprecated=""
    )
    company: Annotated[SkipJsonSchema[str | None], Version(up_to=V2026_10)] = Field(
        ...,
        deprecated="Legacy attribute no longer in use.",
    )
    blog: Annotated[SkipJsonSchema[str | None], Version(up_to=V2026_10)] = Field(
        ...,
        deprecated="Legacy attribute no longer in use.",
    )
    location: Annotated[SkipJsonSchema[str | None], Version(up_to=V2026_10)] = Field(
        ...,
        deprecated="Legacy attribute no longer in use.",
    )
    twitter_username: Annotated[SkipJsonSchema[str | None], Version(up_to=V2026_10)] = (
        Field(
            ...,
            deprecated="Legacy attribute no longer in use.",
        )
    )

    pledge_minimum_amount: Annotated[SkipJsonSchema[int], Version(up_to=V2026_10)] = (
        Field(0, deprecated=True)
    )
    pledge_badge_show_amount: Annotated[
        SkipJsonSchema[bool], Version(up_to=V2026_10)
    ] = Field(False, deprecated=True)
    default_upfront_split_to_contributors: Annotated[
        SkipJsonSchema[int | None], Version(up_to=V2026_10)
    ] = Field(None, deprecated=True)


def _hide_snoozed_status(status: OrganizationStatus) -> OrganizationStatus:
    if status == OrganizationStatus.SNOOZED:
        return OrganizationStatus.REVIEW
    return status


MerchantOrganizationStatus = Annotated[
    OrganizationStatus,
    AfterValidator(_hide_snoozed_status),
    OmitEnumValues(OrganizationStatus.SNOOZED, starting_from=V2027_01),
]


class LegacyOrganizationStatus(StrEnum):
    """
    Legacy organization status values kept for backward compatibility in schemas
    using OrganizationPublicBase.
    """

    CREATED = "created"
    UNDER_REVIEW = "under_review"
    DENIED = "denied"
    ACTIVE = "active"

    @classmethod
    def from_status(cls, status: OrganizationStatus) -> "LegacyOrganizationStatus":
        mapping = {
            OrganizationStatus.CREATED: LegacyOrganizationStatus.CREATED,
            OrganizationStatus.REVIEW: LegacyOrganizationStatus.UNDER_REVIEW,
            OrganizationStatus.SNOOZED: LegacyOrganizationStatus.UNDER_REVIEW,
            OrganizationStatus.DENIED: LegacyOrganizationStatus.DENIED,
            OrganizationStatus.ACTIVE: LegacyOrganizationStatus.ACTIVE,
            OrganizationStatus.BLOCKED: LegacyOrganizationStatus.DENIED,
            OrganizationStatus.OFFBOARDING: LegacyOrganizationStatus.ACTIVE,
            OrganizationStatus.OFFBOARDED: LegacyOrganizationStatus.DENIED,
        }
        try:
            return mapping[status]
        except KeyError as e:
            raise ValueError("Unknown OrganizationStatus") from e


class OrganizationPublicBase(OrganizationBase):
    # Attributes that we used to have publicly, but now want to hide from
    # the public schema.
    # Keep it for now for backward compatibility in the SDK
    email: Annotated[SkipJsonSchema[str | None], Version(up_to=V2026_10)]
    website: Annotated[SkipJsonSchema[str | None], Version(up_to=V2026_10)]
    socials: Annotated[
        SkipJsonSchema[list[OrganizationSocialLink]], Version(up_to=V2026_10)
    ]
    status: Annotated[
        SkipJsonSchema[LegacyOrganizationStatus],
        Version(up_to=V2026_10),
        BeforeValidator(LegacyOrganizationStatus.from_status),
    ]
    details_submitted_at: Annotated[
        SkipJsonSchema[datetime | None], Version(up_to=V2026_10)
    ]

    feature_settings: Annotated[
        SkipJsonSchema[OrganizationFeatureSettings | None], Version(up_to=V2026_10)
    ]
    subscription_settings: Annotated[
        SkipJsonSchema[OrganizationSubscriptionSettings], Version(up_to=V2026_10)
    ]
    customer_email_settings: Annotated[
        SkipJsonSchema[CustomerEmailSettings], Version(up_to=V2026_10)
    ]


class Organization(OrganizationBase):
    email: str | None = Field(description="Public support email.")
    website: str | None = Field(description="Official website of the organization.")
    socials: Annotated[list[OrganizationSocialLink], Version(up_to=V2026_10)] = Field(
        deprecated="Social links are no longer collected.",
        description="Links to social profiles.",
    )
    status: MerchantOrganizationStatus = Field(
        description="Current organization status"
    )
    details_submitted_at: datetime | None = Field(
        description="When the business details were submitted for review.",
    )
    onboarding_resubmission_requested_at: datetime | None = Field(
        description=(
            "When Polar requested that the organization review and resubmit "
            "its onboarding information, if applicable."
        ),
    )
    sso_enforced: bool = Field(
        description=(
            "Whether members must access this organization through its SSO connection."
        ),
    )

    default_presentment_currency: str = Field(
        description=(
            "Default presentment currency. "
            "Used as fallback in checkout and customer portal, "
            "if the customer's local currency is not available."
        )
    )
    default_tax_behavior: TaxBehaviorOption = Field(
        description="Default tax behavior applied on products."
    )
    feature_settings: OrganizationFeatureSettings | None = Field(
        description="Organization feature settings",
    )
    subscription_settings: OrganizationSubscriptionSettings = Field(
        description="Settings related to subscriptions management",
    )
    customer_email_settings: CustomerEmailSettings = Field(
        description="Settings related to customer emails",
    )
    customer_portal_settings: OrganizationCustomerPortalSettings = Field(
        description="Settings related to the customer portal",
    )
    dispute_settings: OrganizationDisputeSettings = Field(
        description="Settings related to disputes",
    )
    embed_hosts: Annotated[
        list[str],
        Version(up_to=V2026_10),
        Field(description=_embed_hosts_description),
    ]
    country: CountryAlpha2 | None = Field(
        None, description="Two-letter country code (ISO 3166-1 alpha-2)."
    )

    platform_id: Annotated[UUID4 | None, Version(starting_from=V2027_01)] = Field(
        description="ID of the platform that manages the organization."
    )
    external_id: Annotated[str | None, Version(starting_from=V2027_01)] = Field(
        description="ID of the organization in its platform's system."
    )
    account_id: UUID4 | None = Field(description="ID of the transactions account.")
    payout_account_id: UUID4 | None = Field(description="ID of the payout account.")

    capabilities: OrganizationCapabilities = Field(
        description="Capabilities currently granted to the organization.",
    )

    @computed_field(  # type: ignore[prop-decorator]
        exclude_if=Version(up_to=V2026_10).exclude_if,
        deprecated="Notification preferences are now configured per member.",
    )
    @property
    def notification_settings(self) -> SkipJsonSchema[OrganizationNotificationSettings]:
        """Deprecated. Notification preferences are now configured per member,
        not at the organization level. Still serialized with a static default for
        backward compatibility with older SDK versions that require the field, but
        hidden from the schema so it's dropped from future SDK versions."""
        return OrganizationNotificationSettings(
            new_order=True,
            new_subscription=True,
            chargeback_prevention=True,
            subscription_renewal=False,
        )


class OrganizationWithRole(Organization):
    """Variant of `Organization` embedded on `GET /v1/users/me` that
    includes the user's role on the organization."""

    role: OrganizationRole = Field(description="The user's role on this organization.")
    platform_id: UUID4 | None
    permissions: list[OrganizationPermission] = Field(
        description="The permissions the user's role grants on this organization."
    )

    @classmethod
    def from_organization(
        cls, organization: Any, role: OrganizationRole
    ) -> "OrganizationWithRole":
        """Build from a SQLAlchemy `Organization` plus the user's role."""
        return cls.model_validate_overlay(
            organization, role=role, permissions=sorted(ROLE_PERMISSIONS[role])
        )


class OrganizationRoleDefinition(Schema):
    """A role available in an organization and the permissions it grants."""

    id: OrganizationRole = Field(description="The role identifier.")
    permissions: list[OrganizationPermission] = Field(
        description="The permissions this role grants in the organization."
    )


class OrganizationEmbedStatus(Schema):
    embed_hosts: list[str] = Field(description=_embed_hosts_description)
    shared_hosts: list[str] = Field(
        description=(
            "Entries of `embed_hosts` admitting every tenant of a platform, "
            "such as `*.vercel.app`."
        )
    )
    wallet_hosts: list[str] = Field(
        description=(
            "Entries of `embed_hosts` registered with Stripe for wallet payments, "
            "such as Apple Pay and Google Pay."
        )
    )
    pending_wallet_hosts: list[str] = Field(
        description=(
            "Entries of `embed_hosts` that get wallet payments once the "
            "organization can take payments."
        )
    )


class OrganizationEmbedHosts(Schema):
    hosts: list[str] = Field(description=_embed_hosts_description)


class OrganizationEmbedHostsAdd(Schema):
    hosts: EmbedHostsInput


class OrganizationKYC(Organization):
    """Organization with compliance/KYC details. Only returned from the dedicated KYC endpoint."""

    details: OrganizationDetails | None = Field(
        None,
        description="Organization compliance details. Only visible to organization members.",
    )


class OrganizationIndividualLegalEntitySchema(Schema):
    type: Literal["individual"]


class OrganizationCompanyLegalEntitySchema(Schema):
    type: Literal["company"]
    registered_name: str


OrganizationLegalEntitySchema = Annotated[
    OrganizationIndividualLegalEntitySchema | OrganizationCompanyLegalEntitySchema,
    Field(discriminator="type"),
]


class OrganizationCreate(Schema):
    name: NameInput
    slug: SlugInput | None = Field(
        None, description="Required, except for an organization created by a platform."
    )
    external_id: Annotated[
        Annotated[str, StringConstraints(min_length=1)] | None,
        Version(starting_from=V2027_01),
    ] = Field(
        None,
        description=(
            "ID of the organization in the platform's system. "
            "Only a platform can set it."
        ),
    )
    customer_invoice_prefix: Annotated[
        Omissible[CustomerInvoicePrefix], Version(starting_from=V2027_01)
    ] = Field(
        MISSING,
        description=(
            "Prefix of customer invoice numbers. Defaults to the slug, "
            "or to the start of the organization ID. Only a platform can set it."
        ),
    )
    avatar_url: AvatarUrl | None = None
    legal_entity: OrganizationLegalEntitySchema | None = None
    email: EmailStrDNS | None = Field(None, description="Public support email.")
    website: HttpUrlToStr | None = Field(
        None, description="Official website of the organization."
    )
    socials: Annotated[list[OrganizationSocialLink] | None, Version(up_to=V2026_10)] = (
        Field(
            None,
            deprecated="Social links are no longer collected. This value is ignored.",
            description="Link to social profiles.",
        )
    )
    details: OrganizationDetailsInput | None = Field(
        None,
        description="Additional, private, business details Polar needs about active organizations for compliance (KYC).",
    )
    country: CountryAlpha2Input | None = Field(
        None, description="Two-letter country code (ISO 3166-1 alpha-2)."
    )
    feature_settings: OrganizationFeatureSettingsUpdate | None = None
    subscription_settings: OrganizationSubscriptionSettings | None = None
    customer_email_settings: OrganizationCustomerEmailSettings | None = None
    customer_portal_settings: OrganizationCustomerPortalSettings | None = None
    default_presentment_currency: PresentmentCurrency = Field(
        PresentmentCurrency.usd,
        description="Default presentment currency for the organization",
    )
    default_tax_behavior: TaxBehaviorOption = Field(
        default=TaxBehaviorOption.location,
        description="Default tax behavior applied on products.",
    )


class OrganizationUpdate(Schema):
    name: Omissible[NameInput] = MISSING
    avatar_url: AvatarUrl | None = None

    email: EmailStrDNS | None = Field(None, description="Public support email.")
    website: HttpUrlToStr | None = Field(
        None, description="Official website of the organization."
    )
    socials: Annotated[
        Omissible[list[OrganizationSocialLink]], Version(up_to=V2026_10)
    ] = Field(
        MISSING,
        deprecated="Social links are no longer collected. This value is ignored.",
        description="Links to social profiles.",
    )
    details: Omissible[OrganizationDetailsInput] = Field(
        MISSING,
        description="Additional, private, business details Polar needs about active organizations for compliance (KYC).",
    )
    country: CountryAlpha2Input | None = Field(
        None, description="Two-letter country code (ISO 3166-1 alpha-2)."
    )

    feature_settings: Omissible[OrganizationFeatureSettingsUpdate] = MISSING
    subscription_settings: Omissible[OrganizationSubscriptionSettings] = MISSING
    customer_email_settings: Omissible[OrganizationCustomerEmailSettings] = MISSING
    customer_portal_settings: Omissible[OrganizationCustomerPortalSettings] = MISSING
    dispute_settings: Omissible[OrganizationDisputeSettingsUpdate] = MISSING
    default_presentment_currency: Omissible[PresentmentCurrency] = Field(
        MISSING, description="Default presentment currency for the organization"
    )
    default_tax_behavior: Omissible[TaxBehaviorOption] = Field(
        MISSING, description="Default tax behavior applied on products."
    )
    sso_enforced: Omissible[bool] = Field(
        MISSING,
        description=(
            "Whether members must access this organization through its SSO "
            "connection. Turning this on requires an active SSO session for "
            "this organization and at least one enabled SSO connection."
        ),
    )


class OrganizationReviewSubmissionDetails(Schema):
    product_description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=30)
    ]


def _empty_review_submission_details_to_dict(value: Any) -> Any:
    if value is None:
        return {}
    return value


class OrganizationReviewSubmission(Schema):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    website: Annotated[str, StringConstraints(min_length=1)]
    email: EmailStrDNS
    details: Annotated[
        OrganizationReviewSubmissionDetails,
        BeforeValidator(_empty_review_submission_details_to_dict),
    ]


class OrganizationReviewSubmissionBody(Schema):
    body: OrganizationReviewSubmission


class OrganizationPaymentStatus(Schema):
    payment_ready: bool = Field(
        description="Whether the organization is ready to accept payments"
    )
    organization_status: MerchantOrganizationStatus = Field(
        description="Current organization status"
    )
    onboarding_resubmission_requested_at: datetime | None = Field(
        description=(
            "When Polar requested that the organization review and resubmit "
            "its onboarding information, if applicable. Null for organizations "
            "that have never been reset for review."
        ),
    )


class OrganizationAppealRequest(Schema):
    reason: Annotated[
        str,
        StringConstraints(min_length=50, max_length=5000),
        Field(
            description="Detailed explanation of why this organization should be approved. Minimum 50 characters."
        ),
    ]


class OrganizationAppealResponse(Schema):
    success: bool = Field(description="Whether the appeal was successfully submitted")
    message: str = Field(description="Success or error message")
    appeal_submitted_at: datetime = Field(description="When the appeal was submitted")


class OrganizationReviewStatus(Schema):
    verdict: Literal["PASS", "FAIL", "UNCERTAIN"] | None = Field(
        default=None, description="AI validation verdict"
    )
    reason: str | None = Field(default=None, description="Reason for the verdict")
    appeal_submitted_at: datetime | None = Field(
        default=None, description="When appeal was submitted"
    )
    appeal_reason: str | None = Field(default=None, description="Reason for the appeal")
    appeal_decision: OrganizationReview.AppealDecision | None = Field(
        default=None, description="Decision on the appeal (approved/rejected)"
    )
    appeal_reviewed_at: datetime | None = Field(
        default=None, description="When appeal was reviewed"
    )
    appeal_case_id: UUID4 | None = Field(
        default=None,
        description="ID of the human-review support case, if one was opened",
    )

    @classmethod
    def from_review(
        cls, review: OrganizationReview, case: ReviewAppealSupportCase | None
    ) -> Self:
        return cls(
            verdict=review.verdict,  # type: ignore[arg-type]
            reason=review.reason,
            appeal_submitted_at=review.appeal_submitted_at,
            appeal_reason=review.appeal_reason,
            appeal_decision=review.appeal_decision,
            appeal_reviewed_at=review.appeal_reviewed_at,
            appeal_case_id=case.id if case is not None else None,
        )


class OrganizationReviewCheckKey(StrEnum):
    """Stable identifiers for each check. Adding a new key is a coordinated FE+BE change."""

    IDENTITY_EMAIL = "identity.email"
    IDENTITY_STRIPE_VERIFICATION = "identity.stripe_identity_verification"
    PRODUCT_DESCRIPTION = "product_description"
    PRODUCT_URL = "product_url"
    PAYOUT_ACCOUNT = "payout_account"
    PRODUCT_CONFIGURATION = "product_configuration"
    SETUP_READINESS = "setup_readiness"


class OrganizationReviewCheckStatus(StrEnum):
    PASSED = "passed"
    WARNING = "warning"  # attention flag; does NOT block submission
    FAILED = "failed"
    PENDING = "pending"


class OrganizationReviewCheckReason(StrEnum):
    """Reasons explaining a check's status. Scoped reasons are namespaced
    with the prefix of the check key they apply to."""

    # Universal
    NOT_STARTED = "not_started"
    NOT_AUTHORIZED = "not_authorized"
    IN_PROGRESS = "in_progress"
    EXTERNAL_PENDING = "external_pending"

    # Identity
    IDENTITY_REJECTED = "identity.rejected"
    IDENTITY_PERSONAL_EMAIL = "identity.personal_email"
    IDENTITY_DOMAIN_MISMATCH = "identity.domain_mismatch"
    IDENTITY_EMAIL_UNVERIFIED = "identity.email_unverified"

    # Product URL
    PRODUCT_URL_UNREACHABLE = "product_url.unreachable"

    # Payout account
    PAYOUT_ACCOUNT_REQUIREMENTS_DUE = "payout_account.requirements_due"
    PAYOUT_ACCOUNT_PAYOUTS_DISABLED = "payout_account.payouts_disabled"

    # Setup readiness
    SETUP_READINESS_WEBHOOK_MISSING = "setup_readiness.webhook_missing"
    SETUP_READINESS_CHECKOUT_LINK_NOT_FULFILLABLE = (
        "setup_readiness.checkout_link_not_fulfillable"
    )


class OrganizationReviewSubCheckKey(StrEnum):
    """Stable identifiers for nested sub-checks inside a parent check."""

    SETUP_READINESS_CHECKOUT_LINK = "setup_readiness.checkout_link"
    SETUP_READINESS_ACCESS_TOKEN = "setup_readiness.access_token"
    SETUP_READINESS_WEBHOOK = "setup_readiness.webhook"


class OrganizationReviewSubCheck(Schema):
    """A nested sub-item that contributes to a parent check's rolled-up status.

    Sub-checks expose the per-component breakdown for aggregate checks (e.g.
    `setup_readiness`) so the frontend doesn't have to re-derive which path
    is configured. The parent's `status` is the source of truth for gating;
    reasons explaining a sub-item live on the sub-check itself.
    """

    key: OrganizationReviewSubCheckKey
    status: OrganizationReviewCheckStatus
    reasons: list[OrganizationReviewCheckReason] = Field(
        default_factory=list,
        description="Reasons for the sub-check's current status. Empty when `passed`.",
    )
    value: str | None = Field(
        default=None,
        description="Optional contextual value associated with the sub-check.",
    )


class OrganizationReviewCheck(Schema):
    """A single item in the self-review checklist."""

    key: OrganizationReviewCheckKey
    status: OrganizationReviewCheckStatus
    reasons: list[OrganizationReviewCheckReason] = Field(
        default_factory=list,
        description="Reasons for the current status. Empty when `passed`.",
    )
    value: str | None = Field(
        default=None,
        description=(
            "Optional contextual value associated with the check, e.g. the "
            "product URL for the `product_url` check."
        ),
    )
    sub_checks: list[OrganizationReviewSubCheck] = Field(
        default_factory=list,
        description=(
            "Per-component breakdown, populated only for aggregate checks "
            "(currently `setup_readiness`). The parent `status` is the "
            "source of truth for gating."
        ),
    )


class OrganizationReviewAppeal(Schema):
    submitted_at: datetime
    reviewed_at: datetime | None = None
    decision: OrganizationReview.AppealDecision | None = None


OrganizationReviewVerdict = Literal["pass", "fail"]


class OrganizationReviewState(Schema):
    """Merchant self-review checklist. Frozen once `submitted_at` is set."""

    can_submit: bool = Field(
        description=(
            "True when `submitted_at` is null AND no preliminary check is "
            "`failed` or `pending`. Warnings do not block submission."
        )
    )
    submitted_at: datetime | None = None
    verdict: OrganizationReviewVerdict | None = None
    appeal: OrganizationReviewAppeal | None = None
    preliminary_steps: list[OrganizationReviewCheck] = Field(default_factory=list)


class OrganizationDeletionBlockedReason(StrEnum):
    """Reasons why an organization cannot be immediately deleted."""

    HAS_ORDERS = "has_orders"
    HAS_ACTIVE_SUBSCRIPTIONS = "has_active_subscriptions"
    STRIPE_ACCOUNT_DELETION_FAILED = "stripe_account_deletion_failed"


class OrganizationDeletionResponse(Schema):
    """Response for organization deletion request."""

    deleted: bool = Field(
        description="Whether the organization was immediately deleted"
    )
    requires_support: bool = Field(
        description="Whether a support ticket was created for manual handling"
    )
    blocked_reasons: list[OrganizationDeletionBlockedReason] = Field(
        default_factory=list,
        description="Reasons why immediate deletion is blocked",
    )


class OrganizationValidateWebsiteRequest(Schema):
    url: HttpUrl = Field(description="The URL to validate.")


class OrganizationValidateWebsiteResponse(Schema):
    reachable: bool = Field(description="Whether the URL is reachable.")
    status: int | None = Field(
        default=None, description="HTTP status code returned by the URL."
    )
    error: str | None = Field(
        default=None, description="Error message if the URL is not reachable."
    )


class OrganizationPayoutAccountSet(Schema):
    payout_account_id: UUID4 = Field(
        description="ID of the payout account to set on the organization."
    )


class OrganizationSlugUpdate(Schema):
    slug: SlugInput


class OrganizationSlugChange(Schema):
    slug: str = Field(description="The slug before the change.")
    changed_at: datetime = Field(description="When the slug was changed.")
    released_at: datetime | None = Field(
        description=(
            "When the previous slug became available to other organizations. "
            "Null while the organization still reserves it."
        )
    )


class OrganizationSlugState(Schema):
    slug: str | None = Field(description="The current slug.")
    editable: bool = Field(
        description="Whether the organization can change its slug itself right now."
    )
    history: list[OrganizationSlugChange] = Field(
        description="Previous slugs, oldest first."
    )


class OrganizationListParams(QuerySchema):
    slug: str | None = Field(None, description="Filter by slug.")
    external_id: Annotated[
        MultipleQueryFilter[str] | None, Version(starting_from=V2027_01)
    ] = Field(
        None,
        title="ExternalID Filter",
        description="Filter by organization external ID.",
    )
