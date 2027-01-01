"""The cutover: Polar creates subscriptions immediately before taking over billing.

Every check runs before the source is stopped, so a subscription that fails one
stays there.
"""

import contextlib
from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from uuid import UUID

import stripe as stripe_lib
import structlog
from dateutil.relativedelta import relativedelta
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import joinedload, noload, selectinload

from polar.benefit.grant.repository import BenefitGrantRepository
from polar.benefit.repository import BenefitRepository
from polar.customer.repository import CustomerRepository
from polar.discount.repository import DiscountRepository
from polar.enums import PaymentProcessor
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.member.service import member_service
from polar.models import (
    BenefitGrant,
    Customer,
    Discount,
    MerchantMigration,
    MerchantMigrationRecord,
    PaymentMethod,
    Product,
    ProductPriceUnit,
    Subscription,
)
from polar.models.benefit import BenefitType
from polar.models.discount import DiscountDuration
from polar.models.merchant_migration import MerchantMigrationSourcePlatform
from polar.models.merchant_migration_record import (
    MerchantMigrationCutoverStatus,
    MerchantMigrationRecordStatus,
)
from polar.models.subscription import CustomerCancellationReason, SubscriptionStatus
from polar.payment_method.repository import PaymentMethodRepository
from polar.postgres import AsyncSession
from polar.product.repository import ProductRepository
from polar.subscription.repository import SubscriptionRepository
from polar.subscription.service import subscription as subscription_service
from polar.worker import JobQueueManager

from .adapters import SourceAdapter
from .benefits import kept_key_properties, queue_kept_key_state
from .canonical import (
    CanonicalDiscountDuration,
    CanonicalProduct,
    CanonicalSubscription,
    CanonicalSubscriptionAddOn,
    CanonicalSubscriptionStatus,
    deserialize,
    discount_started_at_for,
)
from .card_status import MerchantMigrationCardStatus, card_status
from .cards import CARD_TYPE, AmbiguousCopiedCard, link_payment_method
from .importer import (
    _CUSTOMER_ALREADY_SUBSCRIBED,
    create_imported_subscription,
    find_or_add_imported_price,
    find_or_create_add_on_product,
)
from .precheck import (
    _SUBSCRIPTION_ADD_ON_PRICE_MISSING_REASON,
    add_on_unit_amount,
    kept_discount_source_id,
    subscription_import_reason,
)
from .repository import MerchantMigrationRecordRepository

log: Logger = structlog.get_logger()

# Renewing sooner than this stays on the source: once it has charged, the next
# period opens up and the cutover can be retried.
RENEWAL_SAFETY_WINDOW = timedelta(hours=24)

MIGRATABLE_SOURCE_STATUSES = frozenset(
    {CanonicalSubscriptionStatus.active, CanonicalSubscriptionStatus.trialing}
)

_MINIMUM_PERIOD = timedelta(days=1)

# Re-read under the lock, so anything the activation decides on belongs here.
_LOCKED_COLUMNS = ["status", "current_period_start", "current_period_end"]

_GONE = "It no longer exists on the source, so there is nothing to take over."
_SOURCE_CANCELED = (
    "It was cancelled on the source after the import, so Polar won't start billing it."
)
_SOURCE_NOT_LIVE = (
    "The source reports it as `{status}`, which isn't a healthy subscription "
    "Polar can take billing over from."
)
_PLAN_CHANGED = (
    "The plan changed on the source since the import, so the imported "
    "subscription no longer matches. Re-run the import for this customer."
)
_CURRENCY_CHANGED = (
    "The source bills this subscription in {source_currency}, but it was "
    "imported in {imported_currency}. Polar won't take billing over in the "
    "wrong currency. Re-run the import for this customer."
)
_CURRENCY_UNKNOWN = (
    "Polar couldn't read which currency the source bills this subscription "
    "in, so it won't take billing over. Try again later."
)
_DISCOUNT_CHANGED = (
    "The coupon on the source changed since the import, so Polar won't take "
    "billing over at a different price. Re-run the import for this customer."
)
_ADD_ON_DISCOUNT_RESTRICTED = (
    "This subscription's coupon only applies to some products, and Polar would "
    "discount the plan and its add-on together. It stays on the source rather "
    "than renewing at a different price."
)
_DISCOUNT_NOT_IMPORTED = (
    "This subscription's coupon was never imported into Polar, so taking it "
    "over would renew at full price. Re-run the import for this customer."
)
_DISCOUNT_MISSING_START = (
    "The source doesn't say when this coupon was applied, so Polar can't "
    "continue its remaining duration. It stays on the source."
)
_DISCOUNT_END_UNREPRESENTABLE = (
    "Polar can't end this coupon on the same renewal the source does, so it "
    "would discount a renewal the source charges in full. It stays on the source."
)
_NO_PAYMENT_METHOD = (
    "No copied payment method has landed on Polar for this customer. Unless "
    "they have a default one by the next renewal, it fails and goes to dunning."
)
_NOT_COPYABLE = (
    "It renews with a payment method that can't be copied to Polar. Its next "
    "renewal fails and goes to dunning unless the customer re-enters their "
    "billing details first."
)
_NOT_PAUSED = "It isn't paused in Polar any more, so it was left alone."
_CARD_EXPIRED = (
    "The copied card has expired, so the first Polar renewal will fail and go to "
    "dunning. The customer needs to enter a new one."
)
_INDIA_CARD = (
    "The copied card is India-issued. India requires a mandate for recurring "
    "charges, and it didn't move with the card, so the first Polar renewal will "
    "fail and go to dunning. The customer needs to add another payment method."
)
_UNREADABLE = (
    "We can't read what was imported for this subscription, so we can't tell "
    "whether it still matches the source. Re-run the import for this customer."
)
_ALLOW_MULTIPLE_HINT = (
    "If they hold several on purpose, turn on Allow multiple subscriptions and "
    "switch it again."
)
_CUSTOMER_DELETED = "The Polar customer was deleted, so it can't be billed."
_SUBSCRIPTION_GONE = "The imported Polar subscription no longer exists."
_NOT_IMPORTED = (
    "It was never imported into Polar, so there is nothing to switch on. Re-run "
    "the import for this customer."
)
_STOPPED_NOT_ACTIVATED = (
    "It was cancelled on the source but couldn't be switched on in Polar, so "
    "nobody is billing the customer. Retry the move to switch it on."
)
_STOP_UNCONFIRMED = (
    "The source didn't confirm the cancellation, so it may already be cancelled "
    "there with nobody billing the customer. Retry the move to finish it."
)
_UNEXPECTED = (
    "Something went wrong while switching it over. Retry the move, or contact "
    "support if it keeps failing."
)
_LAPSED = (
    "It was stopped on the source more than one renewal ago, so switching it on "
    "now would bill the customer for every period missed since. Contact support "
    "to set its next billing date first."
)
_INVOICE_UNPAID = (
    "Its latest invoice on the source hasn't been paid yet. Moving it now could "
    "lose that payment, so retry once the source has collected it."
)
_RENEWALS_DISABLED = (
    "Your organization can't renew subscriptions yet, so Polar wouldn't bill "
    "this one after taking it over. It stays on the source until your account "
    "is active."
)


@dataclass(frozen=True)
class CutoverOutcome:
    status: MerchantMigrationCutoverStatus
    # Why it didn't move, or what to chase on one that did.
    message: str | None = None


@dataclass(frozen=True)
class ImportedDiscount:
    discount: Discount | None = None
    skip: str | None = None
    applied_at: datetime | None = None


def _imported_discount_at(
    discount: Discount,
    started_at: datetime | None,
    first_renewal: datetime | None,
    product: Product,
    anchor_day: int | None,
) -> ImportedDiscount:
    """The ``discount_applied_at`` that makes Polar discount the renewals the
    source still would.

    Polar counts a discount from the start of the first period it discounted.
    The source doesn't: a ``once`` coupon still attached hasn't discounted an
    invoice yet, and a ``repeating`` one discounts every invoice before
    ``start + N months``, wherever that start falls in the period.
    """
    if started_at is None or first_renewal is None:
        return ImportedDiscount(discount=discount, applied_at=started_at)
    if discount.duration == DiscountDuration.once:
        return ImportedDiscount(discount=discount, applied_at=first_renewal)
    months = discount.duration_in_months
    interval = product.recurring_interval
    if (
        discount.duration != DiscountDuration.repeating
        or months is None
        or interval is None
    ):
        return ImportedDiscount(discount=discount, applied_at=started_at)

    source_end = started_at + relativedelta(months=months)
    anchor = anchor_day or first_renewal.day
    last_discounted: datetime | None = None
    renewal = first_renewal
    while renewal < source_end:
        last_discounted = renewal
        renewal = interval.get_next_period(
            renewal, anchor, product.recurring_interval_count or 1
        )
    if last_discounted is None:
        return ImportedDiscount(discount=discount, applied_at=started_at)

    applied_at = last_discounted - relativedelta(months=months - 1)
    # Going back to a shorter month clamps the day, so counting the months forward
    # again can end before the renewal it has to keep.
    while discount.is_repetition_expired(
        applied_at, last_discounted, recurring_interval=interval, anchor_day=anchor
    ):
        applied_at += timedelta(days=1)
    # Renewals a day apart can fall in a gap no month count lands in.
    if not discount.is_repetition_expired(
        applied_at, renewal, recurring_interval=interval, anchor_day=anchor
    ):
        return ImportedDiscount(skip=_DISCOUNT_END_UNREPRESENTABLE)
    return ImportedDiscount(discount=discount, applied_at=applied_at)


def _without_discounts(
    subscription: CanonicalSubscription, source_ids: set[str]
) -> CanonicalSubscription:
    kept = [
        source_id
        for source_id in subscription.discount_source_ids
        if source_id not in source_ids
    ]
    return replace(subscription, discount_source_ids=kept, has_discount=bool(kept))


def _add_on_terms(subscription: CanonicalSubscription) -> tuple[str, int] | None:
    add_on = subscription.add_on
    if add_on is None:
        return None
    return add_on.price_source_id, add_on.quantity


def _moved(message: str | None = None) -> CutoverOutcome:
    return CutoverOutcome(MerchantMigrationCutoverStatus.moved, message)


def _already_subscribed_reason(allow_multiple: bool) -> str:
    if allow_multiple:
        return _CUSTOMER_ALREADY_SUBSCRIBED.message
    return f"{_CUSTOMER_ALREADY_SUBSCRIBED.message} {_ALLOW_MULTIPLE_HINT}"


def _skip(reason: str) -> CutoverOutcome:
    return CutoverOutcome(MerchantMigrationCutoverStatus.skipped, reason)


def _fail(reason: str) -> CutoverOutcome:
    return CutoverOutcome(MerchantMigrationCutoverStatus.failed, reason)


def _ends_at_period_end(
    source: CanonicalSubscription, staged: CanonicalSubscription | None
) -> bool:
    """Whether Polar should keep a scheduled end instead of renewing.

    The live source wins. Stopping it clears Stripe's flag, so the stop comment
    records the value and a retry reads that (``cancel_at_period_end_known``).
    An older stop has no comment; the import snapshot is the fallback.
    """
    if source.cancel_at_period_end:
        return True
    if source.stopped_for_migration and source.cancel_at_period_end_known:
        return False
    return bool(
        source.stopped_for_migration
        and staged is not None
        and staged.cancel_at_period_end
    )


@dataclass(frozen=True)
class _ScheduledEnd:
    canceled_at: datetime
    reason: CustomerCancellationReason | None


def _scheduled_end(
    source: CanonicalSubscription, staged: CanonicalSubscription
) -> _ScheduledEnd | None:
    """The end the customer asked for on the source, and when and why. The stop
    overwrites that date and reason there, so a retry reads the import's.

    Both come from one snapshot: a request re-made without feedback must not
    inherit the reason of one the customer took back."""
    if not _ends_at_period_end(source, staged):
        return None
    pending = (
        source
        if source.cancel_at_period_end and not source.stopped_for_migration
        else staged
    )
    reason = pending.cancellation_reason
    return _ScheduledEnd(
        canceled_at=pending.canceled_at or utc_now(),
        reason=CustomerCancellationReason(reason)
        if reason is not None and reason in CustomerCancellationReason
        else None,
    )


class SubscriptionCutover:
    """Cuts one imported subscription over, or explains why it didn't."""

    def __init__(
        self,
        session: AsyncSession,
        migration: MerchantMigration,
        adapter: SourceAdapter,
    ) -> None:
        self.session = session
        self.migration = migration
        self.adapter = adapter
        self.subscription_repository = SubscriptionRepository.from_session(session)
        self.customer_repository = CustomerRepository.from_session(session)
        self.product_repository = ProductRepository.from_session(session)
        self.discount_repository = DiscountRepository.from_session(session)
        self.record_repository = MerchantMigrationRecordRepository.from_session(session)

    async def run(self, record: MerchantMigrationRecord) -> CutoverOutcome:
        try:
            async with self._savepoint():
                return await self._run(record)
        except DBAPIError:
            # The session may be gone with it: fail the job so it retries.
            raise
        except Exception as e:
            # The savepoint expired it on the way out.
            await self.session.refresh(record)
            return self._failure(record, e)

    def _failure(self, record: MerchantMigrationRecord, e: Exception) -> CutoverOutcome:
        if isinstance(e, AmbiguousCopiedCard):
            # Recorded rather than raised: one customer must not stop the run.
            log.warning(
                "merchant_migration.cutover.card_resolution_error",
                migration_id=self.migration.id,
                record_id=record.id,
                subscription_id=record.target_id,
                error=str(e),
            )
            return _fail(str(e))
        if isinstance(e, stripe_lib.StripeError):
            # Failed, not skipped: nothing here is this subscription's fault.
            log.warning(
                "merchant_migration.cutover.stripe_error",
                migration_id=self.migration.id,
                record_id=record.id,
                source_id=record.source_id,
                error=str(e),
            )
            return _fail(e.user_message or str(e))
        log.error(
            "merchant_migration.cutover.unexpected_error",
            migration_id=self.migration.id,
            record_id=record.id,
            source_id=record.source_id,
            exc_info=e,
        )
        return _fail(_UNEXPECTED)

    @contextlib.asynccontextmanager
    async def _savepoint(self) -> AsyncIterator[None]:
        with JobQueueManager.get().discard_on_error():
            async with self.session.begin_nested():
                yield

    async def _run(self, record: MerchantMigrationRecord) -> CutoverOutcome:
        if record.target_id is None:
            return await self._create_and_activate(record)
        return await self._activate_existing(record, record.target_id)

    async def _activate_existing(
        self, record: MerchantMigrationRecord, target_id: UUID
    ) -> CutoverOutcome:
        subscription = await self._load_subscription(target_id)
        if subscription is None:
            return _fail(_SUBSCRIPTION_GONE)
        if SubscriptionStatus.is_active(subscription.status):
            return await self._reconcile_active(record)
        if subscription.status != SubscriptionStatus.paused:
            return _skip(_NOT_PAUSED)

        customer = subscription.customer
        if customer.is_deleted:
            return _skip(_CUSTOMER_DELETED)

        source = await self.adapter.get_subscription(record.source_id)
        if source is None:
            return _skip(_GONE)

        # We cancelled it ourselves, in an attempt that died before it committed.
        # The checks below would read that as the customer churning and skip for
        # good, leaving them cancelled on the source and paused here.
        already_stopped = source.stopped_for_migration
        if not already_stopped:
            # The renewal scheduler filters on this, so taking the subscription
            # over would cancel it on the source and then never bill it.
            if not subscription.organization.can_renew_subscriptions:
                return _skip(_RENEWALS_DISABLED)
            reason = await self._source_reason(source, record, subscription.currency)
            if reason is not None:
                return _skip(reason)

        # Behind the gate above because resolving writes: it upserts the copied
        # methods and may set the customer's default.
        payment_method = await self._resolve_payment_method(record, customer, source)
        if already_stopped:
            if subscription.is_period_lapsed(self._period_end(source, subscription)):
                return _fail(_LAPSED)
        else:
            reread = await self._reread_source(record, subscription.currency)
            if isinstance(reread, CutoverOutcome):
                return reread
            source = reread

        # Locked only now: the portal takes this same row lock, and everything
        # above spends seconds in Stripe. Bailing here is still free.
        await self.session.refresh(subscription, _LOCKED_COLUMNS, with_for_update=True)
        if subscription.status != SubscriptionStatus.paused:
            return _skip(_NOT_PAUSED)

        try:
            staged = deserialize(record.type, record.canonical)
        except KeyError, TypeError, ValueError:
            staged = None
        if not isinstance(staged, CanonicalSubscription):
            # The merchant pin lives only on the staged row. The live source
            # has no copy of it, so guessing a default would bill the wrong tax.
            # A retry that already cancelled the source must not look skipped.
            return _fail(_UNREADABLE) if already_stopped else _skip(_UNREADABLE)
        subscription.tax_behavior = staged.import_tax_behavior()
        subscription.tax_exempted = False
        # Read before the source stop: an immediate cancel clears the flag.
        scheduled_end = _scheduled_end(source, staged)

        return await self._hand_over(
            record,
            subscription,
            source,
            payment_method,
            already_stopped=already_stopped,
            scheduled_end=scheduled_end,
        )

    async def _hand_over(
        self,
        record: MerchantMigrationRecord,
        subscription: Subscription,
        source: CanonicalSubscription,
        payment_method: PaymentMethod | None,
        *,
        already_stopped: bool,
        scheduled_end: _ScheduledEnd | None,
    ) -> CutoverOutcome:
        """Stop the source, then switch the Polar subscription on.

        Past the stop nothing may raise: the paused subscription and its ledger
        row have to commit, so a retry picks up a customer nobody is billing.
        """
        await self.session.flush()
        if not already_stopped:
            unconfirmed = await self._stop_source(
                record, cancel_at_period_end=scheduled_end is not None
            )
            if unconfirmed is not None:
                return unconfirmed

        try:
            async with self._savepoint():
                current_period_start, current_period_end = self._period(
                    source, subscription
                )
                await subscription_service.activate_imported(
                    self.session,
                    subscription,
                    current_period_start=current_period_start,
                    current_period_end=current_period_end,
                    trial_end=self._trial_end(source),
                    anchor_day=source.anchor_day,
                    payment_method=payment_method,
                    provider=self.migration.source_platform,
                    provider_subscription_id=record.source_id,
                    canceled_at=scheduled_end.canceled_at if scheduled_end else None,
                    customer_cancellation_reason=scheduled_end.reason
                    if scheduled_end
                    else None,
                )
        except Exception:
            log.exception(
                "merchant_migration.cutover.stopped_but_unfinished",
                migration_id=self.migration.id,
                record_id=record.id,
                source_id=record.source_id,
            )
            return _fail(_STOPPED_NOT_ACTIVATED)
        log.info(
            "merchant_migration.cutover.moved",
            migration_id=self.migration.id,
            subscription_id=subscription.id,
            source_id=record.source_id,
        )
        return _moved(self._card_note(payment_method, source))

    async def _stop_source(
        self, record: MerchantMigrationRecord, *, cancel_at_period_end: bool
    ) -> CutoverOutcome | None:
        """Cancel on the source; an outcome only when it may have happened unseen.

        A timeout or a Stripe 5xx can land after Stripe cancelled, so read back
        before treating it as nothing happened.
        """
        try:
            await self.adapter.stop_source_subscription(
                record.source_id,
                reference=str(self.migration.id),
                cancel_at_period_end=cancel_at_period_end,
            )
        except stripe_lib.APIConnectionError, stripe_lib.APIError:
            try:
                source = await self.adapter.get_subscription(record.source_id)
            except Exception:
                log.exception(
                    "merchant_migration.cutover.stop_unconfirmed",
                    migration_id=self.migration.id,
                    record_id=record.id,
                    source_id=record.source_id,
                )
                return _fail(_STOP_UNCONFIRMED)
            if source is None or not source.stopped_for_migration:
                raise
        return None

    async def _create_and_activate(
        self, record: MerchantMigrationRecord
    ) -> CutoverOutcome:
        try:
            staged = deserialize(record.type, record.canonical)
        except KeyError, TypeError, ValueError:
            return _skip(_NOT_IMPORTED)
        if not isinstance(staged, CanonicalSubscription):
            return _skip(_NOT_IMPORTED)

        customer_record = await self.record_repository.get_imported_customer_dependency(
            self.migration.organization_id, staged.customer_source_id
        )
        product_record = await self.record_repository.get_imported_product_dependency(
            self.migration.organization_id, staged.price_source_id, staged.currency
        )
        if (
            customer_record is None
            or customer_record.target_id is None
            or product_record is None
            or product_record.target_id is None
        ):
            return _skip(_NOT_IMPORTED)

        customer = await self.customer_repository.get_by_id(
            customer_record.target_id, include_deleted=True
        )
        product = await self.product_repository.get_by_id_and_organization(
            product_record.target_id,
            self.migration.organization_id,
            options=(
                selectinload(Product.prices),
                selectinload(Product.all_prices),
                joinedload(Product.organization),
            ),
        )
        if customer is None or product is None:
            return _skip(_NOT_IMPORTED)
        if customer.is_deleted:
            return _skip(_CUSTOMER_DELETED)

        source = await self.adapter.get_subscription(record.source_id)
        if source is None:
            return _skip(_GONE)
        already_stopped = source.stopped_for_migration
        if not already_stopped:
            if not product.organization.can_renew_subscriptions:
                return _skip(_RENEWALS_DISABLED)
            reason = await self._source_reason(source, record, staged.currency)
            if reason is not None:
                return _skip(reason)

        # Read at switch time: the merchant may have changed it since preparing.
        allow_multiple = product.organization.allow_multiple_subscriptions
        # An add-on subscription lands on its combined product, checked below.
        if staged.add_on is None and await self._already_subscribed(
            record, customer, product, allow_multiple=allow_multiple
        ):
            return _skip(_already_subscribed_reason(allow_multiple))

        imported = await self._imported_discount(source, staged, product)
        if imported.skip is not None:
            return _skip(imported.skip)

        payment_method = await self._resolve_payment_method(record, customer, source)
        if not already_stopped:
            reread = await self._reread_source(record, staged.currency)
            if isinstance(reread, CutoverOutcome):
                return reread
            source = reread

        try:
            canonical_product = deserialize(
                product_record.type, product_record.canonical
            )
        except KeyError, TypeError, ValueError:
            return _skip(_NOT_IMPORTED)
        if not isinstance(canonical_product, CanonicalProduct):
            return _skip(_NOT_IMPORTED)
        price = await find_or_add_imported_price(
            self.session, product, canonical_product, staged
        )
        if price is None:
            return _skip(_NOT_IMPORTED)

        if already_stopped and self._period_is_lapsed(source, product):
            return _fail(_LAPSED)

        add_on_price: ProductPriceUnit | None = None
        if staged.add_on is not None:
            add_on_product = await self._staged_add_on_product(staged.add_on)
            if add_on_product is None:
                return _skip(_SUBSCRIPTION_ADD_ON_PRICE_MISSING_REASON)
            unit_amount = add_on_unit_amount(staged, [add_on_product])
            if unit_amount is None:
                return _skip(_SUBSCRIPTION_ADD_ON_PRICE_MISSING_REASON)
            product, price, add_on_price = await find_or_create_add_on_product(
                self.session,
                product,
                price,
                add_on_price_source_id=staged.add_on.price_source_id,
                unit_amount=unit_amount,
            )

        customer = await self.customer_repository.get_by_id(
            customer.id, include_deleted=True, for_update=True
        )
        if customer is None or customer.is_deleted:
            return _skip(_CUSTOMER_DELETED)
        # Re-check under the lock: another cutover may have created one while
        # this worker resolved the payment method.
        if await self._already_subscribed(
            record, customer, product, allow_multiple=allow_multiple
        ):
            return _skip(_already_subscribed_reason(allow_multiple))

        subscription = await create_imported_subscription(
            self.session,
            replace(staged, discount_started_at=imported.applied_at),
            product,
            price,
            customer,
            provider=self.migration.source_platform,
            discount=imported.discount,
            add_on_price=add_on_price,
        )
        await self.record_repository.update(
            record,
            update_dict={
                "target_id": subscription.id,
                "status": MerchantMigrationRecordStatus.imported,
                "error": None,
            },
            flush=True,
        )
        await self._keep_license_key(source, customer, product, subscription)

        # Read before the source stop: an immediate cancel clears the flag.
        scheduled_end = _scheduled_end(source, staged)
        return await self._hand_over(
            record,
            subscription,
            source,
            payment_method,
            already_stopped=already_stopped,
            scheduled_end=scheduled_end,
        )

    async def _already_subscribed(
        self,
        record: MerchantMigrationRecord,
        customer: Customer,
        product: Product,
        *,
        allow_multiple: bool,
    ) -> bool:
        """Whether a live subscription to the product blocks this one.

        With multiple subscriptions allowed, the ones moved from other source
        subscriptions don't: they are the customer's extra seats or licenses.
        One started on Polar still does, so a customer who signed up again
        isn't billed twice."""
        live = await self.subscription_repository.get_live_ids_by_customer_and_product(
            customer.id, product.id
        )
        if not live or not allow_multiple:
            return bool(live)
        siblings = (
            await self.record_repository.get_subscriptions_imported_from_other_sources(
                self.migration.organization_id, live, record.source_id
            )
        )
        return not siblings.issuperset(live)

    async def _keep_license_key(
        self,
        source: CanonicalSubscription,
        customer: Customer,
        product: Product,
        subscription: Subscription,
    ) -> None:
        """Seed the subscription's license key grant with the key the customer
        already has. Activating it then grants that key instead of a new one."""
        benefit = await BenefitRepository.from_session(
            self.session
        ).get_by_product_and_type(product.id, BenefitType.license_keys)
        if benefit is None:
            return
        license_key = await self.adapter.get_license_key(source)
        properties = await kept_key_properties(
            self.session, product.organization_id, license_key
        )
        if not properties:
            return
        # The grant task looks the grant up by the customer's owner member.
        if customer.email is None:
            return
        member = await member_service.create_owner_member(
            self.session, customer, product.organization
        )
        if member is None:
            return
        grant = await BenefitGrantRepository.from_session(self.session).create(
            BenefitGrant(
                customer=customer,
                benefit=benefit,
                member=member,
                subscription=subscription,
                properties=properties,
            ),
            flush=True,
        )
        queue_kept_key_state(grant, benefit, license_key)

    async def _staged_add_on_product(
        self, add_on: CanonicalSubscriptionAddOn
    ) -> CanonicalProduct | None:
        record = await self.record_repository.get_product_by_price(
            self.migration.organization_id, add_on.price_source_id
        )
        if record is None:
            return None
        try:
            product = deserialize(record.type, record.canonical)
        except KeyError, TypeError, ValueError:
            return None
        return product if isinstance(product, CanonicalProduct) else None

    async def _reconcile_active(
        self, record: MerchantMigrationRecord
    ) -> CutoverOutcome:
        """Already live on Polar, so make sure it isn't live on the source too.

        Usually a previous run finishing twice, but a customer can also resume
        from their portal, and then both sides bill them. An unpaid source
        invoice doesn't wait here: Polar already bills that period.
        """
        source = await self.adapter.get_subscription(record.source_id)
        if source is not None and source.status != CanonicalSubscriptionStatus.canceled:
            log.warning(
                "merchant_migration.cutover.source_still_live",
                migration_id=self.migration.id,
                source_id=record.source_id,
            )
            await self.adapter.stop_source_subscription(
                record.source_id,
                reference=str(self.migration.id),
                cancel_at_period_end=source.cancel_at_period_end,
            )
        return _moved()

    async def _reread_source(
        self, record: MerchantMigrationRecord, currency: str | None
    ) -> CanonicalSubscription | CutoverOutcome:
        """The source again, right before the stop. Resolving the card took
        seconds there, long enough for the customer to cancel, or to take back
        a cancellation at period end."""
        source = await self.adapter.get_subscription(record.source_id)
        if source is None:
            return _skip(_GONE)
        reason = await self._source_reason(source, record, currency)
        if reason is not None:
            return _skip(reason)
        return source

    async def _load_subscription(self, subscription_id: UUID) -> Subscription | None:
        return await self.subscription_repository.get_by_id(
            subscription_id,
            options=(
                joinedload(Subscription.customer).noload(Customer.owner),
                joinedload(Subscription.organization),
                noload(Subscription.meters),
                selectinload(Subscription.subscription_product_prices),
            ),
        )

    async def _source_reason(
        self,
        source: CanonicalSubscription,
        record: MerchantMigrationRecord,
        imported_currency: str | None,
    ) -> str | None:
        """Why the source says this subscription shouldn't move today."""
        if source.status == CanonicalSubscriptionStatus.canceled:
            return _SOURCE_CANCELED
        migratable = source.status in MIGRATABLE_SOURCE_STATUSES
        # The import's own bar, re-applied: the source has had weeks to grow a
        # second line item, a coupon or a manual invoice.
        reason = subscription_import_reason(source)
        if reason is not None:
            return reason.message
        if not migratable:
            return _SOURCE_NOT_LIVE.format(status=source.status.value)
        try:
            staged = deserialize(record.type, record.canonical)
        except KeyError, TypeError, ValueError:
            # Raising would stall the chain, so it stops at this record instead.
            return _UNREADABLE
        if isinstance(staged, CanonicalSubscription):
            source, staged = await self._without_spent_discounts(source, staged)
            if staged.price_source_id != source.price_source_id:
                return _PLAN_CHANGED
            if _add_on_terms(staged) != _add_on_terms(source):
                return _PLAN_CHANGED
            if source.currency is None:
                return _CURRENCY_UNKNOWN
            if imported_currency is not None and source.currency != imported_currency:
                return _CURRENCY_CHANGED.format(
                    source_currency=source.currency.upper(),
                    imported_currency=imported_currency.upper(),
                )
            importable = await self._importable_discount_source_ids(
                staged.discount_source_ids
            )
            if self._discount_changed(source, staged, importable):
                return _DISCOUNT_CHANGED
        if source.latest_invoice_unpaid:
            return _INVOICE_UNPAID
        return self._renewal_reason(source)

    async def _importable_discount_source_ids(self, source_ids: list[str]) -> set[str]:
        if not source_ids:
            return set()
        records = await self.record_repository.list_discount_records(
            self.migration.organization_id, source_ids
        )
        return {
            record.source_id
            for record in records
            if record.status
            in (
                MerchantMigrationRecordStatus.pending,
                MerchantMigrationRecordStatus.imported,
            )
        }

    async def _without_spent_discounts(
        self, source: CanonicalSubscription, staged: CanonicalSubscription
    ) -> tuple[CanonicalSubscription, CanonicalSubscription]:
        """Both sides without the ``once`` coupons Lemon Squeezy already used up on
        the first payment. Subscriptions staged by an older import, or during
        their trial, still list them."""
        if (
            self.migration.source_platform
            != MerchantMigrationSourcePlatform.lemon_squeezy
            or self._trial_end(source) is not None
        ):
            return source, staged
        records = await self.record_repository.list_discount_records(
            self.migration.organization_id, staged.discount_source_ids
        )
        spent = {
            record.source_id
            for record in records
            if record.canonical.get("duration") == CanonicalDiscountDuration.once
        }
        if not spent:
            return source, staged
        return _without_discounts(source, spent), _without_discounts(staged, spent)

    def _discount_changed(
        self,
        source: CanonicalSubscription,
        staged: CanonicalSubscription,
        importable_discount_source_ids: set[str],
    ) -> bool:
        staged_has = bool(staged.discount_source_ids) or staged.has_discount
        source_has = bool(source.discount_source_ids) or source.has_discount
        if not staged_has:
            return source_has
        kept = kept_discount_source_id(staged, importable_discount_source_ids)
        if kept is None:
            return set(source.discount_source_ids) != set(staged.discount_source_ids)
        return kept not in set(source.discount_source_ids)

    async def _imported_discount(
        self,
        source: CanonicalSubscription,
        staged: CanonicalSubscription,
        product: Product,
    ) -> ImportedDiscount:
        source, staged = await self._without_spent_discounts(source, staged)
        importable = await self._importable_discount_source_ids(
            staged.discount_source_ids
        )
        if self._discount_changed(source, staged, importable):
            return ImportedDiscount(skip=_DISCOUNT_CHANGED)
        kept = kept_discount_source_id(staged, importable)
        if kept is None:
            if bool(staged.discount_source_ids) or staged.has_discount:
                return ImportedDiscount(skip=_DISCOUNT_NOT_IMPORTED)
            return ImportedDiscount()
        record = await self.record_repository.get_imported_discount_dependency(
            self.migration.organization_id, kept
        )
        if record is None or record.target_id is None:
            return ImportedDiscount(skip=_DISCOUNT_NOT_IMPORTED)
        discount = await self.discount_repository.get_by_id(record.target_id)
        if discount is None:
            return ImportedDiscount(skip=_DISCOUNT_NOT_IMPORTED)
        if staged.add_on is not None and discount.discount_products:
            return ImportedDiscount(skip=_ADD_ON_DISCOUNT_RESTRICTED)
        started_at = discount_started_at_for(source, kept)
        if discount.duration != DiscountDuration.forever and started_at is None:
            return ImportedDiscount(skip=_DISCOUNT_MISSING_START)
        return _imported_discount_at(
            discount,
            started_at,
            self._trial_end(source) or source.current_period_end,
            product,
            source.anchor_day,
        )

    def _renewal_reason(self, source: CanonicalSubscription) -> str | None:
        # Nothing is about to charge, so the handover window does not apply.
        if source.cancel_at_period_end:
            return None
        renewal = source.current_period_end
        if renewal is None:
            return (
                "The source doesn't report a renewal date, so we can't tell "
                "whether it's about to bill this subscription."
            )
        deadline = utc_now() + RENEWAL_SAFETY_WINDOW
        if renewal > deadline:
            return None
        return (
            f"It renews on the source at {renewal.isoformat()}, too soon to hand "
            "over without risking a double charge. Retry once that renewal has "
            "gone through."
        )

    async def _resolve_payment_method(
        self,
        record: MerchantMigrationRecord,
        customer: Customer,
        source: CanonicalSubscription,
    ) -> PaymentMethod | None:
        repository = PaymentMethodRepository.from_session(self.session)
        if self.migration.exact_card_mapping:
            try:
                staged = deserialize(record.type, record.canonical)
            except KeyError, TypeError, ValueError:
                return None
            if (
                isinstance(staged, CanonicalSubscription)
                and staged.payment_method is not None
            ):
                payment_method = await repository.get_by_customer_and_processor_id(
                    customer.id,
                    PaymentProcessor.stripe,
                    staged.payment_method.source_id,
                )
                if payment_method is not None and payment_method.type == CARD_TYPE:
                    return payment_method
            if customer.default_payment_method_id is not None:
                default = await repository.get_by_id_and_customer(
                    customer.default_payment_method_id, customer.id
                )
                if default is not None and default.type == CARD_TYPE:
                    return default
            if (
                isinstance(staged, CanonicalSubscription)
                and staged.payment_method is not None
                and staged.payment_method.type.requires_reentry
            ):
                for payment_method in await repository.list_by_customer(customer.id):
                    if payment_method.type == CARD_TYPE:
                        return payment_method
            return None
        return await link_payment_method(
            self.session, customer, source_method=source.payment_method
        )

    def _card_note(
        self, payment_method: PaymentMethod | None, source: CanonicalSubscription
    ) -> str | None:
        """What the merchant should chase, not a reason to hold the switch back.

        A card only proves itself on a real charge, and a first renewal that
        fails already goes to dunning. Leaving the subscription on the provider
        the merchant is closing helps nobody, so the checks here stay free and
        the answer travels with a subscription that moved.
        """
        if payment_method is None:
            if (
                source.payment_method is not None
                and source.payment_method.type.requires_reentry
            ):
                return _NOT_COPYABLE
            return _NO_PAYMENT_METHOD
        match card_status(payment_method.method_metadata):
            case MerchantMigrationCardStatus.india_card:
                return _INDIA_CARD
            case MerchantMigrationCardStatus.expired_card:
                return _CARD_EXPIRED
            case _:
                return None

    def _period(
        self, source: CanonicalSubscription, subscription: Subscription
    ) -> tuple[datetime, datetime]:
        """Where the source left the billing cycle. Read now, not at import: it
        has kept renewing in between, so the staged period is stale."""
        end = self._period_end(source, subscription)
        start = source.current_period_start
        if start is None or start >= end or start > utc_now():
            # Polar's own start belongs to whichever period the import caught,
            # which can be renewals behind this end. Reuse its length, not it.
            length = subscription.current_period_end - subscription.current_period_start
            start = end - max(length, _MINIMUM_PERIOD)
        return start, end

    def _period_end(
        self, source: CanonicalSubscription, subscription: Subscription
    ) -> datetime:
        return source.current_period_end or subscription.current_period_end

    def _period_is_lapsed(
        self, source: CanonicalSubscription, product: Product
    ) -> bool:
        end = source.current_period_end
        interval = product.recurring_interval
        if end is None or interval is None:
            return False
        now = utc_now()
        if end > now:
            return False
        next_end = interval.get_next_period(
            end, source.anchor_day or end.day, product.recurring_interval_count or 1
        )
        return next_end <= now

    def _trial_end(self, source: CanonicalSubscription) -> datetime | None:
        """Keep a running trial running: Polar bills at its end, not today.

        Off the date, not the status: a retry reads the source we cancelled
        ourselves, which says `canceled` while the trial is still running.
        """
        if source.trial_end is None or source.trial_end <= utc_now():
            return None
        return source.trial_end
