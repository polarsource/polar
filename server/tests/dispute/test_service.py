from datetime import UTC, datetime
from typing import Literal
from unittest.mock import AsyncMock, MagicMock, call

import pytest
from pytest_mock import MockerFixture

from polar.benefit.grant.service import BenefitGrantService
from polar.customer_seat.service import SeatService
from polar.dispute.dispute_case import dispute_case as dispute_case_service
from polar.dispute.service import (
    DisputeAlertTransactionNotLinkedError,
    DisputeNotOpenError,
    DisputePaymentNotFoundError,
)
from polar.dispute.service import dispute as dispute_service
from polar.enums import PaymentProcessor, TaxProcessor
from polar.integrations.chargeback_stop.types import ChargebackStopAlert
from polar.models import Customer, Dispute, Organization, Product, User
from polar.models.dispute import DisputeAlertProcessor, DisputeStatus
from polar.models.support_case import (
    DisputeSupportCase,
    SupportCaseMessageAuthorKind,
    SupportCaseMessageType,
    SupportCaseType,
)
from polar.models.webhook_endpoint import WebhookEventType
from polar.postgres import AsyncSession
from polar.refund.service import RefundService
from polar.support_case.repository import SupportCaseMessageRepository
from polar.support_case.schemas import DisputeSupportCaseMessageCreate
from polar.tax.calculation.base import AlreadyRevertedError
from polar.transaction.service.dispute import (
    DisputeTransactionAlreadyExistsError,
    DisputeTransactionService,
)
from polar.webhook.service import webhook as webhook_service
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_account,
    create_active_subscription,
    create_dispute,
    create_order,
    create_order_with_seats,
    create_payment,
    create_payment_transaction,
    create_product,
    create_refund,
)
from tests.fixtures.stripe import (
    build_stripe_balance_transaction,
    build_stripe_dispute,
    build_stripe_payment_intent,
)


@pytest.fixture
def dispute_transaction_service_mock(mocker: MockerFixture) -> MagicMock:
    return mocker.patch(
        "polar.dispute.service.dispute_transaction_service",
        spec=DisputeTransactionService,
    )


@pytest.fixture
def refund_service_mock(mocker: MockerFixture) -> MagicMock:
    return mocker.patch("polar.dispute.service.refund_service", spec=RefundService)


@pytest.fixture
def customer_seat_service_mock(mocker: MockerFixture) -> MagicMock:
    return mocker.patch("polar.dispute.service.customer_seat_service", spec=SeatService)


@pytest.fixture
def benefit_grant_service_mock(mocker: MockerFixture) -> MagicMock:
    return mocker.patch(
        "polar.dispute.service.benefit_grant_service", spec=BenefitGrantService
    )


@pytest.fixture
def webhook_send_spy(mocker: MockerFixture) -> AsyncMock:
    return mocker.spy(webhook_service, "send")


def build_chargeback_stop_alert(
    *,
    id: str = "CHARGEBACK_STOP_ALERT_ID",
    status: str = "RESOLVED",
    integration_transaction_id: str | None = "STRIPE_PAYMENT_INTENT_ID",
    transaction_refund_outcome: Literal["REFUNDED", "NOT_REFUNDED"] = "NOT_REFUNDED",
    transaction_amount_in_cents: int = 1000,
    transaction_currency_code: str = "USD",
) -> ChargebackStopAlert:
    return ChargebackStopAlert(
        id=id,
        status=status,
        created_at="2024-01-01T00:00:00Z",
        updated_at="2024-01-01T00:00:00Z",
        integration_transaction_id=integration_transaction_id,
        transaction_refund_outcome=transaction_refund_outcome,
        transaction_amount_in_cents=transaction_amount_in_cents,
        transaction_currency_code=transaction_currency_code.upper(),
    )


async def _message_types(
    session: AsyncSession, case: DisputeSupportCase
) -> list[SupportCaseMessageType]:
    repository = SupportCaseMessageRepository.from_session(session)
    messages = await repository.list_by_case(case.id)
    return [message.type for message in messages]


@pytest.mark.anyio
class TestUpsertFromStripe:
    async def test_not_existing_order(self, session: AsyncSession) -> None:
        stripe_dispute = build_stripe_dispute(
            status="needs_response", balance_transactions=[]
        )

        with pytest.raises(DisputePaymentNotFoundError):
            await dispute_service.upsert_from_stripe(session, stripe_dispute)

    async def test_new(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        payment = await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )

        dispute = await dispute_service.upsert_from_stripe(session, stripe_dispute)

        assert dispute.status == DisputeStatus.needs_response
        assert dispute.payment_processor == PaymentProcessor.stripe
        assert dispute.payment_processor_id == stripe_dispute.id
        assert dispute.amount == order.subtotal_amount
        assert dispute.tax_amount == order.tax_amount
        assert dispute.currency == stripe_dispute.currency
        assert dispute.order == order
        assert dispute.payment == payment

    async def test_new_captures_stripe_evidence_fields(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        due_by = int(datetime(2026, 7, 1, 12, 0, tzinfo=UTC).timestamp())
        stripe_dispute = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
            reason="product_not_received",
            network_reason_code="13.1",
            evidence_due_by=due_by,
            has_evidence=True,
            past_due=False,
            submission_count=2,
        )

        dispute = await dispute_service.upsert_from_stripe(session, stripe_dispute)

        assert dispute.reason == "product_not_received"
        assert dispute.network_reason_code == "13.1"
        assert dispute.evidence_due_by == datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
        assert dispute.has_evidence is True
        assert dispute.past_due is False
        assert dispute.submission_count == 2

    async def test_new_handles_absent_optional_evidence_fields(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        # Stripe drops network_reason_code and evidence_details.due_by when null,
        # and the SDK raises AttributeError on the missing keys — the upsert must
        # tolerate their absence.
        stripe_dispute = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )

        dispute = await dispute_service.upsert_from_stripe(session, stripe_dispute)

        assert dispute.reason == "fraudulent"
        assert dispute.network_reason_code is None
        assert dispute.evidence_due_by is None

    async def test_update_from_dispute_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        dispute_transaction_service_mock: MagicMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        payment = await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        dispute = await create_dispute(save_fixture, order, payment)
        assert dispute.payment_processor_id is not None

        stripe_dispute = build_stripe_dispute(
            status="lost",
            id=dispute.payment_processor_id,
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[
                build_stripe_balance_transaction(
                    amount=-dispute.amount, reporting_category="dispute", fee=1500
                )
            ],
        )

        updated_dispute = await dispute_service.upsert_from_stripe(
            session, stripe_dispute
        )

        assert updated_dispute.id == dispute.id
        assert updated_dispute.status == DisputeStatus.lost

        dispute_transaction_service_mock.create_dispute.assert_awaited_once_with(
            session, dispute=updated_dispute
        )

    async def test_update_from_dispute_id_concurrent_transaction_noop(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        dispute_transaction_service_mock: MagicMock,
        mocker: MockerFixture,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        payment = await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        dispute = await create_dispute(save_fixture, order, payment)
        assert dispute.payment_processor_id is not None

        # The other writer already recorded the transactions, so this one hits
        # the uniqueness guard and must no-op instead of raising.
        dispute_transaction_service_mock.create_dispute.side_effect = (
            DisputeTransactionAlreadyExistsError(dispute)
        )
        revoke_mock = mocker.patch.object(
            dispute_service, "_revoke", new_callable=AsyncMock
        )

        stripe_dispute = build_stripe_dispute(
            status="lost",
            id=dispute.payment_processor_id,
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[
                build_stripe_balance_transaction(
                    amount=-dispute.amount, reporting_category="dispute", fee=1500
                )
            ],
        )

        updated_dispute = await dispute_service.upsert_from_stripe(
            session, stripe_dispute
        )

        assert updated_dispute.id == dispute.id
        assert updated_dispute.status == DisputeStatus.lost
        dispute_transaction_service_mock.create_dispute.assert_awaited_once()
        revoke_mock.assert_not_awaited()

    async def test_update_from_matching_payment(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        dispute_transaction_service_mock: MagicMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        payment = await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        dispute = await create_dispute(
            save_fixture,
            order,
            payment,
            payment_processor_id=None,
            alert_processor=DisputeAlertProcessor.chargeback_stop,
            alert_processor_id="CHARGEBACK_STOP_ALERT_ID",
        )

        stripe_dispute = build_stripe_dispute(
            status="won",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )

        updated_dispute = await dispute_service.upsert_from_stripe(
            session, stripe_dispute
        )

        assert updated_dispute.id == dispute.id
        assert updated_dispute.status == DisputeStatus.won
        assert updated_dispute.payment_processor == PaymentProcessor.stripe
        assert updated_dispute.payment_processor_id == stripe_dispute.id
        assert updated_dispute.payment == payment

        dispute_transaction_service_mock.create_dispute.assert_awaited_once_with(
            session, dispute=updated_dispute
        )

    async def test_won_dispute_with_zero_fee(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        dispute_transaction_service_mock: MagicMock,
        refund_service_mock: MagicMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        payment = await create_payment(save_fixture, organization, order=order)
        dispute = await create_dispute(
            save_fixture, order, payment, status=DisputeStatus.under_review
        )
        assert dispute.payment_processor_id is not None
        stripe_dispute = build_stripe_dispute(
            id=dispute.payment_processor_id,
            charge_id=payment.processor_id,
            status="won",
            amount=order.due_amount,
            balance_transactions=[
                build_stripe_balance_transaction(
                    amount=-order.due_amount, reporting_category="dispute", fee=0
                ),
                build_stripe_balance_transaction(
                    amount=order.due_amount,
                    reporting_category="dispute_reversal",
                    fee=0,
                ),
            ],
        )

        updated_dispute = await dispute_service.upsert_from_stripe(
            session, stripe_dispute
        )

        assert updated_dispute.status == DisputeStatus.won
        refund_service_mock.create_from_dispute.assert_not_awaited()
        dispute_transaction_service_mock.create_dispute.assert_awaited_once_with(
            session, dispute=updated_dispute
        )

    async def test_new_rapid_resolution_dispute(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        dispute_transaction_service_mock: MagicMock,
        refund_service_mock: MagicMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        payment = await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute_balance_transaction = build_stripe_balance_transaction(
            amount=-order.due_amount,
            reporting_category="dispute",
            fee=0,  # Our heuristic to detect RDR disputes
        )
        stripe_dispute = build_stripe_dispute(
            status="lost",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[stripe_dispute_balance_transaction],
        )

        dispute = await dispute_service.upsert_from_stripe(session, stripe_dispute)

        assert dispute.status == DisputeStatus.prevented
        assert dispute.payment_processor == PaymentProcessor.stripe
        assert dispute.payment_processor_id == stripe_dispute.id
        assert dispute.amount == order.subtotal_amount
        assert dispute.tax_amount == order.tax_amount
        assert dispute.currency == stripe_dispute.currency
        assert dispute.order == order
        assert dispute.payment == payment

        dispute_transaction_service_mock.create_dispute.assert_not_awaited()
        refund_service_mock.create_from_dispute.assert_awaited_once_with(
            session, dispute, stripe_dispute_balance_transaction.id
        )

    async def test_updated_prevented_dispute(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        dispute_transaction_service_mock: MagicMock,
        refund_service_mock: MagicMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        payment = await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        dispute = await create_dispute(
            save_fixture,
            order,
            payment,
            status=DisputeStatus.prevented,
            payment_processor=PaymentProcessor.stripe,
            payment_processor_id=None,
            alert_processor=DisputeAlertProcessor.chargeback_stop,
            alert_processor_id="CHARGEBACK_STOP_ALERT_ID",
        )

        stripe_dispute_balance_transaction = build_stripe_balance_transaction(
            amount=-order.due_amount,
            reporting_category="dispute",
            fee=0,  # Our heuristic to detect RDR disputes
        )
        stripe_dispute = build_stripe_dispute(
            status="lost",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[stripe_dispute_balance_transaction],
        )

        updated_dispute = await dispute_service.upsert_from_stripe(
            session, stripe_dispute
        )

        assert updated_dispute.id == dispute.id
        assert updated_dispute.status == DisputeStatus.prevented
        assert updated_dispute.payment_processor == PaymentProcessor.stripe
        assert updated_dispute.payment_processor_id == stripe_dispute.id

        dispute_transaction_service_mock.create_dispute.assert_not_awaited()
        refund_service_mock.create_from_dispute.assert_awaited_once_with(
            session, dispute, stripe_dispute_balance_transaction.id
        )

    async def test_update_closed_dispute(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        dispute_transaction_service_mock: MagicMock,
        refund_service_mock: MagicMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        payment = await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute_balance_transaction = build_stripe_balance_transaction(
            amount=-order.due_amount,
            reporting_category="dispute",
            fee=1500,
        )
        stripe_dispute = build_stripe_dispute(
            status="lost",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[stripe_dispute_balance_transaction],
        )
        await create_dispute(
            save_fixture,
            order,
            payment,
            status=DisputeStatus.lost,
            payment_processor=PaymentProcessor.stripe,
            payment_processor_id=stripe_dispute.id,
        )

        updated_dispute = await dispute_service.upsert_from_stripe(
            session, stripe_dispute
        )

        assert updated_dispute.status == DisputeStatus.lost

        dispute_transaction_service_mock.create_dispute.assert_not_awaited()
        refund_service_mock.create_from_dispute.assert_not_awaited()

    async def test_update_failed_refund_open_dispute(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        dispute_transaction_service_mock: MagicMock,
        refund_service_mock: MagicMock,
    ) -> None:
        """
        Check that we handle the case where the alert processor issues a refund
        to prevent the dispute, but a bit too late: the refund fails and the dispute
        is escalated by Stripe.
        """
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        payment = await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute_balance_transaction = build_stripe_balance_transaction(
            amount=-order.due_amount,
            reporting_category="dispute",
            fee=1500,
        )
        stripe_dispute = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[stripe_dispute_balance_transaction],
        )
        await create_dispute(
            save_fixture,
            order,
            payment,
            status=DisputeStatus.prevented,
            payment_processor=PaymentProcessor.stripe,
            payment_processor_id=stripe_dispute.id,
            alert_processor=DisputeAlertProcessor.chargeback_stop,
            alert_processor_id="CHARGEBACK_STOP_ALERT_ID",
        )

        updated_dispute = await dispute_service.upsert_from_stripe(
            session, stripe_dispute
        )

        assert updated_dispute.status == DisputeStatus.needs_response

        dispute_transaction_service_mock.create_dispute.assert_not_awaited()
        refund_service_mock.create_from_dispute.assert_not_awaited()

    async def test_update_closed_rapid_resolution_dispute(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        dispute_transaction_service_mock: MagicMock,
        refund_service_mock: MagicMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        payment = await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute_balance_transaction = build_stripe_balance_transaction(
            amount=-order.due_amount,
            reporting_category="dispute",
            fee=0,  # Our heuristic to detect RDR disputes
        )
        stripe_dispute = build_stripe_dispute(
            status="lost",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[stripe_dispute_balance_transaction],
        )
        dispute = await create_dispute(
            save_fixture,
            order,
            payment,
            status=DisputeStatus.prevented,
            payment_processor=PaymentProcessor.stripe,
            payment_processor_id=stripe_dispute.id,
        )
        await create_refund(save_fixture, order, payment, dispute=dispute)

        updated_dispute = await dispute_service.upsert_from_stripe(
            session, stripe_dispute
        )

        assert updated_dispute.status == DisputeStatus.prevented

        dispute_transaction_service_mock.create_dispute.assert_not_awaited()
        refund_service_mock.create_from_dispute.assert_not_awaited()

    async def test_update_closed_rapid_resolution_dispute_with_failed_refund(
        self,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        dispute_transaction_service_mock: MagicMock,
        refund_service_mock: MagicMock,
    ) -> None:
        order = await create_order(
            save_fixture,
            customer=customer,
            tax_amount=100,
            tax_processor=TaxProcessor.stripe,
            tax_transaction_processor_id="TAX_TRANSACTION_ID",
        )
        charge_id = "STRIPE_CHARGE_ID"
        payment = await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute_balance_transaction = build_stripe_balance_transaction(
            amount=-order.due_amount,
            reporting_category="dispute",
            fee=0,  # Our heuristic to detect RDR disputes
        )
        stripe_dispute = build_stripe_dispute(
            status="lost",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[stripe_dispute_balance_transaction],
        )
        dispute = await create_dispute(
            save_fixture,
            order,
            payment,
            status=DisputeStatus.needs_response,
            payment_processor=PaymentProcessor.stripe,
            payment_processor_id=stripe_dispute.id,
        )
        failed_refund = await create_refund(
            save_fixture,
            order,
            payment,
            dispute=dispute,
            status="failed",
            processor_id="REFUND_ID",
        )

        mocker.patch(
            "polar.refund.service.tax_calculation_service.revert",
            side_effect=AlreadyRevertedError(),
        )

        updated_dispute = await dispute_service.upsert_from_stripe(
            session, stripe_dispute
        )

        assert updated_dispute.status == DisputeStatus.prevented

        dispute_transaction_service_mock.create_dispute.assert_not_awaited()
        refund_service_mock.create_from_dispute.assert_awaited()

    async def test_revoke_order(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        product_one_time: Product,
        benefit_grant_service_mock: MagicMock,
        dispute_transaction_service_mock: MagicMock,
    ) -> None:
        order = await create_order(
            save_fixture, customer=customer, product=product_one_time
        )
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute = build_stripe_dispute(
            status="lost",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )

        await dispute_service.upsert_from_stripe(session, stripe_dispute)

        dispute_transaction_service_mock.create_dispute.assert_awaited_once()
        benefit_grant_service_mock.enqueue_benefits_grants.assert_awaited_once_with(
            session,
            task="revoke",
            customer=customer,
            product=product_one_time,
            order=order,
        )

    async def test_won_keeps_order_benefits(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        product_one_time: Product,
        benefit_grant_service_mock: MagicMock,
        dispute_transaction_service_mock: MagicMock,
    ) -> None:
        order = await create_order(
            save_fixture, customer=customer, product=product_one_time
        )
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute = build_stripe_dispute(
            status="won",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )

        await dispute_service.upsert_from_stripe(session, stripe_dispute)

        dispute_transaction_service_mock.create_dispute.assert_awaited_once()
        benefit_grant_service_mock.enqueue_benefits_grants.assert_not_awaited()

    async def test_won_keeps_seats(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        customer_seat_service_mock: MagicMock,
        dispute_transaction_service_mock: MagicMock,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            prices=[("seat", 1000, "usd")],
        )
        order = await create_order_with_seats(
            save_fixture, product=product, customer=customer, seats=3
        )
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute = build_stripe_dispute(
            status="won",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )

        await dispute_service.upsert_from_stripe(session, stripe_dispute)

        customer_seat_service_mock.revoke_all_seats_for_order.assert_not_awaited()

    async def test_revoke_seat_order(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        benefit_grant_service_mock: MagicMock,
        customer_seat_service_mock: MagicMock,
        dispute_transaction_service_mock: MagicMock,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            prices=[("seat", 1000, "usd")],
        )
        order = await create_order_with_seats(
            save_fixture, product=product, customer=customer, seats=3
        )
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute = build_stripe_dispute(
            status="lost",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )

        await dispute_service.upsert_from_stripe(session, stripe_dispute)

        customer_seat_service_mock.revoke_all_seats_for_order.assert_awaited_once()
        assert (
            customer_seat_service_mock.revoke_all_seats_for_order.await_args.args[1].id
            == order.id
        )
        benefit_grant_service_mock.enqueue_benefits_grants.assert_not_awaited()

    async def test_revoke_subscription(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        product: Product,
        dispute_transaction_service_mock: MagicMock,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        order = await create_order(
            save_fixture, customer=customer, product=product, subscription=subscription
        )
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute = build_stripe_dispute(
            status="lost",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )

        await dispute_service.upsert_from_stripe(session, stripe_dispute)

        dispute_transaction_service_mock.create_dispute.assert_awaited_once()
        assert subscription.status == "canceled"

    async def test_won_cancels_subscription_at_period_end(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        product: Product,
        dispute_transaction_service_mock: MagicMock,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        order = await create_order(
            save_fixture, customer=customer, product=product, subscription=subscription
        )
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute = build_stripe_dispute(
            status="won",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )

        await dispute_service.upsert_from_stripe(session, stripe_dispute)

        dispute_transaction_service_mock.create_dispute.assert_awaited_once()
        assert subscription.status == "active"
        assert subscription.cancel_at_period_end is True
        assert subscription.ends_at == subscription.current_period_end
        assert subscription.ended_at is None


@pytest.mark.anyio
class TestUpsertFromStripeDisputeCase:
    async def test_opens_case_when_needs_response(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )

        dispute = await dispute_service.upsert_from_stripe(session, stripe_dispute)

        case = await dispute_case_service.get_case(session, dispute)
        assert case is not None
        assert case.dispute_id == dispute.id
        assert await dispute_case_service.is_open(session, case)

    @pytest.mark.parametrize("disputes_enabled", [True, False])
    async def test_emails_the_merchant_once_per_status_only_with_disputes_enabled(
        self,
        disputes_enabled: bool,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {"disputes_enabled": disputes_enabled}
        await save_fixture(organization)
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )
        enqueue_job_mock = mocker.patch("polar.dispute.service.enqueue_job")

        dispute = await dispute_service.upsert_from_stripe(session, stripe_dispute)
        await dispute_service.upsert_from_stripe(session, stripe_dispute)
        stripe_dispute.status = "under_review"
        await dispute_service.upsert_from_stripe(session, stripe_dispute)
        await dispute_service.upsert_from_stripe(session, stripe_dispute)

        expected = [
            call("dispute.notify_opened", dispute.id),
            call(
                "dispute.notify_status_changed",
                dispute.id,
                DisputeStatus.under_review,
            ),
        ]
        assert enqueue_job_mock.call_args_list == (expected if disputes_enabled else [])

    async def test_open_is_idempotent_on_repeated_webhook(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )

        dispute = await dispute_service.upsert_from_stripe(session, stripe_dispute)
        first_case = await dispute_case_service.get_case(session, dispute)

        # A retried/duplicate webhook must not raise nor open a second case.
        dispute = await dispute_service.upsert_from_stripe(session, stripe_dispute)
        second_case = await dispute_case_service.get_case(session, dispute)

        assert first_case is not None
        assert second_case is not None
        assert second_case.id == first_case.id

    async def test_does_not_open_case_when_prevented(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        dispute_transaction_service_mock: MagicMock,
        refund_service_mock: MagicMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        # Rapid-resolution dispute: resolved as prevented, no merchant response
        # is needed, so no case should be opened.
        stripe_dispute = build_stripe_dispute(
            status="lost",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[
                build_stripe_balance_transaction(
                    amount=-order.due_amount, reporting_category="dispute", fee=0
                )
            ],
        )

        dispute = await dispute_service.upsert_from_stripe(session, stripe_dispute)

        assert dispute.status == DisputeStatus.prevented
        assert await dispute_case_service.get_case(session, dispute) is None

    async def test_closes_case_when_resolved(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        dispute_transaction_service_mock: MagicMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        needs_response = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )
        dispute = await dispute_service.upsert_from_stripe(session, needs_response)
        case = await dispute_case_service.get_case(session, dispute)
        assert case is not None
        assert await dispute_case_service.is_open(session, case)

        won = build_stripe_dispute(
            status="won",
            id=needs_response.id,
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )
        dispute = await dispute_service.upsert_from_stripe(session, won)

        assert dispute.status == DisputeStatus.won
        case = await dispute_case_service.get_case(session, dispute)
        assert case is not None
        assert not await dispute_case_service.is_open(session, case)

    async def test_reopens_case_when_dispute_returns_to_needs_response(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        dispute_transaction_service_mock: MagicMock,
        refund_service_mock: MagicMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        needs_response = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )
        dispute = await dispute_service.upsert_from_stripe(session, needs_response)
        case = await dispute_case_service.get_case(session, dispute)
        assert case is not None
        assert await dispute_case_service.is_open(session, case)

        # Rapid-resolution: dispute becomes prevented and the case is closed.
        prevented = build_stripe_dispute(
            status="lost",
            id=needs_response.id,
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[
                build_stripe_balance_transaction(
                    amount=-order.due_amount, reporting_category="dispute", fee=0
                )
            ],
        )
        dispute = await dispute_service.upsert_from_stripe(session, prevented)
        assert dispute.status == DisputeStatus.prevented
        assert not await dispute_case_service.is_open(session, case)

        # Stripe escalates it back to needs_response: the case must reopen.
        reopened = build_stripe_dispute(
            status="needs_response",
            id=needs_response.id,
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )
        dispute = await dispute_service.upsert_from_stripe(session, reopened)
        assert dispute.status == DisputeStatus.needs_response
        assert await dispute_case_service.is_open(session, case)

    async def test_posts_under_review_message_on_transition(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        needs_response = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )
        await dispute_service.upsert_from_stripe(session, needs_response)

        under_review = build_stripe_dispute(
            status="under_review",
            id=needs_response.id,
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )
        dispute = await dispute_service.upsert_from_stripe(session, under_review)

        case = await dispute_case_service.get_case(session, dispute)
        assert case is not None
        assert await dispute_case_service.is_open(session, case)
        types = await _message_types(session, case)
        assert types.count(SupportCaseMessageType.dispute_under_review) == 1

    async def test_posts_prevented_message_on_prevented_close(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        dispute_transaction_service_mock: MagicMock,
        refund_service_mock: MagicMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        needs_response = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )
        await dispute_service.upsert_from_stripe(session, needs_response)

        # Rapid-resolution: Stripe reports "lost" with a zero-fee balance txn,
        # which we treat as prevented and close the case.
        prevented = build_stripe_dispute(
            status="lost",
            id=needs_response.id,
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[
                build_stripe_balance_transaction(
                    amount=-order.due_amount, reporting_category="dispute", fee=0
                )
            ],
        )
        dispute = await dispute_service.upsert_from_stripe(session, prevented)
        assert dispute.status == DisputeStatus.prevented

        case = await dispute_case_service.get_case(session, dispute)
        assert case is not None
        assert not await dispute_case_service.is_open(session, case)
        types = await _message_types(session, case)
        # The prevented outcome is on the timeline, before the close.
        assert types.count(SupportCaseMessageType.dispute_prevented) == 1
        assert types.index(SupportCaseMessageType.dispute_prevented) < types.index(
            SupportCaseMessageType.closed
        )

    async def test_under_review_message_not_duplicated_on_retry(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        needs_response = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )
        await dispute_service.upsert_from_stripe(session, needs_response)
        under_review = build_stripe_dispute(
            status="under_review",
            id=needs_response.id,
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )
        await dispute_service.upsert_from_stripe(session, under_review)
        dispute = await dispute_service.upsert_from_stripe(session, under_review)

        case = await dispute_case_service.get_case(session, dispute)
        assert case is not None
        types = await _message_types(session, case)
        assert types.count(SupportCaseMessageType.dispute_under_review) == 1

    async def test_posts_won_outcome_then_closes(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        dispute_transaction_service_mock: MagicMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        needs_response = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )
        await dispute_service.upsert_from_stripe(session, needs_response)

        won = build_stripe_dispute(
            status="won",
            id=needs_response.id,
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )
        dispute = await dispute_service.upsert_from_stripe(session, won)

        case = await dispute_case_service.get_case(session, dispute)
        assert case is not None
        assert not await dispute_case_service.is_open(session, case)
        types = await _message_types(session, case)
        # Outcome event is recorded before the case is closed.
        assert types.index(SupportCaseMessageType.dispute_won) < types.index(
            SupportCaseMessageType.closed
        )

    async def test_posts_lost_outcome_then_closes(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        dispute_transaction_service_mock: MagicMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        needs_response = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )
        await dispute_service.upsert_from_stripe(session, needs_response)

        lost = build_stripe_dispute(
            status="lost",
            id=needs_response.id,
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[
                build_stripe_balance_transaction(
                    amount=-order.due_amount, reporting_category="dispute", fee=1500
                )
            ],
        )
        dispute = await dispute_service.upsert_from_stripe(session, lost)

        case = await dispute_case_service.get_case(session, dispute)
        assert case is not None
        assert not await dispute_case_service.is_open(session, case)
        types = await _message_types(session, case)
        assert types.index(SupportCaseMessageType.dispute_lost) < types.index(
            SupportCaseMessageType.closed
        )


@pytest.mark.anyio
class TestUpsertFromStripeWebhook:
    async def test_new_sends_created(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        webhook_send_spy: AsyncMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )

        dispute = await dispute_service.upsert_from_stripe(session, stripe_dispute)

        webhook_send_spy.assert_awaited_once_with(
            session, organization, WebhookEventType.dispute_created, dispute
        )
        assert dispute.case_id is not None

    async def test_status_change_sends_updated(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        webhook_send_spy: AsyncMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        needs_response = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )
        await dispute_service.upsert_from_stripe(session, needs_response)
        webhook_send_spy.reset_mock()

        under_review = build_stripe_dispute(
            status="under_review",
            id=needs_response.id,
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )
        dispute = await dispute_service.upsert_from_stripe(session, under_review)

        webhook_send_spy.assert_awaited_once_with(
            session, organization, WebhookEventType.dispute_updated, dispute
        )

    async def test_same_status_sends_nothing(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        webhook_send_spy: AsyncMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        stripe_dispute = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=order.subtotal_amount + order.tax_amount,
            balance_transactions=[],
        )
        await dispute_service.upsert_from_stripe(session, stripe_dispute)
        webhook_send_spy.reset_mock()

        await dispute_service.upsert_from_stripe(session, stripe_dispute)

        webhook_send_spy.assert_not_awaited()


@pytest.mark.anyio
class TestUpsertFromChargebackStop:
    async def test_not_existing_order(
        self, session: AsyncSession, mocker: MockerFixture
    ) -> None:
        charge_id = "STRIPE_CHARGE_ID"
        payment_intent_id = "STRIPE_PAYMENT_INTENT_ID"
        payment_intent = build_stripe_payment_intent(
            id=payment_intent_id, latest_charge=charge_id
        )
        mocker.patch(
            "polar.dispute.service.stripe_service.get_payment_intent",
            return_value=payment_intent,
        )

        alert = build_chargeback_stop_alert(
            integration_transaction_id=payment_intent_id
        )

        with pytest.raises(DisputePaymentNotFoundError):
            await dispute_service.upsert_from_chargeback_stop(session, alert)

    async def test_late_alert_does_not_downgrade_escalated_dispute(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        """A ChargebackStop alert that lags behind Stripe must not de-escalate a
        dispute Stripe has already opened: it's no longer an early warning."""
        order = await create_order(
            save_fixture, customer=customer, subtotal_amount=1000, tax_amount=200
        )
        charge_id = "STRIPE_CHARGE_ID"
        payment_intent_id = "STRIPE_PAYMENT_INTENT_ID"
        payment = await create_payment(
            save_fixture, organization, amount=1200, order=order, processor_id=charge_id
        )
        # Stripe already opened the dispute, so it carries a processor id and a
        # live (non-early) status before the alert arrives.
        dispute = await create_dispute(
            save_fixture,
            order,
            payment,
            status=DisputeStatus.needs_response,
            amount=1000,
            tax_amount=200,
            currency="usd",
            payment_processor_id="STRIPE_DISPUTE_ID",
        )
        payment_intent = build_stripe_payment_intent(
            id=payment_intent_id, latest_charge=charge_id
        )
        mocker.patch(
            "polar.dispute.service.stripe_service.get_payment_intent",
            return_value=payment_intent,
        )

        alert = build_chargeback_stop_alert(
            integration_transaction_id=payment_intent_id,
            transaction_refund_outcome="NOT_REFUNDED",
            transaction_amount_in_cents=1200,
            transaction_currency_code="usd",
        )

        updated_dispute = await dispute_service.upsert_from_chargeback_stop(
            session, alert
        )

        assert updated_dispute.id == dispute.id
        assert updated_dispute.status == DisputeStatus.needs_response
        assert updated_dispute.payment_processor_id == "STRIPE_DISPUTE_ID"
        # The alert is still recorded against the existing dispute.
        assert (
            updated_dispute.dispute_alert_processor
            == DisputeAlertProcessor.chargeback_stop
        )
        assert updated_dispute.dispute_alert_processor_id == alert["id"]

    async def test_new_not_refunded(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        order = await create_order(
            save_fixture, customer=customer, subtotal_amount=1000, tax_amount=200
        )
        charge_id = "STRIPE_CHARGE_ID"
        payment_intent_id = "STRIPE_PAYMENT_INTENT_ID"
        payment = await create_payment(
            save_fixture, organization, amount=1200, order=order, processor_id=charge_id
        )
        payment_intent = build_stripe_payment_intent(
            id=payment_intent_id, latest_charge=charge_id
        )
        mocker.patch(
            "polar.dispute.service.stripe_service.get_payment_intent",
            return_value=payment_intent,
        )

        alert = build_chargeback_stop_alert(
            integration_transaction_id=payment_intent_id,
            transaction_refund_outcome="NOT_REFUNDED",
            transaction_amount_in_cents=1200,
            transaction_currency_code="usd",
        )

        dispute = await dispute_service.upsert_from_chargeback_stop(session, alert)

        assert dispute.status == DisputeStatus.early_warning
        assert dispute.payment_processor == PaymentProcessor.stripe
        assert dispute.payment_processor_id is None
        assert dispute.dispute_alert_processor == DisputeAlertProcessor.chargeback_stop
        assert dispute.dispute_alert_processor_id == alert["id"]
        assert dispute.amount == 1000
        assert dispute.tax_amount == 200
        assert dispute.currency == "usd"
        assert dispute.order == order
        assert dispute.payment == payment

    async def test_new_refunded(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        order = await create_order(
            save_fixture, customer=customer, subtotal_amount=1000, tax_amount=200
        )
        charge_id = "STRIPE_CHARGE_ID"
        payment_intent_id = "STRIPE_PAYMENT_INTENT_ID"
        payment = await create_payment(
            save_fixture, organization, amount=1200, order=order, processor_id=charge_id
        )
        payment_intent = build_stripe_payment_intent(
            id=payment_intent_id, latest_charge=charge_id
        )
        mocker.patch(
            "polar.dispute.service.stripe_service.get_payment_intent",
            return_value=payment_intent,
        )

        alert = build_chargeback_stop_alert(
            integration_transaction_id=payment_intent_id,
            transaction_refund_outcome="REFUNDED",
            transaction_amount_in_cents=1200,
            transaction_currency_code="USD",
        )

        dispute = await dispute_service.upsert_from_chargeback_stop(session, alert)

        assert dispute.status == DisputeStatus.prevented
        assert dispute.payment_processor == PaymentProcessor.stripe
        assert dispute.payment_processor_id is None
        assert dispute.dispute_alert_processor == DisputeAlertProcessor.chargeback_stop
        assert dispute.dispute_alert_processor_id == alert["id"]
        assert dispute.amount == 1000
        assert dispute.tax_amount == 200
        assert dispute.currency == "usd"
        assert dispute.order == order
        assert dispute.payment == payment

    async def test_prevented_cancels_subscription(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        product: Product,
        mocker: MockerFixture,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        order = await create_order(
            save_fixture,
            customer=customer,
            product=product,
            subscription=subscription,
            subtotal_amount=1000,
            tax_amount=200,
        )
        charge_id = "STRIPE_CHARGE_ID"
        payment_intent_id = "STRIPE_PAYMENT_INTENT_ID"
        await create_payment(
            save_fixture, organization, amount=1200, order=order, processor_id=charge_id
        )
        payment_intent = build_stripe_payment_intent(
            id=payment_intent_id, latest_charge=charge_id
        )
        mocker.patch(
            "polar.dispute.service.stripe_service.get_payment_intent",
            return_value=payment_intent,
        )

        alert = build_chargeback_stop_alert(
            integration_transaction_id=payment_intent_id,
            transaction_refund_outcome="REFUNDED",
            transaction_amount_in_cents=1200,
            transaction_currency_code="USD",
        )

        dispute = await dispute_service.upsert_from_chargeback_stop(session, alert)

        assert dispute.status == DisputeStatus.prevented
        assert subscription.status == "canceled"

    async def test_prevented_revokes_benefits(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        product_one_time: Product,
        benefit_grant_service_mock: MagicMock,
        mocker: MockerFixture,
    ) -> None:
        order = await create_order(
            save_fixture,
            customer=customer,
            product=product_one_time,
            subtotal_amount=1000,
            tax_amount=200,
        )
        charge_id = "STRIPE_CHARGE_ID"
        payment_intent_id = "STRIPE_PAYMENT_INTENT_ID"
        await create_payment(
            save_fixture, organization, amount=1200, order=order, processor_id=charge_id
        )
        payment_intent = build_stripe_payment_intent(
            id=payment_intent_id, latest_charge=charge_id
        )
        mocker.patch(
            "polar.dispute.service.stripe_service.get_payment_intent",
            return_value=payment_intent,
        )

        alert = build_chargeback_stop_alert(
            integration_transaction_id=payment_intent_id,
            transaction_refund_outcome="REFUNDED",
            transaction_amount_in_cents=1200,
            transaction_currency_code="USD",
        )

        dispute = await dispute_service.upsert_from_chargeback_stop(session, alert)

        assert dispute.status == DisputeStatus.prevented
        benefit_grant_service_mock.enqueue_benefits_grants.assert_awaited_once_with(
            session,
            task="revoke",
            customer=customer,
            product=product_one_time,
            order=order,
        )

    async def test_prevented_revokes_benefits_deleted_customer(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        product_one_time: Product,
        benefit_grant_service_mock: MagicMock,
        mocker: MockerFixture,
    ) -> None:
        order = await create_order(
            save_fixture,
            customer=customer,
            product=product_one_time,
            subtotal_amount=1000,
            tax_amount=200,
        )
        charge_id = "STRIPE_CHARGE_ID"
        payment_intent_id = "STRIPE_PAYMENT_INTENT_ID"
        await create_payment(
            save_fixture, organization, amount=1200, order=order, processor_id=charge_id
        )
        payment_intent = build_stripe_payment_intent(
            id=payment_intent_id, latest_charge=charge_id
        )
        mocker.patch(
            "polar.dispute.service.stripe_service.get_payment_intent",
            return_value=payment_intent,
        )

        customer.set_deleted_at()
        await save_fixture(customer)

        alert = build_chargeback_stop_alert(
            integration_transaction_id=payment_intent_id,
            transaction_refund_outcome="REFUNDED",
            transaction_amount_in_cents=1200,
            transaction_currency_code="USD",
        )

        dispute = await dispute_service.upsert_from_chargeback_stop(session, alert)

        assert dispute.status == DisputeStatus.prevented
        benefit_grant_service_mock.enqueue_benefits_grants.assert_awaited_once_with(
            session,
            task="revoke",
            customer=customer,
            product=product_one_time,
            order=order,
        )

    async def test_already_prevented_does_not_revoke_again(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        payment_intent_id = "STRIPE_PAYMENT_INTENT_ID"
        payment = await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        await create_dispute(
            save_fixture,
            order,
            payment,
            status=DisputeStatus.prevented,
            alert_processor=DisputeAlertProcessor.chargeback_stop,
            alert_processor_id="CHARGEBACK_STOP_ALERT_ID",
        )
        payment_intent = build_stripe_payment_intent(
            id=payment_intent_id, latest_charge=charge_id
        )
        mocker.patch(
            "polar.dispute.service.stripe_service.get_payment_intent",
            return_value=payment_intent,
        )
        revoke_mock = mocker.patch.object(
            dispute_service, "_revoke", new_callable=AsyncMock
        )

        alert = build_chargeback_stop_alert(
            id="CHARGEBACK_STOP_ALERT_ID",
            integration_transaction_id=payment_intent_id,
            transaction_refund_outcome="REFUNDED",
        )

        updated_dispute = await dispute_service.upsert_from_chargeback_stop(
            session, alert
        )

        assert updated_dispute.status == DisputeStatus.prevented
        revoke_mock.assert_not_awaited()

    async def test_update_existing_dispute(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        payment_intent_id = "STRIPE_PAYMENT_INTENT_ID"
        payment = await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        dispute = await create_dispute(
            save_fixture, order, payment, payment_processor_id="STRIPE_DISPUTE_ID"
        )
        payment_intent = build_stripe_payment_intent(
            id=payment_intent_id, latest_charge=charge_id
        )
        mocker.patch(
            "polar.dispute.service.stripe_service.get_payment_intent",
            return_value=payment_intent,
        )

        alert = build_chargeback_stop_alert(
            id="CHARGEBACK_STOP_ALERT_ID",
            integration_transaction_id=payment_intent_id,
            transaction_refund_outcome="REFUNDED",
        )

        updated_dispute = await dispute_service.upsert_from_chargeback_stop(
            session, alert
        )

        assert updated_dispute.id == dispute.id
        assert updated_dispute.status == DisputeStatus.prevented
        assert (
            updated_dispute.dispute_alert_processor
            == DisputeAlertProcessor.chargeback_stop
        )
        assert updated_dispute.dispute_alert_processor_id == alert["id"]

    async def test_prevented_closes_the_open_case(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        payment_intent_id = "STRIPE_PAYMENT_INTENT_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        amount = order.subtotal_amount + order.tax_amount
        needs_response = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=amount,
            balance_transactions=[],
        )
        await dispute_service.upsert_from_stripe(session, needs_response)

        payment_intent = build_stripe_payment_intent(
            id=payment_intent_id, latest_charge=charge_id
        )
        mocker.patch(
            "polar.dispute.service.stripe_service.get_payment_intent",
            return_value=payment_intent,
        )
        alert = build_chargeback_stop_alert(
            integration_transaction_id=payment_intent_id,
            transaction_refund_outcome="REFUNDED",
            transaction_amount_in_cents=amount,
        )

        dispute = await dispute_service.upsert_from_chargeback_stop(session, alert)

        assert dispute.status == DisputeStatus.prevented
        case = await dispute_case_service.get_case(session, dispute)
        assert case is not None
        assert not await dispute_case_service.is_open(session, case)
        types = await _message_types(session, case)
        assert types.count(SupportCaseMessageType.dispute_prevented) == 1
        assert types.index(SupportCaseMessageType.dispute_prevented) < types.index(
            SupportCaseMessageType.closed
        )

    async def test_retracted_alert_does_not_prevent(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        mocker: MockerFixture,
    ) -> None:
        order = await create_order(save_fixture, customer=customer)
        charge_id = "STRIPE_CHARGE_ID"
        payment_intent_id = "STRIPE_PAYMENT_INTENT_ID"
        await create_payment(
            save_fixture, organization, order=order, processor_id=charge_id
        )
        amount = order.subtotal_amount + order.tax_amount
        needs_response = build_stripe_dispute(
            status="needs_response",
            charge_id=charge_id,
            amount=amount,
            balance_transactions=[],
        )
        await dispute_service.upsert_from_stripe(session, needs_response)

        payment_intent = build_stripe_payment_intent(
            id=payment_intent_id, latest_charge=charge_id
        )
        mocker.patch(
            "polar.dispute.service.stripe_service.get_payment_intent",
            return_value=payment_intent,
        )
        alert = build_chargeback_stop_alert(
            status="INVALID",
            integration_transaction_id=payment_intent_id,
            transaction_refund_outcome="REFUNDED",
            transaction_amount_in_cents=amount,
        )

        dispute = await dispute_service.upsert_from_chargeback_stop(session, alert)

        assert dispute.status == DisputeStatus.needs_response
        case = await dispute_case_service.get_case(session, dispute)
        assert case is not None
        assert await dispute_case_service.is_open(session, case)

    async def test_unlinked_transaction(
        self, session: AsyncSession, mocker: MockerFixture
    ) -> None:
        get_payment_intent_mock = mocker.patch(
            "polar.dispute.service.stripe_service.get_payment_intent"
        )
        alert = build_chargeback_stop_alert(integration_transaction_id=None)

        with pytest.raises(DisputeAlertTransactionNotLinkedError):
            await dispute_service.upsert_from_chargeback_stop(session, alert)

        get_payment_intent_mock.assert_not_called()


@pytest.mark.anyio
class TestUpsertFromChargebackStopWebhook:
    async def test_new_sends_created(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        mocker: MockerFixture,
        webhook_send_spy: AsyncMock,
    ) -> None:
        order = await create_order(
            save_fixture, customer=customer, subtotal_amount=1000, tax_amount=200
        )
        charge_id = "STRIPE_CHARGE_ID"
        payment_intent_id = "STRIPE_PAYMENT_INTENT_ID"
        await create_payment(
            save_fixture, organization, amount=1200, order=order, processor_id=charge_id
        )
        mocker.patch(
            "polar.dispute.service.stripe_service.get_payment_intent",
            return_value=build_stripe_payment_intent(
                id=payment_intent_id, latest_charge=charge_id
            ),
        )
        alert = build_chargeback_stop_alert(
            integration_transaction_id=payment_intent_id,
            transaction_refund_outcome="NOT_REFUNDED",
            transaction_amount_in_cents=1200,
            transaction_currency_code="usd",
        )

        dispute = await dispute_service.upsert_from_chargeback_stop(session, alert)

        webhook_send_spy.assert_awaited_once_with(
            session, organization, WebhookEventType.dispute_created, dispute
        )

    async def test_prevented_sends_updated(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        mocker: MockerFixture,
        webhook_send_spy: AsyncMock,
    ) -> None:
        order = await create_order(
            save_fixture, customer=customer, subtotal_amount=1000, tax_amount=200
        )
        charge_id = "STRIPE_CHARGE_ID"
        payment_intent_id = "STRIPE_PAYMENT_INTENT_ID"
        await create_payment(
            save_fixture, organization, amount=1200, order=order, processor_id=charge_id
        )
        mocker.patch(
            "polar.dispute.service.stripe_service.get_payment_intent",
            return_value=build_stripe_payment_intent(
                id=payment_intent_id, latest_charge=charge_id
            ),
        )
        not_refunded = build_chargeback_stop_alert(
            integration_transaction_id=payment_intent_id,
            transaction_refund_outcome="NOT_REFUNDED",
            transaction_amount_in_cents=1200,
            transaction_currency_code="usd",
        )
        await dispute_service.upsert_from_chargeback_stop(session, not_refunded)
        webhook_send_spy.reset_mock()

        refunded = build_chargeback_stop_alert(
            integration_transaction_id=payment_intent_id,
            transaction_refund_outcome="REFUNDED",
            transaction_amount_in_cents=1200,
            transaction_currency_code="usd",
        )
        dispute = await dispute_service.upsert_from_chargeback_stop(session, refunded)

        assert dispute.status == DisputeStatus.prevented
        webhook_send_spy.assert_awaited_once_with(
            session, organization, WebhookEventType.dispute_updated, dispute
        )


@pytest.mark.anyio
class TestAccept:
    async def test_concedes_and_marks_lost(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        product: Product,
        dispute_transaction_service_mock: MagicMock,
        benefit_grant_service_mock: MagicMock,
    ) -> None:
        order = await create_order(save_fixture, customer=customer, product=product)
        payment = await create_payment(save_fixture, organization, order=order)
        dispute = await create_dispute(save_fixture, order, payment)
        case = await dispute_case_service.open_case(
            session, dispute, organization=organization
        )

        close_mock = mocker.patch("polar.dispute.service.stripe_service.close_dispute")
        close_mock.return_value = build_stripe_dispute(
            status="lost", balance_transactions=[]
        )

        result = await dispute_service.accept(session, dispute)

        # Conceded with the processor, settled as lost.
        close_mock.assert_awaited_once_with(dispute.payment_processor_id)
        assert result.status == DisputeStatus.lost
        # Both the merchant's decision and the resulting loss land on the thread.
        message_types = {
            message.type
            for message in await SupportCaseMessageRepository.from_session(
                session
            ).list_by_case(case.id, visible_to=None)
        }
        assert SupportCaseMessageType.merchant_accepted in message_types
        assert SupportCaseMessageType.dispute_lost in message_types

    async def test_raises_when_not_awaiting_response(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        order = await create_order(save_fixture, customer=customer, product=product)
        payment = await create_payment(save_fixture, organization, order=order)
        dispute = await create_dispute(
            save_fixture, order, payment, status=DisputeStatus.under_review
        )
        close_mock = mocker.patch("polar.dispute.service.stripe_service.close_dispute")

        with pytest.raises(DisputeNotOpenError):
            await dispute_service.accept(session, dispute)

        close_mock.assert_not_awaited()


async def _eligible_dispute(
    save_fixture: SaveFixture,
    organization: Organization,
    customer: Customer,
    product: Product,
    *,
    threshold: int | None = 2500,
    disputes_enabled: bool = True,
    auto_accept_enabled: bool = True,
    amount: int = 1000,
    currency: str = "usd",
    exchange_rate: float | None = 1.0,
    status: DisputeStatus = DisputeStatus.needs_response,
    alert_processor: DisputeAlertProcessor | None = None,
) -> Dispute:
    organization.feature_settings = {
        "disputes_enabled": disputes_enabled,
        "dispute_auto_accept_enabled": auto_accept_enabled,
    }
    organization.dispute_settings = {"auto_accept_below_amount": threshold}
    await save_fixture(organization)

    order = await create_order(save_fixture, customer=customer, product=product)
    payment = await create_payment(
        save_fixture, organization, order=order, processor_id="STRIPE_CHARGE_ID"
    )
    transaction = await create_payment_transaction(save_fixture, order=order)
    transaction.exchange_rate = exchange_rate
    await save_fixture(transaction)

    return await create_dispute(
        save_fixture,
        order,
        payment,
        status=status,
        amount=amount,
        currency=currency,
        alert_processor=alert_processor,
        alert_processor_id="ALERT_ID" if alert_processor else None,
    )


@pytest.fixture
def balance_mock(mocker: MockerFixture) -> MagicMock:
    """Account balance the guard reads, in settlement currency."""
    summary = MagicMock()
    summary.balance.amount = 100_000
    mock = mocker.patch("polar.dispute.service.transaction_service.get_summary")
    mock.return_value = summary
    return mock


@pytest.fixture
async def organization_with_account(
    save_fixture: SaveFixture, organization: Organization, user: User
) -> Organization:
    account = await create_account(save_fixture, user)
    organization.account = account
    await save_fixture(organization)
    return organization


@pytest.mark.anyio
class TestAutoAcceptApplies:
    async def test_under_threshold(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization_with_account: Organization,
        customer: Customer,
        product: Product,
        balance_mock: MagicMock,
    ) -> None:
        dispute = await _eligible_dispute(
            save_fixture, organization_with_account, customer, product
        )

        assert await dispute_service.auto_accept_applies(session, dispute) is True

    async def test_at_threshold(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization_with_account: Organization,
        customer: Customer,
        product: Product,
        balance_mock: MagicMock,
    ) -> None:
        dispute = await _eligible_dispute(
            save_fixture, organization_with_account, customer, product, amount=2500
        )

        assert await dispute_service.auto_accept_applies(session, dispute) is False

    async def test_foreign_currency_converts_under_threshold(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization_with_account: Organization,
        customer: Customer,
        product: Product,
        balance_mock: MagicMock,
    ) -> None:
        # ¥300,000 at 0.0065 settles near $19.50, under a $25 threshold.
        dispute = await _eligible_dispute(
            save_fixture,
            organization_with_account,
            customer,
            product,
            amount=300_000,
            currency="jpy",
            exchange_rate=0.0065,
        )

        assert await dispute_service.auto_accept_applies(session, dispute) is True

    async def test_foreign_currency_converts_over_threshold(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization_with_account: Organization,
        customer: Customer,
        product: Product,
        balance_mock: MagicMock,
    ) -> None:
        dispute = await _eligible_dispute(
            save_fixture,
            organization_with_account,
            customer,
            product,
            amount=500_000,
            currency="jpy",
            exchange_rate=0.0065,
        )

        assert await dispute_service.auto_accept_applies(session, dispute) is False

    async def test_no_exchange_rate(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization_with_account: Organization,
        customer: Customer,
        product: Product,
        balance_mock: MagicMock,
    ) -> None:
        dispute = await _eligible_dispute(
            save_fixture,
            organization_with_account,
            customer,
            product,
            exchange_rate=None,
        )

        assert await dispute_service.auto_accept_applies(session, dispute) is False

    async def test_no_threshold(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization_with_account: Organization,
        customer: Customer,
        product: Product,
        balance_mock: MagicMock,
    ) -> None:
        dispute = await _eligible_dispute(
            save_fixture, organization_with_account, customer, product, threshold=None
        )

        assert await dispute_service.auto_accept_applies(session, dispute) is False

    async def test_auto_accept_flag_off(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization_with_account: Organization,
        customer: Customer,
        product: Product,
        balance_mock: MagicMock,
    ) -> None:
        dispute = await _eligible_dispute(
            save_fixture,
            organization_with_account,
            customer,
            product,
            auto_accept_enabled=False,
        )

        assert await dispute_service.auto_accept_applies(session, dispute) is False

    async def test_disputes_flag_off(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization_with_account: Organization,
        customer: Customer,
        product: Product,
        balance_mock: MagicMock,
    ) -> None:
        dispute = await _eligible_dispute(
            save_fixture,
            organization_with_account,
            customer,
            product,
            disputes_enabled=False,
        )

        assert await dispute_service.auto_accept_applies(session, dispute) is False

    async def test_balance_below_dispute(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization_with_account: Organization,
        customer: Customer,
        product: Product,
        balance_mock: MagicMock,
    ) -> None:
        balance_mock.return_value.balance.amount = 500
        dispute = await _eligible_dispute(
            save_fixture, organization_with_account, customer, product
        )

        assert await dispute_service.auto_accept_applies(session, dispute) is False

    async def test_chargeback_stop_covered(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization_with_account: Organization,
        customer: Customer,
        product: Product,
        balance_mock: MagicMock,
    ) -> None:
        dispute = await _eligible_dispute(
            save_fixture,
            organization_with_account,
            customer,
            product,
            alert_processor=DisputeAlertProcessor.chargeback_stop,
        )

        assert await dispute_service.auto_accept_applies(session, dispute) is False

    @pytest.mark.parametrize(
        "status",
        [
            DisputeStatus.early_warning,
            DisputeStatus.under_review,
            DisputeStatus.prevented,
            DisputeStatus.lost,
            DisputeStatus.won,
        ],
    )
    async def test_not_awaiting_response(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization_with_account: Organization,
        customer: Customer,
        product: Product,
        balance_mock: MagicMock,
        status: DisputeStatus,
    ) -> None:
        dispute = await _eligible_dispute(
            save_fixture, organization_with_account, customer, product, status=status
        )

        assert await dispute_service.auto_accept_applies(session, dispute) is False


@pytest.mark.anyio
class TestAnnounceAutoAccept:
    async def test_announces_when_eligible(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization_with_account: Organization,
        customer: Customer,
        product: Product,
        balance_mock: MagicMock,
    ) -> None:
        dispute = await _eligible_dispute(
            save_fixture, organization_with_account, customer, product
        )
        stripe_dispute = build_stripe_dispute(
            status="needs_response",
            charge_id="STRIPE_CHARGE_ID",
            balance_transactions=[],
        )

        await dispute_service.upsert_from_stripe(session, stripe_dispute)

        case = await dispute_case_service.get_case(session, dispute)
        assert case is not None
        assert (
            SupportCaseMessageType.dispute_auto_accept_scheduled
            in await _message_types(session, case)
        )

    async def test_silent_when_ineligible(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization_with_account: Organization,
        customer: Customer,
        product: Product,
        balance_mock: MagicMock,
    ) -> None:
        dispute = await _eligible_dispute(
            save_fixture, organization_with_account, customer, product, threshold=None
        )
        stripe_dispute = build_stripe_dispute(
            status="needs_response",
            charge_id="STRIPE_CHARGE_ID",
            balance_transactions=[],
        )

        await dispute_service.upsert_from_stripe(session, stripe_dispute)

        case = await dispute_case_service.get_case(session, dispute)
        assert case is not None
        assert (
            SupportCaseMessageType.dispute_auto_accept_scheduled
            not in await _message_types(session, case)
        )


@pytest.mark.anyio
class TestAutoAcceptCancelledByReply:
    async def test_merchant_reply_blocks_and_retracts(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization_with_account: Organization,
        customer: Customer,
        product: Product,
        balance_mock: MagicMock,
    ) -> None:
        mocker.patch("polar.dispute.dispute_case.enqueue_job")
        dispute = await _eligible_dispute(
            save_fixture, organization_with_account, customer, product
        )
        stripe_dispute = build_stripe_dispute(
            status="needs_response",
            charge_id="STRIPE_CHARGE_ID",
            balance_transactions=[],
        )
        await dispute_service.upsert_from_stripe(session, stripe_dispute)
        case = await dispute_case_service.get_case(session, dispute)
        assert case is not None

        await dispute_case_service.add_reply(
            session,
            case,
            DisputeSupportCaseMessageCreate(
                type=SupportCaseType.dispute, body="We're fighting this one."
            ),
            author_kind=SupportCaseMessageAuthorKind.merchant,
        )

        assert (
            SupportCaseMessageType.dispute_auto_accept_canceled
            in await _message_types(session, case)
        )
        assert await dispute_service.auto_accept_applies(session, dispute) is False

    async def test_no_retraction_without_announcement(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization_with_account: Organization,
        customer: Customer,
        product: Product,
        balance_mock: MagicMock,
    ) -> None:
        mocker.patch("polar.dispute.dispute_case.enqueue_job")
        dispute = await _eligible_dispute(
            save_fixture, organization_with_account, customer, product, threshold=None
        )
        stripe_dispute = build_stripe_dispute(
            status="needs_response",
            charge_id="STRIPE_CHARGE_ID",
            balance_transactions=[],
        )
        await dispute_service.upsert_from_stripe(session, stripe_dispute)
        case = await dispute_case_service.get_case(session, dispute)
        assert case is not None

        await dispute_case_service.add_reply(
            session,
            case,
            DisputeSupportCaseMessageCreate(
                type=SupportCaseType.dispute, body="Any update?"
            ),
            author_kind=SupportCaseMessageAuthorKind.merchant,
        )

        assert (
            SupportCaseMessageType.dispute_auto_accept_canceled
            not in await _message_types(session, case)
        )
