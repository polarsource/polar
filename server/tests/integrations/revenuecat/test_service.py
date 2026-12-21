from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import Mock

import httpx2
import pytest

from polar.integrations.revenuecat.client import RevenueCatUnavailable
from polar.integrations.revenuecat.repository import RevenueCatSubscriptionRepository
from polar.integrations.revenuecat.service import revenuecat as revenuecat_service
from polar.kit.address import Address, CountryAlpha2
from polar.kit.utils import utc_now
from polar.models import (
    Customer,
    Order,
    Organization,
    Product,
    RevenueCatIntegration,
    Subscription,
)
from polar.models.order import OrderBillingReasonInternal, OrderStatus
from polar.models.revenuecat_integration import RevenueCatIntegrationStatus
from polar.models.subscription import SubscriptionStatus
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_order,
    create_payment,
    create_refund,
    create_trialing_subscription,
)

type Reports = Callable[[], list[dict[str, Any]]]

PAID_AT = datetime(2026, 1, 1, 0, 20, tzinfo=UTC)
PERIOD_START = datetime(2026, 1, 1, 0, 0, 0, 123456, tzinfo=UTC)
PERIOD_END = datetime(2027, 6, 1, 0, 0, 0, 123456, tzinfo=UTC)
NEXT_PERIOD_END = datetime(2027, 7, 1, 0, 0, 0, 123456, tzinfo=UTC)


async def _subscribe(
    save_fixture: SaveFixture, product: Product, customer: Customer
) -> tuple[Subscription, Order]:
    subscription = await create_active_subscription(
        save_fixture,
        product=product,
        customer=customer,
        current_period_start=PERIOD_START,
        current_period_end=PERIOD_END,
    )
    order = await create_order(
        save_fixture,
        product=product,
        customer=customer,
        subscription=subscription,
        subtotal_amount=1000,
        tax_amount=250,
        billing_reason=OrderBillingReasonInternal.subscription_create,
        billing_address=Address(country=CountryAlpha2("FR")),
    )
    return subscription, order


@pytest.mark.anyio
class TestSyncOrder:
    async def test_first_subscription_order(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        integration: RevenueCatIntegration,
        product: Product,
        app_customer: Customer,
        report_mock: Mock,
        reports: Reports,
    ) -> None:
        subscription, order = await _subscribe(save_fixture, product, app_customer)

        await revenuecat_service.sync_order(session, order.id, PAID_AT)

        [body] = reports()
        updated_at = body["purchase"].pop("updated_at")
        assert datetime.fromisoformat(updated_at) <= utc_now()
        assert body == {
            "purchase": {
                "object": "external_subscription",
                "customer_id": "app-user",
                "source_subscription_identifier": str(subscription.id),
                "source_product_identifier": str(product.id),
                "current_period_starts_at": "2026-01-01T00:00:00.123+00:00",
                "current_period_ends_at": "2027-06-01T00:00:00.123+00:00",
                "gives_access": True,
                "status": "active",
                "auto_renewal_status": "will_renew",
                "environment": "sandbox",
            },
            "payment": {
                "object": "external_subscription_payment",
                "source_subscription_identifier": str(subscription.id),
                "payment_identifier": str(order.id),
                "processed_at": "2026-01-01T00:20:00.000+00:00",
                "country": "FR",
                "amount_in_local_currency": {
                    "currency": "USD",
                    "gross": "12.5",
                    "tax": "2.5",
                },
            },
        }
        request = report_mock.call_args.args[0]
        assert request.headers["Authorization"] == "Bearer sk_test"

    async def test_one_time(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        integration: RevenueCatIntegration,
        product_one_time: Product,
        app_customer: Customer,
        reports: Reports,
    ) -> None:
        order = await create_order(
            save_fixture,
            product=product_one_time,
            customer=app_customer,
            subtotal_amount=1000,
            currency="jpy",
        )

        await revenuecat_service.sync_order(session, order.id, PAID_AT)

        [body] = reports()
        assert body["purchase"]["object"] == "external_purchase"
        assert body["purchase"]["status"] == "owned"
        assert body["purchase"]["updated_at"] == order.created_at.isoformat(
            timespec="milliseconds"
        )
        assert body["payment"]["object"] == "external_purchase_payment"
        assert body["payment"]["source_purchase_identifier"] == str(order.id)
        assert body["payment"]["amount_in_local_currency"] == {
            "currency": "JPY",
            "gross": "1000",
            "tax": "0",
        }

    async def test_paid_with_customer_balance(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        integration: RevenueCatIntegration,
        product_one_time: Product,
        app_customer: Customer,
        reports: Reports,
    ) -> None:
        partial = await create_order(
            save_fixture,
            product=product_one_time,
            customer=app_customer,
            subtotal_amount=1000,
            tax_amount=200,
            applied_balance_amount=-600,
        )
        full = await create_order(
            save_fixture,
            product=product_one_time,
            customer=app_customer,
            subtotal_amount=1000,
            applied_balance_amount=-1000,
        )

        await revenuecat_service.sync_order(session, partial.id, PAID_AT)
        await revenuecat_service.sync_order(session, full.id, PAID_AT)

        partial_body, full_body = reports()
        assert partial_body["payment"]["amount_in_local_currency"] == {
            "currency": "USD",
            "gross": "6",
            "tax": "1",
        }
        assert "payment" not in full_body

    async def test_customer_without_external_id(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        integration: RevenueCatIntegration,
        product: Product,
        product_one_time: Product,
        customer: Customer,
        report_mock: Mock,
    ) -> None:
        _, subscription_order = await _subscribe(save_fixture, product, customer)
        order = await create_order(
            save_fixture, product=product_one_time, customer=customer
        )

        await revenuecat_service.sync_order(session, subscription_order.id, PAID_AT)
        await revenuecat_service.sync_order(session, order.id, PAID_AT)

        report_mock.assert_not_called()

    async def test_invalid_credentials(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        integration: RevenueCatIntegration,
        product: Product,
        app_customer: Customer,
        report_mock: Mock,
    ) -> None:
        report_mock.return_value = httpx2.Response(401)
        subscription, order = await _subscribe(save_fixture, product, app_customer)

        await revenuecat_service.sync_order(session, order.id, PAID_AT)
        await revenuecat_service.sync_order(session, order.id, PAID_AT)

        assert integration.status == RevenueCatIntegrationStatus.invalid_credentials
        assert integration.last_error_at is not None
        report_mock.assert_called_once()
        repository = RevenueCatSubscriptionRepository.from_session(session)
        assert await repository.get_by_subscription(subscription.id) is None

    async def test_rejected(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        integration: RevenueCatIntegration,
        product: Product,
        app_customer: Customer,
        report_mock: Mock,
    ) -> None:
        report_mock.return_value = httpx2.Response(
            400, json={"code": 7226, "message": "Some parameters are incorrect."}
        )
        _, order = await _subscribe(save_fixture, product, app_customer)

        await revenuecat_service.sync_order(session, order.id, PAID_AT)

        assert integration.status == RevenueCatIntegrationStatus.active
        assert integration.last_error is not None
        assert "Some parameters are incorrect." in integration.last_error

    @pytest.mark.parametrize("status_code", [409, 429, 500])
    async def test_unavailable(
        self,
        status_code: int,
        session: AsyncSession,
        save_fixture: SaveFixture,
        integration: RevenueCatIntegration,
        product: Product,
        app_customer: Customer,
        report_mock: Mock,
    ) -> None:
        report_mock.return_value = httpx2.Response(
            status_code, headers={"Retry-After": "7"}
        )
        _, order = await _subscribe(save_fixture, product, app_customer)

        with pytest.raises(RevenueCatUnavailable) as exc_info:
            await revenuecat_service.sync_order(session, order.id, PAID_AT)

        assert exc_info.value.retry_after == 7


@pytest.mark.anyio
class TestSyncSubscription:
    async def test_not_paid_yet(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        integration: RevenueCatIntegration,
        product: Product,
        app_customer: Customer,
        report_mock: Mock,
    ) -> None:
        subscription, _ = await _subscribe(save_fixture, product, app_customer)

        await revenuecat_service.sync_subscription(session, subscription.id)

        report_mock.assert_not_called()

    async def test_trial(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        integration: RevenueCatIntegration,
        product: Product,
        app_customer: Customer,
        reports: Reports,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=app_customer
        )

        await revenuecat_service.sync_subscription(session, subscription.id)

        [body] = reports()
        assert body["purchase"]["status"] == "trialing"
        assert body["purchase"]["gives_access"] is True
        assert "payment" not in body

    async def test_unchanged(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        integration: RevenueCatIntegration,
        product: Product,
        app_customer: Customer,
        report_mock: Mock,
    ) -> None:
        subscription, order = await _subscribe(save_fixture, product, app_customer)
        await revenuecat_service.sync_order(session, order.id, PAID_AT)

        await revenuecat_service.sync_subscription(session, subscription.id)

        report_mock.assert_called_once()

    async def test_renewal_keeps_access_before_payment(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        integration: RevenueCatIntegration,
        product: Product,
        app_customer: Customer,
        reports: Reports,
    ) -> None:
        subscription, order = await _subscribe(save_fixture, product, app_customer)
        await revenuecat_service.sync_order(session, order.id, PAID_AT)
        subscription.current_period_start = PERIOD_END
        subscription.current_period_end = NEXT_PERIOD_END
        await save_fixture(subscription)
        renewal = await create_order(
            save_fixture,
            product=product,
            customer=app_customer,
            subscription=subscription,
            billing_reason=OrderBillingReasonInternal.subscription_cycle,
        )

        await revenuecat_service.sync_subscription(session, subscription.id)
        await revenuecat_service.sync_order(session, renewal.id, PAID_AT)

        first, period, payment = reports()
        assert (
            period["purchase"]["current_period_starts_at"]
            == first["purchase"]["current_period_ends_at"]
        )
        assert period["purchase"]["gives_access"] is True
        assert "payment" not in period
        assert "purchase" not in payment
        assert payment["payment"]["payment_identifier"] == str(renewal.id)

    @pytest.mark.parametrize(
        ("grace_period", "status", "gives_access"),
        [(0, "in_billing_retry", False), (7, "in_grace_period", True)],
    )
    async def test_past_due_and_recovery(
        self,
        grace_period: int,
        status: str,
        gives_access: bool,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        integration: RevenueCatIntegration,
        product: Product,
        app_customer: Customer,
        reports: Reports,
    ) -> None:
        organization.subscription_settings = {
            **organization.subscription_settings,
            "benefit_revocation_grace_period": grace_period,
        }
        await save_fixture(organization)
        subscription, order = await _subscribe(save_fixture, product, app_customer)
        await revenuecat_service.sync_order(session, order.id, PAID_AT)

        past_due_at = utc_now()
        subscription.status = SubscriptionStatus.past_due
        subscription.past_due_at = past_due_at
        await save_fixture(subscription)
        await revenuecat_service.sync_subscription(session, subscription.id)
        subscription.status = SubscriptionStatus.active
        subscription.past_due_at = None
        await save_fixture(subscription)
        await revenuecat_service.sync_subscription(session, subscription.id)

        first, past_due, recovered = (body["purchase"] for body in reports())
        assert past_due["status"] == status
        assert past_due["gives_access"] is gives_access
        assert past_due["current_period_ends_at"] == (
            (past_due_at + timedelta(days=grace_period)).isoformat(
                timespec="milliseconds"
            )
            if grace_period
            else first["current_period_ends_at"]
        )
        assert recovered["status"] == "active"
        assert (
            first["current_period_starts_at"]
            == past_due["current_period_starts_at"]
            == recovered["current_period_starts_at"]
        )
        assert recovered["current_period_ends_at"] == first["current_period_ends_at"]
        assert first["updated_at"] <= past_due["updated_at"] <= recovered["updated_at"]

    async def test_cancellation(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        integration: RevenueCatIntegration,
        product: Product,
        app_customer: Customer,
        reports: Reports,
    ) -> None:
        subscription, order = await _subscribe(save_fixture, product, app_customer)
        await revenuecat_service.sync_order(session, order.id, PAID_AT)

        subscription.cancel_at_period_end = True
        await save_fixture(subscription)
        await revenuecat_service.sync_subscription(session, subscription.id)
        subscription.status = SubscriptionStatus.canceled
        subscription.current_period_end = utc_now()
        await save_fixture(subscription)
        await revenuecat_service.sync_subscription(session, subscription.id)

        first, canceled, expired = (body["purchase"] for body in reports())
        assert canceled["gives_access"] is True
        assert canceled["auto_renewal_status"] == "will_not_renew"
        assert expired["status"] == "expired"
        assert expired["gives_access"] is False
        assert expired["current_period_ends_at"] == first["current_period_ends_at"]

    async def test_product_change_opens_new_period(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        integration: RevenueCatIntegration,
        product: Product,
        product_second: Product,
        app_customer: Customer,
        reports: Reports,
    ) -> None:
        subscription, order = await _subscribe(save_fixture, product, app_customer)
        await revenuecat_service.sync_order(session, order.id, PAID_AT)

        subscription.product = product_second
        await save_fixture(subscription)
        await revenuecat_service.sync_subscription(session, subscription.id)
        subscription.cancel_at_period_end = True
        await save_fixture(subscription)
        await revenuecat_service.sync_subscription(session, subscription.id)

        first, changed, canceled = (body["purchase"] for body in reports())
        assert changed["source_product_identifier"] == str(product_second.id)
        assert changed["current_period_starts_at"] > first["current_period_starts_at"]
        assert changed["current_period_ends_at"] == first["current_period_ends_at"]
        assert (
            canceled["current_period_starts_at"] == changed["current_period_starts_at"]
        )


@pytest.mark.anyio
class TestSyncRefund:
    @pytest.mark.parametrize("full", [True, False])
    async def test_one_time(
        self,
        full: bool,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        integration: RevenueCatIntegration,
        product_one_time: Product,
        app_customer: Customer,
        reports: Reports,
    ) -> None:
        order = await create_order(
            save_fixture,
            product=product_one_time,
            customer=app_customer,
            status=OrderStatus.refunded if full else OrderStatus.partially_refunded,
        )
        payment = await create_payment(save_fixture, organization, order=order)
        refund = await create_refund(
            save_fixture, order, payment, amount=400, tax_amount=100
        )

        await revenuecat_service.sync_refund(session, refund.id)

        [body] = reports()
        assert body["payment"]["payment_identifier"] == str(refund.id)
        assert body["payment"]["amount_in_local_currency"] == {
            "currency": "USD",
            "gross": "-5",
            "tax": "-1",
        }
        if full:
            assert body["purchase"]["status"] == "refunded"
            assert body["purchase"]["updated_at"] == order.created_at.isoformat(
                timespec="milliseconds"
            )
        else:
            assert "purchase" not in body

    async def test_order_older_than_integration(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        integration: RevenueCatIntegration,
        product_one_time: Product,
        app_customer: Customer,
        report_mock: Mock,
    ) -> None:
        order = await create_order(
            save_fixture,
            product=product_one_time,
            customer=app_customer,
            created_at=integration.created_at - timedelta(days=1),
        )
        payment = await create_payment(save_fixture, organization, order=order)
        refund = await create_refund(save_fixture, order, payment)

        await revenuecat_service.sync_refund(session, refund.id)

        report_mock.assert_not_called()


@pytest.mark.anyio
class TestConnect:
    async def test_replace_key_resyncs_tracked_subscriptions(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        integration: RevenueCatIntegration,
        product: Product,
        app_customer: Customer,
        report_mock: Mock,
        verify_mock: Mock,
        enqueue_job_mock: Mock,
    ) -> None:
        subscription, order = await _subscribe(save_fixture, product, app_customer)
        await revenuecat_service.sync_order(session, order.id, PAID_AT)
        integration.status = RevenueCatIntegrationStatus.invalid_credentials
        await save_fixture(integration)

        updated = await revenuecat_service.connect(session, organization.id, "sk_new")

        assert updated.id == integration.id
        assert updated.status == RevenueCatIntegrationStatus.active
        assert await updated.get_api_key() == "sk_new"
        enqueue_job_mock.assert_called_once_with(
            "revenuecat.sync_subscription", subscription.id, delay=None
        )
