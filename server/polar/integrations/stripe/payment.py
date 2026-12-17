import uuid

import stripe as stripe_lib
import structlog

from polar.checkout.repository import CheckoutRepository
from polar.checkout.service import NotConfirmedCheckout
from polar.checkout.service import checkout as checkout_service
from polar.exceptions import PolarError
from polar.integrations.payment_retry_alert.service import (
    payment_retry_alert as payment_retry_alert_service,
)
from polar.integrations.stripe.service import (
    STRIPE_METADATA_PAYMENT_TRIGGER,
)
from polar.integrations.stripe.service import (
    stripe as stripe_service,
)
from polar.integrations.stripe.utils import get_expandable_id
from polar.logging import Logger
from polar.models import (
    Checkout,
    Order,
    Organization,
    Payment,
    PaymentMethod,
)
from polar.models.checkout import CheckoutStatus
from polar.models.payment import DUNNING_COUNTING_TRIGGERS, PaymentTrigger
from polar.order.repository import OrderRepository
from polar.order.service import order as order_service
from polar.organization.repository import OrganizationRepository
from polar.payment.service import payment as payment_service
from polar.payment_method.service import payment_method as payment_method_service
from polar.postgres import AsyncSession
from polar.subscription.service import subscription as subscription_service
from polar.worker import enqueue_job

log: Logger = structlog.get_logger()


class OrderDoesNotExist(PolarError):
    def __init__(self, order_id: str) -> None:
        self.order_id = order_id
        message = f"Order with id {order_id} does not exist."
        super().__init__(message)


class UnresolvedPaymentError(PolarError):
    def __init__(self, processor_id: str) -> None:
        self.processor_id = processor_id
        message = (
            f"Received a payment with id {processor_id} that can't be resolved to "
            "an organization."
        )
        super().__init__(message)


async def _resolve_organization(
    session: AsyncSession,
    object: stripe_lib.Charge | stripe_lib.PaymentIntent | stripe_lib.SetupIntent,
) -> Organization | None:
    if object.metadata is None:
        return None

    if (organization_id := getattr(object.metadata, "organization_id", None)) is None:
        log.warning(
            "Legacy payment resolution: no organization_id in metadata",
            object_id=object.id,
        )
        if checkout := await resolve_checkout(session, object):
            return checkout.organization
        if order := await resolve_order(session, object, checkout=None):
            return order.organization

    repository = OrganizationRepository.from_session(session)
    return await repository.get_by_id(
        uuid.UUID(organization_id), include_deleted=True, include_blocked=True
    )


async def resolve_organization(
    session: AsyncSession,
    object: stripe_lib.Charge | stripe_lib.PaymentIntent | stripe_lib.SetupIntent,
) -> Organization:
    organization = await _resolve_organization(session, object)
    if organization is None:
        raise UnresolvedPaymentError(object.id)
    return organization


async def resolve_checkout(
    session: AsyncSession,
    object: stripe_lib.Charge | stripe_lib.PaymentIntent | stripe_lib.SetupIntent,
) -> Checkout | None:
    if object.metadata is None:
        return None

    if (checkout_id := getattr(object.metadata, "checkout_id", None)) is None:
        return None

    repository = CheckoutRepository.from_session(session)
    checkout_uuid = uuid.UUID(checkout_id)
    # Lock before eager loading: after waiting on the lock, Postgres returns the
    # joined rows from the snapshot taken before the wait, so a customer created by
    # the concurrent confirmation would be missing.
    if await repository.get_by_id(checkout_uuid, for_update=True) is None:
        return None
    return await repository.get_by_id(
        checkout_uuid, options=repository.get_eager_options()
    )


async def resolve_order(
    session: AsyncSession,
    object: stripe_lib.Charge | stripe_lib.PaymentIntent | stripe_lib.SetupIntent,
    checkout: Checkout | None,
) -> Order | None:
    order_repository = OrderRepository.from_session(session)
    if (
        object.metadata is not None
        and (order_id := getattr(object.metadata, "order_id", None)) is not None
    ):
        order = await order_repository.get_by_id(
            uuid.UUID(order_id), options=order_repository.get_eager_options()
        )
        if order is None:
            payment_intent_id: str | None = None
            if object.OBJECT_NAME == "payment_intent":
                payment_intent_id = object.id
            elif object.OBJECT_NAME == "charge" and isinstance(
                object.payment_intent, str
            ):
                payment_intent_id = object.payment_intent
            if payment_intent_id is not None:
                updated_intent = await stripe_service.get_payment_intent(
                    payment_intent_id
                )
                if (
                    updated_intent.metadata
                    and getattr(
                        updated_intent.metadata, "polar_failed_sync_payment", None
                    )
                    == "true"
                ):
                    return None
            raise OrderDoesNotExist(order_id)
        return order

    if checkout is not None:
        return await order_repository.get_earliest_by_checkout_id(
            checkout.id, options=order_repository.get_eager_options()
        )

    return None


def _resolve_trigger(
    object: stripe_lib.Charge | stripe_lib.PaymentIntent | stripe_lib.SetupIntent,
) -> PaymentTrigger | None:
    if object.metadata is None:
        return None
    raw = getattr(object.metadata, STRIPE_METADATA_PAYMENT_TRIGGER, None)
    if raw is not None:
        try:
            return PaymentTrigger(raw)
        except ValueError:
            log.warning(
                "Unknown payment_trigger value in Stripe metadata",
                object_id=object.id,
                raw_trigger=raw,
            )
    if getattr(object.metadata, "checkout_id", None) is not None:
        return PaymentTrigger.purchase
    return None


async def handle_success(
    session: AsyncSession, object: stripe_lib.Charge | stripe_lib.SetupIntent
) -> None:
    organization = await resolve_organization(session, object)
    checkout = await resolve_checkout(session, object)
    order = await resolve_order(session, object, checkout)

    trigger = _resolve_trigger(object)

    payment: Payment | None = None
    if object.OBJECT_NAME == "charge":
        payment = await payment_service.upsert_from_stripe_charge(
            session, object, organization, checkout, order, trigger=trigger
        )
        payment_retry_alert_service.enqueue_outcome_report(
            object.metadata.to_dict() if object.metadata is not None else None, payment
        )

    if checkout is not None:
        if object.OBJECT_NAME == "setup_intent":
            checkout_intent_client_secret = checkout.payment_processor_metadata.get(
                "intent_client_secret"
            )
            if checkout.status == CheckoutStatus.expired or (
                checkout_intent_client_secret is not None
                and object.client_secret != checkout_intent_client_secret
            ):
                log.info(
                    "Skipping outdated checkout intent",
                    checkout_id=checkout.id,
                    intent_id=object.id,
                )
                return

        if checkout.status not in {CheckoutStatus.confirmed, CheckoutStatus.succeeded}:
            raise NotConfirmedCheckout(checkout)

        payment_method: PaymentMethod | None = None
        if checkout.should_save_payment_method:
            assert checkout.customer is not None
            payment_method = await payment_method_service.upsert_from_stripe_intent(
                session, object, checkout.customer
            )
            await session.flush()

        enqueue_job(
            "checkout.success",
            checkout_id=checkout.id,
            payment_id=payment.id if payment is not None else None,
            payment_method_id=payment_method.id if payment_method is not None else None,
        )

    if order is not None:
        if checkout is None and object.OBJECT_NAME == "setup_intent":
            payment_method = await payment_method_service.upsert_from_stripe_intent(
                session, object, order.customer
            )
            if order.subscription is not None:
                await subscription_service.update_payment_method_from_retry(
                    session, order.subscription, payment_method
                )
        enqueue_job(
            "order.paid",
            order_id=order.id,
            payment_id=payment.id if payment is not None else None,
        )


async def handle_failure(
    session: AsyncSession,
    object: stripe_lib.Charge | stripe_lib.PaymentIntent | stripe_lib.SetupIntent,
) -> None:
    organization = await resolve_organization(session, object)
    checkout = await resolve_checkout(session, object)
    order = await resolve_order(session, object, checkout)

    trigger = _resolve_trigger(object)

    payment: Payment | None = None
    intent_id: str | None = None
    if object.OBJECT_NAME == "charge":
        payment = await payment_service.upsert_from_stripe_charge(
            session, object, organization, checkout, order, trigger=trigger
        )
        intent_id = (
            get_expandable_id(object.payment_intent) if object.payment_intent else None
        )
    elif object.OBJECT_NAME == "payment_intent":
        payment = await payment_service.upsert_from_stripe_payment_intent(
            session, object, organization, checkout, order, trigger=trigger
        )
        intent_id = object.id
    elif object.OBJECT_NAME == "setup_intent":
        intent_id = object.id

    if payment is not None:
        payment_retry_alert_service.enqueue_outcome_report(
            object.metadata.to_dict() if object.metadata is not None else None, payment
        )

    if checkout is not None:
        current_intent_id = checkout.payment_processor_metadata.get("intent_id")
        if (
            current_intent_id is None
            or intent_id is None
            or current_intent_id == intent_id
        ):
            await checkout_service.handle_failure(session, checkout, payment=payment)

    if order is not None:
        # Only on-session customer retries persist the current intent on the order.
        if trigger == PaymentTrigger.retry_customer:
            await OrderRepository.from_session(session).refresh_for_payment_update(
                order
            )
            current_intent_id = order.payment_processor_metadata.get("intent_id")
            if (
                current_intent_id is not None
                and intent_id is not None
                and current_intent_id != intent_id
            ):
                return

        # Failures from triggers that don't count toward the dunning ceiling
        # also shouldn't progress the dunning state machine — otherwise a
        # one-shot recovery attempt (manual portal retry, post-card-update
        # retry) could push the next scheduled retry around without ever
        # being recorded as a real attempt. A NULL trigger (legacy / unknown
        # call site) is treated as countable, so it follows the normal flow.
        skip_dunning = trigger is not None and trigger not in DUNNING_COUNTING_TRIGGERS
        await order_service.handle_payment_failure(
            session, order, skip_dunning=skip_dunning
        )


__all__ = [
    "handle_failure",
    "handle_success",
    "resolve_checkout",
    "resolve_order",
]
