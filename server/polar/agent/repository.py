from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, select, update
from sqlalchemy.orm import joinedload

from polar.kit.crypto import get_token_hash_candidates
from polar.kit.repository import (
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
    RepositoryTokenHashMixin,
)
from polar.models import Agent, Order, Organization, UserOrganization
from polar.models.agent import AgentStatus
from polar.models.organization import OrganizationStatus


class AgentRepository(
    RepositoryTokenHashMixin[Agent],
    RepositorySoftDeletionIDMixin[Agent, UUID],
    RepositorySoftDeletionMixin[Agent],
    RepositoryBase[Agent],
):
    model = Agent
    token_hash_attribute = "claim_token_hash"

    async def set_organization(
        self, agent: Agent, organization: Organization
    ) -> Agent | None:
        """Atomically link the agent to the organization, unless it already has one.

        Returns ``None`` if the agent already has an organization, so two concurrent
        creations can't both link one.
        """
        statement = (
            update(Agent)
            .where(Agent.id == agent.id, Agent.organization_id.is_(None))
            .values(organization_id=organization.id)
            .returning(Agent)
            .execution_options(populate_existing=True)
        )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def get_by_claim_token(self, claim_token: str) -> Agent | None:
        statement = (
            self.get_base_statement()
            .where(self.token_hash_clause(get_token_hash_candidates(claim_token)))
            .with_for_update()
        )
        return await self.get_one_or_none(statement)

    async def get_by_claim_link_token(
        self, link_token: str, *, for_update: bool = False
    ) -> Agent | None:
        statement = (
            self.get_base_statement()
            .where(
                self.token_hash_clause(
                    get_token_hash_candidates(link_token),
                    attribute="claim_link_token_hash",
                )
            )
            .options(joinedload(Agent.oauth2_client), joinedload(Agent.organization))
        )
        if for_update:
            statement = statement.with_for_update(of=Agent)
        return await self.get_one_or_none(statement)

    async def get_expired_unclaimed_ids(self, cutoff: datetime) -> list[UUID]:
        statement = (
            self._get_expired_unclaimed_statement(cutoff)
            .with_only_columns(Agent.id)
            .order_by(Agent.claim_token_expires_at)
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def is_expired_unclaimed(self, agent_id: UUID, cutoff: datetime) -> bool:
        statement = select(
            self._get_expired_unclaimed_statement(cutoff)
            .with_only_columns(Agent.id)
            .where(Agent.id == agent_id)
            .exists()
        )
        return bool(await self.session.scalar(statement))

    def _get_expired_unclaimed_statement(self, cutoff: datetime) -> Select[Agent]:
        """Agents nobody claimed in time and whose organization is unused.

        Removed members and deleted orders count too: they mean someone used the
        organization.
        """
        has_members = (
            select(UserOrganization.user_id)
            .where(UserOrganization.organization_id == Agent.organization_id)
            .exists()
        )
        has_orders = (
            select(Order.id)
            .where(Order.organization_id == Agent.organization_id)
            .exists()
        )
        is_blocked = (
            select(Organization.id)
            .where(
                Organization.id == Agent.organization_id,
                Organization.status == OrganizationStatus.BLOCKED,
            )
            .exists()
        )
        return self.get_base_statement().where(
            Agent.status == AgentStatus.unclaimed,
            Agent.claim_token_expires_at < cutoff,
            ~has_members,
            ~has_orders,
            ~is_blocked,
        )
