import uuid
from collections.abc import Sequence

import structlog
from sqlalchemy.exc import IntegrityError

from polar.auth.models import Agent, AuthSubject, User
from polar.auth.permission import OrganizationPermission
from polar.authz.service import get_accessible_org_ids
from polar.authz.types import AccessibleOrganizationID
from polar.catalog.repository import CatalogRepository
from polar.customer.repository import CustomerRepository
from polar.customer_meter.repository import CustomerMeterRepository
from polar.customer_meter.service import customer_meter as customer_meter_service
from polar.enums import SubscriptionProrationBehavior
from polar.exceptions import NotPermitted, PolarError
from polar.kit.pagination import PaginationParams
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.models import CatalogMigration, Organization, Subscription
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
        auth_subject: AuthSubject[User | Organization | Agent],
        migration_create: CatalogMigrationCreate,
    ) -> CatalogMigration | CatalogMigrationPreview:
        organization = await get_payload_organization(
            session, auth_subject, migration_create
        )
        if organization.id not in await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.sales_manage
        ):
            raise NotPermitted("You can't move this organization's subscriptions.")
        if not organization.is_config_as_code_enabled:
            raise NotPermitted("Config as code isn't enabled for this organization.")
        if migration_create.dry_run:
            return await self.preview(
                session, organization, customer_ids=migration_create.customer_ids
            )
        return await self.start(
            session, organization, customer_ids=migration_create.customer_ids
        )

    async def list(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[User | Organization | Agent],
        *,
        organization_id: Sequence[uuid.UUID] | None = None,
        pagination: PaginationParams,
    ) -> tuple[Sequence[CatalogMigration], int]:
        org_ids = await self._get_readable_org_ids(session, auth_subject)
        if organization_id is not None:
            org_ids = {oid for oid in org_ids if oid in set(organization_id)}
        repository = CatalogMigrationRepository.from_session(session)
        return await repository.paginate(
            repository.get_statement_by_org_ids(org_ids),
            limit=pagination.limit,
            page=pagination.page,
        )

    async def get(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[User | Organization | Agent],
        id: uuid.UUID,
    ) -> CatalogMigration | None:
        org_ids = await self._get_readable_org_ids(session, auth_subject)
        repository = CatalogMigrationRepository.from_session(session)
        return await repository.get_one_or_none(
            repository.get_statement_by_org_ids(org_ids).where(
                CatalogMigration.id == id
            )
        )

    async def get_outdated(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[User | Organization | Agent],
        params: CatalogOutdatedParams,
    ) -> CatalogOutdatedSummary:
        organization = await get_payload_organization(session, auth_subject, params)
        if organization.id not in await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.sales_read
        ):
            raise NotPermitted("You can't read this organization's subscriptions.")
        if not organization.is_config_as_code_enabled:
            raise NotPermitted("Config as code isn't enabled for this organization.")
        return await self._count_outdated(session, organization)

    async def _get_readable_org_ids(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[User | Organization | Agent],
    ) -> set[AccessibleOrganizationID]:
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.sales_read
        )
        enabled_org_ids = await OrganizationRepository.from_session(
            session
        ).get_ids_with_feature(set(org_ids), "config_as_code_enabled")
        return {oid for oid in org_ids if oid in enabled_org_ids}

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
        customer_meter_repository = CustomerMeterRepository.from_session(session)
        meters = await customer_meter_repository.count_retired_meter_customers_by_meter(
            organization.id, customer_ids=customer_ids
        )
        customers_count = await customer_meter_repository.count_retired_meter_customers(
            organization.id, customer_ids=customer_ids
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
            customers_count=customers_count,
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
                        external_id=meter.external_id,
                        name=meter.name,
                        live_item_id=meter.live_meter_id,
                        subscriptions_count=0,
                        scheduled_subscriptions_count=0,
                        canceling_subscriptions_count=0,
                        changing_subscriptions_count=0,
                        customers_count=meter.customers,
                    )
                    for meter in meters
                ),
            ],
        )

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

        Subscriptions go first, then the customers whose credits sit on a meter
        version no subscription of theirs uses anymore. Rows are taken in id order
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
        """Move credits left on meter versions no subscription of the customer
        uses, such as one-time packs. Nothing resets those meters, so unused
        non-rollover credits move too.

        A meter a subscription still uses is left for that subscription: its
        renewal moves the credits once its product uses the live version.
        """
        repository = CatalogMigrationRepository.from_session(session)
        customer_meter_repository = CustomerMeterRepository.from_session(session)
        customer_ids = await customer_meter_repository.get_retired_meter_customer_ids(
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
        subscription_repository = SubscriptionRepository.from_session(session)
        moved = 0
        reset_at = utc_now()
        for customer_id in customer_ids:
            customer = await customer_repository.get_by_id(customer_id)
            assert customer is not None
            customer_moved = False
            reset_live_meter_ids: set[uuid.UUID] = set()
            for (
                meter,
                live_meter,
            ) in await customer_meter_repository.get_retired_meters_with_live_versions(
                customer_id
            ):
                (
                    rollover_units,
                    non_rollover_units,
                ) = await customer_meter_service.get_unused_units(
                    session, customer, meter, cutoff=reset_at
                )
                if rollover_units + non_rollover_units <= 0:
                    continue
                # The live meter matches the same events, so it counted usage
                # from before the move. Start its window now, keeping its own
                # unused credits, unless a subscription already resets it.
                if (
                    live_meter.id not in reset_live_meter_ids
                    and not await subscription_repository.is_meter_used_by_customer(
                        customer_id, live_meter.id
                    )
                ):
                    reset_live_meter_ids.add(live_meter.id)
                    await subscription_service.reset_customer_meter(
                        session,
                        organization,
                        customer,
                        live_meter,
                        reset_at=reset_at,
                        include_non_rollover=True,
                    )
                await subscription_service.reset_customer_meter(
                    session,
                    organization,
                    customer,
                    meter,
                    reset_at=reset_at,
                    to_meter=live_meter,
                    include_non_rollover=True,
                    catalog_migration=migration,
                )
                customer_moved = True
            if customer_moved:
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
