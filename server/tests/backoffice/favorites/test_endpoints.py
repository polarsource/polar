from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import httpx2
import pytest

from polar.backoffice.app import app as backoffice_app
from polar.backoffice.dependencies import get_admin
from polar.models import BackofficeUser, BackofficeUserSession, Organization
from polar.models.support_case import (
    SupportCaseParticipant,
    SupportCaseParticipantKind,
)
from polar.postgres import AsyncSession, get_db_read_session, get_db_session
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_appeal_case


@pytest.fixture
async def backoffice_client(
    session: AsyncSession, backoffice_user_session: BackofficeUserSession
) -> AsyncGenerator[httpx2.AsyncClient]:
    backoffice_app.dependency_overrides[get_db_read_session] = lambda: session
    backoffice_app.dependency_overrides[get_db_session] = lambda: session
    backoffice_app.dependency_overrides[get_admin] = lambda: backoffice_user_session
    try:
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=backoffice_app),
            base_url="http://test",
        ) as client:
            yield client
    finally:
        backoffice_app.dependency_overrides.pop(get_db_read_session, None)
        backoffice_app.dependency_overrides.pop(get_db_session, None)
        backoffice_app.dependency_overrides.pop(get_admin, None)


PATH = "/backoffice/support-cases/abc?tab=messages"


@pytest.mark.anyio
class TestFavorites:
    async def test_toggle_adds_and_removes(
        self, backoffice_client: httpx2.AsyncClient
    ) -> None:
        data = {"path": PATH, "title": "Acme Inc. · Cases"}

        response = await backoffice_client.post("/favorites/toggle", data=data)

        assert 'aria-pressed="true"' in response.text
        assert 'fill="currentColor"' in response.text
        assert 'id="favorites"' in response.text
        assert 'hx-swap-oob="true"' in response.text
        sidebar = await backoffice_client.get("/favorites/")
        assert f'href="{PATH}"' in sidebar.text.replace("&amp;", "&")
        assert '>Acme Inc.<span class="text-base-content/50"> · Cases</span>' in (
            sidebar.text
        )

        response = await backoffice_client.post("/favorites/toggle", data=data)

        assert 'aria-pressed="false"' in response.text
        sidebar = await backoffice_client.get("/favorites/")
        assert "Acme Inc. · Cases" not in sidebar.text

    async def test_star_reflects_saved_state(
        self, backoffice_client: httpx2.AsyncClient
    ) -> None:
        params = {"path": PATH, "title": "Acme Inc. · Cases"}
        star = await backoffice_client.get("/favorites/star", params=params)
        assert 'aria-pressed="false"' in star.text

        await backoffice_client.post("/favorites/toggle", data=params)

        star = await backoffice_client.get("/favorites/star", params=params)
        assert 'aria-pressed="true"' in star.text

    async def test_remove_rerenders_list_and_clears_star_on_that_page(
        self, backoffice_client: httpx2.AsyncClient
    ) -> None:
        for path, title in (
            (PATH, "Acme Inc. · Cases"),
            ("/backoffice/orders", "Orders"),
        ):
            await backoffice_client.post(
                "/favorites/toggle", data={"path": path, "title": title}
            )

        response = await backoffice_client.delete(
            "/favorites/",
            params={"path": PATH},
            headers={"HX-Current-URL": f"http://test{PATH}"},
        )

        assert response.status_code == 200
        assert "Orders" in response.text
        assert f'href="{PATH}"' not in response.text.replace("&amp;", "&")
        assert 'id="favorite-star"' in response.text
        assert 'aria-pressed="false"' in response.text

    async def test_icon_comes_from_the_matching_navigation_item(
        self, backoffice_client: httpx2.AsyncClient
    ) -> None:
        for path, title in (("/orders/123", "Order"), ("/unknown", "Somewhere")):
            await backoffice_client.post(
                "/favorites/toggle", data={"path": path, "title": title}
            )

        sidebar = await backoffice_client.get("/favorites/")

        items = {
            title: item
            for item in sidebar.text.split("<li")
            for title in ("Order", "Somewhere")
            if f">{title}</span>" in item
        }
        assert "icon-receipt" in items["Order"]
        assert "icon-star" in items["Somewhere"]

    @pytest.mark.parametrize(
        "path",
        [
            "https://evil.example",
            "//evil.example",
            "javascript:alert(1)",
            "/\\evil.example",
            "/\t/evil.example",
        ],
    )
    async def test_rejects_paths_outside_the_backoffice(
        self, backoffice_client: httpx2.AsyncClient, path: str
    ) -> None:
        response = await backoffice_client.post(
            "/favorites/toggle", data={"path": path, "title": "x"}
        )

        assert response.status_code == 400

    @pytest.mark.parametrize("query", ["", "?return_to=/backoffice/organizations/"])
    async def test_marks_cases_with_unread_activity(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        backoffice_user: BackofficeUser,
        query: str,
    ) -> None:
        case = await create_appeal_case(save_fixture, organization)
        path = (
            backoffice_app.url_path_for("support_cases:detail", case_id=str(case.id))
            + query
        )
        await backoffice_client.post(
            "/favorites/toggle", data={"path": path, "title": "Acme Inc. · Cases"}
        )

        unread = await backoffice_client.get("/favorites/")

        await save_fixture(
            SupportCaseParticipant(
                case=case,
                kind=SupportCaseParticipantKind.platform,
                backoffice_platform_user=backoffice_user,
                last_read_at=datetime.now(UTC) + timedelta(minutes=1),
            )
        )
        read = await backoffice_client.get("/favorites/")

        assert 'title="Unread"' in unread.text
        assert 'title="Unread"' not in read.text
