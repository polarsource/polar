import uuid
from collections.abc import Generator
from decimal import Decimal
from typing import Annotated, Any

import pycountry
import structlog
from babel.numbers import format_percent
from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from polar_currency import format_currency, get_currency_decimal_factor
from pydantic import UUID4, BeforeValidator, ValidationError
from pydantic_core import PydanticCustomError
from sqlalchemy import func, or_, select, union
from sqlalchemy.orm import contains_eager, joinedload
from tagflow import attr, tag, text

from polar.backoffice.routing import BackofficeRouter
from polar.credit_note.repository import CreditNoteRepository
from polar.credit_note.service import credit_note as credit_note_service
from polar.customer.schemas.customer import CustomerUpdate
from polar.customer.service import customer as customer_service
from polar.dispute.repository import DisputeRepository
from polar.exceptions import PolarRequestValidationError
from polar.invoice.service import invoice as invoice_service
from polar.kit.address import AddressInput
from polar.kit.pagination import PaginationParamsQuery
from polar.kit.schemas import empty_str_to_none
from polar.models import Customer, Order, Organization, Product
from polar.models.dispute import DisputeStatus
from polar.models.order import OrderBillingReason, OrderStatus
from polar.models.payment import PaymentTrigger
from polar.models.refund import RefundReason, RefundStatus
from polar.order import sorting
from polar.order.repository import OrderRepository
from polar.order.service import order as order_service
from polar.payment.repository import PaymentRepository
from polar.postgres import (
    AsyncReadSession,
    AsyncSession,
    get_db_read_session,
    get_db_session,
)
from polar.refund.repository import RefundRepository
from polar.refund.service import refund as refund_service
from polar.support_case.repository import SupportCaseMessageRepository
from polar.tax.calculation.base import TaxabilityReason, round_tax_breakdown
from polar.worker import enqueue_job

from .. import formatters
from ..components import (
    alert,
    button,
    datatable,
    description_list,
    input,
    modal,
    section,
    waiting_on,
)
from ..components._button import Variant
from ..components._clipboard_button import clipboard_button
from ..layout import layout
from ..responses import HXRedirectResponse
from ..search import organization_ilike
from ..toast import add_toast
from .components import (
    disputes_datatable,
    order_status_badge,
    orders_datatable,
    payments_datatable,
    refunds_datatable,
)
from .forms import (
    TAX_REFUND_REASONS,
    VATRefundForm,
    build_refund_form_class,
)

router = BackofficeRouter()
logger = structlog.get_logger()


# Description List Items
class InvoicePDFItem(description_list.DescriptionListItem[Order]):
    def __init__(self, url: str | None):
        super().__init__("Invoice PDF")
        self.url = url

    def render(self, request: Request, item: Order) -> Generator[None] | None:
        with tag.div(classes="flex items-center gap-1"):
            if self.url is not None:
                with tag.a(href=self.url, classes="link flex flex-row gap-1"):
                    attr("target", "_blank")
                    attr("rel", "noopener noreferrer")
                    text("Download PDF")
                    with tag.div(classes="icon-external-link"):
                        pass
            else:
                with tag.span(classes="text-gray-500"):
                    text("Not generated")
        return None


class ReceiptPDFItem(description_list.DescriptionListItem[Order]):
    def __init__(self, url: str | None):
        super().__init__("Receipt PDF")
        self.url = url

    def render(self, request: Request, item: Order) -> Generator[None] | None:
        with tag.div(classes="flex items-center gap-1"):
            if self.url is not None:
                with tag.a(href=self.url, classes="link flex flex-row gap-1"):
                    attr("target", "_blank")
                    attr("rel", "noopener noreferrer")
                    text("Download PDF")
                    with tag.div(classes="icon-external-link"):
                        pass
            elif item.receipt_number is not None:
                with tag.span(classes="text-gray-500"):
                    text("Pending render")
            else:
                with tag.span(classes="text-gray-500"):
                    text("Not generated")
        return None


class BillingReasonItem(description_list.DescriptionListItem[Order]):
    def render(self, request: Request, item: Order) -> Generator[None] | None:
        text(_billing_reason_label(item.billing_reason))
        return None


def _billing_reason_label(billing_reason: str) -> str:
    return billing_reason.replace("_", " ").capitalize()


class CustomerItem(description_list.DescriptionListItem[Order]):
    def render(self, request: Request, item: Order) -> Generator[None] | None:
        customer = item.customer
        with tag.div(classes="flex items-center gap-1"):
            with tag.a(
                href=str(request.url_for("customers:get", id=customer.id)),
                classes="link break-all",
            ):
                text(customer.email or customer.name or str(customer.id))
            if customer.email:
                with clipboard_button(customer.email):
                    pass
        if customer.email and customer.name:
            with tag.div(classes="text-base-content/60"):
                text(customer.name)
        return None


def _render_actions(request: Request, order: Order) -> None:
    def modal_button(
        label: str,
        route: str,
        *,
        variant: Variant | None = None,
        outline: bool = False,
    ) -> None:
        with button(
            variant=variant,
            hx_get=str(request.url_for(route, id=order.id)),
            hx_target="#modal",
            outline=outline,
        ):
            text(label)

    if order.paid and not order.refunds_blocked and order.remaining_balance > 0:
        modal_button("Refund", "orders:refund", variant="warning")
    if order.status == OrderStatus.pending:
        modal_button("Retry Payment", "orders:retry_payment")
        modal_button("Void", "orders:void", variant="error")
    elif order.status == OrderStatus.void:
        modal_button("Unvoid", "orders:unvoid")
    if order.invoice_path is not None:
        modal_button("Regenerate Invoice", "orders:regenerate_invoice", outline=True)
    with tag.form(
        method="POST",
        action=str(
            request.url_for(
                "orders:unblock_refunds"
                if order.refunds_blocked
                else "orders:block_refunds",
                id=order.id,
            )
        ),
    ):
        with button(
            variant=None if order.refunds_blocked else "warning",
            type="submit",
            outline=True,
        ):
            text("Unblock Refunds" if order.refunds_blocked else "Block Refunds")


def _refunded_total(order: Order) -> int:
    return order.refunded_amount + order.refunded_tax_amount


def _render_invoice(order: Order) -> None:
    with section("Invoice"):
        # Billing Information (above table, left-aligned)
        if order.billing_name or order.billing_address:
            with tag.div(classes="text-sm text-base-content/70"):
                if order.billing_name:
                    with tag.div():
                        text(order.billing_name)
                if order.billing_address:
                    if order.billing_address.line1:
                        with tag.div():
                            text(order.billing_address.line1)
                    if order.billing_address.line2:
                        with tag.div():
                            text(order.billing_address.line2)
                    with tag.div():
                        address_parts = []
                        if order.billing_address.city:
                            address_parts.append(order.billing_address.city)
                        if order.billing_address.state:
                            address_parts.append(order.billing_address.state)
                        if order.billing_address.postal_code:
                            address_parts.append(order.billing_address.postal_code)
                        if address_parts:
                            text(", ".join(address_parts))
                    if order.billing_address.country:
                        with tag.div():
                            text(order.billing_address.country)

        with tag.div(classes="overflow-x-auto"):
            with tag.table(classes="table w-full"):
                with tag.thead():
                    with tag.tr():
                        with tag.th():
                            text("Description")
                        with tag.th(classes="text-right"):
                            text("Amount")
                with tag.tbody():
                    for item in order.items:
                        with tag.tr():
                            with tag.td():
                                text(item.label)
                            with tag.td(classes="text-right"):
                                text(formatters.currency(item.amount, order.currency))

                    # Financial summary rows
                    with tag.tr(classes="border-t-2"):
                        with tag.td(
                            classes="text-right font-semibold",
                        ):
                            text("Subtotal")
                        with tag.td(classes="text-right font-semibold"):
                            text(
                                formatters.currency(
                                    order.subtotal_amount,
                                    order.currency,
                                )
                            )

                    if order.discount_amount > 0:
                        with tag.tr():
                            with tag.td(classes="text-right"):
                                text("Discount")
                            with tag.td(classes="text-right"):
                                text(
                                    f"-{
                                        formatters.currency(
                                            order.discount_amount,
                                            order.currency,
                                        )
                                    }"
                                )

                    if order.tax_amount > 0:
                        for tax_item in round_tax_breakdown(
                            order.tax_breakdown or [],
                            order.tax_amount,
                        ):
                            with tag.tr():
                                with tag.td(
                                    classes="text-right",
                                ):
                                    label = tax_item["display_name"]

                                    if (
                                        tax_item["taxability_reason"]
                                        == TaxabilityReason.reverse_charge
                                    ):
                                        label += " (0% Reverse Charge)"
                                    else:
                                        if tax_item["country"]:
                                            country = pycountry.countries.get(
                                                alpha_2=tax_item["country"]
                                            )
                                            if country is not None:
                                                parts = [country.name]

                                                if tax_item["state"]:
                                                    state: Any = pycountry.subdivisions.get(
                                                        code=f"{tax_item['country']}-{tax_item['state']}"
                                                    )
                                                    if state is not None:
                                                        parts = [state.name] + parts

                                                if tax_item["subdivision"] is not None:
                                                    parts = [
                                                        tax_item["subdivision"]
                                                    ] + parts

                                                label += f" — {', '.join(parts)}"

                                        rate = tax_item.get("rate")
                                        if rate is not None:
                                            label += f" ({format_percent(rate, decimal_quantization=False)})"

                                    text(label)
                                with tag.td(classes="text-right"):
                                    text(
                                        formatters.currency(
                                            tax_item.get("amount", 0),
                                            order.currency,
                                        )
                                    )

                        # Show total tax row if multiple items
                        if order.tax_breakdown and len(order.tax_breakdown) > 1:
                            with tag.tr():
                                with tag.td(
                                    classes="text-right",
                                ):
                                    label = "Total tax"
                                    if order.tax_id:
                                        formatted_tax_id = formatters.tax_id(
                                            order.tax_id
                                        )
                                        label += f" • {formatted_tax_id}"
                                    text(label)
                                with tag.td(classes="text-right"):
                                    text(
                                        formatters.currency(
                                            order.tax_amount,
                                            order.currency,
                                        )
                                    )

                    with tag.tr(classes="border-t-2"):
                        with tag.td(
                            classes="text-right font-bold",
                        ):
                            text("Total")
                        with tag.td(classes="text-right font-bold"):
                            text(
                                formatters.currency(
                                    order.total_amount,
                                    order.currency,
                                )
                            )

                    if order.applied_balance_amount != 0:
                        with tag.tr():
                            with tag.td(classes="text-right"):
                                text("Applied balance")
                            with tag.td(classes="text-right"):
                                text(
                                    formatters.currency(
                                        order.applied_balance_amount,
                                        order.currency,
                                    )
                                )

                    if order.due_amount != order.total_amount:
                        with tag.tr():
                            with tag.td(
                                classes="text-right font-bold",
                            ):
                                text("To be paid")
                            with tag.td(classes="text-right font-bold"):
                                text(
                                    formatters.currency(
                                        order.due_amount,
                                        order.currency,
                                    )
                                )

                    if _refunded_total(order) > 0:
                        with tag.tr():
                            with tag.td(
                                classes="text-right text-error",
                            ):
                                text("Refunded Amount")
                            with tag.td(classes="text-right text-error"):
                                text(
                                    f"-{
                                        formatters.currency(
                                            _refunded_total(order),
                                            order.currency,
                                        )
                                    }"
                                )

                    if order.platform_fee_amount > 0:
                        with tag.tr():
                            with tag.td(classes="text-right"):
                                text("Platform Fee")
                            with tag.td(classes="text-right"):
                                text(
                                    formatters.currency(
                                        order.platform_fee_amount,
                                        order.platform_fee_currency or order.currency,
                                    )
                                )


@router.get("/", name="orders:list")
async def list(
    request: Request,
    pagination: PaginationParamsQuery,
    sorting: sorting.ListSorting,
    query: Annotated[str | None, BeforeValidator(empty_str_to_none), Query()] = None,
    organization: Annotated[
        str | None, BeforeValidator(empty_str_to_none), Query()
    ] = None,
    status: Annotated[
        OrderStatus | None, BeforeValidator(empty_str_to_none), Query()
    ] = None,
    billing_reason: Annotated[
        OrderBillingReason | None, BeforeValidator(empty_str_to_none), Query()
    ] = None,
    session: AsyncSession = Depends(get_db_read_session),
) -> None:
    repository = OrderRepository.from_session(session)
    statement = (
        repository.get_base_statement()
        .join(Customer, Order.customer_id == Customer.id)
        .join(Product, Order.product_id == Product.id, isouter=True)
        .join(Organization, Order.organization_id == Organization.id)
        .options(
            contains_eager(Order.customer),
            contains_eager(Order.organization),
            contains_eager(Order.product),
        )
    )

    if query is not None:
        try:
            parsed_uuid = uuid.UUID(query)
            statement = statement.where(
                or_(
                    Order.id == parsed_uuid,
                    Order.customer_id == parsed_uuid,
                )
            )
        except ValueError:
            ts_query_simple = func.websearch_to_tsquery("simple", query)
            ts_query_english = func.websearch_to_tsquery("english", query)
            statement = statement.where(
                Order.id.in_(
                    union(
                        select(Order.id).where(
                            Order.search_vector.op("@@")(ts_query_simple)
                        ),
                        select(Order.id).where(
                            Order.customer_id.in_(
                                select(Customer.id).where(
                                    Customer.search_vector.op("@@")(ts_query_simple)
                                )
                            )
                        ),
                        select(Order.id).where(
                            Order.product_id.in_(
                                select(Product.id).where(
                                    Product.search_vector.op("@@")(ts_query_english)
                                )
                            )
                        ),
                    )
                )
            )

    if organization is not None:
        try:
            parsed_org_uuid = uuid.UUID(organization)
            statement = statement.where(Organization.id == parsed_org_uuid)
        except ValueError:
            statement = statement.where(organization_ilike(f"%{organization}%"))

    if status is not None:
        statement = statement.where(Order.status == status)

    if billing_reason is not None:
        statement = statement.where(Order.billing_reason == billing_reason)

    statement = repository.apply_sorting(statement, sorting)

    items, has_more = await repository.paginate_has_more(
        statement, limit=pagination.limit, page=pagination.page
    )

    with layout(
        request,
        [
            ("Orders", str(request.url_for("orders:list"))),
        ],
        "orders:list",
    ):
        with tag.div(classes="flex flex-col gap-4"):
            with tag.h1(classes="text-4xl"):
                text("Orders")
            with tag.form(method="GET", classes="w-full flex flex-row gap-2"):
                with input.search(
                    "query",
                    query,
                    placeholder="Search by order/customer ID, email, product, invoice...",
                ):
                    pass
                with input.search(
                    "organization",
                    organization,
                    placeholder="Organization ID, name, or slug...",
                ):
                    pass
                with input.select(
                    [
                        ("All Statuses", ""),
                        ("Draft", OrderStatus.draft.value),
                        ("Pending", OrderStatus.pending.value),
                        ("Paid", OrderStatus.paid.value),
                        ("Refunded", OrderStatus.refunded.value),
                        (
                            "Partially Refunded",
                            OrderStatus.partially_refunded.value,
                        ),
                        ("Void", OrderStatus.void.value),
                    ],
                    status.value if status else "",
                    name="status",
                ):
                    pass
                with input.select(
                    [
                        ("All Billing Reasons", ""),
                        ("Purchase", OrderBillingReason.purchase.value),
                        (
                            "Subscription Create",
                            OrderBillingReason.subscription_create.value,
                        ),
                        (
                            "Subscription Cycle",
                            OrderBillingReason.subscription_cycle.value,
                        ),
                        (
                            "Meter Cycle",
                            OrderBillingReason.subscription_meter_cycle.value,
                        ),
                        (
                            "Subscription Update",
                            OrderBillingReason.subscription_update.value,
                        ),
                    ],
                    billing_reason.value if billing_reason else "",
                    name="billing_reason",
                ):
                    pass
                with button(type="submit"):
                    text("Filter")

            with orders_datatable(request, items, sorting=sorting):
                pass
            with datatable.pagination_has_more(
                request, pagination, len(items), has_more
            ):
                pass


@router.get("/{id}", name="orders:get")
async def get(
    request: Request,
    id: UUID4,
    session: AsyncSession = Depends(get_db_read_session),
) -> None:
    order_repository = OrderRepository.from_session(session)
    order = await order_repository.get_by_id(
        id,
        options=(
            joinedload(Order.customer),
            joinedload(Order.organization),
            joinedload(Order.product),
            joinedload(Order.discount),
            joinedload(Order.subscription),
        ),
    )

    if order is None:
        raise HTTPException(status_code=404)

    # Get invoice URL if it exists
    invoice_url: str | None = None
    if order.invoice_path is not None:
        try:
            invoice_url, _ = await invoice_service.get_order_invoice_url(order)
        except Exception:
            logger.exception("Failed to get order invoice URL", order_id=order.id)

    receipt_url: str | None = None
    if order.receipt_number is not None:
        try:
            receipt = await order_service.get_order_receipt(order)
            if receipt is not None:
                receipt_url = receipt.url
        except Exception:
            logger.exception("Failed to get order receipt", order_id=order.id)

    # Get all payments for this order
    payment_repository = PaymentRepository.from_session(session)
    payments = await payment_repository.get_all_by_order(order.id)
    refunds = await RefundRepository.from_session(session).get_all_by_order(order.id)
    disputes = await DisputeRepository.from_session(session).get_all_by_order(order.id)
    case_states = await SupportCaseMessageRepository.from_session(
        session
    ).get_open_and_awaiting_platform(
        [dispute.case_id for dispute in disputes if dispute.case_id is not None]
    )
    dispute_waiting_on = {
        dispute.id: waiting_on(*case_states[dispute.case_id], dispute.status)
        for dispute in disputes
        if dispute.case_id in case_states
    }
    retries_remaining = await order_service.get_dunning_retries_remaining(
        session, order
    )

    show_dunning = order.subscription is not None and (
        order.status == OrderStatus.pending or order.next_payment_attempt_at is not None
    )
    refunded_total = _refunded_total(order)

    with layout(
        request,
        [
            ("Orders", str(request.url_for("orders:list"))),
            (f"{order.id}", str(request.url)),
        ],
        "orders:get",
    ):
        with tag.div(classes="flex flex-col gap-8"):
            with tag.header(classes="flex flex-wrap items-start justify-between gap-6"):
                with tag.div(classes="flex flex-col gap-2 min-w-0"):
                    with tag.div(
                        classes="flex items-center gap-1 text-sm text-base-content/60"
                    ):
                        with tag.span():
                            text("Order")
                        with tag.span(classes="font-mono break-all"):
                            text(order.invoice_number or str(order.id))
                        with clipboard_button(order.invoice_number or str(order.id)):
                            pass
                    with tag.div(classes="flex flex-wrap items-center gap-3"):
                        with tag.div(classes="text-4xl font-semibold tabular-nums"):
                            text(
                                formatters.currency(order.total_amount, order.currency)
                            )
                        with order_status_badge(order.status):
                            pass
                        if any(
                            dispute.status in DisputeStatus.actual_statuses()
                            for dispute in disputes
                        ):
                            with tag.div(classes="badge badge-error"):
                                text("Disputed")
                        if order.refunds_blocked:
                            with tag.div(classes="badge badge-warning"):
                                text("Refunds Blocked")
                    if refunded_total > 0:
                        with tag.p(classes="text-sm text-base-content/60"):
                            text(
                                f"{formatters.currency(refunded_total, order.currency)}"
                                " refunded"
                            )
                with tag.div(classes="flex flex-wrap gap-2"):
                    _render_actions(request, order)

            if show_dunning:
                with alert("warning", soft=True):
                    with tag.div():
                        with tag.div(classes="font-medium"):
                            text(
                                "Next automatic retry "
                                f"{formatters.datetime(order.next_payment_attempt_at)} UTC"
                                if order.next_payment_attempt_at is not None
                                else "No automatic retry scheduled"
                            )
                        with tag.div(classes="text-sm"):
                            text(
                                f"Automatic retries remaining: {retries_remaining}. "
                                "Includes the next scheduled retry. "
                                "Manual retries do not count toward this limit."
                            )

            with tag.div(classes="border-y border-base-200 py-5"):
                with description_list.DescriptionGrid[Order](
                    CustomerItem("Customer"),
                    description_list.DescriptionListLinkItem[Order](
                        "product.name",
                        "Product",
                        href_getter=lambda r, i: (
                            str(r.url_for("products:get", id=i.product.id))
                            if i.product is not None
                            else None
                        ),
                    ),
                    description_list.DescriptionListLinkItem[Order](
                        "organization.name",
                        "Organization",
                        href_getter=lambda r, i: str(
                            r.url_for(
                                "organizations:detail",
                                organization_id=i.organization.id,
                            )
                        ),
                    ),
                    BillingReasonItem("Billing Reason"),
                    description_list.DescriptionListDateTimeItem(
                        "created_at", "Created"
                    ),
                    columns="grid-cols-2 md:grid-cols-3 xl:grid-cols-5",
                ).render(request, order):
                    pass

            if disputes:
                with section("Disputes"):
                    with disputes_datatable(request, disputes, dispute_waiting_on):
                        pass

            with tag.div(classes="grid grid-cols-1 xl:grid-cols-5 gap-x-12 gap-y-8"):
                with tag.div(classes="xl:col-span-3 min-w-0"):
                    if order.items:
                        _render_invoice(order)
                with tag.div(classes="xl:col-span-2 min-w-0"):
                    with section("Details"):
                        with description_list.DescriptionGrid[Order](
                            description_list.DescriptionListAttrItem(
                                "id", "Order ID", clipboard=True
                            ),
                            description_list.DescriptionListLinkItem[Order](
                                "subscription_id",
                                "Subscription",
                                href_getter=lambda r, i: str(
                                    r.url_for("subscriptions:get", id=i.subscription_id)
                                ),
                            ),
                            description_list.DescriptionListAttrItem(
                                "customer.id", "Customer ID", clipboard=True
                            ),
                            description_list.DescriptionListAttrItem(
                                "product.id", "Product ID", clipboard=True
                            ),
                            InvoicePDFItem(invoice_url),
                            description_list.DescriptionListLinkItem[Order](
                                "stripe_invoice_id",
                                "Stripe Invoice",
                                href_getter=lambda _, i: (
                                    f"https://dashboard.stripe.com/invoices/{i.stripe_invoice_id}"
                                ),
                                external=True,
                            ),
                            ReceiptPDFItem(receipt_url),
                            description_list.DescriptionListAttrItem(
                                "receipt_number", "Receipt Number"
                            ),
                            inline=True,
                        ).render(request, order):
                            pass

            with section("Payments"):
                if payments:
                    with payments_datatable(request, payments):
                        pass
                else:
                    with tag.p(classes="text-sm text-base-content/60"):
                        text("No payment attempts")
            if payments:
                with section("Refunds"):
                    if refunds:
                        with refunds_datatable(request, refunds):
                            pass
                    else:
                        with tag.p(classes="text-sm text-base-content/60"):
                            text("No refunds")


@router.api_route("/{id}/refund", name="orders:refund", methods=["GET", "POST"])
async def refund(
    request: Request,
    id: UUID4,
    reason: RefundReason = Query(default=RefundReason.customer_request),
    session: AsyncSession = Depends(get_db_session),
) -> Any:
    order_repository = OrderRepository.from_session(session)
    order = await order_repository.get_by_id(
        id,
        options=order_repository.get_eager_options(),
    )

    if order is None:
        raise HTTPException(status_code=404)

    # Check if order can be refunded
    if not order.paid:
        await add_toast(request, "This order has not been paid yet.", "error")
        return

    if order.refunds_blocked:
        await add_toast(request, "Refunds are blocked for this order.", "error")
        return

    if order.remaining_balance <= 0:
        await add_toast(request, "This order has already been fully refunded.", "error")
        return

    validation_error: ValidationError | None = None
    form_data = await request.form() if request.method == "POST" else None
    data: dict[str, Any] = (
        dict(form_data) if form_data is not None else dict(request.query_params)
    )
    try:
        reason = RefundReason(data.get("reason", reason))
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid refund reason") from None
    form_class = build_refund_form_class(request, reason)
    is_tax_refund = reason in TAX_REFUND_REASONS
    max_refundable = (
        order.refundable_tax_amount if is_tax_refund else order.refundable_amount
    )

    if request.method == "POST":
        try:
            assert form_data is not None
            form = form_class.model_validate_form(form_data)
            amount = int(form.amount * get_currency_decimal_factor(order.currency))
            if amount <= 0 or amount > max_refundable:
                raise ValueError(
                    "Refund amount must be positive and within the remaining balance."
                )
            async with session.begin_nested():
                if isinstance(form, VATRefundForm):
                    billing_address = (
                        order.customer.billing_address or order.billing_address
                    )
                    customer_update = CustomerUpdate(tax_id=form.tax_id)
                    if billing_address is not None:
                        customer_update.billing_address = AddressInput.model_validate(
                            billing_address.model_dump()
                        )
                    try:
                        await customer_service.update(
                            session, order.customer, customer_update
                        )
                    except PolarRequestValidationError as e:
                        raise ValidationError.from_exception_data(
                            form_class.__name__,
                            [
                                {
                                    "type": PydanticCustomError(
                                        error["type"], error["msg"]
                                    ),
                                    "loc": ("tax_id",),
                                    "input": form.tax_id,
                                }
                                for error in e.errors()
                            ],
                        ) from e
                await refund_service.create(
                    session,
                    order,
                    amount=0 if is_tax_refund else amount,
                    tax_amount=amount
                    if is_tax_refund
                    else order.calculate_refunded_tax_from_subtotal(amount),
                    reason=RefundReason(form.reason),
                    comment=form.comment,
                    revoke_benefits=False if is_tax_refund else form.revoke_benefits,
                )
            await add_toast(request, "Refund created successfully.", "success")
            return HXRedirectResponse(
                request, str(request.url_for("orders:get", id=id)), 303
            )
        except ValidationError as e:
            validation_error = e
        except Exception as e:
            await add_toast(request, f"Failed to create refund: {e}", "error")
            validation_error = None

    max_refundable_display = format_currency(max_refundable, order.currency)
    if request.method == "GET":
        data["reason"] = reason
        data["amount"] = Decimal(max_refundable) / get_currency_decimal_factor(
            order.currency
        )
        tax_id = order.customer.tax_id or order.tax_id
        data.setdefault("tax_id", tax_id[0] if tax_id else "")

    with modal("Refund order", open=True):
        with tag.div(classes="flex flex-col gap-4"):
            with tag.p():
                text(f"Maximum refundable amount: {max_refundable_display}")
            with form_class.render(
                data=data,
                hx_post=str(request.url_for("orders:refund", id=id)),
                hx_target="#modal",
                classes="flex flex-col",
                validation_error=validation_error,
            ):
                with tag.div(classes="modal-action"):
                    with tag.form(method="dialog"):
                        with button(ghost=True):
                            text("Cancel")
                    with button(type="submit", variant="primary"):
                        text("Submit")


@router.api_route(
    "/{id}/refunds/{refund_id}/credit-note",
    name="orders:credit_note",
    methods=["GET", "POST"],
)
async def create_credit_note(
    request: Request,
    id: UUID4,
    refund_id: UUID4,
    session: AsyncSession = Depends(get_db_session),
) -> Any:
    refund = await RefundRepository.from_session(session).get_by_id(refund_id)
    if refund is None or refund.order_id != id:
        raise HTTPException(status_code=404)
    if request.method == "POST":
        if refund.credit_note_id is not None:
            repository = CreditNoteRepository.from_session(session)
            credit_note = await repository.get_by_id(
                refund.credit_note_id, options=repository.get_eager_options()
            )
            if credit_note is None:
                raise HTTPException(status_code=404)
        else:
            credit_note = await credit_note_service.create_from_refund(session, refund)
        await credit_note_service.generate_pdf(session, credit_note)
        await add_toast(request, "Credit note generated.", "success")
        return HXRedirectResponse(
            request, str(request.url_for("orders:get", id=id)), 303
        )
    if refund.status != RefundStatus.succeeded:
        raise HTTPException(
            status_code=409, detail="Only succeeded refunds can be credited."
        )
    with modal("Generate credit note", open=True):
        with tag.p():
            text(
                f"Issue a credit note for {format_currency(refund.total_amount, refund.currency)}? This does not create another refund."
            )
        with tag.form(hx_post=str(request.url), hx_target="#modal"):
            with tag.div(classes="modal-action"):
                with button(type="submit", variant="primary"):
                    text("Generate")


@router.get(
    "/{id}/refunds/{refund_id}/credit-note/download", name="orders:credit_note_download"
)
async def download_credit_note(
    id: UUID4,
    refund_id: UUID4,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> RedirectResponse:
    refund = await RefundRepository.from_session(session).get_by_id(refund_id)
    if refund is None or refund.order_id != id or refund.credit_note_id is None:
        raise HTTPException(status_code=404)
    credit_note = await CreditNoteRepository.from_session(session).get_by_id(
        refund.credit_note_id
    )
    if credit_note is None:
        raise HTTPException(status_code=404)
    url, _ = await credit_note_service.get_pdf_url(credit_note)
    return RedirectResponse(url, status_code=303)


@router.post("/{id}/block-refunds", name="orders:block_refunds")
async def block_refunds(
    request: Request,
    id: UUID4,
    session: AsyncSession = Depends(get_db_session),
) -> Any:
    order_repository = OrderRepository.from_session(session)
    order = await order_repository.get_by_id(id)

    if order is None:
        raise HTTPException(status_code=404)

    if order.refunds_blocked:
        await add_toast(request, "Refunds are already blocked for this order.", "error")
        return HXRedirectResponse(
            request, str(request.url_for("orders:get", id=id)), 303
        )

    await order_service.set_refunds_blocked(session, order, blocked=True)
    await add_toast(request, "Refunds have been blocked for this order.", "success")
    return HXRedirectResponse(request, str(request.url_for("orders:get", id=id)), 303)


@router.post("/{id}/unblock-refunds", name="orders:unblock_refunds")
async def unblock_refunds(
    request: Request,
    id: UUID4,
    session: AsyncSession = Depends(get_db_session),
) -> Any:
    order_repository = OrderRepository.from_session(session)
    order = await order_repository.get_by_id(id)

    if order is None:
        raise HTTPException(status_code=404)

    if not order.refunds_blocked:
        await add_toast(request, "Refunds are not blocked for this order.", "error")
        return HXRedirectResponse(
            request, str(request.url_for("orders:get", id=id)), 303
        )

    await order_service.set_refunds_blocked(session, order, blocked=False)
    await add_toast(request, "Refunds have been unblocked for this order.", "success")
    return HXRedirectResponse(request, str(request.url_for("orders:get", id=id)), 303)


@router.api_route(
    "/{id}/retry-payment", name="orders:retry_payment", methods=["GET", "POST"]
)
async def retry_payment(
    request: Request,
    id: UUID4,
    session: AsyncSession = Depends(get_db_session),
) -> Any:
    order_repository = OrderRepository.from_session(session)
    order = await order_repository.get_by_id(
        id,
        options=order_repository.get_eager_options(),
    )

    if order is None:
        raise HTTPException(status_code=404)

    if order.status != OrderStatus.pending:
        await add_toast(request, "Only pending orders can be retried.", "error")
        return HXRedirectResponse(
            request, str(request.url_for("orders:get", id=id)), 303
        )

    subscription_payment_method_id = (
        order.subscription.payment_method_id if order.subscription else None
    )
    payment_method_id = (
        subscription_payment_method_id or order.customer.default_payment_method_id
    )

    if payment_method_id is None:
        await add_toast(request, "No payment method available for this order.", "error")
        return HXRedirectResponse(
            request, str(request.url_for("orders:get", id=id)), 303
        )

    if request.method == "POST":
        enqueue_job(
            "order.trigger_payment",
            order_id=order.id,
            payment_method_id=payment_method_id,
            payment_trigger=PaymentTrigger.retry_admin,
        )
        await add_toast(request, "Payment retry triggered.", "success")
        return HXRedirectResponse(
            request, str(request.url_for("orders:get", id=id)), 303
        )

    with modal("Retry payment", open=True):
        with tag.div(classes="flex flex-col gap-4"):
            with tag.p():
                text(
                    "Trigger a payment retry for this order? "
                    "Make sure the payment method has been added to "
                    "the Stripe Radar allow list if needed."
                )
            with tag.div(classes="modal-action"):
                with tag.form(method="dialog"):
                    with button(ghost=True):
                        text("Cancel")
                with button(
                    hx_post=str(request.url_for("orders:retry_payment", id=id)),
                    hx_target="#modal",
                    variant="primary",
                ):
                    text("Retry Payment")


@router.api_route("/{id}/void", name="orders:void", methods=["GET", "POST"])
async def void(
    request: Request,
    id: UUID4,
    session: AsyncSession = Depends(get_db_session),
) -> Any:
    order_repository = OrderRepository.from_session(session)
    order = await order_repository.get_by_id(
        id,
        options=order_repository.get_eager_options(),
    )

    if order is None:
        raise HTTPException(status_code=404)

    # Check if order can be voided
    if order.status != OrderStatus.pending:
        await add_toast(request, "Only pending orders can be voided.", "error")
        return HXRedirectResponse(
            request, str(request.url_for("orders:get", id=id)), 303
        )

    if request.method == "POST":
        try:
            await order_service.void(session, order)
            await add_toast(request, "Order voided successfully.", "success")
            return HXRedirectResponse(
                request, str(request.url_for("orders:get", id=id)), 303
            )
        except Exception as e:
            await add_toast(request, f"Failed to void order: {e}", "error")

    # Show confirmation modal
    with modal("Void order", open=True):
        with tag.div(classes="flex flex-col gap-4"):
            with tag.p():
                text(
                    "Are you sure you want to void this order? "
                    "Only Polar support can undo this action."
                )
            with tag.div(classes="modal-action"):
                with tag.form(method="dialog"):
                    with button(ghost=True):
                        text("Cancel")
                with button(
                    hx_post=str(request.url_for("orders:void", id=id)),
                    hx_target="#modal",
                    variant="error",
                ):
                    text("Void Order")


@router.api_route("/{id}/unvoid", name="orders:unvoid", methods=["GET", "POST"])
async def unvoid(
    request: Request,
    id: UUID4,
    session: AsyncSession = Depends(get_db_session),
) -> Any:
    order_repository = OrderRepository.from_session(session)
    if request.method == "POST":
        order = await order_repository.get_by_id(
            id,
            options=order_repository.get_eager_options(),
            for_update=True,
        )
    else:
        order = await order_repository.get_by_id(
            id,
            options=order_repository.get_eager_options(),
        )

    if order is None:
        raise HTTPException(status_code=404)

    if order.status != OrderStatus.void:
        await add_toast(request, "Only void orders can be unvoided.", "error")
        return HXRedirectResponse(
            request, str(request.url_for("orders:get", id=id)), 303
        )

    if request.method == "POST":
        try:
            await order_service.unvoid(session, order)
            await add_toast(request, "Order unvoided successfully.", "success")
            return HXRedirectResponse(
                request, str(request.url_for("orders:get", id=id)), 303
            )
        except Exception as e:
            await add_toast(request, f"Failed to unvoid order: {e}", "error")

    with modal("Unvoid order", open=True):
        with tag.div(classes="flex flex-col gap-4"):
            with tag.p():
                text(
                    "This will return the order to pending. It will not retry payment, "
                    "resume dunning, or change the linked subscription."
                )
            if order.subscription is not None:
                with tag.p(classes="text-warning"):
                    text(
                        f"Linked subscription status: {order.subscription.status.value}."
                    )
            with tag.div(classes="modal-action"):
                with tag.form(method="dialog"):
                    with button(ghost=True):
                        text("Cancel")
                with button(
                    hx_post=str(request.url_for("orders:unvoid", id=id)),
                    hx_target="#modal",
                    variant="primary",
                ):
                    text("Unvoid Order")


@router.api_route(
    "/{id}/regenerate-invoice",
    name="orders:regenerate_invoice",
    methods=["GET", "POST"],
)
async def regenerate_invoice(
    request: Request,
    id: UUID4,
    session: AsyncSession = Depends(get_db_session),
) -> Any:
    order_repository = OrderRepository.from_session(session)
    order = await order_repository.get_by_id(
        id,
        options=order_repository.get_eager_options(),
    )

    if order is None:
        raise HTTPException(status_code=404)

    if order.invoice_path is None:
        await add_toast(request, "This order has no invoice to regenerate.", "error")
        return HXRedirectResponse(
            request, str(request.url_for("orders:get", id=id)), 303
        )

    if request.method == "POST":
        try:
            await order_service.trigger_invoice_generation(session, order, force=True)
            await add_toast(
                request,
                "Invoice regeneration scheduled. "
                "The PDF will refresh in a few seconds.",
                "success",
            )
            return HXRedirectResponse(
                request, str(request.url_for("orders:get", id=id)), 303
            )
        except Exception as e:
            await add_toast(request, f"Failed to regenerate invoice: {e}", "error")

    with modal("Regenerate invoice", open=True):
        with tag.div(classes="flex flex-col gap-4"):
            with tag.p():
                text(
                    "This re-renders the invoice PDF from the current billing "
                    "details, tax data and template. The invoice number is kept; "
                    "only the PDF file is replaced. Use this to pick up fixes that "
                    "don't change the order itself (e.g. the seller tax number)."
                )
            with tag.div(classes="modal-action"):
                with tag.form(method="dialog"):
                    with button(ghost=True):
                        text("Cancel")
                with button(
                    hx_post=str(request.url_for("orders:regenerate_invoice", id=id)),
                    hx_target="#modal",
                    variant="primary",
                ):
                    text("Regenerate Invoice")
