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
from polar.models.support_case import (
    SupportCaseParticipant,
    SupportCaseParticipantKind,
)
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
        organization.status_updated_at = utc_now()
        await save_fixture(organization)
        due_by = utc_now() + timedelta(days=1)
        await create_dispute_case(
            save_fixture, organization, customer, product, evidence_due_by=due_by
        )

        response = await backoffice_client.get("/overview")

        assert response.status_code == 200
        assert _count(response.text, "Organizations in review") == 1
        assert _count(response.text, "Disputes due in 3 days") == 1
        assert _count(response.text, "My open cases") == 0
        assert f">{organization.slug}<" in response.text
        assert f'data-tip="{due_by:%a, %b} {due_by.day}: 1"' in response.text
        assert 'data-tip="0–1 days: 1"' in response.text

    async def test_your_cases_lists_my_open_cases_unread_first(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        backoffice_user_session: BackofficeUserSession,
        organization: Organization,
        customer: Customer,
        product: Product,
    ) -> None:
        me = backoffice_user_session.user
        unread = await create_dispute_case(
            save_fixture, organization, customer, product, payment_processor_id="dp_1"
        )
        unread.backoffice_assigned_user = me
        unread.created_at = utc_now() - timedelta(days=2)
        await save_fixture(unread)
        read = await create_dispute_case(
            save_fixture, organization, customer, product, payment_processor_id="dp_2"
        )
        read.backoffice_assigned_user = me
        await save_fixture(read)
        await save_fixture(
            SupportCaseParticipant(
                case=read,
                kind=SupportCaseParticipantKind.platform,
                backoffice_platform_user=me,
                last_read_at=utc_now() + timedelta(minutes=1),
            )
        )
        unassigned = await create_dispute_case(
            save_fixture, organization, customer, product, payment_processor_id="dp_3"
        )

        response = await backoffice_client.get("/overview")

        section = response.text.split("Your cases")[1].split("<h2")[0]
        assert section.index(str(unread.id)) < section.index(str(read.id))
        assert str(unassigned.id) not in section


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
