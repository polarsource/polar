import uuid
from collections.abc import Iterable, Sequence
from enum import StrEnum
from typing import Any

from sqlalchemy import Select, UnaryExpression, asc, desc, select
from sqlalchemy.orm import contains_eager, joinedload, selectinload
from sqlalchemy.sql.elements import OrderByList

from polar.auth.models import AuthSubject, Customer, Member
from polar.exceptions import PolarError, PolarRequestValidationError
from polar.kit.db.postgres import AsyncSession
from polar.kit.pagination import PaginationParams, paginate
from polar.kit.services import ResourceServiceReader
from polar.kit.sorting import Sorting
from polar.kit.visibility import Visibility
from polar.models import (
    Organization,
    Product,
    ProductPrice,
    Subscription,
    SubscriptionMeter,
)
from polar.models.subscription import CustomerCancellationReason, SubscriptionStatus
from polar.payment_method.service import payment_method as payment_method_service
from polar.subscription.schemas import SubscriptionChangePreview
from polar.subscription.service import (
    AlreadyCanceledSubscription,
    SubscriptionUpdateContext,
)
from polar.subscription.service import subscription as subscription_service

from ..schemas.subscription import (
    CustomerSubscriptionChange,
    CustomerSubscriptionChangeSeats,
    CustomerSubscriptionChangeUnits,
    CustomerSubscriptionPause,
    CustomerSubscriptionResume,
    CustomerSubscriptionUpdate,
    CustomerSubscriptionUpdateClear,
    CustomerSubscriptionUpdateProduct,
    CustomerSubscriptionUpdateSeats,
    CustomerSubscriptionUpdateUnits,
)
from ..utils import get_customer_id


class CustomerSubscriptionError(PolarError): ...


class UpdateSubscriptionPlanNotAllowed(CustomerSubscriptionError):
    def __init__(self) -> None:
        super().__init__("Updating subscription plan is not allowed.", 403)


class UpdateSubscriptionSeatsNotAllowed(CustomerSubscriptionError):
    def __init__(self) -> None:
        super().__init__("Updating subscription seats is not allowed.", 403)


class UpdateSubscriptionUnitsNotAllowed(CustomerSubscriptionError):
    def __init__(self) -> None:
        super().__init__("Updating subscription units is not allowed.", 403)


class PauseResumeNotAllowed(CustomerSubscriptionError):
    def __init__(self) -> None:
        super().__init__("Pausing or resuming a subscription is not allowed.", 403)


class RevokeNotAllowed(CustomerSubscriptionError):
    def __init__(self) -> None:
        super().__init__(
            "This subscription can only be revoked while it is past-due "
            "with no benefit grace period.",
            409,
        )


class PaymentMethodRequired(CustomerSubscriptionError):
    def __init__(self, action: str) -> None:
        super().__init__(
            f"Add a payment method before {action} this subscription.",
            409,
        )


class CustomerSubscriptionSortProperty(StrEnum):
    started_at = "started_at"
    amount = "amount"
    status = "status"
    organization = "organization"
    product = "product"


class CustomerSubscriptionService(ResourceServiceReader[Subscription]):
    async def list(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Customer | Member],
        *,
        product_id: Sequence[uuid.UUID] | None = None,
        active: bool | None = None,
        query: str | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[CustomerSubscriptionSortProperty]] = (
            (CustomerSubscriptionSortProperty.started_at, True),
        ),
    ) -> tuple[Sequence[Subscription], int]:
        statement = self._get_readable_subscription_statement(auth_subject)

        statement = (
            statement.join(Product, onclause=Subscription.product_id == Product.id)
            .join(Organization, onclause=Product.organization_id == Organization.id)
            .options(
                joinedload(Subscription.customer).joinedload(Customer.organization),
                contains_eager(Subscription.product).options(
                    selectinload(Product.product_medias),
                    contains_eager(Product.organization),
                ),
                selectinload(Subscription.meters).joinedload(SubscriptionMeter.meter),
                joinedload(Subscription.pending_update),
            )
        )

        if product_id is not None:
            statement = statement.where(Subscription.product_id.in_(product_id))

        if active is not None:
            if active:
                statement = statement.where(Subscription.active)
            else:
                statement = statement.where(Subscription.revoked)

        if query is not None:
            statement = statement.where(Product.name.icontains(query, autoescape=True))

        order_by_clauses: list[OrderByList | UnaryExpression[Any]] = []
        for criterion, is_desc in sorting:
            clause_function = desc if is_desc else asc
            if criterion == CustomerSubscriptionSortProperty.started_at:
                order_by_clauses.append(clause_function(Subscription.started_at))
            elif criterion == CustomerSubscriptionSortProperty.amount:
                order_by_clauses.append(clause_function(Subscription.amount))
            elif criterion == CustomerSubscriptionSortProperty.status:
                order_by_clauses.append(clause_function(Subscription.status))
            elif criterion == CustomerSubscriptionSortProperty.organization:
                order_by_clauses.append(clause_function(Organization.slug))
            elif criterion == CustomerSubscriptionSortProperty.product:
                order_by_clauses.append(clause_function(Product.name))
        statement = statement.order_by(*order_by_clauses)

        return await paginate(session, statement, pagination=pagination)

    async def get_by_id(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Customer | Member],
        id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Subscription | None:
        statement = (
            self._get_readable_subscription_statement(auth_subject)
            .where(Subscription.id == id)
            .options(
                joinedload(Subscription.customer),
                joinedload(Subscription.organization),
                joinedload(Subscription.product).options(
                    selectinload(Product.product_medias),
                    joinedload(Product.organization),
                ),
                selectinload(Subscription.meters).joinedload(SubscriptionMeter.meter),
                joinedload(Subscription.pending_update),
            )
        )

        if for_update:
            statement = statement.with_for_update(of=Subscription)

        result = await session.execute(statement)
        return result.scalar_one_or_none()

    async def update(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        updates: CustomerSubscriptionUpdate,
    ) -> Subscription:
        organization = subscription.product.organization
        if isinstance(updates, CustomerSubscriptionUpdateProduct):
            if not organization.customer_portal_subscription_update_plan:
                raise UpdateSubscriptionPlanNotAllowed()

            return await self.update_product(
                session,
                subscription,
                product_id=updates.product_id,
            )

        if isinstance(updates, CustomerSubscriptionUpdateSeats):
            if not organization.customer_portal_subscription_update_seats:
                raise UpdateSubscriptionSeatsNotAllowed()

            await subscription_service.validate_seats_change(
                session, subscription, seats=updates.seats
            )
            if updates.seats > (subscription.seats or 1):
                await self._require_payment_method_unless_trial(
                    session, subscription, "adding seats to"
                )

            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                return await subscription_service.update_seats(
                    session,
                    ctx,
                    subscription,
                    seats=updates.seats,
                )

        if isinstance(updates, CustomerSubscriptionUpdateUnits):
            if not organization.customer_portal_subscription_update_units:
                raise UpdateSubscriptionUnitsNotAllowed()

            await subscription_service.validate_units_change(
                session, subscription, units=updates.units
            )
            if updates.units > (subscription.units or 1):
                await self._require_payment_method_unless_trial(
                    session, subscription, "adding units to"
                )

            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                return await subscription_service.update_units(
                    session,
                    ctx,
                    subscription,
                    units=updates.units,
                )

        if isinstance(updates, CustomerSubscriptionUpdateClear):
            if (
                subscription.pending_update is not None
                and subscription.pending_update.catalog_migration_id is not None
            ):
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "pending_update"),
                            "msg": (
                                "This change moves the subscription to the latest "
                                "version of its product and can't be cancelled."
                            ),
                            "input": None,
                        }
                    ]
                )

            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                return await subscription_service.clear_pending_update(
                    session, ctx, subscription
                )

        if isinstance(updates, CustomerSubscriptionPause):
            if not organization.customer_portal_subscription_pause:
                raise PauseResumeNotAllowed()

            async with SubscriptionUpdateContext(
                session, subscription, subscription_service
            ) as ctx:
                if updates.pause_at_period_end:
                    return await subscription_service.pause(
                        session, ctx, subscription, resumes_at=updates.resumes_at
                    )
                return await subscription_service.cancel_scheduled_pause(
                    session, ctx, subscription
                )

        if isinstance(updates, CustomerSubscriptionResume):
            if not organization.customer_portal_subscription_pause:
                raise PauseResumeNotAllowed()

            return await self.resume(session, subscription)

        cancel = updates.cancel_at_period_end is True
        uncancel = updates.cancel_at_period_end is False
        if not (cancel or uncancel):
            return subscription

        if cancel:
            return await self.cancel(
                session,
                subscription,
                reason=updates.cancellation_reason,
                comment=updates.cancellation_comment,
            )

        return await self.uncancel(session, subscription)

    async def preview_change(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        change: CustomerSubscriptionChange,
    ) -> SubscriptionChangePreview:
        organization = subscription.product.organization
        if isinstance(change, CustomerSubscriptionChangeSeats):
            if not organization.customer_portal_subscription_update_seats:
                raise UpdateSubscriptionSeatsNotAllowed()
            return await subscription_service.calculate_change_preview(
                session,
                subscription,
                seats=change.seats,
            )

        if isinstance(change, CustomerSubscriptionChangeUnits):
            if not organization.customer_portal_subscription_update_units:
                raise UpdateSubscriptionUnitsNotAllowed()
            return await subscription_service.calculate_change_preview(
                session,
                subscription,
                units=change.units,
            )

        if not organization.customer_portal_subscription_update_plan:
            raise UpdateSubscriptionPlanNotAllowed()
        return await subscription_service.calculate_change_preview(
            session,
            subscription,
            product_id=change.product_id,
            allowed_visibilities=frozenset({Visibility.public}),
        )

    async def update_product(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        product_id: uuid.UUID,
    ) -> Subscription:
        allowed_visibilities = frozenset({Visibility.public})
        product, prices = await subscription_service.validate_product_change(
            session,
            subscription,
            product_id=product_id,
            allowed_visibilities=allowed_visibilities,
        )
        if not self._continues_trial_without_payment_setup(subscription, product):
            await self._require_payment_method(
                session, subscription, "changing the plan of", prices=prices
            )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            return await subscription_service.update_product(
                session,
                ctx,
                subscription,
                product_id=product_id,
                allowed_visibilities=allowed_visibilities,
            )

    async def resume(
        self,
        session: AsyncSession,
        subscription: Subscription,
    ) -> Subscription:
        if (
            subscription.can_resume()
            and subscription.organization.can_renew_subscriptions
        ):
            await self._require_payment_method(session, subscription, "resuming")

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            return await subscription_service.resume(session, ctx, subscription)

    async def uncancel(
        self,
        session: AsyncSession,
        subscription: Subscription,
    ) -> Subscription:
        if subscription.can_uncancel():
            await self._require_payment_method(session, subscription, "uncancelling")

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            return await subscription_service.uncancel(
                session,
                ctx,
                subscription,
            )

    async def cancel(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        reason: CustomerCancellationReason | None = None,
        comment: str | None = None,
    ) -> Subscription:
        async with SubscriptionUpdateContext(
            session, subscription, subscription_service, customer_initiated=True
        ) as ctx:
            return await subscription_service.cancel(
                session,
                ctx,
                subscription,
                customer_reason=reason,
                customer_comment=comment,
            )

    async def revoke(
        self,
        session: AsyncSession,
        subscription: Subscription,
        *,
        reason: CustomerCancellationReason | None = None,
        comment: str | None = None,
    ) -> Subscription:
        if not subscription.can_cancel(True):
            raise AlreadyCanceledSubscription(subscription)

        preview = await subscription_service.calculate_cancel_preview(
            session, subscription
        )
        if not preview.stops_collection:
            raise RevokeNotAllowed()

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service, customer_initiated=True
        ) as ctx:
            return await subscription_service.revoke(
                session,
                ctx,
                subscription,
                customer_reason=reason,
                customer_comment=comment,
            )

    def _continues_trial_without_payment_setup(
        self, subscription: Subscription, product: Product
    ) -> bool:
        return (
            subscription.status == SubscriptionStatus.trialing
            and not product.trial_payment_setup_required
            and subscription_service.resolve_trial_end(subscription, product)
            is not None
        )

    async def _require_payment_method_unless_trial(
        self, session: AsyncSession, subscription: Subscription, action: str
    ) -> None:
        if self._continues_trial_without_payment_setup(
            subscription, subscription.product
        ):
            return
        await self._require_payment_method(session, subscription, action)

    async def _require_payment_method(
        self,
        session: AsyncSession,
        subscription: Subscription,
        action: str,
        *,
        prices: Iterable[ProductPrice] | None = None,
    ) -> None:
        if prices is None:
            prices = subscription.prices
        if all(price.is_free for price in prices):
            return

        if subscription.payment_method_id is not None:
            return

        if not await subscription_service.can_use_customer_payment_method(
            session, subscription
        ):
            raise PaymentMethodRequired(action)

        payment_method = await payment_method_service.get_customer_payment_method(
            session, subscription.customer
        )
        if payment_method is None:
            raise PaymentMethodRequired(action)

    def _get_readable_subscription_statement(
        self, auth_subject: AuthSubject[Customer | Member]
    ) -> Select[Subscription]:
        return select(Subscription).where(
            ~Subscription.is_deleted,
            Subscription.customer_id == get_customer_id(auth_subject),
        )


customer_subscription = CustomerSubscriptionService(Subscription)
