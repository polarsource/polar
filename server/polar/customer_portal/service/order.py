import uuid
from collections.abc import Sequence
from enum import StrEnum
from typing import Any, Literal

import stripe as stripe_lib
from sqlalchemy import UnaryExpression, asc, desc
from sqlalchemy.orm import contains_eager
from sqlalchemy.sql.elements import OrderByList

from polar.auth.models import AuthSubject, Customer, Member
from polar.customer.repository import CustomerRepository
from polar.discount.service import DiscountNotRedeemableError
from polar.discount.service import discount as discount_service
from polar.enums import PaymentProcessor
from polar.exceptions import (
    NotPermitted,
    PaymentNotReady,
    PolarRequestValidationError,
    ResourceNotFound,
    ValidationError,
)
from polar.integrations.stripe.service import stripe as stripe_service
from polar.integrations.stripe.utils import get_fingerprint
from polar.invoice.service import invoice as invoice_service
from polar.kit.db.postgres import AsyncSession
from polar.kit.pagination import PaginationParams
from polar.kit.sorting import Sorting
from polar.models import Order, PaymentRecoverySession, Product
from polar.models.order import OrderStatus
from polar.models.product import ProductBillingType
from polar.models.subscription import SubscriptionStatus
from polar.order.repository import OrderRepository
from polar.order.service import (
    InvalidSharedPaymentToken,
    InvoiceDoesNotExist,
    NotExistingPaymentMethod,
    OrderNotEligibleForRetry,
    PaymentAlreadyInProgress,
    PaymentError,
    ReceiptNotAllocated,
)
from polar.order.service import order as order_service
from polar.receipt.service import receipt as receipt_service
from polar.subscription.repository import SubscriptionRepository
from polar.tax.calculation.base import InvalidTaxIDError, TaxCalculationLogicalError
from polar.worker import enqueue_job

from ..repository.order import CustomerOrderRepository
from ..schemas.order import (
    CustomerOrderInvoice,
    CustomerOrderPay,
    CustomerOrderPayConfirmationToken,
    CustomerOrderPayPaymentMethod,
    CustomerOrderPaySharedPaymentToken,
    CustomerOrderPayWithoutCredentials,
    CustomerOrderReceipt,
    CustomerOrderUpdate,
)


class CustomerOrderSortProperty(StrEnum):
    created_at = "created_at"
    amount = "amount"
    net_amount = "net_amount"
    product = "product"
    subscription = "subscription"


class CustomerOrderService:
    async def list(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Customer | Member],
        *,
        product_id: Sequence[uuid.UUID] | None = None,
        product_billing_type: Sequence[ProductBillingType] | None = None,
        subscription_id: Sequence[uuid.UUID] | None = None,
        query: str | None = None,
        status: Sequence[OrderStatus] | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[CustomerOrderSortProperty]] = (
            (CustomerOrderSortProperty.created_at, True),
        ),
    ) -> tuple[Sequence[Order], int]:
        repository = CustomerOrderRepository.from_session(session)
        statement = (
            repository.get_readable_statement(auth_subject)
            .join(Order.product, isouter=True)
            .options(
                *repository.get_eager_options(
                    product_load=contains_eager(Order.product)
                )
            )
        )

        if product_id is not None:
            statement = statement.where(Order.product_id.in_(product_id))

        if product_billing_type is not None:
            statement = statement.where(Product.billing_type.in_(product_billing_type))

        if subscription_id is not None:
            statement = statement.where(Order.subscription_id.in_(subscription_id))

        if query is not None:
            statement = statement.where(Product.name.icontains(query, autoescape=True))

        if status is not None:
            statement = statement.where(Order.status.in_(status))

        order_by_clauses: list[OrderByList | UnaryExpression[Any]] = []
        for criterion, is_desc in sorting:
            clause_function = desc if is_desc else asc
            if criterion == CustomerOrderSortProperty.created_at:
                order_by_clauses.append(clause_function(Order.created_at))
            elif criterion in {
                CustomerOrderSortProperty.amount,
                CustomerOrderSortProperty.net_amount,
            }:
                order_by_clauses.append(clause_function(Order.net_amount))
            elif criterion == CustomerOrderSortProperty.product:
                order_by_clauses.append(clause_function(Product.name))
            elif criterion == CustomerOrderSortProperty.subscription:
                order_by_clauses.append(clause_function(Order.subscription_id))
        statement = statement.order_by(*order_by_clauses)

        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def get_by_id(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Customer | Member],
        id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Order | None:
        repository = CustomerOrderRepository.from_session(session)
        statement = (
            repository.get_readable_statement(auth_subject)
            .where(Order.id == id)
            .options(*repository.get_eager_options())
        )
        if for_update:
            statement = statement.with_for_update(of=Order)
        return await repository.get_one_or_none(statement)

    async def create(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Customer | Member],
        subscription_id: uuid.UUID,
    ) -> Order:
        repository = SubscriptionRepository.from_session(session)
        subscription = await repository.get_readable_by_id(
            auth_subject,
            subscription_id,
            options=repository.get_eager_options(),
            for_update=True,
        )
        if subscription is None:
            message = "Subscription not found."
        elif subscription.status != SubscriptionStatus.trial_ended:
            message = "This subscription's trial has not ended without converting."
        elif await OrderRepository.from_session(session).has_draft_for_subscription(
            subscription.id
        ):
            message = "A draft order already exists for this subscription."
        elif not subscription.can_reactivate_ended_trial():
            raise PaymentNotReady()
        else:
            return await order_service.create_subscription_reactivation_order(
                session, subscription
            )

        raise PolarRequestValidationError(
            [
                ValidationError(
                    type="value_error",
                    loc=("body", "subscription_id"),
                    msg=message,
                    input=subscription_id,
                )
            ]
        )

    async def update(
        self, session: AsyncSession, order: Order, order_update: CustomerOrderUpdate
    ) -> Order:
        return await order_service.update(session, order, order_update)

    async def recover_payment(
        self,
        session: AsyncSession,
        recovery: PaymentRecoverySession,
        order_id: uuid.UUID,
        order_pay: CustomerOrderPay | None = None,
    ) -> Order:
        result = await CustomerOrderRepository.from_session(
            session
        ).get_recoverable_order(recovery, order_id, for_update=order_pay is not None)
        if result is None:
            raise ResourceNotFound()
        order, current_token_id = result
        if order_pay is None:
            return order
        if (
            not isinstance(order_pay, CustomerOrderPaySharedPaymentToken)
            or order_pay.model_fields_set != {"shared_payment_token_id"}
            or order_pay.shared_payment_token_id == current_token_id
        ):
            raise NotPermitted(
                "Payment recovery requires only a replacement shared payment token."
            )
        if order.payment_lock_acquired_at is not None:
            raise PaymentAlreadyInProgress(order)
        return await self._submit_payment(session, order, order_pay)

    async def pay(
        self, session: AsyncSession, order: Order, order_pay: CustomerOrderPay
    ) -> Order:
        if not order.is_payable_by_customer:
            raise OrderNotEligibleForRetry(order)
        if order.status == OrderStatus.draft:
            if order.subscription is not None:
                is_payable = order.subscription.can_reactivate_ended_trial()
            else:
                is_payable = order.organization.can_accept_payments
            if not is_payable:
                raise PaymentNotReady()
        try:
            order = await order_service.update(
                session, order, order_pay, strict_tax=True
            )
        except InvalidTaxIDError as e:
            raise PolarRequestValidationError(
                [
                    ValidationError(
                        type="value_error",
                        loc=("body", "tax_id"),
                        msg=e.message,
                        input=None,
                    )
                ]
            ) from e
        except TaxCalculationLogicalError as e:
            raise PolarRequestValidationError(
                [
                    ValidationError(
                        type="value_error",
                        loc=("body", "billing_address"),
                        msg=e.message,  # pyright: ignore
                        input=order.billing_address,
                    )
                ]
            ) from e

        order = await self._submit_payment(session, order, order_pay)
        await CustomerRepository.from_session(session).update(
            order.customer,
            update_dict={
                "billing_name": order.billing_name,
                "billing_address": order.billing_address,
                "tax_id": order.tax_id,
            },
        )
        return order

    async def _submit_payment(
        self, session: AsyncSession, order: Order, order_pay: CustomerOrderPay
    ) -> Order:
        original_status = order.status
        is_payment_required = order.is_payment_required
        needs_intent = is_payment_required or order.is_payment_setup_required
        if needs_intent and order.billing_address is None:
            raise PolarRequestValidationError(
                [
                    ValidationError(
                        type="value_error",
                        loc=("body", "billing_address"),
                        msg="A billing address is required to calculate tax.",
                        input=order.billing_address,
                    )
                ]
            )

        async def get_payment_method_fingerprint() -> str | None:
            if not needs_intent:
                return None
            if isinstance(order_pay, CustomerOrderPayPaymentMethod):
                method = await order_service.get_on_session_payment_method(
                    session, order.customer_id, order_pay.payment_method_id
                )
                return method.fingerprint
            if isinstance(order_pay, CustomerOrderPayConfirmationToken):
                try:
                    token = await stripe_service.get_confirmation_token(
                        order_pay.confirmation_token_id
                    )
                except stripe_lib.StripeError:
                    return None
                return get_fingerprint(token.payment_method_preview)
            return None

        intent_type: Literal["payment", "setup"] = (
            "payment" if is_payment_required else "setup"
        )
        try:
            async with discount_service.redeem_order_discount(
                session,
                order,
                get_payment_method_fingerprint=get_payment_method_fingerprint,
            ):
                order.status = OrderStatus.pending
                if not needs_intent:
                    async with order_service.acquire_payment_lock(session, order):
                        enqueue_job("order.paid", order_id=order.id)
                elif isinstance(order_pay, CustomerOrderPayWithoutCredentials):
                    raise PolarRequestValidationError(
                        [
                            ValidationError(
                                type="missing",
                                loc=("body",),
                                msg="A payment method or confirmation token is required.",
                                input=order_pay.model_dump(exclude_unset=True),
                            )
                        ]
                    )
                elif isinstance(order_pay, CustomerOrderPayConfirmationToken):
                    order = await order_service.handle_on_session_payment(
                        session,
                        order,
                        confirmation_token_id=order_pay.confirmation_token_id,
                        payment_processor=PaymentProcessor.stripe,
                        intent_type=intent_type,
                        return_url=order_pay.return_url,
                    )
                elif isinstance(order_pay, CustomerOrderPaySharedPaymentToken):
                    order = await order_service.handle_on_session_payment(
                        session,
                        order,
                        shared_payment_token_id=order_pay.shared_payment_token_id,
                        intent_type=intent_type,
                    )
                else:
                    order = await order_service.handle_on_session_payment(
                        session,
                        order,
                        payment_method_id=order_pay.payment_method_id,
                        intent_type=intent_type,
                        return_url=order_pay.return_url,
                    )
        except DiscountNotRedeemableError as e:
            raise PolarRequestValidationError(
                [
                    ValidationError(
                        type="value_error",
                        loc=("body", "discount_code"),
                        msg="Discount is no longer redeemable.",
                        input=order.discount.code
                        if order.discount is not None
                        else None,
                    )
                ]
            ) from e
        except NotExistingPaymentMethod as e:
            order.status = original_status
            raise PolarRequestValidationError(
                [
                    ValidationError(
                        type="value_error",
                        loc=("body", "payment_method_id"),
                        msg=e.message,
                        input=e.payment_method_id,
                    )
                ]
            ) from e
        except InvalidSharedPaymentToken as e:
            order.status = original_status
            raise PolarRequestValidationError(
                [
                    ValidationError(
                        type="value_error",
                        loc=("body", "shared_payment_token_id"),
                        msg=e.message,
                        input=None,
                    )
                ]
            ) from e
        except PaymentError, PolarRequestValidationError:
            order.status = original_status
            raise

        return order

    async def trigger_invoice_generation(
        self, session: AsyncSession, order: Order
    ) -> None:
        return await order_service.trigger_invoice_generation(session, order)

    async def get_order_invoice(self, order: Order) -> CustomerOrderInvoice:
        if order.invoice_path is None:
            raise InvoiceDoesNotExist(order)

        url, _ = await invoice_service.get_order_invoice_url(order)
        return CustomerOrderInvoice(url=url)

    async def get_order_receipt(self, order: Order) -> CustomerOrderReceipt | None:
        if order.receipt_number is None:
            raise ReceiptNotAllocated(order)

        result = await receipt_service.get_pdf_url_or_status(order)
        if result is None:
            return None
        url, _ = result
        return CustomerOrderReceipt(url=url)


customer_order = CustomerOrderService()
