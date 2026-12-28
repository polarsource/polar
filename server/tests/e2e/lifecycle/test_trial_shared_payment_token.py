"""
E2E: Lifecycle — a trial confirmed with a shared payment token.

The token is not charged at confirmation. The scheduler charges it for the
first time when the trial ends, off-session, and the subscription turns active.
"""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
import time_machine
from httpx2 import AsyncClient

from polar.enums import SubscriptionRecurringInterval
from polar.kit.trial import TrialInterval
from polar.models import Organization, Product
from tests.e2e.infra import DrainFn, SchedulerSimulator, StripeSimulator
from tests.e2e.purchase.conftest import BILLING_ADDRESS, BUYER_EMAIL, BUYER_NAME
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_product

TRIAL_START = datetime(2026, 4, 8, 12, 0, 0, tzinfo=UTC)
TRIAL_END = datetime(2026, 4, 15, 12, 0, 0, tzinfo=UTC)
PRICE_AMOUNT = 2900
TOKEN_ID = "spt_e2e_trial"


@pytest.fixture
async def trial_product(
    save_fixture: SaveFixture, organization: Organization
) -> Product:
    return await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        trial_interval=TrialInterval.week,
        trial_interval_count=1,
        prices=[(PRICE_AMOUNT, "usd")],
        is_tax_applicable=False,
    )


@pytest.mark.anyio
class TestTrialSharedPaymentToken:
    @pytest.mark.auth
    async def test_token_is_charged_when_the_trial_ends(
        self,
        client: AsyncClient,
        stripe_sim: StripeSimulator,
        drain: DrainFn,
        scheduler_sim: SchedulerSimulator,
        trial_product: Product,
    ) -> None:
        stripe_sim.expect_setup(
            customer_name=BUYER_NAME,
            customer_email=BUYER_EMAIL,
            billing_address=BILLING_ADDRESS,
        )
        stripe_sim.mock.get_shared_payment_granted_token.return_value = {
            "id": TOKEN_ID,
            "deactivated_at": None,
            "usage_limits": {
                "currency": "usd",
                "max_amount": PRICE_AMOUNT,
                "expires_at": None,
                "recurring": {"interval": "month", "interval_count": 1},
            },
        }
        create_from_token = (
            stripe_sim.mock.create_payment_intent_from_shared_payment_token
        )
        create_from_token.return_value = SimpleNamespace(
            id="pi_e2e_trial",
            client_secret="pi_e2e_trial_secret",
            status="succeeded",
            payment_method=None,
        )

        with time_machine.travel(TRIAL_START, tick=False):
            response = await client.post(
                "/v1/checkouts/", json={"products": [str(trial_product.id)]}
            )
            assert response.status_code == 201, response.text
            await drain()

            response = await client.post(
                f"/v1/checkouts/client/{response.json()['client_secret']}/confirm",
                headers={"Polar-Version": "2027-01"},
                json={
                    "shared_payment_token_id": TOKEN_ID,
                    "customer_name": BUYER_NAME,
                    "customer_email": BUYER_EMAIL,
                    "customer_billing_address": BILLING_ADDRESS,
                },
            )
            assert response.status_code == 200, response.text
            await drain()

            response = await client.get("/v1/subscriptions/")
            assert response.status_code == 200, response.text
            (subscription,) = response.json()["items"]
            assert subscription["status"] == "trialing"

        stripe_sim.mock.create_setup_intent.assert_not_called()
        create_from_token.assert_not_called()

        with time_machine.travel(TRIAL_END, tick=False):
            assert await scheduler_sim.get_due_count() == 1
            await scheduler_sim.trigger_due_cycles(drain)

            response = await client.get(f"/v1/subscriptions/{subscription['id']}")
            assert response.json()["status"] == "active"

        create_from_token.assert_awaited_once()
        assert create_from_token.call_args.args == (TOKEN_ID,)
        params = create_from_token.call_args.kwargs
        assert params["amount"] == PRICE_AMOUNT
        assert params["off_session"] is True
