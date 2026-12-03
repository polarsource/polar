from unittest.mock import MagicMock

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.exceptions import NotPermitted


def _payload(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "first_name": "Jane",
        "last_name": "Doe",
        "email": "jane@acme.test",
        "company": "Acme",
        "website": "acme.test",
        "monthly_volume": "50k_250k",
        "current_billing_platform": "stripe",
        "polar_organization_slug": None,
        "message": "We'd like to move our subscriptions over to Polar.",
        "turnstile_token": "turnstile-token",
    }
    base.update(overrides)
    return base


@pytest.fixture
def verify_turnstile(mocker: MockerFixture) -> MagicMock:
    return mocker.patch("polar.contact.service.verify_turnstile", autospec=True)


@pytest.fixture
def enqueue_job(mocker: MockerFixture) -> MagicMock:
    return mocker.patch("polar.contact.service.enqueue_job")


@pytest.mark.anyio
class TestSubmitSales:
    async def test_anonymous_enqueues_thread_creation(
        self,
        client: AsyncClient,
        verify_turnstile: MagicMock,
        enqueue_job: MagicMock,
    ) -> None:
        response = await client.post("/v1/contact/sales", json=_payload())

        assert response.status_code == 202
        assert verify_turnstile.call_args.args[0] == "turnstile-token"
        enqueue_job.assert_called_once()
        actor, sales_contact = enqueue_job.call_args.args
        assert actor == "contact.create_sales_thread"
        assert sales_contact["company"] == "Acme"
        assert sales_contact["monthly_volume"] == "50k_250k"
        assert "turnstile_token" not in sales_contact

    async def test_turnstile_failed(
        self,
        client: AsyncClient,
        verify_turnstile: MagicMock,
        enqueue_job: MagicMock,
    ) -> None:
        verify_turnstile.side_effect = NotPermitted("Turnstile verification failed")

        response = await client.post("/v1/contact/sales", json=_payload())

        assert response.status_code == 403
        enqueue_job.assert_not_called()

    @pytest.mark.parametrize("monthly_volume", ["under_10k", "not_selling", ""])
    async def test_rejects_non_qualifying_volume(
        self,
        client: AsyncClient,
        verify_turnstile: MagicMock,
        enqueue_job: MagicMock,
        monthly_volume: str,
    ) -> None:
        response = await client.post(
            "/v1/contact/sales", json=_payload(monthly_volume=monthly_volume)
        )

        assert response.status_code == 422
        verify_turnstile.assert_not_called()
        enqueue_job.assert_not_called()
