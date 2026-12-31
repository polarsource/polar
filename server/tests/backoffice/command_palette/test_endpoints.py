import uuid
from collections.abc import AsyncGenerator

import httpx2
import pytest

from polar.backoffice.app import app as backoffice_app
from polar.backoffice.components._command_palette import CommandPaletteSearchKind
from polar.backoffice.dependencies import get_admin
from polar.models import BackofficeUserSession, Organization, Product, User
from polar.models.organization import OrganizationStatus
from polar.postgres import AsyncSession, get_db_read_session
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_customer,
    create_order,
    create_payout_account,
)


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


async def _search(
    client: httpx2.AsyncClient, kind: CommandPaletteSearchKind, query: str
) -> str:
    response = await client.get(f"/command-palette/search/{kind}", params={"q": query})
    assert response.status_code == 200
    return response.text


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

        kind = CommandPaletteSearchKind.record
        html = await _search(backoffice_client, kind, str(organization.id))
        assert f'href="http://test/organizations/{organization.id}"' in html
        assert html.count("menuitem") == 1

        html = await _search(backoffice_client, kind, str(user.id))
        assert f'href="http://test/users/{user.id}"' in html

    async def test_text_finds_only_the_requested_kind(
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

        expected = {
            CommandPaletteSearchKind.organizations: (
                str(organization.slug),
                f"/organizations/{organization.id}",
            ),
            CommandPaletteSearchKind.users: (user.email[:6], f"/users/{user.id}"),
            CommandPaletteSearchKind.customers: ("SEBBE", f"/customers/{customer.id}"),
            CommandPaletteSearchKind.orders: ("SEBBE", f"/orders/{order.id}"),
        }
        for kind, (query, link) in expected.items():
            html = await _search(backoffice_client, kind, query)
            assert link in html, kind
            assert html.count('role="heading"') == 1, kind

    async def test_finds_payout_accounts_by_id_stripe_id_and_email(
        self,
        save_fixture: SaveFixture,
        backoffice_client: httpx2.AsyncClient,
        organization: Organization,
        user: User,
    ) -> None:
        payout_account = await create_payout_account(
            save_fixture, organization, user, stripe_id="acct_1AbCdEfGhIjK"
        )
        payout_account.email = "payouts@acme.example"
        await save_fixture(payout_account)
        link = f'href="http://test/payout-accounts/{payout_account.id}"'

        for query in (str(payout_account.id), "acct_1abcdef", "payouts@acme"):
            kind = (
                CommandPaletteSearchKind.record
                if query == str(payout_account.id)
                else CommandPaletteSearchKind.payout_accounts
            )
            html = await _search(backoffice_client, kind, query)
            assert link in html, query
            assert organization.display_name in html, query
            assert ">Ready<" in html, query

        payout_account.is_payouts_enabled = False
        await save_fixture(payout_account)
        html = await _search(
            backoffice_client, CommandPaletteSearchKind.payout_accounts, "acct_1abcdef"
        )
        assert ">Under review<" in html

    async def test_no_match(self, backoffice_client: httpx2.AsyncClient) -> None:
        for kind in CommandPaletteSearchKind:
            for query in (str(uuid.uuid4()), "zz", "nothing-is-called-this"):
                assert "menuitem" not in await _search(backoffice_client, kind, query)
