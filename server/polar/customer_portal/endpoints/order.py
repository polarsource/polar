from textwrap import dedent
from typing import Annotated

from fastapi import Depends, Query, Response

from polar.exceptions import PaymentNotReady, ResourceNotFound
from polar.kit.db.postgres import AsyncSession
from polar.kit.pagination import ListResource, PaginationParamsQuery
from polar.kit.sorting import Sorting, SortingGetter
from polar.kit.versioning import version
from polar.models import Order, PaymentRecoverySession
from polar.openapi import APITag, destructive
from polar.order.schemas import OrderID
from polar.order.service import (
    ManualRetryLimitExceeded,
    MissingInvoiceBillingDetails,
    OrderNotEligibleForInvoice,
    OrderNotEligibleForRetry,
    PaymentAlreadyInProgress,
    PaymentError,
)
from polar.postgres import get_db_session
from polar.routing import APIRouter
from polar.version import V2027_01

from .. import auth
from ..schemas.order import (
    CustomerOrder,
    CustomerOrderCreate,
    CustomerOrderInvoice,
    CustomerOrderPay,
    CustomerOrderReceipt,
    CustomerOrderUpdate,
    CustomerPortalOrderListParams,
    PaymentRecoveryOrder,
)
from ..service.order import CustomerOrderSortProperty
from ..service.order import customer_order as customer_order_service

router = APIRouter(prefix="/orders", tags=["orders", APITag.public])

GENERATE_INVOICE_MINTLIFY_CONTENT = dedent(
    """
    <Warning>
      Once the invoice is generated, it's permanent and cannot be modified.

      Make sure the billing details (name and address) are correct before generating the invoice. You can update them before generating the invoice by calling the [`PATCH /v1/customer-portal/orders/{id}`](/api-reference/customer_portal/update-order) endpoint.
    </Warning>

    <Note>
      After successfully calling this endpoint, you get a `202` response, meaning the generation of the invoice has been scheduled. It usually only takes a few seconds before you can retrieve the invoice using the [`GET /v1/customer-portal/orders/{id}/invoice`](/api-reference/customer_portal/get-order-invoice) endpoint.

      If you want a reliable notification when the invoice is ready, you can listen to the [`order.updated`](/api-reference/orderupdated) webhook and check the [`is_invoice_generated` field](/api-reference/orderupdated#schema-data-is-invoice-generated).
    </Note>
    """
).strip()

GET_INVOICE_MINTLIFY_CONTENT = dedent(
    """
    <Note>
      The invoice must be generated first before it can be retrieved. You should call the [`POST /v1/customer-portal/orders/{id}/invoice`](/api-reference/customer_portal/generate-order-invoice) endpoint to generate the invoice.

      If the invoice is not generated, you will receive a `404` error.
    </Note>
    """
).strip()

OrderNotFound = {"description": "Order not found.", "model": ResourceNotFound.schema()}

ListSorting = Annotated[
    list[Sorting[CustomerOrderSortProperty]],
    Depends(SortingGetter(CustomerOrderSortProperty, ["-created_at"])),
]


@router.get("/", summary="List Orders", response_model=ListResource[CustomerOrder])
async def list(
    filters: Annotated[CustomerPortalOrderListParams, Query()],
    auth_subject: auth.CustomerPortalUnionBillingRead,
    pagination: PaginationParamsQuery,
    sorting: ListSorting,
    session: AsyncSession = Depends(get_db_session),
) -> ListResource[CustomerOrder]:
    """List orders of the authenticated customer."""
    results, count = await customer_order_service.list(
        session,
        auth_subject,
        product_id=filters.product_id,
        product_billing_type=filters.product_billing_type,
        subscription_id=filters.subscription_id,
        query=filters.query,
        status=filters.status,
        pagination=pagination,
        sorting=sorting,
    )

    return ListResource.from_paginated_results(
        [CustomerOrder.model_validate(result) for result in results],
        count,
        pagination,
    )


@router.post(
    "/",
    status_code=201,
    summary="Create Order",
    response_model=CustomerOrder,
    responses={
        403: {
            "description": "The organization can't renew subscriptions.",
            "model": PaymentNotReady.schema(),
        },
    },
)
@version(starting_from=V2027_01)
async def create(
    order_create: CustomerOrderCreate,
    auth_subject: auth.CustomerPortalUnionBillingWrite,
    session: AsyncSession = Depends(get_db_session),
) -> Order:
    """Prepare a draft order for the first paid period of an ended trial."""
    return await customer_order_service.create(
        session, auth_subject, order_create.subscription_id
    )


@router.get(
    "/{id}",
    summary="Get Order",
    response_model=CustomerOrder,
    responses={404: OrderNotFound},
)
async def get(
    id: OrderID,
    auth_subject: auth.CustomerPortalUnionBillingRead,
    session: AsyncSession = Depends(get_db_session),
) -> Order:
    """Get an order by ID for the authenticated customer."""
    order = await customer_order_service.get_by_id(session, auth_subject, id)

    if order is None:
        raise ResourceNotFound()

    return order


@router.get(
    "/{id}",
    name="get",
    summary="Get Order",
    response_model=CustomerOrder | PaymentRecoveryOrder,
    responses={404: OrderNotFound},
)
@version(starting_from=V2027_01)
async def get_order(
    id: OrderID,
    auth_subject: auth.CustomerOrderRead,
    session: AsyncSession = Depends(get_db_session),
) -> Order | PaymentRecoveryOrder:
    """Get an order. Payment recovery tokens return only the amount, currency and payment status."""
    if isinstance(auth_subject, PaymentRecoverySession):
        recovery_order = await customer_order_service.recover_payment(
            session, auth_subject, id
        )
        return PaymentRecoveryOrder.from_order(recovery_order)
    return await get(id, auth_subject, session)


@router.patch(
    "/{id}",
    summary="Update Order",
    response_model=CustomerOrder,
    responses={404: OrderNotFound},
)
async def update(
    id: OrderID,
    order_update: CustomerOrderUpdate,
    auth_subject: auth.CustomerPortalUnionBillingWrite,
    session: AsyncSession = Depends(get_db_session),
) -> Order:
    """Update an order for the authenticated customer."""
    order = await customer_order_service.get_by_id(session, auth_subject, id)

    if order is None:
        raise ResourceNotFound()

    return await customer_order_service.update(session, order, order_update)


@router.patch(
    "/{id}/pay",
    status_code=202,
    summary="Pay Order",
    response_model=CustomerOrder | PaymentRecoveryOrder,
    responses={
        402: {"description": "Payment failed.", "model": PaymentError.schema()},
        403: {
            "description": "The organization can't accept this payment.",
            "model": PaymentNotReady.schema(),
        },
        404: OrderNotFound,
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
async def pay(
    id: OrderID,
    order_pay: CustomerOrderPay,
    auth_subject: auth.CustomerOrderPay,
    session: AsyncSession = Depends(get_db_session),
) -> Order | PaymentRecoveryOrder:
    """Submit payment for asynchronous settlement.

    A payment recovery token accepts only a replacement shared_payment_token_id
    and returns the same limited fields as the recovery order lookup.
    """
    if isinstance(auth_subject, PaymentRecoverySession):
        recovery_order = await customer_order_service.recover_payment(
            session, auth_subject, id, order_pay
        )
        return PaymentRecoveryOrder.from_order(recovery_order)

    order = await customer_order_service.get_by_id(
        session, auth_subject, id, for_update=True
    )
    if order is None:
        raise ResourceNotFound()

    return await customer_order_service.pay(session, order, order_pay)


@router.post(
    "/{id}/invoice",
    status_code=202,
    summary="Generate Order Invoice",
    responses={
        404: OrderNotFound,
        409: {
            "description": "Order is not eligible for invoice generation (invalid status).",
            "model": OrderNotEligibleForInvoice.schema(),
        },
        422: {
            "description": "Order is missing billing name or address.",
            "model": MissingInvoiceBillingDetails.schema(),
        },
    },
    openapi_extra={"x-mint": {"content": GENERATE_INVOICE_MINTLIFY_CONTENT}},
)
async def generate_invoice(
    id: OrderID,
    auth_subject: auth.CustomerPortalUnionBillingRead,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Trigger generation of an order's invoice."""
    order = await customer_order_service.get_by_id(session, auth_subject, id)

    if order is None:
        raise ResourceNotFound()

    await customer_order_service.trigger_invoice_generation(session, order)


@router.get(
    "/{id}/invoice",
    summary="Get Order Invoice",
    response_model=CustomerOrderInvoice,
    responses={404: OrderNotFound},
    openapi_extra={"x-mint": {"content": GET_INVOICE_MINTLIFY_CONTENT}},
)
async def invoice(
    id: OrderID,
    auth_subject: auth.CustomerPortalUnionBillingRead,
    session: AsyncSession = Depends(get_db_session),
) -> CustomerOrderInvoice:
    """Get an order's invoice data."""
    order = await customer_order_service.get_by_id(session, auth_subject, id)

    if order is None:
        raise ResourceNotFound()

    return await customer_order_service.get_order_invoice(order)


@router.get(
    "/{id}/receipt",
    summary="Get Order Receipt",
    response_model=CustomerOrderReceipt,
    responses={
        202: {"description": "Receipt generation in progress."},
        404: OrderNotFound,
    },
)
async def receipt(
    id: OrderID,
    auth_subject: auth.CustomerPortalUnionBillingRead,
    session: AsyncSession = Depends(get_db_session),
) -> Response | CustomerOrderReceipt:
    """Get a presigned URL to download an order's receipt PDF."""
    order = await customer_order_service.get_by_id(session, auth_subject, id)

    if order is None:
        raise ResourceNotFound()

    receipt = await customer_order_service.get_order_receipt(order)
    if receipt is None:
        return Response(status_code=202)

    return receipt
