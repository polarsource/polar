import uuid
from collections.abc import Sequence
from typing import cast

import structlog
from sqlalchemy.exc import IntegrityError

from polar.auth.models import Agent, AuthSubject, User
from polar.auth.permission import OrganizationPermission
from polar.authz.service import get_accessible_org_ids
from polar.catalog.repository import CatalogRepository
from polar.customer.repository import CustomerRepository
from polar.customer_meter.repository import CustomerMeterRepository
from polar.customer_meter.service import customer_meter as customer_meter_service
from polar.enums import SubscriptionProrationBehavior
from polar.exceptions import NotPermitted, PolarError
from polar.kit.pagination import PaginationParams
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.models import (
    CatalogMigration,
    Meter,
    Organization,
    Platform,
    Subscription,
)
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
    CatalogOutdatedParams,
    CatalogOutdatedSubscriptionsParams,
    CatalogOutdatedSummary,
    OutdatedCatalogItem,
    OutdatedCatalogItemResource,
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

    async def get_outdated(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        params: CatalogOutdatedParams,
    ) -> CatalogOutdatedSummary:
        organization = await self._get_outdated_organization(
            session, auth_subject, params
        )
        return await self._count_outdated(session, organization)

    async def list_outdated_subscriptions(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        params: CatalogOutdatedSubscriptionsParams,
        pagination: PaginationParams,
    ) -> tuple[Sequence[Subscription], int]:
        organization = await self._get_outdated_organization(
            session, auth_subject, params
        )
        repository = SubscriptionRepository.from_session(session)
        statement = (
            repository.get_catalog_outdated_statement(organization.id, params.outcome)
            .order_by(Subscription.current_period_end, Subscription.id)
            .options(*repository.get_eager_options())
        )
        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def _get_outdated_organization(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        params: CatalogOutdatedParams,
    ) -> Organization:
        organization = await get_payload_organization(session, auth_subject, params)
        if organization.id not in await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.sales_read
        ):
            raise NotPermitted("You can't read this organization's subscriptions.")
        if not organization.is_catalog_versioning_enabled:
            raise NotPermitted(
                "Catalog versioning isn't enabled for this organization."
            )
        return organization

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
        summary = await self._count_outdated(
            session, organization, customer_ids=customer_ids
        )
        return CatalogMigrationPreview(**summary.model_dump(exclude={"items"}))

    async def _count_outdated(
        self,
        session: AsyncReadSession,
        organization: Organization,
        *,
        customer_ids: Sequence[uuid.UUID] | None = None,
    ) -> CatalogOutdatedSummary:
        if (
            await CatalogRepository.from_session(session).get_live(organization.id)
            is None
        ):
            raise NoLiveCatalog()
        products = await SubscriptionRepository.from_session(
            session
        ).count_catalog_migration_by_product(organization.id, customer_ids=customer_ids)
        meters = await self._count_movable_meter_customers(
            session, organization, customer_ids=customer_ids
        )
        return CatalogOutdatedSummary(
            subscriptions_count=sum(product.movable for product in products),
            scheduled_subscriptions_count=sum(
                product.switching for product in products
            ),
            canceling_subscriptions_count=sum(
                product.canceling for product in products
            ),
            changing_subscriptions_count=sum(product.changing for product in products),
            customers_count=len(
                {customer_id for _, ids in meters for customer_id in ids}
            ),
            items=[
                *(
                    OutdatedCatalogItem(
                        resource=OutdatedCatalogItemResource.product,
                        external_id=product.external_id,
                        name=product.name,
                        live_item_id=product.live_product_id,
                        subscriptions_count=product.movable,
                        scheduled_subscriptions_count=product.switching,
                        canceling_subscriptions_count=product.canceling,
                        changing_subscriptions_count=product.changing,
                        customers_count=0,
                    )
                    for product in products
                ),
                *(
                    OutdatedCatalogItem(
                        resource=OutdatedCatalogItemResource.meter,
                        external_id=cast(str, meter.external_id),
                        name=meter.name,
                        live_item_id=meter.id,
                        subscriptions_count=0,
                        scheduled_subscriptions_count=0,
                        canceling_subscriptions_count=0,
                        changing_subscriptions_count=0,
                        customers_count=len(ids),
                    )
                    for meter, ids in meters
                ),
            ],
        )

    async def _count_movable_meter_customers(
        self,
        session: AsyncReadSession,
        organization: Organization,
        *,
        customer_ids: Sequence[uuid.UUID] | None,
    ) -> list[tuple[Meter, set[uuid.UUID]]]:
        """Per live meter, the customers a migration would move credits for.

        The saved balance only picks the candidates: it can disagree with the
        events the run recounts, so each one is recounted the way
        `move_retired_meter_credits` does.
        """
        repository = CustomerMeterRepository.from_session(session)
        cutoff = utc_now()
        meters: dict[uuid.UUID, tuple[Meter, set[uuid.UUID]]] = {}
        for customer in await repository.get_retired_meter_balance_customers(
            organization.id, customer_ids=customer_ids
        ):
            for (
                meter,
                live_meter,
            ) in await repository.get_retired_meters_with_live_versions(customer.id):
                if (
                    sum(
                        await customer_meter_service.get_unused_units(
                            session, customer, meter, cutoff=cutoff
                        )
                    )
                    > 0
                ):
                    meters.setdefault(live_meter.id, (live_meter, set()))[1].add(
                        customer.id
                    )
        return sorted(meters.values(), key=lambda item: (item[0].name, item[0].id))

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
