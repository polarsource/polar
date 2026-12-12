from collections.abc import AsyncGenerator
from datetime import date, timedelta

import httpx2
import pytest
from pytest_mock import MockerFixture

from polar.backoffice.app import app as backoffice_app
from polar.backoffice.dependencies import get_admin
from polar.backoffice.home.bufo import Bufo, get_daily_bufo
from polar.kit.utils import utc_now
from polar.models import BackofficeUserSession, Customer, Organization, Product
from polar.models.organization import OrganizationStatus
from polar.postgres import AsyncSession, get_db_read_session
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_dispute_case


@pytest.fixture
async def backoffice_client(
    session: AsyncSession, backoffice_user_session: BackofficeUserSession
) -> AsyncGenerator[httpx2.AsyncClient]:
    backoffice_app.dependency_overrides[get_db_read_session] = lambda: session
    backoffice_app.dependency_overrides[get_admin] = lambda: backoffice_user_session
    try:
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=backoffice_app),
            base_url="http://test",
        ) as client:
            yield client
    finally:
        backoffice_app.dependency_overrides.pop(get_db_read_session, None)
        backoffice_app.dependency_overrides.pop(get_admin, None)


def _count(html: str, label: str) -> int:
    return int(
        html.split(f">{label}</span>")[0].rsplit("</span>", 1)[0].rsplit(">", 1)[1]
    )


@pytest.mark.anyio
class TestHome:
    async def test_stats_count_the_lists_they_link_to(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        organization.status = OrganizationStatus.REVIEW
        organization.status_updated_at = utc_now() - timedelta(days=4)
        await save_fixture(organization)
        due_by = utc_now() + timedelta(days=1)
        await create_dispute_case(
            save_fixture, organization, customer, product, evidence_due_by=due_by
        )

        response = await backoffice_client.get("/overview")

        assert response.status_code == 200
        assert _count(response.text, "of 1 reviews waiting 3+ days") == 1
        assert _count(response.text, "of 0 appeals waiting 2+ days") == 0
        assert _count(response.text, "of 1 disputes due within 3 days") == 1
        assert f">{organization.slug}<" in response.text
        assert f'data-tip="{due_by:%a, %b} {due_by.day}: 1"' in response.text
        assert f"due={due_by.date().isoformat()}" in response.text
        assert 'data-tip="3–7 days: 1"' in response.text
        assert "days_in_status=3-7" in response.text
        assert "days_in_status=0-2" not in response.text


@pytest.mark.anyio
class TestGetDailyBufo:
    async def test_picks_one_image_per_day_and_inlines_it(
        self, mocker: MockerFixture
    ) -> None:
        def handler(request: httpx2.Request) -> httpx2.Response:
            if request.url.path.endswith("/bufo-data.json"):
                return httpx2.Response(
                    200,
                    json={
                        "bufos": [
                            {"id": "bufo-a", "fileType": "svg"},
                            {"id": "bufo's-b", "fileType": "png"},
                        ]
                    },
                )
            assert request.url.raw_path.endswith(b"/bufos/bufo%27s-b.png")
            return httpx2.Response(200, content=b"png")

        mocker.patch(
            "polar.backoffice.home.bufo.SSRFSafeTransport",
            return_value=httpx2.MockTransport(handler),
        )

        bufo = await get_daily_bufo(date(2026, 12, 10))

        assert bufo == Bufo(name="Bufo's B", image="data:image/png;base64,cG5n")
