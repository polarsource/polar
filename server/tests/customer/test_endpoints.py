import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from httpx2 import AsyncClient

from polar.enums import SubscriptionRecurringInterval
from polar.kit.utils import utc_now
from polar.kit.versioning import VERSION_HEADER, APIVersion
from polar.member.repository import MemberRepository
from polar.models import (
    Benefit,
    Customer,
    CustomerMeter,
    Member,
    MemberRole,
    Meter,
    Organization,
    Product,
    User,
    UserOrganization,
)
from polar.models.customer import CustomerType, _avatar_url_for_email
from polar.models.payment_method import SHARED_PAYMENT_TOKEN_TYPE
from polar.models.subscription import SubscriptionStatus
from polar.models.user_organization import OrganizationRole
from polar.postgres import AsyncSession
from polar.tax.tax_id import TaxIDFormat
from polar.version import V2026_10, V2027_01
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_account,
    create_active_subscription,
    create_benefit,
    create_benefit_grant,
    create_customer,
    create_member,
    create_meter,
    create_order,
    create_organization,
    create_payment_method,
    create_payment_transaction,
    create_product,
    create_subscription,
)


@pytest.mark.anyio
class TestListCustomers:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/customers/")

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes=set()))
    async def test_missing_scope(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get("/v1/customers/")

        assert response.status_code == 403

    @pytest.mark.auth
    async def test_metadata_filter(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await create_customer(
            save_fixture,
            organization=organization,
            email="customer1@example.com",
            user_metadata={"user_id": "ABC"},
        )
        await create_customer(
            save_fixture,
            organization=organization,
            email="customer2@example.com",
            user_metadata={"user_id": "DEF"},
        )
        await create_customer(
            save_fixture,
            organization=organization,
            email="customer3@example.com",
            user_metadata={"user_id": "GHI"},
        )

        response = await client.get(
            "/v1/customers/", params={"metadata[user_id]": ["ABC", "DEF"]}
        )

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 2

    @pytest.mark.auth
    async def test_query_filter_by_external_id(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await create_customer(
            save_fixture,
            organization=organization,
            email="customer1@example.com",
            external_id="ext_123",
        )
        await create_customer(
            save_fixture,
            organization=organization,
            email="customer2@example.com",
            external_id="ext_456",
        )
        await create_customer(
            save_fixture,
            organization=organization,
            email="customer3@example.com",
            external_id="ext_789",
        )

        response = await client.get("/v1/customers/", params={"query": "ext_456"})

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 1
        assert json["items"][0]["external_id"] == "ext_456"

    @pytest.mark.auth
    async def test_query_filter_by_billing_name(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="customer1@example.com",
            name="Customer One",
            billing_name="Acme Corporation",
        )
        await create_customer(
            save_fixture,
            organization=organization,
            email="customer2@example.com",
            name="Customer Two",
            billing_name="Globex Inc",
        )

        response = await client.get("/v1/customers/", params={"query": "Acme"})

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 1
        assert json["items"][0]["id"] == str(customer.id)

    @pytest.mark.auth
    async def test_active_filter(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        customer_active = await create_customer(
            save_fixture,
            organization=organization,
            email="active@example.com",
        )
        await create_subscription(
            save_fixture,
            product=product,
            customer=customer_active,
            status=SubscriptionStatus.active,
        )
        customer_trialing = await create_customer(
            save_fixture,
            organization=organization,
            email="trialing@example.com",
        )
        await create_subscription(
            save_fixture,
            product=product,
            customer=customer_trialing,
            status=SubscriptionStatus.trialing,
        )
        customer_past_due = await create_customer(
            save_fixture,
            organization=organization,
            email="past-due@example.com",
        )
        await create_subscription(
            save_fixture,
            product=product,
            customer=customer_past_due,
            status=SubscriptionStatus.past_due,
        )
        customer_inactive = await create_customer(
            save_fixture,
            organization=organization,
            email="inactive@example.com",
        )
        await create_subscription(
            save_fixture,
            product=product,
            customer=customer_inactive,
            status=SubscriptionStatus.canceled,
        )

        # active=true returns customers with a trialing, active or past_due
        # subscription
        response = await client.get("/v1/customers/", params={"active": True})

        assert response.status_code == 200
        ids = {item["id"] for item in response.json()["items"]}
        assert str(customer_active.id) in ids
        assert str(customer_trialing.id) in ids
        assert str(customer_past_due.id) in ids
        assert str(customer_inactive.id) not in ids

        # active=false excludes customers with a billable subscription
        response = await client.get("/v1/customers/", params={"active": False})

        assert response.status_code == 200
        ids = {item["id"] for item in response.json()["items"]}
        assert str(customer_inactive.id) in ids
        assert str(customer_active.id) not in ids
        assert str(customer_trialing.id) not in ids
        assert str(customer_past_due.id) not in ids

        # no filter returns all customers
        response = await client.get("/v1/customers/")

        assert response.status_code == 200
        ids = {item["id"] for item in response.json()["items"]}
        assert {
            str(customer_active.id),
            str(customer_trialing.id),
            str(customer_past_due.id),
            str(customer_inactive.id),
        } <= ids


@pytest.mark.anyio
class TestCustomerGrowth:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(
            "/v1/customers/growth",
            params={
                "organization_id": str(organization.id),
                "start": utc_now().isoformat(),
                "end": utc_now().isoformat(),
                "interval": "day",
            },
        )

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_member(
        self,
        client: AsyncClient,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(
            "/v1/customers/growth",
            params={
                "organization_id": str(organization_second.id),
                "start": utc_now().isoformat(),
                "end": utc_now().isoformat(),
                "interval": "day",
            },
        )

        assert response.status_code == 403

    @pytest.mark.auth
    async def test_interval_too_small_for_range(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(
            "/v1/customers/growth",
            params={
                "organization_id": str(organization.id),
                "start": (utc_now() - timedelta(days=30)).isoformat(),
                "end": utc_now().isoformat(),
                "interval": "hour",
            },
        )

        assert response.status_code == 422
        msg = response.json()["detail"][0]["msg"]
        assert "too small" in msg.lower()
        assert "too big" not in msg.lower()

    @pytest.mark.auth
    async def test_valid(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization_second: Organization,
        user: User,
    ) -> None:
        # `organization_second` is used because the authenticated client's
        # fixture chain seeds a customer in the default `organization`.
        await save_fixture(
            UserOrganization(
                user=user,
                organization=organization_second,
                role=OrganizationRole.owner,
            )
        )
        now = utc_now()
        await create_customer(
            save_fixture,
            organization=organization_second,
            email="old@example.com",
            created_at=now - timedelta(days=10),
        )
        await create_customer(
            save_fixture,
            organization=organization_second,
            email="yesterday1@example.com",
            created_at=now - timedelta(days=1),
        )
        await create_customer(
            save_fixture,
            organization=organization_second,
            email="yesterday2@example.com",
            created_at=now - timedelta(days=1),
        )
        await create_customer(
            save_fixture,
            organization=organization_second,
            email="today@example.com",
            created_at=now,
        )

        response = await client.get(
            "/v1/customers/growth",
            params={
                "organization_id": str(organization_second.id),
                "start": (now - timedelta(days=2)).isoformat(),
                "end": now.isoformat(),
                "interval": "day",
            },
        )

        assert response.status_code == 200
        json = response.json()
        assert len(json) == 3
        assert [period["new_customers"] for period in json] == [0, 2, 1]
        assert [period["total_customers"] for period in json] == [1, 3, 4]

    @pytest.mark.auth
    async def test_unaligned_bounds_include_boundary_buckets(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization_second: Organization,
        user: User,
    ) -> None:
        await save_fixture(
            UserOrganization(
                user=user,
                organization=organization_second,
                role=OrganizationRole.owner,
            )
        )
        await create_customer(
            save_fixture,
            organization=organization_second,
            email="june@example.com",
            created_at=datetime(2026, 6, 25, tzinfo=UTC),
        )
        await create_customer(
            save_fixture,
            organization=organization_second,
            email="august@example.com",
            created_at=datetime(2026, 8, 3, tzinfo=UTC),
        )

        # Bounds deliberately not aligned to month starts: the buckets
        # containing both `start` and `end` must still be present.
        response = await client.get(
            "/v1/customers/growth",
            params={
                "organization_id": str(organization_second.id),
                "start": datetime(2026, 6, 20, tzinfo=UTC).isoformat(),
                "end": datetime(2026, 8, 5, tzinfo=UTC).isoformat(),
                "interval": "month",
            },
        )

        assert response.status_code == 200
        json = response.json()
        assert len(json) == 3
        assert [period["new_customers"] for period in json] == [1, 0, 1]
        assert [period["total_customers"] for period in json] == [1, 1, 2]


@pytest.mark.anyio
class TestTopCustomers:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(
            "/v1/customers/top", params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_member(
        self,
        client: AsyncClient,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(
            "/v1/customers/top",
            params={"organization_id": str(organization_second.id)},
        )

        assert response.status_code == 403

    @pytest.mark.auth
    async def test_ranked_by_net_revenue(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        best = await create_customer(
            save_fixture, organization=organization, email="best@example.com"
        )
        runner_up = await create_customer(
            save_fixture, organization=organization, email="runner.up@example.com"
        )
        await create_customer(
            save_fixture, organization=organization, email="no.orders@example.com"
        )
        await create_order(
            save_fixture, customer=best, product=product, subtotal_amount=10_000
        )
        await create_order(
            save_fixture,
            customer=best,
            product=product,
            subtotal_amount=5_000,
            refunded_amount=2_000,
        )
        await create_order(
            save_fixture, customer=runner_up, product=product, subtotal_amount=4_000
        )

        response = await client.get(
            "/v1/customers/top", params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 200
        json = response.json()
        assert [item["id"] for item in json] == [str(best.id), str(runner_up.id)]
        assert json[0]["net_revenue"] == 13_000
        assert json[0]["order_count"] == 2
        assert json[0]["email"] == "best@example.com"
        assert json[0]["avatar_url"] == _avatar_url_for_email("best@example.com")
        assert json[1]["net_revenue"] == 4_000
        assert json[1]["order_count"] == 1

    @pytest.mark.auth
    async def test_multi_currency_converted_to_usd(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        usd_customer = await create_customer(
            save_fixture, organization=organization, email="usd@example.com"
        )
        multi_currency_customer = await create_customer(
            save_fixture, organization=organization, email="multi@example.com"
        )
        no_payment_customer = await create_customer(
            save_fixture, organization=organization, email="balance@example.com"
        )
        await create_order(
            save_fixture, customer=usd_customer, product=product, subtotal_amount=70_000
        )
        krw_order = await create_order(
            save_fixture,
            customer=multi_currency_customer,
            product=product,
            subtotal_amount=826_090,
            currency="krw",
        )
        await create_payment_transaction(
            save_fixture,
            order=krw_order,
            amount=59_478,
            presentment_currency="krw",
            presentment_amount=826_090,
            charge_id="KRW_CHARGE",
        )
        eur_order = await create_order(
            save_fixture,
            customer=multi_currency_customer,
            product=product,
            subtotal_amount=10_000,
            currency="eur",
        )
        await create_payment_transaction(
            save_fixture,
            order=eur_order,
            amount=11_000,
            presentment_currency="eur",
            presentment_amount=10_000,
            exchange_rate=1.2,
            charge_id="EUR_CHARGE",
        )
        await create_order(
            save_fixture,
            customer=no_payment_customer,
            product=product,
            subtotal_amount=500_000,
            currency="krw",
        )

        response = await client.get(
            "/v1/customers/top", params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 200
        json = response.json()
        assert [
            (item["id"], item["net_revenue"], item["order_count"]) for item in json
        ] == [
            (str(no_payment_customer.id), 500_000, 1),
            (str(multi_currency_customer.id), 59_478 + 12_000, 2),
            (str(usd_customer.id), 70_000, 1),
        ]

    @pytest.mark.auth
    async def test_balance_order_skips_closest_day_without_rate(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        paying_customer = await create_customer(
            save_fixture, organization=organization, email="paying@example.com"
        )
        balance_customer = await create_customer(
            save_fixture, organization=organization, email="balance@example.com"
        )
        no_rate_customer = await create_customer(
            save_fixture, organization=organization, email="no.rate@example.com"
        )
        for day, rate in ((1, 0.1), (3, 0.2), (6, 0.3)):
            order = await create_order(
                save_fixture,
                customer=paying_customer,
                product=product,
                subtotal_amount=10_000,
                currency="krw",
                created_at=datetime(2026, 1, day, tzinfo=UTC),
            )
            await create_payment_transaction(
                save_fixture,
                order=order,
                amount=int(10_000 * rate),
                presentment_currency="krw",
                presentment_amount=10_000,
                exchange_rate=rate,
                created_at=datetime(2026, 1, day, 1, tzinfo=UTC),
                charge_id=f"KRW_CHARGE_{day}",
            )
        incomplete_order = await create_order(
            save_fixture,
            customer=paying_customer,
            product=product,
            subtotal_amount=10_000,
            currency="krw",
            created_at=datetime(2026, 1, 5, tzinfo=UTC),
        )
        await create_payment_transaction(
            save_fixture,
            order=incomplete_order,
            amount=1_000,
            presentment_currency="krw",
            presentment_amount=0,
            created_at=datetime(2026, 1, 5, 1, tzinfo=UTC),
            charge_id="KRW_CHARGE_INCOMPLETE",
        )
        await create_order(
            save_fixture,
            customer=balance_customer,
            product=product,
            subtotal_amount=10_000,
            currency="krw",
            created_at=datetime(2026, 1, 5, tzinfo=UTC),
        )
        await create_order(
            save_fixture,
            customer=no_rate_customer,
            product=product,
            subtotal_amount=10_000,
            currency="jpy",
            created_at=datetime(2026, 1, 5, tzinfo=UTC),
        )

        response = await client.get(
            "/v1/customers/top", params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 200
        balance_result = next(
            item for item in response.json() if item["id"] == str(balance_customer.id)
        )
        assert balance_result["net_revenue"] == 3_000
        no_rate_result = next(
            item for item in response.json() if item["id"] == str(no_rate_customer.id)
        )
        assert no_rate_result["net_revenue"] == 10_000

    @pytest.mark.auth
    async def test_balance_order_uses_closest_payment_rate(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        paying_customer = await create_customer(
            save_fixture, organization=organization, email="paying@example.com"
        )
        balance_customer = await create_customer(
            save_fixture, organization=organization, email="balance@example.com"
        )
        for hour, rate in ((9, 0.1), (10, 0.3)):
            order = await create_order(
                save_fixture,
                customer=paying_customer,
                product=product,
                subtotal_amount=10_000,
                currency="krw",
                created_at=datetime(2026, 1, 5, hour, tzinfo=UTC),
            )
            await create_payment_transaction(
                save_fixture,
                order=order,
                amount=int(10_000 * rate),
                presentment_currency="krw",
                presentment_amount=10_000,
                exchange_rate=rate,
                created_at=datetime(2026, 1, 5, hour, 1, tzinfo=UTC),
                charge_id=f"KRW_CHARGE_{hour}",
            )
        await create_order(
            save_fixture,
            customer=balance_customer,
            product=product,
            subtotal_amount=10_000,
            currency="krw",
            created_at=datetime(2026, 1, 5, 12, tzinfo=UTC),
        )

        response = await client.get(
            "/v1/customers/top", params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 200
        balance_result = next(
            item for item in response.json() if item["id"] == str(balance_customer.id)
        )
        assert balance_result["net_revenue"] == 3_000

    @pytest.mark.auth
    async def test_balance_order_uses_closest_global_rate_outside_window(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        paying_customer = await create_customer(
            save_fixture, organization=organization, email="paying@example.com"
        )
        eur_balance_customer = await create_customer(
            save_fixture, organization=organization, email="eur@example.com"
        )
        jpy_balance_customer = await create_customer(
            save_fixture, organization=organization, email="jpy@example.com"
        )
        for currency, day, rate in (
            ("eur", 8, 1.05),
            ("eur", 18, 1.2),
            ("jpy", 8, 0.0067),
        ):
            order = await create_order(
                save_fixture,
                customer=paying_customer,
                product=product,
                subtotal_amount=100_000,
                currency=currency,
                created_at=datetime(2026, 1, day, tzinfo=UTC),
            )
            await create_payment_transaction(
                save_fixture,
                order=order,
                amount=int(100_000 * rate),
                presentment_currency=currency,
                presentment_amount=100_000,
                exchange_rate=rate,
                created_at=datetime(2026, 1, day, 1, tzinfo=UTC),
                charge_id=f"{currency.upper()}_CHARGE_{day}",
            )
        await create_order(
            save_fixture,
            customer=eur_balance_customer,
            product=product,
            subtotal_amount=10_000,
            currency="eur",
            created_at=datetime(2026, 1, 10, 12, tzinfo=UTC),
        )
        await create_order(
            save_fixture,
            customer=jpy_balance_customer,
            product=product,
            subtotal_amount=100_000,
            currency="jpy",
            created_at=datetime(2026, 1, 10, 12, tzinfo=UTC),
        )

        response = await client.get(
            "/v1/customers/top",
            params={
                "organization_id": str(organization.id),
                "start": datetime(2026, 1, 10, tzinfo=UTC).isoformat(),
                "end": datetime(2026, 1, 12, tzinfo=UTC).isoformat(),
            },
        )

        assert response.status_code == 200
        results = {item["id"]: item["net_revenue"] for item in response.json()}
        assert results == {
            str(eur_balance_customer.id): 10_500,
            str(jpy_balance_customer.id): 670,
        }

    @pytest.mark.auth
    async def test_balance_order_global_rate_ignores_unrecorded_rates(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        paying_customer = await create_customer(
            save_fixture, organization=organization, email="paying@example.com"
        )
        balance_customer = await create_customer(
            save_fixture, organization=organization, email="balance@example.com"
        )
        for day, amount, exchange_rate in ((5, 5_000, None), (9, 2_000, 0.2)):
            order = await create_order(
                save_fixture,
                customer=paying_customer,
                product=product,
                subtotal_amount=10_000,
                currency="krw",
                created_at=datetime(2026, 1, day, tzinfo=UTC),
            )
            await create_payment_transaction(
                save_fixture,
                order=order,
                amount=amount,
                presentment_currency="krw",
                presentment_amount=10_000,
                exchange_rate=exchange_rate,
                created_at=datetime(2026, 1, day, 1, tzinfo=UTC),
                charge_id=f"KRW_CHARGE_{day}",
            )
        await create_order(
            save_fixture,
            customer=balance_customer,
            product=product,
            subtotal_amount=10_000,
            currency="krw",
            created_at=datetime(2026, 1, 6, 12, tzinfo=UTC),
        )

        response = await client.get(
            "/v1/customers/top",
            params={
                "organization_id": str(organization.id),
                "start": datetime(2026, 1, 6, tzinfo=UTC).isoformat(),
                "end": datetime(2026, 1, 7, tzinfo=UTC).isoformat(),
            },
        )

        assert response.status_code == 200
        balance_result = next(
            item for item in response.json() if item["id"] == str(balance_customer.id)
        )
        assert balance_result["net_revenue"] == 2_000

    @pytest.mark.auth
    async def test_team_customer_without_email_uses_owner_avatar(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        customer = Customer(
            email=None,
            name="Acme Inc.",
            type=CustomerType.team,
            organization=organization,
        )
        await save_fixture(customer)
        owner = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email="owner@polar.sh",
            role=MemberRole.owner,
        )
        await save_fixture(owner)
        await create_order(
            save_fixture, customer=customer, product=product, subtotal_amount=10_000
        )

        response = await client.get(
            "/v1/customers/top", params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 200
        json = response.json()
        assert len(json) == 1
        assert json[0]["id"] == str(customer.id)
        assert json[0]["email"] is None
        assert json[0]["avatar_url"] == _avatar_url_for_email("owner@polar.sh")

    @pytest.mark.auth
    async def test_start_filter(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        customer = await create_customer(save_fixture, organization=organization)
        await create_order(
            save_fixture,
            customer=customer,
            product=product,
            subtotal_amount=10_000,
            created_at=utc_now() - timedelta(days=30),
        )
        await create_order(
            save_fixture, customer=customer, product=product, subtotal_amount=500
        )

        response = await client.get(
            "/v1/customers/top",
            params={
                "organization_id": str(organization.id),
                "start": (utc_now() - timedelta(days=7)).isoformat(),
            },
        )

        assert response.status_code == 200
        json = response.json()
        assert len(json) == 1
        assert json[0]["net_revenue"] == 500
        assert json[0]["order_count"] == 1


@pytest.mark.anyio
class TestGetExternal:
    async def test_anonymous(
        self, client: AsyncClient, customer_external_id: Customer
    ) -> None:
        response = await client.get(
            f"/v1/customers/external/{customer_external_id.external_id}"
        )

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes=set()))
    async def test_missing_scope(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer_external_id: Customer,
    ) -> None:
        response = await client.get(
            f"/v1/customers/external/{customer_external_id.external_id}"
        )

        assert response.status_code == 403

    @pytest.mark.auth
    async def test_not_existing(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get("/v1/customers/external/not-existing")

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer_external_id: Customer,
    ) -> None:
        response = await client.get(
            f"/v1/customers/external/{customer_external_id.external_id}"
        )

        assert response.status_code == 200

        json = response.json()
        assert json["id"] == str(customer_external_id.id)
        assert json["default_payment_method_id"] is None

    @pytest.mark.auth
    async def test_valid_default_payment_method(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer_external_id: Customer,
    ) -> None:
        payment_method = await create_payment_method(save_fixture, customer_external_id)
        customer_external_id.default_payment_method_id = payment_method.id
        await save_fixture(customer_external_id)

        response = await client.get(
            f"/v1/customers/external/{customer_external_id.external_id}"
        )

        assert response.status_code == 200

        json = response.json()
        assert json["default_payment_method_id"] == str(payment_method.id)


@pytest.mark.anyio
class TestExternalAcrossOrganizations:
    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("method", "path", "json"),
        [
            pytest.param("GET", "/v1/customers/external/cus_dup", None, id="get"),
            pytest.param(
                "GET", "/v1/customers/external/cus_dup/state", None, id="state"
            ),
            pytest.param(
                "GET",
                "/v1/customers/external/cus_dup/payment-methods",
                None,
                id="payment-methods",
            ),
            pytest.param(
                "PATCH",
                "/v1/customers/external/cus_dup",
                {"metadata": {"test": "test"}},
                id="update",
            ),
            pytest.param("DELETE", "/v1/customers/external/cus_dup", None, id="delete"),
        ],
    )
    async def test_ambiguous(
        self,
        method: str,
        path: str,
        json: dict[str, object] | None,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        user: User,
    ) -> None:
        await create_customer(
            save_fixture,
            organization=organization,
            external_id="cus_dup",
            email="a@example.com",
        )
        other_account = await create_account(save_fixture, user)
        other_organization = await create_organization(save_fixture, other_account)
        await save_fixture(UserOrganization(user=user, organization=other_organization))
        await create_customer(
            save_fixture,
            organization=other_organization,
            external_id="cus_dup",
            email="b@example.com",
        )

        response = await client.request(method, path, json=json)

        assert response.status_code == 409

    @pytest.mark.auth
    async def test_same_external_id_in_inaccessible_organization(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        customer = await create_customer(
            save_fixture,
            organization=organization,
            external_id="cus_dup",
            email="a@example.com",
        )
        await create_customer(
            save_fixture,
            organization=organization_second,
            external_id="cus_dup",
            email="b@example.com",
        )

        response = await client.get("/v1/customers/external/cus_dup")

        assert response.status_code == 200
        assert response.json()["id"] == str(customer.id)


@pytest.mark.anyio
class TestGetState:
    async def test_anonymous(self, client: AsyncClient, customer: Customer) -> None:
        response = await client.get(f"/v1/customers/{customer.id}/state")

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes=set()))
    async def test_missing_scope(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
    ) -> None:
        response = await client.get(f"/v1/customers/{customer.id}/state")

        assert response.status_code == 403

    @pytest.mark.auth
    async def test_not_existing(
        self, client: AsyncClient, user_organization: UserOrganization
    ) -> None:
        response = await client.get(f"/v1/customers/{uuid.uuid4()}/state")

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_valid(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
        product: Product,
        benefit_organization: Benefit,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        grant = await create_benefit_grant(
            save_fixture,
            customer,
            benefit_organization,
            granted=True,
            subscription=subscription,
        )
        revoked_grant = await create_benefit_grant(
            save_fixture,
            customer,
            benefit_organization,
            granted=False,
        )

        response = await client.get(f"/v1/customers/{customer.id}/state")

        assert response.status_code == 200

        json = response.json()

        assert len(json["active_subscriptions"]) == 1
        assert json["active_subscriptions"][0]["id"] == str(subscription.id)

        assert len(json["granted_benefits"]) == 1
        assert json["granted_benefits"][0]["id"] == str(grant.id)
        assert json["granted_benefits"][0]["benefit_type"] == benefit_organization.type
        assert (
            json["granted_benefits"][0]["benefit_metadata"]
            == benefit_organization.user_metadata
        )

    @pytest.mark.auth
    async def test_manually_revoked_grant(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
        benefit_organization: Benefit,
    ) -> None:
        grant = await create_benefit_grant(
            save_fixture, customer, benefit_organization, granted=True
        )
        grant.manually_revoked_at = utc_now()
        await save_fixture(grant)

        response = await client.get(f"/v1/customers/{customer.id}/state")

        assert response.status_code == 200
        assert response.json()["granted_benefits"] == []

    @pytest.mark.api_version(V2026_10, V2027_01)
    @pytest.mark.auth
    async def test_external_ids(
        self,
        api_version: APIVersion,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        customer: Customer,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro_monthly",
        )
        benefit = await create_benefit(
            save_fixture, organization=organization, external_id="premium_support"
        )
        meter = await create_meter(
            save_fixture, organization=organization, external_id="tool_call"
        )
        await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        await create_benefit_grant(save_fixture, customer, benefit, granted=True)
        await save_fixture(
            CustomerMeter(
                customer=customer,
                meter=meter,
                consumed_units=Decimal(0),
                credited_units=0,
                balance=Decimal(0),
            )
        )
        session.expunge_all()

        response = await client.get(f"/v1/customers/{customer.id}/state")

        assert response.status_code == 200
        json = response.json()
        [subscription] = json["active_subscriptions"]
        [grant] = json["granted_benefits"]
        [customer_meter] = json["active_meters"]
        if api_version == V2027_01:
            assert subscription["external_product_id"] == "pro_monthly"
            assert grant["external_benefit_id"] == "premium_support"
            assert customer_meter["external_meter_id"] == "tool_call"
        else:
            assert "external_product_id" not in subscription
            assert "external_benefit_id" not in grant
            assert "external_meter_id" not in customer_meter

    @pytest.mark.api_version(V2026_10, V2027_01)
    @pytest.mark.auth
    async def test_member_grant(
        self,
        api_version: APIVersion,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        customer: Customer,
        benefit_organization: Benefit,
    ) -> None:
        member = await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            external_id="member_1",
        )
        await create_benefit_grant(
            save_fixture, customer, benefit_organization, granted=True, member=member
        )
        session.expunge_all()

        response = await client.get(f"/v1/customers/{customer.id}/state")

        assert response.status_code == 200
        [grant] = response.json()["granted_benefits"]
        if api_version == V2027_01:
            assert grant["member_id"] == str(member.id)
            assert grant["external_member_id"] == "member_1"
        else:
            assert "member_id" not in grant
            assert "external_member_id" not in grant

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_external_ids_not_set(
        self,
        api_version: APIVersion,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
        product: Product,
        benefit_organization: Benefit,
        meter: Meter,
    ) -> None:
        await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        await create_benefit_grant(
            save_fixture, customer, benefit_organization, granted=True
        )
        await save_fixture(
            CustomerMeter(
                customer=customer,
                meter=meter,
                consumed_units=Decimal(0),
                credited_units=0,
                balance=Decimal(0),
            )
        )
        session.expunge_all()

        response = await client.get(f"/v1/customers/{customer.id}/state")

        assert response.status_code == 200
        json = response.json()
        [subscription] = json["active_subscriptions"]
        [grant] = json["granted_benefits"]
        [customer_meter] = json["active_meters"]
        assert subscription["external_product_id"] is None
        assert grant["external_benefit_id"] is None
        assert customer_meter["external_meter_id"] is None

    @pytest.mark.parametrize(
        ("cached_version", "read_version"),
        [(V2026_10, V2027_01), (V2027_01, V2026_10)],
        ids=["2026-10 then 2027-01", "2027-01 then 2026-10"],
    )
    @pytest.mark.auth
    async def test_cache_shared_across_versions(
        self,
        cached_version: APIVersion,
        read_version: APIVersion,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        customer: Customer,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro_monthly",
        )
        await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        session.expunge_all()

        response = await client.get(
            f"/v1/customers/{customer.id}/state",
            headers={VERSION_HEADER: str(cached_version)},
        )
        assert response.status_code == 200

        response = await client.get(
            f"/v1/customers/{customer.id}/state",
            headers={VERSION_HEADER: str(read_version)},
        )

        assert response.status_code == 200
        [subscription] = response.json()["active_subscriptions"]
        if read_version == V2027_01:
            assert subscription["external_product_id"] == "pro_monthly"
            assert "price_id" not in subscription
        else:
            assert "external_product_id" not in subscription
            assert "price_id" in subscription


@pytest.mark.anyio
class TestListPaymentMethods:
    async def test_anonymous(self, client: AsyncClient, customer: Customer) -> None:
        response = await client.get(f"/v1/customers/{customer.id}/payment-methods")

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes=set()))
    async def test_missing_scope(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
    ) -> None:
        response = await client.get(f"/v1/customers/{customer.id}/payment-methods")

        assert response.status_code == 403

    @pytest.mark.auth
    async def test_not_existing(
        self, client: AsyncClient, user_organization: UserOrganization
    ) -> None:
        response = await client.get(f"/v1/customers/{uuid.uuid4()}/payment-methods")

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_not_accessible(
        self, client: AsyncClient, customer: Customer
    ) -> None:
        response = await client.get(f"/v1/customers/{customer.id}/payment-methods")

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_valid(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
    ) -> None:
        default_payment_method = await create_payment_method(
            save_fixture,
            customer,
            type="card",
            method_metadata={
                "brand": "visa",
                "last4": "4242",
                "exp_month": 12,
                "exp_year": 2030,
            },
        )
        other_payment_method = await create_payment_method(save_fixture, customer)

        customer.default_payment_method_id = default_payment_method.id
        await save_fixture(customer)

        response = await client.get(f"/v1/customers/{customer.id}/payment-methods")

        assert response.status_code == 200

        json = response.json()

        assert json["pagination"]["total_count"] == 2

        items_by_id = {item["id"]: item for item in json["items"]}

        default_item = items_by_id[str(default_payment_method.id)]
        assert default_item["type"] == "card"
        assert default_item["method_metadata"]["brand"] == "visa"
        assert default_item["is_default"] is True

        other_item = items_by_id[str(other_payment_method.id)]
        assert other_item["is_default"] is False

    @pytest.mark.auth
    async def test_hides_shared_payment_tokens(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
    ) -> None:
        await create_payment_method(
            save_fixture,
            customer,
            processor_id="spt_123",
            type=SHARED_PAYMENT_TOKEN_TYPE,
        )

        response = await client.get(f"/v1/customers/{customer.id}/payment-methods")

        assert response.status_code == 200
        assert response.json()["pagination"]["total_count"] == 0

    @pytest.mark.auth
    async def test_valid_external_id(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        customer = await create_customer(
            save_fixture,
            organization=organization,
            external_id="external-123",
        )
        payment_method = await create_payment_method(save_fixture, customer)

        response = await client.get(
            f"/v1/customers/external/{customer.external_id}/payment-methods"
        )

        assert response.status_code == 200

        json = response.json()

        assert json["pagination"]["total_count"] == 1
        assert json["items"][0]["id"] == str(payment_method.id)


@pytest.mark.anyio
class TestCreateCustomer:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.post(
            "/v1/customers/",
            json={
                "email": "customer@example.com",
                "organization_id": str(organization.id),
                "metadata": {"test": "test"},
            },
        )

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes=set()))
    async def test_missing_scope(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        response = await client.post(
            "/v1/customers/",
            json={
                "email": "customer@example.com",
                "organization_id": str(organization.id),
                "metadata": {"test": "test"},
            },
        )

        assert response.status_code == 403

    @pytest.mark.auth
    async def test_not_writable_organization(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.post(
            "/v1/customers/",
            json={
                "email": "customer@example.com",
                "organization_id": str(organization.id),
                "metadata": {"test": "test"},
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        response = await client.post(
            "/v1/customers/",
            json={
                "email": "customer@example.com",
                "organization_id": str(organization.id),
                "metadata": {"test": "test"},
            },
        )

        assert response.status_code == 201

        json = response.json()
        assert json["email"] == "customer@example.com"
        assert json["organization_id"] == str(organization.id)
        assert json["metadata"] == {"test": "test"}

    @pytest.mark.auth
    async def test_empty_external_id_converts_to_none(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        # Test that empty string external_id is converted to None during creation
        response = await client.post(
            "/v1/customers/",
            json={
                "email": "customer@example.com",
                "organization_id": str(organization.id),
                "external_id": "",
            },
        )

        assert response.status_code == 201

        json = response.json()
        assert json["email"] == "customer@example.com"
        assert json["external_id"] is None

    @pytest.mark.auth
    async def test_owner_override_all_fields(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        """Test that owner email, name, and external_id can all be overridden."""
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        response = await client.post(
            "/v1/customers/",
            json={
                "email": "customer@polar.sh",
                "name": "Customer Name",
                "external_id": "customer_ext_123",
                "organization_id": str(organization.id),
                "owner": {
                    "email": "owner@polar.sh",
                    "name": "Owner Name",
                    "external_id": "owner_ext_456",
                },
            },
        )

        assert response.status_code == 201

        json = response.json()
        assert json["email"] == "customer@polar.sh"
        assert json["name"] == "Customer Name"
        assert json["external_id"] == "customer_ext_123"

        member_repository = MemberRepository.from_session(session)
        owner = await member_repository.get_owner_by_customer_id(uuid.UUID(json["id"]))
        assert owner is not None
        assert owner.email == "owner@polar.sh"
        assert owner.name == "Owner Name"
        assert owner.external_id == "owner_ext_456"
        assert owner.role == "owner"

    @pytest.mark.auth
    async def test_team_without_email_uses_owner_avatar(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        response = await client.post(
            "/v1/customers/",
            json={
                "type": "team",
                "name": "Acme Inc.",
                "organization_id": str(organization.id),
                "owner": {"email": "owner@polar.sh", "name": "Owner Name"},
            },
        )

        assert response.status_code == 201

        json = response.json()
        assert json["email"] is None
        assert json["avatar_url"] == _avatar_url_for_email("owner@polar.sh")


@pytest.mark.anyio
class TestUpdateCustomer:
    async def test_anonymous(self, client: AsyncClient, customer: Customer) -> None:
        response = await client.patch(
            f"/v1/customers/{customer.id}",
            json={
                "metadata": {"test": "test"},
            },
        )

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes=set()))
    async def test_missing_scope(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
    ) -> None:
        response = await client.patch(
            f"/v1/customers/{customer.id}",
            json={
                "metadata": {"test": "test"},
            },
        )

        assert response.status_code == 403

    @pytest.mark.auth
    async def test_email_already_exists(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        response = await client.patch(
            f"/v1/customers/{customer.id}",
            json={
                "email": customer_second.email,
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("api_version", "expected_status_code"),
        [("2026-10", 200), ("2027-01", 422)],
    )
    async def test_null_type(
        self,
        api_version: str,
        expected_status_code: int,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
    ) -> None:
        response = await client.patch(
            f"/v1/customers/{customer.id}",
            headers={"Polar-Version": api_version},
            json={"type": None},
        )

        assert response.status_code == expected_status_code

    @pytest.mark.auth
    async def test_email_update(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        email_verified_customer = await create_customer(
            save_fixture, organization=organization, email_verified=True
        )
        response = await client.patch(
            f"/v1/customers/{email_verified_customer.id}",
            json={"email": "email.updated@example.com"},
        )

        assert response.status_code == 200

        json = response.json()
        assert json["email"] == "email.updated@example.com"
        assert json["email_verified"] is False

    @pytest.mark.auth
    async def test_metadata_update(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        email_verified_customer = await create_customer(
            save_fixture, organization=organization, email_verified=True
        )
        response = await client.patch(
            f"/v1/customers/{email_verified_customer.id}",
            json={"metadata": {"test": "test"}},
        )

        assert response.status_code == 200

        json = response.json()
        assert json["metadata"] == {"test": "test"}

    @pytest.mark.auth
    async def test_empty_external_id_is_rejected(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
    ) -> None:
        response = await client.patch(
            f"/v1/customers/{customer.id}",
            json={"external_id": ""},
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "external_id"]

    @pytest.mark.auth
    async def test_external_id_conflict(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        # Create two customers, one with an external_id
        customer1 = await create_customer(
            save_fixture,
            organization=organization,
            email="customer1@example.com",
            external_id="existing_id",
        )
        customer2 = await create_customer(
            save_fixture,
            organization=organization,
            email="customer2@example.com",
            external_id=None,
        )

        # Try to update customer2 with customer1's external_id
        # This should fail with a conflict error
        response = await client.patch(
            f"/v1/customers/{customer2.id}",
            json={"external_id": "existing_id"},
        )

        assert response.status_code == 422
        json = response.json()
        assert any(
            "already exists" in str(error.get("msg", ""))
            for error in json.get("detail", [])
        )


@pytest.mark.anyio
class TestDeleteCustomerWithAnonymize:
    """Tests for DELETE /customers/{id}?anonymize=true"""

    @pytest.mark.auth
    async def test_delete_with_anonymize(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        """Individual customers (no tax_id) should have name anonymized."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="individual@example.com",
            name="John Doe",
        )

        response = await client.delete(f"/v1/customers/{customer.id}?anonymize=true")

        assert response.status_code == 204

        # Verify anonymization by fetching directly from DB
        # (API filters out deleted customers)
        deleted = await session.get(Customer, customer.id)
        assert deleted is not None

        # Email should be hashed
        assert deleted.email is not None
        assert deleted.email.endswith("@anonymized.polar.sh")
        assert deleted.email_verified is False

        # Name should be hashed (64-char hex string from SHA-256)
        assert deleted.name is not None
        assert len(deleted.name) == 64
        assert deleted.name != "John Doe"

        # Customer should be marked as deleted
        assert deleted.deleted_at is not None

    @pytest.mark.auth
    async def test_business_customer_preserves_name(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        """Business customers (has tax_id) should have name preserved."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="business@example.com",
            name="Acme Corp",
            tax_id=("DE123456789", TaxIDFormat.eu_vat),
        )

        response = await client.delete(f"/v1/customers/{customer.id}?anonymize=true")

        assert response.status_code == 204

        # Verify by fetching directly from DB
        deleted = await session.get(Customer, customer.id)
        assert deleted is not None

        # Email should be hashed
        assert deleted.email is not None
        assert deleted.email.endswith("@anonymized.polar.sh")

        # Name should be PRESERVED for businesses
        assert deleted.name == "Acme Corp"

        # Tax ID should be PRESERVED
        assert deleted.tax_id is not None

    @pytest.mark.auth
    async def test_preserves_external_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        """External ID should be preserved in metadata, freeing the column."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="external@example.com",
            external_id="ext-123",
        )

        response = await client.delete(f"/v1/customers/{customer.id}?anonymize=true")

        assert response.status_code == 204

        # Verify by fetching directly from DB
        deleted = await session.get(Customer, customer.id)
        assert deleted is not None

        # The column is cleared so the external ID can be recycled...
        assert deleted.external_id is None
        # ...but the original value is PRESERVED for legal reasons
        assert deleted.saved_external_id == "ext-123"

        # The freed external ID can be reused by a new customer
        response = await client.post(
            "/v1/customers/",
            json={
                "email": "external-recycled@example.com",
                "external_id": "ext-123",
                "organization_id": str(organization.id),
            },
        )

        assert response.status_code == 201
        assert response.json()["external_id"] == "ext-123"

    @pytest.mark.auth
    async def test_delete_without_anonymize(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        """Delete without anonymize should not anonymize data."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="noanon@example.com",
            name="No Anon User",
        )

        response = await client.delete(f"/v1/customers/{customer.id}")

        assert response.status_code == 204

        # Verify customer is deleted but NOT anonymized (fetch from DB)
        deleted = await session.get(Customer, customer.id)
        assert deleted is not None

        # Email should NOT be hashed
        assert deleted.email == "noanon@example.com"

        # Name should NOT be hashed
        assert deleted.name == "No Anon User"

        # Customer should be marked as deleted
        assert deleted.deleted_at is not None


@pytest.mark.anyio
class TestDeleteCustomerExternalWithAnonymize:
    """Tests for DELETE /customers/external/{external_id}?anonymize=true"""

    @pytest.mark.auth
    async def test_delete_with_anonymize(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="external-anon@example.com",
            external_id="ext-anon-123",
            name="External User",
        )

        response = await client.delete(
            f"/v1/customers/external/{customer.external_id}?anonymize=true"
        )

        assert response.status_code == 204

        # Verify by fetching directly from DB
        deleted = await session.get(Customer, customer.id)
        assert deleted is not None

        # Email should be hashed
        assert deleted.email is not None
        assert deleted.email.endswith("@anonymized.polar.sh")

        # External ID should be cleared, but preserved in metadata
        assert deleted.external_id is None
        assert deleted.saved_external_id == "ext-anon-123"
