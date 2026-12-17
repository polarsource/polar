from datetime import timedelta

import pytest

from polar.checkout.payment_plan import (
    CreatePaymentIntent,
    CreatePaymentIntentFromSharedPaymentToken,
    CreateSetupIntent,
    plan_payment,
)
from polar.checkout.schemas import (
    CheckoutConfirmSharedPaymentToken,
    CheckoutConfirmStripe,
)
from polar.integrations.stripe.service import STRIPE_METADATA_SHARED_PAYMENT_TOKEN
from polar.kit.address import Address
from polar.kit.utils import utc_now
from polar.models import Checkout, Organization, Product
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_checkout

STRIPE_CUSTOMER_ID = "cus_123"


def confirm_stripe() -> CheckoutConfirmStripe:
    return CheckoutConfirmStripe.model_validate({"confirmation_token_id": "ctoken_123"})


def confirm_shared_payment_token() -> CheckoutConfirmSharedPaymentToken:
    return CheckoutConfirmSharedPaymentToken.model_validate(
        {"shared_payment_token_id": "spt_123"}
    )


async def checkout_for(save_fixture: SaveFixture, product: Product) -> Checkout:
    checkout = await create_checkout(save_fixture, products=[product])
    checkout.customer_billing_address = Address.model_validate({"country": "FR"})
    return checkout


@pytest.mark.anyio
class TestPlanPayment:
    async def test_free_checkout_needs_no_intent(
        self, save_fixture: SaveFixture, product_one_time_free_price: Product
    ) -> None:
        checkout = await checkout_for(save_fixture, product_one_time_free_price)

        assert plan_payment(checkout, confirm_stripe(), STRIPE_CUSTOMER_ID) is None

    async def test_one_time_payment(
        self, save_fixture: SaveFixture, product_one_time: Product
    ) -> None:
        checkout = await checkout_for(save_fixture, product_one_time)

        plan = plan_payment(checkout, confirm_stripe(), STRIPE_CUSTOMER_ID)

        assert isinstance(plan, CreatePaymentIntent)
        assert plan.params["amount"] == checkout.total_amount
        assert plan.params["customer"] == STRIPE_CUSTOMER_ID
        assert plan.params["confirmation_token"] == "ctoken_123"
        assert plan.params["metadata"]["tax_country"] == "FR"
        assert "setup_future_usage" not in plan.params

    async def test_recurring_payment_saves_payment_method(
        self, save_fixture: SaveFixture, product: Product
    ) -> None:
        checkout = await checkout_for(save_fixture, product)

        plan = plan_payment(checkout, confirm_stripe(), STRIPE_CUSTOMER_ID)

        assert isinstance(plan, CreatePaymentIntent)
        assert plan.params["setup_future_usage"] == "off_session"

    async def test_payment_method_options(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        product_one_time: Product,
    ) -> None:
        organization.checkout_settings = {
            **organization.checkout_settings,
            "require_3ds": True,
        }
        checkout = await checkout_for(save_fixture, product_one_time)
        checkout.payment_method_type = "wechat_pay"

        plan = plan_payment(checkout, confirm_stripe(), STRIPE_CUSTOMER_ID)

        assert isinstance(plan, CreatePaymentIntent)
        assert plan.params["payment_method_options"] == {
            "card": {"request_three_d_secure": "any"},
            "wechat_pay": {"client": "web"},
        }

    async def test_shared_payment_token_on_recurring_product(
        self, save_fixture: SaveFixture, product: Product
    ) -> None:
        checkout = await checkout_for(save_fixture, product)

        plan = plan_payment(
            checkout, confirm_shared_payment_token(), STRIPE_CUSTOMER_ID
        )

        assert isinstance(plan, CreatePaymentIntentFromSharedPaymentToken)
        assert plan.shared_payment_token_id == "spt_123"
        assert plan.params["automatic_payment_methods"] == {"enabled": True}
        assert (
            plan.params["metadata"][STRIPE_METADATA_SHARED_PAYMENT_TOKEN] == "spt_123"
        )
        assert "setup_future_usage" not in plan.params
        assert "confirmation_token" not in plan.params

    async def test_trial_sets_up_payment_method(
        self, save_fixture: SaveFixture, product: Product
    ) -> None:
        checkout = await checkout_for(save_fixture, product)
        checkout.trial_end = utc_now() + timedelta(days=7)

        plan = plan_payment(checkout, confirm_stripe(), STRIPE_CUSTOMER_ID)

        assert isinstance(plan, CreateSetupIntent)
        assert plan.params["confirmation_token"] == "ctoken_123"
        assert plan.params["customer"] == STRIPE_CUSTOMER_ID
