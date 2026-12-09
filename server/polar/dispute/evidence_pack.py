from collections.abc import Sequence
from datetime import datetime

from polar_currency import format_currency
from sqlalchemy.orm import joinedload

from polar.benefit.grant.repository import BenefitGrantRepository
from polar.customer_portal.repository.downloadable import DownloadableRepository
from polar.kit.utils import utc_now
from polar.license_key.repository import LicenseKeyRepository
from polar.models import BenefitGrant, Dispute, Order
from polar.models.order import OrderStatus
from polar.models.support_case import DisputeSupportCase
from polar.order.repository import OrderRepository
from polar.postgres import AsyncReadSession
from polar.refund.repository import RefundRepository

from .evidence import DisputeEvidenceField

EARLIER_ORDERS_LIMIT = 10
RECORDS_DIVIDER = "-" * 40


def _at(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M UTC")


def _section(title: str, lines: Sequence[str]) -> list[str]:
    return [title.upper(), *lines, ""] if lines else []


def evidence_filename(dispute: Dispute, name: str, extension: str = "pdf") -> str:
    return f"{name}-{dispute.payment_processor_id or dispute.id}.{extension}"


class EvidencePackService:
    async def build(self, session: AsyncReadSession, case: DisputeSupportCase) -> str:
        """What the platform's own records say about a disputed purchase,
        followed by the merchant's own logs, as text. Sections with nothing to
        report are left out."""
        dispute = case.dispute
        merchant_log: str = (
            (case.evidence or {})
            .get(DisputeEvidenceField.access_activity_log, {})
            .get("text", "")
        )
        order_repository = OrderRepository.from_session(session)
        order = await order_repository.get_by_id(
            dispute.order_id,
            options=(
                *order_repository.get_eager_options(),
                joinedload(Order.checkout),
            ),
        )
        assert order is not None
        generated = (
            "Polar is the merchant of record for this purchase. Generated "
            f"{_at(utc_now())} from its order, payment and access records."
        )
        lines = [
            "RECORDS FROM POLAR",
            generated,
            "",
            *_section("Purchase", self._purchase(dispute, order)),
            *_section("Access", await self._access(session, order)),
            *_section(
                "Subscription", await self._subscription(session, dispute, order)
            ),
            *_section("Earlier purchases", await self._earlier(session, order)),
            *_section("Refunds", await self._refunds(session, order)),
        ]
        if merchant_log:
            merchant = case.organization.display_name
            lines += [
                RECORDS_DIVIDER,
                "",
                f"RECORDS FROM {merchant.upper()}",
                f"Access and usage logs from {merchant}, which provides the product.",
                "",
                merchant_log,
                "",
            ]
        return "\n".join(lines)

    def _purchase(self, dispute: Dispute, order: Order) -> list[str]:
        customer = order.customer
        payment = dispute.payment
        method = payment.method_metadata.get("brand") or payment.method
        method = method.replace("_", " ").title()
        if last4 := payment.method_metadata.get("last4"):
            method += f" ending in {last4}"
        lines = [
            f"Order {order.invoice_number or order.id}, placed {_at(order.created_at)}",
            f"Customer: {order.billing_name or customer.name or ''} <{customer.email}>",
        ]
        if order.checkout is not None and order.checkout.customer_ip_address:
            lines.append(
                f"IP address at purchase: {order.checkout.customer_ip_address}"
            )
        lines.append(f"Product: {order.description}")
        if order.product is not None and order.product.description:
            lines.append(f"Product description: {order.product.description}")
        lines.append(
            f"Paid {_at(payment.created_at)}: "
            f"{format_currency(payment.amount, payment.currency)} by {method}"
        )
        return lines

    async def _access(self, session: AsyncReadSession, order: Order) -> list[str]:
        grants = [
            grant
            for grant in await BenefitGrantRepository.from_session(
                session
            ).get_all_by_customer(
                order.customer_id, options=(joinedload(BenefitGrant.benefit),)
            )
            if (grant.is_granted or grant.is_revoked)
            and (
                grant.order_id == order.id
                or (
                    order.subscription_id is not None
                    and grant.subscription_id == order.subscription_id
                )
            )
        ]
        lines = []
        for grant in sorted(grants, key=lambda grant: grant.created_at):
            line = (
                f"{_at(grant.created_at)}  Access granted: "
                f"{grant.benefit.description} "
                f"({grant.benefit.type.get_display_name()})"
            )
            if grant.revoked_at is not None:
                line += f", revoked {_at(grant.revoked_at)}"
            lines.append(line)
        benefit_ids = [grant.benefit_id for grant in grants]
        downloadables = await DownloadableRepository.from_session(
            session
        ).list_downloaded_by_customer_and_benefits(order.customer_id, benefit_ids)
        for downloadable in downloadables:
            line = (
                f"File {downloadable.file.name}, downloads: {downloadable.downloaded}"
            )
            if downloadable.last_downloaded_at is not None:
                line += f", last on {_at(downloadable.last_downloaded_at)}"
            lines.append(line)
        license_keys = await LicenseKeyRepository.from_session(
            session
        ).list_by_customer_and_benefits(order.customer_id, benefit_ids)
        for license_key in license_keys:
            if not license_key.activations and not license_key.validations:
                continue
            line = (
                f"License key {license_key.display_key}, "
                f"activations: {len(license_key.activations)}, "
                f"validations: {license_key.validations}"
            )
            if license_key.last_validated_at is not None:
                line += f", last validated {_at(license_key.last_validated_at)}"
            lines.append(line)
        return lines

    async def _subscription(
        self, session: AsyncReadSession, dispute: Dispute, order: Order
    ) -> list[str]:
        subscription = order.subscription
        if subscription is None:
            return []
        invoices = [
            invoice
            for invoice in await OrderRepository.from_session(
                session
            ).get_all_by_subscription(subscription.id)
            if invoice.status in OrderStatus.paid_statuses()
        ]
        lines = [f"Started {_at(subscription.started_at)}"]
        if invoices:
            latest = max(invoice.created_at for invoice in invoices)
            lines.append(f"Paid invoices: {len(invoices)}, the latest on {_at(latest)}")
        if (
            subscription.canceled_at is not None
            and subscription.canceled_at < dispute.created_at
        ):
            lines.append(f"Cancellation requested {_at(subscription.canceled_at)}")
        else:
            lines.append(
                "No cancellation was requested before the dispute was opened "
                f"on {_at(dispute.created_at)}"
            )
        return lines

    async def _earlier(self, session: AsyncReadSession, order: Order) -> list[str]:
        latest, count = await OrderRepository.from_session(
            session
        ).get_earlier_undisputed_paid(order, limit=EARLIER_ORDERS_LIMIT)
        if not latest:
            return []
        return [
            f"Earlier paid orders that were not disputed: {count}",
            *(
                f"{_at(other.created_at)}  "
                f"{format_currency(other.total_amount, other.currency)}"
                for other in latest
            ),
        ]

    async def _refunds(self, session: AsyncReadSession, order: Order) -> list[str]:
        refunds = await RefundRepository.from_session(session).get_succeeded_by_order(
            order.id
        )
        return [
            f"{_at(refund.created_at)}  Refunded "
            f"{format_currency(refund.amount + refund.tax_amount, refund.currency)}"
            for refund in refunds
        ]


evidence_pack = EvidencePackService()
