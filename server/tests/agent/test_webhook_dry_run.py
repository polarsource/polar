import pytest
from httpx2 import AsyncClient

from polar.auth.scope import Scope
from polar.models import Organization, UserOrganization
from tests.fixtures.auth import AuthSubjectFixture


@pytest.mark.anyio
class TestTrigger:
    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_unclaimed_agent_gets_a_dry_run(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.post(
            f"/v1/cli/trigger/{organization.id}",
            json={"event": "order.paid", "deliver": False},
        )

        assert response.status_code == 200
        json = response.json()
        assert json["delivered"] is False
        assert json["payload"]["type"] == "order.paid"

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_unclaimed_agent_cannot_deliver(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.post(
            f"/v1/cli/trigger/{organization.id}", json={"event": "order.paid"}
        )

        assert response.status_code == 403

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.organizations_read}))
    async def test_delivery_requires_a_webhook_scope(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            f"/v1/cli/trigger/{organization.id}", json={"event": "order.paid"}
        )

        assert response.status_code == 403


@pytest.mark.anyio
class TestEvents:
    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_unclaimed_agent(self, client: AsyncClient) -> None:
        response = await client.get("/v1/cli/events")

        assert response.status_code == 200
        assert "order.paid" in [event["type"] for event in response.json()]
