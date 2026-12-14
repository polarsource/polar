import uuid
from collections.abc import AsyncGenerator

import httpx2
import pytest

from polar.backoffice.app import app as backoffice_app
from polar.backoffice.dependencies import get_admin
from polar.models import BackofficeUserSession, Organization, Product, User
from polar.models.organization import OrganizationStatus
from polar.postgres import AsyncSession, get_db_read_session
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_customer, create_order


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


@pytest.mark.anyio
class TestSearch:
    async def test_id_finds_the_record_it_belongs_to(
        self,
        save_fixture: SaveFixture,
        backoffice_client: httpx2.AsyncClient,
        organization: Organization,
        user: User,
    ) -> None:
        organization.status = OrganizationStatus.BLOCKED
        await save_fixture(organization)

        response = await backoffice_client.get(
            "/command-palette/search", params={"q": str(organization.id)}
        )
        assert f'href="http://test/organizations/{organization.id}"' in response.text
        assert response.text.count("menuitem") == 1

        response = await backoffice_client.get(
            "/command-palette/search", params={"q": str(user.id)}
        )
        assert f'href="http://test/users/{user.id}"' in response.text

    async def test_text_finds_organizations_users_customers_and_orders(
        self,
        save_fixture: SaveFixture,
        backoffice_client: httpx2.AsyncClient,
        organization: Organization,
        product: Product,
        user: User,
    ) -> None:
        customer = await create_customer(
            save_fixture, organization=organization, email="sebbe@example.com"
        )
        order = await create_order(save_fixture, product=product, customer=customer)

        response = await backoffice_client.get(
            "/command-palette/search", params={"q": "SEBBE"}
        )
        assert f"/customers/{customer.id}" in response.text
        assert f"/orders/{order.id}" in response.text
        assert "/users/" not in response.text

        response = await backoffice_client.get(
            "/command-palette/search", params={"q": user.email[:6]}
        )
        assert f"/users/{user.id}" in response.text

        response = await backoffice_client.get(
            "/command-palette/search", params={"q": organization.slug}
        )
        assert f"/organizations/{organization.id}" in response.text

    async def test_no_match(self, backoffice_client: httpx2.AsyncClient) -> None:
        for query in (str(uuid.uuid4()), "zz", "nothing-is-called-this"):
            response = await backoffice_client.get(
                "/command-palette/search", params={"q": query}
            )
            assert response.status_code == 200
            assert "menuitem" not in response.text
