import pytest
from httpx2 import AsyncClient

from polar.config import settings


@pytest.mark.anyio
class TestProfile:
    async def test_valid(
        self, monkeypatch: pytest.MonkeyPatch, client: AsyncClient
    ) -> None:
        monkeypatch.setattr(settings, "STRIPE_BUSINESS_PROFILE_ID", "profile_123")

        response = await client.get("/.well-known/ucp")

        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "public, max-age=3600"

        ucp = response.json()["ucp"]
        assert ucp["version"] == "2026-08-25"
        assert ucp["services"] == {}
        assert "capabilities" not in ucp
        (handler,) = ucp["payment_handlers"]["com.stripe.payments"]
        assert handler["config"] == {
            "environment": "testmode",
            "business_profile": "profile_123",
        }

    async def test_unset_profile(self, client: AsyncClient) -> None:
        response = await client.get("/.well-known/ucp")

        assert response.status_code == 200
        assert response.json()["ucp"]["payment_handlers"] == {}
