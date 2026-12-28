from collections.abc import AsyncGenerator

import httpx2
import pytest

from polar.backoffice.app import app as backoffice_app
from polar.backoffice.dependencies import get_admin
from polar.models import BackofficeUserSession
from polar.postgres import AsyncSession, get_db_session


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


PATH = "/backoffice/support-cases/abc?tab=messages"


@pytest.mark.anyio
class TestFavorites:
    async def test_set_adds_and_removes(
        self, backoffice_client: httpx2.AsyncClient
    ) -> None:
        data = {"path": PATH, "title": "Acme Inc. · Cases"}

        response = await backoffice_client.post(
            "/favorites/set", data={**data, "favorite": "true"}
        )

        assert 'aria-pressed="true"' in response.text
        assert 'fill="currentColor"' in response.text
        assert 'id="favorites"' in response.text
        assert 'hx-swap-oob="true"' in response.text
        sidebar = await backoffice_client.get("/favorites/")
        assert f'href="{PATH}"' in sidebar.text.replace("&amp;", "&")
        assert ">Acme Inc.</span>" in sidebar.text
        assert (
            '<span class="truncate text-base-content/50">\u00a0·\u00a0Cases</span>'
            in (sidebar.text)
        )

        response = await backoffice_client.post(
            "/favorites/set", data={**data, "favorite": "false"}
        )

        assert 'aria-pressed="false"' in response.text
        sidebar = await backoffice_client.get("/favorites/")
        assert "Acme Inc. · Cases" not in sidebar.text

    async def test_saving_twice_keeps_it_saved(
        self, backoffice_client: httpx2.AsyncClient
    ) -> None:
        data = {"path": PATH, "title": "Acme Inc. · Cases", "favorite": "true"}

        await backoffice_client.post("/favorites/set", data=data)
        response = await backoffice_client.post("/favorites/set", data=data)

        assert 'aria-pressed="true"' in response.text
        assert f'href="{PATH}"' in response.text.replace("&amp;", "&")

    async def test_star_reflects_saved_state(
        self, backoffice_client: httpx2.AsyncClient
    ) -> None:
        params = {"path": PATH, "title": "Acme Inc. · Cases"}
        star = await backoffice_client.get("/favorites/star", params=params)
        assert 'aria-pressed="false"' in star.text

        await backoffice_client.post(
            "/favorites/set", data={**params, "favorite": "true"}
        )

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
                "/favorites/set",
                data={"path": path, "title": title, "favorite": "true"},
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
        for path, title in (
            ("/orders/123", "Order"),
            ("/support-cases/123", "Acme · Disputes"),
            ("/support-cases/456", "Globex · Appeals"),
            ("/unknown", "Somewhere"),
        ):
            await backoffice_client.post(
                "/favorites/set",
                data={"path": path, "title": title, "favorite": "true"},
            )

        sidebar = await backoffice_client.get("/favorites/")

        items = {
            title: item
            for item in sidebar.text.split("<li")
            for title in ("Order", "Acme", "Globex", "Somewhere")
            if f">{title}</span>" in item
        }
        assert "icon-receipt" in items["Order"]
        assert "icon-shield-alert" in items["Acme"]
        assert "icon-scale" in items["Globex"]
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
            "/favorites/set", data={"path": path, "title": "x", "favorite": "true"}
        )

        assert response.status_code == 400
