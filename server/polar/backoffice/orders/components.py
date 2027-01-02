import contextlib
from collections.abc import Generator, Mapping, Sequence
from uuid import UUID

from fastapi import Request
from tagflow import attr, classes, tag, text

from polar.dispute.sorting import DisputeSortProperty
from polar.enums import PaymentProcessor
from polar.kit.sorting import Sorting
from polar.models import Dispute, Order, Payment, Refund
from polar.models.order import OrderStatus
from polar.models.payment import PaymentStatus
from polar.models.refund import RefundStatus
from polar.order.sorting import OrderSortProperty
from polar.payment.sorting import PaymentSortProperty
from polar.refund.sorting import RefundSortProperty

from ..components import datatable, dispute_status_badge, evidence_due_label


class CreditNoteDownloadAction(datatable.DatatableActionLink[Refund]):
    def is_hidden(self, request: Request, item: Refund) -> bool:
        return item.credit_note is None or item.credit_note.path is None


@contextlib.contextmanager
def refunds_datatable(request: Request, items: Sequence[Refund]) -> Generator[None]:
    d = datatable.Datatable[Refund, RefundSortProperty](
        datatable.DatatableDateTimeColumn("created_at", "Created"),
        RefundStatusColumn("Status"),
        datatable.DatatableCurrencyColumn("total_amount", "Total"),
        datatable.DatatableCurrencyColumn("amount", "Net amount"),
        datatable.DatatableCurrencyColumn("tax_amount", "Tax amount"),
        datatable.DatatableAttrColumn("reason", "Reason"),
        datatable.DatatableAttrColumn("comment", "Comment"),
        datatable.DatatableAttrColumn("id", "ID", clipboard=True),
        datatable.DatatableActionsColumn(
            "Actions",
            datatable.DatatableActionHTMX(
                "Generate credit note",
                lambda request, refund: str(
                    request.url_for(
                        "orders:credit_note", id=refund.order_id, refund_id=refund.id
                    )
                ),
                target="#modal",
                hidden=lambda request, refund: (
                    refund.status != RefundStatus.succeeded
                    or (
                        refund.credit_note is not None
                        and refund.credit_note.path is not None
                    )
                ),
            ),
            CreditNoteDownloadAction(
                "Download credit note",
                lambda request, refund: str(
                    request.url_for(
                        "orders:credit_note_download",
                        id=refund.order_id,
                        refund_id=refund.id,
                    )
                ),
                target="_blank",
            ),
        ),
    )
    with d.render(request, items):
        pass
    yield


class StatusColumn(datatable.DatatableSortingColumn[Order, OrderSortProperty]):
    def __init__(self, label: str) -> None:
        super().__init__(label, sorting=OrderSortProperty.status)

    def render(self, request: Request, item: Order) -> Generator[None] | None:
        with order_status_badge(item.status):
            pass
        return None


@contextlib.contextmanager
def order_status_badge(status: OrderStatus) -> Generator[None]:
    with tag.div(classes="badge"):
        if status == OrderStatus.draft:
            classes("badge-ghost")
        elif status == OrderStatus.paid:
            classes("badge-success")
        elif status == OrderStatus.pending:
            classes("badge-warning")
        elif status == OrderStatus.refunded:
            classes("badge-error")
        elif status == OrderStatus.partially_refunded:
            classes("badge-info")
        elif status == OrderStatus.void:
            classes("badge-error")
        text(status.replace("_", " ").title())
    yield


@contextlib.contextmanager
def payment_status_badge(status: PaymentStatus) -> Generator[None]:
    with tag.div(classes="badge"):
        if status == PaymentStatus.succeeded:
            classes("badge-success")
        elif status == PaymentStatus.pending:
            classes("badge-warning")
        elif status == PaymentStatus.failed:
            classes("badge-error")
        text(status.replace("_", " ").title())
    yield


@contextlib.contextmanager
def refund_status_badge(status: RefundStatus) -> Generator[None]:
    with tag.div(classes="badge"):
        if status == RefundStatus.succeeded:
            classes("badge-success")
        elif status == RefundStatus.pending:
            classes("badge-warning")
        elif status == RefundStatus.failed:
            classes("badge-error")
        else:
            classes("badge-neutral")
        text(status.title())
    yield


class RefundStatusColumn(datatable.DatatableColumn[Refund]):
    def render(self, request: Request, item: Refund) -> Generator[None] | None:
        with refund_status_badge(item.status):
            pass
        return None


class PaymentStatusColumn(
    datatable.DatatableSortingColumn[Payment, PaymentSortProperty]
):
    def __init__(self, label: str) -> None:
        super().__init__(label, sorting=PaymentSortProperty.status)

    def render(self, request: Request, item: Payment) -> Generator[None] | None:
        with payment_status_badge(item.status):
            pass
        decline = item.decline_message or item.decline_reason
        if decline:
            with tag.div(classes="mt-1 text-xs text-error"):
                text(decline)
        return None


class PaymentRiskColumn(datatable.DatatableColumn[Payment]):
    def render(self, request: Request, item: Payment) -> Generator[None] | None:
        if item.risk_level is None:
            text("—")
            return None
        with tag.span(classes="whitespace-nowrap"):
            if item.risk_level != "normal":
                classes("font-medium text-error")
            text(
                item.risk_level.replace("_", " ").capitalize()
                if item.risk_score is None
                else f"{item.risk_level.replace('_', ' ').capitalize()} · {item.risk_score}"
            )
        return None


class PaymentProcessorIdColumn(
    datatable.DatatableAttrColumn[Payment, PaymentSortProperty]
):
    def __init__(self) -> None:
        super().__init__("processor_id", "Processor ID", clipboard=True)

    def render(self, request: Request, item: Payment) -> Generator[None] | None:
        if item.processor == PaymentProcessor.stripe:
            with tag.a(
                href=f"https://dashboard.stripe.com/payments/{item.processor_id}",
                classes="link flex flex-row gap-1 items-center",
            ):
                attr("target", "_blank")
                attr("rel", "noopener noreferrer")
                text(item.processor_id)
                with tag.div(classes="icon-external-link"):
                    pass
        else:
            text(item.processor_id)
        return None


@contextlib.contextmanager
def orders_datatable(
    request: Request,
    items: Sequence[Order],
    sorting: list[Sorting[OrderSortProperty]] | None = None,
    *,
    extra: Sequence[datatable.DatatableColumn[Order]] | None = None,
) -> Generator[None]:
    d = datatable.Datatable[Order, OrderSortProperty](
        datatable.DatatableAttrColumn(
            "id", "ID", clipboard=True, href_route_name="orders:get"
        ),
        datatable.DatatableDateTimeColumn(
            "created_at", "Created", sorting=OrderSortProperty.created_at
        ),
        StatusColumn("Status"),
        datatable.DatatableAttrColumn(
            "customer.email", "Customer", sorting=OrderSortProperty.customer
        ),
        datatable.DatatableAttrColumn(
            "invoice_number",
            "Invoice",
            sorting=OrderSortProperty.invoice_number,
        ),
        datatable.DatatableCurrencyColumn(
            "net_amount", "Net Amount", sorting=OrderSortProperty.net_amount
        ),
        datatable.DatatableAttrColumn("billing_reason", "Billing Reason"),
        *(extra or []),
    )

    with d.render(request, items, sorting=sorting):
        pass
    yield


@contextlib.contextmanager
def payments_datatable(
    request: Request,
    items: Sequence[Payment],
) -> Generator[None]:
    d = datatable.Datatable[Payment, PaymentSortProperty](
        datatable.DatatableDateTimeColumn(
            "created_at", "Created", sorting=PaymentSortProperty.created_at
        ),
        PaymentStatusColumn("Status"),
        datatable.DatatableCurrencyColumn(
            "amount", "Amount", sorting=PaymentSortProperty.amount
        ),
        datatable.DatatableAttrColumn(
            "method", "Method", sorting=PaymentSortProperty.method
        ),
        PaymentRiskColumn("Risk"),
        datatable.DatatableAttrColumn("trigger", "Trigger"),
        PaymentProcessorIdColumn(),
        datatable.DatatableAttrColumn("id", "ID", clipboard=True),
    )

    with d.render(request, items):
        pass
    yield


class DisputeStatusColumn(datatable.DatatableColumn[Dispute]):
    def __init__(self, label: str, waiting_on: Mapping[UUID, str | None]) -> None:
        super().__init__(label)
        self.waiting_on = waiting_on

    def render(self, request: Request, item: Dispute) -> Generator[None] | None:
        dispute_status_badge(item.status, waiting_on=self.waiting_on.get(item.id))
        return None


class DisputeEvidenceDueColumn(datatable.DatatableColumn[Dispute]):
    def render(self, request: Request, item: Dispute) -> Generator[None] | None:
        evidence_due_label(item.evidence_due_by, item.past_due, item.status)
        return None


class DisputeLinksColumn(datatable.DatatableColumn[Dispute]):
    def render(self, request: Request, item: Dispute) -> Generator[None] | None:
        with tag.div(classes="flex items-center gap-4"):
            if item.case_id is not None:
                with tag.a(
                    href=str(
                        request.url_for("support_cases:detail", case_id=item.case_id)
                    ),
                    classes="link",
                ):
                    text("Case")
            if (
                item.payment_processor == PaymentProcessor.stripe
                and item.payment_processor_id is not None
            ):
                with tag.a(
                    href=f"https://dashboard.stripe.com/disputes/{item.payment_processor_id}",
                    classes="link flex flex-row gap-1 items-center",
                    target="_blank",
                    rel="noopener noreferrer",
                ):
                    text("Stripe")
                    with tag.div(classes="icon-external-link"):
                        pass
        return None


@contextlib.contextmanager
def disputes_datatable(
    request: Request,
    items: Sequence[Dispute],
    waiting_on: Mapping[UUID, str | None],
) -> Generator[None]:
    d = datatable.Datatable[Dispute, DisputeSortProperty](
        datatable.DatatableDateTimeColumn("created_at", "Opened"),
        DisputeStatusColumn("Status", waiting_on),
        datatable.DatatableCurrencyColumn("amount", "Amount"),
        datatable.DatatableCurrencyColumn("tax_amount", "Tax amount"),
        datatable.DatatableAttrColumn("reason", "Reason"),
        DisputeEvidenceDueColumn("Evidence due"),
        DisputeLinksColumn("Open in"),
    )
    with d.render(request, items):
        pass
    yield
