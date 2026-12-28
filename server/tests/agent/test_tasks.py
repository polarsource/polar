from datetime import datetime, timedelta
from uuid import UUID

import pytest
from pytest_mock import MockerFixture

from polar.agent.repository import AgentRepository
from polar.agent.service import CLAIM_TTL
from polar.agent.tasks import (
    agent_delete_expired_unclaimed,
    agent_delete_expired_unclaimed_one,
)
from polar.kit.utils import utc_now
from polar.models import Customer, Organization, UserOrganization
from polar.models.agent import AgentStatus
from polar.models.organization import OrganizationStatus
from polar.organization.repository import OrganizationRepository
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_agent, create_order


def expired_at() -> datetime:
    return utc_now() - CLAIM_TTL - timedelta(minutes=1)


@pytest.mark.anyio
class TestAgentDeleteExpiredUnclaimed:
    async def test_enqueues_only_eligible_agents(
        self,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.agent.service.enqueue_job")
        expired = await create_agent(save_fixture, claim_token_expires_at=expired_at())
        await create_agent(
            save_fixture,
            claim_token_expires_at=utc_now() - CLAIM_TTL + timedelta(minutes=1),
        )
        await create_agent(
            save_fixture,
            status=AgentStatus.claimed,
            claim_token_expires_at=expired_at(),
        )
        await create_agent(
            save_fixture,
            organization=organization,
            claim_token_expires_at=expired_at(),
        )

        await agent_delete_expired_unclaimed()

        enqueue_job_mock.assert_called_once_with(
            "agent.delete_expired_unclaimed_one", agent_id=expired.id, delay=None
        )


@pytest.mark.anyio
class TestAgentDeleteExpiredUnclaimedOne:
    async def test_with_organization(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        slug = organization.slug
        assert slug is not None
        agent = await create_agent(
            save_fixture,
            organization=organization,
            claim_token_expires_at=expired_at(),
            claim_email="jane@example.com",
        )
        session.expunge_all()

        await agent_delete_expired_unclaimed_one(agent.id)
        await session.flush()
        session.expunge_all()
        await agent_delete_expired_unclaimed_one(agent.id)

        deleted_agent = await AgentRepository.from_session(session).get_by_id(
            agent.id, include_deleted=True
        )
        assert deleted_agent is not None
        assert deleted_agent.is_deleted
        assert deleted_agent.claim_email is None

        organization_repository = OrganizationRepository.from_session(session)
        assert await organization_repository.get_by_id(organization.id) is None
        assert not await organization_repository.slug_exists(slug)

    async def test_without_organization(
        self, save_fixture: SaveFixture, session: AsyncSession
    ) -> None:
        agent = await create_agent(save_fixture, claim_token_expires_at=expired_at())
        session.expunge_all()

        await agent_delete_expired_unclaimed_one(agent.id)

        assert await AgentRepository.from_session(session).get_by_id(agent.id) is None

    async def test_claimed_since_enqueued(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        agent = await create_agent(
            save_fixture,
            organization=organization,
            status=AgentStatus.claimed,
            claim_token_expires_at=expired_at(),
        )
        session.expunge_all()

        await agent_delete_expired_unclaimed_one(agent.id)

        await self._assert_kept(session, agent.id, organization)

    async def test_organization_with_members(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        agent = await create_agent(
            save_fixture,
            organization=organization,
            claim_token_expires_at=expired_at(),
        )
        session.expunge_all()

        await agent_delete_expired_unclaimed_one(agent.id)

        await self._assert_kept(session, agent.id, organization)

    async def test_organization_with_orders(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
    ) -> None:
        await create_order(save_fixture, customer=customer, subtotal_amount=0)
        agent = await create_agent(
            save_fixture,
            organization=organization,
            claim_token_expires_at=expired_at(),
        )
        session.expunge_all()

        await agent_delete_expired_unclaimed_one(agent.id)

        await self._assert_kept(session, agent.id, organization)

    async def test_blocked_organization(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        organization.status = OrganizationStatus.BLOCKED
        await save_fixture(organization)
        agent = await create_agent(
            save_fixture,
            organization=organization,
            claim_token_expires_at=expired_at(),
        )
        session.expunge_all()

        await agent_delete_expired_unclaimed_one(agent.id)

        await self._assert_kept(session, agent.id, organization)

    async def _assert_kept(
        self, session: AsyncSession, agent_id: UUID, organization: Organization
    ) -> None:
        assert (
            await AgentRepository.from_session(session).get_by_id(agent_id) is not None
        )
        kept = await OrganizationRepository.from_session(session).get_by_id(
            organization.id, include_blocked=True
        )
        assert kept is not None
        assert kept.slug == organization.slug
