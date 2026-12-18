import pytest
from httpx2 import AsyncClient

from polar.auth.models import AuthSubject
from polar.kit.versioning import APIVersion
from polar.member_session.service import member_session as member_session_service
from polar.models import Customer, Member
from polar.models.customer import CustomerOAuthAccount, CustomerOAuthPlatform
from polar.postgres import AsyncSession
from polar.version import V2026_04, V2026_10, V2027_01
from tests.fixtures.auth import CUSTOMER_AUTH_SUBJECT, MEMBER_AUTH_SUBJECT
from tests.fixtures.database import SaveFixture


@pytest.mark.anyio
@pytest.mark.api_version(V2026_04, V2026_10, V2027_01)
@pytest.mark.auth(CUSTOMER_AUTH_SUBJECT, MEMBER_AUTH_SUBJECT)
async def test_authenticated_user(
    client: AsyncClient,
    api_version: APIVersion,
    auth_subject: AuthSubject[Customer | Member],
    customer: Customer,
    member: Member,
    save_fixture: SaveFixture,
) -> None:
    customer.locale = "fr"
    for subject, account_id in ((customer, "1"), (member, "2")):
        await subject.set_oauth_account(
            CustomerOAuthAccount(account_id=account_id, account_username="viewer"),
            CustomerOAuthPlatform.github,
        )
        await save_fixture(subject)

    response = await client.get("/v1/customer-portal/customer-session/user")

    assert response.status_code == 200
    data = response.json()
    assert data["email"] == auth_subject.subject.email
    if api_version >= V2027_01:
        assert data["locale"] == "fr"
        own_id = "2" if isinstance(auth_subject.subject, Member) else "1"
        assert data["oauth_accounts"] == {
            f"github:{own_id}": {"account_id": own_id, "account_username": "viewer"}
        }
    else:
        assert "locale" not in data
        assert "oauth_accounts" not in data


@pytest.mark.anyio
class TestLogout:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post("/v1/customer-portal/customer-session/logout")
        assert response.status_code == 401

    @pytest.mark.auth(MEMBER_AUTH_SUBJECT)
    async def test_expires_session(
        self,
        client: AsyncClient,
        session: AsyncSession,
        auth_subject: AuthSubject[Member],
        member: Member,
    ) -> None:
        token, member_session = await member_session_service.create_member_session(
            session, member
        )
        auth_subject.session = member_session

        response = await client.post("/v1/customer-portal/customer-session/logout")
        assert response.status_code == 204

        assert await member_session_service.get_by_token(session, token) is None
