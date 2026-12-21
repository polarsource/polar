from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal, Self

from pydantic import MISSING, UUID4, ConfigDict, Discriminator, Field, model_validator

from polar.enums import TaxBehavior
from polar.kit.address import Address, AddressInput
from polar.kit.schemas import IDSchema, Schema, SetSchemaReference, TimestampedSchema
from polar.kit.versioning import Omissible, QuerySchema
from polar.models.merchant_migration import (
    MerchantMigrationImportScope,
    MerchantMigrationSourcePlatform,
    MerchantMigrationStep,
)
from polar.models.merchant_migration_operation import (
    MerchantMigrationOperationKind,
    MerchantMigrationOperationStatus,
)
from polar.models.merchant_migration_record import (
    MerchantMigrationCutoverStatus,
    MerchantMigrationRecordStatus,
)
from polar.organization.schemas import OrganizationID

from .canonical import (
    CanonicalBenefitType,
    CanonicalDiscountDuration,
    CanonicalPaymentMethodType,
    PaymentMethodAssessment,
)
from .card_status import MerchantMigrationCardStatus
from .pan_transfer import PanTransferMethod, PanTransferStep


class MerchantMigrationCreateBase(Schema):
    organization_id: UUID4 = Field(
        description="The organization the migration belongs to."
    )


class MerchantMigrationStripeCreate(MerchantMigrationCreateBase):
    source_platform: Literal[MerchantMigrationSourcePlatform.stripe] = Field(
        description="The provider to migrate the billing from.",
    )
    api_key: str = Field(
        min_length=1,
        pattern=r"^(rk|sk)_[A-Za-z0-9_]+$",
        description=(
            "A Stripe API key for the source account (a restricted `rk_...` key is "
            "recommended). It is validated for all required permissions before the "
            "migration is saved."
        ),
    )


class MerchantMigrationLemonSqueezyCreate(MerchantMigrationCreateBase):
    source_platform: Literal[MerchantMigrationSourcePlatform.lemon_squeezy] = Field(
        description="The provider to migrate the billing from.",
    )
    api_key: str = Field(
        min_length=1,
        pattern=r"^[A-Za-z0-9._-]+$",
        description=(
            "A Lemon Squeezy API key. It is validated against the store before the "
            "migration is saved."
        ),
    )
    store_id: str | None = Field(
        None,
        min_length=1,
        description=(
            "The Lemon Squeezy store to migrate. Required when the API key can "
            "read more than one store."
        ),
    )


MerchantMigrationCreate = Annotated[
    MerchantMigrationStripeCreate | MerchantMigrationLemonSqueezyCreate,
    Discriminator("source_platform"),
    SetSchemaReference("MerchantMigrationCreate"),
]


class PrecheckIssueLevel(StrEnum):
    blocker = "blocker"
    warning = "warning"


class PrecheckIssue(Schema):
    level: PrecheckIssueLevel
    code: str
    message: str
    source_id: str | None


class PrecheckEntity(StrEnum):
    products = "products"
    prices = "prices"
    customers = "customers"
    discounts = "discounts"
    subscriptions = "subscriptions"


class PrecheckRecordStatus(StrEnum):
    importable = "importable"
    skipped = "skipped"


class PrecheckReasonLevel(StrEnum):
    action_required = "action_required"
    info = "info"


class PrecheckEntitySummary(Schema):
    entity: PrecheckEntity = Field(description="The source entity type.")
    total: int = Field(description="How many were read from the source.")
    importable: int = Field(description="How many will be imported into Polar.")
    skipped: int = Field(
        description="How many won't be imported and stay on the source."
    )


class PrecheckReport(Schema):
    can_start: bool
    issues: list[PrecheckIssue]
    entities: list[PrecheckEntitySummary] = Field(
        description="Per-entity counts of what will be imported vs stay on the source."
    )


class MerchantMigrationRecordItem(Schema):
    record_id: UUID4 | None = Field(
        description=(
            "The ledger record id. For subscriptions this is what the merchant "
            "selects for import. Null for price rows, which import with their product."
        ),
    )
    entity: PrecheckEntity = Field(description="The source entity type.")
    source_id: str = Field(description="The source identifier (e.g. Stripe `sub_…`).")
    title: str = Field(description="Primary label (name, email or product).")
    subtitle: str | None = Field(
        description="Secondary detail (lifecycle status, country)."
    )
    product_name: str | None = Field(
        description=(
            "The source product name. None for customer rows, and for a "
            "subscription whose product wasn't in the staged catalog."
        ),
    )
    product_source_id: str | None = Field(
        description=(
            "The source product identifier (e.g. Stripe `prod_…`). None for "
            "customer rows, and for a subscription whose product wasn't staged."
        ),
    )
    customer_email: str | None = Field(
        description=(
            "The customer email. None for product and price rows, or when the "
            "source customer has none."
        ),
    )
    customer_name: str | None = Field(
        description=(
            "The customer name on the source. None for product and price rows, or "
            "when the source customer has none."
        ),
    )
    customer_source_id: str | None = Field(
        description=(
            "The source customer identifier (e.g. Stripe `cus_…`). None for "
            "product and price rows."
        ),
    )
    customer_country: str | None = Field(
        description=(
            "The billing country Polar will import. This is the source customer "
            "country, or a payment-method fallback. None for product and price "
            "rows, or when neither is available."
        ),
    )
    customer_country_hint: str | None = Field(
        description=(
            "The payment-method country used as the billing-country fallback. "
            "Present only to disclose fallback provenance; Polar tax still uses "
            "the imported customer billing address."
        ),
    )
    customer_billing_address: Address | None = Field(
        description=(
            "The billing address Polar will import for the customer. None when "
            "only a payment-method country fallback or no address is available."
        ),
    )
    amount: int | None = Field(
        description=(
            "Recurring price in the currency's smallest unit (cents for USD), for "
            "priced rows."
        ),
    )
    currency: str | None = Field(description="ISO currency for `amount`.")
    recurring_interval: str | None = Field(
        description="Billing interval for `amount` (e.g. `month`, `year`).",
    )
    recurring_interval_count: int | None = Field(
        description=(
            "How many `recurring_interval` units each billing period spans, so a "
            "quarterly price reads as 3 months. None for rows without an interval."
        ),
    )
    automatic_tax: bool | None = Field(
        description=(
            "Whether the source computed tax on this subscription. None for "
            "non-subscription rows, or when the source doesn't say."
        ),
    )
    tax_behavior: TaxBehavior | None = Field(
        description=(
            "Polar tax after the switch. Defaults from the source when Stripe "
            "was collecting tax on an inclusive or exclusive price; otherwise "
            "inclusive. None for non-subscription rows."
        ),
    )
    discount_name: str | None = Field(
        description=(
            "The coupon Polar will keep on this subscription. None for "
            "non-subscription rows, or when the subscription has no importable coupon."
        ),
    )
    discount_code: str | None = Field(
        description=(
            "The checkout code of the coupon Polar will keep on this subscription. "
            "None when there is no coupon, or the coupon has no Polar-valid code."
        ),
    )
    discount_duration: CanonicalDiscountDuration | None = Field(
        description=(
            "How long the kept coupon discounts: `once`, `forever` or `repeating`. "
            "None when there is no coupon."
        ),
    )
    discount_duration_in_months: int | None = Field(
        description=(
            "For a `repeating` coupon, how many months it discounts from when it "
            "was applied. None otherwise."
        ),
    )
    discounted_amount: int | None = Field(
        description=(
            "What the next renewal costs once Polar applies the kept coupon, in "
            "the smallest unit of `currency`, before tax. None when there is no "
            "coupon, it won't discount that renewal, or the discounted amount "
            "can't be worked out from the price alone."
        ),
    )
    status: PrecheckRecordStatus = Field(
        description="Whether this record will be imported or stays on the source."
    )
    import_status: MerchantMigrationRecordStatus | None = Field(
        description=(
            "The ledger status of this record: `pending` (not imported yet), "
            "`imported`, `skipped` or `failed`. Null for price rows, which import "
            "with their product."
        ),
    )
    reason: str | None = Field(
        description="Why the record is skipped, or what to know about it if it isn't."
    )
    reason_code: str | None = Field(description="Stable code for `reason`, if any.")
    reason_level: PrecheckReasonLevel | None = Field(
        description=(
            "How urgent `reason` is: `action_required` when the merchant has to "
            "fix something, `info` when there is nothing to fix. Null without a "
            "reason."
        )
    )
    conflicting_customer_id: UUID4 | None = Field(
        description=(
            "The Polar customer that already exists for this email, when the skip "
            "reason is a Stripe id conflict. None otherwise."
        ),
    )
    cutover_status: MerchantMigrationCutoverStatus | None = Field(
        description=(
            "What the switch did with this subscription: `moved` (Polar bills it "
            "now), `skipped` (left on the source, see `cutover_error`) or `failed` "
            "(retryable). Null when the switch hasn't reached it, and for every "
            "entity other than subscriptions."
        ),
    )
    cutover_error: str | None = Field(
        description="Why the switch skipped or failed this subscription.",
    )
    renews_at: datetime | None = Field(
        description=(
            "When the subscription is expected to next renew on the source, "
            "estimated from the import. None for non-subscription rows or when the "
            "source reported none."
        ),
    )
    card_status: MerchantMigrationCardStatus | None = Field(
        description=(
            "Whether the card Polar would charge for this subscription can take a "
            "renewal, read from the copied card as it is now. None for "
            "non-subscription rows."
        ),
    )
    has_payment_method: bool | None = Field(
        description=(
            "Whether Polar already has a card to charge for this subscription's "
            "customer. Null for non-subscription rows."
        ),
    )
    payment_method_type: CanonicalPaymentMethodType | None = Field(
        description=(
            "The type of payment method the subscription renews with on the "
            "source. Null for non-subscription rows, or when the source has none."
        ),
    )
    payment_method_assessment: PaymentMethodAssessment | None = Field(
        description=(
            "Whether the source's payment method can be charged on Polar once "
            "copied, as far as the source can tell before the copy. None for "
            "non-subscription rows."
        ),
    )
    dependencies_imported: bool | None = Field(
        description=(
            "Whether this subscription's customer and product are already in Polar, "
            "so it can be created at cutover. Null for non-subscription rows."
        ),
    )
    cancels_at_period_end: bool | None = Field(
        description=(
            "Whether the source subscription is set to cancel at period end. "
            "None for non-subscription rows."
        ),
    )


class MerchantMigrationRecordTaxUpdate(Schema):
    model_config = ConfigDict(extra="forbid")

    tax_behavior: TaxBehavior = Field(
        description="Polar tax after the switch: `inclusive` or `exclusive`.",
    )


class MerchantMigrationTaxBehaviorUpdateResult(Schema):
    updated: int = Field(description="How many subscriptions were updated.")


class MerchantMigrationRecordBillingAddressUpdate(Schema):
    model_config = ConfigDict(extra="forbid")

    billing_address: AddressInput = Field(
        description="Billing address Polar will store on the imported customer.",
    )

    @model_validator(mode="after")
    def validate_billing_address(self) -> Self:
        address = self.billing_address
        if address.country == "US" and not all(
            (address.line1, address.city, address.postal_code, address.state)
        ):
            raise ValueError(
                "United States billing addresses require line 1, city, "
                "postal code, and state."
            )
        if address.country == "CA" and not address.state:
            raise ValueError("Canadian billing addresses require a province.")
        return self


type MerchantMigrationRecordUpdate = (
    MerchantMigrationRecordTaxUpdate | MerchantMigrationRecordBillingAddressUpdate
)


class MerchantMigrationRecordSummaryEntity(PrecheckEntitySummary):
    """The pre-check's per-entity counts, plus where the ledger has got to."""

    imported: int = Field(description="How many are already in Polar.")
    ready: int = Field(
        description="How many subscriptions are prepared and ready to switch."
    )
    action_required: int = Field(
        description="How many require merchant action before they can be prepared."
    )
    selectable: int = Field(
        description="How many subscriptions an import would still prepare: "
        "importable by the pre-check, pending in the ledger, and not already backed "
        "by an imported customer and product. Zero for other entities."
    )


class MerchantMigrationPaymentMethodCount(Schema):
    assessment: PaymentMethodAssessment = Field(
        description="What the source says about charging the method on Polar."
    )
    count: int = Field(description="How many moving subscriptions it applies to.")


class MerchantMigrationImportScopeCount(Schema):
    entity: Literal[
        PrecheckEntity.products, PrecheckEntity.customers, PrecheckEntity.discounts
    ] = Field(description="The source entity type.")
    subscriptions: int = Field(
        description="How many import when only what subscriptions need comes over."
    )
    everything: int = Field(description="How many import with the whole catalog.")


class MerchantMigrationRecordSummary(Schema):
    """Every count the review UI needs, from one classification pass."""

    entities: list[MerchantMigrationRecordSummaryEntity] = Field(
        description="Per-entity counts, for the listable entities only."
    )
    action_required: int = Field(
        description=(
            "How many records the pre-check flagged for the merchant to fix, "
            "across entities. Classification only, so a flagged record that has "
            "since been imported still counts."
        )
    )
    payment_methods: list[MerchantMigrationPaymentMethodCount] = Field(
        description=(
            "How the subscriptions that will move split by payment method "
            "assessment. Assessments with no subscriptions are left out."
        )
    )
    import_scopes: list[MerchantMigrationImportScopeCount] = Field(
        description=(
            "Per catalog entity (products, customers, discounts), how many import "
            "under each import scope, so the merchant can compare before choosing."
        )
    )


class MerchantMigrationImportRequest(Schema):
    record_ids: list[UUID4] | None = Field(
        default=None,
        description=(
            "Subscription ledger record ids to prepare (from the records listing). "
            "Their customers and products are imported automatically. When omitted, "
            "every importable subscription is prepared (subject to "
            "`exclude_record_ids`). Polar subscriptions are created at cutover."
        ),
    )
    exclude_record_ids: list[UUID4] | None = Field(
        default=None,
        description=(
            "Prepare every importable subscription except these — the opt-out "
            "selection for large catalogs. Ignored when `record_ids` is set."
        ),
    )


class MerchantMigrationImportResult(Schema):
    entity: PrecheckEntity = Field(description="The source entity type.")
    imported: int = Field(description="How many were created or reused in Polar.")
    skipped: int = Field(
        description="How many were left on the source (not importable)."
    )


class MerchantMigrationImportReport(Schema):
    step: MerchantMigrationStep = Field(
        description="The migration step after the import."
    )
    results: list[MerchantMigrationImportResult] = Field(
        description="Per-entity counts of what was imported vs skipped."
    )


class MerchantMigrationCutoverRequest(Schema):
    record_ids: list[UUID4] | None = Field(
        default=None,
        description=(
            "Subscription ledger record ids to switch (from the records listing). "
            "When omitted, every subscription whose customer and product are in "
            "Polar is switched (subject to `exclude_record_ids`)."
        ),
    )
    exclude_record_ids: list[UUID4] | None = Field(
        default=None,
        description=(
            "Switch every subscription whose customer and product are in Polar "
            "except these — the opt-out selection for large catalogs. Ignored when "
            "`record_ids` is set."
        ),
    )


class MerchantMigrationCardStatusCount(Schema):
    status: MerchantMigrationCardStatus = Field(
        description="Whether the card Polar would charge can take a renewal."
    )
    count: int = Field(description="How many subscriptions it applies to.")


class MerchantMigrationCutoverReport(Schema):
    """Where the switch has got to, for the imported subscriptions."""

    started: bool = Field(description="Whether the merchant has confirmed the switch.")
    running: bool = Field(description="Whether a switch run is in progress.")
    completed: bool = Field(description="Whether the last switch run has finished.")
    total: int = Field(
        description="Subscriptions whose customer and product are in Polar."
    )
    pending: int = Field(description="Not switched yet.")
    moved: int = Field(description="Now billed by Polar.")
    skipped: int = Field(description="Left on the source.")
    failed: int = Field(description="Hit an unexpected error.")
    card_statuses: list[MerchantMigrationCardStatusCount] = Field(
        description=(
            "How the subscriptions not switched yet split by whether their card "
            "can take a renewal. Statuses with no subscriptions are left out."
        )
    )


class PanTransferStepComplete(Schema):
    inputs: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Values the step collects. Which keys it accepts depends on the step; "
            "unknown keys are rejected."
        ),
    )


class PanTransferChecklist(Schema):
    method: PanTransferMethod = Field(
        description=(
            "How the cards move: `pan_copy` for a Stripe source (account to "
            "account), `pan_import` for any other vault."
        )
    )
    started: bool = Field(
        description="Whether the card transfer has been started. Steps are empty until it is."
    )
    current_step_key: str | None = Field(
        description="The one step that can be acted on now. Null once every step is done."
    )
    destination_account_id: str | None = Field(
        description=(
            "The Stripe account the cards move into. The merchant needs it to "
            "address the copy or import to Polar."
        )
    )
    steps: Sequence[PanTransferStep] = Field(
        description="The ordered checklist. Titles and guidance live in the client, keyed by `key`."
    )


class MerchantMigrationBenefitFile(Schema):
    name: str = Field(description="The file name.")
    size: int = Field(description="Size in bytes.")


class MerchantMigrationBenefitProduct(Schema):
    id: UUID4 = Field(description="The imported Polar product.")
    name: str = Field(description="The product name.")


class MerchantMigrationBenefit(Schema):
    id: str = Field(
        description="Stable key for this source benefit. Send it back to create it."
    )
    type: CanonicalBenefitType = Field(description="The Polar benefit type it becomes.")
    description: str = Field(description="The name the benefit gets on Polar.")
    activation_limit: int | None = Field(
        description="License keys only: how many devices a key activates. None is no limit."
    )
    expires_ttl: int | None = Field(
        description="License keys only: how long a key lasts. None when it never expires."
    )
    expires_timeframe: Literal["day", "month", "year"] | None = Field(
        description="License keys only: the unit of `expires_ttl`."
    )
    files: Sequence[MerchantMigrationBenefitFile] = Field(
        description="File downloads only: the files Polar copies."
    )
    link_titles: Sequence[str] = Field(
        description="Custom only: the titles of the links buyers get in a note."
    )
    products: Sequence[MerchantMigrationBenefitProduct] = Field(
        description="Imported products that get this benefit."
    )
    benefit_id: UUID4 | None = Field(description="The Polar benefit, once created.")
    missing_files: Sequence[str] = Field(
        description=(
            "File downloads only: the files the source refused to serve and the "
            "Polar benefit still lacks, for the merchant to upload by hand. All "
            "of them when the benefit couldn't be created."
        )
    )
    for_one_time: bool = Field(
        description="Buyers of one-time products have it on the source."
    )


class MerchantMigrationBenefits(Schema):
    items: Sequence[MerchantMigrationBenefit] = Field(
        description="What the source gives buyers, as Polar benefits."
    )
    past_buyers_granted: int | None = Field(
        description=(
            "How many past one-time buyers hold these benefits, once the latest "
            "set-up run gave them out. None before that, and again once a later "
            "step runs."
        )
    )


class MerchantMigrationBenefitsCreate(Schema):
    ids: list[str] = Field(
        description="`id`s of the benefits to create, from the list. Empty skips this step."
    )
    grant_past_purchases: bool = Field(
        default=False,
        description=(
            "Also give one-time buyers the benefits of what they bought, "
            "keeping their license keys."
        ),
    )


class MerchantMigrationMissingFileAdd(Schema):
    benefit_id: str = Field(description="`id` of the benefit in the list.")
    file_id: UUID4 = Field(
        description=(
            "An uploaded downloadable file named like one of the benefit's "
            "`missing_files`."
        )
    )


class MerchantMigrationOperation(Schema):
    """Background work for the current migration step."""

    status: MerchantMigrationOperationStatus = Field(
        description="pending or running while Polar works; done or failed when it finishes."
    )
    kind: MerchantMigrationOperationKind | None = Field(
        description=(
            "Which job this is: pre-check, catalog import, or cutover. "
            "None when the run has no recorded job type."
        ),
    )
    stalled: bool = Field(
        description="Whether an active operation has stopped making progress."
    )
    error: str | None = Field(
        description="Why the run failed. None while it is pending, running, or done."
    )


class MerchantMigration(IDSchema, TimestampedSchema):
    organization_id: UUID4
    source_platform: MerchantMigrationSourcePlatform = Field(
        description="The provider the billing is being migrated from."
    )
    step: MerchantMigrationStep = Field(
        description="The current step of the migration."
    )
    source_connected: bool = Field(
        description="Whether the source provider has been connected."
    )
    source: dict[str, Any] | None = Field(
        description=(
            "Non-secret metadata about the connected source. The shape varies by "
            "provider: Stripe exposes `stripe_user_id`, `livemode` and "
            "`has_connected_accounts`; Lemon Squeezy exposes `store_id` and "
            "`store_name`."
        ),
    )
    operation: MerchantMigrationOperation | None = Field(
        description=(
            "Background work for the current step, if any. None until a run starts."
        ),
    )
    import_scope: MerchantMigrationImportScope = Field(
        description=(
            "What the import brings over: `subscriptions` (the products, customers "
            "and discounts the moving subscriptions need) or `everything` (also "
            "one-time products, customers who never subscribed and every discount)."
        ),
    )


class MerchantMigrationUpdate(Schema):
    model_config = ConfigDict(extra="forbid")

    import_scope: Omissible[MerchantMigrationImportScope] = Field(
        MISSING,
        description=(
            "What the import brings over. It can change until the catalog import "
            "is done."
        ),
    )


class MerchantMigrationListParams(QuerySchema):
    organization_id: OrganizationID = Field()
