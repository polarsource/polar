import random
import secrets
import string
import typing
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal, TypeIs, Unpack

import pytest
from authlib.oauth2.rfc7523.jwt_bearer import JWT_BEARER_GRANT_TYPE

from polar.auth.scope import CLAIMED_AGENT_SCOPES, UNCLAIMED_AGENT_SCOPES
from polar.enums import (
    EmailSender,
    PaymentProcessor,
    PayoutAccountType,
    SubscriptionRecurringInterval,
    TaxBehavior,
    TaxProcessor,
)
from polar.kit.address import Address
from polar.kit.crypto import get_token_hash
from polar.kit.trial import TrialInterval
from polar.kit.utils import utc_now
from polar.kit.visibility import Visibility
from polar.meter.aggregation import Aggregation, CountAggregation
from polar.meter.filter import Filter, FilterClause, FilterConjunction, FilterOperator
from polar.models import (
    Account,
    Agent,
    Benefit,
    BillingEntry,
    Catalog,
    Checkout,
    CheckoutLink,
    CheckoutLinkProduct,
    CheckoutProduct,
    Customer,
    CustomerSeat,
    CustomField,
    Discount,
    DiscountProduct,
    DiscountRedemption,
    Dispute,
    EmailLog,
    Event,
    EventType,
    FederationPolicy,
    File,
    IssueReward,
    Member,
    Meter,
    MeterReducer,
    OAuth2Client,
    Order,
    OrderItem,
    Organization,
    OrganizationEmail,
    OrganizationReview,
    Payment,
    PaymentMethod,
    Payout,
    PayoutAccount,
    PayoutAttempt,
    Product,
    ProductBenefit,
    ProductCustomField,
    ProductPrice,
    ProductPriceCustom,
    ProductPriceFixed,
    ProductPriceMeteredTiers,
    ProductPriceMeteredUnit,
    ProductPriceSeatUnit,
    ProductPriceUnit,
    Reducer,
    ReducerBucket,
    Refund,
    Subscription,
    SubscriptionProductPrice,
    Transaction,
    TrialRedemption,
    User,
    UserOrganization,
    Wallet,
    WalletTransaction,
    WebhookEndpoint,
)
from polar.models.agent import AgentStatus
from polar.models.benefit import BenefitType
from polar.models.benefit_grant import (
    BenefitGrant,
    BenefitGrantScope,
)
from polar.models.billing_entry import BillingEntryDirection, BillingEntryType
from polar.models.checkout import (
    CheckoutAnalyticsMetadata,
    CheckoutStatus,
    get_expires_at,
)
from polar.models.custom_field import (
    CustomFieldCheckbox,
    CustomFieldCheckboxProperties,
    CustomFieldNumber,
    CustomFieldNumberProperties,
    CustomFieldProperties,
    CustomFieldSelect,
    CustomFieldSelectProperties,
    CustomFieldText,
    CustomFieldTextProperties,
    CustomFieldType,
)
from polar.models.customer_seat import SeatStatus
from polar.models.discount import (
    DiscountDuration,
    DiscountFixed,
    DiscountPercentage,
    DiscountType,
)
from polar.models.dispute import DisputeAlertProcessor, DisputeStatus
from polar.models.email_log import EmailLogStatus
from polar.models.event import EventSource
from polar.models.file import FileServiceTypes
from polar.models.member import MemberRole
from polar.models.notification_recipient import NotificationRecipient
from polar.models.order import OrderBillingReasonInternal, OrderStatus
from polar.models.organization import STATUS_CAPABILITIES, OrganizationStatus
from polar.models.payment import PaymentStatus, PaymentTrigger
from polar.models.payout import PayoutStatus
from polar.models.payout_attempt import PayoutAttemptStatus
from polar.models.pledge import Pledge, PledgeState, PledgeType
from polar.models.product_price import (
    ProductPriceAmountType,
)
from polar.models.reducer import ReducerKind
from polar.models.subscription import SubscriptionStatus
from polar.models.support_case import (
    DisputeSupportCase,
    ReviewAppealSupportCase,
    SupportCase,
    SupportCaseMessage,
    SupportCaseMessageAuthorKind,
    SupportCaseMessageType,
)
from polar.models.transaction import Processor, TransactionType
from polar.models.user import OAuthAccount, OAuthPlatform
from polar.models.user_organization import OrganizationRole
from polar.models.wallet import WalletType
from polar.models.webhook_endpoint import WebhookEventType, WebhookFormat
from polar.notification_recipient.schemas import NotificationRecipientPlatform
from polar.oauth2.constants import CLAIM_GRANT_TYPE, TOKEN_EXCHANGE_GRANT_TYPE
from polar.product.price_set import PriceSet
from polar.product.tiers import SeatTierType, Tiers, TierType
from polar.reducer.buckets import REDUCER_BUCKET_SIZE
from polar.tax.calculation import TaxBreakdownItem
from polar.tax.tax_id import TaxID
from tests.fixtures.database import SaveFixture


def rstr(prefix: str) -> str:
    return prefix + "".join(random.choices(string.ascii_uppercase + string.digits, k=6))


def lstr(suffix: str) -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=6)) + suffix


async def create_account(
    save_fixture: SaveFixture,
    user: User,
    *,
    currency: str = "usd",
    processor_fees_applicable: bool = True,
    fee_basis_points: int | None = None,
    fee_fixed: int | None = None,
    subscription_fee_basis_points: int | None = None,
    billing_name: str | None = None,
    billing_address: Address | None = None,
) -> Account:
    account = Account(
        currency=currency,
        processor_fees_applicable=processor_fees_applicable,
        _platform_fee_percent=fee_basis_points,
        _platform_fee_fixed=fee_fixed,
        _platform_subscription_fee_percent=subscription_fee_basis_points,
        billing_name=billing_name,
        billing_address=billing_address,
    )
    await save_fixture(account)
    return account


@pytest.fixture
async def account(save_fixture: SaveFixture, user: User) -> Account:
    return await create_account(save_fixture, user)


@pytest.fixture
async def account_second(save_fixture: SaveFixture, user: User) -> Account:
    return await create_account(save_fixture, user)


async def create_organization(
    save_fixture: SaveFixture,
    account: Account,
    name_prefix: str = "testorg",
    status: OrganizationStatus = OrganizationStatus.ACTIVE,
    **kwargs: Any,
) -> Organization:
    name = rstr(name_prefix)
    # Create organizations in the past so they are grandfathered for payment readiness
    # unless created_at is explicitly provided
    if "created_at" not in kwargs:
        kwargs["created_at"] = datetime(2025, 7, 1, tzinfo=UTC)

    organization = Organization(
        name=name,
        slug=name,
        status=status,
        customer_invoice_prefix=name.upper(),
        avatar_url="https://avatars.githubusercontent.com/u/105373340?s=200&v=4",
        account=account,
        payout_account=None,
        **kwargs,
    )
    # Set capabilities directly (not via ``set_status``) to avoid stamping
    # ``status_updated_at`` on fixtures.
    if "capabilities" not in kwargs:
        organization.capabilities = {**STATUS_CAPABILITIES[status]}
    await save_fixture(organization)
    return organization


async def create_verified_organization_email(
    save_fixture: SaveFixture, organization: Organization, email: str
) -> OrganizationEmail:
    organization.email = email
    await save_fixture(organization)
    organization_email = OrganizationEmail(
        organization=organization, email=email, verified_at=utc_now()
    )
    await save_fixture(organization_email)
    return organization_email


@pytest.fixture
async def organization(save_fixture: SaveFixture, account: Account) -> Organization:
    return await create_organization(save_fixture, account)


@pytest.fixture
async def organization_second(
    save_fixture: SaveFixture, account_second: Account
) -> Organization:
    return await create_organization(save_fixture, account_second)


async def create_agent(
    save_fixture: SaveFixture,
    *,
    organization: Organization | None = None,
    status: AgentStatus = AgentStatus.unclaimed,
    **kwargs: Any,
) -> Agent:
    oauth2_client = OAuth2Client(client_id=rstr("polar_ci_"))
    oauth2_client.set_client_metadata(
        {
            "client_name": "Test Agent",
            "token_endpoint_auth_method": "none",
            "redirect_uris": [],
            "grant_types": [JWT_BEARER_GRANT_TYPE, CLAIM_GRANT_TYPE],
            "response_types": [],
            "scope": " ".join(
                sorted(
                    CLAIMED_AGENT_SCOPES
                    if status == AgentStatus.claimed
                    else UNCLAIMED_AGENT_SCOPES
                )
            ),
        }
    )
    agent = Agent(
        name="Test Agent",
        status=status,
        oauth2_client=oauth2_client,
        organization=organization,
        **kwargs,
    )
    await save_fixture(agent)
    return agent


@pytest.fixture
async def agent(save_fixture: SaveFixture, organization: Organization) -> Agent:
    return await create_agent(save_fixture, organization=organization)


async def create_federation_policy(
    save_fixture: SaveFixture,
    *,
    organization: Organization | None = None,
    issuer: str = "https://token.actions.githubusercontent.com",
    audience: str = "polar",
    subject: str = "repo:acme/app:ref:refs/heads/main",
    scope: str = "products:read orders:read",
    **kwargs: Any,
) -> FederationPolicy:
    id = FederationPolicy.generate_id()
    oauth2_client = OAuth2Client(client_id=f"polar_ci_fpi_{id}")
    oauth2_client.set_client_metadata(
        {
            "client_name": "Test Federation Policy",
            "token_endpoint_auth_method": "none",
            "redirect_uris": [],
            "grant_types": [TOKEN_EXCHANGE_GRANT_TYPE],
            "response_types": [],
            "scope": scope,
        }
    )
    federation_policy = FederationPolicy(
        id=id,
        issuer=issuer,
        audience=audience,
        subject=subject,
        scope=scope,
        organization=organization,
        oauth2_client=oauth2_client,
        **kwargs,
    )
    await save_fixture(federation_policy)
    return federation_policy


@pytest.fixture
async def config_as_code_enabled(
    save_fixture: SaveFixture, organization: Organization
) -> None:
    organization.feature_settings = {
        **organization.feature_settings,
        "config_as_code_enabled": True,
    }
    await save_fixture(organization)


@pytest.fixture
async def catalog_versioning_enabled(
    save_fixture: SaveFixture, organization: Organization
) -> None:
    organization.feature_settings = {
        **organization.feature_settings,
        "catalog_versioning_enabled": True,
        "reducer_billing_enabled": True,
    }
    await save_fixture(organization)


async def create_oauth_account(
    save_fixture: SaveFixture,
    user: User,
    platform: OAuthPlatform,
) -> OAuthAccount:
    oauth_account = OAuthAccount(
        platform=platform,
        account_id="xxyyzz",
        account_email="foo@bar.com",
        account_username=rstr("gh_username"),
        user=user,
    )
    await oauth_account.set_tokens(access_token="xxyyzz", refresh_token=None)
    await save_fixture(oauth_account)
    return oauth_account


async def create_user_github_oauth(
    save_fixture: SaveFixture,
    user: User,
) -> OAuthAccount:
    oauth_account = OAuthAccount(
        platform=OAuthPlatform.github,
        account_id="xxyyzz",
        account_email="foo@bar.com",
        account_username=rstr("gh_username"),
        user=user,
    )
    await oauth_account.set_tokens(access_token="xxyyzz", refresh_token=None)
    await save_fixture(oauth_account)
    return oauth_account


@pytest.fixture
async def user_github_oauth(
    save_fixture: SaveFixture,
    user: User,
) -> OAuthAccount:
    return await create_user_github_oauth(save_fixture, user)


async def create_user(
    save_fixture: SaveFixture,
    email_verified: bool = True,
    email: str | None = None,
) -> User:
    user = User(
        id=uuid.uuid4(),
        email=email or rstr("test") + "@example.com",
        email_verified=email_verified,
        avatar_url="https://avatars.githubusercontent.com/u/47952?v=4",
        oauth_accounts=[],
    )
    await save_fixture(user)
    return user


@pytest.fixture
async def user(save_fixture: SaveFixture) -> User:
    return await create_user(save_fixture)


@pytest.fixture
async def user_second(save_fixture: SaveFixture) -> User:
    return await create_user(save_fixture)


async def create_pledge(
    save_fixture: SaveFixture,
    organization: Organization,
    *,
    issue_reference: str = "polarsource/polar/1",
    pledging_organization: Organization | None = None,
    pledging_user: User | None = None,
    state: PledgeState = PledgeState.created,
    type: PledgeType = PledgeType.pay_upfront,
    payment_id: str = "STRIPE_PAYMENT_INTENT",
) -> Pledge:
    amount = secrets.randbelow(100000) + 1
    fee = round(amount * 0.05)
    pledge = Pledge(
        issue_reference=issue_reference,
        organization=organization,
        by_organization=pledging_organization,
        user=pledging_user,
        amount=amount,
        currency="usd",
        fee=fee,
        state=state,
        type=type,
        payment_id=payment_id,
        invoice_id="INVOICE_ID" if type == PledgeType.pay_on_completion else None,
    )
    await save_fixture(pledge)
    return pledge


@pytest.fixture
async def user_organization(
    save_fixture: SaveFixture,
    organization: Organization,
    user: User,
) -> UserOrganization:
    # `user` carries the `owner` role on the org by convention here,
    # matching the production invariant that every org has exactly one
    # owner. Tests that need a non-owner user should either downgrade
    # the role explicitly or use `user_second` / `user_organization_second`.
    user_organization = UserOrganization(
        user=user, organization=organization, role=OrganizationRole.owner
    )
    await save_fixture(user_organization)
    return user_organization


@pytest.fixture
async def user_organization_second(
    save_fixture: SaveFixture,
    organization: Organization,
    user_second: User,
) -> UserOrganization:
    user_organization = UserOrganization(user=user_second, organization=organization)
    await save_fixture(user_organization)
    return user_organization


@typing.overload
async def create_custom_field(
    save_fixture: SaveFixture,
    *,
    type: typing.Literal[CustomFieldType.text],
    slug: str,
    organization: Organization,
    name: str = "Custom Field",
    properties: CustomFieldTextProperties | None = None,
) -> CustomFieldText: ...
@typing.overload
async def create_custom_field(
    save_fixture: SaveFixture,
    *,
    type: typing.Literal[CustomFieldType.number],
    slug: str,
    organization: Organization,
    name: str = "Custom Field",
    properties: CustomFieldNumberProperties | None = None,
) -> CustomFieldNumber: ...
@typing.overload
async def create_custom_field(
    save_fixture: SaveFixture,
    *,
    type: typing.Literal[CustomFieldType.checkbox],
    slug: str,
    organization: Organization,
    name: str = "Custom Field",
    properties: CustomFieldCheckboxProperties | None = None,
) -> CustomFieldCheckbox: ...
@typing.overload
async def create_custom_field(
    save_fixture: SaveFixture,
    *,
    type: typing.Literal[CustomFieldType.select],
    slug: str,
    organization: Organization,
    name: str = "Custom Field",
    properties: CustomFieldSelectProperties | None = None,
) -> CustomFieldSelect: ...
async def create_custom_field(
    save_fixture: SaveFixture,
    *,
    type: CustomFieldType,
    slug: str,
    organization: Organization,
    name: str = "Custom Field",
    properties: CustomFieldProperties | None = None,
) -> CustomField:
    model = type.get_model()
    custom_field = model(
        type=type,
        slug=slug,
        name=name,
        properties=properties or {},
        organization=organization,
    )
    await save_fixture(custom_field)
    return custom_field


type PriceFixtureType = (
    tuple[int, str]
    | tuple[int, int | None, int | None, str]
    | tuple[None, str]
    | tuple[Meter, Decimal, int | None, str]
    | tuple[Literal["seat"], int, str]
)


def _is_metered_price_fixture_type(
    price: PriceFixtureType,
) -> TypeIs[tuple[Meter, Decimal, int | None, str]]:
    return isinstance(price[0], Meter)


def _is_seat_price_fixture_type(
    price: PriceFixtureType,
) -> TypeIs[tuple[Literal["seat"], int, str]]:
    return len(price) == 3 and price[0] == "seat"


async def create_product(
    save_fixture: SaveFixture,
    *,
    organization: Organization,
    recurring_interval: SubscriptionRecurringInterval | None,
    recurring_interval_count: int | None = 1,
    meter_interval: SubscriptionRecurringInterval | None = None,
    meter_interval_count: int | None = None,
    name: str = "Product",
    is_archived: bool = False,
    visibility: Visibility = Visibility.public,
    prices: Sequence[PriceFixtureType] = [(1000, "usd")],
    attached_custom_fields: Sequence[tuple[CustomField, bool]] = [],
    trial_interval: TrialInterval | None = None,
    trial_interval_count: int | None = None,
    trial_payment_setup_required: bool = True,
    is_tax_applicable: bool = True,
    external_id: str | None = None,
    is_current: bool = True,
    catalog: Catalog | None = None,
) -> Product:
    recurring_interval_count = (
        None if recurring_interval is None else recurring_interval_count
    )
    meter_interval_count = (
        None if meter_interval is None else (meter_interval_count or 1)
    )
    product = Product(
        name=name,
        description="Description",
        is_tax_applicable=is_tax_applicable,
        recurring_interval=recurring_interval,
        recurring_interval_count=recurring_interval_count,
        meter_interval=meter_interval,
        meter_interval_count=meter_interval_count,
        is_archived=is_archived,
        visibility=visibility,
        organization=organization,
        trial_interval=trial_interval,
        trial_interval_count=trial_interval_count,
        trial_payment_setup_required=trial_payment_setup_required,
        external_id=external_id,
        is_current=is_current,
        catalog=catalog,
        all_prices=[],
        prices=[],
        product_benefits=[],
        product_medias=[],
        attached_custom_fields=[
            ProductCustomField(custom_field=custom_field, required=required, order=i)
            for i, (custom_field, required) in enumerate(attached_custom_fields)
        ],
    )
    await save_fixture(product)

    for price in prices:
        product_price: (
            ProductPriceFixed
            | ProductPriceCustom
            | ProductPriceMeteredUnit
            | ProductPriceSeatUnit
        )
        if len(price) == 2:
            amount, currency = price
            if amount is None:
                product_price = await create_product_price_free(
                    save_fixture, product=product, currency=currency
                )
            else:
                product_price = await create_product_price_fixed(
                    save_fixture, product=product, amount=amount, currency=currency
                )
        elif _is_metered_price_fixture_type(price):
            meter, unit_amount, cap_amount, currency = price
            product_price = await create_product_price_metered_unit(
                save_fixture,
                product=product,
                meter=meter,
                unit_amount=unit_amount,
                cap_amount=cap_amount,
                currency=currency,
            )
        elif _is_seat_price_fixture_type(price):
            _, price_per_seat, currency = price
            product_price = await create_product_price_seat_unit(
                save_fixture,
                product=product,
                price_per_seat=price_per_seat,
                currency=currency,
            )
        else:
            (
                minimum_amount,
                maximum_amount,
                preset_amount,
                currency,
            ) = price
            product_price = await create_product_price_custom(
                save_fixture,
                product=product,
                minimum_amount=minimum_amount,
                maximum_amount=maximum_amount,
                preset_amount=preset_amount,
                currency=currency,
            )

        product.prices.append(product_price)
        product.all_prices.append(product_price)

    return product


async def create_product_price_fixed(
    save_fixture: SaveFixture,
    *,
    product: Product,
    amount: int = 1000,
    currency: str = "usd",
    tax_behavior: TaxBehavior | None = None,
    is_archived: bool = False,
) -> ProductPriceFixed:
    price = ProductPriceFixed(
        price_amount=amount,
        price_currency=currency,
        tax_behavior=tax_behavior,
        product=product,
        is_archived=is_archived,
    )
    await save_fixture(price)
    return price


async def create_product_price_custom(
    save_fixture: SaveFixture,
    *,
    product: Product,
    minimum_amount: int = 50,
    maximum_amount: int | None = None,
    preset_amount: int | None = None,
    currency: str = "usd",
    tax_behavior: TaxBehavior | None = None,
) -> ProductPriceCustom:
    price = ProductPriceCustom(
        price_currency=currency,
        tax_behavior=tax_behavior,
        minimum_amount=minimum_amount,
        maximum_amount=maximum_amount,
        preset_amount=preset_amount,
        product=product,
    )
    await save_fixture(price)
    return price


async def create_product_price_free(
    save_fixture: SaveFixture,
    *,
    product: Product,
    currency: str = "usd",
) -> ProductPriceFixed:
    price = ProductPriceFixed(
        product=product,
        price_amount=0,
        price_currency=currency,
        tax_behavior=None,
    )
    await save_fixture(price)
    return price


async def create_product_price_metered_unit(
    save_fixture: SaveFixture,
    *,
    product: Product,
    meter: Meter,
    unit_amount: Decimal = Decimal(100),
    cap_amount: int | None = None,
    currency: str = "usd",
    tax_behavior: TaxBehavior | None = None,
) -> ProductPriceMeteredUnit:
    price = ProductPriceMeteredUnit(
        price_currency=currency,
        tax_behavior=tax_behavior,
        unit_amount=unit_amount,
        cap_amount=cap_amount,
        meter=meter,
        product=product,
    )
    assert price.amount_type == ProductPriceAmountType.metered_unit
    await save_fixture(price)
    return price


async def create_product_price_metered_tiers(
    save_fixture: SaveFixture,
    *,
    product: Product,
    meter: Meter,
    tiers: Tiers,
    cap_amount: int | None = None,
    currency: str = "usd",
    tax_behavior: TaxBehavior | None = None,
) -> ProductPriceMeteredTiers:
    price = ProductPriceMeteredTiers(
        price_currency=currency,
        tax_behavior=tax_behavior,
        tiers=tiers,
        cap_amount=cap_amount,
        meter=meter,
        product=product,
    )
    assert price.amount_type == ProductPriceAmountType.metered_tiers
    await save_fixture(price)
    return price


async def create_product_price_seat_unit(
    save_fixture: SaveFixture,
    *,
    product: Product | None = None,
    price_per_seat: int = 1000,
    minimum_seats: int = 1,
    maximum_seats: int | None = None,
    tiers: list[dict[str, typing.Any]] | None = None,
    seat_tier_type: SeatTierType = SeatTierType.volume,
    currency: str = "usd",
    tax_behavior: TaxBehavior | None = TaxBehavior.exclusive,
) -> ProductPriceSeatUnit:
    """Create a seat-based price.

    By default a single tier is built from ``price_per_seat`` /
    ``minimum_seats`` / ``maximum_seats``. Pass ``tiers`` to define a
    multi-tier price explicitly (e.g. a graduated schedule).

    Args:
        price_per_seat: Price per seat in cents (single-tier shorthand).
        minimum_seats: Minimum seats allowed (first tier's min_seats).
        maximum_seats: Maximum seats allowed (last tier's max_seats). None for unlimited.
        tiers: Explicit list of tier dicts (min_seats/max_seats/price_per_seat).
        seat_tier_type: How tiers are applied (volume or graduated).
    """
    if tiers is None:
        tiers = [
            {
                "min_seats": minimum_seats,
                "max_seats": maximum_seats,
                "price_per_seat": price_per_seat,
            }
        ]
    seat_tiers: dict[str, typing.Any] = {
        "seat_tier_type": seat_tier_type,
        "tiers": tiers,
    }

    price = ProductPriceSeatUnit(
        price_currency=currency,
        tax_behavior=tax_behavior,
        seat_tiers=seat_tiers,
        product=product,
    )
    assert price.amount_type == ProductPriceAmountType.seat_based
    await save_fixture(price)
    return price


async def create_product_price_unit_based(
    save_fixture: SaveFixture,
    *,
    product: Product | None = None,
    price_per_unit: int = 1000,
    minimum_units: int | None = None,
    tiers: Tiers | None = None,
    currency: str = "usd",
    tax_behavior: TaxBehavior | None = TaxBehavior.exclusive,
    unit_label: dict[str, dict[str, str]] | None = None,
) -> ProductPriceUnit:
    """Create a unit-based price.

    By default a flat price: one unbounded volume tier at ``price_per_unit``.
    Pass ``tiers`` (shared format) to define a tiered schedule explicitly.
    """
    if tiers is None:
        tiers = Tiers.model_validate(
            {
                "type": TierType.volume,
                "tiers": [{"bound": None, "unit_amount": str(price_per_unit)}],
            }
        )

    price = ProductPriceUnit(
        price_currency=currency,
        tax_behavior=tax_behavior,
        tiers=tiers,
        minimum_units=minimum_units,
        unit_label=unit_label,
        product=product,
    )
    assert price.amount_type == ProductPriceAmountType.unit_based
    await save_fixture(price)
    return price


async def create_product_unit_based(
    save_fixture: SaveFixture,
    *,
    organization: Organization,
    price_per_unit: int = 1000,
    minimum_units: int | None = None,
    tiers: Tiers | None = None,
    currency: str = "usd",
    recurring_interval: SubscriptionRecurringInterval | None = (
        SubscriptionRecurringInterval.month
    ),
    name: str = "Product",
    unit_label: dict[str, dict[str, str]] | None = None,
) -> Product:
    """Create a product with a single unit-based price."""
    product = await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=recurring_interval,
        name=name,
        prices=[],
    )
    unit_price = await create_product_price_unit_based(
        save_fixture,
        product=product,
        price_per_unit=price_per_unit,
        minimum_units=minimum_units,
        tiers=tiers,
        currency=currency,
        unit_label=unit_label,
    )
    product.prices.append(unit_price)
    product.all_prices.append(unit_price)
    return product


async def create_product_fixed_and_seat(
    save_fixture: SaveFixture,
    *,
    organization: Organization,
    fixed_amount: int = 99900,
    price_per_seat: int = 1000,
    tiers: list[dict[str, typing.Any]] | None = None,
    seat_tier_type: SeatTierType = SeatTierType.volume,
    currency: str = "usd",
    recurring_interval: SubscriptionRecurringInterval | None = (
        SubscriptionRecurringInterval.month
    ),
) -> Product:
    """Create a product composing one fixed price with one seat price.

    Recurring by default; pass ``recurring_interval=None`` for a one-time product.
    Bills ``fixed_amount + seat_price.calculate_amount(seats)``. Pass ``tiers``
    (with ``seat_tier_type=graduated``) for a graduated seat schedule.
    """
    product = await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=recurring_interval,
        prices=[(fixed_amount, currency)],
    )
    seat_price = await create_product_price_seat_unit(
        save_fixture,
        product=product,
        price_per_seat=price_per_seat,
        tiers=tiers,
        seat_tier_type=seat_tier_type,
        currency=currency,
    )
    product.prices.append(seat_price)
    product.all_prices.append(seat_price)
    return product


@typing.overload
async def create_discount(
    save_fixture: SaveFixture,
    *,
    type: typing.Literal[DiscountType.fixed],
    amounts: dict[str, int],
    duration: DiscountDuration,
    organization: Organization,
    name: str = "Discount",
    code: str | None = None,
    duration_in_months: int | None = None,
    starts_at: datetime | None = None,
    ends_at: datetime | None = None,
    max_redemptions: int | None = None,
    max_redemptions_per_customer: int | None = None,
    products: list[Product] | None = None,
) -> DiscountFixed: ...
@typing.overload
async def create_discount(
    save_fixture: SaveFixture,
    *,
    type: typing.Literal[DiscountType.percentage],
    basis_points: int,
    duration: DiscountDuration,
    organization: Organization,
    name: str = "Discount",
    code: str | None = None,
    duration_in_months: int | None = None,
    starts_at: datetime | None = None,
    ends_at: datetime | None = None,
    max_redemptions: int | None = None,
    max_redemptions_per_customer: int | None = None,
    products: list[Product] | None = None,
) -> DiscountPercentage: ...
async def create_discount(
    save_fixture: SaveFixture,
    *,
    type: DiscountType,
    amounts: dict[str, int] | None = None,
    basis_points: int | None = None,
    duration: DiscountDuration,
    organization: Organization,
    name: str = "Discount",
    code: str | None = None,
    duration_in_months: int | None = None,
    starts_at: datetime | None = None,
    ends_at: datetime | None = None,
    max_redemptions: int | None = None,
    max_redemptions_per_customer: int | None = None,
    products: list[Product] | None = None,
) -> Discount:
    model = type.get_model()
    custom_field = model(
        name=name,
        type=type,
        code=code,
        duration=duration,
        duration_in_months=duration_in_months,
        organization=organization,
        starts_at=starts_at,
        ends_at=ends_at,
        discount_products=[],
        max_redemptions=max_redemptions,
        max_redemptions_per_customer=max_redemptions_per_customer,
        redemptions_count=0,
    )
    if isinstance(custom_field, DiscountFixed):
        assert amounts is not None
        custom_field.amounts = amounts
    elif isinstance(custom_field, DiscountPercentage):
        assert basis_points is not None
        custom_field.basis_points = basis_points

    if products is not None:
        for product in products:
            custom_field.discount_products.append(DiscountProduct(product=product))

    await save_fixture(custom_field)
    return custom_field


async def create_discount_redemption(
    save_fixture: SaveFixture,
    *,
    discount: Discount,
    checkout: Checkout | None = None,
    subscription: Subscription | None = None,
) -> DiscountRedemption:
    discount_redemption = DiscountRedemption(
        discount=discount,
        checkout=checkout,
        subscription=subscription,
    )
    await save_fixture(discount_redemption)
    return discount_redemption


@pytest.fixture
async def discount_fixed_once(
    save_fixture: SaveFixture, organization: Organization
) -> DiscountFixed:
    return await create_discount(
        save_fixture,
        type=DiscountType.fixed,
        amounts={"usd": 1000},
        duration=DiscountDuration.once,
        organization=organization,
        code="DISCOUNTFIXEDONCE",
    )


@pytest.fixture
async def discount_percentage_50(
    save_fixture: SaveFixture, organization: Organization
) -> DiscountPercentage:
    return await create_discount(
        save_fixture,
        type=DiscountType.percentage,
        basis_points=5_000,
        duration=DiscountDuration.once,
        organization=organization,
        code="DISCOUNTPERCENTAGE50",
    )


@pytest.fixture
async def discount_percentage_100(
    save_fixture: SaveFixture, organization: Organization
) -> DiscountPercentage:
    return await create_discount(
        save_fixture,
        type=DiscountType.percentage,
        basis_points=10_000,
        duration=DiscountDuration.once,
        organization=organization,
        code="DISCOUNTPERCENTAGE100",
    )


@pytest.fixture
async def discount_percentage_100_forever(
    save_fixture: SaveFixture, organization: Organization
) -> DiscountPercentage:
    return await create_discount(
        save_fixture,
        type=DiscountType.percentage,
        basis_points=10_000,
        duration=DiscountDuration.forever,
        organization=organization,
        code="DISCOUNTPERCENTAGE100FOREVER",
    )


async def create_customer(
    save_fixture: SaveFixture,
    *,
    organization: Organization,
    external_id: str | None = None,
    email: str | None = "customer@example.com",
    email_verified: bool = False,
    name: str = "Customer",
    billing_name: str | None = None,
    stripe_customer_id: str | None = "STRIPE_CUSTOMER_ID",
    billing_address: Address | None = None,
    tax_id: TaxID | None = None,
    user_metadata: dict[str, Any] | None = None,
    created_at: datetime | None = None,
) -> Customer:
    if user_metadata is None:
        user_metadata = {}
    customer = Customer(
        created_at=created_at or utc_now(),
        external_id=external_id,
        email=email,
        email_verified=email_verified,
        name=name,
        billing_name=billing_name,
        stripe_customer_id=stripe_customer_id,
        organization=organization,
        billing_address=billing_address,
        tax_id=tax_id,
        user_metadata=user_metadata,
    )
    await save_fixture(customer)
    return customer


async def create_order(
    save_fixture: SaveFixture,
    *,
    customer: Customer,
    status: OrderStatus = OrderStatus.paid,
    product: Product | None = None,
    subtotal_amount: int = 1000,
    tax_amount: int = 0,
    discount_amount: int = 0,
    refunded_amount: int = 0,
    refunded_tax_amount: int = 0,
    applied_balance_amount: int = 0,
    currency: str = "usd",
    tax_behavior: TaxBehavior | None = None,
    order_items: list[OrderItem] | None = None,
    subscription: Subscription | None = None,
    billing_reason: OrderBillingReasonInternal = OrderBillingReasonInternal.purchase,
    user_metadata: dict[str, Any] | None = None,
    created_at: datetime | None = None,
    custom_field_data: dict[str, Any] | None = None,
    billing_name: str | None = None,
    billing_address: Address | None = None,
    invoice_number: str | None = None,
    checkout: Checkout | None = None,
    discount: Discount | None = None,
    next_payment_attempt_at: datetime | None = None,
    payment_lock_acquired_at: datetime | None = None,
    tax_processor: TaxProcessor | None = None,
    tax_transaction_processor_id: str | None = None,
) -> Order:
    if order_items is None:
        order_items = [
            OrderItem(
                label="",
                amount=subtotal_amount,
                net_amount=subtotal_amount,
                tax_amount=tax_amount,
                proration=False,
            )
        ]

    order = Order(
        created_at=created_at or utc_now(),
        status=status,
        subtotal_amount=subtotal_amount,
        net_amount=subtotal_amount
        - discount_amount
        - (tax_amount if tax_behavior == TaxBehavior.inclusive else 0),
        tax_amount=tax_amount,
        discount_amount=discount_amount,
        refunded_amount=refunded_amount,
        refunded_tax_amount=refunded_tax_amount,
        applied_balance_amount=applied_balance_amount,
        items=order_items,
        currency=currency,
        tax_behavior=tax_behavior,
        billing_reason=billing_reason,
        billing_name=billing_name,
        billing_address=billing_address,
        invoice_number=invoice_number or rstr("INV-"),
        organization=customer.organization,
        customer=customer,
        product=product,
        subscription=subscription,
        checkout=checkout,
        discount=discount,
        custom_field_data=custom_field_data or {},
        user_metadata=user_metadata or {},
        next_payment_attempt_at=next_payment_attempt_at,
        payment_lock_acquired_at=payment_lock_acquired_at,
        tax_processor=tax_processor,
        tax_transaction_processor_id=tax_transaction_processor_id,
    )
    await save_fixture(order)
    return order


async def create_order_and_payment(
    save_fixture: SaveFixture,
    *,
    product: Product,
    customer: Customer,
    subtotal_amount: int,
    tax_amount: int,
    applied_balance_amount: int = 0,
    tax_processor: TaxProcessor | None = None,
    tax_transaction_processor_id: str | None = None,
    billing_address: Address | None = None,
) -> tuple[Order, Payment, Transaction]:
    order = await create_order(
        save_fixture,
        product=product,
        customer=customer,
        subtotal_amount=subtotal_amount,
        tax_amount=tax_amount,
        applied_balance_amount=applied_balance_amount,
        billing_address=billing_address,
        tax_processor=tax_processor,
        tax_transaction_processor_id=tax_transaction_processor_id,
    )
    payment = await create_payment(
        save_fixture,
        customer.organization,
        amount=subtotal_amount + tax_amount + applied_balance_amount,
        order=order,
    )
    transaction = await create_payment_transaction(
        save_fixture,
        amount=subtotal_amount + applied_balance_amount,
        tax_amount=tax_amount,
        order=order,
        charge_id=payment.processor_id,
    )
    return order, payment, transaction


async def create_order_with_seats(
    save_fixture: SaveFixture,
    *,
    product: Product,
    customer: Customer,
    seats: int = 5,
    **kwargs: Any,
) -> Order:
    is_seat_based = any(
        price.amount_type == ProductPriceAmountType.seat_based
        for price in product.all_prices
    )
    assert is_seat_based, "Product must be seat-based"
    order = await create_order(
        save_fixture, product=product, customer=customer, **kwargs
    )
    order.seats = seats
    await save_fixture(order)
    return order


async def create_benefit(
    save_fixture: SaveFixture,
    *,
    organization: Organization,
    type: BenefitType = BenefitType.custom,
    is_tax_applicable: bool = True,
    description: str = "Benefit",
    selectable: bool = True,
    deletable: bool = True,
    properties: dict[str, Any] | None = None,
    external_id: str | None = None,
    is_current: bool = True,
    catalog: Catalog | None = None,
) -> Benefit:
    if properties is None:
        properties = {"note": None}
    benefit = Benefit(
        type=type,
        description=description,
        is_tax_applicable=is_tax_applicable,
        organization=organization,
        selectable=selectable,
        deletable=deletable,
        properties=properties,
        external_id=external_id,
        is_current=is_current,
        catalog=catalog,
    )
    await save_fixture(benefit)
    return benefit


async def set_product_benefits(
    save_fixture: SaveFixture,
    *,
    product: Product,
    benefits: list[Benefit],
) -> Product:
    product.product_benefits = []
    await save_fixture(product)
    for order, benefit in enumerate(benefits):
        product.product_benefits.append(ProductBenefit(benefit=benefit, order=order))
    await save_fixture(product)
    return product


async def create_subscription(
    save_fixture: SaveFixture,
    *,
    product: Product,
    prices: Sequence[ProductPrice] | None = None,
    currency: str = "usd",
    customer: Customer,
    payment_method: PaymentMethod | None = None,
    status: SubscriptionStatus = SubscriptionStatus.incomplete,
    tax_behavior: TaxBehavior | None = TaxBehavior.exclusive,
    tax_exempted: bool = False,
    started_at: datetime | None = None,
    ended_at: datetime | None = None,
    ends_at: datetime | None = None,
    current_period_start: datetime | None = None,
    current_period_end: datetime | None = None,
    trial_start: datetime | None = None,
    trial_end: datetime | None = None,
    discount: Discount | None = None,
    cancel_at_period_end: bool = False,
    revoke: bool = False,
    user_metadata: dict[str, Any] | None = None,
    scheduler_locked_at: datetime | None = None,
    seats: int | None = None,
    units: int | None = None,
    past_due_at: datetime | None = None,
    created_at: datetime | None = None,
    modified_at: datetime | None = None,
) -> Subscription:
    currency_prices = PriceSet.from_product(product, currency)
    prices = prices or currency_prices.prices

    recurring_interval = product.recurring_interval
    recurring_interval_count = product.recurring_interval_count
    if not recurring_interval:
        recurring_interval = SubscriptionRecurringInterval.month
    if not recurring_interval_count:
        recurring_interval_count = 1

    now = datetime.now(UTC)
    if not current_period_start:
        current_period_start = now

    anchor_day = current_period_start.day

    if not current_period_end:
        current_period_end = recurring_interval.get_next_period(
            current_period_start, anchor_day, recurring_interval_count
        )

    canceled_at = None
    if ends_at is None:
        if revoke:
            ended_at = now
            ends_at = now
            canceled_at = now
            status = SubscriptionStatus.canceled
        elif cancel_at_period_end:
            ends_at = current_period_end
            canceled_at = now

    subscription = Subscription(
        created_at=created_at or utc_now(),
        modified_at=modified_at,
        recurring_interval=recurring_interval,
        recurring_interval_count=recurring_interval_count,
        status=status,
        tax_behavior=tax_behavior,
        tax_exempted=tax_exempted,
        current_period_start=current_period_start,
        current_period_end=current_period_end,
        anchor_day=anchor_day,
        trial_start=trial_start,
        trial_end=trial_end,
        cancel_at_period_end=cancel_at_period_end,
        canceled_at=canceled_at,
        started_at=started_at or created_at or now,
        ended_at=ended_at,
        ends_at=ends_at,
        organization=product.organization,
        customer=customer,
        product=product,
        payment_method=payment_method,
        subscription_product_prices=[
            SubscriptionProductPrice.from_price(price, seats=seats, units=units)
            for price in prices
        ],
        currency=currency,
        discount=discount,
        user_metadata=user_metadata or {},
        scheduler_locked_at=scheduler_locked_at,
        seats=seats,
        units=units,
        past_due_at=past_due_at,
        pending_update=None,
    )

    # For non-trial subscriptions with a discount, set discount_applied_at to simulate
    # the behavior of create_or_update_from_checkout where the discount is applied
    # to the first payment at checkout time. Set this explicitly after constructor
    # to ensure it's not cleared by the discount "set" event listener.
    if discount is not None and trial_start is None:
        subscription.discount_applied_at = current_period_start
    await save_fixture(subscription)

    return subscription


async def create_trialing_subscription(
    save_fixture: SaveFixture,
    *,
    product: Product,
    trial_interval: TrialInterval = TrialInterval.month,
    trial_interval_count: int = 1,
    prices: Sequence[ProductPrice] | None = None,
    customer: Customer,
    tax_exempted: bool = False,
    discount: Discount | None = None,
    user_metadata: dict[str, Any] | None = None,
    scheduler_locked_at: datetime | None = None,
    payment_method: PaymentMethod | None = None,
) -> Subscription:
    now = utc_now()
    trial_start = now
    trial_end = trial_interval.get_end(now, trial_interval_count)

    return await create_subscription(
        save_fixture,
        product=product,
        prices=prices,
        customer=customer,
        tax_exempted=tax_exempted,
        discount=discount,
        status=SubscriptionStatus.trialing,
        started_at=now,
        ended_at=None,
        current_period_start=trial_start,
        current_period_end=trial_end,
        trial_start=trial_start,
        trial_end=trial_end,
        user_metadata=user_metadata or {},
        scheduler_locked_at=scheduler_locked_at,
        payment_method=payment_method,
    )


async def create_active_subscription(
    save_fixture: SaveFixture,
    *,
    product: Product,
    prices: Sequence[ProductPrice] | None = None,
    currency: str = "usd",
    customer: Customer,
    payment_method: PaymentMethod | None = None,
    tax_exempted: bool = False,
    tax_behavior: TaxBehavior | None = TaxBehavior.exclusive,
    discount: Discount | None = None,
    started_at: datetime | None = None,
    ended_at: datetime | None = None,
    cancel_at_period_end: bool = False,
    current_period_start: datetime | None = None,
    current_period_end: datetime | None = None,
    user_metadata: dict[str, Any] | None = None,
    scheduler_locked_at: datetime | None = None,
) -> Subscription:
    return await create_subscription(
        save_fixture,
        product=product,
        prices=prices,
        currency=currency,
        customer=customer,
        tax_exempted=tax_exempted,
        tax_behavior=tax_behavior,
        discount=discount,
        payment_method=payment_method,
        status=SubscriptionStatus.active,
        started_at=started_at or utc_now(),
        ended_at=ended_at,
        current_period_start=current_period_start,
        current_period_end=current_period_end,
        cancel_at_period_end=cancel_at_period_end,
        user_metadata=user_metadata or {},
        scheduler_locked_at=scheduler_locked_at,
    )


async def create_canceled_subscription(
    save_fixture: SaveFixture,
    *,
    product: Product,
    prices: Sequence[ProductPrice] | None = None,
    customer: Customer,
    cancel_at_period_end: bool = True,
    revoke: bool = False,
) -> Subscription:
    return await create_subscription(
        save_fixture,
        product=product,
        prices=prices,
        customer=customer,
        status=SubscriptionStatus.active,
        started_at=utc_now(),
        cancel_at_period_end=cancel_at_period_end,
        revoke=revoke,
    )


@pytest.fixture
async def product(save_fixture: SaveFixture, organization: Organization) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
    )


@pytest.fixture
async def product_one_time(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=None,
    )


@pytest.fixture
async def product_one_time_custom_price(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=None,
        prices=[(50, None, None, "usd")],
    )


@pytest.fixture
async def product_one_time_free_price(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=None,
        prices=[(None, "usd")],
    )


@pytest.fixture
async def product_one_time_multiple_currencies(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=None,
        prices=[(1000, "usd"), (900, "eur"), (800, "gbp")],
    )


@pytest.fixture
async def product_recurring_custom_price(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[(50, None, None, "usd")],
    )


@pytest.fixture
async def product_recurring_free_price(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[(None, "usd")],
    )


@pytest.fixture
async def product_recurring_free_seat_based(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[("seat", 0, "usd")],
    )


@pytest.fixture
async def product_recurring_seat_based(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[("seat", 1000, "usd")],
    )


@pytest.fixture
async def product_recurring_metered(
    save_fixture: SaveFixture, organization: Organization, meter: Meter
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[(meter, Decimal(100), None, "usd")],
    )


@pytest.fixture
async def product_recurring_fixed_and_metered(
    save_fixture: SaveFixture, organization: Organization, meter: Meter
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[(meter, Decimal(100), None, "usd"), (2000, "usd")],
    )


@pytest.fixture
async def product_recurring_trial(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        trial_interval=TrialInterval.month,
        trial_interval_count=1,
    )


@pytest.fixture
async def product_recurring_every_second_month(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        recurring_interval_count=2,
    )


@pytest.fixture
async def product_recurring_multiple_currencies(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[(1000, "usd"), (900, "eur"), (800, "gbp")],
    )


@pytest.fixture
async def product_second(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[(2000, "usd")],
    )


@pytest.fixture
async def product_organization_second(
    save_fixture: SaveFixture, organization_second: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization_second,
        recurring_interval=SubscriptionRecurringInterval.month,
    )


@pytest.fixture
async def products(
    product: Product,
    product_second: Product,
    product_organization_second: Product,
) -> list[Product]:
    return [product, product_second, product_organization_second]


async def create_checkout(
    save_fixture: SaveFixture,
    *,
    products: list[Product],
    product: Product | None = None,
    price: ProductPrice | None = None,
    payment_processor: PaymentProcessor = PaymentProcessor.stripe,
    status: CheckoutStatus = CheckoutStatus.open,
    expires_at: datetime | None = None,
    client_secret: str | None = None,
    user_metadata: dict[str, Any] | None = None,
    external_customer_id: str | None = None,
    customer_metadata: dict[str, Any] | None = None,
    payment_processor_metadata: dict[str, Any] | None = None,
    analytics_metadata: CheckoutAnalyticsMetadata | None = None,
    amount: int | None = None,
    tax_amount: int | None = None,
    tax_behavior: TaxBehavior | None = None,
    currency: str | None = None,
    customer: Customer | None = None,
    subscription: Subscription | None = None,
    discount: Discount | None = None,
    trial_interval: TrialInterval | None = None,
    trial_interval_count: int | None = None,
    seats: int | None = None,
    min_seats: int | None = None,
    max_seats: int | None = None,
    units: int | None = None,
    min_units: int | None = None,
    max_units: int | None = None,
    require_billing_address: bool = False,
    customer_billing_address: Address | None = None,
    created_at: datetime | None = None,
    success_url: str | None = None,
    return_url: str | None = None,
) -> Checkout:
    if payment_processor_metadata is None:
        payment_processor_metadata = {}
    if customer_metadata is None:
        customer_metadata = {}
    if user_metadata is None:
        user_metadata = {}
    product = product or products[0]
    currency = currency or product.organization.default_presentment_currency
    currency_prices = PriceSet.from_product(product, currency)

    price = price or currency_prices.get_default_price()
    if price.price_currency != currency:
        raise ValueError("Price currency does not match checkout currency")

    static_prices = currency_prices.get_static_prices()
    if len(static_prices) > 1:
        # Composed static prices (e.g. fixed + seat): sum each component,
        # mirroring `calculate_upfront_amount`.
        seat_count = seats if seats is not None else 1
        composed = 0
        for static_price in static_prices:
            if isinstance(static_price, ProductPriceFixed):
                composed += static_price.price_amount
            elif isinstance(static_price, ProductPriceCustom):
                composed += amount if amount is not None else 10_00
            elif isinstance(static_price, ProductPriceSeatUnit):
                composed += static_price.calculate_amount(seat_count)
            elif isinstance(static_price, ProductPriceUnit):
                composed += static_price.calculate_amount(
                    units if units is not None else 1
                )
        amount = composed
    elif isinstance(price, ProductPriceFixed):
        amount = price.price_amount
    elif isinstance(price, ProductPriceCustom):
        amount = amount or 10_00
    elif isinstance(price, ProductPriceSeatUnit):
        seat_count = seats or 1
        amount = price.calculate_amount(seat_count)
    elif isinstance(price, ProductPriceUnit):
        amount = price.calculate_amount(units or 1)
    else:
        amount = 0

    trial_end: datetime | None = None
    if trial_interval is not None and trial_interval_count is not None:
        trial_end = trial_interval.get_end(utc_now(), trial_interval_count)

    checkout = Checkout(
        payment_processor=payment_processor,
        status=status,
        expires_at=expires_at or get_expires_at(),
        client_secret=client_secret
        or rstr(
            "CHECKOUT_CLIENT_SECRET",
        ),
        user_metadata=user_metadata,
        external_customer_id=external_customer_id,
        customer_metadata=customer_metadata,
        payment_processor_metadata=payment_processor_metadata,
        amount=amount,
        net_amount=amount,
        tax_amount=tax_amount,
        tax_behavior=tax_behavior,
        currency=currency,
        organization=product.organization,
        product_price=price,
        product=product,
        checkout_products=[
            CheckoutProduct(product=p, order=i, ad_hoc_prices=[])
            for i, p in enumerate(products)
        ],
        customer=customer,
        subscription=subscription,
        discount=discount,
        trial_interval=trial_interval,
        trial_interval_count=trial_interval_count,
        trial_end=trial_end,
        seats=seats,
        min_seats=min_seats,
        max_seats=max_seats,
        units=units,
        min_units=min_units,
        max_units=max_units,
        require_billing_address=require_billing_address,
        customer_billing_address=customer_billing_address,
        tax_processor=TaxProcessor.stripe,
    )
    checkout.net_amount = checkout.amount - checkout.discount_amount
    if analytics_metadata is not None:
        checkout.analytics_metadata = analytics_metadata
    if created_at is not None:
        checkout.created_at = created_at
    if success_url is not None:
        checkout.success_url = success_url
    if return_url is not None:
        checkout.return_url = return_url
    await save_fixture(checkout)
    return checkout


async def create_checkout_link(
    save_fixture: SaveFixture,
    *,
    payment_processor: PaymentProcessor = PaymentProcessor.stripe,
    products: Sequence[Product],
    discount: Discount | None = None,
    client_secret: str | None = None,
    success_url: str | None = None,
    trial_interval: TrialInterval | None = None,
    trial_interval_count: int | None = None,
    trial_payment_setup_required: bool | None = None,
    seats: int | None = None,
    units: int | None = None,
    user_metadata: dict[str, Any] | None = None,
) -> CheckoutLink:
    if user_metadata is None:
        user_metadata = {}
    checkout_link = CheckoutLink(
        payment_processor=payment_processor,
        client_secret=client_secret
        or rstr(
            "CHECKOUT_CLIENT_SECRET",
        ),
        success_url=success_url,
        organization=products[0].organization,
        checkout_link_products=[
            CheckoutLinkProduct(product=p, order=i) for i, p in enumerate(products)
        ],
        discount=discount,
        trial_interval=trial_interval,
        trial_interval_count=trial_interval_count,
        trial_payment_setup_required=trial_payment_setup_required,
        seats=seats,
        units=units,
        user_metadata=user_metadata,
    )
    await save_fixture(checkout_link)
    return checkout_link


@pytest.fixture
async def benefit_organization(
    save_fixture: SaveFixture, organization: Organization
) -> Benefit:
    return await create_benefit(save_fixture, organization=organization)


@pytest.fixture
async def benefit_organization_second(
    save_fixture: SaveFixture, organization: Organization
) -> Benefit:
    return await create_benefit(save_fixture, organization=organization)


@pytest.fixture
async def benefit_organization_third(
    save_fixture: SaveFixture, organization: Organization
) -> Benefit:
    return await create_benefit(save_fixture, organization=organization)


@pytest.fixture
async def benefits(
    benefit_organization: Benefit,
    benefit_organization_second: Benefit,
    benefit_organization_third: Benefit,
) -> list[Benefit]:
    return [
        benefit_organization,
        benefit_organization_second,
        benefit_organization_third,
    ]


@pytest.fixture
async def organization_second_members(
    save_fixture: SaveFixture, organization_second: Organization
) -> list[User]:
    users: list[User] = []
    for _ in range(5):
        user = await create_user(save_fixture)
        user_organization = UserOrganization(
            user=user, organization=organization_second
        )
        await save_fixture(user_organization)
        users.append(user)
    return users


@pytest.fixture
async def customer(
    save_fixture: SaveFixture,
    organization: Organization,
) -> Customer:
    return await create_customer(
        save_fixture,
        organization=organization,
        email=lstr("customer@example.com"),
        stripe_customer_id=lstr("STRIPE_CUSTOMER_ID"),
    )


@pytest.fixture
async def member_second(
    save_fixture: SaveFixture,
    customer: Customer,
    organization: Organization,
) -> Member:
    return await create_member(
        save_fixture,
        customer=customer,
        organization=organization,
        email=lstr("member.second@example.com"),
        role=MemberRole.member,
    )


@pytest.fixture
async def customer_second(
    save_fixture: SaveFixture,
    organization: Organization,
) -> Customer:
    return await create_customer(
        save_fixture,
        organization=organization,
        email=lstr("customer.second@example.com"),
        stripe_customer_id=lstr("STRIPE_CUSTOMER_ID_2"),
    )


@pytest.fixture
async def customer_external_id(
    save_fixture: SaveFixture,
    organization: Organization,
) -> Customer:
    return await create_customer(
        save_fixture,
        organization=organization,
        external_id=lstr("CUSTOMER_EXTERNAL_ID"),
        email=lstr("customer.external_id@example.com"),
        stripe_customer_id=lstr("STRIPE_CUSTOMER_ID_3"),
    )


@pytest.fixture
async def customer_organization_second(
    save_fixture: SaveFixture,
    organization_second: Organization,
) -> Customer:
    return await create_customer(
        save_fixture,
        organization=organization_second,
        email=lstr("customer.organization_second@example.com"),
        stripe_customer_id=lstr("STRIPE_CUSTOMER_ID_4"),
    )


async def create_member(
    save_fixture: SaveFixture,
    *,
    customer: Customer,
    organization: Organization,
    role: MemberRole = MemberRole.member,
    email: str | None = None,
    name: str = "Test Member",
    external_id: str | None = None,
) -> Member:
    """Create a member for testing purposes."""
    member = Member(
        customer_id=customer.id,
        organization_id=organization.id,
        email=email or customer.email,
        name=name,
        role=role,
        external_id=external_id,
    )
    await save_fixture(member)
    # Attach the customer relationship for easy access
    member.customer = customer
    return member


@pytest.fixture
async def member_owner(
    save_fixture: SaveFixture,
    customer: Customer,
    organization: Organization,
) -> Member:
    """Member with owner role."""
    return await create_member(
        save_fixture,
        customer=customer,
        organization=organization,
        role=MemberRole.owner,
        name="Owner Member",
    )


@pytest.fixture
async def member_billing_manager(
    save_fixture: SaveFixture,
    customer: Customer,
    organization: Organization,
) -> Member:
    """Member with billing_manager role."""
    return await create_member(
        save_fixture,
        customer=customer,
        organization=organization,
        role=MemberRole.billing_manager,
        name="Billing Manager Member",
    )


@pytest.fixture
async def member(
    save_fixture: SaveFixture,
    customer: Customer,
    organization: Organization,
) -> Member:
    """Member with regular member role (read-only)."""
    return await create_member(
        save_fixture,
        customer=customer,
        organization=organization,
        role=MemberRole.member,
        name="Regular Member",
    )


@pytest.fixture
async def subscription(
    save_fixture: SaveFixture,
    product: Product,
    customer: Customer,
) -> Subscription:
    return await create_subscription(save_fixture, product=product, customer=customer)


async def create_benefit_grant(
    save_fixture: SaveFixture,
    customer: Customer,
    benefit: Benefit,
    granted: bool | None = None,
    properties: dict[str, Any] | None = None,
    member: Member | None = None,
    **scope: Unpack[BenefitGrantScope],
) -> BenefitGrant:
    grant = BenefitGrant(benefit=benefit, customer=customer, member=member, **scope)
    if granted is not None:
        grant.set_granted() if granted else grant.set_revoked()
    if properties is not None:
        grant.properties = properties
    await save_fixture(grant)
    return grant


async def create_refund(
    save_fixture: SaveFixture,
    order: Order,
    payment: Payment,
    *,
    status: str = "succeeded",
    processor: PaymentProcessor = PaymentProcessor.stripe,
    amount: int = 1000,
    tax_amount: int = 0,
    currency: str = "usd",
    reason: str = "customer_request",
    processor_id: str = "STRIPE_REFUND_ID",
    processor_reason: str = "requested_by_customer",
    processor_balance_transaction_id: str = "STRIPE_BALANCE_TRANSACTION_ID",
    dispute: Dispute | None = None,
    revoke_benefits: bool = False,
) -> Refund:
    refund = Refund(
        status=status,
        reason=reason,
        amount=amount,
        tax_amount=tax_amount,
        currency=currency,
        payment=payment,
        order=order,
        subscription=order.subscription,
        customer=order.customer,
        organization=order.organization,
        dispute=dispute,
        processor=processor,
        processor_id=processor_id,
        processor_reason=processor_reason,
        processor_balance_transaction_id=processor_balance_transaction_id,
        revoke_benefits=revoke_benefits,
    )
    await save_fixture(refund)
    return refund


async def create_payment_transaction(
    save_fixture: SaveFixture,
    *,
    processor: Processor = Processor.stripe,
    currency: str = "usd",
    amount: int = 1000,
    tax_amount: int = 0,
    charge_id: str | None = "STRIPE_CHARGE_ID",
    pledge: Pledge | None = None,
    order: Order | None = None,
    issue_reward: IssueReward | None = None,
    created_at: datetime | None = None,
    presentment_currency: str = "usd",
    presentment_amount: int | None = None,
    exchange_rate: float | None = None,
) -> Transaction:
    transaction = Transaction(
        type=TransactionType.payment,
        account=None,
        processor=processor,
        currency=currency,
        amount=amount,
        tax_amount=tax_amount,
        account_currency=currency,
        account_amount=amount,
        charge_id=charge_id,
        pledge=pledge,
        order=order,
        issue_reward=issue_reward,
        presentment_currency=presentment_currency,
        presentment_amount=amount if presentment_amount is None else presentment_amount,
        exchange_rate=exchange_rate,
        created_at=created_at,
    )
    await save_fixture(transaction)
    return transaction


async def create_refund_transaction(
    save_fixture: SaveFixture,
    *,
    processor: Processor = Processor.stripe,
    amount: int = -1000,
    charge_id: str = "STRIPE_CHARGE_ID",
    refund: Refund | None = None,
    pledge: Pledge | None = None,
    order: Order | None = None,
    issue_reward: IssueReward | None = None,
    created_at: datetime | None = None,
) -> Transaction:
    transaction = Transaction(
        type=TransactionType.refund,
        account=None,
        processor=processor,
        currency="usd",
        amount=amount,
        account_currency="usd",
        account_amount=amount,
        tax_amount=0,
        charge_id=charge_id,
        refund=refund,
        pledge=pledge,
        order=order,
        issue_reward=issue_reward,
        presentment_currency="usd",
        presentment_amount=amount,
        created_at=created_at,
    )
    await save_fixture(transaction)
    return transaction


async def create_dispute_transaction(
    save_fixture: SaveFixture,
    dispute: Dispute,
    *,
    processor: Processor = Processor.stripe,
    currency: str = "usd",
    amount: int = 1000,
    charge_id: str | None = "STRIPE_CHARGE_ID",
    dispute_id: str | None = "STRIPE_DISPUTE_ID",
    pledge: Pledge | None = None,
    order: Order | None = None,
    issue_reward: IssueReward | None = None,
) -> Transaction:
    transaction = Transaction(
        type=TransactionType.dispute,
        processor=processor,
        currency=currency,
        amount=amount,
        account_currency=currency,
        account_amount=amount,
        tax_amount=0,
        charge_id=charge_id,
        dispute=dispute,
        pledge=pledge,
        order=order,
        issue_reward=issue_reward,
        presentment_currency="usd",
        presentment_amount=amount,
    )
    await save_fixture(transaction)
    return transaction


async def create_balance_transaction(
    save_fixture: SaveFixture,
    *,
    account: Account,
    currency: str = "usd",
    amount: int = 1000,
    payment_transaction: Transaction | None = None,
    balance_reversal_transaction: Transaction | None = None,
    payout_transaction: Transaction | None = None,
    created_at: datetime | None = None,
) -> Transaction:
    transaction = Transaction(
        type=TransactionType.balance,
        account=account,
        processor=None,
        currency=currency,
        amount=amount,
        account_currency=currency,
        account_amount=amount,
        tax_amount=0,
        payment_transaction=payment_transaction,
        balance_reversal_transaction=balance_reversal_transaction,
        payout_transaction=payout_transaction,
        created_at=created_at,
    )
    await save_fixture(transaction)
    return transaction


METER_ID = uuid.uuid4()
METER_TEST_EVENT = "TEST_EVENT"


async def create_event(
    save_fixture: SaveFixture,
    *,
    organization: Organization,
    source: EventSource = EventSource.user,
    name: str = METER_TEST_EVENT,
    timestamp: datetime | None = None,
    ingested_at: datetime | None = None,
    customer: Customer | None = None,
    external_customer_id: str | None = None,
    external_id: str | None = None,
    parent_id: uuid.UUID | None = None,
    root_id: uuid.UUID | None = None,
    metadata: dict[str, str | int | bool | float | Any] | None = None,
    event_type: EventType | None = None,
) -> Event:
    event_id = uuid.uuid4()
    if root_id is None:
        root_id = parent_id if parent_id is not None else event_id
    event = Event(
        id=event_id,
        timestamp=timestamp or utc_now(),
        ingested_at=ingested_at or utc_now(),
        source=source,
        name=name,
        customer_id=customer.id if customer else None,
        external_customer_id=external_customer_id,
        external_id=external_id,
        parent_id=parent_id,
        root_id=root_id,
        organization=organization,
        user_metadata=metadata or {},
        event_type_id=event_type.id if event_type else None,
    )
    await save_fixture(event)
    return event


async def create_meter(
    save_fixture: SaveFixture,
    *,
    organization: Organization,
    id: uuid.UUID = METER_ID,
    name: str = "My Meter",
    filter: Filter = Filter(
        conjunction=FilterConjunction.and_,
        clauses=[
            FilterClause(
                property="name", operator=FilterOperator.eq, value=METER_TEST_EVENT
            )
        ],
    ),
    aggregation: Aggregation = CountAggregation(),
    last_billed_event: Event | None = None,
    external_id: str | None = None,
    user_metadata: dict[str, str | int | bool] | None = None,
    is_current: bool = True,
    catalog: Catalog | None = None,
    archived_at: datetime | None = None,
    deleted_at: datetime | None = None,
) -> Meter:
    meter = Meter(
        id=id,
        name=name,
        organization=organization,
        filter=filter,
        aggregation=aggregation,
        last_billed_event=last_billed_event,
        external_id=external_id,
        user_metadata=user_metadata or {},
        is_current=is_current,
        catalog=catalog,
        archived_at=archived_at,
        deleted_at=deleted_at,
    )
    await save_fixture(meter)
    return meter


@pytest.fixture
async def meter(save_fixture: SaveFixture, organization: Organization) -> Meter:
    return await create_meter(save_fixture, organization=organization)


async def create_reducer(
    save_fixture: SaveFixture,
    *,
    organization: Organization,
    meters: Sequence[Meter],
    kind: ReducerKind = ReducerKind.usage,
) -> Reducer:
    """Create a reducer with the filter and aggregation of the first meter,
    used by all the given meters."""
    meter = meters[0]
    reducer = Reducer(
        organization=organization,
        filter=meter.filter,
        aggregation=meter.aggregation,
        kind=kind,
    )
    await save_fixture(reducer)
    for m in meters:
        await save_fixture(MeterReducer(meter=m, reducer=reducer))
    return reducer


async def create_reducer_bucket(
    save_fixture: SaveFixture,
    *,
    reducer: Reducer,
    bucket_start: datetime,
    bucket_end: datetime | None = None,
    customer: Customer | None = None,
    external_customer_id: str | None = None,
    generation: int = 1,
    count: int = 1,
    sum: Decimal = Decimal(0),
    min: Decimal | None = None,
    max: Decimal | None = None,
    hashes: list[uuid.UUID] | None = None,
    last: Any = None,
    last_at: datetime | None = None,
) -> ReducerBucket:
    bucket = ReducerBucket(
        organization_id=reducer.organization_id,
        reducer=reducer,
        customer=customer,
        external_customer_id=external_customer_id,
        bucket_start=bucket_start,
        bucket_end=bucket_end or bucket_start + REDUCER_BUCKET_SIZE,
        generation=generation,
        count=count,
        sum=sum,
        min=min,
        max=max,
        hashes=hashes,
        last=last,
        last_at=last_at,
    )
    await save_fixture(bucket)
    return bucket


async def create_notification_recipient(
    save_fixture: SaveFixture,
    *,
    user: User,
    expo_push_token: str,
    platform: NotificationRecipientPlatform = NotificationRecipientPlatform.ios,
) -> NotificationRecipient:
    notification_recipient = NotificationRecipient(
        platform=platform,
        expo_push_token=expo_push_token,
        user_id=user.id,
    )
    await save_fixture(notification_recipient)
    return notification_recipient


async def create_payout(
    save_fixture: SaveFixture,
    *,
    payout_account: PayoutAccount,
    account: Account,
    transaction: Transaction | None = None,
    amount: int = 1000,
    fees_amount: int = 0,
    currency: str = "usd",
    account_currency: str = "usd",
    account_amount: int = 1000,
    created_at: datetime | None = None,
    invoice_number: str | None = None,
    status: PayoutStatus = PayoutStatus.succeeded,
    attempts: list[PayoutAttemptStatus] | None = None,
) -> Payout:
    if attempts is None:
        match status:
            case PayoutStatus.pending | PayoutStatus.held:
                attempts = []
            case PayoutStatus.in_transit:
                attempts = [PayoutAttemptStatus.in_transit]
            case PayoutStatus.succeeded:
                attempts = [PayoutAttemptStatus.succeeded]
            case PayoutStatus.failed | PayoutStatus.canceled:
                attempts = [PayoutAttemptStatus.failed]

    payout = Payout(
        created_at=created_at,
        account=account,
        payout_account=payout_account,
        status=PayoutStatus(attempts[-1]) if attempts else status,
        processor=payout_account.type,
        currency=currency,
        amount=amount,
        fees_amount=fees_amount,
        account_currency=account_currency,
        account_amount=account_amount,
        transactions=[transaction] if transaction else [],
        invoice_number=invoice_number or rstr("POLAR-"),
        attempts=[
            PayoutAttempt(
                processor_id=rstr("PAYOUT_ATTEMPT_PROCESSOR_ID"),
                processor=payout_account.type,
                status=status,
                amount=amount,
                currency=currency,
                failed_reason=None,
            )
            for status in attempts
        ],
    )
    await save_fixture(payout)

    return payout


async def create_payout_account(
    save_fixture: SaveFixture,
    organization: Organization,
    user: User,
    *,
    type: PayoutAccountType = PayoutAccountType.stripe,
    stripe_id: str | None = "STRIPE_ID",
    country: str = "US",
    currency: str = "usd",
    is_payouts_enabled: bool = True,
) -> PayoutAccount:
    payout_account = PayoutAccount(
        type=type,
        admin=user,
        stripe_id=stripe_id,
        country=country,
        currency=currency,
        is_details_submitted=True,
        is_charges_enabled=True,
        is_payouts_enabled=is_payouts_enabled,
    )
    await save_fixture(payout_account)
    organization.payout_account = payout_account
    await save_fixture(organization)
    return payout_account


@pytest.fixture
async def stripe_payout_account(
    save_fixture: SaveFixture,
    organization: Organization,
    user: User,
) -> PayoutAccount:
    return await create_payout_account(
        save_fixture,
        organization,
        user,
        type=PayoutAccountType.stripe,
        stripe_id=rstr("STRIPE_ID"),
        country="US",
        currency="usd",
        is_payouts_enabled=True,
    )


async def create_payment(
    save_fixture: SaveFixture,
    organization: Organization,
    *,
    processor: PaymentProcessor = PaymentProcessor.stripe,
    status: PaymentStatus = PaymentStatus.succeeded,
    amount: int = 1000,
    currency: str = "usd",
    method: str = "card",
    method_metadata: dict[str, Any] | None = None,
    customer_email: str | None = "customer@example.com",
    processor_id: str | None = None,
    decline_reason: str | None = None,
    decline_message: str | None = None,
    risk_level: str | None = None,
    risk_score: int | None = None,
    trigger: PaymentTrigger | None = None,
    checkout: Checkout | None = None,
    order: Order | None = None,
    created_at: datetime | None = None,
) -> Payment:
    if method_metadata is None:
        method_metadata = {}
    payment = Payment(
        created_at=created_at or utc_now(),
        processor=processor,
        status=status,
        amount=amount,
        currency=currency,
        method=method,
        method_metadata=method_metadata,
        customer_email=customer_email,
        processor_id=processor_id or rstr("PAYMENT_PROCESSOR_ID"),
        decline_reason=decline_reason,
        decline_message=decline_message,
        risk_level=risk_level,
        risk_score=risk_score,
        trigger=trigger,
        organization=organization,
        checkout=checkout,
        order=order,
    )
    await save_fixture(payment)
    return payment


@pytest.fixture
async def payment(save_fixture: SaveFixture, organization: Organization) -> Payment:
    return await create_payment(save_fixture, organization)


async def create_payment_method(
    save_fixture: SaveFixture,
    customer: Customer,
    *,
    processor: PaymentProcessor = PaymentProcessor.stripe,
    processor_id: str | None = None,
    type: str = "card",
    method_metadata: dict[str, Any] | None = None,
) -> PaymentMethod:
    if method_metadata is None:
        method_metadata = {}
    payment_method = PaymentMethod(
        processor=processor,
        processor_id=processor_id or rstr("PAYMENT_METHOD_PROCESSOR_ID"),
        type=type,
        method_metadata=method_metadata,
        customer=customer,
    )
    await save_fixture(payment_method)
    return payment_method


@pytest.fixture
async def payment_method(
    save_fixture: SaveFixture, customer: Customer
) -> PaymentMethod:
    return await create_payment_method(save_fixture, customer)


async def create_billing_entry(
    save_fixture: SaveFixture,
    *,
    type: BillingEntryType,
    customer: Customer,
    product_price: ProductPrice,
    event: Event | None = None,
    start_timestamp: datetime | None = None,
    end_timestamp: datetime | None = None,
    direction: BillingEntryDirection = BillingEntryDirection.debit,
    amount: int | None = None,
    discount_amount: int | None = None,
    currency: str | None = None,
    subscription: Subscription | None = None,
    order_item: OrderItem | None = None,
) -> BillingEntry:
    if event is None:
        event = await create_event(
            save_fixture,
            organization=customer.organization,
            name="Billing Entry",
            customer=customer,
        )

    if type == BillingEntryType.cycle and subscription is not None:
        start_timestamp = start_timestamp or subscription.current_period_start
        end_timestamp = end_timestamp or subscription.current_period_end
    else:
        start_timestamp = start_timestamp or event.timestamp
        end_timestamp = end_timestamp or event.timestamp

    billing_entry = BillingEntry(
        start_timestamp=start_timestamp,
        end_timestamp=end_timestamp,
        type=type,
        direction=direction,
        amount=amount,
        discount_amount=discount_amount,
        currency=currency,
        customer=customer,
        product_price=product_price,
        subscription=subscription,
        event=event,
        order_item=order_item,
    )
    await save_fixture(billing_entry)
    return billing_entry


def get_seat_invitation_token(seat_id: uuid.UUID) -> str:
    return f"seat_invitation_{seat_id}"


async def create_customer_seat(
    save_fixture: SaveFixture,
    *,
    subscription: Subscription | None = None,
    order: Order | None = None,
    status: SeatStatus = SeatStatus.pending,
    customer: Customer | None = None,
    invitation_token: str | None = None,
    metadata: dict[str, Any] | None = None,
    claimed_at: datetime | None = None,
    revoked_at: datetime | None = None,
    member: Member | None = None,
    email: str | None = None,
) -> CustomerSeat:
    if subscription is None and order is None:
        raise ValueError("Either subscription or order must be provided")
    if subscription is not None and order is not None:
        raise ValueError("Only one of subscription or order can be provided")

    id = CustomerSeat.generate_id()
    if invitation_token is None and status == SeatStatus.pending:
        invitation_token = get_seat_invitation_token(id)

    seat = CustomerSeat(
        id=id,
        status=status,
        customer_id=customer.id if customer else None,
        invitation_token_hash=(
            get_token_hash(invitation_token) if invitation_token is not None else None
        ),
        claimed_at=claimed_at,
        revoked_at=revoked_at,
        seat_metadata=metadata or {},
        member=member,
        email=email,
        subscription=subscription,
        order=order,
    )
    await save_fixture(seat)
    return seat


async def create_subscription_with_seats(
    save_fixture: SaveFixture,
    *,
    product: Product,
    customer: Customer,
    seats: int = 5,
    **kwargs: Any,
) -> Subscription:
    is_seat_based = any(
        price.amount_type == ProductPriceAmountType.seat_based
        for price in product.all_prices
    )
    assert is_seat_based, "Product must be seat-based"
    # Default to active status if not specified, so subscription is billable
    if "status" not in kwargs:
        kwargs["status"] = SubscriptionStatus.active
    if "started_at" not in kwargs:
        kwargs["started_at"] = utc_now()
    subscription = await create_subscription(
        save_fixture, product=product, customer=customer, seats=seats, **kwargs
    )
    return subscription


async def create_subscription_with_units(
    save_fixture: SaveFixture,
    *,
    product: Product,
    customer: Customer,
    units: int = 5,
    **kwargs: Any,
) -> Subscription:
    is_unit_based = any(
        price.amount_type == ProductPriceAmountType.unit_based
        for price in product.all_prices
    )
    assert is_unit_based, "Product must be unit-based"
    if "status" not in kwargs:
        kwargs["status"] = SubscriptionStatus.active
    if "started_at" not in kwargs:
        kwargs["started_at"] = utc_now()
    subscription = await create_subscription(
        save_fixture, product=product, customer=customer, units=units, **kwargs
    )
    return subscription


async def create_wallet(
    save_fixture: SaveFixture,
    *,
    customer: Customer,
    type: WalletType,
    currency: str = "usd",
) -> Wallet:
    wallet = Wallet(
        type=type,
        customer=customer,
        currency=currency,
    )
    await save_fixture(wallet)
    return wallet


async def create_wallet_transaction(
    save_fixture: SaveFixture,
    *,
    wallet: Wallet,
    amount: int,
    tax_amount: int = 0,
    tax_breakdown: list[TaxBreakdownItem] | None = None,
    tax_calculation_processor_id: str | None = None,
) -> WalletTransaction:
    wallet_transaction = WalletTransaction(
        wallet=wallet,
        amount=amount,
        currency=wallet.currency,
        tax_amount=tax_amount,
        tax_processor=TaxProcessor.stripe,
        tax_calculation_processor_id=tax_calculation_processor_id,
        tax_breakdown=tax_breakdown,
    )
    await save_fixture(wallet_transaction)
    return wallet_transaction


async def create_wallet_billing(
    save_fixture: SaveFixture,
    *,
    customer: Customer,
    currency: str = "usd",
    initial_balance: int = 0,
) -> Wallet:
    wallet = await create_wallet(
        save_fixture,
        type=WalletType.billing,
        currency=currency,
        customer=customer,
    )
    if initial_balance != 0:
        await create_wallet_transaction(
            save_fixture,
            wallet=wallet,
            amount=initial_balance,
        )

    return wallet


async def create_trial_redemption(
    save_fixture: SaveFixture,
    *,
    customer: Customer,
    customer_email: str,
    product: Product | None = None,
    payment_method_fingerprint: str | None = None,
) -> TrialRedemption:
    trial_redemption = TrialRedemption(
        customer_email=customer_email,
        payment_method_fingerprint=payment_method_fingerprint,
        customer=customer,
        product=product,
    )
    await save_fixture(trial_redemption)
    return trial_redemption


async def create_event_type(
    save_fixture: SaveFixture,
    *,
    organization: Organization,
    name: str = "test.event",
    label: str = "Test Event",
) -> EventType:
    event_type = EventType(
        name=name,
        label=label,
        organization_id=organization.id,
    )
    await save_fixture(event_type)
    return event_type


@pytest.fixture
async def event_type(
    save_fixture: SaveFixture,
    organization: Organization,
) -> EventType:
    return await create_event_type(save_fixture, organization=organization)


async def webhook_endpoint_secret(secret: str) -> dict[str, Any]:
    id = WebhookEndpoint.generate_id()
    return {
        "id": id,
        "secret_encrypted": await WebhookEndpoint.encrypt_secret(id, secret),
    }


async def create_webhook_endpoint(
    save_fixture: SaveFixture,
    *,
    organization: Organization,
    events: list[WebhookEventType] | None = None,
) -> WebhookEndpoint:
    webhook_endpoint = WebhookEndpoint(
        url="https://example.com/webhook",
        format=WebhookFormat.raw,
        **await webhook_endpoint_secret("SECRET"),
        events=events or list(WebhookEventType),
        organization=organization,
    )
    await save_fixture(webhook_endpoint)
    return webhook_endpoint


async def create_dispute(
    save_fixture: SaveFixture,
    order: Order,
    payment: Payment,
    *,
    status: DisputeStatus = DisputeStatus.needs_response,
    amount: int = 1000,
    tax_amount: int = 0,
    currency: str = "usd",
    payment_processor: PaymentProcessor | None = PaymentProcessor.stripe,
    payment_processor_id: str | None = "STRIPE_DISPUTE_ID",
    alert_processor: DisputeAlertProcessor | None = None,
    alert_processor_id: str | None = None,
    evidence_due_by: datetime | None = None,
    past_due: bool = False,
) -> Dispute:
    dispute = Dispute(
        status=status,
        amount=amount,
        tax_amount=tax_amount,
        currency=currency,
        payment_processor=payment_processor,
        payment_processor_id=payment_processor_id,
        dispute_alert_processor=alert_processor,
        dispute_alert_processor_id=alert_processor_id,
        evidence_due_by=evidence_due_by,
        past_due=past_due,
        order=order,
        payment=payment,
    )
    await save_fixture(dispute)
    return dispute


async def create_organization_review(
    save_fixture: SaveFixture,
    organization: Organization,
    *,
    verdict: OrganizationReview.Verdict = OrganizationReview.Verdict.FAIL,
    risk_score: float = 90.0,
    violated_sections: list[str] | None = None,
    reason: str = "denied",
    model_used: str = "test",
    appeal_submitted_at: datetime | None = None,
    appeal_reason: str | None = None,
    appeal_reviewed_at: datetime | None = None,
    appeal_decision: OrganizationReview.AppealDecision | None = None,
) -> OrganizationReview:
    review = OrganizationReview(
        organization_id=organization.id,
        verdict=verdict,
        risk_score=risk_score,
        violated_sections=violated_sections if violated_sections is not None else [],
        reason=reason,
        model_used=model_used,
        appeal_submitted_at=appeal_submitted_at,
        appeal_reason=appeal_reason,
        appeal_reviewed_at=appeal_reviewed_at,
        appeal_decision=appeal_decision,
    )
    await save_fixture(review)
    return review


async def _open_case(save_fixture: SaveFixture, case: SupportCase) -> None:
    """Emit the ``opened`` lifecycle event every persisted case carries in
    production (a case is never without one)."""
    await save_fixture(
        SupportCaseMessage(
            case=case,
            type=SupportCaseMessageType.opened,
            author_kind=SupportCaseMessageAuthorKind.system,
            audience=[],
        )
    )


async def create_appeal_case(
    save_fixture: SaveFixture,
    organization: Organization,
    *,
    review: OrganizationReview | None = None,
    opened: bool = True,
) -> ReviewAppealSupportCase:
    if review is None:
        review = await create_organization_review(save_fixture, organization)
    case = ReviewAppealSupportCase(
        organization_review=review, organization=organization
    )
    await save_fixture(case)
    if opened:
        await _open_case(save_fixture, case)
    return case


async def create_dispute_case(
    save_fixture: SaveFixture,
    organization: Organization,
    customer: Customer,
    product: Product,
    *,
    opened: bool = True,
    dispute_status: DisputeStatus = DisputeStatus.needs_response,
    payment_processor_id: str | None = "STRIPE_DISPUTE_ID",
    evidence_due_by: datetime | None = None,
    past_due: bool = False,
    amount: int = 1000,
) -> DisputeSupportCase:
    order = await create_order(save_fixture, customer=customer, product=product)
    payment = await create_payment(save_fixture, organization, order=order)
    dispute = await create_dispute(
        save_fixture,
        order,
        payment,
        status=dispute_status,
        payment_processor_id=payment_processor_id,
        evidence_due_by=evidence_due_by,
        past_due=past_due,
        amount=amount,
    )
    case = DisputeSupportCase(dispute=dispute, organization=organization)
    await save_fixture(case)
    if opened:
        await _open_case(save_fixture, case)
    return case


async def create_support_case_attachment_file(
    save_fixture: SaveFixture,
    organization: Organization,
    *,
    name: str = "evidence.pdf",
    service: FileServiceTypes = FileServiceTypes.support_case_attachment,
    is_uploaded: bool = True,
) -> File:
    file = File(
        organization=organization,
        name=name,
        path=f"support_case_attachment/{name}",
        mime_type="application/pdf",
        size=1234,
        service=service,
        is_uploaded=is_uploaded,
        is_enabled=True,
    )
    await save_fixture(file)
    return file


async def create_email_log(
    save_fixture: SaveFixture,
    *,
    created_at: datetime,
    status: EmailLogStatus = EmailLogStatus.sent,
    error: str | None = None,
) -> EmailLog:
    email_log = EmailLog(
        created_at=created_at,
        status=status,
        error=error,
        processor=EmailSender.resend,
        to_email_addr="customer@example.com",
        from_email_addr="acme@polar.sh",
        from_name="Acme",
        subject="Receipt",
        email_props={},
    )
    await save_fixture(email_log)
    return email_log
