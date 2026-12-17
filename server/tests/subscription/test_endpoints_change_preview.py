import uuid
from datetime import UTC, datetime

import pytest
import time_machine
from httpx2 import AsyncClient
from sqlalchemy import func, select

from polar.enums import SubscriptionRecurringInterval
from polar.kit.trial import TrialInterval
from polar.models import (
    BillingEntry,
    Customer,
    Organization,
    Product,
    Subscription,
    UserOrganization,
)
from polar.models.discount import DiscountDuration, DiscountType
from polar.postgres import AsyncSession
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_canceled_subscription,
    create_discount,
    create_product,
    create_product_unit_based,
    create_subscription_with_units,
    create_trialing_subscription,
)


@pytest.mark.anyio
class TestPreviewChange:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post(
            f"/v1/subscriptions/{uuid.uuid4()}/change-preview",
            json={"product_id": str(uuid.uuid4())},
        )

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_found(self, client: AsyncClient) -> None:
        response = await client.post(
            f"/v1/subscriptions/{uuid.uuid4()}/change-preview",
            json={"product_id": str(uuid.uuid4())},
        )

        assert response.status_code == 404

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_product_change(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=product.recurring_interval,
            prices=[(5000, "usd")],
        )

        response = await client.post(
            f"/v1/subscriptions/{subscription.id}/change-preview",
            json={
                "product_id": str(new_product.id),
                "proration_behavior": "prorate",
            },
        )

        assert response.status_code == 200
        json = response.json()
        assert len(json["prorations"]) == 2
        assert json["total_amount"] == json["proration_amount"]

    @pytest.mark.auth
    async def test_canceled_subscription_is_forbidden(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_canceled_subscription(
            save_fixture, product=product, customer=customer
        )
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=product.recurring_interval,
            prices=[(5000, "usd")],
        )

        response = await client.post(
            f"/v1/subscriptions/{subscription.id}/change-preview",
            json={"product_id": str(new_product.id)},
        )

        assert response.status_code == 403

    @pytest.mark.auth
    async def test_seats_change_on_non_seat_subscription(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        response = await client.post(
            f"/v1/subscriptions/{subscription.id}/change-preview",
            json={"seats": 5},
        )

        assert response.status_code == 422
        error = response.json()
        assert error["error"] == "NotASeatBasedSubscription"
        assert error["detail"][0]["loc"] == ["body", "seats"]
        assert error["detail"][0]["input"] == 5

    @pytest.mark.auth
    async def test_rejects_both_product_and_seats(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        response = await client.post(
            f"/v1/subscriptions/{subscription.id}/change-preview",
            json={"product_id": str(product.id), "seats": 5},
        )

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_nothing_is_persisted(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription_id = subscription.id
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=product.recurring_interval,
            prices=[(5000, "usd")],
        )

        response = await client.post(
            f"/v1/subscriptions/{subscription.id}/change-preview",
            json={"product_id": str(new_product.id), "proration_behavior": "prorate"},
        )

        assert response.status_code == 200

        assert (
            await session.scalar(
                select(Subscription.product_id).where(
                    Subscription.id == subscription_id
                )
            )
            == product.id
        )
        assert await session.scalar(select(func.count()).select_from(BillingEntry)) == 0

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("trialing", "expected_proration_behavior"),
        [(False, "invoice"), (True, "prorate")],
    )
    async def test_prorate_interval_change_reported_behavior(
        self,
        trialing: bool,
        expected_proration_behavior: str,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        create = (
            create_trialing_subscription if trialing else create_active_subscription
        )
        subscription = await create(save_fixture, product=product, customer=customer)
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.year,
            prices=[(50000, "usd")],
            trial_interval=TrialInterval.month,
            trial_interval_count=3,
        )

        response = await client.post(
            f"/v1/subscriptions/{subscription.id}/change-preview",
            json={"product_id": str(new_product.id), "proration_behavior": "prorate"},
        )

        assert response.status_code == 200
        assert response.json()["proration_behavior"] == expected_proration_behavior

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("trial_interval_count", "expected_total"), [(None, 5000), (3, 0)]
    )
    async def test_trial_change(
        self,
        trial_interval_count: int | None,
        expected_total: int,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(5000, "usd")],
            trial_interval=TrialInterval.month if trial_interval_count else None,
            trial_interval_count=trial_interval_count,
        )

        response = await client.post(
            f"/v1/subscriptions/{subscription.id}/change-preview",
            json={"product_id": str(new_product.id), "proration_behavior": "prorate"},
        )

        assert response.status_code == 200
        json = response.json()
        assert json["prorations"] == []
        assert json["total_amount"] == expected_total

    @pytest.mark.auth
    async def test_discount_not_applicable_to_new_product(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(5000, "usd")],
        )
        discount = await create_discount(
            save_fixture,
            type=DiscountType.percentage,
            basis_points=10000,
            duration=DiscountDuration.forever,
            organization=organization,
            products=[product],
        )

        response = await client.post(
            f"/v1/subscriptions/{subscription.id}/change-preview",
            json={
                "product_id": str(new_product.id),
                "proration_behavior": "prorate",
                "discount_id": str(discount.id),
            },
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "discount_id"]

    @pytest.mark.auth
    async def test_unit_increase_at_half_period_charges_the_delta(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
    ) -> None:
        unit_product = await create_product_unit_based(
            save_fixture, organization=organization, price_per_unit=1000
        )

        with time_machine.travel(datetime(2025, 1, 16, 12, tzinfo=UTC), tick=False):
            subscription = await create_subscription_with_units(
                save_fixture,
                product=unit_product,
                customer=customer,
                units=10,
                current_period_start=datetime(2025, 1, 1, tzinfo=UTC),
                current_period_end=datetime(2025, 2, 1, tzinfo=UTC),
            )

            response = await client.post(
                f"/v1/subscriptions/{subscription.id}/change-preview",
                json={"units": 12, "proration_behavior": "prorate"},
            )

        assert response.status_code == 200
        json = response.json()
        # Half a cycle of two extra units at 1000 each.
        assert json["proration_amount"] == 1000
        assert json["total_amount"] == 1000
