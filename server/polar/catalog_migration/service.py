import uuid
from collections.abc import Sequence

import structlog
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from polar.auth.models import Agent, AuthSubject, User
from polar.auth.permission import OrganizationPermission
from polar.authz.service import get_accessible_org_ids
from polar.catalog.repository import CatalogRepository
from polar.customer.repository import CustomerRepository
from polar.customer_meter.repository import CustomerMeterRepository
from polar.enums import SubscriptionProrationBehavior
from polar.exceptions import NotPermitted, PolarError
from polar.kit.pagination import ListResource, PaginationParams
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.models import (
    CatalogMigration,
    Customer,
    Organization,
    Platform,
    Subscription,
)
from polar.models.catalog_migration import CatalogOutdatedOutcome
from polar.organization.repository import OrganizationRepository
from polar.organization.resolver import get_payload_organization
from polar.postgres import AsyncReadSession, AsyncSession
from polar.subscription.repository import SubscriptionRepository
from polar.subscription.service import SubscriptionUpdateContext
from polar.subscription.service import subscription as subscription_service
from polar.worker import JobQueueManager, enqueue_job

from .repository import CatalogMigrationRepository
from .schemas import (
    CatalogMigrationCreate,
    CatalogMigrationPreview,
    CatalogOutdatedCounts,
    CatalogOutdatedItem,
    CatalogOutdatedList,
    CatalogOutdatedParams,
)

log: Logger = structlog.get_logger()

BATCH_SIZE = 100


class CatalogMigrationError(PolarError): ...


class NoLiveCatalog(CatalogMigrationError):
    def __init__(self) -> None:
        super().__init__("The organization has no live catalog.", 409)


class CatalogMigrationRunning(CatalogMigrationError):
    def __init__(self) -> None:
        super().__init__("A catalog migration is already running.", 409)


class CatalogMigrationService:
    async def create(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        migration_create: CatalogMigrationCreate,
    ) -> CatalogMigration | CatalogMigrationPreview:
        organization = await get_payload_organization(
            session, auth_subject, migration_create
        )
        if organization.id not in await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.sales_manage
        ):
            raise NotPermitted("You can't move this organization's subscriptions.")
        if not organization.is_catalog_versioning_enabled:
            raise NotPermitted(
                "Catalog versioning isn't enabled for this organization."
            )
        if migration_create.dry_run:
            return await self.preview(
                session, organization, customer_ids=migration_create.customer_ids
            )
        return await self.start(
            session, organization, customer_ids=migration_create.customer_ids
        )

    async def list_outdated(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        params: CatalogOutdatedParams,
        pagination: PaginationParams,
    ) -> CatalogOutdatedList:
        organization = await get_payload_organization(session, auth_subject, params)
        if organization.id not in await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.sales_read
        ):
            raise NotPermitted("You can't read this organization's subscriptions.")
        if not organization.is_catalog_versioning_enabled:
            raise NotPermitted(
                "Catalog versioning isn't enabled for this organization."
            )
        counts = await self._count_outdated(session, organization)
        items: list[CatalogOutdatedItem]
        if params.outcome == CatalogOutdatedOutcome.move_credits:
            customer_repository = CustomerRepository.from_session(session)
            customers, total_count = await customer_repository.paginate(
                CustomerMeterRepository.from_session(session)
                .get_retired_meter_customers_statement(organization.id)
                .order_by(Customer.email, Customer.id)
                .options(joinedload(Customer.organization)),
                limit=pagination.limit,
                page=pagination.page,
            )
            items = [
                CatalogOutdatedItem.model_validate(
                    {
                        "outcome": params.outcome,
                        "customer": customer,
                        "subscription": None,
                    }
                )
                for customer in customers
            ]
        else:
            subscription_repository = SubscriptionRepository.from_session(session)
            subscriptions, total_count = await subscription_repository.paginate(
                subscription_repository.get_catalog_outdated_statement(
                    organization.id, params.outcome
                )
                .order_by(Subscription.current_period_end, Subscription.id)
                .options(*subscription_repository.get_eager_options()),
                limit=pagination.limit,
                page=pagination.page,
            )
            items = [
                CatalogOutdatedItem.model_validate(
                    {
                        "outcome": params.outcome,
                        "customer": subscription.customer,
                        "subscription": subscription,
                    }
                )
                for subscription in subscriptions
            ]
        page = ListResource.from_paginated_results(items, total_count, pagination)
        return CatalogOutdatedList(
            counts=counts, items=page.items, pagination=page.pagination
        )

    async def preview(
        self,
        session: AsyncReadSession,
        organization: Organization,
        *,
        customer_ids: Sequence[uuid.UUID] | None = None,
    ) -> CatalogMigrationPreview:
        """Count what a migration started now would move, without writing."""
        if await CatalogMigrationRepository.from_session(session).has_running(
            organization.id
        ):
            raise CatalogMigrationRunning()
        counts = await self._count_outdated(
            session, organization, customer_ids=customer_ids
        )
        return CatalogMigrationPreview(
            subscriptions_count=counts.switch_at_renewal,
            scheduled_subscriptions_count=counts.already_switching,
            canceling_subscriptions_count=counts.canceling,
            changing_subscriptions_count=counts.changing,
            customers_count=counts.move_credits,
        )

    async def _count_outdated(
        self,
        session: AsyncReadSession,
        organization: Organization,
        *,
        customer_ids: Sequence[uuid.UUID] | None = None,
    ) -> CatalogOutdatedCounts:
        if (
            await CatalogRepository.from_session(session).get_live(organization.id)
            is None
        ):
            raise NoLiveCatalog()
        subscriptions = await SubscriptionRepository.from_session(
            session
        ).count_catalog_outdated(organization.id, customer_ids=customer_ids)
        customers = await CustomerMeterRepository.from_session(
            session
        ).count_retired_meter_customers(organization.id, customer_ids=customer_ids)
        return CatalogOutdatedCounts(**subscriptions, move_credits=customers)

    async def list(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        *,
        organization_id: Sequence[uuid.UUID] | None = None,
        pagination: PaginationParams,
    ) -> tuple[Sequence[CatalogMigration], int]:
        org_ids: set[uuid.UUID] = set(
            await get_accessible_org_ids(
                session, auth_subject, permission=OrganizationPermission.sales_read
            )
        )
        if organization_id is not None:
            org_ids &= set(organization_id)
        repository = CatalogMigrationRepository.from_session(session)
        return await repository.paginate(
            repository.get_statement_by_org_ids(org_ids),
            limit=pagination.limit,
            page=pagination.page,
        )

    async def get(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        id: uuid.UUID,
    ) -> CatalogMigration | None:
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.sales_read
        )
        return await CatalogMigrationRepository.from_session(
            session
        ).get_readable_by_id(set(org_ids), id)

    async def start(
        self,
        session: AsyncSession,
        organization: Organization,
        *,
        customer_ids: Sequence[uuid.UUID] | None = None,
    ) -> CatalogMigration:
        """Start moving customers on archived catalog versions to the live one.

        Subscriptions change product at their next renewal (`next_period`): an
        immediate change charges the customer inside the batch, and a retried
        batch would charge them again.
        """
        catalog = await CatalogRepository.from_session(session).get_live(
            organization.id
        )
        if catalog is None:
            raise NoLiveCatalog()
        repository = CatalogMigrationRepository.from_session(session)
        if await repository.has_running(organization.id):
            raise CatalogMigrationRunning()
        try:
            async with session.begin_nested():
                migration = await repository.create(
                    CatalogMigration(
                        organization=organization,
                        catalog=catalog,
                        customer_ids=list(customer_ids)
                        if customer_ids is not None
                        else None,
                    ),
                    flush=True,
                )
        except IntegrityError as e:
            raise CatalogMigrationRunning() from e
        await session.refresh(
            migration, {"switched_subscriptions_count", "pending_subscriptions_count"}
        )
        enqueue_job("catalog_migration.run", migration_id=migration.id)
        return migration

    async def run_batch(
        self,
        session: AsyncSession,
        migration_id: uuid.UUID,
        *,
        batch_size: int = BATCH_SIZE,
    ) -> bool:
        """Handle one batch, and return whether more may remain.

        Subscriptions go first, then the customers whose credits sit on an
        archived meter version and who have no subscription to switch. Rows are taken in id order
        after the last one handled, so one rejected by a business rule is skipped
        once instead of retried forever. The migration row is locked, so
        overlapping runs don't process a batch twice.
        """
        repository = CatalogMigrationRepository.from_session(session)
        migration = await repository.get_by_id(migration_id, for_update=True)
        if migration is None or migration.completed_at is not None:
            return False

        if migration.subscriptions_completed_at is None:
            await self._migrate_subscriptions(session, migration, batch_size)
            return True

        has_more = await self._migrate_customers(session, migration, batch_size)
        if not has_more:
            await repository.update(migration, update_dict={"completed_at": utc_now()})
        return has_more

    async def _migrate_subscriptions(
        self, session: AsyncSession, migration: CatalogMigration, batch_size: int
    ) -> None:
        subscription_repository = SubscriptionRepository.from_session(session)
        statement = (
            subscription_repository.get_catalog_migration_statement(
                migration.organization_id,
                customer_ids=migration.customer_ids,
                after_id=migration.last_subscription_id,
            )
            .order_by(Subscription.id)
            .limit(batch_size)
            .options(*subscription_repository.get_eager_options())
            .with_for_update(of=Subscription)
        )
        subscriptions = await subscription_repository.get_all(statement)

        moved = 0
        for subscription in subscriptions:
            try:
                with JobQueueManager.get().discard_on_error():
                    async with session.begin_nested():
                        async with SubscriptionUpdateContext(
                            session,
                            subscription,
                            subscription_service,
                            notify_customer=False,
                        ) as ctx:
                            await subscription_service.update_product(
                                session,
                                ctx,
                                subscription,
                                external_product_id=subscription.product.external_id,
                                proration_behavior=SubscriptionProrationBehavior.next_period,
                                catalog_migration=migration,
                            )
                moved += 1
            except PolarError as e:
                if e.status_code >= 500:
                    raise
                log.info(
                    "Subscription skipped by catalog migration",
                    catalog_migration_id=migration.id,
                    subscription_id=subscription.id,
                    error=type(e).__name__,
                )

        update_dict: dict[str, object] = {
            "subscriptions_count": migration.subscriptions_count + moved,
        }
        if subscriptions:
            update_dict["last_subscription_id"] = subscriptions[-1].id
        if len(subscriptions) < batch_size:
            update_dict["subscriptions_completed_at"] = utc_now()
        await CatalogMigrationRepository.from_session(session).update(
            migration, update_dict=update_dict
        )

    async def _migrate_customers(
        self, session: AsyncSession, migration: CatalogMigration, batch_size: int
    ) -> bool:
        """Move customers' credits on archived meter versions, such as one-time
        packs, to the live versions.

        A customer whose subscription the migration switches keeps them until
        that subscription's renewal applies its product change, which moves
        everything together.
        """
        repository = CatalogMigrationRepository.from_session(session)
        customer_ids = await CustomerMeterRepository.from_session(
            session
        ).get_retired_meter_customer_ids(
            migration.organization_id,
            limit=batch_size,
            customer_ids=migration.customer_ids,
            after_id=migration.last_customer_id,
        )

        organization = await OrganizationRepository.from_session(session).get_by_id(
            migration.organization_id
        )
        assert organization is not None
        customer_repository = CustomerRepository.from_session(session)
        moved = 0
        reset_at = utc_now()
        for customer_id in customer_ids:
            customer = await customer_repository.get_by_id(customer_id)
            assert customer is not None
            if await subscription_service.move_retired_meter_credits(
                session,
                organization,
                customer,
                reset_at=reset_at,
                reset_meter_ids=set(),
                catalog_migration=migration,
            ):
                moved += 1

        await repository.update(
            migration,
            update_dict={
                "customers_count": migration.customers_count + moved,
                "last_customer_id": customer_ids[-1]
                if customer_ids
                else migration.last_customer_id,
            },
        )
        return len(customer_ids) == batch_size


catalog_migration = CatalogMigrationService()
