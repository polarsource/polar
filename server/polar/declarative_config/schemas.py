from decimal import Decimal
from enum import StrEnum
from functools import cache
from typing import Annotated, Any, Literal, Self

from annotated_types import Gt
from polar_currency import PresentmentCurrency
from pydantic import (
    UUID4,
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    model_validator,
)
from pydantic.json_schema import GenerateJsonSchema, JsonSchemaMode

from polar.benefit.strategies.base.schemas import (
    BENEFIT_DESCRIPTION_MAX_LENGTH,
    BENEFIT_DESCRIPTION_MIN_LENGTH,
)
from polar.benefit.strategies.custom.schemas import BenefitCustomCreateProperties
from polar.benefit.strategies.license_keys.schemas import (
    BenefitLicenseKeysCreateProperties,
    BenefitLicenseKeysProperties,
)
from polar.benefit.strategies.slack_shared_channel.schemas import (
    BenefitSlackSharedChannelCreateProperties,
)
from polar.custom_field.schemas import (
    CheckboxPropertiesInput,
    DatePropertiesInput,
    Name,
    NumberPropertiesInput,
    SelectPropertiesInput,
    Slug,
    TextPropertiesInput,
)
from polar.enums import (
    MeterInterval,
    ProrationBehaviorSetting,
    SubscriptionProrationBehavior,
    SubscriptionRecurringInterval,
    TaxBehaviorOption,
)
from polar.kit.external_id import ExternalID
from polar.kit.metadata import MetadataInputMixin, MetadataOutputType
from polar.kit.schemas import IDSchema, Int32, Schema, SetSchemaReference
from polar.kit.trial import TrialConfigurationInputMixin, TrialInterval
from polar.kit.versioning import APIVersion, QuerySchema, api_version_context
from polar.kit.visibility import Visibility
from polar.meter.aggregation import Aggregation
from polar.meter.filter import Filter
from polar.meter.schemas import MeterCreateBase
from polar.meter.unit import MeterUnit
from polar.models.benefit import BenefitType, BenefitVisibility
from polar.models.catalog import CatalogStatus
from polar.models.custom_field import (
    CustomFieldCheckboxProperties,
    CustomFieldDateProperties,
    CustomFieldNumberProperties,
    CustomFieldSelectProperties,
    CustomFieldTextProperties,
    CustomFieldType,
)
from polar.models.organization import DEFAULT_TRIAL_ENDED_REACTIVATION_PERIOD
from polar.models.product import ProductVisibility
from polar.models.product_price import ProductPriceAmountType
from polar.organization.schemas import OrganizationID
from polar.product.meter_interval import meter_interval_divides_billing_interval
from polar.product.schemas import (
    PriceAmount,
    ProductDescription,
    ProductName,
    ProductPriceCreateBase,
    ProductPriceFixedCreate,
    ProductPriceSeatBasedCreate,
    ProductPriceUnitBasedCreate,
    UnitLabel,
)
from polar.product.tiers import TiersInput, TierType

MAXIMUM_METERS = 100
MAXIMUM_BENEFITS = 100
MAXIMUM_PRODUCTS = 100
MAXIMUM_CUSTOM_FIELDS = 100


class ConfigDeprecationMixin(BaseModel):
    deprecated: Annotated[bool | None, AfterValidator(bool)] = Field(
        default=False,
        exclude=True,
        description=(
            "Keeps the resource for customers who still use it, "
            "but active products and benefits can't reference it. "
            "Leaving it empty is the same as `false`."
        ),
    )


class ConfigMeter(ConfigDeprecationMixin, MeterCreateBase):
    model_config = ConfigDict(extra="forbid")

    external_id: ExternalID = Field(
        ...,
        description=(
            "Your identifier for the meter. "
            "Used to match the config entry with an existing meter."
        ),
    )


MeterReference = Annotated[
    str,
    Field(
        min_length=1,
        description="The `external_id` of a meter declared in the same config.",
    ),
]

ProductReference = Annotated[
    str,
    Field(
        min_length=1,
        description="The `external_id` of a product declared in the same config.",
    ),
]

CustomFieldReference = Annotated[
    Slug,
    Field(description="The `slug` of a custom field declared in the same config."),
]

BenefitReference = Annotated[
    str,
    Field(
        min_length=1,
        description="The `external_id` of a benefit declared in the same config.",
    ),
]


class ConfigBenefitBase(ConfigDeprecationMixin, MetadataInputMixin, Schema):
    model_config = ConfigDict(extra="forbid")

    external_id: ExternalID = Field(
        ...,
        description="Your identifier for the benefit, used to match it.",
    )
    description: str = Field(
        ...,
        min_length=BENEFIT_DESCRIPTION_MIN_LENGTH,
        max_length=BENEFIT_DESCRIPTION_MAX_LENGTH,
        description=(
            "The description of the benefit. "
            "Will be displayed on products having this benefit."
        ),
    )
    visibility: BenefitVisibility = Field(
        default=Visibility.public,
        description="The visibility of the benefit.",
    )


class ConfigBenefitFeatureFlag(ConfigBenefitBase):
    type: Literal[BenefitType.feature_flag]


class ConfigBenefitMeterCreditProperties(Schema):
    model_config = ConfigDict(extra="forbid")

    meter: MeterReference
    units: Annotated[Int32, Gt(0)] = Field(
        description="Number of units credited on the meter each cycle."
    )
    rollover: bool = Field(
        default=False,
        description="Whether unused units carry over to the next cycle.",
    )
    prorate: bool = Field(
        default=False,
        description=(
            "Whether a plan change in the middle of a cycle credits and claws "
            "back units in proportion to the time left in the cycle."
        ),
    )


class ConfigBenefitMeterCredit(ConfigBenefitBase):
    type: Literal[BenefitType.meter_credit]
    properties: ConfigBenefitMeterCreditProperties


class ConfigBenefitCustomProperties(BenefitCustomCreateProperties):
    model_config = ConfigDict(extra="forbid")


class ConfigBenefitCustom(ConfigBenefitBase):
    type: Literal[BenefitType.custom]
    properties: ConfigBenefitCustomProperties = Field(
        default_factory=ConfigBenefitCustomProperties
    )


class ConfigBenefitLicenseKeysProperties(BenefitLicenseKeysCreateProperties):
    model_config = ConfigDict(extra="forbid")


class ConfigBenefitLicenseKeys(ConfigBenefitBase):
    type: Literal[BenefitType.license_keys]
    properties: ConfigBenefitLicenseKeysProperties = Field(
        default_factory=ConfigBenefitLicenseKeysProperties
    )


class ConfigBenefitSlackSharedChannelProperties(
    BenefitSlackSharedChannelCreateProperties
):
    model_config = ConfigDict(extra="forbid")


class ConfigBenefitSlackSharedChannel(ConfigBenefitBase):
    type: Literal[BenefitType.slack_shared_channel]
    visibility: Literal[Visibility.public] = Field(
        default=Visibility.public,
        description=(
            "Always `public`: customers set up their channel in the customer portal."
        ),
    )
    properties: ConfigBenefitSlackSharedChannelProperties


ConfigBenefit = Annotated[
    ConfigBenefitFeatureFlag
    | ConfigBenefitMeterCredit
    | ConfigBenefitSlackSharedChannel
    | ConfigBenefitCustom
    | ConfigBenefitLicenseKeys,
    Discriminator("type"),
    SetSchemaReference("ConfigBenefit"),
]

CONFIG_BENEFIT_TYPES = (
    BenefitType.feature_flag,
    BenefitType.meter_credit,
    BenefitType.slack_shared_channel,
    BenefitType.custom,
    BenefitType.license_keys,
)


class ConfigProductPriceSeatBased(ProductPriceSeatBasedCreate):
    model_config = ConfigDict(extra="forbid")

    minimum_units: int = Field(
        default=1,
        ge=1,
        description="The minimum purchasable seat quantity (inclusive).",
    )


class ConfigProductPriceUnitBased(ProductPriceUnitBasedCreate):
    model_config = ConfigDict(extra="forbid")

    minimum_units: int = Field(
        default=1,
        ge=1,
        description="The minimum purchasable unit quantity (inclusive).",
    )


class ConfigProductPriceMeteredTiers(ProductPriceCreateBase):
    model_config = ConfigDict(extra="forbid")

    amount_type: Literal[ProductPriceAmountType.metered_tiers]
    meter: MeterReference
    tiers: TiersInput
    cap_amount: Int32 | None = Field(
        default=None, ge=0, description="Optional maximum charge in cents."
    )

    @model_validator(mode="after")
    def validate_last_tier_unbounded(self) -> Self:
        if self.tiers.last_bound is not None:
            raise ValueError(
                "The last tier must be unbounded (bound set to null), "
                "since usage has no upper limit"
            )
        return self


class ConfigProductPriceFixed(ProductPriceFixedCreate):
    model_config = ConfigDict(extra="forbid")

    price_amount: Annotated[
        PriceAmount,
        Field(
            ge=0,
            description=(
                "The price in cents. Set to `0` for a free price. "
                "Must be at least the currency's minimum amount."
            ),
        ),
    ]


class ConfigProductPriceMeteredUnit(ProductPriceCreateBase):
    model_config = ConfigDict(extra="forbid")

    amount_type: Literal[ProductPriceAmountType.metered_unit]
    meter: MeterReference
    unit_amount: Decimal = Field(
        gt=0,
        max_digits=17,
        decimal_places=12,
        description="The price per unit in cents. Supports up to 12 decimal places.",
    )
    cap_amount: Int32 | None = Field(
        default=None, ge=0, description="Optional maximum charge in cents."
    )


ConfigProductPrice = Annotated[
    ConfigProductPriceFixed
    | ConfigProductPriceMeteredUnit
    | ConfigProductPriceSeatBased
    | ConfigProductPriceMeteredTiers
    | ConfigProductPriceUnitBased,
    Discriminator("amount_type"),
    SetSchemaReference("ConfigProductPrice"),
]


class ConfigProductCustomField(Schema):
    model_config = ConfigDict(extra="forbid")

    field: CustomFieldReference
    required: bool = Field(
        default=False,
        description="Whether customers must fill in the field at checkout.",
    )


class ConfigProduct(
    ConfigDeprecationMixin, MetadataInputMixin, TrialConfigurationInputMixin, Schema
):
    model_config = ConfigDict(extra="forbid")

    external_id: ExternalID = Field(
        ...,
        description="Your identifier for the product, used to match it.",
    )
    name: ProductName
    description: ProductDescription = None
    visibility: ProductVisibility = Field(
        default=Visibility.public, description="The visibility of the product."
    )
    recurring_interval: SubscriptionRecurringInterval | None = Field(
        default=None,
        description=(
            "The recurring interval of the product. "
            "Leave it empty for a one-time purchase."
        ),
    )
    recurring_interval_count: int | None = Field(
        default=None,
        ge=1,
        le=999,
        description="Billing cycle length in intervals. Defaults to 1.",
    )
    meter_interval: MeterInterval | None = Field(
        default=None,
        description=(
            "Optional meter cycle, independent of the billing interval. "
            "Overage settlement, meter resets and meter-credit grants run on it. "
            "It must evenly divide the billing interval. "
            "Leave it empty to follow the billing interval. "
            "Can't be updated once the product is applied. "
            "Leaving it empty on an existing product keeps its current cycle."
        ),
    )
    meter_interval_count: int | None = Field(
        default=None,
        ge=1,
        le=999,
        description="Meter cycle length in intervals. Defaults to 1.",
    )
    # Export sends null for the default.
    trial_payment_setup_required: Annotated[
        bool, BeforeValidator(lambda v: True if v is None else v)
    ] = Field(
        default=True,
        description=(
            "Whether customers need a payment method to start the trial. "
            "Defaults to `true`."
        ),
    )
    prices: list[ConfigProductPrice] = Field(
        min_length=1, description="The prices of the product."
    )
    benefits: list[BenefitReference] = Field(
        default_factory=list,
        description="The benefits granted by the product.",
    )
    custom_fields: list[ConfigProductCustomField] = Field(
        default_factory=list,
        description=(
            "Custom fields asked at checkout, in this order. "
            "Leaving it empty removes them from the product. "
            "Ignored when the config omits `custom_fields`: the product keeps "
            "its custom fields."
        ),
    )

    @model_validator(mode="after")
    def validate_recurring(self) -> Self:
        if not self.trial_payment_setup_required and self.trial_interval is None:
            raise ValueError("Only products with a trial can skip the payment method.")
        if self.recurring_interval is None:
            if self.recurring_interval_count is not None:
                raise ValueError(
                    "One-time products can't have a recurring interval count."
                )
            if self.trial_interval is not None or self.trial_interval_count is not None:
                raise ValueError(
                    "Trial configuration is only supported on recurring products."
                )
            if self.meter_interval is not None or self.meter_interval_count is not None:
                raise ValueError(
                    "A meter cycle is only supported on recurring products."
                )
            if any(
                isinstance(
                    price,
                    (ConfigProductPriceMeteredUnit, ConfigProductPriceMeteredTiers),
                )
                for price in self.prices
            ):
                raise ValueError(
                    "Metered pricing is not supported on one-time products."
                )
        else:
            if self.recurring_interval_count is None:
                self.recurring_interval_count = 1
            self._validate_meter_cycle(
                self.recurring_interval, self.recurring_interval_count
            )
        return self

    def _validate_meter_cycle(
        self,
        recurring_interval: SubscriptionRecurringInterval,
        recurring_interval_count: int,
    ) -> None:
        if self.meter_interval is None:
            if self.meter_interval_count is not None:
                raise ValueError("A meter interval count requires a meter interval.")
            return
        if self.meter_interval_count is None:
            self.meter_interval_count = 1
        if not meter_interval_divides_billing_interval(
            self.meter_interval,
            self.meter_interval_count,
            recurring_interval,
            recurring_interval_count,
        ):
            raise ValueError(
                "The meter cycle must evenly divide the billing cycle, "
                "so it re-aligns with the billing cycle at every renewal."
            )


class ConfigCustomFieldBase(MetadataInputMixin, Schema):
    model_config = ConfigDict(extra="forbid")

    slug: Slug
    name: Name

    # Custom fields are matched by slug, other resources by external_id.
    @property
    def external_id(self) -> str:
        return self.slug


class ConfigCustomFieldText(ConfigCustomFieldBase):
    type: Literal[CustomFieldType.text]
    properties: TextPropertiesInput


class ConfigCustomFieldNumber(ConfigCustomFieldBase):
    type: Literal[CustomFieldType.number]
    properties: NumberPropertiesInput


class ConfigCustomFieldDate(ConfigCustomFieldBase):
    type: Literal[CustomFieldType.date]
    properties: DatePropertiesInput


class ConfigCustomFieldCheckbox(ConfigCustomFieldBase):
    type: Literal[CustomFieldType.checkbox]
    properties: CheckboxPropertiesInput


class ConfigCustomFieldSelect(ConfigCustomFieldBase):
    type: Literal[CustomFieldType.select]
    properties: SelectPropertiesInput


ConfigCustomField = Annotated[
    ConfigCustomFieldText
    | ConfigCustomFieldNumber
    | ConfigCustomFieldDate
    | ConfigCustomFieldCheckbox
    | ConfigCustomFieldSelect,
    Discriminator("type"),
    SetSchemaReference("ConfigCustomField"),
]


class ConfigSettingsPayments(Schema):
    model_config = ConfigDict(extra="forbid")

    currency: PresentmentCurrency = Field(
        default=PresentmentCurrency.usd,
        description=(
            "The organization's default presentment currency. "
            "Every active product must have a price in it. Defaults to `usd`."
        ),
    )
    tax: TaxBehaviorOption = Field(
        default=TaxBehaviorOption.location,
        description=(
            "The organization's default tax behavior, used by prices without "
            "their own. Defaults to `location`."
        ),
    )


class ConfigSettingsSubscriptions(Schema):
    model_config = ConfigDict(extra="forbid")

    allow_multiple_subscriptions: bool = Field(
        default=False,
        description=(
            "Whether a customer can have several active subscriptions at once. "
            "Config as code doesn't support it yet, so it must be `false`. "
            "Defaults to `false`."
        ),
    )
    proration_behavior: ProrationBehaviorSetting = Field(
        default=SubscriptionProrationBehavior.prorate,
        description=(
            "How customers are billed when their subscription changes. "
            "Defaults to `prorate`."
        ),
    )
    benefit_revocation_grace_period: int = Field(
        default=0,
        ge=0,
        description=(
            "Days to wait before revoking benefits while a failed payment is "
            "retried. Defaults to `0`."
        ),
    )
    trial_ended_reactivation_period: int = Field(
        default=DEFAULT_TRIAL_ENDED_REACTIVATION_PERIOD,
        ge=0,
        description=(
            "Days a customer can add a payment method to reactivate a "
            "subscription whose trial ended without one, before it's canceled. "
            f"Defaults to `{DEFAULT_TRIAL_ENDED_REACTIVATION_PERIOD}`."
        ),
    )
    prevent_trial_abuse: bool = Field(
        default=False,
        description=(
            "Whether a customer who already had a trial is refused another one. "
            "Defaults to `false`."
        ),
    )


class ConfigSettingsCustomerPortal(Schema):
    model_config = ConfigDict(extra="forbid")

    allow_plan_changes: bool = Field(
        default=True,
        description=(
            "Whether customers can switch their subscription to another product. "
            "Defaults to `true`."
        ),
    )
    allow_unit_changes: bool = Field(
        default=False,
        description=(
            "Whether customers can change the number of units on their "
            "subscriptions. Defaults to `false`."
        ),
    )
    allow_seat_management: bool = Field(
        default=True,
        description=(
            "Whether customers can assign and manage seats on their subscriptions. "
            "Defaults to `true`."
        ),
    )
    allow_pausing: bool = Field(
        default=False,
        description=(
            "Whether customers can pause and resume their subscriptions. "
            "Defaults to `false`."
        ),
    )
    allow_email_changes: bool = Field(
        default=False,
        description=(
            "Whether customers can change their email address. Defaults to `false`."
        ),
    )
    show_metered_usage: bool = Field(
        default=True,
        description=(
            "Whether customers see their metered usage in the customer portal. "
            "Defaults to `true`."
        ),
    )


class ConfigSettingsCustomerNotifications(Schema):
    model_config = ConfigDict(extra="forbid")

    send_order_confirmation: bool = Field(
        default=True,
        description=(
            "Whether to email customers when they complete a one-time purchase. "
            "Defaults to `true`."
        ),
    )
    send_subscription_confirmation: bool = Field(
        default=True,
        description=(
            "Whether to email customers when they start a new subscription. "
            "Defaults to `true`."
        ),
    )
    send_trial_conversion_reminder: bool = Field(
        default=True,
        description=(
            "Whether to email customers when a trial is about to end and convert "
            "to a paid subscription. Defaults to `true`."
        ),
    )
    send_trial_converted: bool = Field(
        default=True,
        description=(
            "Whether to email customers when a trial ends and the subscription "
            "becomes paid. Defaults to `true`."
        ),
    )
    send_renewal_reminder: bool = Field(
        default=True,
        description=(
            "Whether to email customers when a subscription with a long billing "
            "cycle renews within 30 days. Defaults to `true`."
        ),
    )
    send_subscription_cycled: bool = Field(
        default=True,
        description=(
            "Whether to email customers when a subscription renews or is invoiced "
            "for usage. Defaults to `true`."
        ),
    )
    send_card_expiring: bool = Field(
        default=True,
        description=(
            "Whether to email customers when a card backing an active subscription "
            "is about to expire. Defaults to `true`."
        ),
    )
    send_subscription_past_due: bool = Field(
        default=True,
        description=(
            "Whether to email customers when a subscription payment fails and "
            "becomes overdue. Defaults to `true`."
        ),
    )
    send_subscription_updated: bool = Field(
        default=True,
        description=(
            "Whether to email customers when they change their subscription to "
            "another product. Defaults to `true`."
        ),
    )
    send_subscription_paused: bool = Field(
        default=True,
        description=(
            "Whether to email customers when they pause their subscription. "
            "Defaults to `true`."
        ),
    )
    send_subscription_resumed: bool = Field(
        default=True,
        description=(
            "Whether to email customers when a paused subscription resumes and "
            "billing restarts. Defaults to `true`."
        ),
    )
    send_subscription_canceled: bool = Field(
        default=True,
        description=(
            "Whether to email customers when they cancel their subscription. "
            "Defaults to `true`."
        ),
    )
    send_subscription_uncanceled: bool = Field(
        default=True,
        description=(
            "Whether to email customers when they reactivate a canceled "
            "subscription. Defaults to `true`."
        ),
    )
    send_subscription_revoked: bool = Field(
        default=True,
        description=(
            "Whether to email customers when a canceled subscription ends at the "
            "end of its billing cycle. Defaults to `true`."
        ),
    )


class ConfigSettings(Schema):
    model_config = ConfigDict(extra="forbid")

    payments: ConfigSettingsPayments = Field(
        default_factory=ConfigSettingsPayments,
        description="Payment settings.",
    )
    subscriptions: ConfigSettingsSubscriptions = Field(
        default_factory=ConfigSettingsSubscriptions,
        description="Subscription settings.",
    )
    customer_portal: ConfigSettingsCustomerPortal = Field(
        default_factory=ConfigSettingsCustomerPortal,
        description="Customer portal settings.",
    )
    customer_notifications: ConfigSettingsCustomerNotifications = Field(
        default_factory=ConfigSettingsCustomerNotifications,
        description="Which emails Polar sends customers.",
    )


class Config(Schema):
    model_config = ConfigDict(extra="forbid")

    settings: ConfigSettings | None = Field(
        default=None,
        description=(
            "Organization settings. Settings left out are set to their default. "
            "Leave out `settings` to keep the current ones."
        ),
    )
    catalog_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=256,
        description=(
            "Name of the catalog version this apply publishes, if it publishes one. "
            "Defaults to `v{n}`, n being the version's position in the "
            "organization's catalog history. Numbers never go backwards: "
            "applying an older config again publishes a new version with the "
            "next number."
        ),
    )

    meters: list[ConfigMeter] = Field(
        default_factory=list,
        max_length=MAXIMUM_METERS,
        description=(
            "Meters to create or update, matched by `external_id`. "
            "Omitted fields are set to their default, except `metadata`, "
            "which is left untouched when omitted. "
            "Existing meters that aren't listed are left untouched, "
            "and archived meters stay archived."
        ),
    )
    benefits: list[ConfigBenefit] = Field(
        default_factory=list,
        max_length=MAXIMUM_BENEFITS,
        description=(
            "Benefits to create or update, matched by `external_id`. "
            "Existing benefits that aren't listed are left untouched."
        ),
    )
    products: list[ConfigProduct] = Field(
        default_factory=list,
        max_length=MAXIMUM_PRODUCTS,
        description=(
            "Products to create or update, matched by `external_id`. "
            "Deprecated products are never created or updated. They, and live "
            "products that aren't listed, are left out of the next catalog. "
            "A product that isn't listed but still has a billable subscription, "
            "or a scheduled subscription change to it, is an error: mark it "
            "`deprecated` instead. Products that pulling the "
            "config doesn't export, and all products when `products` is "
            "omitted, are left untouched."
        ),
    )
    custom_fields: list[ConfigCustomField] = Field(
        default_factory=list,
        max_length=MAXIMUM_CUSTOM_FIELDS,
        description=(
            "Custom fields to create or update, matched by `slug`. "
            "A change creates a new version of the field, and of every product "
            "in `products` asking for it. Earlier versions keep the field as it "
            "was. "
            "Omitted `metadata` is left untouched. "
            "Changing a slug creates a new field. "
            "Existing custom fields that aren't listed leave the catalog, and "
            "their answers are kept. Custom fields that pulling the config "
            "doesn't export are left untouched. "
            "All custom fields are left untouched when `custom_fields` is omitted."
        ),
    )
    organization_id: OrganizationID | None = Field(
        default=None,
        description=(
            "The ID of the organization to apply the config to. "
            "**Required unless you use an organization token.**"
        ),
    )


class _WithoutModeOverride(GenerateJsonSchema):
    @property
    def mode(self) -> JsonSchemaMode:
        return self._mode


@cache
def config_file_json_schema(version: APIVersion) -> dict[str, Any]:
    with api_version_context(version):
        schema = Config.model_json_schema(schema_generator=_WithoutModeOverride)
    properties = {
        name: value
        for name, value in schema["properties"].items()
        if name != "organization_id"
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **schema,
        "title": "Polar billing config",
        "properties": {
            "$schema": {
                "type": "string",
                "description": (
                    "URL of this JSON Schema. Editors use it to autocomplete "
                    "and check the file. The CLI sends its `version` as the "
                    "`Polar-Version` header."
                ),
            },
            **properties,
        },
    }


class ConfigIssueSeverity(StrEnum):
    error = "error"
    warning = "warning"


class ConfigIssueType(StrEnum):
    currency_changed = "currency_changed"
    deprecated_reference = "deprecated_reference"
    duplicate_external_id = "duplicate_external_id"
    duplicate_slug = "duplicate_slug"
    interval_changed = "interval_changed"
    invalid_prices = "invalid_prices"
    limit_exceeded = "limit_exceeded"
    meter_cycle_unused = "meter_cycle_unused"
    meter_locked = "meter_locked"
    missing_currency = "missing_currency"
    not_supported = "not_supported"
    removed_in_use = "removed_in_use"
    type_changed = "type_changed"
    unknown_event = "unknown_event"
    unknown_reference = "unknown_reference"


class ConfigIssue(Schema):
    severity: ConfigIssueSeverity = Field(
        description="`error` blocks applying the config, `warning` doesn't."
    )
    type: ConfigIssueType = Field(description="Machine-readable reason.")
    loc: list[str | int] = Field(
        description="Location of the issue in the request body."
    )
    msg: str = Field(description="Human-readable description of the issue.")
    input: Any | None = Field(description="The value at `loc`, if relevant.")


class ConfigAction(StrEnum):
    created = "created"
    updated = "updated"
    unchanged = "unchanged"


class ConfigResource(StrEnum):
    custom_field = "custom_field"
    meter = "meter"
    benefit = "benefit"
    product = "product"


class ConfigResult(Schema):
    resource: ConfigResource = Field(description="The type of resource.")
    external_id: str = Field(
        description="The resource's `external_id`, or `slug` for a custom field."
    )
    action: ConfigAction = Field(description="What applying the config does.")


class ConfigSettingsResult(Schema):
    action: ConfigAction = Field(description="What applying the config does.")


class ConfigCatalog(IDSchema):
    name: str | None = Field(description="Name of the catalog.")


class ConfigCatalogChange(Schema):
    before: ConfigCatalog | None = Field(
        description="The live catalog before applying. `None` if no catalog exists to replace."
    )
    after: ConfigCatalog = Field(
        description="The catalog applying published, or the draft it saved."
    )


class ConfigCatalogPlan(Schema):
    before: ConfigCatalog | None = Field(
        description=(
            "The live catalog that applying replaces. "
            "`None` if the organization has no catalog yet."
        )
    )
    name: str = Field(
        description=(
            "Name of the catalog applying publishes. A default `v{n}` name moves "
            "to the next number if another apply publishes first."
        )
    )


class ConfigRemovalReason(StrEnum):
    missing = "missing"
    deprecated = "deprecated"


class ConfigRemoval(Schema):
    resource: ConfigResource = Field(description="The type of resource.")
    external_id: str = Field(
        description="The resource's `external_id`, or `slug` for a custom field."
    )
    reason: ConfigRemovalReason = Field(
        description=(
            "`missing` when the config doesn't list the resource, "
            "`deprecated` when it's marked deprecated."
        )
    )


class ConfigApplyResult(Schema):
    changes: list[ConfigResult]
    removed: list[ConfigRemoval] = Field(
        description="Resources left out of the published catalog."
    )
    catalog: ConfigCatalogChange | None = Field(
        description="The published catalog, if applying published a new one."
    )
    settings: ConfigSettingsResult | None = Field(
        description="Result for `settings`, if in the config."
    )


class ConfigFieldChange(Schema):
    field: str = Field(description="Name of the changed field.")
    before: Any | None = Field(description="Current value, `None` on create.")
    after: Any | None = Field(description="Value after applying the config.")


class ConfigChange(ConfigResult):
    diff: list[ConfigFieldChange] = Field(
        description=(
            "Fields that applying the config changes. "
            "On create, fields left empty are omitted."
        )
    )


class ConfigSettingsChange(ConfigSettingsResult):
    diff: list[ConfigFieldChange] = Field(
        description="Settings that applying the config changes."
    )


class ConfigPlan(Schema):
    changes: list[ConfigChange]
    removed: list[ConfigRemoval] = Field(
        description="Resources that applying leaves out of the next catalog."
    )
    catalog: ConfigCatalogPlan | None = Field(
        description="The catalog that applying publishes, if any."
    )
    settings: ConfigSettingsChange | None = Field(
        description="Change for `settings`, if in the config."
    )
    issues: list[ConfigIssue]


class ConfigPruneReference(Schema):
    resource: ConfigResource = Field(
        description="The type of the referencing resource."
    )
    external_id: str = Field(description="The referencing resource's `external_id`.")


class ConfigPruneEntry(Schema):
    resource: ConfigResource = Field(description="The type of resource.")
    external_id: str = Field(description="The resource's `external_id`.")
    customers_count: int = Field(
        description=(
            "Number of customers still using the resource: subscribers for a product, "
            "customers granted a benefit, from a subscription or an order, and "
            "subscribers or credit holders for a meter."
        )
    )
    referenced_by: list[ConfigPruneReference] = Field(
        description=(
            "The products and benefits staying in the config "
            "that reference the resource."
        )
    )


class ConfigPrune(Schema):
    entries: list[ConfigPruneEntry] = Field(
        description=(
            "Every deprecated resource in the config. Ones not in use "
            "and not referenced can be removed from the config."
        )
    )


# Same schema in both modes, or `Decimal` fields split into `-Input`/`-Output`.
class _ConfigRead(Schema):
    model_config = ConfigDict(extra="forbid", json_schema_mode_override="serialization")


class ConfigMeterRead(_ConfigRead):
    external_id: str
    name: str
    unit: MeterUnit
    custom_label: str | None
    custom_multiplier: int | None
    filter: Filter
    aggregation: Aggregation
    metadata: MetadataOutputType


class ConfigBenefitFeatureFlagRead(_ConfigRead):
    type: Literal[BenefitType.feature_flag]
    external_id: str
    description: str
    visibility: BenefitVisibility
    metadata: MetadataOutputType


class ConfigBenefitMeterCreditPropertiesRead(_ConfigRead):
    meter: str
    units: Int32
    rollover: bool
    prorate: bool


class ConfigBenefitMeterCreditRead(_ConfigRead):
    type: Literal[BenefitType.meter_credit]
    external_id: str
    description: str
    visibility: BenefitVisibility
    metadata: MetadataOutputType
    properties: ConfigBenefitMeterCreditPropertiesRead


class ConfigBenefitSlackSharedChannelPropertiesRead(_ConfigRead):
    slack_integration_id: UUID4
    channel_name_template: str
    private: bool
    welcome_message: str | None
    archive_on_revoke: bool
    team_invitees: list[str]


class ConfigBenefitSlackSharedChannelRead(_ConfigRead):
    type: Literal[BenefitType.slack_shared_channel]
    external_id: str
    description: str
    visibility: BenefitVisibility
    metadata: MetadataOutputType
    properties: ConfigBenefitSlackSharedChannelPropertiesRead


class ConfigBenefitCustomPropertiesRead(_ConfigRead):
    note: str | None


class ConfigBenefitCustomRead(_ConfigRead):
    type: Literal[BenefitType.custom]
    external_id: str
    description: str
    visibility: BenefitVisibility
    metadata: MetadataOutputType
    properties: ConfigBenefitCustomPropertiesRead


class ConfigBenefitLicenseKeysRead(_ConfigRead):
    type: Literal[BenefitType.license_keys]
    external_id: str
    description: str
    visibility: BenefitVisibility
    metadata: MetadataOutputType
    properties: BenefitLicenseKeysProperties


ConfigBenefitRead = Annotated[
    ConfigBenefitFeatureFlagRead
    | ConfigBenefitMeterCreditRead
    | ConfigBenefitSlackSharedChannelRead
    | ConfigBenefitCustomRead
    | ConfigBenefitLicenseKeysRead,
    Discriminator("type"),
    SetSchemaReference("ConfigBenefitRead"),
]


class ConfigTierRead(_ConfigRead):
    bound: int | None
    unit_amount: Decimal


class ConfigTiersRead(_ConfigRead):
    type: TierType
    tiers: list[ConfigTierRead]


class ConfigProductPriceFixedRead(_ConfigRead):
    amount_type: Literal[ProductPriceAmountType.fixed]
    price_currency: PresentmentCurrency
    tax_behavior: TaxBehaviorOption | None
    price_amount: Int32


class ConfigProductPriceMeteredUnitRead(_ConfigRead):
    amount_type: Literal[ProductPriceAmountType.metered_unit]
    price_currency: PresentmentCurrency
    tax_behavior: TaxBehaviorOption | None
    meter: str
    unit_amount: Decimal
    cap_amount: Int32 | None


class ConfigProductPriceSeatBasedRead(_ConfigRead):
    amount_type: Literal[ProductPriceAmountType.seat_based]
    price_currency: PresentmentCurrency
    tax_behavior: TaxBehaviorOption | None
    tiers: ConfigTiersRead
    minimum_units: int


class ConfigProductPriceMeteredTiersRead(_ConfigRead):
    amount_type: Literal[ProductPriceAmountType.metered_tiers]
    price_currency: PresentmentCurrency
    tax_behavior: TaxBehaviorOption | None
    meter: str
    tiers: ConfigTiersRead
    cap_amount: Int32 | None


class ConfigProductPriceUnitBasedRead(_ConfigRead):
    amount_type: Literal[ProductPriceAmountType.unit_based]
    price_currency: PresentmentCurrency
    tax_behavior: TaxBehaviorOption | None
    tiers: ConfigTiersRead
    minimum_units: int
    unit_label: UnitLabel | None


ConfigProductPriceRead = Annotated[
    ConfigProductPriceFixedRead
    | ConfigProductPriceMeteredUnitRead
    | ConfigProductPriceSeatBasedRead
    | ConfigProductPriceMeteredTiersRead
    | ConfigProductPriceUnitBasedRead,
    Discriminator("amount_type"),
    SetSchemaReference("ConfigProductPriceRead"),
]


class _ConfigCustomFieldReadBase(_ConfigRead):
    slug: str
    name: str
    metadata: MetadataOutputType


class ConfigCustomFieldTextRead(_ConfigCustomFieldReadBase):
    type: Literal[CustomFieldType.text]
    properties: CustomFieldTextProperties


class ConfigCustomFieldNumberRead(_ConfigCustomFieldReadBase):
    type: Literal[CustomFieldType.number]
    properties: CustomFieldNumberProperties


class ConfigCustomFieldDateRead(_ConfigCustomFieldReadBase):
    type: Literal[CustomFieldType.date]
    properties: CustomFieldDateProperties


class ConfigCustomFieldCheckboxRead(_ConfigCustomFieldReadBase):
    type: Literal[CustomFieldType.checkbox]
    properties: CustomFieldCheckboxProperties


class ConfigCustomFieldSelectRead(_ConfigCustomFieldReadBase):
    type: Literal[CustomFieldType.select]
    properties: CustomFieldSelectProperties


ConfigCustomFieldRead = Annotated[
    ConfigCustomFieldTextRead
    | ConfigCustomFieldNumberRead
    | ConfigCustomFieldDateRead
    | ConfigCustomFieldCheckboxRead
    | ConfigCustomFieldSelectRead,
    Discriminator("type"),
    SetSchemaReference("ConfigCustomFieldRead"),
]


class ConfigProductCustomFieldRead(_ConfigRead):
    field: str
    required: bool


class ConfigProductRead(_ConfigRead):
    external_id: str
    name: str
    description: str | None
    visibility: ProductVisibility
    recurring_interval: SubscriptionRecurringInterval | None
    recurring_interval_count: int | None
    trial_interval: TrialInterval | None
    trial_interval_count: int | None
    trial_payment_setup_required: Literal[False] | None = Field(
        description=(
            "`false` when customers can start the trial without a payment method."
        ),
    )
    meter_interval: MeterInterval | None
    meter_interval_count: int | None
    prices: list[ConfigProductPriceRead]
    benefits: list[str]
    custom_fields: list[ConfigProductCustomFieldRead] | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Omitted when the token can't read custom fields.",
    )
    metadata: MetadataOutputType
    deprecated: Literal[True] | None = Field(
        description=(
            "`true` for products that are no longer in the catalog but still "
            "have customers."
        ),
    )


class ConfigSettingsPaymentsRead(_ConfigRead):
    currency: PresentmentCurrency
    tax: TaxBehaviorOption


class ConfigSettingsSubscriptionsRead(_ConfigRead):
    allow_multiple_subscriptions: bool
    proration_behavior: ProrationBehaviorSetting
    benefit_revocation_grace_period: int
    trial_ended_reactivation_period: int
    prevent_trial_abuse: bool


class ConfigSettingsCustomerPortalRead(_ConfigRead):
    allow_plan_changes: bool
    allow_unit_changes: bool
    allow_seat_management: bool
    allow_pausing: bool
    allow_email_changes: bool
    show_metered_usage: bool


class ConfigSettingsCustomerNotificationsRead(_ConfigRead):
    send_order_confirmation: bool
    send_subscription_confirmation: bool
    send_trial_conversion_reminder: bool
    send_trial_converted: bool
    send_renewal_reminder: bool
    send_subscription_cycled: bool
    send_card_expiring: bool
    send_subscription_past_due: bool
    send_subscription_updated: bool
    send_subscription_paused: bool
    send_subscription_resumed: bool
    send_subscription_canceled: bool
    send_subscription_uncanceled: bool
    send_subscription_revoked: bool


class ConfigSettingsRead(_ConfigRead):
    payments: ConfigSettingsPaymentsRead
    subscriptions: ConfigSettingsSubscriptionsRead
    customer_portal: ConfigSettingsCustomerPortalRead
    customer_notifications: ConfigSettingsCustomerNotificationsRead


class ConfigExportDocument(_ConfigRead):
    settings: ConfigSettingsRead
    meters: list[ConfigMeterRead]
    custom_fields: list[ConfigCustomFieldRead] | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Omitted when the token can't read custom fields.",
    )
    benefits: list[ConfigBenefitRead]
    products: list[ConfigProductRead]


class ConfigSkippedReason(StrEnum):
    missing_external_id = "missing_external_id"
    archived = "archived"
    invalid = "invalid"
    over_limit = "over_limit"


class ConfigSkippedResource(Schema):
    resource: ConfigResource = Field(description="The type of resource.")
    id: UUID4 = Field(description="The resource ID.")
    name: str = Field(description="The resource name.")
    reason: ConfigSkippedReason = Field(
        description="Why the resource isn't in the exported config."
    )
    recurring_interval: SubscriptionRecurringInterval | None = Field(
        description="The billing interval of a skipped product. None for one-time products and other resources.",
    )
    recurring_interval_count: int | None = Field(
        description="The number of intervals between charges of a skipped product.",
    )


class ConfigExportCatalog(ConfigCatalog):
    status: CatalogStatus = Field(
        description=(
            "`live` for the catalog new checkouts use, `draft` for unpublished "
            "changes, `archived` otherwise."
        )
    )


class ConfigExport(Schema):
    enabled: bool = Field(
        description=(
            "Whether config as code is enabled for the organization. "
            "Until it is, plan and apply are refused."
        )
    )
    config: ConfigExportDocument = Field(
        description=(
            "The current config, in the shape plan and apply accept, "
            "without `organization_id`."
        )
    )
    default_settings: ConfigSettingsRead = Field(
        description=(
            "Every setting at its default. Settings left out of a config are "
            "set to these, so a written config can leave them out."
        )
    )
    skipped: list[ConfigSkippedResource] = Field(
        description=(
            "Resources left out of the exported config. "
            "At most the section's config limit is listed."
        )
    )
    catalog: ConfigExportCatalog | None = Field(
        description=(
            "The catalog version the products come from. None before the first publish."
        )
    )


class DeclarativeConfigExportParams(QuerySchema):
    organization_id: OrganizationID | None = Field(
        None,
        description=(
            "The ID of the organization to export. "
            "**Required unless you use an organization token.**"
        ),
    )


class ConfigExternalIDAssignment(Schema):
    resource: Literal[
        ConfigResource.meter, ConfigResource.benefit, ConfigResource.product
    ] = Field(description="The type of resource.")
    id: UUID4 = Field(description="The ID of a resource without an `external_id`.")
    external_id: ExternalID = Field(
        description="The `external_id` to give the resource."
    )


class ConfigDisable(Schema):
    organization_id: OrganizationID | None = Field(
        default=None,
        description=(
            "The ID of the organization to opt out. "
            "**Required unless you use an organization token.**"
        ),
    )


class ConfigInit(Schema):
    organization_id: OrganizationID | None = Field(
        default=None,
        description=(
            "The ID of the organization to opt in. "
            "**Required unless you use an organization token.**"
        ),
    )
    external_ids: list[ConfigExternalIDAssignment] = Field(
        default_factory=list,
        max_length=MAXIMUM_METERS + MAXIMUM_BENEFITS + MAXIMUM_PRODUCTS,
        description=(
            "External IDs to give existing resources that don't have one yet, "
            "so the config can manage them."
        ),
    )
