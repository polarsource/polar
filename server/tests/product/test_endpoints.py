import uuid
from decimal import Decimal
from typing import Any

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.catalog.repository import CatalogRepository
from polar.enums import SubscriptionRecurringInterval
from polar.kit.trial import TrialInterval
from polar.kit.utils import utc_now
from polar.kit.versioning import APIVersion
from polar.models import (
    Benefit,
    Catalog,
    Customer,
    Organization,
    OrganizationRiskSignal,
    Product,
    ProductPriceFixed,
    User,
    UserOrganization,
)
from polar.models.catalog import CatalogStatus
from polar.models.custom_field import CustomFieldType
from polar.models.file import FileServiceTypes, ProductMediaFile
from polar.models.webhook_endpoint import WebhookEventType
from polar.organization_review.repository import OrganizationRiskSignalRepository
from polar.postgres import AsyncSession
from polar.tax.calculation import TaxCode
from polar.version import V2026_04, V2026_10, V2027_01
from polar.webhook.service import webhook as webhook_service
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_benefit,
    create_custom_field,
    create_meter,
    create_order,
    create_product,
    create_product_unit_based,
    set_product_benefits,
)


@pytest.mark.anyio
class TestListProducts:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(
            "/v1/products/",
            params={"organization_id": str(organization.id)},
        )

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_does_not_see_other_organization_products(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        product_organization_second: Product,
    ) -> None:
        response = await client.get("/v1/products/")

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 0

    @pytest.mark.auth
    @pytest.mark.api_version(V2027_01)
    async def test_custom_field_filter(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
    ) -> None:
        custom_field = await create_custom_field(
            save_fixture,
            type=CustomFieldType.text,
            slug="company",
            organization=organization,
        )
        with_field = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            attached_custom_fields=[(custom_field, True)],
        )

        response = await client.get(
            "/v1/products/", params={"custom_field_slug": custom_field.slug}
        )

        assert response.status_code == 200
        json = response.json()
        assert [item["id"] for item in json["items"]] == [str(with_field.id)]

    @pytest.mark.auth
    async def test_with_benefits(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        product: Product,
        benefits: list[Benefit],
    ) -> None:
        product = await set_product_benefits(
            save_fixture,
            product=product,
            benefits=benefits,
        )

        response = await client.get(
            "/v1/products/",
            params={"organization_id": str(organization.id)},
        )

        assert response.status_code == 200

        json = response.json()
        assert json["pagination"]["total_count"] == 1

        items = json["items"]
        item = items[0]
        assert item["id"] == str(product.id)
        assert len(item["benefits"]) == len(benefits)
        for benefit in item["benefits"]:
            assert "properties" in benefit

    @pytest.mark.auth
    @pytest.mark.api_version(V2027_01)
    async def test_filter_by_external_id(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        deleted_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="pro",
        )
        deleted_product.set_deleted_at()
        await save_fixture(deleted_product)
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="pro",
        )
        archived_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="legacy",
            is_archived=True,
        )
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="team",
        )

        response = await client.get(
            "/v1/products/", params={"external_id": ["pro", "legacy", "missing"]}
        )

        assert response.status_code == 200
        json = response.json()
        assert {item["id"] for item in json["items"]} == {
            str(product.id),
            str(archived_product.id),
        }

    @pytest.mark.auth
    @pytest.mark.api_version(V2026_10)
    async def test_external_id_filter_ignored_before_2027_01(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="pro",
        )
        await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )

        response = await client.get("/v1/products/", params={"external_id": "pro"})

        assert response.status_code == 200
        assert response.json()["pagination"]["total_count"] == 2


@pytest.mark.anyio
class TestGetProduct:
    async def test_anonymous(self, client: AsyncClient, product: Product) -> None:
        response = await client.get(f"/v1/products/{product.id}")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_existing(self, client: AsyncClient) -> None:
        response = await client.get(f"/v1/products/{uuid.uuid4()}")

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_product(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        product_organization_second: Product,
    ) -> None:
        response = await client.get(f"/v1/products/{product_organization_second.id}")

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(f"/v1/products/{product.id}")

        assert response.status_code == 200

        json = response.json()
        assert json["id"] == str(product.id)

    @pytest.mark.auth
    async def test_valid_with_benefits(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        product: Product,
        benefits: list[Benefit],
        user_organization: UserOrganization,
    ) -> None:
        product = await set_product_benefits(
            save_fixture,
            product=product,
            benefits=benefits,
        )

        response = await client.get(f"/v1/products/{product.id}")

        assert response.status_code == 200

        json = response.json()
        assert json["id"] == str(product.id)
        assert len(json["benefits"]) == len(benefits)
        for benefit in json["benefits"]:
            assert "properties" in benefit

    @pytest.mark.auth
    async def test_valid_unit_based(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product_unit_based(
            save_fixture,
            organization=organization,
            price_per_unit=2900,
            minimum_units=5,
        )

        response = await client.get(f"/v1/products/{product.id}")

        assert response.status_code == 200
        json = response.json()
        price = json["prices"][0]
        assert price["amount_type"] == "unit_based"
        assert price["minimum_units"] == 5
        assert price["maximum_units"] is None
        assert price["unit_label"] is None
        assert price["tiers"]["type"] == "volume"
        assert price["tiers"]["tiers"] == [{"bound": None, "unit_amount": "2900"}]

    @pytest.mark.api_version(V2026_04, V2026_10)
    @pytest.mark.auth
    async def test_seat_based_before_2027_01(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1500, "usd")],
        )

        response = await client.get(f"/v1/products/{product.id}")

        assert response.status_code == 200
        price = response.json()["prices"][0]
        assert price["seat_tiers"]["tiers"] == [
            {"min_seats": 1, "max_seats": None, "price_per_seat": 1500}
        ]
        assert price["price_per_seat"] == 1500
        assert "tiers" not in price
        assert "minimum_units" not in price
        assert "maximum_units" not in price

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_seat_based_2027_01(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1500, "usd")],
        )

        response = await client.get(f"/v1/products/{product.id}")

        assert response.status_code == 200
        price = response.json()["prices"][0]
        assert price["tiers"] == {
            "type": "volume",
            "tiers": [{"bound": None, "unit_amount": "1500"}],
        }
        assert price["minimum_units"] == 1
        assert price["maximum_units"] is None
        assert "seat_tiers" not in price
        assert "price_per_seat" not in price

    @pytest.mark.api_version(V2026_04, V2026_10)
    @pytest.mark.auth
    async def test_price_type_before_2027_01(
        self,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(f"/v1/products/{product.id}")

        assert response.status_code == 200
        price = response.json()["prices"][0]
        assert price["type"] == "recurring"
        assert price["recurring_interval"] == product.recurring_interval

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_price_type_2027_01(
        self,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(f"/v1/products/{product.id}")

        assert response.status_code == 200
        price = response.json()["prices"][0]
        assert "type" not in price
        assert "recurring_interval" not in price

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_catalog_id(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        catalog = Catalog(
            organization=organization,
            version_hash="abc123",
            status=CatalogStatus.archived,
            published_at=utc_now(),
        )
        await save_fixture(catalog)
        product.catalog = catalog
        await save_fixture(product)

        response = await client.get(f"/v1/products/{product.id}")

        assert response.status_code == 200
        json = response.json()
        assert json["catalog_id"] == str(catalog.id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_trial_payment_setup_required_2027_01(
        self,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(f"/v1/products/{product.id}")

        assert response.status_code == 200
        assert response.json()["trial_payment_setup_required"] is True

    @pytest.mark.api_version(V2026_04, V2026_10)
    @pytest.mark.auth
    async def test_trial_payment_setup_required_before_2027_01(
        self,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(f"/v1/products/{product.id}")

        assert response.status_code == 200
        assert "trial_payment_setup_required" not in response.json()

    @pytest.mark.auth
    @pytest.mark.parametrize(
        "api_version",
        [
            pytest.param(V2027_01, marks=pytest.mark.api_version(V2027_01)),
            pytest.param(V2026_10, marks=pytest.mark.api_version(V2026_10)),
        ],
    )
    async def test_metered_price_meter_external_id(
        self,
        api_version: APIVersion,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, external_id="api_calls"
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(100), None, "usd")],
        )

        response = await client.get(f"/v1/products/{product.id}")

        assert response.status_code == 200
        [price] = response.json()["prices"]
        if api_version == V2027_01:
            assert price["meter"]["external_id"] == "api_calls"
        else:
            assert "external_id" not in price["meter"]


@pytest.mark.anyio
class TestGetExternalProduct:
    @pytest.mark.api_version(V2027_01)
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/products/external/pro_plan")

        assert response.status_code == 401

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="pro_plan",
        )

        response = await client.get("/v1/products/external/pro_plan")

        assert response.status_code == 200
        json = response.json()
        assert json["id"] == str(product.id)
        assert json["external_id"] == "pro_plan"

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_returns_the_current_version(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="pro_plan",
            is_current=False,
        )
        current = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="pro_plan",
        )

        response = await client.get("/v1/products/external/pro_plan")

        assert response.status_code == 200
        assert response.json()["id"] == str(current.id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_product(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization_second: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization_second,
            recurring_interval=None,
            external_id="pro_plan",
        )

        response = await client.get("/v1/products/external/pro_plan")

        assert response.status_code == 404

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_ambiguous_across_organizations(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        user_organization: UserOrganization,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        await save_fixture(
            UserOrganization(user=user, organization=organization_second)
        )
        for org in (organization, organization_second):
            await create_product(
                save_fixture,
                organization=org,
                recurring_interval=None,
                external_id="pro_plan",
            )

        response = await client.get("/v1/products/external/pro_plan")

        assert response.status_code == 409

    @pytest.mark.api_version(V2026_04, V2026_10)
    @pytest.mark.auth
    async def test_not_available_before_2027_01(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="pro_plan",
        )

        response = await client.get("/v1/products/external/pro_plan")

        assert response.status_code == 404


@pytest.mark.anyio
class TestCreateProduct:
    @pytest.mark.auth
    async def test_organization_limit(
        self,
        client: AsyncClient,
        organization: Organization,
        product: Product,
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
    ) -> None:
        organization.products_limit = 1
        product.deleted_at = utc_now()
        await save_fixture(organization)
        await save_fixture(product)
        payload = {
            "organization_id": str(organization.id),
            "name": "Product",
            "recurring_interval": None,
            "prices": [{"amount_type": "free", "price_currency": "usd"}],
        }

        response = await client.post("/v1/products/", json=payload)
        assert response.status_code == 201
        response = await client.patch(
            f"/v1/products/{response.json()['id']}", json={"is_archived": True}
        )
        assert response.status_code == 200

        response = await client.post("/v1/products/", json=payload)
        assert response.status_code == 403
        assert (
            response.json()["detail"]
            == "Organization has reached its limit of 1 products."
        )

    @pytest.mark.api_version(V2026_10, V2027_01)
    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_config_as_code_enabled(
        self,
        client: AsyncClient,
        organization: Organization,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/products/",
            json={
                "name": "Product",
                "organization_id": str(organization.id),
                "prices": [
                    {
                        "amount_type": "fixed",
                        "price_amount": 1000,
                        "price_currency": "usd",
                    }
                ],
            },
        )

        assert response.status_code == 403
        assert response.json()["error"] == "DeclarativeConfigManaged"

    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/products/",
            json={
                "type": "individual",
                "name": "Product",
                "price_amount": 1000,
                "organization_id": str(uuid.uuid4()),
            },
        )

        assert response.status_code == 401

    @pytest.mark.parametrize(
        "payload",
        [
            {"name": "ab"},
            {"name": ""},
            # No price
            {"prices": []},
            # Two prices
            {
                "prices": [
                    {"amount_type": "fixed", "price_amount": 1000},
                    {"amount_type": "fixed", "price_amount": 10000},
                ]
            },
        ],
    )
    @pytest.mark.auth
    async def test_validation(
        self,
        payload: dict[str, Any],
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        session: AsyncSession,
    ) -> None:
        response = await client.post(
            "/v1/products/",
            json={
                "name": "Product",
                "organization_id": str(organization.id),
                "prices": [
                    {
                        "amount_type": "fixed",
                        "price_amount": 1000,
                        "price_currency": "usd",
                    }
                ],
                **payload,
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="agent"),
    )
    @pytest.mark.parametrize(
        "payload",
        [
            pytest.param(
                {
                    "recurring_interval": None,
                    "prices": [
                        {
                            "amount_type": "fixed",
                            "price_amount": 1000,
                            "price_currency": "usd",
                        }
                    ],
                },
                id="One-time fixed",
            ),
            pytest.param(
                {
                    "recurring_interval": None,
                    "prices": [
                        {
                            "amount_type": "custom",
                            "minimum_amount": 1000,
                            "price_currency": "usd",
                        }
                    ],
                },
                id="One-time custom",
            ),
            pytest.param(
                {
                    "recurring_interval": "day",
                    "prices": [
                        {
                            "amount_type": "fixed",
                            "price_amount": 1000,
                            "price_currency": "usd",
                        }
                    ],
                },
                id="Recurring daily fixed",
            ),
            pytest.param(
                {
                    "recurring_interval": "week",
                    "prices": [
                        {
                            "amount_type": "fixed",
                            "price_amount": 1000,
                            "price_currency": "usd",
                        }
                    ],
                },
                id="Recurring weekly fixed",
            ),
            pytest.param(
                {
                    "recurring_interval": "month",
                    "prices": [
                        {
                            "amount_type": "fixed",
                            "price_amount": 1000,
                            "price_currency": "usd",
                        }
                    ],
                },
                id="Recurring monthly fixed",
            ),
            pytest.param(
                {
                    "recurring_interval": "year",
                    "prices": [
                        {
                            "amount_type": "fixed",
                            "price_amount": 1000,
                            "price_currency": "usd",
                        }
                    ],
                },
                id="Recurring yearly fixed",
            ),
            pytest.param(
                {
                    "recurring_interval": "month",
                    "prices": [
                        {
                            "amount_type": "custom",
                            "minimum_amount": 1000,
                            "price_currency": "usd",
                        }
                    ],
                },
                id="Recurring custom",
            ),
            pytest.param(
                {
                    "recurring_interval": "month",
                    "recurring_interval_count": 3,
                    "prices": [
                        {
                            "amount_type": "fixed",
                            "price_amount": 1000,
                            "price_currency": "usd",
                        }
                    ],
                },
                id="Recurring with interval count",
            ),
        ],
    )
    async def test_valid(
        self,
        payload: dict[str, Any],
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/products/",
            json={
                "name": "Product",
                "organization_id": str(organization.id),
                **payload,
            },
        )

        assert response.status_code == 201

    @pytest.mark.auth
    async def test_legacy_free_price_accepted_as_fixed(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # `free` is no longer a distinct price type, but we still accept it on input
        # for backward compatibility and persist it as a fixed price of amount 0.
        response = await client.post(
            "/v1/products/",
            json={
                "name": "Product",
                "organization_id": str(organization.id),
                "recurring_interval": None,
                "prices": [{"amount_type": "free", "price_currency": "usd"}],
            },
        )

        assert response.status_code == 201
        prices = response.json()["prices"]
        assert len(prices) == 1
        assert prices[0]["amount_type"] == "fixed"
        assert prices[0]["price_amount"] == 0

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_seat_based_tiers_2027_01(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        tiers = {
            "type": "graduated",
            "tiers": [
                {"bound": 10, "unit_amount": "1000"},
                {"bound": None, "unit_amount": "800"},
            ],
        }
        response = await client.post(
            "/v1/products/",
            json={
                "name": "Product",
                "organization_id": str(organization.id),
                "recurring_interval": "month",
                "prices": [
                    {
                        "amount_type": "seat_based",
                        "price_currency": "usd",
                        "tiers": tiers,
                        "minimum_units": 2,
                    }
                ],
            },
        )

        assert response.status_code == 201
        price = response.json()["prices"][0]
        assert price["tiers"] == tiers
        assert price["minimum_units"] == 2
        assert price["maximum_units"] is None

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_seat_based_seat_tiers_2027_01(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/products/",
            json={
                "name": "Product",
                "organization_id": str(organization.id),
                "recurring_interval": "month",
                "prices": [
                    {
                        "amount_type": "seat_based",
                        "price_currency": "usd",
                        "seat_tiers": {
                            "tiers": [
                                {
                                    "min_seats": 1,
                                    "max_seats": None,
                                    "price_per_seat": 1000,
                                }
                            ]
                        },
                    }
                ],
            },
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"][-1] == "tiers"

    @pytest.mark.api_version(V2026_04, V2026_10)
    @pytest.mark.auth
    async def test_seat_based_seat_tiers_before_2027_01(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/products/",
            json={
                "name": "Product",
                "organization_id": str(organization.id),
                "recurring_interval": "month",
                "prices": [
                    {
                        "amount_type": "seat_based",
                        "price_currency": "usd",
                        "seat_tiers": {
                            "tiers": [
                                {
                                    "min_seats": 2,
                                    "max_seats": 10,
                                    "price_per_seat": 1000,
                                },
                                {
                                    "min_seats": 11,
                                    "max_seats": None,
                                    "price_per_seat": 800,
                                },
                            ]
                        },
                    }
                ],
            },
        )

        assert response.status_code == 201
        price = response.json()["prices"][0]
        assert price["seat_tiers"]["tiers"] == [
            {"min_seats": 2, "max_seats": 10, "price_per_seat": 1000},
            {"min_seats": 11, "max_seats": None, "price_per_seat": 800},
        ]

    @pytest.mark.api_version(V2026_04, V2026_10)
    @pytest.mark.auth
    async def test_seat_based_tiers_before_2027_01(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/products/",
            json={
                "name": "Product",
                "organization_id": str(organization.id),
                "recurring_interval": "month",
                "prices": [
                    {
                        "amount_type": "seat_based",
                        "price_currency": "usd",
                        "tiers": {
                            "type": "volume",
                            "tiers": [{"bound": None, "unit_amount": "1000"}],
                        },
                    }
                ],
            },
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"][-1] == "seat_tiers"

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_external_id_2027_01(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/products/",
            json={
                "name": "Product",
                "organization_id": str(organization.id),
                "external_id": "ext_1337",
                "prices": [
                    {
                        "amount_type": "fixed",
                        "price_amount": 1000,
                        "price_currency": "usd",
                    }
                ],
            },
        )

        assert response.status_code == 201
        assert response.json()["external_id"] == "ext_1337"

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_trial_payment_setup_required_2027_01(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/products/",
            json={
                "name": "Product",
                "organization_id": str(organization.id),
                "recurring_interval": "month",
                "trial_interval": "day",
                "trial_interval_count": 14,
                "trial_payment_setup_required": False,
                "prices": [
                    {
                        "amount_type": "fixed",
                        "price_amount": 1000,
                        "price_currency": "usd",
                    }
                ],
            },
        )

        assert response.status_code == 201
        assert response.json()["trial_payment_setup_required"] is False


@pytest.mark.anyio
class TestUpdateProduct:
    @pytest.mark.api_version(V2026_10, V2027_01)
    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_config_as_code_enabled(
        self,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/products/{product.id}",
            json={"name": "Updated Name"},
        )

        assert response.status_code == 403
        assert response.json()["error"] == "DeclarativeConfigManaged"

    async def test_anonymous(self, client: AsyncClient, product: Product) -> None:
        response = await client.patch(
            f"/v1/products/{product.id}",
            json={"name": "Updated Name"},
        )

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_existing(self, client: AsyncClient) -> None:
        response = await client.patch(
            f"/v1/products/{uuid.uuid4()}",
            json={"name": "Updated Name"},
        )

        assert response.status_code == 404

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="agent"),
    )
    async def test_cannot_access_other_organization_product(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        product_organization_second: Product,
    ) -> None:
        response = await client.patch(
            f"/v1/products/{product_organization_second.id}",
            json={"name": "Updated Name"},
        )

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/products/{product.id}",
            json={"name": "Updated Name"},
        )

        assert response.status_code == 200

        json = response.json()
        assert json["name"] == "Updated Name"

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_seat_based_tiers_2027_01(
        self,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        tiers = {"type": "volume", "tiers": [{"bound": None, "unit_amount": "1200"}]}
        response = await client.patch(
            f"/v1/products/{product.id}",
            json={
                "prices": [
                    {
                        "amount_type": "seat_based",
                        "price_currency": "usd",
                        "tiers": tiers,
                    }
                ]
            },
        )

        assert response.status_code == 200
        price = response.json()["prices"][0]
        assert price["amount_type"] == "seat_based"
        assert price["tiers"] == tiers

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_trial_payment_setup_required_2027_01(
        self,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/products/{product.id}",
            json={"trial_payment_setup_required": False},
        )

        assert response.status_code == 200
        assert response.json()["trial_payment_setup_required"] is False

        response = await client.patch(
            f"/v1/products/{product.id}",
            json={"trial_payment_setup_required": None},
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == [
            "body",
            "trial_payment_setup_required",
        ]

        response = await client.patch(f"/v1/products/{product.id}", json={})

        assert response.status_code == 200
        assert response.json()["trial_payment_setup_required"] is False

    @pytest.mark.auth
    async def test_existing_price_with_full_schema(
        self,
        client: AsyncClient,
        product_one_time: Product,
        user_organization: UserOrganization,
    ) -> None:
        """
        We should handle the case where we want to keep the existing price, but we pass
        the full schema of it.

        It happens from the frontend where it's cumbersome
        to get rid of the full schema.
        """
        response = await client.patch(
            f"/v1/products/{product_one_time.id}",
            json={
                "prices": [
                    {
                        "id": str(product_one_time.prices[0].id),
                        "price_amount": 2000,
                        "price_currency": "usd",
                        "is_archived": False,
                        "amount_type": "fixed",
                    }
                ]
            },
        )

        assert response.status_code == 200

        json = response.json()
        assert len(json["prices"]) == 1
        price = json["prices"][0]
        assert price["id"] == str(product_one_time.prices[0].id)

        product_price = product_one_time.prices[0]
        assert isinstance(product_price, ProductPriceFixed)
        assert price["price_amount"] == product_price.price_amount

    @pytest.mark.auth
    async def test_invalid_attached_custom_fields(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        custom_field = await create_custom_field(
            save_fixture,
            type=CustomFieldType.text,
            slug="test-field",
            organization=organization,
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            attached_custom_fields=[
                (custom_field, True),
            ],
        )

        response = await client.patch(
            f"/v1/products/{product.id}",
            json={
                "attached_custom_fields": [
                    {
                        "custom_field_id": str(uuid.uuid4()),
                        "required": False,
                    }
                ]
            },
        )

        assert response.status_code == 422

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_invalid_medias_and_attached_custom_fields(
        self,
        client: AsyncClient,
        product: Product,
        organization: Organization,
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
    ) -> None:
        media = ProductMediaFile(
            organization=organization,
            name="cover.jpg",
            path="cover.jpg",
            mime_type="image/jpeg",
            size=1024,
            service=FileServiceTypes.product_media,
            is_enabled=True,
            is_uploaded=True,
        )
        await save_fixture(media)
        response = await client.patch(
            f"/v1/products/{product.id}",
            json={
                "medias": [str(media.id), str(uuid.uuid4())],
                "attached_custom_fields": [
                    {"custom_field_id": str(uuid.uuid4()), "required": False}
                ],
            },
        )

        assert response.status_code == 422
        assert [error["loc"] for error in response.json()["detail"]] == [
            ["body", "medias", 1],
            ["body", "attached_custom_fields", 0],
        ]


@pytest.mark.anyio
class TestUpdateProductBenefits:
    async def test_anonymous(self, client: AsyncClient, product: Product) -> None:
        response = await client.post(
            f"/v1/products/{product.id}/benefits",
            json={"benefits": []},
        )

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_existing(self, client: AsyncClient) -> None:
        response = await client.post(
            f"/v1/products/{uuid.uuid4()}/benefits",
            json={"benefits": []},
        )

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_product(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        product_organization_second: Product,
    ) -> None:
        response = await client.post(
            f"/v1/products/{product_organization_second.id}/benefits",
            json={"benefits": []},
        )

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
        benefit_organization: Benefit,
    ) -> None:
        response = await client.post(
            f"/v1/products/{product.id}/benefits",
            json={"benefits": [str(benefit_organization.id)]},
        )

        assert response.status_code == 200

        json = response.json()
        assert len(json["benefits"]) == 1


@pytest.mark.anyio
class TestDeleteProduct:
    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_config_as_code_enabled(
        self,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.delete(f"/v1/products/{product.id}")

        assert response.status_code == 403
        assert response.json()["error"] == "DeclarativeConfigManaged"

    async def test_anonymous(self, client: AsyncClient, product: Product) -> None:
        response = await client.delete(f"/v1/products/{product.id}")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_existing(self, client: AsyncClient) -> None:
        response = await client.delete(f"/v1/products/{uuid.uuid4()}")

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_product(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        product_organization_second: Product,
    ) -> None:
        response = await client.delete(f"/v1/products/{product_organization_second.id}")

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_not_deletable(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        await create_order(save_fixture, customer=customer, product=product)

        response = await client.get(f"/v1/products/{product.id}")
        assert response.status_code == 200
        assert response.json()["is_deletable"] is False

        response = await client.delete(f"/v1/products/{product.id}")

        assert response.status_code == 409

    @pytest.mark.auth
    async def test_valid(
        self,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(f"/v1/products/{product.id}")
        assert response.status_code == 200
        assert response.json()["is_deletable"] is True

        response = await client.delete(f"/v1/products/{product.id}")

        assert response.status_code == 204

        response = await client.get(f"/v1/products/{product.id}")
        assert response.status_code == 404


@pytest.mark.anyio
class TestNameCheck:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/products/name-check", json={"name": "Casino Night"}
        )

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_flagged_by_word_list(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/products/name-check", json={"name": "Casino Night"}
        )

        assert response.status_code == 200
        assert response.json() == {"category": "gambling", "phrase": "Casino"}

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_organization_token_rejected(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/products/name-check", json={"name": "Casino Night"}
        )

        assert response.status_code == 401


@pytest.mark.anyio
class TestReportFlaggedName:
    COACHING = {
        "name": "Coaching Package",
        "category": "human services",
        "flagged_at": "2026-11-02T14:51:02Z",
    }
    CASINO = {
        "name": "Casino Night",
        "category": "gambling",
        "phrase": "Casino",
        "flagged_at": "2026-11-02T14:51:18Z",
    }

    async def test_anonymous(self, client: AsyncClient, product: Product) -> None:
        response = await client.post(
            f"/v1/products/{product.id}/flagged-name",
            json={"attempts": [self.CASINO]},
        )

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_other_organization_product(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        product_organization_second: Product,
    ) -> None:
        response = await client.post(
            f"/v1/products/{product_organization_second.id}/flagged-name",
            json={"attempts": [self.CASINO]},
        )

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_unknown_category(
        self,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            f"/v1/products/{product.id}/flagged-name",
            json={"attempts": [{**self.CASINO, "category": "not a category"}]},
        )

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_renamed_records_one_signal_with_ordered_attempts(
        self,
        client: AsyncClient,
        session: AsyncSession,
        product: Product,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            f"/v1/products/{product.id}/flagged-name",
            json={"attempts": [self.COACHING, self.CASINO]},
        )

        assert response.status_code == 204
        repository = OrganizationRiskSignalRepository.from_session(session)
        [signal] = await repository.list_flagged_product_names(organization.id)
        assert signal.type == OrganizationRiskSignal.Type.FLAGGED_PRODUCT_NAME_RENAMED
        assert [attempt["name"] for attempt in signal.payload["attempts"]] == [
            "Coaching Package",
            "Casino Night",
        ]
        assert signal.payload["attempts"][0]["flagged_at"] == "2026-11-02T14:51:02Z"
        assert signal.payload["product_name"] == product.name

    @pytest.mark.auth
    async def test_kept_when_any_attempt_is_the_product_name(
        self,
        client: AsyncClient,
        session: AsyncSession,
        product: Product,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            f"/v1/products/{product.id}/flagged-name",
            json={
                "attempts": [
                    {**self.CASINO, "name": product.name.upper()},
                    self.CASINO,
                ]
            },
        )

        assert response.status_code == 204
        repository = OrganizationRiskSignalRepository.from_session(session)
        [signal] = await repository.list_flagged_product_names(organization.id)
        assert signal.type == OrganizationRiskSignal.Type.FLAGGED_PRODUCT_NAME_KEPT

    @pytest.mark.auth
    async def test_rejects_timestamp_that_cannot_convert_to_utc(
        self,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            f"/v1/products/{product.id}/flagged-name",
            json={
                "attempts": [{**self.CASINO, "flagged_at": "0001-01-01T00:00:00+23:59"}]
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_records_one_report_per_product(
        self,
        client: AsyncClient,
        session: AsyncSession,
        product: Product,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        for attempt in (self.COACHING, self.CASINO):
            response = await client.post(
                f"/v1/products/{product.id}/flagged-name",
                json={"attempts": [attempt]},
            )
            assert response.status_code == 204

        repository = OrganizationRiskSignalRepository.from_session(session)
        [signal] = await repository.list_flagged_product_names(organization.id)
        assert signal.payload["attempts"][0]["name"] == "Coaching Package"

    @pytest.mark.auth
    async def test_not_listed_with_general_risk_signals(
        self,
        client: AsyncClient,
        session: AsyncSession,
        product: Product,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await client.post(
            f"/v1/products/{product.id}/flagged-name",
            json={"attempts": [self.CASINO]},
        )

        repository = OrganizationRiskSignalRepository.from_session(session)
        assert await repository.list_by_organization(organization.id) == []


def next_version_payload(product: Product) -> dict[str, Any]:
    return {
        "external_id": product.external_id,
        "name": product.name,
        "organization_id": str(product.organization_id),
        "recurring_interval": product.recurring_interval,
        "prices": [
            {"amount_type": "fixed", "price_amount": 1000, "price_currency": "usd"}
        ],
    }


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
@pytest.mark.auth
@pytest.mark.usefixtures("catalog_versioning_enabled")
class TestCatalogVersioning:
    async def test_create_with_live_external_id_adds_next_version_to_draft(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        text_field = await create_custom_field(
            save_fixture,
            type=CustomFieldType.text,
            slug="company",
            organization=organization,
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
            recurring_interval_count=2,
            meter_interval=SubscriptionRecurringInterval.month,
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
            trial_payment_setup_required=False,
            attached_custom_fields=[(text_field, True)],
            external_id="pro",
        )
        product.user_metadata = {"tier": "pro"}
        product.tax_code = TaxCode.live_online_seminar
        await save_fixture(product)
        benefit = await create_benefit(save_fixture, organization=organization)
        await set_product_benefits(save_fixture, product=product, benefits=[benefit])
        live = (await client.get(f"/v1/products/{product.id}")).json()

        payload = {
            "external_id": "pro",
            "name": "Renamed",
            "organization_id": str(organization.id),
            "recurring_interval": "year",
            "prices": [
                {
                    "amount_type": "fixed",
                    "price_amount": 2000,
                    "price_currency": "usd",
                }
            ],
        }
        response = await client.post(
            "/v1/products/", json={**payload, "meter_interval": None}
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "meter_interval"]

        response = await client.post("/v1/products/", json=payload)

        assert response.status_code == 201
        version = response.json()
        assert version["id"] != live["id"]
        assert version["is_current"] is False
        assert version["name"] == "Renamed"
        assert version["prices"][0]["price_amount"] == 2000
        for field in (
            "description",
            "visibility",
            "metadata",
            "recurring_interval",
            "recurring_interval_count",
            "meter_interval",
            "meter_interval_count",
            "trial_interval",
            "trial_interval_count",
            "trial_payment_setup_required",
        ):
            assert version[field] == live[field], field
        assert [benefit["id"] for benefit in version["benefits"]] == [str(benefit.id)]
        assert [
            (field["custom_field_id"], field["required"])
            for field in version["attached_custom_fields"]
        ] == [(str(text_field.id), True)]
        next_version = await session.get(Product, uuid.UUID(version["id"]))
        assert next_version is not None
        assert next_version.tax_code == product.tax_code

        response = await client.post("/v1/products/", json=payload)

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogDraftVersionExists"
        assert version["id"] in response.json()["detail"]

        response = await client.get(f"/v1/products/{product.id}")
        assert response.json()["name"] == product.name

        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        response = await client.post(f"/v1/catalogs/{draft.id}/publish")

        assert response.status_code == 200
        response = await client.get(f"/v1/products/{version['id']}")
        assert response.json()["is_current"] is True
        response = await client.get(f"/v1/products/{product.id}")
        assert response.json()["is_current"] is False

    async def test_next_version_clears_sent_fields(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        text_field = await create_custom_field(
            save_fixture,
            type=CustomFieldType.text,
            slug="company",
            organization=organization,
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            trial_interval=TrialInterval.day,
            trial_interval_count=7,
            attached_custom_fields=[(text_field, True)],
            external_id="pro",
        )

        response = await client.post(
            "/v1/products/",
            json={
                **next_version_payload(product),
                "description": None,
                "trial_interval": None,
                "attached_custom_fields": [],
            },
        )

        assert response.status_code == 201
        version = response.json()
        assert version["description"] is None
        assert version["trial_interval"] is None
        assert version["trial_interval_count"] is None
        assert version["attached_custom_fields"] == []

    @pytest.mark.parametrize(
        ("change", "field"),
        [
            ({"recurring_interval": "year"}, "recurring_interval"),
            ({"recurring_interval": None}, "recurring_interval"),
            ({"recurring_interval_count": 3}, "recurring_interval_count"),
        ],
    )
    async def test_next_version_cycle_change_rejected(
        self,
        change: dict[str, Any],
        field: str,
        client: AsyncClient,
        save_fixture: SaveFixture,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        product.external_id = "pro"
        await save_fixture(product)

        response = await client.post(
            "/v1/products/", json={**next_version_payload(product), **change}
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"][-1] == field

    async def test_update_live_version_rejected(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        product.external_id = "pro"
        await save_fixture(product)

        response = await client.patch(
            f"/v1/products/{product.id}", json={"name": "Renamed"}
        )

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogVersionNotEditable"

        response = await client.post(
            f"/v1/products/{product.id}/benefits", json={"benefits": []}
        )

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogVersionNotEditable"

        response = await client.post(
            "/v1/products/", json=next_version_payload(product)
        )
        response = await client.post(
            f"/v1/products/{response.json()['id']}/benefits", json={"benefits": []}
        )

        assert response.status_code == 200

    async def test_earlier_version_rejected(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        product.external_id = "pro"
        product.is_current = False
        await save_fixture(product)

        response = await client.patch(
            f"/v1/products/{product.id}", json={"name": "Renamed"}
        )

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogVersionNotEditable"

        response = await client.delete(f"/v1/products/{product.id}")

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogVersionNotEditable"

    async def test_update_without_external_id_rejected(
        self,
        client: AsyncClient,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.patch(
            f"/v1/products/{product.id}", json={"name": "Renamed"}
        )

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogExternalIDRequired"

    async def test_archive_rejected(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        product.external_id = "pro"
        await save_fixture(product)

        response = await client.post(
            "/v1/products/", json=next_version_payload(product)
        )
        response = await client.patch(
            f"/v1/products/{response.json()['id']}", json={"is_archived": True}
        )

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogArchiveNotSupported"

    async def test_draft_version_is_announced_as_created_then_updated(
        self,
        mocker: MockerFixture,
        client: AsyncClient,
        save_fixture: SaveFixture,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        product.external_id = "pro"
        await save_fixture(product)
        send = mocker.spy(webhook_service, "send")

        response = await client.post(
            "/v1/products/", json=next_version_payload(product)
        )
        await client.patch(
            f"/v1/products/{response.json()['id']}", json={"name": "Pro v2"}
        )

        calls = [(call.args[2], call.args[3].name) for call in send.call_args_list]
        assert calls == [
            (WebhookEventType.product_created, product.name),
            (WebhookEventType.product_updated, "Pro v2"),
        ]

    async def test_create_goes_to_draft(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        payload = {
            "name": "Product",
            "organization_id": str(organization.id),
            "prices": [{"amount_type": "free", "price_currency": "usd"}],
        }

        response = await client.post("/v1/products/", json=payload)

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "external_id"]

        response = await client.post(
            "/v1/products/", json={**payload, "external_id": "starter"}
        )

        assert response.status_code == 201
        assert response.json()["is_current"] is False

        response = await client.post(
            "/v1/products/", json={**payload, "external_id": "starter"}
        )

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogDraftVersionExists"

    async def test_delete_removes_from_draft(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        product.external_id = "pro"
        await save_fixture(product)

        response = await client.delete(f"/v1/products/{product.id}")

        assert response.status_code == 204
        response = await client.get(f"/v1/products/{product.id}")
        assert response.json()["is_current"] is True

        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        await client.post(f"/v1/catalogs/{draft.id}/publish")

        response = await client.get(f"/v1/products/{product.id}")
        assert response.status_code == 200
        assert response.json()["is_current"] is False
