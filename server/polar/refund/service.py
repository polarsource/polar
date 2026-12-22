import uuid
from collections.abc import Sequence
from datetime import timedelta
from typing import Any, Literal
from uuid import UUID

import stripe as stripe_lib
import structlog
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from polar.auth.models import AuthSubject
from polar.auth.permission import OrganizationPermission
from polar.authz.service import assert_resource_permission, get_accessible_org_ids
from polar.benefit.grant.service import benefit_grant as benefit_grant_service
from polar.customer_seat.service import seat_service as customer_seat_service
from polar.dispute.repository import DisputeRepository
from polar.enums import PaymentProcessor
from polar.event.service import event as event_service
from polar.event.system import OrderRefundedMetadata, SystemEvent, build_system_event
from polar.exceptions import PolarError, PolarRequestValidationError, ResourceNotFound
from polar.integrations.stripe.service import stripe as stripe_service
from polar.integrations.stripe.utils import get_expandable_id
from polar.kit.db.postgres import AsyncSession
from polar.kit.pagination import PaginationParams
from polar.kit.sorting import Sorting
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.models import (
    Customer,
    Dispute,
    Order,
    Organization,
    Payment,
    Platform,
    User,
)
from polar.models.dispute import DisputeAlertProcessor
from polar.models.order import RefundAmountTooHigh
from polar.models.refund import Refund, RefundFailureReason, RefundReason, RefundStatus
from polar.models.webhook_endpoint import WebhookEventType
from polar.order.repository import OrderRepository
from polar.order.service import order as order_service
from polar.payment.repository import PaymentRepository
from polar.tax.calculation import tax_calculation as tax_calculation_service
from polar.tax.calculation.base import AlreadyRevertedError
from polar.transaction.repository import PaymentTransactionRepository
from polar.transaction.service.refund import (
    RefundTransactionAlreadyExistsError,
    RefundTransactionDoesNotExistError,
)
from polar.transaction.service.refund import (
    refund_transaction as refund_transaction_service,
)
from polar.wallet.service import wallet as wallet_service
from polar.webhook.service import webhook as webhook_service
from polar.worker import enqueue_job

from .repository import RefundRepository
from .schemas import RefundCreate
from .sorting import RefundSortProperty

log: Logger = structlog.get_logger()

PENDING_CREATION_DELAY = timedelta(minutes=10)


class RefundError(PolarError): ...


class RefundUnknownPayment(ResourceNotFound):
    def __init__(
        self, id: str | UUID, payment_type: Literal["charge", "order", "pledge"]
    ) -> None:
        self.id = id
        message = f"Refund issued for unknown {payment_type}: {id}"
        super().__init__(message, 404)


class RefundPaymentTransactionNotFound(ResourceNotFound):
    def __init__(self, payment_id: UUID) -> None:
        self.payment_id = payment_id
        message = f"Payment transaction not found for payment: {payment_id}"
        super().__init__(message, 404)


class RefundedAlready(RefundError):
    def __init__(self, order: Order) -> None:
        self.order = order
        message = f"Order is already fully refunded: {order.id}"
        super().__init__(message, 403)


class RefundDisputedPayment(RefundError):
    def __init__(self, order: Order) -> None:
        self.order = order
        message = f"Refund cannot be issued for order with disputed payment: {order.id}"
        super().__init__(message, 403)


class RefundPaymentAlreadyRefundedByStripe(RefundError):
    def __init__(self) -> None:
        message = "Stripe already refunded this payment at its own expense."
        super().__init__(message, 409)


class RefundPendingCreation(RefundError):
    def __init__(self, refund_id: UUID) -> None:
        self.refund_id = refund_id
        message = f"Refund is pending creation: {refund_id}"
        super().__init__(message, 409)


class RevokeSubscriptionBenefitsProhibited(RefundError):
    def __init__(self) -> None:
        message = "Subscription benefits can only be revoked upon cancellation"
        super().__init__(message, 400)


class RefundsBlocked(RefundError):
    def __init__(self, order: Order) -> None:
        self.order = order
        message = f"Refunds are blocked for order: {order.id}"
        super().__init__(message, 403)


class MissingRelatedDispute(RefundError):
    def __init__(self, id: str, related_dispute_id: str) -> None:
        self.id = id
        self.related_dispute_id = related_dispute_id
        message = f"Refund {id} is missing related dispute {related_dispute_id}"
        super().__init__(message)


class RefundService:
    async def list(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        id: Sequence[UUID] | None = None,
        organization_id: Sequence[UUID] | None = None,
        order_id: Sequence[UUID] | None = None,
        subscription_id: Sequence[UUID] | None = None,
        customer_id: Sequence[UUID] | None = None,
        external_customer_id: Sequence[str] | None = None,
        succeeded: bool | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[RefundSortProperty]] = (
            (RefundSortProperty.created_at, True),
        ),
    ) -> tuple[Sequence[Refund], int]:
        repository = RefundRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.sales_read
        )
        statement = repository.get_statement_by_org_ids(org_ids)

        if id is not None:
            statement = statement.where(Refund.id.in_(id))

        if organization_id is not None:
            statement = statement.where(Refund.organization_id.in_(organization_id))

        if order_id is not None:
            statement = statement.where(Refund.order_id.in_(order_id))

        if subscription_id is not None:
            statement = statement.where(Refund.subscription_id.in_(subscription_id))

        if customer_id is not None:
            statement = statement.where(Refund.customer_id.in_(customer_id))

        if external_customer_id is not None:
            statement = statement.join(Customer).where(
                Customer.external_id.in_(external_customer_id)
            )

        if succeeded is not None:
            if succeeded:
                statement = statement.where(Refund.status == RefundStatus.succeeded)
            else:
                statement = statement.where(Refund.status != RefundStatus.succeeded)

        statement = repository.apply_sorting(statement, sorting).options(
            *repository.get_eager_options()
        )

        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def user_create(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        create_schema: RefundCreate,
    ) -> Refund:
        order_repository = OrderRepository.from_session(session)
        order = await order_repository.get_one_or_none(
            order_repository.get_readable_statement(auth_subject)
            .where(Order.id == create_schema.order_id)
            .options(*order_repository.get_eager_options())
        )
        if not order:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "order_id"),
                        "msg": "Order not found",
                        "input": create_schema.order_id,
                    }
                ]
            )

        await assert_resource_permission(
            session, auth_subject, order, OrganizationPermission.sales_manage
        )

        try:
            return await self.create(
                session,
                order,
                amount=create_schema.amount,
                tax_amount=order.calculate_refunded_tax_from_subtotal(
                    create_schema.amount
                ),
                reason=create_schema.reason,
                comment=create_schema.comment,
                revoke_benefits=create_schema.revoke_benefits,
                metadata=create_schema.metadata,
            )
        except RefundAmountTooHigh as e:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "amount"),
                        "msg": "Refund amount exceeds refundable amount",
                        "input": create_schema.amount,
                    }
                ]
            ) from e

    async def create(
        self,
        session: AsyncSession,
        order: Order,
        *,
        amount: int,
        tax_amount: int,
        reason: RefundReason,
        comment: str | None = None,
        revoke_benefits: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> Refund:
        if order.refunds_blocked or not order.organization.can_refund:
            raise RefundsBlocked(order)

        if order.refunded and (
            amount != 0 or not 0 < tax_amount <= order.refundable_tax_amount
        ):
            raise RefundedAlready(order)

        is_subscription = order.subscription_id is not None
        if revoke_benefits and is_subscription:
            raise RevokeSubscriptionBenefitsProhibited()

        payment_repository = PaymentRepository.from_session(session)
        payment = await payment_repository.get_succeeded_by_order(order.id)
        if payment is None:
            raise RefundUnknownPayment(order.id, payment_type="order")

        payment_transaction_repository = PaymentTransactionRepository.from_session(
            session
        )
        payment_transaction = await payment_transaction_repository.get_by_payment_id(
            payment.id
        )
        if payment_transaction is None:
            raise RefundPaymentTransactionNotFound(payment.id)

        # Stable until a refund is recorded, so a retry after a rollback gets the
        # refund Stripe already created instead of a second one.
        repository = RefundRepository.from_session(session)
        refunds_count = len(await repository.get_all_by_order(order.id))
        refund_key = uuid.uuid5(order.id, f"{refunds_count}:{amount}:{tax_amount}")
        # The API schemas only accept version 4 IDs.
        refund_id = uuid.UUID(bytes=refund_key.bytes, version=4)

        refund = Refund(
            id=refund_id,
            status=RefundStatus.pending,
            reason=reason,
            comment=comment,
            revoke_benefits=revoke_benefits,
            user_metadata=metadata or {},
            amount=amount,
            tax_amount=tax_amount,
            currency=order.currency,
            payment=payment,
            order=order,
            subscription=order.subscription,
            organization=order.organization,
            customer=order.customer,
            pledge=None,
            dispute=None,
            processor=payment.processor,
        )

        if payment.processor == PaymentProcessor.stripe:
            stripe_metadata = {
                "refund_id": str(refund.id),
                "order_id": str(order.id),
                "charge_id": payment.processor_id,
                "refund_amount": str(amount),
                "refund_tax_amount": str(tax_amount),
                "reason": reason.value,
                "revoke_benefits": str(revoke_benefits).lower(),
            }
            try:
                stripe_refund = await stripe_service.create_refund(
                    charge_id=payment.processor_id,
                    amount=refund.total_amount,
                    reason=RefundReason.to_stripe(reason),
                    metadata=stripe_metadata,
                    idempotency_key=f"polar:refund:{refund.id}",
                )
            except stripe_lib.IdempotencyError as e:
                raise RefundPendingCreation(refund.id) from e
            except stripe_lib.InvalidRequestError as e:
                if e.code == "charge_already_refunded":
                    log.warning("refund.attempted_already_refunded", order_id=order.id)
                    raise RefundedAlready(order)
                elif e.code == "charge_disputed":
                    log.warning("refund.attempted_charge_disputed", order_id=order.id)
                    raise RefundDisputedPayment(order)
                elif e.code == "charge_not_refundable":
                    # Very specific case from Stripe where they "shadow" refund the payment.
                    # We apparently keep the money, and there is no way for us to know from
                    # the dashboard or the API if this payment has been refunded.
                    # So just catch the error with a proper error message.
                    raise RefundPaymentAlreadyRefundedByStripe() from e
                else:
                    raise e
            else:
                refund.apply_stripe(stripe_refund)

        else:
            raise NotImplementedError()

        try:
            async with session.begin_nested():
                refund = await repository.create(refund, flush=True)
        except IntegrityError:
            # A concurrent request got the same refund from Stripe and recorded it.
            existing_refund = await repository.get_by_processor_id(
                stripe_refund.id, options=repository.get_eager_options()
            )
            if existing_refund is None:
                raise
            return existing_refund

        await self._on_created(session, refund)

        return refund

    async def upsert_from_stripe(
        self, session: AsyncSession, stripe_refund: stripe_lib.Refund
    ) -> Refund:
        repository = RefundRepository.from_session(session)
        order_repository = OrderRepository.from_session(session)
        refund = await repository.get_by_processor_id(
            stripe_refund.id,
            options=repository.get_eager_options(
                order_options=order_repository.get_eager_options()
            ),
        )

        if refund is not None:
            return await self.update_from_stripe(session, refund, stripe_refund)

        # Past this delay, the request that created the refund has rolled back.
        is_recent = (
            stripe_refund.created > (utc_now() - PENDING_CREATION_DELAY).timestamp()
        )
        if (
            is_recent
            and stripe_refund.metadata
            and getattr(stripe_refund.metadata, "refund_id", None)
        ):
            raise RefundPendingCreation(uuid.UUID(stripe_refund.metadata["refund_id"]))

        return await self.create_from_stripe(session, stripe_refund)

    async def create_from_stripe(
        self,
        session: AsyncSession,
        stripe_refund: stripe_lib.Refund,
    ) -> Refund:
        repository = RefundRepository.from_session(session)
        order, payment = await self._get_resources(session, stripe_refund)

        refund = Refund.from_stripe(stripe_refund, order, payment)
        if stripe_refund.metadata and (
            refund_id := getattr(stripe_refund.metadata, "refund_id", None)
        ):
            refund.id = uuid.UUID(refund_id)
            if reason := getattr(stripe_refund.metadata, "reason", None):
                refund.reason = RefundReason(reason)
            refund.amount = int(stripe_refund.metadata["refund_amount"])
            refund.tax_amount = int(stripe_refund.metadata["refund_tax_amount"])
            refund.revoke_benefits = (
                getattr(stripe_refund.metadata, "revoke_benefits", None) == "true"
            )

        # Check if there are disputes to link
        dispute_repository = DisputeRepository.from_session(session)
        dispute: Dispute | None = None
        if stripe_refund.metadata and (
            alert_id := getattr(stripe_refund.metadata, "cbs_related_alert_id", None)
        ):
            dispute = await dispute_repository.get_by_alert_processor_id(
                DisputeAlertProcessor.chargeback_stop, alert_id
            )
            # Dispute is missing, raise error, the task will be retried later
            if dispute is None:
                raise MissingRelatedDispute(stripe_refund.id, alert_id)

            refund.dispute = dispute
            refund.reason = RefundReason.dispute_prevention
            refund.revoke_benefits = True

        refund = await repository.create(refund, flush=True)

        await self._on_created(session, refund)

        return refund

    async def update_from_stripe(
        self,
        session: AsyncSession,
        refund: Refund,
        stripe_refund: stripe_lib.Refund,
    ) -> Refund:
        repository = RefundRepository.from_session(session)
        had_succeeded = refund.succeeded
        status = (
            RefundStatus(stripe_refund.status)
            if stripe_refund.status
            else refund.status
        )

        # Reference: https://docs.stripe.com/refunds#see-also
        # Only `metadata` and `destination_details` should update according to
        # docs, but a pending refund can surely become `succeeded`, `canceled` or `failed`
        refund = await repository.update(
            refund,
            update_dict={
                "failure_reason": RefundFailureReason.from_stripe(
                    getattr(stripe_refund, "failure_reason", None)
                ),
                "destination_details": Refund.destination_details_from_stripe(
                    stripe_refund
                ),
                "processor_receipt_number": stripe_refund.receipt_number,
            },
        )
        if status in (RefundStatus.canceled, RefundStatus.failed) and had_succeeded:
            return await self.revert(session, refund.id, status=status)

        refund.status = status
        await self._on_updated(session, refund)

        transitioned_to_succeeded = refund.succeeded and not had_succeeded
        if transitioned_to_succeeded:
            await self._on_succeeded(session, refund)

        return refund

    async def revert(
        self,
        session: AsyncSession,
        refund_id: UUID,
        *,
        status: Literal[
            RefundStatus.canceled, RefundStatus.failed
        ] = RefundStatus.canceled,
    ) -> Refund:
        """Reverse a succeeded refund in Polar without issuing a processor refund."""
        repository = RefundRepository.from_session(session)
        refund = await repository.get_for_reversal(
            refund_id,
            options=repository.get_eager_options(
                order_options=OrderRepository.from_session(session).get_eager_options()
            ),
        )
        if status not in (RefundStatus.failed, RefundStatus.canceled):
            raise ValueError("A reversed refund must be failed or canceled")
        if refund.status in (RefundStatus.failed, RefundStatus.canceled):
            return refund
        if not refund.succeeded:
            raise RefundError("Only a succeeded refund can be reversed", 409)

        refund.status = status
        await self._on_updated(session, refund)
        try:
            await refund_transaction_service.revert(session, refund)
        except RefundTransactionDoesNotExistError:
            pass

        order = refund.order
        if order is not None:
            await session.refresh(
                order, ["refunded_amount", "refunded_tax_amount"], with_for_update=True
            )
            await order_service.update_refunds(
                session,
                order,
                refunded_amount=-refund.amount,
                refunded_tax_amount=-refund.tax_amount,
            )
            if refund.tax_transaction_processor_id:
                assert order.tax_processor is not None
                if await tax_calculation_service.reinstate(
                    order.tax_processor, refund.tax_transaction_processor_id
                ):
                    refund.tax_transaction_processor_id = None

        return refund

    async def create_from_dispute(
        self,
        session: AsyncSession,
        dispute: Dispute,
        processor_balance_transaction_id: str,
    ) -> Refund:
        repository = RefundRepository.from_session(session)

        assert dispute.payment_processor is not None
        assert dispute.payment_processor_id is not None

        order_repository = OrderRepository.from_session(session)
        order = await order_repository.get_by_id(
            dispute.order_id, options=order_repository.get_eager_options()
        )
        assert order is not None
        payment_repository = PaymentRepository.from_session(session)
        payment = await payment_repository.get_by_id(dispute.payment_id)
        assert payment is not None

        refund = await repository.create(
            Refund(
                status=RefundStatus.succeeded,
                reason=RefundReason.dispute_prevention,
                amount=dispute.amount,
                tax_amount=dispute.tax_amount,
                currency=dispute.currency,
                failure_reason=None,
                payment=payment,
                order=order,
                subscription=None,
                customer=order.customer,
                organization=order.organization,
                pledge=None,
                dispute=dispute,
                processor=dispute.payment_processor,
                processor_id=dispute.payment_processor_id,
                processor_receipt_number=None,
                processor_reason="other",
                processor_balance_transaction_id=processor_balance_transaction_id,
                revoke_benefits=True,
            ),
            flush=True,
        )

        await self._on_created(session, refund)

        return refund

    async def _on_created(self, session: AsyncSession, refund: Refund) -> None:
        order = refund.order
        customer = refund.customer
        organization = refund.organization
        assert order is not None
        assert customer is not None
        assert organization is not None

        await webhook_service.send(
            session, organization, WebhookEventType.refund_created, refund
        )

        if refund.succeeded:
            await self._on_succeeded(session, refund)

        if refund.revoke_benefits and order.seats is not None:
            await customer_seat_service.revoke_all_seats_for_order(session, order)
        elif refund.revoke_benefits and order.product is not None:
            await benefit_grant_service.enqueue_benefits_grants(
                session,
                task="revoke",
                customer=customer,
                product=order.product,
                order=order,
            )

    async def _on_succeeded(
        self,
        session: AsyncSession,
        refund: Refund,
    ) -> None:
        if refund.reason == RefundReason.dispute_prevention:
            enqueue_job("refund.send_chargeback_prevention_notice", refund.id)

        try:
            await refund_transaction_service.create(session, refund=refund)
        except RefundTransactionAlreadyExistsError:
            pass

        order = refund.order
        if order is not None:
            await order_service.update_refunds(
                session,
                order,
                refunded_amount=refund.amount,
                refunded_tax_amount=refund.tax_amount,
            )

            # Revert the tax transaction in the tax processor ledger
            if (
                order.stripe_invoice_id is None  # Tax managed via Stripe Billing
                and order.tax_transaction_processor_id
                and order.tax_amount > 0
                and refund.tax_transaction_processor_id is None
            ):
                assert order.tax_processor is not None
                assert order.billing_address is not None
                assert order.product is not None
                refund_repository = RefundRepository.from_session(session)
                (
                    previous_reverted_tax_amount,
                    previous_reverted_amount,
                ) = await refund_repository.get_reverted_amounts(
                    order.id, exclude_refund_id=refund.id
                )
                try:
                    transaction_id = await tax_calculation_service.revert(
                        order.tax_processor,
                        order.tax_transaction_processor_id,
                        reference=str(refund.id),
                        address=order.billing_address,
                        tax_code=order.product.tax_code,
                        currency=order.currency,
                        total_amount=order.total_amount,
                        tax_amount=order.tax_amount,
                        reverted_amount=refund.total_amount,
                        reverted_tax_amount=refund.tax_amount,
                        previous_reverted_tax_amount=previous_reverted_tax_amount,
                        previous_reverted_amount=previous_reverted_amount,
                    )
                    refund.tax_transaction_processor_id = transaction_id
                    session.add(refund)
                # Case where we retry a failed refund:
                # the tax is already reverted, so we can ignore the error.
                except AlreadyRevertedError:
                    pass

            # Reduce positive customer balance
            customer_balance = await wallet_service.get_billing_wallet_balance(
                session, order.customer, order.currency, for_update=True
            )
            if customer_balance > 0:
                reduction_amount = min(
                    customer_balance, refund.amount + refund.tax_amount
                )
                await wallet_service.create_balance_transaction(
                    session,
                    order.customer,
                    -reduction_amount,
                    order.currency,
                    order=order,
                )

            await event_service.create_event(
                session,
                build_system_event(
                    SystemEvent.order_refunded,
                    customer=order.customer,
                    organization=order.organization,
                    metadata=OrderRefundedMetadata(
                        order_id=str(order.id),
                        refunded_amount=order.refunded_amount,
                        currency=order.currency,
                    ),
                ),
            )

            # Send order.refunded
            await webhook_service.send(
                session, order.organization, WebhookEventType.order_refunded, order
            )

            if order.receipt_number is not None:
                enqueue_job("receipt.render", order.id)

    async def _on_updated(self, session: AsyncSession, refund: Refund) -> None:
        if refund.organization is not None:
            await webhook_service.send(
                session, refund.organization, WebhookEventType.refund_updated, refund
            )

    async def _get_resources(
        self, session: AsyncSession, refund: stripe_lib.Refund
    ) -> tuple[Order, Payment]:
        if refund.charge is None:
            raise RefundUnknownPayment(refund.id, payment_type="charge")

        charge_id = get_expandable_id(refund.charge)

        payment_repository = PaymentRepository.from_session(session)
        order_repository = OrderRepository.from_session(session)
        payment = await payment_repository.get_by_processor_id(
            PaymentProcessor.stripe,
            charge_id,
            options=(
                joinedload(Payment.order).options(
                    *order_repository.get_eager_options()  # type: ignore
                ),
            ),
        )
        if payment is None:
            raise RefundUnknownPayment(charge_id, payment_type="charge")

        if payment.order is None:
            raise RefundUnknownPayment(payment.id, payment_type="order")

        return payment.order, payment


refund = RefundService()
