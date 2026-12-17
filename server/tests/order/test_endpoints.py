import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.auth.models import AuthSubject
from polar.auth.scope import Scope
from polar.enums import SubscriptionRecurringInterval, TaxBehavior
from polar.kit.utils import utc_now
from polar.models import Customer, Order, Organization, Product, User, UserOrganization
from polar.models.discount import DiscountDuration, DiscountType
from polar.models.order import OrderStatus
from polar.models.subscription import SubscriptionStatus
from polar.order.service import PaymentFailed, PaymentFailedReason
from polar.tax.tax_id import TaxIDFormat
from polar.version import V2026_10, V2027_01
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_canceled_subscription,
    create_discount,
    create_meter,
    create_order,
    create_product,
    create_product_unit_based,
    create_subscription,
)


@pytest.fixture
async def orders(
    save_fixture: SaveFixture, product: Product, customer: Customer
) -> list[Order]:
    return [await create_order(save_fixture, product=product, customer=customer)]


@pytest.fixture
async def order_organization_second(
    save_fixture: SaveFixture,
    product_organization_second: Product,
    customer_organization_second: Customer,
) -> Order:
    return await create_order(
        save_fixture,
        product=product_organization_second,
        customer=customer_organization_second,
    )


@pytest.mark.anyio
class TestListOrders:
    @pytest.mark.auth(
        AuthSubjectFixture(subject="platform", scopes={Scope.orders_read})
    )
    async def test_platform_only_sees_owned_orders(
        self, client: AsyncClient, orders: list[Order], order_organization_second: Order
    ) -> None:
        response = await client.get("/v1/orders/")
        assert response.status_code == 200
        assert {item["id"] for item in response.json()["items"]} == {
            str(order.id) for order in orders
        }
        response = await client.get(f"/v1/orders/{order_organization_second.id}")
        assert response.status_code == 404

    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/orders/")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_not_organization_member(
        self, client: AsyncClient, orders: list[Order]
    ) -> None:
        response = await client.get("/v1/orders/")

        assert response.status_code == 200

        json = response.json()
        assert json["pagination"]["total_count"] == 0

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.orders_read}),
    )
    async def test_user_valid(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        orders: list[Order],
    ) -> None:
        response = await client.get("/v1/orders/")

        assert response.status_code == 200

        json = response.json()
        assert json["pagination"]["total_count"] == len(orders)

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.orders_read}),
    )
    async def test_fixed_discount(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.fixed,
            amounts={"usd": 1000},
            duration=DiscountDuration.forever,
            organization=organization,
        )
        await create_order(
            save_fixture, product=product, customer=customer, discount=discount
        )

        response = await client.get("/v1/orders/")

        assert response.status_code == 200

        json = response.json()
        assert json["pagination"]["total_count"] == 1
        item_discount = json["items"][0]["discount"]
        assert item_discount["amount"] == 1000
        assert item_discount["currency"] == "usd"

    @pytest.mark.auth
    async def test_metadata_filter(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        await create_order(
            save_fixture,
            product=product,
            customer=customer,
            user_metadata={"reference_id": "ABC"},
        )
        await create_order(
            save_fixture,
            product=product,
            customer=customer,
            user_metadata={"reference_id": "DEF"},
        )
        await create_order(
            save_fixture,
            product=product,
            customer=customer,
            user_metadata={"reference_id": "GHI"},
        )

        response = await client.get(
            "/v1/orders/", params={"metadata[reference_id]": ["ABC", "DEF"]}
        )

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 2

    @pytest.mark.auth
    async def test_created_at_date_range(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        await create_order(
            save_fixture,
            product=product,
            customer=customer,
            created_at=datetime(2024, 3, 15, tzinfo=UTC),
        )
        await create_order(
            save_fixture,
            product=product,
            customer=customer,
            created_at=datetime(2024, 6, 15, tzinfo=UTC),
        )
        await create_order(
            save_fixture,
            product=product,
            customer=customer,
            created_at=datetime(2024, 9, 15, tzinfo=UTC),
        )

        response = await client.get(
            "/v1/orders/",
            params={
                "created_after": "2024-03-01T00:00:00Z",
                "created_before": "2024-07-01T00:00:00Z",
            },
        )
        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 2

    @pytest.mark.auth
    async def test_status_filter(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        for status in (OrderStatus.paid, OrderStatus.refunded, OrderStatus.pending):
            await create_order(
                save_fixture,
                product=product,
                customer=customer,
                status=status,
            )

        response = await client.get(
            "/v1/orders/",
            params={"status": [OrderStatus.paid.value, OrderStatus.refunded.value]},
        )

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 2
        assert {item["status"] for item in json["items"]} == {
            OrderStatus.paid.value,
            OrderStatus.refunded.value,
        }

    @pytest.mark.auth
    @pytest.mark.api_version(V2027_01)
    async def test_external_product_id(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        product_second: Product,
        customer: Customer,
    ) -> None:
        old_pro = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="pro",
        )
        old_pro.is_current = False
        await save_fixture(old_pro)
        new_pro = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="pro",
        )
        for product in (old_pro, new_pro, product_second):
            await create_order(save_fixture, product=product, customer=customer)

        response = await client.get(
            "/v1/orders/", params={"external_product_id": "pro"}
        )

        assert response.status_code == 200
        json = response.json()
        assert {item["product_id"] for item in json["items"]} == {
            str(old_pro.id),
            str(new_pro.id),
        }

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_read}))
    async def test_organization_scoped_session(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        auth_subject: AuthSubject[User],
        user: User,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
        orders: list[Order],
        order_organization_second: Order,
    ) -> None:
        # Member of both organizations.
        await save_fixture(
            UserOrganization(user=user, organization=organization_second)
        )

        # Unscoped session sees orders from both organizations.
        response = await client.get("/v1/orders/")
        assert response.status_code == 200
        assert response.json()["pagination"]["total_count"] == len(orders) + 1

        # Down-scoping the session to one org hides the other org's orders.
        auth_subject.organization_ids = frozenset({organization.id})
        response = await client.get("/v1/orders/")
        assert response.status_code == 200
        returned_ids = {item["id"] for item in response.json()["items"]}
        assert returned_ids == {str(order.id) for order in orders}
        assert str(order_organization_second.id) not in returned_ids


@pytest.mark.anyio
class TestGetOrder:
    async def test_anonymous(self, client: AsyncClient, orders: list[Order]) -> None:
        response = await client.get(f"/v1/orders/{orders[0].id}")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_existing(self, client: AsyncClient) -> None:
        response = await client.get(f"/v1/orders/{uuid.uuid4()}")

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_user_not_organization_member(
        self, client: AsyncClient, orders: list[Order]
    ) -> None:
        response = await client.get(f"/v1/orders/{orders[0].id}")

        assert response.status_code == 404

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.orders_read}),
    )
    async def test_user_valid(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        orders: list[Order],
    ) -> None:
        response = await client.get(f"/v1/orders/{orders[0].id}")

        assert response.status_code == 200

        json = response.json()
        assert json["id"] == str(orders[0].id)
        assert "receipt_number" in json
        assert json["receipt_number"] is None

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.orders_read}),
    )
    async def test_organization(self, client: AsyncClient, orders: list[Order]) -> None:
        response = await client.get(f"/v1/orders/{orders[0].id}")

        assert response.status_code == 200

        json = response.json()
        assert json["id"] == str(orders[0].id)

    @pytest.mark.auth
    async def test_custom_field(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            custom_field_data={"test": None},
        )

        response = await client.get(f"/v1/orders/{order.id}")

        assert response.status_code == 200

        json = response.json()
        assert json["custom_field_data"] == {"test": None}

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.orders_read}),
    )
    async def test_next_payment_attempt_at(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        next_attempt = datetime(2025, 6, 24, 14, 32, tzinfo=UTC)
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.pending,
            next_payment_attempt_at=next_attempt,
        )

        response = await client.get(f"/v1/orders/{order.id}")

        assert response.status_code == 200
        assert response.json()[
            "next_payment_attempt_at"
        ] == next_attempt.isoformat().replace("+00:00", "Z")

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.orders_read}),
    )
    @pytest.mark.api_version(V2027_01)
    async def test_tax_fields(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            tax_behavior=TaxBehavior.inclusive,
        )
        order.tax_id = ("FR61954506077", TaxIDFormat.eu_vat)
        await save_fixture(order)

        response = await client.get(f"/v1/orders/{order.id}")

        assert response.status_code == 200
        json = response.json()
        assert json["tax_behavior"] == TaxBehavior.inclusive
        assert json["tax_id"] == ["FR61954506077", "eu_vat"]

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.orders_read}),
    )
    @pytest.mark.api_version(V2026_10)
    async def test_tax_fields_excluded_before_2027_01(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            tax_behavior=TaxBehavior.inclusive,
        )

        response = await client.get(f"/v1/orders/{order.id}")

        assert response.status_code == 200
        json = response.json()
        assert "tax_behavior" not in json
        assert "tax_id" not in json


@pytest.mark.anyio
class TestExportOrders:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/orders/export")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_not_organization_member(
        self, client: AsyncClient, orders: list[Order]
    ) -> None:
        response = await client.get("/v1/orders/export")

        assert response.status_code == 200
        assert response.headers["content-type"] == "text/csv; charset=utf-8"
        assert (
            response.headers["content-disposition"]
            == 'attachment; filename="polar-orders.csv"'
        )

        # Should only have header row since user is not a member
        csv_lines = response.text.strip().split("\r\n")
        assert len(csv_lines) == 1
        assert (
            csv_lines[0]
            == "Email,Created At,Product,Net Amount,Currency,Status,Invoice number"
        )

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.orders_read}),
    )
    async def test_user_valid(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        orders: list[Order],
    ) -> None:
        response = await client.get("/v1/orders/export")

        assert response.status_code == 200
        assert response.headers["content-type"] == "text/csv; charset=utf-8"
        assert (
            response.headers["content-disposition"]
            == 'attachment; filename="polar-orders.csv"'
        )

        csv_lines = response.text.strip().split("\r\n")
        assert len(csv_lines) == len(orders) + 1  # +1 for header

        # Verify header
        assert (
            csv_lines[0]
            == "Email,Created At,Product,Net Amount,Currency,Status,Invoice number"
        )

        # Verify data row contains expected fields
        order = orders[0]
        data_row = csv_lines[1]
        assert order.product is not None
        assert order.customer.email is not None
        assert order.customer.email in data_row
        assert order.description in data_row
        assert order.currency in data_row
        assert order.status.value in data_row

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.orders_read}),
    )
    async def test_organization(self, client: AsyncClient, orders: list[Order]) -> None:
        response = await client.get("/v1/orders/export")

        assert response.status_code == 200
        assert response.headers["content-type"] == "text/csv; charset=utf-8"

        csv_lines = response.text.strip().split("\r\n")
        assert len(csv_lines) == len(orders) + 1

    @pytest.mark.auth
    async def test_filter_by_product(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        product: Product,
        product_second: Product,
        customer: Customer,
    ) -> None:
        order1 = await create_order(
            save_fixture,
            product=product,
            customer=customer,
        )
        order2 = await create_order(
            save_fixture,
            product=product_second,
            customer=customer,
        )

        # Filter by product - should only get order1
        response = await client.get(
            "/v1/orders/export",
            params={"product_id": str(product.id)},
        )

        assert response.status_code == 200
        csv_lines = response.text.strip().split("\r\n")
        assert len(csv_lines) == 2  # Header + 1 order

        # Verify only the filtered order is in the export by checking invoice numbers
        assert order1.invoice_number is not None
        assert order2.invoice_number is not None
        assert order1.invoice_number in csv_lines[1]
        assert order2.invoice_number not in response.text

    @pytest.mark.auth
    @pytest.mark.api_version(V2027_01)
    async def test_filter_by_external_product_id(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        product_second: Product,
        customer: Customer,
    ) -> None:
        old_pro = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            name="Pro v1",
            external_id="pro",
        )
        old_pro.is_current = False
        await save_fixture(old_pro)
        new_pro = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            name="Pro v2",
            external_id="pro",
        )
        for product in (old_pro, new_pro, product_second):
            await create_order(save_fixture, product=product, customer=customer)

        response = await client.get(
            "/v1/orders/export",
            params={"external_product_id": "pro", "columns": ["product"]},
        )

        assert response.status_code == 200
        csv_lines = response.text.strip().split("\r\n")
        assert sorted(csv_lines[1:]) == ["Pro v1", "Pro v2"]

    @pytest.mark.auth
    async def test_filter_by_status(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        paid_order = await create_order(
            save_fixture, product=product, customer=customer, status=OrderStatus.paid
        )
        refunded_order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.refunded,
        )

        response = await client.get("/v1/orders/export", params={"status": "refunded"})

        assert response.status_code == 200
        csv_lines = response.text.strip().split("\r\n")
        assert len(csv_lines) == 2
        assert refunded_order.invoice_number is not None
        assert paid_order.invoice_number is not None
        assert refunded_order.invoice_number in csv_lines[1]
        assert paid_order.invoice_number not in response.text

    @pytest.mark.auth
    async def test_filter_by_date_range(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        old_order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            created_at=datetime(2024, 1, 15, tzinfo=UTC),
        )
        recent_order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            created_at=datetime(2024, 6, 15, tzinfo=UTC),
        )

        response = await client.get(
            "/v1/orders/export",
            params={
                "created_after": "2024-06-01T00:00:00Z",
                "created_before": "2024-06-30T23:59:59Z",
            },
        )

        assert response.status_code == 200
        assert (
            response.headers["content-disposition"]
            == 'attachment; filename="polar-orders-2024-06-01-2024-06-30.csv"'
        )
        csv_lines = response.text.strip().split("\r\n")
        assert len(csv_lines) == 2
        assert recent_order.invoice_number is not None
        assert old_order.invoice_number is not None
        assert recent_order.invoice_number in csv_lines[1]
        assert old_order.invoice_number not in response.text

    @pytest.mark.auth
    async def test_naive_date_bounds(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(
            "/v1/orders/export",
            params={"created_after": "2024-06-01T00:00:00"},
        )

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_custom_columns(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        orders: list[Order],
    ) -> None:
        response = await client.get(
            "/v1/orders/export",
            params={
                "columns": [
                    "email",
                    "subtotal_amount",
                    "tax_amount",
                    "total_amount",
                    "billing_reason",
                ]
            },
        )

        assert response.status_code == 200
        csv_lines = response.text.strip().split("\r\n")
        assert csv_lines[0] == "Email,Subtotal,Tax,Total,Billing Reason"
        order = orders[0]
        assert order.customer.email is not None
        assert order.customer.email in csv_lines[1]
        assert "purchase" in csv_lines[1]

    @pytest.mark.auth
    async def test_invalid_column(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        orders: list[Order],
    ) -> None:
        response = await client.get(
            "/v1/orders/export", params={"columns": ["not_a_column"]}
        )

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_timezone(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        await create_order(
            save_fixture,
            product=product,
            customer=customer,
            created_at=datetime(2024, 6, 15, 23, 0, tzinfo=UTC),
        )

        response = await client.get(
            "/v1/orders/export", params={"timezone": "Europe/Stockholm"}
        )

        assert response.status_code == 200
        csv_lines = response.text.strip().split("\r\n")
        assert "2024-06-16T01:00:00+02:00" in csv_lines[1]

    @pytest.mark.auth
    async def test_invalid_timezone(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        orders: list[Order],
    ) -> None:
        response = await client.get(
            "/v1/orders/export", params={"timezone": "Not/AZone"}
        )

        assert response.status_code == 422


@pytest.mark.anyio
class TestUpdateOrder:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.patch(f"/v1/orders/{uuid.uuid4()}")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_order(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        order_organization_second: Order,
    ) -> None:
        response = await client.patch(
            f"/v1/orders/{order_organization_second.id}",
            json={},
        )

        assert response.status_code == 404


@pytest.mark.anyio
class TestGenerateOrderInvoice:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post(f"/v1/orders/{uuid.uuid4()}/invoice")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_order(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        order_organization_second: Order,
    ) -> None:
        response = await client.post(
            f"/v1/orders/{order_organization_second.id}/invoice"
        )

        assert response.status_code == 404


@pytest.mark.anyio
class TestGetOrderInvoice:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get(f"/v1/orders/{uuid.uuid4()}/invoice")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_order(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        order_organization_second: Order,
    ) -> None:
        response = await client.get(
            f"/v1/orders/{order_organization_second.id}/invoice"
        )

        assert response.status_code == 404


@pytest.mark.anyio
class TestGetOrderReceipt:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get(f"/v1/orders/{uuid.uuid4()}/receipt")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_order(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        order_organization_second: Order,
    ) -> None:
        response = await client.get(
            f"/v1/orders/{order_organization_second.id}/receipt"
        )

        assert response.status_code == 404

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_read}))
    async def test_404_when_no_receipt_number(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        orders: list[Order],
    ) -> None:
        order = orders[0]
        response = await client.get(f"/v1/orders/{order.id}/receipt")

        assert response.status_code == 404

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_read}))
    async def test_202_when_pending_render(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        user_organization: UserOrganization,
        orders: list[Order],
    ) -> None:
        order = orders[0]
        order.receipt_number = "RCPT-FOO-0001"
        await save_fixture(order)

        enqueue_mock = mocker.patch("polar.receipt.service.enqueue_job")

        response = await client.get(f"/v1/orders/{order.id}/receipt")

        assert response.status_code == 202
        enqueue_mock.assert_called_once_with("receipt.render", order_id=order.id)

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_read}))
    async def test_200_when_receipt_ready(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        user_organization: UserOrganization,
        orders: list[Order],
    ) -> None:
        order = orders[0]
        order.receipt_number = "RCPT-FOO-0001"
        order.receipt_path = f"{order.organization_id}/{order.id}/receipt.pdf"
        await save_fixture(order)

        s3_mock = mocker.patch("polar.receipt.service.S3Service")
        s3_mock.return_value.generate_presigned_download_url.return_value = (
            "https://example.com/signed-url",
            datetime(2030, 1, 1, tzinfo=UTC),
        )

        response = await client.get(f"/v1/orders/{order.id}/receipt")

        assert response.status_code == 200
        assert response.json() == {"url": "https://example.com/signed-url"}


@pytest.fixture
async def off_session_organization(
    save_fixture: SaveFixture, organization: Organization
) -> Organization:
    organization.feature_settings = {
        **organization.feature_settings,
        "off_session_charges_enabled": True,
    }
    await save_fixture(organization)
    return organization


@pytest.mark.anyio
class TestCreateOrder:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post("/v1/orders/", json={})
        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    async def test_user_not_organization_member(
        self,
        client: AsyncClient,
        off_session_organization: Organization,
        product_one_time: Product,
        customer: Customer,
    ) -> None:
        # The authenticated user is not a member of the target organization
        # (no user_organization fixture), so it isn't resolvable.
        response = await client.post(
            "/v1/orders/",
            json={
                "organization_id": str(off_session_organization.id),
                "customer_id": str(customer.id),
                "product_id": str(product_one_time.id),
            },
        )
        assert response.status_code == 422

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    async def test_feature_flag_disabled(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        product_one_time: Product,
        customer: Customer,
    ) -> None:
        response = await client.post(
            "/v1/orders/",
            json={
                "organization_id": str(organization.id),
                "customer_id": str(customer.id),
                "product_id": str(product_one_time.id),
            },
        )
        assert response.status_code == 403

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    async def test_valid(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        off_session_organization: Organization,
        product_one_time: Product,
        customer: Customer,
    ) -> None:
        response = await client.post(
            "/v1/orders/",
            json={
                "organization_id": str(off_session_organization.id),
                "customer_id": str(customer.id),
                "product_id": str(product_one_time.id),
            },
        )
        assert response.status_code == 201
        body = response.json()
        assert body["status"] == OrderStatus.draft
        assert body["invoice_number"] is None
        assert body["customer_id"] == str(customer.id)
        assert body["product_id"] == str(product_one_time.id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    async def test_valid_external_ids(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        off_session_organization: Organization,
        customer_external_id: Customer,
    ) -> None:
        await create_product(
            save_fixture,
            organization=off_session_organization,
            recurring_interval=None,
            external_id="topup",
            is_current=False,
        )
        current = await create_product(
            save_fixture,
            organization=off_session_organization,
            recurring_interval=None,
            external_id="topup",
        )

        response = await client.post(
            "/v1/orders/",
            json={
                "organization_id": str(off_session_organization.id),
                "external_customer_id": customer_external_id.external_id,
                "external_product_id": "topup",
            },
        )

        assert response.status_code == 201
        body = response.json()
        assert body["status"] == OrderStatus.draft
        assert body["customer_id"] == str(customer_external_id.id)
        assert body["product_id"] == str(current.id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    async def test_unknown_external_ids(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
        off_session_organization: Organization,
        product_one_time: Product,
        customer_external_id: Customer,
    ) -> None:
        product_one_time.external_id = "topup"
        await save_fixture(product_one_time)

        unknown_product = await client.post(
            "/v1/orders/",
            json={
                "organization_id": str(off_session_organization.id),
                "external_customer_id": customer_external_id.external_id,
                "external_product_id": "unknown",
            },
        )
        unknown_customer = await client.post(
            "/v1/orders/",
            json={
                "organization_id": str(off_session_organization.id),
                "external_customer_id": "unknown",
                "external_product_id": "topup",
            },
        )

        assert unknown_product.status_code == 422
        assert unknown_product.json()["detail"][0]["loc"] == [
            "body",
            "external_product_id",
        ]
        assert unknown_customer.status_code == 422
        assert unknown_customer.json()["detail"][0]["loc"] == [
            "body",
            "external_customer_id",
        ]

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    async def test_product_id_with_external_customer_id(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        off_session_organization: Organization,
        product_one_time: Product,
        customer_external_id: Customer,
    ) -> None:
        response = await client.post(
            "/v1/orders/",
            json={
                "organization_id": str(off_session_organization.id),
                "external_customer_id": customer_external_id.external_id,
                "product_id": str(product_one_time.id),
            },
        )

        assert response.status_code == 201
        body = response.json()
        assert body["customer_id"] == str(customer_external_id.id)
        assert body["product_id"] == str(product_one_time.id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    async def test_customer_id_with_external_product_id(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
        off_session_organization: Organization,
        product_one_time: Product,
        customer: Customer,
    ) -> None:
        product_one_time.external_id = "topup"
        await save_fixture(product_one_time)

        response = await client.post(
            "/v1/orders/",
            json={
                "organization_id": str(off_session_organization.id),
                "customer_id": str(customer.id),
                "external_product_id": "topup",
            },
        )

        assert response.status_code == 201
        body = response.json()
        assert body["customer_id"] == str(customer.id)
        assert body["product_id"] == str(product_one_time.id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    @pytest.mark.parametrize(
        "references",
        [
            pytest.param({"product_id": True}, id="no customer"),
            pytest.param({"customer_id": True}, id="no product"),
            pytest.param(
                {"customer_id": True, "external_customer_id": True, "product_id": True},
                id="both customer references",
            ),
            pytest.param(
                {"customer_id": True, "product_id": True, "external_product_id": True},
                id="both product references",
            ),
        ],
    )
    async def test_invalid_references(
        self,
        references: dict[str, bool],
        client: AsyncClient,
        user_organization: UserOrganization,
        off_session_organization: Organization,
        product_one_time: Product,
        customer_external_id: Customer,
    ) -> None:
        values = {
            "customer_id": str(customer_external_id.id),
            "external_customer_id": customer_external_id.external_id,
            "product_id": str(product_one_time.id),
            "external_product_id": "topup",
        }
        response = await client.post(
            "/v1/orders/",
            json={
                "organization_id": str(off_session_organization.id),
                **{key: values[key] for key in references},
            },
        )

        assert response.status_code == 422

    @pytest.mark.api_version(V2026_10)
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    async def test_external_ids_before_2027_01(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        off_session_organization: Organization,
        customer_external_id: Customer,
    ) -> None:
        response = await client.post(
            "/v1/orders/",
            json={
                "organization_id": str(off_session_organization.id),
                "external_customer_id": customer_external_id.external_id,
                "external_product_id": "topup",
            },
        )

        assert response.status_code == 422
        assert {
            (error["type"], tuple(error["loc"])) for error in response.json()["detail"]
        } >= {("missing", ("body", "customer_id")), ("missing", ("body", "product_id"))}

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    async def test_missing_organization_id(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        off_session_organization: Organization,
        product_one_time: Product,
        customer: Customer,
    ) -> None:
        # User tokens must specify which organization the order belongs to.
        response = await client.post(
            "/v1/orders/",
            json={
                "customer_id": str(customer.id),
                "product_id": str(product_one_time.id),
            },
        )
        assert response.status_code == 422

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    async def test_valid_unit_based(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        off_session_organization: Organization,
        customer: Customer,
    ) -> None:
        product = await create_product_unit_based(
            save_fixture,
            organization=off_session_organization,
            price_per_unit=2900,
            recurring_interval=None,
        )
        response = await client.post(
            "/v1/orders/",
            json={
                "organization_id": str(off_session_organization.id),
                "customer_id": str(customer.id),
                "product_id": str(product.id),
                "units": 3,
            },
        )
        assert response.status_code == 201
        body = response.json()
        assert body["units"] == 3
        assert body["net_amount"] == 8700

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    async def test_amount_and_units_rejected(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        off_session_organization: Organization,
        customer: Customer,
    ) -> None:
        product = await create_product_unit_based(
            save_fixture,
            organization=off_session_organization,
            price_per_unit=2900,
            recurring_interval=None,
        )
        response = await client.post(
            "/v1/orders/",
            json={
                "organization_id": str(off_session_organization.id),
                "customer_id": str(customer.id),
                "product_id": str(product.id),
                "units": 3,
                "amount": 5000,
            },
        )
        assert response.status_code == 422


@pytest.mark.anyio
class TestFinalizeOrderEndpoint:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post(f"/v1/orders/{uuid.uuid4()}/finalize", json={})
        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    async def test_not_found(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(f"/v1/orders/{uuid.uuid4()}/finalize", json={})
        assert response.status_code == 404

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    async def test_empty_body_allowed(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
    ) -> None:
        # The payload is optional: sending no body at all must not 422.
        response = await client.post(f"/v1/orders/{uuid.uuid4()}/finalize")
        assert response.status_code == 404

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    async def test_412_when_not_draft(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        off_session_organization: Organization,
        orders: list[Order],
    ) -> None:
        # The default `orders` fixture creates orders with status=paid.
        response = await client.post(f"/v1/orders/{orders[0].id}/finalize", json={})
        assert response.status_code == 412

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    async def test_403_when_off_session_disabled(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        # No `off_session_organization` fixture here, so the flag is disabled:
        # finalizing a draft raises OffSessionChargesNotEnabled -> 403.
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.draft,
        )
        response = await client.post(f"/v1/orders/{order.id}/finalize", json={})
        assert response.status_code == 403

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.orders_write}))
    async def test_402_when_payment_fails(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        off_session_organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            status=OrderStatus.draft,
        )
        # A PaymentFailed from the service must map to 402.
        mocker.patch(
            "polar.order.endpoints.order_service.finalize_order",
            new=AsyncMock(side_effect=PaymentFailed(PaymentFailedReason.card_error)),
        )
        response = await client.post(f"/v1/orders/{order.id}/finalize", json={})
        assert response.status_code == 402


@pytest.mark.anyio
class TestPreview:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/orders/preview", json={"subscription_id": str(uuid.uuid4())}
        )

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_found(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/orders/preview", json={"subscription_id": str(uuid.uuid4())}
        )

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_other_organization_subscription(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        product_organization_second: Product,
        customer_organization_second: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product_organization_second,
            customer=customer_organization_second,
        )

        response = await client.post(
            "/v1/orders/preview", json={"subscription_id": str(subscription.id)}
        )

        assert response.status_code == 404

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
        AuthSubjectFixture(scopes={Scope.subscriptions_read}),
    )
    async def test_upcoming_orders(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        response = await client.post(
            "/v1/orders/preview", json={"subscription_id": str(subscription.id)}
        )

        assert response.status_code == 200
        json = response.json()
        assert json["immediate_order"] is None
        assert json["voided_orders"] == []
        assert json["proration_behavior"] is None
        [renewal] = json["upcoming_orders"]
        assert renewal["billing_reason"] == "subscription_cycle"
        assert renewal["subscription_id"] == str(subscription.id)
        assert renewal["customer_id"] == str(customer.id)
        assert renewal["product_id"] == str(product.id)
        assert renewal["total_amount"] == 1000
        [item] = renewal["items"]
        assert item["product_price_id"] == str(product.prices[0].id)
        assert item["proration"] is False

    @pytest.mark.auth
    async def test_meter_cycle(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
            meter_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(30), None, "usd"), (10000, "usd")],
        )
        now = utc_now()
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            current_period_start=now - timedelta(days=40),
        )
        subscription.meter_interval = SubscriptionRecurringInterval.month
        subscription.meter_interval_count = 1
        subscription.current_meter_period_start = now - timedelta(days=10)
        subscription.current_meter_period_end = now + timedelta(days=20)
        await save_fixture(subscription)

        response = await client.post(
            "/v1/orders/preview", json={"subscription_id": str(subscription.id)}
        )

        assert response.status_code == 200
        meter_cycle, renewal = response.json()["upcoming_orders"]
        assert meter_cycle["billing_reason"] == "subscription_meter_cycle"
        assert renewal["billing_reason"] == "subscription_cycle"
        assert meter_cycle["billed_at"] < renewal["billed_at"]
        assert renewal["total_amount"] == 10000

    @pytest.mark.auth
    async def test_revoked_has_no_upcoming_orders(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_canceled_subscription(
            save_fixture, product=product, customer=customer, revoke=True
        )

        response = await client.post(
            "/v1/orders/preview", json={"subscription_id": str(subscription.id)}
        )

        assert response.status_code == 200
        assert response.json()["upcoming_orders"] == []

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.subscriptions_read}))
    async def test_change_requires_write_scope(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        response = await client.post(
            "/v1/orders/preview",
            json={"subscription_id": str(subscription.id), "change": {"revoke": True}},
        )

        assert response.status_code == 403

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
        AuthSubjectFixture(scopes={Scope.subscriptions_write}),
    )
    async def test_product_change(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            current_period_start=utc_now() - timedelta(days=10),
        )
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=product.recurring_interval,
            prices=[(5000, "usd")],
        )

        response = await client.post(
            "/v1/orders/preview",
            json={
                "subscription_id": str(subscription.id),
                "change": {
                    "product_id": str(new_product.id),
                    "proration_behavior": "prorate",
                },
            },
        )

        assert response.status_code == 200
        json = response.json()
        assert json["proration_behavior"] == "prorate"
        assert json["immediate_order"] is None
        [renewal] = json["upcoming_orders"]
        assert renewal["product_id"] == str(new_product.id)
        old_price_id = str(product.prices[0].id)
        new_price_id = str(new_product.prices[0].id)
        assert sorted(
            (item["proration"], item["product_price_id"]) for item in renewal["items"]
        ) == sorted([(True, old_price_id), (True, new_price_id), (False, new_price_id)])

    @pytest.mark.auth
    async def test_seats_change_invoiced(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.active,
            current_period_start=utc_now() - timedelta(days=10),
            seats=2,
        )

        response = await client.post(
            "/v1/orders/preview",
            json={
                "subscription_id": str(subscription.id),
                "change": {"seats": 5, "proration_behavior": "invoice"},
            },
        )

        assert response.status_code == 200
        json = response.json()
        assert json["proration_behavior"] == "invoice"
        immediate = json["immediate_order"]
        assert immediate["billing_reason"] == "subscription_update"
        seat_price_id = str(product.prices[0].id)
        assert {
            (item["proration"], item["product_price_id"]) for item in immediate["items"]
        } == {(True, seat_price_id)}
        assert immediate["total_amount"] > 0
        [renewal] = json["upcoming_orders"]
        assert renewal["total_amount"] == 5000

    @pytest.mark.auth
    async def test_units_change_on_non_unit_subscription(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        response = await client.post(
            "/v1/orders/preview",
            json={"subscription_id": str(subscription.id), "change": {"units": 5}},
        )

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_rejects_ambiguous_change(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        response = await client.post(
            "/v1/orders/preview",
            json={
                "subscription_id": str(subscription.id),
                "change": {"product_id": str(product.id), "seats": 5},
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_change_on_canceled_subscription(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer, cancel_at_period_end=True
        )
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=product.recurring_interval,
            prices=[(5000, "usd")],
        )

        response = await client.post(
            "/v1/orders/preview",
            json={
                "subscription_id": str(subscription.id),
                "change": {"product_id": str(new_product.id)},
            },
        )

        assert response.status_code == 403

    @pytest.mark.auth
    async def test_revoke_stops_collection(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        organization.subscription_settings = {
            **organization.subscription_settings,
            "benefit_revocation_grace_period": 0,
        }
        await save_fixture(organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.past_due,
            past_due_at=utc_now(),
        )
        pending_order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
        )

        response = await client.post(
            "/v1/orders/preview",
            json={"subscription_id": str(subscription.id), "change": {"revoke": True}},
        )

        assert response.status_code == 200
        json = response.json()
        [voided_order] = json["voided_orders"]
        assert voided_order["id"] == str(pending_order.id)
        assert voided_order["due_amount"] == pending_order.due_amount
        assert json["immediate_order"] is None
        assert json["upcoming_orders"] == []
        assert json["proration_behavior"] is None

    @pytest.mark.auth
    async def test_revoke_keeps_collecting(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        response = await client.post(
            "/v1/orders/preview",
            json={"subscription_id": str(subscription.id), "change": {"revoke": True}},
        )

        assert response.status_code == 200
        json = response.json()
        assert json["voided_orders"] == []
        assert json["immediate_order"] is None

    @pytest.mark.auth
    async def test_revoke_already_revoked(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_canceled_subscription(
            save_fixture, product=product, customer=customer, revoke=True
        )

        response = await client.post(
            "/v1/orders/preview",
            json={"subscription_id": str(subscription.id), "change": {"revoke": True}},
        )

        assert response.status_code == 403
