import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from unittest.mock import MagicMock

import httpx2
import pytest
import time_machine
from fastapi import FastAPI
from pytest_mock import MockerFixture

from polar.config import settings
from polar.exceptions import NotPermitted
from polar.kit.utils import utc_now
from polar.member_session.service import member_session as member_session_service
from polar.models import Customer, Member, Organization
from polar.models.member import MemberRole
from polar.postgres import AsyncSession
from tests.fixtures.base import IsolatedSessionTestClient
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_customer, create_member


@pytest.fixture
async def portal_client(
    app: FastAPI, session: AsyncSession
) -> AsyncIterator[httpx2.AsyncClient]:
    async with IsolatedSessionTestClient(
        session=session,
        auto_expunge=False,
        transport=httpx2.ASGITransport(app=app),
        base_url="http://127.0.0.1",
    ) as client:
        yield client


@pytest.fixture(autouse=True)
def send_code(mocker: MockerFixture) -> MagicMock:
    return mocker.patch(
        "polar.customer_portal.auth.factors.customer_session_service.send_code",
        autospec=True,
    )


@pytest.fixture(autouse=True)
def verify_turnstile(mocker: MockerFixture) -> MagicMock:
    return mocker.patch(
        "polar.customer_portal.auth.endpoints.verify_turnstile", autospec=True
    )


def sent_code(send_code: MagicMock) -> str:
    return send_code.call_args.args[2]


async def start(client: httpx2.AsyncClient, organization: Organization) -> None:
    response = await client.post(
        "/v1/customer-portal/customer-session/start",
        json={"organization_id": str(organization.id)},
    )
    assert response.status_code == 201
    assert settings.CUSTOMER_SESSION_AUTHENTICATION_SESSION_COOKIE_KEY in (
        client.cookies
    )


async def request_code(
    client: httpx2.AsyncClient, email: str, customer: Customer | None = None
) -> httpx2.Response:
    return await client.post(
        "/v1/customer-portal/customer-session/email-otp/request",
        json={
            "email": email,
            "cf-turnstile-response": "turnstile-token",
            **({"customer_id": str(customer.id)} if customer else {}),
        },
    )


async def verify(client: httpx2.AsyncClient, code: str) -> httpx2.Response:
    return await client.post(
        "/v1/customer-portal/customer-session/email-otp/verify",
        json={"code": code},
    )


async def select_customer(
    client: httpx2.AsyncClient, customer_id: uuid.UUID
) -> httpx2.Response:
    return await client.post(
        "/v1/customer-portal/customer-session/select",
        json={"customer_id": str(customer_id)},
    )


@pytest.fixture
async def shared_members(
    save_fixture: SaveFixture, organization: Organization
) -> list[Member]:
    members = []
    for name in ("Acme", "Beta"):
        customer = await create_customer(
            save_fixture,
            organization=organization,
            name=name,
            email=f"{name.lower()}@example.com",
        )
        members.append(
            await create_member(
                save_fixture,
                customer=customer,
                organization=organization,
                email="shared@example.com",
            )
        )
    return members


@pytest.mark.anyio
class TestEmailOTPRequest:
    async def test_without_authentication_session(
        self, portal_client: httpx2.AsyncClient
    ) -> None:
        response = await request_code(portal_client, "customer@example.com")

        assert response.status_code == 401

    async def test_turnstile_failed(
        self,
        portal_client: httpx2.AsyncClient,
        organization: Organization,
        member_owner: Member,
        send_code: MagicMock,
        verify_turnstile: MagicMock,
    ) -> None:
        verify_turnstile.side_effect = NotPermitted("Turnstile verification failed")
        await start(portal_client, organization)

        response = await request_code(portal_client, member_owner.email)

        assert response.status_code == 403
        assert verify_turnstile.call_args.args[0] == "turnstile-token"
        send_code.assert_not_called()

    async def test_unknown_organization(
        self, portal_client: httpx2.AsyncClient, send_code: MagicMock
    ) -> None:
        response = await portal_client.post(
            "/v1/customer-portal/customer-session/start",
            json={"organization_id": str(uuid.uuid4())},
        )
        assert response.status_code == 201

        response = await request_code(portal_client, "customer@example.com")

        assert response.status_code == 202
        send_code.assert_not_called()

    async def test_unknown_email(
        self,
        portal_client: httpx2.AsyncClient,
        organization: Organization,
        send_code: MagicMock,
    ) -> None:
        await start(portal_client, organization)

        response = await request_code(portal_client, "unknown@example.com")

        assert response.status_code == 202
        send_code.assert_not_called()

    async def test_slugless_organization(
        self,
        portal_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        member_owner: Member,
        send_code: MagicMock,
    ) -> None:
        organization.slug = None
        await save_fixture(organization)
        await start(portal_client, organization)

        response = await request_code(portal_client, member_owner.email)

        assert response.status_code == 202
        send_code.assert_not_called()

    async def test_shared_email_has_the_same_response_as_an_unknown_email(
        self,
        portal_client: httpx2.AsyncClient,
        organization: Organization,
        shared_members: list[Member],
        send_code: MagicMock,
    ) -> None:
        await start(portal_client, organization)
        unknown = await request_code(portal_client, "unknown@example.com")
        response = await request_code(portal_client, "shared@example.com")

        assert response.status_code == unknown.status_code == 202
        assert response.content == unknown.content
        send_code.assert_called_once()
        assert send_code.call_args.args[1] == "shared@example.com"

    @pytest.mark.parametrize(
        "customer_email",
        [
            pytest.param(None, id="team_customer_no_email"),
            pytest.param("billing@example.com", id="customer_email_differs"),
        ],
    )
    async def test_sends_to_member_email(
        self,
        portal_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        send_code: MagicMock,
        customer_email: str | None,
    ) -> None:
        customer = await create_customer(save_fixture, organization=organization)
        customer.email = customer_email
        await save_fixture(customer)
        await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            role=MemberRole.owner,
            email="member@example.com",
        )
        await start(portal_client, organization)

        response = await request_code(portal_client, "member@example.com")

        assert response.status_code == 202
        assert send_code.call_args.args[1] == "member@example.com"


@pytest.mark.anyio
class TestCustomerSelection:
    async def test_select_only_after_verification(
        self,
        portal_client: httpx2.AsyncClient,
        session: AsyncSession,
        organization: Organization,
        shared_members: list[Member],
        send_code: MagicMock,
    ) -> None:
        await start(portal_client, organization)
        response = await request_code(portal_client, "shared@example.com")
        assert response.status_code == 202
        selected = shared_members[1]
        response = await select_customer(portal_client, selected.customer_id)
        assert response.status_code == 401
        code = sent_code(send_code)
        invalid = await verify(portal_client, "INVALID")
        assert invalid.status_code == 401
        assert "customers" not in invalid.json()
        assert (
            await select_customer(portal_client, selected.customer_id)
        ).status_code == 401

        response = await verify(portal_client, code)
        assert response.status_code == 200
        assert "token" not in response.json()
        assert {c["id"]: c["name"] for c in response.json()["customers"]} == {
            str(shared_members[0].customer_id): "Acme",
            str(selected.customer_id): "Beta",
        }
        assert (await verify(portal_client, code)).status_code == 401
        assert (await request_code(portal_client, "new@example.com")).status_code == 401
        cookie = settings.CUSTOMER_SESSION_AUTHENTICATION_SESSION_COOKIE_KEY
        token = portal_client.cookies[cookie]
        response = await select_customer(portal_client, selected.customer_id)
        assert response.status_code == 200
        assert cookie not in portal_client.cookies
        member_session = await member_session_service.get_by_token(
            session, response.json()["token"]
        )
        assert member_session is not None
        assert member_session.member.id == selected.id
        assert not member_session.member.customer.email_verified
        send_code.assert_called_once()

        portal_client.cookies.set(cookie, token)
        assert (
            await select_customer(portal_client, selected.customer_id)
        ).status_code == 401

    async def test_selection_expires_with_the_authentication_session(
        self,
        portal_client: httpx2.AsyncClient,
        organization: Organization,
        shared_members: list[Member],
        send_code: MagicMock,
    ) -> None:
        await start(portal_client, organization)
        response = await request_code(portal_client, "shared@example.com")
        assert response.status_code == 202
        response = await verify(portal_client, sent_code(send_code))
        assert "customers" in response.json()
        with time_machine.travel(
            utc_now() + settings.AUTHENTICATION_SESSION_TTL + timedelta(seconds=1)
        ):
            response = await select_customer(
                portal_client, shared_members[0].customer_id
            )
        assert response.status_code == 401
        assert "token" not in response.json()

    async def test_client_cannot_preselect_a_customer(
        self,
        portal_client: httpx2.AsyncClient,
        organization: Organization,
        shared_members: list[Member],
        session: AsyncSession,
        send_code: MagicMock,
    ) -> None:
        customer = await session.get_one(Customer, shared_members[0].customer_id)
        await start(portal_client, organization)
        response = await request_code(portal_client, "shared@example.com", customer)
        assert response.status_code == 202
        response = await verify(portal_client, sent_code(send_code))
        assert "customers" in response.json()
        assert "token" not in response.json()

    async def test_selection_is_bound_to_session_email_and_organization(
        self,
        portal_client: httpx2.AsyncClient,
        organization: Organization,
        organization_second: Organization,
        shared_members: list[Member],
        member_owner: Member,
        save_fixture: SaveFixture,
        send_code: MagicMock,
    ) -> None:
        other = await create_customer(save_fixture, organization=organization_second)
        await create_member(
            save_fixture,
            customer=other,
            organization=organization_second,
            email="shared@example.com",
        )
        await start(portal_client, organization)
        response = await request_code(portal_client, "shared@example.com")
        assert response.status_code == 202
        response = await verify(portal_client, sent_code(send_code))
        assert len(response.json()["customers"]) == 2

        for customer_id in (other.id, member_owner.customer_id, uuid.uuid4()):
            response = await select_customer(portal_client, customer_id)
            assert response.status_code == 401
            assert "token" not in response.json()

        await start(portal_client, organization)
        response = await select_customer(portal_client, shared_members[0].customer_id)
        assert response.status_code == 401

    @pytest.mark.parametrize("change", ["deleted", "email", "customer_deleted"])
    async def test_rechecks_membership_on_selection(
        self,
        portal_client: httpx2.AsyncClient,
        organization: Organization,
        shared_members: list[Member],
        save_fixture: SaveFixture,
        send_code: MagicMock,
        change: str,
        session: AsyncSession,
    ) -> None:
        await start(portal_client, organization)
        response = await request_code(portal_client, "shared@example.com")
        assert response.status_code == 202
        response = await verify(portal_client, sent_code(send_code))
        assert len(response.json()["customers"]) == 2

        member = shared_members[0]
        if change == "deleted":
            member.deleted_at = utc_now()
        elif change == "customer_deleted":
            customer = await session.get_one(Customer, member.customer_id)
            customer.deleted_at = utc_now()
            await save_fixture(customer)
        else:
            member.email = "changed@example.com"
        await save_fixture(member)
        response = await select_customer(portal_client, member.customer_id)
        assert response.status_code == 401
        assert "token" not in response.json()


@pytest.mark.anyio
class TestEmailOTPVerify:
    async def test_valid(
        self,
        portal_client: httpx2.AsyncClient,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        member_owner: Member,
        send_code: MagicMock,
    ) -> None:
        await start(portal_client, organization)
        await request_code(portal_client, member_owner.email)

        response = await verify(portal_client, sent_code(send_code))

        assert response.status_code == 200
        assert response.json()["token"].startswith("polar_mst_")
        assert (
            settings.CUSTOMER_SESSION_AUTHENTICATION_SESSION_COOKIE_KEY
            not in portal_client.cookies
        )
        await session.refresh(customer)
        assert customer.email_verified is True

    async def test_code_from_another_authentication_session(
        self,
        app: FastAPI,
        session: AsyncSession,
        portal_client: httpx2.AsyncClient,
        organization: Organization,
        member_owner: Member,
        send_code: MagicMock,
    ) -> None:
        await start(portal_client, organization)
        await request_code(portal_client, member_owner.email)
        code = sent_code(send_code)

        async with IsolatedSessionTestClient(
            session=session,
            auto_expunge=False,
            transport=httpx2.ASGITransport(app=app),
            base_url="http://127.0.0.1",
        ) as attacker_client:
            await start(attacker_client, organization)
            response = await verify(attacker_client, code)

        assert response.status_code == 401

    async def test_new_request_invalidates_previous_code(
        self,
        portal_client: httpx2.AsyncClient,
        organization: Organization,
        member_owner: Member,
        send_code: MagicMock,
    ) -> None:
        await start(portal_client, organization)
        await request_code(portal_client, member_owner.email)
        previous_code = sent_code(send_code)
        await request_code(portal_client, member_owner.email)

        response = await verify(portal_client, previous_code)

        assert response.status_code == 401
