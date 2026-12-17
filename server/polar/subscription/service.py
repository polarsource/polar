import contextlib
import dataclasses
import json
import uuid
from collections.abc import AsyncGenerator, Collection, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import TracebackType
from typing import Any, Literal, Self, Unpack, cast, overload
from urllib.parse import urlencode

import structlog
from pydantic import MISSING
from sqlalchemy import or_, select
from sqlalchemy.orm import (
    contains_eager,
    joinedload,
    raiseload,
    selectinload,
    undefer,
)

from polar.auth.models import AuthSubject
from polar.auth.permission import OrganizationPermission
from polar.authz.service import assert_resource_permission
from polar.authz.types import AccessibleOrganizationID
from polar.benefit.grant.repository import BenefitGrantRepository
from polar.benefit.grant.scope import plan_change_args
from polar.benefit.strategies.meter_credit.properties import (
    BenefitMeterCreditProperties,
)
from polar.billing_entry.repository import BillingEntryRepository
from polar.billing_entry.service import billing_entry as billing_entry_service
from polar.billing_interval.service import billing_interval as billing_interval_service
from polar.checkout.eventstream import CheckoutEvent, publish_checkout_event
from polar.checkout.guard import has_product_checkout
from polar.customer.repository import CustomerRepository
from polar.customer.service import customer as customer_service
from polar.customer_meter.repository import CustomerMeterRepository
from polar.customer_meter.service import customer_meter as customer_meter_service
from polar.customer_seat.service import seat_service
from polar.discount.repository import DiscountRedemptionRepository, DiscountRepository
from polar.discount.service import discount as discount_service
from polar.email.billing_migration import previous_billing_provider_for_notice
from polar.email.deduplication import (
    subscription_renewal_reminder_key,
    subscription_trial_conversion_reminder_key,
)
from polar.email.schemas import EmailAdapter, EmailTemplate
from polar.email.sender import enqueue_email_template
from polar.enums import (
    PaymentMode,
    ProrationBehaviorSetting,
    SubscriptionProrationBehavior,
    TaxBehavior,
)
from polar.event.service import event as event_service
from polar.event.system import (
    MeterCreditedMetadata,
    MeterResetMetadata,
    SubscriptionCanceledMetadata,
    SubscriptionCreatedMetadata,
    SubscriptionCycledMetadata,
    SubscriptionMigratedMetadata,
    SubscriptionPastDueMetadata,
    SubscriptionPausedMetadata,
    SubscriptionReactivatedMetadata,
    SubscriptionReinstatedMetadata,
    SubscriptionResumedMetadata,
    SubscriptionRevokedMetadata,
    SubscriptionUncanceledMetadata,
    SubscriptionUpdatedMetadataFields,
    SystemEvent,
    build_system_event,
)
from polar.exceptions import (
    PaymentNotReady,
    PolarError,
    PolarRequestValidationError,
    ResourceUnavailable,
    ValidationError,
)
from polar.invoice.generator import format_date
from polar.kit.db.postgres import AsyncReadSession, AsyncSession
from polar.kit.metadata import MetadataQuery, apply_metadata_clause
from polar.kit.pagination import PaginationParams
from polar.kit.repository import Options
from polar.kit.sorting import Sorting
from polar.kit.utils import utc_now
from polar.kit.visibility import Visibility
from polar.logging import Logger
from polar.meter.repository import MeterRepository
from polar.models import (
    Benefit,
    BenefitGrant,
    BillingEntry,
    CatalogMigration,
    Checkout,
    Customer,
    Discount,
    Event,
    Meter,
    Order,
    OrderItem,
    Organization,
    PaymentMethod,
    Platform,
    Product,
    ProductBenefit,
    ProductPrice,
    Subscription,
    SubscriptionMeter,
    SubscriptionProductPrice,
    User,
)
from polar.models.benefit import BenefitType
from polar.models.billing_entry import BillingEntryDirection, BillingEntryType
from polar.models.order import OrderBillingReasonInternal
from polar.models.product_price import (
    ProductPriceFixed,
    ProductPriceSeatUnit,
    ProductPriceUnit,
)
from polar.models.subscription import CustomerCancellationReason, SubscriptionStatus
from polar.models.subscription_update import (
    SubscriptionUpdate as SubscriptionUpdateModel,
)
from polar.models.webhook_endpoint import WebhookEventType
from polar.notifications.notification import (
    MaintainerNewPaidSubscriptionNotificationPayload,
    MaintainerNewTrialNotificationPayload,
    MaintainerSubscriptionCancellationNotificationPayload,
    NotificationType,
)
from polar.notifications.service import PartialNotification
from polar.notifications.service import notifications as notifications_service
from polar.order.repository import OrderRepository
from polar.order.schemas import OrderPreview
from polar.organization.repository import (
    SUBSCRIPTION_CANCELLATION_STATUSES,
    OrganizationRepository,
)
from polar.organization.resolver import get_payload_organization
from polar.product.guard import (
    is_custom_price,
    is_metered_price,
    is_recurring_product,
    is_seat_price,
    is_static_price,
    is_unit_price,
)
from polar.product.price_set import NoPricesForCurrencies, PriceSet
from polar.product.repository import ProductRepository
from polar.product.service import product as product_service
from polar.redis import Redis
from polar.trial_redemption.service import trial_redemption as trial_redemption_service
from polar.wallet.service import wallet as wallet_service
from polar.webhook.service import webhook as webhook_service
from polar.worker import enqueue_job, make_bulk_job_delay_calculator

from .repository import SubscriptionRepository, SubscriptionUpdateRepository
from .schemas import (
    SubscriptionCancel,
    SubscriptionCancelPreview,
    SubscriptionChangePreview,
    SubscriptionChargePreview,
    SubscriptionChargePreviewProration,
    SubscriptionCreate,
    SubscriptionCreateCustomer,
    SubscriptionCreateExternal,
    SubscriptionMeterChargePreview,
    SubscriptionPause,
    SubscriptionResume,
    SubscriptionRevoke,
    SubscriptionUpdate,
    SubscriptionUpdateBase,
    SubscriptionUpdateBillingPeriod,
    SubscriptionUpdateClear,
    SubscriptionUpdateSeats,
    SubscriptionUpdateUnits,
)
from .sorting import SubscriptionSortProperty
from .update import (
    generate_subscription_update,
    next_cycle_bounds,
    resolve_proration_behavior,
)

log: Logger = structlog.get_logger()


@dataclasses.dataclass(frozen=True)
class SubscriptionOrdersPreview:
    immediate_order: OrderPreview | None
    upcoming_orders: Sequence[OrderPreview]
    voided_orders: Sequence[Order]
    proration_behavior: SubscriptionProrationBehavior | None


@dataclasses.dataclass
class _OrdersPreviewState:
    """What the orders previewed so far consumed, so the next ones don't bill it
    again: the wallet balance, the pending billing entries and the usage."""

    redis: Redis
    customer_balance: int
    billed_entry_ids: set[uuid.UUID] = dataclasses.field(default_factory=set)
    usage_settled: bool = False


SUBSCRIPTION_CANCELLATION_BATCH_SIZE = 50
"""Max subscriptions cancelled per ``cancel_for_organization`` job, so a large
merchant winds down across several short jobs that each stay under the worker's
60s time limit."""

SUBSCRIPTION_CANCELLATION_BATCH_DELAY_MS = 120_000
"""Delay before the next ``cancel_for_organization`` batch, so a large merchant's
cancellation webhooks are spread out instead of flooding the shared webhooks
queue."""


class SubscriptionError(PolarError): ...


class TrialAlreadyRedeemed(SubscriptionError):
    def __init__(self) -> None:
        super().__init__("This customer has already redeemed a trial.", 409)


class AlreadyActiveSubscription(SubscriptionError):
    def __init__(self) -> None:
        super().__init__("The customer already has an active subscription.", 409)


class NotARecurringProduct(SubscriptionError):
    def __init__(self, checkout: Checkout, product: Product) -> None:
        self.checkout = checkout
        self.product = product
        message = (
            f"Checkout {checkout.id} is for product {product.id}, "
            "which is not a recurring product."
        )
        super().__init__(message)


class MissingCheckoutCustomer(SubscriptionError):
    def __init__(self, checkout: Checkout) -> None:
        self.checkout = checkout
        message = f"Checkout {checkout.id} is missing a customer."
        super().__init__(message)


class NotBillableSubscription(SubscriptionError):
    def __init__(self, subscription: Subscription) -> None:
        self.subscription = subscription
        message = f"Subscription {subscription.id} is not billable."
        super().__init__(message, 403)


class InactiveSubscription(SubscriptionError):
    def __init__(self, subscription: Subscription) -> None:
        self.subscription = subscription
        message = f"Subscription {subscription.id} is not active."
        super().__init__(message, 403)


class AlreadyCanceledSubscription(SubscriptionError):
    def __init__(self, subscription: Subscription) -> None:
        self.subscription = subscription
        message = (
            "This subscription is already canceled or will be at the end of the period."
        )
        super().__init__(message, 403)


class SubscriptionLocked(SubscriptionError):
    def __init__(self, subscription: Subscription) -> None:
        self.subscription = subscription
        message = "This subscription is pending an update."
        super().__init__(message, 409)


class CannotPauseSubscription(SubscriptionError):
    def __init__(self, subscription: Subscription) -> None:
        self.subscription = subscription
        message = "This subscription cannot be paused."
        super().__init__(message, 409)


class NoScheduledPause(SubscriptionError):
    def __init__(self, subscription: Subscription) -> None:
        self.subscription = subscription
        message = "This subscription is not scheduled to be paused."
        super().__init__(message, 409)


class SubscriptionNotScheduledToCancel(SubscriptionError):
    def __init__(self, subscription: Subscription) -> None:
        self.subscription = subscription
        message = "This subscription is not scheduled to be canceled, so it cannot be uncanceled."
        super().__init__(message, 409)


class NotPausedSubscription(SubscriptionError):
    def __init__(self, subscription: Subscription) -> None:
        self.subscription = subscription
        message = "This subscription is not paused."
        super().__init__(message, 409)


class NotTrialEndedSubscription(SubscriptionError):
    def __init__(self, subscription: Subscription) -> None:
        self.subscription = subscription
        message = "This subscription's trial has not ended without converting."
        super().__init__(message, 409)


class CannotReinstateSubscription(SubscriptionError):
    def __init__(self, subscription: Subscription) -> None:
        self.subscription = subscription
        message = "This subscription cannot be reinstated."
        super().__init__(message, 400)


class NotASeatBasedSubscription(PolarRequestValidationError):
    def __init__(self, subscription: Subscription, requested_seats: int) -> None:
        self.subscription = subscription
        self.requested_seats = requested_seats
        super().__init__(
            [
                {
                    "type": "value_error",
                    "loc": ("body", "seats"),
                    "msg": "This subscription does not support seat-based pricing.",
                    "input": requested_seats,
                }
            ]
        )


class SeatsAlreadyAssigned(PolarRequestValidationError):
    def __init__(
        self, subscription: Subscription, assigned_count: int, requested_seats: int
    ) -> None:
        self.subscription = subscription
        self.assigned_count = assigned_count
        self.requested_seats = requested_seats
        super().__init__(
            [
                {
                    "type": "value_error",
                    "loc": ("body", "seats"),
                    "msg": (
                        f"Cannot decrease seats to {requested_seats}. "
                        f"Currently {assigned_count} seats are assigned. "
                        f"Revoke seats first."
                    ),
                    "input": requested_seats,
                }
            ]
        )


class BelowMinimumSeats(PolarRequestValidationError):
    def __init__(
        self,
        subscription: Subscription,
        minimum_seats: int,
        requested_seats: int,
        *,
        product_id: uuid.UUID | None = None,
    ) -> None:
        self.subscription = subscription
        self.minimum_seats = minimum_seats
        self.requested_seats = requested_seats
        # A product change keeps the live seat count, so the offending input is
        # the target product, not a submitted seat count.
        error: ValidationError
        if product_id is not None:
            error = {
                "type": "value_error",
                "loc": ("body", "product_id"),
                "msg": (
                    f"Current seat count of {requested_seats} is below the "
                    f"minimum of {minimum_seats} seats for this product."
                ),
                "input": product_id,
            }
        else:
            error = {
                "type": "value_error",
                "loc": ("body", "seats"),
                "msg": f"Minimum {minimum_seats} seats required.",
                "input": requested_seats,
            }
        super().__init__([error])


class AboveMaximumSeats(PolarRequestValidationError):
    def __init__(
        self,
        subscription: Subscription,
        maximum_seats: int,
        requested_seats: int,
        *,
        product_id: uuid.UUID | None = None,
    ) -> None:
        self.subscription = subscription
        self.maximum_seats = maximum_seats
        self.requested_seats = requested_seats
        error: ValidationError
        if product_id is not None:
            error = {
                "type": "value_error",
                "loc": ("body", "product_id"),
                "msg": (
                    f"Current seat count of {requested_seats} is above the "
                    f"maximum of {maximum_seats} seats for this product."
                ),
                "input": product_id,
            }
        else:
            error = {
                "type": "value_error",
                "loc": ("body", "seats"),
                "msg": f"Maximum {maximum_seats} seats allowed.",
                "input": requested_seats,
            }
        super().__init__([error])


class NotAUnitBasedSubscription(PolarRequestValidationError):
    def __init__(self, subscription: Subscription, requested_units: int) -> None:
        self.subscription = subscription
        self.requested_units = requested_units
        super().__init__(
            [
                {
                    "type": "value_error",
                    "loc": ("body", "units"),
                    "msg": "This subscription does not support unit-based pricing.",
                    "input": requested_units,
                }
            ]
        )


class BelowMinimumUnits(PolarRequestValidationError):
    def __init__(
        self,
        subscription: Subscription,
        minimum_units: int,
        requested_units: int,
        *,
        product_id: uuid.UUID | None = None,
    ) -> None:
        self.subscription = subscription
        self.minimum_units = minimum_units
        self.requested_units = requested_units
        # A product change keeps the live unit count, so the offending input is
        # the target product, not a submitted unit count.
        error: ValidationError
        if product_id is not None:
            error = {
                "type": "value_error",
                "loc": ("body", "product_id"),
                "msg": (
                    f"Current unit count of {requested_units} is below the "
                    f"minimum of {minimum_units} units for this product."
                ),
                "input": product_id,
            }
        else:
            error = {
                "type": "value_error",
                "loc": ("body", "units"),
                "msg": f"Minimum {minimum_units} units required.",
                "input": requested_units,
            }
        super().__init__([error])


class AboveMaximumUnits(PolarRequestValidationError):
    def __init__(
        self,
        subscription: Subscription,
        maximum_units: int,
        requested_units: int,
        *,
        product_id: uuid.UUID | None = None,
    ) -> None:
        self.subscription = subscription
        self.maximum_units = maximum_units
        self.requested_units = requested_units
        error: ValidationError
        if product_id is not None:
            error = {
                "type": "value_error",
                "loc": ("body", "product_id"),
                "msg": (
                    f"Current unit count of {requested_units} is above the "
                    f"maximum of {maximum_units} units for this product."
                ),
                "input": product_id,
            }
        else:
            error = {
                "type": "value_error",
                "loc": ("body", "units"),
                "msg": f"Maximum {maximum_units} units allowed.",
                "input": requested_units,
            }
        super().__init__([error])


class SubscriptionMeterCycleLag(SubscriptionError):
    """The meter clock fell more than one period behind; needs manual intervention."""

    def __init__(
        self, subscription: Subscription, meter_period_end: datetime, now: datetime
    ) -> None:
        self.subscription = subscription
        self.meter_period_end = meter_period_end
        message = (
            f"Subscription {subscription.id} meter clock is more than one period "
            f"behind (period end {meter_period_end.isoformat()}, now "
            f"{now.isoformat()}); halting the meter cycle pending manual intervention."
        )
        super().__init__(message)


@overload
def _from_timestamp(t: int) -> datetime: ...


@overload
def _from_timestamp(t: None) -> None: ...


def _from_timestamp(t: int | None) -> datetime | None:
    if t is None:
        return None
    return datetime.fromtimestamp(t, UTC)


class SubscriptionUpdateContext:
    """Async context manager for batching subscription update side effects.

    Centralizes the execution of side effects (webhooks, events, billing actions)
    to ensure they are triggered exactly once, even when multiple update operations
    are performed together.
    """

    def __init__(
        self,
        session: AsyncSession,
        subscription: Subscription,
        service: "SubscriptionService",
        *,
        notify_customer: bool = True,
        customer_initiated: bool = False,
    ) -> None:
        self.session = session
        self.service = service

        self.subscription = subscription
        self._previous_status = subscription.status
        self._previous_is_canceled = subscription.canceled
        self._notify_customer = notify_customer
        self._customer_initiated = customer_initiated

        self._billing_effect: Literal["invoice", "cycle", "cycle_sync"] | None = None
        self._event_metadata: SubscriptionUpdatedMetadataFields = {}
        self._has_changes = True
        self._previous_product: Product | None = None
        self._billing_state_effective_at: datetime | None = None

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        type_: type[BaseException] | None,
        value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        # Don't trigger side effects if an exception was raised within the context
        if value is not None:
            return

        if self._billing_state_effective_at is not None:
            await billing_interval_service.record_subscription(
                self.session,
                self.subscription,
                effective_at=self._billing_state_effective_at,
            )

        match self._billing_effect:
            case "cycle":
                await self.service.cycle(self.session, self, self.subscription)
            case "cycle_sync":
                await self.service.cycle(
                    self.session,
                    self,
                    self.subscription,
                    payment_mode=PaymentMode.sync,
                )
            case "invoice":
                await self.service._create_subscription_update_order(
                    self.session, self.subscription
                )

        if self._event_metadata:
            await event_service.create_event(
                self.session,
                build_system_event(
                    SystemEvent.subscription_updated,
                    customer=self.subscription.customer,
                    organization=self.subscription.organization,
                    metadata={
                        "subscription_id": str(self.subscription.id),
                        **self._event_metadata,
                    },
                ),
            )

        if self._has_changes:
            await self.service._after_subscription_updated(
                self.session,
                self.subscription,
                previous_status=self._previous_status,
                previous_is_canceled=self._previous_is_canceled,
                notify_customer=self._notify_customer,
                customer_initiated=self._customer_initiated,
                previous_product=self._previous_product,
            )

    def mark_unchanged(self) -> None:
        self._has_changes = False

    def set_previous_product(self, product: Product) -> None:
        self._previous_product = product

    def set_billing_effect(
        self, effect: Literal["invoice", "cycle", "cycle_sync"]
    ) -> None:
        self._billing_effect = effect

    def record_billing_state(self, *, effective_at: datetime) -> None:
        """Record the billing state on exit, before the billing effect runs."""
        self._billing_state_effective_at = effective_at

    def add_event_metadata(
        self, **metadata: Unpack[SubscriptionUpdatedMetadataFields]
    ) -> None:
        self._event_metadata.update(metadata)


def _parse_uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


class SubscriptionService:
    async def list(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        organization_id: Sequence[uuid.UUID] | None = None,
        product_id: Sequence[uuid.UUID] | None = None,
        external_product_id: Sequence[str] | None = None,
        customer_id: Sequence[uuid.UUID] | None = None,
        external_customer_id: Sequence[str] | None = None,
        discount_id: Sequence[uuid.UUID] | None = None,
        active: bool | None = None,
        status: Sequence[SubscriptionStatus] | None = None,
        cancel_at_period_end: bool | None = None,
        customer_cancellation_reason: Sequence[CustomerCancellationReason]
        | None = None,
        canceled_at_after: datetime | None = None,
        canceled_at_before: datetime | None = None,
        started_after: datetime | None = None,
        started_before: datetime | None = None,
        query: str | None = None,
        catalog_migration_id: Sequence[uuid.UUID] | None = None,
        metadata: MetadataQuery | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[SubscriptionSortProperty]] = (
            (SubscriptionSortProperty.started_at, True),
        ),
    ) -> tuple[Sequence[Subscription], int]:
        repository = SubscriptionRepository.from_session(session)
        statement = (
            repository.get_readable_statement(auth_subject)
            .join(Subscription.product)
            .join(Subscription.customer)
            .join(Subscription.discount, isouter=True)
        )

        if organization_id is not None:
            statement = statement.where(
                Subscription.organization_id.in_(organization_id)
            )

        if product_id is not None:
            statement = statement.where(Subscription.product_id.in_(product_id))

        if external_product_id is not None:
            statement = statement.where(Product.external_id.in_(external_product_id))

        if customer_id is not None:
            statement = statement.where(Subscription.customer_id.in_(customer_id))

        if external_customer_id is not None:
            statement = statement.where(Customer.external_id.in_(external_customer_id))

        if discount_id is not None:
            statement = statement.where(Subscription.discount_id.in_(discount_id))

        if active is not None:
            if active:
                statement = statement.where(Subscription.active)
            else:
                statement = statement.where(Subscription.revoked)

        if status is not None:
            statement = statement.where(Subscription.status.in_(status))

        if cancel_at_period_end is not None:
            statement = statement.where(
                Subscription.cancel_at_period_end.is_(cancel_at_period_end)
            )

        if customer_cancellation_reason is not None:
            statement = statement.where(
                Subscription.customer_cancellation_reason.in_(
                    customer_cancellation_reason
                )
            )

        if canceled_at_after is not None:
            statement = statement.where(Subscription.canceled_at >= canceled_at_after)

        if canceled_at_before is not None:
            statement = statement.where(Subscription.canceled_at <= canceled_at_before)

        if started_after is not None:
            statement = statement.where(Subscription.started_at > started_after)

        if started_before is not None:
            statement = statement.where(Subscription.started_at < started_before)

        if query is not None:
            if (query_id := _parse_uuid(query)) is not None:
                statement = statement.where(
                    or_(
                        Subscription.id == query_id,
                        Subscription.customer_id == query_id,
                        Customer.external_id == query,
                    )
                )
            else:
                statement = statement.where(
                    CustomerRepository.from_session(session).get_search_clause(query)
                )

        if catalog_migration_id is not None:
            statement = statement.where(
                select(SubscriptionUpdateModel.id)
                .where(
                    SubscriptionUpdateModel.subscription_id == Subscription.id,
                    SubscriptionUpdateModel.catalog_migration_id.in_(
                        catalog_migration_id
                    ),
                    SubscriptionUpdateModel.deleted_at.is_(None),
                )
                .exists()
            )

        if metadata is not None:
            statement = apply_metadata_clause(Subscription, statement, metadata)

        statement = repository.apply_sorting(statement, sorting)

        statement = statement.options(
            contains_eager(Subscription.product).options(
                undefer(Product.is_deletable),
                selectinload(Product.product_medias),
                selectinload(Product.attached_custom_fields),
            ),
            contains_eager(Subscription.discount).options(
                selectinload(Discount.organization),
                raiseload(Discount.discount_products),
            ),
            contains_eager(Subscription.customer),
            selectinload(Subscription.meters).joinedload(SubscriptionMeter.meter),
            joinedload(Subscription.pending_update),
        )

        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def get(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Subscription | None:
        repository = SubscriptionRepository.from_session(session)
        statement = (
            repository.get_readable_statement(auth_subject)
            .where(Subscription.id == id)
            .options(*repository.get_eager_options())
        )

        if for_update:
            statement = statement.with_for_update(of=Subscription)

        return await repository.get_one_or_none(statement)

    async def create(
        self,
        session: AsyncSession,
        subscription_create: SubscriptionCreate | SubscriptionCreateExternal,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        created_at: datetime | None = None,
        allow_trial: bool = True,
    ) -> Subscription:
        errors: list[ValidationError] = []
        is_trial = False

        product_loc: str
        product_input: uuid.UUID | str
        product: Product | None
        if isinstance(subscription_create, SubscriptionCreateExternal):
            product_loc = "external_product_id"
            product_input = subscription_create.external_product_id
            organization = await get_payload_organization(
                session, auth_subject, subscription_create
            )
            product_repository = ProductRepository.from_session(session)
            product = await product_repository.get_by_external_id_and_organization(
                product_input,
                organization.id,
                options=product_repository.get_eager_options(),
            )
        else:
            product_loc = "product_id"
            product_input = subscription_create.product_id
            product = await product_service.get(session, auth_subject, product_input)

        if product is None:
            errors.append(
                {
                    "type": "value_error",
                    "loc": ("body", product_loc),
                    "msg": "Product does not exist.",
                    "input": product_input,
                }
            )
        elif not product.is_current:
            errors.append(
                {
                    "type": "value_error",
                    "loc": ("body", product_loc),
                    "msg": "Product is no longer sold. Use the current version.",
                    "input": product_input,
                }
            )
        elif not product.is_recurring:
            errors.append(
                {
                    "type": "value_error",
                    "loc": ("body", product_loc),
                    "msg": "Product is not a recurring product.",
                    "input": product_input,
                }
            )
        else:
            currency = (
                product.organization.default_presentment_currency
                if subscription_create.currency is MISSING
                else subscription_create.currency
            )
            try:
                currency_prices = PriceSet.from_product(product, currency)
            except NoPricesForCurrencies:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", product_loc),
                        "msg": f"Product has no price in {currency.upper()}.",
                        "input": product_input,
                    }
                )
            else:
                is_trial = (
                    allow_trial
                    and any(not price.is_free for price in currency_prices)
                    and product.trial_interval is not None
                    and product.trial_interval_count is not None
                    and not product.trial_payment_setup_required
                )
                if any(not price.is_free for price in currency_prices) and not is_trial:
                    errors.append(
                        {
                            "type": "value_error",
                            "loc": ("body", product_loc),
                            "msg": (
                                "Product is not free. "
                                "The customer should go through a checkout to create a paid subscription."
                            ),
                            "input": product_input,
                        }
                    )

        if len(errors) > 0:
            raise PolarRequestValidationError(errors)

        assert product is not None

        await assert_resource_permission(
            session, auth_subject, product, OrganizationPermission.customers_manage
        )

        # Scope the customer lookup to the product's own org so a caller with
        # `customers:manage` on the product's org can't pair it with a customer
        # belonging to another org they happen to also be a member of.
        customer_repository = CustomerRepository.from_session(session)
        product_org_ids = {AccessibleOrganizationID(product.organization_id)}
        error_loc: str
        input_value: uuid.UUID | str
        customer: Customer | None
        if isinstance(subscription_create, SubscriptionCreateCustomer):
            error_loc = "customer_id"
            input_value = subscription_create.customer_id
            customer = await customer_repository.get_readable_by_id(
                product_org_ids, input_value
            )
        else:
            error_loc = "external_customer_id"
            input_value = subscription_create.external_customer_id
            customer = await customer_repository.get_readable_by_external_id(
                product_org_ids, input_value
            )

        if customer is None:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", error_loc),
                        "msg": "Customer does not exist.",
                        "input": input_value,
                    }
                ]
            )

        if (
            is_trial
            and product.organization.prevent_trial_abuse
            and await trial_redemption_service.check_trial_already_redeemed(
                session,
                product.organization,
                customer_email=customer.email,
                customer_id=customer.id,
            )
        ):
            raise TrialAlreadyRedeemed()

        if not product.organization.allow_multiple_subscriptions:
            repository = SubscriptionRepository.from_session(session)
            if await repository.list_billable_by_customer(customer.id):
                raise AlreadyActiveSubscription()

        assert is_recurring_product(product)
        recurring_interval = product.recurring_interval
        recurring_interval_count = product.recurring_interval_count

        currency = (
            product.organization.default_presentment_currency
            if subscription_create.currency is MISSING
            else subscription_create.currency
        )
        currency_prices = PriceSet.from_product(product, currency)

        # For seat-based products, determine initial seats from the price tiers
        seats: int | None = None
        if product.has_seat_based_price:
            for p in currency_prices:
                if is_seat_price(p):
                    seats = p.get_minimum_seats()
                    break

        # For unit-based products, determine initial units from the price floor
        units: int | None = None
        unit_price = currency_prices.get_unit_price()
        if unit_price is not None:
            units = unit_price.get_minimum_purchasable_units()

        subscription_product_prices: list[SubscriptionProductPrice] = []
        for price in currency_prices:
            subscription_product_prices.append(
                SubscriptionProductPrice.from_price(price, seats=seats, units=units)
            )

        current_period_start = utc_now()
        trial_end: datetime | None = None
        if is_trial:
            assert product.trial_interval is not None
            assert product.trial_interval_count is not None
            trial_end = product.trial_interval.get_end(
                current_period_start, product.trial_interval_count
            )
        current_period_end = trial_end or recurring_interval.get_next_period(
            current_period_start, current_period_start.day, recurring_interval_count
        )
        anchor_day = current_period_start.day

        subscription = Subscription(
            status=SubscriptionStatus.trialing
            if is_trial
            else SubscriptionStatus.active,
            started_at=current_period_start,
            trial_start=current_period_start if is_trial else None,
            trial_end=trial_end,
            anchor_day=anchor_day,
            current_period_start=current_period_start,
            current_period_end=current_period_end,
            cancel_at_period_end=False,
            recurring_interval=recurring_interval,
            recurring_interval_count=recurring_interval_count,
            meter_interval=product.meter_interval,
            meter_interval_count=product.meter_interval_count,
            organization=product.organization,
            product=product,
            customer=customer,
            subscription_product_prices=subscription_product_prices,
            currency=currency,
            seats=seats,
            units=units,
            user_metadata=subscription_create.metadata,
            pending_update=None,
        )
        subscription.initialize_meter_period(None if is_trial else current_period_start)
        if created_at is not None:
            subscription.created_at = created_at

        repository = SubscriptionRepository.from_session(session)
        subscription = await repository.create(subscription, flush=True)
        if is_trial:
            await trial_redemption_service.create_trial_redemption(
                session, customer=customer, product=product
            )
        await billing_interval_service.record_subscription(
            session, subscription, effective_at=current_period_start
        )

        # Auto-upgrade customer to 'team' type when subscribing to a seat-based product
        if product.has_seat_based_price:
            await customer_service.upgrade_to_team(session, customer)

        await self._after_subscription_created(session, subscription)
        # ⚠️ Some users are relying on `subscription.updated` for everything
        # It was working before with Stripe since it always triggered an update
        # after creation.
        # But that's not the case with our new engine.
        # So we manually trigger it here to keep the same behavior.
        await self._on_subscription_updated(session, subscription)

        # Enqueue the benefits grants for the subscription
        await self.enqueue_benefits_grants(session, subscription)

        return subscription

    async def create_imported(
        self,
        session: AsyncSession,
        *,
        product: Product,
        price: ProductPriceFixed,
        customer: Customer,
        current_period_start: datetime | None,
        current_period_end: datetime | None,
        anchor_day: int | None = None,
        user_metadata: dict[str, Any],
        tax_behavior: TaxBehavior = TaxBehavior.inclusive,
        tax_exempted: bool = False,
        discount: Discount | None = None,
        discount_applied_at: datetime | None = None,
        unit_price: ProductPriceUnit | None = None,
        units: int | None = None,
    ) -> Subscription:
        """Create a subscription migrated from another provider. It starts paused
        so nothing bills until the merchant cuts over, and grants no benefits.

        Without an ``anchor_day`` we fall back to the period start, which reads
        as 28 for a 31st anchor caught during a February period.

        A ``unit_price`` bills ``units`` on top of ``price``, like an add-on the
        source billed as a second item.
        """
        assert (unit_price is None) == (units is None)
        if unit_price is not None and units is not None:
            maximum_units = unit_price.get_maximum_units()
            assert unit_price.price_currency == price.price_currency
            assert units >= unit_price.get_minimum_purchasable_units()
            assert maximum_units is None or units <= maximum_units
        assert product.recurring_interval is not None
        recurring_interval = product.recurring_interval
        recurring_interval_count = product.recurring_interval_count or 1
        start = current_period_start or utc_now()
        anchor = anchor_day or start.day
        next_period = recurring_interval.get_next_period(
            start, anchor, recurring_interval_count
        )
        # A source end that predates the start would invert the period, which
        # would then feed the renewal maths at cutover.
        end = (
            current_period_end
            if current_period_end and current_period_end > start
            else next_period
        )

        subscription = Subscription(
            status=SubscriptionStatus.paused,
            paused_at=utc_now(),
            started_at=start,
            anchor_day=anchor,
            current_period_start=start,
            current_period_end=end,
            cancel_at_period_end=False,
            recurring_interval=recurring_interval,
            recurring_interval_count=recurring_interval_count,
            meter_interval=product.meter_interval,
            meter_interval_count=product.meter_interval_count,
            organization=product.organization,
            product=product,
            customer=customer,
            subscription_product_prices=[
                SubscriptionProductPrice.from_price(price),
                *(
                    [SubscriptionProductPrice.from_price(unit_price, units=units)]
                    if unit_price is not None
                    else []
                ),
            ],
            currency=price.price_currency,
            units=units,
            user_metadata=user_metadata,
            pending_update=None,
            tax_behavior=tax_behavior,
            tax_exempted=tax_exempted,
            discount=discount,
        )
        # The discount listener clears applied_at on set; restore the source start
        # so once/repeating duration does not restart at cutover.
        if discount is not None:
            subscription.discount_applied_at = discount_applied_at or start
        subscription.initialize_meter_period(start)

        repository = SubscriptionRepository.from_session(session)
        return await repository.create(subscription, flush=True)

    async def activate_imported(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        current_period_start: datetime,
        current_period_end: datetime,
        trial_end: datetime | None,
        anchor_day: int | None = None,
        payment_method: PaymentMethod | None,
        provider: str,
        provider_subscription_id: str,
        canceled_at: datetime | None = None,
        customer_cancellation_reason: CustomerCancellationReason | None = None,
    ) -> Subscription:
        """Hand billing of an imported subscription over to Polar (the cutover).

        Unlike ``resume``, this starts no fresh period and charges nothing: the
        customer already paid the old provider through ``current_period_end``. It
        skips the resumed side effects too, since nothing paused for them.

        With no ``payment_method``, the first renewal falls back to the
        customer's default, and goes to dunning when there is none.

        ``canceled_at`` keeps an end the customer already asked for on the old
        provider. Activation doesn't announce it as a new cancellation; the period
        end revokes it like any other.
        """
        assert subscription.status == SubscriptionStatus.paused
        repository = SubscriptionRepository.from_session(session)
        now = utc_now()

        await repository.release_scheduler_lock(subscription)
        subscription.status = (
            SubscriptionStatus.trialing if trial_end else SubscriptionStatus.active
        )
        subscription.paused_at = None
        subscription.resumes_at = None
        subscription.trial_start = current_period_start if trial_end else None
        subscription.trial_end = trial_end
        subscription.current_period_start = current_period_start
        # Re-read from the source, so a subscription imported before we asked for
        # the anchor is corrected on the way through.
        if anchor_day is not None:
            subscription.anchor_day = anchor_day
        # The scheduler converts a trial at `current_period_end`, so while
        # trialing the two have to agree or the customer is billed late.
        subscription.current_period_end = trial_end or current_period_end
        if canceled_at is not None:
            subscription.canceled_at = canceled_at
            subscription.cancel_at_period_end = True
            subscription.ends_at = subscription.current_period_end
            subscription.customer_cancellation_reason = customer_cancellation_reason
        subscription.payment_method = payment_method
        subscription.initialize_meter_period(
            None if trial_end else current_period_start, containing=now
        )

        # Flushed so the returned subscription carries `payment_method_id`, which
        # the cutover records, and not just the relationship.
        subscription = await repository.update(subscription, flush=True)
        await billing_interval_service.record_subscription(
            session, subscription, effective_at=now
        )

        await self.enqueue_benefits_grants(session, subscription)
        await self._on_subscription_updated(session, subscription)
        await self._on_subscription_migrated(
            session,
            subscription,
            provider=provider,
            provider_subscription_id=provider_subscription_id,
        )
        enqueue_job("customer.state_changed", subscription.customer_id)
        # The change may move the customer to another meter version.
        enqueue_job("reducer.resend_billed_versions", subscription.customer_id)

        log.info(
            "subscription.imported_activated",
            id=subscription.id,
            current_period_end=subscription.current_period_end,
        )
        return subscription

    async def create_or_update_from_checkout(
        self,
        session: AsyncSession,
        checkout: Checkout,
        payment_method: PaymentMethod | None = None,
    ) -> tuple[Subscription, bool]:
        assert has_product_checkout(checkout)

        product = checkout.product
        if not product.is_recurring:
            raise NotARecurringProduct(checkout, product)

        customer = checkout.customer
        if customer is None:
            raise MissingCheckoutCustomer(checkout)

        currency = checkout.currency
        currency_prices = PriceSet.from_prices(checkout.prices[product.id], currency)
        assert is_recurring_product(product)
        recurring_interval = product.recurring_interval
        recurring_interval_count = product.recurring_interval_count
        subscription_prices = list(currency_prices)

        subscription_product_prices: list[SubscriptionProductPrice] = []
        for price in subscription_prices:
            subscription_product_prices.append(
                SubscriptionProductPrice.from_price(
                    price, checkout.amount, checkout.seats, checkout.units
                )
            )

        subscription = checkout.subscription
        created = False
        previous_is_canceled = subscription.canceled if subscription else False
        previous_status = subscription.status if subscription else None

        status = SubscriptionStatus.active
        current_period_start = utc_now()
        trial_start: datetime | None = None
        trial_end = checkout.trial_end
        if trial_end is not None:
            status = SubscriptionStatus.trialing
            trial_start = current_period_start
            current_period_end = trial_end
        else:
            current_period_end = recurring_interval.get_next_period(
                current_period_start, current_period_start.day, recurring_interval_count
            )

        # New subscription
        if subscription is None:
            subscription = Subscription(
                started_at=current_period_start,
                cancel_at_period_end=False,
                customer=customer,
                pending_update=None,
            )
            created = True

        # Even when updating from a free subscription, we change the current period:
        # we start a billing cycle from the checkout date.
        subscription.current_period_start = current_period_start
        subscription.current_period_end = current_period_end
        subscription.trial_start = trial_start
        subscription.trial_end = trial_end
        subscription.anchor_day = current_period_start.day

        subscription.recurring_interval = recurring_interval
        subscription.recurring_interval_count = recurring_interval_count
        subscription.meter_interval = product.meter_interval
        subscription.meter_interval_count = product.meter_interval_count
        subscription.initialize_meter_period(
            None if trial_end is not None else current_period_start
        )
        subscription.status = status
        subscription.payment_method = payment_method
        subscription.organization = checkout.organization
        subscription.product = product
        subscription.subscription_product_prices = subscription_product_prices
        subscription.currency = currency
        subscription.tax_behavior = checkout.tax_behavior
        subscription.discount = checkout.discount
        # For non-trial checkouts with a discount, the discount is applied immediately
        # (the first payment at checkout includes the discount)
        if checkout.discount is not None and trial_end is None:
            subscription.discount_applied_at = current_period_start
        subscription.checkout = checkout
        # Upgrading an existing subscription keeps the keys the checkout doesn't carry
        subscription.user_metadata = {
            **(subscription.user_metadata or {}),
            **checkout.user_metadata,
        }
        subscription.custom_field_data = checkout.custom_field_data
        subscription.seats = checkout.seats
        subscription.units = checkout.units

        repository = SubscriptionRepository.from_session(session)
        if created:
            subscription = await repository.create(subscription, flush=True)
            await self._after_subscription_created(session, subscription)
            # ⚠️ Some users are relying on `subscription.updated` for everything
            # It was working before with Stripe since it always triggered an update
            # after creation.
            # But that's not the case with our new engine.
            # So we manually trigger it here to keep the same behavior.
            await self._on_subscription_updated(session, subscription)

        else:
            subscription = await repository.update(subscription, flush=True)
            assert previous_status is not None
            await self._after_subscription_updated(
                session,
                subscription,
                previous_status=previous_status,
                previous_is_canceled=previous_is_canceled,
            )

        await billing_interval_service.record_subscription(
            session, subscription, effective_at=current_period_start
        )

        # Auto-upgrade customer to 'team' type when subscribing to a seat-based product
        if product.has_seat_based_price:
            await customer_service.upgrade_to_team(session, customer)

        # Link potential discount redemption to the subscription
        if subscription.discount is not None:
            discount_redemption_repository = DiscountRedemptionRepository.from_session(
                session
            )
            await discount_redemption_repository.set_subscription_by_checkout(
                checkout.id, subscription.id
            )

        # Reset the subscription meters to start fresh
        await self.reset_meters(session, subscription)

        # Enqueue the benefits grants for the subscription
        await self.enqueue_benefits_grants(session, subscription)

        # Notify checkout channel that a subscription has been created from it
        await publish_checkout_event(
            checkout.client_secret, CheckoutEvent.subscription_created
        )

        return subscription, created

    async def cycle(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
        update_cycle_dates: bool = True,
        *,
        payment_mode: PaymentMode = PaymentMode.background,
    ) -> Subscription:
        if not subscription.billable:
            raise NotBillableSubscription(subscription)

        # Defensive: capability may have flipped off between scheduler
        # pick-up and task execution.
        if not subscription.organization.can_renew_subscriptions:
            log.info(
                "Subscription renewals disabled for organization, skipping cycle",
                subscription_id=subscription.id,
                organization_id=subscription.organization.id,
            )
            repository = SubscriptionRepository.from_session(session)
            return await repository.release_scheduler_lock(subscription)

        cycle_at = subscription.current_period_end
        # With a meter cycle, the renewal only bills the usage since its last settlement.
        usage_period_start = (
            subscription.current_meter_period_start or subscription.current_period_start
        )
        revoke = subscription.cancel_at_period_end

        # Subscription is due to pause: it enters the paused state at the end of
        # its current period instead of renewing. Benefits are revoked and no
        # order is created; a scheduled or manual resume starts a new period. A
        # scheduled cancellation takes precedence over a scheduled pause.
        if not revoke and subscription.pause_at_period_end:
            subscription.status = SubscriptionStatus.paused
            subscription.paused_at = utc_now()
            subscription.pause_at_period_end = False
            # A scheduled change targets the next cycle, which never begins.
            if subscription.pending_update is not None:
                subscription = await self.clear_pending_update(
                    session, ctx, subscription
                )
            await billing_interval_service.record_subscription(
                session, subscription, effective_at=cycle_at
            )
            await self.enqueue_benefits_grants(session, subscription)
            repository = SubscriptionRepository.from_session(session)
            return await repository.release_scheduler_lock(subscription)

        previous_status = subscription.status
        previous_canceled = subscription.canceled
        replaced_meters: dict[uuid.UUID, tuple[Meter, Meter]] = {}
        product_changed = False

        # Subscription is due to cancel, revoke it
        if revoke:
            subscription.ended_at = utc_now()
            subscription.status = SubscriptionStatus.canceled
            await self.enqueue_benefits_grants(session, subscription)
        # Normal cycle
        else:
            # Apply any pending subscription update (product change, seats change)
            # scheduled for the beginning of this new cycle
            pending_update = subscription.pending_update
            pending_update_resets_cycle = False
            if pending_update is not None:
                previous_meters = await self._get_meters(session, subscription)
                pending_update.subscription = subscription
                if pending_update.product_id is not None:
                    product_repository = ProductRepository.from_session(session)
                    pending_update.product = await product_repository.get_by_id(
                        pending_update.product_id,
                        options=product_repository.get_eager_options(),
                    )
                else:
                    pending_update.product = None
                if pending_update.discount_id is not None:
                    discount_repository = DiscountRepository.from_session(session)
                    pending_update.discount = await discount_repository.get_by_id(
                        pending_update.discount_id
                    )
                else:
                    pending_update.discount = None
                subscription_update_repository = (
                    SubscriptionUpdateRepository.from_session(session)
                )
                # Check before apply_update() changes subscription.product
                pending_update_resets_cycle = (
                    pending_update.is_interval_changed()
                    or pending_update.proration_behavior
                    == SubscriptionProrationBehavior.reset
                )
                try:
                    pending_update.apply_update()
                except NoPricesForCurrencies:
                    # The target product's prices in the subscription's currency
                    # were archived after this update was scheduled. Discard the
                    # stale update and cycle on the current product rather than
                    # leaving the subscription permanently locked.
                    log.warning(
                        "Skipping scheduled subscription update: "
                        "target product has no price for the subscription currency",
                        subscription_id=subscription.id,
                        subscription_update_id=pending_update.id,
                        product_id=pending_update.product_id,
                        currency=subscription.currency,
                    )
                    pending_update_resets_cycle = False
                    await subscription_update_repository.soft_delete(pending_update)
                else:
                    await subscription_update_repository.update(pending_update)
                    if pending_update.product_id is not None:
                        product_changed = True
                        await session.flush()
                        replaced_meters = await self._get_replaced_meters(
                            session, subscription, previous_meters
                        )
                        await self.enqueue_benefits_grants(session, subscription)
                subscription.pending_update = None

            if update_cycle_dates and not pending_update_resets_cycle:
                current_period_end = subscription.current_period_end
                subscription.current_period_start = current_period_end
                if previous_status == SubscriptionStatus.trialing:
                    subscription.anchor_day = current_period_end.day
                subscription.current_period_end = (
                    subscription.recurring_interval.get_next_period(
                        current_period_end,
                        subscription.anchor_day,
                        subscription.recurring_interval_count,
                    )
                )

            self._clear_expired_discount(subscription)

            await self._create_cycle_billing_entries(session, subscription)

            # Trial conversion is part of the normal renewal path: a trialing
            # subscription becomes active on its first billed cycle. This must
            # NOT run on the revoke path, where the status has just been set to
            # ``canceled`` above and must be preserved.
            if previous_status == SubscriptionStatus.trialing:
                subscription.status = SubscriptionStatus.active

        # Meter period coincides with billing here, so we don't settle it
        # separately: the renewal order below sweeps its pending entries too.

        # Re-arm the meter clock off the new billing period (also starts it at
        # trial conversion).
        if not revoke:
            subscription.initialize_meter_period(subscription.current_period_start)

        await billing_interval_service.record_subscription(
            session, subscription, effective_at=cycle_at
        )

        repository = SubscriptionRepository.from_session(session)
        subscription = await repository.release_scheduler_lock(subscription)

        reset_at = min(cycle_at, utc_now())
        reset_meter_ids = await self.reset_meters(
            session,
            subscription,
            reset_at=reset_at,
            include_meter_credits=not revoke,
            exclude_meter_ids=set(replaced_meters),
            carry_overdraft=True,
        )
        # After the live meters are reset, so the moved credits start their window.
        for meter, successor in replaced_meters.values():
            # A live meter the new product only credits has no grant yet, so
            # `reset_meters` skipped it. It matches the same events, so start its
            # window here, unless another subscription owns it.
            if successor.id not in reset_meter_ids:
                reset_meter_ids.add(successor.id)
                if not await repository.is_meter_used_by_other_subscription(
                    subscription, subscription.customer_id, successor.id
                ):
                    await self.reset_customer_meter(
                        session,
                        subscription.organization,
                        subscription.customer,
                        successor,
                        reset_at=reset_at,
                    )
            await self.reset_customer_meter(
                session,
                subscription.organization,
                subscription.customer,
                meter,
                reset_at=reset_at,
                to_meter=successor,
                subscription=subscription,
            )
        # The customer's other credits, such as one-time packs, move with the
        # subscription: a catalog migration leaves them in place until now.
        if product_changed:
            await self.move_retired_meter_credits(
                session,
                subscription.organization,
                subscription.customer,
                reset_at=reset_at,
                reset_meter_ids=reset_meter_ids,
                exclude_meter_ids=set(replaced_meters),
                subscription=subscription,
            )

        if revoke:
            billing_reason = OrderBillingReasonInternal.subscription_cancel
        elif previous_status == SubscriptionStatus.trialing:
            billing_reason = OrderBillingReasonInternal.subscription_cycle_after_trial
        else:
            billing_reason = OrderBillingReasonInternal.subscription_cycle

        if payment_mode == PaymentMode.sync:
            await self._create_subscription_update_order(
                session,
                subscription,
                billing_reason,
                cutoff=cycle_at,
                period_start=usage_period_start,
            )
        else:
            enqueue_job(
                "order.create_subscription_order",
                subscription.id,
                billing_reason,
                cutoff=cycle_at.isoformat(),
                period_start=usage_period_start.isoformat(),
            )

        if not revoke:
            await self._send_webhook(
                session, subscription, WebhookEventType.subscription_cycled
            )

        return subscription

    async def should_expire_trial(
        self, session: AsyncReadSession, subscription: Subscription
    ) -> bool:
        if not subscription.trialing or subscription.cancel_at_period_end:
            return False
        if not subscription.has_future_charges:
            return False
        if self._has_payment_method(subscription) and (
            self._has_complete_billing_address(subscription)
        ):
            return False
        # A change the merchant scheduled for the trial end is applied as is,
        # unless it only moves the subscription to another version of its product.
        return subscription.pending_update is None or (
            await self._only_switches_product_version(session, subscription)
        )

    async def _only_switches_product_version(
        self, session: AsyncReadSession, subscription: Subscription
    ) -> bool:
        pending_update = subscription.pending_update
        if (
            pending_update is None
            or pending_update.product_id is None
            or pending_update.seats is not None
            or pending_update.units is not None
            or pending_update.discount_id is not None
            or pending_update.discount_unset
        ):
            return False
        external_id = subscription.product.external_id
        if external_id is None:
            return False
        product_repository = ProductRepository.from_session(session)
        return external_id == await product_repository.get_external_id(
            pending_update.product_id
        )

    async def expire_trial(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
    ) -> Subscription:
        trial_end = subscription.current_period_end
        reactivation_period = timedelta(
            days=subscription.organization.trial_ended_reactivation_period
        )
        subscription.status = SubscriptionStatus.trial_ended
        subscription.ends_at = trial_end + reactivation_period
        subscription.pause_at_period_end = False
        subscription.resumes_at = None
        ctx.record_billing_state(effective_at=trial_end)
        await self.enqueue_benefits_grants(session, subscription)
        repository = SubscriptionRepository.from_session(session)
        return await repository.release_scheduler_lock(subscription)

    def is_trial_ended_expired(self, subscription: Subscription) -> bool:
        return (
            subscription.status == SubscriptionStatus.trial_ended
            and subscription.ends_at is not None
            and subscription.ends_at <= utc_now()
        )

    async def revoke_trial_ended(
        self, session: AsyncSession, subscription: Subscription
    ) -> Subscription:
        async with SubscriptionUpdateContext(
            session, subscription, self, notify_customer=False
        ) as ctx:
            return await self.revoke(session, ctx, subscription)

    def _clear_expired_discount(
        self,
        subscription: Subscription,
        period_start: datetime | None = None,
    ) -> None:
        if subscription.discount is None:
            return

        if subscription.discount_applied_at is None:
            subscription.discount_applied_at = subscription.current_period_start

        # Meter cycles settle at the meter-period boundary, which advances
        # independently of (and faster than) the billing period. Check against
        # that boundary so calendar-month discounts expire on time even when
        # the billing period hasn't rolled over yet.
        check_period_start = period_start or subscription.current_period_start
        if subscription.discount.is_repetition_expired(
            subscription.discount_applied_at,
            check_period_start,
        ):
            subscription.discount = None

    async def _create_cycle_billing_entries(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        order: Order | None = None,
    ) -> None:
        event = await event_service.create_event(
            session, self._build_cycle_event(subscription)
        )
        billing_entry_repository = BillingEntryRepository.from_session(session)
        for entry in self._build_cycle_billing_entries(
            subscription, event, order=order
        ):
            await billing_entry_repository.create(entry)

    def _build_cycle_event(self, subscription: Subscription) -> Event:
        return build_system_event(
            SystemEvent.subscription_cycled,
            customer=subscription.customer,
            organization=subscription.organization,
            metadata=SubscriptionCycledMetadata(
                subscription_id=str(subscription.id),
                product_id=str(subscription.product_id),
                amount=subscription.amount,
                currency=subscription.currency,
                recurring_interval=subscription.recurring_interval.value,
                recurring_interval_count=subscription.recurring_interval_count,
            ),
        )

    def _build_cycle_billing_entries(
        self,
        subscription: Subscription,
        event: Event,
        *,
        order: Order | None = None,
    ) -> Sequence[BillingEntry]:
        prices: list[tuple[ProductPrice, int, OrderItem | None]]
        if order is None:
            prices = [
                (price.product_price, price.amount, None)
                for price in subscription.subscription_product_prices
                if is_static_price(price.product_price)
            ]
            discount = subscription.discount
            discounts = [
                discount.get_discount_amount(amount, subscription.currency)
                if discount
                else 0
                for _, amount, _ in prices
            ]
        else:
            prices = [
                (item.product_price, item.amount, item)
                for item in order.items
                if item.product_price is not None
            ]
            discount = order.discount
            discounts = (
                discount.allocate_discount_amounts(
                    [amount for _, amount, _ in prices], order.currency
                )
                if discount
                else [0] * len(prices)
            )

        entries: list[BillingEntry] = []
        for (product_price, amount, order_item), discount_amount in zip(
            prices, discounts, strict=True
        ):
            if order_item is not None:
                order_item.start_timestamp = subscription.current_period_start
                order_item.end_timestamp = subscription.current_period_end
            entries.append(
                BillingEntry(
                    start_timestamp=subscription.current_period_start,
                    end_timestamp=subscription.current_period_end,
                    type=BillingEntryType.cycle,
                    direction=BillingEntryDirection.debit,
                    amount=amount,
                    currency=subscription.currency,
                    customer=subscription.customer,
                    product_price=product_price,
                    discount=discount,
                    discount_amount=discount_amount,
                    subscription=subscription,
                    event=event,
                    order_item=order_item,
                )
            )
        return entries

    async def _get_meters(
        self, session: AsyncSession, subscription: Subscription
    ) -> dict[uuid.UUID, Meter]:
        """Meters the subscription's prices bill or its product's benefits credit."""
        meters = {
            price.meter_id: price.meter
            for price in subscription.prices
            if is_metered_price(price)
        }
        meter_repository = MeterRepository.from_session(session)
        for benefit in subscription.product.benefits:
            if benefit.type != BenefitType.meter_credit:
                continue
            properties = cast(BenefitMeterCreditProperties, benefit.properties)
            meter_id = uuid.UUID(properties["meter_id"])
            if meter_id in meters:
                continue
            meter = await meter_repository.get_by_id(meter_id)
            if meter is not None:
                meters[meter_id] = meter
        return meters

    async def _get_replaced_meters(
        self,
        session: AsyncSession,
        subscription: Subscription,
        previous_meters: dict[uuid.UUID, Meter],
    ) -> dict[uuid.UUID, tuple[Meter, Meter]]:
        """
        Meters a product change replaced with their live version, by old meter id.

        Their unused credits move to the live version, unless another of the
        customer's subscriptions still uses the old one.
        """
        current_meters = await self._get_meters(session, subscription)
        meter_repository = MeterRepository.from_session(session)
        repository = SubscriptionRepository.from_session(session)
        replaced: dict[uuid.UUID, tuple[Meter, Meter]] = {}
        for meter_id, meter in previous_meters.items():
            if meter_id in current_meters or meter.external_id is None:
                continue
            successor = await meter_repository.get_by_external_id_and_organization(
                meter.external_id, meter.organization_id
            )
            if successor is None or successor.id not in current_meters:
                continue
            if await repository.is_meter_used_by_other_subscription(
                subscription, subscription.customer_id, meter_id
            ):
                continue
            replaced[meter_id] = (meter, successor)
        return replaced

    async def reset_meters(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        reset_at: datetime | None = None,
        include_meter_credits: bool = True,
        exclude_meter_ids: set[uuid.UUID] | None = None,
        carry_overdraft: bool = False,
    ) -> set[uuid.UUID]:
        """
        Resets the meters the subscription bills or credits to start fresh,
        optionally reporting rollover units if applicable. Returns the ids of the
        meters it reset.

        This should be called when creating a new subscription or cycling an
        existing one. Meters are taken from the metered prices and from the
        granted meter-credit benefits, so a meter that is only credited is reset
        too, whether or not the renewal payment succeeds: its credits were for
        the period that just ended. A meter is left to the live subscription
        that owns it: the earliest that bills it, or the earliest that credits
        it when none bills it. A renewal passes `carry_overdraft`, so a meter
        no price bills starts the next window in debt.
        """
        meters: dict[tuple[uuid.UUID, uuid.UUID], tuple[Customer, Meter]] = {
            (subscription.customer_id, price.meter_id): (
                subscription.customer,
                price.meter,
            )
            for price in subscription.prices
            if is_metered_price(price)
        }
        billed_meters = set(meters)
        if include_meter_credits:
            benefit_grant_repository = BenefitGrantRepository.from_session(session)
            grants = await benefit_grant_repository.list_granted_meter_credits_by_subscription(
                subscription.id
            )
            meter_repository = MeterRepository.from_session(session)
            for grant in grants:
                properties = cast(
                    BenefitMeterCreditProperties, grant.benefit.properties
                )
                meter_id = uuid.UUID(properties["meter_id"])
                if (grant.customer_id, meter_id) in meters:
                    continue
                meter = await meter_repository.get_by_id(meter_id)
                if meter is not None:
                    meters[(grant.customer_id, meter_id)] = (grant.customer, meter)

        repository = SubscriptionRepository.from_session(session)
        reset_meter_ids: set[uuid.UUID] = set()
        for key, (customer, meter) in meters.items():
            if exclude_meter_ids and meter.id in exclude_meter_ids:
                continue
            if await repository.is_meter_owned_by_other_subscription(
                subscription, customer.id, meter.id, bills_meter=key in billed_meters
            ):
                continue
            await self.reset_customer_meter(
                session,
                subscription.organization,
                customer,
                meter,
                reset_at=reset_at,
                carry_overdraft=carry_overdraft and key not in billed_meters,
            )
            reset_meter_ids.add(meter.id)
        return reset_meter_ids

    async def move_retired_meter_credits(
        self,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        *,
        reset_at: datetime,
        reset_meter_ids: set[uuid.UUID],
        exclude_meter_ids: Collection[uuid.UUID] = (),
        subscription: Subscription | None = None,
        catalog_migration: CatalogMigration | None = None,
    ) -> bool:
        """
        Move the customer's leftover credits from old meter versions to the
        live ones. This covers credits outside a subscription, like one-time
        packs, so all unused credits move, not only rollover ones.

        `reset_meter_ids`: live meters already reset. Updated in place.
        Returns True if any credits moved.
        """
        customer_meter_repository = CustomerMeterRepository.from_session(session)
        subscription_repository = SubscriptionRepository.from_session(session)
        moved = False
        for (
            meter,
            live_meter,
        ) in await customer_meter_repository.get_retired_meters_with_live_versions(
            customer.id
        ):
            if meter.id in exclude_meter_ids:
                continue
            (
                rollover_units,
                non_rollover_units,
            ) = await customer_meter_service.get_unused_units(
                session, customer, meter, cutoff=reset_at
            )
            if rollover_units + non_rollover_units <= 0:
                continue
            # The live meter already counted past usage. Reset it first so the
            # moved credits aren't spent on it, unless a subscription resets it.
            if (
                live_meter.id not in reset_meter_ids
                and not await subscription_repository.is_meter_used_by_customer(
                    customer.id, live_meter.id
                )
            ):
                reset_meter_ids.add(live_meter.id)
                await self.reset_customer_meter(
                    session,
                    organization,
                    customer,
                    live_meter,
                    reset_at=reset_at,
                    include_non_rollover=True,
                )
            await self.reset_customer_meter(
                session,
                organization,
                customer,
                meter,
                reset_at=reset_at,
                to_meter=live_meter,
                include_non_rollover=True,
                subscription=subscription,
                catalog_migration=catalog_migration,
            )
            moved = True
        return moved

    async def reset_customer_meter(
        self,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter: Meter,
        *,
        reset_at: datetime | None = None,
        to_meter: Meter | None = None,
        include_non_rollover: bool = False,
        subscription: Subscription | None = None,
        catalog_migration: CatalogMigration | None = None,
        carry_overdraft: bool = False,
    ) -> None:
        """
        Reset the customer's meter, crediting back its unused rollover units.

        With `to_meter`, the unused units are credited there instead: a meter
        version the customer no longer uses hands them to its live version. With
        `include_non_rollover`, unused non-rollover units are carried too, for a
        meter no renewal would reset. With `carry_overdraft`, usage beyond the
        credits is debited from the next window, for a meter no price bills.

        A move is auditable: the reset names `to_meter_id`, and each credit is a
        child of the reset with reason `meter_version_change`, `from_meter_id`
        and the `subscription_id` or `catalog_migration_id` that moved it.
        """
        (
            rollover_units,
            non_rollover_units,
        ) = await customer_meter_service.get_unused_units(
            session, customer, meter, cutoff=reset_at
        )
        overdraft_units = (
            await customer_meter_service.get_overdraft_units(
                session, customer, meter, cutoff=reset_at
            )
            if carry_overdraft and rollover_units + non_rollover_units == 0
            else Decimal(0)
        )
        reset_metadata: MeterResetMetadata = {"meter_id": str(meter.id)}
        if to_meter is not None:
            reset_metadata["to_meter_id"] = str(to_meter.id)
        reset_event = await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.meter_reset,
                customer=customer,
                organization=organization,
                metadata=reset_metadata,
                timestamp=reset_at,
            ),
        )
        for units, rollover in (
            (non_rollover_units if include_non_rollover else 0, False),
            (rollover_units, True),
        ):
            if units <= 0:
                continue
            metadata: MeterCreditedMetadata = {
                "meter_id": str(meter.id),
                "units": float(units),
                "rollover": rollover,
                "reason": "benefit",
            }
            if to_meter is not None:
                metadata["meter_id"] = str(to_meter.id)
                metadata["reason"] = "meter_version_change"
                metadata["from_meter_id"] = str(meter.id)
                if subscription is not None:
                    metadata["subscription_id"] = str(subscription.id)
                if catalog_migration is not None:
                    metadata["catalog_migration_id"] = str(catalog_migration.id)
            event = build_system_event(
                SystemEvent.meter_credited,
                customer=customer,
                organization=organization,
                metadata=metadata,
                timestamp=reset_at,
            )
            if to_meter is not None:
                event.parent_id = reset_event.id
                event.root_id = reset_event.root_id
            await event_service.create_event(session, event)

        if overdraft_units > 0:
            overdraft_metadata: MeterCreditedMetadata = {
                "meter_id": str(meter.id),
                "units": -float(overdraft_units),
                "rollover": False,
                "reason": "overdraft",
            }
            await event_service.create_event(
                session,
                build_system_event(
                    SystemEvent.meter_credited,
                    customer=customer,
                    organization=organization,
                    metadata=overdraft_metadata,
                    timestamp=reset_at,
                ),
            )

    def _enqueue_meter_cycle_order(
        self, subscription: Subscription, cutoff: datetime
    ) -> None:
        """
        Enqueue a meter-cycle order for usage before ``cutoff``.
        Snapshots the current product and prices so a product switch in
        the meantime still bills the old product's usage.
        """
        enqueue_job(
            "order.create_meter_cycle_order",
            subscription.id,
            cutoff.isoformat(),
            [spp.product_price_id for spp in subscription.subscription_product_prices],
            subscription.product_id,
            period_start=(
                subscription.current_meter_period_start
                or subscription.current_period_start
            ).isoformat(),
        )

    def check_meter_cycle_lag(self, subscription: Subscription) -> None:
        """Raise ``SubscriptionMeterCycleLag`` when the meter clock is more
        than one period behind ``now``, halting the cycle for manual catch-up.

        No-op when the subscription has no meter clock configured
        (``meter_interval``/``current_meter_period_end`` unset), so the billing
        cycle can proceed normally. Shared by ``cycle_meters`` (meter-only path)
        and the cycling task's billing path so the guard holds regardless of
        which boundary triggered the run.
        """
        boundary = subscription.current_meter_period_end
        if (
            boundary is None
            or subscription.meter_interval is None
            or subscription.meter_interval_count is None
        ):
            return
        next_period_end = subscription.meter_interval.get_next_period(
            boundary,
            subscription.anchor_day,
            subscription.meter_interval_count,
        )
        now = utc_now()
        if next_period_end <= now:
            # >1 period elapsed. Replaying per period is unsafe — async grants
            # would race the next settlement — so halt (lock left set) and page
            # for a manual catch-up.
            raise SubscriptionMeterCycleLag(subscription, boundary, now)

    async def cycle_meters(
        self, session: AsyncSession, subscription: Subscription
    ) -> Subscription:
        """
        Run the metered slice of the cycle at a meter-period boundary.

        Settles the elapsed period's overage as a ``subscription_meter_cycle`` order,
        then unconditionally resets meters, re-grants meter-credit benefits and
        advances the meter clock. Reset and re-grant happen whether or not there was
        overage to bill, so credits keep pacing even on zero-overage periods.
        Sub-minimum overage isn't carried: the order flow adds it to the customer
        balance and applies it to the next order.

        While the subscription isn't active (e.g. past_due), the cycle is frozen:
        the clock still advances but settlement, reset and re-grant are skipped
        until the subscription recovers.
        """
        boundary = subscription.current_meter_period_end
        if (
            boundary is None
            or subscription.meter_interval is None
            or subscription.meter_interval_count is None
        ):
            # No meter cycle, but dispatch locked the row: clear it or the
            # subscription (billing renewal included) never cycles again.
            repository = SubscriptionRepository.from_session(session)
            return await repository.release_scheduler_lock(subscription)

        now = utc_now()

        # Frozen while inactive (e.g. past_due): advance the clock so the scheduler
        # re-arms, but don't settle/reset/grant — granting for unpaid time hands out
        # a paid-tier allowance. Usage accrues and bills on recovery (mark_active).
        if not subscription.active:
            period_end = boundary
            while period_end <= now:
                subscription.current_meter_period_start = period_end
                period_end = subscription.meter_interval.get_next_period(
                    period_end,
                    subscription.anchor_day,
                    subscription.meter_interval_count,
                )
            subscription.current_meter_period_end = period_end
            await self._after_subscription_updated(
                session,
                subscription,
                previous_status=subscription.status,
                previous_is_canceled=subscription.canceled,
            )
            repository = SubscriptionRepository.from_session(session)
            return await repository.release_scheduler_lock(subscription)

        self.check_meter_cycle_lag(subscription)

        next_period_end = subscription.meter_interval.get_next_period(
            boundary,
            subscription.anchor_day,
            subscription.meter_interval_count,
        )

        # Drop a lapsed discount before settling: the meter-cycle order applies
        # `subscription.discount`, so mirror the billing cycle's expiry check
        # instead of relying on it to have run first. Pass the meter boundary
        # as the period start so calendar-month durations expire on time even
        # when the billing period hasn't advanced.
        self._clear_expired_discount(subscription, period_start=boundary)

        # Settlement stops at the boundary, so it excludes the reset and re-grant below.
        self._enqueue_meter_cycle_order(subscription, boundary)

        await self.reset_meters(
            session, subscription, reset_at=boundary, carry_overdraft=True
        )
        enqueue_job(
            "benefit.enqueue_benefit_grant_cycles", subscription_id=subscription.id
        )

        subscription.current_meter_period_start = boundary
        subscription.current_meter_period_end = next_period_end
        await self._after_subscription_updated(
            session,
            subscription,
            previous_status=subscription.status,
            previous_is_canceled=subscription.canceled,
        )

        repository = SubscriptionRepository.from_session(session)
        subscription = await repository.release_scheduler_lock(subscription)
        return subscription

    async def _after_subscription_created(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        await self._send_webhook(
            session, subscription, WebhookEventType.subscription_created
        )

        await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.subscription_created,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata=SubscriptionCreatedMetadata(
                    subscription_id=str(subscription.id),
                    product_id=str(subscription.product_id),
                    amount=subscription.amount,
                    currency=subscription.currency,
                    recurring_interval=subscription.recurring_interval.value,
                    recurring_interval_count=subscription.recurring_interval_count,
                    started_at=subscription.started_at.isoformat(),
                ),
                timestamp=subscription.created_at,
            ),
        )

        # ⚠️ In some cases, the subscription is immediately active
        # Make sure then to perform all the operations required!
        if subscription.active:
            await self._on_subscription_activated(session, subscription, False)

        enqueue_job("customer.state_changed", subscription.customer_id)
        # The change may move the customer to another meter version.
        enqueue_job("reducer.resend_billed_versions", subscription.customer_id)

    async def update(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
        *,
        update: SubscriptionUpdate,
    ) -> Subscription:
        proration_behavior = (
            update.proration_behavior
            if isinstance(
                update,
                SubscriptionUpdateBase
                | SubscriptionUpdateSeats
                | SubscriptionUpdateUnits,
            )
            and update.proration_behavior is not MISSING
            else None
        )
        if proration_behavior == SubscriptionProrationBehavior.reset and (
            not isinstance(update, SubscriptionUpdateBase) or update.changes_product
        ):
            organization = subscription.organization
            if not organization.feature_settings.get(
                "reset_proration_behavior_enabled"
            ):
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "proration_behavior"),
                            "msg": "The 'reset' proration behavior is not enabled for this organization.",
                            "input": proration_behavior,
                        }
                    ]
                )

        if isinstance(update, SubscriptionUpdateBase):
            if update.changes_product:
                subscription = await self.update_product(
                    session,
                    ctx,
                    subscription,
                    product_id=None
                    if update.product_id is MISSING
                    else update.product_id,
                    external_product_id=None
                    if update.external_product_id is MISSING
                    else update.external_product_id,
                    proration_behavior=proration_behavior,
                    discount=update.discount,
                    trial_end=None if update.trial_end is MISSING else update.trial_end,
                )
            # Only update discount if product is not being updated,
            # otherwise it will be handled in update_product()
            # with the right timing depending on proration_behavior
            elif update.discount:
                subscription = await self.update_discount(
                    session,
                    ctx,
                    subscription,
                    discount=update.discount,
                )

            if update.trial_end is not MISSING:
                subscription = await self.update_trial(
                    session, ctx, subscription, trial_end=update.trial_end
                )

            if update.has_metadata:
                metadata_only = not update.model_dump(
                    exclude_unset=True, exclude={"metadata"}
                )
                if metadata_only and json.dumps(
                    update.metadata, sort_keys=True
                ) == json.dumps(subscription.user_metadata, sort_keys=True):
                    ctx.mark_unchanged()
                subscription = await self.update_metadata(
                    session, ctx, subscription, metadata=update.metadata
                )

        if isinstance(update, SubscriptionUpdateSeats):
            subscription = await self.update_seats(
                session,
                ctx,
                subscription,
                seats=update.seats,
                proration_behavior=proration_behavior,
            )

        if isinstance(update, SubscriptionUpdateUnits):
            subscription = await self.update_units(
                session,
                ctx,
                subscription,
                units=update.units,
                proration_behavior=proration_behavior,
            )

        if isinstance(update, SubscriptionUpdateBillingPeriod):
            subscription = await self.update_currrent_billing_period_end(
                session,
                ctx,
                subscription,
                new_period_end=update.current_billing_period_end,
            )

        if isinstance(update, SubscriptionCancel):
            uncancel = update.cancel_at_period_end is False

            if uncancel:
                subscription = await self.uncancel(session, ctx, subscription)
            else:
                subscription = await self.cancel(
                    session,
                    ctx,
                    subscription,
                    customer_reason=update.customer_cancellation_reason,
                    customer_comment=update.customer_cancellation_comment,
                )

        if isinstance(update, SubscriptionRevoke):
            subscription = await self._perform_cancellation(
                session,
                ctx,
                subscription,
                customer_reason=update.customer_cancellation_reason,
                customer_comment=update.customer_cancellation_comment,
                immediately=True,
                bill_usage=True,
            )

        if isinstance(update, SubscriptionPause):
            if update.pause_at_period_end:
                subscription = await self.pause(
                    session, ctx, subscription, resumes_at=update.resumes_at
                )
            else:
                subscription = await self.cancel_scheduled_pause(
                    session, ctx, subscription
                )

        if isinstance(update, SubscriptionResume):
            subscription = await self.resume(session, ctx, subscription)

        if isinstance(update, SubscriptionUpdateClear):
            subscription = await self.clear_pending_update(session, ctx, subscription)

        return subscription

    async def validate_product_change(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        product_id: uuid.UUID | None = None,
        external_product_id: str | None = None,
        allowed_visibilities: frozenset[Visibility] = frozenset(Visibility),
    ) -> tuple[Product, PriceSet]:
        if subscription.revoked or subscription.cancel_at_period_end:
            raise AlreadyCanceledSubscription(subscription)

        if subscription.status == SubscriptionStatus.trial_ended:
            raise InactiveSubscription(subscription)

        product_repository = ProductRepository.from_session(session)
        options = (
            undefer(Product.is_deletable),
            *product_repository.get_eager_options(),
        )
        loc: str
        input_value: uuid.UUID | str
        if external_product_id is not None:
            loc, input_value = "external_product_id", external_product_id
            product = await product_repository.get_by_external_id_and_organization(
                external_product_id,
                subscription.product.organization_id,
                options=options,
            )
        else:
            assert product_id is not None
            loc, input_value = "product_id", product_id
            product = await product_repository.get_by_id_and_organization(
                product_id, subscription.product.organization_id, options=options
            )

        if product is None:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", loc),
                        "msg": "Product does not exist.",
                        "input": input_value,
                    }
                ]
            )

        if product.is_archived:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", loc),
                        "msg": "Product is archived.",
                        "input": input_value,
                    }
                ]
            )

        if not product.is_current:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", loc),
                        "msg": "Product is no longer sold. Use the current version.",
                        "input": input_value,
                    }
                ]
            )

        if product.visibility not in allowed_visibilities:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", loc),
                        "msg": "Product visibility is not allowed.",
                        "input": input_value,
                    }
                ]
            )

        if not product.is_recurring:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", loc),
                        "msg": "Product is not recurring.",
                        "input": input_value,
                    }
                ]
            )

        try:
            currency_prices = PriceSet.from_product(product, subscription.currency)
        except NoPricesForCurrencies as e:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", loc),
                        "msg": "This product doesn't have a price for the subscription currency.",
                        "input": input_value,
                    }
                ]
            ) from e

        for price in currency_prices:
            if is_custom_price(price):
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", loc),
                            "msg": "Can't update to a product with custom prices.",
                            "input": input_value,
                        }
                    ]
                )

        # Seat → non-seat plan changes are not yet supported.
        old_has_seat_prices = any(is_seat_price(p) for p in subscription.prices)
        new_has_seat_prices = any(is_seat_price(p) for p in currency_prices)
        if old_has_seat_prices and not new_has_seat_prices:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", loc),
                        "msg": "Can't switch from a seat-based to a non-seat-based product.",
                        "input": input_value,
                    }
                ]
            )

        return product, currency_prices

    async def validate_units_change(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        units: int,
    ) -> None:
        if subscription.revoked or subscription.cancel_at_period_end:
            raise AlreadyCanceledSubscription(subscription)

        if subscription.status == SubscriptionStatus.trial_ended:
            raise InactiveSubscription(subscription)

        unit_price = subscription.get_price_by_type(ProductPriceUnit)
        if unit_price is None:
            raise NotAUnitBasedSubscription(subscription, units)

        self._validate_units_against_price(subscription, unit_price, units)

        # Immediate unit changes keep the live count through cycle, when a
        # scheduled product change is applied.
        pending = subscription.pending_update
        if pending is not None and pending.product_id is not None:
            product_repository = ProductRepository.from_session(session)
            pending_product = await product_repository.get_by_id(
                pending.product_id,
                options=product_repository.get_eager_options(),
            )
            if pending_product is None:
                return
            try:
                pending_prices = PriceSet.from_product(
                    pending_product, subscription.currency
                )
            except NoPricesForCurrencies:
                return
            pending_unit_price = pending_prices.get_unit_price()
            if pending_unit_price is not None:
                self._validate_units_against_price(
                    subscription, pending_unit_price, units
                )

    def _validate_units_against_price(
        self,
        subscription: Subscription,
        unit_price: ProductPriceUnit,
        units: int,
    ) -> None:
        minimum_units = unit_price.get_minimum_purchasable_units()
        if units < minimum_units:
            raise BelowMinimumUnits(subscription, minimum_units, units)

        maximum_units = unit_price.get_maximum_units()
        if maximum_units is not None and units > maximum_units:
            raise AboveMaximumUnits(subscription, maximum_units, units)

    async def validate_seats_change(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        seats: int,
    ) -> None:
        if subscription.revoked or subscription.cancel_at_period_end:
            raise AlreadyCanceledSubscription(subscription)

        if subscription.status == SubscriptionStatus.trial_ended:
            raise InactiveSubscription(subscription)

        seat_price = subscription.get_price_by_type(ProductPriceSeatUnit)
        if seat_price is None:
            raise NotASeatBasedSubscription(subscription, seats)

        minimum_seats = seat_price.get_minimum_seats()
        if seats < minimum_seats:
            raise BelowMinimumSeats(subscription, minimum_seats, seats)

        maximum_seats = seat_price.get_maximum_seats()
        if maximum_seats is not None and seats > maximum_seats:
            raise AboveMaximumSeats(subscription, maximum_seats, seats)

        assigned_count = await seat_service.count_assigned_seats_for_subscription(
            session, subscription
        )
        if seats < assigned_count:
            raise SeatsAlreadyAssigned(subscription, assigned_count, seats)

    async def update_product(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
        *,
        product_id: uuid.UUID | None = None,
        external_product_id: str | None = None,
        proration_behavior: ProrationBehaviorSetting | None = None,
        discount: uuid.UUID | Literal["unset"] | None = None,
        trial_end: datetime | Literal["now"] | None = None,
        allowed_visibilities: frozenset[Visibility] = frozenset(Visibility),
        catalog_migration: CatalogMigration | None = None,
    ) -> Subscription:
        previous_product = subscription.product
        previous_prices = [*subscription.prices]

        product, currency_prices = await self.validate_product_change(
            session,
            subscription,
            product_id=product_id,
            external_product_id=external_product_id,
            allowed_visibilities=allowed_visibilities,
        )

        old_has_seat_prices = any(is_seat_price(p) for p in previous_prices)
        new_has_seat_prices = any(is_seat_price(p) for p in currency_prices)

        was_trialing = subscription.status == SubscriptionStatus.trialing
        new_trial_end: datetime | None = None
        ends_trial = False
        if was_trialing:
            if isinstance(trial_end, datetime):
                new_trial_end = trial_end
            else:
                new_trial_end = self._resolve_trial_end(subscription, product)
            ends_trial = new_trial_end is None

        # Add event for the subscription plan change
        event = await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.subscription_product_updated,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata={
                    "subscription_id": str(subscription.id),
                    "old_product_id": str(previous_product.id),
                    "new_product_id": str(product.id),
                },
            ),
        )

        organization_repository = OrganizationRepository.from_session(session)
        organization = await organization_repository.get_by_id(product.organization_id)
        assert organization is not None

        async with self.resolve_discount(
            session, ctx, subscription, discount=discount, product=product
        ) as resolved_discount:
            assert is_recurring_product(product)
            # We are checking for product.is_recurring instead of is_recurring_product
            # because legacy products will have is_recurring but not be of type RecurringProduct
            # which is_recurring_product asserts.
            assert previous_product.is_recurring

            proration_behavior = resolve_proration_behavior(
                subscription,
                proration_behavior or organization.proration_behavior,
                product=product,
            )

            is_initial_seat_transition = self._promote_seats_for_seat_transition(
                subscription, currency_prices, proration_behavior, product.id
            )
            self._promote_units_for_unit_transition(
                subscription, currency_prices, proration_behavior, product.id
            )

            subscription_update_repository = SubscriptionUpdateRepository.from_session(
                session
            )

            subscription_update, billing_entries = generate_subscription_update(
                subscription,
                proration_behavior,
                product=product,
                discount=resolved_discount,
            )
            if catalog_migration is not None:
                subscription_update.catalog_migration_id = catalog_migration.id
            if proration_behavior == SubscriptionProrationBehavior.next_period:
                subscription.pending_update = (
                    await subscription_update_repository.upsert(subscription_update)
                )
            else:
                await subscription_update_repository.soft_delete_unapplied_by_subscription_id(
                    subscription.id
                )
                subscription.pending_update = None

                # Skip proration for trialing subscriptions - no billing during trial
                if not was_trialing:
                    for entry in billing_entries:
                        entry.event = event
                        session.add(entry)

                # Settle the old product's overage before the switch: its metered
                # prices and meters disappear once apply_update() runs.
                if (
                    not was_trialing
                    and subscription.current_meter_period_end is not None
                ):
                    self._enqueue_meter_cycle_order(
                        subscription, subscription_update.applies_at
                    )

                effective_proration_behavior = (
                    subscription_update.get_effective_proration_behavior()
                )
                ctx.set_previous_product(previous_product)
                await subscription_update_repository.create(subscription_update)
                subscription = subscription_update.apply_update()
                if was_trialing:
                    if ends_trial:
                        # End the trial immediately - cycle() below will transition
                        # to active and bill the customer for the new period.
                        subscription.trial_end = subscription.current_period_end = (
                            subscription_update.applies_at
                        )
                    else:
                        assert new_trial_end is not None
                        subscription.trial_end = new_trial_end
                        subscription.current_period_end = new_trial_end
                # Re-arm the meter clock from the new product's cadence (cleared if
                # it has none) so it isn't left on a stale boundary. None in a trial.
                subscription.initialize_meter_period(
                    None if was_trialing else subscription.current_period_start,
                    containing=utc_now(),
                )
                session.add(subscription)
                await session.flush()

                if was_trialing and ends_trial:
                    ctx.set_billing_effect("cycle")
                else:
                    ctx.record_billing_state(
                        effective_at=subscription_update.applies_at
                    )
                    if (
                        effective_proration_behavior.is_immediate()
                        and not was_trialing
                        and billing_entries
                    ):
                        ctx.set_billing_effect("invoice")

                # When transitioning from non-seat to seat-based pricing, promote
                # the billing customer to a 'team' customer and claim a seat for
                # them so they keep benefit access immediately after the switch.
                if is_initial_seat_transition:
                    await customer_service.upgrade_to_team(
                        session, subscription.customer
                    )
                    if subscription.active:
                        await seat_service.assign_seat(
                            session,
                            subscription,
                            customer_id=subscription.customer_id,
                            immediate_claim=True,
                            plan_change_id=subscription_update.id,
                        )

                await self.enqueue_benefits_grants(
                    session, subscription, plan_change_id=subscription_update.id
                )

                # Seat-based subscriptions short-circuit enqueue_benefits_grants
                # while active, so existing claimed seats won't pick up the new
                # product's benefits without an explicit re-sync.
                if product.has_seat_based_price and subscription.active:
                    await seat_service.update_subscription_benefits_grants(
                        session, subscription, plan_change_id=subscription_update.id
                    )

                # Send product change email notification
                await self.send_subscription_updated_email(
                    session, subscription, proration_behavior
                )

            if resolved_discount is not None:
                ctx.add_event_metadata(
                    discount_id=None
                    if resolved_discount == "unset"
                    else str(resolved_discount.id),
                )
            ctx.add_event_metadata(
                product_id=str(product.id),
                proration_behavior=proration_behavior,
            )

            return subscription

    async def clear_pending_update(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
    ) -> Subscription:
        """Clear the pending update for a subscription."""
        if subscription.pending_update is None:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "pending_update"),
                        "msg": "This subscription has no pending update to clear.",
                        "input": None,
                    }
                ]
            )

        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        await subscription_update_repository.soft_delete_unapplied_by_subscription_id(
            subscription.id
        )
        repository = SubscriptionRepository.from_session(session)
        subscription = await repository.update(
            subscription, update_dict={"pending_update": None}
        )

        await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.subscription_update_cleared,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata={
                    "subscription_id": str(subscription.id),
                },
            ),
        )

        return subscription

    @contextlib.asynccontextmanager
    async def resolve_discount(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
        *,
        discount: uuid.UUID | Literal["unset"] | None,
        product: Product,
    ) -> AsyncGenerator[Discount | Literal["unset"] | None]:
        if discount is None:
            yield None
            return

        if discount == "unset":
            yield "unset"
            return

        resolved_discount = await self._get_applicable_discount(
            session, subscription, discount_id=discount, product=product
        )
        async with discount_service.redeem_discount(
            session, resolved_discount
        ) as redemption:
            redemption.subscription = subscription
            yield resolved_discount

    async def _get_applicable_discount(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        discount_id: uuid.UUID,
        product: Product,
    ) -> Discount:
        resolved_discount = await discount_service.get_by_id_and_organization(
            session,
            discount_id,
            subscription.organization,
            products=[product],
            currency=subscription.currency,
        )
        if resolved_discount is None:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "discount_id"),
                        "msg": (
                            "Discount does not exist, "
                            "is not applicable to this product "
                            "or is not redeemable."
                        ),
                        "input": discount_id,
                    }
                ]
            )
        if resolved_discount == subscription.discount:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "discount_id"),
                        "msg": "This discount is already applied to the subscription.",
                        "input": discount_id,
                    }
                ]
            )
        return resolved_discount

    async def update_discount(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
        *,
        discount: uuid.UUID | Literal["unset"],
    ) -> Subscription:
        repository = SubscriptionRepository.from_session(session)
        async with self.resolve_discount(
            session, ctx, subscription, discount=discount, product=subscription.product
        ) as resolved_discount:
            assert resolved_discount is not None
            ctx.add_event_metadata(
                discount_id=None
                if resolved_discount == "unset"
                else str(resolved_discount.id),
            )
            subscription = await repository.update(
                subscription,
                update_dict={
                    "discount": None
                    if resolved_discount == "unset"
                    else resolved_discount
                },
                flush=True,
            )
            return subscription

    async def _realign_pending_update_cycle(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        """
        Move a pending update onto the subscription's current period end.

        An interval change owns the next cycle: cycle() applies the stored dates
        and does not advance the period itself, so they start at the new period
        end and last one interval of the new product. Any other update keeps the
        subscription's cycle, so we clear the stored dates and let cycle() roll
        forward from the period end.
        """
        pending_update = subscription.pending_update
        if pending_update is None:
            return

        period_end = subscription.current_period_end
        pending_update.applies_at = period_end

        # A pending update created in this request only gets its product_id on flush
        await session.flush()
        product = None
        if pending_update.product_id is not None:
            product_repository = ProductRepository.from_session(session)
            product = await product_repository.get_by_id(pending_update.product_id)

        if (
            product is not None
            and is_recurring_product(product)
            and (
                product.recurring_interval != subscription.recurring_interval
                or product.recurring_interval_count
                != subscription.recurring_interval_count
            )
        ):
            (
                pending_update.new_cycle_start,
                pending_update.new_cycle_end,
            ) = next_cycle_bounds(period_end, product)
        else:
            pending_update.new_cycle_start = None
            pending_update.new_cycle_end = None

        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        await subscription_update_repository.update(pending_update)

    async def update_trial(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
        *,
        trial_end: datetime | Literal["now"],
    ) -> Subscription:
        if not subscription.active:
            raise InactiveSubscription(subscription)

        # Already trialing
        if subscription.trialing:
            # End trial immediately
            if trial_end == "now":
                if not subscription.organization.can_renew_subscriptions:
                    raise PaymentNotReady(
                        "Organization is not ready to renew subscriptions"
                    )
                subscription.trial_end = subscription.current_period_end = utc_now()
                ctx.set_billing_effect("cycle_sync")
            # Set new trial end date
            else:
                subscription.trial_end = subscription.current_period_end = trial_end
        # Active subscription
        else:
            # Can't end trial if not trialing
            if trial_end == "now":
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "trial_end"),
                            "msg": "The subscription is not currently trialing.",
                            "input": trial_end,
                        }
                    ]
                )
            # Set a new trial
            else:
                # Ensure trial_end is after current_period_end to prevent customer loss
                if trial_end <= subscription.current_period_end:
                    raise PolarRequestValidationError(
                        [
                            {
                                "type": "value_error",
                                "loc": ("body", "trial_end"),
                                "msg": "Trial end must be after the current period end.",
                                "input": trial_end,
                            }
                        ]
                    )
                now = utc_now()
                subscription.status = SubscriptionStatus.trialing
                subscription.trial_start = now
                subscription.trial_end = subscription.current_period_end = trial_end
                ctx.record_billing_state(effective_at=now)

        await self._realign_pending_update_cycle(session, subscription)

        repository = SubscriptionRepository.from_session(session)
        subscription = await repository.update(subscription)

        assert subscription.trial_end is not None
        ctx.add_event_metadata(
            trial_end=subscription.trial_end.isoformat(),
        )

        return subscription

    async def update_metadata(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
        *,
        metadata: dict[str, Any],
    ) -> Subscription:
        repository = SubscriptionRepository.from_session(session)
        return await repository.update(
            subscription, update_dict={"user_metadata": metadata}
        )

    async def update_seats(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
        *,
        seats: int,
        proration_behavior: ProrationBehaviorSetting | None = None,
    ) -> Subscription:
        await self.validate_seats_change(session, subscription, seats=seats)

        organization_repository = OrganizationRepository.from_session(session)
        organization = await organization_repository.get_by_id(
            subscription.product.organization_id
        )
        assert organization is not None

        proration_behavior = resolve_proration_behavior(
            subscription,
            proration_behavior or organization.proration_behavior,
            seats=seats,
        )

        old_seats = subscription.seats or 1
        old_amount = subscription.amount

        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )

        if old_seats == seats:
            # Re-asserting the current seat count cancels a pending seat
            # change. Drop the row if nothing else is scheduled on it.
            pending = subscription.pending_update
            if pending is not None and pending.seats is not None:
                if pending.product_id is None:
                    await subscription_update_repository.soft_delete(pending)
                    subscription.pending_update = None
                else:
                    pending.seats = None
                    await subscription_update_repository.update(pending)
            else:
                # Nothing changed: re-asserting the current seat count with no
                # pending seat change to cancel is a true no-op, so don't emit
                # a `subscription.updated` webhook.
                ctx.mark_unchanged()
            return subscription

        event = await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.subscription_seats_updated,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata={
                    "subscription_id": str(subscription.id),
                    "old_seats": old_seats,
                    "new_seats": seats,
                    "proration_behavior": proration_behavior.value,
                },
            ),
        )

        subscription_update, billing_entries = generate_subscription_update(
            subscription, proration_behavior, seats=seats
        )

        if proration_behavior == SubscriptionProrationBehavior.next_period:
            subscription.pending_update = await subscription_update_repository.upsert(
                subscription_update
            )
        else:
            existing_pending = subscription.pending_update
            if existing_pending is not None and existing_pending.product_id is not None:
                # Preserve the scheduled product change. `apply_update`
                # will read the updated `subscription.seats` at cycle
                # time, so the new count applies to the new product.
                # The pending row's own seats field is cleared; otherwise
                # the cycle would reset the live count to that value.
                if existing_pending.seats is not None:
                    existing_pending.seats = None
                    await subscription_update_repository.update(existing_pending)
            else:
                await subscription_update_repository.soft_delete_unapplied_by_subscription_id(
                    subscription.id
                )
                subscription.pending_update = None

            # Skip proration for trialing subscriptions - no billing during trial
            if not subscription.trialing:
                for entry in billing_entries:
                    entry.event = event
                    session.add(entry)

            subscription = subscription_update.apply_update()
            session.add(subscription)
            await session.flush()

            log.info(
                "subscription.seats_updated",
                subscription_id=subscription.id,
                old_seats=old_seats,
                new_seats=seats,
                old_amount=old_amount,
                new_amount=subscription.amount,
            )

            if (
                proration_behavior.is_immediate()
                and not subscription.trialing
                and billing_entries
            ):
                # Invoice and attempt to pay immediately
                ctx.set_billing_effect("invoice")

        ctx.add_event_metadata(
            seats=seats,
            proration_behavior=proration_behavior,
        )

        return subscription

    async def update_units(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
        *,
        units: int,
        proration_behavior: ProrationBehaviorSetting | None = None,
    ) -> Subscription:
        await self.validate_units_change(session, subscription, units=units)

        organization_repository = OrganizationRepository.from_session(session)
        organization = await organization_repository.get_by_id(
            subscription.product.organization_id
        )
        assert organization is not None

        proration_behavior = resolve_proration_behavior(
            subscription,
            proration_behavior or organization.proration_behavior,
            units=units,
        )

        old_units = subscription.units or 1
        old_amount = subscription.amount

        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )

        if old_units == units:
            # Re-asserting the current unit count cancels a pending unit
            # change. Drop the row if nothing else is scheduled on it.
            pending = subscription.pending_update
            if pending is not None and pending.units is not None:
                if pending.product_id is None:
                    await subscription_update_repository.soft_delete(pending)
                    subscription.pending_update = None
                else:
                    pending.units = None
                    await subscription_update_repository.update(pending)
            else:
                # Nothing changed: re-asserting the current unit count with no
                # pending unit change to cancel is a true no-op, so don't emit
                # a `subscription.updated` webhook.
                ctx.mark_unchanged()
            return subscription

        event = await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.subscription_units_updated,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata={
                    "subscription_id": str(subscription.id),
                    "old_units": old_units,
                    "new_units": units,
                    "proration_behavior": proration_behavior.value,
                },
            ),
        )

        subscription_update, billing_entries = generate_subscription_update(
            subscription, proration_behavior, units=units
        )

        if proration_behavior == SubscriptionProrationBehavior.next_period:
            subscription.pending_update = await subscription_update_repository.upsert(
                subscription_update
            )
        else:
            existing_pending = subscription.pending_update
            if existing_pending is not None and existing_pending.product_id is not None:
                # Preserve the scheduled product change. `apply_update`
                # will read the updated `subscription.units` at cycle
                # time, so the new count applies to the new product.
                # The pending row's own units field is cleared; otherwise
                # the cycle would reset the live count to that value.
                if existing_pending.units is not None:
                    existing_pending.units = None
                    await subscription_update_repository.update(existing_pending)
            else:
                await subscription_update_repository.soft_delete_unapplied_by_subscription_id(
                    subscription.id
                )
                subscription.pending_update = None

            # Skip proration for trialing subscriptions - no billing during trial
            if not subscription.trialing:
                for entry in billing_entries:
                    entry.event = event
                    session.add(entry)

            subscription = subscription_update.apply_update()
            session.add(subscription)
            await session.flush()

            log.info(
                "subscription.units_updated",
                subscription_id=subscription.id,
                old_units=old_units,
                new_units=units,
                old_amount=old_amount,
                new_amount=subscription.amount,
            )

            if (
                proration_behavior.is_immediate()
                and not subscription.trialing
                and billing_entries
            ):
                # Invoice and attempt to pay immediately
                ctx.set_billing_effect("invoice")

        ctx.add_event_metadata(
            units=units,
            proration_behavior=proration_behavior,
        )

        return subscription

    async def update_currrent_billing_period_end(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
        *,
        new_period_end: datetime,
    ) -> Subscription:
        if subscription.revoked:
            raise AlreadyCanceledSubscription(subscription)

        if not subscription.active:
            raise InactiveSubscription(subscription)

        old_period_end = subscription.current_period_end

        subscription.current_period_end = new_period_end
        subscription.anchor_day = new_period_end.day

        if subscription.cancel_at_period_end:
            subscription.ends_at = new_period_end

        await self._realign_pending_update_cycle(session, subscription)

        await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.subscription_billing_period_updated,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata={
                    "subscription_id": str(subscription.id),
                    "old_period_end": old_period_end.isoformat(),
                    "new_period_end": new_period_end.isoformat(),
                },
            ),
        )

        repository = SubscriptionRepository.from_session(session)
        subscription = await repository.update(subscription)

        ctx.add_event_metadata(
            billing_period_end=subscription.current_period_end.isoformat()
        )

        return subscription

    async def uncancel(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
    ) -> Subscription:
        if subscription.ended_at:
            raise ResourceUnavailable()

        if not subscription.can_uncancel():
            raise SubscriptionNotScheduledToCancel(subscription)

        subscription.cancel_at_period_end = False
        subscription.ends_at = None
        subscription.canceled_at = None
        subscription.customer_cancellation_reason = None
        subscription.customer_cancellation_comment = None
        session.add(subscription)
        return subscription

    async def reinstate(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
    ) -> Subscription:
        if not subscription.can_reinstate():
            raise CannotReinstateSubscription(subscription)

        repository = SubscriptionRepository.from_session(session)

        now = utc_now()

        if subscription.current_period_end <= now:
            new_period_end = subscription.recurring_interval.get_next_period(
                subscription.current_period_end,
                subscription.anchor_day,
                subscription.recurring_interval_count,
            )
            subscription.current_period_start = subscription.current_period_end
            subscription.current_period_end = new_period_end

        if subscription.pending_update is not None:
            subscription = await self.clear_pending_update(session, ctx, subscription)

        subscription.status = SubscriptionStatus.active
        ctx.record_billing_state(effective_at=now)
        subscription.cancel_at_period_end = False
        subscription.canceled_at = None
        subscription.ends_at = None
        subscription.ended_at = None
        subscription.customer_cancellation_reason = None
        subscription.customer_cancellation_comment = None
        subscription.past_due_at = None
        subscription.pause_at_period_end = False
        subscription.paused_at = None
        subscription.resumes_at = None
        await repository.release_scheduler_lock(subscription)
        subscription.initialize_meter_period(now)

        await self.reset_meters(session, subscription)
        await self.enqueue_benefits_grants(session, subscription)

        subscription = await repository.update(subscription)

        log.info(
            "subscription.reinstated",
            id=subscription.id,
            current_period_end=subscription.current_period_end,
        )
        return subscription

    async def revoke(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
        *,
        customer_reason: CustomerCancellationReason | None = None,
        customer_comment: str | None = None,
        bill_usage: bool = False,
    ) -> Subscription:
        return await self._perform_cancellation(
            session,
            ctx,
            subscription,
            customer_reason=customer_reason,
            customer_comment=customer_comment,
            immediately=True,
            bill_usage=bill_usage,
        )

    async def cancel(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
        *,
        customer_reason: CustomerCancellationReason | None = None,
        customer_comment: str | None = None,
    ) -> Subscription:
        return await self._perform_cancellation(
            session,
            ctx,
            subscription,
            customer_reason=customer_reason,
            customer_comment=customer_comment,
        )

    async def pause(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
        *,
        resumes_at: datetime | None = None,
    ) -> Subscription:
        if not subscription.can_pause():
            raise CannotPauseSubscription(subscription)

        if resumes_at is not None and resumes_at <= subscription.current_period_end:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "resumes_at"),
                        "msg": "resumes_at must be after the current period end.",
                        "input": resumes_at,
                    }
                ]
            )

        subscription.pause_at_period_end = True
        subscription.resumes_at = resumes_at
        session.add(subscription)

        # Notify the customer at request time, while the subscription is still
        # active until the end of the current period.
        # The actual`paused` transition happens later in `cycle()`.
        await self.send_paused_email(session, subscription)

        return subscription

    async def cancel_scheduled_pause(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
    ) -> Subscription:
        if not subscription.can_cancel_scheduled_pause():
            raise NoScheduledPause(subscription)

        subscription.pause_at_period_end = False
        subscription.resumes_at = None
        session.add(subscription)
        return subscription

    async def resume(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
    ) -> Subscription:
        if not subscription.can_resume():
            raise NotPausedSubscription(subscription)

        repository = SubscriptionRepository.from_session(session)

        # Defensive: renewals may have been disabled while the subscription was
        # paused. Resuming starts a fresh period and charges immediately, so skip
        # rather than bill a subscription the organization can no longer renew.
        if not subscription.organization.can_renew_subscriptions:
            log.info(
                "Subscription renewals disabled for organization, skipping resume",
                subscription_id=subscription.id,
                organization_id=subscription.organization.id,
            )
            return await repository.release_scheduler_lock(subscription)

        now = utc_now()
        subscription.status = SubscriptionStatus.active
        subscription.paused_at = None
        subscription.resumes_at = None
        ctx.record_billing_state(effective_at=now)
        await repository.release_scheduler_lock(subscription)

        subscription = await self._start_fresh_period(session, ctx, subscription, now)

        enqueue_job(
            "order.create_subscription_order",
            subscription.id,
            OrderBillingReasonInternal.subscription_cycle,
            cutoff=now.isoformat(),
        )

        log.info(
            "subscription.resumed",
            id=subscription.id,
            current_period_end=subscription.current_period_end,
        )
        return subscription

    async def reactivate_ended_trial(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
        *,
        order: Order,
    ) -> Subscription:
        """Start the first paid period from the settled reactivation order."""
        if subscription.status != SubscriptionStatus.trial_ended:
            raise NotTrialEndedSubscription(subscription)

        now = utc_now()
        if subscription.discount_id != order.discount_id:
            subscription.discount = order.discount
            subscription.discount_applied_at = (
                now if order.discount is not None else None
            )
        subscription.update_net_amount_from(order)

        subscription.status = SubscriptionStatus.active
        subscription.ends_at = None
        subscription = await self._start_fresh_period(
            session, ctx, subscription, now, order=order
        )
        await billing_interval_service.record_subscription(
            session, subscription, effective_at=now
        )

        log.info("subscription.trial_ended.reactivated", id=subscription.id)
        return subscription

    async def _start_fresh_period(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
        now: datetime,
        *,
        order: Order | None = None,
    ) -> Subscription:
        subscription.current_period_start = now
        subscription.anchor_day = now.day
        subscription.current_period_end = (
            subscription.recurring_interval.get_next_period(
                now, subscription.anchor_day, subscription.recurring_interval_count
            )
        )
        subscription.initialize_meter_period(now)

        # A change scheduled before the subscription stopped snapshots the old
        # period, which this fresh one supersedes.
        if subscription.pending_update is not None:
            subscription = await self.clear_pending_update(session, ctx, subscription)

        self._clear_expired_discount(subscription)

        await self.reset_meters(session, subscription, reset_at=now)
        await self.enqueue_benefits_grants(session, subscription)
        await self._create_cycle_billing_entries(session, subscription, order=order)

        repository = SubscriptionRepository.from_session(session)
        return await repository.update(subscription)

    async def cancel_customer(
        self, session: AsyncSession, customer_id: uuid.UUID
    ) -> None:
        """Immediately cancel all cancelable subscriptions of a customer.

        Used when a customer is deleted. This includes ``past_due`` subscriptions,
        whose pending orders would otherwise keep being retried by dunning. Revoking
        them voids any pending order through ``_on_subscription_revoked``. It also
        includes ``paused`` subscriptions, which would otherwise resume and charge
        the deleted customer.
        """
        subscription_repository = SubscriptionRepository.from_session(session)
        subscriptions = await subscription_repository.list_cancelable_by_customer(
            customer_id, options=subscription_repository.get_eager_options()
        )
        for subscription in subscriptions:
            async with SubscriptionUpdateContext(session, subscription, self) as ctx:
                await self._perform_cancellation(
                    session,
                    ctx,
                    subscription,
                    immediately=True,
                    # Benefits are revoked through `benefit.revoke_customer`
                    revoke_benefits=False,
                )

    async def cancel_for_organization(
        self,
        session: AsyncSession,
        organization_id: uuid.UUID,
        *,
        batch_size: int = SUBSCRIPTION_CANCELLATION_BATCH_SIZE,
    ) -> bool:
        """Immediately cancel a batch of an organization's cancelable (billable
        or paused) subscriptions, without notifying its customers (the cancellation follows
        the merchant being shut down, not a customer or merchant action).

        Returns ``True`` when more subscriptions may remain and the caller should
        re-enqueue the job, ``False`` once the organization is fully wound down.

        Cancels at most ``batch_size`` subscriptions per call so a large merchant
        completes across several short jobs instead of one long one: the worker
        enforces a 60s time limit, and a single transaction exceeding it is
        rolled back wholesale, making no progress on retry. Each cancelled
        subscription leaves the cancelable set, so the next call naturally resumes
        where this one stopped; the work is idempotent and resumable.

        Locks the org row (``for_update``) before re-checking its status, since
        this runs as a deferred job: it serializes against a concurrent admin
        reactivation (we must not cancel a reinstated org) and against another
        copy of this job for the same org (which would otherwise duplicate
        cancellation side effects). If the org is no longer in a wind-down
        status, this is a no-op. ``include_blocked=True`` because ``blocked`` is
        itself a wind-down status. An already-cancelled subscription is skipped,
        not treated as an error.
        """
        organization_repository = OrganizationRepository.from_session(session)
        organization = await organization_repository.get_by_id(
            organization_id, include_blocked=True, for_update=True
        )
        if (
            organization is None
            or organization.status not in SUBSCRIPTION_CANCELLATION_STATUSES
        ):
            return False

        subscription_repository = SubscriptionRepository.from_session(session)
        statement = (
            subscription_repository.get_cancelable_by_organization_statement(
                organization_id, options=subscription_repository.get_eager_options()
            )
            .order_by(Subscription.created_at)
            .limit(batch_size)
        )
        subscriptions = await subscription_repository.get_all(statement)
        for subscription in subscriptions:
            try:
                async with SubscriptionUpdateContext(
                    session, subscription, self, notify_customer=False
                ) as ctx:
                    await self._perform_cancellation(
                        session, ctx, subscription, immediately=True
                    )
            except AlreadyCanceledSubscription:
                continue

        return len(subscriptions) == batch_size

    async def _perform_cancellation(
        self,
        session: AsyncSession,
        ctx: SubscriptionUpdateContext,
        subscription: Subscription,
        *,
        customer_reason: CustomerCancellationReason | None = None,
        customer_comment: str | None = None,
        immediately: bool = False,
        revoke_benefits: bool = True,
        bill_usage: bool = False,
    ) -> Subscription:
        """Cancel the subscription at period end, or end it now if ``immediately``.

        ``bill_usage`` bills the usage accrued so far when ending an active
        subscription now. Only a merchant's revoke sets it: system revokes, such
        as a lost dispute, the end of dunning, a deleted customer or a shut-down
        organization, must not charge the customer again. Neither must a
        past-due revoke, which voids the failed order on the same card.
        """
        if not subscription.can_cancel(immediately):
            raise AlreadyCanceledSubscription(subscription)

        now = utc_now()
        subscription.canceled_at = now

        subscription.pause_at_period_end = False
        subscription.resumes_at = None

        if customer_reason:
            subscription.customer_cancellation_reason = customer_reason

        if customer_comment:
            subscription.customer_cancellation_comment = customer_comment

        if immediately:
            if bill_usage and subscription.status == SubscriptionStatus.active:
                self._enqueue_meter_cycle_order(subscription, now)
            # Trial usage is never billed: drop it when an ended trial is closed.
            if subscription.status == SubscriptionStatus.trial_ended:
                await self.reset_meters(
                    session, subscription, reset_at=now, include_meter_credits=False
                )
            subscription.ends_at = now
            subscription.ended_at = now
            subscription.status = SubscriptionStatus.canceled
            ctx.record_billing_state(effective_at=now)
            if revoke_benefits:
                await self.enqueue_benefits_grants(session, subscription)
        else:
            subscription.cancel_at_period_end = True
            subscription.ends_at = subscription.current_period_end

        log.info(
            "subscription.canceled",
            id=subscription.id,
            status=subscription.status,
            immediately=immediately,
            ends_at=subscription.ends_at,
            ended_at=subscription.ended_at,
            reason=customer_reason,
        )
        session.add(subscription)
        return subscription

    async def _revoke_stops_collection(
        self, session: AsyncSession, subscription: Subscription
    ) -> bool:
        """Whether revoking this subscription would stop collecting its pending order.

        True only for a ``past_due`` subscription whose organization has no benefit
        revocation grace period: the customer never retained access, so revoking
        (an immediate cancellation) drops the failed payment. Drives the cancel
        preview and gates the customer-portal revoke path.
        """
        if subscription.status != SubscriptionStatus.past_due:
            return False

        product_repository = ProductRepository.from_session(session)
        product = await product_repository.get_by_id(subscription.product_id)
        assert product is not None

        organization_repository = OrganizationRepository.from_session(session)
        organization = await organization_repository.get_by_id(
            product.organization_id, include_deleted=True, include_blocked=True
        )
        assert organization is not None

        return int(organization.benefit_revocation_grace_period) == 0

    async def update_meters(
        self, session: AsyncSession, redis: Redis, subscription: Subscription
    ) -> Subscription:
        # First reset all meters, since we're computing from every entry
        for subscription_meter in subscription.meters:
            subscription_meter.reset()

        await self._update_meters_from_reducers(session, redis, subscription)

        session.add(subscription)
        await self._after_subscription_updated(
            session,
            subscription,
            previous_status=subscription.status,
            previous_is_canceled=subscription.canceled,
        )

        return subscription

    async def calculate_charge_preview(
        self, session: AsyncSession, subscription: Subscription
    ) -> SubscriptionChargePreview:
        """
        Calculate a preview of the next charge for a subscription.

        Args:
            session: Database session
            subscription: The subscription to calculate the preview for

        Returns:
            SubscriptionChargePreview with breakdown of charges
        """
        nested = await session.begin_nested()
        try:
            return await self._compute_charge_preview(session, subscription)
        finally:
            await nested.rollback()

    async def _compute_charge_preview(
        self, session: AsyncSession, subscription: Subscription
    ) -> SubscriptionChargePreview:
        next_period_start = subscription.current_period_end
        # Usage of the current meter cycle is settled before any pending update
        # applies, on its own order ahead of this invoice.
        usage_billed_on_meter_cycle = self.bills_usage_on_meter_cycle(subscription)
        # The renewal order bills the current product's usage; summed before the
        # pending update replaces its prices and drops its meters.
        metered_amount = (
            0
            if usage_billed_on_meter_cycle
            else sum(meter.amount for meter in subscription.meters)
        )

        # Apply any pending subscription update (product change, seats change)
        pending_update = subscription.pending_update
        if pending_update is not None:
            pending_update.subscription = subscription
            if pending_update.product_id is not None:
                product_repository = ProductRepository.from_session(session)
                pending_update.product = await product_repository.get_by_id(
                    pending_update.product_id,
                    options=product_repository.get_eager_options(),
                )
            else:
                pending_update.product = None
            if pending_update.discount_id is not None:
                discount_repository = DiscountRepository.from_session(session)
                pending_update.discount = await discount_repository.get_by_id(
                    pending_update.discount_id
                )
            else:
                pending_update.discount = None
            try:
                pending_update.apply_update()
            except NoPricesForCurrencies:
                log.warning(
                    "Skipping scheduled subscription update in charge preview: "
                    "target product has no price for the subscription currency",
                    subscription_id=subscription.id,
                    subscription_update_id=pending_update.id,
                    product_id=pending_update.product_id,
                    currency=subscription.currency,
                )

        # If subscription is set to cancel at period end, there's no base charge
        # Only metered charges accumulated during the period will be billed
        if subscription.cancel_at_period_end or subscription.ends_at:
            base_price = 0
        else:
            base_price = sum(p.amount for p in subscription.subscription_product_prices)

        items = [
            OrderItem(
                label="Subscription",
                amount=base_price,
                net_amount=base_price,
                tax_amount=0,
                proration=False,
            ),
            OrderItem(
                label="Metered usage",
                amount=metered_amount,
                net_amount=metered_amount,
                tax_amount=0,
                proration=False,
            ),
        ]

        # Pending mid-period prorations (seat/product changes) already exist as
        # billing entries; surface them so the preview matches the next invoice.
        (
            prorations,
            proration_items,
            proration_amount,
        ) = await self._collect_pending_prorations(session, subscription)
        items.extend(proration_items)

        applicable_discount = None
        # Ensure the discount has not expired yet for the next charge
        if subscription.discount is not None:
            # If discount hasn't been applied yet, it will be applied at the next cycle
            discount_applied_at = subscription.discount_applied_at or next_period_start
            if not subscription.discount.is_repetition_expired(
                discount_applied_at,
                next_period_start,
            ):
                applicable_discount = subscription.discount

        return await self._build_preview(
            session,
            subscription,
            items,
            billing_reason=OrderBillingReasonInternal.subscription_cycle,
            discount=applicable_discount,
            base_amount=base_price,
            metered_amount=metered_amount,
            prorations=prorations,
            proration_amount=proration_amount,
        )

    def bills_usage_on_meter_cycle(self, subscription: Subscription) -> bool:
        """Whether the current usage is settled at the end of the meter cycle,
        on its own order, before the next subscription invoice.

        The meter cycle doesn't settle while the subscription is inactive, and
        when both periods end together the renewal invoice includes the usage.
        """
        meter_period_end = subscription.current_meter_period_end
        return (
            subscription.active
            and subscription.meter_interval is not None
            and meter_period_end is not None
            and meter_period_end < subscription.current_period_end
            and len(subscription.meters) > 0
        )

    async def calculate_meter_charge_preview(
        self, session: AsyncSession, subscription: Subscription
    ) -> SubscriptionMeterChargePreview:
        """
        Calculate a preview of the usage charge settled at the end of the current
        meter cycle. Only valid when ``bills_usage_on_meter_cycle`` holds.
        """
        meter_period_end = subscription.current_meter_period_end
        assert meter_period_end is not None

        discount = subscription.discount
        if discount is not None and discount.is_repetition_expired(
            subscription.discount_applied_at or subscription.current_period_start,
            meter_period_end,
        ):
            discount = None

        metered_amount = sum(meter.amount for meter in subscription.meters)
        items = [
            OrderItem(
                label="Metered usage",
                amount=metered_amount,
                net_amount=metered_amount,
                tax_amount=0,
                proration=False,
            )
        ]

        nested = await session.begin_nested()
        try:
            order = await self._build_preview_order(
                session,
                subscription,
                items,
                billing_reason=OrderBillingReasonInternal.subscription_meter_cycle,
                discount=discount,
            )
        finally:
            await nested.rollback()

        return SubscriptionMeterChargePreview(
            metered_amount=metered_amount,
            subtotal_amount=order.subtotal_amount,
            discount_amount=order.discount_amount,
            net_amount=order.net_amount,
            tax_amount=order.tax_amount,
            total_amount=order.total_amount,
        )

    async def calculate_cancel_preview(
        self, session: AsyncSession, subscription: Subscription
    ) -> SubscriptionCancelPreview:
        stops_collection = await self._revoke_stops_collection(session, subscription)

        outstanding_amount: int | None = None
        if stops_collection:
            order_repository = OrderRepository.from_session(session)
            pending_orders = await order_repository.get_pending_orders_for_subscription(
                subscription.id
            )
            if pending_orders:
                outstanding_amount = sum(order.due_amount for order in pending_orders)

        return SubscriptionCancelPreview(
            stops_collection=stops_collection,
            outstanding_amount=outstanding_amount,
        )

    async def calculate_change_preview(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        product_id: uuid.UUID | None = None,
        seats: int | None = None,
        units: int | None = None,
        proration_behavior: ProrationBehaviorSetting | None = None,
        discount: uuid.UUID | Literal["unset"] | None = None,
        allowed_visibilities: frozenset[Visibility] = frozenset(Visibility),
    ) -> SubscriptionChangePreview:
        # The change is applied inside a savepoint: the preview prices the rows the
        # invoice would bill.
        nested = await session.begin_nested()
        try:
            return await self._compute_change_preview(
                session,
                subscription,
                product_id=product_id,
                seats=seats,
                units=units,
                proration_behavior=proration_behavior,
                discount=discount,
                allowed_visibilities=allowed_visibilities,
            )
        finally:
            await nested.rollback()

    async def _compute_change_preview(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        product_id: uuid.UUID | None,
        seats: int | None,
        units: int | None,
        proration_behavior: ProrationBehaviorSetting | None,
        discount: uuid.UUID | Literal["unset"] | None,
        allowed_visibilities: frozenset[Visibility],
    ) -> SubscriptionChangePreview:
        provided = [product_id is not None, seats is not None, units is not None]
        assert sum(provided) == 1, "exactly one change per preview"
        assert discount is None or product_id is not None, (
            "a discount is only previewed with a product change"
        )

        organization_repository = OrganizationRepository.from_session(session)
        organization = await organization_repository.get_by_id(
            subscription.product.organization_id
        )
        assert organization is not None

        product: Product | None = None
        currency_prices: PriceSet | None = None
        if product_id is not None:
            product, currency_prices = await self.validate_product_change(
                session,
                subscription,
                product_id=product_id,
                allowed_visibilities=allowed_visibilities,
            )

        new_discount: Discount | Literal["unset"] | None = None
        if discount == "unset":
            new_discount = "unset"
        elif discount is not None:
            assert product is not None
            new_discount = await self._get_applicable_discount(
                session, subscription, discount_id=discount, product=product
            )

        proration_behavior = resolve_proration_behavior(
            subscription,
            proration_behavior or organization.proration_behavior,
            product=product,
            seats=seats,
            units=units,
        )

        if product is not None and currency_prices is not None:
            self._promote_seats_for_seat_transition(
                subscription, currency_prices, proration_behavior, product.id
            )
            self._promote_units_for_unit_transition(
                subscription, currency_prices, proration_behavior, product.id
            )
            event = build_system_event(
                SystemEvent.subscription_product_updated,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata={
                    "subscription_id": str(subscription.id),
                    "old_product_id": str(subscription.product.id),
                    "new_product_id": str(product.id),
                },
            )
        elif seats is not None:
            await self.validate_seats_change(session, subscription, seats=seats)
            event = build_system_event(
                SystemEvent.subscription_seats_updated,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata={
                    "subscription_id": str(subscription.id),
                    "old_seats": subscription.seats or 1,
                    "new_seats": seats,
                    "proration_behavior": proration_behavior.value,
                },
            )
        else:
            assert units is not None
            await self.validate_units_change(session, subscription, units=units)
            event = build_system_event(
                SystemEvent.subscription_units_updated,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata={
                    "subscription_id": str(subscription.id),
                    "old_units": subscription.units or 1,
                    "new_units": units,
                    "proration_behavior": proration_behavior.value,
                },
            )

        subscription_update, billing_entries = generate_subscription_update(
            subscription,
            proration_behavior,
            product=product,
            seats=seats,
            units=units,
            discount=new_discount,
        )
        discount_after_update = subscription_update.after_update_discount
        effective_proration_behavior = (
            subscription_update.get_effective_proration_behavior()
        )

        applies_now = proration_behavior != SubscriptionProrationBehavior.next_period

        items: Sequence[OrderItem] = []
        prorations: Sequence[SubscriptionChargePreviewProration] = []
        proration_amount = 0
        if applies_now and subscription.trialing:
            # Ending the trial bills a full period of the new product; keeping it
            # bills nothing today. Either way, a trial has no proration to surface.
            if (
                product is not None
                and self._resolve_trial_end(subscription, product) is None
            ):
                subscription_update.apply_update()
                items = [
                    OrderItem(
                        label="Subscription",
                        amount=spp.amount,
                        net_amount=spp.amount,
                        tax_amount=0,
                        proration=False,
                    )
                    for spp in subscription.subscription_product_prices
                    if is_static_price(spp.product_price)
                ]
        else:
            if applies_now:
                session.add(event)
                for entry in billing_entries:
                    entry.event = event
                    session.add(entry)
                await session.flush()

            (
                prorations,
                items,
                proration_amount,
            ) = await self._collect_pending_prorations(session, subscription)

        preview = await self._build_preview(
            session,
            subscription,
            items,
            billing_reason=OrderBillingReasonInternal.subscription_update,
            discount=discount_after_update,
            base_amount=0,
            metered_amount=0,
            prorations=prorations,
            proration_amount=proration_amount,
        )
        return SubscriptionChangePreview(
            **preview.model_dump(), proration_behavior=effective_proration_behavior
        )

    def _promote_seats_for_seat_transition(
        self,
        subscription: Subscription,
        currency_prices: PriceSet,
        proration_behavior: SubscriptionProrationBehavior,
        product_id: uuid.UUID,
    ) -> bool:
        """Promote `subscription.seats` to the new product's first seat-price tier
        minimum, so the proration debit and `apply_update`'s product-branch rebuild
        both see a valid seat count. `next_period` is blocked because the post-apply
        seat auto-claim has to run immediately, or the billing customer loses benefit
        access. Returns whether this was a non-seat → seat transition.
        """
        seat_price = next(
            (price for price in currency_prices if is_seat_price(price)), None
        )
        if seat_price is None:
            return False

        if any(is_seat_price(price) for price in subscription.prices):
            seats = subscription.seats
            if seats is None:
                return False
            minimum_seats = seat_price.get_minimum_seats()
            if seats < minimum_seats:
                raise BelowMinimumSeats(
                    subscription, minimum_seats, seats, product_id=product_id
                )
            maximum_seats = seat_price.get_maximum_seats()
            if maximum_seats is not None and seats > maximum_seats:
                raise AboveMaximumSeats(
                    subscription, maximum_seats, seats, product_id=product_id
                )
            return False

        if proration_behavior == SubscriptionProrationBehavior.next_period:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "proration_behavior"),
                        "msg": "Switching from a non-seat to a seat-based product must apply immediately and can't use the 'next_period' proration behavior.",
                        "input": proration_behavior,
                    }
                ]
            )

        subscription.seats = seat_price.get_minimum_seats()
        return True

    def _promote_units_for_unit_transition(
        self,
        subscription: Subscription,
        currency_prices: PriceSet,
        proration_behavior: SubscriptionProrationBehavior,
        product_id: uuid.UUID,
    ) -> None:
        """Ensure `subscription.units` is valid for the target unit price before
        proration and `apply_update` run. Non-unit → unit promotes to the floor
        (and blocks `next_period`, since a pending apply reads the live count).
        Unit → unit keeps the current count but rejects when it falls outside
        the new product's bounds.
        """
        unit_price = next(
            (price for price in currency_prices if is_unit_price(price)), None
        )
        if unit_price is None:
            return

        if any(is_unit_price(price) for price in subscription.prices):
            units = subscription.units
            if units is None:
                return
            minimum_units = unit_price.get_minimum_purchasable_units()
            if units < minimum_units:
                raise BelowMinimumUnits(
                    subscription, minimum_units, units, product_id=product_id
                )
            maximum_units = unit_price.get_maximum_units()
            if maximum_units is not None and units > maximum_units:
                raise AboveMaximumUnits(
                    subscription, maximum_units, units, product_id=product_id
                )
            return

        if proration_behavior == SubscriptionProrationBehavior.next_period:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "proration_behavior"),
                        "msg": "Switching from a non-unit to a unit-based product must apply immediately and can't use the 'next_period' proration behavior.",
                        "input": proration_behavior,
                    }
                ]
            )

        subscription.units = unit_price.get_minimum_purchasable_units()

    def _resolve_trial_end(
        self, subscription: Subscription, product: Product
    ) -> datetime | None:
        """The trial's end under `product`, or None when it ends immediately."""
        assert subscription.trial_start is not None
        if product.trial_interval is None or product.trial_interval_count is None:
            return None
        candidate_trial_end = product.trial_interval.get_end(
            subscription.trial_start, product.trial_interval_count
        )
        return None if candidate_trial_end <= utc_now() else candidate_trial_end

    async def _update_meters_from_reducers(
        self, session: AsyncSession, redis: Redis, subscription: Subscription
    ) -> None:
        charges = await billing_interval_service.get_pending_usage(
            session,
            redis,
            subscription,
            period_start=(
                subscription.current_meter_period_start
                or subscription.current_period_start
            ),
            cutoff=utc_now(),
        )
        for subscription_meter in subscription.meters:
            charge = charges.get(subscription_meter.meter_id)
            if charge is None:
                continue
            subscription_meter.consumed_units = charge.units
            subscription_meter.credited_units = charge.credited_units
            subscription_meter.amount = (
                await billing_entry_service.get_reducer_charge_amount(session, charge)
            )

    async def _collect_pending_prorations(
        self, session: AsyncSession, subscription: Subscription
    ) -> tuple[Sequence[SubscriptionChargePreviewProration], Sequence[OrderItem], int]:
        """Pending proration billing entries as display rows, order items and net."""
        prorations: list[SubscriptionChargePreviewProration] = []
        items: list[OrderItem] = []
        proration_amount = 0
        async for (
            line_item,
            _,
        ) in billing_entry_service.compute_pending_subscription_line_items(
            session, subscription
        ):
            if not line_item.proration:
                continue
            prorations.append(
                SubscriptionChargePreviewProration(
                    label=line_item.label, amount=line_item.amount
                )
            )
            items.append(
                OrderItem(
                    label=line_item.label,
                    amount=line_item.amount,
                    net_amount=line_item.amount,
                    tax_amount=0,
                    proration=True,
                )
            )
            proration_amount += line_item.amount
        return prorations, items, proration_amount

    async def _build_preview(
        self,
        session: AsyncSession,
        subscription: Subscription,
        items: Sequence[OrderItem],
        *,
        billing_reason: OrderBillingReasonInternal,
        discount: Discount | None,
        base_amount: int,
        metered_amount: int,
        prorations: Sequence[SubscriptionChargePreviewProration],
        proration_amount: int,
    ) -> SubscriptionChargePreview:
        """Price ``items`` through the cycle's builder and read the resulting order."""
        order = await self._build_preview_order(
            session,
            subscription,
            items,
            billing_reason=billing_reason,
            discount=discount,
        )

        return SubscriptionChargePreview(
            base_amount=base_amount,
            metered_amount=metered_amount,
            proration_amount=proration_amount,
            prorations=list(prorations),
            subtotal_amount=order.subtotal_amount,
            discount_amount=order.discount_amount,
            net_amount=order.net_amount,
            tax_amount=order.tax_amount,
            total_amount=order.total_amount,
            applied_balance_amount=order.applied_balance_amount,
            due_amount=order.due_amount,
        )

    async def _build_preview_order(
        self,
        session: AsyncSession,
        subscription: Subscription,
        items: Sequence[OrderItem],
        *,
        billing_reason: OrderBillingReasonInternal,
        discount: Discount | None,
        product: Product | None = None,
        customer_balance: int | None = None,
    ) -> Order:
        """Non-locking and keyed on the subscription: a preview must not lock the
        balance, and repeated identical previews reuse the tax calculation."""
        from polar.order.service import order as order_service

        return await order_service.build_subscription_order(
            session,
            subscription,
            items,
            billing_reason,
            lock_balance=False,
            discount=discount,
            reference=str(subscription.id),
            product=product,
            customer_balance=customer_balance,
        )

    async def preview_orders(
        self, session: AsyncSession, redis: Redis, subscription: Subscription
    ) -> SubscriptionOrdersPreview:
        """Preview the next orders the subscription would bill."""
        nested = await session.begin_nested()
        try:
            state = await self._get_orders_preview_state(session, redis, subscription)
            upcoming_orders = await self._preview_upcoming_orders(
                session, subscription, state
            )
        finally:
            await nested.rollback()

        return SubscriptionOrdersPreview(
            immediate_order=None,
            upcoming_orders=upcoming_orders,
            voided_orders=[],
            proration_behavior=None,
        )

    async def preview_change_orders(
        self,
        session: AsyncSession,
        redis: Redis,
        subscription: Subscription,
        *,
        product_id: uuid.UUID | None = None,
        external_product_id: str | None = None,
        seats: int | None = None,
        units: int | None = None,
        proration_behavior: ProrationBehaviorSetting | None = None,
        discount: uuid.UUID | Literal["unset"] | None = None,
        allowed_visibilities: frozenset[Visibility] = frozenset(Visibility),
    ) -> SubscriptionOrdersPreview:
        """Preview the orders a product, seats or units change would bill.

        The change is applied as `update_product`, `update_seats` or
        `update_units` would, inside a savepoint that is rolled back, without
        their side effects: the orders are built from the rows the real orders
        would bill.
        """
        nested = await session.begin_nested()
        try:
            return await self._preview_change_orders(
                session,
                redis,
                subscription,
                product_id=product_id,
                external_product_id=external_product_id,
                seats=seats,
                units=units,
                proration_behavior=proration_behavior,
                discount=discount,
                allowed_visibilities=allowed_visibilities,
            )
        finally:
            await nested.rollback()

    async def preview_revoke_orders(
        self,
        session: AsyncSession,
        redis: Redis,
        subscription: Subscription,
        *,
        bill_usage: bool,
        voided_order_options: Options | None = None,
    ) -> SubscriptionOrdersPreview:
        """Preview what revoking the subscription now would bill and void,
        without revoking it.

        ``bill_usage`` mirrors `revoke`'s: only a merchant's revoke bills the
        usage of an active subscription. ``voided_order_options`` loads what the
        caller serializes of the voided orders.
        """
        if not subscription.can_cancel(True):
            raise AlreadyCanceledSubscription(subscription)

        voided_orders: Sequence[Order] = []
        if await self._revoke_stops_collection(session, subscription):
            order_repository = OrderRepository.from_session(session)
            voided_orders = await order_repository.get_pending_orders_for_subscription(
                subscription.id,
                options=(
                    voided_order_options
                    if voided_order_options is not None
                    else order_repository.get_eager_options()
                ),
            )

        immediate_order: OrderPreview | None = None
        if bill_usage and subscription.status == SubscriptionStatus.active:
            nested = await session.begin_nested()
            try:
                state = await self._get_orders_preview_state(
                    session, redis, subscription
                )
                immediate_order = await self._preview_usage_order(
                    session,
                    subscription,
                    state,
                    cutoff=utc_now(),
                    product=subscription.product,
                    skip_empty=True,
                )
            finally:
                await nested.rollback()

        return SubscriptionOrdersPreview(
            immediate_order=immediate_order,
            upcoming_orders=[],
            voided_orders=voided_orders,
            proration_behavior=None,
        )

    async def _preview_change_orders(
        self,
        session: AsyncSession,
        redis: Redis,
        subscription: Subscription,
        *,
        product_id: uuid.UUID | None,
        external_product_id: str | None,
        seats: int | None,
        units: int | None,
        proration_behavior: ProrationBehaviorSetting | None,
        discount: uuid.UUID | Literal["unset"] | None,
        allowed_visibilities: frozenset[Visibility],
    ) -> SubscriptionOrdersPreview:
        changes_product = product_id is not None or external_product_id is not None
        provided = [changes_product, seats is not None, units is not None]
        assert sum(provided) == 1, "exactly one change per preview"
        assert discount is None or changes_product, (
            "a discount is only previewed with a product change"
        )

        state = await self._get_orders_preview_state(session, redis, subscription)

        organization_repository = OrganizationRepository.from_session(session)
        organization = await organization_repository.get_by_id(
            subscription.product.organization_id
        )
        assert organization is not None

        product: Product | None = None
        currency_prices: PriceSet | None = None
        if changes_product:
            product, currency_prices = await self.validate_product_change(
                session,
                subscription,
                product_id=product_id,
                external_product_id=external_product_id,
                allowed_visibilities=allowed_visibilities,
            )

        new_discount: Discount | Literal["unset"] | None = None
        if discount == "unset":
            new_discount = "unset"
        elif discount is not None:
            assert product is not None
            new_discount = await self._get_applicable_discount(
                session, subscription, discount_id=discount, product=product
            )

        resolved_proration_behavior = resolve_proration_behavior(
            subscription,
            proration_behavior or organization.proration_behavior,
            product=product,
            seats=seats,
            units=units,
        )

        was_trialing = subscription.trialing
        previous_product = subscription.product
        new_trial_end: datetime | None = None
        if product is not None and currency_prices is not None:
            if was_trialing:
                new_trial_end = self._resolve_trial_end(subscription, product)
            self._promote_seats_for_seat_transition(
                subscription, currency_prices, resolved_proration_behavior, product.id
            )
            self._promote_units_for_unit_transition(
                subscription, currency_prices, resolved_proration_behavior, product.id
            )
            event = build_system_event(
                SystemEvent.subscription_product_updated,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata={
                    "subscription_id": str(subscription.id),
                    "old_product_id": str(subscription.product.id),
                    "new_product_id": str(product.id),
                },
            )
        elif seats is not None:
            await self.validate_seats_change(session, subscription, seats=seats)
            event = build_system_event(
                SystemEvent.subscription_seats_updated,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata={
                    "subscription_id": str(subscription.id),
                    "old_seats": subscription.seats or 1,
                    "new_seats": seats,
                    "proration_behavior": resolved_proration_behavior.value,
                },
            )
        else:
            assert units is not None
            await self.validate_units_change(session, subscription, units=units)
            event = build_system_event(
                SystemEvent.subscription_units_updated,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata={
                    "subscription_id": str(subscription.id),
                    "old_units": subscription.units or 1,
                    "new_units": units,
                    "proration_behavior": resolved_proration_behavior.value,
                },
            )

        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        unchanged_count = (
            seats is not None and seats == (subscription.seats or 1)
        ) or (units is not None and units == (subscription.units or 1))
        if unchanged_count:
            # As `update_seats` and `update_units`: re-asserting the current count
            # only cancels a pending change of it.
            await self._clear_pending_count_change(
                session, subscription, seats=seats is not None
            )
            return SubscriptionOrdersPreview(
                immediate_order=None,
                upcoming_orders=await self._preview_upcoming_orders(
                    session, subscription, state
                ),
                voided_orders=[],
                proration_behavior=resolved_proration_behavior,
            )

        subscription_update, billing_entries = generate_subscription_update(
            subscription,
            resolved_proration_behavior,
            product=product,
            seats=seats,
            units=units,
            discount=new_discount,
        )
        effective_proration_behavior = (
            subscription_update.get_effective_proration_behavior()
        )

        immediate_order: OrderPreview | None = None
        settlement_order: OrderPreview | None = None
        if resolved_proration_behavior == SubscriptionProrationBehavior.next_period:
            subscription.pending_update = await subscription_update_repository.upsert(
                subscription_update, flush=True
            )
        else:
            pending_update = subscription.pending_update
            if (
                product is None
                and pending_update is not None
                and pending_update.product_id is not None
            ):
                # As `update_seats` and `update_units`: keep the scheduled product
                # change, which applies the new count to the new product.
                if seats is not None:
                    pending_update.seats = None
                else:
                    pending_update.units = None
                await subscription_update_repository.update(pending_update)
            else:
                await subscription_update_repository.soft_delete_unapplied_by_subscription_id(
                    subscription.id
                )
                subscription.pending_update = None

            if not was_trialing:
                session.add(event)
                for entry in billing_entries:
                    entry.event = event
                    session.add(entry)

            # As `update_product`: the old product's usage is settled on its own
            # order before its metered prices disappear. Its items are read
            # before the change, but it's billed after the change's invoice.
            settlement_items: list[OrderItem] | None = None
            if (
                product is not None
                and not was_trialing
                and subscription.current_meter_period_end is not None
            ):
                settlement_items, _ = await billing_entry_service.preview_order_items(
                    session,
                    state.redis,
                    subscription,
                    cutoff=subscription_update.applies_at,
                    period_start=(
                        subscription.current_meter_period_start
                        or subscription.current_period_start
                    ),
                    include_static=False,
                )

            subscription = subscription_update.apply_update()
            ends_trial = False
            if product is not None:
                if was_trialing:
                    ends_trial = new_trial_end is None
                    subscription.trial_end = subscription.current_period_end = (
                        new_trial_end or subscription_update.applies_at
                    )
                subscription.initialize_meter_period(
                    None if was_trialing else subscription.current_period_start,
                    containing=utc_now(),
                )
            session.add(subscription)
            await session.flush()

            if ends_trial:
                immediate_order = await self._preview_renewal_order(
                    session, subscription, state
                )
            elif (
                (
                    effective_proration_behavior
                    if product is not None
                    else resolved_proration_behavior
                ).is_immediate()
                and not was_trialing
                and billing_entries
            ):
                immediate_order = await self._preview_update_order(
                    session, subscription, state
                )

            if settlement_items is not None:
                state.usage_settled = True
                if settlement_items:
                    settlement_order = await self._build_order_preview(
                        session,
                        subscription,
                        state,
                        settlement_items,
                        billing_reason=OrderBillingReasonInternal.subscription_meter_cycle,
                        discount=subscription.discount,
                        product=previous_product,
                        billed_at=subscription_update.applies_at,
                    )

        upcoming_orders = await self._preview_upcoming_orders(
            session, subscription, state
        )
        if settlement_order is not None:
            upcoming_orders = sorted(
                [settlement_order, *upcoming_orders], key=lambda o: o.billed_at
            )

        return SubscriptionOrdersPreview(
            immediate_order=immediate_order,
            upcoming_orders=upcoming_orders,
            voided_orders=[],
            proration_behavior=(
                effective_proration_behavior
                if product is not None
                else resolved_proration_behavior
            ),
        )

    async def _clear_pending_count_change(
        self, session: AsyncSession, subscription: Subscription, *, seats: bool
    ) -> None:
        pending_update = subscription.pending_update
        if pending_update is None:
            return
        if (seats and pending_update.seats is None) or (
            not seats and pending_update.units is None
        ):
            return
        subscription_update_repository = SubscriptionUpdateRepository.from_session(
            session
        )
        if pending_update.product_id is None:
            await subscription_update_repository.soft_delete(pending_update)
            subscription.pending_update = None
        else:
            if seats:
                pending_update.seats = None
            else:
                pending_update.units = None
            await subscription_update_repository.update(pending_update)

    async def _get_orders_preview_state(
        self, session: AsyncSession, redis: Redis, subscription: Subscription
    ) -> "_OrdersPreviewState":
        customer_balance = await wallet_service.get_billing_wallet_balance(
            session, subscription.customer, subscription.currency
        )
        return _OrdersPreviewState(redis=redis, customer_balance=customer_balance)

    async def _preview_upcoming_orders(
        self,
        session: AsyncSession,
        subscription: Subscription,
        state: "_OrdersPreviewState",
    ) -> Sequence[OrderPreview]:
        """The meter-cycle order, if the usage is settled before the renewal, then
        the renewal order. Mutates the subscription as `cycle` does."""
        if subscription.ended_at is not None or subscription.status not in {
            SubscriptionStatus.active,
            SubscriptionStatus.trialing,
            SubscriptionStatus.paused,
        }:
            return []

        upcoming_orders: list[OrderPreview] = []
        if self.bills_usage_on_meter_cycle(subscription):
            meter_period_end = subscription.current_meter_period_end
            assert meter_period_end is not None
            # As `cycle_meters`: a lapsed discount is dropped at the boundary.
            self._clear_expired_discount(subscription, period_start=meter_period_end)
            meter_cycle_order = await self._preview_usage_order(
                session,
                subscription,
                state,
                cutoff=meter_period_end,
                product=subscription.product,
                skip_empty=False,
            )
            assert meter_cycle_order is not None
            upcoming_orders.append(meter_cycle_order)

        renewal_order = await self._preview_renewal_order(session, subscription, state)
        if renewal_order is not None:
            upcoming_orders.append(renewal_order)

        return sorted(upcoming_orders, key=lambda order: order.billed_at)

    async def _preview_renewal_order(
        self,
        session: AsyncSession,
        subscription: Subscription,
        state: "_OrdersPreviewState",
    ) -> OrderPreview | None:
        """The order the next renewal would create: `cycle` at the period end, or
        `resume` at the scheduled resume. Mutates the subscription as they do."""
        include_metered = (
            not self.bills_usage_on_meter_cycle(subscription)
            and not state.usage_settled
        )
        usage_period_start: datetime | None = (
            subscription.current_meter_period_start or subscription.current_period_start
        )
        pauses = subscription.status == SubscriptionStatus.paused or (
            subscription.pause_at_period_end and not subscription.cancel_at_period_end
        )

        if pauses:
            # A paused subscription is renewed by `resume`, on a fresh period.
            billed_at = subscription.resumes_at
            if billed_at is None:
                return None
            subscription.current_period_start = billed_at
            subscription.anchor_day = billed_at.day
            subscription.current_period_end = (
                subscription.recurring_interval.get_next_period(
                    billed_at,
                    subscription.anchor_day,
                    subscription.recurring_interval_count,
                )
            )
            subscription.pending_update = None
            self._clear_expired_discount(subscription)
            await self._add_preview_cycle_billing_entries(session, subscription)
            billing_reason = OrderBillingReasonInternal.subscription_cycle
            usage_period_start = None
            include_metered = not state.usage_settled
        elif subscription.cancel_at_period_end:
            billed_at = subscription.current_period_end
            billing_reason = OrderBillingReasonInternal.subscription_cancel
        else:
            billed_at = subscription.current_period_end
            was_trialing = subscription.trialing
            resets_cycle = await self._apply_pending_update_for_preview(
                session, subscription
            )
            if not resets_cycle:
                subscription.current_period_start = billed_at
                if was_trialing:
                    subscription.anchor_day = billed_at.day
                subscription.current_period_end = (
                    subscription.recurring_interval.get_next_period(
                        billed_at,
                        subscription.anchor_day,
                        subscription.recurring_interval_count,
                    )
                )
            self._clear_expired_discount(subscription)
            await self._add_preview_cycle_billing_entries(session, subscription)
            billing_reason = (
                OrderBillingReasonInternal.subscription_cycle_after_trial
                if was_trialing
                else OrderBillingReasonInternal.subscription_cycle
            )
            if was_trialing:
                subscription.status = SubscriptionStatus.active
            subscription.initialize_meter_period(subscription.current_period_start)

        items, entry_ids = await billing_entry_service.preview_order_items(
            session,
            state.redis,
            subscription,
            cutoff=billed_at,
            period_start=usage_period_start,
            include_metered=include_metered,
            exclude_entry_ids=state.billed_entry_ids,
        )
        state.billed_entry_ids |= entry_ids
        if include_metered:
            state.usage_settled = True

        return await self._build_order_preview(
            session,
            subscription,
            state,
            items,
            billing_reason=billing_reason,
            discount=subscription.discount,
            billed_at=billed_at,
        )

    async def _preview_update_order(
        self,
        session: AsyncSession,
        subscription: Subscription,
        state: "_OrdersPreviewState",
    ) -> OrderPreview | None:
        """The invoice `_create_subscription_update_order` would create now."""
        billed_at = utc_now()
        items, entry_ids = await billing_entry_service.preview_order_items(
            session,
            state.redis,
            subscription,
            cutoff=billed_at,
            period_start=None,
            include_metered=False,
            exclude_entry_ids=state.billed_entry_ids,
        )
        if not items:
            return None
        state.billed_entry_ids |= entry_ids
        return await self._build_order_preview(
            session,
            subscription,
            state,
            items,
            billing_reason=OrderBillingReasonInternal.subscription_update,
            discount=subscription.discount,
            billed_at=billed_at,
        )

    async def _preview_usage_order(
        self,
        session: AsyncSession,
        subscription: Subscription,
        state: "_OrdersPreviewState",
        *,
        cutoff: datetime,
        product: Product,
        skip_empty: bool,
    ) -> OrderPreview | None:
        """The meter-cycle order `settle_meter_cycle_order` would create for the
        usage until ``cutoff``, as `_enqueue_meter_cycle_order` schedules it."""
        items: list[OrderItem] = []
        if not state.usage_settled:
            items, _ = await billing_entry_service.preview_order_items(
                session,
                state.redis,
                subscription,
                cutoff=cutoff,
                period_start=(
                    subscription.current_meter_period_start
                    or subscription.current_period_start
                ),
                include_static=False,
            )
            state.usage_settled = True
        if not items and skip_empty:
            return None
        return await self._build_order_preview(
            session,
            subscription,
            state,
            items,
            billing_reason=OrderBillingReasonInternal.subscription_meter_cycle,
            discount=subscription.discount,
            product=product,
            billed_at=cutoff,
        )

    async def _apply_pending_update_for_preview(
        self, session: AsyncSession, subscription: Subscription
    ) -> bool:
        """Apply the pending update as `cycle` does, and return whether it resets
        the cycle."""
        pending_update = subscription.pending_update
        if pending_update is None:
            return False

        pending_update.subscription = subscription
        if pending_update.product_id is not None:
            product_repository = ProductRepository.from_session(session)
            pending_update.product = await product_repository.get_by_id(
                pending_update.product_id,
                options=product_repository.get_eager_options(),
            )
        else:
            pending_update.product = None
        if pending_update.discount_id is not None:
            discount_repository = DiscountRepository.from_session(session)
            pending_update.discount = await discount_repository.get_by_id(
                pending_update.discount_id
            )
        else:
            pending_update.discount = None

        resets_cycle = (
            pending_update.is_interval_changed()
            or pending_update.proration_behavior == SubscriptionProrationBehavior.reset
        )
        try:
            pending_update.apply_update()
        except NoPricesForCurrencies:
            log.warning(
                "Skipping scheduled subscription update in order preview: "
                "target product has no price for the subscription currency",
                subscription_id=subscription.id,
                subscription_update_id=pending_update.id,
                product_id=pending_update.product_id,
                currency=subscription.currency,
            )
            resets_cycle = False
        subscription.pending_update = None
        return resets_cycle

    async def _add_preview_cycle_billing_entries(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        """The billing entries `_create_cycle_billing_entries` would create, without
        dispatching the cycle event."""
        event = self._build_cycle_event(subscription)
        session.add(event)
        for entry in self._build_cycle_billing_entries(subscription, event):
            session.add(entry)
        await session.flush()

    async def _build_order_preview(
        self,
        session: AsyncSession,
        subscription: Subscription,
        state: "_OrdersPreviewState",
        items: Sequence[OrderItem],
        *,
        billing_reason: OrderBillingReasonInternal,
        discount: Discount | None,
        billed_at: datetime,
        product: Product | None = None,
    ) -> OrderPreview:
        order = await self._build_preview_order(
            session,
            subscription,
            items,
            billing_reason=billing_reason,
            discount=discount,
            product=product,
            customer_balance=state.customer_balance,
        )
        # As `order._create_order`: the order consumes the balance, or credits it.
        state.customer_balance += (
            order.applied_balance_amount
            if order.total_amount >= 0
            else -order.total_amount
        )
        return OrderPreview.from_order(order, billed_at=billed_at)

    async def _after_subscription_updated(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        previous_status: SubscriptionStatus,
        previous_is_canceled: bool,
        notify_customer: bool = True,
        customer_initiated: bool = False,
        previous_product: Product | None = None,
    ) -> None:
        await self._on_subscription_updated(
            session, subscription, previous_product=previous_product
        )

        became_resumed = (
            subscription.active and previous_status == SubscriptionStatus.paused
        )
        # A resume re-activates the subscription but is not a first activation:
        # exclude it so the "new subscription" notification isn't sent again.
        became_activated = (
            subscription.active
            and not SubscriptionStatus.is_active(previous_status)
            and not became_resumed
        )
        # Neither is a new subscription. A reactivated trial notifies the
        # merchant through its trial-conversion order, like any converted trial.
        became_reactivated = became_activated and previous_status in {
            SubscriptionStatus.past_due,
            SubscriptionStatus.trial_ended,
        }
        became_reinstated = (
            became_activated and previous_status == SubscriptionStatus.canceled
        )
        became_paused = (
            subscription.status == SubscriptionStatus.paused
            and previous_status != SubscriptionStatus.paused
        )
        became_past_due = (
            subscription.status == SubscriptionStatus.past_due
            and previous_status != SubscriptionStatus.past_due
        )
        became_canceled = subscription.canceled and not previous_is_canceled
        became_uncanceled = not subscription.canceled and previous_is_canceled
        became_revoked = subscription.revoked and not SubscriptionStatus.is_revoked(
            previous_status
        )

        if became_activated:
            await self._on_subscription_activated(
                session,
                subscription,
                became_reactivated,
                notify_new_subscription=not became_reinstated,
            )

        if became_reinstated:
            await self._on_subscription_reinstated(session, subscription)

        if became_paused:
            await self._on_subscription_paused(session, subscription)

        if became_resumed:
            await self._on_subscription_resumed(session, subscription)

        if became_uncanceled and not became_reinstated:
            await self._on_subscription_uncanceled(session, subscription)

        if became_past_due:
            await self._on_subscription_past_due(session, subscription)

        if became_canceled and customer_initiated:
            await self._send_cancellation_notification(session, subscription)

        if became_canceled or (became_revoked and previous_is_canceled):
            await self._on_subscription_canceled(
                session,
                subscription,
                revoked=became_revoked,
                notify_customer=notify_customer,
            )

        if became_revoked:
            await self._on_subscription_revoked(
                session,
                subscription,
                past_due=became_past_due,
                notify_customer=notify_customer,
            )

        enqueue_job("customer.state_changed", subscription.customer_id)
        # The change may move the customer to another meter version.
        enqueue_job("reducer.resend_billed_versions", subscription.customer_id)

    async def _on_subscription_updated(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        previous_product: Product | None = None,
    ) -> None:
        if previous_product is None:
            await self._send_webhook(
                session, subscription, WebhookEventType.subscription_updated
            )
            return

        repository = SubscriptionRepository.from_session(session)
        subscription = cast(
            Subscription,
            await repository.get_by_id(
                subscription.id, options=repository.get_eager_options()
            ),
        )
        await webhook_service.send(
            session,
            subscription.organization,
            WebhookEventType.subscription_updated,
            subscription,
            previous_product_name=previous_product.name,
        )

    async def _on_subscription_activated(
        self,
        session: AsyncSession,
        subscription: Subscription,
        reactivated: bool,
        *,
        notify_new_subscription: bool = True,
    ) -> None:
        await self._send_webhook(
            session, subscription, WebhookEventType.subscription_active
        )

        # Only send merchant notification if the subscription is a new one,
        # not a past due that has been reactivated.
        if not reactivated and notify_new_subscription:
            if subscription.trialing:
                await self._send_new_trial_notification(session, subscription)
            else:
                await self.send_new_subscription_notification(
                    session,
                    subscription,
                    product=subscription.product,
                    organization=subscription.product.organization,
                )

        if reactivated:
            await event_service.create_event(
                session,
                build_system_event(
                    SystemEvent.subscription_reactivated,
                    customer=subscription.customer,
                    organization=subscription.organization,
                    metadata=SubscriptionReactivatedMetadata(
                        subscription_id=str(subscription.id),
                        product_id=str(subscription.product_id),
                        amount=subscription.amount,
                        currency=subscription.currency,
                        recurring_interval=subscription.recurring_interval.value,
                        recurring_interval_count=subscription.recurring_interval_count,
                    ),
                ),
            )

    async def _on_subscription_reinstated(
        self,
        session: AsyncSession,
        subscription: Subscription,
    ) -> None:
        await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.subscription_reinstated,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata=SubscriptionReinstatedMetadata(
                    subscription_id=str(subscription.id),
                    product_id=str(subscription.product_id),
                    amount=subscription.amount,
                    currency=subscription.currency,
                    recurring_interval=subscription.recurring_interval.value,
                    recurring_interval_count=subscription.recurring_interval_count,
                ),
            ),
        )

    async def _on_subscription_paused(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        await self._send_webhook(
            session, subscription, WebhookEventType.subscription_paused
        )

        assert subscription.paused_at is not None
        metadata = SubscriptionPausedMetadata(
            subscription_id=str(subscription.id),
            product_id=str(subscription.product_id),
            amount=subscription.amount,
            currency=subscription.currency,
            recurring_interval=subscription.recurring_interval.value,
            recurring_interval_count=subscription.recurring_interval_count,
            paused_at=subscription.paused_at.isoformat(),
        )
        if subscription.resumes_at is not None:
            metadata["resumes_at"] = subscription.resumes_at.isoformat()

        await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.subscription_paused,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata=metadata,
            ),
        )

    async def _on_subscription_resumed(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        await self._send_webhook(
            session, subscription, WebhookEventType.subscription_resumed
        )

        await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.subscription_resumed,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata=SubscriptionResumedMetadata(
                    subscription_id=str(subscription.id),
                    product_id=str(subscription.product_id),
                    amount=subscription.amount,
                    currency=subscription.currency,
                    recurring_interval=subscription.recurring_interval.value,
                    recurring_interval_count=subscription.recurring_interval_count,
                ),
            ),
        )

        await self.send_resumed_email(session, subscription)

    async def _on_subscription_past_due(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        await self._send_webhook(
            session, subscription, WebhookEventType.subscription_past_due
        )

        assert subscription.past_due_at is not None
        await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.subscription_past_due,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata=SubscriptionPastDueMetadata(
                    subscription_id=str(subscription.id),
                    product_id=str(subscription.product_id),
                    past_due_at=subscription.past_due_at.isoformat(),
                    amount=subscription.amount,
                    currency=subscription.currency,
                    recurring_interval=subscription.recurring_interval.value,
                    recurring_interval_count=subscription.recurring_interval_count,
                ),
            ),
        )

        await self.send_past_due_email(session, subscription)

    async def _on_subscription_uncanceled(
        self,
        session: AsyncSession,
        subscription: Subscription,
    ) -> None:
        await self._send_webhook(
            session, subscription, WebhookEventType.subscription_uncanceled
        )

        await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.subscription_uncanceled,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata=SubscriptionUncanceledMetadata(
                    subscription_id=str(subscription.id),
                    product_id=str(subscription.product_id),
                    amount=subscription.amount,
                    currency=subscription.currency,
                    recurring_interval=subscription.recurring_interval.value,
                    recurring_interval_count=subscription.recurring_interval_count,
                ),
            ),
        )

        await self.send_uncanceled_email(session, subscription)

    async def _on_subscription_canceled(
        self,
        session: AsyncSession,
        subscription: Subscription,
        revoked: bool,
        notify_customer: bool = True,
    ) -> None:
        await self._send_webhook(
            session, subscription, WebhookEventType.subscription_canceled
        )

        assert subscription.canceled_at is not None
        metadata = SubscriptionCanceledMetadata(
            subscription_id=str(subscription.id),
            product_id=str(subscription.product_id),
            amount=subscription.amount,
            currency=subscription.currency,
            recurring_interval=subscription.recurring_interval.value,
            recurring_interval_count=subscription.recurring_interval_count,
            canceled_at=subscription.canceled_at.isoformat(),
        )
        if subscription.customer_cancellation_reason is not None:
            metadata["customer_cancellation_reason"] = (
                subscription.customer_cancellation_reason
            )
        if subscription.customer_cancellation_comment is not None:
            metadata["customer_cancellation_comment"] = (
                subscription.customer_cancellation_comment
            )
        if subscription.ends_at is not None:
            metadata["ends_at"] = subscription.ends_at.isoformat()
        metadata["cancel_at_period_end"] = subscription.cancel_at_period_end

        await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.subscription_canceled,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata=metadata,
            ),
        )

        # Only send cancellation email if the subscription is not revoked,
        # as revocation has its own email.
        if not revoked and notify_customer:
            await self.send_cancellation_email(session, subscription)

    async def _on_subscription_revoked(
        self,
        session: AsyncSession,
        subscription: Subscription,
        past_due: bool,
        notify_customer: bool = True,
    ) -> None:
        await self._send_webhook(
            session, subscription, WebhookEventType.subscription_revoked
        )

        await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.subscription_revoked,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata=SubscriptionRevokedMetadata(
                    subscription_id=str(subscription.id),
                    product_id=str(subscription.product_id),
                    amount=subscription.amount,
                    currency=subscription.currency,
                    recurring_interval=subscription.recurring_interval.value,
                    recurring_interval_count=subscription.recurring_interval_count,
                ),
            ),
        )
        # Only send revoked email if the subscription is not past due,
        # as past due has its own email.
        if not past_due and notify_customer:
            await self.send_revoked_email(session, subscription)

        # Void all pending orders for this subscription
        enqueue_job("order.void_pending_orders_for_subscription", subscription.id)

    async def _send_new_trial_notification(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        product = subscription.product
        organization = product.organization

        await notifications_service.send_to_org_members(
            session,
            org_id=organization.id,
            is_free_product=all(price.is_free for price in subscription.prices),
            notif=PartialNotification(
                type=NotificationType.maintainer_new_trial,
                payload=MaintainerNewTrialNotificationPayload(
                    subscriber_name=subscription.customer.display_name,
                    subscriber_email=subscription.customer.email,
                    product_name=product.name,
                    organization_name=organization.display_name,
                    organization_slug=organization.dashboard_slug,
                    subscription_id=str(subscription.id),
                    trial_end=subscription.trial_end,
                ),
            ),
        )

    async def _send_cancellation_notification(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        product_repository = ProductRepository.from_session(session)
        product = await product_repository.get_by_id(subscription.product_id)
        assert product is not None
        organization = subscription.organization

        await notifications_service.send_to_org_members(
            session,
            org_id=organization.id,
            is_free_product=all(price.is_free for price in subscription.prices),
            notif=PartialNotification(
                type=NotificationType.maintainer_subscription_cancellation,
                payload=MaintainerSubscriptionCancellationNotificationPayload(
                    subscriber_name=subscription.customer.display_name,
                    subscriber_email=subscription.customer.email,
                    product_name=product.name,
                    organization_name=organization.display_name,
                    organization_slug=organization.dashboard_slug,
                    subscription_id=str(subscription.id),
                    cancellation_reason=subscription.customer_cancellation_reason,
                    cancellation_comment=subscription.customer_cancellation_comment,
                    cancel_at_period_end=subscription.cancel_at_period_end,
                    ends_at=subscription.ends_at,
                ),
            ),
        )

    async def send_new_subscription_notification(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        product: Product,
        organization: Organization,
    ) -> None:
        await notifications_service.send_to_org_members(
            session,
            org_id=organization.id,
            is_free_product=all(price.is_free for price in subscription.prices),
            notif=PartialNotification(
                type=NotificationType.maintainer_new_paid_subscription,
                payload=MaintainerNewPaidSubscriptionNotificationPayload(
                    subscriber_name=subscription.customer.display_name,
                    subscriber_email=subscription.customer.email,
                    tier_name=product.name,
                    tier_price_amount=subscription.amount,
                    tier_price_recurring_interval=subscription.recurring_interval,
                    tier_price_recurring_interval_count=subscription.recurring_interval_count,
                    tier_organization_name=organization.display_name,
                    tier_organization_slug=organization.dashboard_slug,
                    subscription_id=str(subscription.id),
                    currency=subscription.currency,
                ),
            ),
        )

    async def _send_webhook(
        self,
        session: AsyncSession,
        subscription: Subscription,
        event_type: Literal[
            WebhookEventType.subscription_created,
            WebhookEventType.subscription_updated,
            WebhookEventType.subscription_active,
            WebhookEventType.subscription_canceled,
            WebhookEventType.subscription_uncanceled,
            WebhookEventType.subscription_cycled,
            WebhookEventType.subscription_revoked,
            WebhookEventType.subscription_past_due,
            WebhookEventType.subscription_paused,
            WebhookEventType.subscription_resumed,
        ],
    ) -> None:
        repository = SubscriptionRepository.from_session(session)
        subscription = cast(
            Subscription,
            await repository.get_by_id(
                subscription.id, options=repository.get_eager_options()
            ),
        )
        product = subscription.product
        if product.deleted_at is None:
            await webhook_service.send(
                session, product.organization, event_type, subscription
            )

    async def _on_subscription_migrated(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        provider: str,
        provider_subscription_id: str,
    ) -> None:
        repository = SubscriptionRepository.from_session(session)
        subscription = cast(
            Subscription,
            await repository.get_by_id(
                subscription.id, options=repository.get_eager_options()
            ),
        )
        await webhook_service.send(
            session,
            subscription.organization,
            WebhookEventType.subscription_migrated,
            subscription,
            provider=provider,
            provider_subscription_id=provider_subscription_id,
        )
        await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.subscription_migrated,
                customer=subscription.customer,
                organization=subscription.organization,
                metadata=SubscriptionMigratedMetadata(
                    subscription_id=str(subscription.id),
                    provider=provider,
                    provider_subscription_id=provider_subscription_id,
                    product_id=str(subscription.product_id),
                ),
            ),
        )

    async def _is_within_revocation_grace_period(
        self,
        session: AsyncSession,
        subscription: Subscription,
        organization: Organization,
    ) -> bool:
        """Check if a subscription is within its benefit revocation grace period.

        Returns True if within grace period (benefits should not be revoked yet).
        Returns False if grace period has expired or doesn't apply.
        """
        if subscription.status not in {
            SubscriptionStatus.past_due,
            SubscriptionStatus.unpaid,
        }:
            return False

        grace_period_days = int(organization.benefit_revocation_grace_period)

        if grace_period_days == 0:
            return False

        if not subscription.past_due_at:
            return False

        grace_period_ends_at = subscription.past_due_at + timedelta(
            days=grace_period_days
        )
        now = utc_now()

        if now < grace_period_ends_at:
            log.info(
                "Subscription is within benefit revocation grace period",
                subscription_id=str(subscription.id),
                customer_id=str(subscription.customer_id),
                past_due_at=subscription.past_due_at.isoformat(),
                grace_period_ends_at=grace_period_ends_at.isoformat(),
                days_remaining=(grace_period_ends_at - now).days,
            )
            return True

        return False

    async def enqueue_benefits_grants(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        delay: int | None = None,
        plan_change_id: uuid.UUID | None = None,
    ) -> None:
        product_repository = ProductRepository.from_session(session)
        product = await product_repository.get_by_id(subscription.product_id)
        assert product is not None

        if subscription.is_incomplete():
            return

        task = "grant" if subscription.active else "revoke"

        # Check grace period for benefit revocation
        if task == "revoke":
            organization_repository = OrganizationRepository.from_session(session)
            organization = await organization_repository.get_by_id(
                product.organization_id,
                include_deleted=True,
                include_blocked=True,
            )
            assert organization is not None

            if await self._is_within_revocation_grace_period(
                session, subscription, organization
            ):
                # Don't enqueue revocation yet, still within grace period
                return

        # For seat-based products, handle benefits through seats
        if product.has_seat_based_price:
            # When subscription is cancelled/revoked, revoke all seats
            # which will in turn revoke benefits for each seat holder
            if not subscription.active:
                await seat_service.revoke_all_seats_for_subscription(
                    session, subscription
                )
            # When subscription is active, benefits are granted when seats are claimed
            # So we don't need to do anything here
            return

        enqueue_job(
            "benefit.enqueue_benefits_grants",
            task=task,
            customer_id=subscription.customer_id,
            product_id=product.id,
            subscription_id=subscription.id,
            delay=delay,
            **plan_change_args(plan_change_id),
        )

    async def update_product_benefits_grants(
        self, session: AsyncSession, product: Product
    ) -> None:
        repository = SubscriptionRepository.from_session(session)
        subscription_ids = await repository.get_ids_by_product(product.id)

        calculate_delay = make_bulk_job_delay_calculator(
            len(subscription_ids), max_spread_ms=30 * 60 * 1000
        )
        for index, subscription_id in enumerate(subscription_ids):
            enqueue_job(
                "subscription.enqueue_benefits_grants",
                subscription_id,
                delay=calculate_delay(index),
            )

    async def send_uncanceled_email(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        return await self._send_customer_email(
            session,
            subscription,
            subject_template="Your {product.name} subscription is uncanceled",
            template_name="subscription_uncanceled",
        )

    async def send_cancellation_email(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        return await self._send_customer_email(
            session,
            subscription,
            subject_template="Your {product.name} subscription cancellation",
            template_name="subscription_cancellation",
        )

    async def send_revoked_email(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        return await self._send_customer_email(
            session,
            subscription,
            subject_template="Your {product.name} subscription has ended",
            template_name="subscription_revoked",
        )

    async def send_past_due_email(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        assert subscription.past_due_at is not None

        organization_repository = OrganizationRepository.from_session(session)
        organization = await organization_repository.get_by_id(
            subscription.organization_id,
            include_deleted=True,
            include_blocked=True,
        )
        assert organization is not None

        grace_period_days = organization.benefit_revocation_grace_period
        access_ends_at = (
            subscription.past_due_at + timedelta(days=grace_period_days)
            if grace_period_days > 0
            else None
        )
        deadline = subscription.past_due_deadline
        return await self._send_customer_email(
            session,
            subscription,
            subject_template="Your {product.name} payment failed",
            template_name="subscription_past_due",
            extra_context={
                "access_ends_at": (
                    access_ends_at.isoformat() if access_ends_at else None
                ),
                "deadline": deadline.isoformat() if deadline else None,
            },
        )

    async def send_paused_email(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        return await self._send_customer_email(
            session,
            subscription,
            subject_template="Your {product.name} subscription is paused",
            template_name="subscription_paused",
        )

    async def send_resumed_email(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        return await self._send_customer_email(
            session,
            subscription,
            subject_template="Your {product.name} subscription has resumed",
            template_name="subscription_resumed",
        )

    async def send_subscription_updated_email(
        self,
        session: AsyncSession,
        subscription: Subscription,
        proration_behavior: SubscriptionProrationBehavior,
    ) -> None:
        # Don't send email if invoicing immediately
        # It'll be sent after the Order has been created
        if proration_behavior == SubscriptionProrationBehavior.invoice:
            return

        return await self._send_customer_email(
            session,
            subscription,
            subject_template="Your subscription has changed to {product.name}",
            template_name="subscription_updated",
            extra_context={
                "order": None,
            },
        )

    async def send_renewal_reminder_email(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        if all(
            spp.product_price.is_free
            for spp in subscription.subscription_product_prices
        ):
            return
        if subscription.current_period_end is None:
            return
        renewal_date = format_date(subscription.current_period_end)
        return await self._send_customer_email(
            session,
            subscription,
            subject_template="Your {product.name} subscription renews soon",
            template_name="subscription_renewal_reminder",
            extra_context={"renewal_date": renewal_date},
            deduplication_key=subscription_renewal_reminder_key(
                subscription.id, subscription.current_period_end.date()
            ),
        )

    async def send_trial_conversion_reminder_email(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        if subscription.trial_end is None:
            return
        if not subscription.has_future_charges:
            return
        payment_method_required = not self._has_payment_method(subscription)
        billing_address_required = not self._has_complete_billing_address(subscription)
        if payment_method_required or billing_address_required:
            if not billing_address_required:
                subject_template = (
                    "Add a payment method to keep your {product.name} subscription"
                )
            elif not payment_method_required:
                subject_template = (
                    "Complete your billing address to keep your "
                    "{product.name} subscription"
                )
            else:
                subject_template = (
                    "Add your billing details to keep your {product.name} subscription"
                )
            return await self._send_customer_email(
                session,
                subscription,
                subject_template=subject_template,
                template_name="subscription_trial_payment_method_required",
                extra_context={
                    "trial_end_date": format_date(subscription.trial_end),
                    "payment_method_required": payment_method_required,
                    "billing_address_required": billing_address_required,
                },
                deduplication_key=subscription_trial_conversion_reminder_key(
                    subscription.id, subscription.trial_end.date()
                ),
            )
        conversion_date = format_date(subscription.trial_end)
        return await self._send_customer_email(
            session,
            subscription,
            subject_template="Your {product.name} trial is ending soon",
            template_name="subscription_trial_conversion_reminder",
            extra_context={"conversion_date": conversion_date},
            deduplication_key=subscription_trial_conversion_reminder_key(
                subscription.id, subscription.trial_end.date()
            ),
        )

    def _has_payment_method(self, subscription: Subscription) -> bool:
        return (
            subscription.payment_method_id is not None
            or subscription.customer.default_payment_method_id is not None
        )

    def _has_complete_billing_address(self, subscription: Subscription) -> bool:
        billing_address = subscription.customer.billing_address
        return billing_address is not None and billing_address.has_tax_fields()

    async def _send_customer_email(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        subject_template: str,
        template_name: Literal[
            "subscription_cancellation",
            "subscription_past_due",
            "subscription_paused",
            "subscription_resumed",
            "subscription_renewal_reminder",
            "subscription_revoked",
            "subscription_trial_conversion_reminder",
            "subscription_trial_payment_method_required",
            "subscription_uncanceled",
            "subscription_updated",
        ],
        extra_context: dict[str, Any] | None = None,
        deduplication_key: str | None = None,
    ) -> None:
        product_repository = ProductRepository.from_session(session)
        product = await product_repository.get_by_id(
            subscription.product_id, options=product_repository.get_eager_options()
        )
        assert product is not None
        product = subscription.product
        organization_repository = OrganizationRepository.from_session(session)
        organization = await organization_repository.get_by_id(
            product.organization_id,
            # We block organizations in case of fraud and then refund/cancel
            # so make sure we can still fetch them for the purpose of sending
            # customer emails.
            include_deleted=True,
            include_blocked=True,
        )
        assert organization is not None

        # Read-default to enabled: the key is absent from the stored settings of
        # organizations created before this template existed, and is materialized
        # only when an admin next edits their notification settings.
        email_setting = (
            "subscription_trial_conversion_reminder"
            if template_name == "subscription_trial_payment_method_required"
            else template_name
        )
        if not organization.customer_email_settings.get(email_setting, True):
            return

        customer = subscription.customer

        recipients = await customer_service.get_email_recipients(session, customer)
        if not recipients:
            return

        subject = subject_template.format(product=product)

        extra_context = dict(extra_context or {})
        extra_context[
            "previous_billing_provider"
        ] = await previous_billing_provider_for_notice(
            session, subscription, EmailTemplate(template_name)
        )

        async def send_to_recipients(recipients: Sequence[str]) -> None:
            for recipient_email in recipients:
                token = await customer_service.create_session_token_for_recipient(
                    session, customer, recipient_email
                )
                if token is None:
                    continue

                query_string = urlencode(
                    {
                        "customer_session_token": token,
                        "id": str(subscription.id),
                        "email": recipient_email,
                    }
                )
                portal_url = f"{organization.hosted_portal_url}?{query_string}"

                email = EmailAdapter.validate_python(
                    {
                        "template": template_name,
                        "props": {
                            "email": recipient_email,
                            "organization": organization,
                            "product": product,
                            "subscription": subscription,
                            "url": portal_url,
                            **extra_context,
                        },
                    }
                )

                enqueue_email_template(
                    email,
                    **organization.email_from_reply,
                    to_email_addr=recipient_email,
                    subject=subject,
                    deduplication_key=deduplication_key,
                )

        await send_to_recipients(recipients)

    async def _get_outdated_grants(
        self,
        session: AsyncSession,
        subscription: Subscription,
        current_subscription_tier: Product,
    ) -> Sequence[BenefitGrant]:
        subscription_tier_benefits_statement = (
            select(Benefit.id)
            .join(ProductBenefit)
            .where(ProductBenefit.product_id == current_subscription_tier.id)
        )

        statement = select(BenefitGrant).where(
            BenefitGrant.subscription_id == subscription.id,
            BenefitGrant.benefit_id.not_in(subscription_tier_benefits_statement),
            BenefitGrant.is_granted,
            ~BenefitGrant.is_deleted,
        )

        result = await session.execute(statement)
        return result.scalars().all()

    async def mark_past_due(
        self, session: AsyncSession, subscription: Subscription
    ) -> Subscription:
        """Mark a subscription as past due. Main use case is to set it when payment fails.
        When this happens the customer will be notified and lose access to the benefits"""

        if subscription.ended_at is not None:
            return subscription

        previous_status = subscription.status
        previous_is_canceled = subscription.canceled

        repository = SubscriptionRepository.from_session(session)
        update_dict: dict[str, Any] = {"status": SubscriptionStatus.past_due}
        if subscription.past_due_at is None:
            update_dict["past_due_at"] = utc_now()
        subscription = await repository.update(subscription, update_dict=update_dict)

        # Trigger subscription updated events
        await self._after_subscription_updated(
            session,
            subscription,
            previous_status=previous_status,
            previous_is_canceled=previous_is_canceled,
        )
        # Cancel all grants for this subscription
        await self.enqueue_benefits_grants(session, subscription)

        return subscription

    async def mark_active(
        self, session: AsyncSession, subscription: Subscription
    ) -> Subscription:
        """Mark a subscription as active. Used when payment succeeds after being past due."""

        previous_status = subscription.status
        previous_is_canceled = subscription.canceled

        repository = SubscriptionRepository.from_session(session)
        subscription = await repository.update(
            subscription,
            update_dict={"status": SubscriptionStatus.active, "past_due_at": None},
        )

        # Meter cycle was frozen while past_due, so usage accrued unsettled: bill it
        # and reset so the credits re-granted below start from a clean window.
        if (
            previous_status == SubscriptionStatus.past_due
            and subscription.meter_interval is not None
        ):
            loaded = await repository.get_by_id(
                subscription.id, options=repository.get_eager_options()
            )
            assert loaded is not None
            subscription = loaded
            now = utc_now()
            self._enqueue_meter_cycle_order(subscription, now)
            await self.reset_meters(session, subscription, reset_at=now)

            # Grants kept through the revocation grace period are skipped by the
            # grant below, so the reset would leave them without credits: cycle
            # them instead. Listed now, before the grant jobs run, so grants
            # revoked during past_due are re-granted only once, by the grant.
            benefit_grant_repository = BenefitGrantRepository.from_session(session)
            for grant in await benefit_grant_repository.list_granted_by_scope(
                subscription=subscription
            ):
                enqueue_job("benefit.cycle", benefit_grant_id=grant.id)

        await self._after_subscription_updated(
            session,
            subscription,
            previous_status=previous_status,
            previous_is_canceled=previous_is_canceled,
        )
        await self.enqueue_benefits_grants(session, subscription)

        return subscription

    async def update_payment_method_from_retry(
        self,
        session: AsyncSession,
        subscription: Subscription,
        payment_method: PaymentMethod,
    ) -> Subscription:
        """
        Update subscription payment method after successful retry payment.
        """
        subscription.payment_method = payment_method
        repository = SubscriptionRepository.from_session(session)
        return await repository.update(subscription)

    async def update_payment_method_from_new_default(
        self,
        session: AsyncSession,
        customer: Customer,
        payment_method: PaymentMethod,
    ) -> None:
        """
        Point the customer's only payable subscription at their new default
        payment method. With several payable subscriptions, each may
        deliberately be billed by a different method, so the pins are left
        untouched.
        """
        repository = SubscriptionRepository.from_session(session)
        subscriptions = await repository.list_payable_by_customer(customer.id)
        if len(subscriptions) == 1:
            subscription = subscriptions[0]
            subscription.payment_method = payment_method
            await repository.update(subscription)

    async def _create_subscription_update_order(
        self,
        session: AsyncSession,
        subscription: Subscription,
        billing_reason: OrderBillingReasonInternal = (
            OrderBillingReasonInternal.subscription_update
        ),
        *,
        cutoff: datetime | None = None,
        period_start: datetime | None = None,
    ) -> Order:
        from polar.order.service import order as order_service

        return await order_service.create_subscription_order(
            session,
            subscription,
            billing_reason,
            cutoff=cutoff,
            period_start=period_start,
            payment_mode=PaymentMode.sync,
        )


subscription = SubscriptionService()
