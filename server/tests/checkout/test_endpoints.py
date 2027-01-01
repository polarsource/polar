import typing
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture
from sqlalchemy import event as sqlalchemy_event

from polar.auth.models import AuthSubject
from polar.auth.scope import Scope
from polar.checkout.repository import CheckoutRepository
from polar.checkout.schemas import CheckoutProductCreate
from polar.checkout.service import checkout as checkout_service
from polar.config import settings
from polar.enums import SubscriptionRecurringInterval, TaxBehavior, TaxProcessor
from polar.integrations.stripe.service import StripeService
from polar.kit.trial import TrialInterval
from polar.kit.utils import utc_now
from polar.kit.versioning import APIVersion
from polar.kit.visibility import Visibility
from polar.models import (
    Checkout,
    Customer,
    Discount,
    Organization,
    Product,
    Subscription,
    User,
    UserOrganization,
    WebhookEndpoint,
)
from polar.models.checkout import CheckoutStatus
from polar.models.discount import DiscountDuration, DiscountType
from polar.models.organization import STATUS_CAPABILITIES, OrganizationStatus
from polar.models.product_price import ProductPriceSeatUnit
from polar.models.user_organization import OrganizationRole
from polar.postgres import AsyncSession
from polar.tax.calculation import TaxCalculationService
from polar.tax.calculation.base import TaxabilityReason
from polar.version import V2026_10, V2027_01
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_account,
    create_benefit,
    create_checkout,
    create_discount,
    create_organization,
    create_product,
    create_product_fixed_and_seat,
    create_webhook_endpoint,
    set_product_benefits,
)


@pytest.fixture(
    params=[
        "/v1/checkouts",
        "/v1/checkouts/custom",
    ]
)
def api_prefix(request: pytest.FixtureRequest) -> str:
    return request.param


@pytest.fixture(autouse=True)
def stripe_service_mock(mocker: MockerFixture) -> MagicMock:
    mock = MagicMock(spec=StripeService)
    mock.get_confirmation_token.return_value = SimpleNamespace(
        payment_method_preview=None
    )
    mocker.patch("polar.checkout.service.stripe_service", new=mock)
    return mock


@pytest.fixture(autouse=True)
def calculate_tax_mock(mocker: MockerFixture) -> AsyncMock:
    mock = mocker.patch(
        "polar.checkout.service.tax_calculation_service", spec=TaxCalculationService
    )
    mock.calculate.return_value = (
        {
            "processor_id": "TAX_PROCESSOR_ID",
            "amount": 0,
            "tax_behavior": TaxBehavior.exclusive,
            "tax_breakdown": [
                {
                    "rate_type": "percentage",
                    "rate": 0.2,
                    "display_name": "Tax",
                    "country": "US",
                    "state": None,
                    "subdivision": None,
                    "amount": 0,
                    "taxability_reason": TaxabilityReason.standard_rated,
                }
            ],
        },
        TaxProcessor.numeral,
    )
    return mock.calculate


@pytest.fixture
async def checkout_open(
    save_fixture: SaveFixture, product_one_time: Product
) -> Checkout:
    return await create_checkout(save_fixture, products=[product_one_time])


@pytest.fixture(autouse=True)
async def webhook_endpoint(
    save_fixture: SaveFixture, organization: Organization
) -> WebhookEndpoint:
    return await create_webhook_endpoint(save_fixture, organization=organization)


async def create_blocked_product(
    save_fixture: SaveFixture, auth_subject: AuthSubject[User]
) -> Product:
    account = await create_account(save_fixture, auth_subject.subject)
    org = await create_organization(
        save_fixture,
        account,
        name_prefix="blockedorg",
        status=OrganizationStatus.BLOCKED,
    )
    product = await create_product(
        save_fixture,
        organization=org,
        recurring_interval=SubscriptionRecurringInterval.month,
        name="Prohibited product",
        is_archived=False,
    )
    user_organization = UserOrganization(
        user_id=auth_subject.subject.id,
        organization_id=org.id,
    )
    await save_fixture(user_organization)
    return product


@pytest.mark.anyio
class TestList:
    @pytest.mark.auth
    async def test_valid(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        api_prefix: str,
        user_organization: UserOrganization,
        client: AsyncClient,
        product: Product,
        product_one_time: Product,
        customer: Customer,
        subscription: Subscription,
        discount_percentage_50: Discount,
    ) -> None:
        checkouts = [
            await create_checkout(save_fixture, products=[product]),
            await create_checkout(
                save_fixture, products=[product], subscription=subscription
            ),
            await create_checkout(
                save_fixture, products=[product], discount=discount_percentage_50
            ),
            await create_checkout(save_fixture, products=[product], customer=customer),
            await create_checkout(save_fixture, products=[product_one_time]),
        ]

        session.expunge_all()

        response = await client.get(f"{api_prefix}/")
        assert response.status_code == 200

        json = response.json()
        assert len(json["items"]) == len(checkouts)

    @pytest.mark.auth
    @pytest.mark.api_version(V2027_01)
    async def test_created_range(
        self,
        save_fixture: SaveFixture,
        api_prefix: str,
        user_organization: UserOrganization,
        client: AsyncClient,
        product: Product,
    ) -> None:
        checkout = await create_checkout(save_fixture, products=[product])
        before = (checkout.created_at - timedelta(days=1)).isoformat()
        after = (checkout.created_at + timedelta(days=1)).isoformat()

        response = await client.get(
            f"{api_prefix}/",
            params={"created_after": before, "created_before": after},
        )
        assert response.status_code == 200
        assert len(response.json()["items"]) == 1

        response = await client.get(f"{api_prefix}/", params={"created_after": after})
        assert response.status_code == 200
        assert response.json()["items"] == []

    @pytest.mark.auth
    @pytest.mark.api_version(V2027_01)
    async def test_external_product_id(
        self,
        save_fixture: SaveFixture,
        api_prefix: str,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        product_second: Product,
    ) -> None:
        old_pro = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
        )
        old_pro.is_current = False
        await save_fixture(old_pro)
        new_pro = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
        )
        for product in (old_pro, new_pro, product_second):
            await create_checkout(save_fixture, products=[product])

        response = await client.get(
            f"{api_prefix}/", params={"external_product_id": "pro"}
        )

        assert response.status_code == 200
        json = response.json()
        assert {item["product_id"] for item in json["items"]} == {
            str(old_pro.id),
            str(new_pro.id),
        }


@pytest.mark.anyio
class TestGet:
    async def test_anonymous(
        self, api_prefix: str, client: AsyncClient, checkout_open: Checkout
    ) -> None:
        response = await client.get(f"{api_prefix}/{checkout_open.id}")

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_read}))
    async def test_not_existing(self, api_prefix: str, client: AsyncClient) -> None:
        response = await client.get(f"{api_prefix}/{uuid.uuid4()}")

        assert response.status_code == 404

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_read}))
    async def test_blocked_organization(
        self,
        api_prefix: str,
        session: AsyncSession,
        client: AsyncClient,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
    ) -> None:
        product = await create_blocked_product(save_fixture, auth_subject)
        product.organization.set_status(OrganizationStatus.ACTIVE)
        await save_fixture(product)

        checkout = await checkout_service.create(
            session,
            CheckoutProductCreate(
                product_id=product.id,
            ),
            auth_subject,
        )

        response = await client.get(f"{api_prefix}/{checkout.id}")
        assert response.status_code == 200

        session.expunge_all()
        product.organization.set_status(OrganizationStatus.BLOCKED)
        await save_fixture(product)

        response = await client.get(f"{api_prefix}/{checkout.id}")
        assert response.status_code == 404

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_read}))
    async def test_valid(
        self,
        api_prefix: str,
        client: AsyncClient,
        checkout_open: Checkout,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(f"{api_prefix}/{checkout_open.id}")

        assert response.status_code == 200

        json = response.json()
        assert json["id"] == str(checkout_open.id)
        assert "metadata" in json
        assert "product" in json
        assert "product_price" in json

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_read}))
    async def test_no_product_price_id_2027_01(
        self,
        api_prefix: str,
        client: AsyncClient,
        checkout_open: Checkout,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(f"{api_prefix}/{checkout_open.id}")

        assert response.status_code == 200
        assert "product_price_id" not in response.json()


@pytest.mark.anyio
class TestCreateCheckout:
    async def test_anonymous(
        self, api_prefix: str, client: AsyncClient, product: Product
    ) -> None:
        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "product_price_id": str(product.prices[0].id),
            },
        )

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    @pytest.mark.keep_session_state
    async def test_blocked_organization(
        self,
        api_prefix: str,
        client: AsyncClient,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
    ) -> None:
        product = await create_blocked_product(save_fixture, auth_subject)

        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "product_id": str(product.id),
            },
        )
        assert response.status_code == 422

        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "product_price_id": str(product.prices[0].id),
            },
        )
        assert response.status_code == 422

        product.organization.set_status(OrganizationStatus.ACTIVE)
        await save_fixture(product)

        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "product_id": str(product.id),
            },
        )
        assert response.status_code == 201

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    async def test_duplicate_products(
        self,
        api_prefix: str,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "products": [str(product.id), str(product.id)],
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    @pytest.mark.parametrize(
        "customer_billing_address",
        [
            pytest.param(
                {
                    "city": "New York",
                    "country": "US",
                    "line1": "123 Main St",
                    "postal_code": "10001",
                    "state": "QC",
                },
                id="wrong state",
            ),
            pytest.param({"country": None}, id="null country"),
        ],
    )
    async def test_invalid_customer_billing_address(
        self,
        api_prefix: str,
        customer_billing_address: dict[str, str],
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "product_price_id": str(product.prices[0].id),
                "success_url": "https://example.com/success?checkout_id={CHECKOUT_ID}",
                "customer_billing_address": customer_billing_address,
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.checkouts_write}),
        AuthSubjectFixture(subject="agent"),
    )
    async def test_valid(
        self,
        api_prefix: str,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "product_price_id": str(product.prices[0].id),
                "success_url": "https://example.com/success?checkout_id={CHECKOUT_ID}",
            },
        )

        assert response.status_code == 201

        json = response.json()
        assert "client_secret" in json
        assert "metadata" in json
        assert (
            json["success_url"]
            == f"https://example.com/success?checkout_id={json['id']}"
        )

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_cannot_create_checkout_for_another_organizations_product(
        self,
        api_prefix: str,
        client: AsyncClient,
        product_organization_second: Product,
    ) -> None:
        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "product_id": str(product_organization_second.id),
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    @pytest.mark.parametrize(
        "external_customer_id_param",
        [
            "external_customer_id",
            "customer_external_id",
        ],
    )
    async def test_external_customer_id(
        self,
        api_prefix: str,
        external_customer_id_param: str,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        body = {
            "payment_processor": "stripe",
            "product_price_id": str(product.prices[0].id),
            "success_url": "https://example.com/success?checkout_id={CHECKOUT_ID}",
        }
        body[external_customer_id_param] = "external_customer_id_value"

        response = await client.post(f"{api_prefix}/", json=body)

        assert response.status_code == 201

        json = response.json()
        assert json["external_customer_id"] == "external_customer_id_value"
        assert json["customer_external_id"] == "external_customer_id_value"

    @pytest.mark.api_version(V2026_10, V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    @pytest.mark.parametrize(
        "external_customer_id_param", ["external_customer_id", "customer_external_id"]
    )
    async def test_customer_id_and_external_customer_id(
        self,
        api_prefix: str,
        external_customer_id_param: str,
        api_version: APIVersion,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
        customer_external_id: Customer,
    ) -> None:
        customer_external_id.stripe_customer_id = None
        await save_fixture(customer_external_id)

        response = await client.post(
            f"{api_prefix}/",
            json={
                "products": [str(product.id)],
                "customer_id": str(customer_external_id.id),
                external_customer_id_param: customer_external_id.external_id,
            },
        )

        if api_version == V2027_01:
            assert response.status_code == 422
            assert (
                f"customer_id and {external_customer_id_param}"
                in response.json()["detail"][0]["msg"]
            )
        else:
            assert response.status_code == 201

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    async def test_return_url(
        self,
        api_prefix: str,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        body = {
            "payment_processor": "stripe",
            "product_price_id": str(product.prices[0].id),
            "return_url": "https://example.com/return",
        }

        response = await client.post(f"{api_prefix}/", json=body)

        assert response.status_code == 201

        json = response.json()
        assert json["return_url"] == "https://example.com/return"

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    async def test_valid_seat_based_checkout(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1500, "usd")],
        )

        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "products": [str(product.id)],
                "seats": 6,
            },
        )

        assert response.status_code == 201

        json = response.json()
        assert json["seats"] == 6
        assert json["amount"] == 1500 * 6
        assert json["product_price"]["id"] == str(product.prices[0].id)

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    async def test_valid_fixed_and_seat_checkout(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        product = await create_product_fixed_and_seat(
            save_fixture,
            organization=organization,
            fixed_amount=99900,
            price_per_seat=2000,
        )
        fixed_price, seat_price = product.prices[0], product.prices[1]
        assert isinstance(seat_price, ProductPriceSeatUnit)

        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "products": [str(product.id)],
                "seats": 10,
            },
        )

        assert response.status_code == 201

        json = response.json()
        assert json["seats"] == 10
        # Combined amount: fixed base + seat charge.
        assert json["amount"] == 99900 + seat_price.calculate_amount(10)
        # FK points at the fixed price (the default).
        assert json["product_price"]["id"] == str(fixed_price.id)
        # Both static prices are exposed on the product.
        assert len(json["product"]["prices"]) == 2

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    async def test_seat_based_missing_seats_defaults_to_minimum(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        """Test that omitting seats defaults to minimum_seats."""
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1500, "usd")],
        )

        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "products": [str(product.id)],
            },
        )

        assert response.status_code == 201

        json = response.json()
        # Should default to minimum_seats (1 for standard seat-based product)
        assert json["seats"] == 1
        assert json["amount"] == 1500 * 1

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    async def test_valid_ad_hoc_prices(
        self,
        api_prefix: str,
        client: AsyncClient,
        product: Product,
        product_recurring_trial: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "products": [str(product.id), str(product_recurring_trial.id)],
                "prices": {
                    str(product.id): [
                        {
                            "amount_type": "fixed",
                            "price_amount": 100_00,
                            "currency": "usd",
                        }
                    ],
                    str(product_recurring_trial.id): [
                        {
                            "amount_type": "fixed",
                            "price_amount": 50_00,
                            "currency": "usd",
                        }
                    ],
                },
            },
        )

        assert response.status_code == 201

        json = response.json()
        assert len(json["products"]) == 2

        for p in [product, product_recurring_trial]:
            assert len(json["prices"][str(p.id)]) == 1
            ad_hoc_price = json["prices"][str(p.id)][0]
            assert ad_hoc_price["id"] != str(p.prices[0].id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    async def test_valid_ad_hoc_seat_based_price_2027_01(
        self,
        api_prefix: str,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        tiers = {"type": "volume", "tiers": [{"bound": None, "unit_amount": "1200"}]}
        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "products": [str(product.id)],
                "prices": {
                    str(product.id): [
                        {
                            "amount_type": "seat_based",
                            "price_currency": "usd",
                            "tiers": tiers,
                        }
                    ],
                },
            },
        )

        assert response.status_code == 201
        ad_hoc_price = response.json()["prices"][str(product.id)][0]
        assert ad_hoc_price["amount_type"] == "seat_based"
        assert ad_hoc_price["tiers"] == tiers

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    @pytest.mark.parametrize("field", ["product_id", "product_price_id"])
    async def test_single_product_or_price_2027_01(
        self,
        field: str,
        api_prefix: str,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        value = product.id if field == "product_id" else product.prices[0].id
        response = await client.post(
            f"{api_prefix}/",
            json={"payment_processor": "stripe", field: str(value)},
        )

        assert response.status_code == 422
        assert any(
            error["type"] == "missing" and error["loc"][-1] == "products"
            for error in response.json()["detail"]
        )


@pytest.mark.anyio
class TestCreateCheckoutExternalProducts:
    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user", scopes={Scope.checkouts_write}),
        AuthSubjectFixture(subject="organization", scopes={Scope.checkouts_write}),
    )
    async def test_valid(
        self,
        api_prefix: str,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        superseded = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="product_one",
        )
        superseded.is_current = False
        await save_fixture(superseded)
        product_one = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="product_one",
        )
        product_two = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="product_two",
        )

        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "external_products": ["product_two", "product_one"],
            },
        )

        assert response.status_code == 201
        json = response.json()
        assert json["product_id"] == str(product_two.id)
        assert [p["id"] for p in json["products"]] == [
            str(product_two.id),
            str(product_one.id),
        ]

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.checkouts_write})
    )
    async def test_ad_hoc_prices(
        self,
        api_prefix: str,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="product_one",
        )

        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "external_products": ["product_one"],
                "prices": {
                    "product_one": [
                        {
                            "amount_type": "fixed",
                            "price_currency": "usd",
                            "price_amount": 4200,
                        }
                    ],
                },
            },
        )

        assert response.status_code == 201
        ad_hoc_price = response.json()["prices"][str(product.id)][0]
        assert ad_hoc_price["id"] != str(product.prices[0].id)
        assert ad_hoc_price["price_amount"] == 4200

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.checkouts_write})
    )
    async def test_ad_hoc_prices_keyed_by_id(
        self,
        api_prefix: str,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="product_one",
        )

        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "external_products": ["product_one"],
                "prices": {
                    str(product.id): [
                        {
                            "amount_type": "fixed",
                            "price_currency": "usd",
                            "price_amount": 4200,
                        }
                    ],
                },
            },
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == [
            "body",
            "prices",
            str(product.id),
        ]

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    async def test_ambiguous_across_organizations(
        self,
        api_prefix: str,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user: User,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await save_fixture(
            UserOrganization(
                user=user,
                organization=organization_second,
                role=OrganizationRole.owner,
            )
        )
        for org in (organization, organization_second):
            await create_product(
                save_fixture,
                organization=org,
                recurring_interval=None,
                external_id="product_one",
            )

        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "external_products": ["product_one"],
            },
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == [
            "body",
            "external_products",
            0,
        ]

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.checkouts_write})
    )
    async def test_invalid_products(
        self,
        api_prefix: str,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            is_archived=True,
            external_id="archived",
        )
        await create_product(
            save_fixture,
            organization=organization_second,
            recurring_interval=None,
            external_id="other_organization",
        )

        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "external_products": [
                    "archived",
                    "other_organization",
                    "unknown",
                ],
            },
        )

        assert response.status_code == 422
        errors = response.json()["detail"]
        assert [(e["loc"], e["msg"]) for e in errors] == [
            (["body", "external_products", 0], "Product is archived."),
            (["body", "external_products", 1], "Product does not exist."),
            (["body", "external_products", 2], "Product does not exist."),
        ]

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.checkouts_write})
    )
    async def test_products_and_external_products(
        self,
        api_prefix: str,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="product_one",
        )

        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "products": [str(product.id)],
                "external_products": ["product_one"],
            },
        )

        assert response.status_code == 422

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.checkouts_write})
    )
    async def test_deprecated_product_id(
        self,
        api_prefix: str,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )

        response = await client.post(
            f"{api_prefix}/",
            json={"payment_processor": "stripe", "product_id": str(product.id)},
        )

        assert response.status_code == 422

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.checkouts_write})
    )
    async def test_legacy_version(
        self,
        api_prefix: str,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="product_one",
        )

        response = await client.post(
            f"{api_prefix}/",
            json={
                "payment_processor": "stripe",
                "external_products": ["product_one"],
            },
        )

        assert response.status_code == 422


@pytest.mark.anyio
class TestUpdateCheckout:
    async def test_anonymous(
        self, api_prefix: str, client: AsyncClient, checkout_open: Checkout
    ) -> None:
        response = await client.patch(
            f"{api_prefix}/{checkout_open.id}",
            json={
                "metadata": {"test": "test"},
            },
        )

        assert response.status_code == 401

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user_second", scopes={Scope.checkouts_write}),
        AuthSubjectFixture(
            subject="organization_second", scopes={Scope.checkouts_write}
        ),
    )
    async def test_not_writable(
        self, api_prefix: str, client: AsyncClient, checkout_open: Checkout
    ) -> None:
        response = await client.patch(
            f"{api_prefix}/{checkout_open.id}",
            json={
                "metadata": {"test": "test"},
            },
        )

        assert response.status_code == 404

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    async def test_valid(
        self,
        api_prefix: str,
        client: AsyncClient,
        checkout_open: Checkout,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"{api_prefix}/{checkout_open.id}",
            json={
                "metadata": {"test": "test"},
            },
        )

        assert response.status_code == 200

        json = response.json()
        assert json["metadata"] == {"test": "test"}

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    async def test_update_seats(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 2500, "usd")],
        )

        checkout = await create_checkout(save_fixture, products=[product], seats=4)

        response = await client.patch(
            f"{api_prefix}/{checkout.id}",
            json={
                "seats": 10,
            },
        )

        assert response.status_code == 200

        json = response.json()
        assert json["seats"] == 10
        assert json["amount"] == 2500 * 10

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    async def test_update_seats_amount_calculation(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 3000, "usd")],
        )

        checkout = await create_checkout(save_fixture, products=[product], seats=2)

        # Initial state
        response = await client.get(f"{api_prefix}/{checkout.id}")
        json = response.json()
        assert json["seats"] == 2
        assert json["amount"] == 3000 * 2

        # Update to 7 seats
        response = await client.patch(
            f"{api_prefix}/{checkout.id}",
            json={"seats": 7},
        )

        assert response.status_code == 200

        json = response.json()
        assert json["seats"] == 7
        assert json["amount"] == 3000 * 7

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    async def test_update_with_discount(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        checkout_open: Checkout,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=5_000,
            duration=DiscountDuration.once,
            organization=organization,
            code="TESTDISCOUNT50",
        )

        response = await client.patch(
            f"{api_prefix}/{checkout_open.id}",
            json={
                "discount_id": str(discount.id),
            },
        )

        assert response.status_code == 200

        json = response.json()
        assert json["discount"] is not None
        assert json["discount"]["id"] == str(discount.id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    async def test_product_price_id_ignored_2027_01(
        self,
        api_prefix: str,
        client: AsyncClient,
        checkout_open: Checkout,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"{api_prefix}/{checkout_open.id}",
            json={
                "product_id": str(checkout_open.product_id),
                "product_price_id": str(uuid.uuid4()),
            },
        )

        assert response.status_code == 200

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    async def test_external_product_id(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        basic = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="basic",
        )
        pro = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
        )
        checkout = await create_checkout(
            save_fixture, products=[basic, pro], product=basic
        )

        response = await client.patch(
            f"{api_prefix}/{checkout.id}", json={"external_product_id": "pro"}
        )

        assert response.status_code == 200
        assert response.json()["product_id"] == str(pro.id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    async def test_external_product_id_not_in_checkout(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        checkout_open: Checkout,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
        )

        response = await client.patch(
            f"{api_prefix}/{checkout_open.id}", json={"external_product_id": "pro"}
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "external_product_id"]

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.checkouts_write}))
    async def test_product_id_and_external_product_id(
        self,
        api_prefix: str,
        client: AsyncClient,
        checkout_open: Checkout,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"{api_prefix}/{checkout_open.id}",
            json={
                "product_id": str(checkout_open.product_id),
                "external_product_id": "pro",
            },
        )

        assert response.status_code == 422
        assert "can't be set together" in response.json()["detail"][0]["msg"]


@pytest.mark.anyio
class TestClientGet:
    async def test_not_existing(self, api_prefix: str, client: AsyncClient) -> None:
        response = await client.get(f"{api_prefix}/client/123")

        assert response.status_code == 404

    async def test_expired(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        product: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            status=CheckoutStatus.expired,
            expires_at=utc_now() - timedelta(days=1),
        )

        response = await client.get(f"{api_prefix}/client/{checkout.client_secret}")

        assert response.status_code == 410

    async def test_expired_blocked_organization(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        product: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            status=CheckoutStatus.expired,
            expires_at=utc_now() - timedelta(days=1),
        )
        checkout.organization.set_status(OrganizationStatus.BLOCKED)
        await save_fixture(checkout.organization)

        response = await client.get(f"{api_prefix}/client/{checkout.client_secret}")

        assert response.status_code == 410

    async def test_blocked_organization(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        checkout_open: Checkout,
    ) -> None:
        checkout_open.organization.set_status(OrganizationStatus.BLOCKED)
        await save_fixture(checkout_open.organization)

        response = await client.get(
            f"{api_prefix}/client/{checkout_open.client_secret}"
        )

        assert response.status_code == 403

    async def test_valid(
        self, api_prefix: str, client: AsyncClient, checkout_open: Checkout
    ) -> None:
        response = await client.get(
            f"{api_prefix}/client/{checkout_open.client_secret}"
        )

        assert response.status_code == 200

        json = response.json()
        assert json["id"] == str(checkout_open.id)
        assert "metadata" not in json

    async def test_query_count(
        self,
        api_prefix: str,
        session: AsyncSession,
        client: AsyncClient,
        checkout_multiple_products: Checkout,
    ) -> None:
        client_secret = checkout_multiple_products.client_secret
        session.expunge_all()

        statements = 0

        def count_statement(*args: typing.Any) -> None:
            nonlocal statements
            statements += 1

        bind = session.sync_session.bind
        assert bind is not None
        sqlalchemy_event.listen(bind, "before_cursor_execute", count_statement)
        try:
            response = await client.get(f"{api_prefix}/client/{client_secret}")
        finally:
            sqlalchemy_event.remove(bind, "before_cursor_execute", count_statement)

        assert response.status_code == 200
        # checkout, custom fields, checkout products with their ad-hoc prices,
        # then medias, prices and benefits once for all products
        assert statements == 6

    @pytest.mark.api_version(V2027_01)
    async def test_no_product_price_id_2027_01(
        self, api_prefix: str, client: AsyncClient, checkout_open: Checkout
    ) -> None:
        response = await client.get(
            f"{api_prefix}/client/{checkout_open.client_secret}"
        )

        assert response.status_code == 200
        assert "product_price_id" not in response.json()

    @pytest.mark.api_version(V2027_01)
    async def test_ucp_payment_handlers(
        self,
        monkeypatch: pytest.MonkeyPatch,
        api_prefix: str,
        client: AsyncClient,
        checkout_open: Checkout,
    ) -> None:
        monkeypatch.setattr(settings, "STRIPE_BUSINESS_PROFILE_ID", "profile_123")

        response = await client.get(
            f"{api_prefix}/client/{checkout_open.client_secret}"
        )

        assert response.status_code == 200
        assert response.json()["ucp"] == {
            "version": "2026-08-25",
            "payment_handlers": {
                "com.stripe.payments": [
                    {
                        "id": "stripe_payments",
                        "version": "2026-06-25",
                        "spec": "https://docs.stripe.com/agentic-commerce/protocols/ucp/stripe-payments-handler",
                        "schema": "https://ucp.stripe.com/payments/2026-06-25/schema.json",
                        "available_instruments": [
                            {"type": "card"},
                            {
                                "type": "link",
                                "config": {"business_profile": "profile_123"},
                            },
                        ],
                        "config": {
                            "environment": "testmode",
                            "business_profile": "profile_123",
                        },
                    }
                ]
            },
        }

    @pytest.mark.api_version(V2027_01)
    async def test_ucp_payment_handlers_free(
        self,
        monkeypatch: pytest.MonkeyPatch,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        product_one_time_free_price: Product,
    ) -> None:
        monkeypatch.setattr(settings, "STRIPE_BUSINESS_PROFILE_ID", "profile_123")
        checkout = await create_checkout(
            save_fixture, products=[product_one_time_free_price]
        )

        response = await client.get(f"{api_prefix}/client/{checkout.client_secret}")

        assert response.status_code == 200
        assert response.json()["ucp"]["payment_handlers"] == {}

    @pytest.mark.api_version(V2027_01)
    async def test_ucp_payment_handlers_trial(
        self,
        monkeypatch: pytest.MonkeyPatch,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        product: Product,
    ) -> None:
        monkeypatch.setattr(settings, "STRIPE_BUSINESS_PROFILE_ID", "profile_123")
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
        )

        response = await client.get(f"{api_prefix}/client/{checkout.client_secret}")

        assert response.status_code == 200
        assert "com.stripe.payments" in response.json()["ucp"]["payment_handlers"]

    @pytest.mark.api_version(V2027_01)
    async def test_ucp_payment_handlers_unset_profile(
        self, api_prefix: str, client: AsyncClient, checkout_open: Checkout
    ) -> None:
        response = await client.get(
            f"{api_prefix}/client/{checkout_open.client_secret}"
        )

        assert response.status_code == 200
        assert response.json()["ucp"]["payment_handlers"] == {}

    async def test_no_ucp_before_2027_01(
        self, api_prefix: str, client: AsyncClient, checkout_open: Checkout
    ) -> None:
        response = await client.get(
            f"{api_prefix}/client/{checkout_open.client_secret}"
        )

        assert response.status_code == 200
        assert "ucp" not in response.json()

    async def test_payment_status_omitted_before_2027_01(
        self, api_prefix: str, client: AsyncClient, checkout_open: Checkout
    ) -> None:
        response = await client.get(
            f"{api_prefix}/client/{checkout_open.client_secret}"
        )

        assert response.status_code == 200
        organization = response.json()["organization"]
        assert "has_hosted_portal" not in organization
        assert "checkout_localization_enabled" not in organization
        assert "payment_ready" not in organization
        assert "payment_unavailable_reason" not in organization

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.parametrize(
        ("status", "payment_ready", "payment_unavailable_reason"),
        [
            (OrganizationStatus.ACTIVE, True, None),
            (OrganizationStatus.CREATED, False, "test_mode"),
            (OrganizationStatus.DENIED, False, "denied"),
            (OrganizationStatus.OFFBOARDED, False, "unavailable"),
        ],
    )
    async def test_payment_status(
        self,
        status: OrganizationStatus,
        payment_ready: bool,
        payment_unavailable_reason: str | None,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        checkout_open: Checkout,
    ) -> None:
        organization = checkout_open.organization
        organization.status = status
        organization.capabilities = STATUS_CAPABILITIES[status]
        await save_fixture(organization)

        response = await client.get(
            f"{api_prefix}/client/{checkout_open.client_secret}"
        )

        assert response.status_code == 200
        json = response.json()["organization"]
        assert json["has_hosted_portal"] is True
        assert json["payment_ready"] is payment_ready
        assert json["payment_unavailable_reason"] == payment_unavailable_reason

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.parametrize(
        ("feature_settings", "expected"),
        [
            ({}, False),
            ({"checkout_localization_enabled": False}, False),
            ({"checkout_localization_enabled": True}, True),
        ],
    )
    async def test_checkout_localization_enabled(
        self,
        feature_settings: dict[str, bool],
        expected: bool,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        checkout_open: Checkout,
    ) -> None:
        organization = checkout_open.organization
        organization.feature_settings = feature_settings
        await save_fixture(organization)

        response = await client.get(
            f"{api_prefix}/client/{checkout_open.client_secret}"
        )

        assert response.status_code == 200
        json = response.json()["organization"]
        assert json["checkout_localization_enabled"] is expected

    async def test_excludes_non_public_benefits(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        product: Product,
        organization: Organization,
    ) -> None:
        public_benefit = await create_benefit(
            save_fixture, organization=organization, description="Public benefit"
        )
        private_benefit = await create_benefit(
            save_fixture, organization=organization, description="Private benefit"
        )
        private_benefit.visibility = Visibility.private
        await save_fixture(private_benefit)
        await set_product_benefits(
            save_fixture,
            product=product,
            benefits=[public_benefit, private_benefit],
        )

        checkout = await create_checkout(save_fixture, products=[product])

        response = await client.get(f"{api_prefix}/client/{checkout.client_secret}")

        assert response.status_code == 200

        json = response.json()
        benefit_ids = {benefit["id"] for benefit in json["product"]["benefits"]}
        assert str(public_benefit.id) in benefit_ids
        assert str(private_benefit.id) not in benefit_ids


@pytest.mark.anyio
class TestClientUpdate:
    async def test_not_existing(self, api_prefix: str, client: AsyncClient) -> None:
        response = await client.patch(
            f"{api_prefix}/client/123", json={"customer_name": "Customer Name"}
        )

        assert response.status_code == 404

    async def test_valid(
        self,
        api_prefix: str,
        session: AsyncSession,
        client: AsyncClient,
        checkout_open: Checkout,
    ) -> None:
        response = await client.patch(
            f"{api_prefix}/client/{checkout_open.client_secret}",
            json={
                "customer_name": "Customer Name",
                "metadata": {"test": "test"},
            },
        )

        assert response.status_code == 200

        json = response.json()
        assert json["customer_name"] == "Customer Name"
        assert "metadata" not in json

        repository = CheckoutRepository.from_session(session)
        updated_checkout = await repository.get_by_id(checkout_open.id)
        assert updated_checkout is not None
        assert updated_checkout.user_metadata == {}

    async def test_payment_method(
        self,
        api_prefix: str,
        client: AsyncClient,
        checkout_open: Checkout,
    ) -> None:
        response = await client.patch(
            f"{api_prefix}/client/{checkout_open.client_secret}",
            json={"payment_method_type": "upi"},
        )

        assert response.status_code == 200

        json = response.json()
        assert json["payment_method_type"] == "upi"
        assert json["billing_address_fields"]["line1"] == "required"
        assert json["billing_address_fields"]["city"] == "required"
        assert json["billing_address_fields"]["postal_code"] == "required"

    async def test_update_with_discount_code(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        checkout_open: Checkout,
        organization: Organization,
    ) -> None:
        await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=5_000,
            duration=DiscountDuration.once,
            organization=organization,
            code="TESTDISCOUNT50",
        )

        response = await client.patch(
            f"{api_prefix}/client/{checkout_open.client_secret}",
            json={
                "discount_code": "TESTDISCOUNT50",
            },
        )

        assert response.status_code == 200

        json = response.json()
        assert json["discount"] is not None
        assert json["discount"]["code"] == "TESTDISCOUNT50"

    @pytest.mark.api_version(V2027_01)
    async def test_product_price_id_ignored_2027_01(
        self,
        api_prefix: str,
        client: AsyncClient,
        checkout_open: Checkout,
    ) -> None:
        response = await client.patch(
            f"{api_prefix}/client/{checkout_open.client_secret}",
            json={
                "product_id": str(checkout_open.product_id),
                "product_price_id": str(uuid.uuid4()),
            },
        )

        assert response.status_code == 200


@pytest.mark.anyio
class TestClientConfirm:
    async def test_not_existing(self, api_prefix: str, client: AsyncClient) -> None:
        response = await client.post(
            f"{api_prefix}/client/123/confirm",
            json={"confirmation_token_id": "CONFIRMATION_TOKEN_ID"},
        )

        assert response.status_code == 404

    @pytest.mark.parametrize(
        "customer_billing_address",
        [
            pytest.param(
                {
                    "city": "New York",
                    "country": "US",
                    "line1": "123 Main St",
                    "postal_code": "10001",
                    "state": "QC",
                },
                id="wrong state",
            ),
            pytest.param({"country": None}, id="null country"),
        ],
    )
    async def test_invalid_customer_billing_address(
        self,
        api_prefix: str,
        customer_billing_address: dict[str, str],
        stripe_service_mock: MagicMock,
        client: AsyncClient,
        checkout_open: Checkout,
    ) -> None:
        response = await client.post(
            f"{api_prefix}/client/{checkout_open.client_secret}/confirm",
            json={
                "customer_name": "Customer Name",
                "customer_email": "customer@example.com",
                "customer_billing_address": customer_billing_address,
                "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
            },
        )

        assert response.status_code == 422

    async def test_valid(
        self,
        api_prefix: str,
        stripe_service_mock: MagicMock,
        client: AsyncClient,
        session: AsyncSession,
        checkout_open: Checkout,
    ) -> None:
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )
        response = await client.post(
            f"{api_prefix}/client/{checkout_open.client_secret}/confirm",
            json={
                "customer_name": "Customer Name",
                "customer_email": "customer@example.com",
                "customer_billing_address": {"country": "FR"},
                "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
            },
        )

        assert response.status_code == 200

        json = response.json()
        assert "customer_session_token" in json
        assert "authorized_customer_id" not in json
        assert "is_customer_authorized" not in json
        assert "customer_signals" not in json

        repository = CheckoutRepository.from_session(session)
        checkout = await repository.get_by_id(checkout_open.id)
        assert checkout is not None
        assert checkout.customer_signals == {
            "ip_address": "127.0.0.1",
            "ip_country": None,
        }

    async def test_email_match_stays_unauthorized_after_cancel(
        self,
        api_prefix: str,
        client: AsyncClient,
        session: AsyncSession,
        stripe_service_mock: MagicMock,
        checkout_open: Checkout,
        customer: Customer,
    ) -> None:
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="pi_test", client_secret="secret", status="requires_action"
        )
        stripe_service_mock.cancel_payment_intent.return_value = SimpleNamespace(
            status="canceled"
        )
        url = f"{api_prefix}/client/{checkout_open.client_secret}"
        payload = {
            "customer_email": customer.email,
            "customer_billing_address": {"country": "FR"},
            "confirmation_token_id": "ctoken_first",
        }

        response = await client.post(f"{url}/confirm", json=payload)
        assert response.status_code == 200
        assert response.json()["customer_id"] == str(customer.id)
        assert response.json()["customer_session_token"] is None

        session.expunge_all()
        response = await client.post(f"{url}/cancel-payment")
        assert response.status_code == 200
        assert response.json()["status"] == "open"

        session.expunge_all()
        response = await client.post(
            f"{url}/confirm", json={"confirmation_token_id": "ctoken_retry"}
        )
        assert response.status_code == 200
        assert response.json()["customer_id"] == str(customer.id)
        assert response.json()["customer_session_token"] is None

    async def test_confirm_with_discount_code(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        client: AsyncClient,
        checkout_open: Checkout,
        organization: Organization,
    ) -> None:
        await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=5_000,
            duration=DiscountDuration.once,
            organization=organization,
            code="TESTDISCOUNT50",
        )

        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )

        response = await client.post(
            f"{api_prefix}/client/{checkout_open.client_secret}/confirm",
            json={
                "customer_name": "Customer Name",
                "customer_email": "customer@example.com",
                "customer_billing_address": {"country": "FR"},
                "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                "discount_code": "TESTDISCOUNT50",
            },
        )

        assert response.status_code == 200

        json = response.json()
        assert json["discount"] is not None
        assert json["discount"]["code"] == "TESTDISCOUNT50"

    @pytest.mark.api_version(V2027_01)
    async def test_product_price_id_ignored_2027_01(
        self,
        api_prefix: str,
        stripe_service_mock: MagicMock,
        client: AsyncClient,
        checkout_open: Checkout,
    ) -> None:
        stripe_service_mock.create_customer.return_value = SimpleNamespace(
            id="STRIPE_CUSTOMER_ID"
        )
        stripe_service_mock.create_payment_intent.return_value = SimpleNamespace(
            id="STRIPE_INTENT_ID", client_secret="CLIENT_SECRET", status="succeeded"
        )
        response = await client.post(
            f"{api_prefix}/client/{checkout_open.client_secret}/confirm",
            json={
                "customer_name": "Customer Name",
                "customer_email": "customer@example.com",
                "customer_billing_address": {"country": "FR"},
                "confirmation_token_id": "CONFIRMATION_TOKEN_ID",
                "product_id": str(checkout_open.product_id),
                "product_price_id": str(uuid.uuid4()),
            },
        )

        assert response.status_code == 200


@pytest.mark.anyio
class TestClientCancelPayment:
    async def test_not_existing(self, api_prefix: str, client: AsyncClient) -> None:
        response = await client.post(f"{api_prefix}/client/123/cancel-payment")

        assert response.status_code == 404

    async def test_valid(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        stripe_service_mock: MagicMock,
        client: AsyncClient,
        product_one_time: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product_one_time],
            status=CheckoutStatus.confirmed,
            payment_processor_metadata={
                "intent_id": "pi_current",
                "intent_client_secret": "pi_current_secret_test",
                "intent_status": "requires_action",
            },
        )
        stripe_service_mock.cancel_payment_intent.return_value = SimpleNamespace(
            status="canceled"
        )

        response = await client.post(
            f"{api_prefix}/client/{checkout.client_secret}/cancel-payment"
        )

        assert response.status_code == 200
        json = response.json()
        assert json["status"] == "open"
        assert "intent_client_secret" not in json["payment_processor_metadata"]


@pytest.mark.anyio
class TestClientOpened:
    async def test_not_existing(self, api_prefix: str, client: AsyncClient) -> None:
        response = await client.post(f"{api_prefix}/client/123/opened", json={})

        assert response.status_code == 404

    async def test_expired(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        product: Product,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            status=CheckoutStatus.expired,
            expires_at=utc_now() - timedelta(days=1),
        )

        response = await client.post(
            f"{api_prefix}/client/{checkout.client_secret}/opened",
            json={},
        )

        assert response.status_code == 410

    async def test_valid(
        self,
        api_prefix: str,
        session: AsyncSession,
        client: AsyncClient,
        checkout_open: Checkout,
    ) -> None:
        assert checkout_open.analytics_metadata is None

        response = await client.post(
            f"{api_prefix}/client/{checkout_open.client_secret}/opened",
            json={"distinct_id": "test-posthog-id"},
        )

        assert response.status_code == 200

        json = response.json()
        assert json["id"] == str(checkout_open.id)

        repository = CheckoutRepository.from_session(session)
        updated_checkout = await repository.get_by_id(checkout_open.id)
        assert updated_checkout is not None
        assert updated_checkout.analytics_metadata is not None
        assert updated_checkout.analytics_metadata.get("opened_at") is not None
        assert (
            updated_checkout.analytics_metadata.get("distinct_id") == "test-posthog-id"
        )

    async def test_idempotent(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        checkout_open: Checkout,
    ) -> None:
        original_opened_at = (utc_now() - timedelta(hours=1)).isoformat()
        checkout_open.analytics_metadata = {
            "opened_at": original_opened_at,
            "distinct_id": "original-id",
        }
        await save_fixture(checkout_open)

        response = await client.post(
            f"{api_prefix}/client/{checkout_open.client_secret}/opened",
            json={"distinct_id": "new-id"},
        )

        assert response.status_code == 200

        repository = CheckoutRepository.from_session(session)
        updated_checkout = await repository.get_by_id(checkout_open.id)
        assert updated_checkout is not None
        assert updated_checkout.analytics_metadata is not None
        assert (
            updated_checkout.analytics_metadata.get("opened_at") == original_opened_at
        )
        assert updated_checkout.analytics_metadata.get("distinct_id") == "original-id"


@pytest.mark.anyio
class TestClientEmbedPolicy:
    async def test_not_existing(self, api_prefix: str, client: AsyncClient) -> None:
        response = await client.get(f"{api_prefix}/client/123/embed-policy")

        assert response.status_code == 404

    async def test_configured(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        checkout_open: Checkout,
    ) -> None:
        organization.embed_hosts = ["example.com", "*.shop.example.com"]
        await save_fixture(organization)

        response = await client.get(
            f"{api_prefix}/client/{checkout_open.client_secret}/embed-policy",
            headers={
                "Referer": "https://example.com/pricing",
                "Sec-Fetch-Dest": "iframe",
            },
        )

        assert response.status_code == 200
        assert response.json()["frame_ancestors"] == [
            "https://example.com",
            "https://*.shop.example.com",
        ]

    async def test_not_configured(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        checkout_open: Checkout,
    ) -> None:
        await save_fixture(organization)

        response = await client.get(
            f"{api_prefix}/client/{checkout_open.client_secret}/embed-policy"
        )

        assert response.status_code == 200
        assert response.json()["frame_ancestors"] == ["'none'"]

    async def test_expired_checkout_keeps_its_policy(
        self,
        api_prefix: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        product: Product,
    ) -> None:
        organization.embed_hosts = ["example.com"]
        await save_fixture(organization)
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            status=CheckoutStatus.expired,
            expires_at=utc_now() - timedelta(days=1),
        )

        response = await client.get(
            f"{api_prefix}/client/{checkout.client_secret}/embed-policy"
        )

        assert response.status_code == 200
        assert response.json()["frame_ancestors"] == ["https://example.com"]
