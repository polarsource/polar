import uuid
from datetime import timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
import stripe as stripe_lib
from httpx2 import AsyncClient, Response
from pytest_mock import MockerFixture

from polar.customer_seat.service import SeatService
from polar.enums import TaxProcessor
from polar.integrations.stripe.service import StripeService
from polar.kit.address import Address, CountryAlpha2
from polar.kit.utils import utc_now
from polar.models import (
    Customer,
    Order,
    Organization,
    Product,
    Transaction,
)
from polar.models.dispute import DisputeAlertProcessor
from polar.models.order import OrderStatus
from polar.models.refund import RefundReason, RefundStatus
from polar.models.webhook_endpoint import WebhookEventType
from polar.order.repository import OrderRepository
from polar.order.service import order as order_service
from polar.postgres import AsyncSession
from polar.refund.repository import RefundRepository
from polar.refund.schemas import RefundCreate
from polar.refund.service import (
    MissingRelatedDispute,
    RefundedAlready,
    RefundPaymentTransactionNotFound,
    RefundPendingCreation,
)
from polar.refund.service import refund as refund_service
from polar.tax.calculation import TaxCalculationService, tax_calculation
from polar.tax.calculation.base import AlreadyRevertedError
from polar.wallet.service import wallet as wallet_service
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_dispute,
    create_order,
    create_order_and_payment,
    create_payment,
    create_product,
    create_refund,
    create_wallet_billing,
)
from tests.fixtures.stripe import build_stripe_refund


@pytest.fixture(autouse=True)
def stripe_service_mock(mocker: MockerFixture) -> MagicMock:
    mock = MagicMock(spec=StripeService)
    mocker.patch("polar.refund.service.stripe_service", new=mock)
    return mock


@pytest.fixture(autouse=True)
def tax_calculation_service_service_mock(mocker: MockerFixture) -> MagicMock:
    mock = MagicMock(spec=TaxCalculationService)
    mocker.patch("polar.refund.service.tax_calculation_service", new=mock)
    return mock


@pytest.fixture(autouse=True)
def refund_transaction_service_mock(mocker: MockerFixture) -> MagicMock:
    mock = mocker.patch(
        "polar.refund.service.refund_transaction_service", autospec=True
    )
    return mock


def assert_order_updated_webhook_called(send_webhook_mock: MagicMock) -> None:
    """Helper to verify that order.updated webhook was sent."""
    calls = send_webhook_mock.call_args_list
    order_updated_calls = [
        call
        for call in calls
        if len(call[0]) > 2 and call[0][2] == WebhookEventType.order_updated
    ]
    assert len(order_updated_calls) >= 1, "order.updated webhook should be called"


class StripeRefund:
    async def calculate_and_create(
        self,
        client: AsyncClient,
        stripe_service_mock: MagicMock,
        order: Order,
        payment: Transaction,
        create_schema: RefundCreate,
    ) -> Response:
        refund_amount = create_schema.amount
        refund_tax_amount = order.calculate_refunded_tax_from_subtotal(refund_amount)
        return await self.create(
            client,
            stripe_service_mock,
            order,
            payment,
            create_schema,
            refund_amount=refund_amount,
            refund_tax_amount=refund_tax_amount,
        )

    async def create(
        self,
        client: AsyncClient,
        stripe_service_mock: MagicMock,
        order: Order,
        payment: Transaction,
        create_schema: RefundCreate,
        *,
        refund_amount: int,
        refund_tax_amount: int,
    ) -> Response:
        if not payment.charge_id:
            raise RuntimeError()

        stripe_refund = build_stripe_refund(
            amount=(refund_amount + refund_tax_amount),
            charge_id=payment.charge_id,
        )
        stripe_service_mock.create_refund.return_value = stripe_refund
        response = await client.post(
            "/v1/refunds/",
            json={
                "order_id": str(create_schema.order_id),
                "reason": str(create_schema.reason),
                "amount": refund_amount,
            },
        )
        return response

    async def create_and_assert(
        self,
        client: AsyncClient,
        stripe_service_mock: MagicMock,
        order: Order,
        payment: Transaction,
        create_schema: RefundCreate,
        expected: dict[str, Any] | None = None,
    ) -> Response:
        if expected is None:
            expected = {}
        response = await self.calculate_and_create(
            client,
            stripe_service_mock,
            order,
            payment,
            create_schema,
        )

        assert response.status_code == 201
        if not expected:
            return response

        data = response.json()
        for k, v in expected.items():
            assert data[k] == v

        return response

    async def create_order_refund(
        self,
        session: AsyncSession,
        client: AsyncClient,
        stripe_service_mock: MagicMock,
        order: Order,
        payment: Transaction,
        *,
        amount: int,
        tax: int,
    ) -> tuple[Order, Response]:
        refunded_amount = order.refunded_amount
        refunded_tax_amount = order.refunded_tax_amount

        response = await self.create_and_assert(
            client,
            stripe_service_mock,
            order,
            payment,
            RefundCreate(
                order_id=order.id,
                reason=RefundReason.service_disruption,
                amount=amount,
                comment=None,
                revoke_benefits=False,
            ),
            expected={
                "status": "succeeded",
                "reason": "service_disruption",
                "amount": amount,
                # Refunds round down to closest cent (conservative in aggregate)
                "tax_amount": tax,
            },
        )
        refunded_amount += amount
        refunded_tax_amount += tax

        order_repository = OrderRepository.from_session(session)
        updated = await order_repository.get_by_id(order.id)
        assert updated is not None

        assert updated.refunded_amount == refunded_amount
        assert updated.refunded_tax_amount == refunded_tax_amount
        return updated, response


@pytest.mark.anyio
class TestCreate(StripeRefund):
    async def test_missing_payment_transaction(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        await session.delete(transaction)

        with pytest.raises(RefundPaymentTransactionNotFound) as exc_info:
            await refund_service.create(
                session,
                order,
                amount=1000,
                tax_amount=250,
                reason=RefundReason.service_disruption,
            )

        assert exc_info.value.payment_id == payment.id
        assert exc_info.value.message == (
            f"Payment transaction not found for payment: {payment.id}"
        )

    async def test_create_repeatedly(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        stripe_service_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        # Complex Swedish order. $99.9 with 25% VAT = $24.75
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )

        assert order.refunded_amount == 0
        assert order.refunded_tax_amount == 0

        stripe_error = stripe_lib.InvalidRequestError(
            "Charge py_XX has already been refunded.",
            param=None,
            code="charge_already_refunded",
        )
        stripe_service_mock.create_refund.side_effect = stripe_error

        # Raised by us or Stripe, e.g attempting a POST request in a quick loop
        with pytest.raises(RefundedAlready):
            await refund_service.create(
                session,
                order,
                amount=1000,
                tax_amount=250,
                reason=RefundReason.service_disruption,
            )

        order_repository = OrderRepository.from_session(session)
        updated_order = await order_repository.get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.refunded_amount == 0
        assert updated_order.refunded_tax_amount == 0

    async def test_retry_after_rollback(
        self,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        order, payment, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        order_id = order.id
        order_repository = OrderRepository.from_session(session)
        stripe_refund = build_stripe_refund(amount=125, charge_id=payment.processor_id)
        next_stripe_refund = build_stripe_refund(
            amount=125, charge_id=payment.processor_id
        )
        stripe_service_mock.create_refund.side_effect = [
            stripe_refund,
            stripe_refund,
            next_stripe_refund,
        ]

        async def create_partial_refund() -> None:
            order = await order_repository.get_by_id(
                order_id, options=order_repository.get_eager_options()
            )
            assert order is not None
            await refund_service.create(
                session,
                order,
                amount=100,
                tax_amount=25,
                reason=RefundReason.customer_request,
            )

        nested = await session.begin_nested()
        await create_partial_refund()
        await nested.rollback()
        await create_partial_refund()
        await create_partial_refund()

        original, retry, next_refund = stripe_service_mock.create_refund.call_args_list
        assert original == retry
        assert (
            original.kwargs["idempotency_key"] != next_refund.kwargs["idempotency_key"]
        )

    async def test_concurrent_creation(
        self,
        mocker: MockerFixture,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        order, payment, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        stripe_service_mock.create_refund.return_value = build_stripe_refund(
            amount=125, charge_id=payment.processor_id
        )
        # Neither request sees the refund of the other when it counts them.
        mocker.patch.object(RefundRepository, "get_all_by_order", return_value=[])

        refund_ids = []
        for _ in range(2):
            refund = await refund_service.create(
                session,
                order,
                amount=100,
                tax_amount=25,
                reason=RefundReason.customer_request,
            )
            refund_ids.append(refund.id)
            session.expunge(refund)

        assert refund_ids[0] == refund_ids[1]
        assert order.refunded_amount == 100
        assert order.refunded_tax_amount == 25

    async def test_retry_with_different_parameters(
        self,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        order, _, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        stripe_service_mock.create_refund.side_effect = stripe_lib.IdempotencyError()

        with pytest.raises(RefundPendingCreation):
            await refund_service.create(
                session,
                order,
                amount=100,
                tax_amount=25,
                reason=RefundReason.duplicate,
            )

    @pytest.mark.parametrize(
        (
            "initial_balance",
            "order_amount",
            "order_tax_amount",
            "refund_amount",
            "expected_balance",
        ),
        [
            pytest.param(500, 1000, 250, 1000, 0, id="full refund within balance"),
            pytest.param(500, 1000, 250, 100, 375, id="partial refund within balance"),
            pytest.param(0, 1000, 250, 1000, 0, id="no balance"),
            pytest.param(-500, 1000, 250, 1000, -500, id="negative balance"),
        ],
    )
    async def test_create_impact_customer_balance(
        self,
        initial_balance: int,
        order_amount: int,
        order_tax_amount: int,
        refund_amount: int,
        expected_balance: int,
        session: AsyncSession,
        stripe_service_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        # Complex Swedish order. $99.9 with 25% VAT = $24.75
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=order_amount,
            tax_amount=order_tax_amount,
        )
        assert order.refunded_amount == 0
        assert order.refunded_tax_amount == 0

        # Create customer balance
        await create_wallet_billing(
            save_fixture,
            customer=customer,
            initial_balance=initial_balance,
        )

        refund_tax_amount = order.calculate_refunded_tax_from_subtotal(refund_amount)

        stripe_refund = build_stripe_refund(
            amount=(refund_amount + refund_tax_amount), charge_id=payment.processor_id
        )
        stripe_service_mock.create_refund.return_value = stripe_refund

        await refund_service.create(
            session,
            order,
            amount=refund_amount,
            tax_amount=refund_tax_amount,
            reason=RefundReason.service_disruption,
        )

        order_repository = OrderRepository.from_session(session)
        updated_order = await order_repository.get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.refunded_amount == refund_amount
        assert updated_order.refunded_tax_amount == refund_tax_amount

        new_balance = await wallet_service.get_billing_wallet_balance(
            session, customer, order.currency
        )
        assert new_balance == expected_balance

    @pytest.mark.parametrize(
        (
            "order_amount",
            "order_tax_amount",
            "order_applied_balance_amount",
            "refund_amount",
            "expected_refunded_amount",
            "expected_refunded_tax_amount",
        ),
        [
            pytest.param(
                1000, 250, 1000, 1000, 1000, 250, id="refund subtotal amount with tax"
            ),
            pytest.param(
                1000,
                250,
                1000,
                2000,
                2000,
                250,
                id="refund subtotal + balance with tax",
            ),
            pytest.param(
                1000, 250, -500, 500, 500, 250, id="full refund with negative balance"
            ),
        ],
    )
    async def test_create_refund_applied_balance(
        self,
        order_amount: int,
        order_tax_amount: int,
        order_applied_balance_amount: int,
        refund_amount: int,
        expected_refunded_amount: int,
        expected_refunded_tax_amount: int,
        session: AsyncSession,
        stripe_service_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=order_amount,
            tax_amount=order_tax_amount,
            applied_balance_amount=order_applied_balance_amount,
        )
        assert (
            payment.amount
            == order_amount + order_tax_amount + order_applied_balance_amount
        )
        assert order.refunded_amount == 0
        assert order.refunded_tax_amount == 0

        refund_tax_amount = order.calculate_refunded_tax_from_subtotal(refund_amount)
        assert refund_tax_amount == expected_refunded_tax_amount

        stripe_refund_amount = refund_amount + refund_tax_amount
        assert stripe_refund_amount <= payment.amount

        stripe_refund = build_stripe_refund(
            amount=stripe_refund_amount, charge_id=payment.processor_id
        )
        stripe_service_mock.create_refund.return_value = stripe_refund

        await refund_service.create(
            session,
            order,
            amount=refund_amount,
            tax_amount=refund_tax_amount,
            reason=RefundReason.service_disruption,
        )

        order_repository = OrderRepository.from_session(session)
        updated_order = await order_repository.get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.refunded_amount == expected_refunded_amount
        assert updated_order.refunded_tax_amount == expected_refunded_tax_amount

    @pytest.mark.parametrize("net_already_refunded", [False, True])
    async def test_valid_tax_only_refund(
        self,
        session: AsyncSession,
        stripe_service_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        net_already_refunded: bool,
    ) -> None:
        order, payment, _transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=100_00,
            tax_amount=20_00,
        )
        stripe_service_mock.create_refund.return_value = build_stripe_refund(
            amount=20_00, charge_id=payment.processor_id
        )
        if net_already_refunded:
            order.update_refunds(order.net_amount, 0)
            await save_fixture(order)

        refund = await refund_service.create(
            session,
            order,
            amount=0,
            tax_amount=20_00,
            reason=RefundReason.other,
        )

        assert refund.status == RefundStatus.succeeded
        assert refund.amount == 0
        assert refund.tax_amount == 20_00
        assert stripe_service_mock.create_refund.call_args.kwargs["amount"] == 20_00

        order_repository = OrderRepository.from_session(session)
        updated_order = await order_repository.get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.refunded_amount == (100_00 if net_already_refunded else 0)
        assert updated_order.refunded_tax_amount == 20_00

    async def test_valid_refunded_tax(
        self,
        session: AsyncSession,
        stripe_service_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=100_00,
            tax_amount=20_00,
        )
        order.update_refunds(refunded_amount=0, refunded_tax_amount=20_00)
        await save_fixture(order)

        stripe_refund = build_stripe_refund(
            amount=100_00, charge_id=payment.processor_id
        )
        stripe_service_mock.create_refund.return_value = stripe_refund

        await refund_service.create(
            session,
            order,
            amount=100_00,
            tax_amount=0,
            reason=RefundReason.service_disruption,
        )

        order_repository = OrderRepository.from_session(session)
        updated_order = await order_repository.get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.refunded_amount == 100_00
        assert updated_order.refunded_tax_amount == 20_00
        assert updated_order.status == OrderStatus.refunded

    async def test_valid_pending(
        self,
        session: AsyncSession,
        refund_transaction_service_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        # Complex Swedish order. $99.9 with 25% VAT = $24.75
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )

        assert order.refunded_amount == 0
        assert order.refunded_tax_amount == 0

        pending_stripe_refund = build_stripe_refund(
            status="pending", amount=100, charge_id=payment.processor_id
        )
        refund = await refund_service.upsert_from_stripe(session, pending_stripe_refund)
        assert refund.status == RefundStatus.pending
        refund_transaction_service_mock.create.assert_not_called()

        order_repository = OrderRepository.from_session(session)
        updated_order = await order_repository.get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.refunded_amount == 0
        assert updated_order.refunded_tax_amount == 0

        succeeded_stripe_refund = build_stripe_refund(
            id=pending_stripe_refund.id,
            status="succeeded",
            amount=100,
            charge_id=payment.processor_id,
        )
        refund = await refund_service.upsert_from_stripe(
            session, succeeded_stripe_refund
        )
        assert refund.status == RefundStatus.succeeded

    async def test_valid_full_refund(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        # Complex Swedish order. $99.9 with 25% VAT = $24.75
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        assert order.refunded_amount == 0
        assert order.refunded_tax_amount == 0

        stripe_refund = build_stripe_refund(
            status="succeeded", amount=1250, charge_id=payment.processor_id
        )
        refund = await refund_service.create_from_stripe(session, stripe_refund)
        assert refund.status == RefundStatus.succeeded

        order_repository = OrderRepository.from_session(session)
        updated_order = await order_repository.get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.status == OrderStatus.refunded
        assert updated_order.refunded_amount == 1000
        assert updated_order.refunded_tax_amount == 250

    async def test_valid_partial_refunds(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        # Complex Swedish order. $99.9 with 25% VAT = $24.75
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        assert order.refunded_amount == 0
        assert order.refunded_tax_amount == 0

        stripe_refund = build_stripe_refund(
            status="succeeded",
            amount=375,  # 300 + 75 in VAT
            charge_id=payment.processor_id,
        )
        refund = await refund_service.create_from_stripe(session, stripe_refund)
        assert refund.status == RefundStatus.succeeded

        order_repository = OrderRepository.from_session(session)
        updated_order = await order_repository.get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.status == OrderStatus.partially_refunded
        assert updated_order.refunded_amount == 300
        assert updated_order.refunded_tax_amount == 75

        stripe_refund = build_stripe_refund(
            status="succeeded",
            amount=375,  # 300 + 75 in VAT
            charge_id=payment.processor_id,
        )
        refund = await refund_service.create_from_stripe(session, stripe_refund)
        assert refund.status == RefundStatus.succeeded

        order_repository = OrderRepository.from_session(session)
        updated_order = await order_repository.get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.status == OrderStatus.partially_refunded
        assert updated_order.refunded_amount == 600
        assert updated_order.refunded_tax_amount == 150

    async def test_from_stripe_valid_refunded_tax(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=100_00,
            tax_amount=20_00,
        )
        order.update_refunds(refunded_amount=0, refunded_tax_amount=20_00)
        await save_fixture(order)

        stripe_refund = build_stripe_refund(
            status="succeeded",
            amount=100_00,
            charge_id=payment.processor_id,
        )
        refund = await refund_service.create_from_stripe(session, stripe_refund)
        assert refund.status == RefundStatus.succeeded
        assert refund.amount == 100_00
        assert refund.tax_amount == 0

        order_repository = OrderRepository.from_session(session)
        updated_order = await order_repository.get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.status == OrderStatus.refunded
        assert updated_order.refunded_amount == 100_00
        assert updated_order.refunded_tax_amount == 20_00

    async def test_missing_related_dispute(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )

        stripe_refund = build_stripe_refund(
            status="succeeded",
            amount=100,
            id="re_stripe_refund_1337",
            charge_id=payment.processor_id,
            metadata={"cbs_related_alert_id": "CHARGEBACK_STOP_ALERT_ID"},
        )

        with pytest.raises(MissingRelatedDispute):
            await refund_service.create_from_stripe(session, stripe_refund)

    async def test_existing_related_dispute(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        dispute = await create_dispute(
            save_fixture,
            order,
            payment,
            payment_processor_id=None,
            alert_processor=DisputeAlertProcessor.chargeback_stop,
            alert_processor_id="CHARGEBACK_STOP_ALERT_ID",
        )

        stripe_refund = build_stripe_refund(
            status="succeeded",
            amount=100,
            id="re_stripe_refund_1337",
            charge_id=payment.processor_id,
            metadata={"cbs_related_alert_id": "CHARGEBACK_STOP_ALERT_ID"},
        )

        refund = await refund_service.create_from_stripe(session, stripe_refund)

        assert refund.reason == RefundReason.dispute_prevention
        assert refund.dispute_id == dispute.id
        assert refund.revoke_benefits is True


@pytest.mark.anyio
class TestUpsertFromStripe:
    async def test_records_refund_lost_in_rollback(
        self,
        stripe_service_mock: MagicMock,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        order, payment, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        charge_id = payment.processor_id
        stripe_service_mock.create_refund.return_value = build_stripe_refund(
            amount=250, charge_id=charge_id
        )
        nested = await session.begin_nested()
        lost_refund = await refund_service.create(
            session,
            order,
            amount=0,
            tax_amount=250,
            reason=RefundReason.service_disruption,
            revoke_benefits=True,
        )
        lost_refund_id = lost_refund.id
        await nested.rollback()

        refund = await refund_service.upsert_from_stripe(
            session,
            build_stripe_refund(
                amount=250,
                charge_id=charge_id,
                metadata=stripe_service_mock.create_refund.call_args.kwargs["metadata"],
                created=utc_now() - timedelta(hours=1),
            ),
        )

        assert refund.id == lost_refund_id
        assert refund.reason == RefundReason.service_disruption
        assert refund.amount == 0
        assert refund.tax_amount == 250
        assert refund.revoke_benefits is True

    async def test_recent_refund_pending_creation(self, session: AsyncSession) -> None:
        with pytest.raises(RefundPendingCreation):
            await refund_service.upsert_from_stripe(
                session,
                build_stripe_refund(metadata={"refund_id": str(uuid.uuid4())}),
            )


@pytest.mark.anyio
class TestCreateFromDispute:
    async def test_valid(
        self,
        session: AsyncSession,
        refund_transaction_service_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        dispute = await create_dispute(
            save_fixture,
            order,
            payment,
            amount=1000,
            tax_amount=250,
        )

        refund = await refund_service.create_from_dispute(
            session, dispute, "DISPUTE_BALANCE_TRANSACTION_ID"
        )
        assert refund.status == RefundStatus.succeeded
        assert refund.reason == RefundReason.dispute_prevention
        assert refund.amount == dispute.amount
        assert refund.currency == dispute.currency
        assert refund.tax_amount == dispute.tax_amount
        assert refund.dispute_id == dispute.id
        assert refund.order_id == order.id
        assert refund.processor == dispute.payment_processor
        assert refund.processor_id == dispute.payment_processor_id
        assert refund.revoke_benefits is True

        assert refund_transaction_service_mock.create.call_count == 1

    async def test_seat_based_order_revokes_seats(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        refund_transaction_service_mock: MagicMock,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        customer_seat_service_mock = mocker.patch(
            "polar.refund.service.customer_seat_service", spec=SeatService
        )
        benefit_grant_service_mock = mocker.patch(
            "polar.refund.service.benefit_grant_service"
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            prices=[("seat", 1000, "usd")],
        )
        order, payment, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=0,
        )
        order.seats = 3
        await save_fixture(order)
        dispute = await create_dispute(save_fixture, order, payment, amount=1000)

        await refund_service.create_from_dispute(
            session, dispute, "DISPUTE_BALANCE_TRANSACTION_ID"
        )

        customer_seat_service_mock.revoke_all_seats_for_order.assert_awaited_once()
        assert (
            customer_seat_service_mock.revoke_all_seats_for_order.await_args.args[1].id
            == order.id
        )
        benefit_grant_service_mock.enqueue_benefits_grants.assert_not_called()

    async def test_valid_exceeding_refund(
        self,
        session: AsyncSession,
        refund_transaction_service_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        dispute = await create_dispute(
            save_fixture,
            order,
            payment,
            amount=1050,
            tax_amount=300,
        )

        refund = await refund_service.create_from_dispute(
            session, dispute, "DISPUTE_BALANCE_TRANSACTION_ID"
        )
        assert refund.status == RefundStatus.succeeded
        assert refund.reason == RefundReason.dispute_prevention
        assert refund.amount == dispute.amount
        assert refund.currency == dispute.currency
        assert refund.tax_amount == dispute.tax_amount
        assert refund.dispute_id == dispute.id
        assert refund.order_id == order.id
        assert refund.processor == dispute.payment_processor
        assert refund.processor_id == dispute.payment_processor_id
        assert refund.revoke_benefits is True

        assert order.status == OrderStatus.refunded
        assert order.refundable_amount == 0
        assert order.refundable_tax_amount == 0
        assert order.refunded_amount == 1050
        assert order.refunded_tax_amount == 300

        assert refund_transaction_service_mock.create.call_count == 1

    async def test_valid_tax_already_reverted(
        self,
        session: AsyncSession,
        tax_calculation_service_service_mock: MagicMock,
        refund_transaction_service_mock: MagicMock,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
            tax_processor=TaxProcessor.stripe,
            tax_transaction_processor_id="TAX_TRANSACTION_ID",
            billing_address=Address(country=CountryAlpha2("FR")),
        )
        dispute = await create_dispute(
            save_fixture,
            order,
            payment,
            amount=1000,
            tax_amount=250,
        )

        tax_calculation_service_service_mock.revert.side_effect = AlreadyRevertedError()

        refund = await refund_service.create_from_dispute(
            session, dispute, "DISPUTE_BALANCE_TRANSACTION_ID"
        )
        assert refund.status == RefundStatus.succeeded
        assert refund.reason == RefundReason.dispute_prevention
        assert refund.amount == dispute.amount
        assert refund.currency == dispute.currency
        assert refund.tax_amount == dispute.tax_amount
        assert refund.dispute_id == dispute.id
        assert refund.order_id == order.id
        assert refund.processor == dispute.payment_processor
        assert refund.processor_id == dispute.payment_processor_id
        assert refund.revoke_benefits is True

        assert refund_transaction_service_mock.create.call_count == 1


@pytest.mark.anyio
class TestUpdatedWebhooks(StripeRefund):
    async def test_valid(
        self,
        session: AsyncSession,
        refund_transaction_service_mock: MagicMock,
        save_fixture: SaveFixture,
        product_organization_second: Product,
        customer: Customer,
    ) -> None:
        # Complex Swedish order. $99.9 with 25% VAT = $24.75
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product_organization_second,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )

        refund_id = "re_stripe_refund_1337"
        stripe_refund = build_stripe_refund(
            status="pending", amount=100, id=refund_id, charge_id=payment.processor_id
        )
        refund = await refund_service.upsert_from_stripe(session, stripe_refund)
        assert refund.status == RefundStatus.pending
        assert refund_transaction_service_mock.create.call_count == 0

        order_repository = OrderRepository.from_session(session)
        updated_order = await order_repository.get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.refunded_amount == 0
        assert updated_order.refunded_tax_amount == 0

        stripe_refund = build_stripe_refund(
            status="succeeded", amount=100, id=refund_id, charge_id=payment.processor_id
        )
        refund = await refund_service.upsert_from_stripe(session, stripe_refund)
        assert refund.status == RefundStatus.succeeded
        assert refund_transaction_service_mock.create.call_count == 1

        order_repository = OrderRepository.from_session(session)
        updated_order = await order_repository.get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.refunded_amount == 80
        assert updated_order.refunded_tax_amount == 20

    async def test_reverted(
        self,
        session: AsyncSession,
        refund_transaction_service_mock: MagicMock,
        save_fixture: SaveFixture,
        product_organization_second: Product,
        customer: Customer,
    ) -> None:
        order = await create_order(
            save_fixture,
            product=product_organization_second,
            customer=customer,
            status=OrderStatus.refunded,
            subtotal_amount=80,
            tax_amount=20,
            refunded_amount=80,
            refunded_tax_amount=20,
        )
        payment = await create_payment(
            save_fixture, customer.organization, amount=100, order=order
        )
        refund = await create_refund(
            save_fixture, order, payment, amount=80, tax_amount=20
        )

        updated_refund = await refund_service.update_from_stripe(
            session,
            refund,
            build_stripe_refund(
                status="failed",
                amount=100,
                id=refund.processor_id,
                charge_id=payment.processor_id,
            ),
        )

        assert updated_refund.status == RefundStatus.failed

        order_repository = OrderRepository.from_session(session)
        updated_order = await order_repository.get_by_id(order.id)
        assert updated_order is not None
        assert updated_order.refunded_amount == 0
        assert updated_order.refunded_tax_amount == 0
        assert updated_order.status == OrderStatus.paid

        refund_transaction_service_mock.revert.assert_awaited_once()


@pytest.mark.anyio
class TestRevert:
    @pytest.mark.parametrize(
        ("processor", "tax_refund_id", "reinstated"),
        [
            (TaxProcessor.numeral, "ref_123", True),
            (TaxProcessor.stripe, "tax_123", False),
            (TaxProcessor.numeral, "backfill_123", False),
        ],
    )
    async def test_cancel_succeeded_refund_once(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        refund_transaction_service_mock: MagicMock,
        mocker: MockerFixture,
        processor: TaxProcessor,
        tax_refund_id: str,
        reinstated: bool,
    ) -> None:
        order, payment, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=80,
            tax_amount=20,
            tax_processor=processor,
        )
        order.update_refunds(80, 20)
        refund = await create_refund(
            save_fixture, order, payment, amount=80, tax_amount=20
        )
        refund.tax_transaction_processor_id = tax_refund_id
        await session.flush()
        refund_id = refund.id
        session.expunge_all()
        mocker.patch(
            "polar.refund.service.tax_calculation_service", new=tax_calculation
        )
        reinstate = mocker.patch(
            "polar.tax.calculation.numeral_tax_service.reinstate", return_value=True
        )

        updated = await refund_service.revert(session, refund_id)
        await refund_service.revert(session, refund_id)

        assert updated.status == RefundStatus.canceled
        assert updated.order is not None
        assert updated.order.status == OrderStatus.paid
        assert updated.order.refunded_amount == updated.order.refunded_tax_amount == 0
        refund_transaction_service_mock.revert.assert_awaited_once()
        if reinstated:
            reinstate.assert_awaited_once_with(tax_refund_id)
            assert updated.tax_transaction_processor_id is None
        else:
            reinstate.assert_not_awaited()
            assert updated.tax_transaction_processor_id == tax_refund_id


@pytest.mark.anyio
class TestTaxReversals:
    @pytest.mark.parametrize("processor", [TaxProcessor.stripe, TaxProcessor.numeral])
    async def test_tax_only_then_remaining_refund(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        processor: TaxProcessor,
    ) -> None:
        mocker.patch(
            "polar.refund.service.tax_calculation_service", new=tax_calculation
        )
        provider = mocker.patch(
            f"polar.tax.calculation.{processor.value}_tax_service.revert",
            side_effect=["tax_refund_1", "tax_refund_2"],
        )
        order, payment, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=10000,
            tax_amount=2000,
            tax_processor=processor,
            tax_transaction_processor_id="tax_transaction_123",
            billing_address=Address(country=CountryAlpha2("FR")),
        )
        for status in ("pending", "failed", "succeeded"):
            ignored = await create_refund(
                save_fixture,
                order,
                payment,
                amount=0,
                tax_amount=100,
                status=status,
                processor_id=f"ignored_{status}",
            )
            if status != "succeeded":
                ignored.tax_transaction_processor_id = f"tax_refund_{status}"

        refunds = []
        for index, amount in enumerate((0, 10000)):
            refund = await create_refund(
                save_fixture,
                order,
                payment,
                amount=amount,
                tax_amount=1000,
                processor_id=f"refund_{index}",
            )
            await refund_service._on_succeeded(session, refund)
            refunds.append(refund)

        assert provider.await_args_list == [
            mocker.call("tax_transaction_123", str(refunds[0].id), 6000, 1000),
            mocker.call("tax_transaction_123", str(refunds[1].id), 6000, 1000),
        ]
        assert refunds[0].tax_transaction_processor_id == "tax_refund_1"
        assert refunds[1].tax_transaction_processor_id == "tax_refund_2"
        assert order.refunded_amount == 10000
        assert order.refunded_tax_amount == 2000


@pytest.mark.anyio
class TestOrderUpdatedWebhook(StripeRefund):
    """Test that order.updated webhook is sent when refunds are processed."""

    async def test_order_updated_webhook_on_full_refund(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        """Test that order.updated webhook is invoked on full refund."""
        # Create order and payment
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )

        # Mock order_service.send_webhook to verify it's called
        send_webhook_mock = mocker.patch.object(order_service, "send_webhook")

        # Create a full refund
        stripe_refund = build_stripe_refund(
            status="succeeded",
            amount=1250,  # Full amount including tax
            charge_id=payment.processor_id,
        )
        await refund_service.create_from_stripe(session, stripe_refund)

        # Verify order.updated webhook was sent
        assert_order_updated_webhook_called(send_webhook_mock)

    async def test_order_updated_webhook_on_partial_refund(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        """Test that order.updated webhook is invoked on partial refund."""
        # Create order and payment
        order, payment, transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )

        # Mock order_service.send_webhook to verify it's called
        send_webhook_mock = mocker.patch.object(order_service, "send_webhook")

        # Create a partial refund (30% of the order)
        stripe_refund = build_stripe_refund(
            status="succeeded",
            amount=375,  # 300 + 75 in tax
            charge_id=payment.processor_id,
        )
        await refund_service.create_from_stripe(session, stripe_refund)

        # Verify order.updated webhook was sent
        assert_order_updated_webhook_called(send_webhook_mock)

    async def test_order_updated_webhook_on_refund_revert(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        product_organization_second: Product,
        customer: Customer,
    ) -> None:
        """Test that order.updated webhook is invoked when a refund is reverted."""
        # Create a fully refunded order
        order = await create_order(
            save_fixture,
            product=product_organization_second,
            customer=customer,
            status=OrderStatus.refunded,
            subtotal_amount=80,
            tax_amount=20,
            refunded_amount=80,
            refunded_tax_amount=20,
        )
        payment = await create_payment(
            save_fixture, customer.organization, amount=100, order=order
        )
        refund = await create_refund(
            save_fixture, order, payment, amount=80, tax_amount=20
        )

        # Mock order_service.send_webhook to verify it's called
        send_webhook_mock = mocker.patch.object(order_service, "send_webhook")

        # Update refund to failed status (which reverts the refund)
        await refund_service.update_from_stripe(
            session,
            refund,
            build_stripe_refund(
                status="failed",
                amount=100,
                id=refund.processor_id,
                charge_id=payment.processor_id,
            ),
        )

        # Verify order.updated webhook was sent
        assert_order_updated_webhook_called(send_webhook_mock)


@pytest.mark.anyio
class TestOrganizationRefundsBlocked:
    async def test_create_refund_blocked_by_organization(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        """Test that refunds are blocked when the refunds capability is disabled."""
        from polar.organization.repository import OrganizationRepository

        org_repository = OrganizationRepository.from_session(session)
        organization = await org_repository.update(
            organization,
            update_dict={
                "capabilities": {
                    **organization.capabilities,
                    "refunds": False,
                },
            },
        )

        # Create an order
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.paid,
        )

        from polar.refund.service import RefundsBlocked

        # Should raise RefundsBlocked exception
        with pytest.raises(RefundsBlocked) as exc_info:
            await refund_service.create(
                session,
                order,
                amount=100,
                tax_amount=0,
                reason=RefundReason.customer_request,
            )

        assert exc_info.value.order.id == order.id

    async def test_create_refund_allowed_when_organization_not_blocked(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        product: Product,
        customer: Customer,
    ) -> None:
        """Test that refunds work normally when the refunds capability is enabled."""
        # Create an order with payment
        order, payment, _transaction = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=100,
            tax_amount=0,
        )

        # Update order to paid status
        from polar.order.repository import OrderRepository

        order_repository = OrderRepository.from_session(session)
        order = await order_repository.update(
            order, update_dict={"status": OrderStatus.paid}
        )

        # Mock Stripe refund creation
        stripe_service_mock.create_refund.return_value = build_stripe_refund(
            amount=100,
            charge_id=payment.processor_id,
        )

        # Create a refund (should succeed)
        refund = await refund_service.create(
            session,
            order,
            amount=100,
            tax_amount=0,
            reason=RefundReason.customer_request,
        )

        # Verify refund was created
        assert refund is not None
        assert refund.order_id == order.id


NOTICE_ACTOR = "refund.send_chargeback_prevention_notice"


def _notice_calls(enqueue_job_mock: MagicMock) -> list[Any]:
    return [
        call
        for call in enqueue_job_mock.call_args_list
        if call.args and call.args[0] == NOTICE_ACTOR
    ]


@pytest.mark.anyio
class TestChargebackPreventionNotice:
    async def test_enqueues_on_create_from_dispute(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.refund.service.enqueue_job")

        order, payment, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        dispute = await create_dispute(
            save_fixture, order, payment, amount=1000, tax_amount=250
        )

        refund = await refund_service.create_from_dispute(
            session, dispute, "DISPUTE_BALANCE_TRANSACTION_ID"
        )

        notice_calls = _notice_calls(enqueue_job_mock)
        assert len(notice_calls) == 1
        assert notice_calls[0].args == (NOTICE_ACTOR, refund.id)

    async def test_enqueues_once_on_stripe_transition_to_succeeded(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.refund.service.enqueue_job")

        order, payment, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        await create_dispute(
            save_fixture,
            order,
            payment,
            payment_processor_id=None,
            alert_processor=DisputeAlertProcessor.chargeback_stop,
            alert_processor_id="CHARGEBACK_STOP_ALERT_ID",
        )

        pending_stripe_refund = build_stripe_refund(
            status="pending",
            amount=100,
            id="re_stripe_refund_cbs",
            charge_id=payment.processor_id,
            metadata={"cbs_related_alert_id": "CHARGEBACK_STOP_ALERT_ID"},
        )
        refund = await refund_service.upsert_from_stripe(session, pending_stripe_refund)
        assert refund.reason == RefundReason.dispute_prevention
        assert refund.status == RefundStatus.pending
        # No notice while the refund is still pending.
        assert _notice_calls(enqueue_job_mock) == []

        succeeded_stripe_refund = build_stripe_refund(
            id=pending_stripe_refund.id,
            status="succeeded",
            amount=100,
            charge_id=payment.processor_id,
            metadata={"cbs_related_alert_id": "CHARGEBACK_STOP_ALERT_ID"},
        )
        refund = await refund_service.upsert_from_stripe(
            session, succeeded_stripe_refund
        )
        assert refund.status == RefundStatus.succeeded

        notice_calls = _notice_calls(enqueue_job_mock)
        assert len(notice_calls) == 1
        assert notice_calls[0].args == (NOTICE_ACTOR, refund.id)

    async def test_does_not_enqueue_for_other_reason(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.refund.service.enqueue_job")

        order, payment, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )

        stripe_refund = build_stripe_refund(
            status="succeeded", amount=1250, charge_id=payment.processor_id
        )
        refund = await refund_service.create_from_stripe(session, stripe_refund)
        assert refund.status == RefundStatus.succeeded
        assert refund.reason != RefundReason.dispute_prevention

        assert _notice_calls(enqueue_job_mock) == []
