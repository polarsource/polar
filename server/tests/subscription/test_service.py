import uuid
from collections import namedtuple
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import ANY, AsyncMock, MagicMock, call

import pytest
import stripe as stripe_lib
import time_machine
from babel.dates import format_date
from polar_currency import PresentmentCurrency
from pytest_mock import MockerFixture

from polar.auth.models import AuthSubject
from polar.billing_entry.repository import BillingEntryRepository
from polar.checkout.eventstream import CheckoutEvent
from polar.customer_seat.repository import CustomerSeatRepository
from polar.customer_seat.service import seat_service
from polar.email.schemas import (
    SubscriptionRenewalReminderEmail,
    SubscriptionRevokedEmail,
    SubscriptionTrialConversionReminderEmail,
    SubscriptionTrialPaymentMethodRequiredEmail,
)
from polar.enums import (
    PaymentMode,
    PaymentProcessor,
    SubscriptionPendingUpdateScope,
    SubscriptionProrationBehavior,
    SubscriptionRecurringInterval,
    TaxBehavior,
)
from polar.event.repository import EventRepository
from polar.event.system import SystemEvent
from polar.exceptions import (
    PaymentNotReady,
    PolarRequestValidationError,
    ResourceUnavailable,
)
from polar.kit.address import Address, CountryAlpha2
from polar.kit.pagination import PaginationParams
from polar.kit.trial import TrialInterval
from polar.kit.utils import utc_now
from polar.locker import Locker
from polar.meter.aggregation import AggregationFunction, PropertyAggregation
from polar.meter.filter import Filter, FilterConjunction
from polar.models import (
    Benefit,
    BillingInterval,
    Catalog,
    CatalogMigration,
    Customer,
    Discount,
    Event,
    Meter,
    OrderItem,
    Organization,
    PaymentMethod,
    Product,
    ReducerBucket,
    Subscription,
    SubscriptionProductPrice,
    User,
    UserOrganization,
)
from polar.models.benefit import BenefitType
from polar.models.billing_entry import BillingEntryDirection, BillingEntryType
from polar.models.billing_interval import UsagePolicy
from polar.models.catalog import CatalogStatus
from polar.models.checkout import CheckoutStatus
from polar.models.custom_field import CustomFieldType
from polar.models.customer import CustomerType
from polar.models.customer_seat import SeatStatus
from polar.models.discount import DiscountDuration, DiscountType
from polar.models.merchant_migration_record import MerchantMigrationCutoverStatus
from polar.models.order import OrderBillingReasonInternal, OrderStatus
from polar.models.organization import OrganizationStatus
from polar.models.product_price import ProductPriceAmountType, ProductPriceSeatUnit
from polar.models.subscription import CustomerCancellationReason, SubscriptionStatus
from polar.models.webhook_endpoint import WebhookEventType
from polar.notifications.notification import (
    MaintainerSubscriptionCancellationNotificationPayload,
    NotificationType,
)
from polar.notifications.service import PartialNotification
from polar.order.repository import OrderRepository
from polar.order.service import PaymentFailed, PaymentFailedReason
from polar.order.service import order as order_service
from polar.postgres import AsyncSession
from polar.product.guard import (
    MeteredPrice,
    is_fixed_price,
    is_metered_price,
    is_seat_price,
    is_static_price,
)
from polar.product.price_set import PriceSet
from polar.redis import Redis
from polar.reducer.service import get_reducer_bucket_start
from polar.reducer.service import reducer as reducer_service
from polar.subscription.repository import SubscriptionUpdateRepository
from polar.subscription.schemas import (
    SubscriptionCreateCustomer,
    SubscriptionCreateExternalCustomer,
    SubscriptionRevoke,
    SubscriptionUpdateBase,
    SubscriptionUpdateBillingPeriod,
    SubscriptionUpdateSeats,
)
from polar.subscription.service import (
    AboveMaximumSeats,
    AlreadyActiveSubscription,
    AlreadyCanceledSubscription,
    BelowMinimumSeats,
    CannotPauseSubscription,
    CannotReinstateSubscription,
    MissingCheckoutCustomer,
    NoScheduledPause,
    NotARecurringProduct,
    NotASeatBasedSubscription,
    NotBillableSubscription,
    NotPausedSubscription,
    NotTrialEndedSubscription,
    SeatsAlreadyAssigned,
    SubscriptionMeterCycleLag,
    SubscriptionNotScheduledToCancel,
    SubscriptionUpdateContext,
    TrialAlreadyRedeemed,
)
from polar.subscription.service import subscription as subscription_service
from polar.subscription.update import generate_subscription_update
from polar.trial_redemption.repository import TrialRedemptionRepository
from polar.trial_redemption.service import trial_redemption as trial_redemption_service
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.events import get_all_by_name
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_benefit,
    create_benefit_grant,
    create_canceled_subscription,
    create_checkout,
    create_custom_field,
    create_customer,
    create_customer_seat,
    create_discount,
    create_event,
    create_meter,
    create_order,
    create_payment_method,
    create_product,
    create_product_fixed_and_seat,
    create_product_price_seat_unit,
    create_product_price_unit_based,
    create_product_unit_based,
    create_subscription,
    create_subscription_with_seats,
    create_trialing_subscription,
    set_product_benefits,
)
from tests.merchant_migration._helpers import (
    build_connected_migration,
    stage_subscription_record,
)

Hooks = namedtuple(
    "Hooks",
    "updated activated canceled uncanceled revoked paused resumed migrated",
)
HookNames = frozenset(Hooks._fields)


def assert_hooks_called_once(subscription_hooks: Hooks, called: set[str]) -> None:
    for hook in called:
        getattr(subscription_hooks, hook).assert_called_once()

    not_called = HookNames - called
    for hook in not_called:
        getattr(subscription_hooks, hook).assert_not_called()


def reset_hooks(subscription_hooks: Hooks) -> None:
    for hook in HookNames:
        getattr(subscription_hooks, hook).reset_mock()


async def assert_order_exists(
    session: AsyncSession, subscription: Subscription
) -> None:
    order_repository = OrderRepository.from_session(session)
    orders = await order_repository.get_all_by_subscription(subscription.id)
    assert len(orders) > 0, (
        "Expected at least one order to be created for the subscription"
    )


def assert_webhook_sent_once(
    send_mock: MagicMock,
    event_type: WebhookEventType,
    organization: Organization,
    subscription: Subscription,
) -> None:
    event_calls = [
        mock_call
        for mock_call in send_mock.call_args_list
        if mock_call.args[1] == organization and mock_call.args[2] == event_type
    ]
    assert any(mock_call.args[3] == subscription for mock_call in event_calls)
    event_occurences = len(event_calls)
    assert event_occurences == 1, (
        f"Expected webhook {event_type} to be sent once, but was sent {event_occurences} times"
    )


def assert_webhook_not_sent(send_mock: MagicMock, event_type: WebhookEventType) -> None:
    for mock_calls in send_mock.call_args_list:
        assert mock_calls.args[2] != event_type, (
            f"Expected webhook {event_type} not to be sent"
        )


def build_stripe_payment_intent(
    *,
    amount: int = 0,
    status: str = "succeeded",
    customer: str | None = "CUSTOMER_ID",
    payment_method: str | None = "PAYMENT_METHOD_ID",
) -> stripe_lib.PaymentIntent:
    return stripe_lib.PaymentIntent.construct_from(
        {
            "id": "STRIPE_PAYMENT_INTENT_ID",
            "amount": amount,
            "status": status,
            "customer": customer,
            "payment_method": payment_method,
        },
        None,
    )


@pytest.fixture
def subscription_hooks(mocker: MockerFixture) -> Hooks:
    updated = mocker.patch.object(subscription_service, "_on_subscription_updated")
    activated = mocker.patch.object(subscription_service, "_on_subscription_activated")
    canceled = mocker.patch.object(subscription_service, "_on_subscription_canceled")
    uncanceled = mocker.patch.object(
        subscription_service, "_on_subscription_uncanceled"
    )
    revoked = mocker.patch.object(subscription_service, "_on_subscription_revoked")
    paused = mocker.patch.object(subscription_service, "_on_subscription_paused")
    resumed = mocker.patch.object(subscription_service, "_on_subscription_resumed")
    migrated = mocker.patch.object(subscription_service, "_on_subscription_migrated")
    return Hooks(
        updated=updated,
        activated=activated,
        canceled=canceled,
        uncanceled=uncanceled,
        revoked=revoked,
        paused=paused,
        resumed=resumed,
        migrated=migrated,
    )


@pytest.fixture
def publish_checkout_event_mock(mocker: MockerFixture) -> AsyncMock:
    return mocker.patch("polar.subscription.service.publish_checkout_event")


@pytest.fixture
def enqueue_benefits_grants_mock(mocker: MockerFixture) -> MagicMock:
    return mocker.patch.object(subscription_service, "enqueue_benefits_grants")


@pytest.fixture
def enqueue_job_mock(mocker: MockerFixture) -> MagicMock:
    return mocker.patch("polar.subscription.service.enqueue_job")


@pytest.fixture
def enqueue_email_mock(mocker: MockerFixture) -> MagicMock:
    return mocker.patch("polar.subscription.service.enqueue_email_template")


@pytest.fixture
def webhook_service_send_mock(mocker: MockerFixture) -> AsyncMock:
    return mocker.patch("polar.subscription.service.webhook_service.send")


@pytest.fixture
def frozen_time() -> Generator[datetime]:
    frozen_time = utc_now()
    with time_machine.travel(frozen_time, tick=False):
        yield frozen_time


@pytest.mark.anyio
class TestCreate:
    @pytest.mark.auth
    async def test_product_does_not_exist(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
    ) -> None:
        subscription_create = SubscriptionCreateCustomer(
            product_id=uuid.uuid4(),
            customer_id=uuid.uuid4(),
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await subscription_service.create(
                session, subscription_create, auth_subject
            )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "product_id")
        assert errors[0]["msg"] == "Product does not exist."

    @pytest.mark.auth
    async def test_product_not_recurring(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_one_time: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        subscription_create = SubscriptionCreateCustomer(
            product_id=product_one_time.id,
            customer_id=customer.id,
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await subscription_service.create(
                session, subscription_create, auth_subject
            )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "product_id")
        assert errors[0]["msg"] == "Product is not a recurring product."

    @pytest.mark.auth
    async def test_product_not_current(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        product.is_current = False
        await save_fixture(product)
        subscription_create = SubscriptionCreateCustomer(
            product_id=product.id,
            customer_id=customer.id,
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await subscription_service.create(
                session, subscription_create, auth_subject
            )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "product_id")
        assert errors[0]["msg"] == "Product is no longer sold. Use the current version."

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("trial_interval", "trial_interval_count", "trial_payment_setup_required"),
        [(None, None, True), (None, None, False), (TrialInterval.day, 14, True)],
    )
    async def test_product_not_free(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product: Product,
        customer: Customer,
        user_organization: UserOrganization,
        trial_interval: TrialInterval | None,
        trial_interval_count: int | None,
        trial_payment_setup_required: bool,
    ) -> None:
        product.trial_interval = trial_interval
        product.trial_interval_count = trial_interval_count
        product.trial_payment_setup_required = trial_payment_setup_required
        await save_fixture(product)
        subscription_create = SubscriptionCreateCustomer(
            product_id=product.id,
            customer_id=customer.id,
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await subscription_service.create(
                session, subscription_create, auth_subject
            )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "product_id")
        assert (
            errors[0]["msg"]
            == "Product is not free. The customer should go through a checkout to create a paid subscription."
        )

    @pytest.mark.auth
    @pytest.mark.parametrize("external_customer", [False, True])
    async def test_valid_trial(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product: Product,
        customer: Customer,
        user_organization: UserOrganization,
        frozen_time: datetime,
        subscription_hooks: Hooks,
        enqueue_benefits_grants_mock: MagicMock,
        external_customer: bool,
    ) -> None:
        product.trial_interval = TrialInterval.day
        product.trial_interval_count = 14
        product.trial_payment_setup_required = False
        product.meter_interval = SubscriptionRecurringInterval.month
        product.meter_interval_count = 1
        await save_fixture(product)
        customer.external_id = "trial-customer"
        await save_fixture(customer)
        subscription_create = (
            SubscriptionCreateExternalCustomer(
                product_id=product.id, external_customer_id=customer.external_id
            )
            if external_customer
            else SubscriptionCreateCustomer(
                product_id=product.id, customer_id=customer.id
            )
        )

        subscription = await subscription_service.create(
            session, subscription_create, auth_subject
        )

        assert subscription.status == SubscriptionStatus.trialing
        assert subscription.product_id == product.id
        assert subscription.customer_id == customer.id
        assert subscription.prices == product.prices
        assert subscription.amount == 1000
        assert subscription.started_at == frozen_time
        assert subscription.current_period_start == frozen_time
        assert subscription.trial_start == frozen_time
        assert subscription.trial_end == frozen_time + timedelta(days=14)
        assert subscription.current_period_end == subscription.trial_end
        assert subscription.current_meter_period_start is None
        assert subscription.current_meter_period_end is None
        assert subscription.payment_method_id is None
        redemption = await TrialRedemptionRepository.from_session(
            session
        ).get_first_by_organization_and_hints(
            product.organization_id, customer_email=customer.email, product=product.id
        )
        assert redemption is not None
        assert redemption.customer_id == customer.id
        assert_hooks_called_once(subscription_hooks, {"activated", "updated"})
        enqueue_benefits_grants_mock.assert_called_once_with(session, subscription)

    @pytest.mark.auth
    @pytest.mark.parametrize("prevent_trial_abuse", [False, True])
    async def test_trial_already_redeemed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product: Product,
        customer: Customer,
        user_organization: UserOrganization,
        subscription_hooks: Hooks,
        enqueue_benefits_grants_mock: MagicMock,
        prevent_trial_abuse: bool,
    ) -> None:
        product.trial_interval = TrialInterval.day
        product.trial_interval_count = 14
        product.trial_payment_setup_required = False
        product.organization.subscription_settings = {
            **product.organization.subscription_settings,
            "prevent_trial_abuse": prevent_trial_abuse,
        }
        await save_fixture(product)
        await save_fixture(product.organization)
        await trial_redemption_service.create_trial_redemption(
            session, customer=customer
        )
        await session.flush()
        subscription_create = SubscriptionCreateCustomer(
            product_id=product.id, customer_id=customer.id
        )

        if prevent_trial_abuse:
            with pytest.raises(TrialAlreadyRedeemed):
                await subscription_service.create(
                    session, subscription_create, auth_subject
                )
            enqueue_benefits_grants_mock.assert_not_called()
        else:
            subscription = await subscription_service.create(
                session, subscription_create, auth_subject
            )
            assert subscription.status == SubscriptionStatus.trialing

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("existing_status", "allow_multiple_subscriptions"),
        [
            (SubscriptionStatus.active, False),
            (SubscriptionStatus.trialing, False),
            (SubscriptionStatus.canceled, False),
            (SubscriptionStatus.active, True),
        ],
    )
    async def test_trial_subscription_uniqueness(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        product: Product,
        customer: Customer,
        user_organization: UserOrganization,
        subscription_hooks: Hooks,
        enqueue_benefits_grants_mock: MagicMock,
        existing_status: SubscriptionStatus,
        allow_multiple_subscriptions: bool,
    ) -> None:
        organization.subscription_settings = {
            **organization.subscription_settings,
            "allow_multiple_subscriptions": allow_multiple_subscriptions,
        }
        await save_fixture(organization)
        product.trial_interval = TrialInterval.day
        product.trial_interval_count = 14
        product.trial_payment_setup_required = False
        await save_fixture(product)
        await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=existing_status,
        )
        subscription_create = SubscriptionCreateCustomer(
            product_id=product.id, customer_id=customer.id
        )

        if not allow_multiple_subscriptions and SubscriptionStatus.is_billable(
            existing_status
        ):
            with pytest.raises(AlreadyActiveSubscription):
                await subscription_service.create(
                    session, subscription_create, auth_subject
                )
        else:
            subscription = await subscription_service.create(
                session, subscription_create, auth_subject
            )
            assert subscription.status == SubscriptionStatus.trialing

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("existing_status", "allow_multiple_subscriptions"),
        [
            (SubscriptionStatus.active, False),
            (SubscriptionStatus.canceled, False),
            (SubscriptionStatus.active, True),
        ],
    )
    async def test_free_subscription_uniqueness(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        product: Product,
        product_recurring_free_price: Product,
        customer: Customer,
        user_organization: UserOrganization,
        subscription_hooks: Hooks,
        enqueue_benefits_grants_mock: MagicMock,
        existing_status: SubscriptionStatus,
        allow_multiple_subscriptions: bool,
    ) -> None:
        organization.subscription_settings = {
            **organization.subscription_settings,
            "allow_multiple_subscriptions": allow_multiple_subscriptions,
        }
        await save_fixture(organization)
        await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=existing_status,
        )
        subscription_create = SubscriptionCreateCustomer(
            product_id=product_recurring_free_price.id, customer_id=customer.id
        )

        if not allow_multiple_subscriptions and SubscriptionStatus.is_billable(
            existing_status
        ):
            with pytest.raises(AlreadyActiveSubscription):
                await subscription_service.create(
                    session, subscription_create, auth_subject
                )
            enqueue_benefits_grants_mock.assert_not_called()
        else:
            subscription = await subscription_service.create(
                session, subscription_create, auth_subject
            )
            assert subscription.status == SubscriptionStatus.active

    @pytest.mark.auth
    async def test_product_no_price_in_default_currency(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        product_recurring_free_price: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        organization.default_presentment_currency = PresentmentCurrency.eur
        await save_fixture(organization)

        subscription_create = SubscriptionCreateCustomer(
            product_id=product_recurring_free_price.id,
            customer_id=customer.id,
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await subscription_service.create(
                session, subscription_create, auth_subject
            )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "product_id")
        assert errors[0]["msg"] == "Product has no price in EUR."

    @pytest.mark.auth
    async def test_product_no_price_in_requested_currency(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_recurring_free_price: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        subscription_create = SubscriptionCreateCustomer(
            product_id=product_recurring_free_price.id,
            customer_id=customer.id,
            currency=PresentmentCurrency.pln,
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await subscription_service.create(
                session, subscription_create, auth_subject
            )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "product_id")
        assert errors[0]["msg"] == "Product has no price in PLN."

    @pytest.mark.auth
    async def test_product_not_free_in_requested_currency(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(None, "usd"), (4000, "pln")],
        )
        subscription_create = SubscriptionCreateCustomer(
            product_id=product.id,
            customer_id=customer.id,
            currency=PresentmentCurrency.pln,
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await subscription_service.create(
                session, subscription_create, auth_subject
            )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "product_id")
        assert (
            errors[0]["msg"]
            == "Product is not free. The customer should go through a checkout to create a paid subscription."
        )

    @pytest.mark.auth
    async def test_valid_with_currency(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(None, "usd"), (None, "pln")],
        )
        subscription_create = SubscriptionCreateCustomer(
            product_id=product.id,
            customer_id=customer.id,
            currency=PresentmentCurrency.pln,
        )

        subscription = await subscription_service.create(
            session, subscription_create, auth_subject
        )

        assert subscription.currency == "pln"
        assert len(subscription.prices) == 1
        assert subscription.prices[0].price_currency == "pln"

    @pytest.mark.auth
    async def test_valid_without_currency_uses_default(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(None, "usd"), (None, "pln")],
        )
        subscription_create = SubscriptionCreateCustomer(
            product_id=product.id,
            customer_id=customer.id,
        )

        subscription = await subscription_service.create(
            session, subscription_create, auth_subject
        )

        assert subscription.currency == "usd"
        assert len(subscription.prices) == 1
        assert subscription.prices[0].price_currency == "usd"

    @pytest.mark.auth
    async def test_valid_trial_with_discount(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        product.trial_interval = TrialInterval.day
        product.trial_interval_count = 14
        product.trial_payment_setup_required = False
        await save_fixture(product)
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=5000,
            duration=DiscountDuration.forever,
            organization=product.organization,
        )

        subscription = await subscription_service.create(
            session,
            SubscriptionCreateCustomer(
                product_id=product.id,
                customer_id=customer.id,
                discount_id=discount.id,
            ),
            auth_subject,
        )

        assert subscription.status == SubscriptionStatus.trialing
        assert subscription.discount == discount
        assert subscription.discount_applied_at is None
        await session.refresh(discount, {"redemptions_count"})
        assert discount.redemptions_count == 1

    @pytest.mark.auth
    async def test_valid_free_with_discount(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_recurring_free_price: Product,
        customer: Customer,
        user_organization: UserOrganization,
        frozen_time: datetime,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=5000,
            duration=DiscountDuration.once,
            organization=product_recurring_free_price.organization,
        )

        subscription = await subscription_service.create(
            session,
            SubscriptionCreateCustomer(
                product_id=product_recurring_free_price.id,
                customer_id=customer.id,
                discount_id=discount.id,
            ),
            auth_subject,
        )

        assert subscription.discount == discount
        assert subscription.discount_applied_at == frozen_time

    @pytest.mark.auth
    async def test_discount_not_applicable(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_recurring_free_price: Product,
        product: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=5000,
            duration=DiscountDuration.forever,
            organization=product.organization,
            products=[product],
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await subscription_service.create(
                session,
                SubscriptionCreateCustomer(
                    product_id=product_recurring_free_price.id,
                    customer_id=customer.id,
                    discount_id=discount.id,
                ),
                auth_subject,
            )

        errors = e.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "discount_id")

    @pytest.mark.auth
    async def test_discount_max_redemptions_reached(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_recurring_free_price: Product,
        customer: Customer,
        customer_second: Customer,
        user_organization: UserOrganization,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=5000,
            duration=DiscountDuration.forever,
            organization=product_recurring_free_price.organization,
            max_redemptions=1,
        )
        await subscription_service.create(
            session,
            SubscriptionCreateCustomer(
                product_id=product_recurring_free_price.id,
                customer_id=customer.id,
                discount_id=discount.id,
            ),
            auth_subject,
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await subscription_service.create(
                session,
                SubscriptionCreateCustomer(
                    product_id=product_recurring_free_price.id,
                    customer_id=customer_second.id,
                    discount_id=discount.id,
                ),
                auth_subject,
            )

        assert e.value.errors()[0]["loc"] == ("body", "discount_id")

    @pytest.mark.auth
    async def test_discount_redeemed_concurrently(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_recurring_free_price: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=5000,
            duration=DiscountDuration.forever,
            organization=product_recurring_free_price.organization,
        )
        mocker.patch(
            "polar.discount.service.DiscountService.is_redeemable_discount",
            side_effect=[True, False],
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await subscription_service.create(
                session,
                SubscriptionCreateCustomer(
                    product_id=product_recurring_free_price.id,
                    customer_id=customer.id,
                    discount_id=discount.id,
                ),
                auth_subject,
            )

        errors = e.value.errors()
        assert errors[0]["loc"] == ("body", "discount_id")
        assert errors[0]["msg"] == "Discount is no longer redeemable."

    @pytest.mark.auth
    async def test_discount_per_customer_limit_reached(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        product_recurring_free_price: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        organization.subscription_settings = {
            **organization.subscription_settings,
            "allow_multiple_subscriptions": True,
        }
        await save_fixture(organization)
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=5000,
            duration=DiscountDuration.forever,
            organization=organization,
            max_redemptions_per_customer=1,
        )
        subscription_create = SubscriptionCreateCustomer(
            product_id=product_recurring_free_price.id,
            customer_id=customer.id,
            discount_id=discount.id,
        )
        await subscription_service.create(session, subscription_create, auth_subject)

        with pytest.raises(PolarRequestValidationError) as e:
            await subscription_service.create(
                session, subscription_create, auth_subject
            )

        assert e.value.errors()[0]["loc"] == ("body", "discount_id")

    @pytest.mark.auth
    async def test_valid_trial_end_override(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product: Product,
        customer: Customer,
        user_organization: UserOrganization,
        frozen_time: datetime,
    ) -> None:
        product.trial_interval = TrialInterval.day
        product.trial_interval_count = 14
        product.trial_payment_setup_required = False
        await save_fixture(product)
        trial_end = frozen_time + timedelta(days=30)

        subscription = await subscription_service.create(
            session,
            SubscriptionCreateCustomer(
                product_id=product.id, customer_id=customer.id, trial_end=trial_end
            ),
            auth_subject,
        )

        assert subscription.status == SubscriptionStatus.trialing
        assert subscription.trial_start == frozen_time
        assert subscription.trial_end == trial_end
        assert subscription.current_period_end == trial_end

    @pytest.mark.auth
    async def test_trial_end_without_trial(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_recurring_free_price: Product,
        customer: Customer,
        user_organization: UserOrganization,
        frozen_time: datetime,
    ) -> None:
        with pytest.raises(PolarRequestValidationError) as e:
            await subscription_service.create(
                session,
                SubscriptionCreateCustomer(
                    product_id=product_recurring_free_price.id,
                    customer_id=customer.id,
                    trial_end=frozen_time + timedelta(days=30),
                ),
                auth_subject,
            )

        errors = e.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "trial_end")

    @pytest.mark.auth
    async def test_valid_seats(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_recurring_free_seat_based: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        subscription = await subscription_service.create(
            session,
            SubscriptionCreateCustomer(
                product_id=product_recurring_free_seat_based.id,
                customer_id=customer.id,
                seats=5,
            ),
            auth_subject,
        )

        assert subscription.seats == 5

    @pytest.mark.auth
    async def test_seats_below_minimum(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_recurring_free_seat_based: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        seat_price = product_recurring_free_seat_based.prices[0]
        seat_price.minimum_units = 3
        await save_fixture(seat_price)

        with pytest.raises(PolarRequestValidationError) as e:
            await subscription_service.create(
                session,
                SubscriptionCreateCustomer(
                    product_id=product_recurring_free_seat_based.id,
                    customer_id=customer.id,
                    seats=2,
                ),
                auth_subject,
            )

        errors = e.value.errors()
        assert errors[0]["loc"] == ("body", "seats")
        assert errors[0]["msg"] == "Number of seats must be at least 3."

    @pytest.mark.auth
    async def test_seats_not_seat_based(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_recurring_free_price: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        with pytest.raises(PolarRequestValidationError) as e:
            await subscription_service.create(
                session,
                SubscriptionCreateCustomer(
                    product_id=product_recurring_free_price.id,
                    customer_id=customer.id,
                    seats=2,
                ),
                auth_subject,
            )

        errors = e.value.errors()
        assert errors[0]["loc"] == ("body", "seats")
        assert errors[0]["msg"] == "Product is not seat-based."

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("units", "expected_error"),
        [
            (5, None),
            (1, "Number of units must be at least 2."),
        ],
    )
    async def test_units_on_trial(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        customer: Customer,
        user_organization: UserOrganization,
        units: int,
        expected_error: str | None,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[],
            trial_interval=TrialInterval.day,
            trial_interval_count=14,
            trial_payment_setup_required=False,
        )
        unit_price = await create_product_price_unit_based(
            save_fixture,
            product=product,
            price_per_unit=1000,
            minimum_units=2,
            currency="usd",
        )
        product.prices.append(unit_price)
        product.all_prices.append(unit_price)
        subscription_create = SubscriptionCreateCustomer(
            product_id=product.id, customer_id=customer.id, units=units
        )

        if expected_error is not None:
            with pytest.raises(PolarRequestValidationError) as e:
                await subscription_service.create(
                    session, subscription_create, auth_subject
                )
            errors = e.value.errors()
            assert errors[0]["loc"] == ("body", "units")
            assert errors[0]["msg"] == expected_error
            return

        subscription = await subscription_service.create(
            session, subscription_create, auth_subject
        )
        assert subscription.status == SubscriptionStatus.trialing
        assert subscription.units == 5
        assert subscription.amount == 5000

    @pytest.mark.auth
    async def test_units_not_unit_based(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_recurring_free_price: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        with pytest.raises(PolarRequestValidationError) as e:
            await subscription_service.create(
                session,
                SubscriptionCreateCustomer(
                    product_id=product_recurring_free_price.id,
                    customer_id=customer.id,
                    units=2,
                ),
                auth_subject,
            )

        errors = e.value.errors()
        assert errors[0]["loc"] == ("body", "units")
        assert errors[0]["msg"] == "Product is not unit-based."

    @pytest.mark.auth
    async def test_custom_field_data(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        text_field = await create_custom_field(
            save_fixture,
            type=CustomFieldType.text,
            slug="company",
            organization=organization,
        )
        number_field = await create_custom_field(
            save_fixture,
            type=CustomFieldType.number,
            slug="employees",
            organization=organization,
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(None, "usd")],
            attached_custom_fields=[(text_field, True), (number_field, False)],
        )

        subscription = await subscription_service.create(
            session,
            SubscriptionCreateCustomer(
                product_id=product.id,
                customer_id=customer.id,
                custom_field_data={"employees": 12},
            ),
            auth_subject,
        )
        assert subscription.custom_field_data == {"employees": 12}

        with pytest.raises(PolarRequestValidationError) as e:
            await subscription_service.create(
                session,
                SubscriptionCreateCustomer(
                    product_id=product.id,
                    customer_id=customer.id,
                    custom_field_data={"employees": "a lot"},
                ),
                auth_subject,
            )
        errors = e.value.errors()
        assert errors[0]["loc"] == ("body", "custom_field_data", "employees")

    @pytest.mark.auth
    async def test_customer_does_not_exist_by_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_recurring_free_price: Product,
        user_organization: UserOrganization,
    ) -> None:
        subscription_create = SubscriptionCreateCustomer(
            product_id=product_recurring_free_price.id,
            customer_id=uuid.uuid4(),
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await subscription_service.create(
                session, subscription_create, auth_subject
            )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "customer_id")
        assert errors[0]["msg"] == "Customer does not exist."

    @pytest.mark.auth
    async def test_customer_does_not_exist_by_external_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_recurring_free_price: Product,
        user_organization: UserOrganization,
    ) -> None:
        subscription_create = SubscriptionCreateExternalCustomer(
            product_id=product_recurring_free_price.id,
            external_customer_id="nonexistent",
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await subscription_service.create(
                session, subscription_create, auth_subject
            )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "external_customer_id")
        assert errors[0]["msg"] == "Customer does not exist."

    @pytest.mark.auth
    async def test_valid_with_customer_id(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        subscription_hooks: Hooks,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_recurring_free_price: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        subscription_create = SubscriptionCreateCustomer(
            product_id=product_recurring_free_price.id,
            customer_id=customer.id,
            metadata={"key": "value"},
        )

        subscription = await subscription_service.create(
            session, subscription_create, auth_subject
        )

        assert subscription.status == SubscriptionStatus.active
        assert subscription.product_id == product_recurring_free_price.id
        assert subscription.customer_id == customer.id
        assert subscription.prices == product_recurring_free_price.prices
        assert subscription.amount == 0
        assert subscription.currency == "usd"
        assert subscription.recurring_interval == SubscriptionRecurringInterval.month
        assert subscription.recurring_interval_count == 1
        assert subscription.user_metadata == {"key": "value"}

        assert subscription.started_at is not None
        assert subscription.current_period_start is not None
        assert subscription.current_period_end is not None
        assert subscription.started_at == subscription.current_period_start
        assert subscription.current_period_end > subscription.current_period_start
        assert subscription.anchor_day == subscription.current_period_start.day

        assert_hooks_called_once(subscription_hooks, {"activated", "updated"})
        enqueue_benefits_grants_mock.assert_called_once_with(session, subscription)

    @pytest.mark.auth
    async def test_valid_snapshots_meter_interval_and_clock(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
            meter_interval=SubscriptionRecurringInterval.month,
            prices=[(None, "usd")],
        )
        subscription_create = SubscriptionCreateCustomer(
            product_id=product.id,
            customer_id=customer.id,
        )

        subscription = await subscription_service.create(
            session, subscription_create, auth_subject
        )

        assert subscription.meter_interval == SubscriptionRecurringInterval.month
        assert subscription.meter_interval_count == 1
        assert (
            subscription.current_meter_period_start == subscription.current_period_start
        )
        expected_end = SubscriptionRecurringInterval.month.get_next_period(
            subscription.current_period_start, subscription.anchor_day, 1
        )
        assert subscription.current_meter_period_end == expected_end

    @pytest.mark.auth
    async def test_valid_without_meter_interval_leaves_clock_empty(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_recurring_free_price: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        subscription_create = SubscriptionCreateCustomer(
            product_id=product_recurring_free_price.id,
            customer_id=customer.id,
        )

        subscription = await subscription_service.create(
            session, subscription_create, auth_subject
        )

        assert subscription.meter_interval is None
        assert subscription.meter_interval_count is None
        assert subscription.current_meter_period_start is None
        assert subscription.current_meter_period_end is None

    @pytest.mark.auth
    async def test_valid_with_external_customer_id(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        subscription_hooks: Hooks,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_recurring_free_price: Product,
        customer_external_id: Customer,
        user_organization: UserOrganization,
    ) -> None:
        assert customer_external_id.external_id is not None

        subscription_create = SubscriptionCreateExternalCustomer(
            product_id=product_recurring_free_price.id,
            external_customer_id=customer_external_id.external_id,
        )

        subscription = await subscription_service.create(
            session, subscription_create, auth_subject
        )

        assert subscription.status == SubscriptionStatus.active
        assert subscription.product_id == product_recurring_free_price.id
        assert subscription.customer_id == customer_external_id.id
        assert subscription.prices == product_recurring_free_price.prices

        assert_hooks_called_once(subscription_hooks, {"activated", "updated"})
        enqueue_benefits_grants_mock.assert_called_once_with(session, subscription)

    @pytest.mark.auth
    async def test_valid_free_seat_based(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        subscription_hooks: Hooks,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product_recurring_free_seat_based: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        subscription_create = SubscriptionCreateCustomer(
            product_id=product_recurring_free_seat_based.id,
            customer_id=customer.id,
        )

        subscription = await subscription_service.create(
            session, subscription_create, auth_subject
        )

        assert subscription.status == SubscriptionStatus.active
        assert subscription.product_id == product_recurring_free_seat_based.id
        assert subscription.customer_id == customer.id
        assert subscription.seats == 1
        assert subscription.amount == 0
        assert subscription.currency == "usd"
        assert subscription.recurring_interval == SubscriptionRecurringInterval.month

        await session.refresh(customer)
        assert customer.type == CustomerType.team

        assert_hooks_called_once(subscription_hooks, {"activated", "updated"})
        enqueue_benefits_grants_mock.assert_called_once_with(session, subscription)

    @pytest.mark.auth
    async def test_paid_seat_based_rejected(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        subscription_create = SubscriptionCreateCustomer(
            product_id=product.id,
            customer_id=customer.id,
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await subscription_service.create(
                session, subscription_create, auth_subject
            )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "product_id")
        assert (
            errors[0]["msg"]
            == "Product is not free. The customer should go through a checkout to create a paid subscription."
        )

    @pytest.mark.auth
    async def test_mixed_tier_seat_based_rejected(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        """Product with multi-tier pricing where tier 1 is $0/seat but tier 2 is $10/seat."""
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[],
        )
        # Create a seat price with mixed tiers manually
        price = ProductPriceSeatUnit(
            price_currency="usd",
            seat_tiers={
                "tiers": [
                    {"min_seats": 1, "max_seats": 5, "price_per_seat": 0},
                    {"min_seats": 6, "max_seats": None, "price_per_seat": 1000},
                ]
            },
            product=product,
        )
        await save_fixture(price)
        product.prices.append(price)
        product.all_prices.append(price)

        subscription_create = SubscriptionCreateCustomer(
            product_id=product.id,
            customer_id=customer.id,
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await subscription_service.create(
                session, subscription_create, auth_subject
            )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "product_id")
        assert (
            errors[0]["msg"]
            == "Product is not free. The customer should go through a checkout to create a paid subscription."
        )

    @pytest.mark.auth
    async def test_free_fixed_and_paid_seat_rejected(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(None, "usd"), ("seat", 1000, "usd")],
        )

        subscription_create = SubscriptionCreateCustomer(
            product_id=product.id,
            customer_id=customer.id,
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await subscription_service.create(
                session, subscription_create, auth_subject
            )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "product_id")
        assert (
            errors[0]["msg"]
            == "Product is not free. The customer should go through a checkout to create a paid subscription."
        )

    @pytest.mark.auth
    async def test_free_fixed_and_paid_unit_rejected(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(None, "usd")],
        )
        unit_price = await create_product_price_unit_based(
            save_fixture,
            product=product,
            price_per_unit=1000,
            currency="usd",
        )
        product.prices.append(unit_price)
        product.all_prices.append(unit_price)

        subscription_create = SubscriptionCreateCustomer(
            product_id=product.id,
            customer_id=customer.id,
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await subscription_service.create(
                session, subscription_create, auth_subject
            )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "product_id")
        assert (
            errors[0]["msg"]
            == "Product is not free. The customer should go through a checkout to create a paid subscription."
        )

    @pytest.mark.auth
    async def test_free_fixed_and_paid_seat_alternate_currency_rejected(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(None, "usd"), (None, "pln"), ("seat", 1000, "pln")],
        )

        subscription_create = SubscriptionCreateCustomer(
            product_id=product.id,
            customer_id=customer.id,
            currency=PresentmentCurrency.pln,
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await subscription_service.create(
                session, subscription_create, auth_subject
            )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "product_id")
        assert (
            errors[0]["msg"]
            == "Product is not free. The customer should go through a checkout to create a paid subscription."
        )

    @pytest.mark.auth
    async def test_fully_free_product(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        subscription_hooks: Hooks,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(None, "usd"), ("seat", 0, "usd")],
        )

        subscription_create = SubscriptionCreateCustomer(
            product_id=product.id,
            customer_id=customer.id,
        )

        subscription = await subscription_service.create(
            session, subscription_create, auth_subject
        )

        assert subscription.status == SubscriptionStatus.active
        assert subscription.product_id == product.id
        assert subscription.customer_id == customer.id
        assert subscription.amount == 0
        assert subscription.currency == "usd"
        assert subscription.seats == 1

        assert_hooks_called_once(subscription_hooks, {"activated", "updated"})
        enqueue_benefits_grants_mock.assert_called_once_with(session, subscription)


@pytest.mark.anyio
class TestCreateOrUpdateFromCheckout:
    async def test_not_recurring_product(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_one_time: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_one_time],
            status=CheckoutStatus.confirmed,
        )
        with pytest.raises(NotARecurringProduct):
            await subscription_service.create_or_update_from_checkout(
                session, checkout, None
            )

    async def test_missing_customer(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            status=CheckoutStatus.confirmed,
        )
        with pytest.raises(MissingCheckoutCustomer):
            await subscription_service.create_or_update_from_checkout(
                session, checkout, None
            )

    async def test_new_unit_based(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        publish_checkout_event_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        product = await create_product_unit_based(
            save_fixture, organization=organization, price_per_unit=2900
        )
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            status=CheckoutStatus.confirmed,
            customer=customer,
            units=10,
        )

        (
            subscription,
            created,
        ) = await subscription_service.create_or_update_from_checkout(
            session, checkout, payment_method
        )

        assert created is True
        assert subscription.status == SubscriptionStatus.active
        assert subscription.units == 10
        assert subscription.seats is None
        assert subscription.amount == 10 * 2900

        enqueue_benefits_grants_mock.assert_called_once()

    async def test_new_fixed(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        publish_checkout_event_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            status=CheckoutStatus.confirmed,
            customer=customer,
            tax_behavior=TaxBehavior.exclusive,
        )

        (
            subscription,
            created,
        ) = await subscription_service.create_or_update_from_checkout(
            session, checkout, payment_method
        )

        assert created is True

        assert subscription.status == SubscriptionStatus.active
        assert subscription.prices == product.prices
        assert subscription.amount == checkout.total_amount
        assert subscription.payment_method == payment_method
        assert subscription.tax_behavior == TaxBehavior.exclusive

        assert subscription.started_at is not None
        assert subscription.current_period_start is not None
        assert subscription.current_period_end is not None
        assert subscription.started_at == subscription.current_period_start
        assert subscription.current_period_end > subscription.current_period_start
        assert subscription.anchor_day == subscription.current_period_start.day

        publish_checkout_event_mock.assert_called_once_with(
            checkout.client_secret, CheckoutEvent.subscription_created
        )
        enqueue_benefits_grants_mock.assert_called_once_with(session, subscription)

    async def test_new_custom(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        publish_checkout_event_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_recurring_custom_price: Product,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_recurring_custom_price],
            status=CheckoutStatus.confirmed,
            customer=customer,
            amount=4242,
            currency="usd",
        )

        (
            subscription,
            created,
        ) = await subscription_service.create_or_update_from_checkout(
            session, checkout, payment_method
        )

        assert created is True

        assert subscription.status == SubscriptionStatus.active
        assert subscription.prices == product_recurring_custom_price.prices
        assert subscription.amount == checkout.total_amount
        assert subscription.currency == checkout.currency
        assert subscription.payment_method == payment_method

        publish_checkout_event_mock.assert_called_once_with(
            checkout.client_secret, CheckoutEvent.subscription_created
        )
        enqueue_benefits_grants_mock.assert_called_once_with(session, subscription)

    async def test_new_free(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        publish_checkout_event_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_recurring_free_price: Product,
        customer: Customer,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_recurring_free_price],
            status=CheckoutStatus.confirmed,
            customer=customer,
        )

        (
            subscription,
            created,
        ) = await subscription_service.create_or_update_from_checkout(
            session, checkout, None
        )

        assert created is True

        assert subscription.status == SubscriptionStatus.active
        assert subscription.prices == product_recurring_free_price.prices
        assert subscription.amount == 0
        assert subscription.currency == "usd"
        assert subscription.payment_method is None

        publish_checkout_event_mock.assert_called_once_with(
            checkout.client_secret, CheckoutEvent.subscription_created
        )
        enqueue_benefits_grants_mock.assert_called_once_with(session, subscription)

    async def test_new_metered(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        publish_checkout_event_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_recurring_metered: Product,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_recurring_metered],
            status=CheckoutStatus.confirmed,
            customer=customer,
        )

        (
            subscription,
            created,
        ) = await subscription_service.create_or_update_from_checkout(
            session, checkout, payment_method
        )

        assert created is True

        assert subscription.status == SubscriptionStatus.active
        assert subscription.prices == product_recurring_metered.prices
        assert subscription.amount == 0
        assert subscription.currency == "usd"
        assert subscription.payment_method == payment_method

        publish_checkout_event_mock.assert_called_once_with(
            checkout.client_secret, CheckoutEvent.subscription_created
        )
        enqueue_benefits_grants_mock.assert_called_once_with(session, subscription)

        event_repository = EventRepository.from_session(session)
        for subscription_meter in subscription.meters:
            meter_reset = await event_repository.get_latest_meter_reset(
                customer, subscription_meter.meter_id
            )
            assert meter_reset is not None

    async def test_new_custom_discount_percentage_100(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        publish_checkout_event_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_recurring_custom_price: Product,
        customer: Customer,
        discount_percentage_100: Discount,
        payment_method: PaymentMethod,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_recurring_custom_price],
            status=CheckoutStatus.confirmed,
            customer=customer,
            amount=4242,
            currency="usd",
            discount=discount_percentage_100,
        )

        (
            subscription,
            created,
        ) = await subscription_service.create_or_update_from_checkout(
            session, checkout, payment_method
        )

        assert created is True

        assert subscription.status == SubscriptionStatus.active
        assert subscription.prices == product_recurring_custom_price.prices
        assert subscription.amount == 0
        assert subscription.currency == checkout.currency
        assert subscription.payment_method == payment_method

        publish_checkout_event_mock.assert_called_once_with(
            checkout.client_secret, CheckoutEvent.subscription_created
        )
        enqueue_benefits_grants_mock.assert_called_once_with(session, subscription)

    async def test_upgrade_fixed(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        publish_checkout_event_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_recurring_free_price: Product,
        product: Product,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product_recurring_free_price,
            customer=customer,
            status=SubscriptionStatus.active,
            tax_behavior=TaxBehavior.inclusive,
        )
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            status=CheckoutStatus.confirmed,
            customer=customer,
            subscription=subscription,
            tax_behavior=TaxBehavior.exclusive,
        )
        previous_current_period_start = subscription.current_period_start
        previous_current_period_end = subscription.current_period_end
        previous_started_at = subscription.started_at

        (
            updated_subscription,
            created,
        ) = await subscription_service.create_or_update_from_checkout(
            session, checkout, payment_method
        )

        assert created is False

        assert updated_subscription.status == SubscriptionStatus.active
        assert updated_subscription.prices == product.prices
        assert updated_subscription.amount == checkout.total_amount
        assert updated_subscription.currency == checkout.currency
        assert updated_subscription.payment_method == payment_method
        assert updated_subscription.tax_behavior == TaxBehavior.exclusive

        # Started at doesn't change, but current period does
        assert updated_subscription.started_at == previous_started_at
        assert updated_subscription.current_period_start > previous_current_period_start
        assert updated_subscription.current_period_end is not None
        assert previous_current_period_end is not None
        assert updated_subscription.current_period_end > previous_current_period_end
        assert (
            updated_subscription.anchor_day
            == updated_subscription.current_period_start.day
        )

        publish_checkout_event_mock.assert_called_once_with(
            checkout.client_secret, CheckoutEvent.subscription_created
        )
        enqueue_benefits_grants_mock.assert_called_once_with(
            session, updated_subscription
        )

    async def test_upgrade_to_unit_product(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        publish_checkout_event_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_recurring_free_price: Product,
        organization: Organization,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        unit_product = await create_product_unit_based(
            save_fixture, organization=organization
        )
        subscription = await create_subscription(
            save_fixture,
            product=product_recurring_free_price,
            customer=customer,
            status=SubscriptionStatus.active,
        )
        checkout = await create_checkout(
            save_fixture,
            products=[unit_product],
            status=CheckoutStatus.confirmed,
            customer=customer,
            subscription=subscription,
            units=3,
        )

        (
            updated_subscription,
            created,
        ) = await subscription_service.create_or_update_from_checkout(
            session, checkout, payment_method
        )

        assert created is False
        assert updated_subscription.product == unit_product
        assert updated_subscription.units == 3
        assert updated_subscription.seats is None

        publish_checkout_event_mock.assert_called_once_with(
            checkout.client_secret, CheckoutEvent.subscription_created
        )
        enqueue_benefits_grants_mock.assert_called_once_with(
            session, updated_subscription
        )

    async def test_new_sets_metadata(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        publish_checkout_event_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            status=CheckoutStatus.confirmed,
            customer=customer,
            user_metadata={"utm_source": "youtube"},
        )

        (
            subscription,
            created,
        ) = await subscription_service.create_or_update_from_checkout(
            session, checkout, payment_method
        )

        assert created is True
        assert subscription.user_metadata == {"utm_source": "youtube"}

    async def test_upgrade_keeps_metadata_absent_from_checkout(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        publish_checkout_event_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_recurring_free_price: Product,
        product: Product,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product_recurring_free_price,
            customer=customer,
            status=SubscriptionStatus.active,
            user_metadata={"utm_source": "youtube"},
        )
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            status=CheckoutStatus.confirmed,
            customer=customer,
            subscription=subscription,
        )

        (
            updated_subscription,
            _,
        ) = await subscription_service.create_or_update_from_checkout(
            session, checkout, payment_method
        )

        assert updated_subscription.user_metadata == {"utm_source": "youtube"}

    async def test_upgrade_overwrites_metadata_set_on_checkout(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        publish_checkout_event_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_recurring_free_price: Product,
        product: Product,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product_recurring_free_price,
            customer=customer,
            status=SubscriptionStatus.active,
            user_metadata={"utm_source": "youtube", "plan": "free"},
        )
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            status=CheckoutStatus.confirmed,
            customer=customer,
            subscription=subscription,
            user_metadata={"plan": "paid"},
        )

        (
            updated_subscription,
            _,
        ) = await subscription_service.create_or_update_from_checkout(
            session, checkout, payment_method
        )

        assert updated_subscription.user_metadata == {
            "utm_source": "youtube",
            "plan": "paid",
        }

    async def test_trial(
        self,
        enqueue_benefits_grants_mock: MagicMock,
        publish_checkout_event_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            status=CheckoutStatus.confirmed,
            customer=customer,
            trial_interval=TrialInterval.month,
            trial_interval_count=1,
        )

        (
            subscription,
            created,
        ) = await subscription_service.create_or_update_from_checkout(
            session, checkout, payment_method
        )

        assert created is True

        assert subscription.status == SubscriptionStatus.trialing
        assert subscription.prices == product.prices
        assert subscription.amount == checkout.total_amount
        assert subscription.payment_method == payment_method

        assert subscription.started_at is not None
        assert subscription.current_period_start is not None
        assert subscription.current_period_end is not None
        assert subscription.started_at == subscription.current_period_start
        assert subscription.current_period_end > subscription.current_period_start
        assert subscription.current_period_end == checkout.trial_end
        assert subscription.trial_start == subscription.current_period_start
        assert subscription.anchor_day == subscription.current_period_start.day

        publish_checkout_event_mock.assert_called_once_with(
            checkout.client_secret, CheckoutEvent.subscription_created
        )
        enqueue_benefits_grants_mock.assert_called_once_with(session, subscription)

    async def test_multi_currencies(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_recurring_multiple_currencies: Product,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_recurring_multiple_currencies],
            status=CheckoutStatus.confirmed,
            customer=customer,
            currency="eur",
        )

        (
            subscription,
            created,
        ) = await subscription_service.create_or_update_from_checkout(
            session, checkout, payment_method
        )

        assert created is True

        assert subscription.status == SubscriptionStatus.active

        currency_prices = PriceSet.from_prices(
            product_recurring_multiple_currencies.prices, "eur"
        )

        assert len(subscription.prices) == len(currency_prices)
        assert subscription.amount == checkout.total_amount
        assert subscription.payment_method == payment_method
        assert subscription.currency == "eur"


@pytest.mark.anyio
class TestApplyUpdate:
    async def test_snapshots_meter_interval_on_product_change(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
        )
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
            meter_interval=SubscriptionRecurringInterval.month,
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        assert subscription.meter_interval is None

        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.prorate,
            product=new_product,
        )
        updated = subscription_update.apply_update()

        # The new product's meter cycle is snapshotted, like recurring_interval.
        assert updated.meter_interval == SubscriptionRecurringInterval.month
        assert updated.meter_interval_count == 1
        # ...and the meter clock is re-anchored to the current billing period, so the
        # two-clock scheduler wakes on the new cadence (without this it stays NULL).
        assert updated.current_meter_period_start == updated.current_period_start
        assert updated.current_meter_period_end is not None
        assert updated.current_meter_period_end > updated.current_meter_period_start

    @time_machine.travel("2026-06-15T00:00:00Z", tick=False)
    async def test_meter_clock_contains_now_when_period_started_in_past(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
        )
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
            meter_interval=SubscriptionRecurringInterval.month,
        )
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            current_period_start=datetime(2026, 1, 1, tzinfo=UTC),
            current_period_end=datetime(2027, 1, 1, tzinfo=UTC),
        )

        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.prorate,
            product=new_product,
        )
        updated = subscription_update.apply_update()

        assert updated.current_period_start == datetime(2026, 1, 1, tzinfo=UTC)
        assert updated.current_meter_period_start == datetime(2026, 6, 1, tzinfo=UTC)
        assert updated.current_meter_period_end == datetime(2026, 7, 1, tzinfo=UTC)
        subscription_service.check_meter_cycle_lag(updated)

    async def test_clears_meter_clock_changing_to_non_metered_product(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
            meter_interval=SubscriptionRecurringInterval.month,
        )
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.initialize_meter_period(subscription.current_period_start)
        await save_fixture(subscription)
        assert subscription.current_meter_period_start is not None

        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.prorate,
            product=new_product,
        )
        updated = subscription_update.apply_update()

        assert updated.meter_interval is None
        assert updated.current_meter_period_start is None
        assert updated.current_meter_period_end is None


@pytest.mark.anyio
class TestCycle:
    async def test_renewals_disabled_releases_scheduler_lock(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        organization.capabilities = {
            **organization.capabilities,
            "subscription_renewals": False,
        }
        await save_fixture(organization)
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        current_period_end = subscription.current_period_end

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.cycle(session, ctx, subscription)

        assert updated.scheduler_locked_at is None
        assert updated.current_period_end == current_period_end

    @pytest.mark.parametrize("cancel_at_period_end", [False, True])
    @time_machine.travel("2024-01-15T12:00:00Z", tick=False)
    async def test_clamps_meter_reset_to_now_when_cycling_early(
        self,
        cancel_at_period_end: bool,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_metered: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product_recurring_metered,
            customer=customer,
            scheduler_locked_at=utc_now(),
            cancel_at_period_end=cancel_at_period_end,
        )
        reset_meters_mock = mocker.patch.object(subscription_service, "reset_meters")

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        reset_meters_mock.assert_awaited_once_with(
            session,
            updated_subscription,
            reset_at=utc_now(),
            include_meter_credits=not cancel_at_period_end,
            exclude_meter_ids=set(),
            carry_overdraft=True,
        )

    @time_machine.travel("2024-01-15T12:00:00Z", tick=False)
    async def test_preserves_period_end_when_cycling_late(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_metered: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product_recurring_metered,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        cycle_at = utc_now() - timedelta(hours=1)
        subscription.current_period_end = cycle_at
        reset_meters_mock = mocker.patch.object(subscription_service, "reset_meters")

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        reset_meters_mock.assert_awaited_once_with(
            session,
            updated_subscription,
            reset_at=cycle_at,
            include_meter_credits=True,
            exclude_meter_ids=set(),
            carry_overdraft=True,
        )

    async def test_not_billable(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture, product=product, customer=customer
        )

        with pytest.raises(NotBillableSubscription):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.cycle(session, ctx, subscription)

    async def test_fixed_price(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        enqueue_email_mock: MagicMock,
        webhook_service_send_mock: AsyncMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )

        previous_current_period_end = subscription.current_period_end

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        assert updated_subscription.ended_at is None
        assert updated_subscription.current_period_start == previous_current_period_end
        assert updated_subscription.current_period_end is not None
        assert previous_current_period_end is not None
        assert updated_subscription.current_period_end > previous_current_period_end
        assert updated_subscription.scheduler_locked_at is None

        events = await get_all_by_name(session, SystemEvent.subscription_cycled)
        assert len(events) == 1
        event = events[0]
        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["amount"] == subscription.amount
        assert event.user_metadata["currency"] == subscription.currency
        assert (
            event.user_metadata["recurring_interval"]
            == subscription.recurring_interval.value
        )
        assert (
            event.user_metadata["recurring_interval_count"]
            == subscription.recurring_interval_count
        )
        assert event.customer_id == customer.id
        assert event.organization_id == customer.organization_id

        price = product.prices[0]
        assert is_fixed_price(price)
        billing_entry_repository = BillingEntryRepository.from_session(session)
        billing_entries = await billing_entry_repository.get_pending_by_subscription(
            subscription.id
        )
        assert len(billing_entries) == 1
        billing_entry = billing_entries[0]
        assert (
            billing_entry.start_timestamp == updated_subscription.current_period_start
        )
        assert billing_entry.end_timestamp == updated_subscription.current_period_end
        assert billing_entry.direction == BillingEntryDirection.debit
        assert billing_entry.customer_id == customer.id
        assert billing_entry.product_price_id == price.id
        assert billing_entry.event_id == event.id
        assert billing_entry.amount == price.price_amount
        assert billing_entry.currency == price.price_currency

        enqueue_job_mock.assert_any_call(
            "order.create_subscription_order",
            subscription.id,
            OrderBillingReasonInternal.subscription_cycle,
            cutoff=previous_current_period_end.isoformat(),
            period_start=ANY,
        )

        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            organization,
            updated_subscription,
        )

        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_cycled,
            organization,
            updated_subscription,
        )

        enqueue_email_mock.assert_not_called()

    async def test_free_price(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_free_price: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product_recurring_free_price,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.cycle(session, ctx, subscription)

        price = product_recurring_free_price.prices[0]
        assert price.is_free
        billing_entry_repository = BillingEntryRepository.from_session(session)
        billing_entries = await billing_entry_repository.get_pending_by_subscription(
            subscription.id
        )
        assert len(billing_entries) == 1
        billing_entry = billing_entries[0]
        assert billing_entry.amount == 0
        assert billing_entry.currency == subscription.currency

    @time_machine.travel("2024-01-15T00:00:00Z", tick=False)
    async def test_discount_repetition(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.fixed,
            amounts={"usd": 1000},
            duration=DiscountDuration.repeating,
            duration_in_months=3,
            organization=organization,
        )
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            discount=discount,
            scheduler_locked_at=utc_now(),
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            second_month_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )
        assert second_month_subscription.discount == discount

        async with SubscriptionUpdateContext(
            session, second_month_subscription, subscription_service
        ) as ctx:
            third_month_subscription = await subscription_service.cycle(
                session, ctx, second_month_subscription
            )
        assert third_month_subscription.discount == discount

        async with SubscriptionUpdateContext(
            session, third_month_subscription, subscription_service
        ) as ctx:
            fourth_month_subscription = await subscription_service.cycle(
                session, ctx, third_month_subscription
            )
        assert fourth_month_subscription.discount is None

        billing_entry_repository = BillingEntryRepository.from_session(session)
        billing_entries = await billing_entry_repository.get_pending_by_subscription(
            subscription.id
        )
        assert len(billing_entries) == 3

        (
            second_month_billing_entry,
            third_month_billing_entry,
            fourth_month_billing_entry,
        ) = billing_entries
        assert second_month_billing_entry.discount == discount
        assert third_month_billing_entry.discount == discount
        assert fourth_month_billing_entry.discount is None

    async def test_past_due_subscription(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
            status=SubscriptionStatus.past_due,
        )

        previous_current_period_end = subscription.current_period_end

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        assert updated_subscription.status == SubscriptionStatus.past_due
        assert updated_subscription.ended_at is None
        assert updated_subscription.current_period_start == previous_current_period_end
        assert updated_subscription.current_period_end is not None
        assert previous_current_period_end is not None
        assert updated_subscription.current_period_end > previous_current_period_end
        assert updated_subscription.scheduler_locked_at is None

    @time_machine.travel("2024-01-15T00:00:00Z", tick=False)
    async def test_nth_month_cycle(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_every_second_month: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product_recurring_every_second_month,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )

        first_period_start = subscription.current_period_start
        first_period_end = subscription.current_period_end
        assert first_period_start is not None
        assert first_period_end is not None
        assert first_period_end == first_period_start.replace(month=3)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            second_cycle_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )
        second_period_start = second_cycle_subscription.current_period_start
        second_period_end = second_cycle_subscription.current_period_end
        assert second_period_start == first_period_end
        assert second_period_end is not None
        assert second_period_end == first_period_end.replace(month=5)

        async with SubscriptionUpdateContext(
            session, second_cycle_subscription, subscription_service
        ) as ctx:
            third_cycle_subscription = await subscription_service.cycle(
                session, ctx, second_cycle_subscription
            )
        assert third_cycle_subscription.current_period_start == second_period_end
        assert third_cycle_subscription.current_period_end is not None
        assert third_cycle_subscription.current_period_end == second_period_end.replace(
            month=7
        )

        billing_entry_repository = BillingEntryRepository.from_session(session)
        billing_entries = await billing_entry_repository.get_pending_by_subscription(
            subscription.id
        )
        assert len(billing_entries) == 2

        second_cycle_billing_entry, third_cycle_billing_entry = billing_entries
        assert second_cycle_billing_entry.start_timestamp == second_period_start
        assert second_cycle_billing_entry.end_timestamp == second_period_end
        assert (
            third_cycle_billing_entry.start_timestamp
            == third_cycle_subscription.current_period_start
        )
        assert (
            third_cycle_billing_entry.end_timestamp
            == third_cycle_subscription.current_period_end
        )

    async def test_anchor_monthly_cycle(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
            current_period_start=datetime(2024, 1, 31, tzinfo=UTC),
        )
        assert subscription.anchor_day == 31
        assert subscription.recurring_interval_count == 1
        assert subscription.current_period_start.month == 1
        assert subscription.current_period_end.month == 2

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            second_cycle_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )
        second_period_start = second_cycle_subscription.current_period_start
        assert second_period_start.month == 2
        assert second_period_start.day == 29
        second_period_end = second_cycle_subscription.current_period_end
        assert second_period_end.month == 3
        assert second_period_end.day == 31

        async with SubscriptionUpdateContext(
            session, second_cycle_subscription, subscription_service
        ) as ctx:
            third_cycle_subscription = await subscription_service.cycle(
                session, ctx, second_cycle_subscription
            )
        third_period_start = third_cycle_subscription.current_period_start
        assert third_period_start.month == 3
        assert third_period_start.day == 31
        third_period_end = third_cycle_subscription.current_period_end
        assert third_period_end.month == 4
        assert third_period_end.day == 30

    async def test_cancel_at_period_end(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        enqueue_email_mock: MagicMock,
        webhook_service_send_mock: AsyncMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            cancel_at_period_end=True,
            scheduler_locked_at=utc_now(),
        )

        previous_current_period_start = subscription.current_period_start
        previous_current_period_end = subscription.current_period_end

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        assert updated_subscription.status == SubscriptionStatus.canceled
        # ended_at should be set to the current time, not to ends_at
        assert updated_subscription.ended_at is not None
        assert updated_subscription.ended_at <= utc_now()
        # ends_at is the scheduled end time (future), ended_at is when it actually ended (now)
        assert updated_subscription.ends_at is not None
        assert updated_subscription.ended_at < updated_subscription.ends_at
        assert (
            updated_subscription.current_period_start == previous_current_period_start
        )
        assert updated_subscription.current_period_end == previous_current_period_end
        assert updated_subscription.scheduler_locked_at is None

        events = await get_all_by_name(session, SystemEvent.subscription_revoked)
        assert len(events) == 1
        event = events[0]
        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["amount"] == subscription.amount
        assert event.user_metadata["currency"] == subscription.currency
        assert (
            event.user_metadata["recurring_interval"]
            == subscription.recurring_interval.value
        )
        assert (
            event.user_metadata["recurring_interval_count"]
            == subscription.recurring_interval_count
        )
        assert event.customer_id == customer.id
        assert event.organization_id == customer.organization_id

        billing_entry_repository = BillingEntryRepository.from_session(session)
        billing_entries = await billing_entry_repository.get_pending_by_subscription(
            subscription.id
        )
        assert len(billing_entries) == 0

        enqueue_job_mock.assert_any_call(
            "benefit.enqueue_benefits_grants",
            task="revoke",
            customer_id=customer.id,
            product_id=product.id,
            subscription_id=subscription.id,
            delay=None,
        )
        enqueue_job_mock.assert_any_call(
            "order.create_subscription_order",
            subscription.id,
            OrderBillingReasonInternal.subscription_cancel,
            cutoff=previous_current_period_end.isoformat(),
            period_start=ANY,
        )

        assert_webhook_not_sent(
            webhook_service_send_mock, WebhookEventType.subscription_cycled
        )

        enqueue_email_mock.assert_called_once()
        assert isinstance(enqueue_email_mock.call_args[0][0], SubscriptionRevokedEmail)
        subject = enqueue_email_mock.call_args.kwargs["subject"]
        assert "ended" in subject.lower()

    @time_machine.travel("2024-01-15T10:00:00Z", tick=False)
    async def test_cancel_at_period_end_sets_ended_at_to_current_time(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        """Test that ended_at is set to the current time when subscription ends, not to ends_at."""
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            cancel_at_period_end=True,
            scheduler_locked_at=utc_now(),
        )

        # Record when the cycle runs - this should be the ended_at timestamp
        cycle_time = utc_now()

        # ends_at is set to current_period_end (in the future)
        assert subscription.ends_at is not None
        assert subscription.ends_at == subscription.current_period_end
        assert subscription.ends_at > cycle_time

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        # ended_at should be set to the current time when the cycle ran, not to ends_at
        assert updated_subscription.status == SubscriptionStatus.canceled
        assert updated_subscription.ended_at == cycle_time

    async def test_trial_end(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        enqueue_email_mock: MagicMock,
        webhook_service_send_mock: AsyncMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        previous_trial_start = subscription.trial_start
        previous_trial_end = subscription.trial_end
        previous_current_period_end = subscription.current_period_end

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        assert updated_subscription.ended_at is None
        assert updated_subscription.current_period_start == previous_current_period_end
        assert updated_subscription.current_period_end is not None
        assert previous_current_period_end is not None
        assert updated_subscription.current_period_end > previous_current_period_end
        assert updated_subscription.scheduler_locked_at is None
        assert updated_subscription.status == SubscriptionStatus.active
        assert updated_subscription.trial_start == previous_trial_start
        assert updated_subscription.trial_end == previous_trial_end

        enqueue_job_mock.assert_any_call(
            "order.create_subscription_order",
            subscription.id,
            OrderBillingReasonInternal.subscription_cycle_after_trial,
            cutoff=previous_current_period_end.isoformat(),
            period_start=ANY,
        )

        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_cycled,
            organization,
            updated_subscription,
        )

        enqueue_email_mock.assert_not_called()

    async def test_trial_end_with_cancel_at_period_end_via_cancel_api(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        enqueue_email_mock: MagicMock,
        webhook_service_send_mock: AsyncMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        """A trialing subscription scheduled for cancellation (via the real
        ``cancel()`` API) must end up ``canceled`` — not ``active`` — when cycled.

        Regression test: the trial-to-active conversion used to run
        unconditionally after both the revoke and normal-cycle branches,
        overwriting the ``canceled`` status set on the revoke path.
        """
        subscription = await create_trialing_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        assert subscription.status == SubscriptionStatus.trialing
        assert subscription.cancel_at_period_end is False

        previous_current_period_start = subscription.current_period_start
        previous_current_period_end = subscription.current_period_end

        # Schedule cancellation through the real cancel API (not manual attribute
        # setting), mirroring the customer-facing flow.
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            subscription = await subscription_service.cancel(session, ctx, subscription)

        assert subscription.cancel_at_period_end is True
        # cancel() only schedules; status stays trialing until the period ends.
        assert subscription.status == SubscriptionStatus.trialing

        # Now cycle (trial period ending, cancellation takes effect).
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        # The revoke path must win: status is canceled, not active.
        assert updated_subscription.status == SubscriptionStatus.canceled
        assert updated_subscription.ended_at is not None
        assert updated_subscription.cancel_at_period_end is True
        # Revoke path does not advance cycle dates.
        assert (
            updated_subscription.current_period_start == previous_current_period_start
        )
        assert updated_subscription.current_period_end == previous_current_period_end
        assert updated_subscription.scheduler_locked_at is None

        # No billing entries should be created on the revoke path.
        billing_entry_repository = BillingEntryRepository.from_session(session)
        billing_entries = await billing_entry_repository.get_pending_by_subscription(
            subscription.id
        )
        assert len(billing_entries) == 0

        # Benefits revocation is enqueued.
        enqueue_job_mock.assert_any_call(
            "benefit.enqueue_benefits_grants",
            task="revoke",
            customer_id=customer.id,
            product_id=product.id,
            subscription_id=subscription.id,
            delay=None,
        )
        # Order job uses the cancel billing reason, not the after-trial one.
        enqueue_job_mock.assert_any_call(
            "order.create_subscription_order",
            subscription.id,
            OrderBillingReasonInternal.subscription_cancel,
            cutoff=previous_current_period_end.isoformat(),
            period_start=ANY,
        )
        # The after-trial billing reason must NOT have been enqueued.
        for mock_call in enqueue_job_mock.call_args_list:
            assert mock_call.args[0] != "order.create_subscription_order" or (
                mock_call.args[2]
                != OrderBillingReasonInternal.subscription_cycle_after_trial
            ), "after-trial order must not be enqueued when revoking at trial end"

        # The cycled webhook is only sent on the non-revoke path.
        assert_webhook_not_sent(
            webhook_service_send_mock, WebhookEventType.subscription_cycled
        )
        # The revoked email is sent by the cycle (the cancellation email was
        # already sent earlier by cancel(), so we check for the revoked one
        # among the calls rather than asserting it was the only one).
        revoked_email_calls = [
            call
            for call in enqueue_email_mock.call_args_list
            if isinstance(call.args[0], SubscriptionRevokedEmail)
        ]
        assert len(revoked_email_calls) == 1, (
            "expected exactly one SubscriptionRevokedEmail from cycle()"
        )

    @time_machine.travel("2024-04-28T12:00:00Z", tick=False)
    async def test_trial_end_rebases_anchor_to_trial_end_day(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture,
            product=product,
            customer=customer,
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
            scheduler_locked_at=utc_now(),
        )
        assert subscription.anchor_day == 28
        assert subscription.trial_start == datetime(2024, 4, 28, 12, 0, 0, tzinfo=UTC)
        assert subscription.trial_end == datetime(2024, 5, 5, 12, 0, 0, tzinfo=UTC)
        assert subscription.current_period_end == subscription.trial_end

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        assert updated_subscription.status == SubscriptionStatus.active
        assert updated_subscription.anchor_day == 5
        assert updated_subscription.current_period_start == subscription.trial_end
        assert updated_subscription.current_period_end == datetime(
            2024, 6, 5, 12, 0, 0, tzinfo=UTC
        )

    async def test_trial_end_with_once_discount(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Create a "once" discount (e.g., 100% off)
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=10_000,  # 100%
            duration=DiscountDuration.once,
            organization=organization,
            code="TRIAL100",
        )

        # Create trialing subscription with the discount
        subscription = await create_trialing_subscription(
            save_fixture,
            product=product,
            customer=customer,
            discount=discount,
            scheduler_locked_at=utc_now(),
        )

        # Verify discount is applied
        assert subscription.discount == discount
        assert subscription.status == SubscriptionStatus.trialing

        # Cycle the subscription (trial ends, first billing cycle)
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        # Verify discount is STILL applied after trial ends
        # This is the first actual billing cycle, so "once" discount should apply
        assert updated_subscription.discount == discount
        assert updated_subscription.status == SubscriptionStatus.active

        # Verify billing entry was created with discount
        billing_entry_repository = BillingEntryRepository.from_session(session)
        billing_entries = await billing_entry_repository.get_pending_by_subscription(
            subscription.id
        )
        assert len(billing_entries) > 0
        cycle_entries = [
            entry for entry in billing_entries if entry.type == BillingEntryType.cycle
        ]
        assert len(cycle_entries) == 1
        assert cycle_entries[0].discount == discount
        assert cycle_entries[0].discount_amount is not None
        assert cycle_entries[0].discount_amount > 0

        # Now cycle again (second billing period)
        async with SubscriptionUpdateContext(
            session, updated_subscription, subscription_service
        ) as ctx:
            second_cycle_subscription = await subscription_service.cycle(
                session, ctx, updated_subscription
            )

        # Verify discount is NOW removed (used up after first billing cycle)
        assert second_cycle_subscription.discount is None

    async def test_trial_end_with_repeating_discount(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        """Test that repeating discounts applied during checkout with trial
        are properly tracked from the first billing cycle after trial ends."""
        # Create a 3-month repeating discount
        discount = await create_discount(
            save_fixture,
            type=DiscountType.fixed,
            amounts={"usd": 1000},
            duration=DiscountDuration.repeating,
            duration_in_months=3,
            organization=organization,
        )

        # Create trialing subscription with the discount
        subscription = await create_trialing_subscription(
            save_fixture,
            product=product,
            customer=customer,
            discount=discount,
            scheduler_locked_at=utc_now(),
        )

        # Verify initial state: discount is set but discount_applied_at is None
        # (discount hasn't been applied to a billing cycle yet)
        assert subscription.discount == discount
        assert subscription.discount_applied_at is None
        assert subscription.status == SubscriptionStatus.trialing

        # Cycle 1: Trial ends, first billing cycle
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            first_billing_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        # Verify discount_applied_at is now set to the first billing period start
        assert first_billing_subscription.discount == discount
        assert first_billing_subscription.discount_applied_at is not None
        assert (
            first_billing_subscription.discount_applied_at
            == first_billing_subscription.current_period_start
        )
        assert first_billing_subscription.status == SubscriptionStatus.active

        # Cycle 2: Second billing cycle (2nd month of discount)
        async with SubscriptionUpdateContext(
            session, first_billing_subscription, subscription_service
        ) as ctx:
            second_billing_subscription = await subscription_service.cycle(
                session, ctx, first_billing_subscription
            )
        assert second_billing_subscription.discount == discount

        # Cycle 3: Third billing cycle (3rd month of discount)
        async with SubscriptionUpdateContext(
            session, second_billing_subscription, subscription_service
        ) as ctx:
            third_billing_subscription = await subscription_service.cycle(
                session, ctx, second_billing_subscription
            )
        assert third_billing_subscription.discount == discount

        # Cycle 4: Fourth billing cycle - discount should now be expired
        async with SubscriptionUpdateContext(
            session, third_billing_subscription, subscription_service
        ) as ctx:
            fourth_billing_subscription = await subscription_service.cycle(
                session, ctx, third_billing_subscription
            )
        assert fourth_billing_subscription.discount is None

        # Verify billing entries - 3 should have discount, 1 should not
        billing_entry_repository = BillingEntryRepository.from_session(session)
        billing_entries = await billing_entry_repository.get_pending_by_subscription(
            subscription.id
        )
        cycle_entries = [
            entry for entry in billing_entries if entry.type == BillingEntryType.cycle
        ]
        assert len(cycle_entries) == 4

        # First 3 entries should have discount applied
        assert cycle_entries[0].discount == discount
        assert cycle_entries[1].discount == discount
        assert cycle_entries[2].discount == discount
        # Fourth entry should have no discount
        assert cycle_entries[3].discount is None

    async def test_pending_update_product(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        product_second: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.prorate,
            product=product_second,
        )
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        await save_fixture(subscription)

        previous_current_period_end = subscription.current_period_end

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        assert updated_subscription.ended_at is None
        assert updated_subscription.current_period_start == previous_current_period_end
        assert updated_subscription.current_period_end is not None
        assert previous_current_period_end is not None
        assert updated_subscription.current_period_end > previous_current_period_end
        assert updated_subscription.scheduler_locked_at is None

        assert updated_subscription.product == product_second

        price = product_second.prices[0]
        assert is_fixed_price(price)
        billing_entry_repository = BillingEntryRepository.from_session(session)
        billing_entries = await billing_entry_repository.get_pending_by_subscription(
            subscription.id
        )
        assert len(billing_entries) == 1
        billing_entry = billing_entries[0]
        assert (
            billing_entry.start_timestamp == updated_subscription.current_period_start
        )
        assert billing_entry.end_timestamp == updated_subscription.current_period_end
        assert billing_entry.direction == BillingEntryDirection.debit
        assert billing_entry.product_price_id == price.id

        enqueue_job_mock.assert_any_call(
            "order.create_subscription_order",
            subscription.id,
            OrderBillingReasonInternal.subscription_cycle,
            cutoff=previous_current_period_end.isoformat(),
            period_start=ANY,
        )

        enqueue_job_mock.assert_any_call(
            "benefit.enqueue_benefits_grants",
            task="grant",
            customer_id=customer.id,
            product_id=product_second.id,
            subscription_id=subscription.id,
            delay=None,
        )

        assert updated_subscription.pending_update is None

        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        updated_subscription_update = await subscription_update_repository.get_by_id(
            subscription_update.id
        )
        assert updated_subscription_update is not None
        assert updated_subscription_update.applied_at is not None

    async def test_pending_reset_update_with_unchanged_interval_keeps_cycle_boundary(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        product_second: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        cycle_at = subscription.current_period_end

        with time_machine.travel(cycle_at, tick=False):
            subscription_update, _ = generate_subscription_update(
                subscription,
                SubscriptionProrationBehavior.reset,
                product=product_second,
            )
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        await save_fixture(subscription)

        assert not subscription_update.is_interval_changed()
        expected_period_end = subscription_update.new_cycle_end

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        assert updated_subscription.current_period_start == cycle_at
        assert updated_subscription.current_period_end == expected_period_end

    async def test_pending_update_product_prices_archived(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        product_second: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.prorate,
            product=product_second,
        )
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        await save_fixture(subscription)

        # Archive the target product's prices in the subscription's currency
        # after the update was scheduled but before it's applied. Expire the
        # relationship so the cycle re-reads the filtered prices, as it would in
        # a fresh worker session.
        for price in product_second.prices:
            price.is_archived = True
            await save_fixture(price)
        session.expire(product_second, ["prices"])

        previous_current_period_end = subscription.current_period_end

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        # The stale update is discarded and the subscription cycles normally on
        # its current product instead of becoming permanently locked.
        assert updated_subscription.product == product
        assert updated_subscription.ended_at is None
        assert updated_subscription.current_period_start == previous_current_period_end
        assert updated_subscription.current_period_end is not None
        assert previous_current_period_end is not None
        assert updated_subscription.current_period_end > previous_current_period_end
        assert updated_subscription.scheduler_locked_at is None
        assert updated_subscription.pending_update is None

        price = product.prices[0]
        assert is_fixed_price(price)
        billing_entry_repository = BillingEntryRepository.from_session(session)
        billing_entries = await billing_entry_repository.get_pending_by_subscription(
            subscription.id
        )
        assert len(billing_entries) == 1
        assert billing_entries[0].product_price_id == price.id

        enqueue_job_mock.assert_any_call(
            "order.create_subscription_order",
            subscription.id,
            OrderBillingReasonInternal.subscription_cycle,
            cutoff=previous_current_period_end.isoformat(),
            period_start=ANY,
        )

        assert not any(
            c.args and c.args[0] == "benefit.enqueue_benefits_grants"
            for c in enqueue_job_mock.call_args_list
        )

        # The scheduled update is soft-deleted, not applied.
        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        stale_update = await subscription_update_repository.get_by_id(
            subscription_update.id,
            include_deleted=True,
        )
        assert stale_update is not None
        assert stale_update.applied_at is None
        assert stale_update.deleted_at is not None

    async def test_pending_update_seats(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )
        subscription_update, _ = generate_subscription_update(
            subscription, SubscriptionProrationBehavior.prorate, seats=10
        )
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        await save_fixture(subscription)

        previous_current_period_end = subscription.current_period_end

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        assert updated_subscription.ended_at is None
        assert updated_subscription.current_period_start == previous_current_period_end
        assert updated_subscription.current_period_end is not None
        assert previous_current_period_end is not None
        assert updated_subscription.current_period_end > previous_current_period_end
        assert updated_subscription.scheduler_locked_at is None

        assert updated_subscription.seats == 10
        assert updated_subscription.pending_update is None

        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        updated_subscription_update = await subscription_update_repository.get_by_id(
            subscription_update.id
        )
        assert updated_subscription_update is not None
        assert updated_subscription_update.applied_at is not None

    async def test_pending_update_product_interval_change(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        annual_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
            prices=[(10000, "usd")],
        )
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.next_period,
            product=annual_product,
        )
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        await save_fixture(subscription)

        old_period_end = subscription.current_period_end
        assert old_period_end is not None

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        # The new period should start exactly at the old period end
        assert updated_subscription.current_period_start == old_period_end
        # The new period should end one year after the old period end (not two years)
        assert updated_subscription.current_period_end == (
            SubscriptionRecurringInterval.year.get_next_period(
                old_period_end, updated_subscription.current_period_start.day, 1
            )
        )
        assert updated_subscription.anchor_day == subscription.anchor_day
        assert updated_subscription.product == annual_product
        assert updated_subscription.pending_update is None

        billing_entry_repository = BillingEntryRepository.from_session(session)
        billing_entries = await billing_entry_repository.get_pending_by_subscription(
            subscription.id
        )
        assert len(billing_entries) == 1
        billing_entry = billing_entries[0]
        assert (
            billing_entry.start_timestamp == updated_subscription.current_period_start
        )
        assert billing_entry.end_timestamp == updated_subscription.current_period_end

    async def test_cycle_rearms_meter_clock(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        enqueue_email_mock: MagicMock,
        webhook_service_send_mock: AsyncMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = subscription.current_period_start
        subscription.current_meter_period_end = subscription.current_period_end
        await save_fixture(subscription)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.cycle(session, ctx, subscription)

        # The meter clock re-arms off the new billing period start.
        assert updated.current_meter_period_start == updated.current_period_start
        expected_end = SubscriptionRecurringInterval.month.get_next_period(
            updated.current_period_start, updated.anchor_day, 1
        )
        assert updated.current_meter_period_end == expected_end

    async def test_cycle_does_not_settle_meter_separately(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        enqueue_email_mock: MagicMock,
        webhook_service_send_mock: AsyncMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        # At the billing boundary the meter period coincides; the renewal order
        # sweeps the pending entries and bills the closing period's usage as line
        # items, so cycle() must NOT create a separate meter-cycle order.
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = subscription.current_period_start
        subscription.current_meter_period_end = subscription.current_period_end
        await save_fixture(subscription)

        settle_mock = mocker.patch.object(
            subscription_service, "_enqueue_meter_cycle_order"
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.cycle(session, ctx, subscription)

        settle_mock.assert_not_called()
        order_calls = [
            call
            for call in enqueue_job_mock.call_args_list
            if call.args and call.args[0] == "order.create_subscription_order"
        ]
        assert len(order_calls) == 1


@pytest.mark.anyio
class TestCycleMeters:
    async def test_advances_clock_resets_and_regrants_without_overage(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        webhook_service_send_mock: AsyncMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        now = utc_now()
        meter_period_end = now - timedelta(seconds=1)
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = now - timedelta(days=31)
        subscription.current_meter_period_end = meter_period_end
        await save_fixture(subscription)

        previous_billing_start = subscription.current_period_start
        previous_billing_end = subscription.current_period_end

        updated = await subscription_service.cycle_meters(session, subscription)

        assert updated.current_meter_period_start == meter_period_end
        assert updated.current_meter_period_end is not None
        assert updated.current_meter_period_end > now
        assert updated.current_period_start == previous_billing_start
        assert updated.current_period_end == previous_billing_end
        assert updated.scheduler_locked_at is None

        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            organization,
            updated,
        )
        enqueue_job_mock.assert_any_call("customer.state_changed", customer.id)

        # Meter credits re-granted; no overage means no meter-cycle order enqueued.
        enqueue_job_mock.assert_any_call(
            "benefit.enqueue_benefit_grant_cycles", subscription_id=subscription.id
        )
        order_calls = [
            call
            for call in enqueue_job_mock.call_args_list
            if call.args and call.args[0] == "order.create_subscription_order"
        ]
        assert order_calls == []

    async def test_resets_meters_at_the_boundary(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        webhook_service_send_mock: AsyncMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        mocker: MockerFixture,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        meter_period_end = utc_now() - timedelta(seconds=1)
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = meter_period_end - timedelta(days=31)
        subscription.current_meter_period_end = meter_period_end
        await save_fixture(subscription)
        reset_mock = mocker.patch.object(subscription_service, "reset_meters")

        await subscription_service.cycle_meters(session, subscription)

        reset_mock.assert_awaited_once_with(
            session, subscription, reset_at=meter_period_end, carry_overdraft=True
        )

    async def test_clears_expired_discount_before_settling(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=5000,
            duration=DiscountDuration.once,
            organization=organization,
        )
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            discount=discount,
            scheduler_locked_at=utc_now(),
        )
        now = utc_now()
        # "once" discount applied in an earlier billing period → already expired.
        subscription.discount_applied_at = (
            subscription.current_period_start - timedelta(days=31)
        )
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = now - timedelta(days=31)
        subscription.current_meter_period_end = now - timedelta(seconds=1)
        await save_fixture(subscription)

        updated = await subscription_service.cycle_meters(session, subscription)

        assert updated.discount is None

    async def test_clears_expired_repeating_discount_at_meter_boundary(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        """A repeating discount must expire at the meter boundary, not wait
        for the billing period to roll over. This is the core calendar-months
        guarantee from docs/features/discounts.mdx."""
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=5000,
            duration=DiscountDuration.repeating,
            duration_in_months=3,
            organization=organization,
        )
        # Yearly billing period starting Jan 1; discount applied at the same time.
        billing_start = datetime(2026, 1, 1, tzinfo=UTC)
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            discount=discount,
            current_period_start=billing_start,
            current_period_end=datetime(2027, 1, 1, tzinfo=UTC),
            scheduler_locked_at=utc_now(),
        )
        assert subscription.discount_applied_at == billing_start

        # Monthly meter cycle whose boundary (Apr 1) is past the 3-month window.
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = datetime(2026, 3, 1, tzinfo=UTC)
        subscription.current_meter_period_end = datetime(2026, 4, 1, tzinfo=UTC)
        await save_fixture(subscription)

        with time_machine.travel(datetime(2026, 4, 1, 0, 0, 1, tzinfo=UTC), tick=False):
            updated = await subscription_service.cycle_meters(session, subscription)

        assert updated.discount is None

    async def test_does_not_clear_active_repeating_discount_at_meter_boundary(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        """A repeating discount still within its duration window must survive
        a meter cycle."""
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=5000,
            duration=DiscountDuration.repeating,
            duration_in_months=3,
            organization=organization,
        )
        billing_start = datetime(2026, 1, 1, tzinfo=UTC)
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            discount=discount,
            current_period_start=billing_start,
            current_period_end=datetime(2027, 1, 1, tzinfo=UTC),
            scheduler_locked_at=utc_now(),
        )
        assert subscription.discount_applied_at == billing_start

        # Feb 1 boundary is still within the 3-month window (Jan–Mar).
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = datetime(2025, 12, 31, tzinfo=UTC)
        subscription.current_meter_period_end = datetime(2026, 2, 1, tzinfo=UTC)
        await save_fixture(subscription)

        with time_machine.travel(datetime(2026, 2, 1, 0, 0, 1, tzinfo=UTC), tick=False):
            updated = await subscription_service.cycle_meters(session, subscription)

        assert updated.discount == discount

    async def test_repeating_discount_expires_exactly_at_window_end(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        """A 3-month discount applied Jan 1 covers Jan, Feb, and Mar. The Mar 1
        meter boundary is the last period that gets the discount; the Apr 1
        boundary is the first that doesn't."""
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=5000,
            duration=DiscountDuration.repeating,
            duration_in_months=3,
            organization=organization,
        )
        billing_start = datetime(2026, 1, 1, tzinfo=UTC)
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            discount=discount,
            current_period_start=billing_start,
            current_period_end=datetime(2027, 1, 1, tzinfo=UTC),
            scheduler_locked_at=utc_now(),
        )
        assert subscription.discount_applied_at == billing_start

        # Mar 1 boundary: end_at = Jan 1 + 2 months = Mar 1; Mar 1 > Mar 1 is False.
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = datetime(2026, 2, 1, tzinfo=UTC)
        subscription.current_meter_period_end = datetime(2026, 3, 1, tzinfo=UTC)
        await save_fixture(subscription)

        with time_machine.travel(datetime(2026, 3, 1, 0, 0, 1, tzinfo=UTC), tick=False):
            updated = await subscription_service.cycle_meters(session, subscription)
        assert updated.discount == discount

        # Apr 1 boundary: end_at = Mar 1; Apr 1 > Mar 1 is True → cleared.
        updated.current_meter_period_start = datetime(2026, 3, 1, tzinfo=UTC)
        updated.current_meter_period_end = datetime(2026, 4, 1, tzinfo=UTC)
        updated.scheduler_locked_at = utc_now()
        await save_fixture(updated)

        with time_machine.travel(datetime(2026, 4, 1, 0, 0, 1, tzinfo=UTC), tick=False):
            updated = await subscription_service.cycle_meters(session, updated)
        assert updated.discount is None

    async def test_raises_and_halts_on_multi_period_lag(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        mocker: MockerFixture,
    ) -> None:
        locked_at = utc_now()
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=locked_at,
        )
        now = utc_now()
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        # Two+ periods elapsed: the boundary sits ~2 months in the past.
        subscription.current_meter_period_start = now - timedelta(days=93)
        subscription.current_meter_period_end = now - timedelta(days=62)
        await save_fixture(subscription)

        settle_mock = mocker.patch.object(
            subscription_service, "_enqueue_meter_cycle_order"
        )
        reset_mock = mocker.patch.object(subscription_service, "reset_meters")

        with pytest.raises(SubscriptionMeterCycleLag):
            await subscription_service.cycle_meters(session, subscription)

        settle_mock.assert_not_called()
        reset_mock.assert_not_called()
        grant_calls = [
            c
            for c in enqueue_job_mock.call_args_list
            if c.args and c.args[0] == "benefit.enqueue_benefit_grant_cycles"
        ]
        assert grant_calls == []
        assert subscription.scheduler_locked_at == locked_at

    async def test_orphaned_clock_still_clears_scheduler_lock(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        # A meter period end populated but no meter_interval (an orphaned clock)
        # must still clear the scheduler lock, or the subscription stops cycling
        # entirely — billing renewal included.
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        subscription.meter_interval = None
        subscription.meter_interval_count = None
        subscription.current_meter_period_end = utc_now() - timedelta(seconds=1)
        await save_fixture(subscription)

        updated = await subscription_service.cycle_meters(session, subscription)

        assert updated.scheduler_locked_at is None

    async def test_frozen_while_past_due(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        webhook_service_send_mock: AsyncMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        now = utc_now()
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = now - timedelta(days=31)
        subscription.current_meter_period_end = now - timedelta(seconds=1)
        subscription.status = SubscriptionStatus.past_due
        await save_fixture(subscription)

        settle_mock = mocker.patch.object(
            subscription_service, "_enqueue_meter_cycle_order"
        )
        reset_mock = mocker.patch.object(subscription_service, "reset_meters")

        updated = await subscription_service.cycle_meters(session, subscription)

        # The clock still advances so the scheduler re-arms and doesn't spin,
        assert updated.current_meter_period_end is not None
        assert updated.current_meter_period_end > now
        assert updated.scheduler_locked_at is None
        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            organization,
            updated,
        )
        # ...but while frozen nothing is settled, reset, or re-granted.
        settle_mock.assert_not_called()
        reset_mock.assert_not_called()
        grant_calls = [
            call
            for call in enqueue_job_mock.call_args_list
            if call.args and call.args[0] == "benefit.enqueue_benefit_grant_cycles"
        ]
        assert grant_calls == []


@pytest.mark.anyio
class TestCheckMeterCycleLag:
    async def test_raises_on_multi_period_lag(
        self,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        now = utc_now()
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = now - timedelta(days=93)
        subscription.current_meter_period_end = now - timedelta(days=62)
        await save_fixture(subscription)

        with pytest.raises(SubscriptionMeterCycleLag):
            subscription_service.check_meter_cycle_lag(subscription)

    @time_machine.travel("2024-01-15T12:00:00Z", tick=False)
    async def test_noop_within_one_period(
        self,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        now = utc_now()
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = now - timedelta(days=32)
        # Boundary in the past (due), but the next period lands in the future.
        subscription.current_meter_period_end = now - timedelta(days=2)
        subscription.anchor_day = subscription.current_meter_period_end.day
        await save_fixture(subscription)

        # Does not raise.
        subscription_service.check_meter_cycle_lag(subscription)

    async def test_noop_without_meter_clock(
        self,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.meter_interval = None
        subscription.meter_interval_count = None
        subscription.current_meter_period_end = utc_now() - timedelta(days=62)
        await save_fixture(subscription)

        # Does not raise.
        subscription_service.check_meter_cycle_lag(subscription)

    async def test_noop_without_boundary(
        self,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.current_meter_period_end = None
        await save_fixture(subscription)

        # Does not raise.
        subscription_service.check_meter_cycle_lag(subscription)


@pytest.mark.anyio
class TestRevoke:
    async def test_already_canceled(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.canceled,
        )

        with pytest.raises(AlreadyCanceledSubscription):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.revoke(session, ctx, subscription)

    async def test_valid(
        self,
        frozen_time: datetime,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_benefits_grants_mock: MagicMock,
        enqueue_job_mock: MagicMock,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.revoke(
                session, ctx, subscription
            )

        assert updated_subscription.status == SubscriptionStatus.canceled
        assert updated_subscription.canceled_at == frozen_time
        assert updated_subscription.ends_at == frozen_time
        assert updated_subscription.ended_at == frozen_time

        enqueue_benefits_grants_mock.assert_called_once_with(
            session, updated_subscription
        )

        # Verify that the void pending orders task is enqueued
        enqueue_job_mock.assert_any_call(
            "order.void_pending_orders_for_subscription", subscription.id
        )

    async def test_revoke_scheduled_cancellation_sends_canceled_hook(
        self,
        frozen_time: datetime,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription_hooks: Hooks,
        enqueue_benefits_grants_mock: MagicMock,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_canceled_subscription(
            save_fixture,
            product=product,
            customer=customer,
            cancel_at_period_end=True,
        )
        assert subscription.canceled_at is not None
        assert subscription.cancel_at_period_end is True
        reset_hooks(subscription_hooks)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.revoke(session, ctx, subscription)

        subscription_hooks.canceled.assert_called_once()
        subscription_hooks.revoked.assert_called_once()

    async def test_trial_ended_resets_meters(
        self,
        frozen_time: datetime,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_metered: Product,
        customer: Customer,
        meter: Meter,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product_recurring_metered,
            customer=customer,
            status=SubscriptionStatus.trial_ended,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.revoke(
                session, ctx, subscription
            )

        assert updated_subscription.status == SubscriptionStatus.canceled
        assert updated_subscription.ended_at == frozen_time
        event_repository = EventRepository.from_session(session)
        meter_reset = await event_repository.get_latest_meter_reset(customer, meter.id)
        assert meter_reset is not None
        assert meter_reset.timestamp == frozen_time

    async def test_settles_usage_without_meter_interval(
        self,
        frozen_time: datetime,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        product_recurring_metered: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product_recurring_metered, customer=customer
        )
        assert subscription.meter_interval is None

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.revoke(
                session, ctx, subscription, bill_usage=True
            )

        enqueue_job_mock.assert_any_call(
            "order.create_meter_cycle_order",
            subscription.id,
            frozen_time.isoformat(),
            product_id=product_recurring_metered.id,
            period_start=subscription.current_period_start.isoformat(),
        )

    async def test_settles_meter_period_with_meter_interval(
        self,
        frozen_time: datetime,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        product_recurring_metered: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product_recurring_metered, customer=customer
        )
        meter_period_start = frozen_time - timedelta(days=3)
        subscription.meter_interval = SubscriptionRecurringInterval.week
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = meter_period_start
        subscription.current_meter_period_end = meter_period_start + timedelta(days=7)
        await save_fixture(subscription)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.revoke(
                session, ctx, subscription, bill_usage=True
            )

        enqueue_job_mock.assert_any_call(
            "order.create_meter_cycle_order",
            subscription.id,
            frozen_time.isoformat(),
            product_id=product_recurring_metered.id,
            period_start=meter_period_start.isoformat(),
        )

    async def test_trialing_does_not_settle_usage(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        product_recurring_metered: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture, product=product_recurring_metered, customer=customer
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.revoke(
                session, ctx, subscription, bill_usage=True
            )

        assert not any(
            call.args and call.args[0] == "order.create_meter_cycle_order"
            for call in enqueue_job_mock.call_args_list
        )

    async def test_merchant_revoke_settles_usage(
        self,
        frozen_time: datetime,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        product_recurring_metered: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product_recurring_metered, customer=customer
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update(
                session, ctx, subscription, update=SubscriptionRevoke(revoke=True)
            )

        enqueue_job_mock.assert_any_call(
            "order.create_meter_cycle_order",
            subscription.id,
            frozen_time.isoformat(),
            product_id=product_recurring_metered.id,
            period_start=subscription.current_period_start.isoformat(),
        )

    async def test_past_due_does_not_settle_usage(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        product_recurring_metered: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product_recurring_metered,
            customer=customer,
            status=SubscriptionStatus.past_due,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.revoke(
                session, ctx, subscription, bill_usage=True
            )

        assert not any(
            call.args and call.args[0] == "order.create_meter_cycle_order"
            for call in enqueue_job_mock.call_args_list
        )

    async def test_does_not_settle_usage_by_default(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        product_recurring_metered: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product_recurring_metered, customer=customer
        )
        subscription.meter_interval = SubscriptionRecurringInterval.week
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = subscription.current_period_start
        subscription.current_meter_period_end = (
            subscription.current_period_start + timedelta(days=7)
        )
        await save_fixture(subscription)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.revoke(session, ctx, subscription)

        assert not any(
            call.args and call.args[0] == "order.create_meter_cycle_order"
            for call in enqueue_job_mock.call_args_list
        )


@pytest.mark.anyio
class TestCancel:
    async def test_repeat_cancel_raises(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription_hooks: Hooks,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_canceled_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        assert subscription.cancel_at_period_end is True

        with pytest.raises(AlreadyCanceledSubscription):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.cancel(session, ctx, subscription)

    async def test_clears_scheduled_pause(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.pause_at_period_end = True
        subscription.resumes_at = utc_now() + timedelta(days=30)
        await save_fixture(subscription)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.cancel(session, ctx, subscription)

        assert updated.cancel_at_period_end is True
        assert updated.pause_at_period_end is False
        assert updated.resumes_at is None

    async def test_past_due_no_grace_cancels_at_period_end(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.status = SubscriptionStatus.past_due
        subscription.past_due_at = utc_now()
        await save_fixture(subscription)
        await create_order(
            save_fixture,
            customer=customer,
            product=product,
            subscription=subscription,
            status=OrderStatus.pending,
            next_payment_attempt_at=utc_now(),
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.cancel(session, ctx, subscription)

        assert updated.status == SubscriptionStatus.past_due
        assert updated.cancel_at_period_end is True
        void_calls = [
            call_args
            for call_args in enqueue_job_mock.call_args_list
            if call_args[0][0] == "order.void_pending_orders_for_subscription"
        ]
        assert len(void_calls) == 0

    async def test_past_due_with_grace_period_cancels_at_period_end(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        product: Product,
        customer: Customer,
    ) -> None:
        product.organization.subscription_settings = {
            **product.organization.subscription_settings,
            "benefit_revocation_grace_period": 7,
        }
        await save_fixture(product.organization)

        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.status = SubscriptionStatus.past_due
        subscription.past_due_at = utc_now() - timedelta(days=8)
        await save_fixture(subscription)
        await create_order(
            save_fixture,
            customer=customer,
            product=product,
            subscription=subscription,
            status=OrderStatus.pending,
            next_payment_attempt_at=utc_now(),
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.cancel(session, ctx, subscription)

        assert updated.status == SubscriptionStatus.past_due
        assert updated.cancel_at_period_end is True
        assert updated.ends_at == subscription.current_period_end
        void_calls = [
            call_args
            for call_args in enqueue_job_mock.call_args_list
            if call_args[0][0] == "order.void_pending_orders_for_subscription"
        ]
        assert len(void_calls) == 0

    async def test_active_cancels_at_period_end(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.cancel(session, ctx, subscription)

        assert updated.status == SubscriptionStatus.active
        assert updated.cancel_at_period_end is True
        void_calls = [
            call_args
            for call_args in enqueue_job_mock.call_args_list
            if call_args[0][0] == "order.void_pending_orders_for_subscription"
        ]
        assert len(void_calls) == 0


@pytest.mark.anyio
class TestUncancel:
    async def test_not_canceled(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        with pytest.raises(SubscriptionNotScheduledToCancel):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.uncancel(session, ctx, subscription)

    async def test_valid(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_benefits_grants_mock: MagicMock,
        subscription_hooks: Hooks,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            cancel_at_period_end=True,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.uncancel(
                session, ctx, subscription
            )

        assert updated_subscription.status == SubscriptionStatus.active
        assert updated_subscription.cancel_at_period_end is False
        assert updated_subscription.ends_at is None
        assert updated_subscription.canceled_at is None

    async def test_uncancel_active(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription_hooks: Hooks,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        assert subscription.cancel_at_period_end is False

        with pytest.raises(SubscriptionNotScheduledToCancel):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.uncancel(session, ctx, subscription)

    async def test_uncancel_already_revoked(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription_hooks: Hooks,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_canceled_subscription(
            save_fixture,
            product=product,
            customer=customer,
            cancel_at_period_end=False,
            revoke=True,
        )
        assert subscription.cancel_at_period_end is False
        assert subscription.ended_at
        assert subscription.canceled_at

        with pytest.raises(ResourceUnavailable):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.uncancel(session, ctx, subscription)

    async def test_uncancel_past_due(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_benefits_grants_mock: MagicMock,
        subscription_hooks: Hooks,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.past_due,
            cancel_at_period_end=True,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.uncancel(
                session, ctx, subscription
            )

        assert updated_subscription.status == SubscriptionStatus.past_due
        assert updated_subscription.cancel_at_period_end is False
        assert updated_subscription.ends_at is None
        assert updated_subscription.canceled_at is None


@pytest.mark.anyio
class TestReinstate:
    @time_machine.travel("2024-03-15T12:00:00Z", tick=False)
    async def test_valid(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_benefits_grants_mock: MagicMock,
        enqueue_email_mock: MagicMock,
        enqueue_job_mock: MagicMock,
        webhook_service_send_mock: AsyncMock,
        product: Product,
        product_second: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
            current_period_start=datetime(2024, 1, 31, tzinfo=UTC),
            current_period_end=datetime(2024, 2, 29, tzinfo=UTC),
            revoke=True,
        )
        subscription.pause_at_period_end = True
        subscription.paused_at = utc_now()
        subscription.resumes_at = utc_now() + timedelta(days=1)
        subscription.past_due_at = utc_now()
        subscription.scheduler_locked_at = utc_now()
        subscription.customer_cancellation_reason = (
            CustomerCancellationReason.too_expensive
        )
        subscription.customer_cancellation_comment = "Canceled by mistake"

        pending_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.next_period,
            product=product_second,
        )
        await save_fixture(pending_update)
        subscription.pending_update = pending_update
        await save_fixture(subscription)

        reset_meters_mock = mocker.patch.object(subscription_service, "reset_meters")
        new_subscription_notification_mock = mocker.patch.object(
            subscription_service, "send_new_subscription_notification"
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            reinstated = await subscription_service.reinstate(
                session, ctx, subscription
            )

        assert reinstated.status == SubscriptionStatus.active
        assert reinstated.current_period_start == datetime(2024, 2, 29, tzinfo=UTC)
        assert reinstated.current_period_end == datetime(2024, 3, 31, tzinfo=UTC)
        assert reinstated.cancel_at_period_end is False
        assert reinstated.canceled_at is None
        assert reinstated.ends_at is None
        assert reinstated.ended_at is None
        assert reinstated.customer_cancellation_reason is None
        assert reinstated.customer_cancellation_comment is None
        assert reinstated.past_due_at is None
        assert reinstated.pause_at_period_end is False
        assert reinstated.paused_at is None
        assert reinstated.resumes_at is None
        assert reinstated.scheduler_locked_at is None
        assert reinstated.pending_update is None

        reset_meters_mock.assert_awaited_once_with(session, reinstated)
        enqueue_benefits_grants_mock.assert_awaited_once_with(session, reinstated)
        new_subscription_notification_mock.assert_not_awaited()
        enqueue_email_mock.assert_not_called()
        assert not any(
            mock_call.args[0].startswith("order.")
            for mock_call in enqueue_job_mock.call_args_list
        )
        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            product.organization,
            reinstated,
        )
        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_active,
            product.organization,
            reinstated,
        )

        reinstated_events = await get_all_by_name(
            session, SystemEvent.subscription_reinstated
        )
        assert len(reinstated_events) == 1
        assert reinstated_events[0].user_metadata["subscription_id"] == str(
            subscription.id
        )
        assert await get_all_by_name(session, SystemEvent.subscription_uncanceled) == []
        assert (
            await get_all_by_name(session, SystemEvent.subscription_reactivated) == []
        )

    @time_machine.travel("2024-03-15T12:00:00Z", tick=False)
    async def test_preserves_current_period(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_benefits_grants_mock: MagicMock,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_canceled_subscription(
            save_fixture,
            product=product,
            customer=customer,
            cancel_at_period_end=False,
            revoke=True,
        )
        current_period_start = subscription.current_period_start
        current_period_end = subscription.current_period_end
        mocker.patch.object(subscription_service, "reset_meters")

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            reinstated = await subscription_service.reinstate(
                session, ctx, subscription
            )

        assert reinstated.current_period_start == current_period_start
        assert reinstated.current_period_end == current_period_end

    @pytest.mark.parametrize("invalid_state", ["active", "more_than_one_cycle_late"])
    @time_machine.travel("2024-03-15T12:00:00Z", tick=False)
    async def test_invalid(
        self,
        invalid_state: str,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_canceled_subscription(
            save_fixture,
            product=product,
            customer=customer,
            cancel_at_period_end=False,
            revoke=True,
        )
        if invalid_state == "active":
            subscription.status = SubscriptionStatus.active
        else:
            subscription.current_period_start = datetime(2023, 12, 15, tzinfo=UTC)
            subscription.current_period_end = datetime(2024, 1, 15, tzinfo=UTC)
            subscription.anchor_day = 15

        with pytest.raises(CannotReinstateSubscription):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.reinstate(session, ctx, subscription)


@pytest.mark.anyio
class TestPause:
    async def test_not_active(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.past_due,
        )

        with pytest.raises(CannotPauseSubscription):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.pause(session, ctx, subscription)

    async def test_scheduled_to_cancel(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            cancel_at_period_end=True,
        )

        with pytest.raises(CannotPauseSubscription):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.pause(session, ctx, subscription)

    async def test_resumes_at_before_period_end(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        mocker.patch.object(subscription_service, "send_paused_email")
        current_period_end = utc_now() + timedelta(days=30)
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            current_period_end=current_period_end,
        )

        with pytest.raises(PolarRequestValidationError):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.pause(
                    session,
                    ctx,
                    subscription,
                    resumes_at=current_period_end - timedelta(days=1),
                )

    async def test_valid(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_benefits_grants_mock: MagicMock,
        subscription_hooks: Hooks,
        product: Product,
        customer: Customer,
    ) -> None:
        send_paused_email_mock = mocker.patch.object(
            subscription_service, "send_paused_email"
        )
        current_period_end = utc_now() + timedelta(days=30)
        resumes_at = current_period_end + timedelta(days=30)
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            current_period_end=current_period_end,
        )
        reset_hooks(subscription_hooks)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.pause(
                session, ctx, subscription, resumes_at=resumes_at
            )

        # Still active until the end of the current period, only scheduled to pause.
        assert updated.status == SubscriptionStatus.active
        assert updated.pause_at_period_end is True
        assert updated.resumes_at == resumes_at
        assert updated.paused_at is None
        # Benefits stay granted; the customer is notified at request time.
        enqueue_benefits_grants_mock.assert_not_called()
        send_paused_email_mock.assert_called_once()
        assert_hooks_called_once(subscription_hooks, {"updated"})

    async def test_valid_indefinite(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        send_paused_email_mock = mocker.patch.object(
            subscription_service, "send_paused_email"
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.pause(session, ctx, subscription)

        assert updated.pause_at_period_end is True
        assert updated.resumes_at is None
        send_paused_email_mock.assert_called_once()

    async def test_cycle_pauses_at_period_end(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        enqueue_benefits_grants_mock: MagicMock,
        subscription_hooks: Hooks,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        subscription.pause_at_period_end = True
        subscription.resumes_at = utc_now() + timedelta(days=60)
        await save_fixture(subscription)
        reset_hooks(subscription_hooks)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.cycle(session, ctx, subscription)

        assert updated.status == SubscriptionStatus.paused
        assert updated.paused_at is not None
        assert updated.pause_at_period_end is False
        assert updated.scheduler_locked_at is None
        # Benefits revoked, no order created for the paused period.
        enqueue_benefits_grants_mock.assert_called_once_with(session, updated)
        order_calls = [
            call
            for call in enqueue_job_mock.call_args_list
            if call.args and call.args[0] == "order.create_subscription_order"
        ]
        assert order_calls == []
        assert_hooks_called_once(subscription_hooks, {"updated", "paused"})

    async def test_cycle_drops_pending_update_when_pausing(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        enqueue_benefits_grants_mock: MagicMock,
        product: Product,
        product_second: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.next_period,
            product=product_second,
        )
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        subscription.pause_at_period_end = True
        await save_fixture(subscription)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.cycle(session, ctx, subscription)

        assert updated.status == SubscriptionStatus.paused
        assert updated.pending_update is None
        assert updated.product == product


@pytest.mark.anyio
class TestCancelScheduledPause:
    async def test_not_scheduled(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        with pytest.raises(NoScheduledPause):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.cancel_scheduled_pause(
                    session, ctx, subscription
                )

    async def test_valid(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription_hooks: Hooks,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.pause_at_period_end = True
        subscription.resumes_at = utc_now() + timedelta(days=30)
        await save_fixture(subscription)
        reset_hooks(subscription_hooks)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.cancel_scheduled_pause(
                session, ctx, subscription
            )

        assert updated.status == SubscriptionStatus.active
        assert updated.pause_at_period_end is False
        assert updated.resumes_at is None
        assert_hooks_called_once(subscription_hooks, {"updated"})


@pytest.mark.anyio
class TestResume:
    async def test_not_paused(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        with pytest.raises(NotPausedSubscription):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.resume(session, ctx, subscription)

    async def test_renewals_disabled_releases_scheduler_lock(
        self,
        frozen_time: datetime,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        organization.capabilities = {
            **organization.capabilities,
            "subscription_renewals": False,
        }
        await save_fixture(organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.paused,
            scheduler_locked_at=frozen_time,
        )
        subscription.resumes_at = frozen_time
        await save_fixture(subscription)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.resume(session, ctx, subscription)

        assert updated.scheduler_locked_at is None
        assert updated.status == SubscriptionStatus.paused
        assert updated.resumes_at == frozen_time

    async def test_valid(
        self,
        frozen_time: datetime,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        enqueue_benefits_grants_mock: MagicMock,
        subscription_hooks: Hooks,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.paused,
        )
        subscription.paused_at = frozen_time - timedelta(days=10)
        subscription.resumes_at = frozen_time
        await save_fixture(subscription)
        reset_hooks(subscription_hooks)
        reset_meters_mock = mocker.patch.object(subscription_service, "reset_meters")

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.resume(session, ctx, subscription)

        # A fresh billing period starts now and the customer is charged.
        assert updated.status == SubscriptionStatus.active
        assert updated.paused_at is None
        assert updated.resumes_at is None
        assert updated.current_period_start == frozen_time
        assert updated.current_period_end is not None
        assert updated.current_period_end > frozen_time
        reset_meters_mock.assert_awaited_once_with(
            session, updated, reset_at=frozen_time
        )
        enqueue_benefits_grants_mock.assert_called_once_with(session, updated)
        enqueue_job_mock.assert_any_call(
            "order.create_subscription_order",
            subscription.id,
            ANY,
            cutoff=frozen_time.isoformat(),
        )
        assert_hooks_called_once(subscription_hooks, {"updated", "resumed"})

    async def test_expired_discount_is_cleared(
        self,
        frozen_time: datetime,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        enqueue_benefits_grants_mock: MagicMock,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=10_000,
            duration=DiscountDuration.once,
            organization=organization,
        )
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.paused,
            discount=discount,
        )
        subscription.discount_applied_at = frozen_time - timedelta(days=40)
        subscription.paused_at = frozen_time - timedelta(days=10)
        subscription.resumes_at = frozen_time
        await save_fixture(subscription)
        mocker.patch.object(subscription_service, "reset_meters")

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.resume(session, ctx, subscription)

        assert updated.discount is None

        billing_entry_repository = BillingEntryRepository.from_session(session)
        billing_entries = await billing_entry_repository.get_pending_by_subscription(
            subscription.id
        )
        cycle_entries = [
            entry for entry in billing_entries if entry.type == BillingEntryType.cycle
        ]
        assert len(cycle_entries) == 1
        assert cycle_entries[0].discount is None

    async def test_drops_pending_update_scheduled_while_paused(
        self,
        frozen_time: datetime,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        enqueue_benefits_grants_mock: MagicMock,
        product: Product,
        product_second: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.paused,
        )
        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.next_period,
            product=product_second,
        )
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        subscription.paused_at = frozen_time - timedelta(days=10)
        await save_fixture(subscription)
        mocker.patch.object(subscription_service, "reset_meters")

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.resume(session, ctx, subscription)

        assert updated.pending_update is None
        assert updated.product == product

        billing_entry_repository = BillingEntryRepository.from_session(session)
        billing_entries = await billing_entry_repository.get_pending_by_subscription(
            subscription.id
        )
        cycle_entries = [
            entry for entry in billing_entries if entry.type == BillingEntryType.cycle
        ]
        assert len(cycle_entries) == 1
        assert cycle_entries[0].start_timestamp == frozen_time


@pytest.mark.anyio
class TestReactivateEndedTrial:
    async def test_not_trial_ended(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        order = await create_order(
            save_fixture, customer=customer, product=product, subscription=subscription
        )

        with pytest.raises(NotTrialEndedSubscription):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.reactivate_ended_trial(
                    session, ctx, subscription, order=order
                )

    @pytest.mark.parametrize("keep_discount", [True, False], ids=["keep", "remove"])
    async def test_reuses_paid_order(
        self,
        frozen_time: datetime,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        keep_discount: bool,
    ) -> None:
        customer.billing_address = None
        customer.default_payment_method = None
        await save_fixture(customer)
        discount = await create_discount(
            save_fixture,
            organization=product.organization,
            type=DiscountType.percentage,
            duration=DiscountDuration.once
            if keep_discount
            else DiscountDuration.forever,
            basis_points=2500,
        )
        trial_start = frozen_time - timedelta(days=40)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.trial_ended,
            current_period_start=trial_start,
            trial_start=trial_start,
            discount=discount,
        )
        paid_order = await create_order(
            save_fixture,
            customer=customer,
            product=product,
            subscription=subscription,
            billing_reason=OrderBillingReasonInternal.subscription_cycle_after_trial,
            discount=discount if keep_discount else None,
            discount_amount=250 if keep_discount else 0,
            order_items=[
                OrderItem(
                    label=product.name,
                    amount=1000,
                    net_amount=1000,
                    tax_amount=0,
                    product_price=subscription.prices[0],
                )
            ],
        )
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.reactivate_ended_trial(
                session, ctx, subscription, order=paid_order
            )
        await session.flush()

        assert updated.status == SubscriptionStatus.active
        assert updated.current_period_start == frozen_time
        assert updated.discount_id == (discount.id if keep_discount else None)
        assert updated.discount_applied_at == (frozen_time if keep_discount else None)

        events = await get_all_by_name(session, SystemEvent.subscription_cycled)
        assert len(events) == 1
        assert events[0].user_metadata["amount"] == (
            paid_order.subtotal_amount - paid_order.discount_amount
        )


@pytest.mark.anyio
class TestActivateImported:
    async def test_takes_over_the_cycle_without_charging(
        self,
        frozen_time: datetime,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        enqueue_benefits_grants_mock: MagicMock,
        subscription_hooks: Hooks,
        product: Product,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        """The customer already paid the old provider for this period."""
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.paused,
        )
        subscription.paused_at = frozen_time - timedelta(days=10)
        await save_fixture(subscription)
        reset_hooks(subscription_hooks)
        period_start = frozen_time - timedelta(days=10)
        period_end = frozen_time + timedelta(days=20)

        updated = await subscription_service.activate_imported(
            session,
            subscription,
            current_period_start=period_start,
            current_period_end=period_end,
            trial_end=None,
            payment_method=payment_method,
            provider="stripe",
            provider_subscription_id="sub_1",
        )

        assert updated.status == SubscriptionStatus.active
        assert updated.paused_at is None
        assert updated.current_period_start == period_start
        assert updated.current_period_end == period_end
        assert updated.payment_method_id == payment_method.id
        enqueue_benefits_grants_mock.assert_called_once_with(session, updated)
        # No order: they already paid for this period.
        enqueued = [call.args[0] for call in enqueue_job_mock.call_args_list]
        assert "order.create_subscription_order" not in enqueued

    @time_machine.travel("2026-06-15T00:00:00Z", tick=False)
    async def test_meter_clock_contains_now_when_period_started_in_past(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_benefits_grants_mock: MagicMock,
        organization: Organization,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
        )
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.paused,
        )
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        await save_fixture(subscription)

        updated = await subscription_service.activate_imported(
            session,
            subscription,
            current_period_start=datetime(2026, 1, 1, tzinfo=UTC),
            current_period_end=datetime(2027, 1, 1, tzinfo=UTC),
            anchor_day=1,
            trial_end=None,
            payment_method=payment_method,
            provider="stripe",
            provider_subscription_id="sub_1",
        )

        assert updated.current_meter_period_start == datetime(2026, 6, 1, tzinfo=UTC)
        assert updated.current_meter_period_end == datetime(2026, 7, 1, tzinfo=UTC)
        subscription_service.check_meter_cycle_lag(updated)

    async def test_does_not_tell_the_customer_anything_resumed(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_benefits_grants_mock: MagicMock,
        subscription_hooks: Hooks,
        product: Product,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        """Nothing paused for them, so a resumed email is the first they'd hear
        of a migration they shouldn't notice."""
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.paused,
        )
        reset_hooks(subscription_hooks)

        await subscription_service.activate_imported(
            session,
            subscription,
            current_period_start=utc_now(),
            current_period_end=utc_now() + timedelta(days=30),
            trial_end=None,
            payment_method=payment_method,
            provider="stripe",
            provider_subscription_id="sub_1",
        )

        assert_hooks_called_once(subscription_hooks, {"migrated", "updated"})

    async def test_keeps_the_billing_anchor_the_import_captured(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_benefits_grants_mock: MagicMock,
        subscription_hooks: Hooks,
        product: Product,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        """A month-end schedule reports a clamped period start."""
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.paused,
        )
        subscription.anchor_day = 31
        await save_fixture(subscription)
        reset_hooks(subscription_hooks)

        updated = await subscription_service.activate_imported(
            session,
            subscription,
            current_period_start=datetime(2026, 2, 28, tzinfo=UTC),
            current_period_end=datetime(2026, 3, 31, tzinfo=UTC),
            trial_end=None,
            payment_method=payment_method,
            provider="stripe",
            provider_subscription_id="sub_1",
        )

        assert updated.anchor_day == 31

    @pytest.mark.parametrize("trialing", [False, True])
    async def test_keeps_an_end_already_asked_for_without_announcing_it(
        self,
        trialing: bool,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_benefits_grants_mock: MagicMock,
        subscription_hooks: Hooks,
        product: Product,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.paused,
        )
        reset_hooks(subscription_hooks)
        period_end = utc_now() + timedelta(days=20)
        trial_end = utc_now() + timedelta(days=5) if trialing else None
        canceled_at = utc_now() - timedelta(days=3)

        updated = await subscription_service.activate_imported(
            session,
            subscription,
            current_period_start=utc_now() - timedelta(days=10),
            current_period_end=period_end,
            trial_end=trial_end,
            payment_method=payment_method,
            provider="stripe",
            provider_subscription_id="sub_1",
            canceled_at=canceled_at,
            customer_cancellation_reason=CustomerCancellationReason.too_expensive,
        )

        assert updated.canceled_at == canceled_at
        assert updated.cancel_at_period_end is True
        assert updated.ends_at == (trial_end or period_end)
        assert (
            updated.customer_cancellation_reason
            == CustomerCancellationReason.too_expensive
        )
        assert_hooks_called_once(subscription_hooks, {"migrated", "updated"})

    async def test_notifies_merchants_the_subscription_was_migrated(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_benefits_grants_mock: MagicMock,
        webhook_service_send_mock: AsyncMock,
        product: Product,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.paused,
        )

        await subscription_service.activate_imported(
            session,
            subscription,
            current_period_start=utc_now(),
            current_period_end=utc_now() + timedelta(days=30),
            trial_end=None,
            payment_method=payment_method,
            provider="paddle",
            provider_subscription_id="sub_ext_1",
        )

        webhook_service_send_mock.assert_any_call(
            ANY,
            product.organization,
            WebhookEventType.subscription_migrated,
            ANY,
            provider="paddle",
            provider_subscription_id="sub_ext_1",
        )
        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            product.organization,
            subscription,
        )
        assert_webhook_not_sent(
            webhook_service_send_mock, WebhookEventType.subscription_created
        )
        assert_webhook_not_sent(
            webhook_service_send_mock, WebhookEventType.subscription_active
        )

        event_repository = EventRepository.from_session(session)
        events = await event_repository.get_all(
            event_repository.get_base_statement().where(
                Event.name == SystemEvent.subscription_migrated
            )
        )
        assert len(events) == 1
        assert events[0].user_metadata == {
            "subscription_id": str(subscription.id),
            "provider": "paddle",
            "provider_subscription_id": "sub_ext_1",
            "product_id": str(product.id),
        }


type UpdateMetersFixture = tuple[Meter, Product, MeteredPrice, Subscription]


@pytest.fixture
async def update_meters_fixtures(
    mocker: MockerFixture,
    session: AsyncSession,
    save_fixture: SaveFixture,
    customer: Customer,
    organization: Organization,
) -> UpdateMetersFixture:
    meter = await create_meter(
        save_fixture,
        filter=Filter(conjunction=FilterConjunction.and_, clauses=[]),
        aggregation=PropertyAggregation(
            func=AggregationFunction.sum, property="tokens"
        ),
        organization=organization,
    )
    product = await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        prices=[(meter, Decimal(100), None, "usd")],
    )
    price = product.prices[0]
    assert is_metered_price(price)
    subscription = await create_active_subscription(
        save_fixture, product=product, customer=customer
    )

    return meter, product, price, subscription


@pytest.mark.anyio
class TestResetMeters:
    async def test_without_rollover(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_metered: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product_recurring_metered, customer=customer
        )
        subscription_meter = subscription.meters[0]
        get_unused_units_mock = mocker.patch(
            "polar.subscription.service.customer_meter_service.get_unused_units",
            return_value=(0, 0),
        )

        await subscription_service.reset_meters(session, subscription)

        get_unused_units_mock.assert_awaited_once_with(
            session, customer, subscription_meter.meter, cutoff=None
        )
        reset_events = await get_all_by_name(session, SystemEvent.meter_reset)
        assert len(reset_events) == 1
        assert reset_events[0].user_metadata == {
            "meter_id": str(subscription_meter.meter_id)
        }
        credited_events = await get_all_by_name(session, SystemEvent.meter_credited)
        assert len(credited_events) == 0

    async def test_with_rollover(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_metered: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product_recurring_metered, customer=customer
        )
        subscription_meter = subscription.meters[0]
        reset_at = utc_now()
        get_unused_units_mock = mocker.patch(
            "polar.subscription.service.customer_meter_service.get_unused_units",
            return_value=(25, 10),
        )

        await subscription_service.reset_meters(
            session, subscription, reset_at=reset_at
        )

        get_unused_units_mock.assert_awaited_once_with(
            session, customer, subscription_meter.meter, cutoff=reset_at
        )
        reset_events = await get_all_by_name(session, SystemEvent.meter_reset)
        assert len(reset_events) == 1
        assert reset_events[0].timestamp == reset_at
        credited_events = await get_all_by_name(session, SystemEvent.meter_credited)
        assert len(credited_events) == 1
        assert credited_events[0].timestamp == reset_at
        assert credited_events[0].user_metadata == {
            "meter_id": str(subscription_meter.meter_id),
            "units": 25,
            "rollover": True,
            "reason": "benefit",
        }

    async def test_resets_granted_meter_credits(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        meter = await create_meter(save_fixture, organization=organization)
        revoked_meter = await create_meter(
            save_fixture, organization=organization, id=uuid.uuid4()
        )
        for benefit_meter, granted in ((meter, True), (revoked_meter, False)):
            benefit = await create_benefit(
                save_fixture,
                organization=organization,
                type=BenefitType.meter_credit,
                properties={
                    "meter_id": str(benefit_meter.id),
                    "units": 100,
                    "rollover": False,
                },
            )
            await create_benefit_grant(
                save_fixture,
                customer,
                benefit,
                granted=granted,
                subscription=subscription,
            )
        reset_at = utc_now()

        await subscription_service.reset_meters(
            session, subscription, reset_at=reset_at
        )

        reset_events = await get_all_by_name(session, SystemEvent.meter_reset)
        assert len(reset_events) == 1
        assert reset_events[0].timestamp == reset_at
        assert reset_events[0].user_metadata == {"meter_id": str(meter.id)}

    async def test_carries_the_overdraft_of_a_credited_meter(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        meter = await create_meter(save_fixture, organization=organization)
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 100, "rollover": False},
        )
        await create_benefit_grant(
            save_fixture, customer, benefit, granted=True, subscription=subscription
        )
        mocker.patch(
            "polar.subscription.service.customer_meter_service.get_overdraft_units",
            return_value=Decimal("123.5"),
        )
        reset_at = utc_now()

        await subscription_service.reset_meters(
            session, subscription, reset_at=reset_at, carry_overdraft=True
        )

        credited_events = await get_all_by_name(session, SystemEvent.meter_credited)
        assert len(credited_events) == 1
        assert credited_events[0].timestamp == reset_at
        assert credited_events[0].user_metadata == {
            "meter_id": str(meter.id),
            "units": -123.5,
            "rollover": False,
            "reason": "overdraft",
        }

    async def test_leaves_the_overdraft_of_a_billed_meter(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_metered: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product_recurring_metered, customer=customer
        )
        mocker.patch(
            "polar.subscription.service.customer_meter_service.get_overdraft_units",
            return_value=Decimal("123.5"),
        )

        await subscription_service.reset_meters(
            session, subscription, carry_overdraft=True
        )

        assert await get_all_by_name(session, SystemEvent.meter_credited) == []

    async def test_leaves_the_overdraft_outside_a_renewal(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        meter = await create_meter(save_fixture, organization=organization)
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 100, "rollover": False},
        )
        await create_benefit_grant(
            save_fixture, customer, benefit, granted=True, subscription=subscription
        )
        mocker.patch(
            "polar.subscription.service.customer_meter_service.get_overdraft_units",
            return_value=Decimal("123.5"),
        )

        await subscription_service.reset_meters(session, subscription)

        assert await get_all_by_name(session, SystemEvent.meter_credited) == []

    async def test_resets_shared_meter_once(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_metered: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product_recurring_metered, customer=customer
        )
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={
                "meter_id": str(subscription.meters[0].meter_id),
                "units": 100,
                "rollover": False,
            },
        )
        await create_benefit_grant(
            save_fixture, customer, benefit, granted=True, subscription=subscription
        )

        await subscription_service.reset_meters(session, subscription)

        reset_events = await get_all_by_name(session, SystemEvent.meter_reset)
        assert len(reset_events) == 1

    async def test_leaves_meter_of_earlier_subscription(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_metered: Product,
        customer: Customer,
    ) -> None:
        earlier = await create_active_subscription(
            save_fixture,
            product=product_recurring_metered,
            customer=customer,
            started_at=utc_now() - timedelta(days=1),
        )
        later = await create_active_subscription(
            save_fixture,
            product=product_recurring_metered,
            customer=customer,
            started_at=utc_now(),
        )

        await subscription_service.reset_meters(session, later)
        assert await get_all_by_name(session, SystemEvent.meter_reset) == []

        await subscription_service.reset_meters(session, earlier)
        assert len(await get_all_by_name(session, SystemEvent.meter_reset)) == 1

    async def test_leaves_meter_of_later_billing_subscription(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        product_recurring_metered: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        crediting = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            started_at=utc_now() - timedelta(days=1),
        )
        billing = await create_active_subscription(
            save_fixture,
            product=product_recurring_metered,
            customer=customer,
            started_at=utc_now(),
        )
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={
                "meter_id": str(billing.meters[0].meter_id),
                "units": 100,
                "rollover": False,
            },
        )
        await create_benefit_grant(
            save_fixture, customer, benefit, granted=True, subscription=crediting
        )

        await subscription_service.reset_meters(session, crediting)
        assert await get_all_by_name(session, SystemEvent.meter_reset) == []

        await subscription_service.reset_meters(session, billing)
        assert len(await get_all_by_name(session, SystemEvent.meter_reset)) == 1

    async def test_resets_meter_of_earlier_paused_subscription(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_metered: Product,
        customer: Customer,
    ) -> None:
        paused = await create_active_subscription(
            save_fixture,
            product=product_recurring_metered,
            customer=customer,
            started_at=utc_now() - timedelta(days=1),
        )
        paused.status = SubscriptionStatus.paused
        await save_fixture(paused)
        active = await create_active_subscription(
            save_fixture,
            product=product_recurring_metered,
            customer=customer,
            started_at=utc_now(),
        )

        await subscription_service.reset_meters(session, active)
        assert len(await get_all_by_name(session, SystemEvent.meter_reset)) == 1


@pytest.mark.anyio
class TestUpdateMeters:
    async def test_no_entries(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        update_meters_fixtures: UpdateMetersFixture,
    ) -> None:
        meter, product, price, subscription = update_meters_fixtures
        subscription_meter = subscription.meters[0]
        subscription_meter.consumed_units = Decimal(100)
        subscription_meter.credited_units = Decimal(0)
        subscription_meter.amount = 10000
        await save_fixture(subscription_meter)

        updated_subscription = await subscription_service.update_meters(
            session, redis, subscription
        )

        assert len(updated_subscription.meters) == 1
        updated_subscription_meter = updated_subscription.meters[0]
        assert subscription_meter.id == updated_subscription_meter.id
        assert updated_subscription_meter.meter == meter
        assert updated_subscription_meter.consumed_units == 0
        assert updated_subscription_meter.credited_units == 0
        assert updated_subscription_meter.amount == 0

    async def test_reads_pending_reducer_usage(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        update_meters_fixtures: UpdateMetersFixture,
    ) -> None:
        meter, product, price, subscription = update_meters_fixtures
        reducer = await reducer_service.sync_meter(session, meter)
        now = utc_now()
        await save_fixture(
            BillingInterval(
                organization=organization,
                subscription=subscription,
                customer=customer,
                meter=meter,
                product_price=price,
                period_start=now - timedelta(hours=1),
                usage_policy=UsagePolicy.charge,
            )
        )
        slot = get_reducer_bucket_start(now - timedelta(minutes=30))
        for bucket_start, tokens, billed_at in (
            (slot, 20, None),
            (slot + timedelta(minutes=5), 7, now),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    customer=customer,
                    bucket_start=bucket_start,
                    bucket_end=bucket_start + timedelta(minutes=5),
                    count=1,
                    sum=Decimal(tokens),
                    min=Decimal(tokens),
                    max=Decimal(tokens),
                    sealed_at=billed_at,
                    billed_at=billed_at,
                )
            )
        live_event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            timestamp=now,
            ingested_at=now,
            metadata={"tokens": 5},
        )
        await reducer_service.rollup(session, redis, organization.id, [live_event])

        updated_subscription = await subscription_service.update_meters(
            session, redis, subscription
        )

        (subscription_meter,) = updated_subscription.meters
        assert subscription_meter.consumed_units == 25
        assert subscription_meter.credited_units == 0
        assert subscription_meter.amount == 2500


@pytest.mark.anyio
class TestSendWebhook:
    async def test_product_deleted(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        subscription: Subscription,
        webhook_service_send_mock: AsyncMock,
    ) -> None:
        product.deleted_at = utc_now()
        await save_fixture(product)
        session.expunge_all()

        await subscription_service._send_webhook(
            session, subscription, WebhookEventType.subscription_updated
        )

        webhook_service_send_mock.assert_not_called()


@pytest.mark.anyio
class TestEnqueueBenefitsGrants:
    @pytest.mark.parametrize(
        "status", [SubscriptionStatus.incomplete, SubscriptionStatus.incomplete_expired]
    )
    async def test_incomplete_subscription(
        self,
        status: SubscriptionStatus,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        benefits: list[Benefit],
        subscription: Subscription,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.subscription.service.enqueue_job")

        product = await set_product_benefits(
            save_fixture,
            product=product,
            benefits=benefits,
        )
        subscription.status = status

        # then
        session.expunge_all()

        await subscription_service.enqueue_benefits_grants(session, subscription)

        enqueue_job_mock.assert_not_called()

    @pytest.mark.parametrize(
        "status", [SubscriptionStatus.trialing, SubscriptionStatus.active]
    )
    async def test_active_subscription(
        self,
        status: SubscriptionStatus,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        benefits: list[Benefit],
        subscription: Subscription,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.subscription.service.enqueue_job")

        product = await set_product_benefits(
            save_fixture,
            product=product,
            benefits=benefits,
        )
        subscription.status = status

        # then
        session.expunge_all()

        await subscription_service.enqueue_benefits_grants(session, subscription)

        enqueue_job_mock.assert_has_calls(
            [
                call(
                    "benefit.enqueue_benefits_grants",
                    task="grant",
                    customer_id=subscription.customer_id,
                    product_id=product.id,
                    subscription_id=subscription.id,
                    delay=None,
                )
            ]
        )

    @pytest.mark.parametrize(
        "status",
        [
            SubscriptionStatus.past_due,
            SubscriptionStatus.canceled,
            SubscriptionStatus.unpaid,
        ],
    )
    async def test_canceled_subscription(
        self,
        status: SubscriptionStatus,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        benefits: list[Benefit],
        subscription: Subscription,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.subscription.service.enqueue_job")

        product = await set_product_benefits(
            save_fixture,
            product=product,
            benefits=benefits,
        )
        subscription.status = status

        # then
        session.expunge_all()

        await subscription_service.enqueue_benefits_grants(session, subscription)

        enqueue_job_mock.assert_has_calls(
            [
                call(
                    "benefit.enqueue_benefits_grants",
                    task="revoke",
                    customer_id=subscription.customer_id,
                    product_id=product.id,
                    subscription_id=subscription.id,
                    delay=None,
                )
            ]
        )

    async def test_seat_based_product_skips_benefits(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.subscription.service.enqueue_job")

        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
            status=SubscriptionStatus.active,
        )

        await subscription_service.enqueue_benefits_grants(session, subscription)

        enqueue_job_mock.assert_not_called()

    async def test_non_seat_based_product_grants_benefits(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        from tests.fixtures.random_objects import create_customer

        enqueue_job_mock = mocker.patch("polar.subscription.service.enqueue_job")

        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )

        customer = await create_customer(save_fixture, organization=organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
        )

        await subscription_service.enqueue_benefits_grants(session, subscription)

        enqueue_job_mock.assert_called_once_with(
            "benefit.enqueue_benefits_grants",
            task="grant",
            customer_id=customer.id,
            product_id=product.id,
            subscription_id=subscription.id,
            delay=None,
        )


@pytest.mark.anyio
class TestUpdateProductBenefitsGrants:
    async def test_valid(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        customer: Customer,
        product: Product,
        product_second: Product,
    ) -> None:
        subscription_1 = await create_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription_2 = await create_subscription(
            save_fixture, product=product, customer=customer
        )
        await create_subscription(
            save_fixture,
            product=product_second,
            customer=customer,
        )

        # then
        session.expunge_all()

        await subscription_service.update_product_benefits_grants(session, product)

        enqueue_calls = [
            call
            for call in enqueue_job_mock.call_args_list
            if call.args[0] == "subscription.enqueue_benefits_grants"
        ]
        assert len(enqueue_calls) == 2
        actual_ids = {call.args[1] for call in enqueue_calls}
        expected_ids = {subscription_1.id, subscription_2.id}
        assert actual_ids == expected_ids


@pytest.mark.anyio
class TestList:
    @pytest.mark.auth
    async def test_user_not_organization_member(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            started_at=datetime(2023, 1, 1, tzinfo=UTC),
            ended_at=datetime(2023, 6, 15, tzinfo=UTC),
        )

        # then
        session.expunge_all()

        results, count = await subscription_service.list(
            session, auth_subject, pagination=PaginationParams(1, 10)
        )

        assert len(results) == 0
        assert count == 0

    @pytest.mark.auth
    async def test_user_organization_member(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            started_at=datetime(2023, 1, 1, tzinfo=UTC),
            ended_at=datetime(2023, 6, 15, tzinfo=UTC),
        )

        # then
        session.expunge_all()

        results, count = await subscription_service.list(
            session, auth_subject, pagination=PaginationParams(1, 10)
        )

        assert len(results) == 1
        assert count == 1

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_organization(
        self,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            started_at=datetime(2023, 1, 1, tzinfo=UTC),
            ended_at=datetime(2023, 6, 15, tzinfo=UTC),
        )

        # then
        session.expunge_all()

        results, count = await subscription_service.list(
            session, auth_subject, pagination=PaginationParams(1, 10)
        )

        assert len(results) == 1
        assert count == 1

    @pytest.mark.auth
    async def test_query_filter(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
        customer_second: Customer,
        organization: Organization,
    ) -> None:
        external_id = str(uuid.uuid4())
        by_external_id = await create_active_subscription(
            save_fixture,
            product=product,
            customer=await create_customer(
                save_fixture,
                organization=organization,
                external_id=external_id,
                email="external@example.com",
            ),
        )
        by_customer = await create_active_subscription(
            save_fixture, product=product, customer=customer_second
        )
        by_id = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        for query, expected in [
            ("customer.second", by_customer),
            (str(by_id.id), by_id),
            (str(customer_second.id), by_customer),
            (external_id, by_external_id),
        ]:
            results, count = await subscription_service.list(
                session,
                auth_subject,
                query=query,
                pagination=PaginationParams(1, 10),
            )
            assert count == 1
            assert results[0].id == expected.id

    @pytest.mark.auth
    async def test_catalog_migration_filter(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        product_second: Product,
        customer: Customer,
    ) -> None:
        catalog = Catalog(
            organization=organization,
            version_hash="a" * 64,
            status=CatalogStatus.live,
            published_at=utc_now(),
        )
        await save_fixture(catalog)
        migration = CatalogMigration(organization=organization, catalog=catalog)
        await save_fixture(migration)

        async def schedule(*, deleted: bool) -> Subscription:
            subscription = await create_active_subscription(
                save_fixture, product=product, customer=customer
            )
            update, _ = generate_subscription_update(
                subscription,
                SubscriptionProrationBehavior.next_period,
                product=product_second,
            )
            update.catalog_migration_id = migration.id
            update.deleted_at = utc_now() if deleted else None
            await save_fixture(update)
            return subscription

        scheduled = await schedule(deleted=False)
        await schedule(deleted=True)

        session.expunge_all()

        results, count = await subscription_service.list(
            session,
            auth_subject,
            catalog_migration_id=[migration.id],
            pagination=PaginationParams(1, 10),
        )

        assert count == 1
        assert results[0].id == scheduled.id

    @pytest.mark.auth
    async def test_metadata_filter(
        self,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription_1 = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            user_metadata={"reference_id": "ABC"},
        )
        subscription_2 = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            user_metadata={"reference_id": "DEF"},
        )
        await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            user_metadata={"reference_id": "GHI"},
        )

        # then
        session.expunge_all()

        results, count = await subscription_service.list(
            session,
            auth_subject,
            pagination=PaginationParams(1, 10),
            metadata={"reference_id": ["ABC", "DEF"]},
        )

        assert len(results) == 2
        assert count == 2

        assert subscription_1 in results
        assert subscription_2 in results


@pytest.mark.anyio
class TestUpdate:
    async def test_product_update_prorate(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        webhook_service_send_mock: MagicMock,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update(
                session,
                ctx,
                subscription,
                update=SubscriptionUpdateBase(product_id=new_product.id),
            )

        assert updated.product == new_product

        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            organization,
            updated,
        )

    async def test_product_update_invoice(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        webhook_service_send_mock: MagicMock,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update(
                session,
                ctx,
                subscription,
                update=SubscriptionUpdateBase(
                    product_id=new_product.id,
                    proration_behavior=SubscriptionProrationBehavior.invoice,
                ),
            )

        assert updated.product == new_product
        await assert_order_exists(session, subscription)
        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            organization,
            updated,
        )

    @pytest.mark.parametrize(
        ("metadata", "sent"),
        [({"reference_id": "ABC"}, False), ({"reference_id": "DEF"}, True)],
    )
    async def test_metadata_update_webhook(
        self,
        metadata: dict[str, str | int | float | bool],
        sent: bool,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
        webhook_service_send_mock: AsyncMock,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            user_metadata={"reference_id": "ABC"},
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update(
                session,
                ctx,
                subscription,
                update=SubscriptionUpdateBase(metadata=metadata),
            )

        assert updated.user_metadata == metadata
        assert webhook_service_send_mock.called is sent

    async def test_discount_update(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        discount_percentage_50: Discount,
        webhook_service_send_mock: MagicMock,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update(
                session,
                ctx,
                subscription,
                update=SubscriptionUpdateBase(discount_id=discount_percentage_50.id),
            )

        assert updated.discount == discount_percentage_50
        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            organization,
            updated,
        )

    async def test_trial_update_extends(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        webhook_service_send_mock: MagicMock,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture,
            product=product,
            customer=customer,
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
        )
        initial_trial_end = subscription.trial_end
        assert initial_trial_end is not None

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update(
                session,
                ctx,
                subscription,
                update=SubscriptionUpdateBase(
                    trial_end=initial_trial_end + timedelta(days=7),
                ),
            )

        assert updated.status == SubscriptionStatus.trialing
        assert updated.trial_end == initial_trial_end + timedelta(days=7)
        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            organization,
            updated,
        )

    async def test_trial_update_ends(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        webhook_service_send_mock: MagicMock,
        enqueue_job_mock: MagicMock,
    ) -> None:
        create_subscription_update_order_mock = mocker.patch.object(
            subscription_service,
            "_create_subscription_update_order",
            new_callable=AsyncMock,
        )
        subscription = await create_trialing_subscription(
            save_fixture,
            product=product,
            customer=customer,
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
        )
        initial_trial_end = subscription.trial_end
        assert initial_trial_end is not None

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update(
                session,
                ctx,
                subscription,
                update=SubscriptionUpdateBase(trial_end="now"),
            )

        assert updated.status == SubscriptionStatus.active
        assert updated.trial_end is not None
        assert updated.trial_end == updated.current_period_start
        assert updated.trial_end < initial_trial_end

        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            organization,
            updated,
        )
        create_subscription_update_order_mock.assert_awaited_once_with(
            session,
            updated,
            OrderBillingReasonInternal.subscription_cycle_after_trial,
            cutoff=updated.current_period_start,
            period_start=ANY,
        )
        assert not any(
            call.args and call.args[0] == "order.create_subscription_order"
            for call in enqueue_job_mock.call_args_list
        )

    async def test_seats_update(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product_recurring_seat_based: Product,
        webhook_service_send_mock: MagicMock,
    ) -> None:
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product_recurring_seat_based,
            customer=customer,
            seats=5,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update(
                session,
                ctx,
                subscription,
                update=SubscriptionUpdateSeats(seats=10),
            )

        assert updated.seats == 10

        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            organization,
            updated,
        )

    async def test_seats_update_invoice(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product_recurring_seat_based: Product,
        webhook_service_send_mock: MagicMock,
    ) -> None:
        trigger_payment_mock = mocker.patch.object(
            order_service,
            "trigger_payment",
            new_callable=AsyncMock,
        )

        payment_method = await create_payment_method(save_fixture, customer=customer)
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product_recurring_seat_based,
            customer=customer,
            seats=5,
            payment_method=payment_method,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update(
                session,
                ctx,
                subscription,
                update=SubscriptionUpdateSeats(
                    seats=10, proration_behavior=SubscriptionProrationBehavior.invoice
                ),
            )

        assert updated.seats == 10
        await assert_order_exists(session, subscription)
        trigger_payment_mock.assert_awaited_once()

        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            organization,
            updated,
        )

    async def test_billing_period_end_update(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        webhook_service_send_mock: MagicMock,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        initial_period_end = subscription.current_period_end
        assert initial_period_end is not None

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update(
                session,
                ctx,
                subscription,
                update=SubscriptionUpdateBillingPeriod(
                    current_billing_period_end=initial_period_end + timedelta(days=7)
                ),
            )

        assert updated.current_period_end == initial_period_end + timedelta(days=7)

        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            organization,
            updated,
        )

    async def test_combined_update_product_discount(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        discount_percentage_50: Discount,
        webhook_service_send_mock: MagicMock,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update(
                session,
                ctx,
                subscription,
                update=SubscriptionUpdateBase(
                    product_id=new_product.id, discount_id=discount_percentage_50.id
                ),
            )

        assert updated.product == new_product
        assert updated.discount == discount_percentage_50

        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            organization,
            updated,
        )

        events = await get_all_by_name(session, SystemEvent.subscription_updated)
        assert len(events) == 1
        event = events[0]
        assert event.user_metadata["subscription_id"] == str(updated.id)
        assert event.user_metadata["product_id"] == str(new_product.id)
        assert event.user_metadata["discount_id"] == str(discount_percentage_50.id)

    async def test_combined_update_product_discount_next_period(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        discount_percentage_50: Discount,
        webhook_service_send_mock: MagicMock,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update(
                session,
                ctx,
                subscription,
                update=SubscriptionUpdateBase(
                    product_id=new_product.id,
                    discount_id=discount_percentage_50.id,
                    proration_behavior=SubscriptionProrationBehavior.next_period,
                ),
            )

        assert updated.product == product
        assert updated.discount is None

        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        subscription_update = (
            await subscription_update_repository.get_unapplied_by_subscription_id(
                updated.id
            )
        )
        assert subscription_update is not None
        assert subscription_update.product_id == new_product.id
        assert subscription_update.discount_id == discount_percentage_50.id

        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            organization,
            updated,
        )

    async def test_combined_update_product_trial_end(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        webhook_service_send_mock: MagicMock,
        enqueue_job_mock: MagicMock,
    ) -> None:
        create_subscription_update_order_mock = mocker.patch.object(
            subscription_service,
            "_create_subscription_update_order",
            new_callable=AsyncMock,
        )

        subscription = await create_trialing_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update(
                session,
                ctx,
                subscription,
                update=SubscriptionUpdateBase(
                    product_id=new_product.id, trial_end="now"
                ),
            )

        assert updated.product == new_product
        assert updated.active

        create_subscription_update_order_mock.assert_awaited_once_with(
            session,
            updated,
            OrderBillingReasonInternal.subscription_cycle_after_trial,
            cutoff=updated.current_period_start,
            period_start=ANY,
        )
        assert not any(
            call.args and call.args[0] == "order.create_subscription_order"
            for call in enqueue_job_mock.call_args_list
        )

        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            organization,
            updated,
        )

    async def test_combined_update_no_trial_product_trial_end_keeps_trialing(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        enqueue_job_mock: MagicMock,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )
        current_period_start = subscription.current_period_start
        trial_end = subscription.trial_end
        assert trial_end is not None

        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update(
                session,
                ctx,
                subscription,
                update=SubscriptionUpdateBase(
                    product_id=new_product.id, trial_end=trial_end
                ),
            )

        assert updated.product == new_product
        assert updated.status == SubscriptionStatus.trialing
        assert updated.trial_end == trial_end
        assert updated.current_period_start == current_period_start
        assert updated.current_period_end == trial_end
        assert not any(
            call.args and call.args[0] == "order.create_subscription_order"
            for call in enqueue_job_mock.call_args_list
        )

    async def test_combined_update_trial_product_trial_end_overrides_product_trial(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )
        assert subscription.trial_end is not None
        trial_end = subscription.trial_end + timedelta(days=10)

        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            trial_interval=TrialInterval.day,
            trial_interval_count=14,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update(
                session,
                ctx,
                subscription,
                update=SubscriptionUpdateBase(
                    product_id=new_product.id, trial_end=trial_end
                ),
            )

        assert updated.product == new_product
        assert updated.status == SubscriptionStatus.trialing
        assert updated.trial_end == trial_end
        assert updated.current_period_end == trial_end

    async def test_product_and_discount_update_with_discount_for_new_product(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        webhook_service_send_mock: MagicMock,
    ) -> None:
        # Create a discount that is only applicable to a new product
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )
        discount_for_new_product = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=5_000,
            duration=DiscountDuration.once,
            organization=organization,
            code="DISCOUNT_FOR_NEW_PRODUCT",
            products=[new_product],
        )

        # Create a subscription with the original product (no discount)
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        # Update both product and discount in a single request
        # The discount should be validated against the new product, not the old one
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update(
                session,
                ctx,
                subscription,
                update=SubscriptionUpdateBase(
                    product_id=new_product.id,
                    discount_id=discount_for_new_product.id,
                ),
            )

        assert updated.product == new_product
        assert updated.discount == discount_for_new_product
        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            organization,
            updated,
        )

    @pytest.mark.parametrize(
        "trial_extension",
        [timedelta(0), timedelta(days=30)],
        ids=["unchanged_trial_end", "extended_trial"],
    )
    async def test_next_period_interval_change_with_trial_end_bills_one_full_period(
        self,
        trial_extension: timedelta,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        enqueue_job_mock: MagicMock,
        webhook_service_send_mock: MagicMock,
    ) -> None:
        mocker.patch.object(order_service, "trigger_payment", new_callable=AsyncMock)
        payment_method = await create_payment_method(save_fixture, customer=customer)
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.payment_method = payment_method
        await save_fixture(subscription)

        assert subscription.trial_end is not None
        trial_end = subscription.trial_end + trial_extension
        yearly_price = 10_000
        yearly_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
            prices=[(yearly_price, "usd")],
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update(
                session,
                ctx,
                subscription,
                update=SubscriptionUpdateBase(
                    product_id=yearly_product.id,
                    proration_behavior=SubscriptionProrationBehavior.next_period,
                    trial_end=trial_end,
                ),
            )

        assert updated.status == SubscriptionStatus.trialing
        assert updated.product == product
        assert updated.trial_end == trial_end
        assert updated.current_period_end == trial_end

        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        pending_update = (
            await subscription_update_repository.get_unapplied_by_subscription_id(
                updated.id
            )
        )
        expected_period_end = SubscriptionRecurringInterval.year.get_next_period(
            trial_end, trial_end.day, 1
        )
        assert pending_update is not None
        assert pending_update.applies_at == trial_end
        assert pending_update.new_cycle_start == trial_end
        assert pending_update.new_cycle_end == expected_period_end

        with time_machine.travel(trial_end, tick=False):
            async with SubscriptionUpdateContext(
                session, updated, subscription_service
            ) as ctx:
                cycled = await subscription_service.cycle(
                    session, ctx, updated, payment_mode=PaymentMode.sync
                )
            # A zero-length period is already due, so the scheduler fires again.
            if cycled.current_period_end <= utc_now():
                async with SubscriptionUpdateContext(
                    session, cycled, subscription_service
                ) as ctx:
                    cycled = await subscription_service.cycle(
                        session, ctx, cycled, payment_mode=PaymentMode.sync
                    )

        assert cycled.status == SubscriptionStatus.active
        assert cycled.product == yearly_product
        assert cycled.pending_update is None
        assert cycled.current_period_start == trial_end
        assert cycled.current_period_end == expected_period_end

        order_repository = OrderRepository.from_session(session)
        orders = await order_repository.get_all_by_subscription(cycled.id)
        assert len(orders) == 1
        order = orders[0]
        assert (
            order.billing_reason
            == OrderBillingReasonInternal.subscription_cycle_after_trial
        )
        assert order.subtotal_amount == yearly_price
        assert len(order.items) == 1
        item = order.items[0]
        assert item.start_timestamp == trial_end
        assert item.end_timestamp == expected_period_end
        assert (
            f"From {format_date(trial_end.date(), locale='en_US')} "
            f"to {format_date(expected_period_end.date(), locale='en_US')}"
        ) in item.label
        assert not any(
            call.args and call.args[0] == "order.create_subscription_order"
            for call in enqueue_job_mock.call_args_list
        )
        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_cycled,
            organization,
            cycled,
        )


@pytest.mark.anyio
class TestUpdateProduct:
    async def test_email_subject_preserves_product_name(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
        product_second: Product,
        enqueue_email_mock: MagicMock,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        product_second.name = "Pro {{Beta}}"
        await save_fixture(product_second)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=product_second.id,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )

        enqueue_email_mock.assert_called_once()
        assert enqueue_email_mock.call_args.kwargs["subject"] == (
            "Your subscription has changed to Pro {{Beta}}"
        )

    @pytest.mark.parametrize(
        ("proration_behavior", "expects_previous_product"),
        [
            (SubscriptionProrationBehavior.prorate, True),
            (SubscriptionProrationBehavior.next_period, False),
        ],
    )
    async def test_updated_webhook_previous_product(
        self,
        proration_behavior: SubscriptionProrationBehavior,
        expects_previous_product: bool,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        webhook_service_send_mock: MagicMock,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=new_product.id,
                proration_behavior=proration_behavior,
            )

        [updated_call] = [
            call
            for call in webhook_service_send_mock.call_args_list
            if call.args[2] == WebhookEventType.subscription_updated
        ]
        if expects_previous_product:
            assert updated_call.kwargs == {"previous_product_name": product.name}
        else:
            assert updated_call.kwargs == {}

    async def test_catalog_migration(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        product_second: Product,
    ) -> None:
        catalog = Catalog(
            organization=organization,
            version_hash="b" * 64,
            status=CatalogStatus.live,
            published_at=utc_now(),
        )
        await save_fixture(catalog)
        migration = CatalogMigration(organization=organization, catalog=catalog)
        await save_fixture(migration)
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=new_product.id,
                proration_behavior=SubscriptionProrationBehavior.next_period,
                catalog_migration=migration,
            )
        assert subscription.pending_update is not None
        assert subscription.pending_update.catalog_migration_id == migration.id

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=product_second.id,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        assert subscription.pending_update is not None
        assert subscription.pending_update.product == product_second
        assert subscription.pending_update.catalog_migration_id is None

    async def test_not_current_product(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        old_version = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )
        old_version.is_current = False
        await save_fixture(old_version)

        with pytest.raises(PolarRequestValidationError) as error:
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_product(
                    session, ctx, subscription, product_id=old_version.id
                )

        assert error.value.errors()[0]["msg"] == (
            "Product is no longer sold. Use the current version."
        )

    @time_machine.travel("2026-06-15T00:00:00Z", tick=False)
    async def test_meter_clock_contains_now_when_period_started_in_past(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
            meter_interval=SubscriptionRecurringInterval.month,
        )
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
            meter_interval=SubscriptionRecurringInterval.month,
        )
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            current_period_start=datetime(2026, 1, 1, tzinfo=UTC),
            current_period_end=datetime(2027, 1, 1, tzinfo=UTC),
        )
        subscription.initialize_meter_period(
            subscription.current_period_start, containing=utc_now()
        )
        await save_fixture(subscription)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=new_product.id,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )

        assert updated.current_period_start == datetime(2026, 1, 1, tzinfo=UTC)
        assert updated.current_meter_period_start == datetime(2026, 6, 1, tzinfo=UTC)
        assert updated.current_meter_period_end == datetime(2026, 7, 1, tzinfo=UTC)
        subscription_service.check_meter_cycle_lag(updated)

    @pytest.mark.parametrize(
        "proration_behavior",
        [
            SubscriptionProrationBehavior.invoice,
            SubscriptionProrationBehavior.prorate,
        ],
    )
    async def test_immediate_change_records_applied_update(
        self,
        proration_behavior: SubscriptionProrationBehavior,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        mocker: MockerFixture,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )
        enqueue_benefits_grants_mock = mocker.patch.object(
            subscription_service, "enqueue_benefits_grants"
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=new_product.id,
                proration_behavior=proration_behavior,
            )

        plan_change = await SubscriptionUpdateRepository.from_session(
            session
        ).get_by_id(enqueue_benefits_grants_mock.call_args.kwargs["plan_change_id"])
        assert plan_change is not None
        assert plan_change.applied_at is not None
        assert plan_change.product_id == new_product.id

    async def test_trial_to_equal_trial_succeeds(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture,
            product=product,
            customer=customer,
            trial_interval=TrialInterval.month,
            trial_interval_count=1,
        )
        original_trial_end = subscription.trial_end

        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            trial_interval=TrialInterval.month,
            trial_interval_count=1,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_product(
                session, ctx, subscription, product_id=new_product.id
            )

        assert updated.product == new_product
        assert updated.status == SubscriptionStatus.trialing
        assert updated.trial_end == original_trial_end
        assert updated.current_period_end == original_trial_end

    async def test_trial_to_longer_trial_extends(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture,
            product=product,
            customer=customer,
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
        )
        trial_start = subscription.trial_start
        assert trial_start is not None

        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            trial_interval=TrialInterval.day,
            trial_interval_count=14,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_product(
                session, ctx, subscription, product_id=new_product.id
            )

        expected_trial_end = TrialInterval.day.get_end(trial_start, 14)
        assert updated.product == new_product
        assert updated.status == SubscriptionStatus.trialing
        assert updated.trial_end == expected_trial_end
        assert updated.current_period_end == expected_trial_end

    async def test_trial_to_shorter_trial_with_remaining_time_succeeds(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        trial_creation_time = datetime(2025, 1, 1, 12, 0, 0, tzinfo=UTC)
        with time_machine.travel(trial_creation_time, tick=False):
            subscription = await create_trialing_subscription(
                save_fixture,
                product=product,
                customer=customer,
                trial_interval=TrialInterval.day,
                trial_interval_count=30,
            )
        trial_start = subscription.trial_start
        assert trial_start is not None

        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
        )

        with time_machine.travel(trial_creation_time + timedelta(days=1), tick=False):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                updated = await subscription_service.update_product(
                    session, ctx, subscription, product_id=new_product.id
                )

        expected_trial_end = TrialInterval.day.get_end(trial_start, 7)
        assert updated.product == new_product
        assert updated.status == SubscriptionStatus.trialing
        assert updated.trial_end == expected_trial_end
        assert updated.current_period_end == expected_trial_end

    async def test_trial_to_shorter_trial_already_elapsed_ends_trial(
        self,
        enqueue_job_mock: MagicMock,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        trial_creation_time = datetime(2025, 1, 1, 12, 0, 0, tzinfo=UTC)
        with time_machine.travel(trial_creation_time, tick=False):
            subscription = await create_trialing_subscription(
                save_fixture,
                product=product,
                customer=customer,
                trial_interval=TrialInterval.day,
                trial_interval_count=30,
            )

        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
        )

        change_time = trial_creation_time + timedelta(days=10)
        with time_machine.travel(change_time, tick=False):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                updated = await subscription_service.update_product(
                    session, ctx, subscription, product_id=new_product.id
                )

        assert updated.product == new_product
        assert updated.status == SubscriptionStatus.active
        assert updated.trial_end == change_time
        enqueue_job_mock.assert_any_call(
            "order.create_subscription_order",
            updated.id,
            OrderBillingReasonInternal.subscription_cycle_after_trial,
            cutoff=ANY,
            period_start=ANY,
        )

    async def test_trial_to_no_trial_product_ends_trial(
        self,
        enqueue_job_mock: MagicMock,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture,
            product=product,
            customer=customer,
            trial_interval=TrialInterval.month,
            trial_interval_count=1,
        )

        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_product(
                session, ctx, subscription, product_id=new_product.id
            )

        assert updated.product == new_product
        assert updated.status == SubscriptionStatus.active
        enqueue_job_mock.assert_any_call(
            "order.create_subscription_order",
            updated.id,
            OrderBillingReasonInternal.subscription_cycle_after_trial,
            cutoff=ANY,
            period_start=ANY,
        )

    async def test_trial_product_change_skips_proration_billing(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        create_subscription_update_order_mock = mocker.patch.object(
            subscription_service, "_create_subscription_update_order", new=AsyncMock()
        )

        subscription = await create_trialing_subscription(
            save_fixture,
            product=product,
            customer=customer,
            trial_interval=TrialInterval.month,
            trial_interval_count=1,
        )

        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            trial_interval=TrialInterval.month,
            trial_interval_count=2,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=new_product.id,
                proration_behavior=SubscriptionProrationBehavior.invoice,
            )

        create_subscription_update_order_mock.assert_not_called()

        billing_entry_repository = BillingEntryRepository.from_session(session)
        billing_entries = await billing_entry_repository.get_pending_by_subscription(
            subscription.id
        )
        proration_entries = [
            entry
            for entry in billing_entries
            if entry.type == BillingEntryType.proration
        ]
        assert proration_entries == []

    async def test_meters(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        meter: Meter,
        product_recurring_fixed_and_metered: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product_recurring_fixed_and_metered, customer=customer
        )
        assert len(subscription.meters) == 1
        subscription_meter = subscription.meters[0]
        assert subscription_meter.meter == meter
        assert subscription_meter.subscription == subscription

        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            # Same meter, but the price comes after the fixed price
            # It's important to test that the order of prices does not matter
            prices=[(3000, "usd"), (meter, Decimal(50), None, "usd")],
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=new_product.id,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        assert updated_subscription.product == new_product
        assert len(updated_subscription.meters) == 1
        updated_subscription_meter = updated_subscription.meters[0]
        assert updated_subscription_meter.meter == meter
        assert updated_subscription_meter.subscription == updated_subscription

    async def test_meters_remove_multiple(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        """Removing 2+ meters at once must drop every removed SubscriptionMeter.

        Regression test for a modify-list-while-iterating bug in
        ``Subscription.update_meters``: the old loop removed items from the
        list it was iterating, which shifts indices and skips every other
        removed element, leaving orphaned ``SubscriptionMeter`` rows attached
        to the subscription.
        """
        meter_a = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Meter A",
            filter=Filter(conjunction=FilterConjunction.and_, clauses=[]),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        meter_b = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Meter B",
            filter=Filter(conjunction=FilterConjunction.and_, clauses=[]),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        meter_c = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Meter C",
            filter=Filter(conjunction=FilterConjunction.and_, clauses=[]),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )

        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                (meter_a, Decimal(100), None, "usd"),
                (meter_b, Decimal(50), None, "usd"),
                (meter_c, Decimal(25), None, "usd"),
            ],
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        assert {sm.meter for sm in subscription.meters} == {
            meter_a,
            meter_b,
            meter_c,
        }

        # New product drops all three meters (fixed-only).
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(3000, "usd")],
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=new_product.id,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        assert updated_subscription.product == new_product
        assert updated_subscription.meters == []

    async def test_meters_remove_subset_of_multiple(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        """When only some meters are removed, every removed one is dropped and
        every kept one is retained (no skipping from in-place removal).

        Keeps only the *last* meter so the kept meter is preceded by removed
        meters: with the old ``list.remove()``-while-iterating loop, the
        element immediately after a removed one is skipped, leaving an
        orphaned ``SubscriptionMeter`` for a meter that should have been
        removed.
        """
        meter_a = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Meter A",
            filter=Filter(conjunction=FilterConjunction.and_, clauses=[]),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        meter_b = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Meter B",
            filter=Filter(conjunction=FilterConjunction.and_, clauses=[]),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        meter_c = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Meter C",
            filter=Filter(conjunction=FilterConjunction.and_, clauses=[]),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )

        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                (meter_a, Decimal(100), None, "usd"),
                (meter_b, Decimal(50), None, "usd"),
                (meter_c, Decimal(25), None, "usd"),
            ],
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        assert len(subscription.meters) == 3

        # New product keeps only meter_c; drops meter_a and meter_b.
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter_c, Decimal(25), None, "usd")],
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=new_product.id,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        assert updated_subscription.product == new_product
        assert len(updated_subscription.meters) == 1
        assert updated_subscription.meters[0].meter == meter_c

    async def test_update_to_metered_only_product(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        meter: Meter,
        product: Product,  # This is a product with fixed pricing
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Create a subscription with the initial product (which has fixed prices)
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        await save_fixture(subscription)

        # Create a new product that only has metered prices (no static/fixed prices)
        metered_only_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(100), None, "usd")],
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=metered_only_product.id,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )

        assert updated_subscription.product == metered_only_product

    async def test_seat_to_seat_product_change_invoice(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        enqueue_job_mock: MagicMock,
        organization: Organization,
        customer: Customer,
    ) -> None:
        create_subscription_update_order_mock = mocker.patch.object(
            subscription_service, "_create_subscription_update_order", new=AsyncMock()
        )

        old_seat_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        new_seat_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 2000, "usd")],
        )

        subscription = await create_subscription_with_seats(
            save_fixture,
            product=old_seat_product,
            customer=customer,
            seats=3,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=new_seat_product.id,
                proration_behavior=SubscriptionProrationBehavior.invoice,
            )

        assert updated_subscription.product == new_seat_product
        create_subscription_update_order_mock.assert_called_once()

    async def test_seat_to_seat_product_change_resyncs_claimed_seat_benefits(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        mocker.patch.object(
            subscription_service, "_create_subscription_update_order", new=AsyncMock()
        )

        old_seat_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        new_seat_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 2000, "usd")],
        )

        subscription = await create_subscription_with_seats(
            save_fixture,
            product=old_seat_product,
            customer=customer,
            seats=3,
        )

        seat_holder = await create_customer(
            save_fixture, organization=organization, email="member@test.com"
        )
        await create_customer_seat(
            save_fixture,
            subscription=subscription,
            customer=seat_holder,
            status=SeatStatus.claimed,
            claimed_at=utc_now(),
        )
        # Pending and revoked seats should be ignored
        await create_customer_seat(save_fixture, subscription=subscription)
        await create_customer_seat(
            save_fixture,
            subscription=subscription,
            status=SeatStatus.revoked,
            revoked_at=utc_now(),
        )

        enqueue_job_mock = mocker.patch("polar.customer_seat.service.enqueue_job")

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=new_seat_product.id,
                proration_behavior=SubscriptionProrationBehavior.invoice,
            )

        benefit_grant_calls = [
            c
            for c in enqueue_job_mock.call_args_list
            if c.args and c.args[0] == "benefit.enqueue_benefits_grants"
        ]
        assert len(benefit_grant_calls) == 1
        call_kwargs = benefit_grant_calls[0].kwargs
        assert call_kwargs["task"] == "grant"
        assert call_kwargs["customer_id"] == seat_holder.id
        plan_change = await SubscriptionUpdateRepository.from_session(
            session
        ).get_by_id(call_kwargs["plan_change_id"])
        assert plan_change is not None
        assert plan_change.product_id == new_seat_product.id
        assert call_kwargs["product_id"] == new_seat_product.id
        assert call_kwargs["subscription_id"] == subscription.id

    @pytest.mark.parametrize(
        "proration_behavior",
        [
            SubscriptionProrationBehavior.invoice,
            SubscriptionProrationBehavior.next_period,
        ],
    )
    async def test_seat_to_seat_rejects_below_target_minimum(
        self,
        proration_behavior: SubscriptionProrationBehavior,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        old_seat_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        new_seat_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[],
        )
        new_seat_price = ProductPriceSeatUnit(
            price_currency=PresentmentCurrency.usd,
            seat_tiers={
                "tiers": [
                    {"min_seats": 5, "max_seats": None, "price_per_seat": 2000},
                ],
            },
            product=new_seat_product,
        )
        await save_fixture(new_seat_price)
        new_seat_product.prices.append(new_seat_price)
        await save_fixture(new_seat_product)

        subscription = await create_subscription_with_seats(
            save_fixture, product=old_seat_product, customer=customer, seats=3
        )

        with pytest.raises(BelowMinimumSeats) as exc_info:
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_product(
                    session,
                    ctx,
                    subscription,
                    product_id=new_seat_product.id,
                    proration_behavior=proration_behavior,
                )

        assert exc_info.value.minimum_seats == 5
        assert exc_info.value.requested_seats == 3
        assert exc_info.value.errors()[0]["loc"] == ("body", "product_id")
        assert subscription.seats == 3

    @pytest.mark.parametrize(
        "proration_behavior",
        [
            SubscriptionProrationBehavior.invoice,
            SubscriptionProrationBehavior.next_period,
        ],
    )
    async def test_seat_to_seat_rejects_above_target_maximum(
        self,
        proration_behavior: SubscriptionProrationBehavior,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        old_seat_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        new_seat_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[],
        )
        new_seat_price = ProductPriceSeatUnit(
            price_currency=PresentmentCurrency.usd,
            seat_tiers={
                "tiers": [
                    {"min_seats": 1, "max_seats": 10, "price_per_seat": 1000},
                ],
            },
            product=new_seat_product,
        )
        await save_fixture(new_seat_price)
        new_seat_product.prices.append(new_seat_price)
        await save_fixture(new_seat_product)

        subscription = await create_subscription_with_seats(
            save_fixture, product=old_seat_product, customer=customer, seats=50
        )

        with pytest.raises(AboveMaximumSeats) as exc_info:
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_product(
                    session,
                    ctx,
                    subscription,
                    product_id=new_seat_product.id,
                    proration_behavior=proration_behavior,
                )

        assert exc_info.value.maximum_seats == 10
        assert exc_info.value.requested_seats == 50
        assert exc_info.value.errors()[0]["loc"] == ("body", "product_id")
        assert subscription.seats == 50

    async def test_seat_to_seat_in_bounds_next_period_defers(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        mocker.patch.object(
            subscription_service,
            "_create_subscription_update_order",
            new=AsyncMock(),
        )
        old_seat_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        new_seat_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 2000, "usd")],
        )

        subscription = await create_subscription_with_seats(
            save_fixture, product=old_seat_product, customer=customer, seats=3
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=new_seat_product.id,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )

        assert updated.pending_update is not None
        assert updated.seats == 3

    async def test_unavailable_currency(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        product_recurring_multiple_currencies: Product,
        customer: Customer,
        organization: Organization,
        webhook_service_send_mock: MagicMock,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product_recurring_multiple_currencies,
            customer=customer,
            currency="eur",
        )
        assert len(subscription.prices) == 1

        with pytest.raises(PolarRequestValidationError):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_product(
                    session,
                    ctx,
                    subscription,
                    product_id=product.id,
                    proration_behavior=SubscriptionProrationBehavior.prorate,
                )

        webhook_service_send_mock.assert_not_called()

    async def test_available_currency(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        product_recurring_multiple_currencies: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product_recurring_multiple_currencies,
            customer=customer,
            currency="usd",
        )
        assert len(subscription.prices) == 1

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=product.id,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )

        assert updated_subscription.product == product
        assert len(updated_subscription.prices) == 1
        price = updated_subscription.prices[0]
        assert price.price_currency == "usd"

        events = await get_all_by_name(session, SystemEvent.subscription_updated)
        assert len(events) == 1
        event = events[0]
        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["product_id"] == str(product.id)
        assert (
            event.user_metadata["proration_behavior"]
            == SubscriptionProrationBehavior.prorate
        )
        assert event.customer_id == customer.id
        assert event.organization_id == customer.organization_id

    async def test_seat_based_to_fixed_not_allowed(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        seat_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 10000, "usd")],
        )
        fixed_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(20000, "usd")],
        )

        subscription = await create_subscription_with_seats(
            save_fixture,
            product=seat_product,
            customer=customer,
            seats=2,
        )

        with pytest.raises(PolarRequestValidationError):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_product(
                    session,
                    ctx,
                    subscription,
                    product_id=fixed_product.id,
                )

    async def test_yearly_subscription_on_monthly_product_resets_cycle(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        mocker.patch.object(
            subscription_service, "_create_subscription_update_order", new=AsyncMock()
        )

        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(1000, "usd")],
        )
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(2000, "usd")],
        )

        current_period_start = utc_now()
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            current_period_start=current_period_start,
            current_period_end=current_period_start + timedelta(days=365),
        )
        subscription.recurring_interval = SubscriptionRecurringInterval.year
        await save_fixture(subscription)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=new_product.id,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )

        assert updated_subscription.recurring_interval == (
            SubscriptionRecurringInterval.month
        )
        assert updated_subscription.current_period_end is not None
        assert updated_subscription.current_period_end < (
            current_period_start + timedelta(days=32)
        )

    async def test_next_period_behavior_new_update(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        product_recurring_multiple_currencies: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product_recurring_multiple_currencies,
            customer=customer,
            currency="usd",
        )
        assert len(subscription.prices) == 1

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=product.id,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )

        assert updated_subscription.product == product_recurring_multiple_currencies

        events = await get_all_by_name(session, SystemEvent.subscription_updated)
        assert len(events) == 1
        event = events[0]
        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["product_id"] == str(product.id)
        assert (
            event.user_metadata["proration_behavior"]
            == SubscriptionProrationBehavior.next_period
        )
        assert event.customer_id == customer.id
        assert event.organization_id == customer.organization_id

        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        subscription_update = (
            await subscription_update_repository.get_unapplied_by_subscription_id(
                subscription.id
            )
        )
        assert subscription_update is not None
        assert subscription_update.product_id == product.id
        assert subscription_update.applied_at is None
        assert subscription_update.applies_at == subscription.current_period_end

    async def test_next_period_behavior_existing_update(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        product_recurring_multiple_currencies: Product,
        product_second: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product_recurring_multiple_currencies,
            customer=customer,
            currency="usd",
        )
        assert len(subscription.prices) == 1

        subscription_update, _ = generate_subscription_update(
            subscription, SubscriptionProrationBehavior.prorate, product=product
        )
        await save_fixture(subscription_update)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=product_second.id,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )

        assert updated_subscription.product == product_recurring_multiple_currencies

        events = await get_all_by_name(session, SystemEvent.subscription_updated)
        assert len(events) == 1
        event = events[0]
        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["product_id"] == str(product_second.id)
        assert (
            event.user_metadata["proration_behavior"]
            == SubscriptionProrationBehavior.next_period
        )
        assert event.customer_id == customer.id
        assert event.organization_id == customer.organization_id

        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        updated_subscription_update = (
            await subscription_update_repository.get_unapplied_by_subscription_id(
                subscription.id
            )
        )
        assert updated_subscription_update is not None
        assert updated_subscription_update.id == subscription_update.id
        assert updated_subscription_update.applied_at is None
        assert updated_subscription_update.product_id == product_second.id
        assert subscription_update.applies_at == subscription.current_period_end

    async def test_proration_behavior_deletes_existing_update(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        product_recurring_multiple_currencies: Product,
        product_second: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product_recurring_multiple_currencies,
            customer=customer,
            currency="usd",
        )
        assert len(subscription.prices) == 1

        subscription_update, _ = generate_subscription_update(
            subscription, SubscriptionProrationBehavior.prorate, product=product
        )
        await save_fixture(subscription_update)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=product_second.id,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )

        assert updated_subscription.product == product_second

        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        updated_subscription_update = (
            await subscription_update_repository.get_unapplied_by_subscription_id(
                subscription.id
            )
        )
        assert updated_subscription_update is None

    async def test_next_period_behavior_changed_current_period_end(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        product_recurring_multiple_currencies: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        current_period_start = utc_now()
        # Period end different than the real one, simulates a manual change of the subscription period end
        current_period_end = current_period_start + timedelta(days=10)
        subscription = await create_active_subscription(
            save_fixture,
            product=product_recurring_multiple_currencies,
            customer=customer,
            currency="usd",
            current_period_start=current_period_start,
            current_period_end=current_period_end,
        )
        assert len(subscription.prices) == 1

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=product.id,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )

        assert updated_subscription.product == product_recurring_multiple_currencies

        events = await get_all_by_name(session, SystemEvent.subscription_updated)
        assert len(events) == 1
        event = events[0]
        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["product_id"] == str(product.id)
        assert (
            event.user_metadata["proration_behavior"]
            == SubscriptionProrationBehavior.next_period
        )
        assert event.customer_id == customer.id
        assert event.organization_id == customer.organization_id

        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        subscription_update = (
            await subscription_update_repository.get_unapplied_by_subscription_id(
                subscription.id
            )
        )
        assert subscription_update is not None
        assert subscription_update.product_id == product.id
        assert subscription_update.applied_at is None
        assert subscription_update.applies_at == subscription.current_period_end
        assert subscription_update.new_cycle_start == current_period_start
        assert subscription_update.new_cycle_end == current_period_end

    async def test_next_period_behavior_existing_seats_update(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # #11129: a scheduled seat change must merge with — not be
        # overwritten by — a subsequent scheduled product change.
        product_a = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1500, "usd")],
        )
        product_b = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 2500, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture, product=product_a, customer=customer, seats=5
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=8,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=product_b.id,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        await session.flush()

        repo = SubscriptionUpdateRepository.from_session(session)
        pending = await repo.get_unapplied_by_subscription_id(subscription.id)
        assert pending is not None
        assert pending.product_id == product_b.id
        assert pending.seats == 8

    @pytest.mark.parametrize(
        "status", [SubscriptionStatus.active, SubscriptionStatus.paused]
    )
    async def test_non_seat_to_seat_upgrade_succeeds(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        status: SubscriptionStatus,
    ) -> None:
        mocker.patch.object(
            subscription_service, "_create_subscription_update_order", new=AsyncMock()
        )
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=status,
            started_at=utc_now(),
        )

        seat_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[],
        )
        seat_price = ProductPriceSeatUnit(
            price_currency=PresentmentCurrency.usd,
            seat_tiers={
                "tiers": [
                    {"min_seats": 1, "max_seats": None, "price_per_seat": 1500},
                ]
            },
            product=seat_product,
        )
        await save_fixture(seat_price)
        seat_product.prices.append(seat_price)
        await save_fixture(seat_product)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=seat_product.id,
                proration_behavior=SubscriptionProrationBehavior.invoice,
            )

        assert updated.product == seat_product
        assert updated.seats == 1

        seat_repository = CustomerSeatRepository.from_session(session)
        seats = await seat_repository.list_by_subscription_id(updated.id)
        if status == SubscriptionStatus.paused:
            assert not seats
            async with SubscriptionUpdateContext(
                session, updated, subscription_service
            ) as ctx:
                updated = await subscription_service.resume(session, ctx, updated)
            await seat_service.assign_seat(
                session, updated, customer_id=customer.id, immediate_claim=True
            )
            seats = await seat_repository.list_by_subscription_id(updated.id)
        claimed = [s for s in seats if s.status == SeatStatus.claimed]
        assert len(claimed) == 1
        assert claimed[0].customer_id == customer.id

    async def test_non_seat_to_seat_upgrade_promotes_customer_to_team(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        mocker.patch.object(
            subscription_service, "_create_subscription_update_order", new=AsyncMock()
        )
        customer.type = CustomerType.individual
        await save_fixture(customer)

        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        seat_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1500, "usd")],
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=seat_product.id,
                proration_behavior=SubscriptionProrationBehavior.invoice,
            )

        await session.refresh(updated.customer)
        assert updated.customer.type == CustomerType.team

    async def test_non_seat_to_seat_upgrade_generates_seat_debit_proration(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        mocker.patch.object(
            subscription_service, "_create_subscription_update_order", new=AsyncMock()
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        seat_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 2000, "usd")],
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=seat_product.id,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )

        billing_entry_repository = BillingEntryRepository.from_session(session)
        entries = await billing_entry_repository.get_pending_by_subscription(updated.id)
        seat_price_id = next(
            spp.product_price_id
            for spp in updated.subscription_product_prices
            if spp.product_price.amount_type == ProductPriceAmountType.seat_based
        )
        seat_debits = [
            e
            for e in entries
            if e.product_price_id == seat_price_id
            and e.direction == BillingEntryDirection.debit
            and e.type == BillingEntryType.proration
        ]
        assert len(seat_debits) == 1
        assert seat_debits[0].amount is not None
        assert seat_debits[0].amount > 0

    async def test_non_seat_to_seat_upgrade_rejects_next_period(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        seat_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1500, "usd")],
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_product(
                    session,
                    ctx,
                    subscription,
                    product_id=seat_product.id,
                    proration_behavior=SubscriptionProrationBehavior.next_period,
                )

        errors = exc_info.value.errors()
        assert any(
            error["loc"] == ("body", "proration_behavior")
            and "next_period" in error["msg"]
            for error in errors
        )

    async def test_payment_failure_propagates_and_reverts_product(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        # The benefit grant job is enqueued before the synchronous payment runs, so
        # nothing may swallow `PaymentFailed` here: `get_db_session` only discards the
        # buffered job when the exception reaches the request boundary. Catching it and
        # returning normally would flush a grant for a product change that never applied.
        mocker.patch.object(
            subscription_service,
            "_create_subscription_update_order",
            side_effect=PaymentFailed(PaymentFailedReason.card_error),
        )

        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(5000, "usd")],
        )

        nested = await session.begin_nested()

        with pytest.raises(PaymentFailed):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_product(
                    session,
                    ctx,
                    subscription,
                    product_id=new_product.id,
                    proration_behavior=SubscriptionProrationBehavior.invoice,
                )

        await nested.rollback()
        await session.refresh(subscription)
        assert subscription.product_id == product.id


@pytest.mark.anyio
class TestUpdateDiscount:
    async def test_not_existing_discount(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        locker: Locker,
        product: Product,
        customer: Customer,
        discount_percentage_50: Discount,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            discount=discount_percentage_50,
        )

        with pytest.raises(PolarRequestValidationError):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_discount(
                    session, ctx, subscription, discount=uuid.uuid4()
                )

    async def test_same_discount(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        customer: Customer,
        discount_percentage_50: Discount,
        discount_percentage_100: Discount,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            discount=discount_percentage_50,
        )

        with pytest.raises(PolarRequestValidationError):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_discount(
                    session, ctx, subscription, discount=discount_percentage_50.id
                )

    async def test_valid_unset(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        customer: Customer,
        discount_percentage_50: Discount,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            discount=discount_percentage_50,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            subscription = await subscription_service.update_discount(
                session, ctx, subscription, discount="unset"
            )

        assert subscription.discount is None

        events = await get_all_by_name(session, SystemEvent.subscription_updated)
        assert len(events) == 1
        event = events[0]
        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["discount_id"] is None
        assert event.customer_id == customer.id
        assert event.organization_id == customer.organization_id

    async def test_valid_added(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        customer: Customer,
        discount_percentage_50: Discount,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            subscription = await subscription_service.update_discount(
                session, ctx, subscription, discount=discount_percentage_50.id
            )

        assert subscription.discount == discount_percentage_50

        events = await get_all_by_name(session, SystemEvent.subscription_updated)
        assert len(events) == 1
        event = events[0]
        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["discount_id"] == str(discount_percentage_50.id)
        assert event.customer_id == customer.id
        assert event.organization_id == customer.organization_id

    async def test_valid_modified(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        customer: Customer,
        discount_percentage_50: Discount,
        discount_percentage_100: Discount,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            discount=discount_percentage_50,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            subscription = await subscription_service.update_discount(
                session, ctx, subscription, discount=discount_percentage_100.id
            )

        assert subscription.discount == discount_percentage_100

        events = await get_all_by_name(session, SystemEvent.subscription_updated)
        assert len(events) == 1
        event = events[0]
        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["discount_id"] == str(discount_percentage_100.id)
        assert event.customer_id == customer.id
        assert event.organization_id == customer.organization_id

    async def test_fixed_discount_incompatible_currency(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        discount = await create_discount(
            save_fixture,
            type=DiscountType.fixed,
            amounts={"eur": 1000},
            duration=DiscountDuration.once,
            organization=organization,
        )

        with pytest.raises(PolarRequestValidationError):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_discount(
                    session, ctx, subscription, discount=discount.id
                )


@pytest.mark.anyio
class TestUpdateTrial:
    async def test_trialing_subscription_ending_now_with_renewals_disabled(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        organization.capabilities = {
            **organization.capabilities,
            "subscription_renewals": False,
        }
        await save_fixture(organization)
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )
        original_trial_end = subscription.trial_end
        original_period_end = subscription.current_period_end

        with pytest.raises(PaymentNotReady):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_trial(
                    session, ctx, subscription, trial_end="now"
                )

        assert subscription.status == SubscriptionStatus.trialing
        assert subscription.trial_end == original_trial_end
        assert subscription.current_period_end == original_period_end

    async def test_trialing_subscription_ending_now_payment_failure_preserves_trial(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        product: Product,
        customer: Customer,
        webhook_service_send_mock: AsyncMock,
    ) -> None:
        mocker.patch.object(
            subscription_service,
            "_create_subscription_update_order",
            side_effect=PaymentFailed(PaymentFailedReason.card_error),
        )
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )
        original_trial_end = subscription.trial_end
        original_period_end = subscription.current_period_end

        nested = await session.begin_nested()

        with pytest.raises(PaymentFailed):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_trial(
                    session, ctx, subscription, trial_end="now"
                )

        await nested.rollback()
        await session.refresh(subscription)
        assert subscription.status == SubscriptionStatus.trialing
        assert subscription.trial_end == original_trial_end
        assert subscription.current_period_end == original_period_end
        assert_webhook_not_sent(
            webhook_service_send_mock, WebhookEventType.subscription_cycled
        )

    async def test_trialing_subscription_ending_now(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        payment_method = await create_payment_method(save_fixture, customer=customer)
        subscription = await create_trialing_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        subscription.payment_method = payment_method
        await save_fixture(subscription)
        trigger_payment_mock = mocker.patch.object(
            order_service, "trigger_payment", new_callable=AsyncMock
        )

        assert subscription.trial_end is not None
        original_trial_end = subscription.trial_end

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.update_trial(
                session, ctx, subscription, trial_end="now"
            )

        assert updated_subscription.status == SubscriptionStatus.active
        assert updated_subscription.trial_end is not None
        assert (
            updated_subscription.trial_end == updated_subscription.current_period_start
        )
        assert updated_subscription.trial_end < original_trial_end
        await assert_order_exists(session, subscription)
        trigger_payment_mock.assert_awaited_once()

    async def test_trialing_subscription_extending(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        subscription_hooks: Hooks,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )

        assert subscription.trial_end is not None
        original_trial_end = subscription.trial_end

        new_trial_end = original_trial_end + timedelta(days=30)

        reset_hooks(subscription_hooks)
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.update_trial(
                session, ctx, subscription, trial_end=new_trial_end
            )

        assert updated_subscription.status == SubscriptionStatus.trialing
        assert updated_subscription.current_period_end == new_trial_end
        assert updated_subscription.trial_end == new_trial_end
        assert updated_subscription.trial_end is not None
        assert updated_subscription.trial_end > original_trial_end

        # Verify that the webhook was triggered
        assert_hooks_called_once(subscription_hooks, {"updated"})

        events = await get_all_by_name(session, SystemEvent.subscription_updated)
        assert len(events) == 1
        event = events[0]
        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["trial_end"] == new_trial_end.isoformat()
        assert event.customer_id == customer.id
        assert event.organization_id == customer.organization_id

    async def test_active_subscription_ending_now_validation_error(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_trial(
                    session, ctx, subscription, trial_end="now"
                )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["type"] == "value_error"
        assert errors[0]["loc"] == ("body", "trial_end")
        assert "not currently trialing" in errors[0]["msg"]

    async def test_active_subscription_adding_trial(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        assert subscription.current_period_end is not None

        trial_end = subscription.current_period_end + timedelta(days=14)

        trial_added_at = datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC)
        with time_machine.travel(trial_added_at, tick=False):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                updated_subscription = await subscription_service.update_trial(
                    session, ctx, subscription, trial_end=trial_end
                )

        assert updated_subscription.status == SubscriptionStatus.trialing
        assert updated_subscription.trial_start == trial_added_at
        assert updated_subscription.trial_end == trial_end
        assert updated_subscription.current_period_end == trial_end
        assert updated_subscription.trialing

        events = await get_all_by_name(session, SystemEvent.subscription_updated)
        assert len(events) == 1
        event = events[0]
        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["trial_end"] == trial_end.isoformat()
        assert event.customer_id == customer.id
        assert event.organization_id == customer.organization_id

    async def test_active_subscription_adding_trial_before_current_period_end(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        assert subscription.current_period_end is not None
        trial_end_before_period = subscription.current_period_end - timedelta(days=1)

        with pytest.raises(PolarRequestValidationError) as exc_info:
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_trial(
                    session, ctx, subscription, trial_end=trial_end_before_period
                )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["type"] == "value_error"
        assert errors[0]["loc"] == ("body", "trial_end")
        assert "Trial end must be after the current period end" in errors[0]["msg"]

    async def test_seat_based_trialing_subscription_extending(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Trialing seat-based subscription
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.trialing,
            trial_start=utc_now(),
            trial_end=utc_now() + timedelta(days=14),
            seats=5,
        )

        original_trial_end = subscription.trial_end
        assert original_trial_end is not None
        new_trial_end = original_trial_end + timedelta(days=30)

        # When: Extend trial
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.update_trial(
                session, ctx, subscription, trial_end=new_trial_end
            )

        # Then: Trial extended, seats preserved
        assert updated_subscription.status == SubscriptionStatus.trialing
        assert updated_subscription.trial_end == new_trial_end
        assert updated_subscription.current_period_end == new_trial_end
        assert updated_subscription.seats == 5
        assert updated_subscription.amount == 5000

    async def test_update_trial_end_now_with_pending_update_keeps_period_start_in_past(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        product: Product,
        product_second: Product,
        customer: Customer,
    ) -> None:
        mocker.patch.object(
            subscription_service,
            "_create_subscription_update_order",
            new_callable=AsyncMock,
        )
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )
        assert subscription.trial_end is not None
        original_trial_end = subscription.trial_end

        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.next_period,
            product=product_second,
        )
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        await save_fixture(subscription)

        assert subscription_update.new_cycle_end == original_trial_end

        time_before_update = utc_now()
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_trial(
                session, ctx, subscription, trial_end="now"
            )
        time_after_update = utc_now()

        assert subscription.current_period_start < original_trial_end
        assert time_before_update <= subscription.current_period_start
        assert subscription.current_period_start <= time_after_update

    async def test_update_trial_end_extended_with_pending_update_keeps_correct_period_start(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        product_second: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )
        assert subscription.trial_end is not None
        original_trial_end = subscription.trial_end
        new_trial_end = original_trial_end + timedelta(days=30)

        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.next_period,
            product=product_second,
        )
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        await save_fixture(subscription)

        assert subscription_update.new_cycle_end == original_trial_end

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_trial(
                session, ctx, subscription, trial_end=new_trial_end
            )

        assert subscription_update.applies_at == new_trial_end
        assert subscription_update.new_cycle_start is None
        assert subscription_update.new_cycle_end is None

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        assert updated_subscription.current_period_start == new_trial_end

    async def test_later_trial_extension_reschedules_pending_interval_change(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )
        assert subscription.trial_end is not None
        yearly_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
            prices=[(10_000, "usd")],
        )
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=yearly_product.id,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )

        new_trial_end = subscription.trial_end + timedelta(days=30)
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_trial(
                session, ctx, subscription, trial_end=new_trial_end
            )

        reloaded = await SubscriptionUpdateRepository.from_session(
            session
        ).get_unapplied_by_subscription_id(subscription.id)
        expected_period_end = SubscriptionRecurringInterval.year.get_next_period(
            new_trial_end, new_trial_end.day, 1
        )
        assert reloaded is not None
        assert reloaded.applies_at == new_trial_end
        assert reloaded.new_cycle_start == new_trial_end
        assert reloaded.new_cycle_end == expected_period_end
        assert subscription.current_period_end == new_trial_end


@pytest.mark.anyio
async def test_send_past_due_email(
    mocker: MockerFixture,
    save_fixture: SaveFixture,
    session: AsyncSession,
    product: Product,
    customer: Customer,
) -> None:
    subscription = await create_subscription(
        save_fixture,
        product=product,
        customer=customer,
        status=SubscriptionStatus.past_due,
        past_due_at=utc_now(),
    )

    await subscription_service.send_past_due_email(session, subscription)


@pytest.mark.anyio
async def test_renewal_reminder_for_team_contact_without_membership(
    enqueue_email_mock: MagicMock,
    save_fixture: SaveFixture,
    session: AsyncSession,
    product: Product,
    customer: Customer,
    organization: Organization,
) -> None:
    customer.type = CustomerType.team
    subscription = await create_active_subscription(
        save_fixture, product=product, customer=customer
    )

    await subscription_service.send_renewal_reminder_email(session, subscription)

    enqueue_email_mock.assert_called_once()
    assert enqueue_email_mock.call_args.kwargs["to_email_addr"] == customer.email
    email = enqueue_email_mock.call_args.args[0]
    assert email.props.url == organization.hosted_portal_url


@pytest.mark.anyio
async def test_send_renewal_reminder_email_formats_long_date(
    mocker: MockerFixture,
    save_fixture: SaveFixture,
    session: AsyncSession,
    product: Product,
    customer: Customer,
) -> None:
    subscription = await create_active_subscription(
        save_fixture, product=product, customer=customer
    )
    subscription.current_period_end = datetime(2026, 11, 7, tzinfo=UTC)
    await save_fixture(subscription)
    send_customer_email_mock = mocker.patch.object(
        subscription_service, "_send_customer_email"
    )

    await subscription_service.send_renewal_reminder_email(session, subscription)

    send_customer_email_mock.assert_called_once()
    assert send_customer_email_mock.call_args.kwargs["extra_context"] == {
        "renewal_date": "November 7, 2026"
    }
    assert (
        send_customer_email_mock.call_args.kwargs["deduplication_key"]
        == f"subscription_renewal_reminder:{subscription.id}:2026-11-07"
    )


@pytest.mark.anyio
async def test_send_renewal_reminder_email_mentions_stripe_migration(
    enqueue_email_mock: MagicMock,
    save_fixture: SaveFixture,
    session: AsyncSession,
    organization: Organization,
    product: Product,
    customer: Customer,
) -> None:
    subscription = await create_active_subscription(
        save_fixture, product=product, customer=customer
    )
    migration = await build_connected_migration(save_fixture, organization)
    await stage_subscription_record(
        save_fixture,
        migration,
        organization,
        subscription,
        cutover_status=MerchantMigrationCutoverStatus.moved,
    )

    await subscription_service.send_renewal_reminder_email(session, subscription)

    enqueue_email_mock.assert_called_once()
    email = enqueue_email_mock.call_args[0][0]
    assert isinstance(email, SubscriptionRenewalReminderEmail)
    assert email.props.previous_billing_provider == "Stripe"


@pytest.mark.anyio
async def test_send_trial_conversion_reminder_email_formats_long_date(
    mocker: MockerFixture,
    save_fixture: SaveFixture,
    session: AsyncSession,
    product: Product,
    customer: Customer,
) -> None:
    customer.billing_address = Address(country=CountryAlpha2("FR"))
    await save_fixture(customer)
    subscription = await create_trialing_subscription(
        save_fixture, product=product, customer=customer
    )
    subscription.trial_end = datetime(2026, 3, 17, tzinfo=UTC)
    subscription.payment_method = await create_payment_method(save_fixture, customer)
    await save_fixture(subscription)
    send_customer_email_mock = mocker.patch.object(
        subscription_service, "_send_customer_email"
    )

    await subscription_service.send_trial_conversion_reminder_email(
        session, subscription
    )

    send_customer_email_mock.assert_called_once()
    assert send_customer_email_mock.call_args.kwargs["extra_context"] == {
        "conversion_date": "March 17, 2026"
    }
    assert (
        send_customer_email_mock.call_args.kwargs["deduplication_key"]
        == f"subscription_trial_conversion_reminder:{subscription.id}:2026-03-17"
    )


@pytest.mark.anyio
class TestSendTrialConversionReminderEmail:
    async def test_without_payment_method(
        self,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        customer.billing_address = Address(country=CountryAlpha2("FR"))
        await save_fixture(customer)
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.trial_end = datetime(2026, 3, 17, tzinfo=UTC)
        await save_fixture(subscription)

        await subscription_service.send_trial_conversion_reminder_email(
            session, subscription
        )

        enqueue_email_mock.assert_called_once()
        email = enqueue_email_mock.call_args[0][0]
        assert isinstance(email, SubscriptionTrialPaymentMethodRequiredEmail)
        assert email.props.trial_end_date == "March 17, 2026"
        assert email.props.payment_method_required is True
        assert email.props.billing_address_required is False
        assert f"/{organization.slug}/portal?" in email.props.url
        kwargs = enqueue_email_mock.call_args.kwargs
        assert kwargs["subject"] == (
            f"Add a payment method to keep your {product.name} subscription"
        )
        assert kwargs["deduplication_key"] == (
            f"subscription_trial_conversion_reminder:{subscription.id}:2026-03-17"
        )

    @pytest.mark.parametrize(
        ("has_payment_method", "expected_subject"),
        [
            (True, "Complete your billing address to keep your {} subscription"),
            (False, "Add your billing details to keep your {} subscription"),
        ],
    )
    async def test_incomplete_billing_address(
        self,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        customer: Customer,
        has_payment_method: bool,
        expected_subject: str,
    ) -> None:
        customer.billing_address = Address(country=CountryAlpha2("US"), state="NY")
        await save_fixture(customer)
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )
        if has_payment_method:
            subscription.payment_method = await create_payment_method(
                save_fixture, customer
            )
            await save_fixture(subscription)

        await subscription_service.send_trial_conversion_reminder_email(
            session, subscription
        )

        enqueue_email_mock.assert_called_once()
        email = enqueue_email_mock.call_args[0][0]
        assert isinstance(email, SubscriptionTrialPaymentMethodRequiredEmail)
        assert email.props.payment_method_required is not has_payment_method
        assert email.props.billing_address_required is True
        assert enqueue_email_mock.call_args.kwargs["subject"] == (
            expected_subject.format(product.name)
        )

    async def test_with_subscription_payment_method(
        self,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        customer: Customer,
    ) -> None:
        customer.billing_address = Address(country=CountryAlpha2("FR"))
        await save_fixture(customer)
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.payment_method = await create_payment_method(
            save_fixture, customer
        )
        await save_fixture(subscription)

        await subscription_service.send_trial_conversion_reminder_email(
            session, subscription
        )

        enqueue_email_mock.assert_called_once()
        email = enqueue_email_mock.call_args[0][0]
        assert isinstance(email, SubscriptionTrialConversionReminderEmail)

    async def test_with_customer_default_payment_method(
        self,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        customer: Customer,
    ) -> None:
        customer.billing_address = Address(country=CountryAlpha2("FR"))
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )
        customer.default_payment_method = await create_payment_method(
            save_fixture, customer
        )
        await save_fixture(customer)

        await subscription_service.send_trial_conversion_reminder_email(
            session, subscription
        )

        enqueue_email_mock.assert_called_once()
        email = enqueue_email_mock.call_args[0][0]
        assert isinstance(email, SubscriptionTrialConversionReminderEmail)

    async def test_free_product(
        self,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product_recurring_free_price: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture, product=product_recurring_free_price, customer=customer
        )

        await subscription_service.send_trial_conversion_reminder_email(
            session, subscription
        )

        enqueue_email_mock.assert_not_called()

    async def test_free_after_trial(
        self,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=10_000,
            duration=DiscountDuration.forever,
            organization=organization,
        )
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer, discount=discount
        )

        await subscription_service.send_trial_conversion_reminder_email(
            session, subscription
        )

        enqueue_email_mock.assert_not_called()

    async def test_free_after_trial_with_payment_method(
        self,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=10_000,
            duration=DiscountDuration.forever,
            organization=organization,
        )
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer, discount=discount
        )
        subscription.payment_method = await create_payment_method(
            save_fixture, customer
        )
        await save_fixture(subscription)

        await subscription_service.send_trial_conversion_reminder_email(
            session, subscription
        )

        enqueue_email_mock.assert_not_called()

    async def test_metered_free_after_trial(
        self,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product_recurring_fixed_and_metered: Product,
        customer: Customer,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=10_000,
            duration=DiscountDuration.forever,
            organization=organization,
        )
        subscription = await create_trialing_subscription(
            save_fixture,
            product=product_recurring_fixed_and_metered,
            customer=customer,
            discount=discount,
        )

        await subscription_service.send_trial_conversion_reminder_email(
            session, subscription
        )

        enqueue_email_mock.assert_not_called()

    async def test_discount_expired_after_trial(
        self,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=10_000,
            duration=DiscountDuration.once,
            organization=organization,
        )
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer, discount=discount
        )
        subscription.discount_applied_at = subscription.trial_start
        await save_fixture(subscription)

        await subscription_service.send_trial_conversion_reminder_email(
            session, subscription
        )

        enqueue_email_mock.assert_called_once()
        email = enqueue_email_mock.call_args[0][0]
        assert isinstance(email, SubscriptionTrialPaymentMethodRequiredEmail)

    async def test_pay_what_you_want_at_zero(
        self,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        product_recurring_custom_price: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.subscription_product_prices = [
            SubscriptionProductPrice.from_price(
                product_recurring_custom_price.prices[0], amount=0
            )
        ]
        subscription.amount = 0
        await save_fixture(subscription)

        await subscription_service.send_trial_conversion_reminder_email(
            session, subscription
        )

        enqueue_email_mock.assert_not_called()

    async def test_seat_price_with_free_first_tier(
        self,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        product: Product,
        customer: Customer,
    ) -> None:
        customer.billing_address = Address(country=CountryAlpha2("FR"))
        await save_fixture(customer)
        seat_price = await create_product_price_seat_unit(
            save_fixture,
            product=product,
            tiers=[
                {"min_seats": 1, "max_seats": 1, "price_per_seat": 0},
                {"min_seats": 2, "max_seats": None, "price_per_seat": 1000},
            ],
        )
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.subscription_product_prices = [
            SubscriptionProductPrice.from_price(seat_price, seats=1)
        ]
        subscription.amount = 0
        await save_fixture(subscription)

        assert (
            await subscription_service.should_expire_trial(session, subscription)
            is True
        )

        await subscription_service.send_trial_conversion_reminder_email(
            session, subscription
        )

        enqueue_email_mock.assert_called_once()
        email = enqueue_email_mock.call_args[0][0]
        assert isinstance(email, SubscriptionTrialPaymentMethodRequiredEmail)

    async def test_pay_what_you_want_with_repeating_full_discount(
        self,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product: Product,
        product_recurring_custom_price: Product,
        customer: Customer,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=10_000,
            duration=DiscountDuration.repeating,
            duration_in_months=3,
            organization=organization,
        )
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer, discount=discount
        )
        subscription.subscription_product_prices = [
            SubscriptionProductPrice.from_price(
                product_recurring_custom_price.prices[0], amount=1000
            )
        ]
        subscription.amount = 0
        await save_fixture(subscription)

        await subscription_service.send_trial_conversion_reminder_email(
            session, subscription
        )

        enqueue_email_mock.assert_called_once()
        email = enqueue_email_mock.call_args[0][0]
        assert isinstance(email, SubscriptionTrialPaymentMethodRequiredEmail)

    async def test_metered_with_repeating_full_discount(
        self,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product_recurring_fixed_and_metered: Product,
        customer: Customer,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=10_000,
            duration=DiscountDuration.repeating,
            duration_in_months=3,
            organization=organization,
        )
        subscription = await create_trialing_subscription(
            save_fixture,
            product=product_recurring_fixed_and_metered,
            customer=customer,
            discount=discount,
        )

        await subscription_service.send_trial_conversion_reminder_email(
            session, subscription
        )

        enqueue_email_mock.assert_called_once()
        email = enqueue_email_mock.call_args[0][0]
        assert isinstance(email, SubscriptionTrialPaymentMethodRequiredEmail)

    async def test_disabled_by_conversion_reminder_setting(
        self,
        enqueue_email_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        organization.customer_email_settings = {
            **organization.customer_email_settings,
            "subscription_trial_conversion_reminder": False,
        }
        await save_fixture(organization)
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )

        await subscription_service.send_trial_conversion_reminder_email(
            session, subscription
        )

        enqueue_email_mock.assert_not_called()


@pytest.mark.anyio
class TestMarkPastDue:
    """Test subscription service dunning functionality"""

    @time_machine.travel("2024-01-01T12:00:00Z", tick=False)
    async def test_mark_past_due(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription: Subscription,
        enqueue_job_mock: MagicMock,
    ) -> None:
        # Given
        subscription.status = SubscriptionStatus.active
        await save_fixture(subscription)

        # When
        result_subscription = await subscription_service.mark_past_due(
            session, subscription
        )

        # Then
        assert result_subscription.status == SubscriptionStatus.past_due
        enqueue_job_mock.assert_any_call(
            "benefit.enqueue_benefits_grants",
            task="revoke",
            customer_id=subscription.customer.id,
            product_id=subscription.product.id,
            subscription_id=subscription.id,
            delay=None,
        )

    @time_machine.travel("2024-01-01T12:00:00Z", tick=False)
    async def test_mark_past_due_sends_email(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription: Subscription,
        enqueue_job_mock: MagicMock,
    ) -> None:
        # Given
        subscription.status = SubscriptionStatus.active
        await save_fixture(subscription)

        send_past_due_email_mock = mocker.patch.object(
            subscription_service, "send_past_due_email"
        )

        # When
        result_subscription = await subscription_service.mark_past_due(
            session, subscription
        )

        # Then
        assert result_subscription.status == SubscriptionStatus.past_due
        send_past_due_email_mock.assert_called_once_with(session, subscription)

    @time_machine.travel("2024-01-01T12:00:00Z", tick=False)
    async def test_mark_past_due_skips_ended_subscription(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription: Subscription,
        enqueue_job_mock: MagicMock,
    ) -> None:
        # Given
        subscription.status = SubscriptionStatus.canceled
        subscription.ended_at = utc_now()
        await save_fixture(subscription)

        # When
        result_subscription = await subscription_service.mark_past_due(
            session, subscription
        )

        # Then
        assert result_subscription.status == SubscriptionStatus.canceled
        enqueue_job_mock.assert_not_called()


@pytest.mark.anyio
class TestMarkActive:
    async def test_recovers_meter_cycle_from_past_due(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        mocker: MockerFixture,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.status = SubscriptionStatus.past_due
        subscription.past_due_at = utc_now()
        await save_fixture(subscription)

        settle_mock = mocker.patch.object(
            subscription_service, "_enqueue_meter_cycle_order"
        )
        reset_mock = mocker.patch.object(subscription_service, "reset_meters")

        updated = await subscription_service.mark_active(session, subscription)

        assert updated.status == SubscriptionStatus.active
        settle_mock.assert_called_once()
        _, settled_at = settle_mock.call_args.args
        reset_mock.assert_awaited_once_with(session, updated, reset_at=settled_at)

    async def test_recovery_cycles_grants_kept_through_grace_period(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.status = SubscriptionStatus.past_due
        subscription.past_due_at = utc_now()
        await save_fixture(subscription)
        benefit = await create_benefit(save_fixture, organization=organization)
        grant = await create_benefit_grant(
            save_fixture, customer, benefit, granted=True, subscription=subscription
        )

        await subscription_service.mark_active(session, subscription)

        enqueue_job_mock.assert_any_call("benefit.cycle", benefit_grant_id=grant.id)

    async def test_recovery_does_not_cycle_revoked_grants(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.status = SubscriptionStatus.past_due
        subscription.past_due_at = utc_now()
        await save_fixture(subscription)
        benefit = await create_benefit(save_fixture, organization=organization)
        await create_benefit_grant(
            save_fixture, customer, benefit, granted=False, subscription=subscription
        )

        await subscription_service.mark_active(session, subscription)

        assert "benefit.cycle" not in [
            call.args[0] for call in enqueue_job_mock.call_args_list
        ]
        enqueue_job_mock.assert_any_call(
            "benefit.enqueue_benefits_grants",
            task="grant",
            customer_id=customer.id,
            product_id=product.id,
            subscription_id=subscription.id,
            delay=None,
        )

    async def test_recovery_skips_meter_settlement_for_non_meter_product(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        mocker: MockerFixture,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.status = SubscriptionStatus.past_due
        subscription.past_due_at = utc_now()
        await save_fixture(subscription)

        settle_mock = mocker.patch.object(
            subscription_service, "_enqueue_meter_cycle_order"
        )
        reset_mock = mocker.patch.object(subscription_service, "reset_meters")

        updated = await subscription_service.mark_active(session, subscription)

        assert updated.status == SubscriptionStatus.active
        settle_mock.assert_not_called()
        reset_mock.assert_not_called()

    async def test_recovery_re_grants_benefits(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription: Subscription,
        enqueue_job_mock: MagicMock,
    ) -> None:
        # Given
        subscription.status = SubscriptionStatus.past_due
        subscription.past_due_at = utc_now()
        await save_fixture(subscription)

        # When
        result_subscription = await subscription_service.mark_active(
            session, subscription
        )

        # Then
        assert result_subscription.status == SubscriptionStatus.active
        enqueue_job_mock.assert_any_call(
            "benefit.enqueue_benefits_grants",
            task="grant",
            customer_id=subscription.customer.id,
            product_id=subscription.product.id,
            subscription_id=subscription.id,
            delay=None,
        )


@pytest.mark.anyio
class TestUpdatePaymentMethodFromRetry:
    async def test_existing_method(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        old_payment_method = PaymentMethod(
            processor=PaymentProcessor.stripe,
            processor_id="pm_old",
            type="card",
            customer=customer,
        )
        await save_fixture(old_payment_method)

        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.payment_method = old_payment_method
        await save_fixture(subscription)

        # New payment method from retry
        new_payment_method = PaymentMethod(
            processor=PaymentProcessor.stripe,
            processor_id="pm_new",
            type="card",
            customer=customer,
        )
        await save_fixture(new_payment_method)

        # When
        updated_subscription = (
            await subscription_service.update_payment_method_from_retry(
                session, subscription, new_payment_method
            )
        )

        # But: Local subscription record is still updated
        assert updated_subscription.payment_method == new_payment_method

    async def test_subscription_without_payment_method(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        # Given: Subscription without payment method
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.payment_method = None
        await save_fixture(subscription)

        # New payment method from retry
        new_payment_method = PaymentMethod(
            processor=PaymentProcessor.stripe,
            processor_id="pm_new",
            type="card",
            customer=customer,
        )
        await save_fixture(new_payment_method)

        # When
        updated_subscription = (
            await subscription_service.update_payment_method_from_retry(
                session, subscription, new_payment_method
            )
        )

        # And: Local subscription record is updated
        assert updated_subscription.payment_method == new_payment_method


@pytest.mark.anyio
class TestUpdatePaymentMethodFromNewDefault:
    async def test_single_payable_subscription(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        old_payment_method = await create_payment_method(save_fixture, customer)
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            payment_method=old_payment_method,
        )
        canceled_subscription = await create_canceled_subscription(
            save_fixture, product=product, customer=customer
        )
        new_payment_method = await create_payment_method(save_fixture, customer)

        await subscription_service.update_payment_method_from_new_default(
            session, customer, new_payment_method
        )

        assert subscription.payment_method == new_payment_method
        assert canceled_subscription.payment_method_id is None

    async def test_multiple_payable_subscriptions(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        first_payment_method = await create_payment_method(save_fixture, customer)
        second_payment_method = await create_payment_method(save_fixture, customer)
        first_subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            payment_method=first_payment_method,
        )
        second_subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            payment_method=second_payment_method,
        )
        new_payment_method = await create_payment_method(save_fixture, customer)

        await subscription_service.update_payment_method_from_new_default(
            session, customer, new_payment_method
        )

        assert first_subscription.payment_method_id == first_payment_method.id
        assert second_subscription.payment_method_id == second_payment_method.id

    async def test_trial_ended_subscription(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.trial_ended,
        )
        new_payment_method = await create_payment_method(save_fixture, customer)

        await subscription_service.update_payment_method_from_new_default(
            session, customer, new_payment_method
        )

        assert subscription.payment_method == new_payment_method


@pytest.mark.anyio
class TestAfterSubscriptionUpdated:
    async def test_trial_ended_is_not_revoked(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription_hooks: Hooks,
        enqueue_job_mock: MagicMock,
        customer: Customer,
        product: Product,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.trial_ended,
        )

        await subscription_service._after_subscription_updated(
            session,
            subscription,
            previous_status=SubscriptionStatus.trialing,
            previous_is_canceled=False,
        )

        subscription_hooks.revoked.assert_not_called()
        subscription_hooks.canceled.assert_not_called()

    async def test_trial_ended_to_canceled_is_revoked(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription_hooks: Hooks,
        enqueue_job_mock: MagicMock,
        customer: Customer,
        product: Product,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.canceled,
        )

        await subscription_service._after_subscription_updated(
            session,
            subscription,
            previous_status=SubscriptionStatus.trial_ended,
            previous_is_canceled=False,
        )

        subscription_hooks.revoked.assert_called_once()


@pytest.mark.anyio
class TestUpdateSeats:
    async def test_seat_increase_same_tier(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        frozen_time: datetime,
        enqueue_job_mock: MagicMock,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Subscription with 5 seats at $10/seat = $50
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],  # $10 per seat
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )
        assert subscription.seats == 5
        assert subscription.amount == 5000

        # When: Increase to 10 seats
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=10,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        # Then: Seats and amount updated
        assert updated.seats == 10
        assert updated.amount == 10000

        # And: Proration entry created
        billing_entry_repo = BillingEntryRepository.from_session(session)
        entries = await billing_entry_repo.get_pending_by_subscription(subscription.id)
        proration_entries = [
            e for e in entries if e.type == BillingEntryType.subscription_seats_increase
        ]
        assert len(proration_entries) == 1
        entry = proration_entries[0]
        assert entry.direction == BillingEntryDirection.debit
        assert entry.amount is not None
        assert entry.amount > 0

    async def test_seat_increase_tier_change(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        frozen_time: datetime,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Product with tiered pricing
        # Tier 1: 1-10 seats at $10/seat
        # Tier 2: 11-50 seats at $8/seat
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[],
        )
        seat_price = ProductPriceSeatUnit(
            price_currency=PresentmentCurrency.usd,
            seat_tiers={
                "tiers": [
                    {"min_seats": 1, "max_seats": 10, "price_per_seat": 1000},
                    {"min_seats": 11, "max_seats": None, "price_per_seat": 800},
                ]
            },
            product=product,
        )
        await save_fixture(seat_price)
        product.prices.append(seat_price)
        await save_fixture(product)

        # Subscription with 5 seats = 5 * $10 = $50
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )
        assert subscription.amount == 5000

        # When: Increase to 15 seats (crosses to tier 2)
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=15,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        # Then: Amount = 15 * $8 = $120 (tier 2 pricing)
        assert updated.seats == 15
        assert updated.amount == 12000

    async def test_seat_decrease_blocked_by_assignments(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Subscription with 10 seats, 7 assigned
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=10,
        )

        # Create 7 assigned seats (mix of claimed and pending)
        for i in range(5):
            await create_customer_seat(
                save_fixture,
                subscription=subscription,
                status=SeatStatus.claimed,
                customer=await create_customer(
                    save_fixture,
                    organization=organization,
                    email=f"customer-{i}@example.com",
                ),
            )
        for i in range(2):
            await create_customer_seat(
                save_fixture,
                subscription=subscription,
                status=SeatStatus.pending,
            )

        # When: Try to decrease to 5 seats
        # Then: Raises error
        with pytest.raises(SeatsAlreadyAssigned) as exc_info:
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_seats(
                    session, ctx, subscription, seats=5
                )

        assert exc_info.value.assigned_count == 7
        assert exc_info.value.requested_seats == 5
        errors = exc_info.value.errors()
        assert errors[0]["loc"] == ("body", "seats")
        assert "7 seats are assigned" in errors[0]["msg"]
        assert errors[0]["input"] == 5

    async def test_seat_decrease_successful(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        frozen_time: datetime,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Subscription with 10 seats, 3 assigned
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=10,
        )

        # Create only 3 assigned seats
        for i in range(3):
            await create_customer_seat(
                save_fixture,
                subscription=subscription,
                status=SeatStatus.claimed,
                customer=await create_customer(
                    save_fixture,
                    organization=organization,
                    email=f"customer-{i}@example.com",
                ),
            )

        # When: Decrease to 5 seats (above assigned count)
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=5,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        # Then: Successfully updated
        assert updated.seats == 5
        assert updated.amount == 5000

        # And: Credit entry created
        billing_entry_repo = BillingEntryRepository.from_session(session)
        entries = await billing_entry_repo.get_pending_by_subscription(subscription.id)
        credit_entries = [
            e for e in entries if e.type == BillingEntryType.subscription_seats_decrease
        ]
        assert len(credit_entries) == 1
        entry = credit_entries[0]
        assert entry.direction == BillingEntryDirection.credit
        assert entry.amount is not None
        assert entry.amount > 0

    async def test_below_minimum_seats(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Product with minimum 1 seat
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        # When: Try to set seats=0
        # Then: Raises error
        with pytest.raises(BelowMinimumSeats) as exc_info:
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_seats(
                    session, ctx, subscription, seats=0
                )

        assert exc_info.value.minimum_seats == 1
        assert exc_info.value.requested_seats == 0
        errors = exc_info.value.errors()
        assert errors[0]["loc"] == ("body", "seats")
        assert "Minimum 1 seats required" in errors[0]["msg"]
        assert errors[0]["input"] == 0

    async def test_below_custom_minimum_seats(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Product with custom minimum of 3 seats (from tier's min_seats)
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[],
        )
        seat_price = ProductPriceSeatUnit(
            price_currency=PresentmentCurrency.usd,
            seat_tiers={
                "tiers": [
                    {"min_seats": 3, "max_seats": None, "price_per_seat": 1000},
                ],
            },
            product=product,
        )
        await save_fixture(seat_price)
        product.prices.append(seat_price)
        await save_fixture(product)

        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        # When: Try to set seats below custom minimum
        with pytest.raises(BelowMinimumSeats) as exc_info:
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_seats(
                    session, ctx, subscription, seats=2
                )

        assert exc_info.value.minimum_seats == 3
        assert exc_info.value.requested_seats == 2
        errors = exc_info.value.errors()
        assert errors[0]["loc"] == ("body", "seats")
        assert "Minimum 3 seats required" in errors[0]["msg"]
        assert errors[0]["input"] == 2

    async def test_above_maximum_seats(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Product with maximum 10 seats (from tier's max_seats)
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[],
        )
        seat_price = ProductPriceSeatUnit(
            price_currency=PresentmentCurrency.usd,
            seat_tiers={
                "tiers": [
                    {"min_seats": 1, "max_seats": 10, "price_per_seat": 1000},
                ],
            },
            product=product,
        )
        await save_fixture(seat_price)
        product.prices.append(seat_price)
        await save_fixture(product)

        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        # When: Try to set seats above maximum
        with pytest.raises(AboveMaximumSeats) as exc_info:
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_seats(
                    session, ctx, subscription, seats=15
                )

        assert exc_info.value.maximum_seats == 10
        assert exc_info.value.requested_seats == 15
        errors = exc_info.value.errors()
        assert errors[0]["loc"] == ("body", "seats")
        assert "Maximum 10 seats allowed" in errors[0]["msg"]
        assert errors[0]["input"] == 15

    async def test_seats_within_custom_limits(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Product with custom limits 2-20 seats (from tier's min_seats and max_seats)
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[],
        )
        seat_price = ProductPriceSeatUnit(
            price_currency=PresentmentCurrency.usd,
            seat_tiers={
                "tiers": [
                    {"min_seats": 2, "max_seats": 20, "price_per_seat": 1000},
                ],
            },
            product=product,
        )
        await save_fixture(seat_price)
        product.prices.append(seat_price)
        await save_fixture(product)

        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        # When: Update seats within limits
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session, ctx, subscription, seats=15
            )
        await session.flush()

        # Then: Successfully updated
        assert updated.seats == 15
        assert updated.amount == 15000

    async def test_not_seat_based_subscription(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,  # This is a fixed price product
    ) -> None:
        # Given: Subscription without seat-based pricing
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        # When: Try to update seats
        # Then: Raises error
        with pytest.raises(NotASeatBasedSubscription):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_seats(
                    session, ctx, subscription, seats=10
                )

    @pytest.mark.parametrize(
        "proration_behavior",
        list(SubscriptionProrationBehavior),
    )
    async def test_unchanged_seats(
        self,
        proration_behavior: SubscriptionProrationBehavior,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Subscription with 5 seats
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture, product=product, customer=customer, seats=10
        )

        # When: Update with same seat count
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=10,
                proration_behavior=proration_behavior,
            )
        await session.flush()

        # Then: Successfully updated (no-op)
        assert updated.seats == 10

        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        subscription_update = (
            await subscription_update_repository.get_unapplied_by_subscription_id(
                subscription.id
            )
        )
        assert subscription_update is None

        events = await get_all_by_name(session, SystemEvent.subscription_updated)
        assert len(events) == 0

    async def test_unchanged_seats_no_pending_does_not_send_webhook(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        webhook_service_send_mock: AsyncMock,
    ) -> None:
        # Re-asserting the current seat count with no pending update to cancel
        # is a true no-op and must not emit a `subscription.updated` webhook.
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture, product=product, customer=customer, seats=10
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=10,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        webhook_service_send_mock.assert_not_called()

    async def test_unchanged_seats_clearing_pending_sends_webhook(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        webhook_service_send_mock: AsyncMock,
    ) -> None:
        # Re-asserting the current seat count cancels a scheduled seat change,
        # which is a meaningful change and must emit a `subscription.updated`
        # webhook.
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture, product=product, customer=customer, seats=10
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=15,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        await session.flush()
        webhook_service_send_mock.reset_mock()

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=10,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        await session.flush()

        assert_webhook_sent_once(
            webhook_service_send_mock,
            WebhookEventType.subscription_updated,
            organization,
            updated,
        )

    @pytest.mark.parametrize(
        "proration_behavior",
        [
            SubscriptionProrationBehavior.prorate,
            SubscriptionProrationBehavior.invoice,
        ],
    )
    async def test_trialing_subscription(
        self,
        proration_behavior: SubscriptionProrationBehavior,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Trialing subscription
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        # Create using create_subscription directly to set seats
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.trialing,
            trial_start=utc_now(),
            trial_end=utc_now() + timedelta(days=30),
            seats=5,
        )

        # When: Update seats during trial
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=10,
                proration_behavior=proration_behavior,
            )
        await session.flush()

        # Then: Successfully updated
        assert updated.seats == 10
        assert updated.amount == 10000

        # And: No proration entry created (no billing during trial)
        billing_entry_repo = BillingEntryRepository.from_session(session)
        entries = await billing_entry_repo.get_pending_by_subscription(subscription.id)
        assert len(entries) == 0

    async def test_canceled_subscription(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Canceled subscription
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        # Create using create_subscription directly to set seats
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.canceled,
            cancel_at_period_end=True,
            seats=5,
        )

        # When: Try to update seats
        # Then: Raises error
        with pytest.raises(AlreadyCanceledSubscription):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_seats(
                    session, ctx, subscription, seats=10
                )

    @pytest.mark.parametrize(
        ("initial", "new"),
        [
            (5, 10),  # Increase seats
            (10, 5),  # Decrease seats
        ],
    )
    async def test_proration_invoice_behavior_success(
        self,
        initial: int,
        new: int,
        session: AsyncSession,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        frozen_time: datetime,
        enqueue_job_mock: MagicMock,
        customer: Customer,
        organization: Organization,
    ) -> None:
        create_subscription_update_order_mock = mocker.patch.object(
            subscription_service, "_create_subscription_update_order", new=AsyncMock()
        )

        # Given: Subscription with 5 seats
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=initial,
        )

        # When: Update with invoice behavior
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=new,
                proration_behavior=SubscriptionProrationBehavior.invoice,
            )
        await session.flush()

        # Then: Order created and paid immediately
        create_subscription_update_order_mock.assert_awaited_once_with(
            session, subscription
        )

    async def test_proration_invoice_behavior_failure(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        frozen_time: datetime,
        enqueue_job_mock: MagicMock,
        customer: Customer,
        organization: Organization,
    ) -> None:
        create_subscription_update_order_mock = mocker.patch.object(
            subscription_service,
            "_create_subscription_update_order",
            side_effect=PaymentFailed(PaymentFailedReason.card_error),
        )

        # Given: Subscription with 5 seats
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        nested = await session.begin_nested()

        # When: Update with invoice behavior
        with pytest.raises(PaymentFailed):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_seats(
                    session,
                    ctx,
                    subscription,
                    seats=10,
                    proration_behavior=SubscriptionProrationBehavior.invoice,
                )

        # Then: subscription is untouched
        await nested.rollback()
        await session.refresh(subscription)
        assert subscription.seats == 5
        assert subscription.amount == 5000

    @pytest.mark.parametrize(
        ("initial", "new"),
        [
            (5, 10),  # Increase seats
            (10, 5),  # Decrease seats
        ],
    )
    async def test_proration_reset_success(
        self,
        initial: int,
        new: int,
        session: AsyncSession,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        frozen_time: datetime,
        enqueue_job_mock: MagicMock,
        customer: Customer,
        organization: Organization,
    ) -> None:
        create_subscription_update_order_mock = mocker.patch.object(
            subscription_service, "_create_subscription_update_order", new=AsyncMock()
        )

        # Given: Subscription with 5 seats
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=initial,
            current_period_start=datetime(2025, 6, 1, tzinfo=UTC),
            current_period_end=datetime(2025, 7, 1, tzinfo=UTC),
        )

        # When: Update with reset behavior
        update_time = datetime(2025, 6, 16, tzinfo=UTC)
        with time_machine.travel(update_time, tick=False):
            new_anchor_day = update_time.day
            new_period_end = subscription.recurring_interval.get_next_period(
                update_time, new_anchor_day, subscription.recurring_interval_count
            )

            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                updated_subscription = await subscription_service.update_seats(
                    session,
                    ctx,
                    subscription,
                    seats=new,
                    proration_behavior=SubscriptionProrationBehavior.reset,
                )
            await session.flush()

            # Then: Order created and paid immediately
            create_subscription_update_order_mock.assert_awaited_once_with(
                session, subscription
            )

            # Then: Seats updated and cycle reset
            assert updated_subscription.seats == new
            assert updated_subscription.current_period_start == update_time
            assert updated_subscription.current_period_end == new_period_end

            # Then: only one debit entry for the new period (no proration for reset)
            billing_entry_repository = BillingEntryRepository.from_session(session)
            billing_entries = await billing_entry_repository.get_all_by_subscription(
                subscription.id
            )
            assert len(billing_entries) == 1
            billing_entry = billing_entries[0]
            assert billing_entry.start_timestamp == update_time
            assert billing_entry.end_timestamp == new_period_end
            assert billing_entry.direction == BillingEntryDirection.debit
            assert billing_entry.amount == 1000 * new

    async def test_proration_reset_reanchors_meter_period(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        frozen_time: datetime,
        enqueue_job_mock: MagicMock,
        customer: Customer,
        organization: Organization,
    ) -> None:
        mocker.patch.object(
            subscription_service, "_create_subscription_update_order", new=AsyncMock()
        )

        # Given: Yearly subscription with a monthly meter clock
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
            current_period_start=datetime(2025, 1, 1, tzinfo=UTC),
            current_period_end=datetime(2026, 1, 1, tzinfo=UTC),
        )
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = datetime(2025, 6, 1, tzinfo=UTC)
        subscription.current_meter_period_end = datetime(2025, 7, 1, tzinfo=UTC)
        await save_fixture(subscription)

        # When: Seats change with reset behavior mid-month
        update_time = datetime(2025, 6, 15, tzinfo=UTC)
        with time_machine.travel(update_time, tick=False):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                updated_subscription = await subscription_service.update_seats(
                    session,
                    ctx,
                    subscription,
                    seats=10,
                    proration_behavior=SubscriptionProrationBehavior.reset,
                )

        # Then: The meter clock follows the reset billing cycle
        assert updated_subscription.current_period_start == update_time
        assert updated_subscription.current_meter_period_start == update_time
        assert updated_subscription.current_meter_period_end == datetime(
            2025, 7, 15, tzinfo=UTC
        )

    async def test_proration_prorate_behavior(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        frozen_time: datetime,
        enqueue_job_mock: MagicMock,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Subscription with 5 seats
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        # When: Update with prorate behavior
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=10,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        # Then: Order creation job NOT enqueued for immediate invoice
        # (prorate means add to next invoice, not create immediately)
        for call_args in enqueue_job_mock.call_args_list:
            assert call_args[0][0] != "order.create_subscription_order"

        events = await get_all_by_name(session, SystemEvent.subscription_updated)
        assert len(events) == 1
        event = events[0]
        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["seats"] == 10
        assert (
            event.user_metadata["proration_behavior"]
            == SubscriptionProrationBehavior.prorate
        )
        assert event.customer_id == customer.id
        assert event.organization_id == customer.organization_id

    async def test_proration_invoice_behavior_emits_event(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        frozen_time: datetime,
        customer: Customer,
        organization: Organization,
    ) -> None:
        mocker.patch.object(
            subscription_service, "_create_subscription_update_order", new=AsyncMock()
        )

        # Given: Subscription with 5 seats
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        # When: Update with invoice behavior
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=10,
                proration_behavior=SubscriptionProrationBehavior.invoice,
            )
        await session.flush()

        # Then: subscription.updated event emitted with invoice proration behavior
        events = await get_all_by_name(session, SystemEvent.subscription_updated)
        assert len(events) == 1
        event = events[0]
        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["seats"] == 10
        assert (
            event.user_metadata["proration_behavior"]
            == SubscriptionProrationBehavior.invoice
        )
        assert event.customer_id == customer.id
        assert event.organization_id == customer.organization_id

    async def test_no_proration_at_period_end(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Subscription at end of period
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )
        # Set period end to past
        subscription.current_period_end = utc_now() - timedelta(hours=1)
        await save_fixture(subscription)

        # When: Update seats
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=10,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        # Then: Seats updated but no billing entry created
        assert updated.seats == 10
        billing_entry_repo = BillingEntryRepository.from_session(session)
        entries = await billing_entry_repo.get_pending_by_subscription(subscription.id)
        proration_entries = [
            e
            for e in entries
            if e.type
            in [
                BillingEntryType.subscription_seats_increase,
                BillingEntryType.subscription_seats_decrease,
            ]
        ]
        assert len(proration_entries) == 0

    async def test_next_period_behavior_new_update(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Subscription at end of period
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )
        # Set period end to past
        subscription.current_period_end = utc_now() - timedelta(hours=1)
        await save_fixture(subscription)

        # When: Update seats
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=10,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        await session.flush()

        # Then: seats not updated
        assert updated.seats == 5

        # But SubscriptionUpdate created
        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        subscription_update = (
            await subscription_update_repository.get_unapplied_by_subscription_id(
                subscription.id
            )
        )
        assert subscription_update is not None
        assert subscription_update.seats == 10
        assert subscription_update.applies_at == subscription.current_period_end

    async def test_next_period_behavior_existing_update(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Subscription with existing future SubscriptionUpdate
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        future_time = utc_now() + timedelta(days=15)
        subscription_update, _ = generate_subscription_update(
            subscription, SubscriptionProrationBehavior.prorate, seats=8
        )
        await save_fixture(subscription_update)

        # When: Update seats with next_period behavior
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=10,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        await session.flush()

        # Then: seats not updated
        assert updated.seats == 5

        # Then: Existing SubscriptionUpdate updated to new seat count
        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        updated_subscription_update = (
            await subscription_update_repository.get_unapplied_by_subscription_id(
                subscription.id
            )
        )
        assert updated_subscription_update is not None
        assert updated_subscription_update.id == subscription_update.id
        assert updated_subscription_update.seats == 10
        assert subscription_update.applies_at == subscription.current_period_end

    async def test_proration_behavior_deletes_existing_update(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Subscription with existing future SubscriptionUpdate
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )

        subscription_update, _ = generate_subscription_update(
            subscription, SubscriptionProrationBehavior.prorate, seats=8
        )
        await save_fixture(subscription_update)

        # When: Update seats with a proration behavior
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=10,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        # Then: seats are updated
        assert updated.seats == 10

        # Then: Existing SubscriptionUpdate is deleted
        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        updated_subscription_update = (
            await subscription_update_repository.get_unapplied_by_subscription_id(
                subscription.id
            )
        )
        assert updated_subscription_update is None

    async def test_next_period_behavior_existing_product_update(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # #11129: scheduling a seat change on top of an already-scheduled
        # product change must merge into one pending row, not overwrite
        # the scheduled product.
        product_a = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1500, "usd")],
        )
        product_b = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 2500, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture, product=product_a, customer=customer, seats=5
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=product_b.id,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=8,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        await session.flush()

        repo = SubscriptionUpdateRepository.from_session(session)
        pending = await repo.get_unapplied_by_subscription_id(subscription.id)
        assert pending is not None
        assert pending.product_id == product_b.id
        assert pending.seats == 8

    async def test_proration_behavior_preserves_existing_product_update(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # #11129 headline: an immediate seat change with a pending product
        # change must preserve the product change (not soft-delete it).
        mocker.patch.object(
            subscription_service,
            "_create_subscription_update_order",
            new=AsyncMock(),
        )

        product_a = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1500, "usd")],
        )
        product_b = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 2500, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture, product=product_a, customer=customer, seats=5
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=product_b.id,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=8,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        # Subscription stays on A with seats applied immediately.
        assert updated.product_id == product_a.id
        assert updated.seats == 8
        assert updated.amount == 8 * 1500

        # Pending product change preserved; stale seats cleared.
        repo = SubscriptionUpdateRepository.from_session(session)
        pending = await repo.get_unapplied_by_subscription_id(subscription.id)
        assert pending is not None, "scheduled product change was soft-deleted"
        assert pending.product_id == product_b.id
        assert pending.seats is None

        be_repo = BillingEntryRepository.from_session(session)
        entries = await be_repo.get_pending_by_subscription(subscription.id)
        increase_entries = [
            e for e in entries if e.type == BillingEntryType.subscription_seats_increase
        ]
        assert len(increase_entries) == 1
        assert increase_entries[0].direction == BillingEntryDirection.debit

    async def test_proration_behavior_clears_seats_on_merged_pending(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Pending row already merged ({product=B, seats=8}). An immediate
        # seat update must clear the old `seats` on the pending row AND
        # apply the new live seat count; otherwise the cycle would reset
        # the live count to the value still sitting on the pending row.
        mocker.patch.object(
            subscription_service,
            "_create_subscription_update_order",
            new=AsyncMock(),
        )

        product_a = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1500, "usd")],
        )
        product_b = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 2500, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture, product=product_a, customer=customer, seats=5
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=product_b.id,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=8,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        await session.flush()

        repo = SubscriptionUpdateRepository.from_session(session)
        pending = await repo.get_unapplied_by_subscription_id(subscription.id)
        assert pending is not None
        merged_pending_id = pending.id
        assert pending.seats == 8

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=10,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        assert updated.seats == 10
        assert updated.amount == 10 * 1500

        pending = await repo.get_unapplied_by_subscription_id(subscription.id)
        assert pending is not None
        assert pending.id == merged_pending_id  # same row, not a new one
        assert pending.product_id == product_b.id
        assert pending.seats is None

    async def test_noop_with_existing_product_update(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # No-op seat call when the pending row has only a product change
        # must leave the pending row untouched.
        mocker.patch.object(
            subscription_service,
            "_create_subscription_update_order",
            new=AsyncMock(),
        )

        product_a = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1500, "usd")],
        )
        product_b = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 2500, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture, product=product_a, customer=customer, seats=5
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=product_b.id,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        await session.flush()

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=5,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        repo = SubscriptionUpdateRepository.from_session(session)
        pending = await repo.get_unapplied_by_subscription_id(subscription.id)
        assert pending is not None
        assert pending.product_id == product_b.id
        assert pending.seats is None

    async def test_noop_with_merged_existing_update(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # No-op seat call on a merged pending must keep the product side
        # and clear only the stale seats field — not soft-delete the row.
        product_a = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1500, "usd")],
        )
        product_b = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 2500, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture, product=product_a, customer=customer, seats=5
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=product_b.id,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=8,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        await session.flush()

        repo = SubscriptionUpdateRepository.from_session(session)
        pending = await repo.get_unapplied_by_subscription_id(subscription.id)
        assert pending is not None
        pending_id = pending.id
        assert pending.product_id == product_b.id
        assert pending.seats == 8

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=5,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        await session.flush()

        pending = await repo.get_unapplied_by_subscription_id(subscription.id)
        assert pending is not None, (
            "no-op seats call deleted the scheduled product change"
        )
        assert pending.id == pending_id  # same row
        assert pending.product_id == product_b.id
        assert pending.seats is None

    async def test_next_period_revert_to_current_clears_pending_update(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Reproduces customer flow:
        # subscription has 3 seats → set pending=1 → set pending=2 →
        # set pending=3 (= current) should clear the pending update.
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=3,
        )

        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=1,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        await session.flush()
        pending = await subscription_update_repository.get_unapplied_by_subscription_id(
            subscription.id
        )
        assert pending is not None
        assert pending.seats == 1

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=2,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        await session.flush()
        pending = await subscription_update_repository.get_unapplied_by_subscription_id(
            subscription.id
        )
        assert pending is not None
        assert pending.seats == 2

        # Reverting to current seat count must clear the pending update
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=3,
                proration_behavior=SubscriptionProrationBehavior.next_period,
            )
        await session.flush()

        assert updated.seats == 3
        assert updated.pending_update is None
        pending = await subscription_update_repository.get_unapplied_by_subscription_id(
            subscription.id
        )
        assert pending is None

    async def test_seat_increase_with_fixed_discount(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        frozen_time: datetime,
        enqueue_job_mock: MagicMock,
        mocker: MockerFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Mock webhook calls to avoid serialization issues with discount
        mocker.patch.object(
            subscription_service, "_after_subscription_updated", new=AsyncMock()
        )

        # Given: Subscription with 5 seats and $10 fixed discount
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],  # $10 per seat
        )
        discount = await create_discount(
            save_fixture,
            type=DiscountType.fixed,
            amounts={"usd": 1000},
            duration=DiscountDuration.repeating,
            organization=organization,
            products=[product],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
            discount=discount,
        )
        assert subscription.seats == 5
        # $50 (5 seats * $10) - $10 discount = $40
        assert subscription.amount == 4000

        # When: Increase to 10 seats (delta = $50)
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=10,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        # Then: Fixed discount does not change between old and new effective
        # amounts, so it cancels out in the delta. The customer was already
        # benefiting from the $10 off on the original $50, and continues to
        # benefit from $10 off on the new $100 — the incremental charge is the
        # full $50.
        billing_entry_repo = BillingEntryRepository.from_session(session)
        entries = await billing_entry_repo.get_pending_by_subscription(subscription.id)
        proration_entries = [
            e for e in entries if e.type == BillingEntryType.subscription_seats_increase
        ]
        assert len(proration_entries) == 1
        entry = proration_entries[0]
        assert entry.direction == BillingEntryDirection.debit
        assert entry.discount_amount is None
        assert entry.discount is None
        assert entry.amount is not None
        assert entry.amount == 5000  # $50 in cents

    async def test_seat_increase_with_percentage_discount(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        frozen_time: datetime,
        enqueue_job_mock: MagicMock,
        mocker: MockerFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Mock webhook calls to avoid serialization issues with discount
        mocker.patch.object(
            subscription_service, "_after_subscription_updated", new=AsyncMock()
        )

        # Given: Subscription with 5 seats and 20% discount
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],  # $10 per seat
        )
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=2000,  # 20% discount
            duration=DiscountDuration.repeating,
            organization=organization,
            products=[product],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
            discount=discount,
        )

        # When: Increase to 10 seats (delta = $50, 20% discount = $10 off)
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=10,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        # Then: Percentage discount applied
        billing_entry_repo = BillingEntryRepository.from_session(session)
        entries = await billing_entry_repo.get_pending_by_subscription(subscription.id)
        proration_entries = [
            e for e in entries if e.type == BillingEntryType.subscription_seats_increase
        ]
        assert len(proration_entries) == 1
        entry = proration_entries[0]
        assert entry.discount_amount is not None
        # Base delta is $50, 20% discount is $10
        # Since we're at the start of the period (100% time remaining),
        # proration factor is 1.0, so full discount applies
        assert entry.discount_amount == 1000  # $10 in cents (20% of $50)
        # Net charge: $50 - $10 = $40
        assert entry.amount is not None
        assert entry.amount == 4000  # $40 in cents

    async def test_seat_decrease_with_discount(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        frozen_time: datetime,
        enqueue_job_mock: MagicMock,
        mocker: MockerFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Mock webhook calls to avoid serialization issues with discount
        mocker.patch.object(
            subscription_service, "_after_subscription_updated", new=AsyncMock()
        )

        # Given: Subscription with 10 seats and $10 fixed discount
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        discount = await create_discount(
            save_fixture,
            type=DiscountType.fixed,
            amounts={"usd": 1000},
            duration=DiscountDuration.repeating,
            organization=organization,
            products=[product],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=10,
            discount=discount,
        )

        # When: Decrease to 5 seats (credit delta = -$50)
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=5,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        # Then: Fixed discount applies equally to old ($100 → $90) and new
        # ($50 → $40) effective amounts, so it cancels out in the delta. The
        # credit reflects the full $50 difference in base amount.
        billing_entry_repo = BillingEntryRepository.from_session(session)
        entries = await billing_entry_repo.get_pending_by_subscription(subscription.id)
        credit_entries = [
            e for e in entries if e.type == BillingEntryType.subscription_seats_decrease
        ]
        assert len(credit_entries) == 1
        entry = credit_entries[0]
        assert entry.direction == BillingEntryDirection.credit
        assert entry.discount_amount is None
        assert entry.discount is None
        assert entry.amount is not None
        assert entry.amount == 5000  # $50 in cents

    async def test_seat_increase_without_discount(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        frozen_time: datetime,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Subscription without discount
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )
        assert subscription.discount is None

        # When: Increase seats
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=10,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        # Then: No discount in billing entry
        billing_entry_repo = BillingEntryRepository.from_session(session)
        entries = await billing_entry_repo.get_pending_by_subscription(subscription.id)
        proration_entries = [
            e for e in entries if e.type == BillingEntryType.subscription_seats_increase
        ]
        assert len(proration_entries) == 1
        entry = proration_entries[0]
        assert entry.discount is None
        assert entry.discount_amount is None

    async def test_seat_increase_with_100_percent_discount_invoice(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        frozen_time: datetime,
        enqueue_job_mock: MagicMock,
        mocker: MockerFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Mock webhook calls to avoid serialization issues with discount
        mocker.patch.object(
            subscription_service, "_after_subscription_updated", new=AsyncMock()
        )

        # Given: Subscription with 1 seat and 100% discount
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],  # $10 per seat
        )
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=10_000,  # 100% discount
            duration=DiscountDuration.forever,
            organization=organization,
            products=[product],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=1,
            discount=discount,
        )
        assert subscription.seats == 1

        # When: Increase to 2 seats with invoice proration behavior
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=2,
                proration_behavior=SubscriptionProrationBehavior.invoice,
            )
        await session.flush()

        # Then: Seats updated successfully, no billing entries created
        assert updated.seats == 2
        billing_entry_repo = BillingEntryRepository.from_session(session)
        entries = await billing_entry_repo.get_pending_by_subscription(subscription.id)
        proration_entries = [
            e for e in entries if e.type == BillingEntryType.subscription_seats_increase
        ]
        assert len(proration_entries) == 0

    async def test_seat_increase_with_100_percent_discount_prorate(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        frozen_time: datetime,
        enqueue_job_mock: MagicMock,
        mocker: MockerFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Mock webhook calls to avoid serialization issues with discount
        mocker.patch.object(
            subscription_service, "_after_subscription_updated", new=AsyncMock()
        )

        # Given: Subscription with 1 seat and 100% discount
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],  # $10 per seat
        )
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=10_000,  # 100% discount
            duration=DiscountDuration.forever,
            organization=organization,
            products=[product],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=1,
            discount=discount,
        )
        assert subscription.seats == 1

        # When: Increase to 2 seats with prorate behavior
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated = await subscription_service.update_seats(
                session,
                ctx,
                subscription,
                seats=2,
                proration_behavior=SubscriptionProrationBehavior.prorate,
            )
        await session.flush()

        # Then: Seats updated successfully, no billing entries created
        assert updated.seats == 2
        billing_entry_repo = BillingEntryRepository.from_session(session)
        entries = await billing_entry_repo.get_pending_by_subscription(subscription.id)
        proration_entries = [
            e for e in entries if e.type == BillingEntryType.subscription_seats_increase
        ]
        assert len(proration_entries) == 0


@pytest.mark.anyio
class TestEnqueueBenefitsGrantsGracePeriod:
    async def test_grace_period_not_expired(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        product.organization.subscription_settings[
            "benefit_revocation_grace_period"
        ] = 7
        await save_fixture(product.organization)

        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        subscription.status = SubscriptionStatus.past_due
        subscription.past_due_at = utc_now() - timedelta(days=2)
        await save_fixture(subscription)

        enqueue_job_mock = mocker.patch("polar.subscription.service.enqueue_job")
        await subscription_service.enqueue_benefits_grants(session, subscription)
        enqueue_job_mock.assert_not_called()

    async def test_grace_period_expired(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        product.organization.subscription_settings[
            "benefit_revocation_grace_period"
        ] = 7
        await save_fixture(product.organization)

        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        subscription.status = SubscriptionStatus.past_due
        subscription.past_due_at = utc_now() - timedelta(days=8)
        await save_fixture(subscription)

        enqueue_job_mock = mocker.patch("polar.subscription.service.enqueue_job")

        await subscription_service.enqueue_benefits_grants(session, subscription)
        enqueue_job_mock.assert_called_once_with(
            "benefit.enqueue_benefits_grants",
            task="revoke",
            customer_id=customer.id,
            product_id=product.id,
            subscription_id=subscription.id,
            delay=None,
        )

    async def test_grace_period_immediate_revocation(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        product.organization.subscription_settings[
            "benefit_revocation_grace_period"
        ] = 0
        await save_fixture(product.organization)

        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        subscription.status = SubscriptionStatus.past_due
        subscription.past_due_at = utc_now() - timedelta(minutes=1)
        await save_fixture(subscription)

        enqueue_job_mock = mocker.patch("polar.subscription.service.enqueue_job")

        await subscription_service.enqueue_benefits_grants(session, subscription)
        enqueue_job_mock.assert_called_once_with(
            "benefit.enqueue_benefits_grants",
            task="revoke",
            customer_id=customer.id,
            product_id=product.id,
            subscription_id=subscription.id,
            delay=None,
        )

    async def test_grace_period_only_applies_to_past_due_unpaid(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        product.organization.subscription_settings[
            "benefit_revocation_grace_period"
        ] = 7
        await save_fixture(product.organization)

        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        subscription.status = SubscriptionStatus.canceled
        await save_fixture(subscription)

        enqueue_job_mock = mocker.patch("polar.subscription.service.enqueue_job")
        await subscription_service.enqueue_benefits_grants(session, subscription)
        enqueue_job_mock.assert_called_once_with(
            "benefit.enqueue_benefits_grants",
            task="revoke",
            customer_id=customer.id,
            product_id=product.id,
            subscription_id=subscription.id,
            delay=None,
        )


@pytest.mark.anyio
class TestUpdateBillingPeriod:
    async def test_basic(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        assert subscription.current_period_end is not None
        new_period_end = subscription.current_period_end + timedelta(days=7)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = (
                await subscription_service.update_currrent_billing_period_end(
                    session,
                    ctx,
                    subscription,
                    new_period_end=new_period_end,
                )
            )

        assert updated_subscription.current_period_end == new_period_end
        assert updated_subscription.anchor_day == new_period_end.day

        events = await get_all_by_name(session, SystemEvent.subscription_updated)
        assert len(events) == 1
        event = events[0]
        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["billing_period_end"] == new_period_end.isoformat()
        assert event.customer_id == customer.id
        assert event.organization_id == customer.organization_id

    async def test_cancel_at_period_end_moves_ends_at(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_canceled_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        assert subscription.cancel_at_period_end is True
        assert subscription.ends_at == subscription.current_period_end
        new_period_end = subscription.current_period_end + timedelta(days=7)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = (
                await subscription_service.update_currrent_billing_period_end(
                    session,
                    ctx,
                    subscription,
                    new_period_end=new_period_end,
                )
            )

        assert updated_subscription.current_period_end == new_period_end
        assert updated_subscription.ends_at == new_period_end
        assert updated_subscription.cancel_at_period_end is True

    async def test_revoked_subscription_raises(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_canceled_subscription(
            save_fixture,
            product=product,
            customer=customer,
            revoke=True,
        )

        new_period_end = utc_now() + timedelta(days=30)

        with pytest.raises(AlreadyCanceledSubscription):
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.update_currrent_billing_period_end(
                    session,
                    ctx,
                    subscription,
                    new_period_end=new_period_end,
                )

    async def test_pending_update_follows_new_period_end(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        product_second: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        old_period_end = subscription.current_period_end

        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.next_period,
            product=product_second,
        )
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        await save_fixture(subscription)

        assert subscription_update.applies_at == old_period_end
        assert subscription_update.new_cycle_end == old_period_end

        new_period_end = old_period_end + timedelta(days=7)
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_currrent_billing_period_end(
                session,
                ctx,
                subscription,
                new_period_end=new_period_end,
            )

        assert subscription_update.applies_at == new_period_end

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        assert updated_subscription.product == product_second
        assert updated_subscription.current_period_start == new_period_end
        assert (
            updated_subscription.current_period_end
            == SubscriptionRecurringInterval.month.get_next_period(
                new_period_end, new_period_end.day
            )
        )

    async def test_pending_interval_change_follows_new_period_end(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        yearly_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
        )
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            scheduler_locked_at=utc_now(),
        )
        old_period_end = subscription.current_period_end

        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.next_period,
            product=yearly_product,
        )
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        await save_fixture(subscription)

        assert subscription_update.new_cycle_start == old_period_end

        new_period_end = old_period_end + timedelta(days=7)
        expected_new_cycle_end = SubscriptionRecurringInterval.year.get_next_period(
            new_period_end, new_period_end.day
        )
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.update_currrent_billing_period_end(
                session,
                ctx,
                subscription,
                new_period_end=new_period_end,
            )

        assert subscription_update.new_cycle_start == new_period_end
        assert subscription_update.new_cycle_end == expected_new_cycle_end

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.cycle(
                session, ctx, subscription
            )

        assert updated_subscription.product == yearly_product
        assert updated_subscription.current_period_start == new_period_end
        assert updated_subscription.current_period_end == expected_new_cycle_end


@pytest.mark.anyio
class TestCancelCustomer:
    async def test_basic(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        product: Product,
        customer: Customer,
    ) -> None:
        """Test that cancel_customer does not enqueue benefit grants for revocation.

        Benefits should be revoked through benefit.revoke_customer instead,
        which is called separately by the customer deletion flow.
        """
        # Create one active subscription for the customer
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        # Cancel all customer subscriptions
        await subscription_service.cancel_customer(session, customer.id)

        # Verify subscription was canceled
        await session.refresh(subscription)
        assert subscription.status == SubscriptionStatus.canceled
        assert subscription.canceled_at is not None
        assert subscription.ended_at is not None

        # Verify that benefit grants were NOT enqueued
        # The enqueue_job_mock should not have been called with "benefit.enqueue_benefits_grants"
        # Benefits should be revoked separately through benefit.revoke_customer
        benefit_grant_calls = [
            call_args
            for call_args in enqueue_job_mock.call_args_list
            if call_args[0][0] == "benefit.enqueue_benefits_grants"
        ]
        assert len(benefit_grant_calls) == 0, (
            "Expected no calls to 'benefit.enqueue_benefits_grants', "
            f"but found {len(benefit_grant_calls)} call(s)"
        )

    async def test_past_due_subscription_is_canceled_and_voids_pending_orders(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: MagicMock,
        product: Product,
        customer: Customer,
    ) -> None:
        """A past_due subscription is canceled on customer deletion, and its
        pending orders are voided instead of being retried by dunning."""
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.past_due,
            started_at=utc_now(),
            past_due_at=utc_now(),
        )
        await create_order(
            save_fixture,
            customer=customer,
            product=product,
            subscription=subscription,
            status=OrderStatus.pending,
            next_payment_attempt_at=utc_now(),
        )

        await subscription_service.cancel_customer(session, customer.id)

        await session.refresh(subscription)
        assert subscription.status == SubscriptionStatus.canceled
        assert subscription.canceled_at is not None
        assert subscription.ended_at is not None

        void_calls = [
            call_args
            for call_args in enqueue_job_mock.call_args_list
            if call_args[0][0] == "order.void_pending_orders_for_subscription"
            and call_args[0][1] == subscription.id
        ]
        assert len(void_calls) == 1, (
            "Expected the past_due subscription's pending orders to be voided, "
            f"but found {len(void_calls)} void call(s)"
        )

    async def test_paused_subscription_is_canceled(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.paused,
            started_at=utc_now(),
        )
        subscription.paused_at = utc_now()
        subscription.resumes_at = utc_now() + timedelta(days=30)
        await save_fixture(subscription)

        await subscription_service.cancel_customer(session, customer.id)

        await session.refresh(subscription)
        assert subscription.status == SubscriptionStatus.canceled
        assert subscription.ended_at is not None
        assert subscription.resumes_at is None


@pytest.mark.anyio
class TestCancelForOrganization:
    async def test_cancels_billable_without_email(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_email_mock: MagicMock,
        enqueue_job_mock: MagicMock,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        organization.status = OrganizationStatus.DENIED
        await save_fixture(organization)
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        await subscription_service.cancel_for_organization(
            session, product.organization_id
        )

        await session.refresh(subscription)
        assert subscription.status == SubscriptionStatus.canceled
        assert subscription.canceled_at is not None
        assert subscription.ended_at is not None

        # No customer-facing email is sent for an org-driven cancellation.
        enqueue_email_mock.assert_not_called()

        # Merchant side effects still happen (pending orders are voided and the
        # customer state is recomputed).
        enqueue_job_mock.assert_any_call(
            "order.void_pending_orders_for_subscription", subscription.id
        )
        enqueue_job_mock.assert_any_call(
            "customer.state_changed", subscription.customer_id
        )

    async def test_cancels_paused_subscription(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_email_mock: MagicMock,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        organization.status = OrganizationStatus.DENIED
        await save_fixture(organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.paused,
            started_at=utc_now(),
        )
        subscription.paused_at = utc_now()
        subscription.resumes_at = utc_now() + timedelta(days=30)
        await save_fixture(subscription)

        await subscription_service.cancel_for_organization(
            session, product.organization_id
        )

        await session.refresh(subscription)
        assert subscription.status == SubscriptionStatus.canceled
        assert subscription.ended_at is not None
        assert subscription.resumes_at is None
        enqueue_email_mock.assert_not_called()

    async def test_skips_already_ended_subscriptions(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_email_mock: MagicMock,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        organization.status = OrganizationStatus.DENIED
        await save_fixture(organization)
        subscription = await create_canceled_subscription(
            save_fixture,
            product=product,
            customer=customer,
            revoke=True,
        )
        ended_at = subscription.ended_at

        await subscription_service.cancel_for_organization(
            session, product.organization_id
        )

        await session.refresh(subscription)
        assert subscription.ended_at == ended_at
        enqueue_email_mock.assert_not_called()

    async def test_skips_org_not_in_cancellation_status(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_email_mock: MagicMock,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        # The org was reactivated (ACTIVE) after the daily scan enqueued the
        # job: the deferred cancellation must be a no-op.
        organization.status = OrganizationStatus.ACTIVE
        await save_fixture(organization)
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        await subscription_service.cancel_for_organization(
            session, product.organization_id
        )

        await session.refresh(subscription)
        assert subscription.status == SubscriptionStatus.active
        enqueue_email_mock.assert_not_called()

    async def test_only_cancels_target_organization(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        product: Product,
        product_organization_second: Product,
        customer: Customer,
    ) -> None:
        # Both orgs are denied; only the targeted org's subscriptions are
        # cancelled, proving the scoping is by organization id.
        organization.status = OrganizationStatus.DENIED
        organization_second.status = OrganizationStatus.DENIED
        await save_fixture(organization)
        await save_fixture(organization_second)
        other_customer = await create_customer(
            save_fixture,
            organization=organization_second,
        )
        target_subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        other_subscription = await create_active_subscription(
            save_fixture,
            product=product_organization_second,
            customer=other_customer,
        )

        await subscription_service.cancel_for_organization(
            session, product.organization_id
        )

        await session.refresh(target_subscription)
        await session.refresh(other_subscription)
        assert target_subscription.status == SubscriptionStatus.canceled
        assert other_subscription.status == SubscriptionStatus.active

    async def test_skips_concurrently_canceled_subscription(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        # A duplicate/concurrent run already cancelled the subscription, so
        # _perform_cancellation raises: the batch must skip it, not abort.
        organization.status = OrganizationStatus.DENIED
        await save_fixture(organization)
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        mocker.patch.object(
            subscription_service,
            "_perform_cancellation",
            side_effect=AlreadyCanceledSubscription(subscription),
        )

        # Must not raise.
        await subscription_service.cancel_for_organization(
            session, product.organization_id
        )

    async def test_cancels_multiple_subscriptions(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        # Every billable subscription of the org is cancelled in one batch when
        # they all fit under the batch size, not just the first one.
        organization.status = OrganizationStatus.DENIED
        await save_fixture(organization)
        first = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        second = await create_active_subscription(
            save_fixture, product=product, customer=customer_second
        )

        has_more = await subscription_service.cancel_for_organization(
            session, product.organization_id
        )

        await session.refresh(first)
        await session.refresh(second)
        assert first.status == SubscriptionStatus.canceled
        assert second.status == SubscriptionStatus.canceled
        assert has_more is False

    async def test_batches_and_signals_remaining_work(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        # With more billable subscriptions than the batch size, a single call
        # cancels only a batch and reports that work remains, so the task
        # re-enqueues itself instead of exceeding the worker time limit.
        organization.status = OrganizationStatus.DENIED
        await save_fixture(organization)
        first = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        second = await create_active_subscription(
            save_fixture, product=product, customer=customer_second
        )

        has_more = await subscription_service.cancel_for_organization(
            session, product.organization_id, batch_size=1
        )
        assert has_more is True

        await session.refresh(first)
        await session.refresh(second)
        cancelled = [
            s for s in (first, second) if s.status == SubscriptionStatus.canceled
        ]
        assert len(cancelled) == 1

        # The next run cancels the last subscription; it still reports remaining
        # work because it processed a full batch, so one final confirming run
        # follows.
        has_more = await subscription_service.cancel_for_organization(
            session, product.organization_id, batch_size=1
        )
        assert has_more is True

        await session.refresh(first)
        await session.refresh(second)
        assert first.status == SubscriptionStatus.canceled
        assert second.status == SubscriptionStatus.canceled

        # Nothing billable remains, so the loop terminates.
        has_more = await subscription_service.cancel_for_organization(
            session, product.organization_id, batch_size=1
        )
        assert has_more is False


@pytest.mark.anyio
class TestClearPendingUpdate:
    async def test_clear_pending_product_update(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        product_second: Product,
        customer: Customer,
    ) -> None:
        # Given: Subscription with a pending product update
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.next_period,
            product=product_second,
        )
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        await save_fixture(subscription)

        # When: Clear the pending update
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.clear_pending_update(
                session,
                ctx,
                subscription,
            )
        await save_fixture(updated_subscription)

        # Then: Pending update is cleared
        assert updated_subscription.pending_update is None

    async def test_clear_pending_update_no_pending(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        # Given: Subscription with no pending update
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        # When/Then: Should raise validation error
        with pytest.raises(PolarRequestValidationError) as exc_info:
            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                await subscription_service.clear_pending_update(
                    session,
                    ctx,
                    subscription,
                )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["type"] == "value_error"
        assert errors[0]["loc"] == ("body", "pending_update")
        assert "no pending update" in errors[0]["msg"]

    async def test_clear_pending_seat_update(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
    ) -> None:
        # Given: Seat-based product and subscription with a pending seat update
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=5,
        )
        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.next_period,
            seats=10,
        )
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        await save_fixture(subscription)

        # When: Clear the pending update
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            updated_subscription = await subscription_service.clear_pending_update(
                session,
                ctx,
                subscription,
            )
        await save_fixture(updated_subscription)

        # Then: Pending update is cleared
        assert updated_subscription.pending_update is None

    @pytest.mark.parametrize(
        ("scope", "keeps_migration"),
        [
            (SubscriptionPendingUpdateScope.migration, False),
            (SubscriptionPendingUpdateScope.changes, True),
        ],
    )
    async def test_clear_scope_keeps_the_other_part(
        self,
        scope: SubscriptionPendingUpdateScope,
        keeps_migration: bool,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        subscription: Subscription,
        product_second: Product,
    ) -> None:
        catalog = Catalog(
            organization=organization,
            version_hash="a" * 64,
            status=CatalogStatus.live,
            published_at=utc_now(),
        )
        await save_fixture(catalog)
        catalog_migration = CatalogMigration(organization=organization, catalog=catalog)
        await save_fixture(catalog_migration)
        pending_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.next_period,
            product=product_second,
        )
        pending_update.seats = 10
        pending_update.catalog_migration_id = catalog_migration.id
        await save_fixture(pending_update)
        subscription.pending_update = pending_update
        await save_fixture(subscription)

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.clear_pending_update(
                session, ctx, subscription, scope=scope
            )

        assert pending_update.deleted_at is None
        assert (pending_update.catalog_migration_id is not None) is keeps_migration
        assert (pending_update.product_id is not None) is keeps_migration
        assert (pending_update.seats is None) is keeps_migration


@pytest.mark.anyio
class TestFixedSeatComposition:
    """A product composing a fixed price with a seat-based price bills F + S(n)."""

    async def test_subscription_has_two_static_prices_and_combined_amount(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        product = await create_product_fixed_and_seat(
            save_fixture,
            organization=organization,
            fixed_amount=99900,
            price_per_seat=2000,
        )
        fixed_price = next(p for p in product.prices if is_fixed_price(p))
        seat_price = next(p for p in product.prices if is_seat_price(p))

        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=10,
        )

        static_prices = [
            spp
            for spp in subscription.subscription_product_prices
            if is_static_price(spp.product_price)
        ]
        assert len(static_prices) == 2
        assert subscription.amount == (
            fixed_price.price_amount + seat_price.calculate_amount(10)
        )

    async def test_cycle_emits_two_static_billing_entries(
        self,
        session: AsyncSession,
        enqueue_job_mock: MagicMock,
        webhook_service_send_mock: AsyncMock,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        product = await create_product_fixed_and_seat(
            save_fixture,
            organization=organization,
            fixed_amount=99900,
            price_per_seat=2000,
        )
        fixed_price = next(p for p in product.prices if is_fixed_price(p))
        seat_price = next(p for p in product.prices if is_seat_price(p))

        subscription = await create_subscription_with_seats(
            save_fixture,
            product=product,
            customer=customer,
            seats=10,
            scheduler_locked_at=utc_now(),
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.cycle(session, ctx, subscription)

        billing_entry_repository = BillingEntryRepository.from_session(session)
        billing_entries = await billing_entry_repository.get_pending_by_subscription(
            subscription.id
        )
        assert len(billing_entries) == 2
        assert all(
            entry.direction == BillingEntryDirection.debit for entry in billing_entries
        )

        by_price = {entry.product_price_id: entry for entry in billing_entries}
        assert by_price[fixed_price.id].amount == fixed_price.price_amount
        assert by_price[seat_price.id].amount == seat_price.calculate_amount(10)
        # The two static entries together reconstruct the combined amount F + S(n).
        assert subscription.amount == (
            fixed_price.price_amount + seat_price.calculate_amount(10)
        )


@pytest.mark.anyio
class TestNewSubscriptionNotification:
    async def test_trialing_sends_new_trial(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        mocker.patch.object(subscription_service, "_send_webhook")
        send_to_org_members_mock = mocker.patch(
            "polar.subscription.service.notifications_service.send_to_org_members"
        )
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )

        await subscription_service._on_subscription_activated(
            session, subscription, False
        )

        send_to_org_members_mock.assert_called_once()
        notif = send_to_org_members_mock.call_args.kwargs["notif"]
        assert notif.type == NotificationType.maintainer_new_trial
        assert notif.payload.subject() == (
            f"{customer.display_name} started a {product.name} trial"
        )

    async def test_active_sends_new_subscription(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        mocker.patch.object(subscription_service, "_send_webhook")
        send_to_org_members_mock = mocker.patch(
            "polar.subscription.service.notifications_service.send_to_org_members"
        )
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
        )

        await subscription_service._on_subscription_activated(
            session, subscription, False
        )

        send_to_org_members_mock.assert_called_once()
        notif = send_to_org_members_mock.call_args.kwargs["notif"]
        assert notif.type == NotificationType.maintainer_new_paid_subscription


def _cancellation_payloads(
    send_to_org_members_mock: MagicMock,
) -> list[MaintainerSubscriptionCancellationNotificationPayload]:
    payloads = []
    for call_args in send_to_org_members_mock.call_args_list:
        notif: PartialNotification = call_args.kwargs["notif"]
        if notif.type == NotificationType.maintainer_subscription_cancellation:
            assert isinstance(
                notif.payload, MaintainerSubscriptionCancellationNotificationPayload
            )
            payloads.append(notif.payload)
    return payloads


@pytest.mark.anyio
class TestCancellationNotification:
    async def test_cancel_at_period_end(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        send_to_org_members_mock = mocker.patch(
            "polar.subscription.service.notifications_service.send_to_org_members"
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service, customer_initiated=True
        ) as ctx:
            await subscription_service.cancel(
                session,
                ctx,
                subscription,
                customer_reason=CustomerCancellationReason.too_expensive,
                customer_comment="Too pricey for us",
            )

        [payload] = _cancellation_payloads(send_to_org_members_mock)
        assert payload.subject() == (
            f"{customer.display_name} canceled their {product.name} subscription"
        )
        assert payload.cancellation_reason == (CustomerCancellationReason.too_expensive)
        assert payload.cancellation_comment == "Too pricey for us"
        assert payload.cancel_at_period_end is True
        assert payload.ends_at == subscription.current_period_end

    async def test_revoke_immediately(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_benefits_grants_mock: MagicMock,
        product: Product,
        customer: Customer,
    ) -> None:
        send_to_org_members_mock = mocker.patch(
            "polar.subscription.service.notifications_service.send_to_org_members"
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service, customer_initiated=True
        ) as ctx:
            await subscription_service.revoke(session, ctx, subscription)

        [payload] = _cancellation_payloads(send_to_org_members_mock)
        assert payload.cancellation_reason is None
        assert payload.cancellation_comment is None
        assert payload.cancel_at_period_end is False

    async def test_revoke_scheduled_cancellation_does_not_notify_again(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_benefits_grants_mock: MagicMock,
        product: Product,
        customer: Customer,
    ) -> None:
        send_to_org_members_mock = mocker.patch(
            "polar.subscription.service.notifications_service.send_to_org_members"
        )
        subscription = await create_canceled_subscription(
            save_fixture,
            product=product,
            customer=customer,
            cancel_at_period_end=True,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service, customer_initiated=True
        ) as ctx:
            await subscription_service.revoke(session, ctx, subscription)

        assert _cancellation_payloads(send_to_org_members_mock) == []

    async def test_not_customer_initiated(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_benefits_grants_mock: MagicMock,
        product: Product,
        customer: Customer,
    ) -> None:
        send_to_org_members_mock = mocker.patch(
            "polar.subscription.service.notifications_service.send_to_org_members"
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service, notify_customer=False
        ) as ctx:
            await subscription_service.revoke(session, ctx, subscription)

        assert _cancellation_payloads(send_to_org_members_mock) == []
