from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import stripe as stripe_lib
import time_machine
from pytest_mock import MockerFixture
from sqlalchemy.exc import OperationalError

from polar.benefit.grant.repository import BenefitGrantRepository
from polar.customer.repository import CustomerRepository
from polar.enums import RecurringInterval, TaxBehavior
from polar.kit.utils import utc_now
from polar.member.repository import MemberRepository
from polar.merchant_migration.canonical import (
    CanonicalAccount,
    CanonicalCollectionMethod,
    CanonicalDiscountDuration,
    CanonicalLicenseKey,
    CanonicalLicenseKeyActivation,
    CanonicalPaymentMethod,
    CanonicalPaymentMethodType,
    CanonicalPrice,
    CanonicalPricingScheme,
    CanonicalProduct,
    CanonicalRecord,
    CanonicalSubscription,
    CanonicalSubscriptionStatus,
    deserialize,
    serialize,
)
from polar.merchant_migration.cutover import CutoverOutcome, SubscriptionCutover
from polar.merchant_migration.importer import (
    _CUSTOMER_ALREADY_SUBSCRIBED,
    find_or_create_add_on_product,
)
from polar.merchant_migration.repository import MerchantMigrationRecordRepository
from polar.models import (
    Customer,
    MerchantMigration,
    MerchantMigrationRecord,
    Organization,
    Product,
    ProductPriceFixed,
    Subscription,
)
from polar.models.benefit import BenefitType
from polar.models.discount import Discount, DiscountDuration, DiscountType
from polar.models.merchant_migration import MerchantMigrationSourcePlatform
from polar.models.merchant_migration_record import (
    MerchantMigrationCutoverStatus,
    MerchantMigrationRecordStatus,
    MerchantMigrationRecordType,
)
from polar.models.organization import OrganizationStatus
from polar.models.subscription import CustomerCancellationReason, SubscriptionStatus
from polar.postgres import AsyncSession
from polar.product.repository import ProductRepository
from polar.subscription.repository import SubscriptionRepository
from polar.subscription.service import subscription as subscription_service
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_benefit,
    create_customer,
    create_discount,
    create_payment_method,
    create_product,
    create_product_price_fixed,
    create_subscription,
    set_product_benefits,
)
from tests.fixtures.stripe import build_stripe_payment_method
from tests.merchant_migration._helpers import (
    build_connected_migration,
    canonical_add_on,
    canonical_discount,
    canonical_subscription,
    copied_cards,
    pan_steps_until,
    stage_subscription_record,
)

RunCutover = Callable[["_FakeSourceAdapter"], Awaitable[CutoverOutcome]]

STOPPED_BY_US = {
    "status": CanonicalSubscriptionStatus.canceled,
    "stopped_for_migration": True,
}


async def stage_discount_record(
    save_fixture: SaveFixture,
    migration: MerchantMigration,
    organization: Organization,
    *,
    source_id: str = "coupon_1",
    status: MerchantMigrationRecordStatus = MerchantMigrationRecordStatus.imported,
    target_id: UUID | None = None,
    name: str = "Launch",
    code: str | None = "LAUNCH",
    canonical: dict[str, Any] | None = None,
) -> None:
    await save_fixture(
        MerchantMigrationRecord(
            merchant_migration=migration,
            organization=organization,
            type=MerchantMigrationRecordType.discount,
            status=status,
            source_id=source_id,
            target_id=target_id,
            canonical=(
                canonical
                if canonical is not None
                else serialize(
                    canonical_discount(source_id=source_id, name=name, code=code)
                )
            ),
        )
    )


async def _percentage_discount(
    save_fixture: SaveFixture,
    organization: Organization,
    *,
    name: str = "Launch",
    code: str = "LAUNCH",
    duration: DiscountDuration = DiscountDuration.forever,
    duration_in_months: int | None = None,
) -> Discount:
    return await create_discount(
        save_fixture,
        type=DiscountType.percentage,
        basis_points=2000,
        duration=duration,
        duration_in_months=duration_in_months,
        organization=organization,
        name=name,
        code=code,
    )


async def _discounted_pending(
    save_fixture: SaveFixture,
    pending_record: MerchantMigrationRecord,
    **fields: Any,
) -> None:
    pending_record.canonical = serialize(
        canonical_subscription(has_discount=True, **fields)
    )
    await save_fixture(pending_record)


class _FakeSourceAdapter:
    """The merchant's Stripe account: what it reports, and what got stopped."""

    def __init__(
        self,
        subscription: CanonicalSubscription | None,
        *,
        error: Exception | None = None,
        license_key: CanonicalLicenseKey | None = None,
    ) -> None:
        self._subscription = subscription
        self._error = error
        self._license_key = license_key
        self.stopped: list[str] = []
        self.period_end_stops: list[bool] = []

    async def get_subscription(self, source_id: str) -> CanonicalSubscription | None:
        if self._error is not None:
            raise self._error
        return self._subscription

    async def get_license_key(
        self, subscription: CanonicalSubscription
    ) -> CanonicalLicenseKey | None:
        return self._license_key

    async def stop_source_subscription(
        self,
        source_id: str,
        *,
        reference: str,
        cancel_at_period_end: bool = False,
    ) -> None:
        self.stopped.append(source_id)
        self.period_end_stops.append(cancel_at_period_end)

    # Unused by the cutover, but a fake that satisfies half a protocol isn't one.
    async def extract(self) -> AsyncIterator[CanonicalRecord]:
        return
        yield

    async def get_source_account(self) -> CanonicalAccount:
        return CanonicalAccount(country="US", has_connected_accounts=False)


def _source(**fields: Any) -> _FakeSourceAdapter:
    return _FakeSourceAdapter(canonical_subscription(**fields))


def _assert_left_alone(
    adapter: _FakeSourceAdapter, record: MerchantMigrationRecord
) -> None:
    assert adapter.stopped == []
    assert record.target_id is None


async def _created(
    session: AsyncSession, record: MerchantMigrationRecord
) -> Subscription:
    assert record.target_id is not None
    subscription = await SubscriptionRepository.from_session(session).get_by_id(
        record.target_id
    )
    assert subscription is not None
    return subscription


def _discounted_renewals(subscription: Subscription, renewals: int) -> list[bool]:
    """Whether each coming renewal keeps the discount, checked the way ``cycle``
    does."""
    discount = subscription.discount
    applied_at = subscription.discount_applied_at
    assert discount is not None
    assert applied_at is not None
    discounted: list[bool] = []
    period_start = subscription.current_period_end
    for _ in range(renewals):
        discounted.append(
            not discount.is_repetition_expired(
                applied_at,
                period_start,
                recurring_interval=subscription.recurring_interval,
                anchor_day=subscription.anchor_day,
            )
        )
        period_start = subscription.recurring_interval.get_next_period(
            period_start,
            subscription.anchor_day,
            subscription.recurring_interval_count,
        )
    return discounted


@pytest.fixture
async def migration(
    save_fixture: SaveFixture, organization: Organization
) -> MerchantMigration:
    return await build_connected_migration(save_fixture, organization)


@pytest.fixture
async def imported_customer(
    save_fixture: SaveFixture, organization: Organization
) -> Customer:
    return await create_customer(
        save_fixture,
        organization=organization,
        email="imported@example.com",
        stripe_customer_id="cus_1",
    )


@pytest.fixture
async def pending_record(
    save_fixture: SaveFixture,
    migration: MerchantMigration,
    organization: Organization,
    imported_customer: Customer,
    product: Product,
) -> MerchantMigrationRecord:
    await save_fixture(
        MerchantMigrationRecord(
            merchant_migration=migration,
            organization=organization,
            type=MerchantMigrationRecordType.customer,
            status=MerchantMigrationRecordStatus.imported,
            source_id="cus_1",
            target_id=imported_customer.id,
            canonical={},
        )
    )
    await save_fixture(
        MerchantMigrationRecord(
            merchant_migration=migration,
            organization=organization,
            type=MerchantMigrationRecordType.product,
            status=MerchantMigrationRecordStatus.imported,
            source_id="prod_1:month:1",
            target_id=product.id,
            canonical=serialize(
                CanonicalProduct(
                    source_id="prod_1:month:1",
                    product_source_id="prod_1",
                    name="Product",
                    recurring_interval="month",
                    recurring_interval_count=1,
                    prices=[
                        CanonicalPrice(
                            source_id="price_1",
                            currency="usd",
                            amount=1000,
                            pricing_scheme=CanonicalPricingScheme.fixed,
                        )
                    ],
                )
            ),
        )
    )
    pending = MerchantMigrationRecord(
        merchant_migration=migration,
        organization=organization,
        type=MerchantMigrationRecordType.subscription,
        status=MerchantMigrationRecordStatus.pending,
        source_id="sub_1",
        target_id=None,
        canonical=serialize(canonical_subscription()),
    )
    await save_fixture(pending)
    return pending


@pytest.fixture
async def lemon_squeezy_once_discount(
    save_fixture: SaveFixture,
    migration: MerchantMigration,
    organization: Organization,
) -> None:
    migration.source_platform = MerchantMigrationSourcePlatform.lemon_squeezy
    await save_fixture(migration)
    discount = await _percentage_discount(
        save_fixture, organization, duration=DiscountDuration.once
    )
    await stage_discount_record(
        save_fixture,
        migration,
        organization,
        target_id=discount.id,
        canonical=serialize(
            canonical_discount(
                source_id="coupon_1", duration=CanonicalDiscountDuration.once
            )
        ),
    )


@pytest.fixture
def cutover(
    session: AsyncSession,
    migration: MerchantMigration,
    pending_record: MerchantMigrationRecord,
) -> RunCutover:
    async def run(adapter: _FakeSourceAdapter) -> CutoverOutcome:
        return await SubscriptionCutover(session, migration, adapter).run(
            pending_record
        )

    return run


@pytest.mark.anyio
class TestRun:
    @pytest.mark.parametrize(
        ("canonical_kwargs", "tax"),
        [
            ({"tax_behavior": TaxBehavior.inclusive}, TaxBehavior.inclusive),
            (
                {
                    "automatic_tax": True,
                    "price_tax_behavior": TaxBehavior.exclusive,
                },
                TaxBehavior.exclusive,
            ),
        ],
    )
    async def test_creates_activates_and_stops_pending_subscription(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        imported_customer: Customer,
        canonical_kwargs: dict[str, Any],
        tax: TaxBehavior,
    ) -> None:
        pending_record.canonical = serialize(canonical_subscription(**canonical_kwargs))
        await save_fixture(pending_record)
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        adapter = _source()

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert adapter.stopped == ["sub_1"]
        assert pending_record.status == MerchantMigrationRecordStatus.imported
        subscription = await _created(session, pending_record)
        assert subscription.status == SubscriptionStatus.active
        assert subscription.customer_id == imported_customer.id
        assert subscription.payment_method_id is not None
        assert subscription.user_metadata["provider"] == "stripe"
        assert subscription.user_metadata["provider_subscription_id"] == "sub_1"
        assert subscription.tax_behavior == tax
        assert subscription.tax_exempted is False

    async def test_keeps_the_customers_license_key(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        organization: Organization,
        product: Product,
    ) -> None:
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.license_keys,
            properties={
                "prefix": None,
                "expires": None,
                "activations": None,
                "limit_usage": None,
            },
        )
        await set_product_benefits(save_fixture, product=product, benefits=[benefit])
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        enqueue_job = mocker.patch("polar.merchant_migration.benefits.enqueue_job")
        activation = CanonicalLicenseKeyActivation(
            id="16a12ab5-d7b7-442e-a2db-e9dfa14a05de", label="Ada's laptop"
        )

        outcome = await cutover(
            _FakeSourceAdapter(
                canonical_subscription(),
                license_key=CanonicalLicenseKey(
                    key="KEY-1",
                    activations=[activation],
                    expires_at=datetime(2027, 3, 1, tzinfo=UTC),
                ),
            )
        )

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        # The grant task looks the grant up by the owner member, so the seed
        # must carry it.
        owner = await MemberRepository.from_session(session).get_owner_by_customer_id(
            subscription.customer_id
        )
        assert owner is not None
        customer = await CustomerRepository.from_session(session).get_by_id(
            subscription.customer_id
        )
        assert customer is not None
        grant = await BenefitGrantRepository.from_session(
            session
        ).get_by_benefit_and_scope(
            customer, benefit, member=owner, subscription=subscription
        )
        assert grant is not None
        assert dict(grant.properties) == {"user_provided_key": "KEY-1"}
        enqueue_job.assert_called_once_with(
            "merchant_migration.keep_license_key_activations",
            benefit_grant_id=grant.id,
            activations=[{"id": activation.id, "label": "Ada's laptop"}],
            keep_expiry=False,
            expires_at=None,
        )

    async def test_price_on_a_later_imported_product_moves_onto_the_first(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        migration: MerchantMigration,
        organization: Organization,
        product: Product,
        product_second: Product,
    ) -> None:
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=migration,
                organization=organization,
                type=MerchantMigrationRecordType.product,
                status=MerchantMigrationRecordStatus.imported,
                source_id="prod_1:month:1:archived",
                target_id=product_second.id,
                created_at=utc_now() + timedelta(minutes=1),
                canonical=serialize(
                    CanonicalProduct(
                        source_id="prod_1:month:1:archived",
                        product_source_id="prod_1",
                        name="Product",
                        recurring_interval="month",
                        recurring_interval_count=1,
                        prices=[
                            CanonicalPrice(
                                source_id="price_1",
                                currency="usd",
                                amount=1000,
                                pricing_scheme=CanonicalPricingScheme.fixed,
                            )
                        ],
                        archived=True,
                    )
                ),
            )
        )
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))

        outcome = await cutover(_source())

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.product_id == product.id

    async def test_legacy_price_moves_onto_its_archived_price(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        organization: Organization,
        product: Product,
    ) -> None:
        archived = await create_product_price_fixed(
            save_fixture, product=product, amount=500, is_archived=True
        )
        product_record = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.product,
            source_id="prod_1:month:1",
        )
        assert product_record is not None
        product_record.canonical = serialize(
            CanonicalProduct(
                source_id="prod_1:month:1",
                product_source_id="prod_1",
                name="Product",
                recurring_interval="month",
                recurring_interval_count=1,
                prices=[
                    CanonicalPrice(
                        source_id="price_new",
                        currency="usd",
                        amount=1000,
                        pricing_scheme=CanonicalPricingScheme.fixed,
                        is_default=True,
                    ),
                    CanonicalPrice(
                        source_id="price_1",
                        currency="usd",
                        amount=500,
                        pricing_scheme=CanonicalPricingScheme.fixed,
                    ),
                ],
            )
        )
        await save_fixture(product_record)
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))

        outcome = await cutover(_source())

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.amount == 500
        assert [
            price.product_price_id for price in subscription.subscription_product_prices
        ] == [archived.id]

    async def test_price_from_an_older_store_currency_moves_in_that_currency(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        organization: Organization,
        product: Product,
    ) -> None:
        php_price = await create_product_price_fixed(
            save_fixture,
            product=product,
            amount=30000,
            currency="php",
            is_archived=True,
        )
        product_record = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.product,
            source_id="prod_1:month:1",
        )
        assert product_record is not None
        product_record.canonical = serialize(
            CanonicalProduct(
                source_id="prod_1:month:1",
                product_source_id="prod_1",
                name="Product",
                recurring_interval="month",
                recurring_interval_count=1,
                prices=[
                    CanonicalPrice(
                        source_id="price_new",
                        currency="usd",
                        amount=1000,
                        pricing_scheme=CanonicalPricingScheme.fixed,
                        is_default=True,
                    ),
                    CanonicalPrice(
                        source_id="price_1",
                        currency="usd",
                        amount=30000,
                        pricing_scheme=CanonicalPricingScheme.fixed,
                        active=False,
                    ),
                    CanonicalPrice(
                        source_id="price_1",
                        currency="php",
                        amount=30000,
                        pricing_scheme=CanonicalPricingScheme.fixed,
                        active=False,
                    ),
                ],
            )
        )
        await save_fixture(product_record)
        pending_record.canonical = serialize(canonical_subscription(currency="php"))
        await save_fixture(pending_record)
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))

        outcome = await cutover(_source(currency="php"))

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert (subscription.currency, subscription.amount) == ("php", 30000)
        assert [
            price.product_price_id for price in subscription.subscription_product_prices
        ] == [php_price.id]

    async def test_a_price_replaced_on_polar_keeps_the_subscriber_on_their_amount(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        organization: Organization,
        product: Product,
    ) -> None:
        replaced = await create_product_price_fixed(
            save_fixture, product=product, amount=800, is_archived=True
        )
        product_record = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.product,
            source_id="prod_1:month:1",
        )
        assert product_record is not None
        staged = deserialize(product_record.type, product_record.canonical)
        assert isinstance(staged, CanonicalProduct)
        staged.prices[0].amount = 800
        product_record.canonical = serialize(staged)
        await save_fixture(product_record)
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))

        outcome = await cutover(_source())

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.amount == 800
        assert [
            price.product_price_id for price in subscription.subscription_product_prices
        ] == [replaced.id]

    async def test_a_price_the_row_took_after_its_import_is_added_archived(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        organization: Organization,
        product: Product,
    ) -> None:
        product_record = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.product,
            source_id="prod_1:month:1",
        )
        assert product_record is not None
        staged = deserialize(product_record.type, product_record.canonical)
        assert isinstance(staged, CanonicalProduct)
        staged.prices[0].amount = 700
        product_record.canonical = serialize(staged)
        await save_fixture(product_record)
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))

        outcome = await cutover(_source())

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.product_id == product.id
        assert subscription.amount == 700
        [price] = [
            price.product_price for price in subscription.subscription_product_prices
        ]
        assert isinstance(price, ProductPriceFixed)
        assert price.is_archived is True
        await session.refresh(product, ["prices"])
        assert [
            price.price_amount
            for price in product.prices
            if isinstance(price, ProductPriceFixed)
        ] == [1000]

    async def test_a_price_polar_cannot_take_stays_on_the_source(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        organization: Organization,
    ) -> None:
        product_record = await MerchantMigrationRecordRepository.from_session(
            session
        ).get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.product,
            source_id="prod_1:month:1",
        )
        assert product_record is not None
        staged = deserialize(product_record.type, product_record.canonical)
        assert isinstance(staged, CanonicalProduct)
        staged.prices[0].amount = None
        product_record.canonical = serialize(staged)
        await save_fixture(product_record)
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        adapter = _source()

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        _assert_left_alone(adapter, pending_record)

    async def test_older_currency_price_on_an_archived_sibling_moves_in_that_currency(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        migration: MerchantMigration,
        pending_record: MerchantMigrationRecord,
        organization: Organization,
    ) -> None:
        sibling_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=RecurringInterval.month,
            is_archived=True,
            prices=[(30000, "php")],
        )
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=migration,
                organization=organization,
                type=MerchantMigrationRecordType.product,
                status=MerchantMigrationRecordStatus.imported,
                source_id="prod_1:month:1:archived",
                target_id=sibling_product.id,
                created_at=utc_now() + timedelta(hours=1),
                canonical=serialize(
                    CanonicalProduct(
                        source_id="prod_1:month:1:archived",
                        product_source_id="prod_1",
                        name="Product",
                        recurring_interval="month",
                        recurring_interval_count=1,
                        prices=[
                            CanonicalPrice(
                                source_id="price_1",
                                currency="php",
                                amount=30000,
                                pricing_scheme=CanonicalPricingScheme.fixed,
                                active=False,
                            )
                        ],
                        archived=True,
                    )
                ),
            )
        )
        pending_record.canonical = serialize(canonical_subscription(currency="php"))
        await save_fixture(pending_record)
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))

        outcome = await cutover(_source(currency="php"))

        assert outcome.status == MerchantMigrationCutoverStatus.moved, outcome
        subscription = await _created(session, pending_record)
        assert subscription.product_id == sibling_product.id

    async def test_applies_imported_discount(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        migration: MerchantMigration,
        organization: Organization,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        polar_discount = await _percentage_discount(save_fixture, organization)
        applied_at = utc_now() - timedelta(days=40)
        await stage_discount_record(
            save_fixture, migration, organization, target_id=polar_discount.id
        )
        await _discounted_pending(
            save_fixture,
            pending_record,
            discount_source_ids=["coupon_1"],
            discount_started_at=applied_at,
        )

        outcome = await cutover(
            _source(
                has_discount=True,
                discount_source_ids=["coupon_1"],
                discount_started_at=applied_at,
            )
        )

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.discount_id == polar_discount.id
        assert subscription.discount_applied_at == applied_at

    async def test_blocked_discount_stays_on_stripe(
        self,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        await _discounted_pending(
            save_fixture,
            pending_record,
            discount_block="subscription_stacked_discounts",
        )
        adapter = _source(
            has_discount=True,
            discount_block="subscription_stacked_discounts",
        )

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        assert outcome.message is not None
        assert "stacks discounts" in outcome.message
        assert "stays on Stripe" in outcome.message
        _assert_left_alone(adapter, pending_record)

    async def test_repeating_discount_does_not_use_staged_start(
        self,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        migration: MerchantMigration,
        organization: Organization,
    ) -> None:
        polar_discount = await _percentage_discount(
            save_fixture,
            organization,
            duration=DiscountDuration.repeating,
            duration_in_months=3,
        )
        await stage_discount_record(
            save_fixture,
            migration,
            organization,
            target_id=polar_discount.id,
            canonical={},
        )
        await _discounted_pending(
            save_fixture,
            pending_record,
            discount_source_ids=["coupon_1"],
            discount_started_at=utc_now() - timedelta(days=40),
        )
        adapter = _source(has_discount=True, discount_source_ids=["coupon_1"])

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        assert "when this coupon was applied" in (outcome.message or "")
        _assert_left_alone(adapter, pending_record)

    # Freeze a 30-day month. The default period is 30 days, so a 31-day month
    # puts its start and end on different days and one fewer renewal is discounted.
    @time_machine.travel("2026-06-15T00:00:00Z", tick=False)
    async def test_applies_kept_coupon_start_not_the_first_coupon(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        migration: MerchantMigration,
        organization: Organization,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        polar_discount = await _percentage_discount(
            save_fixture,
            organization,
            name="Keep",
            code="KEEP",
            duration=DiscountDuration.repeating,
            duration_in_months=3,
        )
        await stage_discount_record(
            save_fixture,
            migration,
            organization,
            source_id="coupon_ok",
            name="Keep",
            code="KEEP",
            target_id=polar_discount.id,
        )
        first_start = utc_now() - timedelta(days=90)
        kept_start = utc_now() - timedelta(days=30)
        starts = {"coupon_bad": first_start, "coupon_ok": kept_start}
        await _discounted_pending(
            save_fixture,
            pending_record,
            discount_source_ids=["coupon_bad", "coupon_ok"],
            discount_started_at=first_start,
            discount_starts=starts,
        )

        outcome = await cutover(
            _source(
                has_discount=True,
                discount_source_ids=["coupon_bad", "coupon_ok"],
                discount_started_at=first_start,
                discount_starts=starts,
            )
        )

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.discount_id == polar_discount.id
        assert _discounted_renewals(subscription, 3) == [True, True, False]

    @pytest.mark.parametrize(
        ("duration", "duration_in_months", "started_days_ago", "discounted"),
        [
            pytest.param(DiscountDuration.once, None, 3, [True, False], id="once"),
            pytest.param(
                DiscountDuration.repeating,
                3,
                3,
                [True, True, True, False],
                id="repeating added mid-period",
            ),
            pytest.param(
                DiscountDuration.repeating,
                3,
                50,
                [True, False, False],
                id="repeating nearly used up",
            ),
        ],
    )
    # Freeze a 30-day month. The default period is 30 days, so a 31-day month
    # puts its start and end on different days and one fewer renewal is discounted.
    @time_machine.travel("2026-06-15T00:00:00Z", tick=False)
    async def test_discounts_the_renewals_the_source_still_would(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        migration: MerchantMigration,
        organization: Organization,
        duration: DiscountDuration,
        duration_in_months: int | None,
        started_days_ago: int,
        discounted: list[bool],
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        polar_discount = await _percentage_discount(
            save_fixture,
            organization,
            duration=duration,
            duration_in_months=duration_in_months,
        )
        await stage_discount_record(
            save_fixture, migration, organization, target_id=polar_discount.id
        )
        started_at = utc_now() - timedelta(days=started_days_ago)
        fields: dict[str, Any] = {
            "discount_source_ids": ["coupon_1"],
            "discount_started_at": started_at,
        }
        await _discounted_pending(save_fixture, pending_record, **fields)

        outcome = await cutover(_source(has_discount=True, **fields))

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert _discounted_renewals(subscription, len(discounted)) == discounted

    @pytest.mark.usefixtures("lemon_squeezy_once_discount")
    @pytest.mark.parametrize("source_lists_it", [True, False])
    async def test_lemon_squeezy_once_discount_is_already_spent(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        source_lists_it: bool,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        fields: dict[str, Any] = {
            "discount_source_ids": ["coupon_1"],
            "discount_started_at": utc_now() - timedelta(days=3),
        }
        await _discounted_pending(save_fixture, pending_record, **fields)

        outcome = await cutover(
            _source(has_discount=True, **fields) if source_lists_it else _source()
        )

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.discount_id is None
        assert subscription.discount_applied_at is None

    @pytest.mark.usefixtures("lemon_squeezy_once_discount")
    @pytest.mark.parametrize(
        "status",
        [
            CanonicalSubscriptionStatus.trialing,
            pytest.param(
                CanonicalSubscriptionStatus.active, id="cancelled during the trial"
            ),
        ],
    )
    async def test_lemon_squeezy_once_discount_waits_for_the_trial_to_end(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        status: CanonicalSubscriptionStatus,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        trial_end = utc_now() + timedelta(days=10)
        fields: dict[str, Any] = {
            "discount_source_ids": ["coupon_1"],
            "discount_started_at": utc_now() - timedelta(days=3),
            "status": status,
            "cancel_at_period_end": status == CanonicalSubscriptionStatus.active,
            "trial_end": trial_end,
            "current_period_end": trial_end,
        }
        await _discounted_pending(save_fixture, pending_record, **fields)

        outcome = await cutover(_source(has_discount=True, **fields))

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert _discounted_renewals(subscription, 2) == [True, False]

    async def test_repeating_discount_keeps_a_renewal_after_a_short_month(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        migration: MerchantMigration,
        organization: Organization,
    ) -> None:
        """Renewing on the 30th, a 2-month coupon from Feb 5 ends Apr 5 on the
        source, so it still discounts Feb 28 and Mar 30."""
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        polar_discount = await _percentage_discount(
            save_fixture,
            organization,
            duration=DiscountDuration.repeating,
            duration_in_months=2,
        )
        await stage_discount_record(
            save_fixture, migration, organization, target_id=polar_discount.id
        )
        fields: dict[str, Any] = {
            "discount_source_ids": ["coupon_1"],
            "discount_started_at": datetime(2026, 2, 5, tzinfo=UTC),
            "current_period_start": datetime(2026, 1, 30, tzinfo=UTC),
            "current_period_end": datetime(2026, 2, 28, tzinfo=UTC),
            "anchor_day": 30,
        }
        await _discounted_pending(save_fixture, pending_record, **fields)

        with time_machine.travel("2026-02-20T00:00:00Z", tick=False):
            outcome = await cutover(_source(has_discount=True, **fields))

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert _discounted_renewals(subscription, 3) == [True, True, False]

    async def test_skips_a_coupon_end_no_month_count_lands_on(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        migration: MerchantMigration,
        organization: Organization,
        product: Product,
    ) -> None:
        """Renewing every 2 days, a 3-month coupon from Jan 30 ends Apr 30 on
        the source: Apr 29 is discounted, May 1 isn't. Only an end on Apr 29 or
        30 would say that, and no Feb 29 or 30 exists to count two months from."""
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        product.recurring_interval = RecurringInterval.day
        product.recurring_interval_count = 2
        await save_fixture(product)
        polar_discount = await _percentage_discount(
            save_fixture,
            organization,
            duration=DiscountDuration.repeating,
            duration_in_months=3,
        )
        await stage_discount_record(
            save_fixture, migration, organization, target_id=polar_discount.id
        )
        fields: dict[str, Any] = {
            "discount_source_ids": ["coupon_1"],
            "discount_started_at": datetime(2026, 1, 30, tzinfo=UTC),
            "current_period_start": datetime(2026, 4, 27, tzinfo=UTC),
            "current_period_end": datetime(2026, 4, 29, tzinfo=UTC),
        }
        await _discounted_pending(save_fixture, pending_record, **fields)
        adapter = _source(has_discount=True, **fields)

        with time_machine.travel("2026-04-27T06:00:00Z", tick=True):
            outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        assert "can't end this coupon" in (outcome.message or "")
        _assert_left_alone(adapter, pending_record)

    async def test_skips_when_discount_was_never_imported(
        self,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        await _discounted_pending(
            save_fixture, pending_record, discount_source_ids=["coupon_1"]
        )
        adapter = _source(has_discount=True, discount_source_ids=["coupon_1"])

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        assert "coupon was never imported" in (outcome.message or "")
        _assert_left_alone(adapter, pending_record)

    async def test_skips_when_source_coupon_changed(
        self,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        await _discounted_pending(
            save_fixture, pending_record, discount_source_ids=["coupon_1"]
        )
        adapter = _source(has_discount=True, discount_source_ids=["coupon_2"])

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        assert "coupon on the source changed" in (outcome.message or "")
        _assert_left_alone(adapter, pending_record)

    async def test_applies_second_coupon_when_first_was_not_imported(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        migration: MerchantMigration,
        organization: Organization,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        polar_discount = await _percentage_discount(
            save_fixture, organization, name="Keep", code="KEEP"
        )
        await stage_discount_record(
            save_fixture,
            migration,
            organization,
            source_id="coupon_bad",
            name="Bad",
            status=MerchantMigrationRecordStatus.skipped,
        )
        await stage_discount_record(
            save_fixture,
            migration,
            organization,
            source_id="coupon_ok",
            name="Keep",
            code="KEEP",
            target_id=polar_discount.id,
        )
        await _discounted_pending(
            save_fixture,
            pending_record,
            discount_source_ids=["coupon_bad", "coupon_ok"],
        )

        outcome = await cutover(
            _source(has_discount=True, discount_source_ids=["coupon_bad", "coupon_ok"])
        )

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.discount_id == polar_discount.id

    async def test_skips_when_kept_coupon_left_the_source(
        self,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        migration: MerchantMigration,
        organization: Organization,
    ) -> None:
        polar_discount = await _percentage_discount(
            save_fixture, organization, name="Keep", code="KEEP"
        )
        await stage_discount_record(
            save_fixture,
            migration,
            organization,
            source_id="coupon_bad",
            status=MerchantMigrationRecordStatus.skipped,
            canonical={},
        )
        await stage_discount_record(
            save_fixture,
            migration,
            organization,
            source_id="coupon_ok",
            target_id=polar_discount.id,
            canonical={},
        )
        await _discounted_pending(
            save_fixture,
            pending_record,
            discount_source_ids=["coupon_bad", "coupon_ok"],
        )
        adapter = _source(has_discount=True, discount_source_ids=["coupon_bad"])

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        assert "coupon on the source changed" in (outcome.message or "")
        _assert_left_alone(adapter, pending_record)

    async def test_creates_from_dependencies_imported_on_earlier_migration(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        imported_customer: Customer,
        product: Product,
    ) -> None:
        earlier = await build_connected_migration(save_fixture, organization)
        current = await build_connected_migration(save_fixture, organization)
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=earlier,
                organization=organization,
                type=MerchantMigrationRecordType.customer,
                status=MerchantMigrationRecordStatus.imported,
                source_id="cus_1",
                target_id=imported_customer.id,
                canonical={},
            )
        )
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=earlier,
                organization=organization,
                type=MerchantMigrationRecordType.product,
                status=MerchantMigrationRecordStatus.imported,
                source_id="prod_1:month:1",
                target_id=product.id,
                canonical=serialize(
                    CanonicalProduct(
                        source_id="prod_1:month:1",
                        product_source_id="prod_1",
                        name="Product",
                        recurring_interval="month",
                        recurring_interval_count=1,
                        prices=[
                            CanonicalPrice(
                                source_id="price_1",
                                currency="usd",
                                amount=1000,
                                pricing_scheme=CanonicalPricingScheme.fixed,
                            )
                        ],
                    )
                ),
            )
        )
        pending = MerchantMigrationRecord(
            merchant_migration=current,
            organization=organization,
            type=MerchantMigrationRecordType.subscription,
            status=MerchantMigrationRecordStatus.pending,
            source_id="sub_1",
            canonical=serialize(canonical_subscription()),
        )
        await save_fixture(pending)
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))

        outcome = await SubscriptionCutover(session, current, _source()).run(pending)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert pending.target_id is not None

    async def test_duplicate_pending_subscription_stays_on_source(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        imported_customer: Customer,
        product: Product,
    ) -> None:
        await create_subscription(
            save_fixture,
            product=product,
            customer=imported_customer,
            status=SubscriptionStatus.active,
        )
        adapter = _source()

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        assert "already has a live subscription" in (outcome.message or "")
        _assert_left_alone(adapter, pending_record)
        assert pending_record.status == MerchantMigrationRecordStatus.pending

    async def test_moves_and_stops_the_source(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        renewal = utc_now() + timedelta(days=20)
        adapter = _source(current_period_end=renewal)

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert adapter.stopped == ["sub_1"]
        subscription = await _created(session, pending_record)
        assert subscription.status == SubscriptionStatus.active
        assert subscription.paused_at is None
        assert subscription.current_period_end == renewal
        assert subscription.payment_method_id is not None

    async def test_finishes_a_paused_polar_subscription_from_a_crashed_cutover(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        migration: MerchantMigration,
        pending_record: MerchantMigrationRecord,
        imported_customer: Customer,
        product: Product,
    ) -> None:
        """Create-then-activate can leave a paused Polar sub if the job dies."""
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=imported_customer,
            status=SubscriptionStatus.paused,
            tax_behavior=TaxBehavior.inclusive,
            user_metadata={"provider": "stripe", "provider_subscription_id": "sub_1"},
        )
        pending_record.target_id = subscription.id
        pending_record.status = MerchantMigrationRecordStatus.imported
        pending_record.canonical = serialize(
            canonical_subscription(tax_behavior=TaxBehavior.exclusive)
        )
        await save_fixture(pending_record)
        subscription_id = subscription.id
        session.expunge_all()
        record = await session.get(MerchantMigrationRecord, pending_record.id)
        assert record is not None

        outcome = await SubscriptionCutover(session, migration, _source()).run(record)

        reloaded = await session.get(Subscription, subscription_id)
        assert reloaded is not None
        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert reloaded.status == SubscriptionStatus.active
        assert reloaded.payment_method_id is not None
        assert reloaded.tax_behavior == TaxBehavior.exclusive
        assert reloaded.tax_exempted is False

    async def test_writes_everything_before_stopping_the_source(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        migration: MerchantMigration,
        pending_record: MerchantMigrationRecord,
        imported_customer: Customer,
        product: Product,
    ) -> None:
        """A write failing after the stop would leave a customer nobody bills."""
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=imported_customer,
            status=SubscriptionStatus.paused,
            tax_behavior=TaxBehavior.inclusive,
            user_metadata={"provider": "stripe", "provider_subscription_id": "sub_1"},
        )
        pending_record.target_id = subscription.id
        pending_record.status = MerchantMigrationRecordStatus.imported
        pending_record.canonical = serialize(
            canonical_subscription(tax_behavior=TaxBehavior.exclusive)
        )
        await save_fixture(pending_record)
        adapter = _source()
        stop = adapter.stop_source_subscription
        unwritten_at_stop: list[object] = []

        async def stop_and_check(
            source_id: str, *, reference: str, cancel_at_period_end: bool = False
        ) -> None:
            unwritten_at_stop.extend([*session.new, *session.dirty])
            await stop(
                source_id,
                reference=reference,
                cancel_at_period_end=cancel_at_period_end,
            )

        mocker.patch.object(
            adapter, "stop_source_subscription", side_effect=stop_and_check
        )

        outcome = await SubscriptionCutover(session, migration, adapter).run(
            pending_record
        )

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert adapter.stopped == ["sub_1"]
        assert unwritten_at_stop == []

    async def test_charges_a_card_that_landed_after_the_card_check(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))

        outcome = await cutover(_source())

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.payment_method_id is not None

    async def test_does_not_guess_when_a_mapping_was_uploaded(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        migration: MerchantMigration,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, "verify_cards"
        )
        await save_fixture(migration)
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        adapter = _source()

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert "No copied payment method" in (outcome.message or "")
        subscription = await _created(session, pending_record)
        assert subscription.payment_method_id is None

    async def test_uses_customer_default_for_an_uncovered_subscription(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        migration: MerchantMigration,
        cutover: RunCutover,
        imported_customer: Customer,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, "verify_cards"
        )
        payment_method = await create_payment_method(save_fixture, imported_customer)
        imported_customer.default_payment_method_id = payment_method.id
        await save_fixture(imported_customer)
        await save_fixture(migration)

        outcome = await cutover(_source())

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.payment_method_id == payment_method.id

    async def test_ignores_a_bank_debit_default_for_an_uncovered_subscription(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        migration: MerchantMigration,
        cutover: RunCutover,
        imported_customer: Customer,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, "verify_cards"
        )
        payment_method = await create_payment_method(
            save_fixture, imported_customer, type="sepa_debit"
        )
        imported_customer.default_payment_method_id = payment_method.id
        await save_fixture(imported_customer)
        await save_fixture(migration)

        outcome = await cutover(_source())

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.payment_method_id is None

    async def test_sepa_subscription_with_a_card_available_falls_back_to_card(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        migration: MerchantMigration,
        cutover: RunCutover,
        imported_customer: Customer,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, "verify_cards"
        )
        card = await create_payment_method(
            save_fixture, imported_customer, processor_id="pm_card_polar"
        )
        staged = deserialize(pending_record.type, pending_record.canonical)
        assert isinstance(staged, CanonicalSubscription)
        staged.payment_method = CanonicalPaymentMethod(
            source_id="pm_sepa_original",
            type=CanonicalPaymentMethodType.sepa_debit,
        )
        pending_record.canonical = serialize(staged)
        await save_fixture(pending_record)
        await save_fixture(migration)
        assert imported_customer.default_payment_method_id is None

        outcome = await cutover(
            _source(
                payment_method=CanonicalPaymentMethod(
                    source_id="pm_sepa_original",
                    type=CanonicalPaymentMethodType.sepa_debit,
                )
            )
        )

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.payment_method_id == card.id

    async def test_uses_the_exact_mapped_method_already_in_polar(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        migration: MerchantMigration,
        cutover: RunCutover,
        imported_customer: Customer,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        migration.pan_transfer_steps = pan_steps_until(
            migration.pan_transfer_method, "verify_cards"
        )
        payment_method = await create_payment_method(
            save_fixture, imported_customer, processor_id="pm_destination"
        )
        staged = deserialize(pending_record.type, pending_record.canonical)
        assert isinstance(staged, CanonicalSubscription)
        staged.payment_method = CanonicalPaymentMethod(
            source_id=payment_method.processor_id,
            type=CanonicalPaymentMethodType.card,
        )
        pending_record.canonical = serialize(staged)
        await save_fixture(pending_record)
        await save_fixture(migration)
        get_payment_method = mocker.patch(
            "polar.merchant_migration.cards.stripe_service.get_payment_method",
            new=mocker.AsyncMock(
                side_effect=stripe_lib.InvalidRequestError("unavailable", "id")
            ),
        )

        outcome = await cutover(
            _source(
                payment_method=CanonicalPaymentMethod(
                    source_id="pm_source",
                    type=CanonicalPaymentMethodType.card,
                )
            )
        )

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.payment_method_id == payment_method.id
        get_payment_method.assert_not_awaited()

    async def test_keeps_a_running_trial_running(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        trial_end = utc_now() + timedelta(days=10)

        outcome = await cutover(
            _source(
                status=CanonicalSubscriptionStatus.trialing,
                current_period_end=trial_end,
                trial_end=trial_end,
            )
        )

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.status == SubscriptionStatus.trialing
        assert subscription.trial_end == trial_end
        assert subscription.current_period_end == trial_end

    async def test_bills_a_trial_at_its_end_not_the_period_end(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        """The scheduler converts a trial at `current_period_end`, so a source
        reporting a later period end would convert it weeks late."""
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        trial_end = utc_now() + timedelta(days=10)

        outcome = await cutover(
            _source(
                status=CanonicalSubscriptionStatus.trialing,
                current_period_end=utc_now() + timedelta(days=45),
                trial_end=trial_end,
            )
        )

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.status == SubscriptionStatus.trialing
        assert subscription.trial_end == trial_end
        assert subscription.current_period_end == trial_end

    async def test_rebuilds_a_period_the_source_reports_backwards(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        """An inverted period would feed the renewal maths."""
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        renewal = utc_now() + timedelta(days=20)
        staged = deserialize(pending_record.type, pending_record.canonical)
        assert isinstance(staged, CanonicalSubscription)
        assert staged.current_period_end is not None
        assert staged.current_period_start is not None
        known_length = staged.current_period_end - staged.current_period_start

        outcome = await cutover(
            _source(
                current_period_start=renewal + timedelta(days=10),
                current_period_end=renewal,
            )
        )

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.current_period_end == renewal
        assert subscription.current_period_start == renewal - known_length

    async def test_rebuilds_a_period_the_source_starts_in_the_future(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        renewal = utc_now() + timedelta(days=20)
        staged = deserialize(pending_record.type, pending_record.canonical)
        assert isinstance(staged, CanonicalSubscription)
        assert staged.current_period_end is not None
        assert staged.current_period_start is not None
        known_length = staged.current_period_end - staged.current_period_start

        outcome = await cutover(
            _source(
                current_period_start=renewal - timedelta(days=5),
                current_period_end=renewal,
            )
        )

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.current_period_end == renewal
        assert subscription.current_period_start == renewal - known_length

    async def test_finishes_a_move_that_already_stopped_the_source(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        """A crash between the cancellation and the commit must not read our own
        cancellation as the customer having churned."""
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        adapter = _source(**STOPPED_BY_US, current_period_end=utc_now() - timedelta(1))

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert adapter.stopped == []
        subscription = await _created(session, pending_record)
        assert subscription.status == SubscriptionStatus.active

    async def test_keeps_a_trial_the_source_no_longer_reports_as_running(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        """The source says `canceled` because we cancelled it, not the customer."""
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        trial_end = utc_now() + timedelta(days=10)

        outcome = await cutover(
            _source(**STOPPED_BY_US, current_period_end=trial_end, trial_end=trial_end)
        )

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.status == SubscriptionStatus.trialing
        assert subscription.trial_end == trial_end

    async def test_takes_the_renewal_day_from_the_source_anchor(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        """A 31st anchor reports a clamped Feb 28 period start."""
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        outcome = await cutover(
            _source(
                current_period_start=datetime(2027, 2, 28, tzinfo=UTC),
                current_period_end=datetime(2027, 3, 31, tzinfo=UTC),
                anchor_day=31,
            )
        )

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.anchor_day == 31

    async def test_finishes_a_stopped_move_with_no_card_at_all(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        """Dunning chases the card; left paused, nobody would bill them."""
        copied_cards(mocker)
        adapter = _source(**STOPPED_BY_US)

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert "No copied payment method" in (outcome.message or "")
        subscription = await _created(session, pending_record)
        assert subscription.status == SubscriptionStatus.active
        assert subscription.payment_method_id is None

    async def test_moves_an_expired_card_and_says_so(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        """A card only proves itself on a real charge, so an expired one still
        moves and the merchant is told to chase it."""
        copied_cards(
            mocker,
            build_stripe_payment_method(
                customer="cus_1",
                details={"exp_month": 6, "exp_year": 2020},
            ),
        )

        outcome = await cutover(_source())

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert "has expired" in (outcome.message or "")
        subscription = await _created(session, pending_record)
        assert subscription.status == SubscriptionStatus.active

    async def test_moves_an_india_card_and_says_so(
        self,
        mocker: MockerFixture,
        cutover: RunCutover,
    ) -> None:
        copied_cards(
            mocker,
            build_stripe_payment_method(customer="cus_1", details={"country": "IN"}),
        )

        outcome = await cutover(_source())

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert "India-issued" in (outcome.message or "")

    async def test_moves_without_a_card_and_leaves_it_to_dunning(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        """The precheck imports it with a warning, so the switch moves it too."""
        copied_cards(mocker)
        adapter = _source()

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert "No copied payment method" in (outcome.message or "")
        assert adapter.stopped == ["sub_1"]
        subscription = await _created(session, pending_record)
        assert subscription.status == SubscriptionStatus.active
        assert subscription.payment_method_id is None

    @pytest.mark.parametrize("type", ["us_bank_account", "sepa_debit"])
    async def test_moves_without_a_copied_bank_debit_and_says_so(
        self,
        type: str,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(
            mocker,
            build_stripe_payment_method(
                customer="cus_1", type=type, details={"last4": "6789"}
            ),
        )

        outcome = await cutover(
            _source(
                payment_method=CanonicalPaymentMethod(
                    source_id="pm_source",
                    type=CanonicalPaymentMethodType(type),
                    last4="6789",
                )
            )
        )

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert "can't be copied" in (outcome.message or "")
        subscription = await _created(session, pending_record)
        assert subscription.payment_method_id is None

    async def test_a_stopped_move_left_lapsed_for_months_fails(
        self,
        mocker: MockerFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        """The scheduler cycles once per period behind, so this would charge the
        customer for every period missed since."""
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        adapter = _source(
            **STOPPED_BY_US, current_period_end=utc_now() - timedelta(days=70)
        )

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.failed
        assert "every period missed since" in (outcome.message or "")
        _assert_left_alone(adapter, pending_record)

    async def test_retry_of_a_lapsed_paused_polar_subscription_still_fails(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        migration: MerchantMigration,
        pending_record: MerchantMigrationRecord,
        imported_customer: Customer,
        product: Product,
    ) -> None:
        """A previous attempt that created Polar then failed lapse must not report moved."""
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=imported_customer,
            status=SubscriptionStatus.paused,
            user_metadata={"provider": "stripe", "provider_subscription_id": "sub_1"},
        )
        pending_record.target_id = subscription.id
        pending_record.status = MerchantMigrationRecordStatus.imported
        await save_fixture(pending_record)
        adapter = _source(
            **STOPPED_BY_US, current_period_end=utc_now() - timedelta(days=70)
        )

        outcome = await SubscriptionCutover(session, migration, adapter).run(
            pending_record
        )

        assert outcome.status == MerchantMigrationCutoverStatus.failed
        assert "every period missed since" in (outcome.message or "")
        assert adapter.stopped == []
        reloaded = await session.get(Subscription, subscription.id)
        assert reloaded is not None
        assert reloaded.status == SubscriptionStatus.paused

    async def test_an_unreadable_staged_record_stops_at_that_record(
        self,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        """One bad ledger row must not raise and stall the chain."""
        pending_record.canonical = {}
        await save_fixture(pending_record)
        adapter = _source()

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        _assert_left_alone(adapter, pending_record)


@pytest.mark.anyio
class TestAlreadyLiveOnPolar:
    """Reconciling: whatever activated it, the source must not still be billing."""

    @pytest.fixture
    async def live_record(
        self,
        save_fixture: SaveFixture,
        migration: MerchantMigration,
        organization: Organization,
        product: Product,
        imported_customer: Customer,
    ) -> MerchantMigrationRecord:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=imported_customer,
            status=SubscriptionStatus.active,
            user_metadata={"provider": "stripe", "provider_subscription_id": "sub_1"},
        )
        return await stage_subscription_record(
            save_fixture, migration, organization, subscription
        )

    @pytest.fixture
    def cutover(
        self,
        session: AsyncSession,
        migration: MerchantMigration,
        live_record: MerchantMigrationRecord,
    ) -> RunCutover:
        async def run(adapter: _FakeSourceAdapter) -> CutoverOutcome:
            return await SubscriptionCutover(session, migration, adapter).run(
                live_record
            )

        return run

    async def test_a_second_run_stops_nothing_twice(self, cutover: RunCutover) -> None:
        adapter = _source(**STOPPED_BY_US)

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert adapter.stopped == []

    async def test_resumed_by_hand_still_stops_the_source(
        self, cutover: RunCutover
    ) -> None:
        """Taking "active on Polar" as proof the source stopped bills them twice."""
        adapter = _source()

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert adapter.stopped == ["sub_1"]

    async def test_resumed_by_hand_stops_the_source_before_it_collects(
        self, cutover: RunCutover
    ) -> None:
        adapter = _source(latest_invoice_unpaid=True)

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert adapter.stopped == ["sub_1"]

    async def test_source_already_gone_needs_no_reconciling(
        self, cutover: RunCutover
    ) -> None:
        adapter = _FakeSourceAdapter(None)

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert adapter.stopped == []


@pytest.mark.anyio
class TestMultipleSubscriptionsToTheSameProduct:
    """Extra per-seat or per-site licenses: one customer holding several
    subscriptions to one product on the source."""

    @pytest.fixture
    async def allow_multiple(
        self, save_fixture: SaveFixture, organization: Organization
    ) -> None:
        organization.subscription_settings = {
            **organization.subscription_settings,
            "allow_multiple_subscriptions": True,
        }
        await save_fixture(organization)

    @pytest.fixture
    async def moved_sibling(
        self,
        save_fixture: SaveFixture,
        migration: MerchantMigration,
        organization: Organization,
        product: Product,
        imported_customer: Customer,
    ) -> Subscription:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=imported_customer,
            status=SubscriptionStatus.active,
        )
        await stage_subscription_record(
            save_fixture,
            migration,
            organization,
            subscription,
            source_id="sub_0",
            cutover_status=MerchantMigrationCutoverStatus.moved,
        )
        return subscription

    @pytest.mark.parametrize(
        "platform",
        [
            MerchantMigrationSourcePlatform.stripe,
            MerchantMigrationSourcePlatform.lemon_squeezy,
        ],
    )
    async def test_moves_beside_a_sibling_imported_from_another_source_subscription(
        self,
        allow_multiple: None,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        migration: MerchantMigration,
        pending_record: MerchantMigrationRecord,
        moved_sibling: Subscription,
        platform: MerchantMigrationSourcePlatform,
    ) -> None:
        migration.source_platform = platform
        await save_fixture(migration)
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        adapter = _source()

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert adapter.stopped == ["sub_1"]
        subscription = await _created(session, pending_record)
        assert subscription.id != moved_sibling.id
        assert subscription.product_id == moved_sibling.product_id
        assert subscription.customer_id == moved_sibling.customer_id

    async def test_setting_off_keeps_the_extra_on_the_source(
        self,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        moved_sibling: Subscription,
    ) -> None:
        adapter = _source()

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        assert "already has a live subscription" in (outcome.message or "")
        assert "Allow multiple subscriptions" in (outcome.message or "")
        _assert_left_alone(adapter, pending_record)

    async def test_a_polar_signup_blocks_it_even_beside_moved_siblings(
        self,
        allow_multiple: None,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        product: Product,
        imported_customer: Customer,
        moved_sibling: Subscription,
    ) -> None:
        await create_subscription(
            save_fixture,
            product=product,
            customer=imported_customer,
            status=SubscriptionStatus.active,
        )
        adapter = _source()

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        assert outcome.message == _CUSTOMER_ALREADY_SUBSCRIBED.message
        _assert_left_alone(adapter, pending_record)

    async def test_never_imports_the_same_source_subscription_twice(
        self,
        allow_multiple: None,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        organization: Organization,
        pending_record: MerchantMigrationRecord,
        product: Product,
        imported_customer: Customer,
    ) -> None:
        """An earlier migration already moved this very source subscription."""
        earlier = await build_connected_migration(save_fixture, organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=imported_customer,
            status=SubscriptionStatus.active,
        )
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=earlier,
                organization=organization,
                type=MerchantMigrationRecordType.subscription,
                status=MerchantMigrationRecordStatus.imported,
                source_id="sub_1",
                target_id=subscription.id,
                cutover_status=MerchantMigrationCutoverStatus.moved,
                canonical=serialize(canonical_subscription()),
                deleted_at=utc_now(),
            )
        )
        adapter = _source()

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        _assert_left_alone(adapter, pending_record)

    async def test_moves_several_extras_in_one_switch_and_a_rerun_adds_none(
        self,
        allow_multiple: None,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        migration: MerchantMigration,
        organization: Organization,
        pending_record: MerchantMigrationRecord,
        product: Product,
    ) -> None:
        extras = [pending_record]
        for source_id in ("sub_2", "sub_3"):
            extra = MerchantMigrationRecord(
                merchant_migration=migration,
                organization=organization,
                type=MerchantMigrationRecordType.subscription,
                status=MerchantMigrationRecordStatus.pending,
                source_id=source_id,
                canonical=serialize(canonical_subscription(source_id=source_id)),
            )
            await save_fixture(extra)
            extras.append(extra)
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))

        for record in extras:
            adapter = _source(source_id=record.source_id)
            outcome = await SubscriptionCutover(session, migration, adapter).run(record)
            assert outcome.status == MerchantMigrationCutoverStatus.moved
            assert adapter.stopped == [record.source_id]

        for record in extras:
            adapter = _source(source_id=record.source_id, **STOPPED_BY_US)
            outcome = await SubscriptionCutover(session, migration, adapter).run(record)
            assert outcome.status == MerchantMigrationCutoverStatus.moved
            assert adapter.stopped == []

        subscription_ids = await SubscriptionRepository.from_session(
            session
        ).get_ids_by_product(product.id)
        assert sorted(subscription_ids) == sorted(
            record.target_id for record in extras if record.target_id is not None
        )

    async def test_a_failed_attempt_leaves_nothing_to_block_its_retry(
        self,
        allow_multiple: None,
        mocker: MockerFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        moved_sibling: Subscription,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        failing = _source()
        mocker.patch.object(
            failing,
            "stop_source_subscription",
            side_effect=stripe_lib.APIConnectionError("down"),
        )

        first = await cutover(failing)

        assert first.status == MerchantMigrationCutoverStatus.failed
        assert pending_record.target_id is None

        adapter = _source()
        retried = await cutover(adapter)

        assert retried.status == MerchantMigrationCutoverStatus.moved
        assert adapter.stopped == ["sub_1"]


@pytest.mark.anyio
class TestCancelAtPeriodEnd:
    """A selected ending subscription moves, and still ends on that date."""

    async def test_moves_and_keeps_the_scheduled_end(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        period_end = utc_now() + timedelta(days=20)
        adapter = _source(cancel_at_period_end=True, current_period_end=period_end)

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert adapter.stopped == ["sub_1"]
        assert adapter.period_end_stops == [True]
        subscription = await _created(session, pending_record)
        assert subscription.status == SubscriptionStatus.active
        assert subscription.cancel_at_period_end is True
        assert subscription.ends_at == period_end
        assert subscription.current_period_end == period_end
        assert subscription.ended_at is None

    async def test_moves_inside_the_renewal_safety_window(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        period_end = utc_now() + timedelta(hours=6)
        adapter = _source(cancel_at_period_end=True, current_period_end=period_end)

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.cancel_at_period_end is True
        assert subscription.ends_at == period_end
        assert subscription.ended_at is None

    async def test_retry_keeps_the_staged_end_after_the_source_was_stopped(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        period_end = utc_now() + timedelta(days=20)
        pending_record.canonical = serialize(
            canonical_subscription(
                cancel_at_period_end=True, current_period_end=period_end
            )
        )
        await save_fixture(pending_record)
        adapter = _source(**STOPPED_BY_US, current_period_end=period_end)

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert adapter.stopped == []
        subscription = await _created(session, pending_record)
        assert subscription.status == SubscriptionStatus.active
        assert subscription.cancel_at_period_end is True
        assert subscription.ends_at == period_end
        assert subscription.ended_at is None

    async def test_keeps_when_and_why_without_announcing_a_new_cancellation(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        canceled_at = utc_now() - timedelta(days=12)
        adapter = _source(
            cancel_at_period_end=True,
            canceled_at=canceled_at,
            cancellation_reason="too_expensive",
        )
        announced = mocker.spy(subscription_service, "_on_subscription_canceled")

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.canceled_at == canceled_at
        assert (
            subscription.customer_cancellation_reason
            == CustomerCancellationReason.too_expensive
        )
        announced.assert_not_called()

    async def test_retry_keeps_the_staged_date_and_reason(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        canceled_at = utc_now() - timedelta(days=12)
        pending_record.canonical = serialize(
            canonical_subscription(
                cancel_at_period_end=True,
                canceled_at=canceled_at,
                cancellation_reason="unused",
            )
        )
        await save_fixture(pending_record)
        adapter = _source(
            **STOPPED_BY_US, cancel_at_period_end=True, cancel_at_period_end_known=True
        )

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.canceled_at == canceled_at
        assert (
            subscription.customer_cancellation_reason
            == CustomerCancellationReason.unused
        )

    async def test_a_request_without_feedback_keeps_no_earlier_reason(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        pending_record.canonical = serialize(
            canonical_subscription(
                cancel_at_period_end=True,
                canceled_at=utc_now() - timedelta(days=12),
                cancellation_reason="unused",
            )
        )
        await save_fixture(pending_record)
        requested_again_at = utc_now() - timedelta(days=2)
        adapter = _source(cancel_at_period_end=True, canceled_at=requested_again_at)

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.canceled_at == requested_again_at
        assert subscription.customer_cancellation_reason is None

    async def test_live_feedback_without_a_date_replaces_the_staged_reason(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        pending_record.canonical = serialize(
            canonical_subscription(
                cancel_at_period_end=True,
                canceled_at=utc_now() - timedelta(days=12),
                cancellation_reason="unused",
            )
        )
        await save_fixture(pending_record)
        adapter = _source(
            cancel_at_period_end=True, cancellation_reason="too_expensive"
        )

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert (
            subscription.customer_cancellation_reason
            == CustomerCancellationReason.too_expensive
        )

    async def test_keeps_when_and_why_on_a_paused_polar_subscription(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        migration: MerchantMigration,
        pending_record: MerchantMigrationRecord,
        imported_customer: Customer,
        product: Product,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        period_end = utc_now() + timedelta(days=20)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=imported_customer,
            status=SubscriptionStatus.paused,
            user_metadata={"provider": "stripe", "provider_subscription_id": "sub_1"},
        )
        pending_record.target_id = subscription.id
        pending_record.status = MerchantMigrationRecordStatus.imported
        await save_fixture(pending_record)
        canceled_at = utc_now() - timedelta(days=12)
        adapter = _source(
            cancel_at_period_end=True,
            canceled_at=canceled_at,
            cancellation_reason="too_expensive",
            current_period_end=period_end,
        )

        outcome = await SubscriptionCutover(session, migration, adapter).run(
            pending_record
        )

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert adapter.period_end_stops == [True]
        await session.refresh(subscription)
        assert subscription.status == SubscriptionStatus.active
        assert subscription.canceled_at == canceled_at
        assert subscription.ends_at == period_end
        assert (
            subscription.customer_cancellation_reason
            == CustomerCancellationReason.too_expensive
        )

    async def test_renews_when_the_customer_takes_the_end_back_before_the_stop(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        adapter = _source(cancel_at_period_end=True)
        mocker.patch.object(
            adapter,
            "get_subscription",
            side_effect=[
                canonical_subscription(cancel_at_period_end=True),
                canonical_subscription(),
            ],
        )

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert adapter.period_end_stops == [False]
        subscription = await _created(session, pending_record)
        assert subscription.cancel_at_period_end is False
        assert subscription.canceled_at is None

    async def test_skips_when_the_customer_cancels_outright_before_the_stop(
        self,
        mocker: MockerFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        adapter = _source()
        mocker.patch.object(
            adapter,
            "get_subscription",
            side_effect=[
                canonical_subscription(),
                canonical_subscription(status=CanonicalSubscriptionStatus.canceled),
            ],
        )

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        _assert_left_alone(adapter, pending_record)

    async def test_renewing_subscription_stays_renewing(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))

        outcome = await cutover(_source())

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.cancel_at_period_end is False
        assert subscription.ends_at is None
        assert subscription.ended_at is None

    async def test_retry_keeps_an_end_scheduled_after_import(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        period_end = utc_now() + timedelta(days=20)
        pending_record.canonical = serialize(
            canonical_subscription(
                cancel_at_period_end=False, current_period_end=period_end
            )
        )
        await save_fixture(pending_record)
        adapter = _source(
            **STOPPED_BY_US,
            cancel_at_period_end=True,
            cancel_at_period_end_known=True,
            current_period_end=period_end,
        )

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert adapter.stopped == []
        subscription = await _created(session, pending_record)
        assert subscription.cancel_at_period_end is True
        assert subscription.ends_at == period_end
        assert subscription.ended_at is None

    async def test_retry_renews_when_the_customer_uncancelled_before_the_stop(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        period_end = utc_now() + timedelta(days=20)
        pending_record.canonical = serialize(
            canonical_subscription(
                cancel_at_period_end=True, current_period_end=period_end
            )
        )
        await save_fixture(pending_record)
        adapter = _source(
            **STOPPED_BY_US,
            cancel_at_period_end=False,
            cancel_at_period_end_known=True,
            current_period_end=period_end,
        )

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.cancel_at_period_end is False
        assert subscription.ends_at is None
        assert subscription.ended_at is None


@pytest.mark.anyio
class TestSkips:
    """Every skip leaves the source billing."""

    @pytest.mark.parametrize(
        ("source_fields", "expected_reason"),
        [
            pytest.param(
                {"status": CanonicalSubscriptionStatus.canceled},
                "cancelled on the source",
                id="canceled-after-the-import",
            ),
            pytest.param(
                {"status": CanonicalSubscriptionStatus.past_due},
                None,
                id="payment-failing",
            ),
            pytest.param(
                {"cancel_at": utc_now() + timedelta(days=60)},
                "set to end on the source",
                id="ends-on-a-set-date",
            ),
            pytest.param(
                {"has_scheduled_changes": True},
                "subscription schedule",
                id="schedule-changes-it-later",
            ),
            pytest.param(
                {"current_period_end": utc_now() + timedelta(hours=6)},
                "too soon to hand over",
                id="renewal-inside-the-safety-window",
            ),
            pytest.param(
                {"current_period_end": utc_now() - timedelta(days=2)},
                "too soon to hand over",
                id="renewal-already-past",
            ),
            pytest.param(
                {"latest_invoice_unpaid": True},
                "latest invoice on the source hasn't been paid",
                id="renewal-not-collected-yet",
            ),
            pytest.param(
                {"price_source_id": "price_upgraded"},
                "plan changed on the source",
                id="plan-changed",
            ),
            pytest.param({"line_item_count": 2}, None, id="second-line-item"),
            pytest.param(
                {"collection_method": CanonicalCollectionMethod.send_invoice},
                None,
                id="manual-invoicing",
            ),
            pytest.param(
                {"customer_balance": -500},
                "credit balance on Stripe",
                id="customer-credit-since-the-import",
            ),
            pytest.param(
                {"has_pending_invoice_items": True},
                "pending charges or credits on Stripe",
                id="pending-invoice-items-since-the-import",
            ),
            pytest.param(
                {"managed_payments": True},
                "Stripe Managed Payments",
                id="sold-through-managed-payments",
            ),
        ],
    )
    async def test_source_is_no_longer_handable(
        self,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        source_fields: dict[str, Any],
        expected_reason: str | None,
    ) -> None:
        adapter = _source(**source_fields)

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        if expected_reason is not None:
            assert expected_reason in (outcome.message or "")
        _assert_left_alone(adapter, pending_record)

    async def test_billed_currency_changed(
        self,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        adapter = _source(currency="eur")

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        assert "bills this subscription in EUR" in (outcome.message or "")
        _assert_left_alone(adapter, pending_record)

    async def test_billed_currency_unknown(
        self,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        adapter = _source(currency=None)

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        assert "couldn't read which currency" in (outcome.message or "")
        _assert_left_alone(adapter, pending_record)

    async def test_source_subscription_gone(
        self, cutover: RunCutover, pending_record: MerchantMigrationRecord
    ) -> None:
        adapter = _FakeSourceAdapter(None)

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        assert "no longer exists on the source" in (outcome.message or "")
        _assert_left_alone(adapter, pending_record)

    async def test_organization_cannot_renew_subscriptions(
        self,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        organization: Organization,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        """The renewal scheduler skips these organizations, so it would never bill."""
        organization.status = OrganizationStatus.CREATED
        organization.capabilities = {
            **organization.capabilities,
            "subscription_renewals": False,
        }
        await save_fixture(organization)
        adapter = _source()

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        assert "can't renew subscriptions" in (outcome.message or "")
        _assert_left_alone(adapter, pending_record)

    async def test_customer_deleted_on_polar(
        self,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        imported_customer: Customer,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        imported_customer.deleted_at = utc_now()
        await save_fixture(imported_customer)
        adapter = _source()

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        _assert_left_alone(adapter, pending_record)

    async def test_pending_without_dependencies_is_not_imported(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        migration: MerchantMigration,
        organization: Organization,
    ) -> None:
        record = MerchantMigrationRecord(
            merchant_migration=migration,
            organization=organization,
            type=MerchantMigrationRecordType.subscription,
            status=MerchantMigrationRecordStatus.pending,
            source_id="sub_orphan",
            canonical=serialize(canonical_subscription(source_id="sub_orphan")),
        )
        await save_fixture(record)
        adapter = _source()

        outcome = await SubscriptionCutover(session, migration, adapter).run(record)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        assert "never imported into Polar" in (outcome.message or "")
        _assert_left_alone(adapter, record)


@pytest.mark.anyio
class TestFailures:
    async def test_stripe_error_is_retryable(
        self, cutover: RunCutover, pending_record: MerchantMigrationRecord
    ) -> None:
        adapter = _FakeSourceAdapter(
            None, error=stripe_lib.APIConnectionError("Stripe is down")
        )

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.failed
        _assert_left_alone(adapter, pending_record)

    async def test_two_indistinguishable_cards_are_retryable(
        self,
        mocker: MockerFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        """Never resolved by guessing, and never at the cost of the whole run."""
        identical = {"last4": "4242", "brand": "visa", "exp_month": 4, "exp_year": 2030}
        copies = []
        for id in ("pm_copy_a", "pm_copy_b"):
            copy = build_stripe_payment_method(details=identical, customer="cus_1")
            copy.id = id
            copies.append(copy)
        copied_cards(mocker, *copies)
        adapter = _source(
            payment_method=CanonicalPaymentMethod(
                source_id="pm_on_the_source",
                type=CanonicalPaymentMethodType.card,
                **identical,  # type: ignore[arg-type]
            )
        )

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.failed
        assert "can't tell which is which" in (outcome.message or "")
        _assert_left_alone(adapter, pending_record)

    async def test_activation_failing_after_the_stop_keeps_a_retryable_paused_one(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        """Rolling back to pending would hide a customer nobody is billing."""
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        activate_imported = subscription_service.activate_imported

        async def activate_then_fail(*args: Any, **kwargs: Any) -> Subscription:
            await activate_imported(*args, **kwargs)
            raise RuntimeError("boom")

        activation = mocker.patch.object(
            subscription_service, "activate_imported", side_effect=activate_then_fail
        )
        adapter = _source()

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.failed
        assert "nobody is billing the customer" in (outcome.message or "")
        assert adapter.stopped == ["sub_1"]
        assert pending_record.status == MerchantMigrationRecordStatus.imported
        subscription = await _created(session, pending_record)
        assert subscription.status == SubscriptionStatus.paused

        activation.side_effect = activate_imported
        retry = _source(stopped_for_migration=True)

        outcome = await cutover(retry)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert retry.stopped == []
        retried = await _created(session, pending_record)
        assert retried.status == SubscriptionStatus.active

    async def test_a_stop_that_timed_out_after_cancelling_still_moves(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        adapter = _source()
        mocker.patch.object(
            adapter,
            "stop_source_subscription",
            side_effect=stripe_lib.APIConnectionError("Read timed out"),
        )
        mocker.patch.object(
            adapter,
            "get_subscription",
            side_effect=[
                canonical_subscription(),
                canonical_subscription(),
                canonical_subscription(stopped_for_migration=True),
            ],
        )

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.status == SubscriptionStatus.active

    async def test_a_stop_nobody_can_confirm_keeps_a_retryable_paused_one(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        adapter = _source()
        mocker.patch.object(
            adapter,
            "stop_source_subscription",
            side_effect=stripe_lib.APIConnectionError("Read timed out"),
        )
        mocker.patch.object(
            adapter,
            "get_subscription",
            side_effect=[
                canonical_subscription(),
                canonical_subscription(),
                stripe_lib.APIConnectionError("Stripe is down"),
            ],
        )

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.failed
        assert "may already be cancelled" in (outcome.message or "")
        assert pending_record.status == MerchantMigrationRecordStatus.imported
        subscription = await _created(session, pending_record)
        assert subscription.status == SubscriptionStatus.paused

    async def test_a_stop_that_timed_out_before_cancelling_changes_nothing(
        self,
        mocker: MockerFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        adapter = _source()
        mocker.patch.object(
            adapter,
            "stop_source_subscription",
            side_effect=stripe_lib.APIConnectionError("Read timed out"),
        )

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.failed
        assert pending_record.status == MerchantMigrationRecordStatus.pending
        _assert_left_alone(adapter, pending_record)

    async def test_an_unexpected_error_fails_the_record_not_the_run(
        self,
        mocker: MockerFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        adapter = _source()
        mocker.patch.object(
            adapter, "stop_source_subscription", side_effect=RuntimeError("boom")
        )

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.failed
        assert "Something went wrong" in (outcome.message or "")
        assert pending_record.status == MerchantMigrationRecordStatus.pending
        _assert_left_alone(adapter, pending_record)

    async def test_a_database_error_fails_the_run_so_it_retries(
        self,
        mocker: MockerFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        adapter = _source()
        mocker.patch.object(
            adapter,
            "stop_source_subscription",
            side_effect=OperationalError("SELECT 1", {}, Exception("lock timeout")),
        )

        with pytest.raises(OperationalError):
            await cutover(adapter)

    async def test_polar_subscription_no_longer_exists(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        migration: MerchantMigration,
        organization: Organization,
        product: Product,
        imported_customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=imported_customer,
            status=SubscriptionStatus.active,
        )
        record = await stage_subscription_record(
            save_fixture, migration, organization, subscription
        )
        record.target_id = uuid4()
        adapter = _source()

        outcome = await SubscriptionCutover(session, migration, adapter).run(record)

        assert outcome.status == MerchantMigrationCutoverStatus.failed
        assert "no longer exists" in (outcome.message or "")
        assert adapter.stopped == []


@pytest.mark.anyio
class TestAddOn:
    @pytest.fixture(autouse=True)
    async def add_on_record(
        self,
        save_fixture: SaveFixture,
        migration: MerchantMigration,
        organization: Organization,
        pending_record: MerchantMigrationRecord,
    ) -> None:
        await save_fixture(
            MerchantMigrationRecord(
                merchant_migration=migration,
                organization=organization,
                type=MerchantMigrationRecordType.product,
                status=MerchantMigrationRecordStatus.pending,
                source_id="prod_slot:month:1",
                canonical=serialize(
                    CanonicalProduct(
                        source_id="prod_slot:month:1",
                        product_source_id="prod_slot",
                        name="+ 1 Project",
                        recurring_interval="month",
                        recurring_interval_count=1,
                        prices=[
                            CanonicalPrice(
                                source_id="price_slot",
                                currency="usd",
                                amount=250,
                                pricing_scheme=CanonicalPricingScheme.fixed,
                            )
                        ],
                    )
                ),
            )
        )
        pending_record.canonical = serialize(
            canonical_subscription(line_item_count=2, add_on=canonical_add_on())
        )
        await save_fixture(pending_record)

    async def test_moves_onto_a_combined_product_billing_the_add_on_per_unit(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        product: Product,
    ) -> None:
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))
        adapter = _source(line_item_count=2, add_on=canonical_add_on())

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        assert adapter.stopped == ["sub_1"]
        subscription = await _created(session, pending_record)
        assert subscription.product_id != product.id
        assert subscription.units == 2
        assert sorted(
            price.amount for price in subscription.subscription_product_prices
        ) == [500, 1000]
        combined = await ProductRepository.from_session(session).get_by_id(
            subscription.product_id
        )
        assert combined is not None
        assert combined.name == product.name
        assert combined.is_archived is True

    async def test_a_later_subscriber_joins_the_existing_combined_product(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        product: Product,
    ) -> None:
        plan_price = product.prices[0]
        assert isinstance(plan_price, ProductPriceFixed)
        existing, _, _ = await find_or_create_add_on_product(
            session,
            product,
            plan_price,
            add_on_price_source_id="price_slot",
            unit_amount=250,
        )
        existing_id = existing.id
        # What the next subscriber's run sees: a row with nothing loaded yet.
        session.expire(existing)
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))

        outcome = await cutover(_source(line_item_count=2, add_on=canonical_add_on()))

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.product_id == existing_id

    async def test_moves_beside_a_plain_subscription_to_the_same_plan(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        cutover: RunCutover,
        pending_record: MerchantMigrationRecord,
        product: Product,
        imported_customer: Customer,
    ) -> None:
        await create_subscription(
            save_fixture,
            product=product,
            customer=imported_customer,
            status=SubscriptionStatus.active,
        )
        copied_cards(mocker, build_stripe_payment_method(customer="cus_1"))

        outcome = await cutover(_source(line_item_count=2, add_on=canonical_add_on()))

        assert outcome.status == MerchantMigrationCutoverStatus.moved
        subscription = await _created(session, pending_record)
        assert subscription.product_id != product.id

    async def test_add_on_changed_on_the_source_stays_there(
        self, cutover: RunCutover, pending_record: MerchantMigrationRecord
    ) -> None:
        adapter = _source(line_item_count=2, add_on=canonical_add_on(quantity=3))

        outcome = await cutover(adapter)

        assert outcome.status == MerchantMigrationCutoverStatus.skipped
        assert "plan changed on the source" in (outcome.message or "")
        _assert_left_alone(adapter, pending_record)
