from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from pytest_mock import MockerFixture
from sqlalchemy.orm import joinedload

from polar.event.system import SystemEvent
from polar.integrations.stripe.service import StripeService
from polar.kit.utils import utc_now
from polar.locker import Locker
from polar.models import (
    Account,
    Customer,
    Order,
    Organization,
    Payment,
    Product,
    Refund,
    Transaction,
    User,
)
from polar.models.refund import RefundStatus
from polar.models.transaction import Processor, TransactionType
from polar.payout.service import InsufficientBalance
from polar.payout.service import payout as payout_service
from polar.postgres import AsyncSession
from polar.transaction.repository import BalanceTransactionRepository
from polar.transaction.service.balance import BalanceTransactionService
from polar.transaction.service.balance import balance_transaction as balance_service
from polar.transaction.service.processor_fee import ProcessorFeeTransactionService
from polar.transaction.service.refund import (  # type: ignore[attr-defined]
    NotCanceledRefundError,
    NotSucceededRefundError,
    RefundTransactionAlreadyExistsError,
    RefundTransactionDoesNotExistError,
    processor_fee_transaction_service,
)
from polar.transaction.service.refund import (
    refund_transaction as refund_transaction_service,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.events import get_all_by_name
from tests.fixtures.random_objects import (
    create_order,
    create_payment,
    create_payment_transaction,
    create_payout_account,
    create_refund,
    create_verified_organization_email,
)
from tests.fixtures.stripe import (
    build_stripe_balance_transaction,
    build_stripe_charge,
)
from tests.transaction.conftest import create_transaction


@pytest.fixture(autouse=True)
def stripe_service_mock(mocker: MockerFixture) -> MagicMock:
    mock = MagicMock(spec=StripeService)
    mocker.patch("polar.refund.service.stripe_service", new=mock)
    mocker.patch("polar.transaction.service.refund.stripe_service", new=mock)
    return mock


@pytest.fixture
def balance_transaction_service_mock(mocker: MockerFixture) -> MagicMock:
    mock = MagicMock(spec=BalanceTransactionService)
    mocker.patch(
        "polar.transaction.service.refund.balance_transaction_service", new=mock
    )
    return mock


@pytest.fixture(autouse=True)
def create_refund_fees_mock(mocker: MockerFixture) -> AsyncMock:
    return mocker.patch.object(
        processor_fee_transaction_service,
        "create_refund_fees",
        spec=ProcessorFeeTransactionService.create_refund_fees,
        return_value=[],
    )


async def create_order_and_refund(
    save_fixture: SaveFixture,
    customer: Customer,
    *,
    processor_id: str = "STRIPE_CHARGE_ID",
    status: RefundStatus = RefundStatus.succeeded,
    subtotal_amount: int = 1000,
    tax_amount: int = 0,
    currency: str = "usd",
    refund_subtotal_amount: int | None = None,
    refund_tax_amount: int | None = None,
) -> tuple[Refund, Order, Payment]:
    order = await create_order(
        save_fixture,
        customer=customer,
        subtotal_amount=subtotal_amount,
        tax_amount=tax_amount,
        currency=currency,
    )
    payment = await create_payment(
        save_fixture,
        customer.organization,
        amount=subtotal_amount + tax_amount,
        currency=currency,
        order=order,
        processor_id=processor_id,
    )
    refund = await create_refund(
        save_fixture,
        order,
        payment,
        status=status,
        amount=subtotal_amount
        if refund_subtotal_amount is None
        else refund_subtotal_amount,
        tax_amount=tax_amount if refund_tax_amount is None else refund_tax_amount,
        currency=currency,
    )
    return refund, order, payment


@pytest.mark.anyio
class TestCreate:
    async def test_refund_of_released_sale_blocks_payout(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        account: Account,
        organization: Organization,
        user: User,
        customer: Customer,
        locker: Locker,
        stripe_service_mock: MagicMock,
    ) -> None:
        await create_verified_organization_email(
            save_fixture, organization, "support@example.com"
        )
        await create_payout_account(save_fixture, organization, user)
        refund, order, _ = await create_order_and_refund(
            save_fixture, customer, subtotal_amount=10000
        )
        payment = await create_payment_transaction(
            save_fixture, order=order, amount=10000
        )
        balances = await balance_service.create_balance(
            session,
            source_account=None,
            destination_account=account,
            amount=10000,
            payment_transaction=payment,
            order=order,
        )
        for balance in balances:
            balance.created_at = utc_now() - timedelta(days=8)
        await session.flush()
        estimate = await payout_service.estimate(session, organization)
        assert estimate.gross_amount == 10000

        stripe_service_mock.get_balance_transaction.return_value = (
            build_stripe_balance_transaction(amount=-10000)
        )
        await refund_transaction_service.create(session, refund)

        with pytest.raises(InsufficientBalance) as exc:
            await payout_service.create(session, locker, organization)
        assert exc.value.balance == 0

    @pytest.mark.parametrize("status", [RefundStatus.pending, RefundStatus.failed])
    async def test_not_succeeded_refund(
        self,
        status: RefundStatus,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        refund, _, _ = await create_order_and_refund(
            save_fixture, customer, status=status
        )

        with pytest.raises(NotSucceededRefundError):
            await refund_transaction_service.create(session, refund)

    async def test_existing_transaction(
        self, save_fixture: SaveFixture, session: AsyncSession, customer: Customer
    ) -> None:
        refund, _, _ = await create_order_and_refund(save_fixture, customer)
        await create_transaction(
            save_fixture, type=TransactionType.refund, refund=refund
        )

        with pytest.raises(RefundTransactionAlreadyExistsError):
            await refund_transaction_service.create(session, refund)

    async def test_valid(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
        product: Product,
        customer: Customer,
        account: Account,
        stripe_service_mock: MagicMock,
        balance_transaction_service_mock: MagicMock,
        create_refund_fees_mock: AsyncMock,
    ) -> None:
        charge = build_stripe_charge()
        refund, order, _ = await create_order_and_refund(
            save_fixture, customer, subtotal_amount=charge.amount
        )
        balance_transaction = build_stripe_balance_transaction(amount=-charge.amount)
        stripe_service_mock.get_balance_transaction.return_value = balance_transaction

        payment_transaction = Transaction(
            type=TransactionType.payment,
            processor=Processor.stripe,
            currency=charge.currency,
            amount=charge.amount,
            account_currency=charge.currency,
            account_amount=charge.amount,
            tax_amount=0,
            charge_id=charge.id,
            order=order,
        )
        await save_fixture(payment_transaction)

        outgoing_balance_1 = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            currency=charge.currency,
            amount=-charge.amount * 0.75,
            account_currency=charge.currency,
            account_amount=-charge.amount * 0.75,
            tax_amount=0,
            order=order,
            payment_transaction=payment_transaction,
            transfer_id="STRIPE_TRANSFER_ID",
            balance_correlation_key="BALANCE_1",
        )
        incoming_balance_1 = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            account=account,
            currency=charge.currency,
            amount=charge.amount * 0.75,
            account_currency=charge.currency,
            account_amount=charge.amount * 0.75,
            tax_amount=0,
            order=order,
            payment_transaction=payment_transaction,
            transfer_id="STRIPE_TRANSFER_ID",
            balance_correlation_key="BALANCE_1",
        )
        await save_fixture(outgoing_balance_1)
        await save_fixture(incoming_balance_1)

        outgoing_balance_2 = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            currency=charge.currency,
            amount=-charge.amount * 0.25,
            account_currency=charge.currency,
            account_amount=-charge.amount * 0.25,
            tax_amount=0,
            order=order,
            payment_transaction=payment_transaction,
            transfer_id="STRIPE_TRANSFER_ID",
            balance_correlation_key="BALANCE_2",
        )
        incoming_balance_2 = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            account=account,
            currency=charge.currency,
            amount=charge.amount * 0.25,
            account_currency=charge.currency,
            account_amount=charge.amount * 0.25,
            tax_amount=0,
            order=order,
            payment_transaction=payment_transaction,
            transfer_id="STRIPE_TRANSFER_ID",
            balance_correlation_key="BALANCE_2",
        )
        await save_fixture(outgoing_balance_2)
        await save_fixture(incoming_balance_2)

        refund_transaction = await refund_transaction_service.create(session, refund)

        assert refund_transaction.type == TransactionType.refund
        assert refund_transaction.processor == Processor.stripe
        assert refund_transaction.amount == -refund.amount

        assert balance_transaction_service_mock.create_reversal_balance.call_count == 2

        first_call = (
            balance_transaction_service_mock.create_reversal_balance.call_args_list[0]
        )
        assert [t.id for t in first_call[1]["balance_transactions"]] == [
            outgoing_balance_1.id,
            incoming_balance_1.id,
        ]
        assert first_call[1]["amount"] == refund.amount * 0.75
        assert first_call[1]["refund"] == refund

        second_call = (
            balance_transaction_service_mock.create_reversal_balance.call_args_list[1]
        )
        assert [t.id for t in second_call[1]["balance_transactions"]] == [
            outgoing_balance_2.id,
            incoming_balance_2.id,
        ]
        assert second_call[1]["amount"] == refund.amount * 0.25

        create_refund_fees_mock.assert_awaited_once()
        assert (
            create_refund_fees_mock.call_args.kwargs["balance_transaction"]
            == balance_transaction
        )
        stripe_service_mock.get_balance_transaction.assert_awaited_once()

    async def test_valid_tax_only_refund(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        account: Account,
        stripe_service_mock: MagicMock,
        balance_transaction_service_mock: MagicMock,
    ) -> None:
        refund, order, payment = await create_order_and_refund(
            save_fixture,
            customer,
            subtotal_amount=1000,
            tax_amount=200,
            refund_subtotal_amount=0,
            refund_tax_amount=200,
        )
        stripe_service_mock.get_balance_transaction.return_value = (
            build_stripe_balance_transaction(amount=-200)
        )
        payment_transaction = await create_transaction(
            save_fixture,
            type=TransactionType.payment,
            amount=1000,
            tax_amount=200,
            account_currency="usd",
            presentment_tax_amount=200,
            charge_id=payment.processor_id,
            order=order,
            payment_customer=customer,
        )
        outgoing_balance = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            currency="usd",
            amount=-1000,
            account_currency="usd",
            account_amount=-1000,
            tax_amount=0,
            order=order,
            payment_transaction=payment_transaction,
            balance_correlation_key="BALANCE",
        )
        incoming_balance = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            account=account,
            currency="usd",
            amount=1000,
            account_currency="usd",
            account_amount=1000,
            tax_amount=0,
            order=order,
            payment_transaction=payment_transaction,
            balance_correlation_key="BALANCE",
        )
        await save_fixture(outgoing_balance)
        await save_fixture(incoming_balance)

        refund_transaction = await refund_transaction_service.create(session, refund)

        assert refund_transaction.type == TransactionType.refund
        assert refund_transaction.amount == 0
        assert refund_transaction.tax_amount == -200
        balance_transaction_service_mock.create_reversal_balance.assert_not_called()

        events = await get_all_by_name(session, SystemEvent.balance_refund)
        assert len(events) == 1
        assert events[0].user_metadata["transaction_id"] == str(refund_transaction.id)

    async def test_valid_uses_refund_order_when_payment_transaction_is_not_linked(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        stripe_service_mock: MagicMock,
        create_refund_fees_mock: AsyncMock,
    ) -> None:
        charge = build_stripe_charge()
        refund, order, _ = await create_order_and_refund(
            save_fixture, customer, subtotal_amount=charge.amount
        )
        balance_transaction = build_stripe_balance_transaction(amount=-charge.amount)
        stripe_service_mock.get_balance_transaction.return_value = balance_transaction

        payment_transaction = Transaction(
            type=TransactionType.payment,
            processor=Processor.stripe,
            currency=charge.currency,
            amount=charge.amount,
            account_currency=charge.currency,
            account_amount=charge.amount,
            tax_amount=0,
            charge_id=charge.id,
            payment_customer=customer,
        )
        await save_fixture(payment_transaction)

        refund_transaction = await refund_transaction_service.create(session, refund)

        assert refund_transaction.order_id == order.id

        events = await get_all_by_name(session, SystemEvent.balance_refund)
        balance_refund_event = next(
            event
            for event in events
            if event.user_metadata.get("transaction_id") == str(refund_transaction.id)
        )
        assert balance_refund_event.user_metadata["order_id"] == str(order.id)

        create_refund_fees_mock.assert_awaited_once()

    async def test_valid_different_settlement_currency(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
        product: Product,
        customer: Customer,
        account: Account,
        stripe_service_mock: MagicMock,
        balance_transaction_service_mock: MagicMock,
        create_refund_fees_mock: AsyncMock,
    ) -> None:
        charge = build_stripe_charge(amount=1200, currency="eur")
        refund, order, _ = await create_order_and_refund(
            save_fixture,
            customer,
            subtotal_amount=1000,
            tax_amount=200,
            currency="eur",
        )

        payment_transaction = Transaction(
            type=TransactionType.payment,
            processor=Processor.stripe,
            currency="usd",
            amount=1000 * 1.5,
            tax_amount=200 * 1.5,
            account_currency="usd",
            account_amount=1000 * 1.5,
            presentment_currency="eur",
            presentment_amount=1000,
            presentment_tax_amount=200,
            charge_id=charge.id,
            order=order,
        )
        await save_fixture(payment_transaction)

        outgoing_balance_1 = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            currency="usd",
            amount=-payment_transaction.amount * 0.75,
            account_currency="usd",
            account_amount=-payment_transaction.amount * 0.75,
            tax_amount=0,
            order=order,
            payment_transaction=payment_transaction,
            transfer_id="STRIPE_TRANSFER_ID",
            balance_correlation_key="BALANCE_1",
        )
        incoming_balance_1 = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            account=account,
            currency="usd",
            amount=payment_transaction.amount * 0.75,
            account_currency="usd",
            account_amount=payment_transaction.amount * 0.75,
            tax_amount=0,
            order=order,
            payment_transaction=payment_transaction,
            transfer_id="STRIPE_TRANSFER_ID",
            balance_correlation_key="BALANCE_1",
        )
        await save_fixture(outgoing_balance_1)
        await save_fixture(incoming_balance_1)

        outgoing_balance_2 = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            currency="usd",
            amount=-payment_transaction.amount * 0.25,
            account_currency="usd",
            account_amount=-payment_transaction.amount * 0.25,
            tax_amount=0,
            order=order,
            payment_transaction=payment_transaction,
            transfer_id="STRIPE_TRANSFER_ID",
            balance_correlation_key="BALANCE_2",
        )
        incoming_balance_2 = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            account=account,
            currency="usd",
            amount=-payment_transaction.amount * 0.25,
            account_currency="usd",
            account_amount=-payment_transaction.amount * 0.25,
            tax_amount=0,
            order=order,
            payment_transaction=payment_transaction,
            transfer_id="STRIPE_TRANSFER_ID",
            balance_correlation_key="BALANCE_2",
        )
        await save_fixture(outgoing_balance_2)
        await save_fixture(incoming_balance_2)

        balance_transaction = build_stripe_balance_transaction(
            amount=-1800, currency="usd", exchange_rate=1.5
        )
        stripe_service_mock.get_balance_transaction.return_value = balance_transaction

        refund_transaction = await refund_transaction_service.create(session, refund)

        assert refund_transaction.type == TransactionType.refund
        assert refund_transaction.processor == Processor.stripe
        assert refund_transaction.currency == "usd"
        assert refund_transaction.amount == -1500
        assert refund_transaction.tax_amount == -300
        assert refund_transaction.presentment_currency == "eur"
        assert refund_transaction.presentment_amount == -1000
        assert refund_transaction.presentment_tax_amount == -200

        assert balance_transaction_service_mock.create_reversal_balance.call_count == 2

        first_call = (
            balance_transaction_service_mock.create_reversal_balance.call_args_list[0]
        )
        assert [t.id for t in first_call[1]["balance_transactions"]] == [
            outgoing_balance_1.id,
            incoming_balance_1.id,
        ]
        assert first_call[1]["amount"] == payment_transaction.amount * 0.75

        second_call = (
            balance_transaction_service_mock.create_reversal_balance.call_args_list[1]
        )
        assert [t.id for t in second_call[1]["balance_transactions"]] == [
            outgoing_balance_2.id,
            incoming_balance_2.id,
        ]
        assert second_call[1]["amount"] == payment_transaction.amount * 0.25

        create_refund_fees_mock.assert_awaited_once()


@pytest.mark.anyio
class TestRevert:
    @pytest.mark.parametrize("status", [RefundStatus.pending, RefundStatus.succeeded])
    async def test_not_canceled_refund(
        self,
        status: RefundStatus,
        save_fixture: SaveFixture,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        pending_refund, _, _ = await create_order_and_refund(
            save_fixture, customer, status=status
        )

        with pytest.raises(NotCanceledRefundError):
            await refund_transaction_service.revert(session, pending_refund)

    async def test_not_existing_transaction(
        self, save_fixture: SaveFixture, session: AsyncSession, customer: Customer
    ) -> None:
        refund, _, _ = await create_order_and_refund(
            save_fixture, customer, status=RefundStatus.canceled
        )

        with pytest.raises(RefundTransactionDoesNotExistError):
            await refund_transaction_service.revert(session, refund)

    @pytest.mark.parametrize("refund_amount", [1000, 300], ids=["full", "partial"])
    async def test_valid(
        self,
        refund_amount: int,
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
        product: Product,
        customer: Customer,
        account: Account,
        stripe_service_mock: MagicMock,
    ) -> None:
        # Create a charge and order
        charge = build_stripe_charge(amount=1000)
        refund, order, payment = await create_order_and_refund(
            save_fixture,
            customer,
            status=RefundStatus.succeeded,
            subtotal_amount=charge.amount,
            refund_subtotal_amount=refund_amount,
        )
        balance_transaction = build_stripe_balance_transaction(amount=-refund_amount)
        stripe_service_mock.get_balance_transaction.return_value = balance_transaction

        # Create the payment transaction
        payment_transaction = Transaction(
            type=TransactionType.payment,
            processor=Processor.stripe,
            currency=charge.currency,
            amount=charge.amount,
            account_currency=charge.currency,
            account_amount=charge.amount,
            tax_amount=0,
            charge_id=charge.id,
            order=order,
            payment_customer=customer,
        )
        await save_fixture(payment_transaction)

        # Balance the money to the organization account
        outgoing_balance = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            currency=charge.currency,
            amount=-charge.amount * 0.75,
            account_currency=charge.currency,
            account_amount=-charge.amount * 0.75,
            tax_amount=0,
            order=order,
            payment_transaction=payment_transaction,
            transfer_id="STRIPE_TRANSFER_ID",
            balance_correlation_key="BALANCE_1",
        )
        incoming_balance = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            account=account,
            currency=charge.currency,
            amount=charge.amount * 0.75,
            account_currency=charge.currency,
            account_amount=charge.amount * 0.75,
            tax_amount=0,
            order=order,
            payment_transaction=payment_transaction,
            transfer_id="STRIPE_TRANSFER_ID",
            balance_correlation_key="BALANCE_1",
        )
        await save_fixture(outgoing_balance)
        await save_fixture(incoming_balance)

        # Refund this transaction
        refund_transaction = await create_transaction(
            save_fixture,
            type=TransactionType.refund,
            refund=refund,
            amount=-refund.amount,
        )

        refund_outgoing_balance = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            account=account,
            currency=charge.currency,
            amount=-refund_amount * 0.75,
            account_currency=charge.currency,
            account_amount=-refund_amount * 0.75,
            tax_amount=0,
            order=order,
            balance_correlation_key="REFUND_BALANCE",
            balance_reversal_transaction=incoming_balance,
            refund=refund,
        )
        refund_incoming_balance = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            currency=charge.currency,
            amount=refund_amount * 0.75,
            account_currency=charge.currency,
            account_amount=refund_amount * 0.75,
            tax_amount=0,
            order=order,
            balance_correlation_key="REFUND_BALANCE",
            balance_reversal_transaction=outgoing_balance,
            refund=refund,
        )
        await save_fixture(refund_outgoing_balance)
        await save_fixture(refund_incoming_balance)

        refund.status = RefundStatus.canceled
        refund_reversal_transaction = await refund_transaction_service.revert(
            session, refund
        )

        assert refund_reversal_transaction.type == TransactionType.refund_reversal
        assert refund_reversal_transaction.processor == Processor.stripe
        assert refund_reversal_transaction.amount == refund.amount
        assert refund_reversal_transaction.account_currency == (
            refund_transaction.account_currency
        )
        assert refund_reversal_transaction.account_amount == (
            -refund_transaction.account_amount
        )

        events = await get_all_by_name(session, SystemEvent.balance_refund_reversal)
        assert len(events) == 1
        assert events[0].user_metadata["transaction_id"] == str(
            refund_reversal_transaction.id
        )

        balance_transaction_repository = BalanceTransactionRepository.from_session(
            session
        )
        balance_transactions = await balance_transaction_repository.get_all(
            balance_transaction_repository.get_base_statement()
            .order_by(Transaction.created_at.asc())
            .options(
                joinedload(Transaction.balance_reversal_transaction),
                joinedload(Transaction.account),
                joinedload(Transaction.payment_transaction),
            )
        )
        assert len(balance_transactions) == 6

        assert balance_transactions[0] == outgoing_balance  # From Polar...
        assert balance_transactions[1] == incoming_balance  # ... to Account
        assert balance_transactions[2] == refund_outgoing_balance  # From Account...
        assert balance_transactions[3] == refund_incoming_balance  # ... to Polar

        reverse_balance_account = balance_transactions[4]  # From Polar...
        assert reverse_balance_account.account is None
        assert reverse_balance_account.balance_reversal_transaction is not None
        assert reverse_balance_account.balance_reversal_transaction == outgoing_balance
        assert reverse_balance_account.amount < 0
        assert reverse_balance_account.amount == -refund_incoming_balance.amount
        assert reverse_balance_account.payment_transaction is None

        reverse_balance_polar = balance_transactions[5]  # ... to Account
        assert reverse_balance_polar.account is not None
        assert reverse_balance_polar.balance_reversal_transaction is not None
        assert reverse_balance_polar.balance_reversal_transaction == incoming_balance
        assert reverse_balance_polar.amount == -refund_outgoing_balance.amount
        assert reverse_balance_polar.payment_transaction is None

    async def test_only_restores_reverted_refund_balances(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        account: Account,
    ) -> None:
        charge = build_stripe_charge(amount=1000)
        reverted_refund, order, payment = await create_order_and_refund(
            save_fixture,
            customer,
            status=RefundStatus.succeeded,
            subtotal_amount=charge.amount,
            refund_subtotal_amount=400,
        )
        other_refund = await create_refund(
            save_fixture,
            order,
            payment,
            status=RefundStatus.succeeded,
            amount=300,
            tax_amount=0,
            processor_id="STRIPE_OTHER_REFUND_ID",
        )

        payment_transaction = Transaction(
            type=TransactionType.payment,
            processor=Processor.stripe,
            currency=charge.currency,
            amount=charge.amount,
            account_currency=charge.currency,
            account_amount=charge.amount,
            tax_amount=0,
            charge_id=charge.id,
            order=order,
            payment_customer=customer,
        )
        await save_fixture(payment_transaction)

        outgoing_balance = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            currency=charge.currency,
            amount=-750,
            account_currency=charge.currency,
            account_amount=-750,
            tax_amount=0,
            order=order,
            payment_transaction=payment_transaction,
            balance_correlation_key="BALANCE",
        )
        incoming_balance = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            account=account,
            currency=charge.currency,
            amount=750,
            account_currency=charge.currency,
            account_amount=750,
            tax_amount=0,
            order=order,
            payment_transaction=payment_transaction,
            balance_correlation_key="BALANCE",
        )
        await save_fixture(outgoing_balance)
        await save_fixture(incoming_balance)

        for refund, reversal_amount in ((reverted_refund, 300), (other_refund, 225)):
            await create_transaction(
                save_fixture,
                type=TransactionType.refund,
                refund=refund,
                amount=-refund.amount,
            )
            await save_fixture(
                Transaction(
                    type=TransactionType.balance,
                    processor=Processor.stripe,
                    account=account,
                    currency=charge.currency,
                    amount=-reversal_amount,
                    account_currency=charge.currency,
                    account_amount=-reversal_amount,
                    tax_amount=0,
                    order=order,
                    balance_correlation_key=f"REFUND_BALANCE_{refund.id}",
                    balance_reversal_transaction=incoming_balance,
                    refund=refund,
                )
            )
            await save_fixture(
                Transaction(
                    type=TransactionType.balance,
                    processor=Processor.stripe,
                    currency=charge.currency,
                    amount=reversal_amount,
                    account_currency=charge.currency,
                    account_amount=reversal_amount,
                    tax_amount=0,
                    order=order,
                    balance_correlation_key=f"REFUND_BALANCE_{refund.id}",
                    balance_reversal_transaction=outgoing_balance,
                    refund=refund,
                )
            )

        reverted_refund.status = RefundStatus.failed
        await refund_transaction_service.revert(session, reverted_refund)

        balance_transaction_repository = BalanceTransactionRepository.from_session(
            session
        )
        account_balance_transactions = await balance_transaction_repository.get_all(
            balance_transaction_repository.get_base_statement().where(
                Transaction.account_id == account.id
            )
        )
        assert sorted(t.amount for t in account_balance_transactions) == [
            -300,
            -225,
            300,
            750,
        ]

    @pytest.mark.parametrize(
        ("refund_amount", "refund_tax_amount"),
        [(1000, 200), (400, 80)],
        ids=["full", "partial"],
    )
    async def test_valid_different_settlement_currency(
        self,
        refund_amount: int,
        refund_tax_amount: int,
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
        product: Product,
        customer: Customer,
        account: Account,
        stripe_service_mock: MagicMock,
    ) -> None:
        # Create a charge and order
        charge = build_stripe_charge(amount=1200, currency="eur")
        refund, order, _ = await create_order_and_refund(
            save_fixture,
            customer,
            status=RefundStatus.succeeded,
            subtotal_amount=1000,
            tax_amount=200,
            currency="eur",
            refund_subtotal_amount=refund_amount,
            refund_tax_amount=refund_tax_amount,
        )

        # Create the payment transaction
        payment_transaction = Transaction(
            type=TransactionType.payment,
            processor=Processor.stripe,
            currency="usd",
            amount=1000 * 1.5,
            tax_amount=200 * 1.5,
            account_currency="usd",
            account_amount=1000 * 1.5,
            presentment_currency="eur",
            presentment_amount=1000,
            presentment_tax_amount=200,
            charge_id=charge.id,
            order=order,
        )
        await save_fixture(payment_transaction)

        # Balance the money to the organization account
        outgoing_balance = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            currency="usd",
            amount=-payment_transaction.amount * 0.75,
            account_currency="usd",
            account_amount=-payment_transaction.amount * 0.75,
            tax_amount=0,
            order=order,
            payment_transaction=payment_transaction,
            transfer_id="STRIPE_TRANSFER_ID",
            balance_correlation_key="BALANCE_1",
        )
        incoming_balance = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            account=account,
            currency="usd",
            amount=payment_transaction.amount * 0.75,
            account_currency="usd",
            account_amount=payment_transaction.amount * 0.75,
            tax_amount=0,
            order=order,
            payment_transaction=payment_transaction,
            transfer_id="STRIPE_TRANSFER_ID",
            balance_correlation_key="BALANCE_1",
        )
        await save_fixture(outgoing_balance)
        await save_fixture(incoming_balance)

        # Refund this transaction
        balance_transaction = build_stripe_balance_transaction(
            amount=-int((refund_amount + refund_tax_amount) * 1.5),
            currency="usd",
            exchange_rate=1.5,
        )
        stripe_service_mock.get_balance_transaction.return_value = balance_transaction
        refund_transaction = await create_transaction(
            save_fixture,
            type=TransactionType.refund,
            refund=refund,
            currency="usd",
            amount=-int(refund_amount * 1.5),
            tax_amount=-int(refund_tax_amount * 1.5),
            presentment_currency="eur",
            presentment_amount=-refund_amount,
            presentment_tax_amount=-refund_tax_amount,
        )

        refund_outgoing_balance = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            account=account,
            currency="usd",
            amount=refund_transaction.amount * 0.75,
            account_currency="usd",
            account_amount=refund_transaction.amount * 0.75,
            tax_amount=0,
            order=order,
            balance_correlation_key="REFUND_BALANCE",
            balance_reversal_transaction=incoming_balance,
            refund=refund,
        )
        refund_incoming_balance = Transaction(
            type=TransactionType.balance,
            processor=Processor.stripe,
            currency="usd",
            amount=-refund_transaction.amount * 0.75,
            account_currency="usd",
            account_amount=-refund_transaction.amount * 0.75,
            tax_amount=0,
            order=order,
            balance_correlation_key="REFUND_BALANCE",
            balance_reversal_transaction=outgoing_balance,
            refund=refund,
        )
        await save_fixture(refund_outgoing_balance)
        await save_fixture(refund_incoming_balance)

        refund.status = RefundStatus.canceled
        refund_reversal_transaction = await refund_transaction_service.revert(
            session, refund
        )

        assert refund_reversal_transaction.type == TransactionType.refund_reversal
        assert refund_reversal_transaction.processor == Processor.stripe
        assert refund_reversal_transaction.currency == "usd"
        assert refund_reversal_transaction.amount == refund_amount * 1.5
        assert refund_reversal_transaction.tax_amount == refund_tax_amount * 1.5
        assert refund_reversal_transaction.presentment_currency == "eur"
        assert refund_reversal_transaction.presentment_amount == refund_amount
        assert refund_reversal_transaction.presentment_tax_amount == refund_tax_amount

        assert refund_reversal_transaction.account_currency == (
            refund_transaction.account_currency
        )
        assert refund_reversal_transaction.account_amount == (
            -refund_transaction.account_amount
        )

        balance_transaction_repository = BalanceTransactionRepository.from_session(
            session
        )
        balance_transactions = await balance_transaction_repository.get_all(
            balance_transaction_repository.get_base_statement()
            .order_by(Transaction.created_at.asc())
            .options(
                joinedload(Transaction.balance_reversal_transaction),
                joinedload(Transaction.account),
                joinedload(Transaction.payment_transaction),
            )
        )
        assert len(balance_transactions) == 6

        assert balance_transactions[0] == outgoing_balance  # From Polar...
        assert balance_transactions[1] == incoming_balance  # ... to Account
        assert balance_transactions[2] == refund_outgoing_balance  # From Account...
        assert balance_transactions[3] == refund_incoming_balance  # ... to Polar

        reverse_balance_account = balance_transactions[4]  # From Polar...
        assert reverse_balance_account.account is None
        assert reverse_balance_account.balance_reversal_transaction is not None
        assert reverse_balance_account.balance_reversal_transaction == outgoing_balance
        assert reverse_balance_account.amount < 0
        assert reverse_balance_account.amount == -refund_incoming_balance.amount
        assert reverse_balance_account.payment_transaction is None

        reverse_balance_polar = balance_transactions[5]  # ... to Account
        assert reverse_balance_polar.account is not None
        assert reverse_balance_polar.balance_reversal_transaction is not None
        assert reverse_balance_polar.balance_reversal_transaction == incoming_balance
        assert reverse_balance_polar.amount == -refund_outgoing_balance.amount
        assert reverse_balance_polar.payment_transaction is None
