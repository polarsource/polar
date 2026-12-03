from fastapi import Depends

from polar.customer_portal.schemas.order import CustomerOrderPaySharedPaymentToken
from polar.customer_portal.service.order import customer_order as customer_order_service
from polar.exceptions import ResourceNotFound
from polar.kit.versioning import version
from polar.openapi import APITag, destructive
from polar.order.schemas import OrderID
from polar.order.service import (
    ManualRetryLimitExceeded,
    OrderNotEligibleForRetry,
    PaymentAlreadyInProgress,
    PaymentError,
)
from polar.postgres import AsyncSession, get_db_session
from polar.routing import APIRouter
from polar.version import V2027_01

from .schemas import SharedPaymentTokenOrder, SharedPaymentTokenOrderPay
from .service import InvalidSharedPaymentTokenProof
from .service import shared_payment_token as shared_payment_token_service

router = APIRouter(
    prefix="/shared-payment-tokens", tags=["shared_payment_tokens", APITag.public]
)


@router.post(
    "/orders/{id}/pay",
    status_code=202,
    summary="Pay Order with a Shared Payment Token",
    response_model=SharedPaymentTokenOrder,
    responses={
        401: {
            "description": "The proof is invalid.",
            "model": InvalidSharedPaymentTokenProof.schema(),
        },
        402: {"description": "Payment failed.", "model": PaymentError.schema()},
        404: {
            "description": "Order not found, or not paid by a token with a public key.",
            "model": ResourceNotFound.schema(),
        },
        409: {
            "description": "Order is not eligible for retry or payment is already in progress.",
            "model": OrderNotEligibleForRetry.schema()
            | PaymentAlreadyInProgress.schema(),
        },
        429: {
            "description": "Manual retry limit exceeded.",
            "model": ManualRetryLimitExceeded.schema(),
        },
    },
    openapi_extra=destructive(),
)
@version(starting_from=V2027_01)
async def pay_order(
    id: OrderID,
    order_pay: SharedPaymentTokenOrderPay,
    session: AsyncSession = Depends(get_db_session),
) -> SharedPaymentTokenOrder:
    """
    Replace the shared payment token of a subscription by paying its order
    with a new one. The agent proves it issued the current token.
    """
    order = await shared_payment_token_service.get_order_by_proof(
        session, id, order_pay
    )
    order = await customer_order_service.pay(
        session,
        order,
        CustomerOrderPaySharedPaymentToken(
            shared_payment_token_id=order_pay.shared_payment_token_id
        ),
    )
    # Not the whole metadata: it holds the Stripe client secret.
    metadata = order.payment_processor_metadata
    return SharedPaymentTokenOrder(
        id=order.id,
        status=order.status,
        intent_status=metadata.get("intent_status"),
        intent_next_action_type=metadata.get("intent_next_action_type"),
    )
