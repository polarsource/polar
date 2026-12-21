from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select

from polar.kit.repository import RepositoryBase
from polar.models import RevenueCatIntegration, RevenueCatSubscription
from polar.models.revenuecat_integration import RevenueCatIntegrationStatus


class RevenueCatIntegrationRepository(RepositoryBase[RevenueCatIntegration]):
    model = RevenueCatIntegration

    async def get_by_organization(
        self, organization_id: UUID
    ) -> RevenueCatIntegration | None:
        statement = self.get_base_statement().where(
            RevenueCatIntegration.organization_id == organization_id
        )
        return await self.get_one_or_none(statement)

    async def get_active_by_organization(
        self, organization_id: UUID
    ) -> RevenueCatIntegration | None:
        statement = self.get_base_statement().where(
            RevenueCatIntegration.organization_id == organization_id,
            RevenueCatIntegration.status == RevenueCatIntegrationStatus.active,
        )
        return await self.get_one_or_none(statement)

    async def delete(self, integration: RevenueCatIntegration) -> None:
        await self.session.delete(integration)
        await self.session.flush()


class RevenueCatSubscriptionRepository(RepositoryBase[RevenueCatSubscription]):
    model = RevenueCatSubscription

    async def get_by_subscription(
        self, subscription_id: UUID
    ) -> RevenueCatSubscription | None:
        statement = self.get_base_statement().where(
            RevenueCatSubscription.subscription_id == subscription_id
        )
        return await self.get_one_or_none(statement)

    async def list_subscription_ids(self, integration_id: UUID) -> Sequence[UUID]:
        statement = select(RevenueCatSubscription.subscription_id).where(
            RevenueCatSubscription.integration_id == integration_id
        )
        result = await self.session.execute(statement)
        return result.scalars().all()
