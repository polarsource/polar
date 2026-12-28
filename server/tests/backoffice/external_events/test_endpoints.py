from collections.abc import AsyncGenerator

import httpx2
import pytest

from polar.backoffice.app import app as backoffice_app
from polar.backoffice.dependencies import get_admin
from polar.models.backoffice_user_session import BackofficeUserSession
from polar.models.external_event import StripeEvent
from polar.postgres import AsyncSession, get_db_session
from tests.fixtures.database import SaveFixture


@pytest.fixture
async def backoffice_client(
    session: AsyncSession, backoffice_user_session: BackofficeUserSession
) -> AsyncGenerator[httpx2.AsyncClient]:
    backoffice_app.dependency_overrides[get_db_session] = lambda: session
    backoffice_app.dependency_overrides[get_admin] = lambda: backoffice_user_session
    try:
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=backoffice_app),
            base_url="http://test",
        ) as client:
            yield client
    finally:
        backoffice_app.dependency_overrides.pop(get_db_session, None)
        backoffice_app.dependency_overrides.pop(get_admin, None)


@pytest.mark.anyio
class TestIgnore:
    async def test_reloads_filtered_table(
        self, backoffice_client: httpx2.AsyncClient, save_fixture: SaveFixture
    ) -> None:
        event = StripeEvent(
            task_name="stripe.webhook.test", external_id="evt_ignored", data={}
        )
        await save_fixture(event)
        list_url = "/external-events/?query=&handled=false"

        response = await backoffice_client.get(list_url)
        assert "evt_ignored" in response.text
        assert 'hx-trigger="external-event-ignored from:body"' in response.text

        response = await backoffice_client.post(f"/external-events/{event.id}/ignore")
        assert response.status_code == 200
        assert response.headers["HX-Trigger"] == "external-event-ignored"
        assert "Event has been ignored." in response.text

        response = await backoffice_client.get(list_url)
        assert "evt_ignored" not in response.text
