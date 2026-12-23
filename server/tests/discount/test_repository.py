import pytest

from polar.discount.repository import DiscountRedemptionRepository
from polar.models import Customer, Discount, DiscountRedemption, Organization, Product
from polar.models.order import OrderStatus
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_checkout,
    create_discount_redemption,
    create_order,
    create_payment,
    create_subscription,
)


@pytest.mark.anyio
class TestCountRedemptionsByCustomer:
    async def test_counts_each_redemption_once_across_matching_payments(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        discount_fixed_once: Discount,
    ) -> None:
        for payment_count in (2, 1):
            checkout = await create_checkout(save_fixture, products=[product])
            await create_discount_redemption(
                save_fixture, discount=discount_fixed_once, checkout=checkout
            )
            for _ in range(payment_count):
                await create_payment(
                    save_fixture,
                    organization,
                    checkout=checkout,
                    method_metadata={"fingerprint": "same-card"},
                )

        repository = DiscountRedemptionRepository.from_session(session)
        count = await repository.count_redemptions_by_customer(
            discount_fixed_once.id,
            exclude_checkout_id=None,
            payment_method_fingerprint="same-card",
        )
        assert count == 2

    @pytest.mark.parametrize(
        ("status", "expected"), [(OrderStatus.pending, 1), (OrderStatus.refunded, 0)]
    )
    async def test_order_redemption_ignores_other_subscription_cycles(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
        discount_fixed_once: Discount,
        status: OrderStatus,
        expected: int,
    ) -> None:
        subscription = await create_subscription(
            save_fixture, customer=customer, product=product
        )
        await create_order(
            save_fixture,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.paid,
        )
        order = await create_order(
            save_fixture, customer=customer, subscription=subscription, status=status
        )
        await save_fixture(
            DiscountRedemption(
                discount=discount_fixed_once, subscription=subscription, order=order
            )
        )

        repository = DiscountRedemptionRepository.from_session(session)
        count = await repository.count_redemptions_by_customer(
            discount_fixed_once.id, exclude_checkout_id=None, customer_id=customer.id
        )
        assert count == expected
