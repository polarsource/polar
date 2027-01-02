import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest.mock import ANY, AsyncMock, MagicMock, call

import pytest
import stripe as stripe_lib
from polar_currency import PresentmentCurrency
from pydantic import HttpUrl, TypeAdapter, ValidationError
from pytest_mock import MockerFixture
from sqlalchemy import inspect as orm_inspect
from sqlalchemy.orm import joinedload

from polar.auth.models import Anonymous, AuthSubject
from polar.checkout import legacy_schemas
from polar.checkout.guard import has_product_checkout
from polar.checkout.repository import CheckoutRepository
from polar.checkout.schemas import (
    CheckoutConfirm,
    CheckoutConfirmSharedPaymentToken,
    CheckoutConfirmStripe,
    CheckoutPriceCreate,
    CheckoutProductCreate,
    CheckoutProductsCreate,
    CheckoutPublic,
    CheckoutUpdate,
    CheckoutUpdatePublic,
)
from polar.checkout.service import (
    AlreadyActiveSubscriptionError,
    CheckoutCustomerDeleted,
    CheckoutCustomerExternalIdMismatch,
    DiscountRedemptionLimitReached,
    EmbedHostNotAllowed,
    ExpiredCheckoutError,
    NotConfirmedCheckout,
    NotOpenCheckout,
    PaymentError,
    SharedPaymentTokenError,
    TrialAlreadyRedeemed,
)
from polar.checkout.service import checkout as checkout_service
from polar.config import Environment, settings
from polar.customer_seat.service import SeatService
from polar.customer_session.service import customer_session as customer_session_service
from polar.discount.repository import DiscountRedemptionRepository
from polar.discount.service import discount as discount_service
from polar.enums import (
    PaymentProcessor,
    SubscriptionRecurringInterval,
    TaxBehavior,
    TaxProcessor,
)
from polar.event.system import SystemEvent
from polar.exceptions import NotPermitted, PaymentNotReady, PolarRequestValidationError
from polar.integrations.stripe.service import StripeService
from polar.kit.address import Address, AddressInput, CountryAlpha2
from polar.kit.trial import TrialInterval
from polar.kit.utils import utc_now
from polar.kit.versioning import api_version_context
from polar.mcp_event.service import CallbackEndpointError
from polar.models import (
    Account,
    Checkout,
    CheckoutProduct,
    Customer,
    CustomerMeter,
    Discount,
    DiscountRedemption,
    Meter,
    Organization,
    Payment,
    PayoutAccount,
    Product,
    User,
    UserOrganization,
)
from polar.models.checkout import BillingAddressFieldMode, CheckoutStatus
from polar.models.custom_field import CustomFieldType
from polar.models.customer import CustomerType
from polar.models.customer_seat import SeatStatus
from polar.models.discount import DiscountDuration, DiscountType
from polar.models.member import MemberRole
from polar.models.order import OrderBillingReasonInternal, OrderStatus
from polar.models.organization import (
    OrganizationStatus,
)
from polar.models.product_price import (
    ProductPriceAmountType,
    ProductPriceCustom,
    ProductPriceFixed,
    ProductPriceSeatUnit,
    ProductPriceSource,
    ProductPriceUnit,
)
from polar.models.subscription import SubscriptionStatus
from polar.models.user import IdentityVerificationStatus
from polar.models.webhook_endpoint import WebhookEventType
from polar.order.service import OrderService
from polar.payment_method.repository import PaymentMethodRepository
from polar.postgres import AsyncSession
from polar.product.guard import (
    is_fixed_price,
    is_metered_price,
    is_seat_price,
)
from polar.product.price_set import PriceSet
from polar.product.schemas import (
    ProductPriceFixedCreate,
    ProductPriceMeteredUnitCreate,
    ProductPriceSeatBasedCreate,
)
from polar.product.tiers import Tiers, TiersInput, TierType
from polar.subscription.service import SubscriptionService
from polar.tax.calculation import (
    InvalidTaxIDError,
    TaxabilityReason,
    TaxCalculationLogicalError,
    TaxCalculationService,
)
from polar.tax.tax_id import TaxIDFormat
from polar.trial_redemption.repository import TrialRedemptionRepository
from polar.version import VERSIONS
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.events import get_all_by_name
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_checkout,
    create_checkout_link,
    create_custom_field,
    create_customer,
    create_customer_seat,
    create_discount,
    create_discount_redemption,
    create_member,
    create_meter,
    create_order,
    create_payment,
    create_product,
    create_product_fixed_and_seat,
    create_product_price_fixed,
    create_product_price_seat_unit,
    create_product_unit_based,
    create_subscription,
    create_trial_redemption,
)

AGENT_CALLBACK_URL = "https://agent.example.com/polar/spt"
AGENT_CALLBACK_SECRET = "whsec_" + "a" * 32
# The Ed25519 test key pair of RFC 8037.
AGENT_PUBLIC_KEY = (
    '{"kty":"OKP","crv":"Ed25519","x":"11qYAYKxCrfVS_7TyWQHOg7hcvPapiMlrwIaaPcHURo"}'
)
MINIMUM_AMOUNT = 2500
PRESET_AMOUNT = 5000


@pytest.fixture(autouse=True)
def stripe_service_mock(mocker: MockerFixture) -> MagicMock:
    mock = MagicMock(spec=StripeService)
    mock.get_confirmation_token.return_value = SimpleNamespace(
        payment_method_preview=None
    )
    mocker.patch("polar.checkout.service.stripe_service", new=mock)
    return mock


@pytest.fixture(autouse=True)
def subscription_service_mock(mocker: MockerFixture) -> MagicMock:
    mock = MagicMock(spec=SubscriptionService)
    mocker.patch("polar.checkout.service.subscription_service", new=mock)
    return mock


@pytest.fixture(autouse=True)
def order_service_mock(mocker: MockerFixture) -> MagicMock:
    mock = MagicMock(spec=OrderService)
    mocker.patch("polar.checkout.service.order_service", new=mock)
    return mock


@pytest.fixture(autouse=True)
def seat_service_mock(mocker: MockerFixture) -> MagicMock:
    mock = MagicMock(spec=SeatService)
    mocker.patch("polar.checkout.service.seat_service", new=mock)
    return mock


@pytest.fixture(autouse=True)
def calculate_tax_mock(mocker: MockerFixture) -> AsyncMock:
    mock = mocker.patch(
        "polar.checkout.service.tax_calculation_service", spec=TaxCalculationService
    )
    mock.calculate.return_value = (
        {
            "processor_id": "TAX_PROCESSOR_ID",
            "amount": 0,
            "tax_behavior": TaxBehavior.exclusive,
            "tax_breakdown": [
                {
                    "rate_type": "percentage",
                    "rate": 0.2,
                    "display_name": "Tax",
                    "country": "US",
                    "state": None,
                    "subdivision": None,
                    "amount": 0,
                    "taxability_reason": TaxabilityReason.standard_rated,
                }
            ],
        },
        TaxProcessor.numeral,
    )
    return mock.calculate


@pytest.fixture
def product_parametrization_helper(request: pytest.FixtureRequest) -> Product:
    return request.getfixturevalue(request.param)


@pytest.fixture
async def checkout_one_time_fixed(
    save_fixture: SaveFixture, product_one_time: Product
) -> Checkout:
    return await create_checkout(save_fixture, products=[product_one_time])


@pytest.fixture
async def checkout_one_time_custom(
    save_fixture: SaveFixture, product_one_time_custom_price: Product
) -> Checkout:
    return await create_checkout(save_fixture, products=[product_one_time_custom_price])


@pytest.fixture
async def checkout_one_time_free(
    save_fixture: SaveFixture, product_one_time_free_price: Product
) -> Checkout:
    return await create_checkout(save_fixture, products=[product_one_time_free_price])


@pytest.fixture
async def checkout_recurring_fixed(
    save_fixture: SaveFixture, product: Product
) -> Checkout:
    return await create_checkout(save_fixture, products=[product])


@pytest.fixture
async def checkout_recurring_free(
    save_fixture: SaveFixture, product_recurring_free_price: Product
) -> Checkout:
    return await create_checkout(save_fixture, products=[product_recurring_free_price])


@pytest.fixture
async def checkout_confirmed_one_time(
    save_fixture: SaveFixture, product_one_time: Product
) -> Checkout:
    return await create_checkout(
        save_fixture, products=[product_one_time], status=CheckoutStatus.confirmed
    )


@pytest.fixture
async def checkout_confirmed_recurring(
    save_fixture: SaveFixture, product: Product
) -> Checkout:
    return await create_checkout(
        save_fixture, products=[product], status=CheckoutStatus.confirmed
    )


@pytest.fixture
async def checkout_confirmed_recurring_upgrade(
    save_fixture: SaveFixture,
    product: Product,
    product_recurring_free_price: Product,
    customer: Customer,
) -> Checkout:
    subscription = await create_subscription(
        save_fixture, product=product_recurring_free_price, customer=customer
    )
    return await create_checkout(
        save_fixture,
        products=[product],
        status=CheckoutStatus.confirmed,
        subscription=subscription,
    )


@pytest.fixture
async def checkout_discount_percentage_100(
    save_fixture: SaveFixture, product: Product, discount_percentage_100: Discount
) -> Checkout:
    return await create_checkout(
        save_fixture,
        products=[product],
        status=CheckoutStatus.open,
        discount=discount_percentage_100,
    )


@pytest.fixture
async def checkout_discount_percentage_100_forever(
    save_fixture: SaveFixture,
    product: Product,
    discount_percentage_100_forever: Discount,
) -> Checkout:
    return await create_checkout(
        save_fixture,
        products=[product],
        status=CheckoutStatus.open,
        discount=discount_percentage_100_forever,
    )


@pytest.fixture
async def product_custom_fields(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    text_field = await create_custom_field(
        save_fixture, type=CustomFieldType.text, slug="text", organization=organization
    )
    select_field = await create_custom_field(
        save_fixture,
        type=CustomFieldType.select,
        slug="select",
        organization=organization,
        properties={
            "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}],
        },
    )
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        attached_custom_fields=[(text_field, False), (select_field, True)],
    )


@pytest.fixture
async def checkout_custom_fields(
    save_fixture: SaveFixture, product_custom_fields: Product
) -> Checkout:
    return await create_checkout(save_fixture, products=[product_custom_fields])


@pytest.fixture
async def checkout_ad_hoc_prices(
    save_fixture: SaveFixture, product_one_time: Product
) -> Checkout:
    checkout = await create_checkout(save_fixture, products=[product_one_time])
    ad_hoc_price = ProductPriceFixed(
        price_amount=4200,
        price_currency="usd",
        product=product_one_time,
        source=ProductPriceSource.ad_hoc,
    )
    checkout.checkout_products[0].ad_hoc_prices.append(ad_hoc_price)
    await save_fixture(checkout)
    checkout.product_price = ad_hoc_price
    checkout.amount = 4200
    checkout.net_amount = 4200
    await save_fixture(checkout)
    return checkout


@pytest.fixture
async def checkout_discount_fixed(
    save_fixture: SaveFixture, product: Product, discount_fixed_once: Discount
) -> Checkout:
    return await create_checkout(
        save_fixture, products=[product], discount=discount_fixed_once
    )


@pytest.fixture
async def checkout_metered(
    save_fixture: SaveFixture, product_recurring_fixed_and_metered: Product
) -> Checkout:
    return await create_checkout(
        save_fixture, products=[product_recurring_fixed_and_metered]
    )


@pytest.fixture
def checkout_parametrization_helper(request: pytest.FixtureRequest) -> Checkout:
    return request.getfixturevalue(request.param)


@pytest.fixture
async def product_tax_not_applicable(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        is_tax_applicable=False,
    )


@pytest.fixture
async def checkout_tax_not_applicable(
    save_fixture: SaveFixture, product_tax_not_applicable: Product
) -> Checkout:
    return await create_checkout(save_fixture, products=[product_tax_not_applicable])


@pytest.fixture
async def product_custom_price_minimum(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=None,
        prices=[(MINIMUM_AMOUNT, None, None, "usd")],
    )


@pytest.fixture
async def product_custom_price_preset(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=None,
        prices=[(MINIMUM_AMOUNT, None, PRESET_AMOUNT, "usd")],
    )


@pytest.fixture
async def product_seat_based(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[("seat", 1000, "usd")],
    )


@pytest.fixture
async def product_one_time_seat_based(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=None,
        prices=[("seat", 1000, "usd")],
    )


@pytest.fixture
async def checkout_seat_based(
    save_fixture: SaveFixture, product_seat_based: Product
) -> Checkout:
    return await create_checkout(save_fixture, products=[product_seat_based], seats=5)


@pytest.fixture
async def product_fixed_seat(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    """$999 base + $20/seat, billed `fixed + seat_charge`."""
    return await create_product_fixed_and_seat(
        save_fixture,
        organization=organization,
        fixed_amount=99900,
        price_per_seat=2000,
    )


@pytest.fixture
async def product_unit_based(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    """$29/unit flat, monthly."""
    return await create_product_unit_based(
        save_fixture, organization=organization, price_per_unit=2900
    )


@pytest.fixture
async def product_unit_based_with_min(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    """$29/unit flat, monthly, minimum 5 units, capped at 100."""
    return await create_product_unit_based(
        save_fixture,
        organization=organization,
        minimum_units=5,
        tiers=Tiers.model_validate(
            {
                "type": TierType.volume,
                "tiers": [{"bound": 100, "unit_amount": "2900"}],
            }
        ),
    )


@pytest.fixture
async def product_unit_based_with_max(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    """$29/unit flat, monthly, maximum 10 units."""
    return await create_product_unit_based(
        save_fixture,
        organization=organization,
        tiers=Tiers.model_validate(
            {
                "type": TierType.volume,
                "tiers": [{"bound": 10, "unit_amount": "2900"}],
            }
        ),
    )


@pytest.fixture
async def product_seat_based_with_min(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    """Product with seat-based pricing requiring minimum 3 seats."""
    product = await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[],
    )
    price = await create_product_price_seat_unit(
        save_fixture, product=product, price_per_seat=1000, minimum_seats=3
    )
    product.prices = [price]
    return product


@pytest.fixture
async def product_seat_based_with_max(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    """Product with seat-based pricing with maximum 10 seats."""
    product = await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[],
    )
    price = await create_product_price_seat_unit(
        save_fixture, product=product, price_per_seat=1000, maximum_seats=10
    )
    product.prices = [price]
    return product


@pytest.fixture
async def product_seat_based_with_min_max(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    """Product with seat-based pricing requiring 2-20 seats."""
    product = await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[],
    )
    price = await create_product_price_seat_unit(
        save_fixture,
        product=product,
        price_per_seat=1000,
        minimum_seats=2,
        maximum_seats=20,
    )
    product.prices = [price]
    return product


@pytest.fixture
async def pro_versions(
    save_fixture: SaveFixture, organization: Organization, customer: Customer
) -> tuple[Product, Product]:
    """`pro` on a previous and the current meter version, with the customer on
    the previous one."""
    organization.feature_settings = {
        **organization.feature_settings,
        "config_as_code_enabled": True,
    }
    previous, current = [
        await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="ai_credits",
            is_current=is_current,
        )
        for is_current in (False, True)
    ]
    pro_v1, pro_v2 = [
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
            is_current=meter.is_current,
            is_archived=not meter.is_current,
            prices=[(amount, "usd"), (meter, Decimal(100), None, "usd")],
        )
        for meter, amount in ((previous, 1000), (current, 1500))
    ]
    await save_fixture(CustomerMeter(customer=customer, meter=previous))
    return pro_v1, pro_v2


@pytest.mark.anyio
class TestCreate:
    @pytest.mark.auth
    async def test_not_existing_price(
        self, session: AsyncSession, auth_subject: AuthSubject[User]
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutPriceCreate(
                    product_price_id=uuid.uuid4(),
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user_second"),
        AuthSubjectFixture(subject="organization_second"),
    )
    async def test_not_writable_price(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product_one_time: Product,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutPriceCreate(
                    product_price_id=product_one_time.prices[0].id,
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_archived_price(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time: Product,
    ) -> None:
        price = await create_product_price_fixed(
            save_fixture,
            product=product_one_time,
            is_archived=True,
        )
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutPriceCreate(product_price_id=price.id),
                auth_subject,
            )

    @pytest.mark.parametrize(
        ("field", "value"), [("is_archived", True), ("is_current", False)]
    )
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_archived_product(
        self,
        field: str,
        value: bool,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time: Product,
    ) -> None:
        setattr(product_one_time, field, value)
        await save_fixture(product_one_time)
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutPriceCreate(
                    product_price_id=product_one_time.prices[0].id,
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_price_of_composed_product(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_fixed_seat: Product,
    ) -> None:
        for price in product_fixed_seat.prices:
            with pytest.raises(PolarRequestValidationError):
                await checkout_service.create(
                    session,
                    CheckoutPriceCreate(product_price_id=price.id),
                    auth_subject,
                )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    @pytest.mark.parametrize("amount", [500, 10000])
    async def test_amount_invalid_limits(
        self,
        amount: int,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time_custom_price: Product,
    ) -> None:
        price = product_one_time_custom_price.prices[0]
        assert isinstance(price, ProductPriceCustom)
        price.minimum_amount = 1000
        price.maximum_amount = 5000
        await save_fixture(price)

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutPriceCreate(
                    product_price_id=product_one_time_custom_price.prices[0].id,
                    amount=amount,
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    @pytest.mark.parametrize(
        "payload",
        [
            {"customer_tax_id": "123"},
            {"customer_billing_address": {"country": "FR"}, "customer_tax_id": "123"},
        ],
    )
    async def test_invalid_tax_id(
        self,
        payload: dict[str, Any],
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time: Product,
    ) -> None:
        price = product_one_time.prices[0]
        assert isinstance(price, ProductPriceFixed)

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutPriceCreate.model_validate(
                    {
                        "payment_processor": PaymentProcessor.stripe,
                        "product_price_id": price.id,
                        **payload,
                    }
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_invalid_not_existing_subscription(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        price = product.prices[0]
        assert isinstance(price, ProductPriceFixed)

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutPriceCreate(
                    product_price_id=price.id,
                    subscription_id=uuid.uuid4(),
                    metadata={"key": "value"},
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_invalid_not_existing_discount(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        price = product.prices[0]
        assert isinstance(price, ProductPriceFixed)

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutPriceCreate(
                    product_price_id=price.id,
                    discount_id=uuid.uuid4(),
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_invalid_not_applicable_discount(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time_free_price: Product,
        discount_fixed_once: Discount,
    ) -> None:
        price = product_one_time_free_price.prices[0]
        assert isinstance(price, ProductPriceFixed)
        assert price.is_free

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutPriceCreate(
                    product_price_id=price.id,
                    discount_id=discount_fixed_once.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_invalid_upgrade_paid_subscription(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product: Product,
        product_second: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture, product=product, customer=customer
        )

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutProductsCreate(
                    products=[product_second.id],
                    subscription_id=subscription.id,
                    metadata={"key": "value"},
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    @pytest.mark.parametrize("amount", [None, 4242])
    async def test_valid_fixed_price(
        self,
        amount: int | None,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time: Product,
    ) -> None:
        price = product_one_time.prices[0]
        assert isinstance(price, ProductPriceFixed)
        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                amount=amount,
                metadata={"key": "value"},
            ),
            auth_subject,
        )

        assert checkout.product_price == price
        assert checkout.product == product_one_time
        assert checkout.products == [product_one_time]
        assert checkout.amount == price.price_amount
        assert checkout.currency == price.price_currency
        assert checkout.user_metadata == {"key": "value"}

    @pytest.mark.parametrize(
        "ip_country",
        [None, "US", "FR", "CN"],
    )
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_free_price(
        self,
        ip_country: str | None,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
        product_one_time_free_price: Product,
    ) -> None:
        price = product_one_time_free_price.prices[0]
        assert isinstance(price, ProductPriceFixed)
        assert price.is_free
        mocker.patch.object(
            checkout_service, "_get_ip_country", return_value=ip_country
        )

        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(
                products=[product_one_time_free_price.id],
                metadata={"key": "value"},
            ),
            auth_subject,
        )

        assert checkout.product_price == price
        assert checkout.product == product_one_time_free_price
        assert checkout.products == [product_one_time_free_price]
        assert checkout.amount == 0
        assert checkout.user_metadata == {"key": "value"}
        assert checkout.currency == price.price_currency

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    @pytest.mark.parametrize("amount", [None, 1000])
    async def test_valid_custom_price(
        self,
        amount: int | None,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time_custom_price: Product,
    ) -> None:
        price = product_one_time_custom_price.prices[0]
        assert isinstance(price, ProductPriceCustom)
        price.preset_amount = 4242

        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(
                products=[product_one_time_custom_price.id],
                amount=amount,
                metadata={"key": "value"},
            ),
            auth_subject,
        )

        assert checkout.product_price == price
        assert checkout.product == product_one_time_custom_price
        assert checkout.products == [product_one_time_custom_price]
        if amount is None:
            assert checkout.amount == price.preset_amount
        else:
            assert checkout.amount == amount
        assert checkout.currency == price.price_currency
        assert checkout.user_metadata == {"key": "value"}

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_metered_price(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_recurring_metered: Product,
    ) -> None:
        price = product_recurring_metered.prices[0]
        assert is_metered_price(price)

        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(products=[product_recurring_metered.id]),
            auth_subject,
        )

        assert checkout.product_price == price
        assert checkout.product == product_recurring_metered
        assert checkout.products == [product_recurring_metered]
        assert checkout.currency == price.price_currency

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_fixed_and_metered_price(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_recurring_fixed_and_metered: Product,
    ) -> None:
        static_price = next(
            p for p in product_recurring_fixed_and_metered.prices if is_fixed_price(p)
        )

        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(products=[product_recurring_fixed_and_metered.id]),
            auth_subject,
        )

        assert checkout.product_price == static_price
        assert checkout.product == product_recurring_fixed_and_metered
        assert checkout.products == [product_recurring_fixed_and_metered]
        assert checkout.amount == static_price.price_amount
        assert checkout.currency == static_price.price_currency

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_custom_price_with_metered_requires_payment_setup(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        organization: Organization,
        meter: Meter,
    ) -> None:
        # Custom price with minimum_amount=0 + metered price should require payment setup
        # even when the checkout amount is $0
        product_custom_and_metered = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                (0, None, 0, "usd"),  # Custom price: min=0, max=None, preset=0
                (meter, Decimal(100), None, "usd"),  # Metered price
            ],
        )

        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(products=[product_custom_and_metered.id]),
            auth_subject,
        )

        assert checkout.amount == 0
        assert checkout.has_metered_prices is True
        assert checkout.is_payment_setup_required is True

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_tax_id(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time: Product,
    ) -> None:
        price = product_one_time.prices[0]
        assert isinstance(price, ProductPriceFixed)
        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                customer_billing_address=AddressInput.model_validate({"country": "FR"}),
                customer_tax_id="FR61954506077",
            ),
            auth_subject,
        )

        assert checkout.customer_tax_id == ("FR61954506077", TaxIDFormat.eu_vat)
        assert checkout.customer_tax_id_number == "FR61954506077"

    @pytest.mark.auth
    async def test_valid_success_url_with_interpolation(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        product_one_time: Product,
    ) -> None:
        price = product_one_time.prices[0]
        assert isinstance(price, ProductPriceFixed)
        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                success_url=HttpUrl(
                    "https://example.com/success?checkout_id={CHECKOUT_ID}"
                ),
            ),
            auth_subject,
        )

        assert (
            checkout.success_url
            == f"https://example.com/success?checkout_id={checkout.id}"
        )

    @pytest.mark.auth
    async def test_valid_success_url_with_invalid_interpolation_variable(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        product_one_time: Product,
    ) -> None:
        price = product_one_time.prices[0]
        assert isinstance(price, ProductPriceFixed)
        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                success_url=HttpUrl(
                    "https://example.com/success?checkout_id={CHECKOUT_SESSION_ID}"
                ),
            ),
            auth_subject,
        )

        assert (
            checkout.success_url
            == "https://example.com/success?checkout_id={CHECKOUT_SESSION_ID}"
        )

    @pytest.mark.auth
    async def test_silent_calculate_tax_error(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        calculate_tax_mock: AsyncMock,
        user_organization: UserOrganization,
        product_one_time: Product,
    ) -> None:
        calculate_tax_mock.side_effect = TaxCalculationLogicalError("ERROR")

        price = product_one_time.prices[0]
        assert isinstance(price, ProductPriceFixed)

        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                customer_billing_address=AddressInput.model_validate({"country": "US"}),
            ),
            auth_subject,
        )

        assert checkout.tax_amount is None
        assert checkout.customer_billing_address is not None
        assert checkout.customer_billing_address.country == "US"

    @pytest.mark.parametrize(
        ("tax_behavior", "amount", "tax_amount", "expected_net_amount"),
        [
            (TaxBehavior.exclusive, 1000, 100, 1000),
            (TaxBehavior.inclusive, 1000, 100, 900),
        ],
    )
    @pytest.mark.auth
    async def test_valid_calculate_tax(
        self,
        tax_behavior: TaxBehavior,
        amount: int,
        tax_amount: int,
        expected_net_amount: int,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User | Organization],
        calculate_tax_mock: AsyncMock,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            prices=[(amount, "usd")],
        )
        calculate_tax_mock.return_value = (
            {
                "processor_id": "TAX_PROCESSOR_ID",
                "amount": tax_amount,
                "tax_behavior": tax_behavior,
                "tax_breakdown": [
                    {
                        "rate_type": "percentage",
                        "rate": 0.2,
                        "display_name": "Tax",
                        "country": "US",
                        "state": None,
                        "subdivision": None,
                        "amount": tax_amount,
                        "taxability_reason": TaxabilityReason.standard_rated,
                    }
                ],
            },
            TaxProcessor.numeral,
        )

        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(
                products=[product.id],
                customer_billing_address=AddressInput.model_validate({"country": "FR"}),
            ),
            auth_subject,
        )

        assert checkout.tax_amount == tax_amount
        assert checkout.net_amount == expected_net_amount
        assert checkout.total_amount == expected_net_amount + tax_amount
        assert checkout.tax_behavior == tax_behavior
        assert checkout.tax_processor_id == "TAX_PROCESSOR_ID"
        assert checkout.tax_breakdown == [
            {
                "rate_type": "percentage",
                "rate": 0.2,
                "display_name": "Tax",
                "country": "US",
                "state": None,
                "subdivision": None,
                "amount": tax_amount,
                "taxability_reason": TaxabilityReason.standard_rated,
            }
        ]
        assert checkout.customer_billing_address is not None
        assert checkout.customer_billing_address.country == "FR"

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_subscription_upgrade(
        self,
        stripe_service_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product: Product,
        product_recurring_free_price: Product,
        customer: Customer,
    ) -> None:
        stripe_service_mock.create_customer_session.return_value = SimpleNamespace(
            client_secret="STRIPE_CUSTOMER_SESSION_SECRET",
        )
        subscription = await create_subscription(
            save_fixture, product=product_recurring_free_price, customer=customer
        )

        price = product.prices[0]
        assert isinstance(price, ProductPriceFixed)

        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                subscription_id=subscription.id,
                metadata={"key": "value"},
            ),
            auth_subject,
        )

        assert checkout.product_price == price
        assert checkout.product == product
        assert checkout.subscription == subscription
        assert checkout.authorized_customer_id == customer.id
        assert (
            checkout.payment_processor_metadata["customer_session_client_secret"]
            == "STRIPE_CUSTOMER_SESSION_SECRET"
        )

    @pytest.mark.parametrize(
        "custom_field_data",
        [pytest.param({"text": "abc", "select": "c"}, id="invalid select")],
    )
    @pytest.mark.auth
    async def test_invalid_custom_field_data(
        self,
        custom_field_data: dict[str, Any],
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_custom_fields: Product,
    ) -> None:
        price = product_custom_fields.prices[0]
        assert isinstance(price, ProductPriceFixed)

        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.create(
                session,
                CheckoutPriceCreate(
                    product_price_id=price.id,
                    custom_field_data=custom_field_data,
                ),
                auth_subject,
            )

        for error in e.value.errors():
            assert error["loc"][0:2] == ("body", "custom_field_data")

    @pytest.mark.auth
    async def test_valid_custom_field_data(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_custom_fields: Product,
    ) -> None:
        price = product_custom_fields.prices[0]
        assert isinstance(price, ProductPriceFixed)

        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                custom_field_data={"text": "abc", "select": "a"},
            ),
            auth_subject,
        )

        assert checkout.custom_field_data == {"text": "abc", "select": "a"}

    @pytest.mark.auth
    async def test_valid_missing_required_custom_field(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_custom_fields: Product,
    ) -> None:
        price = product_custom_fields.prices[0]
        assert isinstance(price, ProductPriceFixed)

        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id, custom_field_data={"text": "abc"}
            ),
            auth_subject,
        )

        assert checkout.custom_field_data == {"text": "abc"}

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    @pytest.mark.parametrize("amount", [None, 4242])
    async def test_valid_embed_origin(
        self,
        amount: int | None,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time: Product,
    ) -> None:
        price = product_one_time.prices[0]
        assert isinstance(price, ProductPriceFixed)
        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                amount=amount,
                embed_origin="https://example.com",
            ),
            auth_subject,
        )

        assert checkout.embed_origin == "https://example.com"

    @pytest.mark.auth
    async def test_valid_tax_not_applicable(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_tax_not_applicable: Product,
    ) -> None:
        price = product_tax_not_applicable.prices[0]
        assert isinstance(price, ProductPriceFixed)

        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                customer_billing_address=AddressInput.model_validate({"country": "FR"}),
            ),
            auth_subject,
        )

        assert checkout.tax_amount == 0
        assert checkout.tax_processor_id is None
        assert checkout.customer_billing_address is not None
        assert checkout.customer_billing_address.country == "FR"

    @pytest.mark.auth
    async def test_valid_discount(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time: Product,
        discount_fixed_once: Discount,
    ) -> None:
        price = product_one_time.prices[0]
        assert isinstance(price, ProductPriceFixed)

        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                discount_id=discount_fixed_once.id,
            ),
            auth_subject,
        )

        assert checkout.discount == discount_fixed_once
        assert checkout.amount == price.price_amount
        assert (
            checkout.net_amount
            == price.price_amount
            - discount_fixed_once.get_discount_amount(
                price.price_amount, checkout.currency
            )
        )

    @pytest.mark.auth
    async def test_product_not_existing(
        self, session: AsyncSession, auth_subject: AuthSubject[User]
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutProductCreate(
                    product_id=uuid.uuid4(),
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user_second"),
        AuthSubjectFixture(subject="organization_second"),
    )
    async def test_product_not_writable(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product_one_time: Product,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutProductCreate(
                    product_id=product_one_time.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_product_archived(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product_one_time: Product,
    ) -> None:
        product_one_time.is_archived = True
        await save_fixture(product_one_time)
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutProductCreate(
                    product_id=product_one_time.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_product_valid(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product_one_time: Product,
        user_organization: UserOrganization,
    ) -> None:
        checkout = await checkout_service.create(
            session,
            CheckoutProductCreate(
                product_id=product_one_time.id,
            ),
            auth_subject,
        )

        assert checkout.product == product_one_time
        assert checkout.product_price == product_one_time.prices[0]
        assert checkout.products == [product_one_time]

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    @pytest.mark.parametrize(
        ("ip_country", "product_currencies", "expected_currency"),
        [
            (None, ["usd", "eur"], "usd"),
            ("FR", ["usd", "eur"], "eur"),
            ("FR", ["usd"], "usd"),
            ("CN", ["usd", "eur"], "usd"),
        ],
    )
    async def test_multi_currencies_auto(
        self,
        ip_country: str | None,
        product_currencies: list[str],
        expected_currency: str,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            prices=[(1000, currency) for currency in product_currencies],
        )
        mocker.patch.object(
            checkout_service, "_get_ip_country", return_value=ip_country
        )

        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(products=[product.id]),
            auth_subject,
        )

        assert checkout.product == product
        price = checkout.product_price
        assert price is not None
        assert price.price_currency == expected_currency
        assert checkout.products == [product]
        assert checkout.currency == expected_currency

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    @pytest.mark.parametrize(
        "currency",
        [PresentmentCurrency.usd, PresentmentCurrency.eur, PresentmentCurrency.gbp],
    )
    async def test_multi_currencies_set(
        self,
        currency: PresentmentCurrency,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product_one_time_multiple_currencies: Product,
        user_organization: UserOrganization,
    ) -> None:
        checkout = await checkout_service.create(
            session,
            CheckoutProductCreate(
                product_id=product_one_time_multiple_currencies.id,
                currency=currency,
            ),
            auth_subject,
        )

        assert checkout.product == product_one_time_multiple_currencies
        price = checkout.product_price
        assert price is not None
        assert price.price_currency == currency
        assert checkout.products == [product_one_time_multiple_currencies]
        assert checkout.currency == currency

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    @pytest.mark.parametrize(
        "currency",
        [PresentmentCurrency.sek, PresentmentCurrency.aud],
    )
    async def test_multi_currencies_set_unavailable(
        self,
        currency: PresentmentCurrency,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product_one_time_multiple_currencies: Product,
        user_organization: UserOrganization,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutProductCreate(
                    product_id=product_one_time_multiple_currencies.id,
                    currency=currency,
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_products_archived(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product: Product,
        product_one_time: Product,
    ) -> None:
        product_one_time.is_archived = True
        await save_fixture(product_one_time)
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutProductsCreate(products=[product_one_time.id, product.id]),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
    )
    async def test_products_different_organizations(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user: User,
        user_organization: UserOrganization,
        product: Product,
        product_organization_second: Product,
        organization_second: Organization,
    ) -> None:
        user_organization = UserOrganization(
            user_id=user.id, organization_id=organization_second.id
        )
        await save_fixture(user_organization)

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutProductsCreate(
                    products=[product.id, product_organization_second.id]
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_products_valid(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product: Product,
        product_one_time: Product,
        product_one_time_custom_price: Product,
    ) -> None:
        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(
                products=[
                    product.id,
                    product_one_time.id,
                    product_one_time_custom_price.id,
                ]
            ),
            auth_subject,
        )

        assert checkout.products == [
            product,
            product_one_time,
            product_one_time_custom_price,
        ]
        assert checkout.product == product
        assert checkout.product_price == product.prices[0]

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_invalid_customer(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time: Product,
    ) -> None:
        price = product_one_time.prices[0]
        assert isinstance(price, ProductPriceFixed)

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutPriceCreate(
                    product_price_id=price.id,
                    customer_id=uuid.uuid4(),
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_customer(
        self,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time: Product,
        customer: Customer,
    ) -> None:
        stripe_service_mock.create_customer_session.return_value = SimpleNamespace(
            client_secret="STRIPE_CUSTOMER_SESSION_SECRET",
        )

        price = product_one_time.prices[0]
        assert isinstance(price, ProductPriceFixed)

        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                customer_id=customer.id,
            ),
            auth_subject,
        )

        assert checkout.customer == customer
        assert checkout.customer_email == customer.email
        assert checkout.customer_name == customer.name
        assert checkout.customer_billing_address == customer.billing_address
        assert checkout.customer_tax_id == customer.tax_id
        assert (
            checkout.payment_processor_metadata["customer_session_client_secret"]
            == "STRIPE_CUSTOMER_SESSION_SECRET"
        )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    @pytest.mark.parametrize("email_changed", [False, True])
    async def test_customer_trial_already_redeemed(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        organization: Organization,
        product_recurring_trial: Product,
        customer: Customer,
        email_changed: bool,
    ) -> None:
        organization.subscription_settings["prevent_trial_abuse"] = True
        await save_fixture(organization)
        assert customer.email is not None
        await create_trial_redemption(
            save_fixture, customer=customer, customer_email=customer.email
        )
        if email_changed:
            customer.email = "updated@example.com"
            await save_fixture(customer)
        stripe_service_mock.create_customer_session.return_value = SimpleNamespace(
            client_secret="STRIPE_CUSTOMER_SESSION_SECRET",
        )

        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(
                products=[product_recurring_trial.id], customer_id=customer.id
            ),
            auth_subject,
        )

        assert checkout.allow_trial is False
        assert checkout.trial_end is None
        assert checkout.active_trial_interval is None

    @pytest.mark.parametrize("upgrade", [False, True])
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_customer_on_previous_meter_version(
        self,
        upgrade: bool,
        stripe_service_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_recurring_free_price: Product,
        customer: Customer,
        pro_versions: tuple[Product, Product],
    ) -> None:
        stripe_service_mock.create_customer_session.return_value = SimpleNamespace(
            client_secret="STRIPE_CUSTOMER_SESSION_SECRET",
        )
        pro_v1, pro_v2 = pro_versions
        subscription = await create_subscription(
            save_fixture, product=product_recurring_free_price, customer=customer
        )

        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(
                products=[pro_v2.id],
                subscription_id=subscription.id if upgrade else None,
                customer_id=None if upgrade else customer.id,
            ),
            auth_subject,
        )

        assert checkout.product == (pro_v2 if upgrade else pro_v1)

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_customer_email_on_previous_meter_version(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        customer: Customer,
        pro_versions: tuple[Product, Product],
    ) -> None:
        pro_v1, pro_v2 = pro_versions

        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(products=[pro_v2.id], customer_email=customer.email),
            auth_subject,
        )

        assert (checkout.product, checkout.customer) == (pro_v1, None)

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_ad_hoc_prices_keep_the_requested_version(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        customer: Customer,
        pro_versions: tuple[Product, Product],
    ) -> None:
        _, pro_v2 = pro_versions
        price = ProductPriceFixedCreate(
            amount_type=ProductPriceAmountType.fixed,
            price_amount=100_00,
            price_currency=PresentmentCurrency.usd,
        )
        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(products=[pro_v2.id], prices={pro_v2.id: [price]}),
            auth_subject,
        )

        checkout = await checkout_service.update(
            session, checkout, CheckoutUpdate(customer_email=customer.email)
        )

        assert checkout.product == pro_v2

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_team_customer_skips_name_prefill(
        self,
        stripe_service_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time: Product,
        customer: Customer,
    ) -> None:
        stripe_service_mock.create_customer_session.return_value = SimpleNamespace(
            client_secret="STRIPE_CUSTOMER_SESSION_SECRET",
        )

        customer.type = CustomerType.team
        await save_fixture(customer)

        price = product_one_time.prices[0]
        assert isinstance(price, ProductPriceFixed)

        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                customer_id=customer.id,
            ),
            auth_subject,
        )

        assert checkout.customer == customer
        assert checkout.customer_email == customer.email
        assert checkout.customer_name is None
        assert checkout.customer_billing_address == customer.billing_address
        assert checkout.customer_tax_id == customer.tax_id

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_team_customer_without_email_uses_owner_email(
        self,
        stripe_service_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        stripe_service_mock.create_customer_session.return_value = SimpleNamespace(
            client_secret="STRIPE_CUSTOMER_SESSION_SECRET",
        )

        customer.type = CustomerType.team
        customer.email = None
        await save_fixture(customer)
        owner = await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            role=MemberRole.owner,
            email="owner@example.com",
        )

        price = product_one_time.prices[0]
        assert isinstance(price, ProductPriceFixed)

        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                customer_id=customer.id,
            ),
            auth_subject,
        )

        assert checkout.customer == customer
        assert checkout.customer_email == owner.email

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_customer_metadata(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product_one_time: Product,
        user_organization: UserOrganization,
    ) -> None:
        checkout = await checkout_service.create(
            session,
            CheckoutProductCreate(
                product_id=product_one_time.id,
                customer_metadata={"key": "value"},
            ),
            auth_subject,
        )

        assert checkout.customer_metadata == {"key": "value"}

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_existing_external_customer_id(
        self,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time: Product,
        customer_external_id: Customer,
    ) -> None:
        stripe_service_mock.create_customer_session.return_value = SimpleNamespace(
            client_secret="STRIPE_CUSTOMER_SESSION_SECRET",
        )

        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(
                products=[product_one_time.id],
                external_customer_id=customer_external_id.external_id,
            ),
            auth_subject,
        )

        assert checkout.customer == customer_external_id
        assert checkout.authorized_customer_id == customer_external_id.id
        assert checkout.customer_email == customer_external_id.email
        assert checkout.customer_name == customer_external_id.name
        assert checkout.customer_billing_address == customer_external_id.billing_address
        assert checkout.customer_tax_id == customer_external_id.tax_id
        assert (
            checkout.payment_processor_metadata["customer_session_client_secret"]
            == "STRIPE_CUSTOMER_SESSION_SECRET"
        )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_new_customer_external_id(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time: Product,
    ) -> None:
        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(
                products=[product_one_time.id],
                external_customer_id="EXTERNAL_ID",
            ),
            auth_subject,
        )

        assert checkout.customer is None
        assert checkout.external_customer_id == "EXTERNAL_ID"

    @pytest.mark.parametrize(
        ("address", "require_billing_address"),
        [
            (None, False),
            (AddressInput.model_validate({"country": "FR"}), False),
            (AddressInput.model_validate({"country": "FR", "city": "Lyon"}), True),
            (AddressInput.model_validate({"country": "CA", "state": "CA-QC"}), False),
            (
                AddressInput.model_validate(
                    {"country": "CA", "state": "CA-QC", "city": "Quebec"}
                ),
                True,
            ),
        ],
    )
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_implicit_require_billing_address(
        self,
        address: AddressInput | None,
        require_billing_address: bool,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time: Product,
    ) -> None:
        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(
                products=[product_one_time.id], customer_billing_address=address
            ),
            auth_subject,
        )

        assert checkout.require_billing_address == require_billing_address

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("product_parametrization_helper", "expected_amount"),
        [
            ("product_custom_price_minimum", MINIMUM_AMOUNT),
            ("product_custom_price_preset", PRESET_AMOUNT),
        ],
        indirect=["product_parametrization_helper"],
    )
    async def test_custom_price_amount(
        self,
        product_parametrization_helper: Product,
        expected_amount: int,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
    ) -> None:
        product = product_parametrization_helper

        checkout_create = CheckoutProductsCreate(products=[product.id])
        checkout = await checkout_service.create(session, checkout_create, auth_subject)

        assert checkout.amount == expected_amount

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_products_trial(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_recurring_trial: Product,
    ) -> None:
        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(products=[product_recurring_trial.id]),
            auth_subject,
        )

        assert checkout.products == [product_recurring_trial]
        assert checkout.product == product_recurring_trial
        assert checkout.product_price == product_recurring_trial.prices[0]
        assert checkout.trial_interval is None
        assert checkout.trial_interval_count is None
        assert checkout.trial_end is not None
        assert checkout.is_payment_required is False
        assert checkout.is_payment_setup_required is True

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_set_trial(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_recurring_trial: Product,
    ) -> None:
        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(
                products=[product_recurring_trial.id],
                trial_interval=TrialInterval.day,
                trial_interval_count=7,
            ),
            auth_subject,
        )

        assert checkout.products == [product_recurring_trial]
        assert checkout.product == product_recurring_trial
        assert checkout.trial_interval == TrialInterval.day
        assert checkout.trial_interval_count == 7
        assert checkout.trial_end is not None
        assert checkout.is_payment_required is False
        assert checkout.is_payment_setup_required is True

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_set_trial_non_recurring_product(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time: Product,
    ) -> None:
        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(
                products=[product_one_time.id],
                trial_interval=TrialInterval.day,
                trial_interval_count=7,
            ),
            auth_subject,
        )

        assert checkout.products == [product_one_time]
        assert checkout.product == product_one_time
        assert checkout.trial_interval == TrialInterval.day
        assert checkout.trial_interval_count == 7
        assert checkout.trial_end is None
        assert checkout.is_payment_required is True
        assert checkout.is_payment_setup_required is False

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_seat_based_price_with_seats(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_seat_based: Product,
    ) -> None:
        price = product_seat_based.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)

        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                seats=10,
            ),
            auth_subject,
        )

        assert checkout.product_price == price
        assert checkout.product == product_seat_based
        assert checkout.seats == 10
        assert checkout.amount == price.calculate_amount(10)
        assert checkout.currency == price.price_currency

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_fixed_and_seat_price_combined_amount(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_fixed_seat: Product,
    ) -> None:
        fixed_price = next(p for p in product_fixed_seat.prices if is_fixed_price(p))
        seat_price = next(p for p in product_fixed_seat.prices if is_seat_price(p))

        checkout = await checkout_service.create(
            session,
            CheckoutProductCreate(
                product_id=product_fixed_seat.id,
                seats=10,
            ),
            auth_subject,
        )

        # FK points at the fixed price (the default), but the amount rebuilds
        # from the full static set: F + S(seats).
        assert checkout.product_price == fixed_price
        assert checkout.product == product_fixed_seat
        assert checkout.seats == 10
        assert (
            checkout.amount
            == fixed_price.price_amount + seat_price.calculate_amount(10)
        )
        assert checkout.currency == fixed_price.price_currency

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_fixed_and_seat_price_seat_update_recomputes_amount(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_fixed_seat: Product,
    ) -> None:
        fixed_price = next(p for p in product_fixed_seat.prices if is_fixed_price(p))
        seat_price = next(p for p in product_fixed_seat.prices if is_seat_price(p))

        checkout = await checkout_service.create(
            session,
            CheckoutProductCreate(product_id=product_fixed_seat.id, seats=5),
            auth_subject,
        )
        assert (
            checkout.amount == fixed_price.price_amount + seat_price.calculate_amount(5)
        )

        updated = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(seats=12),
        )

        assert updated.seats == 12
        assert updated.amount == fixed_price.price_amount + seat_price.calculate_amount(
            12
        )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_fixed_and_seat_price_discount_on_combined_amount(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        organization: Organization,
        product_fixed_seat: Product,
    ) -> None:
        fixed_price = next(p for p in product_fixed_seat.prices if is_fixed_price(p))
        seat_price = next(p for p in product_fixed_seat.prices if is_seat_price(p))
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=2500,
            duration=DiscountDuration.forever,
            organization=organization,
        )

        checkout = await checkout_service.create(
            session,
            CheckoutProductCreate(
                product_id=product_fixed_seat.id,
                seats=10,
                discount_id=discount.id,
            ),
            auth_subject,
        )

        combined = fixed_price.price_amount + seat_price.calculate_amount(10)
        assert checkout.discount == discount
        assert checkout.amount == combined
        # The discount is computed against the combined F + S(seats) amount.
        assert checkout.net_amount == combined - discount.get_discount_amount(
            combined, checkout.currency
        )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_seat_based_price_without_seats_defaults_to_minimum(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_seat_based: Product,
    ) -> None:
        """Test that omitting seats defaults to minimum_seats (1 for standard fixture)."""
        price = product_seat_based.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)

        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
            ),
            auth_subject,
        )

        # Should default to minimum_seats (1 for standard seat-based product)
        assert checkout.seats == price.get_minimum_seats()
        assert checkout.amount == price.calculate_amount(checkout.seats)

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_seat_based_price_with_zero_seats(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_seat_based: Product,
    ) -> None:
        price = product_seat_based.prices[0]

        with pytest.raises(ValidationError) as e:
            await checkout_service.create(
                session,
                CheckoutPriceCreate(
                    product_price_id=price.id,
                    seats=0,
                ),
                auth_subject,
            )

        errors = e.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("seats",)

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_non_seat_based_price_with_seats(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_one_time: Product,
    ) -> None:
        price = product_one_time.prices[0]

        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.create(
                session,
                CheckoutPriceCreate(
                    product_price_id=price.id,
                    seats=5,
                ),
                auth_subject,
            )

        errors = e.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "seats")
        assert "seat-based" in errors[0]["msg"].lower()

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    @pytest.mark.parametrize("seats", [1, 5, 10, 100])
    async def test_seat_based_amount_calculation(
        self,
        seats: int,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_seat_based: Product,
    ) -> None:
        price = product_seat_based.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)

        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                seats=seats,
            ),
            auth_subject,
        )

        assert checkout.seats == seats
        assert checkout.amount == price.calculate_amount(seats)

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_seat_based_with_minimum_seats_below_limit(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_seat_based_with_min: Product,
    ) -> None:
        """Test that checkout with seats below minimum fails."""
        price = product_seat_based_with_min.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)
        assert price.get_minimum_seats() == 3

        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.create(
                session,
                CheckoutPriceCreate(
                    product_price_id=price.id,
                    seats=2,  # Below minimum of 3
                ),
                auth_subject,
            )

        errors = e.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "seats")
        assert "minimum" in errors[0]["msg"].lower()

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_seat_based_with_minimum_seats_at_limit(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_seat_based_with_min: Product,
    ) -> None:
        """Test that checkout with seats at minimum succeeds."""
        price = product_seat_based_with_min.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)

        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                seats=3,  # At minimum
            ),
            auth_subject,
        )

        assert checkout.seats == 3
        assert checkout.amount == price.calculate_amount(3)

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_seat_based_with_maximum_seats_above_limit(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_seat_based_with_max: Product,
    ) -> None:
        """Test that checkout with seats above maximum fails."""
        price = product_seat_based_with_max.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)
        assert price.get_maximum_seats() == 10

        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.create(
                session,
                CheckoutPriceCreate(
                    product_price_id=price.id,
                    seats=15,  # Above maximum of 10
                ),
                auth_subject,
            )

        errors = e.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "seats")
        assert "maximum" in errors[0]["msg"].lower()

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_seat_based_with_maximum_seats_at_limit(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_seat_based_with_max: Product,
    ) -> None:
        """Test that checkout with seats at maximum succeeds."""
        price = product_seat_based_with_max.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)

        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                seats=10,  # At maximum
            ),
            auth_subject,
        )

        assert checkout.seats == 10
        assert checkout.amount == price.calculate_amount(10)

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_seat_based_with_min_max_in_range(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_seat_based_with_min_max: Product,
    ) -> None:
        """Test that checkout with seats in valid range succeeds."""
        price = product_seat_based_with_min_max.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)
        assert price.get_minimum_seats() == 2
        assert price.get_maximum_seats() == 20

        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                seats=10,  # Within range 2-20
            ),
            auth_subject,
        )

        assert checkout.seats == 10
        assert checkout.amount == price.calculate_amount(10)

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_seat_based_defaults_to_minimum_when_not_provided(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_seat_based_with_min: Product,
    ) -> None:
        """Test that checkout defaults to minimum seats when not provided."""
        price = product_seat_based_with_min.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)

        # Use products create without specifying seats
        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(
                products=[product_seat_based_with_min.id],
            ),
            auth_subject,
        )

        # Should default to minimum_seats (3)
        assert checkout.seats == 3
        assert checkout.amount == price.calculate_amount(3)

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_min_seats_sets_default(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_seat_based: Product,
    ) -> None:
        price = product_seat_based.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)

        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(
                product_price_id=price.id,
                min_seats=5,
            ),
            auth_subject,
        )

        assert checkout.seats == 5
        assert checkout.min_seats == 5
        assert checkout.max_seats is None

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_seats_outside_min_max_rejected(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_seat_based: Product,
    ) -> None:
        price_id = product_seat_based.prices[0].id

        with pytest.raises(ValidationError):
            CheckoutPriceCreate(product_price_id=price_id, seats=10, max_seats=5)

        with pytest.raises(ValidationError):
            CheckoutPriceCreate(product_price_id=price_id, seats=2, min_seats=5)

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_min_max_seats_outside_tier_rejected(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product_seat_based_with_min_max: Product,
    ) -> None:
        """Tier has min=2, max=20."""
        price_id = product_seat_based_with_min_max.prices[0].id

        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.create(
                session,
                CheckoutPriceCreate(product_price_id=price_id, min_seats=1),
                auth_subject,
            )
        assert e.value.errors()[0]["loc"] == ("body", "min_seats")

        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.create(
                session,
                CheckoutPriceCreate(product_price_id=price_id, max_seats=50),
                auth_subject,
            )
        assert e.value.errors()[0]["loc"] == ("body", "max_seats")

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_invalid_ad_hoc_prices(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product: Product,
        product_one_time: Product,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutProductsCreate(
                    products=[product.id],
                    prices={
                        product_one_time.id: [
                            ProductPriceFixedCreate(
                                amount_type=ProductPriceAmountType.fixed,
                                price_amount=100_00,
                                price_currency=PresentmentCurrency.usd,
                            ),
                        ]
                    },
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_ad_hoc_prices(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(
                products=[product.id],
                prices={
                    product.id: [
                        ProductPriceFixedCreate(
                            amount_type=ProductPriceAmountType.fixed,
                            price_amount=100_00,
                            price_currency=PresentmentCurrency.usd,
                        ),
                    ]
                },
            ),
            auth_subject,
        )

        checkout_products = checkout.checkout_products
        assert len(checkout_products) == 1
        checkout_product = checkout_products[0]
        assert checkout_product.product == product
        assert len(checkout_product.ad_hoc_prices) == 1
        ad_hoc_price = checkout_product.ad_hoc_prices[0]
        assert isinstance(ad_hoc_price, ProductPriceFixed)
        assert ad_hoc_price.price_amount == 100_00
        assert ad_hoc_price.price_currency == "usd"

        assert checkout.product == product
        assert checkout.products == [product]
        assert checkout.product_price == ad_hoc_price
        assert checkout.currency == ad_hoc_price.price_currency

    @pytest.mark.auth
    async def test_ad_hoc_prices_default_matches_reload(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(
                products=[product.id],
                prices={
                    product.id: [
                        ProductPriceSeatBasedCreate(
                            amount_type=ProductPriceAmountType.seat_based,
                            price_currency=PresentmentCurrency.usd,
                            tiers=TiersInput.model_validate(
                                {
                                    "type": TierType.volume,
                                    "tiers": [{"bound": None, "unit_amount": "1000"}],
                                }
                            ),
                        ),
                        ProductPriceFixedCreate(
                            amount_type=ProductPriceAmountType.fixed,
                            price_amount=100_00,
                            price_currency=PresentmentCurrency.usd,
                        ),
                    ]
                },
            ),
            auth_subject,
        )

        created_prices = checkout.checkout_products[0].ad_hoc_prices
        created_price_ids = [price.id for price in created_prices]
        assert is_fixed_price(created_prices[0])
        assert checkout.product_price == created_prices[0]

        session.expunge_all()
        repository = CheckoutRepository.from_session(session)
        reloaded = await repository.get_by_id(
            checkout.id, options=repository.get_eager_options()
        )

        assert reloaded is not None
        reloaded_prices = reloaded.prices[product.id]
        assert [price.id for price in reloaded_prices] == created_price_ids
        assert (
            PriceSet.from_prices(reloaded_prices, "usd").get_default_price().id
            == created_price_ids[0]
        )

    @pytest.mark.auth
    async def test_ad_hoc_metered_prices_default_matches_reload_on_timestamp_tie(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
    ) -> None:
        mocker.patch(
            "polar.checkout.service.utc_now",
            return_value=datetime(2026, 1, 1, tzinfo=UTC),
        )
        price_ids = sorted((uuid.uuid4() for _ in range(3)), reverse=True)
        mocker.patch("polar.checkout.service.generate_uuid", side_effect=price_ids)
        meters = [
            await create_meter(save_fixture, organization=organization, id=uuid.uuid4())
            for _ in range(3)
        ]

        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(
                products=[product.id],
                prices={
                    product.id: [
                        ProductPriceMeteredUnitCreate(
                            amount_type=ProductPriceAmountType.metered_unit,
                            price_currency=PresentmentCurrency.usd,
                            meter_id=meter.id,
                            unit_amount=Decimal(10),
                        )
                        for meter in meters
                    ]
                },
            ),
            auth_subject,
        )

        created_price_ids = [
            price.id for price in checkout.checkout_products[0].ad_hoc_prices
        ]
        assert created_price_ids == sorted(price_ids)
        assert checkout.product_price is not None
        assert checkout.product_price.id == created_price_ids[0]

        session.expunge_all()
        repository = CheckoutRepository.from_session(session)
        reloaded = await repository.get_by_id(
            checkout.id, options=repository.get_eager_options()
        )

        assert reloaded is not None
        reloaded_prices = reloaded.prices[product.id]
        assert [price.id for price in reloaded_prices] == created_price_ids
        assert (
            PriceSet.from_prices(reloaded_prices, "usd").get_default_price().id
            == created_price_ids[0]
        )


@pytest.mark.anyio
class TestCheckoutLinkCreate:
    async def test_all_archived_products(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time: Product,
    ) -> None:
        product_one_time.is_archived = True
        await save_fixture(product_one_time)
        checkout_link = await create_checkout_link(
            save_fixture,
            products=[product_one_time],
            success_url="https://example.com/success",
            user_metadata={"key": "value"},
        )

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.checkout_link_create(session, checkout_link)

    async def test_some_archived_products(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time: Product,
        product_one_time_free_price: Product,
    ) -> None:
        product_one_time.is_archived = True
        await save_fixture(product_one_time)
        checkout_link = await create_checkout_link(
            save_fixture,
            products=[product_one_time, product_one_time_free_price],
            success_url="https://example.com/success",
            user_metadata={"key": "value"},
        )

        checkout = await checkout_service.checkout_link_create(session, checkout_link)

        assert checkout.product == product_one_time_free_price
        assert checkout.products == [product_one_time_free_price]

    async def test_valid(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time: Product,
    ) -> None:
        price = product_one_time.prices[0]
        checkout_link = await create_checkout_link(
            save_fixture,
            products=[product_one_time],
            success_url="https://example.com/success",
            user_metadata={"key": "value"},
        )
        checkout = await checkout_service.checkout_link_create(session, checkout_link)

        assert checkout.product_price == price
        assert checkout.product == product_one_time
        assert checkout.products == [product_one_time]
        assert checkout.success_url == "https://example.com/success"
        assert checkout.user_metadata == {"key": "value"}

    async def test_trial_payment_setup_not_required(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
    ) -> None:
        checkout_link = await create_checkout_link(
            save_fixture,
            products=[product],
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
            trial_payment_setup_required=False,
        )

        checkout = await checkout_service.checkout_link_create(session, checkout_link)

        assert checkout.trial_payment_setup_required is False
        assert checkout.is_payment_setup_required is False

    async def test_dropped_embed_origin(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time: Product,
    ) -> None:
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_one_time]
        )

        checkout = await checkout_service.checkout_link_create(
            session, checkout_link, embed_origin="*"
        )

        assert checkout.embed_origin is None

    async def test_normalized_embed_origin(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product_one_time: Product,
    ) -> None:
        organization.embed_hosts = ["example.com"]
        await save_fixture(organization)
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_one_time]
        )

        checkout = await checkout_service.checkout_link_create(
            session, checkout_link, embed_origin="https://Example.com:443/"
        )

        assert checkout.embed_origin == "https://example.com"

    async def test_allowed_embed_origin(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product_one_time: Product,
    ) -> None:
        organization.embed_hosts = ["*.example.com"]
        await save_fixture(organization)
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_one_time]
        )

        checkout = await checkout_service.checkout_link_create(
            session, checkout_link, embed_origin="https://www.example.com/checkout"
        )

        assert checkout.embed_origin == "https://www.example.com"

    async def test_refused_embed_origin(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product_one_time: Product,
    ) -> None:
        organization.embed_hosts = ["example.com"]
        await save_fixture(organization)
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_one_time]
        )

        with pytest.raises(EmbedHostNotAllowed):
            await checkout_service.checkout_link_create(
                session, checkout_link, embed_origin="https://evil.com"
            )

    async def test_refused_embed_origin_without_hosts(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product_one_time: Product,
    ) -> None:
        """An organization must configure a list before it can embed."""
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_one_time]
        )

        with pytest.raises(EmbedHostNotAllowed):
            await checkout_service.checkout_link_create(
                session, checkout_link, embed_origin="https://example.com"
            )

    async def test_null_embed_origin_not_refused(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product_one_time: Product,
    ) -> None:
        """A value carrying no origin can't embed anyway, so it doesn't 403."""
        organization.embed_hosts = ["example.com"]
        await save_fixture(organization)
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_one_time]
        )

        checkout = await checkout_service.checkout_link_create(
            session, checkout_link, embed_origin="null"
        )

        assert checkout.embed_origin is None

    async def test_valid_custom_price_honors_zero_prefill(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        # PWYW price that allows 0 with a non-zero preset: a validated `?amount=0`
        # prefill must be honored, not fall back to the preset.
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            prices=[(0, None, 700, "usd")],
        )
        checkout_link = await create_checkout_link(save_fixture, products=[product])

        checkout = await checkout_service.checkout_link_create(
            session, checkout_link, query_prefill={"amount": "0"}
        )

        assert checkout.amount == 0

    async def test_valid_seat_based_defaults_to_minimum_seats(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_seat_based: Product,
    ) -> None:
        price = product_seat_based.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_seat_based]
        )

        checkout = await checkout_service.checkout_link_create(session, checkout_link)

        assert checkout.seats == price.get_minimum_seats()
        assert checkout.amount == price.calculate_amount(price.get_minimum_seats())

    async def test_valid_seat_lock(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_seat_based_with_min_max: Product,
    ) -> None:
        price = product_seat_based_with_min_max.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_seat_based_with_min_max], seats=5
        )

        checkout = await checkout_service.checkout_link_create(session, checkout_link)

        assert checkout.seats == 5
        assert checkout.min_seats == 5
        assert checkout.max_seats == 5
        assert checkout.amount == price.calculate_amount(5)

    async def test_seat_lock_drift_falls_back_to_minimum(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_seat_based_with_min: Product,
    ) -> None:
        # Link locked to a seat count the product's tiers no longer accommodate
        # (e.g. the tiers changed after the link was created): fall back to the
        # tier minimum, unlocked, rather than blocking the customer.
        price = product_seat_based_with_min.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_seat_based_with_min], seats=2
        )

        checkout = await checkout_service.checkout_link_create(session, checkout_link)

        assert checkout.seats == price.get_minimum_seats()
        assert checkout.min_seats is None
        assert checkout.max_seats is None

    async def test_query_seats(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_seat_based_with_min_max: Product,
    ) -> None:
        price = product_seat_based_with_min_max.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_seat_based_with_min_max]
        )

        checkout = await checkout_service.checkout_link_create(
            session, checkout_link, query_prefill={"seats": "5"}
        )

        assert checkout.seats == 5
        assert checkout.min_seats is None
        assert checkout.max_seats is None
        assert checkout.amount == price.calculate_amount(5)

    @pytest.mark.parametrize("seats", ["1", "21", "abc"])
    async def test_query_seats_invalid(
        self,
        seats: str,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_seat_based_with_min_max: Product,
    ) -> None:
        price = product_seat_based_with_min_max.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_seat_based_with_min_max]
        )

        checkout = await checkout_service.checkout_link_create(
            session, checkout_link, query_prefill={"seats": seats}
        )

        assert checkout.seats == price.get_minimum_seats()
        assert checkout.min_seats is None
        assert checkout.max_seats is None

    async def test_query_seats_ignored_with_seat_lock(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_seat_based_with_min_max: Product,
    ) -> None:
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_seat_based_with_min_max], seats=5
        )

        checkout = await checkout_service.checkout_link_create(
            session, checkout_link, query_prefill={"seats": "10"}
        )

        assert checkout.seats == 5
        assert checkout.min_seats == 5
        assert checkout.max_seats == 5

    async def test_query_seats_above_cap_ignored(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_seat_based: Product,
    ) -> None:
        price = product_seat_based.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)
        assert price.get_maximum_seats() is None
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_seat_based]
        )

        checkout = await checkout_service.checkout_link_create(
            session, checkout_link, query_prefill={"seats": "10001"}
        )

        assert checkout.seats == price.get_minimum_seats()
        assert checkout.min_seats is None
        assert checkout.max_seats is None

    async def test_query_units_above_cap_ignored(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_unit_based: Product,
    ) -> None:
        price = product_unit_based.prices[0]
        assert isinstance(price, ProductPriceUnit)
        assert price.get_maximum_units() is None
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_unit_based]
        )

        checkout = await checkout_service.checkout_link_create(
            session, checkout_link, query_prefill={"units": "3000000000"}
        )

        assert checkout.units == price.get_minimum_purchasable_units()
        assert checkout.min_units is None
        assert checkout.max_units is None

    async def test_query_units(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_unit_based_with_min: Product,
    ) -> None:
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_unit_based_with_min]
        )

        checkout = await checkout_service.checkout_link_create(
            session, checkout_link, query_prefill={"units": "7"}
        )

        assert checkout.units == 7
        assert checkout.min_units is None
        assert checkout.max_units is None
        assert checkout.amount == 7 * 2900

    async def test_valid_with_discount(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time: Product,
        discount_fixed_once: Discount,
    ) -> None:
        price = product_one_time.prices[0]
        checkout_link = await create_checkout_link(
            save_fixture,
            products=[product_one_time],
            discount=discount_fixed_once,
        )

        checkout = await checkout_service.checkout_link_create(session, checkout_link)

        assert checkout.discount == discount_fixed_once

    async def test_valid_with_metadata(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time: Product,
    ) -> None:
        price = product_one_time.prices[0]
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_one_time]
        )

        checkout = await checkout_service.checkout_link_create(
            session,
            checkout_link,
            reference_id="test_reference_id",
            utm_campaign="test_campaign",
        )

        assert checkout.user_metadata == {
            "reference_id": "test_reference_id",
            "utm_campaign": "test_campaign",
        }

    @pytest.mark.parametrize(
        ("product_parametrization_helper", "expected_amount"),
        [
            ("product_custom_price_minimum", MINIMUM_AMOUNT),
            ("product_custom_price_preset", PRESET_AMOUNT),
        ],
        indirect=["product_parametrization_helper"],
    )
    async def test_custom_price_amount(
        self,
        product_parametrization_helper: Product,
        expected_amount: int,
        save_fixture: SaveFixture,
        session: AsyncSession,
    ) -> None:
        product = product_parametrization_helper

        checkout_link = await create_checkout_link(save_fixture, products=[product])
        checkout = await checkout_service.checkout_link_create(session, checkout_link)

        assert checkout.amount == expected_amount

    async def test_valid_product_trial(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_recurring_trial: Product,
    ) -> None:
        checkout_link = await create_checkout_link(
            save_fixture,
            products=[product_recurring_trial],
            success_url="https://example.com/success",
            user_metadata={"key": "value"},
        )
        checkout = await checkout_service.checkout_link_create(session, checkout_link)

        assert checkout.product == product_recurring_trial
        assert checkout.products == [product_recurring_trial]
        assert checkout.trial_interval is None
        assert checkout.trial_interval_count is None
        assert checkout.trial_end is not None

    async def test_valid_set_trial(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_recurring_trial: Product,
    ) -> None:
        checkout_link = await create_checkout_link(
            save_fixture,
            products=[product_recurring_trial],
            success_url="https://example.com/success",
            user_metadata={"key": "value"},
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
        )
        checkout = await checkout_service.checkout_link_create(session, checkout_link)

        assert checkout.product == product_recurring_trial
        assert checkout.products == [product_recurring_trial]
        assert checkout.trial_interval == TrialInterval.day
        assert checkout.trial_interval_count == 7
        assert checkout.trial_end is not None

    async def test_query_prefill_customer_email_trial_already_redeemed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product_recurring_trial: Product,
        customer: Customer,
    ) -> None:
        organization.subscription_settings["prevent_trial_abuse"] = True
        await save_fixture(organization)
        assert customer.email is not None
        await create_trial_redemption(
            save_fixture, customer=customer, customer_email=customer.email
        )
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_recurring_trial]
        )

        checkout = await checkout_service.checkout_link_create(
            session, checkout_link, query_prefill={"customer_email": customer.email}
        )

        assert checkout.allow_trial is False
        assert checkout.trial_end is None

    async def test_query_prefill_discount_code_invalid(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time: Product,
    ) -> None:
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_one_time]
        )

        checkout = await checkout_service.checkout_link_create(
            session,
            checkout_link,
            query_prefill={"discount_code": "INVALID_CODE"},
        )

        assert checkout.discount is None

    async def test_query_prefill_customer_email_invalid(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time: Product,
    ) -> None:
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_one_time]
        )

        checkout = await checkout_service.checkout_link_create(
            session,
            checkout_link,
            query_prefill={"customer_email": "not-an-email"},
        )

        assert checkout.customer_email is None

    async def test_query_prefill_amount_custom_price(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time_custom_price: Product,
    ) -> None:
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_one_time_custom_price]
        )

        checkout = await checkout_service.checkout_link_create(
            session,
            checkout_link,
            query_prefill={"amount": "1000"},
        )

        assert checkout.amount == 1000

    async def test_query_prefill_multiple_fields(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        discount_fixed_once: Discount,
    ) -> None:
        # Create a custom field for the product
        company_field = await create_custom_field(
            save_fixture,
            type=CustomFieldType.text,
            slug="company",
            organization=organization,
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            attached_custom_fields=[(company_field, False)],
        )

        checkout_link = await create_checkout_link(save_fixture, products=[product])
        checkout = await checkout_service.checkout_link_create(
            session,
            checkout_link,
            query_prefill={
                "customer_email": "test@example.com",
                "customer_name": "John Doe",
                "discount_code": discount_fixed_once.code,
                "custom_field_data": {
                    "company": "Acme Inc",
                    "invalid_field": "This should be ignored",
                },
            },
        )

        assert checkout.customer_email == "test@example.com"
        assert checkout.customer_name == "John Doe"
        assert checkout.discount == discount_fixed_once
        assert checkout.custom_field_data == {"company": "Acme Inc"}
        assert "invalid_field" not in checkout.custom_field_data

    async def test_query_prefill_discount_code_when_disallowed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time: Product,
        discount_fixed_once: Discount,
    ) -> None:
        checkout_link = await create_checkout_link(
            save_fixture, products=[product_one_time]
        )
        checkout_link.allow_discount_codes = False
        await save_fixture(checkout_link)

        checkout = await checkout_service.checkout_link_create(
            session,
            checkout_link,
            query_prefill={"discount_code": discount_fixed_once.code},
        )

        assert checkout.allow_discount_codes is False
        assert checkout.discount is None

    async def test_query_prefill_discount_code_overwrites_preset_when_disallowed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time: Product,
        discount_fixed_once: Discount,
        discount_percentage_50: Discount,
    ) -> None:
        checkout_link = await create_checkout_link(
            save_fixture,
            products=[product_one_time],
            discount=discount_percentage_50,
        )
        checkout_link.allow_discount_codes = False
        await save_fixture(checkout_link)

        checkout = await checkout_service.checkout_link_create(
            session,
            checkout_link,
            query_prefill={"discount_code": discount_fixed_once.code},
        )

        assert checkout.allow_discount_codes is False
        # Preset discount should survive; customer code should NOT be applied
        assert checkout.discount == discount_percentage_50
        assert checkout.discount != discount_fixed_once

    @pytest.mark.parametrize(
        ("ip_country", "product_currencies", "expected_currency"),
        [
            (None, ["usd", "eur"], "usd"),
            ("FR", ["usd", "eur"], "eur"),
            ("FR", ["usd"], "usd"),
            ("CN", ["usd", "eur"], "usd"),
        ],
    )
    async def test_multi_currencies_auto(
        self,
        ip_country: str | None,
        product_currencies: list[str],
        expected_currency: str,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            prices=[(1000, currency) for currency in product_currencies],
        )
        mocker.patch.object(
            checkout_service, "_get_ip_country", return_value=ip_country
        )

        checkout_link = await create_checkout_link(
            save_fixture,
            products=[product],
            success_url="https://example.com/success",
            user_metadata={"key": "value"},
        )
        checkout = await checkout_service.checkout_link_create(session, checkout_link)

        assert checkout.product == product
        price = checkout.product_price
        assert price is not None
        assert price.price_currency == expected_currency
        assert checkout.products == [product]
        assert checkout.currency == expected_currency
        assert checkout.success_url == "https://example.com/success"
        assert checkout.user_metadata == {"key": "value"}


@pytest.mark.anyio
class TestGetByClientSecret:
    async def test_returns_checkout_when_org_can_authenticate(
        self,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        result = await checkout_service.get_by_client_secret(
            session, checkout_one_time_fixed.client_secret
        )

        assert result.id == checkout_one_time_fixed.id

    async def test_raises_not_permitted_for_blocked_organization(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        checkout_one_time_fixed.organization.set_status(OrganizationStatus.BLOCKED)
        await save_fixture(checkout_one_time_fixed.organization)

        with pytest.raises(NotPermitted):
            await checkout_service.get_by_client_secret(
                session, checkout_one_time_fixed.client_secret
            )

    async def test_raises_expired_before_not_permitted_for_blocked_organization(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        checkout_one_time_fixed.expires_at = utc_now() - timedelta(days=1)
        checkout_one_time_fixed.organization.set_status(OrganizationStatus.BLOCKED)
        await save_fixture(checkout_one_time_fixed)
        await save_fixture(checkout_one_time_fixed.organization)

        with pytest.raises(ExpiredCheckoutError):
            await checkout_service.get_by_client_secret(
                session, checkout_one_time_fixed.client_secret
            )

    async def test_raises_not_permitted_for_soft_deleted_organization(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        checkout_one_time_fixed.organization.deleted_at = utc_now()
        await save_fixture(checkout_one_time_fixed.organization)

        with pytest.raises(NotPermitted):
            await checkout_service.get_by_client_secret(
                session, checkout_one_time_fixed.client_secret
            )


@pytest.mark.anyio
class TestGetPublicByClientSecret:
    @pytest.mark.parametrize(
        "checkout_parametrization_helper",
        [
            "checkout_multiple_products",
            "checkout_ad_hoc_prices",
            "checkout_discount_fixed",
            "checkout_confirmed_recurring_upgrade",
            "checkout_metered",
        ],
        indirect=True,
    )
    async def test_serializes_like_full_load(
        self, session: AsyncSession, checkout_parametrization_helper: Checkout
    ) -> None:
        client_secret = checkout_parametrization_helper.client_secret

        session.expunge_all()
        full = CheckoutPublic.model_validate(
            await checkout_service.get_by_client_secret(session, client_secret)
        )
        session.expunge_all()
        public = CheckoutPublic.model_validate(
            await checkout_service.get_public_by_client_secret(session, client_secret)
        )

        for version in VERSIONS:
            with api_version_context(version):
                assert public.model_dump(mode="json") == full.model_dump(mode="json")


@pytest.mark.anyio
class TestUpdate:
    async def test_not_existing_product(
        self,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.update(
                session,
                checkout_one_time_fixed,
                CheckoutUpdate(
                    product_id=uuid.uuid4(),
                ),
            )

    async def test_product_not_on_checkout(
        self,
        session: AsyncSession,
        product_one_time_custom_price: Product,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.update(
                session,
                checkout_one_time_fixed,
                CheckoutUpdate(product_id=product_one_time_custom_price.id),
            )

    async def test_price_of_composed_product(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_fixed_seat: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture, products=[product_fixed_seat], seats=5
        )
        for price in product_fixed_seat.prices:
            with pytest.raises(PolarRequestValidationError):
                await checkout_service.update(
                    session,
                    checkout,
                    legacy_schemas.CheckoutUpdate(
                        product_id=product_fixed_seat.id, product_price_id=price.id
                    ),
                )

    @pytest.mark.parametrize("amount", [10, 25, 49])
    async def test_amount_update_stripe_gap(
        self,
        amount: int,
        session: AsyncSession,
        checkout_one_time_custom: Checkout,
    ) -> None:
        # Amounts 1-49 are in the "Stripe gap" - too low for Stripe but not free
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.update(
                session,
                checkout_one_time_custom,
                CheckoutUpdate(
                    amount=amount,
                ),
            )

    @pytest.mark.parametrize("amount", [500, 10000])
    async def test_amount_update_invalid_limits(
        self,
        amount: int,
        save_fixture: SaveFixture,
        session: AsyncSession,
        checkout_one_time_custom: Checkout,
    ) -> None:
        assert has_product_checkout(checkout_one_time_custom)
        price = checkout_one_time_custom.product.prices[0]
        assert isinstance(price, ProductPriceCustom)
        price.minimum_amount = 1000
        price.maximum_amount = 5000
        await save_fixture(price)

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.update(
                session,
                checkout_one_time_custom,
                CheckoutUpdate(
                    amount=amount,
                ),
            )

    async def test_not_open(
        self,
        session: AsyncSession,
        checkout_confirmed_one_time: Checkout,
    ) -> None:
        with pytest.raises(NotOpenCheckout):
            await checkout_service.update(
                session,
                checkout_confirmed_one_time,
                CheckoutUpdate(
                    customer_email="customer@example.com",
                ),
            )

    @pytest.mark.parametrize(
        ("initial_values", "updated_values"),
        [
            ({"customer_billing_address": None}, {"customer_tax_id": "FR61954506077"}),
            (
                {
                    "customer_tax_id": ("FR61954506077", TaxIDFormat.eu_vat),
                    "customer_billing_address": {"country": "FR"},
                },
                {"customer_billing_address": {"country": "US"}},
            ),
            (
                {},
                {
                    "customer_tax_id": "123",
                    "customer_billing_address": {"country": "FR"},
                },
            ),
        ],
    )
    async def test_invalid_tax_id(
        self,
        initial_values: dict[str, Any],
        updated_values: dict[str, Any],
        save_fixture: SaveFixture,
        session: AsyncSession,
        checkout_recurring_fixed: Checkout,
    ) -> None:
        for key, value in initial_values.items():
            setattr(checkout_recurring_fixed, key, value)
        await save_fixture(checkout_recurring_fixed)

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.update(
                session,
                checkout_recurring_fixed,
                CheckoutUpdate.model_validate(updated_values),
            )

    async def test_invalid_discount_id(
        self,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.update(
                session,
                checkout_one_time_fixed,
                CheckoutUpdate(
                    discount_id=uuid.uuid4(),
                ),
            )

    async def test_invalid_discount_code(
        self,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.update(
                session,
                checkout_one_time_fixed,
                CheckoutUpdatePublic(
                    discount_code="invalid",
                ),
            )

    @pytest.mark.parametrize(
        ("prior_email", "current_email"),
        [
            ("customer@example.com", "customer@example.com"),
            ("first.last+old@googlemail.com", "firstlast@gmail.com"),
        ],
    )
    async def test_discount_code_per_customer_limit_reached(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product: Product,
        checkout_one_time_fixed: Checkout,
        prior_email: str,
        current_email: str,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=10_000,
            duration=DiscountDuration.once,
            organization=organization,
            code="LIMITEDPERCUSTOMER",
            max_redemptions_per_customer=1,
        )
        prior_customer = await create_customer(
            save_fixture, organization=organization, email=prior_email
        )
        prior_checkout = await create_checkout(
            save_fixture,
            products=[product],
            customer=prior_customer,
            discount=discount,
        )
        prior_checkout.customer_email = prior_email
        await save_fixture(prior_checkout)
        await create_discount_redemption(
            save_fixture, discount=discount, checkout=prior_checkout
        )

        with pytest.raises(DiscountRedemptionLimitReached):
            await checkout_service.update(
                session,
                checkout_one_time_fixed,
                CheckoutUpdatePublic(
                    discount_code=discount.code,
                    customer_email=current_email,
                ),
            )

    async def test_invalid_discount_id_not_applicable(
        self,
        session: AsyncSession,
        checkout_one_time_free: Checkout,
        discount_fixed_once: Discount,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.update(
                session,
                checkout_one_time_free,
                CheckoutUpdate(discount_id=discount_fixed_once.id),
            )

    async def test_invalid_discount_code_not_applicable(
        self,
        session: AsyncSession,
        checkout_one_time_free: Checkout,
        discount_fixed_once: Discount,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.update(
                session,
                checkout_one_time_free,
                CheckoutUpdatePublic(discount_code=discount_fixed_once.code),
            )

    async def test_valid_product_change(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        checkout_recurring_fixed: Checkout,
    ) -> None:
        new_product = await create_product(
            save_fixture,
            organization=product.organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(4242, "usd")],
        )
        checkout_recurring_fixed.checkout_products.append(
            CheckoutProduct(product=new_product, order=1, ad_hoc_prices=[])
        )
        await save_fixture(checkout_recurring_fixed)

        checkout = await checkout_service.update(
            session,
            checkout_recurring_fixed,
            CheckoutUpdate(
                product_id=new_product.id,
            ),
        )

        new_price = new_product.prices[0]
        assert isinstance(new_price, ProductPriceFixed)

        assert checkout.product_price == new_price
        assert checkout.product == new_product
        assert checkout.amount == new_price.price_amount
        assert checkout.currency == new_price.price_currency

    async def test_valid_product_change_applicable_discount(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        checkout_recurring_fixed: Checkout,
    ) -> None:
        """
        If the Checkout has a discount applicable to the new product,
        the discount should be carried over.
        """
        discount = await create_discount(
            save_fixture,
            type=DiscountType.fixed,
            amounts={"usd": 1000},
            duration=DiscountDuration.forever,
            organization=product.organization,
        )
        new_product = await create_product(
            save_fixture,
            organization=product.organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(4242, "usd")],
        )

        checkout_recurring_fixed.checkout_products.append(
            CheckoutProduct(product=new_product, order=1, ad_hoc_prices=[])
        )
        checkout_recurring_fixed.discount = discount
        await save_fixture(checkout_recurring_fixed)

        checkout = await checkout_service.update(
            session,
            checkout_recurring_fixed,
            CheckoutUpdate(
                product_id=new_product.id,
            ),
        )

        new_price = new_product.prices[0]
        assert isinstance(new_price, ProductPriceFixed)
        assert checkout.discount == discount

    async def test_valid_product_change_not_applicable_discount(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        checkout_recurring_fixed: Checkout,
    ) -> None:
        """
        If the Checkout has a discount that is not applicable to the new product,
        the discount should be removed.
        """
        discount = await create_discount(
            save_fixture,
            type=DiscountType.fixed,
            amounts={"usd": 1000},
            duration=DiscountDuration.forever,
            organization=product.organization,
            products=[product],
        )
        new_product = await create_product(
            save_fixture,
            organization=product.organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(4242, "usd")],
        )

        checkout_recurring_fixed.checkout_products.append(
            CheckoutProduct(product=new_product, order=1, ad_hoc_prices=[])
        )
        checkout_recurring_fixed.discount = discount
        await save_fixture(checkout_recurring_fixed)

        checkout = await checkout_service.update(
            session,
            checkout_recurring_fixed,
            CheckoutUpdate(
                product_id=new_product.id,
            ),
        )

        new_price = new_product.prices[0]
        assert isinstance(new_price, ProductPriceFixed)

        assert checkout.product_price == new_price
        assert checkout.product == new_product
        assert checkout.amount == new_price.price_amount
        assert checkout.currency == new_price.price_currency
        assert checkout.discount is None

    async def test_valid_fixed_price_amount_update(
        self,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        checkout = await checkout_service.update(
            session,
            checkout_one_time_fixed,
            CheckoutUpdate(
                amount=4242,
            ),
        )

        price = checkout_one_time_fixed.product_price
        assert isinstance(price, ProductPriceFixed)
        assert checkout.amount == price.price_amount

    async def test_valid_custom_price_amount_update(
        self,
        session: AsyncSession,
        checkout_one_time_custom: Checkout,
    ) -> None:
        checkout = await checkout_service.update(
            session,
            checkout_one_time_custom,
            CheckoutUpdate(
                amount=4242,
            ),
        )
        assert checkout.amount == 4242

    async def test_valid_free_price_amount_update(
        self,
        session: AsyncSession,
        checkout_one_time_free: Checkout,
    ) -> None:
        checkout = await checkout_service.update(
            session,
            checkout_one_time_free,
            CheckoutUpdate(
                amount=4242,
            ),
        )

        price = checkout_one_time_free.product_price
        assert isinstance(price, ProductPriceFixed)
        assert price.is_free
        assert checkout.amount == 0
        assert checkout.currency == "usd"

    async def test_valid_tax_id(
        self,
        session: AsyncSession,
        checkout_one_time_custom: Checkout,
    ) -> None:
        checkout = await checkout_service.update(
            session,
            checkout_one_time_custom,
            CheckoutUpdate(
                customer_billing_address=AddressInput.model_validate({"country": "FR"}),
                customer_tax_id="FR61954506077",
            ),
        )

        assert checkout.customer_tax_id == ("FR61954506077", TaxIDFormat.eu_vat)
        assert checkout.customer_tax_id_number == "FR61954506077"

    async def test_valid_unset_tax_id(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        checkout_one_time_custom: Checkout,
    ) -> None:
        checkout_one_time_custom.customer_tax_id = ("FR61954506077", TaxIDFormat.eu_vat)
        await save_fixture(checkout_one_time_custom)

        checkout = await checkout_service.update(
            session,
            checkout_one_time_custom,
            CheckoutUpdate(
                customer_billing_address=AddressInput.model_validate({"country": "US"}),
                customer_tax_id=None,
            ),
        )

        assert checkout.customer_tax_id is None
        assert checkout.customer_tax_id_number is None
        assert checkout.customer_billing_address is not None
        assert checkout.customer_billing_address.country == "US"

    async def test_disabling_business_customer_clears_tax_id(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        checkout_one_time_custom: Checkout,
    ) -> None:
        checkout_one_time_custom.is_business_customer = True
        checkout_one_time_custom.customer_billing_name = "ACME Inc."
        checkout_one_time_custom.customer_tax_id = (
            "FR61954506077",
            TaxIDFormat.eu_vat,
        )
        await save_fixture(checkout_one_time_custom)

        checkout = await checkout_service.update(
            session,
            checkout_one_time_custom,
            CheckoutUpdate(is_business_customer=False),
        )

        assert checkout.is_business_customer is False
        assert checkout.customer_tax_id is None
        assert checkout.customer_tax_id_number is None
        assert checkout.customer_billing_name is None

    async def test_disabling_business_customer_clears_billing_name_sent_in_request(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        checkout_one_time_custom: Checkout,
    ) -> None:
        checkout_one_time_custom.is_business_customer = True
        checkout_one_time_custom.customer_billing_name = "ACME Inc."
        await save_fixture(checkout_one_time_custom)

        checkout = await checkout_service.update(
            session,
            checkout_one_time_custom,
            CheckoutUpdate(
                is_business_customer=False,
                customer_billing_name="ACME Inc.",
            ),
        )

        assert checkout.is_business_customer is False
        assert checkout.customer_billing_name is None

    async def test_silent_calculate_tax_error(
        self,
        session: AsyncSession,
        calculate_tax_mock: AsyncMock,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        calculate_tax_mock.side_effect = TaxCalculationLogicalError("ERROR")

        checkout = await checkout_service.update(
            session,
            checkout_one_time_fixed,
            CheckoutUpdate(
                customer_billing_address=AddressInput.model_validate({"country": "US"}),
            ),
        )

        assert checkout.tax_amount is None
        assert checkout.tax_processor_id is None
        assert checkout.tax_breakdown is None
        assert checkout.customer_billing_address is not None
        assert checkout.customer_billing_address.country == "US"

    @pytest.mark.parametrize(
        ("tax_behavior", "amount", "tax_amount", "expected_net_amount"),
        [
            (TaxBehavior.exclusive, 1000, 100, 1000),
            (TaxBehavior.inclusive, 1000, 100, 900),
        ],
    )
    async def test_valid_calculate_tax(
        self,
        tax_behavior: TaxBehavior,
        amount: int,
        tax_amount: int,
        expected_net_amount: int,
        save_fixture: SaveFixture,
        session: AsyncSession,
        calculate_tax_mock: AsyncMock,
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            prices=[(amount, "usd")],
        )
        checkout = await create_checkout(save_fixture, products=[product])
        calculate_tax_mock.return_value = (
            {
                "processor_id": "TAX_PROCESSOR_ID",
                "amount": tax_amount,
                "tax_behavior": tax_behavior,
                "tax_breakdown": [
                    {
                        "rate_type": "percentage",
                        "rate": 0.2,
                        "display_name": "Tax",
                        "country": "US",
                        "state": None,
                        "subdivision": None,
                        "amount": tax_amount,
                        "taxability_reason": TaxabilityReason.standard_rated,
                    }
                ],
            },
            TaxProcessor.numeral,
        )

        checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(
                customer_billing_address=AddressInput.model_validate({"country": "FR"}),
            ),
        )

        assert checkout.tax_amount == tax_amount
        assert checkout.net_amount == expected_net_amount
        assert checkout.total_amount == expected_net_amount + tax_amount
        assert checkout.tax_behavior == tax_behavior
        assert checkout.tax_processor_id == "TAX_PROCESSOR_ID"
        assert checkout.tax_breakdown == [
            {
                "rate_type": "percentage",
                "rate": 0.2,
                "display_name": "Tax",
                "country": "US",
                "state": None,
                "subdivision": None,
                "amount": tax_amount,
                "taxability_reason": TaxabilityReason.standard_rated,
            }
        ]
        assert checkout.customer_billing_address is not None
        assert checkout.customer_billing_address.country == "FR"

    async def test_ignore_email_update_if_customer_set(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        checkout_one_time_fixed.customer = customer
        checkout_one_time_fixed.customer_email = customer.email
        await save_fixture(checkout_one_time_fixed)

        checkout = await checkout_service.update(
            session,
            checkout_one_time_fixed,
            CheckoutUpdate(customer_email="updatedemail@example.com"),
        )

        assert checkout.customer_email == customer.email

    async def test_valid_metadata(
        self,
        session: AsyncSession,
        checkout_one_time_free: Checkout,
    ) -> None:
        checkout = await checkout_service.update(
            session,
            checkout_one_time_free,
            CheckoutUpdate(
                metadata={"key": "value"},
            ),
        )

        assert checkout.user_metadata == {"key": "value"}

    async def test_valid_metadata_reset(
        self,
        session: AsyncSession,
        checkout_one_time_free: Checkout,
    ) -> None:
        checkout = await checkout_service.update(
            session,
            checkout_one_time_free,
            CheckoutUpdate(metadata={}),
        )

        assert checkout.user_metadata == {}

    async def test_valid_metadata_untouched(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        checkout_one_time_free: Checkout,
    ) -> None:
        checkout_one_time_free.user_metadata = {"key": "value"}
        await save_fixture(checkout_one_time_free)

        checkout = await checkout_service.update(
            session, checkout_one_time_free, CheckoutUpdate()
        )

        assert checkout.user_metadata == {"key": "value"}

    async def test_valid_customer_metadata(
        self,
        session: AsyncSession,
        checkout_one_time_free: Checkout,
    ) -> None:
        checkout = await checkout_service.update(
            session,
            checkout_one_time_free,
            CheckoutUpdate(
                customer_metadata={"key": "value"},
            ),
        )

        assert checkout.customer_metadata == {"key": "value"}

    @pytest.mark.parametrize(
        "custom_field_data",
        [pytest.param({"text": "abc", "select": "c"}, id="invalid select")],
    )
    async def test_invalid_custom_field_data(
        self,
        custom_field_data: dict[str, Any],
        session: AsyncSession,
        checkout_custom_fields: Checkout,
    ) -> None:
        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.update(
                session,
                checkout_custom_fields,
                CheckoutUpdate(custom_field_data=custom_field_data),
            )

        for error in e.value.errors():
            assert error["loc"][0:2] == ("body", "custom_field_data")

    async def test_valid_custom_field_data(
        self, session: AsyncSession, checkout_custom_fields: Checkout
    ) -> None:
        checkout = await checkout_service.update(
            session,
            checkout_custom_fields,
            CheckoutUpdate(
                custom_field_data={"text": "abc", "select": "a"},
            ),
        )

        assert checkout.custom_field_data == {"text": "abc", "select": "a"}

    async def test_valid_missing_required_custom_field(
        self, session: AsyncSession, checkout_custom_fields: Checkout
    ) -> None:
        checkout = await checkout_service.update(
            session,
            checkout_custom_fields,
            CheckoutUpdate(
                custom_field_data={"text": "abc"},
            ),
        )

        assert checkout.custom_field_data == {"text": "abc"}

    async def test_custom_field_data_preserved_when_unset(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        checkout_custom_fields: Checkout,
    ) -> None:
        checkout_custom_fields.custom_field_data = {"text": "abc", "select": "a"}
        await save_fixture(checkout_custom_fields)

        checkout = await checkout_service.update(
            session,
            checkout_custom_fields,
            CheckoutUpdate(),
        )

        assert checkout.custom_field_data == {"text": "abc", "select": "a"}

    async def test_custom_field_data_merged_on_partial_update(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        checkout_custom_fields: Checkout,
    ) -> None:
        checkout_custom_fields.custom_field_data = {"text": "abc", "select": "a"}
        await save_fixture(checkout_custom_fields)

        checkout = await checkout_service.update(
            session,
            checkout_custom_fields,
            CheckoutUpdate(custom_field_data={"text": "updated"}),
        )

        assert checkout.custom_field_data == {"text": "updated", "select": "a"}

    async def test_valid_embed_origin(
        self,
        session: AsyncSession,
        checkout_one_time_free: Checkout,
    ) -> None:
        checkout = await checkout_service.update(
            session,
            checkout_one_time_free,
            CheckoutUpdate(
                embed_origin="https://example.com",
            ),
        )

        assert checkout.embed_origin == "https://example.com"

    async def test_valid_tax_not_applicable(
        self,
        session: AsyncSession,
        checkout_tax_not_applicable: Checkout,
    ) -> None:
        checkout = await checkout_service.update(
            session,
            checkout_tax_not_applicable,
            CheckoutUpdate(
                customer_billing_address=AddressInput.model_validate({"country": "FR"}),
            ),
        )

        assert checkout.tax_amount == 0
        assert checkout.tax_processor_id is None
        assert checkout.customer_billing_address is not None
        assert checkout.customer_billing_address.country == "FR"

    async def test_valid_discount_id(
        self,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
        discount_fixed_once: Discount,
    ) -> None:
        checkout = await checkout_service.update(
            session,
            checkout_one_time_fixed,
            CheckoutUpdate(
                discount_id=discount_fixed_once.id,
            ),
        )

        assert checkout.discount == discount_fixed_once

        price = checkout_one_time_fixed.product_price
        assert isinstance(price, ProductPriceFixed)
        assert checkout.amount == price.price_amount
        assert (
            checkout.net_amount
            == price.price_amount
            - discount_fixed_once.get_discount_amount(
                price.price_amount, checkout.currency
            )
        )

    async def test_valid_discount_code(
        self,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
        discount_fixed_once: Discount,
    ) -> None:
        checkout = await checkout_service.update(
            session,
            checkout_one_time_fixed,
            CheckoutUpdatePublic(
                discount_code=discount_fixed_once.code,
            ),
        )

        assert checkout.discount == discount_fixed_once

        price = checkout_one_time_fixed.product_price
        assert isinstance(price, ProductPriceFixed)
        assert checkout.amount == price.price_amount
        assert (
            checkout.net_amount
            == price.price_amount
            - discount_fixed_once.get_discount_amount(
                price.price_amount, checkout.currency
            )
        )

    @pytest.mark.parametrize(
        "pad",
        [
            pytest.param(" ", id="single_space"),
            pytest.param("  ", id="double_space"),
            pytest.param(" \t", id="mixed_space_tab"),
            pytest.param("\t", id="tab"),
        ],
    )
    async def test_valid_discount_code_with_whitespace(
        self,
        pad: str,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
        discount_fixed_once: Discount,
    ) -> None:
        checkout = await checkout_service.update(
            session,
            checkout_one_time_fixed,
            CheckoutUpdatePublic(
                discount_code=f"{pad}{discount_fixed_once.code}{pad}",
            ),
        )

        assert checkout.discount == discount_fixed_once

    async def test_payment_method_updates_billing_address_fields(
        self,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        checkout = await checkout_service.update(
            session,
            checkout_one_time_fixed,
            CheckoutUpdatePublic(payment_method_type="upi"),
        )

        assert checkout.payment_method_type == "upi"
        assert (
            checkout.billing_address_fields["line1"] == BillingAddressFieldMode.required
        )
        assert (
            checkout.billing_address_fields["city"] == BillingAddressFieldMode.required
        )
        assert (
            checkout.billing_address_fields["postal_code"]
            == BillingAddressFieldMode.required
        )

        checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdatePublic(payment_method_type="card"),
        )

        assert checkout.payment_method_type == "card"
        assert (
            checkout.billing_address_fields["line1"] == BillingAddressFieldMode.disabled
        )

    async def test_full_discount_resets_is_business_customer(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
        discount_percentage_100: Discount,
    ) -> None:
        checkout_one_time_fixed.is_business_customer = True
        await save_fixture(checkout_one_time_fixed)

        assert checkout_one_time_fixed.is_business_customer is True
        assert checkout_one_time_fixed.is_payment_form_required is True

        checkout = await checkout_service.update(
            session,
            checkout_one_time_fixed,
            CheckoutUpdatePublic(
                discount_code=discount_percentage_100.code,
            ),
        )

        assert checkout.discount == discount_percentage_100
        assert checkout.is_payment_form_required is False
        assert checkout.is_business_customer is False

    async def test_full_discount_clears_business_tax_fields(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
        discount_percentage_100: Discount,
    ) -> None:
        checkout_one_time_fixed.is_business_customer = True
        checkout_one_time_fixed.customer_billing_name = "ACME Inc."
        checkout_one_time_fixed.customer_billing_address = AddressInput.model_validate(
            {"country": "FR"}
        )
        checkout_one_time_fixed.customer_tax_id = (
            "FR61954506077",
            TaxIDFormat.eu_vat,
        )
        await save_fixture(checkout_one_time_fixed)

        checkout = await checkout_service.update(
            session,
            checkout_one_time_fixed,
            CheckoutUpdatePublic(discount_code=discount_percentage_100.code),
        )

        assert checkout.is_business_customer is False
        assert checkout.customer_tax_id is None
        assert checkout.customer_billing_name is None

    async def test_full_discount_resets_payment_method(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
        discount_percentage_100: Discount,
    ) -> None:
        checkout_one_time_fixed.payment_method_type = "upi"
        await save_fixture(checkout_one_time_fixed)

        assert checkout_one_time_fixed.is_billing_address_required is True

        checkout = await checkout_service.update(
            session,
            checkout_one_time_fixed,
            CheckoutUpdatePublic(
                discount_code=discount_percentage_100.code,
            ),
        )

        assert checkout.is_payment_form_required is False
        assert checkout.payment_method_type is None
        assert checkout.is_billing_address_required is False

    async def test_multiple_subscriptions_allowed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        checkout_recurring_fixed: Checkout,
        customer: Customer,
    ) -> None:
        assert has_product_checkout(checkout_recurring_fixed)
        organization.subscription_settings = {
            **organization.subscription_settings,
            "allow_multiple_subscriptions": True,
        }
        await save_fixture(organization)

        await create_active_subscription(
            save_fixture, product=checkout_recurring_fixed.product, customer=customer
        )

        checkout = await checkout_service.update(
            session,
            checkout_recurring_fixed,
            CheckoutUpdate(customer_email=customer.email),
        )

        assert checkout.customer_email == customer.email

    async def test_customer_on_previous_meter_version_switches_version(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        pro_versions: tuple[Product, Product],
    ) -> None:
        pro_v1, pro_v2 = pro_versions
        checkout = await create_checkout(save_fixture, products=[pro_v2])

        checkout = await checkout_service.update(
            session, checkout, CheckoutUpdate(customer_email=customer.email)
        )
        assert (checkout.product, checkout.amount) == (pro_v1, 1000)

        checkout = await checkout_service.update(
            session, checkout, CheckoutUpdate(customer_email="someone@example.com")
        )
        assert (checkout.product, checkout.amount) == (pro_v2, 1500)

    async def test_switching_version_keeps_the_custom_amount(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
    ) -> None:
        organization.feature_settings = {"config_as_code_enabled": True}
        await save_fixture(organization)
        meters = [
            await create_meter(save_fixture, organization=organization, id=uuid.uuid4())
            for _ in range(2)
        ]
        meters[0].external_id, meters[0].is_current = "credits", False
        meters[1].external_id = "credits"
        pwyw_v1, pwyw_v2 = [
            await create_product(
                save_fixture,
                organization=organization,
                recurring_interval=None,
                external_id="pwyw",
                is_current=meter.is_current,
                prices=[(50, None, None, "usd"), (meter, Decimal(1), None, "usd")],
            )
            for meter in meters
        ]
        await save_fixture(CustomerMeter(customer=customer, meter=meters[0]))
        checkout = await create_checkout(save_fixture, products=[pwyw_v2])

        checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(customer_email=customer.email, amount=2000),
        )

        assert (checkout.product, checkout.amount) == (pwyw_v1, 2000)

    async def test_without_config_as_code_keeps_the_product(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        pro_versions: tuple[Product, Product],
    ) -> None:
        _, pro_v2 = pro_versions
        organization.feature_settings = {}
        await save_fixture(organization)
        checkout = await create_checkout(save_fixture, products=[pro_v2])

        checkout = await checkout_service.update(
            session, checkout, CheckoutUpdate(customer_email=customer.email)
        )

        assert checkout.product == pro_v2

    @pytest.mark.parametrize(
        "subscription_status",
        [
            SubscriptionStatus.active,
            SubscriptionStatus.past_due,
        ],
    )
    async def test_multiple_subscriptions_forbidden(
        self,
        subscription_status: SubscriptionStatus,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        checkout_recurring_fixed: Checkout,
        customer: Customer,
    ) -> None:
        assert has_product_checkout(checkout_recurring_fixed)
        organization.subscription_settings = {
            **organization.subscription_settings,
            "allow_multiple_subscriptions": False,
        }
        await save_fixture(organization)

        await create_subscription(
            save_fixture,
            status=subscription_status,
            product=checkout_recurring_fixed.product,
            customer=customer,
        )

        # With email update
        with pytest.raises(AlreadyActiveSubscriptionError):
            await checkout_service.update(
                session,
                checkout_recurring_fixed,
                CheckoutUpdate(customer_email=customer.email),
            )

        # With customer ID set
        checkout_recurring_fixed.customer = customer
        await save_fixture(checkout_recurring_fixed)

        with pytest.raises(AlreadyActiveSubscriptionError):
            await checkout_service.update(
                session, checkout_recurring_fixed, CheckoutUpdate()
            )

    async def test_update_seats_on_seat_based_price(
        self,
        session: AsyncSession,
        checkout_seat_based: Checkout,
    ) -> None:
        price = checkout_seat_based.product_price
        assert isinstance(price, ProductPriceSeatUnit)

        initial_seats = checkout_seat_based.seats
        assert initial_seats == 5

        checkout = await checkout_service.update(
            session,
            checkout_seat_based,
            CheckoutUpdate(seats=12),
        )

        assert checkout.seats == 12
        assert checkout.amount == price.calculate_amount(12)

    async def test_update_seats_amount_recalculation(
        self,
        session: AsyncSession,
        checkout_seat_based: Checkout,
    ) -> None:
        price = checkout_seat_based.product_price
        assert isinstance(price, ProductPriceSeatUnit)

        # Initial amount
        initial_amount = checkout_seat_based.amount
        assert initial_amount == price.calculate_amount(5)

        # Update seats to 3
        checkout = await checkout_service.update(
            session,
            checkout_seat_based,
            CheckoutUpdate(seats=3),
        )

        assert checkout.seats == 3
        assert checkout.amount == price.calculate_amount(3)
        assert checkout.amount != initial_amount

    async def test_update_seats_on_non_seat_based(
        self,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.update(
                session,
                checkout_one_time_fixed,
                CheckoutUpdate(seats=5),
            )

        errors = e.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "seats")

    async def test_update_seats_to_zero(
        self,
        session: AsyncSession,
        checkout_seat_based: Checkout,
    ) -> None:
        with pytest.raises(ValidationError):
            await checkout_service.update(
                session,
                checkout_seat_based,
                CheckoutUpdate(seats=0),
            )

    async def test_switching_to_seat_based_product_initializes_seats(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time: Product,
        product_seat_based: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_one_time, product_seat_based],
        )

        assert checkout.product == product_one_time
        assert checkout.seats is None

        updated_checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(product_id=product_seat_based.id),
        )

        assert updated_checkout.product == product_seat_based
        assert updated_checkout.seats == 1
        price = product_seat_based.prices[0]
        assert is_seat_price(price)
        assert updated_checkout.amount == price.calculate_amount(1)

    async def test_switching_from_seat_based_to_fixed_clears_seats(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time: Product,
        product_seat_based: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_one_time, product_seat_based],
            product=product_seat_based,
            seats=5,
        )

        assert checkout.product == product_seat_based
        assert checkout.seats == 5

        updated_checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(product_id=product_one_time.id),
        )

        assert updated_checkout.product == product_one_time
        assert updated_checkout.seats is None

    async def test_switching_products_preserves_seats(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_seat_based: Product,
        product_seat_based_with_min_max: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_seat_based, product_seat_based_with_min_max],
            product=product_seat_based,
            seats=5,
        )

        assert checkout.seats == 5

        updated_checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(product_id=product_seat_based_with_min_max.id),
        )

        assert updated_checkout.product == product_seat_based_with_min_max
        assert updated_checkout.seats == 5

    async def test_switching_products_clamps_seats_to_new_bounds(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_seat_based: Product,
        product_seat_based_with_max: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_seat_based, product_seat_based_with_max],
            product=product_seat_based,
            seats=15,
        )

        assert checkout.seats == 15

        updated_checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(product_id=product_seat_based_with_max.id),
        )

        assert updated_checkout.product == product_seat_based_with_max
        assert updated_checkout.seats == 10

    async def test_switching_products_preserves_locked_seats(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_seat_based: Product,
        product_seat_based_with_min_max: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_seat_based, product_seat_based_with_min_max],
            product=product_seat_based,
            seats=5,
            min_seats=5,
            max_seats=5,
        )

        assert checkout.seats == 5
        assert checkout.min_seats == 5
        assert checkout.max_seats == 5

        updated_checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(product_id=product_seat_based_with_min_max.id),
        )

        assert updated_checkout.product == product_seat_based_with_min_max
        assert updated_checkout.seats == 5
        assert updated_checkout.min_seats == 5
        assert updated_checkout.max_seats == 5

    async def test_switching_products_enforces_locked_seats_on_override(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_seat_based: Product,
        product_seat_based_with_min_max: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_seat_based, product_seat_based_with_min_max],
            product=product_seat_based,
            seats=5,
            min_seats=5,
            max_seats=5,
        )

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.update(
                session,
                checkout,
                CheckoutUpdate(product_id=product_seat_based_with_min_max.id, seats=10),
            )

    async def test_switching_products_preserves_units(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_unit_based: Product,
        product_unit_based_with_min: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_unit_based, product_unit_based_with_min],
            product=product_unit_based,
            units=5,
        )

        assert checkout.units == 5

        updated_checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(product_id=product_unit_based_with_min.id),
        )

        assert updated_checkout.product == product_unit_based_with_min
        assert updated_checkout.units == 5

    async def test_switching_products_clamps_units_to_new_bounds(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_unit_based: Product,
        product_unit_based_with_max: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_unit_based, product_unit_based_with_max],
            product=product_unit_based,
            units=15,
        )

        assert checkout.units == 15

        updated_checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(product_id=product_unit_based_with_max.id),
        )

        assert updated_checkout.product == product_unit_based_with_max
        assert updated_checkout.units == 10

    async def test_switching_products_preserves_locked_units(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_unit_based: Product,
        product_unit_based_with_min: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_unit_based, product_unit_based_with_min],
            product=product_unit_based,
            units=5,
            min_units=5,
            max_units=5,
        )

        assert checkout.units == 5
        assert checkout.min_units == 5
        assert checkout.max_units == 5

        updated_checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(product_id=product_unit_based_with_min.id),
        )

        assert updated_checkout.product == product_unit_based_with_min
        assert updated_checkout.units == 5
        assert updated_checkout.min_units == 5
        assert updated_checkout.max_units == 5

    async def test_update_seats_below_minimum(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_seat_based_with_min: Product,
    ) -> None:
        """Test that updating seats below minimum fails."""
        price = product_seat_based_with_min.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)

        checkout = await create_checkout(
            save_fixture,
            products=[product_seat_based_with_min],
            seats=5,  # Start with valid seat count
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.update(
                session,
                checkout,
                CheckoutUpdate(seats=1),  # Below minimum of 3
            )

        errors = e.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "seats")
        assert "minimum" in errors[0]["msg"].lower()

    async def test_update_seats_above_maximum(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_seat_based_with_max: Product,
    ) -> None:
        """Test that updating seats above maximum fails."""
        price = product_seat_based_with_max.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)

        checkout = await create_checkout(
            save_fixture,
            products=[product_seat_based_with_max],
            seats=5,  # Start with valid seat count
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.update(
                session,
                checkout,
                CheckoutUpdate(seats=15),  # Above maximum of 10
            )

        errors = e.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "seats")
        assert "maximum" in errors[0]["msg"].lower()

    async def test_update_seats_within_limits(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_seat_based_with_min_max: Product,
    ) -> None:
        """Test that updating seats within limits succeeds."""
        price = product_seat_based_with_min_max.prices[0]
        assert isinstance(price, ProductPriceSeatUnit)

        checkout = await create_checkout(
            save_fixture,
            products=[product_seat_based_with_min_max],
            seats=5,  # Start within range 2-20
        )

        updated_checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(seats=15),  # Still within range
        )

        assert updated_checkout.seats == 15
        assert updated_checkout.amount == price.calculate_amount(15)

    async def test_update_seats_respects_checkout_min_max_seats(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_seat_based: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_seat_based],
            seats=5,
            min_seats=3,
            max_seats=8,
        )

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.update(session, checkout, CheckoutUpdate(seats=2))

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.update(session, checkout, CheckoutUpdate(seats=10))

    async def test_update_seats_within_checkout_min_max(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_seat_based: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_seat_based],
            seats=5,
            min_seats=3,
            max_seats=10,
        )

        updated_checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(seats=7),
        )

        assert updated_checkout.seats == 7

    async def test_trial_update(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
        )

        previous_trial_end = checkout.trial_end
        assert previous_trial_end is not None

        updated_checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(trial_interval_count=14, trial_interval=TrialInterval.day),
        )

        assert updated_checkout.trial_end is not None
        assert updated_checkout.trial_end > previous_trial_end
        assert updated_checkout.active_trial_interval == TrialInterval.day
        assert updated_checkout.active_trial_interval_count == 14

    async def test_trial_disable(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_recurring_trial: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_recurring_trial],
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
        )

        assert checkout.trial_end is not None

        updated_checkout = await checkout_service.update(
            session, checkout, CheckoutUpdatePublic(allow_trial=False)
        )

        assert updated_checkout.trial_end is None
        assert updated_checkout.active_trial_interval is None
        assert updated_checkout.active_trial_interval_count is None

    async def test_trial_already_redeemed_email(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product_recurring_trial: Product,
        customer: Customer,
    ) -> None:
        organization.subscription_settings["prevent_trial_abuse"] = True
        await save_fixture(organization)
        await create_trial_redemption(
            save_fixture, customer=customer, customer_email="customer@example.com"
        )
        checkout = await create_checkout(
            save_fixture,
            products=[product_recurring_trial],
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
        )
        assert checkout.trial_end is not None

        updated_checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdatePublic(customer_email="Customer@example.com"),
        )

        assert updated_checkout.allow_trial is False
        assert updated_checkout.trial_end is None
        assert updated_checkout.active_trial_interval is None

    async def test_multi_currencies_product_change_same_currency(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time_multiple_currencies: Product,
    ) -> None:
        new_product = await create_product(
            save_fixture,
            organization=product_one_time_multiple_currencies.organization,
            recurring_interval=None,
            prices=[(4242, "eur")],
        )

        checkout = await create_checkout(
            save_fixture,
            products=[product_one_time_multiple_currencies, new_product],
            product=product_one_time_multiple_currencies,
            currency="eur",
        )

        updated_checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(
                product_id=new_product.id,
            ),
        )

        new_price = new_product.prices[0]
        assert isinstance(new_price, ProductPriceFixed)

        assert updated_checkout.product_price == new_price
        assert updated_checkout.product == new_product
        assert updated_checkout.currency == "eur"

    async def test_multi_currencies_product_change_unavailable_currency(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time_multiple_currencies: Product,
    ) -> None:
        new_product = await create_product(
            save_fixture,
            organization=product_one_time_multiple_currencies.organization,
            recurring_interval=None,
            prices=[(4242, "usd")],
        )

        checkout = await create_checkout(
            save_fixture,
            products=[product_one_time_multiple_currencies, new_product],
            product=product_one_time_multiple_currencies,
            currency="eur",
        )

        updated_checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(
                product_id=new_product.id,
            ),
        )

        new_price = new_product.prices[0]
        assert isinstance(new_price, ProductPriceFixed)

        assert updated_checkout.product_price == new_price
        assert updated_checkout.product == new_product
        assert updated_checkout.currency == "usd"

    async def test_multi_currencies_currency_change_available(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time_multiple_currencies: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_one_time_multiple_currencies],
            product=product_one_time_multiple_currencies,
            currency="eur",
        )

        updated_checkout = await checkout_service.update(
            session,
            checkout,
            CheckoutUpdate(currency=PresentmentCurrency.usd),
        )

        assert updated_checkout.product == product_one_time_multiple_currencies
        price = updated_checkout.product_price
        assert price is not None
        assert price.price_currency == "usd"
        assert updated_checkout.currency == "usd"

    async def test_multi_currencies_currency_change_unavailable(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_one_time],
            product=product_one_time,
            currency="usd",
        )

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.update(
                session,
                checkout,
                CheckoutUpdate(currency=PresentmentCurrency.eur),
            )


@pytest.mark.anyio
class TestConfirm:
    @pytest.mark.parametrize(
        ("payload", "missing_fields"),
        [
            (
                {},
                {
                    ("customer_email",),
                    ("customer_billing_address",),
                    ("customer_billing_address", "country"),
                    ("confirmation_token_id",),
                },
            ),
            (
                {"confirmation_token_id": "CONFIRMATION_TOKEN_ID"},
                {
                    ("customer_email",),
                    ("customer_billing_address",),
                    ("customer_billing_address", "country"),
                },
            ),
            pytest.param(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {"country": "US"},
                },
                {
                    ("customer_billing_address", "state"),
                    ("customer_billing_address", "line1"),
                    ("customer_billing_address", "city"),
                    ("customer_billing_address", "postal_code"),
                },
                id="missing US state and address",
            ),
            pytest.param(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {
                        "country": "US",
                        "state": "NY",
                    },
                },
                {
                    ("customer_billing_address", "line1"),
                    ("customer_billing_address", "city"),
                    ("customer_billing_address", "postal_code"),
                },
                id="missing US address",
            ),
            pytest.param(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {
                        "country": "CA",
                    },
                },
                {
                    ("customer_billing_address", "state"),
                },
                id="missing CA state",
            ),
        ],
    )
    async def test_missing_required_field(
        self,
        payload: dict[str, str],
        missing_fields: set[tuple[str, ...]],
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        confirmation_token = MagicMock(spec=stripe_lib.ConfirmationToken)
        confirmation_token.payment_method_preview = MagicMock()
        confirmation_token.payment_method_preview.billing_details = MagicMock()
        confirmation_token.payment_method_preview.billing_details.name = None
        confirmation_token.payment_method_preview.type = "card"
        confirmation_token.payment_method_preview.card = None
        stripe_service_mock.get_confirmation_token.return_value = confirmation_token

        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_one_time_fixed,
                CheckoutConfirmStripe.model_validate(payload),
            )

        errors = e.value.errors()
        error_locations = {error["loc"] for error in errors}
        for missing_field in missing_fields:
            assert ("body", *missing_field) in error_locations

    async def test_price_changed_for_the_customer(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        customer: Customer,
        pro_versions: tuple[Product, Product],
    ) -> None:
        _, pro_v2 = pro_versions
        checkout = await create_checkout(save_fixture, products=[pro_v2])

        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout,
                CheckoutConfirmStripe(
                    confirmation_token_id="CONFIRMATION_TOKEN_ID",
                    customer_email=customer.email,
                ),
            )

        assert e.value.errors()[0]["loc"] == ("body", "customer_email")

    async def test_full_billing_address_required_for_payment_method(
        self,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        confirmation_token = MagicMock(spec=stripe_lib.ConfirmationToken)
        confirmation_token.payment_method_preview = MagicMock()
        confirmation_token.payment_method_preview.billing_details = MagicMock()
        confirmation_token.payment_method_preview.billing_details.name = None
        confirmation_token.payment_method_preview.type = "card"
        confirmation_token.payment_method_preview.card = None
        stripe_service_mock.get_confirmation_token.return_value = confirmation_token

        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_one_time_fixed,
                CheckoutConfirmStripe.model_validate(
                    {
                        "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "payment_method_type": "upi",
                        "customer_billing_address": {"country": "IN"},
                    }
                ),
            )

        errors = e.value.errors()
        error_locations = {error["loc"] for error in errors}
        assert ("body", "customer_billing_address") in error_locations

    async def test_wallet_name_from_confirmation_token(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        """Wallet payments (Apple Pay, Google Pay, Link) extract the customer
        name from the Stripe confirmation token when the field is not provided."""
        confirmation_token = MagicMock(spec=stripe_lib.ConfirmationToken)
        confirmation_token.payment_method_preview = MagicMock()
        confirmation_token.payment_method_preview.billing_details = MagicMock()
        confirmation_token.payment_method_preview.billing_details.name = "Beppe Boris"
        confirmation_token.payment_method_preview.type = "card"
        confirmation_token.payment_method_preview.card = None
        stripe_service_mock.get_confirmation_token.return_value = confirmation_token
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer_name == "Beppe Boris"

    async def test_wallet_name_missing_succeeds(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        """Checkout succeeds even when confirmation token has no name,
        since customer_name is optional."""
        confirmation_token = MagicMock(spec=stripe_lib.ConfirmationToken)
        confirmation_token.payment_method_preview = MagicMock()
        confirmation_token.payment_method_preview.billing_details = MagicMock()
        confirmation_token.payment_method_preview.billing_details.name = None
        confirmation_token.payment_method_preview.type = "card"
        confirmation_token.payment_method_preview.card = None
        stripe_service_mock.get_confirmation_token.return_value = confirmation_token
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer_name is None

    async def test_not_open(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_confirmed_one_time: Checkout,
    ) -> None:
        with pytest.raises(NotOpenCheckout):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_confirmed_one_time,
                CheckoutConfirmStripe.model_validate(
                    {"confirmation_token_id": "CONFIRMATION_TOKEN_ID"}
                ),
            )

    async def test_deleted_customer(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
        organization: Organization,
    ) -> None:
        customer = await create_customer(save_fixture, organization=organization)
        customer.set_deleted_at()
        await save_fixture(customer)
        checkout_one_time_fixed.customer = customer
        await save_fixture(checkout_one_time_fixed)

        with pytest.raises(CheckoutCustomerDeleted):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_one_time_fixed,
                CheckoutConfirmStripe.model_validate(
                    {
                        "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                        "customer_name": "Customer Name",
                        "customer_email": customer.email,
                        "customer_billing_address": {"country": "FR"},
                    }
                ),
            )

    async def test_external_id_mismatch(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
        organization: Organization,
    ) -> None:
        await create_customer(
            save_fixture,
            organization=organization,
            external_id="EXTERNAL_ID",
            email="existing@example.com",
        )

        checkout_one_time_fixed.external_customer_id = "EXTERNAL_ID"
        await save_fixture(checkout_one_time_fixed)

        with pytest.raises(CheckoutCustomerExternalIdMismatch):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_one_time_fixed,
                CheckoutConfirmStripe.model_validate(
                    {
                        "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                        "customer_name": "Customer Name",
                        "customer_email": "different@example.com",
                        "customer_billing_address": {"country": "FR"},
                    }
                ),
            )

    async def test_external_id_no_mismatch_same_email(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
        organization: Organization,
    ) -> None:
        """When the email matches an existing customer with the same external_id,
        the checkout should proceed normally (matched by email lookup)."""
        existing = await create_customer(
            save_fixture,
            organization=organization,
            external_id="EXTERNAL_ID",
            email="same@example.com",
        )

        checkout_one_time_fixed.external_customer_id = "EXTERNAL_ID"
        await save_fixture(checkout_one_time_fixed)

        stripe_service_mock.update_customer.return_value = SimpleNamespace(
            id=existing.stripe_customer_id
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "same@example.com",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer is not None
        assert checkout.customer.id == existing.id

    async def test_archived_price(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        assert has_product_checkout(checkout_one_time_fixed)
        archived_price = await create_product_price_fixed(
            save_fixture, product=checkout_one_time_fixed.product, is_archived=True
        )
        checkout_one_time_fixed.product_price = archived_price
        await save_fixture(checkout_one_time_fixed)

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_one_time_fixed,
                CheckoutConfirmStripe.model_validate(
                    {
                        "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "customer_billing_address": {"country": "FR"},
                    }
                ),
            )

    async def test_missing_required_custom_field(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_custom_fields: Checkout,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_custom_fields,
                CheckoutConfirmStripe.model_validate(
                    {
                        "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "customer_billing_address": {"country": "FR"},
                        "custom_field_data": {"text": "abc"},
                    }
                ),
            )

    async def test_validate_custom_fields_even_if_data_unset(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_custom_fields: Checkout,
    ) -> None:
        """
        We had a bug where the custom fields validation was actually bypassed
        if the data was unset.
        """
        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_custom_fields,
                CheckoutConfirmStripe.model_validate(
                    {
                        "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "customer_billing_address": {"country": "FR"},
                    }
                ),
            )

    async def test_calculate_tax_error(
        self,
        calculate_tax_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        calculate_tax_mock.side_effect = TaxCalculationLogicalError("ERROR")

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_one_time_fixed,
                CheckoutConfirmStripe.model_validate(
                    {
                        "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "customer_billing_address": {"country": "US"},
                    }
                ),
            )

    @pytest.mark.parametrize(
        "payload",
        [
            pytest.param(
                {
                    "customer_billing_name": "Example Inc",
                    "customer_billing_address": {"country": "US"},
                },
                id="incomplete address",
            ),
            pytest.param(
                {
                    "customer_billing_address": {
                        "line1": "123 Main St",
                        "postal_code": "12345",
                        "city": "New York",
                        "state": "US-NY",
                        "country": "US",
                    },
                },
                id="missing billing name",
            ),
        ],
    )
    async def test_business_customer_missing_fields(
        self,
        payload: dict[str, Any],
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        checkout_one_time_fixed.is_business_customer = True
        await save_fixture(checkout_one_time_fixed)

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_one_time_fixed,
                CheckoutConfirmStripe.model_validate(
                    {
                        "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        **payload,
                    }
                ),
            )

    @pytest.mark.parametrize(
        ("customer_billing_address", "expected_tax_metadata"),
        [
            ({"country": "FR"}, {"tax_country": "FR"}),
            (
                {"country": "CA", "state": "CA-QC"},
                {"tax_country": "CA", "tax_state": "QC"},
            ),
        ],
    )
    async def test_valid_stripe(
        self,
        save_fixture: SaveFixture,
        customer_billing_address: dict[str, str],
        expected_tax_metadata: dict[str, str],
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        checkout_one_time_fixed.customer_metadata = {"key": "value"}
        await save_fixture(checkout_one_time_fixed)

        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )
        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": customer_billing_address,
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.payment_processor_metadata == {
            "intent_id": "STRIPE_INTENT_ID",
            "intent_client_secret": "CLIENT_SECRET",
            "intent_status": "succeeded",
            "customer_id": "STRIPE_CUSTOMER_ID",
        }

        stripe_service_mock.create_customer.assert_called_once()
        stripe_service_mock.create_payment_intent.assert_called_once()
        assert stripe_service_mock.create_payment_intent.call_args[1]["metadata"] == {
            "organization_id": str(checkout.organization_id),
            "checkout_id": str(checkout.id),
            "type": "product",
            "tax_amount": "0",
            **expected_tax_metadata,
        }

        assert checkout.customer is not None
        assert checkout.customer.user_metadata == {"key": "value"}

        assert checkout.customer_session_token is not None
        customer_session = await customer_session_service.get_by_token(
            session, checkout.customer_session_token
        )
        assert customer_session is not None
        assert customer_session.customer == checkout.customer

    @pytest.mark.parametrize(
        (
            "ip_address",
            "ip_country",
            "expected_customer_signals",
            "expected_confirmation_token_fetched",
        ),
        [
            pytest.param(
                "1.2.3.4",
                "FR",
                {"ip_address": "1.2.3.4", "ip_country": "FR"},
                False,
                id="resolved country",
            ),
            pytest.param(
                "1.2.3.4",
                "",
                {"ip_address": "1.2.3.4", "ip_country": None},
                True,
                id="unresolved country",
            ),
            pytest.param(None, "FR", None, True, id="no ip address"),
            pytest.param(
                "1.2.3.4",
                "US",
                {"ip_address": "1.2.3.4", "ip_country": "US"},
                True,
                id="ip country mismatch",
            ),
        ],
    )
    async def test_customer_signals(
        self,
        ip_address: str | None,
        ip_country: str,
        expected_customer_signals: dict[str, str | None] | None,
        expected_confirmation_token_fetched: bool,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )
        ip_geolocation_client = MagicMock()
        ip_geolocation_client.getCountry.return_value = ip_country

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
            ip_geolocation_client,
            ip_address,
        )

        assert checkout.customer_signals == expected_customer_signals
        assert (
            stripe_service_mock.get_confirmation_token.called
            is expected_confirmation_token_fetched
        )

    @pytest.mark.parametrize(
        (
            "billing_country",
            "ip_country",
            "payment_method_preview",
            "expected_log",
        ),
        [
            pytest.param(
                "UG",
                "SE",
                SimpleNamespace(type="card", card=SimpleNamespace(country="SE")),
                ("checkout.billing_country_mismatch", "SE"),
                id="no match",
            ),
            pytest.param(
                "GP",
                "FR",
                SimpleNamespace(type="card", card=SimpleNamespace(country="US")),
                None,
                id="territory seen as parent",
            ),
            pytest.param(
                "AD",
                "US",
                SimpleNamespace(type="card", card=SimpleNamespace(country="ES")),
                None,
                id="territory with two parents",
            ),
            pytest.param(
                "FR",
                "CY",
                SimpleNamespace(type="card", card=SimpleNamespace(country="GP")),
                None,
                id="parent seen as territory",
            ),
            pytest.param(
                "BE",
                "SE",
                SimpleNamespace(type="bancontact", bancontact=SimpleNamespace()),
                None,
                id="implied payment method country matches",
            ),
            pytest.param(
                "BE",
                "SE",
                SimpleNamespace(type="link", link=SimpleNamespace()),
                ("checkout.billing_country_mismatch", None),
                id="no payment method country and ip mismatch",
            ),
            pytest.param(
                "BE",
                "",
                SimpleNamespace(type="card", card=SimpleNamespace(country="US")),
                ("checkout.billing_country_mismatch", "US"),
                id="unresolved ip and card mismatch",
            ),
            pytest.param(
                "BE",
                "",
                SimpleNamespace(type="link", link=SimpleNamespace()),
                ("checkout.billing_country_unverified", None),
                id="no known country",
            ),
        ],
    )
    async def test_billing_country_mismatch_is_only_logged(
        self,
        billing_country: str,
        ip_country: str,
        payment_method_preview: SimpleNamespace,
        expected_log: tuple[str, str | None] | None,
        mocker: MockerFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        log_mock = mocker.patch("polar.checkout.service.log")
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )
        stripe_service_mock.get_confirmation_token.return_value = SimpleNamespace(
            payment_method_preview=payment_method_preview
        )
        ip_geolocation_client = MagicMock()
        ip_geolocation_client.getCountry.return_value = ip_country

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {"country": billing_country},
                }
            ),
            ip_geolocation_client,
            "1.2.3.4",
        )

        assert checkout.status == CheckoutStatus.confirmed
        billing_country_events = [
            logged
            for logged in log_mock.info.call_args_list
            if logged.args[0].startswith("checkout.billing_country_")
        ]
        assert billing_country_events == (
            [
                call(
                    expected_log[0],
                    checkout_id=str(checkout.id),
                    organization_id=str(checkout.organization_id),
                    payment_method_country=expected_log[1],
                    ip_country=ip_country or None,
                    billing_country=billing_country,
                )
            ]
            if expected_log is not None
            else []
        )

    @pytest.mark.parametrize(
        ("customer_billing_address", "expected_tax_metadata"),
        [
            ({"country": "FR"}, {"tax_country": "FR"}),
            (
                {"country": "CA", "state": "CA-QC"},
                {"tax_country": "CA", "tax_state": "QC"},
            ),
        ],
    )
    async def test_valid_fully_discounted_subscription(
        self,
        customer_billing_address: dict[str, str],
        expected_tax_metadata: dict[str, str],
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_discount_percentage_100: Checkout,
        discount_percentage_100: Discount,
    ) -> None:
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_setup_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )
        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_discount_percentage_100,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": customer_billing_address,
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.payment_processor_metadata == {
            "intent_id": "STRIPE_INTENT_ID",
            "intent_client_secret": "CLIENT_SECRET",
            "intent_status": "succeeded",
            "customer_id": "STRIPE_CUSTOMER_ID",
        }

        stripe_service_mock.create_customer.assert_called_once()
        stripe_service_mock.create_setup_intent.assert_called_once()
        assert stripe_service_mock.create_setup_intent.call_args[1]["metadata"] == {
            "organization_id": str(checkout.organization_id),
            "checkout_id": str(checkout.id),
            "type": "product",
            "tax_amount": "0",
            **expected_tax_metadata,
        }

        updated_discount = await discount_service.get(
            session,
            discount_percentage_100.id,
            options=(joinedload(Discount.discount_redemptions),),
        )
        assert updated_discount is not None
        assert len(updated_discount.discount_redemptions) == 1
        assert updated_discount.discount_redemptions[0].checkout_id == checkout.id

    async def test_payment_method_types(
        self,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )
        await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        params = stripe_service_mock.create_payment_intent.call_args.kwargs
        assert params["allowed_payment_method_types"] == ["card", "link"]
        assert "automatic_payment_methods" not in params

    async def test_setup_intent_payment_method_types(
        self,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_discount_percentage_100: Checkout,
    ) -> None:
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_setup_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )
        await checkout_service.confirm(
            session,
            auth_subject,
            checkout_discount_percentage_100,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {"country": "BE"},
                }
            ),
        )

        params = stripe_service_mock.create_setup_intent.call_args.kwargs
        assert params["allowed_payment_method_types"] == ["card", "link"]
        assert "automatic_payment_methods" not in params

    async def test_valid_fully_discounted_forever_subscription(
        self,
        stripe_service_mock: MagicMock,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_discount_percentage_100_forever: Checkout,
        discount_percentage_100_forever: Discount,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.checkout.service.enqueue_job")

        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )

        # A 100% forever discount means no payment form is required
        assert checkout_discount_percentage_100_forever.is_payment_required is False
        assert (
            checkout_discount_percentage_100_forever.is_payment_setup_required is False
        )
        assert (
            checkout_discount_percentage_100_forever.is_payment_form_required is False
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_discount_percentage_100_forever,
            CheckoutConfirmStripe.model_validate(
                {
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.payment_processor_metadata == {
            "customer_id": "STRIPE_CUSTOMER_ID"
        }

        stripe_service_mock.create_customer.assert_called_once()
        stripe_service_mock.create_payment_intent.assert_not_called()
        stripe_service_mock.create_setup_intent.assert_not_called()

        enqueue_job_mock.assert_called_once_with(
            "checkout.handle_free_success", checkout_id=checkout.id
        )

        updated_discount = await discount_service.get(
            session,
            discount_percentage_100_forever.id,
            options=(joinedload(Discount.discount_redemptions),),
        )
        assert updated_discount is not None
        assert len(updated_discount.discount_redemptions) == 1
        assert updated_discount.discount_redemptions[0].checkout_id == checkout.id

    async def test_full_discount_resets_payment_method(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
        discount_percentage_100: Discount,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.checkout.service.enqueue_job")

        checkout_one_time_fixed.payment_method_type = "upi"
        await save_fixture(checkout_one_time_fixed)

        assert checkout_one_time_fixed.is_billing_address_required is True

        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {"country": "IN"},
                    "discount_code": discount_percentage_100.code,
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.is_payment_form_required is False
        assert checkout.payment_method_type is None
        assert checkout.is_billing_address_required is False

        stripe_service_mock.create_payment_intent.assert_not_called()
        enqueue_job_mock.assert_called_once_with(
            "checkout.handle_free_success", checkout_id=checkout.id
        )

    async def test_full_discount_resets_is_business_customer(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
        discount_percentage_100: Discount,
    ) -> None:
        mocker.patch("polar.checkout.service.enqueue_job")

        checkout_one_time_fixed.is_business_customer = True
        await save_fixture(checkout_one_time_fixed)

        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "discount_code": discount_percentage_100.code,
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.is_business_customer is False

    async def test_valid_custom_pricing_discount(
        self,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_custom: Checkout,
        discount_percentage_50: Discount,
    ) -> None:
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )
        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_custom,
            CheckoutConfirmStripe.model_validate(
                {
                    "amount": 2000,
                    "discount_code": discount_percentage_50.code,
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.payment_processor_metadata == {
            "intent_id": "STRIPE_INTENT_ID",
            "intent_client_secret": "CLIENT_SECRET",
            "intent_status": "succeeded",
            "customer_id": "STRIPE_CUSTOMER_ID",
        }
        assert checkout.total_amount == 1000

        stripe_service_mock.create_customer.assert_called_once()
        stripe_service_mock.create_payment_intent.assert_called_once()
        assert stripe_service_mock.create_payment_intent.call_args[1]["metadata"] == {
            "organization_id": str(checkout.organization_id),
            "checkout_id": str(checkout.id),
            "type": "product",
            "tax_amount": "0",
            "tax_country": "FR",
        }

        updated_discount = await discount_service.get(
            session,
            discount_percentage_50.id,
            options=(joinedload(Discount.discount_redemptions),),
        )
        assert updated_discount is not None
        assert len(updated_discount.discount_redemptions) == 1
        assert updated_discount.discount_redemptions[0].checkout_id == checkout.id

    async def test_valid_stripe_free(
        self,
        stripe_service_mock: MagicMock,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_free: Checkout,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.checkout.service.enqueue_job")

        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_free,
            CheckoutConfirmStripe.model_validate(
                {
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.payment_processor_metadata == {
            "customer_id": "STRIPE_CUSTOMER_ID"
        }

        stripe_service_mock.create_customer.assert_called_once()
        stripe_service_mock.create_payment_intent.assert_not_called()

        enqueue_job_mock.assert_called_once_with(
            "checkout.handle_free_success", checkout_id=checkout.id
        )

    async def test_valid_stripe_existing_customer(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        customer = await create_customer(
            save_fixture,
            organization=organization,
            stripe_customer_id="CHECKOUT_CUSTOMER_ID",
            user_metadata={"key": "value"},
        )
        checkout_one_time_fixed.customer = customer
        checkout_one_time_fixed.customer_email = customer.email
        checkout_one_time_fixed.customer_metadata = {"key": "updated", "key2": "value2"}
        await save_fixture(checkout_one_time_fixed)

        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        stripe_service_mock.update_customer.assert_called_once()

        assert checkout.customer is not None
        assert checkout.customer.user_metadata == {"key": "updated", "key2": "value2"}

    async def test_existing_customer_name_not_overridden(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        customer = await create_customer(
            save_fixture,
            organization=organization,
            name="ACME Corp Inc.",
            stripe_customer_id="CHECKOUT_CUSTOMER_ID",
        )
        checkout_one_time_fixed.customer = customer
        checkout_one_time_fixed.customer_email = customer.email
        await save_fixture(checkout_one_time_fixed)

        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "John Smith",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer is not None
        assert checkout.customer.name == "ACME Corp Inc."

        # Stripe still receives the checkout-provided name (which may be the
        # cardholder name); only Polar's customer.name is protected.
        update_call = stripe_service_mock.update_customer.call_args
        assert update_call.kwargs.get("name") == "John Smith"

    async def test_existing_customer_billing_name_updated(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        customer = await create_customer(
            save_fixture,
            organization=organization,
            name="Existing Person",
            stripe_customer_id="CHECKOUT_CUSTOMER_ID",
        )
        checkout_one_time_fixed.customer = customer
        checkout_one_time_fixed.customer_email = customer.email
        await save_fixture(checkout_one_time_fixed)

        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Cardholder Name",
                    "is_business_customer": True,
                    "customer_billing_name": "ACME Corp Inc.",
                    "customer_billing_address": {
                        "line1": "123 Main St",
                        "postal_code": "12345",
                        "city": "New York",
                        "state": "US-NY",
                        "country": "US",
                    },
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer is not None
        assert checkout.customer.name == "Existing Person"
        assert checkout.customer.billing_name == "ACME Corp Inc."

        update_call = stripe_service_mock.update_customer.call_args
        assert update_call.kwargs.get("name") == "ACME Corp Inc."

    async def test_existing_customer_without_name_gets_cardholder_name(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        customer = await create_customer(
            save_fixture,
            organization=organization,
            stripe_customer_id="CHECKOUT_CUSTOMER_ID",
        )
        customer.name = None
        await save_fixture(customer)
        owner = await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            role=MemberRole.owner,
        )
        checkout_one_time_fixed.customer = customer
        checkout_one_time_fixed.customer_email = customer.email
        await save_fixture(checkout_one_time_fixed)

        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "John Smith",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer is not None
        # An existing customer with no name yet gets an initial value from the
        # cardholder name, so billing_name resolves and invoices can generate.
        assert checkout.customer.name == "John Smith"
        assert checkout.customer.billing_name == "John Smith"

        await session.refresh(owner)
        assert owner.name == "John Smith"

    async def test_valid_stripe_existing_customer_email(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
        customer: Customer,
    ) -> None:
        customer.user_metadata = {"key": "value"}
        await save_fixture(customer)

        checkout_one_time_fixed.customer_metadata = {"key": "updated", "key2": "value2"}

        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_email": customer.email,
                    "customer_name": "Customer Name",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer is not None
        assert checkout.customer == customer
        assert checkout.customer.user_metadata == {"key": "updated", "key2": "value2"}
        stripe_service_mock.update_customer.assert_called_once()

    async def test_valid_stripe_new_customer_external_id(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        checkout_one_time_fixed.external_customer_id = "EXTERNAL_ID"
        await save_fixture(checkout_one_time_fixed)

        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_email": "customer@example.com",
                    "customer_name": "Customer Name",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer is not None
        assert checkout.customer.external_id == "EXTERNAL_ID"

    async def test_valid_stripe_business_customer(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "is_business_customer": True,
                    "customer_billing_name": "Example Inc",
                    "customer_billing_address": {
                        "line1": "123 Main St",
                        "postal_code": "12345",
                        "city": "New York",
                        "state": "US-NY",
                        "country": "US",
                    },
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer is not None
        assert checkout.customer.billing_name == "Example Inc"

    @pytest.mark.parametrize(
        "payment_method",
        [
            SimpleNamespace(type="link"),
            SimpleNamespace(type="card", card={}),
            SimpleNamespace(type="cashapp", cashapp={}),
        ],
    )
    async def test_valid_trial(
        self,
        payment_method: SimpleNamespace,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        checkout_recurring_fixed: Checkout,
    ) -> None:
        organization.subscription_settings["prevent_trial_abuse"] = True
        await save_fixture(organization)

        checkout_recurring_fixed.trial_interval = TrialInterval.day
        checkout_recurring_fixed.trial_interval_count = 7
        await save_fixture(checkout_recurring_fixed)

        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.get_confirmation_token.return_value = SimpleNamespace(
            payment_method_preview=payment_method
        )
        stripe_service_mock.create_setup_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID",
            client_secret="CLIENT_SECRET",
            status="succeeded",
        )
        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_recurring_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed

    @pytest.mark.parametrize(
        ("email", "fingerprint"),
        [
            pytest.param("customer@example.com", None, id="same email"),
            pytest.param("customer@bar.com", "FINGERPRINT", id="same fingerprint"),
            pytest.param("customer+alias@example.com", None, id="email alias"),
        ],
    )
    async def test_valid_trial_already_redeemed(
        self,
        email: str,
        fingerprint: str | None,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        checkout_recurring_fixed: Checkout,
    ) -> None:
        organization.subscription_settings["prevent_trial_abuse"] = True
        await save_fixture(organization)

        checkout_recurring_fixed.trial_interval = TrialInterval.day
        checkout_recurring_fixed.trial_interval_count = 7
        await save_fixture(checkout_recurring_fixed)

        existing_customer = await create_customer(
            save_fixture, organization=organization, email="customer@example.com"
        )
        assert existing_customer.email is not None
        await create_trial_redemption(
            save_fixture,
            customer=existing_customer,
            customer_email=existing_customer.email,
            payment_method_fingerprint="FINGERPRINT",
        )

        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.get_confirmation_token.return_value = SimpleNamespace(
            payment_method_preview=SimpleNamespace(
                type="card", card=SimpleNamespace(fingerprint=fingerprint)
            )
        )

        with pytest.raises(TrialAlreadyRedeemed):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_recurring_fixed,
                CheckoutConfirmStripe.model_validate(
                    {
                        "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                        "customer_name": "Customer Name",
                        "customer_email": email,
                        "customer_billing_address": {"country": "FR"},
                    }
                ),
            )

    async def test_trial_payment_setup_required(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_recurring_fixed: Checkout,
    ) -> None:
        checkout_recurring_fixed.trial_interval = TrialInterval.day
        checkout_recurring_fixed.trial_interval_count = 7
        await save_fixture(checkout_recurring_fixed)

        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_recurring_fixed,
                CheckoutConfirmStripe.model_validate(
                    {
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                    }
                ),
            )

        locs = {error["loc"] for error in e.value.errors()}
        assert ("body", "confirmation_token_id") in locs
        assert ("body", "customer_billing_address") in locs
        assert checkout_recurring_fixed.trial_end is not None
        assert checkout_recurring_fixed.is_payment_form_required is True

    async def test_valid_trial_without_payment_method(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        product: Product,
        checkout_recurring_fixed: Checkout,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.checkout.service.enqueue_job")

        organization.subscription_settings["prevent_trial_abuse"] = True
        await save_fixture(organization)

        product.trial_payment_setup_required = False
        await save_fixture(product)

        checkout_recurring_fixed.trial_interval = TrialInterval.day
        checkout_recurring_fixed.trial_interval_count = 7
        await save_fixture(checkout_recurring_fixed)

        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_recurring_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.trial_end is not None
        assert checkout.is_payment_setup_required is False
        assert checkout.is_payment_form_required is False
        assert checkout.customer_billing_address is None

        stripe_service_mock.create_payment_intent.assert_not_called()
        stripe_service_mock.create_setup_intent.assert_not_called()
        enqueue_job_mock.assert_called_once_with(
            "checkout.handle_free_success", checkout_id=checkout.id
        )

    @pytest.mark.parametrize("email", ["customer@example.com", "updated@example.com"])
    async def test_trial_without_payment_method_already_redeemed(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        product: Product,
        checkout_recurring_fixed: Checkout,
        email: str,
    ) -> None:
        organization.subscription_settings["prevent_trial_abuse"] = True
        await save_fixture(organization)

        product.trial_payment_setup_required = False
        await save_fixture(product)

        checkout_recurring_fixed.trial_interval = TrialInterval.day
        checkout_recurring_fixed.trial_interval_count = 7
        await save_fixture(checkout_recurring_fixed)

        existing_customer = await create_customer(
            save_fixture, organization=organization, email=email
        )
        await create_trial_redemption(
            save_fixture,
            customer=existing_customer,
            customer_email="customer@example.com",
        )

        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )

        with pytest.raises(TrialAlreadyRedeemed):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_recurring_fixed,
                CheckoutConfirmStripe.model_validate(
                    {
                        "customer_name": "Customer Name",
                        "customer_email": email,
                    }
                ),
            )

        stripe_service_mock.create_setup_intent.assert_not_called()

    async def test_discount_per_customer_limit_reached(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        product: Product,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.fixed,
            amounts={"usd": 1000},
            duration=DiscountDuration.once,
            organization=organization,
            code="LIMITEDPERCUSTOMER",
            max_redemptions_per_customer=1,
        )

        # The same customer already redeemed this discount once.
        existing_customer = await create_customer(
            save_fixture, organization=organization, email="customer@example.com"
        )
        prior_checkout = await create_checkout(
            save_fixture,
            products=[product],
            customer=existing_customer,
            discount=discount,
        )
        prior_checkout.customer_email = "customer@example.com"
        await save_fixture(prior_checkout)
        await create_discount_redemption(
            save_fixture, discount=discount, checkout=prior_checkout
        )

        checkout = await create_checkout(
            save_fixture, products=[product], discount=discount
        )

        confirmation_token = MagicMock(spec=stripe_lib.ConfirmationToken)
        confirmation_token.payment_method_preview = MagicMock()
        confirmation_token.payment_method_preview.type = "card"
        confirmation_token.payment_method_preview.billing_details = MagicMock()
        confirmation_token.payment_method_preview.billing_details.name = "Customer Name"
        confirmation_token.payment_method_preview.card = SimpleNamespace(
            fingerprint="FINGERPRINT"
        )
        stripe_service_mock.get_confirmation_token.return_value = confirmation_token
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )
        stripe_service_mock.create_setup_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        with pytest.raises(DiscountRedemptionLimitReached):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout,
                CheckoutConfirmStripe.model_validate(
                    {
                        "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "customer_billing_address": {"country": "FR"},
                    }
                ),
            )

    async def test_discount_per_customer_limit_reached_by_fingerprint(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        product: Product,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.fixed,
            amounts={"usd": 1000},
            duration=DiscountDuration.once,
            organization=organization,
            code="LIMITEDPERCUSTOMER",
            max_redemptions_per_customer=1,
        )

        # Different email, but the same card fingerprint as the prior redemption.
        prior_customer = await create_customer(
            save_fixture, organization=organization, email="other@example.com"
        )
        prior_checkout = await create_checkout(
            save_fixture,
            products=[product],
            customer=prior_customer,
            discount=discount,
        )
        prior_checkout.customer_email = "other@example.com"
        await save_fixture(prior_checkout)
        await create_payment(
            save_fixture,
            organization,
            checkout=prior_checkout,
            method_metadata={"fingerprint": "FINGERPRINT"},
        )
        await create_discount_redemption(
            save_fixture, discount=discount, checkout=prior_checkout
        )

        checkout = await create_checkout(
            save_fixture, products=[product], discount=discount
        )

        confirmation_token = MagicMock(spec=stripe_lib.ConfirmationToken)
        confirmation_token.payment_method_preview = MagicMock()
        confirmation_token.payment_method_preview.type = "card"
        confirmation_token.payment_method_preview.billing_details = MagicMock()
        confirmation_token.payment_method_preview.billing_details.name = "Customer Name"
        confirmation_token.payment_method_preview.card = SimpleNamespace(
            fingerprint="FINGERPRINT"
        )
        stripe_service_mock.get_confirmation_token.return_value = confirmation_token
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )
        stripe_service_mock.create_setup_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        # `customer_name` is set, so the token is only fetched because the discount
        # carries a per-customer limit.
        with pytest.raises(DiscountRedemptionLimitReached):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout,
                CheckoutConfirmStripe.model_validate(
                    {
                        "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                        "customer_name": "Customer Name",
                        "customer_email": "unrelated@example.com",
                        "customer_billing_address": {"country": "FR"},
                    }
                ),
            )

    async def test_new_customer_flushed_before_payment_intent_charge(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        product: Product,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.fixed,
            amounts={"usd": 100},
            duration=DiscountDuration.once,
            organization=organization,
            code="FLUSHBEFORECHARGE",
        )
        checkout = await create_checkout(
            save_fixture, products=[product], discount=discount
        )

        confirmation_token = MagicMock(spec=stripe_lib.ConfirmationToken)
        confirmation_token.payment_method_preview = MagicMock()
        confirmation_token.payment_method_preview.type = "card"
        confirmation_token.payment_method_preview.billing_details = MagicMock()
        confirmation_token.payment_method_preview.billing_details.name = "Customer Name"
        confirmation_token.payment_method_preview.card = SimpleNamespace(
            fingerprint="FINGERPRINT"
        )
        stripe_service_mock.get_confirmation_token.return_value = confirmation_token
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_setup_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        seen_customer_states: list[bool] = []

        async def _capture_intent(*args: Any, **kwargs: Any) -> Any:
            assert checkout.customer is not None
            state = orm_inspect(checkout.customer)
            seen_customer_states.append(state.persistent)
            return SimpleNamespace(
                id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
            )

        stripe_service_mock.create_payment_intent.side_effect = _capture_intent

        confirmed = await checkout_service.confirm(
            session,
            auth_subject,
            checkout,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "flushbeforecharge@example.com",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert confirmed.status == CheckoutStatus.confirmed
        assert stripe_service_mock.create_payment_intent.called
        assert seen_customer_states == [True]

    async def test_existing_email_external_id_provided(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        product: Product,
    ) -> None:
        """
        Customer exists, no external ID set.

        Checkout should link to the existing customer by email, but not set the external ID.
        """
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="customer1@example.com",
        )
        checkout = await create_checkout(
            save_fixture, products=[product], external_customer_id="external_id_1"
        )

        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer1@example.com",
                    "customer_billing_address": {
                        "country": "FR",
                    },
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer is not None
        assert checkout.customer == customer
        assert checkout.customer.email == customer.email
        assert checkout.customer.external_id is None

    async def test_existing_customer_email_changed(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        product: Product,
    ) -> None:
        """
        Customer exists and linked to checkout. Email shouldn't be updated.
        """
        customer = await create_customer(save_fixture, organization=organization)
        checkout = await create_checkout(
            save_fixture, products=[product], customer=customer
        )

        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer.updated@example.com",
                    "customer_billing_address": {
                        "country": "FR",
                    },
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer is not None
        assert checkout.customer == customer
        assert checkout.customer.email == customer.email

    async def test_setup_intent_address_validation(
        self,
        calculate_tax_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_discount_percentage_100: Checkout,
    ) -> None:
        calculate_tax_mock.side_effect = TaxCalculationLogicalError("ERROR")

        # Verify this is a setup intent scenario
        assert checkout_discount_percentage_100.is_payment_required is False
        assert checkout_discount_percentage_100.is_payment_setup_required is True
        assert checkout_discount_percentage_100.is_payment_form_required is True

        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_discount_percentage_100,
                CheckoutConfirmStripe.model_validate(
                    {
                        "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "customer_billing_address": {
                            "line1": "123 Main St",
                            "postal_code": "12345",
                            "city": "New York",
                            "state": "US-CA",
                            "country": "US",
                        },
                    }
                ),
            )

    async def test_invalid_tax_id_reported_on_tax_id(
        self,
        calculate_tax_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_discount_percentage_100: Checkout,
    ) -> None:
        calculate_tax_mock.side_effect = InvalidTaxIDError()

        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_discount_percentage_100,
                CheckoutConfirmStripe.model_validate(
                    {
                        "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "customer_billing_address": {"country": "FR"},
                    }
                ),
            )

        assert [error["loc"] for error in e.value.errors()] == [
            ("body", "customer_tax_id")
        ]

    async def test_payment_not_ready_trial_without_payment_method(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        product: Product,
        checkout_recurring_fixed: Checkout,
    ) -> None:
        organization.set_status(OrganizationStatus.BLOCKED)
        await save_fixture(organization)

        product.trial_payment_setup_required = False
        await save_fixture(product)

        checkout_recurring_fixed.trial_interval = TrialInterval.day
        checkout_recurring_fixed.trial_interval_count = 7
        await save_fixture(checkout_recurring_fixed)

        with pytest.raises(PaymentNotReady):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_recurring_fixed,
                CheckoutConfirmStripe.model_validate(
                    {
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                    }
                ),
            )

    async def test_payment_not_ready_paid_product(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        organization.set_status(OrganizationStatus.BLOCKED)
        await save_fixture(organization)

        # Payment confirmation should fail for paid products
        with pytest.raises(PaymentNotReady):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_one_time_fixed,
                CheckoutConfirmStripe(
                    customer_email="test@example.com",
                    customer_name="Test Customer",
                ),
            )

    async def test_payment_not_ready_sandbox_allows_payments(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        checkout_one_time_fixed: Checkout,
        mocker: MockerFixture,
        stripe_service_mock: MagicMock,
    ) -> None:
        # Make organization not payment ready
        organization.created_at = datetime(2025, 8, 4, 12, 0, tzinfo=UTC)
        organization.status = OrganizationStatus.CREATED
        await save_fixture(organization)

        # Mock environment to be sandbox
        mocker.patch("polar.checkout.service.settings.ENV", Environment.sandbox)

        # Setup Stripe mocks
        confirmation_token = MagicMock(spec=stripe_lib.ConfirmationToken)
        confirmation_token.payment_method_preview = {"id": "pm_test"}

        payment_intent = MagicMock(spec=stripe_lib.PaymentIntent)
        payment_intent.id = "pi_test"
        payment_intent.client_secret = "pi_test_secret"
        payment_intent.status = "requires_payment_method"
        stripe_service_mock.create_payment_intent.return_value = payment_intent

        stripe_customer = MagicMock(spec=stripe_lib.Customer)
        stripe_customer.id = "cus_test"
        stripe_service_mock.create_customer.return_value = stripe_customer

        # Should be allowed since account setup is complete (is_details_submitted=True)
        confirmed_checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {
                        "line1": "123 Main St",
                        "postal_code": "12345",
                        "city": "New York",
                        "state": "US-NY",
                        "country": "US",
                    },
                }
            ),
        )

        assert confirmed_checkout.status == CheckoutStatus.confirmed
        stripe_service_mock.create_payment_intent.assert_called_once()

    async def test_payment_not_ready_free_product_allowed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        checkout_one_time_free: Checkout,
        mocker: MockerFixture,
    ) -> None:
        # Make organization not payment ready
        organization.created_at = datetime(2025, 8, 4, 12, 0, tzinfo=UTC)
        organization.status = OrganizationStatus.CREATED
        await save_fixture(organization)

        # Mock Stripe service for customer creation
        stripe_service_mock = mocker.patch("polar.checkout.service.stripe_service")
        stripe_service_mock.create_customer = AsyncMock(
            return_value=SimpleNamespace(id="STRIPE_CUSTOMER_ID")
        )

        # Mock the free checkout success flow
        mocker.patch("polar.checkout.service.enqueue_job")

        # Free products should be allowed even when payment not ready
        confirmed_checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_free,
            CheckoutConfirmStripe(
                customer_email="test@example.com",
                customer_name="Test Customer",
            ),
        )

        assert confirmed_checkout.status == CheckoutStatus.confirmed
        assert confirmed_checkout.amount == 0

    async def test_payment_not_ready_denied_organization_free_product(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        checkout_one_time_free: Checkout,
    ) -> None:
        organization.set_status(OrganizationStatus.DENIED)
        await save_fixture(organization)

        with pytest.raises(PaymentNotReady):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_one_time_free,
                CheckoutConfirmStripe(
                    customer_email="test@example.com",
                    customer_name="Test Customer",
                ),
            )

    async def test_payment_not_ready_recurring_product(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        checkout_recurring_fixed: Checkout,
    ) -> None:
        organization.set_status(OrganizationStatus.BLOCKED)
        await save_fixture(organization)

        # Should fail for recurring products
        with pytest.raises(PaymentNotReady):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_recurring_fixed,
                CheckoutConfirmStripe.model_validate(
                    {
                        "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "customer_billing_address": {
                            "line1": "123 Main St",
                            "postal_code": "12345",
                            "city": "New York",
                            "state": "US-NY",
                            "country": "US",
                        },
                    }
                ),
            )

    async def test_payment_not_ready_grandfathered_organization(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        checkout_one_time_fixed: Checkout,
        stripe_service_mock: MagicMock,
    ) -> None:
        # Make organization grandfathered (created before cutoff)
        organization.created_at = datetime(2025, 8, 4, 8, 0, tzinfo=UTC)
        organization.status = OrganizationStatus.CREATED
        await save_fixture(organization)

        # Setup Stripe mocks
        confirmation_token = MagicMock(spec=stripe_lib.ConfirmationToken)
        confirmation_token.payment_method_preview = {"id": "pm_test"}

        payment_intent = MagicMock(spec=stripe_lib.PaymentIntent)
        payment_intent.id = "pi_test"
        payment_intent.client_secret = "pi_test_secret"
        payment_intent.status = "requires_payment_method"
        stripe_service_mock.create_payment_intent.return_value = payment_intent

        stripe_customer = MagicMock(spec=stripe_lib.Customer)
        stripe_customer.id = "cus_test"
        stripe_service_mock.create_customer.return_value = stripe_customer

        # Grandfathered organizations should be allowed
        confirmed_checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {
                        "line1": "123 Main St",
                        "postal_code": "12345",
                        "city": "New York",
                        "state": "US-NY",
                        "country": "US",
                    },
                }
            ),
        )

        assert confirmed_checkout.status == CheckoutStatus.confirmed
        stripe_service_mock.create_payment_intent.assert_called_once()

    async def test_payment_ready_with_account_setup_complete(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        account: Account,
        stripe_payout_account: PayoutAccount,
        user: User,
        checkout_one_time_fixed: Checkout,
        stripe_service_mock: MagicMock,
    ) -> None:
        # Make organization new (not grandfathered)
        organization.created_at = datetime(2025, 8, 4, 12, 0, tzinfo=UTC)
        organization.status = OrganizationStatus.ACTIVE
        organization.details_submitted_at = datetime.now(UTC)
        organization.details = {"about": "Test"}

        # Setup user verification first
        user.identity_verification_status = IdentityVerificationStatus.verified
        await save_fixture(user)

        # Setup Stripe mocks
        confirmation_token = MagicMock(spec=stripe_lib.ConfirmationToken)
        confirmation_token.payment_method_preview = {"id": "pm_test"}

        payment_intent = MagicMock(spec=stripe_lib.PaymentIntent)
        payment_intent.id = "pi_test"
        payment_intent.client_secret = "pi_test_secret"
        payment_intent.status = "requires_payment_method"
        stripe_service_mock.create_payment_intent.return_value = payment_intent

        stripe_customer = MagicMock(spec=stripe_lib.Customer)
        stripe_customer.id = "cus_test"
        stripe_service_mock.create_customer.return_value = stripe_customer

        # Should be allowed since setup is complete (active and payout account exists)
        confirmed_checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {
                        "line1": "123 Main St",
                        "postal_code": "12345",
                        "city": "New York",
                        "state": "US-NY",
                        "country": "US",
                    },
                }
            ),
        )

        assert confirmed_checkout.status == CheckoutStatus.confirmed
        stripe_service_mock.create_payment_intent.assert_called_once()

    async def test_payment_not_ready_non_forever_discount_recurring(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        checkout_discount_percentage_100: Checkout,
    ) -> None:
        organization.set_status(OrganizationStatus.BLOCKED)
        await save_fixture(organization)

        # Verify preconditions: discount makes it free but payment setup needed
        assert checkout_discount_percentage_100.is_payment_required is False
        assert checkout_discount_percentage_100.is_payment_setup_required is True
        assert checkout_discount_percentage_100.discount is not None
        assert (
            checkout_discount_percentage_100.discount.duration
            != DiscountDuration.forever
        )

        # Should fail: non-forever discount on recurring product when org not ready
        with pytest.raises(PaymentNotReady):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_discount_percentage_100,
                CheckoutConfirmStripe.model_validate(
                    {
                        "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "customer_billing_address": {
                            "line1": "123 Main St",
                            "postal_code": "12345",
                            "city": "New York",
                            "state": "US-NY",
                            "country": "US",
                        },
                    }
                ),
            )

    async def test_payment_not_ready_forever_discount_recurring_allowed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        product: Product,
        mocker: MockerFixture,
        stripe_service_mock: MagicMock,
    ) -> None:
        # Create a forever 100% discount
        forever_discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=10_000,
            duration=DiscountDuration.forever,
            organization=organization,
        )
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            discount=forever_discount,
        )

        # Make organization not payment ready
        organization.created_at = datetime(2025, 8, 4, 12, 0, tzinfo=UTC)
        organization.status = OrganizationStatus.CREATED
        await save_fixture(organization)

        # Verify preconditions
        assert checkout.is_payment_required is False
        assert checkout.is_payment_setup_required is False
        assert checkout.discount is not None
        assert checkout.discount.duration == DiscountDuration.forever

        # Mock Stripe service for customer creation
        stripe_service_mock.create_customer = AsyncMock(
            return_value=SimpleNamespace(id="STRIPE_CUSTOMER_ID")
        )
        setup_intent = MagicMock(spec=stripe_lib.SetupIntent)
        setup_intent.client_secret = "si_test_secret"
        setup_intent.status = "succeeded"
        setup_intent.payment_method = MagicMock(spec=stripe_lib.PaymentMethod)
        setup_intent.payment_method.id = "pm_test"
        stripe_service_mock.create_setup_intent.return_value = setup_intent

        # Should be allowed: forever discount won't expire
        confirmed_checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {
                        "line1": "123 Main St",
                        "postal_code": "12345",
                        "city": "New York",
                        "state": "US-NY",
                        "country": "US",
                    },
                }
            ),
        )

        assert confirmed_checkout.status == CheckoutStatus.confirmed

    async def test_payment_not_ready_non_forever_discount_one_time_allowed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        organization: Organization,
        product_one_time: Product,
        mocker: MockerFixture,
    ) -> None:
        # Create a once 100% discount on a one-time product
        once_discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=10_000,
            duration=DiscountDuration.once,
            organization=organization,
        )
        checkout = await create_checkout(
            save_fixture,
            products=[product_one_time],
            discount=once_discount,
        )

        # Make organization not payment ready
        organization.created_at = datetime(2025, 8, 4, 12, 0, tzinfo=UTC)
        organization.status = OrganizationStatus.CREATED
        await save_fixture(organization)

        # Verify preconditions: free one-time product doesn't need payment setup
        assert checkout.is_payment_required is False
        assert checkout.is_payment_setup_required is False

        # Mock Stripe service for customer creation
        stripe_service_mock = mocker.patch("polar.checkout.service.stripe_service")
        stripe_service_mock.create_customer = AsyncMock(
            return_value=SimpleNamespace(id="STRIPE_CUSTOMER_ID")
        )

        # Mock the free checkout success flow
        mocker.patch("polar.checkout.service.enqueue_job")

        # Should be allowed: one-time products have no future charges
        confirmed_checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout,
            CheckoutConfirmStripe(
                customer_email="test@example.com",
                customer_name="Test Customer",
            ),
        )

        assert confirmed_checkout.status == CheckoutStatus.confirmed

    async def test_wallet_payment_extracts_name_from_confirmation_token(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        """
        Test that when customer_name is not provided (wallet payment like Apple Pay),
        the name is extracted from the Stripe confirmation token.
        """
        await save_fixture(checkout_one_time_fixed)

        confirmation_token = MagicMock(spec=stripe_lib.ConfirmationToken)
        confirmation_token.payment_method_preview = MagicMock()
        confirmation_token.payment_method_preview.billing_details = MagicMock()
        confirmation_token.payment_method_preview.billing_details.name = (
            "John Appleseed"
        )
        confirmation_token.payment_method_preview.type = "card"
        confirmation_token.payment_method_preview.card = None
        stripe_service_mock.get_confirmation_token.return_value = confirmation_token

        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_email": "beppe@example.com",
                    "customer_billing_address": {
                        "line1": "Some Street",
                        "postal_code": "12345",
                        "city": "New York",
                        "state": "US-NY",
                        "country": "US",
                    },
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer_name == "John Appleseed"
        stripe_service_mock.get_confirmation_token.assert_called_once_with(
            "CONFIRMATION_TOKEN_ID"
        )

    async def test_wallet_payment_uses_provided_name_over_token(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        """
        Test that when customer_name IS provided, it takes precedence over
        the name in the confirmation token (backwards compatibility).
        """
        await save_fixture(checkout_one_time_fixed)

        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Provided Name",
                    "customer_email": "beppe@example.com",
                    "customer_billing_address": {
                        "line1": "Some Street",
                        "postal_code": "12345",
                        "city": "New York",
                        "state": "US-NY",
                        "country": "US",
                    },
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer_name == "Provided Name"

    async def test_wallet_payment_succeeds_on_stripe_error(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        """
        Checkout succeeds even if fetching the confirmation token fails,
        since customer_name is optional.
        """
        await save_fixture(checkout_one_time_fixed)

        stripe_service_mock.get_confirmation_token.side_effect = stripe_lib.StripeError(
            "API Error"
        )
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_email": "beppe@example.com",
                    "customer_billing_address": {
                        "line1": "Some Street",
                        "postal_code": "12345",
                        "city": "New York",
                        "state": "US-NY",
                        "country": "US",
                    },
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer_name is None

    async def test_wallet_payment_succeeds_on_missing_billing_details(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        """
        Checkout succeeds when confirmation token has no billing details,
        since customer_name is optional.
        """
        await save_fixture(checkout_one_time_fixed)

        confirmation_token = MagicMock(spec=stripe_lib.ConfirmationToken)
        confirmation_token.payment_method_preview = MagicMock()
        confirmation_token.payment_method_preview.billing_details = None
        confirmation_token.payment_method_preview.type = "card"
        confirmation_token.payment_method_preview.card = None
        stripe_service_mock.get_confirmation_token.return_value = confirmation_token
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_email": "beppe@example.com",
                    "customer_billing_address": {
                        "line1": "Some Street",
                        "postal_code": "12345",
                        "city": "New York",
                        "state": "US-NY",
                        "country": "US",
                    },
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer_name is None

    async def test_customer_email_association(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
        customer: Customer,
    ) -> None:
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "customer_name": "Customer Name",
                    "customer_email": customer.email,
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer == customer
        assert checkout.customer_email == customer.email
        assert checkout.customer_session_token is None
        assert "agent_channel" not in (checkout.analytics_metadata or {})

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("association", "expect_session"),
        [("email", False), ("merchant", True), ("new", True)],
    )
    async def test_customer_session_after_payment_failures(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        stripe_service_mock: MagicMock,
        product_one_time: Product,
        customer: Customer,
        association: str,
        expect_session: bool,
    ) -> None:
        stripe_service_mock.create_customer_session.return_value = SimpleNamespace(
            client_secret="STRIPE_CUSTOMER_SESSION_SECRET"
        )
        stripe_service_mock.create_customer.return_value = SimpleNamespace(id="cus_new")
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="pi_test", client_secret="secret", status="requires_action"
        )
        checkout = await checkout_service.create(
            session,
            CheckoutProductsCreate(
                products=[product_one_time.id],
                customer_id=customer.id if association == "merchant" else None,
                customer_email="new@example.com"
                if association == "new"
                else customer.email,
                customer_billing_address=AddressInput.model_validate({"country": "FR"}),
            ),
            auth_subject,
        )
        secret = checkout.client_secret
        for attempt in range(3):
            if attempt:
                await checkout_service.handle_failure(session, checkout)
                assert checkout.status == CheckoutStatus.open
            await session.flush()
            session.expunge_all()
            checkout = await checkout_service.get_by_client_secret(session, secret)
            checkout = await checkout_service.confirm(
                session,
                auth_subject,
                checkout,
                CheckoutConfirmStripe(confirmation_token_id=f"ctoken_{attempt}"),
            )
            assert checkout.status == CheckoutStatus.confirmed
            assert (checkout.customer_session_token is not None) is expect_session
            if checkout.customer_session_token is not None:
                portal_session = await customer_session_service.get_by_token(
                    session, checkout.customer_session_token
                )
                assert portal_session is not None
                assert portal_session.customer_id == checkout.customer_id

    @pytest.mark.parametrize("legacy", [True, False])
    async def test_prelinked_customer_requires_matching_session_authorization(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        product_one_time: Product,
        customer: Customer,
        legacy: bool,
    ) -> None:
        checkout = await create_checkout(
            save_fixture, products=[product_one_time], customer=customer
        )
        if not legacy:
            checkout.authorized_customer_id = uuid.uuid4()
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="pi_test", client_secret="secret", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout,
            CheckoutConfirmStripe.model_validate(
                {
                    "confirmation_token_id": "ctoken_test",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.customer_session_token is None

    async def test_shared_payment_token_valid(
        self,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent_from_shared_payment_token.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmSharedPaymentToken.model_validate(
                {
                    "shared_payment_token_id": "spt_123",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.payment_processor_metadata["intent_id"] == "STRIPE_INTENT_ID"
        assert checkout.analytics_metadata is not None
        assert checkout.analytics_metadata["agent_channel"] == "shared_payment_token"
        stripe_service_mock.get_confirmation_token.assert_not_called()
        stripe_service_mock.create_payment_intent.assert_not_called()
        create_mock = (
            stripe_service_mock.create_payment_intent_from_shared_payment_token
        )
        create_mock.assert_awaited_once()
        assert create_mock.call_args.args == ("spt_123",)
        params = create_mock.call_args.kwargs
        assert params["amount"] == checkout.total_amount
        assert params["currency"] == checkout.currency
        assert params["customer"] == "STRIPE_CUSTOMER_ID"
        assert params["confirm"] is True
        assert "confirmation_token" not in params
        assert "setup_future_usage" not in params

    def test_shared_payment_token_with_confirmation_token(self) -> None:
        with pytest.raises(ValidationError):
            TypeAdapter(CheckoutConfirm).validate_python(
                {
                    "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                    "shared_payment_token_id": "spt_123",
                }
            )

    async def test_shared_payment_token_satisfies_required_payment_token(
        self,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_one_time_fixed,
                CheckoutConfirmSharedPaymentToken.model_validate(
                    {"shared_payment_token_id": "spt_123"}
                ),
            )

        error_locations = {error["loc"] for error in e.value.errors()}
        assert ("body", "customer_email") in error_locations
        assert ("body", "confirmation_token_id") not in error_locations
        stripe_service_mock.create_payment_intent_from_shared_payment_token.assert_not_called()

    async def test_shared_payment_token_subscription(
        self,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_recurring_fixed: Checkout,
    ) -> None:
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.get_shared_payment_granted_token.return_value = {
            "id": "spt_123",
            "deactivated_at": None,
            "usage_limits": {
                "currency": checkout_recurring_fixed.currency,
                "max_amount": checkout_recurring_fixed.total_amount,
                "expires_at": None,
                "recurring": {"interval": "month", "interval_count": 1},
                "recurring_interval": "month",
            },
        }
        stripe_service_mock.create_payment_intent_from_shared_payment_token.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_recurring_fixed,
            CheckoutConfirmSharedPaymentToken.model_validate(
                {
                    "shared_payment_token_id": "spt_123",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        create_mock = (
            stripe_service_mock.create_payment_intent_from_shared_payment_token
        )
        create_mock.assert_awaited_once()
        params = create_mock.call_args.kwargs
        assert "setup_future_usage" not in params
        assert params["metadata"]["shared_payment_token_id"] == "spt_123"
        stripe_service_mock.create_setup_intent.assert_not_called()

    @pytest.mark.parametrize(
        "usage_limits",
        [
            pytest.param({"currency": "usd"}, id="not_recurring"),
            pytest.param(
                {
                    "currency": "usd",
                    "recurring": {"interval": "year", "interval_count": 1},
                    "recurring_interval": "year",
                },
                id="interval_mismatch",
            ),
            pytest.param(
                {
                    "currency": "usd",
                    "recurring": {"interval": "month", "interval_count": 3},
                    "recurring_interval": "month",
                },
                id="interval_count_mismatch",
            ),
            pytest.param(
                {
                    "currency": "eur",
                    "recurring": {"interval": "month", "interval_count": 1},
                    "recurring_interval": "month",
                },
                id="currency_mismatch",
            ),
        ],
    )
    async def test_shared_payment_token_subscription_invalid_grant(
        self,
        usage_limits: dict[str, Any],
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_recurring_fixed: Checkout,
    ) -> None:
        assert checkout_recurring_fixed.currency == "usd"
        assert checkout_recurring_fixed.product is not None
        assert checkout_recurring_fixed.product.recurring_interval == "month"
        stripe_service_mock.get_shared_payment_granted_token.return_value = {
            "id": "spt_123",
            "usage_limits": usage_limits,
        }

        with pytest.raises(SharedPaymentTokenError):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_recurring_fixed,
                CheckoutConfirmSharedPaymentToken.model_validate(
                    {
                        "shared_payment_token_id": "spt_123",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "customer_billing_address": {"country": "FR"},
                    }
                ),
            )

        stripe_service_mock.create_payment_intent_from_shared_payment_token.assert_not_called()

    @pytest.mark.parametrize(
        ("stripe_error", "expected_error"),
        [
            pytest.param(
                stripe_lib.InvalidRequestError("No such token.", param="id"),
                SharedPaymentTokenError,
                id="invalid_token",
            ),
            pytest.param(
                stripe_lib.APIConnectionError("Network error."),
                stripe_lib.APIConnectionError,
                id="stripe_unavailable",
            ),
        ],
    )
    async def test_shared_payment_token_subscription_lookup_error(
        self,
        stripe_error: stripe_lib.StripeError,
        expected_error: type[Exception],
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_recurring_fixed: Checkout,
    ) -> None:
        stripe_service_mock.get_shared_payment_granted_token.side_effect = stripe_error

        with pytest.raises(expected_error):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_recurring_fixed,
                CheckoutConfirmSharedPaymentToken.model_validate(
                    {
                        "shared_payment_token_id": "spt_123",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "customer_billing_address": {"country": "FR"},
                    }
                ),
            )

        stripe_service_mock.create_payment_intent_from_shared_payment_token.assert_not_called()

    @pytest.mark.parametrize(
        ("shared_metadata", "challenged"),
        [
            pytest.param(
                {
                    "polar_callback_url": AGENT_CALLBACK_URL,
                    "polar_callback_secret": AGENT_CALLBACK_SECRET,
                },
                True,
                id="callback",
            ),
            pytest.param({"other": "value"}, False, id="no_callback"),
        ],
    )
    async def test_shared_payment_token_callback(
        self,
        shared_metadata: dict[str, str],
        challenged: bool,
        mocker: MockerFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_recurring_fixed: Checkout,
    ) -> None:
        verify_callback_mock = mocker.patch(
            "polar.shared_payment_token.service.verify_callback", autospec=True
        )
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.get_shared_payment_granted_token.return_value = {
            "id": "spt_123",
            "usage_limits": {
                "currency": checkout_recurring_fixed.currency,
                "recurring": {"interval": "month", "interval_count": 1},
            },
            "shared_metadata": shared_metadata,
        }
        stripe_service_mock.create_payment_intent_from_shared_payment_token.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_recurring_fixed,
            CheckoutConfirmSharedPaymentToken.model_validate(
                {
                    "shared_payment_token_id": "spt_123",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert AGENT_CALLBACK_SECRET not in checkout.payment_processor_metadata.values()
        if challenged:
            verify_callback_mock.assert_awaited_once_with(
                AGENT_CALLBACK_URL, AGENT_CALLBACK_SECRET, None, ANY
            )
        else:
            verify_callback_mock.assert_not_awaited()

    @pytest.mark.parametrize(
        "shared_metadata",
        [
            pytest.param({"polar_callback_url": AGENT_CALLBACK_URL}, id="url_only"),
            pytest.param(
                {"polar_callback_secret": AGENT_CALLBACK_SECRET}, id="secret_only"
            ),
            pytest.param(
                {
                    "polar_callback_url": "http://agent.example.com/polar/spt",
                    "polar_callback_secret": AGENT_CALLBACK_SECRET,
                },
                id="url_not_https",
            ),
            pytest.param(
                {
                    "polar_callback_url": AGENT_CALLBACK_URL,
                    "polar_callback_secret": "not-a-webhook-secret",
                },
                id="secret_format",
            ),
        ],
    )
    async def test_shared_payment_token_callback_invalid(
        self,
        shared_metadata: dict[str, str],
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_recurring_fixed: Checkout,
    ) -> None:
        stripe_service_mock.get_shared_payment_granted_token.return_value = {
            "id": "spt_123",
            "usage_limits": {
                "currency": checkout_recurring_fixed.currency,
                "recurring": {"interval": "month", "interval_count": 1},
            },
            "shared_metadata": shared_metadata,
        }

        with pytest.raises(SharedPaymentTokenError) as e:
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_recurring_fixed,
                CheckoutConfirmSharedPaymentToken.model_validate(
                    {
                        "shared_payment_token_id": "spt_123",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "customer_billing_address": {"country": "FR"},
                    }
                ),
            )

        assert all(value not in e.value.message for value in shared_metadata.values())
        stripe_service_mock.create_payment_intent_from_shared_payment_token.assert_not_called()

    async def test_shared_payment_token_callback_challenge_failed(
        self,
        mocker: MockerFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_recurring_fixed: Checkout,
    ) -> None:
        mocker.patch(
            "polar.shared_payment_token.service.verify_callback",
            autospec=True,
            side_effect=CallbackEndpointError("challenge_failed"),
        )
        stripe_service_mock.get_shared_payment_granted_token.return_value = {
            "id": "spt_123",
            "usage_limits": {
                "currency": checkout_recurring_fixed.currency,
                "recurring": {"interval": "month", "interval_count": 1},
            },
            "shared_metadata": {
                "polar_callback_url": AGENT_CALLBACK_URL,
                "polar_callback_secret": AGENT_CALLBACK_SECRET,
            },
        }

        with pytest.raises(SharedPaymentTokenError):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_recurring_fixed,
                CheckoutConfirmSharedPaymentToken.model_validate(
                    {
                        "shared_payment_token_id": "spt_123",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "customer_billing_address": {"country": "FR"},
                    }
                ),
            )

        stripe_service_mock.create_payment_intent_from_shared_payment_token.assert_not_called()

    @pytest.mark.parametrize(
        ("public_key", "accepted"),
        [
            pytest.param(AGENT_PUBLIC_KEY, True, id="ed25519"),
            pytest.param("not-a-jwk", False, id="not_json"),
            pytest.param('{"kty":"RSA","n":"abc","e":"AQAB"}', False, id="rsa"),
            pytest.param(
                '{"kty":"OKP","crv":"Ed448","x":"abc"}', False, id="unsupported_curve"
            ),
            pytest.param('{"kty":"OKP","crv":"Ed25519"}', False, id="missing_x"),
            pytest.param(
                AGENT_PUBLIC_KEY[:-1]
                + ',"d":"nWGxne_9WmC6hEr0kuwsxERJxWl7MmkZcDusAxyuf2A"}',
                False,
                id="private_key",
            ),
        ],
    )
    async def test_shared_payment_token_public_key(
        self,
        public_key: str,
        accepted: bool,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_recurring_fixed: Checkout,
    ) -> None:
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.get_shared_payment_granted_token.return_value = {
            "id": "spt_123",
            "usage_limits": {
                "currency": checkout_recurring_fixed.currency,
                "recurring": {"interval": "month", "interval_count": 1},
            },
            "shared_metadata": {"polar_public_key": public_key},
        }
        create_mock = (
            stripe_service_mock.create_payment_intent_from_shared_payment_token
        )
        create_mock.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )
        confirm = checkout_service.confirm(
            session,
            auth_subject,
            checkout_recurring_fixed,
            CheckoutConfirmSharedPaymentToken.model_validate(
                {
                    "shared_payment_token_id": "spt_123",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        if accepted:
            checkout = await confirm
            assert checkout.status == CheckoutStatus.confirmed
            return
        with pytest.raises(SharedPaymentTokenError):
            await confirm
        create_mock.assert_not_called()

    async def test_shared_payment_token_free(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_free: Checkout,
    ) -> None:
        with pytest.raises(SharedPaymentTokenError):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_one_time_free,
                CheckoutConfirmSharedPaymentToken.model_validate(
                    {
                        "shared_payment_token_id": "spt_123",
                        "customer_email": "customer@example.com",
                    }
                ),
            )

    @pytest.mark.parametrize("trial_payment_setup_required", [True, False])
    async def test_shared_payment_token_trial(
        self,
        trial_payment_setup_required: bool,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        product: Product,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.checkout.service.enqueue_job")
        product.trial_payment_setup_required = trial_payment_setup_required
        await save_fixture(product)
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
        )
        assert checkout.trial_end is not None
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.get_shared_payment_granted_token.return_value = {
            "id": "spt_123",
            "usage_limits": {
                "currency": checkout.currency,
                "max_amount": checkout.total_amount,
                "expires_at": int(checkout.trial_end.timestamp()) + 86400,
                "recurring": {"interval": "month", "interval_count": 1},
            },
        }

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout,
            CheckoutConfirmSharedPaymentToken.model_validate(
                {
                    "shared_payment_token_id": "spt_123",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.analytics_metadata is not None
        assert checkout.analytics_metadata["agent_channel"] == "shared_payment_token"
        stripe_service_mock.create_payment_intent_from_shared_payment_token.assert_not_called()
        stripe_service_mock.create_setup_intent.assert_not_called()

        assert checkout.customer is not None
        payment_method = await PaymentMethodRepository.from_session(
            session
        ).get_by_customer_and_processor_id(
            checkout.customer.id, PaymentProcessor.stripe, "spt_123"
        )
        assert payment_method is not None
        assert payment_method.is_shared_payment_token
        enqueue_job_mock.assert_called_once_with(
            "checkout.success",
            checkout_id=checkout.id,
            payment_method_id=payment_method.id,
        )

    async def test_shared_payment_token_trial_requires_billing_address(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        product: Product,
    ) -> None:
        product.trial_payment_setup_required = False
        await save_fixture(product)
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout,
                CheckoutConfirmSharedPaymentToken.model_validate(
                    {
                        "shared_payment_token_id": "spt_123",
                        "customer_email": "customer@example.com",
                    }
                ),
            )

        error_locations = {error["loc"] for error in e.value.errors()}
        assert ("body", "customer_billing_address") in error_locations

    @pytest.mark.parametrize(
        "limits",
        [
            pytest.param({"expires_at": -86400}, id="expires_before_trial_end"),
            pytest.param({"max_amount": -1}, id="max_amount_under_first_charge"),
        ],
    )
    async def test_shared_payment_token_trial_invalid_grant(
        self,
        limits: dict[str, int],
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        product: Product,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.checkout.service.enqueue_job")
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
        )
        assert checkout.trial_end is not None
        usage_limits: dict[str, Any] = {
            "currency": checkout.currency,
            "max_amount": checkout.total_amount,
            "expires_at": None,
            "recurring": {"interval": "month", "interval_count": 1},
        }
        if "expires_at" in limits:
            usage_limits["expires_at"] = (
                int(checkout.trial_end.timestamp()) + limits["expires_at"]
            )
        if "max_amount" in limits:
            usage_limits["max_amount"] = checkout.total_amount + limits["max_amount"]
        stripe_service_mock.get_shared_payment_granted_token.return_value = {
            "id": "spt_123",
            "usage_limits": usage_limits,
        }

        with pytest.raises(SharedPaymentTokenError):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout,
                CheckoutConfirmSharedPaymentToken.model_validate(
                    {
                        "shared_payment_token_id": "spt_123",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "customer_billing_address": {"country": "FR"},
                    }
                ),
            )

        enqueue_job_mock.assert_not_called()

    async def test_shared_payment_token_trial_max_amount_includes_tax(
        self,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        calculate_tax_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        product: Product,
    ) -> None:
        product.trial_payment_setup_required = False
        await save_fixture(product)
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
        )
        assert checkout.trial_end is not None
        tax_amount = 100
        calculate_tax_mock.return_value = (
            {
                "processor_id": "TAX_PROCESSOR_ID",
                "amount": tax_amount,
                "tax_behavior": TaxBehavior.exclusive,
                "tax_breakdown": [],
            },
            TaxProcessor.numeral,
        )
        stripe_service_mock.get_shared_payment_granted_token.return_value = {
            "id": "spt_123",
            "usage_limits": {
                "currency": checkout.currency,
                "max_amount": checkout.net_amount,
                "expires_at": None,
                "recurring": {"interval": "month", "interval_count": 1},
            },
        }

        with pytest.raises(SharedPaymentTokenError):
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout,
                CheckoutConfirmSharedPaymentToken.model_validate(
                    {
                        "shared_payment_token_id": "spt_123",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "customer_billing_address": {
                            "country": "US",
                            "line1": "123 Main St",
                            "city": "San Francisco",
                            "state": "US-CA",
                            "postal_code": "94105",
                        },
                    }
                ),
            )

        assert checkout.tax_amount == tax_amount
        calculate_tax_mock.assert_awaited_once()

    async def test_shared_payment_token_rejected_by_stripe(
        self,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent_from_shared_payment_token.side_effect = stripe_lib.InvalidRequestError(
            "The shared payment token has expired.",
            "payment_method_data[shared_payment_granted_token]",
            json_body={
                "error": {
                    "type": "invalid_request_error",
                    "message": "The shared payment token has expired.",
                }
            },
        )

        with pytest.raises(PaymentError) as e:
            await checkout_service.confirm(
                session,
                auth_subject,
                checkout_one_time_fixed,
                CheckoutConfirmSharedPaymentToken.model_validate(
                    {
                        "shared_payment_token_id": "spt_123",
                        "customer_name": "Customer Name",
                        "customer_email": "customer@example.com",
                        "customer_billing_address": {"country": "FR"},
                    }
                ),
            )

        assert e.value.error_type == "invalid_request_error"
        assert e.value.error == "The shared payment token has expired."

    async def test_shared_payment_token_requires_action(
        self,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Anonymous],
        checkout_one_time_fixed: Checkout,
    ) -> None:
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent_from_shared_payment_token.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID",
            client_secret="CLIENT_SECRET",
            status="requires_action",
            next_action=SimpleNamespace(type="shared_payment_token_action"),
        )

        checkout = await checkout_service.confirm(
            session,
            auth_subject,
            checkout_one_time_fixed,
            CheckoutConfirmSharedPaymentToken.model_validate(
                {
                    "shared_payment_token_id": "spt_123",
                    "customer_name": "Customer Name",
                    "customer_email": "customer@example.com",
                    "customer_billing_address": {"country": "FR"},
                }
            ),
        )

        assert checkout.status == CheckoutStatus.confirmed
        assert checkout.payment_processor_metadata["intent_status"] == (
            "requires_action"
        )
        assert checkout.payment_processor_metadata["intent_next_action_type"] == (
            "shared_payment_token_action"
        )
        stripe_service_mock.cancel_payment_intent.assert_not_called()


@pytest.mark.anyio
class TestHandleSuccess:
    async def test_not_confirmed_checkout(
        self, session: AsyncSession, checkout_one_time_fixed: Checkout
    ) -> None:
        with pytest.raises(NotConfirmedCheckout):
            await checkout_service.handle_success(session, checkout_one_time_fixed)

    async def test_one_time(
        self,
        order_service_mock: MagicMock,
        subscription_service_mock: MagicMock,
        session: AsyncSession,
        checkout_confirmed_one_time: Checkout,
        payment: Payment,
    ) -> None:
        checkout = await checkout_service.handle_success(
            session, checkout_confirmed_one_time, payment
        )

        assert checkout.status == CheckoutStatus.succeeded
        order_service_mock.create_from_checkout_one_time.assert_called_once_with(
            ANY, checkout, payment
        )
        subscription_service_mock.create_or_update_from_checkout.assert_not_called()

    async def test_drops_next_action_type(
        self,
        save_fixture: SaveFixture,
        order_service_mock: MagicMock,
        session: AsyncSession,
        checkout_confirmed_one_time: Checkout,
        payment: Payment,
    ) -> None:
        checkout_confirmed_one_time.payment_processor_metadata = {
            **checkout_confirmed_one_time.payment_processor_metadata,
            "intent_status": "requires_action",
            "intent_next_action_type": "shared_payment_token_action",
        }
        await save_fixture(checkout_confirmed_one_time)

        checkout = await checkout_service.handle_success(
            session, checkout_confirmed_one_time, payment
        )

        assert checkout.payment_processor_metadata["intent_status"] == "succeeded"
        assert "intent_next_action_type" not in checkout.payment_processor_metadata

    async def test_archived_price_fulfills(
        self,
        save_fixture: SaveFixture,
        order_service_mock: MagicMock,
        subscription_service_mock: MagicMock,
        session: AsyncSession,
        checkout_confirmed_one_time: Checkout,
        payment: Payment,
    ) -> None:
        product_price = checkout_confirmed_one_time.product_price
        assert product_price is not None
        product_price.is_archived = True
        await save_fixture(product_price)

        checkout = await checkout_service.handle_success(
            session, checkout_confirmed_one_time, payment
        )

        assert checkout.status == CheckoutStatus.succeeded
        order_service_mock.create_from_checkout_one_time.assert_called_once_with(
            ANY, checkout, payment
        )
        subscription_service_mock.create_or_update_from_checkout.assert_not_called()

    async def test_recurring(
        self,
        order_service_mock: MagicMock,
        subscription_service_mock: MagicMock,
        session: AsyncSession,
        checkout_confirmed_recurring: Checkout,
        payment: Payment,
    ) -> None:
        subscription_mock = MagicMock()
        subscription_service_mock.create_or_update_from_checkout.return_value = (
            subscription_mock,
            True,
        )

        checkout = await checkout_service.handle_success(
            session, checkout_confirmed_recurring, payment
        )

        assert checkout.status == CheckoutStatus.succeeded
        subscription_service_mock.create_or_update_from_checkout.assert_called_once_with(
            ANY, checkout, None
        )
        order_service_mock.create_from_checkout_subscription.assert_called_once_with(
            ANY,
            checkout,
            subscription_mock,
            OrderBillingReasonInternal.subscription_create,
            payment,
        )

    async def test_recurring_trial(
        self,
        save_fixture: SaveFixture,
        order_service_mock: MagicMock,
        subscription_service_mock: MagicMock,
        session: AsyncSession,
        checkout_confirmed_recurring: Checkout,
        customer: Customer,
        payment: Payment,
    ) -> None:
        subscription_mock = MagicMock()
        subscription_service_mock.create_or_update_from_checkout.return_value = (
            subscription_mock,
            True,
        )

        checkout_confirmed_recurring.trial_end = utc_now() + timedelta(days=14)
        checkout_confirmed_recurring.customer = customer
        await save_fixture(checkout_confirmed_recurring)

        checkout = await checkout_service.handle_success(
            session, checkout_confirmed_recurring, payment
        )

        assert checkout.status == CheckoutStatus.succeeded
        subscription_service_mock.create_or_update_from_checkout.assert_called_once_with(
            ANY, checkout, None
        )
        order_service_mock.create_from_checkout_subscription.assert_called_once_with(
            ANY,
            checkout,
            subscription_mock,
            OrderBillingReasonInternal.subscription_create,
            payment,
        )

        trial_redemption_repository = TrialRedemptionRepository.from_session(session)
        trial_redemptions = await trial_redemption_repository.get_all(
            trial_redemption_repository.get_base_statement()
        )
        assert len(trial_redemptions) == 1
        trial_redemption = trial_redemptions[0]
        assert trial_redemption.customer_id == customer.id

    async def test_seat_based_single_seat_auto_claims(
        self,
        save_fixture: SaveFixture,
        order_service_mock: MagicMock,
        subscription_service_mock: MagicMock,
        seat_service_mock: MagicMock,
        session: AsyncSession,
        product_seat_based: Product,
        customer: Customer,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_seat_based],
            status=CheckoutStatus.confirmed,
            seats=1,
        )
        subscription_mock = MagicMock()
        subscription_mock.customer = customer
        subscription_service_mock.create_or_update_from_checkout.return_value = (
            subscription_mock,
            True,
        )

        await checkout_service.handle_success(session, checkout)

        seat_service_mock.assign_seat.assert_called_once_with(
            ANY,
            subscription_mock,
            email=customer.email,
            immediate_claim=True,
        )

    async def test_seat_based_multi_seat_auto_claims_buyer_seat(
        self,
        save_fixture: SaveFixture,
        subscription_service_mock: MagicMock,
        seat_service_mock: MagicMock,
        session: AsyncSession,
        product_seat_based: Product,
        customer: Customer,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_seat_based],
            status=CheckoutStatus.confirmed,
            seats=3,
        )
        subscription_mock = MagicMock()
        subscription_mock.customer = customer
        subscription_service_mock.create_or_update_from_checkout.return_value = (
            subscription_mock,
            True,
        )

        await checkout_service.handle_success(session, checkout)

        # A single seat is claimed for the buyer; the remaining seats stay
        # available for them to invite teammates.
        seat_service_mock.assign_seat.assert_called_once_with(
            ANY,
            subscription_mock,
            email=customer.email,
            immediate_claim=True,
        )

    async def test_seat_based_custom_success_url_does_not_auto_claim(
        self,
        save_fixture: SaveFixture,
        subscription_service_mock: MagicMock,
        seat_service_mock: MagicMock,
        session: AsyncSession,
        product_seat_based: Product,
        customer: Customer,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_seat_based],
            status=CheckoutStatus.confirmed,
            seats=1,
            success_url="https://example.com/thanks",
        )
        subscription_mock = MagicMock()
        subscription_mock.customer = customer
        subscription_service_mock.create_or_update_from_checkout.return_value = (
            subscription_mock,
            True,
        )

        await checkout_service.handle_success(session, checkout)

        seat_service_mock.assign_seat.assert_not_called()

    async def test_non_seat_based_does_not_auto_claim(
        self,
        order_service_mock: MagicMock,
        subscription_service_mock: MagicMock,
        seat_service_mock: MagicMock,
        session: AsyncSession,
        checkout_confirmed_recurring: Checkout,
        payment: Payment,
    ) -> None:
        subscription_service_mock.create_or_update_from_checkout.return_value = (
            MagicMock(),
            True,
        )

        await checkout_service.handle_success(
            session, checkout_confirmed_recurring, payment
        )

        seat_service_mock.assign_seat.assert_not_called()

    async def test_seat_based_one_time_first_purchase_auto_claims(
        self,
        save_fixture: SaveFixture,
        seat_service_mock: MagicMock,
        session: AsyncSession,
        product_one_time_seat_based: Product,
        customer: Customer,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_one_time_seat_based],
            status=CheckoutStatus.confirmed,
            seats=1,
        )
        order = await create_order(
            save_fixture,
            customer=customer,
            product=product_one_time_seat_based,
            status=OrderStatus.paid,
        )

        await checkout_service._maybe_auto_claim_buyer_seat(
            session, checkout, None, order
        )

        seat_service_mock.assign_seat.assert_called_once_with(
            ANY,
            order,
            email=customer.email,
            immediate_claim=True,
        )

    async def test_seat_based_one_time_multi_seat_first_purchase_auto_claims_via_handle_success(
        self,
        save_fixture: SaveFixture,
        order_service_mock: MagicMock,
        seat_service_mock: MagicMock,
        session: AsyncSession,
        product_one_time_seat_based: Product,
        customer: Customer,
    ) -> None:
        # Exercise the public ``handle_success`` entry point (not the private
        # ``_maybe_auto_claim_buyer_seat`` helper directly) so we verify the
        # one-time Order minted inside ``handle_success`` is correctly wired
        # into the auto-claim helper for a multi-seat purchase.
        checkout = await create_checkout(
            save_fixture,
            products=[product_one_time_seat_based],
            status=CheckoutStatus.confirmed,
            seats=3,
        )
        order = await create_order(
            save_fixture,
            customer=customer,
            product=product_one_time_seat_based,
            status=OrderStatus.paid,
        )
        order_service_mock.create_from_checkout_one_time.return_value = order

        await checkout_service.handle_success(session, checkout)

        # A single seat is claimed for the buyer; the remaining seats stay
        # available for them to invite teammates.
        seat_service_mock.assign_seat.assert_called_once_with(
            ANY,
            order,
            email=customer.email,
            immediate_claim=True,
        )

    async def test_seat_based_one_time_repeat_purchase_does_not_reclaim_via_handle_success(
        self,
        save_fixture: SaveFixture,
        order_service_mock: MagicMock,
        seat_service_mock: MagicMock,
        session: AsyncSession,
        product_one_time_seat_based: Product,
        customer: Customer,
    ) -> None:
        # As above, drive the public ``handle_success`` entry point so the
        # repeat-purchase guard inside ``_maybe_auto_claim_buyer_seat`` sees the
        # freshly minted one-time Order.
        previous_order = await create_order(
            save_fixture,
            customer=customer,
            product=product_one_time_seat_based,
            status=OrderStatus.paid,
        )
        await create_customer_seat(
            save_fixture,
            order=previous_order,
            customer=customer,
            status=SeatStatus.claimed,
            email=customer.email,
        )

        checkout = await create_checkout(
            save_fixture,
            products=[product_one_time_seat_based],
            status=CheckoutStatus.confirmed,
            seats=3,
        )
        order = await create_order(
            save_fixture,
            customer=customer,
            product=product_one_time_seat_based,
            status=OrderStatus.paid,
        )
        order_service_mock.create_from_checkout_one_time.return_value = order

        await checkout_service.handle_success(session, checkout)

        seat_service_mock.assign_seat.assert_not_called()


@pytest.mark.anyio
class TestHandleFailure:
    @pytest.mark.parametrize(
        "status",
        [
            CheckoutStatus.open,
            CheckoutStatus.expired,
            CheckoutStatus.succeeded,
            CheckoutStatus.failed,
        ],
    )
    async def test_unrecoverable_status(
        self,
        status: CheckoutStatus,
        save_fixture: SaveFixture,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        checkout_one_time_fixed.status = status
        await save_fixture(checkout_one_time_fixed)

        checkout = await checkout_service.handle_failure(
            session, checkout_one_time_fixed
        )

        assert checkout.status == status

    async def test_valid(
        self, session: AsyncSession, checkout_confirmed_one_time: Checkout
    ) -> None:
        checkout = await checkout_service.handle_failure(
            session, checkout_confirmed_one_time
        )

        assert checkout.status == CheckoutStatus.open

    async def test_valid_with_redemption(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        checkout_confirmed_one_time: Checkout,
        discount_fixed_once: Discount,
    ) -> None:
        metadata = {
            "intent_id": "pi_current",
            "intent_client_secret": "pi_current_secret_test",
            "intent_status": "requires_action",
        }
        checkout_confirmed_one_time.payment_processor_metadata = metadata
        await save_fixture(checkout_confirmed_one_time)
        discount_redemption = DiscountRedemption(
            discount=discount_fixed_once,
            checkout=checkout_confirmed_one_time,
        )
        await save_fixture(discount_redemption)
        remove_redemption = mocker.spy(discount_service, "remove_checkout_redemption")

        checkout = await checkout_service.handle_failure(
            session, checkout_confirmed_one_time
        )

        discount_redemption_repository = DiscountRedemptionRepository.from_session(
            session
        )
        assert checkout.status == CheckoutStatus.open
        assert checkout.payment_processor_metadata == {"intent_id": "pi_current"}
        assert (
            await discount_redemption_repository.get_by_id(discount_redemption.id)
            is None
        )
        await checkout_service.handle_failure(session, checkout)
        remove_redemption.assert_called_once()


@pytest.mark.anyio
class TestCancelPayment:
    @pytest.mark.parametrize(
        "status",
        [
            CheckoutStatus.open,
            CheckoutStatus.expired,
            CheckoutStatus.succeeded,
            CheckoutStatus.failed,
        ],
    )
    async def test_not_confirmed(
        self,
        status: CheckoutStatus,
        save_fixture: SaveFixture,
        session: AsyncSession,
        stripe_service_mock: MagicMock,
        product_one_time: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_one_time],
            status=status,
            payment_processor_metadata={"intent_id": "pi_current"},
        )

        checkout = await checkout_service.cancel_payment(session, checkout)

        assert checkout.status == status
        stripe_service_mock.cancel_payment_intent.assert_not_called()

    async def test_no_intent(
        self,
        session: AsyncSession,
        stripe_service_mock: MagicMock,
        checkout_confirmed_one_time: Checkout,
    ) -> None:
        checkout = await checkout_service.cancel_payment(
            session, checkout_confirmed_one_time
        )

        assert checkout.status == CheckoutStatus.confirmed
        stripe_service_mock.cancel_payment_intent.assert_not_called()
        stripe_service_mock.cancel_setup_intent.assert_not_called()

    async def test_payment_intent_canceled(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        stripe_service_mock: MagicMock,
        product_one_time: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_one_time],
            status=CheckoutStatus.confirmed,
            payment_processor_metadata={
                "intent_id": "pi_current",
                "intent_client_secret": "pi_current_secret_test",
                "intent_status": "requires_action",
            },
        )
        stripe_service_mock.cancel_payment_intent.return_value = SimpleNamespace(
            status="canceled"
        )

        checkout = await checkout_service.cancel_payment(session, checkout)

        stripe_service_mock.cancel_payment_intent.assert_called_once_with("pi_current")
        assert checkout.status == CheckoutStatus.open
        assert checkout.payment_processor_metadata == {"intent_id": "pi_current"}

    async def test_setup_intent_canceled(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        stripe_service_mock: MagicMock,
        product: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            status=CheckoutStatus.confirmed,
            trial_interval=TrialInterval.month,
            trial_interval_count=1,
            payment_processor_metadata={
                "intent_id": "seti_current",
                "intent_client_secret": "seti_current_secret_test",
                "intent_status": "requires_action",
            },
        )
        stripe_service_mock.cancel_setup_intent.return_value = SimpleNamespace(
            status="canceled"
        )

        checkout = await checkout_service.cancel_payment(session, checkout)

        stripe_service_mock.cancel_setup_intent.assert_called_once_with("seti_current")
        stripe_service_mock.cancel_payment_intent.assert_not_called()
        assert checkout.status == CheckoutStatus.open

    @pytest.mark.parametrize(
        ("intent_status", "expected_status"),
        [
            ("succeeded", CheckoutStatus.confirmed),
            ("processing", CheckoutStatus.confirmed),
            ("canceled", CheckoutStatus.open),
        ],
    )
    async def test_intent_not_cancelable(
        self,
        intent_status: str,
        expected_status: CheckoutStatus,
        save_fixture: SaveFixture,
        session: AsyncSession,
        stripe_service_mock: MagicMock,
        product_one_time: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_one_time],
            status=CheckoutStatus.confirmed,
            payment_processor_metadata={
                "intent_id": "pi_current",
                "intent_client_secret": "pi_current_secret_test",
                "intent_status": "requires_action",
            },
        )
        stripe_service_mock.cancel_payment_intent.side_effect = (
            stripe_lib.InvalidRequestError("Cannot cancel", param=None)
        )
        stripe_service_mock.get_payment_intent.return_value = SimpleNamespace(
            status=intent_status
        )

        checkout = await checkout_service.cancel_payment(session, checkout)

        stripe_service_mock.get_payment_intent.assert_called_once_with("pi_current")
        assert checkout.status == expected_status


@pytest.mark.anyio
class TestCheckoutCreatedEvent:
    @pytest.mark.auth(AuthSubjectFixture(subject="user"))
    async def test_event_created(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        product_one_time: Product,
    ) -> None:
        price = product_one_time.prices[0]
        checkout = await checkout_service.create(
            session,
            CheckoutPriceCreate(product_price_id=price.id),
            auth_subject,
        )

        events = await get_all_by_name(session, SystemEvent.checkout_created)

        assert len(events) == 1
        event = events[0]
        assert event.organization_id == checkout.organization_id
        assert event.customer_id is None
        assert event.user_metadata["checkout_id"] == str(checkout.id)
        assert event.user_metadata["checkout_status"] == checkout.status
        assert event.user_metadata["product_id"] == str(checkout.product_id)


@pytest.mark.anyio
class TestUSShortBillingAddressExposure:
    @pytest.mark.parametrize(("country", "exposed"), [("US", True), ("FR", False)])
    async def test_exposure_on_open(
        self,
        country: str,
        exposed: bool,
        mocker: MockerFixture,
        monkeypatch: pytest.MonkeyPatch,
        save_fixture: SaveFixture,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        monkeypatch.setattr(settings, "ENV", Environment.production)
        posthog_mock = mocker.patch("polar.checkout.service.posthog")
        checkout_one_time_fixed.customer_billing_address = Address(
            country=CountryAlpha2(country)
        )
        await save_fixture(checkout_one_time_fixed)

        await checkout_service.mark_opened(
            session, checkout_one_time_fixed, "distinct_id"
        )

        events = {
            call.kwargs["event"]: call.kwargs["properties"]
            for call in posthog_mock.capture.call_args_list
        }
        assert "$feature_flag_called" not in events
        open_properties = events["storefront:subscriptions:checkout:open"]
        assert open_properties.get("$feature/checkout_us_short_billing_address") == (
            checkout_one_time_fixed.us_short_billing_address_variant
            if exposed
            else None
        )
        if exposed:
            assert checkout_one_time_fixed.us_short_billing_address_variant in {
                "control",
                "treatment",
            }


@pytest.mark.anyio
class TestMarkOpened:
    async def test_sets_opened_at(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        posthog_mock = mocker.patch("polar.checkout.service.posthog")

        assert checkout_one_time_fixed.analytics_metadata is None

        checkout = await checkout_service.mark_opened(session, checkout_one_time_fixed)

        assert checkout.analytics_metadata is not None
        assert checkout.analytics_metadata.get("opened_at") is not None

    async def test_fires_posthog_event(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        posthog_mock = mocker.patch("polar.checkout.service.posthog")

        checkout_one_time_fixed.customer_email = "test@example.com"

        await checkout_service.mark_opened(session, checkout_one_time_fixed)

        posthog_mock.capture.assert_called_once()
        call_kwargs = posthog_mock.capture.call_args
        assert call_kwargs[1]["distinct_id"] == "test@example.com"
        assert call_kwargs[1]["event"] == "storefront:subscriptions:checkout:open"
        assert call_kwargs[1]["properties"]["checkout_id"] == str(
            checkout_one_time_fixed.id
        )

    async def test_idempotent_no_update(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        posthog_mock = mocker.patch("polar.checkout.service.posthog")

        original_opened_at = utc_now().isoformat()
        checkout_one_time_fixed.analytics_metadata = {"opened_at": original_opened_at}
        await save_fixture(checkout_one_time_fixed)

        checkout = await checkout_service.mark_opened(session, checkout_one_time_fixed)

        assert checkout.analytics_metadata is not None
        assert checkout.analytics_metadata.get("opened_at") == original_opened_at
        posthog_mock.capture.assert_not_called()

    async def test_fallback_distinct_id(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        """When no distinct_id or email, falls back to checkout:{id} for A/B test consistency."""
        posthog_mock = mocker.patch("polar.checkout.service.posthog")

        checkout_one_time_fixed.customer_email = None

        await checkout_service.mark_opened(session, checkout_one_time_fixed)

        posthog_mock.capture.assert_called_once()
        call_kwargs = posthog_mock.capture.call_args
        assert call_kwargs[1]["distinct_id"] == f"checkout:{checkout_one_time_fixed.id}"

    async def test_posthog_failure_does_not_break_checkout(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        checkout_one_time_fixed: Checkout,
    ) -> None:
        """PostHog failures should be caught and logged, not break the checkout flow."""
        posthog_mock = mocker.patch("polar.checkout.service.posthog")
        posthog_mock.capture.side_effect = Exception("PostHog is down")
        log_mock = mocker.patch("polar.checkout.service.log")

        assert checkout_one_time_fixed.analytics_metadata is None

        checkout = await checkout_service.mark_opened(session, checkout_one_time_fixed)

        assert checkout.analytics_metadata is not None
        assert checkout.analytics_metadata.get("opened_at") is not None
        log_mock.error.assert_called_once()


@pytest.mark.anyio
class TestHandleSuccessPostHogTracking:
    async def test_fires_checkout_complete_event(
        self,
        mocker: MockerFixture,
        order_service_mock: MagicMock,
        session: AsyncSession,
        checkout_confirmed_one_time: Checkout,
        payment: Payment,
    ) -> None:
        posthog_mock = mocker.patch("polar.checkout.service.posthog")
        checkout_confirmed_one_time.customer_email = "customer@example.com"

        checkout = await checkout_service.handle_success(
            session, checkout_confirmed_one_time, payment
        )

        assert checkout.status == CheckoutStatus.succeeded

        posthog_mock.capture.assert_called_once()
        call_kwargs = posthog_mock.capture.call_args
        assert call_kwargs[1]["distinct_id"] == "customer@example.com"
        assert call_kwargs[1]["event"] == "storefront:subscriptions:checkout:complete"
        assert call_kwargs[1]["properties"]["checkout_id"] == str(checkout.id)

    async def test_fallback_distinct_id(
        self,
        mocker: MockerFixture,
        order_service_mock: MagicMock,
        session: AsyncSession,
        checkout_confirmed_one_time: Checkout,
        payment: Payment,
    ) -> None:
        """When no distinct_id or email, falls back to checkout:{id} for A/B test consistency."""
        posthog_mock = mocker.patch("polar.checkout.service.posthog")
        checkout_confirmed_one_time.customer_email = None

        await checkout_service.handle_success(
            session, checkout_confirmed_one_time, payment
        )

        posthog_mock.capture.assert_called_once()
        call_kwargs = posthog_mock.capture.call_args
        assert (
            call_kwargs[1]["distinct_id"]
            == f"checkout:{checkout_confirmed_one_time.id}"
        )

    async def test_posthog_failure_does_not_break_checkout(
        self,
        mocker: MockerFixture,
        order_service_mock: MagicMock,
        session: AsyncSession,
        checkout_confirmed_one_time: Checkout,
        payment: Payment,
    ) -> None:
        """PostHog failures should be caught and logged, not break the checkout flow."""
        posthog_mock = mocker.patch("polar.checkout.service.posthog")
        posthog_mock.capture.side_effect = Exception("PostHog is down")
        log_mock = mocker.patch("polar.checkout.service.log")

        checkout = await checkout_service.handle_success(
            session, checkout_confirmed_one_time, payment
        )

        assert checkout.status == CheckoutStatus.succeeded
        log_mock.error.assert_called_once()


@pytest.mark.anyio
async def test_send_expiration_events(
    session: AsyncSession,
    save_fixture: SaveFixture,
    product: Product,
    mocker: MockerFixture,
) -> None:
    checkout = await create_checkout(
        save_fixture,
        products=[product],
        status=CheckoutStatus.expired,
        expires_at=utc_now() - timedelta(days=1),
    )

    mock_send = mocker.patch("polar.checkout.service.webhook_service.send")

    await checkout_service.send_expiration_events(session, checkout)

    mock_send.assert_called_once()
    args = mock_send.call_args
    assert args[0][2] == WebhookEventType.checkout_expired
    assert args[0][3].id == checkout.id


@pytest.mark.anyio
class TestCreateUnitBasedCheckout:
    @pytest.mark.auth
    async def test_with_units(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        product_unit_based: Product,
    ) -> None:
        price = product_unit_based.prices[0]
        assert isinstance(price, ProductPriceUnit)

        checkout = await checkout_service.create(
            session,
            CheckoutProductCreate(product_id=product_unit_based.id, units=10),
            auth_subject,
        )

        assert checkout.units == 10
        assert checkout.seats is None
        assert checkout.amount == price.calculate_amount(10) == 29000
        assert checkout.currency == price.price_currency

    @pytest.mark.auth
    async def test_with_units_on_one_time_product(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        product = await create_product_unit_based(
            save_fixture,
            organization=organization,
            price_per_unit=2900,
            recurring_interval=None,
        )

        checkout = await checkout_service.create(
            session,
            CheckoutProductCreate(product_id=product.id, units=10),
            auth_subject,
        )

        assert checkout.units == 10
        assert checkout.amount == 29000

    @pytest.mark.auth
    async def test_without_units_defaults_to_one(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        product_unit_based: Product,
    ) -> None:
        checkout = await checkout_service.create(
            session,
            CheckoutProductCreate(product_id=product_unit_based.id),
            auth_subject,
        )

        assert checkout.units == 1
        assert checkout.amount == 2900

    @pytest.mark.auth
    async def test_without_units_defaults_to_minimum(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        product_unit_based_with_min: Product,
    ) -> None:
        checkout = await checkout_service.create(
            session,
            CheckoutProductCreate(product_id=product_unit_based_with_min.id),
            auth_subject,
        )

        assert checkout.units == 5
        assert checkout.amount == 5 * 2900

    @pytest.mark.auth
    async def test_units_below_minimum_rejected(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        product_unit_based_with_min: Product,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutProductCreate(
                    product_id=product_unit_based_with_min.id, units=4
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_units_above_cap_rejected(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        product_unit_based_with_min: Product,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutProductCreate(
                    product_id=product_unit_based_with_min.id, units=101
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_units_on_non_unit_product_rejected(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutProductCreate(product_id=product.id, units=3),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_min_units_sets_default_and_narrows(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        product_unit_based: Product,
    ) -> None:
        checkout = await checkout_service.create(
            session,
            CheckoutProductCreate(
                product_id=product_unit_based.id, min_units=20, max_units=50
            ),
            auth_subject,
        )
        assert checkout.units == 20
        assert checkout.min_units == 20
        assert checkout.max_units == 50

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.update(session, checkout, CheckoutUpdate(units=51))

    @pytest.mark.auth
    async def test_min_units_on_non_unit_product_rejected(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await checkout_service.create(
                session,
                CheckoutProductCreate(product_id=product.id, min_units=2),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_update_units_recomputes_amount(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        product_unit_based: Product,
    ) -> None:
        price = product_unit_based.prices[0]
        assert isinstance(price, ProductPriceUnit)

        checkout = await checkout_service.create(
            session,
            CheckoutProductCreate(product_id=product_unit_based.id, units=3),
            auth_subject,
        )
        assert checkout.amount == price.calculate_amount(3)

        updated = await checkout_service.update(
            session, checkout, CheckoutUpdate(units=7)
        )

        assert updated.units == 7
        assert updated.amount == price.calculate_amount(7) == 7 * 2900

    @pytest.mark.auth
    async def test_update_units_on_non_unit_product_rejected(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        checkout = await checkout_service.create(
            session,
            CheckoutProductCreate(product_id=product.id),
            auth_subject,
        )

        with pytest.raises(PolarRequestValidationError):
            await checkout_service.update(session, checkout, CheckoutUpdate(units=3))
