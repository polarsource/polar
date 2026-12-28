from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from typing import Any, Literal

from pytest_mock import MockerFixture

from polar.enums import TaxBehavior
from polar.kit.encryption import EncryptedString
from polar.kit.utils import utc_now
from polar.merchant_migration import pan_transfer
from polar.merchant_migration.canonical import (
    CanonicalCollectionMethod,
    CanonicalCustomer,
    CanonicalDiscount,
    CanonicalDiscountDuration,
    CanonicalDiscountType,
    CanonicalPaymentMethod,
    CanonicalPricingScheme,
    CanonicalSubscription,
    CanonicalSubscriptionAddOn,
    CanonicalSubscriptionStatus,
    serialize,
)
from polar.merchant_migration.pan_transfer import (
    PanStepActor,
    PanStepOwner,
    PanStepTemplate,
    PanTransferMethod,
    PanTransferStep,
)
from polar.merchant_migration.repository import (
    MerchantMigrationRecordRepository,
    MerchantMigrationRepository,
)
from polar.merchant_migration.service import (
    SOURCE_CREDENTIALS_ENCRYPTION_CONTEXT,
    StripeSourceCredentials,
)
from polar.models import (
    Customer,
    MerchantMigration,
    MerchantMigrationRecord,
    Organization,
    Subscription,
)
from polar.models.merchant_migration import (
    MerchantMigrationSourcePlatform,
    MerchantMigrationStep,
)
from polar.models.merchant_migration_record import (
    MerchantMigrationCutoverStatus,
    MerchantMigrationRecordStatus,
    MerchantMigrationRecordType,
)
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_customer


async def assert_no_migrations(
    session: AsyncSession, organization: Organization
) -> None:
    """A rejected create must leave nothing behind, not even an unusable row."""
    repository = MerchantMigrationRepository.from_session(session)
    migrations = await repository.get_all(
        repository.get_base_statement().where(
            MerchantMigration.organization_id == organization.id
        )
    )
    assert len(migrations) == 0


async def record_source_ids(
    session: AsyncSession, migration: MerchantMigration
) -> set[str]:
    repository = MerchantMigrationRecordRepository.from_session(session)
    records = await repository.list_by_migration(migration.id)
    return {record.source_id for record in records}


async def build_stripe_credentials(
    migration: MerchantMigration,
    api_key: str = "rk_test_123",
    stripe_user_id: str | None = "acct_test",
) -> StripeSourceCredentials:
    """Encrypt a pasted key the same way the service does, so a fixture migration
    decrypts back to ``api_key``."""
    encrypted = await EncryptedString.encrypt(
        api_key,
        context={**SOURCE_CREDENTIALS_ENCRYPTION_CONTEXT, "id": str(migration.id)},
    )
    return StripeSourceCredentials(
        api_key_encrypted=encrypted.encrypted_value,
        stripe_user_id=stripe_user_id,
        livemode=api_key.startswith(("rk_live_", "sk_live_")),
        has_connected_accounts=False,
    )


async def build_connected_migration(
    save_fixture: SaveFixture,
    organization: Organization,
    api_key: str = "rk_test_123",
) -> MerchantMigration:
    """A Stripe migration with source credentials already stored, in a single
    INSERT (the id is pre-generated so the encrypted key binds to it)."""
    migration = MerchantMigration(
        id=MerchantMigration.generate_id(),
        organization_id=organization.id,
        source_platform=MerchantMigrationSourcePlatform.stripe,
        step=MerchantMigrationStep.source_setup,
    )
    migration.source_credentials = dict(
        await build_stripe_credentials(migration, api_key)
    )
    await save_fixture(migration)
    return migration


_STEP_ACTORS = {
    PanStepOwner.merchant: PanStepActor.merchant,
    PanStepOwner.polar_ops: PanStepActor.ops,
    PanStepOwner.stripe: PanStepActor.ops,
    PanStepOwner.provider: PanStepActor.ops,
    PanStepOwner.polar_app: PanStepActor.system,
}


def pan_step_required_inputs(template: PanStepTemplate) -> dict[str, str]:
    return {
        key: "migreq_test" if key == "stripe_migration_request_id" else "value"
        for key in template.required_inputs
    }


def pan_steps_until(
    method: PanTransferMethod, target_key: str | None
) -> list[PanTransferStep]:
    """A checklist walked forward to ``target_key``, with everything before it
    completed by whoever owns it: what the merchant would have clicked through.
    ``None`` completes every step.
    """
    steps = pan_transfer.build(method)
    while True:
        current = pan_transfer.current(steps)
        if current is None or current.key == target_key:
            return steps
        template = pan_transfer._template(method, current.key)
        steps = pan_transfer.complete(
            method,
            steps,
            current.key,
            actor=_STEP_ACTORS[current.owner],
            inputs=pan_step_required_inputs(template),
        )


async def awaiting_copy(
    save_fixture: SaveFixture,
    organization: Organization,
    source_platform: MerchantMigrationSourcePlatform,
    *,
    until: str = "stripe_copy",
) -> MerchantMigration:
    migration = MerchantMigration(
        organization=organization,
        source_platform=source_platform,
        step=MerchantMigrationStep.copy_cards,
        pan_transfer_steps=pan_steps_until(PanTransferMethod.pan_copy, until),
    )
    await save_fixture(migration)
    return migration


def canonical_discount(
    *,
    source_id: str = "coupon_1",
    name: str = "Launch",
    discount_type: CanonicalDiscountType = CanonicalDiscountType.percentage,
    duration: CanonicalDiscountDuration = CanonicalDiscountDuration.forever,
    duration_in_months: int | None = None,
    basis_points: int | None = 1000,
    amounts: dict[str, int] | None = None,
    code: str | None = "LAUNCH",
    extra_codes: int = 0,
    ends_at: datetime | None = None,
    max_redemptions: int | None = None,
    product_source_ids: list[str] | None = None,
    products_unreadable: bool = False,
) -> CanonicalDiscount:
    return CanonicalDiscount(
        source_id=source_id,
        name=name,
        discount_type=discount_type,
        duration=duration,
        duration_in_months=duration_in_months,
        basis_points=(
            basis_points if discount_type == CanonicalDiscountType.percentage else None
        ),
        amounts=amounts or {},
        code=code,
        extra_codes=extra_codes,
        ends_at=ends_at,
        max_redemptions=max_redemptions,
        product_source_ids=product_source_ids or [],
        products_unreadable=products_unreadable,
    )


def canonical_subscription(
    *,
    source_id: str = "sub_1",
    customer_source_id: str = "cus_1",
    price_source_id: str = "price_1",
    status: CanonicalSubscriptionStatus = CanonicalSubscriptionStatus.active,
    collection_method: CanonicalCollectionMethod = (
        CanonicalCollectionMethod.charge_automatically
    ),
    current_period_start: datetime | None = None,
    current_period_end: datetime | None = None,
    line_item_count: int = 1,
    quantity: int = 1,
    has_discount: bool = False,
    discount_source_ids: list[str] | None = None,
    discount_started_at: datetime | None = None,
    discount_starts: dict[str, datetime] | None = None,
    customer_discount_source_id: str | None = None,
    customer_discount_started_at: datetime | None = None,
    discount_block: str | None = None,
    cancel_at_period_end: bool = False,
    cancel_at_period_end_known: bool = False,
    cancel_at: datetime | None = None,
    has_scheduled_changes: bool = False,
    canceled_at: datetime | None = None,
    cancellation_reason: str | None = None,
    trial_end: datetime | None = None,
    stopped_for_migration: bool = False,
    latest_invoice_unpaid: bool = False,
    anchor_day: int | None = None,
    payment_method: CanonicalPaymentMethod | None = None,
    currency: str | None = "usd",
    automatic_tax: bool | None = None,
    price_tax_behavior: TaxBehavior | None = None,
    has_tax_rates: bool = False,
    tax_rate_behavior: TaxBehavior | None = None,
    tax_behavior: TaxBehavior | None = None,
    customer_balance: int | None = None,
    has_pending_invoice_items: bool = False,
    managed_payments: bool = False,
    add_on: CanonicalSubscriptionAddOn | None = None,
) -> CanonicalSubscription:
    """Renews outside the safety window, so a test only states its own field."""
    return CanonicalSubscription(
        source_id=source_id,
        customer_source_id=customer_source_id,
        price_source_id=price_source_id,
        status=status,
        collection_method=collection_method,
        current_period_start=current_period_start or utc_now() - timedelta(days=10),
        current_period_end=current_period_end or utc_now() + timedelta(days=20),
        trialing=status == CanonicalSubscriptionStatus.trialing,
        paused_collection=status == CanonicalSubscriptionStatus.paused,
        line_item_count=line_item_count,
        quantity=quantity,
        payment_method=payment_method,
        has_discount=has_discount,
        discount_source_ids=discount_source_ids or [],
        discount_started_at=discount_started_at,
        discount_starts=discount_starts or {},
        customer_discount_source_id=customer_discount_source_id,
        customer_discount_started_at=customer_discount_started_at,
        discount_block=discount_block,
        cancel_at_period_end=cancel_at_period_end,
        cancel_at_period_end_known=cancel_at_period_end_known,
        cancel_at=cancel_at,
        has_scheduled_changes=has_scheduled_changes,
        canceled_at=canceled_at,
        cancellation_reason=cancellation_reason,
        trial_end=trial_end,
        stopped_for_migration=stopped_for_migration,
        latest_invoice_unpaid=latest_invoice_unpaid,
        anchor_day=anchor_day,
        currency=currency,
        automatic_tax=automatic_tax,
        price_tax_behavior=price_tax_behavior,
        has_tax_rates=has_tax_rates,
        tax_rate_behavior=tax_rate_behavior,
        tax_behavior=tax_behavior,
        customer_balance=customer_balance,
        has_pending_invoice_items=has_pending_invoice_items,
        managed_payments=managed_payments,
        add_on=add_on,
    )


def canonical_add_on(
    *, price_source_id: str = "price_slot", quantity: int = 2
) -> CanonicalSubscriptionAddOn:
    return CanonicalSubscriptionAddOn(
        price_source_id=price_source_id,
        quantity=quantity,
        pricing_scheme=CanonicalPricingScheme.fixed,
    )


async def imported_customer(
    save_fixture: SaveFixture,
    migration: MerchantMigration,
    organization: Organization,
    *,
    source_id: str,
    own_stripe_customer_id: str | None | Literal["source"] = "source",
    copied_stripe_customer_id: str | None = None,
) -> Customer:
    email = f"{source_id}@example.com"
    customer = await create_customer(
        save_fixture,
        organization=organization,
        email=email,
        stripe_customer_id=(
            source_id if own_stripe_customer_id == "source" else own_stripe_customer_id
        ),
    )
    await save_fixture(
        MerchantMigrationRecord(
            merchant_migration=migration,
            organization=organization,
            type=MerchantMigrationRecordType.customer,
            status=MerchantMigrationRecordStatus.imported,
            source_id=source_id,
            target_id=customer.id,
            canonical=serialize(
                CanonicalCustomer(
                    source_id=source_id,
                    email=email,
                    name=None,
                    country=None,
                    stripe_customer_id=copied_stripe_customer_id,
                )
            ),
        )
    )
    return customer


async def stage_subscription_record(
    save_fixture: SaveFixture,
    migration: MerchantMigration,
    organization: Organization,
    subscription: Subscription,
    *,
    source_id: str = "sub_1",
    price_source_id: str = "price_1",
    currency: str | None = "usd",
    cutover_status: MerchantMigrationCutoverStatus | None = None,
    discount_source_ids: list[str] | None = None,
) -> MerchantMigrationRecord:
    """An imported subscription in the ledger: what the cutover reads."""
    record = MerchantMigrationRecord(
        merchant_migration=migration,
        organization=organization,
        type=MerchantMigrationRecordType.subscription,
        status=MerchantMigrationRecordStatus.imported,
        source_id=source_id,
        target_id=subscription.id,
        cutover_status=cutover_status,
        canonical=serialize(
            canonical_subscription(
                source_id=source_id,
                price_source_id=price_source_id,
                currency=currency,
                discount_source_ids=discount_source_ids,
            )
        ),
    )
    await save_fixture(record)
    return record


def copied_cards(mocker: MockerFixture, *cards: Any) -> None:
    """What `list_payment_methods` finds on Polar's Stripe account."""

    async def listed(customer: str) -> AsyncIterator[Any]:
        for card in cards:
            yield card

    mocker.patch(
        "polar.merchant_migration.cards.stripe_service.list_payment_methods",
        new=listed,
    )


MAPPING_CSV_HEADER = b"customer_id_old,source_id_old,customer_id_new,source_id_new\n"
